"""
Gmail 단체 메일 발송기 (여러 사람이 인터넷으로 접속해서 쓰는 웹앱)

- 각자 자기 Google 계정으로 로그인하면, 그 계정의 Gmail로 메일이 나갑니다.
- 발송은 Gmail API(HTTPS)로 합니다. 앱 비밀번호도, 데이터베이스도 필요 없습니다.
- Google 로그인 정보(액세스 토큰)는 로그인한 사람의 브라우저 세션에만 있고,
  약 1시간 뒤 만료되면 다시 'Google로 로그인'을 누르면 됩니다.

로컬 실행:  python app.py  →  http://localhost:5000
서버 실행:  gunicorn app:app  (README 참고)
"""
import base64
import os
import re
import secrets
import time
from email.message import EmailMessage
from email.utils import formataddr
from urllib.parse import urlencode

import requests
from dotenv import load_dotenv
from flask import Flask, jsonify, redirect, request, session
from werkzeug.middleware.proxy_fix import ProxyFix

load_dotenv()

CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID", "").strip()
CLIENT_SECRET = os.getenv("GOOGLE_CLIENT_SECRET", "").strip()
SECRET_KEY = os.getenv("SECRET_KEY", "").strip()
BASE_URL = os.getenv("BASE_URL", "http://localhost:5000").rstrip("/")
# 쓸 수 있는 사람 목록 (쉼표로 구분). 비워 두면 Google Cloud 의 '테스트 사용자'만 로그인 가능.
ALLOWED = {e.strip().lower() for e in os.getenv("ALLOWED_EMAILS", "").split(",") if e.strip()}
DRY_RUN = os.getenv("DRY_RUN", "").lower() in ("1", "true", "yes")

if not (CLIENT_ID and CLIENT_SECRET and SECRET_KEY):
    raise SystemExit(
        "GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, SECRET_KEY 를 .env (또는 서버 환경변수)에 넣어 주세요.\n"
        "README 의 'Google Cloud 설정'을 참고하세요."
    )

SCOPES = "openid email profile https://www.googleapis.com/auth/gmail.send"
REDIRECT_URI = BASE_URL + "/auth/callback"

app = Flask(__name__)
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
app.config.update(
    SECRET_KEY=SECRET_KEY,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=BASE_URL.startswith("https://"),
)

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


# ---------- Google 로그인 ----------
@app.get("/auth/login")
def auth_login():
    state = secrets.token_urlsafe(24)
    session["oauth_state"] = state
    params = {
        "client_id": CLIENT_ID,
        "redirect_uri": REDIRECT_URI,
        "response_type": "code",
        "scope": SCOPES,
        "state": state,
        "prompt": "consent select_account",  # 권한 화면을 매번 다시 보여 줌
        "include_granted_scopes": "true",
    }
    return redirect("https://accounts.google.com/o/oauth2/v2/auth?" + urlencode(params))


@app.get("/auth/callback")
def auth_callback():
    if request.args.get("error"):
        return redirect("/?login_error=" + request.args["error"])
    if not request.args.get("state") or request.args.get("state") != session.pop("oauth_state", None):
        return redirect("/?login_error=state")
    tok = requests.post(
        "https://oauth2.googleapis.com/token",
        data={
            "code": request.args.get("code", ""),
            "client_id": CLIENT_ID,
            "client_secret": CLIENT_SECRET,
            "redirect_uri": REDIRECT_URI,
            "grant_type": "authorization_code",
        },
        timeout=20,
    ).json()
    access = tok.get("access_token")
    if not access:
        return redirect("/?login_error=token")
    if "gmail.send" not in tok.get("scope", ""):
        return redirect("/?login_error=scope")
    info = requests.get(
        "https://openidconnect.googleapis.com/v1/userinfo",
        headers={"Authorization": f"Bearer {access}"},
        timeout=20,
    ).json()
    email = (info.get("email") or "").lower()
    if not email or not info.get("email_verified"):
        return redirect("/?login_error=email")
    if ALLOWED and email not in ALLOWED:
        return redirect("/?login_error=not_allowed")
    session.clear()
    session["user"] = {"email": email, "name": info.get("name") or email.split("@")[0]}
    session["access_token"] = access
    session["expires_at"] = time.time() + int(tok.get("expires_in", 3600)) - 60
    return redirect("/")


@app.post("/auth/logout")
def auth_logout():
    session.clear()
    return jsonify(ok=True)


def logged_in():
    return session.get("user") and session.get("expires_at", 0) > time.time()


# ---------- 화면 ----------
@app.get("/")
def index():
    with open(os.path.join(app.root_path, "templates", "index.html"), encoding="utf-8") as f:
        html = f.read().replace('<html lang="ko">', '<html lang="ko" data-server="1">', 1)
    return html, 200, {"Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store"}


@app.get("/api/me")
def me():
    u = session.get("user") if logged_in() else None
    return jsonify(user=u, dry_run=DRY_RUN, expired=bool(session.get("user")) and not u)


# ---------- 발송 ----------
def fill(template: str, r: dict, sender_name: str) -> str:
    return (
        template.replace("{업체명}", str(r.get("company", "")))
        .replace("{서비스명}", str(r.get("service", "")))
        .replace("{담당자}", str(r.get("contact", "")))
        .replace("{보내는사람}", sender_name)
    )


@app.post("/api/send")
def send_one():
    """받는 곳 1곳에 메일 1통을 보냅니다. 화면에서 한 곳씩 차례로 호출합니다."""
    if not request.is_json:  # 다른 사이트에서 몰래 보내는 요청 막기
        return jsonify(ok=False, error="잘못된 요청이에요."), 400
    if not logged_in():
        return jsonify(ok=False, error="로그인이 만료됐어요. 'Google로 로그인'을 다시 눌러 주세요.", relogin=True), 401
    d = request.get_json(silent=True) or {}
    user = session["user"]
    sender_name = str(d.get("sender_name") or user["name"]).strip().replace("\n", " ")[:80]
    r = d.get("recipient") or {}
    to = str(r.get("email") or "").strip()
    if not EMAIL_RE.match(to):
        return jsonify(ok=False, error="이메일 주소 형식이 올바르지 않습니다."), 400
    subject = fill(str(d.get("subject", "")), r, sender_name).strip().replace("\n", " ")
    text = fill(str(d.get("body", "")), r, sender_name)
    if not subject or not text.strip():
        return jsonify(ok=False, error="제목과 내용을 입력해 주세요."), 400

    if DRY_RUN:
        print(f"[DRY_RUN] {user['email']} → {to} | {subject}\n{text}\n", flush=True)
        return jsonify(ok=True, dry_run=True)

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = formataddr((sender_name, user["email"]))
    msg["To"] = to
    msg.set_content(text)
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    try:
        res = requests.post(
            "https://gmail.googleapis.com/gmail/v1/users/me/messages/send",
            headers={"Authorization": f"Bearer {session['access_token']}"},
            json={"raw": raw},
            timeout=30,
        )
    except requests.RequestException as e:
        return jsonify(ok=False, error=f"Gmail에 연결하지 못했어요: {e}"), 502
    if res.status_code == 401:
        session.pop("expires_at", None)
        return jsonify(ok=False, error="로그인이 만료됐어요. 'Google로 로그인'을 다시 눌러 주세요.", relogin=True), 401
    if not res.ok:
        try:
            err = res.json().get("error", {}).get("message", res.text)
        except ValueError:
            err = res.text
        return jsonify(ok=False, error=f"Gmail 오류: {err}"), 502
    return jsonify(ok=True)


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.getenv("PORT", "5000")), debug=False)

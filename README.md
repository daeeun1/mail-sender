# 단체 메일 발송기 (Google 로그인 + Gmail)

같은 내용의 메일을 여러 업체에 한 번에 보내는 웹앱입니다.
팀원 각자 **자기 Google 계정으로 로그인**하면 그 Gmail로 메일이 나갑니다.

- 제목·내용에 `{서비스명}`, `{업체명}`, `{담당자}`, `{보내는사람}` 을 넣으면 업체마다 자동으로 바뀝니다.
- 받는 곳은 직접 입력하거나 엑셀(.xlsx)·CSV 파일로 올립니다. 첫 줄: `업체명, 서비스명, 이메일, 담당자`
- 보내기 전에 업체별 미리보기, 보낸 뒤 업체별 성공/실패가 보입니다.
- 이미 보낸 곳은 다시 눌러도 또 보내지 않습니다 (실패한 곳만 다시 보냄).
- 비밀번호나 메일 내용은 서버에 저장하지 않습니다. 데이터베이스도 없습니다.

---

## 1단계. Google Cloud 설정 (처음 한 번, 약 15분)

1. https://console.cloud.google.com 에 들어가 **새 프로젝트** 만들기 (이름 예: mail-sender)
2. **API 및 서비스 → 라이브러리** 에서 `Gmail API` 검색 → **사용**
3. **Google 인증 플랫폼(OAuth 동의 화면)** 설정
   - 앱 이름, 지원 이메일 입력
   - 대상(사용자 유형): **외부** (회사 Google Workspace 계정만 쓴다면 **내부**)
   - **데이터 액세스(범위)** 에 `.../auth/gmail.send` 추가
   - **대상 → 테스트 사용자** 에 이 웹을 쓸 팀원 Gmail 주소를 모두 추가 (최대 100명)
4. **클라이언트 → 클라이언트 만들기**
   - 유형: **웹 애플리케이션**
   - 승인된 리디렉션 URI:
     - `http://localhost:5000/auth/callback` (내 컴퓨터에서 시험용)
     - `https://내서비스이름.onrender.com/auth/callback` (서버에 올린 뒤 추가)
   - 만들어진 **클라이언트 ID** 와 **클라이언트 보안 비밀번호** 를 메모 (남에게 공유 금지)

> 개인 Gmail(외부 + 테스트 모드)로 쓰면 로그인할 때 "Google에서 확인하지 않은 앱" 화면이 나옵니다.
> 직접 만든 앱이므로 **고급 → (앱 이름)(으)로 이동** 을 누르면 됩니다.
> 로그인할 때 **Gmail 보내기 권한** 체크박스에 꼭 체크해 주세요.

## 2단계. 내 컴퓨터에서 시험해 보기 (선택)

1. Python 3 설치: https://www.python.org/downloads/
2. 이 폴더에서: `pip install -r requirements.txt`
3. `.env.example` 을 복사해 `.env` 로 이름을 바꾸고 값 채우기
   - `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`: 1단계에서 메모한 값
   - `SECRET_KEY`: `python -c "import secrets;print(secrets.token_hex(32))"` 결과
   - 처음엔 `DRY_RUN=1` (실제로 안 보냄), 확인 후 `0`
4. `python app.py` → http://localhost:5000 → **Google로 로그인**

## 3단계. 서버에 올려서 팀원과 같이 쓰기 (Render 무료)

1. 이 폴더를 GitHub 저장소에 올리기 (`.env` 는 올라가지 않게 `.gitignore` 에 들어 있습니다)
2. https://render.com 가입 → **New → Blueprint** → 저장소 선택 (`render.yaml` 을 자동으로 읽습니다)
3. 환경변수 입력
   - `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`
   - `BASE_URL`: `https://내서비스이름.onrender.com` (Render가 알려 주는 주소)
   - `ALLOWED_EMAILS`: 쓸 사람 Gmail을 쉼표로 (예: `a@gmail.com,b@gmail.com`)
4. Google Cloud 클라이언트의 **승인된 리디렉션 URI** 에 `https://내서비스이름.onrender.com/auth/callback` 추가
5. 팀원에게 주소를 알려 주면 끝

> 무료 서버는 15분 동안 아무도 안 쓰면 잠들어서, 처음 열 때 1분 정도 걸릴 수 있어요.

## 참고
- Google 로그인은 약 1시간 유지됩니다. 만료되면 화면에서 다시 로그인하면 되고, 안 보낸 곳만 이어서 보냅니다.
- 한 통마다 1초씩 쉬면서 보냅니다. 개인 Gmail은 하루 약 500통까지 보낼 수 있어요.
- 처음엔 받는 곳에 내 이메일만 넣고 한 번 보내 보세요.

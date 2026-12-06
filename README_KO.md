# 🌱 연두 (YeonduBot)

Python + discord.py로 만든 무료 종합 디스코드 봇과 웹 관리 대시보드야. 서버별 설정, 금지어, 감지 횟수, 경고 기록은 SQLite에 저장해.

## 기능

- 기본 정보: `/ping`, `/help`, `/userinfo`, `/serverinfo`, `/avatar`
- 사용자 지정 금지어 필터: `/filter_add`, `/filter_remove`, `/filter_list`, `/filter_toggle`
- **삭제 없는 자동 카운팅**: 금지어가 포함된 메시지는 삭제하거나 수정하지 않고 횟수만 누적
- 감지 조회: `/filter_count` (내 기록 또는 관리자 권한으로 다른 멤버 조회), `/filter_stats` (서버 통계와 상위 사용자)
- 감지 로그 채널: `/filter_log`
- 환영 메시지: `/welcome_channel`
- 경고: `/warn`, `/warnings`, `/warnings_reset`
- 서버 관리: `/kick`, `/ban`, `/timeout`, `/clear`
- 편의 기능: `/poll`, `/announce`
- **웹 관리 대시보드**: 금지어 등록/삭제, 감지 ON/OFF, 사용자별 횟수, 서버 통계, 최근 감지 기록, 환영/로그 채널 설정
- 봇 프로필 이미지: `yeondu_avatar.png` (사용자가 보낸 그림)

## 카운팅 기준

- 금지어가 있는 메시지 하나는 `감지 메시지 +1`로 기록돼.
- 해당 메시지 안에서 등록된 금지어가 등장한 횟수는 `단어 일치 +N`으로 따로 기록돼.
- 예를 들어 한 메시지에 같은 금지어가 세 번 나오면 감지 메시지 1회, 단어 일치 3회야.
- 원문 메시지는 저장하거나 삭제하지 않아. 최근 감지 기록에는 사용자 ID, 채널 ID, 감지된 등록 단어, 시간만 보관해. 최근 이벤트는 서버별 최대 500개로 유지하고, 누적 집계는 계속 남아.
- 문자열 포함 방식이라 문맥, 초성, 띄어쓰기 변형은 자동 판별하지 않아. 감지할 단어는 관리자가 직접 등록해야 해.
- 서버마다 금지어와 설정이 분리돼.

## 웹 대시보드

대시보드는 연두 봇과 같은 프로세스에서 실행돼. FadeHost의 봇에 웹 주소를 켜면 `https://<네가-정한-이름>.fadehost.app` 형태의 주소에서 접속할 수 있어.

웹에서 가능한 작업:

1. 금지어 단어/문구 추가 및 삭제
2. 필터 감지 기능 켜기/끄기
3. 서버별 감지 메시지 수, 단어 일치 수, 감지 사용자 수 확인
4. 사용자 ID로 개인별 누적 기록과 단어별 기록 조회
5. 상위 사용자와 최근 7일 감지 추이 확인
6. 최근 감지 기록 확인 (원문 메시지는 보관하지 않음)
7. 환영 메시지 채널과 감지 로그 채널 설정

대시보드는 `DASHBOARD_PASSWORD` 환경 변수에 지정한 비밀번호로 로그인해. 비밀번호는 코드에 입력하지 말고 FadeHost의 환경 변수 설정에만 저장해. 최소 12자 이상, 다른 사이트와 겹치지 않는 긴 비밀번호를 사용해.

로그인은 HTTPS용 보안 쿠키, CSRF 토큰, 로그인 시도 제한을 사용해. 브라우저에서 로그아웃하거나 서버가 재시작되면 로그인 세션은 종료돼.

## FadeHost 무료 플랜 배포

> FadeHost의 현재 공식 문서 기준 무료 플랜은 첫 봇/앱 1개, 256 MB 메모리, 0.25 vCPU, `/data` 아래 3 GB, 하루 합산 1 GB 트래픽이야. 이메일 인증이 필요하고 카드 등록 및 갱신 버튼은 필요하지 않다고 안내돼 있어. 무료 웹 주소는 한동안 접속이 없으면 잠들 수 있지만 봇 프로세스 자체는 웹 주소와 별개로 계속 실행돼. 웹 주소를 열면 대시보드가 다시 응답해. 실제 가용성·정책은 바뀔 수 있으니 생성 전에 공식 문서를 다시 확인해.

공식 문서: https://www.fadehost.com/docs/app-free-plan/
Discord 봇 배포 안내: https://www.fadehost.com/docs/discord-bot-hosting/

1. FadeHost 공식 사이트에서 이용 조건을 확인해.
2. 계정 생성 후 이메일 인증을 마쳐.
3. `Bots` → `Host a bot` → Discord bot → `Upload your code`를 선택해.
4. 프로젝트 ZIP을 업로드해. `venv`, `.venv`, `.env`, `yeondu.db`는 업로드하지 않아.
5. `requirements.txt`를 감지하는 Python 프로젝트로 설정하고 시작 명령을 `python -u bot.py`로 지정해.
6. 환경 변수에 아래 값을 추가해.

```text
DISCORD_TOKEN=디스코드_봇_토큰
DASHBOARD_PASSWORD=직접_만든_12자_이상의_비밀번호
YEONDU_DB_PATH=/data/yeondu.db
```

7. FadeHost가 제공하는 `PORT`는 자동으로 사용하므로 직접 값을 지정할 필요가 없어. 서버는 `0.0.0.0`에서 실행돼.
8. 배포 후 콘솔에서 `Logged in as ...`와 `Yeondu dashboard listening ...` 로그가 있는지 확인해.
9. FadeHost 봇 페이지의 `Settings` → `Web address`에서 주소를 정하고 활성화해.
10. `https://<네가-정한-이름>.fadehost.app`에 접속해 대시보드 비밀번호로 로그인해.

FadeHost 무료 플랜에는 봇/앱 1개 제한과 일일 트래픽 제한이 있어. 파일·데이터 다운로드가 많으면 제한에 걸릴 수 있으므로 대시보드는 작은 설정/통계 페이지로만 쓰는 게 좋아. 무료 플랜의 웹 주소는 유휴 상태에서 잠들 수 있지만, 연두의 Discord 연결 프로세스는 별도로 유지돼.

**계정 약관 확인:** FadeHost 이용 약관은 계정 사용자가 해당 계약을 체결할 법적 자격이 있어야 한다고 명시해. 미성년자는 보호자와 함께 약관과 가입 조건을 확인하고, 필요한 경우 보호자가 계정을 관리해야 해. 연령 확인이나 이용 조건을 우회하지 마.

## Discord Developer Portal 설정

- Bot 메뉴에서 `Server Members Intent`와 `Message Content Intent`를 켜.
- OAuth2 URL Generator에서 `bot`과 `applications.commands`를 선택해.
- 필요한 권한만 줘: View Channels, Send Messages, Embed Links, Read Message History, Kick Members, Ban Members, Moderate Members, Add Reactions. 감지 기능 자체에는 Manage Messages 권한이 필요하지 않아.
- 연두의 역할을 관리 대상 역할보다 위에 배치해.
- Bot → Avatar에서 `yeondu_avatar.png`를 직접 업로드해.
- 봇 토큰은 FadeHost 환경 변수에만 저장하고 누구에게도 보내지 마.

## 로컬 테스트

Python 3.11 이상에서:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

`.env`에 `DISCORD_TOKEN`과 12자 이상의 `DASHBOARD_PASSWORD`를 설정한 뒤:

```powershell
python bot.py
```

HTTPS가 아닌 로컬 `http://localhost`에서 대시보드를 테스트할 때만 `.env`에 `COOKIE_SECURE=false`를 추가해. FadeHost에 배포할 때는 `COOKIE_SECURE=true`를 유지하거나 해당 변수를 설정하지 마.

## 백업

`yeondu.db`는 `/data/yeondu.db`에 저장돼. FadeHost 무료 플랜은 자동 백업이 포함되지 않을 수 있으므로 Files 탭에서 데이터베이스 파일을 주기적으로 내려받아 별도로 보관해.

## 알려진 제한

- 대시보드의 사용자 이름은 연두가 현재 캐시한 멤버/사용자 정보를 이용해. 캐시에 없는 사용자는 ID로 표시될 수 있어.
- 무료 웹 주소는 일정 시간 접속이 없으면 잠들 수 있어. 첫 방문 때 다시 준비되느라 조금 기다릴 수 있어.
- 이 프로젝트는 실제 FadeHost 계정이나 Discord 서버에 대신 배포하지 않아. 토큰 입력, 초대 승인, 웹 주소 활성화는 계정 소유자가 직접 해야 해.

## v2.1 대시보드 화면 표시 수정

일부 호스팅 프록시에서 `/static/...` 경로의 CSS, JavaScript, 프로필 이미지 요청이 전달되지 않아 대시보드가 기본 HTML처럼 보일 수 있어. v2.1부터 로그인/대시보드 HTML을 만들 때 CSS, JavaScript, 프로필 이미지를 HTML 안에 직접 포함하도록 변경했어. 따라서 정적 파일 경로가 프록시에서 누락되어도 화면 스타일과 기능이 표시돼.

기존 배포를 업데이트할 때는 `dashboard.py`를 교체하고 앱을 재시작하면 돼. 기존 `/data/yeondu.db` 파일은 삭제하거나 덮어쓰지 마.

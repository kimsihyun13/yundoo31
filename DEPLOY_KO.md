# 🌱 연두 + 웹 대시보드: FadeHost 배포 안내

## 0. 시작 전 확인

FadeHost 공식 무료 플랜 안내에 따르면 첫 봇 또는 앱 하나를 무료로 이용할 수 있고, 이메일 인증이 필요해. 현재 안내된 자원은 256 MB 메모리, 0.25 vCPU, `/data` 아래 3 GB, 하루 합산 1 GB 트래픽이야. 무료 웹 주소는 일정 시간 방문이 없으면 잠들 수 있지만 Discord 봇 프로세스는 웹 주소와 별도로 계속 실행된다고 안내돼 있어.

- 무료 플랜: https://www.fadehost.com/docs/app-free-plan/
- Discord 봇 배포: https://www.fadehost.com/docs/discord-bot-hosting/
- 서비스 약관: https://www.fadehost.com/terms/

FadeHost 약관은 계정 소유자가 해당 계약을 체결할 법적 자격이 있어야 한다고 규정해. 미성년자는 보호자와 가입 조건을 먼저 확인하고, 필요한 경우 보호자가 계정을 관리해야 해. 연령·약관 조건을 우회하지 마.

## 1. Discord 봇 만들기

1. https://discord.com/developers/applications 에서 앱을 생성해.
2. Bot 메뉴에서 토큰을 발급해. 토큰은 비밀번호와 같으므로 공개하거나 채팅으로 보내지 마.
3. Bot 메뉴에서 `Server Members Intent`, `Message Content Intent`를 켜.
4. OAuth2 → URL Generator에서 `bot`, `applications.commands`를 선택해.
5. 필요한 권한은 View Channels, Send Messages, Embed Links, Read Message History, Kick Members, Ban Members, Moderate Members, Add Reactions야. 감지 기능만 사용할 때 Manage Messages는 필요하지 않아.
6. 초대 링크로 네 서버에 봇을 초대해.
7. Bot → Avatar에서 `yeondu_avatar.png`를 업로드해.

## 2. FadeHost에 봇 올리기

1. FadeHost에서 계정 조건과 약관을 확인하고 이메일 인증을 완료해.
2. 제어판에서 `Bots` → `Host a bot` → `Discord bot` → `Upload your code`를 선택해.
3. 프로젝트 `YeonduBot.zip`을 업로드해. 로컬의 `.env`, `yeondu.db`, `.venv`, `venv`는 포함하지 않아.
4. Python 프로젝트로 인식됐는지 확인하고 시작 명령을 `python -u bot.py`로 설정해.
5. 환경 변수에 아래 세 가지를 추가해.

```text
DISCORD_TOKEN=네_봇_토큰
DASHBOARD_PASSWORD=12자_이상의_비공개_비밀번호
YEONDU_DB_PATH=/data/yeondu.db
```

`DASHBOARD_PASSWORD`에는 다른 서비스와 겹치지 않는 긴 비밀번호를 사용해. 이 비밀번호는 코드 파일이나 GitHub에 넣지 말고 FadeHost 환경 변수에만 저장해.

6. Deploy를 눌러 배포해.
7. 콘솔에서 `Logged in as ...`와 `Yeondu dashboard listening on ...`이 표시되는지 확인해.

FadeHost가 `PORT` 환경 변수를 자동으로 제공해. 봇 코드의 웹 서버는 이를 읽어 `0.0.0.0`에서 대시보드를 열어.

## 3. 대시보드 주소 켜기

1. FadeHost의 연두 봇 페이지를 열어.
2. `Settings` → `Web address`로 이동해.
3. 사용 가능한 주소 이름을 정하고 Enable을 눌러.
4. `https://<선택한-이름>.fadehost.app`로 접속해.
5. `DASHBOARD_PASSWORD`에 설정한 비밀번호로 로그인해.

무료 플랜의 웹 주소는 방문이 없으면 설정된 유휴 시간 후 잠들 수 있어. 이는 대시보드 주소에 해당하며, 공식 안내상 봇의 Discord 연결 프로세스는 계속 실행돼. 잠든 주소에 첫 방문하면 다시 깨어나는 동안 로딩이 지연될 수 있어.

## 4. 배포 테스트

- `/ping` 실행
- `/filter_add`로 직접 테스트 단어 등록
- 테스트 채널에서 해당 단어를 포함한 메시지 전송
- 원문이 삭제되지 않는지 확인
- `/filter_count`로 본인 기록 확인
- `/filter_stats`로 서버 전체 통계 확인
- 웹 대시보드에서 같은 통계가 표시되는지 확인
- 웹에서 금지어 추가/삭제 후 Discord 명령어와 동기화되는지 확인
- 웹에서 감지 ON/OFF 및 환영/로그 채널 설정 저장 확인

## 5. 운영과 백업

- SQLite 파일은 `/data/yeondu.db`에 저장하도록 환경 변수를 지정해.
- FadeHost 무료 플랜은 자동 백업을 포함하지 않을 수 있어. Files 탭에서 `yeondu.db`를 주기적으로 내려받아 보관해.
- 봇의 토큰이나 대시보드 비밀번호가 노출되면 즉시 변경해.
- 사용하지 않는 대시보드 로그인 세션은 로그아웃해.
- 무료 플랜 제한, 트래픽, 약관은 바뀔 수 있으므로 공식 문서를 확인해.

## 6. v2.1 화면이 기본 HTML처럼 보일 때

대시보드에서 글자와 링크만 보이고 색상/레이아웃이 사라지거나 프로필 이미지가 깨진다면 CSS·JavaScript·이미지의 `/static/` 요청이 호스팅 프록시에서 전달되지 않는 문제일 수 있어. v2.1은 이 파일들을 HTML에 직접 포함해 이 문제를 피하도록 수정했어.

업데이트 방법:
1. 현재 앱의 `dashboard.py`를 v2.1 파일로 교체해.
2. 앱을 재시작하거나 새 배포를 실행해.
3. 대시보드 페이지에서 강력 새로고침을 해.
4. 기존 데이터베이스 `/data/yeondu.db`는 유지해. 삭제하거나 새 빈 파일로 교체하지 마.

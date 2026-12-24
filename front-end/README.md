# WI-Sync 프론트엔드

작업지침서 PDF를 교육영상과 퀴즈로 바꾸는 서비스의 웹 화면입니다. HTML·CSS·JavaScript로만 만들어 설치하거나 빌드할 것이 없습니다.

## 바로 열기

`index.html`을 더블클릭하면 브라우저에서 열립니다. 이때는 서버 없이 예시 데이터로 동작합니다.

| 볼 화면 | 로그인 방법 |
| --- | --- |
| 관리자 (매뉴얼 변환·게시, 학습 결과, 직원 관리) | `admin`과 아무 비밀번호 |
| 작업자 (학습의 영상·퀴즈, 내 정보) | `00012`와 아무 비밀번호 |
| 직원 등록 → 가입 → 로그인 | 관리자의 관리 > 직원 관리에서 등록, 로그인 화면의 "회원가입"에서 가입. 가입 전인 예시 번호는 `00014` |
| 비밀번호를 잊은 직원 | 관리자의 직원 관리에서 "비밀번호 초기화", 나온 임시 비밀번호로 로그인 |

프로그램은 회사 서버에 설치해 그 회사 직원만 씁니다. 올린 매뉴얼과 만든 자료는 관리자가 지울 때까지 남습니다. 예시에서 바꾼 내용은 새로고침하면 처음으로 돌아갑니다.

## 화면 주소

`pages/prototype/index.html` 뒤에 붙입니다.

| 주소 | 화면 | 파일 (`pages/prototype/screens/`) |
| --- | --- | --- |
| `#/` | 화면 목록 | `index.js` |
| `#/login` | 로그인 | `login.js` |
| `#/setup` | 첫 관리자 만들기 (서버에서 관리자가 없을 때만) | `setup.js` |
| `#/signup` | 회원가입 (사원 번호) | `signup.js` |
| `#/pwfind`, `#/me` | 비밀번호 찾기 안내, 내 정보(내 점수, 비밀번호 변경, 다른 기기 로그아웃) | `account.js` |
| `#/home` | 변환 작업 홈 | `home.js` |
| `#/upload` | 매뉴얼 업로드 | `upload.js` |
| `#/review` | 내용 확인 | `review.js` |
| `#/preview` | 미리보기 | `preview.js` |
| `#/edit` | 직접 수정 | `edit.js` |
| `#/publish` | 게시 (변환 마지막 단계) | `publish.js` |
| `#/learn/video`, `#/learn/quiz` | 학습: 게시된 영상, 퀴즈 | `learn.js` (보기·풀기는 `pkg.js`를 같이 씀) |
| `#/download` | 다운로드 (지금은 흐름에서 뺌) | `download.js` |
| `#/results` | 학습 결과 | `results.js` |
| `#/admin/members`, `#/admin/server` | 관리: 직원 관리(등록·명단 파일·정지·비밀번호 초기화·퇴사, 관리자 추가·넘기기), 서버 상태 | `admin.js` |
| `#/pkg`, `#/pkg/video`, `#/pkg/quiz`, `#/pkg/done` | 내려받는 묶음의 작업자 화면 (지금은 흐름에서 뺌) | `pkg.js` (서버 연결 시 `live-course.js`) |

## 폴더

| 경로 | 내용 |
| --- | --- |
| `pages/prototype/` | 시작 파일, 화면 전환(`router.js`), 예시 데이터(`data.js`), 화면들(`screens/`) |
| `components/prototype-ui.js` | 머리글 등 함께 쓰는 부품, 미니게임 표시 여부(`SHOW_GAME`) |
| `services/prototype-api.js` | 서버 API 호출 |
| `styles/` | 스타일, 로고, 글꼴(IBM Plex Sans KR, 라이선스 파일 포함) |

변환한 자료는 내려받는 대신 사이트에 게시합니다. 게시한 자료는 상단 메뉴 "학습"의 영상·퀴즈에 나타납니다. 관리자는 변환 작업에서 게시를 내리거나 자료를 지울 수 있습니다.

미니게임은 이번 범위에서 빠져 화면에 나오지 않습니다. 코드는 남아 있고 `SHOW_GAME`을 `true`로 바꾸면 다시 나옵니다.

## 서버와 연결

파일로 열면 예시 데이터, `http://` 주소로 열면 실제 API(`/api/...`)를 부릅니다. 백엔드 없이 VS Code Live Server 같은 웹 서버로 열면 API가 없어 로그인할 수 없습니다. 그때는 파일을 직접 여세요.

서버는 옆의 `back-end` 폴더에 있습니다. `python back-end/start.py`로 켜면 이 폴더를 `/assets` 주소로 내보내므로 화면과 API가 `http://localhost:8000` 한 주소에서 열립니다. 설정 값은 `back-end/.env.example`에 있습니다.

서버로 되는 기능은 첫 관리자 만들기, 사원 번호로 가입, 로그인·로그아웃, 비밀번호 변경, 직원 관리(한 명 등록, CSV 명단 등록, 이용 정지·해제, 비밀번호 초기화, 퇴사 처리·취소, 처리 기록), 관리자 추가와 넘기기, 내 정보(내 퀴즈 점수, 다른 기기 로그아웃), 서버 상태, PDF 업로드와 저장, 글자 읽기, 작업 목록과 삭제, 내용 확인(값 고르기, 보류, 승인, 검수기록 CSV), 미리보기와 자동 점검, 게시와 게시 내리기, 학습(영상 보기, 퀴즈 풀기), 학습 결과 모으기입니다.

### 데이터 저장 (PostgreSQL)

계정, 직원, 매뉴얼, 점수는 PostgreSQL에 저장합니다. 표는 `database` 폴더의 구조(`wisync`)를 그대로 쓰고, 거기에 아직 자리가 없는 값만 `back-end/tables.sql`의 `wisync_server`에 둡니다. PDF와 영상은 자료 폴더의 `files`에 있습니다. 자료 폴더 위치는 서버를 켤 때 창에 나옵니다.

**내 PC에서 켜기.** [PostgreSQL 17 윈도우용 zip](https://www.enterprisedb.com/download-postgresql-binaries)을 받아 안에 있는 `pgsql` 폴더를 자료 폴더의 `postgres`로 옮기고 서버를 켭니다. 데이터베이스는 서버가 처음 켜질 때 만들고, 서버와 함께 켜고 끕니다. 다른 PC에서는 접속할 수 없습니다.

**회사의 PostgreSQL 쓰기.** `database/docs/manual`의 2.2절대로 역할과 데이터베이스를 만든 뒤 아래 권한을 한 줄 더 줍니다. 서버가 직원 명단을 다룰 때만 골라 쓰는 권한입니다. 그다음 `back-end/.env.example`을 자료 폴더에 `.env`로 복사해 접속 주소 두 개를 적습니다.

```sql
GRANT wisync_directory_operator TO wisync_app WITH INHERIT FALSE, SET TRUE;
```

**첫 관리자.** 관리자가 없으면 서버 창에 "첫 관리자 만들기" 주소가 나옵니다. 그 주소에서 관리자 ID와 비밀번호를 정합니다.

**담당자가 바뀔 때.** 직원 관리에서 "관리자 추가"로 새 담당자의 계정을 만들고, 새 담당자가 로그인해 비밀번호를 정하면 내 계정 줄의 "넘기기"를 누릅니다. 내 계정은 정지되고 매뉴얼과 결과는 그대로 남습니다. 관리자 추가에는 `WISYNC_MIGRATION_DATABASE_URL`이 필요합니다.

**같은 와이파이의 PC와 휴대폰에서 접속하기.** 자료 폴더의 `.env`에 `WISYNC_HOST=0.0.0.0`을 적고 서버를 다시 켭니다. 서버 창과 서버 상태 화면에 접속 주소가 나옵니다. 처음 켤 때 윈도우가 Python의 접속을 허용할지 물으면 허용합니다. 데이터베이스는 이때도 서버 PC에서만 열립니다. 주소가 `http`라서 비밀번호가 암호화되지 않습니다. 믿을 수 있는 와이파이에서 시험할 때만 쓰고, 회사에 설치할 때는 HTTPS를 앞에 두세요.

**관리자가 비밀번호를 잊었을 때.** 다른 관리자가 있으면 직원 관리에서 초기화합니다. 없고 내 PC에서 켠 경우, 서버를 켜 둔 채 이 저장소 폴더에서 PowerShell로 실행합니다. 첫 줄의 자료 폴더와 마지막 줄의 관리자 ID를 바꿔 넣으세요.

```powershell
$data = "자료 폴더"
$env:PGPASSWORD = Get-Content "$data\postgres-password.txt"
$env:DATABASE_URL = "host=127.0.0.1 port=$((Get-Content "$data\postgres-data\postmaster.pid")[3]) dbname=wisync user=wisync_owner"
& "$data\venv\Scripts\python.exe" -B -m database.db.directory.cli reset-password 관리자ID
```

### LLM 연결 대기

PDF를 작업 단계로 정리하기, 퀴즈 만들기, 영상 만들기는 LLM 담당의 기능입니다. `back-end`는 만들지 않고 결과를 받아 저장하고 화면에 보여 줍니다. LLM 담당이 `ai/ai/connect.py`에 `make_steps`와 `make_content`를 만들면 서버를 다시 켤 때 연결됩니다. 주고받는 값은 `back-end/llm.py`에 있습니다.

연결되기 전에 올린 PDF는 "LLM 연결 대기"로 남고, 연결되면 이어서 정리합니다. 자료 폴더의 `sample`에 예시 자료가 있으면 변환 작업의 "예시 자료 넣기"로 내용 확인, 게시, 학습을 해 볼 수 있습니다.

## 서버에서 만들어야 할 기능

아래는 아직 화면만 있습니다. 서버로 열면 "서버 기능 없음"이나 "아직 만들지 않은 기능"이라고 나옵니다.

| 화면 | 필요한 서버 기능 |
| --- | --- |
| 매뉴얼 정리, 영상·퀴즈 | LLM 담당의 `ai/ai/connect.py` 연결 |
| 직원 관리 | 가입 승인. 지금은 등록된 사원 번호면 가입하자마자 쓸 수 있음 |
| 미리보기의 작업실 연결 | 작업실 이미지·음성을 영상에 넣기 |
| 서버 상태 | 자동 백업 |

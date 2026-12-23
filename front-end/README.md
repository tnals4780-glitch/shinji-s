# WI-Sync 프론트엔드

작업지침서 PDF를 교육영상과 퀴즈로 바꾸는 서비스의 웹 화면입니다. HTML·CSS·JavaScript로만 만들어 설치하거나 빌드할 것이 없습니다.

## 바로 열기

`index.html`을 더블클릭하면 브라우저에서 열립니다. 이때는 서버 없이 예시 데이터로 동작합니다.

| 볼 화면 | 로그인 방법 |
| --- | --- |
| 회원 화면 (업로드 → 내용 확인 → 미리보기 → 다운로드) | 아무 이메일과 비밀번호 |
| 서버 관리자 화면 | `server-admin@example.com`과 아무 비밀번호 |
| 회원가입 → 이메일 인증 → 로그인 | 로그인 화면의 "회원가입" |
| 작업자 화면 (영상 → 퀴즈 → 학습 완료) | 로그인 없이 주소 끝을 `#/pkg`로 |

## 화면 주소

`pages/prototype/index.html` 뒤에 붙입니다.

| 주소 | 화면 | 파일 (`pages/prototype/screens/`) |
| --- | --- | --- |
| `#/` | 화면 목록 | `index.js` |
| `#/login` | 로그인 | `login.js` |
| `#/signup`, `#/verify` | 회원가입, 이메일 인증 | `signup.js` |
| `#/pwfind`, `#/pwreset`, `#/me` | 비밀번호 찾기·재설정, 내 정보 | `account.js` |
| `#/home` | 변환 작업 홈 | `home.js` |
| `#/upload` | 매뉴얼 업로드 | `upload.js` |
| `#/review` | 내용 확인 | `review.js` |
| `#/preview` | 미리보기 | `preview.js` |
| `#/edit` | 직접 수정 | `edit.js` |
| `#/download` | 다운로드 | `download.js` |
| `#/results` | 학습 결과 | `results.js` |
| `#/admin/members`, `#/admin/jobs`, `#/admin/server` | 회원 관리, 변환 작업 현황, 서버 상태 | `admin.js` |
| `#/pkg`, `#/pkg/video`, `#/pkg/quiz`, `#/pkg/done` | 작업자 화면 | `pkg.js` (서버 연결 시 `live-course.js`) |

## 폴더

| 경로 | 내용 |
| --- | --- |
| `pages/prototype/` | 시작 파일, 화면 전환(`router.js`), 예시 데이터(`data.js`), 화면들(`screens/`) |
| `components/prototype-ui.js` | 머리글 등 함께 쓰는 부품, 미니게임 표시 여부(`SHOW_GAME`) |
| `services/prototype-api.js` | 서버 API 호출 |
| `styles/` | 스타일, 로고, 글꼴(IBM Plex Sans KR, 라이선스 파일 포함) |

미니게임은 이번 범위에서 빠져 화면에 나오지 않습니다. 코드는 남아 있고 `SHOW_GAME`을 `true`로 바꾸면 다시 나옵니다.

## 서버와 연결

파일로 열면 예시 데이터, `http://` 주소로 열면 실제 API(`/api/...`)를 부릅니다. FastAPI 서버가 이 폴더를 `/assets` 주소로 내보내야 합니다. 백엔드 없이 VS Code Live Server 같은 웹 서버로 열면 API가 없어 로그인할 수 없습니다. 그때는 파일을 직접 여세요.

기존 백엔드 코드는 이 폴더 이름을 `Front_end`로 찾습니다. `front-end`에 맞추려면 아래 두 줄의 `'Front_end'`를 `'front-end'`로 바꿉니다. 백엔드 폴더는 `front-end`와 나란히 둡니다.

- `Back_end/app/main.py`의 `FRONTEND = ...`
- `Back_end/app/training/package.py`의 `FRONT = ...`

## 서버에서 만들어야 할 기능

아래는 화면만 있습니다. 서버에 연결하면 화면에 "서버 기능 없음"이라고 나옵니다.

| 화면 | 필요한 서버 기능 |
| --- | --- |
| 회원가입·이메일 인증 | 가입, 인증 메일 보내기·확인(24시간), 다시 보내기, 이메일로 로그인, 가입한 회원에게 변환 권한 주기 |
| 회원 관리 | `server_admin` 역할, 회원 목록·검색, 이용 정지·해제, 관리자가 보내는 재설정 메일, 처리 기록 |
| 변환 작업 현황 | 모든 회원의 작업 목록(이름·상태만), 실패한 작업 다시 시도 |
| 서버 상태 | 저장 공간, AI 모델 응답, 데이터베이스·백업, 자동 삭제 마지막 실행 |

# 변경 기록 (database/)

## 2026-12-31 — 켤 때 점검이 앱 로그인을 모두 보고(백엔드 `3d318ab`), `tables.sql`이 바뀔 때도 백업하는 것에 시험과 매뉴얼 맞춤

상태: owner 승인(2026-12-31 "고치고 커밋·푸시해줘")으로 DB 브랜치에 커밋 두 개(시험, 문서)로 푸시. 시작 때 `git merge --ff-only origin/DB`는 이미 최신(`bf04346`). 백엔드는 origin/develop `d9b6029`(`3d318ab` 포함) 사본으로 읽고 시험. SQL·권한·마이그레이션·되돌리기 파일은 바꾸지 않음.

### 백엔드 담당의 답장 확인(owner가 전달, 코드와 시험으로 확인)

1. `check_db.py after`가 `wisync_app_runtime`에 든 로그인(슈퍼유저 제외)을 모두 보고, 직원 관리 권한이 없는 로그인이 하나라도 있으면 이름을 알리고 1로 끝남 → **맞음**. 문구는 `- 앱 서버 계정 <로그인>에 직원 관리 권한(wisync_directory_operator)이 없어요. (front-end/README.md의 "회사의 PostgreSQL 쓰기"에 있는 GRANT 한 줄)`이고 서버를 켤 때도 같음(`check_db.py:110-120`). 앱 역할에 든 로그인이 없으면 `- wisync_app_runtime로 접속하는 앱 서버 계정이 없어요. (database/docs/manual 2.2절)`(답장에 없던 문구, 코드와 시험으로 확인).
2. `front-end/README.md`의 받기 명령은 그대로이고 설명 한 줄이 더해짐. DB 목록(`psycopg[binary]>=3.2,<4`, `argon2-cffi>=23.1,<26`)과 백엔드 목록(`psycopg[binary,pool]>=3.2,<4`, `argon2-cffi>=23.1,<26`)의 범위가 같음 → **맞음**(파일을 읽어 견줌, 설치는 하지 않음). DB 목록을 바꾸면 백엔드 담당에게 알리기로 함(매뉴얼 2.2의 3번).
3. 내장 서버는 마지막으로 실행한 `tables.sql`의 해시를 `<자료 폴더>\tables-applied.txt`에 적고, 다르거나 기록이 없으면 먼저 백업, 백업 못 하면 멈춤, 회사 PostgreSQL은 백업 안 함 → **맞음**(`store.py:36-37`, `:49-57`, `:72-84`, 아래 시험). 덧붙여 확인한 것: `tables.sql`은 해시와 상관없이 켤 때마다 실행, 적용한 번호가 없는 새 DB는 백업하지 않음, `tables.sql` 실행이 실패하면 해시를 적지 않아 다음에 다시 백업함.

### 변경 (시험)

- `tests/check_postgres_app_manuals.py` 9단계: "둘째 로그인(`wisync_app_b`)에 권한이 없어도 `after` 통과"를 "멈추고 `wisync_app_b`만 알림(`문제가 1개 있어요.`)"으로 바꿈. 문구를 글자 그대로 견주도록 `lacks()`를 둠(서버 켜기와 `after` 모두). 새 경우: 직원 관리 역할을 `INHERIT TRUE, SET FALSE`로만 받은 로그인 → 알림, 둘 모두 `SET` → 통과·둘째 로그인으로도 켜짐, 앱 역할에 든 NOLOGIN 역할(`wisync_app_nologin`)·슈퍼유저 로그인(`wisync_app_super`) → 보지 않음, 앱 역할에 든 로그인 없음 → 멈춤. 시작 전에 확인하는 역할이 넷에서 여섯으로 늘어남. 50 → 55개(백엔드 사본 없으면 35개 그대로).
- 고치기 전 시험을 `d9b6029` 사본으로 실행해 실패 확인: `AssertionError: check_db.py after는 통과(SET 권한이 있는 앱 로그인 wisync_app이 있음)`, 그때 출력 `문제가 1개 있어요.` `- 앱 서버 계정 wisync_app_b에 직원 관리 권한(wisync_directory_operator)이 없어요. …`.
- `check_postgres_011`·`012`·`013` 등 다른 시험에는 옛 문구를 글자로 견주는 곳이 없어 바꾸지 않음(`grep`으로 확인, 모두 통과).

### 변경 (문서)

- 매뉴얼 2.2의 3번: 백엔드 안내의 받기 명령만으로도 DB 도구를 설치할 수 있다는 설명과 두 목록 범위 비교(설치는 미검증), DB 목록을 바꾸면 백엔드 담당에게 알림.
- 매뉴얼 2.2의 5번, 3.7의 6·7번, 9.6, 12장: 새 문구(로그인 이름), `after`가 앱 로그인을 모두 봄(옛 "하나라도 있으면 통과" 삭제), `INHERIT`만 준 경우, 로그인이 없는 경우의 문구와 할 일(쓰지 않는 로그인은 앱 역할에서 빼기). 줄 번호를 `d9b6029` 기준으로(`check_db.py:110-120`, `not_ready` 89~121줄, `main` 191줄, `store.py:40-46`, `:60-84`, `:94-109`).
- 매뉴얼 3.3: `check_postgres_app_manuals` 55개, 합계 624개, 9단계 설명, 기준 `d9b6029`.
- 매뉴얼 3.9: 적용 전 백업 줄 번호(`store.py:49-57`, `:72-76`), `tables.sql`이 바뀔 때와 기록이 없을 때도 백업(새 코드로 처음 켜는 쓰던 내장 서버는 한 번 백업).
- 매뉴얼 11.3: 내장 서버 표의 마이그레이션·"새 판으로 바꾸기 전" 줄, `tables-applied.txt` 설명과 경우별 표, 되살린 뒤 해시 기록이 DB와 어긋나는 일과 피하는 법, 자료 폴더 안의 파일(나).
- 매뉴얼 12장: 적용 전 백업 실패 문구가 `tables.sql` 변경 때도 나올 수 있음.
- `README.md`: `tables.sql` 변경 때의 백업, `after`가 앱 로그인을 모두 봄.

### 검증

- 임시 PostgreSQL 19(저장소 밖 `%TEMP%`, 127.0.0.1 trust, 포트 55473·55474). 백엔드 사본은 `git archive origin/develop`(`d9b6029`) + 이 저장소 `database/`, 백엔드용 Python은 저장소 밖 기존 가상 환경을 실행만 함. 실행 전에 `PG*`·`DATABASE_URL`·`WISYNC_*` 환경 변수를 모두 비우고 시험 주소가 임시 포트인지 확인. 설치 없음, AI 코드·Ollama 실행 없음, `%USERPROFILE%\WI-Sync`·5432·55440 접속 없음.
- `database/tests` 10개 모두(백엔드 사본 포함): 111·44·50·49·50·52·100·26·55·87개, 합계 624개 통과, 실패 0, `[미검증]` 0. `check_postgres_app_manuals`는 백엔드 사본 없이 35개.
- 내장 방식(저장소 밖 시험 스크립트, `local_db.make_database`로 만든 역할·DB, `local_db.running`을 켬, 20개 통과): 새 DB 처음 켜기(백업 없음, 해시 기록), 해시 같음(백업 없음), 해시 다름(먼저 백업, 해시 바뀜), 기록 없음(한 번 백업), 백업 실패(멈춤, `tables.sql` 새 내용 실행 안 됨, 해시 그대로), `tables.sql` 실행 실패(백업 뒤 멈춤, 내용 취소, 해시 그대로 → 고친 뒤 다시 백업하고 적용), 오래된 백업으로 되살린 뒤 켜기(해시가 같다고 보아 백업 없이 지금 `tables.sql` 실행), 되살린 뒤 기록을 지우고 켜기(먼저 백업), `check_db.py before`·`after` 통과.
- 끝난 뒤 임시 서버 두 개를 끄고 폴더를 지움. 시험이 만든 DB·역할·임시 폴더가 남지 않음을 확인.

### 검토와 반영

- 1회: 매뉴얼에서 "앱 서버 계정에 직원 관리 권한", "하나라도", `6fab2d3`, `d99bd7a` 줄 번호를 모두 찾아 새 코드와 글자 그대로 견줌. 11.3에 "백엔드 담당에게 알렸습니다"라고 쓴 것을 사실대로("맞출 일로 남김") 고치고, "되살린 직후 지우고 켜 보지 않음"을 시험으로 확인해 바꿈. 3.3의 백엔드 사본 없는 개수(35개)를 다시 실행해 확인.

### 백엔드 담당과 맞출 일(다른 팀원 담당, 확인 필요)

- `start.py restore`가 `tables-applied.txt`를 그대로 두어, `tables.sql`이 바뀌기 전의 백업으로 되살리면 다음 켜기에서 적용 전 백업을 건너뜀(자료는 잃지 않음: 되살린 백업과 `wisync_before_…`가 남음). `restore`가 이 파일을 지우면 다음 켤 때 저절로 백업함. 우선순위 낮음.

## 2026-12-31 — 앱이 적용 기록의 이름을 읽는 권한, 시험 계정의 직원 관리 역할, 켤 때 점검·적용 전 백업(백엔드 `d99bd7a`)에 매뉴얼 맞춤

상태: owner 승인(2026-12-31 "고치고 커밋·푸시해줘")으로 DB 브랜치에 커밋 두 개(권한·시험, 문서)로 푸시. 시작 때 `git merge --ff-only origin/DB`로 `e021a3d`(develop `6fab2d3`, 백엔드 `d99bd7a` 포함)에 맞춤. 마이그레이션 SQL과 되돌리기 파일은 바꾸지 않음. 백엔드 담당이 요청한 두 가지(가: 적용 기록 이름 읽기 권한, 나: 시험 계정의 직원 관리 역할)를 반영함.

### 변경 (권한·시험)

- `migrations/postgresql/grants/app.sql`: 앱 역할 `wisync_app_runtime`에 `GRANT SELECT (name) ON wisync.schema_migrations`. 그 앞에 `REVOKE ALL ON wisync.schema_migrations FROM wisync_app_runtime`(표 전체 REVOKE는 칼럼 권한까지 회수, 임시 DB에서 확인)을 두어 다시 실행해도 이 한 칸만 남음. `to_regclass`로 표가 있을 때만 실행(표는 `migrate`가 만듦). 운영자·교환 역할·PUBLIC에는 주지 않음. 백엔드(`d99bd7a`)가 회사 운영 방식(소유자 주소 없음)에서도 켤 때 적용한 번호를 읽어 코드와 견주는 데 씀. 이 권한이 없으면 서버는 `… 확인하지 못했어요.` 경고만 남기고 예전처럼 켜짐(시험으로 확인).
- `tests/check_postgres_011.py`·`012.py`·`013.py`: 시험용 앱 계정에 `GRANT wisync_directory_operator TO wisync_app WITH INHERIT FALSE, SET TRUE`(매뉴얼 2.2의 5번, `check_postgres_app_manuals`와 같은 방법, 세 파일의 `admin`·`OPERATOR`·`LOGIN` 이름 확인). 고치기 전에 세 파일을 새 백엔드 사본(`6fab2d3`)으로 돌려 셋 다 백엔드 사본 시험에서 `- 앱 서버 계정에 직원 관리 권한(wisync_directory_operator)이 없어요.`로 실패하는 것을 확인함(011 45개·012 47개·013 95개 통과 뒤 멈춤).
- `tests/check_postgres_app_manuals.py`: 7단계(적용 기록 권한: `name` SELECT 하나뿐, 이름 모두 읽힘, `sha256`·`applied_at`·`SELECT *`·넣기·고치기·지우기·TRUNCATE 42501, 운영자·PUBLIC 권한 없음, 손으로 더 준 권한 회수, 표가 없는 DB에서도 오류 없음)와 9단계(회사 운영 방식으로 백엔드 사본 켜기: 그대로 켜짐, 권한 없는 바꾸기 전 상태는 경고만 하고 켜짐, 모르는 번호·빠진 번호·SET 권한 없음은 멈춤, `check_db.py after`도 알림, 직원 관리 역할이 없는 둘째 로그인은 멈추지만 `after`는 통과)를 더함. 둘째 로그인 `wisync_app_b`를 만들었다가 지움. 26 → 50개(백엔드 사본 시험이 없으면 35개).

### 변경 (문서)

- 매뉴얼 2.1·2.2: 앱 서버는 자료 폴더의 `wheelhouse`가 있으면 거기서만 설치(`d99bd7a` `start.py:16`, `:38-40`, 코드 읽기만), `wheelhouse`를 자료 폴더에 두기, DB 도구 설치 명령의 폴더, 예전 코드의 한계·임시 방법은 `d99bd7a` 전 코드에만 해당. AI 담당이 알려 준 판 `pillow` 13.0.0·`av` 19.1.0(지금 목록 범위 안, 미검증).
- 매뉴얼 2.2의 5번: 서버가 켤 때 직원 관리 `SET` 권한을 봄, 로그인마다 줌.
- 매뉴얼 3.1의 4번 권한 목록: 적용 기록 `name` SELECT.
- 매뉴얼 3.3: `check_postgres_app_manuals` 50개(합계 619개), 011~013의 시험 계정 역할, 새 단계 설명.
- 매뉴얼 3.6: 서버 창의 "이 코드에 없는 번호" 안내가 가리키는 곳.
- 매뉴얼 3.7: `store.py` 줄 번호(`6fab2d3`), 4번 `app.sql` 다시 실행, 6번 새 알림 두 가지, 7번(켤 때 번호를 견주게 됐지만 예전 코드·권한 없는 DB·로그인별 권한 때문에 이 확인은 계속 필요, 코드를 바꾸는 순서).
- 매뉴얼 3.8·3.9: "회사 운영 방식에서는 예전 코드도 켜짐"을 `d99bd7a` 전 코드로 한정, 내장 서버의 적용 전 자동 백업과 시험 결과, 적용 기록 권한 확인 SQL.
- 매뉴얼 9.6: 적용 기록·직원 관리 권한 점검(`applied`, `not_ready` 110~118줄), `after`는 로그인 하나라도 있으면 통과.
- 매뉴얼 9.8: 그림 넣기 입력의 이름 200자·쪽 정수만(`StrictInt`, `d99bd7a`).
- 매뉴얼 11.3 가: "새 판으로 바꾸기 전" 백업 줄.
- 매뉴얼 12장: 새 멈춤·경고 문구 여섯 가지와 할 일.
- `README.md`: `app.sql`의 새 권한, 켤 때 점검과 적용 전 백업.

### 검증

- 임시 PostgreSQL 19(저장소 밖 `%TEMP%`, 127.0.0.1 trust, 포트 55991·55992). 백엔드 사본은 `git archive origin/develop`(`6fab2d3`) + 이 저장소 `database/`, 백엔드용 Python은 저장소 밖 가상 환경. 설치 없음, AI 코드·Ollama 실행 없음, `%USERPROFILE%\WI-Sync` 쓰지 않음.
- database/tests 10개 파일 전체(55991, 백엔드 사본 시험 포함): 004 111·008 44·009 50·010 49·011 50·012 52·013 100·app_manuals 50·remove_employee 26·roster 87 = **619개 통과**, 실패 0, `[미검증]` 0. 011·012·013·app_manuals는 백엔드 사본 `store.prepare` 두 번과 `check_db.py after`를 포함.
- 회사 운영 방식(소유자 주소 없음, 위 9단계와 같음): 권한 적용 전 경고만 하고 켜짐 → `app.sql` 뒤 경고 없이 켜짐, 모르는 번호 `099_fake.sql` → `- 이 코드에 없는 번호: 099_fake.sql`로 멈춤, 마지막 번호 기록을 지움 → `- 013_manual_pictures.sql을 적용하지 않았어요.`로 멈춤, SET 권한을 뺌 → `- 앱 서버 계정에 직원 관리 권한(…)이 없어요.`로 멈춤. 되살린 012 백업(이름 권한 없음)은 `- wisync.manual_pictures의 label 칼럼이 없어요. (013)`로 멈췄고, 소유자로 한 번 켜 반영한 뒤 회사 방식으로 경고 없이 켜짐.
- 내장 방식(55992, `local_db.running`을 켜고 PostgreSQL 19 `pg_dump` 사용, 역할은 `local_db.make_database`와 같게 만듦): 가짜 계정이 있는 012 DB → 백업 폴더(`wisync.dump` 90,681바이트, `info.json`, `files`) 뒤 적용 기록 13줄. 백업 폴더 자리에 파일 → `… 백업하지 못했어요. 그래서 바꾸지 않고 멈췄어요. …`, 12줄 그대로·`manual_pictures` 없음. 계정 없는 012 DB와 빈 DB → 백업 없이 13줄. 그 백업을 새 DB에 `pg_restore`로 되살려 켬 → 다시 백업 뒤 13줄. 이 DB로 `check_db.py before`·`after` 모두 결과 코드 0.
- 그림 넣기 입력: 같은 정의의 입력 모델로 `true`·`"2"`·`1.0` 거절, `2` 받음, 이름 200자 받음·201자 거절(백엔드 서버는 켜지 않음).
- 시험 도우미 스크립트의 따옴표 실수로 백엔드 사본이 한 번 `127.0.0.1:5432`에 접속하려다 비밀번호 없음으로 거절됨(`fe_sendauth: no password supplied`). 그 서버의 내용은 읽거나 바꾸지 않았고, 스크립트를 고친 뒤에는 55991·55992만 씀.
- 미검증: `start.py`의 `wheelhouse` 설치(설치 금지, 코드 읽기만), `pillow`·`av` 받기·설치, 그림 넣기 API의 실제 응답 코드, 운영 DB 적용(하지 않음).

### 검토와 반영

- 1회: 바꾼 파일 전체 diff를 다시 읽음. 고친 것: 매뉴얼 2.2의 3번에서 새 설명이 명령과 예상 결과 사이에 들어간 것을 예상 결과 뒤로 옮김. 편집 중 매뉴얼·`app.sql`·시험 파일이 CRLF로 저장된 것을 LF로 되돌림(내용 변경 없음, `git diff --numstat`으로 확인).
- 2회: `check_postgres_app_manuals.py` 머리 설명(만드는 역할에 `wisync_app_b`, 7·9단계 내용)을 고침. 그 뒤 database/tests 10개 파일을 다시 모두 실행(위 619개). 더 고칠 것 없음, 끝냄.

### 남은 것 (보고만, 다른 팀원 담당)

1. `check_db.py after`는 앱 로그인 가운데 하나라도 직원 관리 SET 권한이 있으면 통과해, 다른 로그인을 쓰는 서버는 `after`가 통과해도 켜지지 않을 수 있음(낮음, 백엔드. 시험함).
2. 내장 서버의 적용 전 백업은 번호 마이그레이션만 보고, `back-end/tables.sql`(백엔드 표의 값 옮기기·지우기)의 변경은 백업 없이 실행됨(정보, 백엔드. 코드 읽기만).
3. `front-end/README.md`의 `wheelhouse` 받기 명령은 `database\requirements.txt`를 넣지 않음. 같은 패키지가 백엔드 목록에 있어 대개 함께 받아지지만 DB 도구 설치(매뉴얼 2.2의 3번)를 같은 폴더로 하면 빠질 수 있음(낮음, 확인 필요).

## 2026-12-31 — 새 develop(`60bfc3f`·`db46b51`)에 매뉴얼 맞춤: 그림 화면·API, no_pictures, 영상·퀴즈 만들기, pillow·av

상태: owner 승인(2026-12-31 "DB 매뉴얼을 새 코드에 맞게 고치고 커밋·푸시")으로 문서만 고쳐 DB 브랜치에 커밋·푸시. 마이그레이션 SQL·권한·되돌리기 파일·시험 코드는 바꾸지 않음. 시작 때 로컬 DB를 `git merge --ff-only origin/DB`로 `0cee093`(PR #145)에 맞춤. 기준 코드는 origin/develop `db46b51`(`git show`·`git archive`로 읽음, DB 브랜치에 합치지 않음). 근거는 `notice-check-86`(develop `60bfc3f` 확인) + 그 뒤 develop에 들어온 `77d225b`("고른 그림을 영상 만들기에 넘김"). `drafts/`는 그대로.

### 변경 (문서만)

- 매뉴얼 1장 개요, `README.md`: "그림 목록을 만드는 코드와 화면은 아직 없음" → 관리자 그림 고르기 화면·API(`04b2e9c`), 영상 만들기에 그림 자리를 넘김(`77d225b`), AI의 `find_pictures`와 영상의 그림 자리 쓰기는 아직 없음(다른 팀원 담당, 확인 필요).
- 매뉴얼 2.1·2.2: AI 목록에 `pillow`, `av`가 더해짐(`6d0ce32`), `wheelhouse`에도 받아야 함(미검증), 목록이 바뀌어 쓰던 PC도 `start.py`가 다시 설치하려 함(인터넷 없는 서버는 develop을 받기 전에 준비), `start.py` 줄 번호.
- 매뉴얼 4.3: 웹 한 명 등록이 앞뒤 공백을 뺀 뒤 64자를 셈(`04b2e9c` `members.py` `trimmed`), 사원 번호 입력 칸 80자. 전의 "작은 차이"를 지움.
- 매뉴얼 6장 대응표: 그림 줄을 새 화면(`pictures.js`, `edit.js`, `review.js`)과 API 네 가지(상세의 `pictures`, 쪽 크기, 잘라 낸 그림, 그림 넣기), `no_pictures`(서버가 정함)로 고침. 줄 번호를 `db46b51` 기준으로.
- 매뉴얼 9.2: 기록 표에 `그림을 모두 뺌` 값과 새 기록 `되살리지 못한 그림 번호`, "읽는 법" 4번의 50개 넘음(돌아온 것만 넘으면 50개 + 기록, 합쳐 넘으면 400)과 다른 매뉴얼·숫자가 아닌 번호 건너뛰기, `no_pictures` 정하는 규칙, 6번의 `old_value` 형식(500이 더는 나지 않음), 예전 시험 결과가 `9d4a325` 때의 것임을 적음.
- 매뉴얼 9.7: `courses.py` 줄 번호(`db46b51`), 영상·퀴즈를 실제로 만들게 된 것과 저장·실패 시험 결과.
- 매뉴얼 9.8: 동작 표의 줄 번호와 "화면이 보내지 않음" 문구, 새 줄 "일부러 모두 뺌"·"영상 만들기에 넘김", `with_places` 시험 결과, `add` 결과 표의 `True` 줄, "지금도 `add`를 부르는 곳은 없음"을 지우고 "그림 줄을 넣고 보여 주는 곳"(화면 경로, AI `find_pictures` 경로, 관리자만·다른 매뉴얼·지운 매뉴얼)과 시험 결과 표, "아직 없는 것"을 새로(`find_pictures`, 영상이 고른 그림을 안 씀, 사진 주소, 옛 기록).

### 검증

- 임시 PostgreSQL 19(저장소 밖, 127.0.0.1 trust): 55986·55987(`60bfc3f` 사본, `notice-check-86`), 55988·55989(`db46b51` 사본). 5432·55440, `%USERPROFILE%\WI-Sync`는 쓰지 않음. AI 코드·Ollama는 실행하지 않고 빈 `ai` 패키지로 가림, 원문 PDF는 쪽 크기만 주는 대역.
- 앱 계정으로 시험함: `pictures.add`(쪽 `True`·`1.0` 거절, 200/201자), 그림 넣기·보기 경로(이름 300자 400, 다른 매뉴얼 번호 404, 지운 매뉴얼 404, 관리자 아님 403), 앱 UPDATE·DELETE 거절, `gone_checks`의 잘못된 기록(`[1]`, 오류 없음), 웹 입력 모델의 64자, `courses.make_next`의 영상·퀴즈 저장(정상, DB 제약 실패 세 가지, AI 오류 → 줄·파일 남지 않음), `with_places`(번호 순서의 자리, 모두 뺌 `[]`, 칸 없음, 다른 매뉴얼 번호 → `KeyError` → `failed`).
- 개발 방식으로 `db46b51` 백엔드 사본을 켜 `not_ready []`. database/tests 10개 파일 전체(55989, 백엔드 사본 = origin/develop `db46b51`): 111·44·50·49·50·52·100·26·26·87 = **595개 통과**, 백엔드 사본 시험 5개 파일 모두 `[통과]`(두 번 켜기, `check_db.py after`), `[미검증]` 0.
- 문서에 새 SQL이나 명령은 넣지 않음.
- 미검증: 50개 넘음 처리(코드 읽기만), `pillow`·`av` 내려받기·설치, 화면(브라우저로 보지 않음), AI의 영상·퀴즈·그림 찾기 코드, 실제 PDF 자르기.

### 남은 것 (보고만, 다른 팀원 담당)

1. AI의 `find_pictures`가 없어 PDF 정리 때 그림이 저절로 들어가지 않음.
2. AI의 영상 코드가 넘겨받은 `picture_places`를 쓰지 않고 PDF에서 그림을 스스로 찾음.
3. `start.py`의 오프라인 설치(`--no-index` 없음). 이번에 목록이 바뀌어 영향이 커짐.
4. 그림 넣기 API의 이름 1000자(DB 200자)와 `page`의 느슨한 정수 변환, 되살리기 기록의 다른 매뉴얼 번호를 말없이 건너뜀.

## 2026-12-31 — 12차 검토 반영: 013 되돌리기 대신 백업 복원, 운영 방식의 예전 코드, 내장 서버 적용 전 백업

상태: owner 결정(2026-12-31 "그림 번호가 섞이는 문제는 되돌리기 대신 백업 복원을 쓰도록 매뉴얼에 안내", "나머지는 고치고 커밋·푸시")으로 문서만 고쳐 DB 브랜치에 커밋·푸시. 마이그레이션 SQL·되돌리기 파일·권한·시험 코드는 바꾸지 않음. 근거는 12차 검토(N1·N2·N4·N6)와 레드팀 의견.

### 변경 (문서만)

- 매뉴얼 3.2 "013 되돌리기 주의": `TRUNCATE` 뒤 되돌리기 안내를 뺌. 그림을 한 번이라도 넣었거나 `manuals.outline`·`approved_outlines.outline`에 그림 번호가 있으면 되돌리기 대신 013 적용 전 백업으로 복원(회사 11.2절, 내장 11.3절 가·나). 이유(다시 적용하면 번호가 1부터 다시 시작해 옛 번호가 다른 그림을 가리키고 `pictures.wrong_step`이 막지 못함), 복원하면 백업 뒤 자료가 사라짐, 되돌려도 되는 때(확인 결과 `0 | f | 0 | 0`), 확인 SELECT(그림 줄 수, 시퀀스 `is_called`, 두 outline의 그림 번호 든 단계 수)와 예상 결과, 되돌리기 파일의 "정리하고 다시 실행" 문구를 따르지 말 것.
- 매뉴얼 3.7: `store.prepare` 줄 번호(35~52, `60bfc3f`), 4번 권한 파일은 `migrate`와 따로·파일마다 따로 커밋되므로 실패하면 실패한 파일부터 다시 실행, 5번 `tables.sql` 실패 때, 6번 `check_db.py after` 통과 뒤에만 켜기, 새 7번 "켜는 모든 앱 서버가 같은 버전 코드인지 확인"(켤 때 막는 것은 백엔드, 다른 팀원 담당, 확인 필요).
- 매뉴얼 3.8: "그 파일이 없는 코드로 켜면 멈춤"은 소유자 접속 주소가 있는 DB에서만이라고 조건을 넣음.
- 매뉴얼 3.9: 같은 조건, 회사 운영 방식에서는 예전 코드가 켜지고 저장하면 그림 번호가 기록 없이 사라짐(임시 DB에서 확인), 백엔드 사용 뒤 공지 예문에 두 줄, 적용 순서 1번에 내장 서버 백업 단계(서버를 끄고 11.3 나 자료 폴더 복사, 또는 마지막 자동 백업 시각 확인과 그 한계), 2번에 3.7절 7번, 끝에 되돌릴 때 3.2절 확인부터.
- 매뉴얼 9.6: `NEEDED` 수를 16개로(전에는 "15개 … 지금 16개"가 섞여 있었음, `60bfc3f`에서 16개 확인).
- 매뉴얼 12장: 013 되돌리기 오류 줄의 해결을 "비우지 말고 013 전 백업으로 복원"으로.
- `README.md`: 되돌리기 줄에 013 복원 안내 한 문장.

### 검증

- 임시 PostgreSQL 19(저장소 밖, 127.0.0.1 trust, 포트 55970, origin/DB `8b577c2` 사본으로 001~013과 권한 파일 세 개): 매뉴얼에서 꺼낸 3.2절 확인 SELECT를 스키마 소유자로 실행. 그림 번호 칸이 없는 예전 outline·승인본 → `0 | f | 0 | 0`(오류 없음), 칸이 `[]`뿐 → `0|f|0|0`, 그림 2개를 넣어 단계 하나에 붙이고 승인 → `2 | t | 1 | 1`, 그림 줄만 `TRUNCATE` → `0|t|1|1`, 단계 번호까지 지움 → `0|t|0|0`. 앱 계정은 시퀀스를 읽을 수 없어 `permission denied for sequence`(그래서 문서에 스키마 소유자로 적음).
- 번호 재사용, 운영 방식에서 예전 코드가 켜지고 저장 때 그림 번호가 사라지는 것, 내장 서버가 켜자마자 013을 적용하는 것은 12차 검토(임시 PostgreSQL 19, 저장소 밖)에서 확인한 결과를 옮김.
- SQL을 바꾸지 않아 database/tests는 다시 돌리지 않음(12차 검토 때 10개 파일 전체 595개 통과).
- 검토·반영 3회: 1회 내장 서버 백업 단계의 서버 끄기 순서와 3.2 되돌리기 1번에 확인 SELECT 안내를 더함, 2회 3.3 시험 설명의 "비운 뒤 013 되돌리기"가 시험용 DB 이야기임을 적음, 3회 남은 `TRUNCATE` 안내·비밀 정보·변경 파일 위치 확인 → 문제 없음.

### 남은 것 (보고만, 다른 팀원 담당)

1. 운영 방식에서 백엔드가 켤 때 마이그레이션 적용 기록과 코드를 견주지 않음(예전 코드가 켜짐). `back-end/store.py`, 확인 필요.
2. 내장 서버가 새 번호를 적용하기 전에 백업을 만들지 않음(`main.py`). 지금은 매뉴얼 안내로 대신함.
3. 앱 계정에 운영자 역할 SET 권한이 없어도 켤 때 점검이 통과함(`check_db.py`, 12차 N3).

## 2026-12-31 — 새 사원 번호 규칙을 웹과 맞춤, 백엔드 `73e3c2d`에 매뉴얼 맞춤

상태: owner 승인(2026-12-31 "고치고 커밋·푸시해줘")으로 DB 브랜치에 커밋·푸시. 마이그레이션 SQL·권한·DB CHECK는 바꾸지 않음. 시작 때 로컬 DB를 `git merge --ff-only origin/DB`로 `9d4a325`(PR #137, develop `2dc5aa8`이 합쳐짐)에 맞춤. 백엔드 담당의 `73e3c2d`가 origin/develop과 origin/DB에 들어 있는 것을 `git merge-base --is-ancestor`로 확인. `drafts/`는 그대로.

### 변경

- `db/directory/roster.py`: 새로 넣는 사원 번호에 웹(`back-end/members.py`의 `NUMBER`)과 같은 규칙을 적용. 앞뒤 공백을 뺀 값 전체가 `[0-9A-Za-z가-힣][0-9A-Za-z가-힣._-]*`와 맞고 64자까지(64자는 전처럼 `LIMITS`). 전에 막던 공백·전각·원 숫자(이제 자모도)는 그대로 `NUMBER_RULE`(`auth.py` `WORDING`의 열쇠라 바꾸지 않음), 그 밖의 어긋남(`A/B`, 첫 글자 `.` `_` `-`, 한자 등)은 새 `NUMBER_FORM`. `NUMBER_FORM`은 웹의 `BAD_NUMBER`와 글자까지 같아 화면에 그대로 맞게 나오므로 백엔드 변경이 필요 없음. 이미 DB에 있는 번호의 줄은 전처럼 검사하지 않음(이름·부서 고치기 됨). 값은 바꾸지 않음, 관리자 ID 겹침 검사·앞자리 0 보존 그대로. `import`와 `exchange` 둘 다 `make_plan`을 거치므로 함께 적용(CLI에는 한 명씩 넣는 명령 없음).
- `tests/check_postgres_roster.py`: 8번(웹과 같은 입력 표 32개: `members.py`의 정규식·문구와 `auth.py` `WORDING`의 열쇠를 소스에서 읽어 견주고, 같은 값을 CSV 미리보기에 넣어 받음·거절과 사유가 같은지), 9번(이미 있는 `A/B`·`ㄱㄴ`·`.X1`의 이름 고치기는 되고 새 `A/C`는 거절). 30 → 87개.
- 매뉴얼 4.3(웹과 같아진 규칙, 새 문구, `WORDING`, 적용하는 곳, CHECK를 더하지 않은 까닭, 확인한 입력, 남은 작은 차이), 7.1(규칙과 `errors` 읽기), 12장(새 미리보기 문구 한 줄).
- 매뉴얼 9.2: 지운 단계의 그림 번호 기록 이름이 `지운 단계의 그림 번호`로 바뀜(옛 기록은 `그림 번호`로 남아 섞임), 되살리기 동작(같은 원문으로 다시 넣으면 돌아오고 새 번호 뒤에 붙음, 마지막 지운 때만, 옛 기록은 안 돌아옴, 50개 넘으면 알림 없이 잘림), 이 줄의 `old_value` 형식이 백엔드와의 약속이 됨, 확인 결과.
- 매뉴얼 9.6(`73e3c2d`는 `check_db` 그대로), 9.8(동작 표: 겹친 번호를 AI 결과에서도 뺌, 지운 단계 되살리기 줄. `add` 절을 새로: 넣기 전 확인 다섯 가지와 `PictureError` 문구, 시험 결과 표, `round()` 주의), 6장·9.7의 어긋난 줄 번호(`llm.py`, `reviews.py`).
- 매뉴얼 11.3: 되살리기 0번(남은 것 지우기), "중간에 그만두면"(오류·Ctrl+C 때 `wisync_restore`와 `files_restoring`을 바로 지움, 창 닫기·PC 꺼짐은 다음 되살리기가 지움), 남는 것 표, 고쳐진 것, 줄 번호(`9d4a325`), 시험.
- 매뉴얼 3.3: 시험 개수(`roster` 87, 합계 595), `roster` 시험이 `back-end/`를 읽기만 한다는 것. `README.md`: 시험 설명 한 줄.

### 검증

- 임시 PostgreSQL 19(저장소 밖, 127.0.0.1 trust, 포트 55961): database/tests 10개 — `004` 111, `008` 44, `009` 50, `010` 49, `011` 50, `012` 52, `013` 100, `app_manuals` 26, `remove_employee` 26, `roster` 87, **합계 595개 통과, 실패 0, 건너뜀 없음**(백엔드 사본 시험 포함, 사본은 develop `2dc5aa8` = origin/DB `9d4a325`의 `back-end/`).
- 다른 임시 PostgreSQL 19(포트 55962, 내장 서버와 같은 역할)에서 `9d4a325`의 `back-end/` 사본 + 이 작업 트리의 `database/`: `store.prepare` 두 번(`not_ready` `[]`) + `check_db.py after` 통과(결과 코드 0). 웹 직원 등록을 직접 불러(`members.register`·`add_person`·`edit_person`) 같은 입력 표가 CLI와 같은 결과(40개). 그림 번호 되살리기(`reviews.review` 직접, 19개), `pictures.add` 확인(22개 중 21개, 아래 남은 것 2), 되살리기 중단 정리(`backup.make`·`restore` 직접, 24개).
- 시험용 Python은 저장소 밖 가상 환경을 읽기만 했고 `pdfplumber`·`pypdfium2`·`ai`는 대역 모듈(AI 코드 실행 없음, `pypdfium2` 대역은 쪽 크기만 줌). 미검증: `back-end/tests`, 실제 PDF의 쪽 크기 재기, AI 정리 경로 실행, 실제 창에서 Ctrl+C·창 닫기, `start.py restore`의 대화형 입력.

### 남은 것 (보고만, 다른 팀원 담당)

1. (낮음) 돌아온 그림 번호와 보낸 번호를 합쳐 50개를 넘으면 앞의 50개만 남아 돌아온 번호가 알림 없이 빠짐(`reviews.py:283`). 시험함.
2. (정보) `pictures.add`에 쪽으로 `True`를 주면 `PictureError`가 아니라 DB 오류(`isinstance(True, int)`), 쪽에 글자 `'1'`을 주면 `원문에 1쪽이 없어요`로 나옴. 부르는 곳이 아직 없음. 시험함.
3. (정보) `지운 단계의 그림 번호` 줄의 `old_value`를 손으로 다른 모양으로 바꾸면 그 매뉴얼 저장이 늘 500(`ValueError`). 앱은 기록을 고칠 수 없어 손으로 고칠 때만. 시험함.
4. (정보) 웹 한 명 등록은 길이(64자)를 앞뒤 공백을 빼기 전에 봄(`members.py:46`). CSV 올리기와 CLI는 뺀 뒤에 봄.
5. (정보) 사원 번호 칸에 길이·제어 문자 문제와 글자 규칙 문제가 함께 있으면 사유가 두 줄로 나옴(웹 화면의 문제 수도 그만큼). 받음·거절은 같음.

### 검토와 반영

- 1회차: `roster.py` 주석의 기준 커밋을 확인한 develop 커밋으로 바꾸고, 11.3의 이름 바꾸기 실패 줄 번호(`:233-243`)를 고침. `roster` 시험 다시 87개 통과.
- 2회차: 문서와 코드(`roster.py`, `members.py`, `reviews.py`, `pictures.py`, `backup.py` `9d4a325`)의 줄 번호·문구·시험 숫자를 다시 견줌. 고칠 것 없음.

## 2026-12-31 — 백엔드 그림 번호(`30fb20b`)와 11차 반영(`eb1f4ac`)에 문서 맞춤

상태: owner 승인(2026-12-31 "고치고 커밋·푸시해줘")으로 DB 브랜치에 커밋·푸시. SQL·마이그레이션·권한·시험 파일은 바꾸지 않음. 시작 때 로컬 DB를 `git merge --ff-only origin/DB`로 `01c8063`(PR #131)에 맞춤. 백엔드는 origin/develop `6d94267`(PR #133, `30fb20b`·`eb1f4ac` 포함)을 `git archive`로 저장소 밖에 꺼내 읽고 시험함. `drafts/`는 그대로.

### 변경 (`docs/manual/README.md`, `README.md`)

- 1장·`README.md`: 013이 develop에 들어갔고(PR #130), 백엔드가 `pictures`로 그림 번호를 쓰며 013·권한 없이는 켜지지 않음.
- 3.9: 백엔드가 이 표를 쓰기 시작한 뒤 DB 상태별로 서버가 켜지는지(표 넷), 새 팀원 공지, 운영 DB의 반영 순서 문장.
- 4.3: 새 CSV 미리보기 문구 두 개가 `auth.py` `WORDING`에 들어가 화면 말투로 나옴. 웹과 CLI의 사원 번호 규칙 차이는 그대로(다른 팀원 담당, 확인 필요).
- 6장: 단계별 그림 줄을 지금 상태로(칸 이름 `pictures`, 저장·승인 확인, `add`를 부르는 곳·화면 없음), 줄 번호를 `6d94267`로.
- 9.2: 기록 표에 `지운 단계의 확인할 항목`과 `그림 번호`(지울 때·바꿀 때) 세 줄과 줄 순서. "읽는 법" 4번의 N7b(두 번 저장 때 확인 항목이 빠지던 문제)를 "고쳐짐"으로, 그림 번호는 되살아나지 않음. 6번에 새로 읽는 기록 줄.
- 9.6: `NEEDED` 16개, `USES` 13개(`manual_pictures` 더함), 시퀀스 USAGE 없이도 넣기가 됨.
- 9.8: 백엔드의 그림 번호 동작 표(칸, 저장·승인 거절, 이미 저장된 번호, AI 정리 결과, 같은 번호, `pictures`를 안 보내는 화면, 기록, 승인 풀림, 예전 outline·승인본, 켤 때 점검), `pictures.add`의 결과 표와 반올림 예(`1.005` → `1.01` 등, Python `round()`와 다름), "아직 없는 것" 목록.
- 11.3: 자동 백업 표의 줄 번호(`6d94267`), 마지막 온전한 백업은 지우지 않음, 서버 상태 화면 문구, 되살리기 목록의 ` · 파일이 빠진 백업`과 새 안내 줄, 되살리기 단계(만든 직후 접속 권한, 파일 확인과 `빠진 채로`, 최근 3번 것만 남기기), 남는 것 표, 전에 적은 주의 세 가지가 고쳐졌다는 것과 그 시험.
- 12장: 서버가 켜지지 않을 때의 그림 표 문구 두 줄과 저장·승인 400 한 줄.
- 검토 2회: 1회차에서 9.2의 기록 줄 순서 문장(그림 번호 바꾸기 줄은 지우기 줄 뒤가 아님)을 고치고 12장을 더함. 2회차에 고칠 것 없음.

### 검증

- 임시 PostgreSQL 19(저장소 밖, 127.0.0.1 trust, 포트 55950): database/tests 10개 — `004` 111, `008` 44, `009` 50, `010` 49, `011` 50, `012` 52, `013` 100, `app_manuals` 26, `remove_employee` 26, `roster` 30, **합계 538개 통과, 실패 0, 건너뜀 없음**(백엔드 사본 시험 포함, 사본은 `6d94267`). `6d94267` 사본 `store.prepare` 두 번(`not_ready` `[]`) + `check_db.py after` 통과.
- 같은 서버에서 `6d94267` 사본을 직접 불러(앱 계정 `wisync_app`, 가짜 매뉴얼·관리자): 그림 번호 67개 확인(`add` 결과, 반올림, 동시 넣기, `wrong_step`, 저장·승인 거절, 예전 outline, 기록, N7b) 모두 맞음. 백업 13개 확인(`make`·`restore`·`clean_before`·`remove_leftovers`·`worded`) 모두 맞음. 013이 없는 DB·권한이 없는 DB에서 서버 준비 문구(3.9 표).
- 시험용 Python은 저장소 밖 가상 환경(`fastapi`·`psycopg_pool` 포함, 읽기만)을 썼고, `pdfplumber`·`pypdfium2`·`ai`는 빈 대역 모듈로 두어 AI 코드는 실행하지 않음. 그래서 AI가 정리한 단계를 넣는 경로(`manuals.convert`)와 백엔드 자체 시험(`back-end/tests`)은 미검증.

### 남은 것 (보고만, 다른 팀원 담당)

- 지운 단계를 다시 넣을 때 그림 번호는 되살아나지 않음(확인 항목은 되살아남). AI가 정리한 단계의 겹친 그림 번호는 그대로 저장. `pictures.add`는 CHECK·자료형·FK 오류를 그대로 올림(부르는 곳이 생기면 안내로 바꿔야 함).
- 파일이 빠져 멈춘 되살리기를 그만두면 `wisync_restore`가 다음 되살리기 전까지 남음.
- 013 파일의 머리 주석 "지금 백엔드는 이 표를 쓰지 않는다(7b83699)"는 이제 맞지 않지만, 커밋된 마이그레이션이라 고치지 않고 매뉴얼 3.9·9.8에 지금 상태를 적음.

## 2026-12-31 — 013: 매뉴얼 그림 목록 표 `wisync.manual_pictures`

상태: **DB 브랜치 커밋·푸시 승인**(owner 2026-12-31 "커밋하고 푸시해줘"). 아직 develop 전. 시작 때 로컬 DB `6ac7565` → `git merge --ff-only origin/DB`로 `4e8c635`(PR #128, `database/` 내용은 `6ac7565`와 같음). 근거는 팀원 요청(owner가 2026-12-31 Home 채팅에 전달, "작업지침서의 그림을 단계마다 보여 주고 관리자가 확인하고 고칠 수 있게 그림 목록을 저장할 표 하나")과 owner 결정(같은 날, "이름도 고칠 수 있게 중복 기준에 label 넣어줘"), origin/develop `7b83699`의 `back-end/`(읽기만 함). `drafts/`는 그대로.

### 변경

- `migrations/postgresql/013_manual_pictures.sql`(새): `manual_pictures` — `picture_id bigint GENERATED ALWAYS AS IDENTITY` PK, `manual_id` FK → `manuals`(ON DELETE CASCADE), `page_no integer` CHECK 1 이상, `x0`·`y0`·`x1`·`y1` `numeric(7,2)` NOT NULL, `label text NOT NULL DEFAULT ''` CHECK 200자까지, `created_at timestamptz` 기본값 지금. `manual_pictures_box_check`(0 이상, x0 < x1, y0 < y1, x1·y1 NaN 아님), UQ `manual_pictures_place_key` (manual_id, page_no, x0, y0, x1, y1, label). 다른 인덱스 없음(UQ가 manual_id로 시작해 FK 조회에 씀). GRANT 없음.
- `rollback/postgresql_013_down.sql`(새): 014 이상이 있으면, 그림 줄이 있으면(줄 수 안내) 멈춤. 표를 지우고 013 기록 삭제.
- `migrations/postgresql/grants/app.sql`: 표가 있을 때만 앱 역할에 SELECT·INSERT와 시퀀스 USAGE, `REVOKE UPDATE, DELETE, TRUNCATE`(손으로 준 칼럼 UPDATE도 함께 회수).
- `tests/check_postgres_013.py`(새, 100개. 백엔드 사본 없으면 95개).
- `tests/check_postgres_011.py`: 백엔드 사본이 013까지 올린 구조에서 013의 새 표를 빼고 011 구조와 견줌(`without_later`), 되돌리는 도우미를 번호를 받는 `migrate_to`로 바꿈. `tests/check_postgres_012.py`: `migrate` 대신 `migrate_to_012`(013을 되돌려 012 상태에서 시험), 백엔드 사본 비교도 013의 새 표를 뺌. 두 시험의 개수는 그대로(50·52).
- `docs/manual/README.md`: 머리(013 기준), 1장, 2.2.1, 3.1(권한 목록, 13줄, 013이 하는 일), 3.2(013 되돌리기 표·주의·명령·예상 결과), 3.3(실행 줄, 개수 538, 013 시험 내용, 011·012 설명), 3.6(지금 번호), **3.9(새, 013 적용과 팀원 공지)**, 5장 트리·삭제 동작·표 개수(24개, 013 전 23개), 5.1(칼럼 다섯 줄), 6장(단계별 그림 줄: 화면·백엔드 없음 — 다른 팀원 담당, 확인 필요), 9.6(보지 않는 표), **9.8(새, 그림 목록)**, 12장(오류 여섯 줄과 번호 범위).
- `README.md`(database): 001~013, 상태, 백엔드 관계, 파일 구조, 트리, 작업 규칙(다음 번호 014).

### 요청과 달라진 점

- UNIQUE에 `label`을 넣음(요청 2는 자리만). owner 결정(2026-12-31): 앱이 UPDATE를 못 하므로(요청 3) 같은 자리의 이름만 고치려면 새 줄이 필요한데, 자리만 UNIQUE면 그 새 줄이 막힘. 그래서 같은 자리에 이름이 다른 줄이 여럿 있을 수 있고, 어느 줄을 쓰는지는 outline의 그림 번호가 정함(매뉴얼 9.8절).
- `label` 200자 제한(CHECK)을 더함: `manuals.title`·백엔드 `Step.image`와 같은 한도. UNIQUE(btree) 인덱스 한 줄의 한도(약 2.7KB)에 걸리지 않게 함. 한글 200자(600바이트)·4바이트 글자 200자(800바이트) 넣기 확인.
- 자리 칸은 요청의 "pt, 소수 둘째 자리까지"를 `numeric(7,2)`로 둠(99999.99까지). 소수 셋째 자리는 오류가 아니라 반올림됨(검사·중복 판단도 반올림 뒤 값). NaN은 CHECK로, Infinity는 자료형이 막음.
- 칼럼 이름·순서는 요청 그대로.

### 검증

- 임시 PostgreSQL 19(저장소 밖, 127.0.0.1 trust, 포트 55950): database/tests 10개 — `004` 111, `008` 44, `009` 50, `010` 49, `011` 50, `012` 52, `013` 100, `app_manuals` 26, `remove_employee` 26, `roster` 30, **합계 538개 통과, 실패 0**. 백엔드 사본(origin/develop `7b83699`, `psycopg_pool`만 저장소 밖 최소 대체 모듈) `store.prepare` 두 번(`013_manual_pictures.sql`까지 13개, `not_ready` `[]`) + `check_db.py after`(`표, 칼럼, 권한이 모두 있어요. 서버를 켜도 돼요.`) 통과. 백엔드 사본 없이 `011` 45, `012` 47, `013` 95.
- 매뉴얼 9.8의 SQL 예와 3.9의 확인 SQL, 3.2의 013 되돌리기를 psql로 그대로 실행(`INSERT 0 1` → `INSERT 0 0`, 번호 찾기 1줄, 권한 `INSERT`·`SELECT`, 되돌리기 `DO`·`DROP TABLE`·`DELETE 1`·`COMMIT`).

### 검토와 반영

- 1회: 전체 diff, 문서·SQL 일치, 코드 줄 번호(`reviews.py:357-364`로 고침), 비밀 정보 검토. 고침: 매뉴얼에 표 개수가 없어 5장에 더함(24개, 임시 DB로 확인), SQL 주석의 매뉴얼 절 번호(9.6 → 9.8, 9.6절은 이미 `check_db` 범위).
- 2회: 바뀐 013 파일로 database/tests 10개를 백엔드 사본과 함께 다시 실행(538개 통과), 비밀 정보·실제 사원 정보 없음, 저장소 안 캐시(`__pycache__`) 없음, `drafts/` 그대로, 변경 파일이 모두 `database/` 안 → 문제 없음, 종료. (스크립트로 고친 문서·시험 파일 여섯 개의 줄바꿈을 작업 트리의 CRLF로 되돌림. git 내용은 같음)
### 남은 것(다른 팀원 담당, 확인 필요)

- 이 표를 쓰는 백엔드·화면, 단계와 그림을 잇는 outline 칸(이번 작업 밖). outline의 그림 번호는 FK가 아니므로 백엔드가 저장·승인 때 같은 매뉴얼의 번호인지 확인해야 함. `Step`(`llm.py:44-59`)에 칸을 더하지 않으면 저장 때 빠질 것으로 보임(시험하지 않음).
- 백엔드가 쓰기 시작할 때 `check_db.py`의 `NEEDED`·`USES`에 이 표를 더할 것(지금은 보지 않아 013이나 `app.sql`을 빠뜨려도 서버가 켜짐).
- 같은 매뉴얼의 원문 PDF는 지금 코드에서 바뀌지 않지만(업로드마다 새 `manual_id`·새 파일, `source_path` UPDATE 없음) DB가 막지는 않음(앱의 `manuals` 표 단위 UPDATE). 칼럼 단위로 좁힐지는 제안만 함.

## 2026-12-31 — 11차 검토 반영: 매뉴얼에 자동 백업(E2), 코드 줄 번호(E5), 다른 PC 복원 버전(E6)

상태: **DB 브랜치 커밋·푸시 승인**(owner 2026-12-31 항목). 시작 때 로컬 DB `9c50d67` → `git merge --ff-only origin/DB`로 `4bdef60`(PR #125, develop `c1aa9a0`과 같은 내용). 근거는 11차 검토 보고와 `4bdef60`의 `back-end/backup.py`, `local_db.py`, `main.py`, `start.py`, `status.py`, `store.py`, `front-end/pages/prototype/screens/admin.js`(2026-12-30 `370b595` 자동 백업). 문서만 바꿈. 마이그레이션·권한 파일·코드·시험·`drafts/`는 그대로.

### 변경 (`docs/manual/README.md`)

- 11장 머리: 한 PC 내장 서버는 자동 백업·`start.py restore`(11.3의 가), 회사 PostgreSQL은 자동 백업이 없어 11.1·11.2대로 한다는 안내와 회사 DB에서 `restore`가 멈출 때의 문구.
- 11.3(E2): 화면에서 빠진 옛 문구("자동 백업은 아직 없으니 …") 정리, 구성 표에 자동 백업 줄. 새 **가. 자동 백업과 되살리기** — 언제(하루 한 번, 10분마다 확인, 계정 없는 DB 건너뜀, 실패 시 다시), 어디에(`WISYNC_BACKUP_DIR`, 없으면 `<자료 폴더>\backups`), 무엇을(`wisync.dump`·`files`·`info.json`, 하드 링크, 역할은 담지 않음), 최근 14개, 공간 부족 문구, 서버 상태 화면, 되살리기 단계와 실제 출력, 남는 `wisync_before_*`·`files_before_*`·`wisync_restore`와 지우는 명령(승인 뒤), 다른 PC 되살리기, 백엔드 동작 주의 세 가지(찾지 못한 파일이 있어도 완료본, `files-to-delete.txt`가 되살린 파일을 지울 수 있음, 되살린 직후 접속 권한 기본값 — 다른 팀원 담당, 확인 필요). 옛 가·나는 **나. 자료 폴더 통째 복사**(자동 백업 폴더도 함께 복사됨, 빼는 `/XD`), **다. `pg_dump`**로 이름을 바꿈.
- E6: 다른 PC로 되살릴 때 PostgreSQL은 백업을 만든 PC와 같거나 더 높은 주 버전(가의 "다른 PC로 되살리기", 다의 마지막 줄). 같은 19끼리만 시험, 높은 버전은 미검증.
- E5: develop `c1aa9a0` 기준으로 밀린 코드 줄 번호 고침 — `main.py:166-168`→`:167-171`, `store.py:54-55`→`:53-54`, `admin.js:347`→`:348-352`, `edit.js:172`→`:185`, `edit.js:190`→`:245`, `edit.js:154-155`→`:206`·`:242`, `manuals.py:438-439`·`:393`→`:451-452`·`:405-406`, `manuals.py:332`→`:345`, `manuals.py:216-217`→`:374`, `reviews.py:65-66`→`:217-218`, `llm.py:34`→`:52`, `ai/README.md:128`→`:214`.

### 검증

- 임시 PostgreSQL 19(저장소 밖, 127.0.0.1 trust, 포트 55940): database/tests 9개 — `004` 111, `008` 44, `009` 50, `010` 49, `011` 50, `012` 52, `app_manuals` 26, `remove_employee` 26, `roster` 30, **합계 438개 통과, 실패 0**. 백엔드 사본(`c1aa9a0`) `store.prepare` 두 번 + `check_db.py after` 통과.
- 자동 백업(포트 55941·55942, `local_db.py`와 같은 scram 자료 폴더, 사본 코드를 그대로 부르고 포트만 고정, 가짜 데이터): `backup.make()` → `wisync.dump`·`files`·`info.json`. `backup.py` 직접 실행(`start.py`는 패키지 설치가 필요해 실행 안 함) — Enter → `그만뒀어요. 바뀐 것은 없어요.`(1), `1` → `되살렸어요. …`(0), 서버 잠금 중·`DATABASE_URL` 있음 → 문서의 문구(1). 되살린 뒤 서버 켜기·앱 계정 접속(사원 12). 남은 DB 목록·`DROP DATABASE` 두 줄·`Remove-Item`·`pg_ctl stop`을 PowerShell에서 문서 그대로 실행. `robocopy … /XD "$data\backups"`(결과 코드 1, 복사본에 `backups` 없음).
- 같은 PC·새 클러스터 되살리기의 구조 비교(1715줄 차이 0), 깨진 백업에서 지금 DB 보존, `files-to-delete.txt` 재현은 11차 검토(같은 날)에서 시험.

### 남은 것

- 백엔드 `backup.py`의 세 가지(위 주의)와 새 CSV 미리보기 문구의 화면 말투(`auth.py` WORDING)는 다른 팀원 담당, 확인 필요(owner 결정 대기).
- 더 높은 주 버전의 PostgreSQL로 옮기는 되살리기, `start.py restore`의 가상 환경 준비 부분은 미검증.

## 2026-12-30 — 10차 검토 반영: 내장 서버 백업·복구(D7), 예상 결과(D8), 001·002 되돌리기(D9), 사원 CSV 미리보기 검사(L2·L3)

상태: **DB 브랜치 커밋·푸시 승인**(owner 항목 74). 시작 때 로컬 DB `b9fc0e3` → `git merge --ff-only origin/DB`로 `aacc31d`(PR #118). 근거는 10차 검토 보고와 origin/develop `4a0a0d1`의 `back-end/local_db.py`, `back-end/store.py`, `back-end/main.py`, `front-end/pages/prototype/screens/admin.js`. 마이그레이션·권한 파일·`drafts/`는 그대로.

### 변경

- `db/directory/roster.py` (사원 CSV 미리보기, `import`·`exchange`·백엔드 직원 등록이 함께 씀)
  - L2: 사원 번호를 소문자로 바꾼 값이 이미 있는 관리자 ID와 같으면 미리보기 오류 `사원 번호가 관리자 ID와 같습니다(대소문자 무시). 다른 번호를 쓰세요.`(`ADMIN_RULE`). 전에는 미리보기를 통과하고 승인에서 23505로 파일 전체가 취소되며 반입 기록도 남지 않았음. 운영자 역할의 기존 `user_accounts.admin_login_id` 칼럼 SELECT로 읽음.
  - L3: **새로 넣는** 사원 번호에 공백 문자(가운데 공백 등)나 NFKC로 모양이 바뀌는 글자(전각 숫자·영문, 원 숫자)가 있으면 오류 `사원 번호에 가운데 공백이나 전각 숫자·영문 같은 글자가 있습니다. 반각 글자로 고쳐 주세요.`(`NUMBER_RULE`, `odd_number`). 값을 바꾸지 않음. 앞자리 0·영문·`-`·한글은 그대로 받음. 이미 DB에 있는 번호의 줄에는 적용하지 않음. 기준은 코드 주석과 매뉴얼 4.3절.
- `tests/check_postgres_roster.py` (새 시험, 30개): 운영자 로그인으로 미리보기·승인(`rejected` 기록, 23505 없음), 관리자 ID 한 줄 재현, 고른 번호 글자 그대로 저장, 예전 번호 줄 통과, 앱 계정 + `SET LOCAL ROLE`로 `make_plan`, 기준 함수.
- `docs/manual/README.md`
  - 3.2절 끝: 001·002 되돌리기 파일이 없는 이유와 방법(`DROP SCHEMA wisync CASCADE`, 001 파일 머리 안내, 또는 DB 새로 만들기), 시험 결과(D9).
  - 3.3절: `check_postgres_roster` 실행 줄과 예상 개수(합계 438개).
  - 4.3절(새): 미리보기 검사 두 개, 받는 것·막는 것, 실제 CLI 출력.
  - 10장 3번: 관리자 확인 SELECT의 실제 psql 출력(`account_id` 칸 포함)(D8).
  - 11.1의 6번: `roles.sql` 실제 줄(`WITH INHERIT FALSE GRANTED BY postgres`, `SET TRUE`는 기본값이라 생략)(D8).
  - 11.2의 3번: 내장 서버에서 `wisync_operator` 줄이 실패한다는 안내.
  - 11.3절(새): 한 PC 내장 서버의 구성(코드 줄 근거), 가. 자료 폴더 통째 복사(화면 안내와 같음), 나. `pg_dump` 방법(접속 권한은 `wisync_app`에만), 다른 PC로 옮기기(일부 미검증).
- `README.md`(database): 파일 구조에 새 시험과 4.3절.

### 검증

- 임시 PostgreSQL 19(저장소 밖, 127.0.0.1 trust, 포트 55920): database/tests 9개 — `004` 111, `008` 44, `009` 50, `010` 49, `011` 50, `012` 52, `app_manuals` 26, `remove_employee` 26, `roster` 30, **합계 438개 통과, 실패 0**. 백엔드 사본(origin/develop `4a0a0d1`) `store.prepare` 두 번 + `check_db.py after` 통과(4개 파일).
- 내장 서버 절차(11.3): `local_db.py`와 같게 만든 자료 폴더(`scram-sha-256`, 비밀번호 파일, 역할 네 개, 포트 55922)에서 문서 명령 그대로 — 가: `pg_ctl status` 종료 코드 3, `robocopy` 1, 되돌린 폴더로 앱 계정 접속. 나: 행 수 8줄, `pg_dump`·`pg_dumpall` 0, 3번 SQL `CREATE DATABASE`·`REVOKE`·`GRANT`, (11.2의 3번 그대로는 `role "wisync_operator" does not exist`), `pg_restore` 0, 행 수 같음, 넘긴 DB에 앱 계정 접속.
- D9: 001~012 → 012~003 되돌리기 → `DROP SCHEMA wisync CASCADE`(`drop cascades to 12 other objects`) → `migrate` 적용 기록 12줄.

### 남은 것

- 다른 팀원 담당, 확인 필요: 새 미리보기 문구를 백엔드 `auth.py`의 `WORDING`(화면 말투)에 더할지. 내장 서버 자료 폴더를 다른 PC로 옮길 때 `venv`를 서버가 다시 만드는지. 9차 N7b(백엔드), 서버를 켤 때 적용 기록을 보지 않음, 검토 기록 낱말 `단계 삭제`(owner 결정 대기)는 그대로.

## 2026-12-30 — 9차 검토 반영(D6): 제목·주의사항 잠금, 검토 기록을 저장 검사에 다시 읽음, 스캔 PDF 글

상태: **DB 브랜치 커밋·푸시 승인**(owner 항목 70). 시작 때 로컬 DB `7fc8421` → `git merge --ff-only origin/DB`로 `13e028e`(PR #115, 내용은 develop `9f640c5`와 같음). 근거는 origin/develop `9f640c5`의 `back-end/reviews.py`, `back-end/manuals.py`와 9차 검토의 임시 PostgreSQL 19 시험. 문서만 고침(SQL·마이그레이션·권한·시험 파일과 `drafts/`는 그대로).

### 변경

- `docs/manual/README.md`
  - 9.2 "읽는 법" 4번: "다음 저장에서 같은 글을 새 단계로 넣는 것은 허용"을 "지운 글자 단계와 같은 원문이면 제목·주의사항이 같을 때만 저장(다르면 400, `check_returned` `reviews.py:141-154`), 저장되면 `단계 추가` 사유 `있던 단계의 제목으로 같은 원문을 다시 넣음`(`:27·251`)"으로 고침. 이때 지운 단계의 확인할 항목이 다시 붙지 않는 것(9차 N7b, 확인 없이 승인까지 됨)은 백엔드에 전달된 남은 문제로 "다른 팀원 담당, 확인 필요"로 적음. 줄 번호를 `9f640c5` 기준으로 더함(`:67`, `:185-192`, `:189`, `:193-194`, `:196`, `:200-205`, `:252-253`, `:309`).
  - 9.2 "읽는 법" 6번(새): `review_logs`가 저장 검사의 입력이 됨(`reviews.py:288-289`에서 읽고 `read_fields` `:83-93`로 나눔), `old_value`·`new_value`의 "칸 이름: 값" 형식(`fields_text` `:78-80`, 칸 순서, 들여쓰기), 기록 줄을 손으로 고치거나 지우지 말라는 주의.
  - 9.2 "읽는 법" 7번(새): 글자로 읽은 단계의 제목·주의사항 잠금(400), 그림 단계는 "판독 고치기"(`fix_reading`)로만, 위치를 글자↔그림으로 옮기면 400(`check_locked` `:157-173`), 판독 고침 기록의 사유 `이미지 판독 오류 정정`(`:255`). 9차 시험 결과 한 단락.
  - 6장 역할 대응 뒤: AI가 꺼지면 `converting → waiting`으로 되돌리고 켜지면 다시 정리(`manuals.py:438-439`, `:393`), `llm_wait`는 계산 값(`:58-59`), 진행 글 `progress`는 메모리(`:23`), `from_image`·`together`·`fix_reading`은 저장하지 않음.
  - 6장 "DB에 저장하지 않는 것"과 9.3 `manual_work` 줄: `sections`에 그림에서 읽은 글(`PDF n쪽 이미지 판독`)도 들어감(`manuals.py:332`, 300쪽까지 `:19`), 그림 단계 판단은 이 글로(`read_from_image` `:82-87`).

### 검증

- 9차 검토(2026-12-30, 임시 PostgreSQL 19, 127.0.0.1 trust, origin/develop `41216a7` 사본. `9f640c5`와 back-end·database·ai 변경 0줄): database/tests 8개 408개 통과, `store.prepare` 두 번 + `check_db.py after` 통과. `reviews.py` 원문을 앱 계정으로 실행해 위 400·저장·기록 줄을 확인(권한 오류·제약 위반 없음).
- 이번에는 문서만 바꿔 DB 시험을 다시 돌리지 않음. 고친 줄 번호는 `git show origin/develop:back-end/reviews.py`, `…/manuals.py`로 다시 확인.

### 남은 것

- 다른 팀원 담당, 확인 필요: 9차 N7b(확인할 항목이 남은 단계를 지우고 다음 저장에서 같은 제목·원문으로 다시 넣으면 그 항목 없이 승인됨). 서버를 켤 때 점검이 적용 기록(`schema_migrations`)을 보지 않음. 검토 기록 낱말 `단계 삭제`는 owner 결정 대기.

## 2026-12-30 — 백엔드 1434069(8차 N7·N8 반영) 문서 맞춤: 지운 단계와 같은 원문의 새 단계 400

상태: **DB 브랜치 커밋·푸시 승인**(owner). 시작 때 로컬 DB = origin/DB `e899daa`. 근거는 origin/develop `9f94761`(PR #108, `1434069` 포함)의 `back-end/reviews.py`, `back-end/values.py`, `front-end/pages/prototype/screens/results.js`. 문서만 고침(SQL·마이그레이션·권한·시험 파일과 `drafts/`는 그대로).

### 변경

- `docs/manual/README.md`
  - 9.2 "읽는 법" 4번: "같은 글을 번호 없이 새 단계로 넣는 경우는 막지 않음(다른 팀원 담당, 확인 필요)"을 지금 동작으로 바꿈 — 확인할 항목(`issues`)이 남은 단계를 지우면서 같은 요청에서 `locator`와 `quote`가 같은 새 단계를 넣으면 400(`reviews.py:92-98`). `quote`는 `values.flat`으로 비교(띄어쓰기·줄바꿈·`|`·대소문자·NFKC·토크 단위 표기 차이를 없앰), `locator`는 앞뒤 공백만 뺌. 확인할 항목이 없던 단계는 허용. 막는 범위는 한 번의 저장 요청 안(다음 저장에서 같은 글을 넣는 것은 허용, `단계 지우기`·`단계 추가` 기록이 남음). 400·409는 저장 전(`reviews.py:170` 검사 → 189 `store.tx()`)이라 기록이 남지 않음. 줄 번호를 `9f94761` 기준으로(순서 바꾸기 `reviews.py:135-136`).
  - 6장 대응표 "아직 안 끝낸 직원" 줄: `results.js` 줄 번호를 `9f94761` 기준(`214`, `128·143·163·174`)으로, 더 풀 수 없는 줄의 상태 칸이 "더 풀 수 없음"으로 보인다는 것(8차 N8, `1434069`)을 더함.

### 검증

- `9f94761`의 `check_steps`·`pair_steps`·`moved` 원문을 DB 없이 실행(저장소 밖 임시 폴더, 끝나고 지움): 확인할 항목이 남은 2단계를 지우고 같은 원문 새 단계(id 0) → `HTTP 400 지운 2단계에 확인할 항목이 남아 있어서 같은 원문으로 새 단계를 넣을 수 없어요. …`, 원문 띄어쓰기만 다름 → 같은 400, 확인할 항목이 없던 1단계를 지우고 같은 원문 새 단계 → 저장, 기록 `('수정', 1, '단계 지우기')`, `('단계 추가', 1, '')`.
- 문서만 바꿔 DB 시험은 다시 돌리지 않음(DB·백엔드 SQL 변경 없음: `git diff --stat 206cbf9 origin/develop -- back-end database ai`에서 back-end는 `reviews.py`만).

### 해결로 바뀐 것

- 12-29 8차 기록의 "다른 팀원 담당, 확인 필요: 지운 단계와 같은 글을 id 0으로 다시 넣으면 확인할 항목이 빠짐"(N7)과 "더 풀 수 없는 결과 줄의 상태 문구"(N8)는 `1434069`로 해결. 남은 것: 서버를 켤 때 점검이 적용 기록(`schema_migrations`)을 보지 않음(다른 팀원 담당, 확인 필요), 검토 기록 낱말 `단계 삭제`(owner 결정 대기).

## 2026-12-29 — 8차 검토 반영: 매뉴얼 QA 문구, 지운 단계 재전송 400, 안 한 직원 보기의 지운 매뉴얼 제외, 퀴즈 결과만 집계

상태: **DB 브랜치 커밋·푸시 승인**(owner, 전체 검토 8차 결과 중 DB 담당 몫 D5·D4). 시작 때 로컬 DB `133f924` → `git merge --ff-only origin/DB`로 `9a85825`(PR #104, 내용은 develop `206cbf9`과 같음). 근거는 `206cbf9`의 파일·줄과 8차 검토의 임시 PostgreSQL 19 시험. 문서만 고침(SQL·마이그레이션·권한·시험 파일과 `drafts/`는 그대로).

### 변경

- `docs/manual/README.md`
  - 3장(새 번호 받기): "QA(`cbd3d2d`)에는 011·012가 아직 없다" → QA `a2216d3`(2026-12-29 develop 병합)에 011·012가 있음. 다음 새 번호 때도 QA 병합 전까지 같은 일이 생긴다는 안내는 남김(7차 때 `database/README.md`만 고치고 이 줄이 빠졌음).
  - 6장 대응표 "아직 안 끝낸 직원" 줄: PR #101(`533b24c`)부터 지운 매뉴얼의 시청 기록이 `watches`에서 빠짐(`courses.py:563`, 매뉴얼 지우기는 `manual_work.deleted_at`만 적어 DB 기록은 남음), PR #102(`c1dedcf`)부터 화면이 `kind = 'quiz'` 결과만 합쳐 완료를 판정하고(`results.js:210`) 더 풀 수 없는 줄은 "아직 안 끝냄"에서 뺌(`results.js:143·162·172`, 다른 팀원 담당).
  - 9.2 "읽는 법" 4번: 지운다고 보낸 단계 번호를 같은 요청의 저장할 단계에 다시 쓰면 400(`reviews.py:87-88`, `533b24c`), 저장 전에 막혀 기록도 남지 않음. 같은 글을 번호 없이 새 단계로 넣는 경우는 막지 않음(다른 팀원 담당, 확인 필요). 줄 번호를 `206cbf9` 기준으로 덧붙임(`reviews.py:90·82`, 순서 `128-129`).

### 검증(8차 검토, 2026-12-29, 임시 PostgreSQL 19, 저장소 밖, trust, 127.0.0.1)

- origin/develop `206cbf9` 사본: 시험 8개 408개 모두 통과, `store.prepare` 두 번 `[]`, `check_db.py after` 통과.
- 앱 계정: 매뉴얼 A를 지운 뒤 learners watches `[('00101', '1', True), ('00102', '1', False), ('00102', '2', False)]` → `[('00102', '2', False)]`. results는 지운 매뉴얼의 퀴즈 기록을 계속 줌(`deleted=True`).
- `results.js` `merge` 원문(node): 게임 5/5만 있는 직원이 `7ba1b0c`에서는 "완료", `206cbf9`에서는 "영상 보는 중"(완료 1 → 0).
- `reviews.py` `check_steps` 원문: 2단계를 지우면서 같은 id 2를 다시 보냄 → `HTTP 400 지운 단계가 저장할 내용에 그대로 있어요.`
- 이번 커밋은 문서만 바꿔 시험을 다시 돌리지 않음.

### 고치지 않은 것(보고만)

- 7차 기록의 "다른 팀원 담당, 확인 필요: removed 같은 id 재전송"은 `533b24c`로 해결(위 시험).
- 다른 팀원 담당, 확인 필요: 지운 단계와 같은 글을 id 0(새 단계)으로 다시 넣으면 확인할 항목이 빠짐(`reviews.py:47`·`:50-52`), 서버를 켤 때 점검(`store.py:61-66`)은 적용 기록(`schema_migrations`)을 보지 않음(`check_db.py after`는 막음), 더 풀 수 없는 결과 줄의 상태 문구 "틀린 문제 남음"(`results.js:128·156`).
- 검토 기록 낱말 `단계 삭제`(013): owner 결정 대기.

## 2026-12-29 — 7차 검토 반영: check_db 점검 범위 문구, QA 상태, 단계 지우기·순서 바꾸기·안 한 직원 보기·영상 길이 문서

상태: **DB 브랜치 커밋·푸시 승인**(owner, 전체 검토 7차 결과 중 DB 담당 몫 D1·D2·D3). 시작 때 로컬 DB `2ece22b` → `git merge --ff-only origin/DB`로 `e79abb9`(PR #97, 내용은 develop `7ba1b0c`과 같음). 근거는 `7ba1b0c`의 파일·줄과 7차 검토의 임시 PostgreSQL 19 시험. 문서만 고침(SQL·마이그레이션·권한·시험 파일과 `drafts/`는 그대로).

### 변경

- `docs/manual/README.md`
  - 3.1의 4번: `generations` 삭제 줄을 `courses.py:173`, `check_db.py:41`로. "`contents`·`content_videos`의 UPDATE는 남겨야 합니다" 단락에서 "켤 때 점검은 이 두 표를 보지 않는다"는 옛 문구를 고침 — PR #89(`4f65561`)부터 `check_db.py:42-44`가 두 표의 UPDATE를 확인하고, 빠지면 서버가 켜지지 않음. `clean_old` 줄 번호를 `courses.py:160-175`(잠금 167~169줄)로.
  - 6장 대응표: 직접 수정의 단계 지우기·순서 바꾸기, 학습 화면의 재생 시간(`content_videos.duration_seconds`), 학습 결과의 "아직 안 끝낸 직원" 보기(`GET /api/results/learners`, 사원 정보는 명단 담당 역할로 읽음) 네 줄을 더함.
  - 9.4의 예전 생성 지우기 줄 번호 `courses.py:123-136` → `160-175`.
  - 9.2: "단계 지우기·순서 바꾸기 기록"을 더함 — 단계 삭제는 `action='수정'` + `item='단계 지우기'`(007 CHECK에 `단계 삭제`가 없음, 넣으면 23514), 지운 줄의 `step`은 지우기 전 번호·다른 줄은 저장 뒤 번호, 지운 글은 `old_value`에만 남음, 번호만 밀린 단계는 순서 기록 없음.
  - 9.6: `check_db.py` 줄 번호를 `7ba1b0c` 기준으로, `NEEDED` 13개 → 15개(008 `position_seconds`·`seen_seconds`), `USES` 10개 → 12개(`contents`·`content_videos`). "보지 않는 것"에서 두 표를 빼고, "점검이 놓치는 권한" 항목을 "`4f65561`부터 점검함"과 시험 결과로 바꿈.
- `README.md`: 상태 줄의 "QA(`cbd3d2d`)에는 011·012가 아직 없음" → QA `a2216d3`(2026-12-29 develop 병합)의 `database/`가 develop과 같음.

### 검증(7차 검토, 2026-12-29, 임시 PostgreSQL 19, 저장소 밖, trust, 127.0.0.1)

- origin/develop `7ba1b0c` 사본: 시험 8개(`004` 111, `008` 44, `009` 50, `010` 49, `011` 50, `012` 52, `app_manuals` 26, `remove_employee` 26) 모두 통과, `store.prepare` 두 번 `[]`, `check_db.py after` 통과.
- `contents`·`content_videos` UPDATE를 하나씩 회수하면 `check_db.py after` 결과 코드 1(`- wisync.contents 표를 쓸 권한이 없어요. (UPDATE)`), 되돌리면 0.
- 단계 지우기·순서 바꾸기(`reviews.py` 함수와 SQL 원문, 앱 계정): 저장 `UPDATE 1`, 기록 두 줄, 말없이 뺀 단계 409, 모두 지움·이유 없음 400, `단계 삭제` 낱말 23514.
- 안 한 직원 보기 SQL(앱 계정 + `SET LOCAL ROLE wisync_directory_operator`): 상태 `on`·`none`·`left` 확인. 역할을 바꾸지 않으면 42501.
- 이번 커밋은 문서만 바꿔 시험을 다시 돌리지 않음.

### 고치지 않은 것(보고만)

- 검토 기록 낱말에 `단계 삭제`를 더할지(새 마이그레이션 013, 백엔드 `reviews.py`·`check_db.py` `ACTIONS`도 함께): owner 결정 대기.
- 다른 팀원 담당, 확인 필요: `removed`에 넣은 단계를 같은 id로 `steps`에도 보내면 그 단계의 확인할 항목이 사라짐(`reviews.py:47`, `:107`. 화면은 이렇게 보내지 않음). 버전 안내 "시험은 17과 19"(`back-end/local_db.py:25`, `front-end/README.md:67`)와 `ai/README.md:26` "17~19" — DB 문서는 19만 시험 기록.

## 2026-12-29 — 백엔드 47aaa28 반영 문서 정리(직원 지우기, wisync_server 삭제 권한, clean_old 잠금 권한), PostgreSQL 버전 안내

상태: **DB 브랜치 커밋·푸시 승인**(owner, 전체 검토 6차 결과 중 DB 담당 몫). 시작 때 로컬 DB = origin/DB `5c9d84f`(`git merge --ff-only`). 근거는 `git show origin/develop`(`010fe42`)으로 읽은 파일·줄과 6차 검토의 임시 PostgreSQL 19 시험. 문서만 고침(SQL·권한·시험 파일과 `drafts/`는 그대로).

### 변경

- `docs/manual/README.md`
  - 2.1의 1번: "PostgreSQL 16 이상 필요, 시험은 19"로 정리하고, 다른 팀원 문서의 버전 안내가 다르면 이 문서를 기준으로 한다고 적음.
  - 3.1의 4번: `generations` 삭제 줄 번호를 `courses.py:171`(`010fe42`)로. 옛 문구 "`tables.sql:104`가 `wisync_server` 모든 표에 앱 DELETE를 줌"을 지우고, `tables.sql:103-107`(PR #83 `47aaa28`)이 SELECT·INSERT·UPDATE만 주고 DELETE를 회수한다고 고침. `clean_old`의 `FOR UPDATE`(`courses.py:165-167`)에 `contents`·`content_videos` UPDATE가 필요하고 `check_db`가 보지 않으므로 이 UPDATE는 남겨야 한다는 단락을 더함(`check_db` 수정은 다른 팀원 담당, 확인 필요).
  - 4.2: 제목의 "권한만 준비"를 뺌. "백엔드는 아직 스키마 소유자 접속으로 지워 운영에서 503", "백엔드에 제안한 바꿈"을 지금 상태로 바꿈: `remove_person`(`members.py:245-260`)이 `store.directory()`로 지움, 권한 파일을 실행하지 않은 DB에서는 503 안내(`members.py:252-253`), `can_remove`(`members.py:90`)는 운영자 역할 기준, 409 두 가지, 시험 결과.
  - 9.3: `wisync_server` 표의 앱 권한을 "SELECT·INSERT·UPDATE·DELETE" → "SELECT·INSERT·UPDATE(DELETE는 `tables.sql:106`이 회수)".
  - 9.6: "점검이 놓치는 권한: `contents`·`content_videos`의 UPDATE" 항목과 시험 결과를 더함.
  - 12장: "지우기" 503 줄의 원인을 "백엔드가 소유자 접속으로 지움" → "`directory_004.sql` 미실행으로 운영자 DELETE 없음", 해결을 소유자가 그 파일을 실행하는 것으로.
- `README.md`: "PostgreSQL 16 이상 필요, 시험은 19" 한 줄을 더함.

### 검증(6차 검토, 2026-12-29, 임시 PostgreSQL 19, 저장소 밖, trust, 127.0.0.1)

- origin/develop `010fe42` 사본: 시험 8개(`004` 111, `008` 44, `009` 50, `010` 49, `011` 50, `012` 52, `app_manuals` 26, `remove_employee` 26) 모두 통과, `store.prepare` 두 번 `[]`, `check_db.py after` 통과.
- `tables.sql`: 예전처럼 `wisync_server`에 앱 DELETE를 준 DB(3개)를 다시 켜면 0개.
- 직원 지우기(앱 계정 + `SET LOCAL ROLE`, 소유자 접속 없음): 미가입 사원 지워짐, 가입한 사원 23001·반입 사원 23503으로 막힘, 운영자 DELETE 회수 시 `can_remove` false와 503 안내.
- `clean_old`와 시청·퀴즈 저장이 겹쳐도 커밋된 기록은 지워지지 않음. `contents` UPDATE를 회수하면 `check_db.py after`는 통과하고 `FOR UPDATE`는 `permission denied for table contents`.
- 이번 커밋은 문서만 바꿔 시험을 다시 돌리지 않음.

### 고치지 않은 것(보고만, 다른 팀원 담당, 확인 필요)

- `back-end/check_db.py:37-48` `USES`에 `contents`·`content_videos` UPDATE 확인이 없음.
- `clean_old`가 먼저 잠근 뒤 학습자의 첫 시청·퀴즈 제출이 오면 기록은 남지 않고(지워질 자료) 응답이 500(`courses.py:297`, `:526`의 `ForeignKeyViolation`을 잡지 않음). 드묾.
- PostgreSQL 버전 안내: `front-end/README.md:67`, `back-end/local_db.py:25`("PostgreSQL 17 윈도우용 zip"), `ai/README.md:26`("PostgreSQL 17~19")를 "PostgreSQL 16 이상(시험은 19)"으로 맞추기 제안.

## 2026-12-29 — 앱이 직접 지우지 않는 콘텐츠 표 여섯의 삭제 권한 회수

상태: **DB 브랜치 커밋·푸시 승인**(owner "문서 반영 후 커밋하고 푸시", 앞 항목의 "고치지 않은 것" 후속). 시작 때 로컬 DB = origin/DB `1ca2877`. 근거는 `git grep origin/develop`(`f0d9420`). `drafts/`는 건드리지 않음. 마이그레이션 파일은 바꾸지 않음.

### 변경

- `migrations/postgresql/grants/app.sql`: `generations`만 SELECT·INSERT·UPDATE·DELETE. `contents`, `content_videos`, `video_scenes`, `content_games`, `quiz_questions`, `quiz_choices`는 SELECT·INSERT·UPDATE만 주고 `REVOKE DELETE ON …`(여섯 표)를 넣음. 주석의 매뉴얼 참조를 3.1의 4번으로 바로잡음.
- 표별 결정:
  - 뺌(여섯 표): 백엔드·AI 코드에 직접 DELETE·TRUNCATE가 없고 `check_db.py` `USES`에도 없음. 생성 삭제 때는 FK CASCADE(표 소유자 권한)로 함께 지워지므로 앱의 DELETE가 필요 없음. UPDATE는 남김(검토 5차 B2 제안이 `contents`·`content_videos` UPDATE를 씀).
  - 둠 `generations`: `courses.py:167` DELETE, `check_db.py:39` `USES`가 DELETE 요구.
  - 둠 `account_sessions`: `auth.py:269·281·320·342`, `db/directory/accounts.py:70·80·95`.
- `tests/check_postgres_app_manuals.py`(15 → 26개): 예전 권한 7개 재현, 없어진 권한 = 7개 DELETE, 앱이 DELETE할 수 있는 표 = `account_sessions`·`generations`, 여섯 표 SELECT·INSERT·UPDATE 그대로, 표마다 앱 DELETE 42501, `content_videos` UPDATE, `auth.py`와 같은 세션 넣기·지우기, 생성 삭제 CASCADE.
- `docs/manual/README.md`: 3.1의 4번(011 칼럼 권한 문구, 콘텐츠 표 회수 단락: 생성 삭제 CASCADE, 남긴 두 표와 이유, 앞으로 "지우고 다시 넣는" 방식이면 DELETE를 다시 줘야 함, `tables.sql:104`), 3.3(예상 개수 26개, 시험 설명), 5장 CASCADE, 9.6, 9.7 표 "앱 권한" 줄, 12장 42501 줄.

### 검증

임시 PostgreSQL 19(저장소 밖, trust, 127.0.0.1), 저장소 `.venv`와 저장소 밖 최소 `psycopg_pool` 대체 모듈, `-B`. 방안 시험과 문서 반영 뒤 다시 실행(같은 날, 둘 다 같은 결과): `app_manuals` 26개, `004` 111개, `008` 44개, `009` 50개, `010` 49개, `011` 50개, `012` 52개, `remove_employee` 26개 모두 통과. 백엔드 사본 `f0d9420` `store.prepare` 두 번 `[]`, `check_db.py after` 통과.

### 고치지 않은 것(보고만)

- 백엔드 `back-end/tables.sql:104`가 `wisync_server` 모든 표에 앱 역할 DELETE를 줌. 실제로 지우는 표에만 주도록 바꿀지는 다른 팀원 담당, 확인 필요.
- 백엔드가 장면·문항을 지우고 다시 넣는 방식으로 바뀌면 그 표의 DELETE를 `app.sql`에 다시 넣어야 함(다른 팀원 담당과 함께 확인).

## 2026-12-29 — 앱 역할의 작업지침서(manuals) 삭제 권한 회수, 011 시험 문구

상태: **DB 브랜치 커밋·푸시 승인**(owner 요청 "오류 쪽에 db문제 해결", 전체 검토 5차 결과 중 DB 담당 몫, 오래 기다리던 item 36). 시작 때 로컬 DB = origin/DB `0c50a1c`. 근거는 `git show origin/develop`(`f0d9420`)으로 읽은 파일·줄. `drafts/`는 건드리지 않음. 마이그레이션 파일은 바꾸지 않음.

### 변경

- `migrations/postgresql/grants/app.sql`: `wisync.manuals`를 `SELECT, INSERT, UPDATE, DELETE` 묶음에서 빼고 `GRANT SELECT, INSERT, UPDATE ON wisync.manuals`와 `REVOKE DELETE ON wisync.manuals FROM wisync_app_runtime`을 넣음. 이유: 매뉴얼 행을 지우면 FK CASCADE로 생성·콘텐츠·학습 결과·시청 기록·승인 내용·검토 기록이 함께 사라짐. 백엔드는 매뉴얼 행을 지우지 않음(`manuals.py:171` `deleted_at` 표시). `store.prepare`가 켤 때마다 이 파일을 다시 실행하므로 마이그레이션이 아니라 이 파일에 넣음(예전 DB도 다시 실행하면 회수).
- 확인: `check_db.py`(PR #72 `dbac949` 이후 `USES` 방식)의 `manuals`는 SELECT·INSERT와 칼럼 UPDATE만 요구(`check_db.py:38`). `git grep origin/develop`에서 백엔드·AI 코드의 `wisync.manuals` DELETE 없음(AI 시험 `test_manuals.py:96,407`·`test_rag.py`는 스키마 소유자 `wisync_owner`로 지움).
- `tests/check_postgres_app_manuals.py`(새 파일, 15개): 예전 권한 재현(앱이 지우면 딸린 7줄이 함께 사라짐) → `app.sql` 두 번 → 없어진 권한은 `manuals` DELETE 하나, 새 권한 없음 → 앱 계정의 DELETE·TRUNCATE 42501, 딸린 행 그대로 → 매뉴얼 수정·생성 삭제 그대로 → 소유자 삭제 CASCADE → `f0d9420` 백엔드 사본 `store.prepare` 두 번·`check_db.py after` 통과.
- 앱이 매뉴얼을 지운다고 가정하던 기존 시험을 "앱은 42501, 소유자가 지우면 CASCADE"로 바꿈: `check_postgres_004`(14번, 110 → 111개), `check_postgres_008`(7번, 42 → 44개), `check_postgres_009`(8번, 49 → 50개), `check_postgres_010`(5번·8번, 48 → 49개).
- `tests/check_postgres_011.py:256` 출력 문구 "(백엔드는 아직 caution을 쓰지 않음)" → "(백엔드는 PR #76부터 caution을 저장·전달)". 시험 동작은 그대로(50개).
- `docs/manual/README.md`: 3.1의 4번(앱 권한 설명, `manuals` DELETE 회수 단락), 3.3(실행 목록·예상 개수·새 시험 설명, 004·008·009·010 설명), 5장 CASCADE 설명, 9.2(연쇄 삭제 "확인 필요" → 회수함), 9.6(check_db와의 관계), 12장(42501 `manuals` 줄).

### 검증

임시 PostgreSQL 19(저장소 밖, `initdb -A trust`, 127.0.0.1:55471), 저장소 `.venv`(Python 3.14.11, psycopg 3.3.10)와 저장소 밖 최소 `psycopg_pool` 대체 모듈, `-B`·`PYTHONDONTWRITEBYTECODE=1`. `check_postgres_004` 111개, `008` 44개, `009` 50개, `010` 49개, `011` 50개, `012` 52개, `remove_employee` 26개, `app_manuals` 15개 모두 통과. 백엔드 사본(`f0d9420`)은 `store.prepare OK wisync_app 12 012_login_id_lock.sql []` 두 번, `check_db.py after: 표, 칼럼, 권한이 모두 있어요. 서버를 켜도 돼요.` 끝난 뒤 서버를 끄고 임시 폴더를 지움.

### 고치지 않은 것(보고만)

- 앱 역할에 아직 DELETE가 있는 `wisync` 표: `generations`(백엔드 `courses.py:167`이 씀, check_db `USES`에 있음), `contents`, `content_videos`, `video_scenes`, `content_games`, `quiz_questions`, `quiz_choices`, `account_sessions`(백엔드 `auth.py`가 씀). `generations`를 지우면 콘텐츠·학습 결과·시청 기록이 함께 지워짐(백엔드가 일부러 쓰는 동작, 다른 팀원 담당, 확인 필요). `contents`·`content_videos`를 지워도 결과·시청 기록이 함께 지워짐. 이 여섯 표(`contents`~`quiz_choices`)는 백엔드·AI 코드가 직접 DELETE하지 않음(`git grep origin/develop` 확인, CASCADE로만 지워짐). 이번에는 `manuals`만 고침.
- 백엔드 `tables.sql:104`가 `wisync_server` 모든 표에 앱 역할 DELETE를 줌(다른 팀원 담당).

## 2026-12-29 — 문서의 옛 상태 문구 정리(012 병합, 장면 주의사항 사용, check_db 점검 방식)

상태: **DB 브랜치 커밋·푸시**(owner 승인 "고치고 커밋·푸시", 전체 검토 5차 결과 3번과 개선 (다)). 시작 때 로컬 DB `00742ae` → `git merge --ff-only origin/DB`로 `43672d0`(PR #79). 문서만 고쳤고 마이그레이션·권한·SQL·시험 파일은 바꾸지 않음. `drafts/`는 건드리지 않음. 근거는 `git show origin/develop`(`f0d9420`)으로 읽은 파일·줄.

### 변경

- `README.md` 상태 줄: 012가 "DB 브랜치 로컬 커밋에만 있고 develop 병합 전" → 2026-12-29 PR #78(`f0d9420`)로 미가입 사원 지우기 권한(`00742ae`)과 함께 develop에 병합. QA(`cbd3d2d`)에는 011·012가 아직 없음.
- `docs/manual/README.md`
  - 1장 개요(백엔드와 저장소): "백엔드는 아직 caution을 쓰지 않음", "012 아직 develop 전" → PR #76(`124a25f`)부터 백엔드가 저장·전달하고 화면이 표시, 012는 PR #78로 develop에 들어감.
  - 3.2(011 되돌리기 주의): 지금 develop 백엔드가 `caution`을 쓰고 켤 때 점검하므로 코드도 함께 되돌려야 함.
  - 3.3(시험 설명): `check_postgres_011`의 "지금 백엔드 SQL"을 "`caution` 없이 넣는 예전 백엔드 SQL"로 풀어 씀(시험 파일은 그대로).
  - 3.1(011이 하는 일): "지금 백엔드의 저장 SQL(`caution` 없이 넣음)" → 예전 SQL도 동작하고 지금 백엔드는 넣음.
  - 3.8: 012가 PR #78로 develop에 들어감. QA에는 아직 없어 섞이면 멈춘다는 점.
  - 4.2: `remove_person` 상태 근거를 `f0d9420` `members.py:244-259`, `:97`로. 레드팀 통합 빌드 `2ae8de7`(develop에 없음)도 소유자 접속 그대로.
  - 6장 대응표(주의사항 줄): "화면 이름 미정", "`a567e57` 기준 저장·전달·표시 없음" → `courses.py:135-138`, `:235`, `live-course.js:70`, `preview.js:19,88`, `pkg.js:17-26`.
  - 9.4: 백엔드 줄 번호를 `f0d9420` 기준으로(393~412 → 428~448, 383 → 435, 365·366 → 401·402, 378·408 → 414~421·444, 416~429 → 451~465, 425 → 461, 407 → 443, 396~397·419~420 → 432~433·455~456). 영상 길이는 `courses.py:94`(mp4에서 읽은 실제 길이, 못 읽으면 `llm.py` 값), `:134`에서 저장. 조건 자체는 같음.
  - 9.6(check_db): PR #72(`dbac949`)에서 바뀐 점검 방식으로 다시 씀. `NEEDED` 13개(011 `caution` 포함), `USES`의 표별 권한과 UPDATE 칼럼을 `has_column_privilege`로 칼럼마다 봄. 2026-12-29 임시 PostgreSQL 19에서 `video_watches` 두 칼럼 UPDATE를 회수하면 `- wisync.video_watches 표를 쓸 권한이 없어요. (UPDATE position_seconds, UPDATE seen_seconds)`로 멈추는 것을 확인(전체 검토 5차).
  - 9.7: 편집 화면 길이 근거 `edit.js:190`, 공백 처리(`reviews.py:60`), SQL 예가 지금 백엔드 SQL과 같은 모양이라는 점, "남은 일"을 "지금 쓰는 곳"(백엔드 저장·전달·점검, 주의사항만 있는 단계, 화면 표시, `questions.py:135`)으로 바꿈. AI 정리 단계를 그대로 넣을 때의 공백 처리는 확인 필요.
- `docs/EMPLOYEE_DIRECTORY.md`: 제목 "(004~006 기준)" → "(001~012 기준, 2026-12-29)", 파일 표 `001`~`006` → `001`~`012`, 머리말에 012 잠금과 미가입 사원 지우기 권한 한 줄, 검증 줄에 `check_postgres_012`·`check_postgres_remove_employee` 추가.

### 고치지 않은 것

- `tests/check_postgres_011.py:256` 출력 문구 "(백엔드는 아직 caution을 쓰지 않음)": 시험 파일이라 이번 범위 밖(결과에는 영향 없음).
- 이 파일의 예전 기록과 `design-draft.md`의 그때 상태 문구: 기록이라 그대로 둠.

## 2026-12-29 — 미가입 사원 지우기 권한(grants/directory_004.sql), sync_training.py 삭제

상태: **DB 브랜치 커밋·푸시**(owner 결정 item 43, 2026-12-28: "방안 만들기(시험 후 보고)", "지우기(관련 문서도 정리, 커밋 없음)". 시험 보고 뒤 2026-12-29 owner가 커밋·푸시 승인). `0d352e7`(= origin/DB) 위의 커밋, PR·병합은 하지 않음. origin/develop `df89cb0` 기준으로 읽음. `drafts/`는 건드리지 않음. 2026-12-28 시작, 세션이 끊겨 2026-12-29 이어서 함.

### 변경

- `migrations/postgresql/grants/directory_004.sql`: 운영자 역할 `wisync_directory_operator`에 `GRANT DELETE ON wisync.employees`(설명 주석 두 줄 포함), 머리 주석의 하는 일에 "미가입 사원 지우기". 역할에 권한을 주는 004 이후 운영자 권한 파일이고 `store.prepare`가 켤 때마다 다시 실행하므로 이 파일에 둠. `app.sql`(앱 역할)과 `exchange.sql`은 바꾸지 않음. 마이그레이션 번호는 새로 만들지 않음(표 구조 변경 없음).
- `tests/check_postgres_remove_employee.py`(새 파일): 아래 시험.
- `db/directory/sync_training.py` 삭제(파일만 지움, 스테이징 안 함). `git grep`(origin/develop과 모든 origin 브랜치)에서 참조는 `database/` 안 문서뿐. 실행할 수 없던 이유: 004가 지운 `wisync.account_roles`를 읽고, 저장소에 없는 `Back_end.app.api.auth`를 불러옴. 같이 쓰이던 `db/training.py`와 `migrations/sqlite/`·`rollback/sqlite_012_down.sql`은 이번 결정 밖이라 그대로 둠.
- `README.md`: `sync_training` 안내·파일 구조·이전 기록 줄, 시험 파일 목록, 권한 규칙에 운영자 DELETE. `docs/EMPLOYEE_DIRECTORY.md` 머리말. `docs/manual/README.md`: 2.2(운영자 권한 파일), 3.3(시험 명령·개수), 4장(`sync_training` 지움), **4.2 잘못 등록한 미가입 사원 지우기(새 절)**, 9.6(check_db는 운영자 권한을 보지 않음), 12장(503·42501·23001·23503 네 줄, `sync_training` 줄을 "모듈 없음"으로).
- 이 파일의 예전 기록에 있는 `sync_training` 언급은 그때의 기록이라 고치지 않음.

### 방안 요점 (백엔드 담당에게 제안, 다른 팀원 담당, 확인 필요)

- 지금 `back-end/members.py` `remove_person`(develop `df89cb0` 244~260줄)은 `WISYNC_MIGRATION_DATABASE_URL`(스키마 소유자)로 DELETE. 운영은 이 값을 비워 두므로 늘 503. **백엔드가 바뀌기 전까지 운영에서는 여전히 503**(권한만 준비됨).
- 제안: `with store.directory() as db:`(앱 계정 + `SET LOCAL ROLE wisync_directory_operator`, 직원 고치기와 같은 방법) 안에서 지금과 같은 SQL을 실행.

  ```sql
  DELETE FROM wisync.employees e WHERE employee_number=%s AND employment_status='employed'
    AND NOT EXISTS (SELECT 1 FROM wisync.user_accounts a WHERE a.employee_id = e.employee_id)
  RETURNING name
  ```

  `OWNER_URL` 검사와 503, `members()`의 `can_remove`(97줄) 조건을 없앰. 지금의 오류 처리(23001·23503을 `diag.table_name`으로 나눔)는 그대로 맞음(시험에서 `table_name`이 각각 `user_accounts`, `exchange_identity`). 동시 가입 대비로 `edit_person`처럼 먼저 `SELECT … FOR UPDATE`를 하면 가입과 겹칠 때 FK 오류 대신 0행이 됨(선택).
- 백엔드 `check_db`: 운영자 역할 권한은 보지 않고, 앱 계정 표 권한(`USES`)도 바뀌지 않음 → 영향 없음(사본 `check_db.py after` 통과). `grants/app.sql`은 바꾸지 않음.

### 시험 (임시 PostgreSQL 19, 127.0.0.1:55481, trust, 저장소 밖 `%TEMP%\wisyncrm`, 끝난 뒤 끄고 지움)

- `check_postgres_remove_employee` `모두 통과: 26개`. 핵심 줄: employees를 참조하는 FK는 `exchange_identity_employee_id_fkey ON DELETE a`, `user_accounts_employee_id_fkey ON DELETE r` 두 개. 바꾸기 전(DELETE 한 줄 회수): `InsufficientPrivilege sqlstate=42501 "permission denied for table employees"`, 운영자 DELETE 표 `['account_sessions']`. 바꾼 뒤(두 번 실행): `['account_sessions', 'employees']`. 앱 계정 + `SET LOCAL ROLE wisync_directory_operator`: 미가입 사원 `[{'name': '가짜 사원'}]`, 가입한 사원은 백엔드 조건으로 0행·조건 없이 `RestrictViolation sqlstate=23001 table=user_accounts`, 반입 연결 사원 `ForeignKeyViolation sqlstate=23503 table=exchange_identity`, 퇴사 사원 0행. 역할을 바꾸지 않은 앱 계정과 `wisync_app_runtime`은 `42501`, 운영자 역할의 다른 표 DELETE 아홉 개 모두 `42501`. origin/develop `df89cb0` 백엔드 사본(저장소 `.venv` + 저장소 밖 최소 `psycopg_pool` 대체 모듈): `store.prepare OK wisync_app 12 012_login_id_lock.sql []` 두 번, `check_db.py after` `표, 칼럼, 권한이 모두 있어요. 서버를 켜도 돼요.`
- 운영자 로그인(`IN ROLE wisync_directory_operator`, 상속)으로 매뉴얼 4.2의 DELETE 직접 실행 → `[('가짜 사원',)]`.
- 기존 시험: `check_postgres_004` 110개, `008` 42개, `009` 49개, `010` 48개, `011` 50개, `012` 52개 모두 통과(고치지 않음).
- 삭제 뒤: `python -m database.db.directory.cli --help` 정상(명령 아홉 개), `accounts`·`roster`·`exchange`·`postgres`·`training` 불러오기 정상.

### 검토와 반영 (1회)

1. 설계 원칙(표·PK·FK 변경 없음, 권한은 꼭 필요한 한 줄), 회원가입 규칙(가입한 사원은 지울 수 없음, 012 시험 통과), 문서와 SQL·시험 결과 일치(매뉴얼 4.2의 SQL을 운영자 로그인으로 실행), 비밀 정보·실제 사원 정보 없음(가짜 `00123` 등), 001~012 마이그레이션 파일 바뀌지 않음, 저장소 안 캐시 없음 → 고칠 것 없음, 종료.

### 확인 필요

- 백엔드 `remove_person`을 `store.directory()`로 바꾸는 일과 `can_remove` 정리(다른 팀원 담당, 확인 필요). 바뀌기 전까지 운영 503.
- 소유자 접속 주소를 비워 둔 운영 DB는 스키마 소유자가 `grants/directory_004.sql`을 한 번 실행해야 권한이 생김(백엔드가 바뀌어도 이 실행이 없으면 42501).
- `db/training.py`, `migrations/sqlite/001~012`, `rollback/sqlite_012_down.sql`(SQLite 관련, 쓰는 곳 없음)의 정리 여부는 정하지 않음.

## 2026-12-28 — 012: 사원 번호·관리자 ID 동시 등록 막기, 옛 010 복구 운영 분기 다시 확인

상태: **DB 브랜치 로컬 커밋**(푸시·PR·병합 안 함). owner 요청(레드팀 봇 handoff, 4차 상위 5건 중 ③ 사번·관리자 ID 교차 동시 등록, ⑤ 운영 옛 010 복구 분기), 리더 판단으로 이 작업 폴더에서 로컬 커밋까지만. 시작 때 `git fetch` → 로컬 `21a1cae`를 origin/DB `72a9b25`(PR #75, develop → DB)로 ff. origin/DB와 origin/develop(`096cb79`)의 `database/` 차이 없음. 미추적 `drafts/`는 건드리지 않음. 출발점: 저장소 밖에 백업해 둔 옛 011 초안(`%LOCALAPPDATA%\shinji-s-backup\login-lock-draft-20261228-154004`, 읽기만 함).

### 변경

- `migrations/postgresql/012_login_id_lock.sql`(새 파일): 옛 011 초안을 012로 다시 씀. 004의 트리거 함수 `user_accounts_guard`(관리자 ID가 있을 때만)·`employees_admin_id_guard`(사원 번호를 넣거나 고칠 때)를 `CREATE OR REPLACE`로 바꿔 검사 전에 `pg_advisory_xact_lock(824178411, hashtext(lower(값)))`을 잡음. 표·칼럼·제약·트리거·권한·오류 문구·SQLSTATE 그대로. 앞에서 두 표를 `SHARE ROW EXCLUSIVE`로 잠그고 이미 겹친 값이 있으면 아무것도 바꾸지 않고 멈춤. 잠금 키는 두 정수 형식이라 마이그레이션 잠금 `824178381`·백엔드 `hashtext('wisync …')`(한 정수)와 겹치지 않고, 백엔드의 두 정수 잠금 `hashtext('wisync quiz')`(= 33131188, PG19에서 계산)와 첫 칸이 다름.
- `rollback/postgresql_012_down.sql`(새 파일): 012 적용 확인, 013 이상이 남으면 멈춤, 두 함수를 004 본문(= 011 상태, 005~011은 두 함수를 바꾸지 않음) 그대로 되돌리고 기록 삭제.
- `tests/check_postgres_012.py`(새 파일): 아래 시험. 옛 초안 시험을 012로 옮기고 사원 번호 고치기 두 방향, 문자 섞인 번호, `create_admin`의 앞뒤 공백, 오류의 SQLSTATE·문구, 백엔드 사본 켜기를 더함.
- `tests/check_postgres_011.py`: 012 때문에 `001~011 열한 줄`에서 실패해(012까지 적용됨) 010 때와 같이 최소 수정. `migrate` 뒤 011 다음 번호를 높은 번호부터 되돌리는 `migrate_to_011`, 백엔드 사본의 기대값을 `11 011_…` 고정에서 "있는 파일 전체(지금 12 `012_login_id_lock.sql`)"로.
- `docs/manual/README.md`: 012 기준. 머리·1장·2.2.1, 3.1(12줄, "012가 하는 일": 잠금 키·정규화 정책·SQLSTATE), 3.2(표·주의·순서 012 → 011 → …·예상 결과, 되돌리기 전 `PGCLIENTENCODING`), 3.3(시험 명령·개수·내용), 3.6(아래 ⑤), 3.7(다음 번호 013), **3.8(011·012: 011은 PR #74로 develop에 들어감, 012 공지 예, 운영 DB는 `not_ready`로 012 누락을 모름, 확인 SQL, 이미 겹친 값 처리 순서, 코드가 알아야 할 점: 기다림·READ COMMITTED·교착)**, 7.2(겹침과 동시 등록), 10장 1번(대소문자, 기다림), 12장(겹친 값 멈춤, 기다림, 40P01, 012 되돌리기 문구).
- `README.md`: 001~012, 상태, 파일 목록, 규칙(다음은 013), 되돌리기. `docs/design-draft.md`: 0장 19번, 3.1 가입 차단에 한 줄.

### 012 설계 요점 (백엔드가 알아야 할 점)

- 새 오류 문구·SQLSTATE 없음: `관리자 ID가 사원 번호와 같습니다.` / `사원 번호가 관리자 ID와 같습니다.` 모두 23505(004와 같음). 동시에 들어온 뒤쪽은 앞 트랜잭션이 끝날 때까지 **기다림**(앞이 커밋하면 위 오류, 취소하면 성공).
- 적용 때만 새 문구: `사원 번호와 같은 관리자 ID가 있어 아무것도 바꾸지 않았습니다: <ID>. …`(P0001, `migrate`·`store.prepare`가 멈춤).
- 쓰기 트랜잭션은 READ COMMITTED(지금 코드 모두 기본값, `git grep`으로 확인). 여러 사원을 넣는 등록 두 개가 동시에 돌면 드물게 40P01(시험하지 않음, 확인 필요).
- 012는 표를 바꾸지 않아 `check_db.not_ready`로는 누락을 모름. `check_db.py after`는 `- 012_login_id_lock.sql을 적용하지 않았어요.`로 알려 줌(임시 DB에서 확인).

### 시험 (임시 PostgreSQL 19, 127.0.0.1:55472, trust, 저장소 밖 `%TEMP%\wisync012`, 끝난 뒤 끄고 지움)

- `check_postgres_012` `모두 통과: 52개`. 핵심 줄(012 전): `012 전 결과: 기다림=False, 뒤에 온 쪽 오류=None`, `012 전 로그인 칸 "Admin7"로 찾히는 계정 수: 2`, 그 상태의 `migrate` → `사원 번호와 같은 관리자 ID가 있어 아무것도 바꾸지 않았습니다: admin7. …`(구조·함수·기록 그대로). (012 뒤): `012 뒤 결과: 기다림=True, 뒤에 온 쪽 오류=UniqueViolation sqlstate=23505 "관리자 ID가 사원 번호와 같습니다."`, `012 뒤 로그인 칸 "Admin7"로 찾히는 계정 수: 1`, 관리자 ID 먼저 → `ADMIN8` 거부, 앞이 취소하면 성공, 사원 번호 고치기 양방향 차단, 다른 값·관리자 ID 없는 가입은 기다리지 않음, 가입·앞자리 0·미등록·이미 가입·퇴사자, 012 되돌리기(함수 정의 전문 = 011 DB)·재적용, origin/develop(`096cb79`) 백엔드 사본: `store.prepare OK wisync_app 12 012_login_id_lock.sql []`(두 번), `check_db.py after` `표, 칼럼, 권한이 모두 있어요. 서버를 켜도 돼요.`
- 기존 시험: `check_postgres_004` 110개, `008` 42개, `009` 49개, `010` 48개, `011` 50개(백엔드 사본 포함, `store.prepare OK wisync_app 12 012_login_id_lock.sql []`) 모두 통과. 004·008·009·010은 고치지 않아도 통과.
- 백엔드 사본은 저장소 `.venv`(psycopg 3.3.10) + 저장소 밖 최소 `psycopg_pool` 대체 모듈로 실행(설치 없음, 작업 폴더의 백엔드는 켜지 않음).

### ⑤ 옛 010 복구(매뉴얼 3.6) 다시 확인 — 지금 코드(011·012 포함)

- `d31f5b7`의 백엔드(`store.prepare`, 소유자 주소 있음)로 옛 010 DB 두 개를 만듦(`010_drop_watches_and_embeddings.sql|518430cd…`). 지금 코드로 켜면 소유자 주소 있음 → `적용된 마이그레이션 파일이 변경되었거나 누락되었습니다.`, 없음 → `video_watches의 watched_at 칼럼이 없어요. (008)`와 **`wisync_server.video_views의 watched_at에 예전 값이 남아 있어요. (tables.sql)`**.
- 2번(PowerShell 7, `cmd /c`): `size=4292`, `45,45,32`, `BEGIN` … `DELETE 1`, `COMMIT`.
- 3-가: 켜기 두 번 `[]`, 기록 `009, 010_drop_step_embeddings, 011, 012`, `check_db.py after` 통과. 3-나: 그냥 켜면 `video_views` 줄로 멈춤 → `check_db.py after` `문제가 4개 있어요.`(010·011·012 미적용 + `video_views`) → `migrate` `처리 완료` → 권한 세 개 → `tables.sql` → `check_db.py after` 통과 → 소유자 주소 없이 켜기 통과, 4번·3.8절 확인 SQL 예상대로, 넣어 둔 가짜 사원·관리자 ID 그대로.
- 결과: 1~4번 순서는 011·012가 끼어도 맞음. 고친 문구: 3-나의 "켜지기는 하지만"을 "develop `tables.sql`을 실행한 DB는 켜지고, `d31f5b7` 백엔드로 켠 DB는 `video_views` 줄로 멈춤"으로, 3-가·3-나에 011·012, `check_db.py after`의 누락 줄 세 개, 머리말에 `video_views` 줄, 4번에 3.8절 확인 안내, 이번 확인 기록.

### 검토와 반영 (1회)

1. 설계 원칙(표·PK·FK·UQ 변경 없음, 기본 기능만), 회원가입 규칙(사원 번호 가입·미등록·이미 가입·퇴사자·앞자리 0·새 가입은 member·관리자 권한은 가입으로 못 얻음, 012 시험으로 다시 확인), SQL과 문서 일치(잠금 키, 오류 문구, 되돌리기 예상 결과는 psql 실행 원문으로 적음), 매뉴얼 12장의 대기 확인 SQL(`wait_event = 'advisory'`)을 임시 DB에서 실행해 `Lock|advisory` 한 줄 확인, 백엔드 사본 없이 돌린 `check_postgres_012` 개수(47개) 확인, 비밀 정보·실제 사원 정보 검색(가짜 `FakePassw0rd34`뿐), 001~011 마이그레이션 파일 바뀌지 않음, 저장소 안 캐시 없음 → 고칠 것 없음, 종료.

### 확인 필요

- 다른 팀원 담당(백엔드): 012로 새로 잡을 오류는 없음. 가입 경합·단건 등록은 레드팀 워커 담당. 3차 N2(번호 고치기 ↔ 가입)는 012로 풀리지 않음(백엔드 수정 필요, 3차 보고서).
- 이미 겹친 값이 있을 때 012가 멈추는 정책(옛 초안 그대로). 멈추지 않고 적용만 하는 쪽을 원하면 owner 결정 필요.
- 팀원·운영 DB에 겹친 값이 있는지는 확인하지 않음(접속 금지 범위).
- 40P01 교착은 시험하지 않음.

## 2026-12-28 — 011: 장면 주의사항 칸 `video_scenes.caution`

상태: **커밋 전**(작업 폴더, DB 브랜치). develop에 들어가지 않았음. owner 요청(Home 채팅 "주의사항 칸 추가, 이제 시작해 주세요"). 시작 때 로컬 = origin/DB = `6d07ab1`(ff 할 것 없음). 기준 코드: origin/develop `a567e57`(전환하지 않고 `git show`·`git grep`으로 읽음).

### 먼저 한 일: 멈춘 로그인 잠금 초안 치우기 (번호 충돌)

- owner가 멈춘 "사원 번호·관리자 ID 동시 등록 막기" 초안(`011_login_id_lock.sql`, `postgresql_011_down.sql`, `check_postgres_011.py`, 고친 `check_postgres_010.py`)을 저장소 밖 `%LOCALAPPDATA%\shinji-s-backup\login-lock-draft-20261228-154004`에 원래 상대 경로대로 복사하고 `check_postgres_010.diff`를 저장. 네 파일 SHA-256이 원본과 같음을 확인한 뒤 미추적 세 파일을 지우고 `check_postgres_010.py`는 `git restore`. 백업 폴더 `README.txt`: 나중에 012로 다시 씀. `drafts/`는 건드리지 않음.

### 변경

- `migrations/postgresql/011_video_scene_caution.sql`(새 파일): `ALTER TABLE wisync.video_scenes ADD COLUMN caution text NOT NULL DEFAULT ''`. 예전 장면은 빈 글. CHECK 없음(같은 표의 `caption`도 NOT NULL만, 길이는 백엔드 `llm.py:34`·화면 `edit.js:187`이 4000자로 막음, 빈 글 = 주의사항 없음). GRANT 없음: 앱 역할의 `video_scenes` 권한이 표 단위라 새 칼럼도 포함(`grants/app.sql` 변경 없음).
- `rollback/postgresql_011_down.sql`(새 파일): 칼럼과 011 기록을 지움. 012 이상이 남아 있거나, 표를 잠근 뒤 센 **빈 글이 아닌 주의사항이 하나라도 있으면** 아무것도 지우지 않고 멈춤(007·008·009 되돌리기처럼 데이터 보호. 안전 주의사항은 다시 만들 수 없는 업무 내용).
- `tests/check_postgres_011.py`(새 파일): 아래 시험.
- `tests/check_postgres_010.py`: `migrate` 뒤 010 다음 번호를 높은 번호부터 되돌리는 `migrate_to_010`을 더함(백업한 초안의 고침과 같은 내용). 그대로 두면 011까지 적용돼 `010 적용 기록, 001~010 열 줄`에서 실패함(커밋된 판으로 확인).
- `docs/manual/README.md`: 011 기준. 1장, 2.2.1, 3.1(권한·11줄·"011이 하는 일"), 3.2(되돌리기 표·주의·순서 011 → 010 → 009 → 008), 3.3(시험 실행·개수·내용, 앱 계정 접속 조건, 백엔드 사본 시험), 3.7(새 번호는 012부터), **3.8(새 절: 모두 같은 날 develop 받기 공지, 운영 DB 반영, 확인 SQL)**, 5.1 칼럼 표, 6장 대응표(단계 `caution` → 장면 `caution`, 화면 이름 미정), 9장 표, **9.7(새 절: 칼럼, CHECK 없는 이유, 백엔드가 쓸 SQL, 남은 일)**, 9.6(`NEEDED`에 없음), 12장 오류 세 줄.
- `README.md`: 001~011, 상태(011 커밋 전), 파일 목록, 트리, 규칙(다음은 012, 초안은 012로), 되돌리기·권한 설명.
- `docs/design-draft.md`: 0장 18번 결정, `video_scenes` 칼럼 표에 `caution`.

### 시험 (임시 PostgreSQL 19, 127.0.0.1:55471, trust, 저장소 밖 `%TEMP%\wisync011_pg`, 끝난 뒤 끄고 지움)

- `check_postgres_011` `모두 통과: 50개`: 001~010 + 가짜 장면 → `postgres.migrate`로 011(예전 장면 `''`, 다른 값 그대로, 구조 = 010 + 칼럼과 그 NOT NULL 제약), NULL 차단, 앱 역할을 나중에 만들고 `grants/app.sql`, 앱 계정 `wisync_app`(LOGIN)으로 직접 접속해 SELECT·INSERT(지금 백엔드 SQL은 빈 글, 새 SQL은 값)·UPDATE·NULL 차단, 되돌리기 머리 검사(012, 주의사항 1개, 010 되돌리기 차단), 비운 뒤 되돌리기 = 010 구조, 재적용, 011 없는 코드의 `migrate` 멈춤, 011 → 008 되돌리기와 다시 적용. origin/develop(`a567e57`) 백엔드 사본(임시 폴더, `git archive` + 이 `database/`, 자료 폴더도 임시)의 `store.prepare`가 010 상태 DB를 011까지 올림: `store.prepare OK wisync_app 11 011_video_scene_caution.sql []`(두 번), `check_db.py after` `표, 칼럼, 권한이 모두 있어요. 서버를 켜도 돼요.` 백엔드 사본은 `psycopg_pool`이 있는 기존 파이썬(저장소 밖)으로 실행(설치 없음).
- 기존 시험: `check_postgres_004` 110개, `check_postgres_008` 42개, `check_postgres_009` 49개, `check_postgres_010` 48개 모두 통과.
- PostgreSQL 18부터 NOT NULL도 `pg_constraint`에 이름 있는 제약(`video_scenes_caution_not_null`)으로 남아 구조 비교에 넣음.

### 검토와 반영 (3회)

1. 매뉴얼 3.3의 백엔드 사본 없이 돌린 개수(44 → 실제 45), 1장 "더했습니다" → "더합니다(develop 전)", 2.2.1 `001~011`, 3.3의 009 시험 설명(되돌리는 번호 010·011), 3.8의 `check_db` 문구 근거 표기를 고침.
2. `check_postgres_011.py`의 쓰지 않는 import 하나를 지움.
3. 다섯 시험 다시 실행(011 50개, 004 110개, 008 42개, 009 49개, 010 48개 통과). 설계 원칙(PK·FK·UQ 표시, TIMESTAMPTZ 무관, 기본 기능만), 문서와 SQL 일치, 가짜 값만 씀, 비밀 정보 없음 확인. 더 고칠 것 없음 → 종료.

### 확인 필요 (다른 팀원 담당)

- 백엔드: 장면 저장(`courses.py:110`)에 `caution`을 넣고 화면에 주는 장면(`body_of`)에 더하기, `check_db.py`의 `NEEDED`에 `('wisync', 'video_scenes', 'caution', '011')` 더하기.
- 화면: 학습(`live-course.js:69`)·미리보기(`preview.js:19`)에서 장면 주의사항을 보여 줄지와 이름. 지금은 장면 제목·작업 내용만 보여 줌.
- 예전 장면을 승인 내용의 `caution`으로 다시 채울지(owner: 빈 글로 남아도 됨).

## 2026-12-28 — 매뉴얼 보완: 옛 010 복구의 운영 분기, 행 수 비교 표 8개, 시청 완료 예외, 오프라인 문구

상태: 커밋(DB 브랜치). owner 결정(item 46, "매뉴얼 보완 고치고 커밋하고 푸시해줘"). 4차 검토(N8, N9, N10, K5, K6)를 반영. 시작 때 로컬 `65ff28a` → origin/DB `388f318`로 ff만(파일 차이 없음). 기준 코드: origin/develop `a567e57`(`back-end/`는 `c64a7d8`과 같음).

### 변경 (모두 `docs/manual/README.md`)

- 3.6 "옛 010이 적용된 DB"(N8): 1번 확인 SQL에 `sha256`을 더하고 옛 010(`518430cd…`)과 지금 010(`dfff28a0…`)의 체크섬을 적음. 운영 DB는 1번 전에 서버 멈춤·백업. 3번을 둘로 나눔: 3-가 소유자 접속 주소(`WISYNC_MIGRATION_DATABASE_URL`)가 있는 개발·시험 PC는 서버를 켜면 적용, 3-나 비워 둔 운영 DB는 서버를 켜도 010이 적용되지 않으므로(`store.py` 54~55줄, `check_db.not_ready`는 기록을 보지 않음) `migrate` → 권한 파일 → `tables.sql` → `check_db.py after` → 기동. 4번 확인 SQL과 예상 결과를 새로 둠. 머리말에 소유자 주소가 없을 때 옛 010 DB로 켜면 나오는 문구(`… video_watches의 watched_at 칼럼이 없어요. (008)`)를 더함(임시 DB에서 확인).
- 11.1의 3번(N9, K5): 행 수를 세는 표를 3개에서 8개로(`employees`, `user_accounts`, `manuals`, `wisync_server.manual_work`, `generations`, `quiz_questions`, `content_results`, `video_watches`). psql 종료 코드와 줄 수(8) 확인을 더함. `video_watches`가 없을 때 008 전 DB와 옛 010 DB를 `schema_migrations`(이름·체크섬)로 구분하게 함. 한계(행 수만 비교, 내용 차이와 8개 밖 표는 못 잡음)를 적음.
- 11.2의 5번(K5): 같은 8개 표 명령, 종료 코드 확인, 실패하면 빈 파일과 `Compare-Object` null 오류가 난다는 안내.
- 9.4 "끝까지 봤다고 인정하는 조건"(N10): 이미 끝까지 본 경우(seen과 무관하게 다시 받음, 위치 제한 없음), 영상 길이가 NULL이거나 약 2.1초 이하이면 바로 인정, 관리자 계정은 기록하지 않음을 `courses.py` 줄 번호와 함께 적음. "보기 시작한 곳"을 "보기 시작할 때 저장돼 있던 `seen_seconds`"로 바로잡음.
- 12장: 서버를 켤 때 `… video_watches의 watched_at 칼럼이 없어요. (008)` 줄을 더함(옛 010 또는 008 전, 3.6·3.7절로 안내).
- 2.1·2.2(K6): "인터넷에서 받으려다 실패"를 "pip 설정이 없으면"으로 한정. `--only-binary=:all:` 선택(미검증), 백엔드·AI 목록의 `pdfplumber` 범위는 한 번에 넘기면 pip가 교집합을 고름, 자료 폴더 `.env`에 `PIP_NO_INDEX`·`PIP_FIND_LINKS`를 적는 방법(코드 읽기, 미검증). AI 폐쇄망 준비는 "다른 팀원 담당, 확인 필요"로.

### 바꾸지 않은 것

- 마이그레이션·되돌리기·권한·시험 파일, `drafts/`, 011 초안(미커밋, owner가 중지시킨 작업).
- `back-end/`(`start.py`의 wheelhouse 옵션, installed.txt 검사)는 다른 팀원 담당이라 매뉴얼에만 적음.

### 시험 (임시 PostgreSQL 19, 127.0.0.1:55499, trust, 저장소 밖 임시 폴더, 끝난 뒤 끄고 지움)

- 매뉴얼에서 명령 줄을 그대로 뽑아 포트·폴더만 바꿔 실행. 8개 표 행 수: 백업 `psql 종료 코드: 0`, 줄 수 8, 복원 뒤 `Compare-Object` 출력 없음. `--schema-only` 복원은 16줄 차이로 잡음. `wisync_server` 없는 DB는 rc 1, 빈 파일, `Compare-Object`의 `DifferenceObject … null` 오류.
- 옛 010 DB(`d31f5b7`의 `migrate`): 행 수 명령 `relation "wisync.video_watches" does not exist`(rc 1), `schema_migrations`에 `010_drop_watches_and_embeddings.sql|518430cd…`. 3.6 1·2번 그대로 → `size=4292`, `DELETE 1`, `COMMIT`. 3-나: 소유자 주소 없이 서버 점검 통과·기록 `009`까지 → `check_db.py after` `- 010_drop_step_embeddings.sql을 적용하지 않았어요.`(rc 1) → `migrate` `처리 완료` → 권한 세 개 `BEGIN`…`COMMIT` → `tables.sql` rc 0 → `check_db.py after` `표, 칼럼, 권한이 모두 있어요. 서버를 켜도 돼요.` → 4번 SQL 예상 결과와 같음.
- 미검증: `--only-binary=:all:` 내려받기, `.env`의 pip 값, `start.py`로 처음 켜는 전체 과정(설치가 필요해 하지 않음).

## 2026-12-28 — 매뉴얼: 옛 010 복구 명령(UTF-16 문제), 010 병합 상태, 시청 완료 판단 설명

상태: 커밋 전(작업 폴더). owner 요청(Home 채팅) 1·2번. 시작 때 로컬 = origin/DB = `dda6aa5`(따라갈 것 없음). 기준 코드: origin/QA `45a32d8`(origin/develop `c64a7d8`를 포함하고, `back-end/courses.py`는 둘이 같음). 전환하지 않고 `git show`로 읽음.

### 변경

- 매뉴얼 3.6 "옛 010이 적용된 DB" 2번: `git show … > $env:TEMP\old_010_down.sql`을 `cmd /c "git show d31f5b7:database/rollback/postgresql_010_down.sql > %TEMP%\old_010_down.sql"`로 바꿈. Windows PowerShell 5.1의 `>`는 UTF-16(앞에 `FF FE`)으로 저장해 psql이 `invalid byte sequence for encoding "UTF8": 0xff`로 멈춤. psql 앞에 `$env:PGCLIENTENCODING = 'UTF8'`을 더함(파일 안 한글 문구 때문에 한국어 코드 페이지 949 PC에서 UHC로 읽어 멈추는 것을 막음). 이유 설명, 파일 크기(4,292바이트), 예상 결과(실제 출력 순서대로)를 적음.
- 매뉴얼 3.6 "모두 같은 날 받기": 010이 develop(PR #61, `c66f592`)과 QA(PR #67)에 들어갔다고 고침.
- 매뉴얼 9.4: `opened_at` 줄의 "백엔드는 연 지 얼마 안 된 요청을 거르는 데 씀"을 지움. 새 단락 "끝까지 봤다고 인정하는 조건": 백엔드는 `seen_seconds`로 판단(`position`에서 흐른 시간 × 2배속 + 2초까지로 줄임, 60초 넘게 소식이 없으면 그 사이는 치지 않음, `watched`에서 영상 길이 95% − 2초 이상일 때만 `watched_at`). 줄 번호는 origin/QA `back-end/courses.py` 기준.
- 매뉴얼 12장: 두 오류 문구(UTF-16의 `0xff`, UHC의 `has no equivalent`)와 해결을 더함.
- `README.md` 10줄: 010 "develop 병합 전"을 "커밋(`c66f592`)되어 develop에 병합(PR #61), QA에도 들어감(PR #67)"으로 고침.

### 바꾸지 않은 것

- 아래 옛 항목들의 "develop 병합 전" 문구(그때 기록).
- (같은 날 추가) PR 번호 고침: 010이 develop에 들어간 PR은 #66이 아니라 **#61**(병합 커밋 `b2ddc38`)입니다. 위 두 줄과 `README.md` 10줄, 매뉴얼 3.6을 고쳤습니다. #66은 나중의 DB → develop 병합입니다.
- (같은 날 추가, owner 결정) 옛 010 문구 고침: 옛 010 커밋 `d31f5b7`은 새 010 커밋과 함께 PR #61로 develop에 들어가 **develop 커밋 기록에는 있지만**, 병합 결과(`b2ddc38`)와 그 뒤 develop에는 옛 010 파일이 없고 새 010만 있습니다. 예전의 "develop에 들어가지 않음/미병합" 문구를 이 뜻으로 고쳤습니다(매뉴얼 3.6, `README.md` 18줄, `design-draft.md` 17번).
- 매뉴얼의 다른 `psql -f` 명령(3.1의 권한 파일, 3.2의 되돌리기 파일 등): 저장소의 파일을 바로 읽으므로 UTF-16 문제는 없음. 다만 한글 문구가 든 파일이라 코드 페이지 949 PC에서 UHC 문제가 날 수 있음 — **확인 필요**(이번에는 고치지 않음, 12장에 해결만 적음).
- 마이그레이션·되돌리기·권한·시험 파일, `drafts/`.

### 시험 (임시 PostgreSQL 19, 127.0.0.1:55611, trust, 저장소 밖 임시 폴더, 끝난 뒤 끄고 지움)

- 바이트 비교(`git cat-file blob`이 원본, 4,292바이트): Windows PowerShell 5.1.19041의 옛 방식 → 7,326바이트, 앞 `ff fe 2d 00`(UTF-16). 5.1과 PowerShell 7.7.1의 `cmd /c` 방식 → 4,292바이트, SHA-256이 원본과 같음, 앞 `2d 2d 20`(BOM 없음). PowerShell 7의 옛 방식도 원본과 같았음.
- 옛 방식 파일을 psql -f → `ERROR:  invalid byte sequence for encoding "UTF8": 0xff`, rc=3.
- `PGCLIENTENCODING=UHC`로 새 파일을 psql -f → `ERROR:  character with byte sequence 0xec 0x9d in encoding "UHC" has no equivalent in encoding "UTF8"`, rc=3. `UTF8`이면 문구가 바르게 나옴. (이 PC는 시스템 코드 페이지가 65001이라 기본값으로도 UTF8이었음.)
- 매뉴얼 절차 전체(5.1, 7 각각, 새 DB에서): `d31f5b7`의 `migrate`로 옛 010 상태(`010_drop_watches_and_embeddings.sql`, `video_watches` 없음) → 지금 코드 `migrate`는 `적용된 마이그레이션 파일이 변경되었거나 누락되었습니다.` → 매뉴얼의 세 줄을 그대로 실행: `BEGIN` … `DO`, `CREATE TABLE`, `CREATE INDEX`, `CREATE TABLE`, `DO`, `DELETE 1`, `COMMIT`, rc=0 → 지금 코드 `migrate` `처리 완료` → 010 기록 `010_drop_step_embeddings.sql`, `video_watches` 있음, `step_embeddings` 없음.
- 미검증: 임시 폴더 경로에 띄어쓰기가 있을 때(매뉴얼에 다른 폴더를 쓰라고만 적음).

### 검토

- 1회: 매뉴얼 9.4의 "흐른 시간 × 2배속" 문구가 시작 위치를 빠뜨려 "이번에 보기 시작한 곳 + 흐른 시간 × 2 + 2초"로 고침. 임시 폴더 경로의 띄어쓰기 안내를 더함. 작업 범위(database/ 안), 비밀 정보가 없는지 확인.
- 2회: 문제 없음. 끝.

## 2026-12-28 — 매뉴얼: 복구 때 행 수 비교, 인터넷 없는 서버의 패키지 준비(백엔드·AI 포함), 시험 설명 문구

상태: 커밋 전(작업 폴더). owner 요청(Home 채팅) 1·2·3번. 시작 전 `git merge --ff-only origin/DB`(`0145f18` → `68a4cc7`, database/ 차이 없음, back-end·front-end만 바뀜). 백엔드·AI 기준은 `origin/develop` `c64a7d8`(작업 폴더의 back-end/·ai/requirements.txt와 같음).

### 변경

- 매뉴얼 11.1: 새 3번 — 백업 직전에 `wisync.manuals`, `wisync_server.manual_work`(백엔드 담당 표로 표시), `wisync.video_watches`의 행 수를 `row_counts.txt`에 적음(`psql -X -At … -o`). 표가 없는 DB(백엔드를 켜지 않음, 008 전)와 권한 오류 때 할 일. 뒤 번호를 하나씩 밀었습니다(4~8번).
- 매뉴얼 11.2의 5번: 표 수만으로는 빈 복구를 못 잡는다는 점, 같은 명령을 `wisync_restore`에 실행해 `Compare-Object`로 비교(같으면 출력 없음), 다르면 6번(넘기기)으로 가지 않고 원인 확인 → 복원용 DB를 지우고 3번부터 다시 → 그래도 다르면 멈추고 알림. 11장 끝에 시험 기록.
- 매뉴얼 2.1: 세 목록(`database`, `back-end`, `ai`의 `requirements.txt`)을 한 번의 `pip download … -d wheelhouse`로 받기(전이 의존성 포함), 서버와 같은 OS·Python 버전(3.12~3.14)에서 받기, 목록별 담당 표, AI 준비물(Ollama와 모델 두 개, `ai/README.md` 기준, 옮기는 방법은 확인 필요).
- 매뉴얼 2.2: DB 도구 설치(`--no-index --find-links`), 백엔드·AI 패키지 설치 형식, **`back-end/start.py` 27~39줄이 인터넷에서 설치하는 한계**(미리 설치해도 자기 `venv`에 다시 설치하려다 실패), 백엔드 담당과 맞출 일(다른 팀원 담당, 확인 필요), 임시 방법 후보 `PIP_NO_INDEX`·`PIP_FIND_LINKS`(미검증). 역할 만들기는 3번 → 5번(11.2의 3번 참조도 고침).
- 매뉴얼 3.3과 `tests/check_postgres_004.py` 456줄: 시험 설명만 고침. 지금 백엔드(`back-end/courses.py` 65줄 `generate`)는 `manual_revision`을 넣으므로 "지금 백엔드처럼 … 없이 생성" → "`manual_revision`을 빼고 생성하면 기본값 0 (지금 백엔드는 값을 넣음)". 시험 동작은 그대로입니다.

### 바꾸지 않은 것

- 마이그레이션·되돌리기·권한 파일, 다른 시험 파일, `drafts/`. 아래 옛 항목의 "지금 백엔드처럼 `manual_revision` 없이" 문구는 그때 기록이라 그대로 둡니다.
- `back-end/start.py`(다른 팀원 담당, 보고로 제안만).

### 시험 (임시 PostgreSQL 19, 127.0.0.1:55497, trust, 저장소 밖 임시 폴더, 끝난 뒤 끄고 지움)

- 행 수 비교: 001~010 + `back-end/tables.sql` + 가짜 데이터(매뉴얼 3, `manual_work` 3, 시청 5). 11.1의 3번 → `pg_dump` → 새 DB에 `pg_restore`(rc=0) → 11.2의 5번: `wisync.manuals|3`, `wisync_server.manual_work|3`, `wisync.video_watches|5`가 같고 `Compare-Object` 출력 없음. `--schema-only`로 복원한 빈 DB는 표 수가 같았지만(`wisync|23`, `wisync_server|3`) `Compare-Object`가 여섯 줄을 출력. `wisync_server`가 없는 DB는 `relation "wisync_server.manual_work" does not exist`, 그 부분을 뺀 명령은 성공.
- `check_postgres_004`: `모두 통과: 110개`(고친 이름 `[통과] 007: manual_revision을 빼고 생성하면 기본값 0 …`).
- pip: **미검증**(설치·내려받기 안 함). `pip download --help`로 `-r`, `-d`, `--no-index`, `--find-links` 확인. `PIP_NO_INDEX=1`, `PIP_FIND_LINKS=<빈 폴더>`로 `pip install --dry-run -r back-end/requirements.txt -r ai/requirements.txt` → `Looking in links: <빈 폴더>`, `No matching distribution found for fastapi<1,>=0.115`(인터넷 안 씀, 설치 없음).

## 2026-12-28 — 010 고치기: 임베딩 표만 지우기(`step_embeddings`), `video_watches`는 유지

상태: DB 브랜치에 새 커밋(develop 병합 전, 옛 010 커밋 `d31f5b7`은 고치지 않고 그 위에 쌓음). owner 결정(원문, 'DB 정리' 일): "푸시된 010을 어떻게 고칠까요? → 임베딩 표만 지우게 고치기". 이유: origin/develop `9ccbbaa`(PR #60)부터 백엔드가 `wisync.video_watches`(008)에 시청 기록과 이어 볼 위치를 씁니다. 010은 develop에 들어가지 않았으므로 owner 승인으로 고쳤습니다(이미 적용·커밋된 001~009는 그대로). 시험 기준 백엔드는 `9ccbbaa`입니다.

### 변경

- `migrations/postgresql/010_drop_watches_and_embeddings.sql` → `010_drop_step_embeddings.sql`(이름 바꿈, `git mv`): `wisync.step_embeddings`(009)만 잠그고 행을 센 뒤, 비어 있으면 지웁니다. 행이 있으면 아무것도 바꾸지 않고 `단계 임베딩(wisync.step_embeddings)에 N줄이 남아 있어 …`로 멈춥니다. 표가 없으면(손으로 지운 DB) 멈춥니다. GRANT 없음.
- `rollback/postgresql_010_down.sql`: `step_embeddings`만 009의 `CREATE TABLE` 글자 그대로 다시 만들고, 앱 역할이 있으면 009와 같은 권한(SELECT, INSERT, UPDATE(text_hash, model_digest, embedding))을 줍니다. 머리 검사(advisory lock, 010 적용 여부, 더 높은 번호, 표가 이미 있음)는 그대로입니다.
- `migrations/postgresql/grants/app.sql`: 주석만 고침(008 블록 앞의 "010이 지움" 주석을 빼고, 009 블록 앞에만 남김). GRANT 문장은 그대로입니다.
- `tests/check_postgres_010.py`: 임베딩 표만 지우는 시험으로 다시 씀(48개). `9ccbbaa` `back-end/courses.py`의 시청 SQL 네 개를 그대로 복사해 010 뒤 DB에서 앱 역할로 실행합니다. 옛 010 기록이 있는 DB에서 `migrate`가 멈추는 것도 봅니다.
- 문서(매뉴얼): 1장, 2.2.1, 3.1(010이 하는 일, 10줄), 3.2(010 되돌리기, **007·008·009 되돌리기는 빈 표일 때만** 가능하고 백엔드를 쓴 DB는 008 되돌리기가 보통 멈춘다는 점, 전체 복구는 백업 뒤 변경을 잃는다는 점), 3.3(시험 넷), 새 3.6절(임베딩 행이 있을 때, 모두 같은 날 받기, **옛 010이 적용된 DB 복구**), 새 3.7절(공유·운영 DB 반영 순서: 쓰기 중지 → 백업 → 한 버전으로 migrate → grants → tables.sql → 기동 검사, 적용한 마이그레이션은 고치지 않고 새 번호), 5장·5.1(`step_embeddings` 뺌), 6장(`video_watches`를 백엔드·화면이 씀, 이어 보기), 9.3(`video_views` → `video_watches` 옮김 끝, `wisync_server.step_embeddings` 행, 결정), 9.4(지금 백엔드 SQL 기준으로 새로 씀, 옛 제안·옮기기 SQL 삭제, `clean_old`의 CASCADE), 9.5(`wisync_server.step_embeddings` 기준으로 새로 씀), 새 9.6절(`check_db`가 보는 범위), 11장(전체 복구 때 잃는 것), 12장(옛 010 안내, 010 오류 문구 셋, 되돌리기 번호 범위, 시청 옮기기 오류를 백엔드 켤 때로).
- `README.md`: 001~010, 상태(008·009는 `d62269f`·PR #57), 백엔드 관계(`9ccbbaa`), 파일 구조, 테이블 트리, 다음 번호 011, 반영 순서.
- `docs/design-draft.md`: 결정 17번, 4·13·16번 표시, PR #60 확인.
- 아래 옛 010 항목은 이 항목으로 **대체**되었습니다(기록으로 남김).

### 바꾸지 않은 것

- 001~009, `grants/exchange.sql`, `grants/directory_004.sql`(`git diff` 빈 결과). `tests/check_postgres_009.py`(옛 010 커밋 그대로 맞음). `drafts/`(추적하지 않음).
- 백엔드·AI·화면 코드(`9ccbbaa` 검색: `wisync.step_embeddings`를 쓰는 곳 없음. AI `hybrid.py:55,73`, `check_db.py:32`, `tables.sql:93`은 모두 `wisync_server.step_embeddings`).
- SQLite·`sync_training.py` 정리, 새 제약·인덱스 마이그레이션(이번 범위 밖).

### 시험 (임시 PostgreSQL 19, 127.0.0.1:55493, trust, 저장소 밖 임시 폴더, 끝난 뒤 끄고 지움)

- `check_postgres_004` 110개, `check_postgres_008` 42개, `check_postgres_009` 49개, `check_postgres_010` 48개 모두 통과.
- 010 핵심 줄: `단계 임베딩(wisync.step_embeddings)에 1줄이 남아 있어 아무것도 바꾸지 않았습니다. …`, 010 없는 코드와 옛 010 기록 DB 모두 `적용된 마이그레이션 파일이 변경되었거나 누락되었습니다.`
- CLI 전체: `migrate` → 10줄(`010_drop_step_embeddings.sql`), 010 → … → 003 되돌리기 모두 성공(10 → 2줄), 다시 `migrate` → 10줄.
- `9ccbbaa` 백엔드 사본(저장소 밖, `psycopg_pool`만 저장소 밖 최소 대체 모듈): (1) 그대로 켜 001~009 DB → `store.prepare + not_ready OK`, `database/`만 이번 작업분으로 바꿔 켜기 → OK(010 적용, `video_watches` 남음, 두 번 켜도 같음), 17개 흐름(가입·로그인·업로드·승인·생성·게시·**시청 열기·위치·끝까지 본 때·본 목록**·채점·결과·예전 생성 삭제 CASCADE·`wisync_server.step_embeddings` 저장·조회·직원 관리 등) → `흐름 17개 모두 통과`. 010 DB를 `9ccbbaa` 그대로 켜기 → `DirectoryError … 변경되었거나 누락…`(모두 같은 날 받아야 하는 이유). (2) 예전 백엔드(`f2dc585`)로 만든 `video_views`에 기록을 넣은 DB → 이번 작업분으로 켜기 OK, 기록이 `video_watches`로 옮겨지고(본 곳의 끝 = 영상 길이) `video_views` 지워짐. (3) 옛 010(`d31f5b7`)으로 켠 DB → 이번 작업분·`9ccbbaa` 모두 멈춤 → `git show d31f5b7:database/rollback/postgresql_010_down.sql`을 실행(성공) → 이번 작업분으로 켜기 OK(새 010 적용, `video_watches` 있음).
- 옛 010이 적용된 DB: DB 담당이 시험한 임시 DB뿐이고 모두 지웠습니다. 팀원 PC의 내장 DB에 적용됐는지는 확인 필요(매뉴얼 3.6절).
- 미검증: 운영 DB, 실제 화면(브라우저), AI 코드 실행(Ollama 요청 없음).

### 검토 의견(레드팀) 확인

- 맞음: 매뉴얼의 옛 `video_views` 설명(9.3·9.4·6장)이 지금 구조와 다름 → 고침. `store.py:46-54`가 `migrate`를 커밋한 뒤 권한 파일·`tables.sql`을 하나씩 실행해 일부만 반영될 수 있음(`9ccbbaa`에서 확인) → 3.7절. 008·009 되돌리기는 빈 표일 때만, 전체 복구는 백업 뒤 변경을 잃음 → 3.2절·11장.
- 일부 틀림: "check_db가 칼럼 권한을 전부 무시한다" → `9ccbbaa`의 `not_ready`는 UPDATE를 `has_any_column_privilege`로 보므로 무시하지 않습니다. 다만 칼럼 **하나라도** 있으면 통과하고, `NEEDED`에 있는 표만 봅니다(9.6절). 예전(`f5314c3`)에는 표 전체 UPDATE를 봤습니다.
- 다른 팀원 담당, 확인 필요(고치지 않음): `members.py:145-167`·`roster.py:134-141`(중복 검사 뒤 이름·부서 덮어쓰기. `members.register`는 표를 잠그고 변경을 보여 준 뒤 승인 토큰으로만 적용하므로 경쟁 문제는 없고 덮어쓰기 자체만 남음), `courses.py:123-136` `clean_old`(점수 없는 예전 생성을 지울 때 그 시청 기록이 CASCADE로 사라짐, 임시 DB 흐름 13에서 확인), 사원 번호·관리자 ID 동시 등록(004의 두 트리거가 잠금 없이 SELECT로만 확인해 동시에 넣으면 같은 값이 들어갈 수 있음, 이론상, 시험하지 않음), 오프라인 설치(매뉴얼 2.1은 `database/requirements.txt`만 받음. `back-end/requirements.txt`의 fastapi, uvicorn, psycopg[pool], python-multipart, pypdfium2, pdfplumber는 빠짐).

### 검토와 반영

- 1회: 문서와 SQL 오류 문구·`9ccbbaa` 코드 대조, 남은 옛 문구(`video_views` 전환 예정, 9.4절 제안, 옮기는 순서) 검색 → 매뉴얼 9.6절의 `check_db.py` 줄 번호를 바로잡음(49~71줄 `not_ready` 등). 3.6절의 옛 010 되돌리기 예상 결과를 `d31f5b7` 파일과 대조(맞음).
- 2회: 시험 네 개 다시 실행(110·42·49·48개 모두 통과), 백엔드 사본의 010·되돌리기·`grants/app.sql`이 작업 파일과 같음(`cmp`), 001~009·`grants/exchange.sql`·`grants/directory_004.sql` 바뀌지 않음(`git diff f2dc585` 빈 결과), 비밀 정보·실제 사원 정보 없음, 저장소 안 캐시 없음 → 문제 없음, 종료.

## 2026-12-28 — (대체됨) 010 같은 뜻의 표 지우기(`video_watches`, `step_embeddings`)

상태: **대체됨** — 바로 위 항목(같은 날 owner 결정 "임베딩 표만 지우게 고치기")으로 고쳤습니다. 아래는 옛 커밋 `d31f5b7`의 기록입니다. DB 브랜치에 커밋(develop 병합 전). owner 결정(원문, 'DB 정리' 일, DB 전체 검토 M1·M2의 A): "새로 만든 시청 기록 표(wisync.video_watches)를 어떻게 할까요? → 010에서 지우기", "새로 만든 임베딩 표(wisync.step_embeddings)도 같은 010에서 지울까요? → 010에서 지우기". 시작 때 로컬 DB(`d62269f`)를 origin/DB `f2dc585`(develop → DB 병합 PR #58)로 빨리 감았습니다.

### 변경

- `migrations/postgresql/010_drop_watches_and_embeddings.sql`(새 파일): `wisync.video_watches`(008)와 `wisync.step_embeddings`(009)를 지웁니다(인덱스·제약·앱 권한도 함께). 두 표를 잠근 뒤 행을 세고, 하나라도 있으면 아무것도 바꾸지 않고 멈춥니다(안내 문구: 줄 수, 매뉴얼 11장 백업, 3.6절). 두 표 가운데 없는 것이 있으면(손으로 지운 DB) 멈춥니다. GRANT는 넣지 않았습니다(검토 M5: 010부터 앱 권한은 `grants/app.sql`에만). 008의 `position_seconds`(이어 볼 위치)·`seen_seconds` 칸도 함께 사라지며, 위치가 필요해지면 백엔드가 `wisync_server.video_views`에 칸을 더해야 함을 주석에 적었습니다(다른 팀원 담당, 확인 필요).
- `rollback/postgresql_010_down.sql`(새 파일): 다른 되돌리기와 같은 머리 검사(advisory lock, 010 적용 여부, 더 높은 번호) + 두 표가 이미 있으면 멈춤. 008·009의 `CREATE TABLE`과 인덱스를 글자 그대로 다시 실행하고, 앱 역할이 있으면 008·009와 같은 권한을 줍니다. 010 적용 기록 한 줄을 지웁니다.
- `migrations/postgresql/grants/app.sql`: 008·009 블록은 그대로 둡니다(`to_regclass` 검사로 지금은 건너뜀). 010을 되돌린 DB에서 앱 역할을 나중에 만들었을 때 권한을 다시 주려고 남긴다는 주석과, 010부터 새 표 권한은 이 파일에만 둔다는 주석을 더했습니다.
- `tests/check_postgres_009.py`: CLI `migrate`가 010까지 적용하므로, 적용 직후 009 다음 번호를 높은 번호부터 되돌려 001~009 상태에서 시험하게 했습니다(`down_to_009`). 재적용 확인은 "첫 적용 구조(010 포함)"와 비교한 뒤 다시 009로 되돌려 009 구조와 비교합니다. 시험 수 48 → 49.
- `tests/check_postgres_010.py`(새 파일, 53개): 아래 시험.
- 문서: 매뉴얼(기준 번호 010, 1장, 3.1 권한·적용 목록·"010이 하는 일", 3.2 되돌리기 표·주의·명령, 3.3 시험, 새 3.6절 "010 적용 전 확인: 지울 표에 행이 있을 때, 모두 같은 날 받기", 5장 트리·삭제 동작·5.1 칼럼 표, 6장 대응표, 9장, 9.3 표·결정, 9.4·9.5를 `wisync_server` 표 기준으로 새로 씀(옮기는 순서·옮기기 SQL 삭제), 11장, 12장 오류 해결), `README.md`, `docs/design-draft.md`(결정 17, 4·13·16번에 표시).

### 바꾸지 않은 것

- 001~009, `grants/exchange.sql`, `grants/directory_004.sql`(한 글자도 고치지 않음, `git diff` 빈 결과). `drafts/`(추적하지 않음, 그대로).
- 백엔드·AI·화면 코드: 고칠 곳 없음(두 표를 쓰는 코드가 없음, origin/develop 검색).
- 다른 문서 정리(EMPLOYEE_DIRECTORY의 옛 번호 등, 검토 M6·I6)는 이번에 하지 않았습니다.

### 시험 (임시 PostgreSQL 19, 127.0.0.1:55493, trust, 저장소 밖 임시 폴더, 끝난 뒤 끄고 지움)

- `check_postgres_004` 110개, `check_postgres_008` 42개, `check_postgres_009` 49개, `check_postgres_010` 53개 모두 통과.
- 010 핵심 줄: `메시지(두 표 모두): 지울 표에 행이 남아 있어 아무것도 바꾸지 않았습니다(시청 기록 video_watches 1줄, 단계 임베딩 step_embeddings 1줄). …`, `[통과] 되돌린 구조 = 009까지 적용한 구조(칼럼·기본값·제약·FK 삭제 동작·인덱스)`, `[통과] 칼럼 순서·자료형(numeric(8,2), real[])·NOT NULL·표 권한(relacl)이 009 DB와 같음`, `[통과] 010 없는 코드의 migrate가 멈춤`.
- CLI 전체: `migrate` → 10줄, 010 → 009 → … → 003 되돌리기 모두 성공(기록 9 → … → 2줄), 다시 `migrate` → 10줄.
- origin/develop(`f5314c3`) 사본(저장소 밖, `psycopg_pool`만 저장소 밖 최소 대체 모듈)의 `store.prepare`: develop 그대로 켜 001~009 팀원 DB를 만든 뒤 `database/`만 010이 든 것으로 바꿔 켜기 → `store.prepare + not_ready OK … 009 010 {'w': None, 'e': None}`(두 번 켜도 같음). 이어서 develop 백엔드의 SQL을 그대로 옮긴 17개 흐름(앱 로그인 `wisync_app`, `store.tx`·`store.directory` 경유: 가입, 로그인·세션, 비밀번호 변경, 업로드, 내용 확인 승인, 생성, 저장, 미리보기, 게시, 시청(`wisync_server.video_views`), 채점, 결과, 예전 생성 삭제 CASCADE, 임베딩 저장·조회(`wisync_server.step_embeddings`), 직원 정지·해제·초기화·퇴사·퇴사 취소, 직원 목록·처리 기록, 생성 실패·매뉴얼 소프트 삭제) → `흐름 17개 모두 통과`.
- 010이 적용된 DB를 develop(010 없음)으로 켜기 → `멈춤: DirectoryError: 적용된 마이그레이션 파일이 변경되었거나 누락되었습니다.`(알려진 일, 매뉴얼 3.6절·12장에 적음).
- 미검증: 운영 DB, 실제 화면(브라우저), AI 코드 실행(Ollama 요청 없음, AI SQL은 문자열만 옮겨 시험).

### 검토와 반영

- 1회: 문서와 SQL 대조, 남은 옛 문구 검색 → 매뉴얼 2.2.1의 "001~009"와 임베딩 위치 문구, 9.3·9.5의 `wisync_server.step_embeddings` CHECK 설명(`step_no > 0` 빠짐)을 고침.
- 2회: 고친 파일로 시험 네 개 다시 실행(모두 통과), 001~009·`grants/exchange.sql`·`grants/directory_004.sql` 바뀌지 않음, 비밀 정보·실제 사원 정보 없음(가짜 값만), 저장소 안 캐시 없음 확인 → 문제 없음, 종료.

## 2026-12-28 — 008·009 검토 반영(문구 바로잡기, 임베딩 DELETE 권한 빼기)

상태: 이 묶음과 함께 커밋. owner 결정(원문): "추천안대로 고치고 다시 시험해줘"(문구 두 곳을 바로잡고, 앱의 임베딩 삭제 권한은 뺀다). 008·009는 원격 어느 브랜치에도 없음을 `git fetch`로 확인한 뒤 고쳤습니다. 로컬 DB는 origin/DB `e4f6a2c`로 빨리 감았습니다(들어온 변경은 develop과 같고 `database/` 밖만 바뀜).

### 변경

- `migrations/postgresql/009_step_embeddings.sql`(미커밋이라 고침): 앱 역할 권한에서 DELETE를 뺌(SELECT·INSERT·UPDATE(text_hash, model_digest, embedding)만). AI 코드가 지우지 않고, 매뉴얼을 지우면 FK CASCADE로 함께 지워지기 때문. 머리말을 사실대로 고침: hybrid.py와 tables.sql의 `wisync_server.step_embeddings`는 이미 develop에 있음(PR #52). `model_digest`의 "확인 필요"를 닫음(로컬 Ollama `/api/tags`의 digest는 소문자 16진수 64자, CHECK `^(sha256:)?[0-9a-f]{64}$`가 받음). "저장이 실패하면 키워드 검색으로 돌아감"을 실제 동작으로 고침(CHECK 위반이면 `rank()`가 psycopg 오류를 잡지 않아 질문 요청 전체가 오류).
- `migrations/postgresql/008_video_watches.sql`(미커밋이라 고침): 근거 줄의 "이어 보기"를 고침. 화면의 "이어 보기" 버튼(`pkg.js:158`)은 퀴즈·게임으로 넘어가는 버튼이고, `position_seconds`는 지금 쓰는 화면이 없는, owner 요청으로 미리 둔 칸임을 적음. 표·제약·권한은 그대로.
- `migrations/postgresql/grants/app.sql`: `step_embeddings`의 DELETE를 뺌(009와 같은 권한).
- `tests/check_postgres_009.py`: 앱 역할 권한 기대값을 DELETE 없음으로, "줄어든 단계 지우기" 시험을 "앱 역할의 DELETE 차단(줄 그대로)"으로 바꿈. 그에 따라 되돌리기 차단 때 남는 줄 수 4 → 5.
- 매뉴얼: 3.1 권한 목록(009 DELETE 없음), 5장 칼럼 표(digest 확인됨), 6장 대응표("이어 보기" 줄을 "지금 쓰는 화면 없음"으로), 9.4 칼럼 표(`position_seconds`), 9.5(지금 상태: AI는 당분간 `wisync_server` 표를 씀, CHECK 위반 때 실제 동작, digest 확인, 새 "009의 표로 옮기는 순서": hybrid.py 표 이름·tables.sql 생성 줄·check_db `NEEDED`와 권한 검사를 **한 PR에서 함께**, AI 담당에게 전할 DELETE 제안에 "알려 주면 DB 담당이 grants/app.sql로 삭제 권한을 다시 줌"), 12장 오류 해결 줄, 3.3 시험 설명. `README.md`, `docs/design-draft.md`(결정 16)도 맞춤.

### 바꾸지 않은 것

- 앱 역할의 `wisync.manuals` DELETE 권한(추가 owner 결정 "빼기"에 따라 확인함): 백엔드·AI 코드에 앱 계정으로 매뉴얼 행을 지우는 곳은 없습니다(`back-end/manuals.py:156`의 삭제는 `wisync_server.manual_work.deleted_at`만 적음). 하지만 `back-end/check_db.py`의 `not_ready()`가 `NEEDED`의 표(`wisync.manuals` 포함)에 SELECT·INSERT·UPDATE·DELETE를 모두 요구하고 서버가 켤 때 이 점검을 합니다. 임시 PostgreSQL 19에서 `grants/app.sql` 끝에 `REVOKE DELETE ON wisync.manuals`를 붙여 시험하니 서버가 `- wisync.manuals 표를 쓸 권한이 없어요. (DELETE)`로 켜지지 않았습니다. 그래서 빼지 않았습니다. 빼려면 먼저 백엔드 담당이 `check_db.py`에서 manuals의 DELETE 요구를 빼고, 그 뒤 DB 담당이 `grants/app.sql`에 `REVOKE`를 넣습니다(다른 팀원 담당, 확인 필요). 운영 DB에는 `grants/app.sql`을 다시 실행해야 반영됩니다.

### 시험 (임시 PostgreSQL 19, 127.0.0.1:55493·55494, trust, 끝난 뒤 끄고 지움)

- `check_postgres_004` 110개, `check_postgres_008` 42개, `check_postgres_009` 48개 모두 통과. 핵심 줄: `권한: {'sel': True, 'ins': True, 'del': False, 'trunc': False, 'upd_hash': True, 'upd_digest': True, 'upd_embedding': True, 'upd_manual': False, 'upd_step': False}`, `[통과] 앱 역할의 임베딩 DELETE 차단(줄 그대로)`.
- 앱 로그인 역할로 `step_embeddings`: INSERT·ON CONFLICT DO UPDATE·SELECT 허용, DELETE와 step_no UPDATE는 `permission denied for table step_embeddings`.
- origin/develop `back-end` 사본의 `store.prepare`(psycopg_pool만 저장소 밖 가짜 모듈로 대신함): 새 DB(001~009, 두 번 켜기)와 기존 DB(develop으로 001~007 적용하고 가짜 자료·`wisync_server.video_views`·`wisync_server.step_embeddings` 줄을 넣은 뒤 고친 `database/`로 켜기) 모두 `PREPARE+not_ready OK`, `check_db.py after`는 `표, 칼럼, 권한이 모두 있어요.`

### 검토와 반영

- 1회: 매뉴얼 9.5의 옮기는 순서 3번에 "check_db `not_ready`는 표 전체의 UPDATE·DELETE를 확인하므로 칼럼 UPDATE만 있는 이 표는 권한 검사도 바꿔야 함"을 더함. README·design-draft·3.3 시험 설명의 DELETE 흔적을 고침. 앱의 매뉴얼 DELETE를 빼면 서버가 켜지지 않음을 시험으로 확인하고 빼지 않음(위).
- 2회: 문서와 SQL 대조(009 권한 = app.sql = 매뉴얼 3.1·9.5 = design-draft), 008·009 머리말, 비밀 정보 없음, 001~007 바뀌지 않음 확인 → 문제 없음, 종료.

## 2026-12-24 — 009 AI 단계 임베딩(`step_embeddings`, real[], pgvector 없음)

상태: 미커밋. owner 결정(원문): "real[]로 다시 짜기" — MSVC 설치 보류 동안 pgvector를 쓰지 않고 기본 자료형으로. 시청 기록이 008을 쓰므로 009. 근거: 재설계안 보고서 3장, AI 담당 파일(`AI-DB.zip`의 `step_embeddings.sql`, `hybrid.py`, 저장소 밖 임시 폴더에서 읽기만 하고 지움. 실행·import 안 함). 테스트용 PostgreSQL 19에서만 확인했습니다. PostgreSQL 17은 이 PC에 없어 미검증입니다.

### 추가

- `migrations/postgresql/009_step_embeddings.sql`: `wisync.step_embeddings` — PK (manual_id, step_no), FK manual_id → `manuals` CASCADE(다른 FK 없음), `step_no` 1 이상, `text_hash` `^[0-9a-f]{64}$`(hybrid.py가 `hashlib.sha256(...).hexdigest()`로 만듦), `model_digest` `^(sha256:)?[0-9a-f]{64}$`(Ollama `/api/tags`의 digest, 모양 확인 필요), `embedding real[]` CHECK(1차원, 첫 번호 1(첫 번호가 0인 목록은 0벡터 비교를 빠져나가므로), 1~4096개, NULL·NaN·Infinity·-Infinity 없음, `array_fill`로 모두 0(-0.0 포함) 거부). 인덱스는 PK만. 앱 역할이 있으면 SELECT·INSERT·DELETE·UPDATE(text_hash, model_digest, embedding). 머리말에 임시 문구 없음(시험한 내용이 최종본).
- `rollback/postgresql_009_down.sql`: 잠금, 009 적용 확인, 더 높은 번호가 있으면 멈춤, 행이 있으면 멈춤.
- `tests/check_postgres_009.py`: 48개. 시험용 스키마 소유자 역할로 CLI `migrate`, hybrid.py의 저장·조회 SQL(표 이름만 바꿈)을 앱 로그인 역할로, 측정 포함.

### 변경

- `migrations/postgresql/grants/app.sql`: `step_embeddings`가 있으면 009와 같은 권한.
- `tests/check_postgres_008.py`: `migrate`를 `apply_until(db, 8)`로(009가 있어도 008 시험이 그대로 돌게).
- `convert/step_embeddings_from_wisync_server.sql`(pgvector 시절 옮기기 초안): 쓰지 않으므로 내용 그대로 `drafts/convert/`로 옮김. `drafts/`의 pgvector 초안·패치는 그대로 두고 커밋하지 않음. 앞 항목의 "pgvector 초안은 나중에 009가 됩니다"는 이 결정으로 바뀜(009는 real[] 표, 초안은 보존만).
- 매뉴얼: 2.2.1 확장 필요 없음(pgvector 보류), 3.1(009가 하는 일, 9줄, `grants/app.sql`), 3.2(009 되돌리기), 3.3(시험 48개), 5장 트리·칼럼, 6장 "화면 없음(AI 검색 내부용)", 새 9.5절(이유, AI SQL, 측정, 복사하지 않는 이유와 꼭 옮길 때의 검사·옮기기 SQL, 다른 팀원에게 전할 것), 11장(임베딩은 다시 계산됨), 12장. `README.md`, `docs/design-draft.md`(결정 16).

### 시험 (임시 PostgreSQL 19, 127.0.0.1:55473, trust, 끝난 뒤 끄고 지움)

- `check_postgres_004` 110개, `check_postgres_008` 42개, `check_postgres_009` 48개 모두 통과. 핵심 줄: `migrate: 결과 코드 0, 처리 완료`, `메시지: 008 다음 마이그레이션이 적용되어 있습니다. 먼저 높은 번호부터 되돌리세요.`, `메시지: 단계 임베딩이 남아 있어 되돌리지 않았습니다. …`, `[통과] 1024개 float32 값이 저장·조회 뒤 그대로(float32로 비교, 손실 없음)`, `[통과] 모두 -0.0인 목록 차단`.
- 측정(앱 역할로 읽기, psycopg 기본 텍스트 형식): 1천 줄 0.244초, 1만 줄 2.579초, 1만 4줄 표 크기 55MB.
- 9.5절 검사·옮기기 SQL: 가짜 원본 7줄(정상 2, 해시·지문·0벡터·NaN·NULL 각 1) → 검사 `bad_hash 1, bad_digest 1, bad_value 2, zero_vector 1, total 7`, 옮김 2줄(이미 있던 줄은 덮어씀), 다시 실행해도 2줄.
- 읽은 값은 PostgreSQL이 float32를 가장 짧은 십진수로 보내 Python 8바이트 실수와 끝자리가 다름. float32로 다시 맞추면 같음(첫 시험에서 8바이트 그대로 비교해 실패한 것을 고침).

### 검토와 반영

- 1회: 저장·조회 손실 시험을 float32 비교로 고침, 결정표 16·15 순서 바로잡음, hybrid.py는 CHECK 위반(psycopg 오류)을 잡지 않아 "조용히 키워드 검색"이 아니라 질문 오류가 될 수 있다는 점을 매뉴얼에 바르게 적음.
- 2회: 문서의 SQL을 실제로 실행(9.5 검사·옮기기), 전체 시험 재실행 → 문제 없음, 종료.

## 2026-12-24 — 병합된 부분 검토 반영: 되돌리기(003·004), 007 앱 권한, 문서

상태: 미커밋. owner 결정: 검토 결과 중 "되돌리기·앱 권한·문서"를 고침. 001~008 마이그레이션은 바꾸지 않았습니다(되돌리기·권한 파일과 문서만). 테스트용 PostgreSQL 19(저장소 밖 임시 서버)에서만 확인했습니다.

### 변경

- `rollback/postgresql_003_down.sql`: 잠금 다음에 003 적용 확인과 "더 높은 번호가 있으면 멈춤" 검사를 넣음(전에는 004 이후 DB에서 실행하면 003 기록만 지워지고 `migrate`가 다시 실패). 주석의 옛 경로 `PM/docs/`를 `database/docs/`로.
- `rollback/postgresql_004_down.sql`: 다른 스키마의 표가 wisync 표를 FK로 참조하면 아무것도 지우기 전에 멈추고, 참조하는 표 목록(`wisync_server.manual_work → wisync.manuals` 등)과 할 일(백업, 담당자와 결정, 승인 뒤 정리)을 알려 줌. 백엔드 표는 자동으로 지우지 않음.
- `rollback/postgresql_004/005/006/007_down.sql`: 오류 문구·주석의 번호 나열 `(007 → 006 → 005 → 004)`를 "높은 번호부터"로.
- `migrations/postgresql/grants/app.sql`: 007의 `approved_outlines`·`review_logs` SELECT·INSERT와 시퀀스 USAGE를 표가 있을 때만 줌(007 안의 권한과 같은 범위).
- `tests/check_postgres_004.py`: 003 되돌리기 차단·실행, 가짜 `fake_server` FK가 있을 때 004 되돌리기 차단(구조·행 그대로) 시험 추가(102 → 110개). `tests/check_postgres_008.py`: 앱 역할을 나중에 만들고 `grants/app.sql`을 실행했을 때 007 권한, 008 전 DB에서의 `grants/app.sql` 시험 추가(39 → 42개).
- 매뉴얼: 3.1(007·008 권한은 `grants/app.sql` 다시 실행으로, 006 트리거의 실제 검사 시점), 3.2(되돌리기 순서·문구를 실제 파일과 맞춤, 003 되돌리기, 004 되돌리기의 새 멈춤), 3.3(시험 개수), 4.1(재직 상태를 SQL로 직접 바꾸지 말 것), 9.2(앱이 매뉴얼을 지우면 승인 내용·검토 기록 등이 연쇄 삭제됨), 12장, 2.1(PG17 문구).
- `README.md`: 007 상태(커밋 `1c715a3`, PR #37 병합), 확인한 PostgreSQL 버전을 사실대로, 되돌리기·권한 규칙. `docs/design-draft.md`: 006의 실제 동작. 이 파일의 2026-12-23 SQLite 항목 두 곳에 "PR #36부터 쓰지 않음" 덧붙임.

### 시험 (임시 PostgreSQL 19, 127.0.0.1:55473, trust, 끝난 뒤 끄고 지움)

- `check_postgres_004`: `모두 통과: 110개`. 핵심 줄: `메시지: 003 다음 마이그레이션이 적용되어 있습니다. 먼저 높은 번호부터 되돌리세요.`, `메시지: 다른 스키마의 표가 wisync 표를 참조하고 있어 되돌리지 않았습니다(아무것도 바뀌지 않음): fake_server.manual_work → wisync.manuals. …`
- `check_postgres_008`: `모두 통과: 42개`(`[통과] grants/app.sql 뒤 007 권한 = SELECT·INSERT·시퀀스, UPDATE·DELETE 없음`, `[통과] 008 전(007까지) DB에서 grants/app.sql: 오류 없이 007 권한만 생김`).
- `origin/develop`의 `back-end/tables.sql`을 004 상태 DB에 실행한 뒤 004 되돌리기: `wisync_server.generation_work → wisync.generations, wisync_server.manual_work → wisync.user_accounts, wisync_server.manual_work → wisync.manuals, wisync_server.video_views → wisync.user_accounts, wisync_server.video_views → wisync.generations`를 알리고 멈춤, 기록 그대로. `wisync_server`를 지운 시험 DB에서는 되돌려짐.
- 006 실제 동작: 퇴사자 계정이 `active`인 채로 비밀번호만 바꾸는 UPDATE는 막지 않고, `SET status='active'`는 값이 같아도 막음.
- 미검증: PostgreSQL 17, 운영 DB.

### 검토와 반영

- 1회: 006 동작 문구를 "status를 바꾸는 문장"에서 "SET에 status가 들어 있는 수정(값이 같아도)"으로 고침(시험으로 확인), 12장의 미적용 문구를 003~008로.
- 2회: 옛 순서 나열·`PM/docs`·"SELECT·INSERT만"·17.12·"커밋 전" 문구를 다시 찾음 → 남은 것 없음, 종료.

### 남은 일 (이번 범위 아님)

- `sync_training.py` 정리, `grants/directory.sql` 삭제, `manuals.downloaded_at`·`retention_extended` 삭제, `lower(employee_number)` 인덱스.
- 질문: 앱 역할이 `manuals` 행을 지우면 승인 내용·검토 기록·점수·시청 기록이 CASCADE로 함께 지워집니다. 막을지(예: 앱의 `manuals` DELETE 권한 회수, RESTRICT) 정해야 합니다.

## 2026-12-24 — 008 영상 시청 기록·시청 위치(`video_watches`), 백업·복구 절차 보완, MSVC 보류

상태: 미커밋. owner 요청(원문): "1. 데이터베이스 백업 명령에 빠진 것이 있고, 기록과 시청 위치를 저장할 자리가 필요 2. MSVC 설치를 잠시 보류". 테스트용 PostgreSQL 19(저장소 밖 임시 서버)에서만 확인했습니다. PostgreSQL 17은 이 PC에 없어 미검증입니다.

### 준비: pgvector 초안 따로 빼 두기

- 작업 폴더에 있던 pgvector 초안의 미커밋 변경(수정된 tracked 파일 4개: `README.md`, `docs/changelog.md`, `docs/manual/README.md`, `tests/check_postgres_004.py`)을 패치로 저장하고 되돌렸습니다. 패치: `drafts/pgvector-tracked-changes.patch`(저장소 밖 `%LOCALAPPDATA%\shinji-s-backup\pgvector-draft-20261224-143212\`에도 같은 패치와 미추적 초안 복사본).
- 새 008과 이름이 겹치는 초안 `rollback/postgresql_008_down.sql`, `tests/check_postgres_008.py`는 내용을 그대로 두고 `drafts/rollback/`, `drafts/tests/`로 옮겼습니다. `drafts/`, `convert/`는 커밋 대상이 아닙니다.
- 이 패치를 나중에 다시 적용하면 이번 변경과 겹치는 곳(`check_postgres_004.py`의 `apply_until(db, 7)` 등)이 있어 손으로 맞춰야 합니다. pgvector 초안은 나중에 009가 됩니다.

### 추가

- `migrations/postgresql/008_video_watches.sql`: 새 테이블 `wisync.video_watches` — PK (account_id, content_id), FK content_id → `content_videos` CASCADE(주된 부모), FK account_id → `user_accounts` RESTRICT(참조), `opened_at`(NN, 기본 지금), `position_seconds`·`seen_seconds`(numeric(8,2), NN, 기본 0, 0 이상), `watched_at`(CHECK 처음 연 때 이후), 인덱스 `video_watches_by_content`. 앱 역할이 있으면 SELECT·INSERT·UPDATE(position_seconds, seen_seconds, watched_at). 데이터는 옮기지 않음.
- `rollback/postgresql_008_down.sql`: 잠금, 008 적용 확인, 더 높은 번호가 있으면 멈춤, 시청 기록에 행이 있으면 멈춤.
- `tests/check_postgres_008.py`: 008 시험 39개.

### 변경

- `migrations/postgresql/grants/app.sql`: `video_watches`가 있으면 008과 같은 권한(앱 역할을 나중에 만들었을 때 다시 실행하면 생김. 008 전 DB에서는 건너뜀).
- `tests/check_postgres_004.py`: 007 적용·재적용을 `migrate(db)`에서 `apply_until(db, 7)`로(008이 있어도 004~007 시험이 그대로 돌게).
- `rollback/postgresql_004_down.sql`, `postgresql_007_down.sql`: 주석의 백업 명령 `pg_dump -n wisync`를 "매뉴얼 11장(DB 전체)"으로(주석만).
- 매뉴얼: 11장 백업·복구를 다시 씀(DB 전체 `pg_dump -Fc`(`-n` 없음), `pg_dumpall --roles-only --no-role-passwords`, 콘텐츠 폴더 `robocopy /E`를 날짜별 새 폴더로, 새 DB에 `pg_restore --exit-on-error --single-transaction`, 스키마 이름 바꾸지 않음, DB 이름 바꿔 넘기기, 비밀번호는 비밀번호 파일·환경 변수로만, pgvector는 보류 중 한 줄). 3.1·3.2·3.3(008), 5장 트리·칼럼, 6장 대응표, 9장 규칙·9.3·새 9.4절(시청 기록 사용 SQL, 백엔드 옮기기 제안 SQL), 12장 오류.
- `README.md`, `docs/design-draft.md`(결정 13 시청 기록·시청 위치, 14 MSVC 보류로 pgvector 보류, 15 백업·복구, 4번 갱신).

### 백업 명령 (전 → 후)

- 전: `pg_dump -Fc -n wisync …` / 복구 전 `ALTER SCHEMA wisync RENAME TO wisync_before_restore` 뒤 같은 DB에 `pg_restore`. → `wisync_server`(원문 글, 작업 삭제 표시, 새 자료로 바뀜, 시청 기록)가 빠지고, 이름을 바꾼 스키마를 `wisync_server` FK가 계속 가리킴.
- 후: `pg_dump -Fc -h … -U wisync_owner -d wisync -f …\wisync.dump`(DB 전체) + `pg_dumpall --roles-only --no-role-passwords -U postgres -f …\roles.sql` + `robocopy <콘텐츠 폴더> …\content /E`. 복구는 (새 서버면 역할 파일, `\password`) → `CREATE DATABASE wisync_restore` → `pg_restore --exit-on-error --single-transaction -d wisync_restore` → 확인 → `ALTER DATABASE` 이름 바꾸기.

### 시험 (임시 PostgreSQL 19, 127.0.0.1:55471, trust, 끝난 뒤 끄고 지움)

- `check_postgres_004`: `모두 통과: 102개`. `check_postgres_008`: `모두 통과: 39개`(핵심 줄: `메시지: 007 다음 마이그레이션이 적용되어 있습니다. 먼저 높은 번호부터 되돌리세요.`, `메시지: 시청 기록이 남아 있어 되돌리지 않았습니다. …`, `[통과] grants/app.sql 뒤 앱 역할 권한 = SELECT·INSERT·UPDATE(위치·끝까지 본 때)`).
- 백업·복구(저장소 밖 임시 스크립트, 30개 통과): 매뉴얼 2.2대로 역할·DB, CLI 경로와 같은 `migrate` 001~008, 권한 파일 3개, `origin/develop`의 `back-end/tables.sql`. 예전 절차 백업에 `wisync_server` 표 없음 확인. 새 절차로 같은 서버 새 DB와 새 서버(역할 파일 실행) 두 곳에 복원 → 표 목록·행 수·행 내용·제약·FK 대상 스키마·권한·마이그레이션 기록이 원본과 같음, 새 서버 앱 계정으로 두 스키마 읽기, DB 이름 바꿔 넘기기.
- 매뉴얼 9.4 옮기기 제안 SQL: 영상 없는 생성의 기록이 있으면 아무것도 안 바뀌고 멈춤, 겹치는 줄 포함 4줄 옮김, 예전 표 지움, 두 번째 실행은 그대로. 9.4 사용 예시 SQL을 앱 로그인 계정으로 실행(`INSERT 0 0`, `UPDATE 1`, `UPDATE 1`, 끝까지 본 생성 1줄).
- 미검증: PostgreSQL 17(이 PC에 실행 파일 없음), 실제 `robocopy` 대용량, 운영 DB, 백엔드·화면의 새 표 사용(다른 팀원 담당).

### 검토와 반영

- 1회: 3.2절 되돌리기 단계 번호 중복 고침, 백업 복사를 `/MIR`에서 새 날짜 폴더 `/E`로(대상 폴더의 파일을 지우지 않게), 되돌리기 주석의 `pg_dump -n wisync` 고침, 008 시험의 계정 삭제 오류 종류(RestrictViolation) 고침.
- 2회: 매뉴얼의 옮기기 SQL과 시험한 SQL이 글자까지 같은지, 9.4 예시를 앱 계정으로 실행, 전체 시험 재실행 → 문제 없음, 종료.

## 2026-12-24 — PR #41 백엔드 확인(007 자리 사용), 문서를 현재 상태로

상태: 커밋(문서만, DB 브랜치). owner 요청: develop이 PR #41(`63b60a5`)로 DB 브랜치에 병합돼 확인 후 반영. 마이그레이션·권한 파일은 바꾸지 않았습니다(008 없음). 테스트용 PostgreSQL 19(임시 서버)에서만 확인했습니다.

### 확인한 사실 (다른 팀원 담당, 확인 필요)

- 백엔드(`854a71f`)가 007의 자리(`approved_outlines`, `review_logs`, `generations.manual_revision`, `video_scenes.start_seconds`·`end_seconds`, `content_results.details`)에 직접 씁니다. 값은 007 제약과 맞습니다(검토 동작 여섯 낱말, revision 1 이상, step 1 이상 또는 비움, details 목록, 새 게시본을 먼저 게시하고 같은 트랜잭션에서 예전 것을 내림).
- `back-end/tables.sql`은 켤 때 예전 `wisync_server` 표·칼럼의 값을 한 번 wisync로 복사하고 예전 것을 지웁니다(한 묶음, 멱등). wisync에 객체를 만들지 않습니다. 남는 `wisync_server` 표: `manual_work`(+`deleted_at`, `deleted_by`), `generation_work`(`replaced`), 새 `video_views`.
- 백엔드는 `approved_outlines`·`review_logs`에 UPDATE·DELETE를 하지 않으므로 007의 SELECT·INSERT 권한으로 충분합니다.
- 작업 삭제는 매뉴얼 행을 지우지 않고 `wisync_server.manual_work.deleted_at`·`deleted_by`만 적습니다(학습 기록과 자료는 남음). 로그인 5회 실패 막기는 메모리에만 둡니다.
- 임시 DB 실행: 001~007·권한 파일 적용, 예전 모양 값 넣고 새 `prepare()` 두 번, 앱 역할(`wisync_app`)로 가입·업로드·내용 확인 저장·승인·생성·게시 두 번·영상 시청·퀴즈 결과·작업 삭제·서버 상태 48/48 통과. 장면 끝이 시작보다 앞서면 007 CHECK로 생성이 실패로 끝남(값 안 들어감). 예전 값이 007 제약에 맞지 않으면 `prepare()`가 멈추고 아무것도 옮기지 않음. `database/tests/check_postgres_004.py` 102/102 통과.

### 변경

- `docs/manual/README.md`: 1장 백엔드 현황, 5장 삭제 동작(백엔드는 행을 지우지 않음), 6장 대응표(007 자리 직접 사용, 작업 삭제·영상 시청 행 추가, 메모리에만 두는 값), 9장 시청 기록, 9.2 백엔드가 wisync 표에 씀, 9.3 "옮기기 전까지 새 자리는 비어 있음"을 "옮기기 끝남"과 남은 `wisync_server` 표로 고침, 12장 `tables.sql` CHECK 위반 행.
- `README.md`, `docs/design-draft.md`: 백엔드 관계와 확인한 점을 PR #41 기준으로.
- 이전 두 기록의 "상태: 미커밋"을 커밋 번호로 정정.

### 결정 (2026-12-24 owner, 추천안대로)

- 작업 삭제 표시(`deleted_at`, `deleted_by`)는 `wisync_server.manual_work`에 그대로 둔다. wisync로 옮기지 않는다(매뉴얼 9.3).
- 영상 시청 기록(`video_views`)은 퀴즈 조건 확인용으로 `wisync_server`에 두는 것을 인정한다. 설계 0장 4번을 "퀴즈 조건용 시청 기록은 백엔드 스키마(wisync_server)에 둠"으로 고침(매뉴얼 9.3).

## 2026-12-24 — PostgreSQL 007 백엔드 자리 맞춤, 되돌리기 순서 검사

상태: 커밋 `1c715a3`(DB 브랜치). owner 요청: develop → DB 병합(PR #34, #36) 뒤 팀원 작업에 맞춰 DB 정리, 직전 테이블 점검 추천안 승인("진행해줘"). PR #36(`310c6a9`)에서 백엔드가 PostgreSQL로 바뀌어 같은 날 007을 다시 맞췄습니다. 테스트용 PostgreSQL 19(임시 서버)에서만 확인했고 운영 DB에는 적용하지 않았습니다.

### 추가

- `migrations/postgresql/007_backend_alignment.sql`: 데이터를 지우거나 옮기지 않음. 지금 백엔드 SQL은 그대로 동작
  - 사전 검사: 한 매뉴얼에 게시본(`published_at`)이 둘 이상이면 아무것도 바꾸지 않고 멈춤(P0001, 매뉴얼 3.5절).
  - 칼럼: `generations.manual_revision`(NN, 0 이상, 기본 0), `video_scenes.start_seconds`·`end_seconds`(둘 다 비거나 둘 다, 0 ≤ 시작 ≤ 끝), `content_results.details`(jsonb 배열, 기본 `[]`).
  - 제약: `generations_one_published`(매뉴얼당 게시본 하나, EXCLUDE, 커밋 때 검사). `replaced` 상태는 두지 않음.
  - 테이블: `approved_outlines`(PK manual_id+revision, FK manuals CASCADE), `review_logs`(FK manuals CASCADE, actor_account_id → user_accounts RESTRICT, action은 백엔드 낱말 여섯 개 CHECK). 백엔드 `wisync_server`의 같은 이름 표와 칼럼이 같음.
  - 제약 이름: `generations_check`·`generations_check1` → `generations_finished_check`·`generations_published_check`, `exchange_receipt_import_id_fkey`·`_key` → `exchange_receipt_import_batch_id_fkey`·`_key`.
  - 권한: 역할 `wisync_app_runtime`이 있으면 새 테이블 SELECT·INSERT와 시퀀스 USAGE(백엔드가 실행하는 grants 파일 목록이 고정이라 007 안에 둠).
- `rollback/postgresql_007_down.sql`: 007을 되돌림. 승인 내용·검토 기록에 행이 있으면 멈춤. 새 칼럼 값은 사라짐.

### 변경

- `rollback/postgresql_006_down.sql`: 006 다음 마이그레이션이 남아 있으면 멈추는 검사와 머리말 한 줄.
- `rollback/postgresql_004_down.sql`, `postgresql_005_down.sql`: 오류 문구와 머리말의 되돌리기 순서를 `(007 → 006 → 005 → 004)`로(동작은 같음).
- `tests/check_postgres_004.py`: 004~007 시험(71 → 102개). 007 사전 검사, 006 칼럼의 모든 행이 007 적용·되돌리기 뒤 그대로인지, 007이 남아 있을 때 004·005·006 되돌리기 차단, 기록이 있으면 007 되돌리기 차단, 새 칼럼·테이블 제약, 지금 백엔드처럼 `manual_revision` 없이 생성·새 게시본 먼저 게시, 앱 역할 권한.
- `docs/manual/README.md`: 007 기준. 1장 백엔드 현황, 2.1 PostgreSQL 16 이상 필요, 2.2 `GRANT wisync_directory_operator TO wisync_app WITH INHERIT FALSE, SET TRUE`(백엔드 요구)와 내장 서버, 2.3 백엔드의 `WISYNC_MIGRATION_DATABASE_URL`과 켤 때 자동 적용, 3.1~3.5, 5장 트리·칼럼, 6장 새 화면(사원 번호 가입, 관리자 ID 첫 관리자·추가·넘기기, 직원 관리, 서버 상태)과 상태·역할 대응, 7.2 화면과 일치, 9.2 승인 내용·검토 기록, 9.3 `wisync_server` ↔ wisync 대응, 12장 오류(23P01, 004 되돌리기 의존성).
- `README.md`, `docs/design-draft.md`: 백엔드가 PostgreSQL을 쓰고 SQLite는 쓰지 않는다는 현황, 007 반영, 커밋 상태 정정.

### 결정 (2026-12-24 owner, 추천안대로)

- 운영 DB에서는 앱 서버 환경에 `WISYNC_MIGRATION_DATABASE_URL`을 비워 자동 migrate를 끄고, 백업·승인 뒤 CLI로만 적용한다. 개발·시험 DB는 자동 적용 가능(매뉴얼 2.3, 3.1).
- `wisync_server` 값을 wisync로 옮기는 일은 백엔드 담당에게 요청한다. 옮기기 전까지 007의 새 자리는 비어 있다(매뉴얼 9.3).
- 퇴사 취소는 재직 상태만 되돌리고 계정은 정지 그대로 둔다. 다시 쓰게 하려면 관리자가 정지 해제(`enable`)한다(매뉴얼 4.1, 보류 표시 삭제).

### 확인한 사실 (다른 팀원 담당, 확인 필요)

- 백엔드(`back-end/store.py`)는 `WISYNC_MIGRATION_DATABASE_URL`이 있으면 켤 때마다 `migrate`, `grants/exchange.sql`·`app.sql`·`directory_004.sql`, `back-end/tables.sql`을 실행합니다. 004 이전 DB면 멈춥니다.
- 백엔드는 `wisync_server` 스키마에 `manual_work`, `approved_outlines`, `review_logs`, `generation_work`, `result_details`를 둡니다. 007과 이름이 겹치는 표는 스키마가 달라 충돌하지 않습니다(임시 DB에서 확인).
- `wisync_server` 표가 wisync 표를 참조하므로 004 되돌리기는 의존성 오류로 멈춥니다(아무것도 바뀌지 않음).
- 사원 번호 가입, 관리자 ID(첫 관리자는 한 번용 주소, 추가는 스키마 소유자 접속), 관리자 넘기기(넘기는 관리자 계정 정지)는 승인된 설계와 맞습니다. 사원 계정을 관리자로 바꾸는 코드는 없습니다.
- 001~006 마이그레이션, 기존 grants 4개, SQLite 001~012, `db/training.py`는 바꾸지 않았습니다(`git diff`로 확인).

## 2026-12-23 — PostgreSQL 005 매뉴얼 revision, 006 퇴사자 계정 재활성화 차단, database/ 정리

상태: 커밋 `d3b4437`(DB 브랜치). owner 승인: 묶음 A, 묶음 B(I2), 팀원 요청(manuals.revision). owner 결정으로 처음 005로 만든 퇴사자 차단을 006으로, revision을 005로 번호를 바꿨습니다. 테스트용 PostgreSQL 19(임시 서버)에서만 확인했고 운영 DB에는 적용하지 않았습니다.

### 추가

- `migrations/postgresql/005_manual_revision.sql` (팀원 요청)
  - `manuals.revision integer NOT NULL DEFAULT 0`, CHECK `manuals_revision_check (revision >= 0)`.
  - 내용 확인(outline)을 저장할 때마다 서버가 1씩 올리는 번호입니다. 화면이 옛 내용으로 덮어쓰지 않게 합니다. 트리거는 없습니다.
  - 칼럼 하나만 더하므로 기존 행과 권한은 그대로이고 기존 행은 0에서 시작합니다. 앱 역할은 이미 `manuals` 표 전체 권한이 있어 grants를 바꾸지 않았습니다.
- `rollback/postgresql_005_down.sql`: `revision` 칼럼과 005 기록만 지웁니다. 005가 적용되지 않았거나 006이 남아 있으면 멈춥니다(순서 006 → 005 → 004). 지운 `revision` 값은 돌아오지 않습니다.
- `migrations/postgresql/006_block_terminated_reactivation.sql`
  - 사전 검사: "퇴사자인데 active"인 계정이 있으면 데이터를 바꾸지 않고 오류(P0001)로 멈춥니다. 운영자가 `disable`로 먼저 정지합니다(매뉴얼 3.4절).
  - 트리거 `user_accounts_active_guard`(함수 같은 이름): 퇴사한 사원의 계정을 `active`로 바꾸면 거부합니다(23514). `disabled`로 바꾸기와 관리자 ID 계정은 허용합니다.
  - 새 테이블·칼럼이 없어 grants 파일은 바꾸지 않았습니다.
- `rollback/postgresql_006_down.sql`: 트리거·함수와 006 기록만 지웁니다(무손실).
- `.gitignore`: `__pycache__/`, `*.pyc`

### 변경

- `rollback/postgresql_004_down.sql`: 004 다음 마이그레이션(005·006)이 남아 있으면 멈추는 검사 한 개를 더했습니다(그 밖의 줄은 그대로).
- `db/directory/cli.py`: DB 오류 때 트리거·제약이 정한 안내 문구(P0001, 23505, 23514)를 한 줄 더 표시합니다. 행 값이 담긴 상세는 표시하지 않습니다.
- `db/directory/accounts.py`: `set_account_status` 설명에 006 차단을 적었습니다.
- `db/directory/postgres.py`: 쓰지 않는 `GRANTS` 변수를 지웠습니다.
- `db/directory/roster.py`: 빈 `OPTIONAL` 집합을 지웠습니다(동작 같음).
- `tests/check_postgres_004.py`: 004~006 시험으로 넓혔습니다(48 → 71개). 005 적용 전후 기존 매뉴얼 행 비교, `revision` 0 시작·음수·NULL 차단·저장 번호 올리기(앱 역할 포함), 006 사전 검사, 되돌리기 순서 006 → 005 → 004와 각 구조 비교, 재적용, 퇴사자 enable 차단, 재직자·관리자 ID enable 허용, 앱·운영자 역할 차단.
- `README.md`: 004~006 기준으로 다시 썼습니다(파일 구조, 테이블 트리, 작업 규칙, `grants/directory.sql`은 004 이전 전용이라는 안내). 옛 SQLite·동기화 절차는 git 기록으로 안내합니다.
- `docs/EMPLOYEE_DIRECTORY.md`: 004 이후와 맞지 않는 내용(계정 발급, `LOGIN_ID` 열, 없는 `Back_end`·`tests/unit` 경로, 교육 계정 동기화)을 지웠습니다.
- `docs/manual/README.md`: 005(3.1, 3.2, 5.1, 6장, 9.1절), 006(3.1, 3.2, 3.4, 4장, 5.1, 12장), 적용 결과 6줄, 되돌리기 순서 006 → 005 → 004, SQLite 현황(1장), `DATABASE_URL`을 운영자·앱 서버로 나눔(2.3), 시험 서버를 저장소 밖에 만들고 끝나면 끄고 지우는 절차(3.3).
- `docs/design-draft.md`: 7장 질문을 "결정됨"으로 표시하고, 0장에 SQLite 현황, 005, 006을 적었습니다.
- 004 항목의 상태를 "커밋됨(883c2ca), develop 병합(PR #24)"으로 고쳤습니다.
- 처음에 `grants/directory.sql`에 넣었던 머리말 주석은 되돌렸습니다(883c2ca와 같음). 같은 안내는 README에만 둡니다.

### 삭제

- 추적되지 않던 `db/directory/__pycache__/`, `tests/__pycache__/` (실행 부산물). DB 데이터는 지우지 않았습니다.

### 확인한 사실 (다른 팀원 담당, 확인 필요)

- develop의 백엔드(`back-end/store.py`)가 현재 SQLite(`db/training.py`, `training.sqlite`)를 사용합니다. (2026-12-24 덧붙임: PR #36부터 쓰지 않음.) 이메일 가입·이메일 인증·관리자 승인 방식이라 004 구조(사원 번호, `member`·`server_admin`, `active`·`disabled`)와 다릅니다. 그래서 SQLite 파일과 `training.py`는 고치거나 지우지 않았습니다.
- 백엔드·화면의 `revision`(origin/develop `9abae2c` 기준): `back-end/reviews.py`는 저장 요청의 `revision`(정수)이 DB 값과 같을 때만 `revision = revision + 1`로 저장하고, 다르면 409를 돌려줍니다. 화면(`review.js`, `edit.js`, `prototype-api.js`)은 받은 `revision`을 그대로 돌려보냅니다. SQLite의 `manuals.revision`도 `INTEGER NOT NULL DEFAULT 0`이라 005의 형식·0 시작과 맞습니다.
- `db/directory/sync_training.py`는 004 이후 실행할 수 없습니다. 정리 여부는 정하지 않았습니다(그대로 둠).

### 남은 문제 (이번 범위 밖)

- I1: 백엔드·화면(이메일·승인, SQLite)과 004(사원 번호, PostgreSQL) 중 어느 쪽을 기준으로 할지 owner 결정과 백엔드 담당 협의가 필요합니다.
- 백엔드는 `revision`을 매뉴얼뿐 아니라 생성 결과(`courses.revision`), 승인본(`approved_snapshots`, PK `manual_id`·`revision`), 검수 기록(`review_log.revision`)에도 씁니다. "만든 뒤에 내용을 고쳤어요" 판단에 `courses.revision`이 필요합니다. PostgreSQL에는 이에 해당하는 칸(`generations`의 원본 revision 등)이 없습니다. 백엔드를 PostgreSQL로 옮길 때 006 다음 번호로 설계해야 합니다(확인 필요).
- I6: `account_admin_logs.actor_account_id`가 서버 관리자인지 DB가 확인하지 않습니다. CLI 작업은 처리 기록이 남지 않습니다.
- I7: 비밀번호 최대 길이가 CLI(128자)와 백엔드(180자)에서 다릅니다.
- I8: 관리자 ID·사원 번호 겹침 검사 트리거에 잠금이 없어, 동시에 등록하면 둘 다 통과할 수 있습니다(관리자 ID는 1개 계획이라 가능성 낮음).
- 006은 계정을 `active`로 바꾸는 것만 막습니다. 사원의 재직 상태를 SQL로 직접 `terminated`로 바꾸면 계정은 `active`로 남습니다. 퇴사 처리는 계정도 함께 정지하는 CLI `terminate`로만 하세요.

### 검증 (테스트용 PostgreSQL 19 임시 서버, 127.0.0.1, 저장소 밖 임시 폴더, 끝난 뒤 끄고 지움)

- `python -m database.tests.check_postgres_004`: **71개 모두 통과**(`모두 통과: 71개`).
- 005 적용 전후 가짜 매뉴얼 행(004 상태에서 넣음): `revision`을 뺀 모든 칸이 같고, 적용 뒤 `revision`은 `[{'revision': 0}]`.
- 005 되돌리기 = 004 구조: 시험의 `catalog()`(칼럼·제약·인덱스·트리거·함수) 비교가 같음. 따로 `pg_dump -s -n wisync`로 "004까지 적용한 DB"와 "005 적용 후 되돌린 DB"를 비교해 무작위 `\restrict` 줄 말고는 차이가 없음을 확인.
- `psql -f` 순서 확인: 006이 남은 상태에서 004·005 되돌리기는 멈춤 → 006 → 005 → 004 순서로 모두 `COMMIT` → `cli migrate` 재적용 시 001~006 6줄, 오류 없음.
- `git diff 883c2ca --exit-code`: 001~004, `grants/`, SQLite 파일, `db/training.py` 변경 없음.
- 미검증: 운영 DB 적용, 매뉴얼 11장의 `pg_dump`·`pg_restore`·`robocopy` 전체 복구 절차.

### 검토와 반영

이전 작업(006을 005로 만들었을 때):
1. **1회차**: `accounts.set_account_status` 설명, `cli.py`의 23505 표시, 매뉴얼 5장 트리의 `exchange_receipt` 참조, "퇴사 처리는 `terminate`로만" 안내를 고쳤습니다. 61개 통과.
2. **2회차**: 새 문제 없음. 61개 통과.

이번 작업(005 revision, 006으로 번호 변경):
1. **1회차**
   - 검토 범위: 팀원 요청의 형식과 백엔드·화면 사용 방식, 번호 변경 뒤 남은 005 표현, 001~004·grants 무변경, 줄바꿈, 되돌리기 순서
   - 고친 것: `postgresql_005_down.sql`에 "005 미적용이면 멈춤"과 "006이 남아 있으면 멈춤" 검사를 넣었습니다(요청 원문에는 없음). 시험에 `revision` 음수·NULL 차단, 저장 번호 올리기(앱 역할 포함), 006이 남았을 때 005 되돌리기 차단을 더했습니다. 매뉴얼 9.1절의 충돌 안내 문구를 실제 백엔드(409 응답)에 맞게 고쳤습니다.
   - 시험 결과: 71개 통과
2. **2회차**: 다시 시험(71개 통과)하고 무변경 확인을 반복했습니다. 새 문제가 없어 반복을 끝냈습니다.

## 2026-12-23 — PostgreSQL 004: 사원 번호 가입 계정과 콘텐츠 저장

상태: 커밋됨(`883c2ca`), develop에 병합됨(PR #24). 테스트용 PostgreSQL 17.12와 19에서만 확인했습니다. **운영 DB에 적용하기 전에 데이터 백업과 별도 승인이 필요합니다.**

### 추가

- `migrations/postgresql/004_accounts_and_contents.sql`
  - 계정: 사원 번호로 로그인하고, 서버 관리자는 사원 번호 없는 관리자 ID(`admin_login_id`)를 씁니다. 역할은 `member`와 `server_admin` 두 개입니다.
  - 가입 차단: 트리거 `user_accounts_guard`가 미등록 번호와 퇴사자를 막습니다. 이미 가입한 번호는 UQ가 막습니다.
  - 관리자 ID와 사원 번호가 겹치지 않게 트리거 두 개를 두었습니다.
  - 새 테이블: `account_admin_logs`, `manuals`, `generations`, `contents`, `content_videos`, `video_scenes`, `content_games`, `quiz_questions`, `quiz_choices`, `content_results`, 함수 `is_relative_path`
- `rollback/postgresql_004_down.sql`: 구조를 003으로 되돌립니다. 무손실이 아닙니다.
- `migrations/postgresql/grants/app.sql`: 앱 역할 `wisync_app_runtime`에 가입은 `INSERT (employee_id, password_hash)`만 허용합니다.
- `migrations/postgresql/grants/directory_004.sql`: 004 이후의 운영자 권한입니다. 이전 `user_accounts` 전체 쓰기 권한과 `wisync_auth_runtime` 권한을 회수합니다.
- `tests/check_postgres_004.py`: 적용, 되돌리기, 재적용, 가입·차단, 앞자리 0, 세 종류 콘텐츠, 권한을 시험합니다(48개).
- `docs/manual/README.md`: 사용 매뉴얼입니다.
- `.gitattributes`: PostgreSQL 마이그레이션 SQL의 줄바꿈 변환을 끕니다(체크섬 고정).

### 변경

- `db/directory/accounts.py`
  - 활성화 코드, 별도 아이디, 다중 역할, 세션 함수를 없앴습니다.
  - 관리자 ID 생성, 비밀번호 초기화, 이용 정지·해제, 퇴사 처리만 남겼습니다.
- `db/directory/cli.py`
  - 없앤 명령: `issue`, `issue-admin`, `activate`, `grant`
  - 추가한 명령: `create-admin`, `reset-password`, `enable`
  - `disable`은 사원 번호나 관리자 ID를 받습니다.
- `db/directory/roster.py`, `exchange.py`
  - `login_id`·`LOGIN_ID`·`로그인ID` 열을 받지 않습니다.
  - 반입할 때 `user_accounts`를 잠그지 않습니다.
- `README.md`
  - 담당 브랜치를 `DB`로 고쳤습니다.
  - 004 안내를 추가했습니다.
- `docs/design-draft.md`: 승인된 결정을 반영했습니다.

### 삭제 (004 적용 시 DB에서)

- 테이블: `account_activation_tokens`, `account_roles`
- 칼럼: `user_accounts.login_id`
- 행: 활성화 대기 계정, 역할 `admin`·`educator`·`learner`
- 기존 계정은 모두 `member`가 됩니다.

### 그대로 둔 것

- SQLite `migrations/sqlite/001`~`012`, `db/training.py`: 보존만 합니다(PostgreSQL로 옮김, 이관 스크립트는 아직 없음). → 2026-12-23 이후 확인: 현재 백엔드가 사용 중(위 005·006 항목 참고).
  - (2026-12-24 덧붙임) PR #36(`310c6a9`)부터 백엔드는 SQLite를 쓰지 않습니다. 지금은 쓰는 곳 없이 보존만 합니다(design-draft 1장과 같음).
- `db/directory/sync_training.py`: 004 이후 사용하지 않습니다. 삭제된 `account_roles`를 읽으므로 실행하면 실패합니다.
- `grants/directory.sql`: 004 이전 DB 전용입니다.

### 검토 기록

검토 회차와 결과는 아래 "검토와 반영" 절에 적습니다.

### 검토와 반영

1. **1회차**
   - 검토 범위: 설계 원칙, 회원가입·콘텐츠 규칙, SQL, 프론트엔드 호환, 문서와 SQL의 일치, 비밀 정보 포함 여부
   - 고친 것:
     - `grants/directory_004.sql`: `wisync_auth_runtime` 권한 회수를 역할이 있을 때만 하도록 바꿨습니다(새 설치에서 실패하던 문제).
     - 시험: 앱 역할로 콘텐츠 저장, 처리 기록, 작업 삭제(CASCADE)를 확인하는 항목을 추가했습니다(47 → 48개).
     - 매뉴얼 7.2: 미등록 번호를 막는 곳(CHECK와 트리거)을 정확히 적었습니다. 2.2의 불필요한 역할 생성을 지웠습니다.
     - `EMPLOYEE_DIRECTORY.md`: 004 이후 달라진 점 안내를 추가했습니다.
   - 시험 결과: 48개 통과
2. **2회차**
   - 검토 결과: 다시 검토해 SQL 오류, 문서 불일치, 비밀 정보(실제 번호·이름·이메일·비밀번호)를 찾지 못했습니다. 남은 항목은 확인 필요로 표시했습니다.
   - 아래 미검증 항목은 남아 있습니다.
   - 반복을 끝냈습니다.

### 미검증

- 매뉴얼 11장의 `pg_dump`·`pg_restore`·`robocopy`, 3.1장의 `psql` 명령: 시험 환경에 해당 도구가 없어 실행하지 못했습니다. 권한 SQL은 시험 스크립트가 같은 파일을 실행해 확인했습니다.
- `create-admin`, `reset-password`의 대화형 입력(getpass): 함수는 시험했고 CLI 입력 과정은 실행하지 못했습니다.
- 운영 DB 적용: 하지 않았습니다.

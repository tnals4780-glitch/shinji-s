-- 004 이후 앱 서버(가입·로그인·콘텐츠 저장)용 권한. 스키마 소유자가 004 적용 뒤 대상 DB에서 실행합니다.
-- DBA가 NOLOGIN 역할 wisync_app_runtime을 먼저 만들고 앱 서버 로그인에 부여합니다(접속 정보는 환경 변수 DATABASE_URL).
-- 가입은 INSERT (employee_id, password_hash)만 허용하므로 role_code는 항상 기본값 'member'입니다.
-- role_code·admin_login_id는 바꿀 수 없습니다(서버 관리자 ID는 스키마 소유자가 CLI create-admin으로만 생성).
BEGIN;
GRANT USAGE ON SCHEMA wisync TO wisync_app_runtime;

GRANT SELECT (employee_id, employee_number, name, employment_status) ON wisync.employees TO wisync_app_runtime;
GRANT SELECT ON wisync.roles TO wisync_app_runtime;
GRANT SELECT ON wisync.user_accounts TO wisync_app_runtime;
GRANT INSERT (employee_id, password_hash) ON wisync.user_accounts TO wisync_app_runtime;
GRANT UPDATE (password_hash, must_change_password, last_login_at, status) ON wisync.user_accounts TO wisync_app_runtime;
GRANT SELECT, INSERT, DELETE ON wisync.account_sessions TO wisync_app_runtime;
GRANT SELECT, INSERT ON wisync.account_admin_logs TO wisync_app_runtime;

-- manuals(작업지침서)는 지우지 않는다(DELETE 없음). 지우면 FK CASCADE로 생성 콘텐츠·학습 결과·시청 기록·승인본·
-- 검토 기록이 함께 사라진다. 백엔드의 작업 삭제는 wisync_server.manual_work.deleted_at 표시이고, 실제로 지울 때는
-- 스키마 소유자가 백업 뒤 지운다(매뉴얼 3.1의 4번). 예전 파일이 준 DELETE는 이 파일을 다시 실행할 때 REVOKE로 회수한다.
GRANT SELECT, INSERT, UPDATE ON wisync.manuals TO wisync_app_runtime;
REVOKE DELETE ON wisync.manuals FROM wisync_app_runtime;
-- generations만 DELETE를 준다(백엔드가 게시 안 한 예전 생성을 지움, check_db USES도 요구).
-- 콘텐츠·영상·장면·게임·퀴즈 표는 앱이 직접 지우지 않는다. 생성을 지우면 FK CASCADE(표 소유자 권한으로 동작)로
-- 함께 지워지므로 이 표들의 DELETE는 필요 없다. 지우면 학습 결과·시청 기록까지 사라지므로 회수한다.
GRANT SELECT, INSERT, UPDATE, DELETE ON wisync.generations TO wisync_app_runtime;
GRANT SELECT, INSERT, UPDATE ON wisync.contents, wisync.content_videos, wisync.video_scenes, wisync.content_games,
    wisync.quiz_questions, wisync.quiz_choices TO wisync_app_runtime;
REVOKE DELETE ON wisync.contents, wisync.content_videos, wisync.video_scenes, wisync.content_games,
    wisync.quiz_questions, wisync.quiz_choices FROM wisync_app_runtime;
GRANT SELECT, INSERT ON wisync.content_results TO wisync_app_runtime;

GRANT USAGE ON SEQUENCE wisync.user_accounts_id_seq, wisync.account_admin_logs_admin_log_id_seq,
    wisync.manuals_manual_id_seq, wisync.generations_generation_id_seq, wisync.contents_content_id_seq,
    wisync.video_scenes_video_scene_id_seq, wisync.quiz_questions_question_id_seq,
    wisync.quiz_choices_choice_id_seq, wisync.content_results_content_result_id_seq
    TO wisync_app_runtime;

-- 적용 기록(schema_migrations): 서버가 켤 때 적용한 번호의 이름만 읽어, 코드가 모르는 번호나 빠진 번호가 있으면
-- 켜지 않는다(back-end/store.py, check_db.applied). 이름(name) 칼럼의 SELECT만 준다. sha256·applied_at은 읽지 못하고
-- INSERT·UPDATE·DELETE·TRUNCATE도 없다. 표 전체 REVOKE ALL은 칼럼 권한까지 회수하므로, 손으로 더 준 권한이 있어도
-- 다시 실행하면 이 한 칸만 남는다. 표는 postgres.migrate(CLI migrate, store.prepare)가 처음 적용할 때 만든다.
-- 손으로 SQL만 실행해 표가 없는 DB에서는 건너뛴다. 명단 운영자·교환 역할에는 주지 않는다.
DO $$
BEGIN
    IF to_regclass('wisync.schema_migrations') IS NOT NULL THEN
        REVOKE ALL ON wisync.schema_migrations FROM wisync_app_runtime;
        GRANT SELECT (name) ON wisync.schema_migrations TO wisync_app_runtime;
    END IF;
END $$;

-- 004 다음 번호가 만든 표의 권한. 마이그레이션 안에서도 주지만, 앱 역할을 마이그레이션 뒤에 만들었을 때
-- 이 파일을 다시 실행하면 같은 권한이 생긴다. 아직 적용하지 않은 번호의 표나 지운 표는 건너뛴다.
-- 010부터는 새 표의 권한을 마이그레이션 안에 넣지 않고 이 파일에만 둔다.
DO $$
BEGIN
    -- 007 승인 내용·검토 기록: 쌓기만 한다(SELECT·INSERT. UPDATE·DELETE 없음). 007 안의 권한과 같은 범위
    IF to_regclass('wisync.approved_outlines') IS NOT NULL THEN
        GRANT SELECT, INSERT ON wisync.approved_outlines, wisync.review_logs TO wisync_app_runtime;
        GRANT USAGE ON SEQUENCE wisync.review_logs_review_log_id_seq TO wisync_app_runtime;
    END IF;
    -- 008 영상 시청 기록: 처음 연 때와 누구·어느 영상인지는 바꿀 수 없고, 위치와 끝까지 본 때만 고친다. 지우지 않는다.
    IF to_regclass('wisync.video_watches') IS NOT NULL THEN
        GRANT SELECT, INSERT ON wisync.video_watches TO wisync_app_runtime;
        GRANT UPDATE (position_seconds, seen_seconds, watched_at) ON wisync.video_watches TO wisync_app_runtime;
    END IF;
    -- 아래 009 블록: 010이 이 표를 지우므로 지금 DB에서는 건너뛴다. 010을 되돌려 표가 다시 생긴 DB에서
    -- 앱 역할을 나중에 만들었을 때 권한을 다시 주려고 남겨 둔다(010 되돌리기 파일 안의 권한과 같은 범위).
    -- 009 단계 임베딩(AI 검색용): 넣기, 다시 계산한 값으로 덮어쓰기. 매뉴얼·단계 번호는 못 바꾼다.
    -- DELETE는 주지 않는다(AI 코드가 지우지 않음). AI가 지우게 되면 여기에 DELETE를 더한다.
    IF to_regclass('wisync.step_embeddings') IS NOT NULL THEN
        GRANT SELECT, INSERT ON wisync.step_embeddings TO wisync_app_runtime;
        GRANT UPDATE (text_hash, model_digest, embedding) ON wisync.step_embeddings TO wisync_app_runtime;
    END IF;
    -- 013 매뉴얼 그림 목록: 쌓기만 한다(SELECT·INSERT와 번호 시퀀스). 승인한 내용이 가리키는 그림 줄이 바뀌지 않게
    -- UPDATE·DELETE·TRUNCATE는 주지 않고, 다시 실행할 때 손으로 준 것이 있으면 회수한다. 고칠 때는 새 줄을 더한다.
    -- ON CONFLICT DO NOTHING은 INSERT 권한만으로 되지만 DO UPDATE는 UPDATE 권한이 없어 거절된다.
    -- 매뉴얼을 지우면 FK CASCADE(표 소유자 권한)로 함께 지워진다.
    IF to_regclass('wisync.manual_pictures') IS NOT NULL THEN
        GRANT SELECT, INSERT ON wisync.manual_pictures TO wisync_app_runtime;
        REVOKE UPDATE, DELETE, TRUNCATE ON wisync.manual_pictures FROM wisync_app_runtime;
        GRANT USAGE ON SEQUENCE wisync.manual_pictures_picture_id_seq TO wisync_app_runtime;
    END IF;
END $$;
COMMIT;

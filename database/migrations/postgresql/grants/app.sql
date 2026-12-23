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

GRANT SELECT, INSERT, UPDATE, DELETE ON wisync.manuals, wisync.generations, wisync.contents,
    wisync.content_videos, wisync.video_scenes, wisync.content_games,
    wisync.quiz_questions, wisync.quiz_choices TO wisync_app_runtime;
GRANT SELECT, INSERT ON wisync.content_results TO wisync_app_runtime;

GRANT USAGE ON SEQUENCE wisync.user_accounts_id_seq, wisync.account_admin_logs_admin_log_id_seq,
    wisync.manuals_manual_id_seq, wisync.generations_generation_id_seq, wisync.contents_content_id_seq,
    wisync.video_scenes_video_scene_id_seq, wisync.quiz_questions_question_id_seq,
    wisync.quiz_choices_choice_id_seq, wisync.content_results_content_result_id_seq
    TO wisync_app_runtime;
COMMIT;

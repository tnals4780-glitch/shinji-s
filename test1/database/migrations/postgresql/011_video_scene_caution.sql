-- 011: 장면별 주의사항 칸 wisync.video_scenes.caution을 더한다 (010 다음에 적용)
-- 근거: owner 요청(2026-12-28, "주의사항 칸 추가") "video_scenes에 caution 칸 text NOT NULL DEFAULT ''"
--   - AI가 정리한 단계에는 주의사항(caution)이 작업 내용(detail)과 따로 있다(back-end/llm.py:34 Step.caution, 빈 글 기본,
--     4000자까지. ai/README.md:128 "없으면 빈 문자열". origin/develop a567e57 — 다른 팀원 담당).
--   - 지금 백엔드는 장면을 저장할 때 detail만 caption에 넣는다(back-end/courses.py:110). 장면에 주의사항 자리가 없어
--     학습 화면으로 넘어가면 주의사항이 사라진다. 이 칸이 그 자리다. 백엔드가 쓰도록 바꾸는 일은 백엔드 담당.
-- 적용: python -m database.db.directory.cli migrate (WISYNC_MIGRATION_DATABASE_URL, 스키마 소유자)
--       백엔드(back-end/store.py)는 켤 때 migrate를 실행하므로 개발·시험 DB에서는 이 파일도 자동으로 적용된다.
-- 되돌리기: database/rollback/postgresql_011_down.sql (빈 글이 아닌 주의사항이 하나라도 있으면 멈춤)
--
-- 기존 행: 모두 빈 글('')로 채워진다(owner: "예전 장면은 빈 글로 남으면 돼요"). 데이터를 지우거나 옮기지 않는다.
-- 지금 백엔드의 SQL은 이 파일 뒤에도 그대로 동작한다(INSERT에 caution이 없으면 기본값 '').
-- CHECK를 두지 않는다: 같은 표의 글 칸 caption(작업 내용)도 NOT NULL만 있고 빈 글·길이 검사가 없다.
--   빈 글은 "주의사항 없음"이라는 뜻이라 막지 않는다. 길이(4000자)는 백엔드가 받을 때 검사한다(llm.py).
-- 권한: 이 파일에는 GRANT를 넣지 않는다. 앱 역할은 video_scenes 표 전체에 SELECT, INSERT, UPDATE, DELETE를
--       표 단위로 가지므로(grants/app.sql) 새 칼럼도 그대로 읽고 쓴다. grants/app.sql도 바꾸지 않는다.
-- [주의] 011이 적용된 DB를 011 파일이 없는 코드로 켜면
--   "적용된 마이그레이션 파일이 변경되었거나 누락되었습니다." 오류로 멈춘다(내장 서버는 모든 작업 폴더가 같이 쓴다).
--   011은 develop에 넣고 모든 팀원이 같은 날 받는다(매뉴얼 3.8절).

-------------------------------------------------------------------------------
-- 1. 기존 테이블 칼럼 추가
-------------------------------------------------------------------------------

-- video_scenes (PK video_scene_id, FK content_id → content_videos.content_id ON DELETE CASCADE, UQ (content_id, scene_no))
--   caution: 그 장면(단계)의 안전 주의사항. 없으면 빈 글(''). NULL은 받지 않는다.
--   PK·FK·UNIQUE는 바뀌지 않는다. 상수 기본값이라 표를 다시 쓰지 않고 바로 끝난다.
ALTER TABLE wisync.video_scenes
    ADD COLUMN caution text NOT NULL DEFAULT '';

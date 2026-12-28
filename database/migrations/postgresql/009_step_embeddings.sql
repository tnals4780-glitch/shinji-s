-- 009: AI 검색용 단계 임베딩(의미 검색에 쓰는 숫자 목록)의 자리를 wisync에 만든다 (008 다음에 적용)
-- 근거: owner 결정(2026-12-24) "real[]로 다시 짜기" — MSVC 설치 보류 동안 pgvector를 쓰지 않고 PostgreSQL 기본 자료형 real[]로 둔다.
--       AI 담당의 ai/ai/hybrid.py(조회·저장 SQL)와 back-end/tables.sql의 wisync_server.step_embeddings(같은 모양의 표)
--       — 둘 다 2026-12-24 PR #52로 develop에 들어가 있다. 다른 팀원 담당
-- 적용: python -m database.db.directory.cli migrate (WISYNC_MIGRATION_DATABASE_URL, 스키마 소유자)
--       확장 기능이 필요 없다. 백엔드(back-end/store.py)는 켤 때 migrate를 실행하므로 개발·시험 DB에서는 자동으로 적용된다.
-- 되돌리기: database/rollback/postgresql_009_down.sql
--
-- 새 테이블 하나만 만든다. 기존 데이터를 지우거나 옮기지 않는다.
-- 임베딩은 AI 코드가 첫 검색 때 다시 계산해 넣는 값(캐시)이라 wisync_server.step_embeddings의 값은 복사하지 않는다(매뉴얼 9.5절).
-- 검색(유사도 계산)은 DB가 아니라 AI 코드(Python)가 한다. 그래서 PK 말고 다른 인덱스를 두지 않는다.

-------------------------------------------------------------------------------
-- 1. 새 테이블: 단계 임베딩 (매뉴얼의 단계 하나 = 한 줄)
-------------------------------------------------------------------------------

-- step_embeddings (PK (manual_id, step_no))
--   FK manual_id → manuals.manual_id (ON DELETE CASCADE)  주된 부모(매뉴얼 행을 지우면 함께 지움). 다른 FK 없음
--   step_no: 지금 outline의 몇 번째 단계인지(1부터)
--   text_hash: 단계 글의 SHA-256(hashlib.sha256(...).hexdigest(), 소문자 16진수 64자). 글이 바뀌면 다시 계산한다
--   model_digest: 임베딩 모델 파일의 지문(Ollama /api/tags의 digest). 소문자 16진수 64자(2026-12-28 로컬 Ollama에서 확인).
--                 앞에 "sha256:"가 붙은 모양도 받는다(다른 Ollama 판에 대비)
--   embedding: 숫자 목록(real = 4바이트 실수). 1차원, 1~4096개, 첫 번호 1, 빈 칸(NULL)·NaN·무한대·모두 0인 목록은 받지 않는다
--   저장이 CHECK에 걸리면 psycopg 오류가 나는데, hybrid.py의 rank()는 이 오류를 잡지 않아 키워드 검색으로 돌아가지 않고
--   질문하기 요청 전체가 오류로 끝난다. 그래서 정상 값(길이 1로 맞춘 목록)은 모두 통과하도록 느슨하게 둔다.
CREATE TABLE wisync.step_embeddings (
    manual_id bigint NOT NULL REFERENCES wisync.manuals(manual_id) ON DELETE CASCADE,
    step_no integer NOT NULL CHECK (step_no >= 1),
    text_hash text NOT NULL CONSTRAINT step_embeddings_text_hash_check CHECK (text_hash ~ '^[0-9a-f]{64}$'),
    model_digest text NOT NULL
        CONSTRAINT step_embeddings_model_digest_check CHECK (model_digest ~ '^(sha256:)?[0-9a-f]{64}$'),
    embedding real[] NOT NULL CONSTRAINT step_embeddings_embedding_check CHECK (
        array_ndims(embedding) = 1
        AND array_lower(embedding, 1) = 1
        AND cardinality(embedding) BETWEEN 1 AND 4096
        AND array_position(embedding, NULL) IS NULL
        AND NOT ('NaN'::real = ANY (embedding) OR 'Infinity'::real = ANY (embedding)
                 OR '-Infinity'::real = ANY (embedding))
        AND embedding <> array_fill(0::real, ARRAY[cardinality(embedding)])),
    PRIMARY KEY (manual_id, step_no)
);

-------------------------------------------------------------------------------
-- 2. 앱 역할 권한
--    역할이 없으면(시험 DB 등) 건너뛴다. 역할을 나중에 만들었으면 grants/app.sql을 다시 실행한다(같은 권한).
--    줄을 넣고, 다시 계산한 값으로 덮어쓴다(ON CONFLICT DO UPDATE). 매뉴얼 번호와 단계 번호는 바꿀 수 없다.
--    DELETE는 주지 않는다(AI 코드가 지우지 않음, 2026-12-28 owner 결정). 매뉴얼을 지우면 FK CASCADE로 함께 지워진다.
--    AI 코드가 지우게 되면 DB 담당이 grants/app.sql로 다시 준다. 자동 번호가 없어 시퀀스 권한은 필요 없다.
-------------------------------------------------------------------------------
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'wisync_app_runtime') THEN
        GRANT SELECT, INSERT ON wisync.step_embeddings TO wisync_app_runtime;
        GRANT UPDATE (text_hash, model_digest, embedding) ON wisync.step_embeddings TO wisync_app_runtime;
    END IF;
END $$;

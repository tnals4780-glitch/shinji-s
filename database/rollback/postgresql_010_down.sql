-- 010_drop_step_embeddings 되돌리기: 010이 지운 표를 009가 만든 모양 그대로 다시 만들고 010 적용 기록 한 줄을 지운다.
-- 009·008까지 되돌릴 때는 이 파일을 먼저 실행한다. 되돌리기는 높은 번호부터 한다(011 이상이 남아 있으면 멈춤).
-- 다시 만드는 것: 칼럼, CHECK·PK·FK(ON DELETE CASCADE), 앱 역할 권한(wisync_app_runtime 역할이 있을 때만. 009 안의 권한과 같다)
-- [주의] 010을 적용할 때 표는 비어 있었으므로(행이 있으면 010이 멈춤) 돌아오지 않는 값은 없다. 다시 만든 표는 비어 있다.
-- [주의] 백엔드는 켤 때 migrate를 실행하므로, 되돌린 뒤 같은 코드로 서버를 켜면 010이 다시 적용된다.
--   010 파일이 없는 코드로 바꾼 뒤 켠다.
-- 실행: 스키마 소유자로 대상 DB에서 (매뉴얼 "마이그레이션 적용과 되돌리기" 참고)
BEGIN;
SELECT pg_advisory_xact_lock(824178381);

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM wisync.schema_migrations WHERE name = '010_drop_step_embeddings.sql') THEN
        RAISE EXCEPTION '010이 적용되지 않은 DB입니다.';
    END IF;
    IF EXISTS (SELECT 1 FROM wisync.schema_migrations WHERE name > '010_drop_step_embeddings.sql') THEN
        RAISE EXCEPTION '010 다음 마이그레이션이 적용되어 있습니다. 먼저 높은 번호부터 되돌리세요.';
    END IF;
    IF to_regclass('wisync.step_embeddings') IS NOT NULL THEN
        RAISE EXCEPTION '다시 만들 표 wisync.step_embeddings가 이미 있습니다. 손으로 만든 표인지 확인하세요.';
    END IF;
END $$;

-- 009와 같은 표 (009_step_embeddings.sql 1장)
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

-- 앱 역할 권한 (009 2장과 같다. 역할이 없으면 건너뛴다. 역할을 나중에 만들면 grants/app.sql을 다시 실행한다)
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'wisync_app_runtime') THEN
        GRANT SELECT, INSERT ON wisync.step_embeddings TO wisync_app_runtime;
        GRANT UPDATE (text_hash, model_digest, embedding) ON wisync.step_embeddings TO wisync_app_runtime;
    END IF;
END $$;

DELETE FROM wisync.schema_migrations WHERE name = '010_drop_step_embeddings.sql';
COMMIT;

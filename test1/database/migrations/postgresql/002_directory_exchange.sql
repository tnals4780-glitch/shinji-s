-- 기업별 인사 원본 교환 설정·대응표·반입 영수증 (001 다음에 적용)
-- 독립 설치 하나에 하나의 인사 원본만 허용한다. 파일이 대상을 선택할 수 없다.
CREATE TABLE wisync.exchange_installation (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    company text NOT NULL CHECK (btrim(company) <> ''),
    source_system text NOT NULL CHECK (btrim(source_system) <> ''),
    profile text NOT NULL CHECK (profile IN ('A','B')),
    inbox text NOT NULL CHECK (btrim(inbox) <> ''),
    employee_width integer CHECK (employee_width BETWEEN 1 AND 64),
    department_width integer CHECK (department_width BETWEEN 1 AND 64),
    UNIQUE(company,source_system)
);
CREATE TABLE wisync.exchange_identity (
    company text NOT NULL, source_system text NOT NULL, source_id text NOT NULL,
    employee_id bigint NOT NULL UNIQUE REFERENCES wisync.employees(id),
    PRIMARY KEY(company,source_system,source_id),
    FOREIGN KEY(company,source_system) REFERENCES wisync.exchange_installation(company,source_system)
);
CREATE TABLE wisync.exchange_receipt (
    company text NOT NULL, source_system text NOT NULL, batch_key text NOT NULL,
    schema_version text NOT NULL, file_sha256 text NOT NULL,
    import_id bigint NOT NULL UNIQUE REFERENCES wisync.employee_import_batches(id),
    PRIMARY KEY(company,source_system,batch_key),
    UNIQUE(company,source_system,file_sha256),
    FOREIGN KEY(company,source_system) REFERENCES wisync.exchange_installation(company,source_system)
);

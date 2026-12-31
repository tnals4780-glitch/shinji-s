-- 설치 설정은 소유자만 관리한다. 기업별로 별도 운영자 로그인을 사용한다.
BEGIN;
GRANT SELECT ON wisync.exchange_installation TO wisync_directory_operator;
GRANT SELECT, INSERT ON wisync.exchange_identity, wisync.exchange_receipt TO wisync_directory_operator;
COMMIT;

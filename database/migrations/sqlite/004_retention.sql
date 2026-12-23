-- 7일 보관 후 자동 삭제 (spec: Front_end/pages/prototype/screens-spec.js 홈·다운로드 "기준")
-- kept_from: 보관 기간을 세기 시작한 때. 새 지침서는 비워 두고 created를 쓴다.
--            이 업데이트 전에 올린 지침서는 바로 지워지지 않게 지금부터 센다.
-- downloaded: 결과물을 처음 받은 때. 받으면 그때부터 7일. 다시 받아도 바뀌지 않는다.
-- extended: 확인 중일 때 한 번 7일 연장했는지 (0/1)
ALTER TABLE manuals ADD COLUMN kept_from REAL;
ALTER TABLE manuals ADD COLUMN downloaded REAL;
ALTER TABLE manuals ADD COLUMN extended INTEGER NOT NULL DEFAULT 0;
UPDATE manuals SET kept_from = CAST(strftime('%s', 'now') AS REAL);

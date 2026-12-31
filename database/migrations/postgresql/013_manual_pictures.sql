-- 013: 작업지침서 그림(작업 위치 사진 등)의 자리 목록 wisync.manual_pictures를 만든다 (012 다음에 적용)
-- 근거: 팀원 요청(owner가 2026-12-31 전달) "작업지침서의 그림을 단계마다 보여 주고, 관리자가 어떤 그림이 어느 단계 것인지
--   확인하고 고칠 수 있게 그림 목록을 저장할 표 하나". 그림 한 개 = 한 줄.
--   - 그림 파일은 DB에 넣지 않고 파일 경로 칸도 두지 않는다. 원문 PDF(manuals.source_path)에서 이 자리를 잘라 보여 준다.
--   - 단계와 그림을 잇는 일(outline 단계마다 그림 번호를 적고 approved_outlines에도 남김)은 이 파일에 없다.
--     outline은 JSON이라 그 안의 그림 번호는 FK가 아니다. 백엔드가 저장·승인할 때 확인한다(매뉴얼 9.8절, 다른 팀원 담당).
-- 적용: python -m database.db.directory.cli migrate (WISYNC_MIGRATION_DATABASE_URL, 스키마 소유자)
--       백엔드(back-end/store.py)는 소유자 접속 주소가 있으면 켤 때 migrate를 실행하므로 개발·시험 DB에서는 자동으로 적용된다.
-- 되돌리기: database/rollback/postgresql_013_down.sql (그림 줄이 하나라도 있으면 멈춤)
--
-- 새 테이블 하나만 만든다. 기존 표·데이터는 바꾸거나 옮기지 않는다. 지금 백엔드는 이 표를 쓰지 않는다(2026-12-31 origin/develop 7b83699).
-- 권한: 이 파일에는 GRANT를 넣지 않는다(010부터 앱 권한은 grants/app.sql에만 둔다. 백엔드가 켤 때마다 실행).
-- [주의] 013이 적용된 DB를 013 파일이 없는 코드로 켜면
--   "적용된 마이그레이션 파일이 변경되었거나 누락되었습니다." 오류로 멈춘다(내장 서버는 모든 작업 폴더가 같이 쓴다).
--   013은 develop에 넣고 모든 팀원이 같은 날 받는다(매뉴얼 3.9절).

-------------------------------------------------------------------------------
-- 1. 새 테이블: 매뉴얼 그림 목록 (그림 하나 = 한 줄, 쌓기만 함)
-------------------------------------------------------------------------------

-- manual_pictures (PK picture_id)
--   FK manual_id → manuals.manual_id (ON DELETE CASCADE)  주된 부모(매뉴얼 행을 지우면 그 매뉴얼의 그림 줄도 지움). 다른 FK 없음
--   UQ (manual_id, page_no, x0, y0, x1, y1, label): 같은 매뉴얼의 같은 쪽, 같은 자리, 같은 이름은 한 줄만(요청 2).
--      label을 넣은 까닭: owner 결정(2026-12-31, "이름도 고칠 수 있게 중복 기준에 label 넣어줘"). 앱은 UPDATE를 못 하므로(요청 3)
--      같은 자리의 이름만 고칠 때도 새 줄을 더한다. 그래서 같은 자리에 이름이 다른 줄이 여러 개 있을 수 있고,
--      어느 줄을 쓰는지는 outline의 그림 번호(picture_id)가 정한다. label은 NOT NULL이라 이름 없는 그림('')도 중복이 막힌다.
--      이름을 A → B → A로 되돌리면 새 줄은 막히므로 예전 A 줄의 picture_id를 SELECT로 찾아 다시 쓴다(매뉴얼 9.8절).
--      이 UNIQUE가 manual_id로 시작하므로 FK 조회(매뉴얼 삭제 CASCADE, 매뉴얼별 그림 목록)에 이 인덱스를 쓴다. 따로 인덱스를 두지 않는다.
--   page_no: 원문 PDF의 쪽 번호(1부터)
--   x0, y0, x1, y1: 그 쪽의 왼쪽 위 모서리에서 잰 자리(pt = 1/72인치. pdfplumber의 x0·top·x1·bottom과 같은 방향).
--      (x0, y0) = 왼쪽 위, (x1, y1) = 오른쪽 아래. numeric(7,2): 소수 셋째 자리는 저장할 때 반올림된다(0.005 → 0.01).
--      0 이상, x0 < x1, y0 < y1(폭·높이 0 불가, 반올림한 값으로 검사). NaN은 막는다. Infinity는 numeric(7,2)가 받지 않는다.
--      99999.99까지 들어간다(PDF 쪽 크기 한계 14400pt보다 크다). 쪽 크기를 넘는지는 DB가 모르므로 저장하는 쪽이 확인한다.
--   label: 원문에 적힌 그림 이름(예: '작업 위치'). 없으면 빈 글(''). NULL은 받지 않는다. 앞뒤 공백은 DB가 다듬지 않는다
--      (' 작업 위치'와 '작업 위치'는 다른 이름으로 들어간다. 저장하는 쪽이 다듬는다).
--      200자까지: manuals.title·백엔드 Step.image(그림 이름)와 같은 한도. UNIQUE(btree) 인덱스 한 줄의 한도(약 2.7KB)보다 작다
--      (한글 200자 = UTF-8 600바이트. 4바이트 글자 200자도 800바이트).
--   created_at: 넣은 때
--   고치기: 앱은 UPDATE·DELETE 권한이 없다. 승인한 내용이 가리키는 그림 줄은 바뀌지 않고, 자리나 이름을 고칠 때는 새 줄을 더한다(요청 3).
CREATE TABLE wisync.manual_pictures (
    picture_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    manual_id bigint NOT NULL REFERENCES wisync.manuals(manual_id) ON DELETE CASCADE,
    page_no integer NOT NULL CONSTRAINT manual_pictures_page_no_check CHECK (page_no >= 1),
    x0 numeric(7, 2) NOT NULL,
    y0 numeric(7, 2) NOT NULL,
    x1 numeric(7, 2) NOT NULL,
    y1 numeric(7, 2) NOT NULL,
    label text NOT NULL DEFAULT '' CONSTRAINT manual_pictures_label_check CHECK (length(label) <= 200),
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    -- NaN은 numeric에서 어떤 수보다 크다고 비교되므로 x1·y1이 NaN이 아닌지 따로 본다(x0·y0의 NaN은 x0 < x1에서 걸린다)
    CONSTRAINT manual_pictures_box_check CHECK (
        x0 >= 0 AND y0 >= 0 AND x0 < x1 AND y0 < y1
        AND x1 <> 'NaN'::numeric AND y1 <> 'NaN'::numeric),
    CONSTRAINT manual_pictures_place_key UNIQUE (manual_id, page_no, x0, y0, x1, y1, label)
);

"""쪽 제목과 "2. 작업 순서"를 빠진 작업으로 알리지 않는 시험. DB와 실제 모델 없이 돈다. 실행: python -m unittest discover -s tests -p test_titles.py"""
import re
import unittest

from PIL import Image

from ai.llm.pdf_vision import IMAGE_LOCATOR_SUFFIX
from ai.manuals import analyze_sections
from pdf_maker import placed_pdf
from test_batches import FakeModel, page

TABLE = "순번 | 작업 내용 | 공구\n1 | 커버를 연다. | 드라이버\n2 | 볼트를 조인다. | 토크 렌치"
LEFT, NUMBERED = "어느 단계에도 포함되지 않은 원문을 확인하세요.", "번호가 있는 원문이 단계에서 누락됐습니다."


def title(pages):
    return f"쪽 제목으로 보고 단계에 넣지 않은 글이 있는 쪽: {pages}쪽. 작업이 적혀 있는지 원문에서 확인해 주세요."


def picture(number, text=TABLE):
    return {"locator": f"PDF {number}쪽{IMAGE_LOCATOR_SUFFIX}", "text": text}


def read(*sections, miss=r"$^", pdf=None):
    """번호 행, 표의 행, 문장을 한 단계씩으로 답하는 모델. "작업 순서"와 miss에 맞는 행은 고르지 않는다."""
    model = FakeModel(steps=lambda data: [
        {"first": row["id"], "last": row["id"], "facts": None} for row in data["lines"]
        if (row["id"] in data["numbered_line_ids"] or "|" in row["text"] or row["text"].endswith("다."))
        and not re.search(rf"작업 순서$|{miss}", row["text"])])
    return analyze_sections(list(sections), model.client, pdf)


class TitleTest(unittest.TestCase):
    def test_title_caution_and_a_table_in_a_picture(self):
        pages = [(page(n, name, f"문서번호 T-10{n} · 개정 1", "주의: 장갑을 착용한다.", "2. 작업 순서"), picture(n)) for n, name in ((1, "필터 교체"), (2, "송풍기 점검"), (3, "유압 장치"), (7, "덮개 분해"))]
        steps, notes = read(*[section for pair in pages for section in pair])
        self.assertEqual((len(steps), notes), (12, [title("1~3, 7")]))

    def test_no_step_in_the_letters(self):
        self.assertEqual(read(page(1, "필터 교체", "2. 작업 순서"), picture(1))[1], [title("1")])

    def test_title_above_numbered_work(self):
        for rows in (("필터 교체",), ("필터 교체", "작업 순서"), ("필터 교체", "주의: 장갑을 착용한다.")):
            with self.subTest(rows=rows):
                self.assertEqual(read(page(1, *rows, "1. 커버를 연다.", "2. 볼트를 조인다."))[1], [title("1")])

    def test_nothing_was_read_below_the_order_heading(self):
        rows = "필터 교체", "주의: 장갑을 착용한다.", "2. 작업 순서"
        kept = [f"PDF 1쪽 1행: {LEFT}", f"PDF 1쪽 3행: {NUMBERED}"]
        self.assertEqual(read(page(1, *rows))[1], kept)
        self.assertEqual(read(page(1, *rows), page(2, "1. 커버를 연다."), picture(2))[1], kept)  # 다른 쪽의 그림
        self.assertEqual(read(page(1, *rows), picture(1, "주의: 젖은 손으로 만지지 않는다."))[1], kept)  # 그림에서 주의사항만 읽었다
        self.assertEqual(read(page(1, "필터 교체", "2. 작업 순서"), page(2, "1. 커버를 연다."))[1],
                         [f"PDF 1쪽 1행: {LEFT}", f"PDF 1쪽 2행: {NUMBERED}", "PDF 1쪽 1행부터 작업 단계를 확인할 수 없습니다."])

    def test_model_takes_the_order_heading_for_a_step(self):
        for rows in (("필터 교체", "2. 작업 순서"), ("필터 교체", "1. 전원을 내린다.", "2. 작업 순서")):
            with self.subTest(rows=rows):
                self.assertEqual(analyze_sections([page(1, *rows)], FakeModel().client)[1], [f"PDF 1쪽 1행: {LEFT}"])

    def test_missing_work_is_still_told(self):
        for row in ("3. 볼트 체결", "3. 볼트를 25 N·m로 조인다."):
            for extra in ((), (picture(1),)):
                with self.subTest(row=row, extra=bool(extra)):
                    notes = read(page(1, "필터 교체", "2. 커버를 연다.", row, "4. 전원을 켠다."), *extra, miss=re.escape(row))[1]
                    self.assertEqual(notes, [f"PDF 1쪽 3행: {NUMBERED}", title("1")])

    def test_name_of_work_that_is_not_at_the_top(self):
        for rows, missing in ((("필터 교체", "커버 분리", "1. 볼트를 조인다."), 2), (("주의: 장갑을 착용한다.", "커버 분리", "1. 볼트를 조인다."), 2),
                              (("1. 볼트를 조인다.", "커버 분리"), 2), (("필터 교체", "커버 분리", "2. 작업 순서"), 2)):
            with self.subTest(rows=rows):
                notes = read(page(1, *rows), picture(1))[1]
                self.assertIn(f"PDF 1쪽 {missing}행: {LEFT}", notes)
                self.assertEqual(notes, [f"PDF 1쪽 {missing}행: {LEFT}", *([title("1")] if rows[0] == "필터 교체" else []) ] if rows[-1] != "2. 작업 순서" else
                                 [f"PDF 1쪽 {missing}행: {LEFT}", "PDF 1쪽 1행부터 작업 단계를 확인할 수 없습니다.", title("1")])

    def test_top_row_that_may_not_be_a_title(self):
        for row in ("공회전 10분", "M8 볼트 4개", "토크 25 N·m"):
            with self.subTest(row=row):
                notes = read(page(1, row, "1. 커버를 연다."))[1]
                self.assertEqual(len(notes), 1)
                self.assertTrue(notes[0].startswith("PDF 1쪽 1행: "))

    def test_row_below_a_picture_or_a_table(self):
        """원본에서 큰 그림이나 표가 위에 있으면 글의 첫 행이어도 쪽 제목이 아니다."""
        rows, gray = ("커버 분리", "1. 볼트를 조인다."), Image.new("RGB", (40, 20), "gray")
        grid = [("칸", 40 + 100 * at, 40, 140 + 100 * at, 60) for at in range(2)] + [("글", 45, 45, "부품"), ("글", 145, 45, "수량")]
        sheet = {"locator": "PDF 1쪽 1번 표", "text": "부품 | 수량"}
        for name, above, other, told in (("그림이 위", [("그림", 40, 40, 440, 240, gray)], picture(1), LEFT), ("표가 위", grid, sheet, LEFT),
                                         ("작은 로고가 위", [("그림", 40, 40, 90, 60, gray)], picture(1), ""), ("위에 없음", [], picture(1), "")):
            with self.subTest(name):
                pdf = placed_pdf([*above, *(("글", 40, 300 + 30 * at, text) for at, text in enumerate(rows)), ("그림", 40, 400, 440, 600, gray)])
                self.assertEqual(read(page(1, *rows), other, pdf=pdf)[1], [f"PDF 1쪽 1행: {told}" if told else title("1")])
        self.assertEqual(read(page(1, *rows), picture(1), pdf=b"broken")[1], [f"PDF 1쪽 1행: {LEFT}"])  # 자리를 모르면 그대로 알린다


if __name__ == "__main__":
    unittest.main()

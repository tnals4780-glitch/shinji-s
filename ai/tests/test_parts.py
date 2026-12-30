"""제목·주의사항·내용 나누기 시험. DB와 실제 모델 없이 돈다. 실행: python -m unittest discover -s tests -p test_parts.py"""
import json
import unicodedata
import unittest
from unittest import mock

import httpx

from ai.llm import pdf_vision
from ai.llm.local import OllamaClient
from ai.llm.pdf_parts import (
    Parts, caution_rows, heading_text, is_caution, is_caution_heading, marker, parts_of, read_layout, split_rows, whole_sentences,
)
from ai.llm.pdf_retrieval import answer_pdf_question_pages
from ai.manuals import analyze_sections

# 공정표 한 장. 넓은 칸은 병합된 자리를 merged_cells로 함께 준다. 이름과 값은 모두 지어낸 것이다.
FORM_ROWS = [
    "공정명 |  | 받침 조립. |  |  |  |  | ",
    "사용 자재 |  | 품명 |  | 규격 |  | 수량 | 작 업 위 치 (사진)",
    "받침 |  | BR-10 |  | - |  | 1EA | ",
    "고정 및 체결 자재. |  |  |  |  |  |  | ",
    "M8X25 육각 볼트 |  | 2EA |  | M8 와셔 |  | 4EA | ",
    "BOLT TORQUE |  | Target Time |  | TOOL |  | Note | ",
    "13.5 N·m |  | 1.0분 |  | 1 | 전동 드릴 | 1 | 받침 라벨 확인할 것.",
    " |  |  |  | 2 | M8 토크렌치 | 2 | (받침 방향 주의할 것.)",
]
FORM_MERGED = [[1, 2], *([1, column] for column in range(4, 9)), [2, 2], [2, 4], [2, 6], [3, 2], [3, 4], [3, 6],
               *([4, column] for column in range(2, 8)), [5, 2], [5, 4], [5, 6], [6, 2], [6, 4], [6, 6], [6, 8], [7, 2], [7, 4]]
TASKS = "\n".join((
    "1. 전원 차단", "1) 차단기를 내린다.", "2) 잔류 전압을 확인한다. ※ 젖은 손으로 만지지 말 것",
    "2. 냉각팬 고정", "1) M8 볼트를 12.5 N·m로 조인다.", "주의: 날개를 손으로 돌리지 않는다.",
    "주의사항", "- 보호구를 착용한다.", "- 통전 중에는 덮개를 열지 않는다."))


def page(text, number=1, **extra):
    return {"locator": f"PDF {number}쪽", "text": text, **extra}


def form(number=1, **changed):
    """공정표 한 장. changed는 {"행 번호": 새 행}."""
    rows = [changed.get(f"r{index}", row) for index, row in enumerate(FORM_ROWS, 1)]
    return {"locator": f"PDF {number}쪽 1번 표", "text": "\n".join(rows), "merged_cells": FORM_MERGED, "merged_down": []}


class FakeModel:
    """번호마다 한 단계로 묶는 가짜 모델. steps와 review로 다른 답을 준다."""

    def __init__(self, steps=None, review=None):
        self.steps, self.review, self.lines, self.pairs, self.evidence = steps, review, [], [], []
        self.client = OllamaClient(transport=httpx.MockTransport(self._handle))

    def _handle(self, request):
        data = json.loads(json.loads(request.content)["messages"][1]["content"])
        if "pairs" in data:
            self.pairs += data["pairs"]
            result = self.review(data["pairs"]) if self.review else {"conflicts": [], "references": []}
        elif "titles" in data:  # 기계 이름이 든 장 제목을 고르는 질문
            result = {"machines": []}
        elif "left" in data:  # 같은 물건인지 묻는 질문
            result = {"left_part": "가", "right_part": "나", "answer": "same"}
        elif "lines" in data:
            self.lines += data["lines"]
            ids, starts = [row["id"] for row in data["lines"]], data["numbered_line_ids"]
            ends = [ids[ids.index(start) - 1] for start in starts[1:]] + ids[-1:]
            result = {"steps": self.steps(data) if self.steps else
                      [{"first": first, "last": last, "facts": None} for first, last in zip(starts, ends)]}
        else:
            self.evidence.append(data["evidence"])
            result = {"evidence_ids": [int(key) for key in data["evidence"]]}
        return httpx.Response(200, json={"done": True, "done_reason": "stop", "message": {
            "role": "assistant", "content": json.dumps(result, ensure_ascii=False)}})


def three(step):
    return step["title"], step["detail"], step["caution"]


class SentenceTest(unittest.TestCase):
    def test_cautions_are_recognized(self):
        for text in ("주의: 맨손으로 만지지 않는다.", "(받침 방향 주의할 것.)", "전원을 켠 채 분해해서는 안 된다.", "감전의 위험이 있다.",
                     "부품이 손상될 수 있다.", "[경고] 고온 주의", "⚠ 전원을 끄고 작업한다.", "※ 반드시 전원을 차단할 것",
                     "냉각팬 날개를 손으로 돌리지 않는다.", "5 °C 이하에서 작업하지 않는다.", "과토크 주의", "젖은 손으로 만지지 말 것",
                     "화기 엄금", "관계자 외 출입 금지", "손을 넣지 마십시오.", "이물질이 들어가지 않도록 주의한다.", "주의! 고압 전류",
                     "안전수칙: 보안경을 착용한다.", "WARNING: High voltage", "Do not touch the terminal.", "작업 중 화상 우려가 있음"):
            with self.subTest(text):
                self.assertTrue(is_caution(text))

    def test_work_state_and_document_notices_are_not_cautions(self):
        """값이 든 작업 지시가 주의사항이 되면 고칠 수 없게 되므로 내용으로 둔다."""
        for text in ("새지 않는지 확인한다.", "표시등이 켜지지 않는다.", "볼트가 풀리지 않도록 조인다.",
                     "12.5 N·m로 조이되 더 조이지 않는다.", "10 N·m를 넘지 않는다.", "경고등을 확인한다.", "주의 깊게 확인한다.",
                     "주의사항: 없음", "작업 전 전원을 차단할 것.", "받침을 장착할 것.", "(TORQUE 작업할 것.)", "M8 볼트를 12 N·m로 조인다.",
                     "위험물 보관함을 연다.", "경고 표시를 붙인다.", "부주의한 작업을 기록한다.", "무단 복제 및 배포를 금지합니다."):
            with self.subTest(text):
                self.assertFalse(is_caution(text))

    def test_heading_rows(self):
        for text in ("※ 주의사항", "3. 안전 수칙", "[주의]", "작업 시 주의사항", "■ 경고"):
            with self.subTest(text):
                self.assertTrue(is_caution_heading(text))
        for text in ("안전 작업", "주의 깊게", "위험물", "주의: 전원을 끈다."):
            with self.subTest(text):
                self.assertFalse(is_caution_heading(text))
        for text, title in (("볼트 체결", "볼트 체결"), ("[전원 차단]", "전원 차단"), ("분전함", "분전함"),
                            ("M8 볼트를 조인다", ""), ("규격: M8", ""), ("12.5 N·m", ""), ("2024-01-02", ""), ("화기 엄금", "")):
            with self.subTest(text):
                self.assertEqual(heading_text(text), title)


class SplitTest(unittest.TestCase):
    def check(self, rows, *parts, **known):
        with self.subTest(rows=rows):
            self.assertEqual(split_rows(rows, **known), Parts(*parts))

    def test_body_text(self):
        self.check(["1. 볼트 체결", "M8 볼트를 12 N·m로 조인다.", "※ 과토크 주의"],
                   "볼트 체결", "M8 볼트를 12 N·m로 조인다.", "※ 과토크 주의")
        self.check(["1. M8 볼트를 12 N·m로 조인다. 주의: 과토크 금지."],
                   "M8 볼트를 12 N·m로 조인다.", "1. M8 볼트를 12 N·m로 조인다.", "주의: 과토크 금지.")
        self.check(["1. 볼트 체결: M8 볼트를 12 N·m로 조인다. (받침 방향 주의할 것.)"],
                   "볼트 체결", "M8 볼트를 12 N·m로 조인다.", "(받침 방향 주의할 것.)")
        self.check(["2) 커버를 덮는다."], "전원 차단", "2) 커버를 덮는다.", "", title="전원 차단")

    def test_step_with_only_a_caution_has_no_content(self):
        self.check(["주의: 젖은 손으로 만지지 않는다."], "주의: 젖은 손으로 만지지 않는다.", "", "주의: 젖은 손으로 만지지 않는다.")

    def test_table_columns(self):
        self.check(["1 | 커버 조립 | M4 | 2.5 N·m | 과토크 주의"],
                   "커버 조립", "작업내용: 커버 조립\n규격: M4\n토크: 2.5 N·m", "과토크 주의", header="번호 | 작업내용 | 규격 | 토크 | 주의사항")
        self.check(["1 | 커버 조립. 손을 넣지 말 것. | M4 | 2.5 N·m"],
                   "커버 조립.", "작업내용: 커버 조립.\n규격: M4\n토크: 2.5 N·m", "손을 넣지 말 것.", header="번호 | 작업내용 | 규격 | 토크")
        self.check(["1 | 커버 조립 | 커버를 덮고 볼트를 조인다. | M4 | -"],
                   "커버 조립", "작업내용: 커버를 덮고 볼트를 조인다.\n규격: M4", "", header="번호 | 공정명 | 작업내용 | 규격 | 주의사항")

    def test_hint_only_finds_source_text(self):
        """모델이 고른 주의사항은 규칙이 놓친 문장을 찾는 데만 쓰고, 글과 작업 값은 원문을 따른다."""
        rows = ["1. 덮개를 연다.", "작업 중 보안경 착용.", "볼트를 12 N·m로 조인다."]
        self.assertEqual(split_rows(rows).caution, "")
        self.assertEqual(split_rows(rows, hint="작업 중 보안경 착용").caution, "작업 중 보안경 착용.")
        for hint in ("보호 장비를 꼭 쓴다.", "볼트를 12 N·m로 조인다.", "1. 덮개를 연다."):
            with self.subTest(hint):
                self.assertEqual(split_rows(rows, hint=hint).caution, "")

    def test_nothing_is_lost_or_rewritten(self):
        rows = ["3.  배선  연결", "단자에 전선을 넣고", "나사를 조인다. 감전의 위험이 있다. 피복이 손상되지 않았는지 확인한다.", "[주의] 통전 금지"]
        parts = split_rows(rows)
        self.assertEqual(parts.title, "배선 연결")
        self.assertEqual(parts.caution, "감전의 위험이 있다.\n[주의] 통전 금지")
        plain = lambda text: sorted("".join(text.split()))
        self.assertEqual(plain("3." + parts.title + parts.detail + parts.caution), plain("".join(rows)))


class LayoutTest(unittest.TestCase):
    def test_headings_name_the_steps_below(self):
        layout = read_layout(page(TASKS))
        self.assertEqual(layout.headings, {1: "전원 차단", 4: "냉각팬 고정"})
        self.assertEqual([row["id"] for row in layout.rows], [2, 3, 5, 6])
        self.assertEqual([layout.titles[number] for number in (2, 3, 5, 6)], ["전원 차단"] * 2 + ["냉각팬 고정"] * 2)
        self.assertEqual([(block.first, block.last, block.parts) for block in layout.blocks],
                         [(7, 9, Parts("주의사항", "", "- 보호구를 착용한다.\n- 통전 중에는 덮개를 열지 않는다."))])

    def test_numbered_work_under_a_caution_heading_stays_work(self):
        self.assertEqual(read_layout(page("주의사항\n1. 덮개를 연다.\n2. 퓨즈를 교체한다.")).blocks, [])
        block, = read_layout(page("주의사항\n1. 반드시 전원을 끈다.\n2. 장갑을 낀다.\n작업 순서\n1. 덮개를 연다.\n2. 퓨즈를 교체한다.")).blocks
        self.assertEqual((block.first, block.last), (1, 3))

    def test_caution_rows(self):
        self.assertEqual(caution_rows(TASKS.splitlines()), ({3, 6, 8, 9}, {7}))


class FormTest(unittest.TestCase):
    def test_one_sheet_is_one_step(self):
        layout = read_layout(form())
        self.assertEqual((layout.rows, len(layout.blocks)), ([], 1))
        block = layout.blocks[0]
        self.assertEqual(block.parts.title, "받침 조립.")
        self.assertEqual(block.parts.caution, "(받침 방향 주의할 것.)")
        self.assertEqual(block.parts.detail.splitlines(), [
            "사용 자재: 받침 | 품명: BR-10 | 규격: - | 수량: 1EA", "고정 및 체결 자재: M8X25 육각 볼트 2EA | M8 와셔 4EA",
            "BOLT TORQUE: 13.5 N·m", "Target Time: 1.0분", "TOOL: 전동 드릴 | M8 토크렌치", "Note: 받침 라벨 확인할 것."])
        self.assertEqual(block.facts, {"part": "BR-10", "tool": "전동 드릴 | M8 토크렌치"})

    def test_ordinary_work_table_is_not_a_form(self):
        rows = "번호 | 공정명 | 작업내용 | 규격\n1 | 커버 조립 | 커버를 덮는다. | M4\n2 | 배선 | 전선을 꽂는다. | M5"
        self.assertEqual(read_layout(page(rows)).blocks, [])


class MarkerTest(unittest.TestCase):
    def test_every_sign_at_the_start_of_a_row(self):
        """어떤 글자로 시작해도 멈추지 않는다. 대소문자를 가리지 않는 식에서 "Ⅳ"가 "ⅳ"에 맞아 멈춘 적이 있다."""
        signs = [chr(code) for code in range(0x20, 0x10000) if unicodedata.category(chr(code))[0] in "NSP" or 0x2100 <= code < 0x3300]
        for sign in signs:
            for text in (f"{sign}. 배선 작업", f"{sign} 배선 작업", f"({sign}) 배선 작업", f"{sign}-1 배선 작업"):
                marker(text)
        for text, want in (("Ⅳ. 배선", ("Ⅰ", 4, "배선")), ("Ⅰ. 개요", ("Ⅰ", 1, "개요")), ("ⅳ. 배선", ("⑴", 4)), ("Ⓐ 덮개", ("", 0, "Ⓐ 덮개"))):
            with self.subTest(text=text):
                self.assertEqual(marker(text)[:len(want)], want)

    def test_document_with_roman_numbers(self):
        steps, _ = analyze_sections([page("Ⅰ. 개요\nⅣ. 배선\n1. 전선을 끼운다.\n2. 덮개를 닫는다.")], FakeModel().client)
        self.assertEqual([(step["title"], step["quote"].splitlines()[-1]) for step in steps], [("배선", "1. 전선을 끼운다."), ("배선", "2. 덮개를 닫는다.")])

    def test_roman_numbers_in_plain_letters(self):
        """"II. 조립"은 "Ⅱ. 조립"과 같다."""
        rows = ["{}. 준비", "1. 전원을 내린다.", "2. 덮개를 연다.", "{}. 조립", "1. 축을 끼운다.", "{}. 시운전", "1. 전원을 올린다."]
        read = lambda *rows: [(step["title"], step["quote"].splitlines()[-1], step["issues"]) for step in analyze_sections([page("\n".join(rows))], FakeModel().client)[0]]
        for signs in (("I", "II", "III"), ("Ⅰ", "Ⅱ", "Ⅲ"), ("A", "B", "C")):
            with self.subTest(signs=signs):
                names = iter(signs)
                self.assertEqual(read(*(row.format(next(names)) if "{" in row else row for row in rows)),
                                 [("준비", rows[1], []), ("준비", rows[2], []), ("조립", rows[4], []), ("시운전", rows[6], [])])
        for text, want in (("IV. 배선", ("Ⅰ", 4)), ("V. 시운전", ("Ⅰ", 5)), ("XII. 보관", ("Ⅰ", 12)), ("A. 준비", ("A.", 1)), ("I/O 점검", ("", 0)), ("V-벨트 교체", ("", 0))):
            with self.subTest(text=text):
                self.assertEqual(marker(text)[:2], want)
        # A부터 이어 센 목록의 I는 아홉째 글자다. "H. 축 조립"이 I의 제목이 되어 사라지지 않는다.
        rows = [*(f"{sign}. 볼트를 {turn}번 돌린다." for turn, sign in enumerate("ABCDEFG", 1)), "H. 축 조립", "I. 볼트를 조인다.", "J. 덮개를 닫는다."]
        self.assertEqual(read(*rows), [(row[3:], row, []) for row in rows])

    def test_step_before_a_new_chapter(self):
        """"3. 통로 확보"는 다음 장 "Ⅱ. 벨트 교체"의 윗제목이 아니다."""
        rows = ["Ⅰ. 준비", "1. 전원 차단", "2. 덮개 분리", "3. 통로 확보", "Ⅱ. 벨트 교체", "1. 벨트를 뺀다.", "2. 벨트를 끼운다."]
        steps, notes = analyze_sections([page("\n".join(rows))], FakeModel().client)
        self.assertEqual([(step["title"], step["quote"].splitlines()[-1]) for step in steps], [("준비", row) for row in rows[1:4]] + [("벨트 교체", row) for row in rows[5:]])
        self.assertEqual(notes, [])


class AnalysisTest(unittest.TestCase):
    def analyze(self, *sections, **answers):
        self.model = FakeModel(**answers)
        return analyze_sections(list(sections), self.model.client)

    def test_document_is_divided_in_three(self):
        outline, warnings = self.analyze(page(TASKS), form(2))
        self.assertEqual([three(step) for step in outline], [
            ("전원 차단", "1) 차단기를 내린다.", ""),
            ("전원 차단", "2) 잔류 전압을 확인한다.", "※ 젖은 손으로 만지지 말 것"),
            ("냉각팬 고정", "1) M8 볼트를 12.5 N·m로 조인다.", "주의: 날개를 손으로 돌리지 않는다."),
            ("주의사항", "", "- 보호구를 착용한다.\n- 통전 중에는 덮개를 열지 않는다."),
            ("받침 조립.", read_layout(form(2)).blocks[0].parts.detail, "(받침 방향 주의할 것.)")])
        self.assertEqual((warnings, [step["issues"] for step in outline]), ([], [[]] * 5))
        self.assertTrue(all(step["ordered"] for step in outline))
        self.assertEqual([row["id"] for row in self.model.lines], [2, 3, 5, 6])  # 공정표와 제목 행은 모델에 보내지 않는다

    def test_model_cannot_change_titles_or_cautions(self):
        """모델이 제목이나 주의사항을 바꿔 답해도 원문 글자가 저장된다."""
        def reworded(data):
            return [{"first": row, "last": row, "facts": {"title": "전원을 확실히 끄기", "caution": "젖은 손을 조심하세요"}}
                    for row in data["numbered_line_ids"]]

        outline, _ = self.analyze(page(TASKS), steps=reworded)
        plain, _ = self.analyze(page(TASKS))
        self.assertEqual([(step["title"], step["caution"]) for step in outline], [(step["title"], step["caution"]) for step in plain])
        for step in outline:
            for line in [step["title"], *step["caution"].splitlines()]:
                self.assertIn(line, TASKS)

    def test_caution_is_not_repeated_in_editable_fields(self):
        """모델이 주의 문장을 조건이나 방향 칸에 넣어도 저장하지 않는다. 그 칸은 고칠 수 있기 때문이다."""
        text = "1. 접지선을 왼쪽 단자에 연결한다. (접점 방향 주의할 것.)\n2. 볼트를 조인다.\n주의: 과토크로 조이면 나사산이 손상될 수 있다."
        facts = [{"direction": "(접점 방향 주의할 것.)", "condition": "왼쪽 단자"},
                 {"condition": "과토크로 조이면 나사산이 손상될 수 있다."}]
        outline, _ = self.analyze(page(text), steps=lambda data: [
            {"first": 1, "last": 1, "facts": facts[0]}, {"first": 2, "last": 3, "facts": facts[1]}])
        self.assertEqual([(step["direction"], step["condition"], step["issues"]) for step in outline], [("", "왼쪽 단자", []), ("", "", [])])
        self.assertEqual([step["caution"] for step in outline], ["(접점 방향 주의할 것.)", "주의: 과토크로 조이면 나사산이 손상될 수 있다."])

    def test_caution_left_out_by_the_model_is_kept(self):
        """모델이 주의사항 행을 빠뜨리면 바로 앞 단계에 넣는다. 앞 단계가 없으면 따로 남긴다."""
        def first_row_only(data):
            return [{"first": row, "last": row, "facts": None} for row in data["numbered_line_ids"]]

        text = "주의: 전원을 끄기 전에는 열지 않는다.\n1. 덮개를 연다.\n주의: 모서리에 베일 위험이 있다.\n2. 퓨즈를 뺀다."
        outline, warnings = self.analyze(page(text), steps=first_row_only)
        self.assertEqual([(step["detail"], step["caution"]) for step in outline], [
            ("", "주의: 전원을 끄기 전에는 열지 않는다."), ("1. 덮개를 연다.", "주의: 모서리에 베일 위험이 있다."), ("2. 퓨즈를 뺀다.", "")])
        self.assertEqual(warnings, [])

    def test_same_quote_gives_the_same_parts(self):
        """근거를 다시 고르거나 단계를 더할 때(back-end reviews.py)도 분석과 똑같이 나눈다."""
        table = page("번호 | 작업내용 | 규격 | 주의사항\n1 | 커버를 덮는다. | M4 | 손 끼임 주의\n2 | 볼트를 조인다. | M8 | -", 3)
        text = page("1. 볼트 체결", 4)
        text["text"] += "\nM8 볼트를 12 N·m로 조인다.\n※ 과토크 주의\n2. 덮개를 닫는다. (손가락이 끼지 않도록 주의한다.)"
        sections = [page(TASKS), form(2), table, text]
        outline, _ = self.analyze(*sections)
        places = {section["locator"]: section for section in sections}
        self.assertEqual(len(outline), 9)
        for step in outline:
            with self.subTest(step["quote"]):
                self.assertEqual(parts_of(places[step["locator"]], step["quote"], step["caution"]), Parts(*three(step)))

    def test_part_of_a_block_keeps_its_role(self):
        """주의사항 묶음이나 공정표에서 몇 행만 근거로 골라도 역할이 바뀌지 않는다."""
        for quote, want in (("- 보호구를 착용한다.", ("주의사항", "", "- 보호구를 착용한다.")),
                            ("주의사항\n- 보호구를 착용한다.", ("주의사항", "", "- 보호구를 착용한다.")),
                            ("1) 차단기를 내린다.", ("전원 차단", "1) 차단기를 내린다.", ""))):
            with self.subTest(quote):
                self.assertEqual(parts_of(page(TASKS), quote), Parts(*want))
        self.assertEqual(parts_of(form(), "2 | M8 토크렌치 | 2 | (받침 방향 주의할 것.)"),
                         Parts("받침 조립.", "2 | M8 토크렌치 | 2", "(받침 방향 주의할 것.)"))

    def test_saved_caution_stays_a_caution(self):
        """규칙이 몰라보는 문장도 이미 주의사항으로 저장했으면, 근거를 줄여도 고칠 수 있는 내용이 되지 않는다."""
        text, saved = page("1. 덮개를 연다.\n작업 중 보안경 착용.\n2. 볼트를 푼다."), "작업 중 보안경 착용."
        self.assertEqual(parts_of(text, saved).caution, "")
        self.assertEqual(parts_of(text, saved, saved), Parts(saved, "", saved))
        self.assertEqual(parts_of(text, "2. 볼트를 푼다.", saved), Parts("볼트를 푼다.", "2. 볼트를 푼다.", ""))
        sheet = form(r6="BOLT TORQUE |  | Target Time |  | TOOL |  | 주의사항 | ")
        block, = read_layout(sheet).blocks
        self.assertEqual(block.parts.caution, "받침 라벨 확인할 것.\n(받침 방향 주의할 것.)")
        self.assertEqual(parts_of(sheet, FORM_ROWS[6], block.parts.caution),
                         Parts("받침 조립.", "13.5 N·m | 1.0분 | 1 | 전동 드릴 | 1", "받침 라벨 확인할 것."))

    def test_source_rows_keep_whole_sentences(self):
        rows = ["1. 덮개를 닫고 잠금쇠를", "끝까지 돌린다.", "주의: 잠금쇠를 돌릴 때 손가락이", "끼지 않도록 한다.", "2. 볼트를 푼다."]
        text = page("\n".join(rows))
        for first, last, want in ((1, 1, rows[:2]), (2, 2, rows[:2]), (2, 3, rows[:4]), (4, 4, rows[2:4]), (5, 5, rows[4:])):
            with self.subTest(first=first, last=last):
                self.assertEqual(whole_sentences(text, first, last), "\n".join(want))

    def test_blank_and_different_values_name_the_editable_part(self):
        """검수는 제목·주의사항에 적힌 값과 내용의 값을 구분하고, 고칠 수 있는 내용 쪽 단계에 알린다."""
        blank = form(2, r7=" |  | 1.0분 |  | 1 | 전동 드릴 | 1 | 받침 라벨 확인할 것.")
        outline, _ = self.analyze(form(), blank, review=lambda pairs: {"conflicts": [], "references": [pair["id"] for pair in pairs]})
        self.assertEqual([step["issues"] for step in outline][0], [])
        issue, = outline[1]["issues"]
        self.assertIn("값이 없음 · 토크 · PDF 2쪽", issue)
        self.assertIn("참고 PDF 1쪽 1번 표 7행 「13.5 N·m」", issue)

        outline, _ = self.analyze(page("1. 받침 볼트를 18 N·m로 조인다."),
                                  page("2. 받침 볼트를 확인한다.\n주의: 받침 볼트는 15 N·m 이상으로 조이지 않는다.", 2),
                                  review=lambda pairs: {"conflicts": [pair["id"] for pair in pairs], "references": []})
        self.assertEqual(sorted(side["kind"] for side in (self.model.pairs[0]["left"], self.model.pairs[0]["right"])), ["내용", "주의사항"])
        self.assertEqual(outline[1]["issues"], [])
        self.assertRegex(outline[0]["issues"][0], r"값이 다름 · 토크 .*\(주의사항\)")

    def test_values_are_compared_only_within_the_same_process(self):
        other = form(2, r1="공정명 |  | 덮개 조립. |  |  |  |  | ", r7="9 N·m |  | 1.0분 |  | 1 | 전동 드릴 | 1 | ")
        self.analyze(form(), other)
        self.assertEqual(self.model.pairs, [])
        self.analyze(form(), form(2, r7="9 N·m |  | 1.0분 |  | 1 | 전동 드릴 | 1 | "))
        self.assertEqual({pair["field"] for pair in self.model.pairs}, {"토크"})


class QuestionTest(unittest.TestCase):
    def ask(self, question, *sections):
        self.model = FakeModel()
        outline, _ = analyze_sections(list(sections), self.model.client)
        found = answer_pdf_question_pages(list(sections), question, self.model.client, outline=outline)
        return "\n".join(source["quote"] for source in found["citations"])

    def test_cautions_are_found_under_their_heading(self):
        """"보호구를 착용한다."에는 주의라는 말이 없지만 주의사항 아래에 있으므로 찾는다."""
        found = self.ask("작업 중 주의할 점은?", page(TASKS))
        for text in ("젖은 손으로 만지지 말 것", "날개를 손으로 돌리지 않는다.", "보호구를 착용한다.", "통전 중에는 덮개를 열지 않는다."):
            with self.subTest(text):
                self.assertIn(text, found)
        self.assertNotIn("차단기를 내린다.", found)
        self.assertEqual(self.model.evidence, [])  # 전체를 물었으므로 모델이 고르지 않는다

    def test_words_like_warning_light_are_not_cautions(self):
        self.assertEqual(self.ask("주의사항은?", page("1. 경고등을 확인한다.\n2. 안전핀을 뺀다. 손 끼임 주의")), "2. 안전핀을 뺀다. 손 끼임 주의")

    def test_caution_of_one_process_sheet(self):
        self.assertIn("(받침 방향 주의할 것.)", self.ask("받침 조립 주의사항은?", form()))


class ImageTextTest(unittest.TestCase):
    def test_text_layer_rows_are_not_read_twice(self):
        class Reader:
            def run_image(self, *_):
                return pdf_vision.ImageText(lines=[
                    "받침 조립", "BR-10 | 13.5 N·m", "3.5 N·m", "BR-1", "받침 방향 표시", "받침  방향 표시", "BR-10 | 9 N·m",
                    "DF62,", "DF63", "500", "DF6"])

        with mock.patch.object(pdf_vision, "page_image", return_value=b""):
            section = pdf_vision.read_image_section(Reader(), b"", 3, "공정명 | 받침 조립\nBR-10 | 규격 | 13.5 N·m\nDF62, DF63 | 12,500")
        self.assertEqual(section, {"locator": "PDF 3쪽 이미지 판독",
                                   "text": "3.5 N·m\nBR-1\n받침 방향 표시\nBR-10 | 9 N·m\n500\nDF6"})


if __name__ == "__main__":
    unittest.main()

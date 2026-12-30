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


def packed(section):
    """서버가 넘기는 모양: 빈칸을 뺀 글과 칸 자리 grid(마지막 줄은 열의 너비)"""
    lines, grid = [], []
    for number, row in enumerate(section["text"].splitlines(), 1):
        marks, cells = "", [cell.strip() for cell in row.split("|")]
        for column, cell in enumerate(cells, 1):
            marks += "#" if cell else ">" if [number, column] in section["merged_cells"] and marks[-1:] in ("#", ">") else "."
        lines.append(" | ".join(filter(None, cells)))
        grid.append(marks)
    return {"locator": section["locator"], "text": "\n".join(lines), "grid": "\n".join([*grid, " ".join(["60"] * len(cells))])}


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

    def test_sheet_without_blanks_is_read_by_its_grid(self):
        """서버는 빈칸을 뺀 글과 칸 자리(grid)를 넘긴다. 빈칸을 남긴 표와 똑같이 읽어야 한다."""
        want, sheet = read_layout(form()).blocks[0], packed(form())
        self.assertEqual(sheet["text"].splitlines()[-1], "2 | M8 토크렌치 | 2 | (받침 방향 주의할 것.)")
        self.assertEqual(sheet["grid"].splitlines()[-2:], ["....####", "60 60 60 60 60 60 60 60"])
        block, = read_layout(sheet).blocks
        self.assertEqual((block.parts, block.facts, block.cells), (want.parts, want.facts, want.cells))
        self.assertEqual(parts_of(sheet, block.quote), want.parts)
        self.assertEqual(parts_of(sheet, "2 | M8 토크렌치 | 2 | (받침 방향 주의할 것.)"), parts_of(form(), "2 | M8 토크렌치 | 2 | (받침 방향 주의할 것.)"))

    def test_cell_continued_from_the_row_above(self):
        """아래로 병합한 칸은 그 줄의 칸이 아니어서 위의 머리글을 지우지 않는다."""
        rows = "공정명 | 덮개 조립.\nTOOL | 토크\n육각 렌치 | 9 N·m\n시간\n3분\n드라이버 | 2분"
        sheet = page(rows, grid="##\n##\n##\n^#\n^#\n##\n80 80")
        self.assertEqual(read_layout(sheet).blocks[0].parts.detail, "TOOL: 육각 렌치 | 드라이버\n토크: 9 N·m\n시간: 3분 | 2분")

    def test_name_and_title_in_one_cell(self):
        text = "공정명: 덮개 조립.\nTOOL | 비고\n육각 렌치\n겉면을 닦는다."
        self.assertEqual(read_layout(page(text)).blocks, [])  # 칸 자리를 모르면 표인지도 모른다
        block, = read_layout(page(text, grid="#>\n##\n#.\n.#\n80 80")).blocks
        self.assertEqual((block.parts.title, block.parts.detail), ("덮개 조립.", "TOOL: 육각 렌치\n비고: 겉면을 닦는다."))

    def test_grid_that_does_not_fit_the_text_is_ignored(self):
        sheet = packed(form())
        plain, rows = {key: sheet[key] for key in ("locator", "text")}, sheet["grid"].splitlines()
        self.assertNotEqual(read_layout(plain).blocks, read_layout(sheet).blocks)
        for grid in ("", None, "\n".join(rows[:-1]), "\n".join(rows[1:]), "\n".join(["#", *rows]), "\n".join([*rows[:-2], "....###.", rows[-1]])):
            with self.subTest(grid=grid):
                self.assertEqual(read_layout({**plain, "grid": grid}), read_layout(plain))
        text = sheet["text"].replace("M8 토크렌치", "M8 | 토크렌치")  # 칸 안에 "|"가 있는 글
        self.assertEqual(read_layout({**sheet, "text": text}), read_layout({**plain, "text": text}))

    def test_ordinary_work_table_is_not_a_form(self):
        rows = "번호 | 공정명 | 작업내용 | 규격\n1 | 커버 조립 | 커버를 덮는다. | M4\n2 | 배선 | 전선을 꽂는다. | M5"
        self.assertEqual(read_layout(page(rows)).blocks, [])
        rows = "공정명 | 덮개 조립\n순번 | 작업 내용 | 공구\n1 | 덮개를 닫는다. | 육각 렌치\n2 | 볼트를 끼운다."
        # 왼쪽에 빈 사진 열이 있어도 번호가 첫 글이면 작업 번호다. 번호 칸의 이름이 따로 없어도 그렇다.
        for text, grid in ((rows, ""), (rows, "##>\n###\n###\n##.\n40 160 90"), (rows.replace("순번", "사진 | 순번"), "#>#>\n####\n.###\n^##.\n80 40 160 90"),
                           (rows.replace("순번 | 작업 내용", "작업 사항"), "##>\n#>#\n###\n##.\n40 160 90")):
            with self.subTest(grid=grid):
                self.assertEqual(read_layout(page(text, grid=grid)).blocks, [])

    def detail(self, *rows):
        """(글, 칸 자리)의 줄들과 열의 너비로 양식을 읽은 [(제목, 내용, 주의사항)]"""
        *rows, widths = rows
        sheet = page("\n".join(text for text, _ in rows), grid="\n".join([*(marks for _, marks in rows), widths]))
        return [(block.parts.title, block.parts.detail, block.parts.caution) for block in read_layout(sheet).blocks]

    def test_value_belongs_to_the_header_it_overlaps_most(self):
        """값 줄의 세로선이 머리글보다 15pt 왼쪽이다. 겹친 열의 수는 같으므로 너비로 정한다."""
        self.assertEqual(self.detail(
            ("공정명 | 센서 장착", "#>#>>"), ("토크 | 공구 | 주의사항", "#>#>#"), ("12 N·m | 육각 렌치 | 보안경을 착용한다.", "##>#>"), "145 15 145 15 190"),
            [("센서 장착", "토크: 12 N·m\n공구: 육각 렌치", "보안경을 착용한다.")])

    def test_value_merged_over_a_narrow_check_column_belongs_to_it(self):
        """폭 12~20pt의 확인란과 옆 칸을 합친 칸. 좁아도 왼쪽 머리글의 값이다."""
        for width in (12, 18, 20, 40):
            with self.subTest(width=width):
                self.assertEqual(self.detail(
                    ("공정명 | 축 정렬", "#>#"), ("검 | 주의사항 | 공구", "###"), ("합", "#>."), ("○ | 보안경을 착용한다. | 절연 렌치", "###"), f"{width} 340 150"),
                    [("축 정렬", "검: 합 | ○\n공구: 절연 렌치", "보안경을 착용한다.")])

    def test_sentence_over_every_header_belongs_to_the_left_one(self):
        """온 너비로 합친 칸의 문장은 맨 왼쪽 머리글의 값이고, 짧은 글은 사진 위의 글자라 머리글을 붙이지 않는다."""
        title, head, widths = ("공정명 | 축 고정", "#>>#"), ("주의사항 | 검사 | 확인 | 횟수", "####"), "380 40 40 50"
        self.assertEqual(self.detail(title, head, ("보안경을 착용한다.", "#>>>"), widths), [("축 고정", "", "보안경을 착용한다.")])
        self.assertEqual(self.detail(title, head, ("CV10 앞면", "#>>>"), widths), [("축 고정", "CV10 앞면", "")])

    def test_value_merged_over_two_headers_belongs_to_the_left_one(self):
        for name, title, head, value, widths in (
                ("같은 선", "#>#", "###", "##>", "100 80 200"),
                ("값의 선이 15pt 왼쪽", "#>#>", "#>##", "##>>", "85 15 80 200")):
            with self.subTest(name):
                self.assertEqual(self.detail(("공정명 | 센서 장착", title), ("토크 | 공구 | 작업 위치", head), ("12 N·m | 육각 렌치", value), widths), [("센서 장착", "토크: 12 N·m\n공구: 육각 렌치", "")])

    def test_only_numbers_beside_a_name_are_an_index(self):
        """숫자만 있는 칸은 바로 옆 칸에 값이 적혀 있거나, 공구와 비고처럼 숫자만으로는 값이 되지 않는 칸일 때만 순번이다."""
        for name, head, rows, want in (
                ("토크의 값", "토크 (N·m)", [("24", "#.")], "토크 (N·m): 24"),
                ("모르는 이름의 값", "회전수 (rpm)", [("300", "#.")], "회전수 (rpm): 300"),
                ("이어지는 토크의 값", "토크 (N·m)", [("1", "#."), ("2", "#.")], "토크 (N·m): 1 | 2"),
                ("이어지는 시간의 값", "작업 시간 (초)", [("1", "#."), ("2", "#."), ("3", "#.")], "작업 시간 (초): 1 | 2 | 3"),
                ("이어지는 수량의 값", "수량", [("1", "#."), ("2", "#.")], "수량: 1\n수량: 2"),
                ("수와 단위", "사용 시간", [("2 | 분", "##")], "사용 시간: 2 | 분"),
                ("두 값", "토크 (N·m)", [("24 | 26", "##")], "토크 (N·m): 24 | 26"),
                ("토크의 순번", "토크", [("1 | 12 N·m", "##"), ("2 | 24 N·m", "##"), ("3", "#.")], "토크: 12 N·m | 24 N·m | 3"),
                ("단위가 없는 토크의 순번", "토크 (N·m)", [("1 | 7", "##"), ("2 | 43", "##"), ("3", "#."), ("4 | 8", "##")], "토크 (N·m): 7 | 43 | 3 | 8"),
                ("건너뛴 순번", "토크", [("1 | 12 N·m", "##"), ("3 | 24 N·m", "##")], "토크: 12 N·m | 24 N·m"),
                ("순번 자리에 적은 값", "토크 (N·m)", [("1 | 12", "##"), ("24", "#.")], "토크 (N·m): 12 | 24"),
                ("한 줄뿐인 순번", "토크 (N·m)", [("1 | 35", "##")], "토크 (N·m): 35"),
                ("범위일 수 있는 토크", "토크 (N·m)", [("1 | 3", "##")], "토크 (N·m): 1 | 3"),
                ("분과 초일 수 있는 시간", "작업 시간", [("1 | 30", "##")], "작업 시간: 1 | 30"),
                ("이어지는 수량", "수량", [("1 | EA", "##"), ("2 | EA", "##")], "수량: 1 | 수량: EA\n수량: 2 | 수량: EA"),
                ("공구의 순번", "공구", [("1 | 육각 렌치", "##"), ("2 | 전동 드릴", "##"), ("3", "#.")], "공구: 육각 렌치 | 전동 드릴"),
                ("이름이 없는 공구", "공구", [("1", "#."), ("2 | 전동 드릴", "##")], "공구: 전동 드릴"),
                ("비고의 순번", "비고", [("1", "#.")], None),
                ("순번일 수 없는 숫자", "비고", [("12", "#.")], "비고: 12"),
                ("순번뿐인 공구", "공구", [("2", "#.")], None)):
            with self.subTest(name):
                self.assertEqual(self.detail(("공정명 | 덮개 조립", "#>#"), (f"{head} | 작업 방법", "#>#"), *((text, f"{marks}.") for text, marks in rows), ("덮개를 닫는다.", "..#"), "30 90 200"),
                                 [("덮개 조립", "\n".join(filter(None, [want, "작업 방법: 덮개를 닫는다."])), "")])

    def test_value_beside_a_narrow_index_is_kept(self):
        """순번 칸이 15pt이고 셋째 줄의 세로선이 15pt 오른쪽이다. 그 자리에서 시작하는 다른 줄의 값은 순번이 아니다."""
        self.assertEqual(self.detail(
            ("공정명 | 호스 배관", "#>#>"), ("토크 (N·m) | 공구", "#>>#"), ("1 | 56 | 고무 망치", "##>#"), ("2 | 39 | 소켓 렌치", "##>#"), ("3 | 15 | 리벳 건", "#>##"), ("4 | 13 | 육각 렌치", "##>#"), "15 15 105 200"),
            [("호스 배관", "토크 (N·m): 56 | 39 | 15 | 13\n공구: 고무 망치 | 소켓 렌치 | 리벳 건 | 육각 렌치", "")])

    def test_tool_numbers_are_not_work_numbers(self):
        """첫 열의 토크가 아래로 합쳐지면 다음 줄은 공구의 순번으로 시작한다. 번호마다 작업이 있는 표가 아니다."""
        self.assertEqual(self.detail(
            ("공정명 | 덮개 조립", "##>>"), ("토크 (N·m) | 공구 | 작업 방법", "##>#"), ("6 | 1 | 육각 렌치 | 위치를 맞춘다.", "####"), ("2 | 전동 드릴 | 덮개를 닫는다.", "^###"), "90 30 90 150"),
            [("덮개 조립", "토크 (N·m): 6\n공구: 육각 렌치 | 전동 드릴\n작업 방법: 위치를 맞춘다. | 덮개를 닫는다.", "")])

    def test_process_name_written_in_a_note_is_not_a_step(self):
        title, head, last = ("공정명 | 센서 장착", "##>"), ("규격 | 작업 방법 | 주의사항", "###"), ("IP54 | 커버를 덮는다. | 보안경을 착용한다.", "###")
        for name, rows, notes in (
                ("오른쪽 비고", [("토크 | 공구 | 비고", "###"), ("24 N·m | 육각 렌치", "##."), ("공정명: 포장", "..#")], "토크: 24 N·m\n공구: 육각 렌치\n비고: 공정명: 포장"),
                ("참고", [("토크 | 공구 | 참고", "###"), ("24 N·m | 육각 렌치", "##."), ("공정명: 포장", "..#")], "토크: 24 N·m\n공구: 육각 렌치\n참고: 공정명: 포장"),
                ("첫 열의 비고", [("비고 | 공구 | 토크", "###"), ("공정명: 포장", "#.."), ("육각 렌치 | 24 N·m", ".##")], "비고: 공정명: 포장\n공구: 육각 렌치\n토크: 24 N·m"),
                ("값과 한 줄에 있는 비고", [("비고 | 공구 | 토크", "###"), ("공정명: 포장 | 육각 렌치 | 24 N·m", "###")], "비고: 공정명: 포장\n공구: 육각 렌치\n토크: 24 N·m")):
            with self.subTest(name):
                self.assertEqual(self.detail(title, *rows, head, last, "150 200 160"), [("센서 장착", f"{notes}\n규격: IP54 | 작업 방법: 커버를 덮는다.", "보안경을 착용한다.")])

    def test_forms_in_one_table(self):
        """양식이 이어지면 공정명마다 한 단계다. 공정명이 한 칸에 있거나, 둘째 양식이 오른쪽 열에서 시작해도 그렇다."""
        rows = [("토크 | 공구 | 비고", "###."), ("12 N·m | 육각 렌치", "##.."), None, ("토크 | 공구 | 비고", "###."), ("24 N·m | 전동 드릴", "##..")]
        steps = [("덮개 조립", "토크: 12 N·m\n공구: 육각 렌치", ""), ("축 조립", "토크: 24 N·m\n공구: 전동 드릴", "")]
        for name, first, second, right in (
                ("두 칸", ("공정명 | 덮개 조립", "##>."), ("공정명 | 축 조립", "##>."), False),
                ("한 칸", ("공정명: 덮개 조립", "#>>."), ("공정명: 축 조립", "#>>."), False),
                ("좁은 한 칸", ("공정명: 덮개 조립", "#..."), ("공정명: 축 조립", "#..."), False),
                ("적은 모양이 다름", ("공정명 | 덮개 조립", "##>."), ("공정명: 축 조립", "#..."), False),
                ("오른쪽 열", ("공정명 | 덮개 조립", "##>."), ("공정명 | 축 조립", ".##>"), True)):
            with self.subTest(name):
                below = [(text, "." + marks[:3]) if right else (text, marks) for text, marks in rows[3:]]
                self.assertEqual(self.detail(first, *rows[:2], second, *below, "90 120 120 120"), steps)

    def test_second_form_under_any_header_but_a_note_is_a_new_step(self):
        """둘째 공정명이 앞 양식의 작업 방법 아래에 오거나 들여 그려져 있어도 새 단계다. 두 단계가 하나로 합쳐지면 안 된다."""
        first, value = "커버를 고정한다.", "덮개의 흠집을 확인한다. | 보안경을 착용한다."
        steps = [("커버 장착", f"작업 방법: {first}", "장갑을 착용한다."), ("덮개 검사", "작업 방법: 덮개의 흠집을 확인한다.", "보안경을 착용한다.")]
        title, head, above = ("공정명 | 커버 장착", "#>#>"), ("작업 방법 | 주의사항", "#>#>"), (f"{first} | 장갑을 착용한다.", "#>#>")
        for name, *second in (
                ("앞 머리글과 같은 칸", ("공정명: 덮개 검사 | 공구", "#>#>"), head, (value, "#>#>")),
                ("들여 그린 양식과 문서번호", ("공정명 | 덮개 검사", ".##>"), ("작업 방법 | 주의사항", ".#>#"), (value, ".#>#"), ("문서번호: FORM-Z26", "#>>>")),
                ("비고 아래에서 시작하는 양식", ("비고", "..#>"), ("공정명: 덮개 검사", "..#>"), ("작업 방법 | 주의사항", "..##"), (value, "..##"))):
            with self.subTest(name):
                self.assertEqual(self.detail(title, head, above, *second, "60 120 120 120"), steps)
        # 둘째 양식의 머리글이 두 줄이고 값 줄이 더 왼쪽의 확인란에서 시작한다
        self.assertEqual(self.detail(
            ("공정명 | 커버 장착", "##>>"), ("검 | 작업 방법 | 주의사항", "##>#"), (f"○ | {first} | 장갑을 착용한다.", "##>#"), ("공정명 | 덮개 검사", ".##>"),
            ("작업 방법 | 주의사항", ".#>#"), ("검사", "^#>^"), ("× | 흔들림을 확인한다. | 보안경을 착용한다.", "##>#"), "16 144 120 230"),
            [("커버 장착", f"검: ○\n작업 방법: {first}", "장갑을 착용한다."), ("덮개 검사", "×\n검사: 흔들림을 확인한다.", "보안경을 착용한다.")])
        # 둘째 양식에도 값 줄의 비고에 공정명이 적혀 있다
        self.assertEqual(self.detail(title, head, above, ("공정명 | 덮개 검사", ".##>"), ("비고 | 작업 방법", ".#>#"), ("공정명: 포장 | 덮개를 닫는다.", ".#>#"), "60 120 120 120"),
                         [steps[0], ("덮개 검사", "비고: 공정명: 포장\n작업 방법: 덮개를 닫는다.", "")])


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

    def test_torque_is_not_compared_when_no_screw_size_is_shared(self):
        """공정명과 품명이 같아도 체결 자재의 나사 크기가 하나도 겹치지 않으면 토크가 다른 것이 맞다. 크기를 모르거나 겹치면 견준다."""
        for name, row, fields in (
                ("다른 크기", "M10X30 육각 볼트 |  | 2EA |  | M10 와셔 |  | 4EA | ", set()),
                ("하나가 겹침", "M10X30 육각 볼트 |  | 2EA |  | M8 와셔 |  | 4EA | ", {"토크"}),
                ("띄어 쓴 크기", "M 8 육각 볼트 |  | 2EA |  | M10 와셔 |  | 4EA | ", {"토크"}),
                ("전각 크기", "Ｍ８×25 육각 볼트 |  | 2EA |  | M10 와셔 |  | 4EA | ", {"토크"}),
                ("소수로 쓴 크기", "M8.0 육각 볼트 |  | 2EA |  | M10 와셔 |  | 4EA | ", {"토크"}),
                ("왼나사", "M8LH 육각 볼트 |  | 2EA |  | M10 와셔 |  | 4EA | ", {"토크"}),
                ("오른나사와 길이", "M8RHx25 육각 볼트 |  | 2EA |  | M10 와셔 |  | 4EA | ", {"토크"}),
                ("왼나사, 다른 크기", "M10LH 육각 볼트 |  | 2EA |  | M10 와셔 |  | 4EA | ", set()),
                ("띄어 쓴 다른 크기", "M 10 육각 볼트 |  | 2EA |  | M10.0 와셔 |  | 4EA | ", set()),
                ("한쪽에 크기가 없음", "육각 볼트 |  | 2EA |  | 와셔 |  | 4EA | ", {"토크"})):
            with self.subTest(name):
                outline, _ = self.analyze(form(), form(2, r5=row, r7="24 N·m |  | 1.0분 |  | 1 | 전동 드릴 | 1 | "),
                                          review=lambda pairs: {"conflicts": [pair["id"] for pair in pairs], "references": []})
                self.assertEqual({pair["field"] for pair in self.model.pairs}, fields)
                self.assertEqual(sum("값이 다름 · 토크" in issue for step in outline for issue in step["issues"]), len(fields))

    def test_screw_size_beside_its_name(self):
        """크기가 이름 옆 규격 칸에 있는 공정표. 커넥터의 M12, 공구와 비고에 적힌 크기는 체결 자재의 크기가 아니다."""
        def sheet(number, bolt, torque, note=""):
            return {"locator": f"PDF {number}쪽 1번 표", "merged_cells": [], "merged_down": [], "text": "\n".join((
                "공정명 | 센서 고정 |  | ", "품명 | 규격 | 수량 | 비고", f"커넥터 | M12 | 1 | {note}", f"볼트 | {bolt} | 2 | ", "토크 | 공구 |  | ",
                f"{torque} | M6 토크렌치 |  | "))}

        for name, bolt, note, fields in (("다른 크기", "M5X10", "M4 볼트는 뒤 공정에서 쓴다.", set()), ("같은 크기", "M4X8", "", {"토크"}), ("볼트에 크기가 없음", "", "", {"토크"})):
            with self.subTest(name):
                self.analyze(sheet(1, "M4X8", "1.8 N·m"), sheet(2, bolt, "5.2 N·m", note))
                self.assertEqual({pair["field"] for pair in self.model.pairs}, fields)
        # 볼트의 크기를 알 수 없으면 와셔의 크기만 보고 다른 볼트라고 하지 않는다.
        self.analyze(*(sheet(number, f"{bolt} | 1 | \n와셔 | {washer}", torque) for number, bolt, washer, torque in ((1, "M4X8", "M4", "1.8 N·m"), (2, "4 mm", "M5", "5.2 N·m"))))
        self.assertEqual({pair["field"] for pair in self.model.pairs} - {"규격"}, {"토크"})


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

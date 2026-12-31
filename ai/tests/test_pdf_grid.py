"""이름이 왼쪽에 있는 표를 돌리고, 다음 쪽에 이어진 표를 잇고, 빈칸을 되살리는 규칙(ai/llm/pdf_grid.py)의 시험. DB와 실제 모델 없이 돈다."""
import unittest

from ai.llm.pdf_grid import SIDE, UNKNOWN, UNSURE, UP, continuation, named_again, spread, unsure, upright
from ai.llm.pdf_tables import NOT_WORK
from ai.manuals import analyze_sections
from test_batches import FakeModel

NUMBERS, WORK = ["순번", "1", "2"], ["작업내용", "축을 닦는다.", "커버를 닫는다."]
TOOL, CAUTION = ["공구", "천", "렌치"], ["주의사항", "장갑을 착용한다.", "보안경을 착용한다."]


def table(rows, grid="", number=1):
    return {"locator": f"PDF {number}쪽 1번 표", "text": "\n".join(map(" | ".join, rows)), **({"grid": grid} if grid else {})}


def turned(*rows):
    """[이름 줄, 단계마다의 줄, …]을 이름이 왼쪽인 표로 뒤집는다."""
    return [list(row) for row in zip(*rows)]


def read(*sections):
    steps, notes = analyze_sections(list(sections), FakeModel().client)
    return [(step["title"], step["tool"], step["caution"]) for step in steps], notes, steps


class DirectionTest(unittest.TestCase):
    def test_one_step_without_number(self):
        rows = [["작업내용", "조립한 축을 닦는다."], ["공구", "천"]]
        self.assertEqual(upright(rows), ([["작업내용", "공구"], ["조립한 축을 닦는다.", "천"]], "", SIDE))

    def test_ambiguous_phases_keep_existing_rows(self):
        rows = [["작업 전", "작업 중", "작업 후"], ["전원을 끈다", "보호구를 쓴다", "공구를 정리한다"],
                ["주위를 치운다", "손을 넣지 않는다", "전원을 켠다"]]
        self.assertEqual(upright(rows), (rows, "", UNKNOWN))
        self.assertEqual(unsure([{**table(rows), "locator": "PDF 1쪽 2번 표"}]), [f"PDF 1쪽 2번 표: {UNSURE}"])

    def test_comparison_of_before_and_after_is_ambiguous(self):
        rows = [["구분", "조립 전", "조립 후"], ["확인", "틈을 확인한다", "소음을 확인한다"],
                ["공구", "틈새 게이지", "청음봉"]]
        self.assertEqual(upright(rows), (rows, "", UNKNOWN))

    def test_names_twice_with_only_a_merged_row_below(self):
        """같은 이름이 좌우로 두 번 있고 그 아래에 줄 전체를 합친 칸만 있는 표는 그대로 둔다. 멈추면 문서 전체의 변환이 실패한다."""
        rows, grid = [["작업내용", "공구", "작업내용", "공구"], ["비고: 해당 없음"]], "####\n#>>>\n80 60 80 60"
        self.assertEqual(upright(rows, grid)[:2], (rows, grid))
        self.assertEqual(read(table(rows, grid))[0], [])

    def test_word_that_is_both_a_name_and_a_phase(self):
        """"작업"과 "확인"은 열 이름이기도 하고 작업의 차례이기도 하다. 공구와 주의사항이 함께 있으면 이름이다."""
        for name in ("확인", "점검", "검사", "준비", "정리"):
            with self.subTest(name):
                rows = [["작업", "사용 공구", name, "주의사항"], ["축을 닦는다.", "천", "이물이 없는지 본다.", "장갑을 착용한다."],
                        ["커버를 닫는다.", "렌치", "틈이 없는지 본다.", "손 끼임 주의"]]
                self.assertEqual(upright(turned(*rows)), (rows, "", SIDE))
        phases = [["구분", "내용", "공구"], ["준비", "축을 닦는다.", "천"], ["작업", "커버를 닫는다.", "렌치"], ["정리", "공구를 치운다.", "상자"]]
        self.assertEqual(upright(phases), (phases, "", UP))
        unclear = [["작업", "축을 닦는다.", "커버를 닫는다."], ["확인", "이물이 없는지 본다.", "틈이 없는지 본다."], ["비고", "장갑을 낀다.", "손 끼임 주의"]]
        self.assertEqual(upright(unclear), (unclear, "", UNKNOWN))

    def test_one_step_with_names_that_are_also_phases(self):
        """값이 한 칸씩인 표는 분명한 이름이 더 많을 때만 돌린다. 차례마다 한 줄인 표일 수도 있으면 전처럼 읽고 알린다."""
        card = [["작업", "축을 닦는다."], ["사용 공구", "천"], ["확인", "이물이 없는지 본다."], ["주의사항", "장갑을 착용한다."]]
        self.assertEqual(upright(card), (turned(*card), "", SIDE))
        sentences = [["준비", "전원을 끈다."], ["작업", "축을 닦는다."], ["정리", "공구를 치운다."]]
        for rows, way in ((sentences, UP), ([*sentences, ["공구", "천"]], UNKNOWN), ([sentences[0], ["작업내용", "축을 닦는다."]], UNKNOWN), ([sentences[0], ["하는 일", "축을 닦는다."]], UNKNOWN)):
            with self.subTest(names=[name for name, _ in rows]):
                self.assertEqual(upright(rows), (rows, "", way))

    def test_values_that_are_also_names(self):
        """공구 줄의 측정기와 확인 줄의 온도는 표의 이름으로도 쓰지만 그 줄의 값이다. 이름 줄로 보면 단계가 말없이 틀린다."""
        rows = [NUMBERS, WORK, ["사용 공구", "측정기", "수공구"], ["확인 항목", "온도", "압력"], CAUTION]
        for some in (rows, rows[1:], [[*row[:2]] for row in rows]):
            with self.subTest(some):
                self.assertEqual(upright(some), (turned(*some), "", SIDE))
        form = [["공정명", "축 정비", "사용 공구", "전용공구"], ["작업 방법", "축을 닦는다.", "확인 항목", "온도"]]
        self.assertEqual(upright(form), ([["공정명", "사용 공구", "작업 방법", "확인 항목"], ["축 정비", "전용공구", "축을 닦는다.", "온도"]], "", SIDE))
        parts = [NUMBERS, WORK, ["공구", "규격", "수량"], ["렌치", "M8", "1"]]  # 아래에 붙은 표의 이름 줄은 그대로 이름이다
        for some in (parts, [row[:2] for row in parts]):
            with self.subTest(some):
                self.assertEqual(upright(some), (some, "", UP))

    def test_merged_tools_keep_the_source_and_flag_the_next_step(self):
        rows, grid, way = upright([NUMBERS, WORK, ["공구", "천"]], "###\n###\n##>\n80 120 120")
        self.assertEqual(way, SIDE)
        self.assertEqual(spread(table(rows, grid))["merged_above"], {3: [(2, "공구", "천")]})
        steps, _, full = read(table(rows, grid))
        self.assertEqual([tool for _, tool, _ in steps], ["천", ""])
        self.assertIn("앞 단계와 합쳐져", " ".join(full[1]["issues"]))

    def test_rows_about_the_whole_work_above_the_steps(self):
        """문서번호나 작업명처럼 단계가 아닌 줄이 위에 붙어 있으면 그 줄은 한 칸으로 적고 아래만 돌린다."""
        body = [NUMBERS, WORK, TOOL, CAUTION]
        for head, line, written in (
                ("#>>", ["문서번호: DOC-7"], "문서번호: DOC-7"), ("##>", ["작업명", "덮개 교체"], "작업명 덮개 교체"),
                ("##>", ["비고", "두 사람이 한다."], "비고 두 사람이 한다."), ("###", ["설비명", "감속기", "3호기"], None)):
            with self.subTest(line[0]):
                rows, _, way = upright([line, *body], "\n".join([head, "###", "###", "###", "###", "80 120 120"]))
                self.assertEqual(way, SIDE if written else way)
                if written:
                    self.assertEqual(rows, [[written], *turned(*body)])
        unknown = [["실시 사항", *WORK[1:]], TOOL, CAUTION]  # 이름을 모르는 작업 줄
        self.assertEqual(upright([["작업명", "덮개 교체"], *unknown], "##>\n###\n###\n###\n80 120 120")[0], [["작업명 덮개 교체"], *turned(*unknown)])
        noted = [WORK, ["비고", "-", "2인 작업"], TOOL]  # 아래에 비고 줄이 또 있다
        self.assertEqual(upright([["비고", "두 사람이 한다."], *noted], "##>\n###\n###\n###\n80 120 120")[0], [["비고 두 사람이 한다."], *turned(*noted)])
        card = [["문서번호", "DOC-7"], ["작업내용", "축을 닦는다."], ["공구", "천"], ["주의사항", "장갑을 착용한다."]]
        self.assertEqual(upright(card)[0], [["문서번호 DOC-7"], *turned(*card[1:])])

    def test_cell_over_the_whole_height_at_either_end(self):
        """왼쪽 끝의 "작업 순서"는 표의 제목이고, 오른쪽 끝의 "사진"은 이름이다. 둘 다 단계가 아니다."""
        body = [NUMBERS, WORK, TOOL, CAUTION]
        rows, grid, way = upright([["작업 순서", *NUMBERS], *body[1:]], "####\n^###\n^###\n^###\n30 80 120 120")
        self.assertEqual((rows, way), ([["작업 순서"], *turned(*body)], SIDE))
        self.assertEqual(read(table(rows, grid))[0], [("축을 닦는다.", "천", "장갑을 착용한다."), ("커버를 닫는다.", "렌치", "보안경을 착용한다.")])
        rows, grid, way = upright([[*NUMBERS, "사진"], [*WORK, "사진 1"], TOOL, CAUTION], "####\n####\n###^\n###^\n80 120 120 90")
        self.assertEqual(way, SIDE)
        self.assertEqual([title for title, *_ in read(table(rows, grid))[0]], WORK[1:])
        plain = [["작업 순서", "순번", "작업내용", "공구"], ["1", "축을 닦는다.", "천"], ["2", "커버를 닫는다.", "렌치"]]  # 이름이 맨 위인 표는 그대로다
        self.assertEqual(upright(plain, "####\n^###\n^###\n30 40 200 80")[0], plain)

    def test_steps_in_one_line_are_read_in_the_order_of_their_numbers(self):
        rows = [["1. 전원을 끈다.", "2. 커버를 연다."], ["3. 축을 닦는다.", "4. 커버를 닫는다."]]
        self.assertEqual(upright(rows), ([[text] for row in rows for text in row], "", SIDE))


class SpreadTest(unittest.TestCase):
    def test_process_caption_does_not_become_a_two_row_header(self):
        rows = [["공정명", "절연 확인"], ["No", "작업 방법", "횟수", "주의사항"],
                ["1", "커버를 연다.", "1", "보안경을 착용한다."], ["2", "덮개를 닫는다.", "2", "장갑을 착용한다."]]
        self.assertEqual(spread(table(rows, "#>#>\n####\n####\n####\n12 148 160 190"))["text"].splitlines()[1], "No | 작업 방법 | 횟수 | 주의사항")

    def test_header_of_two_rows(self):
        rows = [["작업내용", "토크", "공구"], ["1차", "2차"], ["볼트를 조인다.", "10 N·m", "20 N·m", "토크렌치"], ["커버를 닫는다.", "드라이버"]]
        self.assertEqual(spread(table(rows, "##>#\n^##^\n####\n#..#\n200 60 60 80"))["text"].splitlines(), [
            "작업내용 | 토크(1차) | 토크(2차) | 공구"] * 2 + ["볼트를 조인다. | 10 N·m | 20 N·m | 토크렌치", "커버를 닫는다. |  |  | 드라이버"])

    def test_rows_above_the_header_stay_plain(self):
        """빈칸을 되살려 칸 수가 이름 줄과 같아진 머리표를 이름 줄로 읽지 않는다. 이름 줄을 모르는 표는 저장된 글 그대로 읽는다."""
        rows = [["설비명", "감속기"], ["작업내용", "공구", "주의사항"], ["축을 닦는다.", "장갑을 착용한다."], ["커버를 닫는다.", "렌치"]]
        grid = "##>\n###\n#.#\n##.\n200 80 120"
        self.assertEqual(spread(table(rows, grid))["text"].splitlines()[:3], ["설비명 감속기", "작업내용 | 공구 | 주의사항", "축을 닦는다. |  | 장갑을 착용한다."])
        self.assertEqual(read(table(rows, grid))[0], [("축을 닦는다.", "", "장갑을 착용한다."), ("커버를 닫는다.", "렌치", "")])
        rows[1] = ["하나", "둘", "셋"]
        self.assertEqual(spread(table(rows, grid)), table(rows))

    def test_one_name_over_the_number_and_the_text(self):
        rows = [["작업내용", "공구"], ["1", "축을 닦는다.", "천"], ["2", "커버를 닫는다.", "렌치"]]
        steps, _, full = read(table(rows, "#>#\n###\n###\n20 200 80"))
        self.assertEqual(steps, [("축을 닦는다.", "천", ""), ("커버를 닫는다.", "렌치", "")])
        self.assertEqual([step["quote"] for step in full], ["1 | 축을 닦는다. | 천", "2 | 커버를 닫는다. | 렌치"])

    def test_quote_is_the_saved_text_when_one_name_covers_two_columns(self):
        """읽을 때는 이름을 열마다 되풀이하지만, 근거는 저장된 글에 있는 그대로여야 서버가 받는다(manuals.check_outline)."""
        for name in ("공정명", "작업명"):
            with self.subTest(name):
                rows = [[name, "작업 방법", "공구"], ["1", "커버 분리", "커버의 나사를 푼다.", "육각 렌치"]]
                self.assertEqual([(step["title"], step["quote"]) for step in read(table(rows, "#>##\n####\n30 90 200 80"))[2]], [("커버 분리", " | ".join(rows[1]))])


class BesideTest(unittest.TestCase):
    """작업표에 사이 없이 붙은 줄과 표"""
    HEAD, FIRST, SECOND = ["순번", "작업내용", "공구", "주의사항"], ["1", "축을 닦는다.", "천", "장갑을 착용한다."], ["2", "커버를 닫는다.", "렌치", "손 끼임 주의"]
    STEPS = [("축을 닦는다.", "천", "장갑을 착용한다."), ("커버를 닫는다.", "렌치", "손 끼임 주의")]

    def test_notes_totals_and_approvals_are_not_steps(self):
        for line, cells in ((["비고", "신품 사용"], "##>>"), (["비고", "두 명이 함께 작업한다."], "##>>"), (["합계", "90초"], "##>>"), (["총 작업 시간", "5분"], "##>>"),
                            (["확인", "반장"], "##>>"), (["작성", "조립반", "승인", "생산팀장"], "####"), (["문서번호", "DOC-7", "쪽", "1 / 9"], "####")):
            for place in (2, 3):  # 가운데와 맨 아래
                with self.subTest(line=line, place=place):
                    rows, grid = [self.HEAD, self.FIRST, self.SECOND], ["####"] * 3
                    rows.insert(place, line)
                    grid.insert(place, cells)
                    steps, _, full = read(table(rows, "\n".join([*grid, "60 200 90 160"])))
                    self.assertEqual(steps, self.STEPS)
                    self.assertIn(line[1], full[place - 2]["detail"])  # 글은 바로 위 단계에 남는다

    def test_common_caution_and_writer_lines_are_noticed(self):
        """표 전체에 걸린 주의사항 줄과 작성자 줄은 단계도, 한 단계의 주의사항도 아니다. 원문을 보라고 알린다."""
        for line in (["주의사항", "전원을 차단한다."], ["안전 주의사항", "보안경을 착용한다."], ["작성자", "조립반"]):
            for place in (2, 3):  # 가운데와 맨 아래
                with self.subTest(line=line, place=place):
                    rows, grid = [self.HEAD, self.FIRST, self.SECOND], ["####"] * 3
                    rows.insert(place, line)
                    grid.insert(place, "##>>")
                    steps, notes, _ = read(table(rows, "\n".join([*grid, "60 200 90 160"])))
                    self.assertEqual(steps, self.STEPS)
                    self.assertTrue(any(f"표 {place + 1}행" in note for note in notes), notes)

    def test_row_with_merged_cells_is_still_a_step(self):
        for row, cells, found in ((["2", "커버를 닫는다.", "렌치"], "###>", ("커버를 닫는다.", "렌치", "")), (["2", "커버를 닫는다.", "손 끼임 주의"], "##>#", ("커버를 닫는다.", "", "손 끼임 주의"))):
            with self.subTest(cells):
                self.assertEqual(read(table([self.HEAD, self.FIRST, row], f"####\n####\n{cells}\n60 200 90 160"))[0], [self.STEPS[0], found])
        rows = [["작업명", "작업내용", "공구"], ["비고", "비고 칸을 적는다.", "펜"], ["작성", "이름을 적는다.", "펜"]]  # 모든 줄이 그런 이름이면 작업의 이름이다
        self.assertEqual([title for title, *_ in read(table(rows))[0]], ["비고", "작성"])

    def test_second_table_is_read_with_its_own_names(self):
        rows = [self.HEAD, self.FIRST, self.SECOND, ["품명", "규격", "수량"], ["평와셔", "M6", "4"]]
        steps, _, full = read(table(rows, "####\n####\n####\n###>\n###>\n60 200 90 160"))
        self.assertEqual(steps, self.STEPS)
        self.assertNotIn("평와셔", " ".join(step["detail"] + step["spec"] for step in full))
        rows[3:] = [["작업내용", "규격", "공구"], ["벨트를 끼운다.", "B-42", "지렛대"]]
        steps, _, full = read(table(rows, "####\n####\n####\n#>##\n#>##\n60 200 90 160"))
        self.assertEqual((steps, full[2]["spec"]), ([*self.STEPS, ("벨트를 끼운다.", "지렛대", "")], "B-42"))

    def test_name_merged_over_two_works(self):
        """작업명 칸을 아래로 합친 표에서 둘째 줄도 한 단계이고, 작업 문장이 제목이다."""
        for name in ("작업명", "공정명"):
            for number in ([], ["순번"]):
                with self.subTest(name=name, number=bool(number)):
                    rows = [[*number, name, "작업내용", "공구", "주의사항"], [*(number and ["1"]), "커버 분리", "나사를 푼다.", "드라이버", "손 끼임 주의"],
                            [*(number and ["2"]), "커버를 들어낸다.", "흡착기", "바닥의 기름을 닦는다."]]
                    front = "#" * len(number)
                    steps, _, full = read(table(rows, f"{front}####\n{front}####\n{front}^###\n{'40 ' * len(number)}90 200 90 160"))
                    self.assertEqual(steps, [("커버 분리", "드라이버", "손 끼임 주의"), ("커버를 들어낸다.", "흡착기", "바닥의 기름을 닦는다.")])
                    self.assertEqual(full[1]["quote"], " | ".join(rows[2]))


class ProcessTableTest(unittest.TestCase):
    def test_process_name_is_a_column_when_each_row_is_a_process(self):
        """공정마다 한 줄인 표는 양식이 아니라 보통 표다. 첫 이름이 무엇이든 읽는 결과가 같다."""
        for name in ("공정명", "공 정 명", "Process", "작업명"):
            for one, other in (("축 정비", "덮개 정비"), ("1공정", "2공정"), ("조립 공정", "검사 공정")):
                with self.subTest(name=name, one=one):
                    body = [[one, "10분", "축을 닦는다.", "천"], [other, "5분", "커버를 닫는다.", "렌치"]]
                    steps = read(table([[name, "작업 시간", "작업내용", "사용 공구"], *body]))[2]
                    self.assertEqual([step["tool"] for step in steps], ["천", "렌치"])
                    self.assertTrue(all(work in step["detail"] for step, (*_, work, _) in zip(steps, body)))

    def test_process_table_without_sentences(self):
        """문장 없이 공정의 이름만 적혀 있으면 그 이름이 단계이고, 이름도 없으면 알린다. 작성일이 있는 머리표는 전처럼 말없이 뺀다."""
        head = ["공정명", "작업 시간", "공구"]
        self.assertEqual(read(table([head, ["볼트 체결", "30초", "렌치"], ["커버 분리", "20초", "드라이버"]]))[0], [("볼트 체결", "렌치", ""), ("커버 분리", "드라이버", "")])
        steps, notes, _ = read(table([head, ["1공정", "30초", "렌치"], ["2공정", "20초", "드라이버"]]))
        self.assertEqual((steps, notes), ([], [f"PDF 1쪽 1번 표: {NOT_WORK}"]))
        self.assertEqual(read(table([["공정명", "감속기 조립", "작성일", "2026.01.05"], ["설비명", "감속기", "작성자", "홍길동"]]))[:2], ([], []))

    def test_process_form_stays_one_step(self):
        for title in ("축 정비", "작업 준비", "조립 공정"):
            with self.subTest(title):
                rows = [["공정명", title], ["작업 방법", "공구", "주의사항"], ["축을 닦는다.", "천", "장갑을 착용한다."]]
                self.assertEqual(read(table(rows, "##>\n###\n###\n120 120 120"))[0], [(title, "천", "장갑을 착용한다.")])


class ContinuationTest(unittest.TestCase):
    LINES = [0, 1, 2, 3], [0, 1, 2, 3]  # 두 쪽의 세로선이 모두 맞는다

    def test_fields_on_the_next_page(self):
        first = [NUMBERS, WORK]
        for second in ([TOOL, CAUTION], [["규격", "M4", "M6"], ["토크", "5 N·m", "8 N·m"]], [["작업 시간", "10분", "5분"]], [NUMBERS, TOOL, CAUTION],
                       [["사용 공구", "측정기", "전용공구"], ["확인 항목", "온도", "압력"]]):
            with self.subTest(second[0][0]):
                fields = [row for row in second if row != NUMBERS]
                names, (rows, grid) = continuation(first, "", second, "", self.LINES)
                self.assertEqual((names, rows, grid), ([row[0] for row in fields], [*first, *fields], ""))
                self.assertEqual(continuation(first, "", second, "")[1], None)  # 사이에 다른 글이 있거나 세로선이 다르면 알리기만 한다

    def test_header_written_again_on_the_next_page(self):
        first = [["문서번호 DOC-7", "1/2"], NUMBERS, WORK]
        names, (rows, _) = continuation(first, "#>#\n###\n###\n80 120 120", [["문서번호 DOC-7", "2/2"], NUMBERS, TOOL], "#>#\n###\n###\n80 120 120", self.LINES)
        self.assertEqual((names, rows), (["공구"], [*first, TOOL]))

    def test_other_tables_are_not_joined(self):
        first, tools = [NUMBERS, WORK], [["공구", "솔", "망치"]]
        self.assertEqual(continuation(first + tools, "", [TOOL, CAUTION], "", self.LINES), (["공구", "주의사항"], None))  # 같은 이름이 또 있으면 알리기만 한다
        self.assertIsNone(continuation(first + tools, "", [["순번", "3", "4"], ["진행", "벨트를 뺀다.", "축을 뺀다."], TOOL], "", self.LINES))  # 다른 단계의 표
        for second in ([NUMBERS, WORK[:1] + ["벨트를 뺀다.", "축을 뺀다."], TOOL], [["부품명", "규격", "수량"], ["볼트", "M4", "2"]], [["문서번호", "DOC-7", "A"]]):
            with self.subTest(second[-1][0]):
                self.assertIsNone(continuation(first, "", second, "", self.LINES))
        self.assertIsNone(continuation([["작업내용", "공구"], ["축을 닦는다.", "천"]], "", [["주의사항", "장갑을 착용한다."]], "", ([0, 1, 2], [0, 1, 2])))

    def test_numbers_going_on_without_names(self):
        first, second = [NUMBERS, WORK, TOOL], [["3", "4"], ["벨트를 뺀다.", "벨트를 끼운다."], ["니퍼", "지렛대"]]
        rows, grid = named_again(first, "", second, "", [True] * 3)
        self.assertEqual((rows, grid), ([[name, *row] for (name, *_), row in zip(first, second)], ""))
        rows, grid = named_again(first, "", second[:2], "", [True, True, False])  # 공구 줄이 비었다
        self.assertEqual(rows, [["순번", "3", "4"], ["작업내용", "벨트를 뺀다.", "벨트를 끼운다."], ["공구"]])
        self.assertIsNone(named_again(first, "", second[:2], "", [True, True]))  # 어느 줄이 빠졌는지 모른다
        self.assertIsNone(named_again(first, "", [["7", "8"], *second[1:]], "", [True] * 3))


if __name__ == "__main__":
    unittest.main()

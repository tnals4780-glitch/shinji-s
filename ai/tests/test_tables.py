"""열 이름을 모르는 작업표의 시험(ai/llm/pdf_tables.py). DB와 실제 모델 없이 돈다. 실행: python -m unittest discover -s tests -p test_tables.py"""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ai.llm.pdf_parts import carried_tables, parts_of
from ai import connect
from ai.manuals import DIVIDED, analyze_sections
from pdf_maker import table as drawn, write_pdf
from test_batches import FakeModel, page
from test_fields import answer

NOT_WORK = "PDF 1쪽 1번 표: 작업으로 보지 않은 표입니다. 작업이 들어 있는지 원문에서 확인하세요."


def table(*rows, number=1):
    return {"locator": f"PDF {number}쪽 1번 표", "text": "\n".join(rows)}


def read(*sections):
    model = FakeModel()
    steps, notes = analyze_sections(list(sections), model.client)
    return steps, notes, model


class WorkTableTest(unittest.TestCase):
    def test_work_column_is_found_by_its_sentences(self):
        for rows, tools in (
                (["단계 | 조치 요령 | 치공구 | 합격 기준", "A | 커버를 홈에 맞춰 덮는다 | 고무망치 | 들뜸 없음", "B | 고정 나사를 대각 순으로 조인다 | 전동 드라이버 | 머리 돌출 없음"],
                 ["고무망치", "전동 드라이버"]),
                (["순서 | 계측기 | 할 일 | 기준", "1 |  | 축을 손으로 돌린다 | 걸림 없음", "2 | 다이얼 게이지 | 축의 흔들림을 잰다 | 0.05 이하"], ["", "다이얼 게이지"]),
                # 서버가 빈칸을 빼고 넘겨 칸 수가 다른 행
                (["순서 | 계측기 | 할 일 | 기준", "1 | 축을 손으로 돌린다 | 걸림 없음", "2 | 다이얼 게이지 | 축의 흔들림을 잰다 | 0.05 이하"], ["", "다이얼 게이지"]),
                (["요령 | 도구", "덮개를 연다 | 드라이버", "벨트를 뺀다 | "], ["드라이버", ""]),
                (["순번 | 할 일", "10 | 덮개를 연다", "20 | 벨트를 뺀다"], ["", ""]),
                (["순 | 요령", "① | 덮개를 열 것", "② | 벨트 끼우기"], ["", ""]),
                (["구분 | 작업 내용 | 사용 공구", "분해 | 커버 분리 | 드라이버", "조립 | 볼트 조임 | 토크 렌치"], ["드라이버", "토크 렌치"])):
            with self.subTest(header=rows[0]):
                steps, notes, model = read(table(*rows))
                self.assertEqual(([step["quote"] for step in steps], notes, model.sent), (rows[1:], [], []))
                self.assertEqual([step["tool"] for step in steps], tools)
                self.assertTrue(all(step["ordered"] for step in steps))
                # 빈 공구 칸은 이름을 아는 작업표처럼 "값이 없음"으로 알린다.
                self.assertEqual([["값이 없음" in issue for issue in step["issues"]] for step in steps],
                                 [[] if tool or not any(tools) else [True] for tool in tools])

    def test_title_and_content_come_from_the_columns(self):
        section = table("단계 | 조치 요령 | 규격 | 주의사항", "가 | 커버를 덮는다 | M4 | 손 끼임 주의", "나 | 볼트를 조인다 | M8 | -")
        steps, _, _ = read(section)
        self.assertEqual([(step["title"], step["detail"], step["spec"], step["caution"]) for step in steps],
                         [("커버를 덮는다", "조치 요령: 커버를 덮는다\n규격: M4", "M4", "손 끼임 주의"), ("볼트를 조인다", "조치 요령: 볼트를 조인다\n규격: M8", "M8", "")])
        for step in steps:  # 저장한 뒤 다시 나눠도 같다.
            parts = parts_of(section, step["quote"])
            self.assertEqual((parts.title, parts.detail, parts.caution), (step["title"], step["detail"], step["caution"]))

    def test_table_continued_on_the_next_page(self):
        first = table("단계 | 요령 | 치공구", "A | 커버를 덮는다 | 고무망치")
        steps, notes, _ = read(first, page(2), table("B | 볼트를 조인다 | 렌치", "C | 선을 꽂는다 | 집게", number=2))
        self.assertEqual(([step["tool"] for step in steps], notes), (["고무망치", "렌치", "집게"], []))
        numbered = table("번호 | 작업명 | 공구", "1 | 커버를 덮는다 | 고무망치")
        steps, _, _ = read(numbered, table("2 | 볼트를 조인다 | 렌치", number=2))
        self.assertEqual([(step["tool"], step["ordered"]) for step in steps], [("고무망치", True), ("렌치", True)])
        # 고장 조치표가 이어진 것도 작업표가 아니다.
        steps, notes, _ = read(table("증상 | 원인 | 조치", "소음 | 벨트 마모 | 벨트를 교체한다"), table("진동 | 볼트 풀림 | 볼트를 조인다", number=2))
        self.assertEqual((steps, notes), ([], [NOT_WORK, NOT_WORK.replace("1쪽", "2쪽")]))

    def test_continued_table_keeps_the_use_of_its_columns(self):
        rows = ["순서 | 할 일 | 도구 | 유의점", "1 | 뚜껑을 연다 | 드라이버 | 손 끼임", "2 | 거름망을 꺼낸다 | 집게 | 물 튐"]
        whole, _, _ = read(table(*rows))
        parted = [table(*rows[:2]), page(2), table(rows[2], number=2)]
        steps, notes, _ = read(*parted)
        shown = lambda steps: [(step["title"], step["detail"], step["tool"], step["caution"]) for step in steps]
        self.assertEqual((shown(steps), notes), (shown(whole), []))
        self.assertEqual(shown(steps)[1], ("거름망을 꺼낸다", "할 일: 거름망을 꺼낸다\n도구: 집게", "집게", "물 튐"))
        parts = parts_of(parted[2], rows[2], carried=carried_tables(parted)[parted[2]["locator"]])  # 다시 나눠도 같다.
        self.assertEqual((parts.title, parts.detail, parts.caution), (steps[1]["title"], steps[1]["detail"], steps[1]["caution"]))
        # 칸 수가 다르면 이어진 표가 아니다. 열의 쓰임을 넘겨받지 않는다.
        steps, _, _ = read(table(*rows[:2]), table("2 | 거름망을 꺼낸다 | 집게", number=2))
        self.assertEqual((steps[1]["detail"], steps[1]["caution"]), ("거름망을 꺼낸다\n집게", ""))

    def test_rows_of_merged_cells_stay_with_their_step(self):
        rows = ["공정 | 방법 | 공구", "가 | 커버를 연다 | 렌치", " |  | 드라이버", "나 | 핀을 뺀다 | 망치", " | 손을 넣지 않는다 | "]
        steps, notes, _ = read(table(*rows))
        self.assertEqual([step["quote"] for step in steps], ["\n".join(rows[1:3]), "\n".join(rows[3:])])
        self.assertEqual(([step["tool"] for step in steps], steps[1]["caution"], notes), (["렌치 | 드라이버", "망치"], "손을 넣지 않는다", []))

    def test_table_inside_a_page(self):
        rows = ["순서 | 할 일 | 도구", "가 | 커버를 연다 | 렌치", "나 | 핀을 뺀다 | 망치", "마지막에 전원을 켠다."]
        steps, notes = analyze_sections([page(1, *rows)], answer((4, 4, None)).client)
        self.assertEqual(([step["quote"] for step in steps], notes), (rows[1:], []))


class OtherTableTest(unittest.TestCase):
    def test_tables_with_sentences_are_named_once(self):
        for rows in (["증상 | 원인 | 조치", "소음이 난다 | 벨트가 닳았다 | 벨트를 교체한다", "열이 난다 | 기름 부족 | 기름을 채운다"],
                     ["번호 | 증상 | 원인 | 조치", "1 | 소음 확인 | 벨트 마모 | 벨트를 교체한다"],
                     ["점검 항목 | 결과 | 점검일", "벨트 장력을 확인한다 | 양호 | 2026-01-02", "기름을 확인한다 | 양호 | 2026-01-02"],
                     ["개정 번호 | 날짜 | 내용", "1 | 2026-01-02 | 토크 값을 수정한다"],
                     ["항목 | 내용", "전원 | 380 V", "설치 | 바닥에 고정한다", "무게 | 20 kg"],
                     ["항목 | 기준", "벨트 | 처짐이 없어야 한다", "볼트 | 풀림이 없어야 한다"]):
            with self.subTest(header=rows[0]):
                self.assertEqual(read(table(*rows))[:2], ([], [NOT_WORK]))

    def test_tables_without_sentences_are_left_out_quietly(self):
        for rows in (["항목 | 값", "전압 | 380 V", "무게 | 20 kg"], ["품명 | 규격 | 수량", "볼트 | M8 | 4", "와셔 | M8 | 8"],
                     ["계측기 | 관리번호 | 교정일", "토크 렌치 | T-01 | 2026-01-02"]):
            with self.subTest(header=rows[0]):
                self.assertEqual(read(table(*rows))[:2], ([], []))

    def test_blank_result_column_is_still_work(self):
        steps, _, _ = read(table("할 일 | 기준 | 결과", "축을 돌린다 | 걸림 없음 | ", "소리를 듣는다 | 이상음 없음 | "))
        self.assertEqual(len(steps), 2)


class NamedWorkTableTest(unittest.TestCase):
    """할 일을 적는 열의 칸이 "홈 파기"처럼 이름으로만 적힌 표"""

    def test_numbered_rows_are_steps(self):
        for one, two in (("홈 파기", "모서리 다듬기"), ("뒷면 연마", "경계선 긋기 (그림 2)"), ("뒷면 연마", "홈 연마")):
            rows = ["순번 | 대상 | 실시 요령 | 비고", f"1 | 앞판 | {one}", f"2 | 뒤판 | {two}"]
            for given in (rows, [rows[0], *(f"{row} | -" for row in rows[1:])]):  # 빈칸을 빼고 넘긴 표와 다 채운 표
                with self.subTest(rows=given):
                    steps, _, model = read(table(*given))
                    self.assertEqual(([step["quote"] for step in steps], titles(steps), [step["issues"] for step in steps], model.sent), (given[1:], [one, two], [[], []], []))

    def test_other_tables_leave_a_notice(self):
        for rows, want in ((["대상 | 점검 방법 | 결과", "앞판 | 뒷면 연마 | 양호", "뒤판 | 경계선 긋기 | 양호"], [NOT_WORK]),
                           (["증상 | 원인 | 조치 방법", "소음 | 베어링 마모 | 베어링 교체", "누유 | 패킹 손상 | 패킹 교환"], [NOT_WORK]),
                           (["개정 | 내용 | 날짜", "1 | 오기 정정 | 2026-01-02", "2 | 도면 교체 | 2026-02-03"], []),
                           # 모르는 말만 있어도 할 일을 적는 열이 있으면 알린다. 빈 양식과 이름이 "내용"뿐인 열은 아니다.
                           (["순번 | 대상 | 실시 요령 | 비고", "1 | 앞판 | 광택", "2 | 뒤판 | 코팅"], [NOT_WORK]),
                           (["대상 | 점검 방법", "앞판 | 광택", "뒤판 | 코팅"], [NOT_WORK]),
                           (["개정 | 조치 내용 | 날짜", "1 | 표지 | 2026-01-02"], []),
                           (["순번 | 실시 요령 | 비고", "1 |  | ", "2 |  | "], []),
                           (["부품 | 내용", "앞판 | 광택"], [])):
            with self.subTest(header=rows[0]):
                self.assertEqual(read(table(*rows))[:2], ([], want))


class ColumnNameTest(unittest.TestCase):
    def test_tool_and_spec_columns(self):
        for name in ("공구", "사용 공구", "필요 공구", "작업 공구", "특수 공구", "공구명", "도구", "공구 및 장비", "공구/장비", "치공구", "측정기"):
            with self.subTest(name=name):
                self.assertEqual(read(table(f"번호 | 작업명 | {name}", "1 | 커버를 덮는다. | 고무망치"))[0][0]["tool"], "고무망치")
        for name in ("규격", "부품 규격", "규격 및 치수", "규격/사양", "사양", "치수", "호칭"):
            with self.subTest(name=name):
                self.assertEqual(read(table(f"번호 | 작업명 | {name}", "1 | 커버를 덮는다. | M8"))[0][0]["spec"], "M8")
        for name in ("공구 보관함", "사용 금지 공구", "다음 공구", "공구 번호", "규격 적합 여부", "미사용 공구"):
            with self.subTest(name=name):
                step = read(table(f"번호 | 작업명 | {name}", "1 | 커버를 덮는다. | M8 렌치"))[0][0]
                self.assertEqual((step["tool"], step["spec"]), ("", ""))

    def test_joined_column_names(self):
        for name, spec, asked in (("형식·크기", "M8", False), ("부품번호/치수", "M8", False), ("모델(규격)", "M8", False), ("규격(mm)", "M8", False), ("부품명·규격", "M8", True),
                                  ("품명(규격)", "M8", True), ("부품번호", "", False), ("부품명/수량", "", False)):
            for work in ("작업명", "할 일"):
                with self.subTest(name=name, work=work):
                    step = read(table(f"번호 | {work} | {name}", "1 | 커버를 덮는다. | M8"))[0][0]
                    self.assertEqual((step["spec"], bool(step["issues"])), (spec, asked))
        step = read(table("번호 | 작업명 | 부품명·규격 | 규격", "1 | 커버를 덮는다. | 볼트 | M8"))[0][0]
        self.assertEqual((step["spec"], step["issues"]), ("M8", []))  # 규격 열이 따로 있다.

    def test_unknown_column_is_named_once(self):
        for work in ("작업명", "할 일"):
            rows = [f"번호 | {work} | 챙길 것 | 비고", "1 | 핀을 친다. | 고무 망치 | 천천히", "2 | 핀을 뺀다. | 집게 | -"]
            message = "「챙길 것」 열은 규격이나 공구로 읽지 않았습니다. 원문을 확인하세요."
            with self.subTest(work=work):
                steps, notes, _ = read(table(*rows))
                self.assertEqual(([step["quote"] for step in steps], notes), (rows[1:], [f"PDF 1쪽 1번 표: {message}"]))
                self.assertEqual([step["issues"] for step in steps], [[], []])
                self.assertEqual(read(table(rows[0], "1 | 핀을 친다. |  | 천천히", "2 | 핀을 뺀다. |  | "))[1], [])  # 값이 없다.
            for name, noted in (("쓰는 연장", 0), ("연장대", 1), ("연장 시간", 1), ("합격 기준", 0), ("토크(N·m)", 0)):
                with self.subTest(work=work, name=name):
                    steps, notes, _ = read(table(f"번호 | {work} | {name}", "1 | 핀을 친다. | 고무 망치"))
                    self.assertEqual((len(notes), steps[0]["tool"]), (noted, "고무 망치" if name == "쓰는 연장" else ""))

    def test_two_columns_for_one_field_are_joined_in_order(self):
        steps, _, _ = read(table("번호 | 작업명 | 공구 | 특수 공구", "1 | 커버를 연다. | 렌치 | 풀러", "2 | 핀을 뺀다. | 렌치 | 렌치", "3 | 핀을 넣는다. |  | 망치"))
        self.assertEqual([step["tool"] for step in steps], ["렌치 | 풀러", "렌치", "망치"])


WIRES = ["순서 | 작업 내용 | 공구", "1 | 전선을 단자에 끼운다 | 압착기", "2 | 나사를 조인다 | 드라이버"]
COVER = ["차례 | 할 일 | 도구", "1 | 덮개를 맞춘다 | 걸레", "2 | 볼트를 조인다 | 렌치"]
PARTS = ["부품 | 규격 | 수량", "덮개 볼트 | M8 | 4", "와셔 | M8 | 4"]
WIRED, COVERED = ["전선을 단자에 끼운다", "나사를 조인다"], ["덮개를 맞춘다", "볼트를 조인다"]


def titles(steps):
    return [step["title"] for step in steps]


class TableTitleTest(unittest.TestCase):
    """작업표 바로 위의 번호 제목"""

    def test_title_in_the_same_text(self):
        for title in ("4. 배선 작업표", "4.2 배선 작업", "나. 배선 작업", "Ⅳ. 배선 작업", "(2) 배선 작업", "4. 작업 순서"):
            for rows, want in ((WIRES, WIRED), (COVER, COVERED)):
                with self.subTest(title=title, header=rows[0]):
                    steps, notes = analyze_sections([page(1, title, *rows)], FakeModel().client)
                    self.assertEqual((titles(steps), notes, [step["issues"] for step in steps]), (want, [], [[], []]))
        steps, _ = analyze_sections([page(1, "3. 조립", "3.1 배선 작업", *WIRES)], FakeModel().client)
        self.assertEqual(titles(steps), WIRED)

    def test_work_above_a_table_stays(self):
        for row, rows in (("4. 덮개 조립", PARTS), ("4. 덮개를 조립한다.", PARTS), ("4. 아래 순서로 배선을 연결한다.", WIRES)):
            with self.subTest(row=row, header=rows[0]):
                steps, _ = analyze_sections([page(1, "3. 전원을 내린다.", row, *rows)], FakeModel().client)
                self.assertEqual(titles(steps)[:2], ["전원을 내린다.", row[3:]])
        steps, _ = analyze_sections([page(1, "1. 전원 차단", "2. 덮개 분리", "3. 배선 작업", *WIRES)], FakeModel().client)
        self.assertEqual(titles(steps), ["전원 차단", "덮개 분리", *WIRED])

    def pdf(self, *pages):
        """원본 PDF의 바이트와, 서버처럼 쪽의 글과 표를 따로 나눈 구역."""
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "a.pdf")
            write_pdf(path, [[drawn(*part) if isinstance(part, list) else part for part in parts] for parts in pages])
            data = path.read_bytes()
        sections = []
        for number, parts in enumerate(pages, 1):
            sections.append(page(number, *(part for part in parts if isinstance(part, str))))
            sections += [{"locator": f"PDF {number}쪽 {place}번 표", "text": "\n".join(rows)} for place, rows in enumerate((part for part in parts if isinstance(part, list)), 1)]
        return data, sections

    def test_title_of_a_table_handed_over_apart(self):
        for pages, want in (
                ([["3.1 배선 작업", WIRES, "3.2 덮개 조립", COVER]], WIRED + COVERED),
                ([["3. 전원을 내린다.", "4. 배선 작업표", WIRES, "5. 전원을 올린다."]], ["전원을 내린다.", "전원을 올린다.", *WIRED]),
                ([["정비 지침서"], ["4. 배선", "4.1 전원 쪽", WIRES]], WIRED),
                # 표가 작업이 아니거나, 문장으로 적힌 단계이거나, 표에서 떨어진 단계
                ([["4. 덮개 조립", PARTS, "5. 덮개 청소", "6. 배선 작업", WIRES]], ["덮개 조립", "덮개 청소", *WIRED]),
                ([["4. 아래 순서로 배선을 연결한다.", WIRES]], ["아래 순서로 배선을 연결한다.", *WIRED])):
            with self.subTest(pages=pages):
                data, sections = self.pdf(*pages)
                before = [dict(section) for section in sections]
                self.assertEqual(titles(analyze_sections(sections, FakeModel().client, data)[0]), want)
                self.assertEqual(sections, before)  # 받은 구역은 바꾸지 않는다.

    def test_unknown_places_change_nothing(self):
        data, sections = self.pdf(["4. 배선 작업", WIRES])
        want = analyze_sections(sections, FakeModel().client)
        self.assertEqual(titles(want[0]), ["배선 작업", *WIRED])
        changed = [{**sections[0], "text": "4. 배선  작업"}, sections[1]]
        for name, pdf, given in (("깨진 파일", b"%PDF-1.7 broken", sections), ("잘린 파일", data[:len(data) // 2], sections), ("다른 글", data, changed), ("다른 문서", self.pdf(["가"])[0], sections)):
            with self.subTest(name=name):
                self.assertEqual(titles(analyze_sections(given, FakeModel().client, pdf)[0])[1:], WIRED)
                self.assertEqual(len(analyze_sections(given, FakeModel().client, pdf)[0]), 3)

    def test_file_is_opened_only_when_needed(self):
        for pages in ([["1. 전원을 내린다.", WIRES]], [["1. 덮개 조립", PARTS]], [["1. 덮개 조립"]]):
            data, sections = self.pdf(*pages)
            with self.subTest(pages=pages), mock.patch("pdfplumber.open") as opened:
                analyze_sections(sections, FakeModel().client, data)
                opened.assert_not_called()

    def test_title_of_a_table_without_work(self):
        note = "PDF 1쪽 2행: 번호가 있는 원문이 단계에서 누락됐습니다."
        for rows in (PARTS, ["점검 항목 | 결과", "유량 | 양호"]):
            for row, kept in (("2. 준비할 자재", False), ("2. 덮개 조립", True)):
                parts = ["1. 전원을 내린다.", row, rows]
                data, sections = self.pdf(parts)
                for name, given, pdf in (("같은 글", [page(1, *parts[:2], *rows)], None), ("따로 넘어온 표", sections, data)):
                    with self.subTest(name=name, row=row, header=rows[0]):
                        steps, notes = analyze_sections(given, FakeModel().client, pdf)
                        self.assertEqual((titles(steps), notes), (["전원을 내린다.", row[3:]], []) if kept else (["전원을 내린다."], [note]))

    def test_label_between_two_titles(self):
        parts = ["1. 전원 차단", "2. 덮개 분리", "3. 조립", "필요 공구: 렌치", "3.1 배선 작업"]
        data, sections = self.pdf([*parts, WIRES])
        for name, given, pdf in (("같은 글", [page(1, *parts, *WIRES)], None), ("따로 넘어온 표", sections, data)):
            with self.subTest(name=name):
                steps, _ = analyze_sections(given, FakeModel().client, pdf)
                self.assertEqual([step["title"] for step in steps if not step["issues"]], ["전원 차단", "덮개 분리", *WIRED])
                self.assertTrue(all("필요 공구: 렌치" in step["quote"] for step in steps if step["issues"]))  # 남은 이름표 행에는 확인 표시가 붙는다.

    def test_server_hands_over_the_file(self):
        data, sections = self.pdf(["4. 배선 작업", WIRES])
        with mock.patch.object(connect, "client", return_value=FakeModel().client):
            self.assertEqual(titles(connect.make_steps(data, sections, lambda text: None)["steps"]), WIRED)


class TableNumberTest(unittest.TestCase):
    def ordered(self, *sections):
        return [(step["ordered"], step["issues"]) for step in read(*sections)[0]]

    def test_each_table_counts_from_one(self):
        second = [row.replace("1 |", "{} |").replace("2 |", "{} |") for row in COVER]
        apart = lambda first, last: ({"locator": "PDF 1쪽 1번 표", "text": "\n".join(WIRES)},
                                     {"locator": "PDF 1쪽 2번 표", "text": "\n".join(second).format(first, last)})
        fine, wrong = (True, []), (False, ["단계 번호가 연속적이지 않습니다."])
        self.assertEqual(self.ordered(*apart(1, 2)), [fine] * 4)
        self.assertEqual(self.ordered(*apart(3, 4)), [fine] * 4)  # 앞 표에 이어 세는 표
        self.assertEqual(self.ordered(*apart(1, 4)), [fine] * 3 + [wrong])
        self.assertEqual(self.ordered(*apart(5, 6)), [fine] * 2 + [wrong, fine])
        # 같은 글 안에서도 새 제목 아래의 표는 1부터 세거나 이어 센다.
        for first, last in ((1, 2), (3, 4)):
            self.assertEqual(self.ordered(page(1, *WIRES, "4. 덮개 조립", *"\n".join(second).format(first, last).splitlines())), [fine] * 4)

    def test_work_in_a_cell_is_not_asked_about(self):
        rows = ["순서 | 작업 내용 | 공구", "1 | 덮개를 맞춘다 | 걸레", "2 | 덮개 볼트를 조인다 | 렌치"]
        steps, _ = analyze_sections([table(*rows)], answer((2, 3, None)).client)
        self.assertEqual([step["issues"] for step in steps], [[], []])
        # 칸에 이름만 있으면 묻는다.
        steps, _ = analyze_sections([table("순서 | 작업 내용 | 공구", "1 | 덮개 | 걸레", "2 | 볼트 | 렌치")], answer((2, 3, None)).client)
        self.assertTrue(any(DIVIDED in step["issues"] for step in steps))


class CellEndTest(unittest.TestCase):
    def test_marks_and_nouns_at_the_end_of_a_cell(self):
        for one, two in (("필터를 끼운다 (그림 3 참조)", "오일을 채운다(1 L)"), ("필터를 끼운다[그림 3]", "오일을 채운다[그림 4]."), ("필터를 끼운다*", "오일을 채운다**"),
                         ("볼트를 조임", "오일을 채움"), ("나사를 풂", "손잡이를 밂")):
            rows = [f"1 | {one} | 걸레", f"2 | {two} | 깔때기"]
            with self.subTest(one=one):
                self.assertEqual(titles(read(table(*rows))[0]), [one, two])
                self.assertEqual(titles(read(table("할 일 | 챙길 것", *(row[4:] for row in rows)))[0]), [one, two])
        for one, two in (("볼트 풀림", "오일 넘침"), ("전원 (그림 3)", "필터*"), ("손을 넣지 말 것*", "장갑을 낄 것 (주의)")):
            with self.subTest(one=one):
                self.assertEqual(read(table(f"가 | {one}", f"나 | {two}"))[0], [])

    def test_value_whose_column_is_unknown(self):
        """서버가 빈칸을 빼고 넘긴 행"""
        note = "표의 빈칸 때문에 「걸레」의 열을 알 수 없습니다. 규격과 공구를 원문에서 확인하세요."
        for header, marks in (("순서 | 작업 내용 | 규격 | 공구", "12"), ("단계 | 조치 요령 | 규격 | 치공구", "AB")):
            for last, want in (("덮개를 닫는다 | 걸레", [note]), ("덮개를 닫는다", []), ("덮개를 닫는다 | M6 | 걸레", [])):
                with self.subTest(header=header, last=last):
                    steps, _, _ = read(table(header, f"{marks[0]} | 볼트를 조인다 | M8 | 렌치", f"{marks[1]} | {last}"))
                    self.assertEqual([[issue for issue in step["issues"] if "빈칸 때문에" in issue] for step in steps], [[], want])
        # 작업 칸의 자리로 열을 맞출 수 있는 행
        steps, _, _ = read(table("순서 | 계측기 | 할 일 | 기준", "1 | 축을 손으로 돌린다 | 걸림 없음", "2 | 다이얼 게이지 | 축의 흔들림을 잰다 | 0.05 이하"))
        self.assertFalse([issue for step in steps for issue in step["issues"] if "빈칸 때문에" in issue])

    def test_empty_caution_heading(self):
        for rows in (["1. 전원을 내린다.", "안전 수칙", " | | "], ["1. 전원을 내린다.", "주의사항", "|"]):
            with self.subTest(rows=rows):
                steps, _ = analyze_sections([page(1, *rows)], FakeModel().client)
                self.assertTrue(steps and all(step["detail"].strip() or step["caution"].strip() for step in steps))
        steps, _ = analyze_sections([page(1, "1. 전원을 내린다.", "안전 수칙", "손을 넣지 말 것.")], FakeModel().client)
        self.assertIn("손을 넣지 말 것.", "".join(step["caution"] for step in steps))


if __name__ == "__main__":
    unittest.main()

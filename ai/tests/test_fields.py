"""공구·규격 칸 시험(ai/llm/pdf_fields.py). DB와 실제 모델 없이 돈다. 실행: python -m unittest discover -s tests -p test_fields.py"""
import unittest

from ai.llm.pdf_fields import trim
from ai.llm.pdf_parts import read_label
from ai.manuals import analyze_sections
from test_batches import FakeModel, page


def answer(*steps):
    """[(첫 행, 끝 행, 값)]을 그대로 돌려주는 가짜 모델."""
    return FakeModel(steps=lambda data: [
        {"first": first, "last": last, "facts": values or None} for first, last, values in steps
        if first in {row["id"] for row in data["lines"]}])


def read(model, *rows):
    return analyze_sections([page(1, *rows)], model.client)


def fields(steps, name):
    return [step[name] for step in steps]


class LabelTest(unittest.TestCase):
    def test_labeled_value_wins_over_the_model(self):
        rows = ["1. 볼트를 조인다.", "공구: 토크 렌치", "규격: M10"]
        for values in (None, {"tool": "볼트", "spec": "볼트"}, {"tool": "지어낸 공구", "spec": "99 mm"}):
            with self.subTest(values=values):
                steps, notes = read(answer((1, 3, values)), *rows)
                self.assertEqual((steps[0]["tool"], steps[0]["spec"], steps[0]["issues"], notes), ("토크 렌치", "M10", [], []))

    def test_written_forms_of_a_label(self):
        for row, tool, spec in (
                ("사용 공구 : 5 mm 육각 렌치", "5 mm 육각 렌치", ""), ("- 공구：렌치, 드라이버", "렌치, 드라이버", ""),
                ("공구: 17 mm 복스, 규격: M10", "17 mm 복스", "M10"), ("볼트 규격: M8 x 25 / 공구: 복스", "복스", "M8 x 25"),
                ("공구: 렌치 토크: 12 N·m", "렌치", ""), ("[공구] 렌치", "렌치", ""), ("규격: M10 (스테인리스)", "", "M10 (스테인리스)"),
                ("공구 | 렌치", "렌치", ""), ("공구: 없음", "", ""), ("규격: ___", "", ""),
                ("사용 금지 공구: 그라인더", "", ""), ("공구 보관함: 3번 선반", "", "")):
            with self.subTest(row=row):
                step = read(answer((1, 2, None)), "1. 부품을 상자에 넣는다.", row)[0][0]
                self.assertEqual((step["tool"], step["spec"]), (tool, spec))
        step = read(answer((1, 1, None)), "1. 볼트를 조인다. (공구: 토크 렌치)")[0][0]
        self.assertEqual(step["tool"], "토크 렌치")

    def test_repeated_labels_are_all_kept_in_order(self):
        rows = ["1. 볼트를 조인다.", "공구: 십자 드라이버", "공구: 토크 렌치", "공구: 십자 드라이버", "규격: M8", "규격: M10"]
        step = read(answer((1, 6, {"tool": "토크 렌치"})), *rows)[0][0]
        self.assertEqual((step["tool"], step["spec"]), ("십자 드라이버 | 토크 렌치", "M8 | M10"))
        self.assertEqual(step["issues"], ["규격이 2개 적혀 있습니다. 각각 어디에 쓰는 규격인지 원문에서 확인하세요."])

    def test_label_stays_with_its_own_step(self):
        rows = ["1. 볼트를 푼다.", "공구: 복스", "2. 커버를 연다.", "3. 볼트를 조인다.", "공구: 토크 렌치"]
        # 모델이 행을 잘못 묶고 옆 단계의 값을 주어도 제자리의 값만 들어간다.
        steps, _ = read(answer((1, 3, {"tool": "토크 렌치"}), (3, 3, {"tool": "복스"}), (4, 4, {"tool": "복스"}), (5, 5, {"spec": "토크 렌치"})), *rows)
        self.assertEqual([step["quote"] for step in steps], ["\n".join(rows[:2]), rows[2], "\n".join(rows[3:])])
        self.assertEqual(fields(steps, "tool"), ["복스", "", "토크 렌치"])

    def test_label_row_without_a_number_belongs_to_the_work_above(self):
        rows = ["볼트를 푼다.", "공구: 복스", "핀을 뽑는다.", "공구: 펜치"]
        for spans in (((1, 1, None), (2, 3, None), (4, 4, None)), ((1, 1, None), (3, 3, None))):
            with self.subTest(spans=spans):
                steps, notes = read(answer(*spans), *rows)
                self.assertEqual((fields(steps, "tool"), notes), (["복스", "펜치"], []))
        # 이름표가 작업보다 먼저 나오는 문서
        rows = ["공구: 복스", "볼트를 푼다.", "공구: 펜치", "핀을 뽑는다."]
        self.assertEqual(fields(read(answer((1, 2, None), (3, 4, None)), *rows)[0], "tool"), ["복스", "펜치"])


class ValueTest(unittest.TestCase):
    def judged(self, name, row, value, part=""):
        step = read(answer((1, 1, {name: value, "part": part})), row)[0][0]
        return step[name], bool(step["issues"])

    def test_places_states_and_actions_are_not_a_spec(self):
        for row, value in (("1. 풀러를 축 끝에 맞춘다.", "축 끝에"), ("1. 링을 홈 바닥까지 누른다.", "홈 바닥까지"), ("1. 새 패킹을 넣는다.", "새"),
                           ("1. 마모된 벨트를 뺀다.", "마모된"), ("1. 차단기를 레일에 건다.", "레일"), ("1. 밸브를 천천히 닫는다.", "밸브를 천천히 닫는다."),
                           ("1. 드레인 콕을 열어 둔다.", "드레인 콕"), ("1. 새 패킹을 넣는다.", "새 패킹"), ("1. 패킹을 넣는다.", "패킹"),
                           ("1. 토크 렌치로 돌린다.", "토크 렌치"), ("1. 케이블을 정리한다.", "1. 케이블을 정리한다.")):
            with self.subTest(value=value):
                self.assertEqual(self.judged("spec", row, value), ("", False))

    def test_real_specs_are_never_removed(self):
        for value in ("M10", "M12x40", "P-22A", "6204", "ISO VG 220", "SUS304", "NBR", "A형", "6 mm²", "1/2 인치", "Φ8", "0.4 MPa", "10 A", "3.2~4.5 mm"):
            for row in (f"1. {value} 부품을 끼운다.", f"1. 부품을 {value}로 바꾼다.", f"1. {value}를 조인다."):
                with self.subTest(row=row):
                    self.assertEqual(self.judged("spec", row, value), (value, False))

    def test_doubtful_values_are_kept_and_asked_about(self):
        for name, row, value in (("spec", "1. 중형 볼트를 고른다.", "중형"), ("spec", "1. 이중형을 끼운다.", "이중형"), ("spec", "1. 스테인리스를 고른다.", "스테인리스"), ("spec", "1. 볼트 8개를 센다.", "8개"),
                                 ("tool", "1. 받침목을 놓는다.", "받침목")):
            with self.subTest(value=value):
                self.assertEqual(self.judged(name, row, value), (value, True))
        self.assertEqual(self.judged("spec", "1. 링 P-22A를 끼운다.", "링 P-22A를 끼운다."), ("P-22A", True))

    def test_torque_is_not_a_spec(self):
        for row, value, spec, asked in (
                ("1. 덮개 볼트를 20 N·m로 조인다.", "20 N·m", "", False), ("1. 핀을 10~12 N·m로 조인다.", "10~12 N·m로", "", False),
                ("1. 축 M12 70 N·m로 조인다.", "M12 70 N·m", "M12", False), ("1. 축 M12 4개, 70 N·m로 조인다.", "M12 4개, 70 N·m", "M12 4개", False),
                ("1. 축 M12 70 N·m 스테인리스로 조인다.", "M12 70 N·m 스테인리스", "M12 70 N·m 스테인리스", True)):
            with self.subTest(value=value):
                self.assertEqual(self.judged("spec", row, value), (spec, asked))

    def test_tool_and_size_written_in_a_sentence(self):
        for row, tool in (("1. 차단기를 내리고 검전기로 전압이 없는지 확인한다.", "검전기"), ("1. 피복을 와이어 스트리퍼로 10 mm 벗긴다.", "와이어 스트리퍼"),
                          ("1. 캡이 조여졌는지 토크 렌치로 확인한다.", "토크 렌치"), ("1. 거름망을 꺼내 붓으로 턴다.", "붓"),
                          ("1. 너트를 17 mm 스패너로 풀고 핀을 망치와 펀치로 뺀다.", "17 mm 스패너 | 망치와 펀치"), ("1. 스패너를 사용하여 푼다.", "스패너"),
                          ("1. 낡은 부품을 새 펌프로 교체한다.", ""), ("1. 나사를 절반 정도로 돌린다.", ""), ("1. 규정으로 정한 값을 본다.", ""),
                          ("1. 드라이버로 후비지 말고 손으로 뺀다.", ""), ("1. 왼쪽으로 민다.", "")):
            with self.subTest(row=row):
                self.assertEqual(self.judged("tool", row, ""), (tool, False))
        for row, spec in (("1. 고정 볼트 M12 4개를 조인다.", "M12"), ("1. M8x25 육각 볼트를 끼운다.", "M8x25"),
                          ("1. 볼트 M8과 볼트 M10을 끼운다.", ""), ("1. M10 자리를 닦는다.", "")):
            with self.subTest(row=row):
                self.assertEqual(self.judged("spec", row, ""), (spec, False))

    def test_part_being_worked_on_is_not_a_tool(self):
        for row, value in (("1. 새 개스킷을 끼우고 커버를 덮는다.", "커버"), ("1. 고정 너트를 다시 조인다.", "고정 너트"), ("1. 엘리먼트를 교체한다.", "엘리먼트")):
            with self.subTest(value=value):
                self.assertEqual(self.judged("tool", row, value), ("", False))
        for row, value in (("1. 볼트를 스패너로 조인다.", "스패너"), ("1. 베어링 풀러를 축 끝에 맞춘다.", "베어링 풀러"), ("1. 면을 광목천으로 닦는다.", "광목천"),
                           ("1. 청소기를 분리해 둔다.", "청소기")):
            with self.subTest(value=value):
                self.assertEqual(self.judged("tool", row, value), (value, False))

    def test_table_columns_are_not_judged(self):
        table = {"locator": "PDF 1쪽 1번 표", "text": "번호 | 작업명 | 규격 | 공구\n1 | 커버를 덮는다. | 중형 | 받침목"}
        step = analyze_sections([table], FakeModel().client)[0][0]
        self.assertEqual((step["spec"], step["tool"], step["issues"]), ("중형", "받침목", []))


class PlainLabelTest(unittest.TestCase):
    """콜론 없이 적힌 이름표"""

    def test_read_label(self):
        for text, expected in (
                ("체결 토크 12 N·m", ("토크", "체결 토크", "12 N·m")), ("사용 공구 : 유성펜", ("공구", "사용 공구", "유성펜")), ("공구명  니퍼", ("공구", "공구명", "니퍼")),
                ("볼트 규격 M5×10", ("규격", "볼트 규격", "M5×10")), ("절단 길이 300 mm", ("길이", "절단 길이", "300 mm")), ("건조 시간 10분", ("시간", "건조 시간", "10분")),
                ("예열 온도 60 °C", ("온도", "예열 온도", "60 °C")), ("호칭 M8", ("규격", "호칭", "M8")), ("사용 공구 십자 드라이버, 니퍼", ("공구", "사용 공구", "십자 드라이버, 니퍼")),
                ("공구 토크 렌치", ("공구", "공구", "토크 렌치")), ("공구  니퍼    규격  M5", ("공구", "공구", "니퍼")), ("간격 0.5~0.8 mm", ("간격", "간격", "0.5~0.8 mm"))):
            with self.subTest(text=text):
                self.assertEqual(read_label(text), expected)
        for text in ("규격 확인", "공구 상자를 연다.", "공구 준비", "1. 공구를 챙긴다.", "온도 조절", "간격 조정 0.5 mm", "규격  수량  단위", "길이 300 mm 전선을 자른다", "온도 센서 2개",
                     "공구 사용 시 주의", "공구함 열쇠", "압력 게이지를 본다"):
            with self.subTest(text=text):
                self.assertIsNone(read_label(text))

    def test_plain_labels_fill_their_own_fields(self):
        rows = ["1. 단자를 조인다.", "지정 공구 별렌치", "볼트 규격  M5×10", "절단 길이 300 mm", "주의  모서리를 누르지 말 것."]
        for values in (None, {"tool": "지정 공구 별렌치", "spec": "절단 길이 300 mm"}):
            with self.subTest(values=values):
                step = read(answer((1, 5, values)), *rows)[0][0]
                self.assertEqual((step["tool"], step["spec"], step["caution"], step["issues"]), ("별렌치", "M5×10", rows[4], []))
                self.assertIn("절단 길이 300 mm", step["detail"])

    def test_label_of_another_field_is_not_a_spec(self):
        for value in ("절단 길이 300 mm", "가압 시간 30초", "체결 토크 7 N·m", "허용 차이 1 mm"):
            with self.subTest(value=value):
                step = read(answer((1, 2, {"spec": value})), "1. 판을 붙인다.", value)[0][0]
                self.assertEqual((step["spec"], value in step["detail"]), ("", True))


class SentenceToolTest(unittest.TestCase):
    def tool(self, row, value=""):
        return read(answer((1, 1, {"tool": value})), f"1. {row}")[0][0]["tool"]

    def test_words_that_are_not_tools_here(self):
        for row, value in (("볼트를 한 줄로 놓는다.", "줄"), ("여러 줄로 감는다.", "줄"), ("서보 드라이버로 24 V 전원 신호를 보낸다.", "서보 드라이버"),
                           ("모터 드라이버로 가는 배선을 정리한다.", "모터 드라이버"), ("소켓으로 전선을 꽂는다.", "소켓"), ("토크 렌치로 표시된 버튼을 누른다.", "토크 렌치"),
                           ("토크 렌치로 적힌 버튼을 누른다.", "토크 렌치"), ("토크 렌치로 표기된 버튼을 누른다.", "토크 렌치"), ("토크 렌치로 부르는 버튼을 누른다.", "토크 렌치"),
                           ("이 조건으로 돌린다.", ""), ("세 건으로 나눈다.", ""), ("압력계로 압력을 확인한다.", "")):
            with self.subTest(row=row):
                self.assertEqual((self.tool(row), self.tool(row, value)), ("", ""))

    def test_tools_named_in_a_sentence(self):
        for row, tool in (("히트건으로 데운다.", "히트건"), ("에어건으로 불어 낸다.", "에어건"), ("글루건으로 붙인다.", "글루건"), ("저저항계로 재고 적는다.", "저저항계"),
                          ("절연 저항계로 측정한다.", "절연 저항계"), ("유성 펜으로 표시한다.", "유성 펜"), ("연마 패드로 문지른다.", "연마 패드"), ("거친 면을 줄로 다듬는다.", "줄"),
                          ("반원 줄로 모서리를 간다.", "반원 줄"), ("전동 드라이버로 나사를 조인다.", "전동 드라이버"), ("19 mm 소켓으로 너트를 푼다.", "19 mm 소켓"),
                          ("손전등으로 안쪽을 비춘다.", "손전등"), ("직각자로 각을 본다.", "직각자"), ("핀셋으로 링을 집는다.", "핀셋"), ("노기스로 지름을 잰다.", "노기스"), ("쇠솔로 녹을 턴다.", "쇠솔")):
            with self.subTest(row=row):
                self.assertEqual((self.tool(row), self.tool(row, tool)), (tool, tool))

    def test_tools_not_to_be_used(self):
        for name in ("미사용 공구", "제외 공구", "사용하지 않는 공구", "사용 금지 공구"):
            for value in (None, {"tool": "임팩트 렌치"}):
                with self.subTest(name=name, value=value):
                    self.assertEqual(read(answer((1, 2, value)), "1. 볼트를 조인다.", f"{name}: 임팩트 렌치")[0][0]["tool"], "")


class SpecPieceTest(unittest.TestCase):
    def spec(self, row, value="", *below):
        step = read(answer((1, 1 + len(below), {"spec": value})), f"1. {row}", *below)[0][0]
        return step["spec"], bool(step["issues"])

    def test_piece_of_a_sentence(self):
        for row, value, expected in (
                ("금형 온도를 40 ℃ 아래로 식힌다.", "금형 온도를 40 ℃ 아래로", ("금형 온도를 40 ℃ 아래로", True)), ("틈을 10 mm 이하로 맞춘다.", "10 mm 이하로", ("10 mm 이하", False)),
                ("볼트를 M10으로 바꾼다.", "M10으로", ("M10", False)), ("로프 6×37 IWRC 16 mm를 건다.", "6×37 IWRC 16 mm", ("6×37 IWRC 16 mm", False)),
                ("외경 100 mm 관을 끼운다.", "외경 100 mm", ("외경 100 mm", False))):
            with self.subTest(value=value):
                self.assertEqual(self.spec(row, value), expected)

    def test_forbidden_or_cut_sizes(self):
        for value in ("", "M8x20"):
            self.assertEqual(self.spec("볼트 M8x20은 사용 금지이므로 표준품을 체결한다.", value), ("", False))
        self.assertEqual(self.spec("볼트 M8A를 교체한다."), ("M8A", False))

    def test_torque_written_in_a_spec_label(self):
        self.assertEqual(self.spec("볼트를 끼운다.", "", "규격: M8x20 (체결 토크 25 N·m)"), ("M8x20", False))
        self.assertEqual(self.spec("볼트를 끼운다.", "", "규격: 25 N·m"), ("", True))


class NameAndCodeTest(unittest.TestCase):
    def step(self, row, *below, **values):
        return read(answer((1, 1 + len(below), values or None)), f"1. {row}", *below)[0][0]

    def test_part_code_in_a_sentence(self):
        for row, spec in (("옆면에 K-4 긴 받침을 끼운다.", "K-4"), ("K-4 도면을 본다.", ""), ("상자를 A-1 구역으로 옮긴다.", ""), ("A-1 단자에 선을 끼운다.", ""),
                          ("K-4 받침과 K-5 받침을 끼운다.", ""), ("홈에 G25 패킹을 두 개씩 넣는다.", "G25"),
                          ("G25 패킹을 단자에 끼운다.", "G25"), ("AB-12 스위치를 교체한다.", "AB-12")):
            with self.subTest(row=row):
                self.assertEqual((self.step(row)["spec"], self.step(row)["issues"]), (spec, []))
        for row, value, spec in (("K-4 도면을 본다.", "K-4", ""), ("G25 패킹을 단자에 끼운다.", "G25", "G25"), ("AB-12 스위치를 교체한다.", "AB-12", "AB-12"), ("상자를 A-1 구역으로 옮긴다.", "A-1", ""), ("옆면에 K-4 긴 받침을 끼운다.", "K-4", "K-4"),
                                 ("홈에 G25 패킹을 두 개씩 넣는다.", "두 개씩", "G25"), ("패킹을 3개씩 넣는다.", "3개씩", "")):
            with self.subTest(row=row, value=value):
                self.assertEqual((self.step(row, spec=value)["spec"], self.step(row, spec=value)["issues"]), (spec, []))

    def test_hands_and_eyes_are_not_tools(self):
        for row, value in (("판을 손으로 누른다.", "손"), ("판을 맨손으로 누른다.", "맨손"), ("손작업으로 다듬는다.", "손작업"), ("육안으로 틈을 본다.", "육안")):
            with self.subTest(row=row):
                step = self.step(row, tool=value)
                self.assertEqual((step["tool"], step["issues"]), ("", []))

    def test_tools_read_from_the_sentence(self):
        for row, tool in (("레버 블록으로 당긴다.", "레버 블록"), ("송곳으로 구멍을 뚫는다.", "송곳"), ("돋보기를 대고 눈금을 본다.", "돋보기"), ("덮개를 대고 볼트를 끼운다.", "")):
            with self.subTest(row=row):
                self.assertEqual((self.step(row)["tool"], self.step(row)["issues"]), (tool, []))

    def test_things_that_are_often_parts_are_asked_about(self):
        for row, value, asked in (("그릇을 받침대에 올린다.", "받침대", True), ("핸들을 돌린다.", "핸들", True), ("크레인으로 든다.", "크레인", False), ("크레인으로, 천천히 든다.", "크레인", False),
                                  ("받침대를 사용해 그릇을 올린다.", "받침대", False), ("나사를 렌치에 맞춘다.", "렌치", False)):
            with self.subTest(row=row):
                step = self.step(row, tool=value)
                self.assertEqual((step["tool"], step["issues"]), (value, [f"공구 칸의 「{value}」 값이 공구인지 원문에서 확인하세요."] if asked else []))
        step = self.step("그릇을 올린다.", "공구: 받침대", tool="받침대")  # 이름표의 값
        self.assertEqual((step["tool"], step["issues"]), ("받침대", []))

    def test_tools_in_brackets_after_a_sentence(self):
        for row, tool in (("못을 뺀다. (장도리, 펜치)", "장도리 | 펜치"), ("볼트를 푼다(육각 렌치).", "육각 렌치"), ("볼트를 푼다. (M10, 17 mm 스패너)", "17 mm 스패너"),
                          ("필터를 끼운다. (그림 3)", ""), ("나사를 조인다. (드라이버 사용 금지)", ""), ("압력계(게이지)를 본다.", "")):
            with self.subTest(row=row):
                self.assertEqual((self.step(row)["tool"], self.step(row)["issues"]), (tool, []))

    def test_other_brackets_around_a_label(self):
        for one, two in ("〔〕", "〈〉"):
            with self.subTest(bracket=one):
                caution = f"{one}주의{two} 손을 넣지 않는다."
                step = self.step("볼트를 조인다.", f"{one}공구{two} 토크 렌치", f"{one}규격{two} M8", caution)
                self.assertEqual((step["tool"], step["spec"], step["caution"], step["issues"]), ("토크 렌치", "M8", caution, []))

    def test_size_and_tool_in_brackets(self):
        row = "볼트를 푼다. (M10, 17 mm 스패너)"
        for values in ({"spec": "M10, 17 mm", "tool": "스패너"}, {"spec": "M10", "tool": "17 mm 스패너"}, {"spec": "M10", "tool": "M10, 17 mm 스패너"}):
            with self.subTest(values=values):
                step = self.step(row, **values)
                self.assertEqual((step["spec"], step["tool"], step["issues"]), ("M10", "17 mm 스패너", []))

    def test_size_copied_only_in_part(self):
        """모델이 "M6×16"에서 "M6"만 옮기면 원문에 적힌 대로 되돌린다."""
        for row, value, spec, asked in (
                ("M6×16 볼트를 조인다.", "M6", "M6×16", False), ("M12 x 1.75 볼트를 조인다.", "M12", "M12 x 1.75", False), ("SUS304-2B 판을 댄다.", "SUS304", "SUS304-2B", False),
                ("M6×16 볼트를 조이고 M6×16 볼트를 닦는다.", "M6", "M6×16", False), ("M6×16 볼트를 M6 구멍에 끼운다.", "M6", "M6", False), ("M6×16 볼트와 M6×20 볼트를 조인다.", "M6", "M6", True),
                # 개수는 크기가 아니다.
                ("M8 x 4개를 조인다.", "M8", "M8", False), ("M6×16 × 4개를 조인다.", "M6", "M6×16", False)):
            with self.subTest(row=row):
                step = self.step(row, spec=value)
                self.assertEqual((step["spec"], step["issues"]), (spec, [f"규격 칸의 「{value}」 값이 규격인지 원문에서 확인하세요."] if asked else []))
        self.assertEqual(trim("spec", "M1", "M10 볼트와 M12 볼트를 조인다."), ("M1", False))  # M1과 M10은 다른 값이다.

    def test_part_code_that_is_placed_or_wrapped(self):
        for row, spec in (("모서리에 D-7 보호대를 두른다.", "D-7"), ("홈에 R12 고리를 건다.", "R12"), ("틈에 W-5 판을 세운다.", "W-5"), ("축에 T-4 띠를 감는다.", "T-4"),
                          ("위에 C-3 판을 덮는다.", "C-3"), ("밑에 B-2 나무를 댄다.", "B-2"), ("밑에 B-2 나무를 받친다.", "B-2"), ("위에 B-2 추를 올린다.", "B-2"),
                          ("P-3 버튼을 누른다.", ""), ("V-2 밸브를 잠근다.", ""), ("K-4 도면을 본다.", ""), ("S-1 스위치를 올린다.", ""), ("H-1 호이스트를 올린다.", "")):
            with self.subTest(row=row):
                self.assertEqual((self.step(row)["spec"], self.step(row)["issues"]), (spec, []))

    def test_manner_is_not_a_spec(self):
        for row, value, spec in (("볼트를 느슨하게 조인다.", "느슨하게", ""), ("손잡이를 천천히 돌린다.", "천천히", ""), ("M8 볼트를 느슨하게 조인다.", "느슨하게", "M8"),
                                 ("M8 볼트를 조인다.", "M8", "M8")):
            with self.subTest(row=row):
                self.assertEqual((self.step(row, spec=value)["spec"], self.step(row, spec=value)["issues"]), (spec, []))

    def test_tools_that_are_not_to_be_used(self):
        for row, value, tool in (("드라이버를 쓰지 않고 손으로 나사를 돌린다.", "드라이버", ""), ("렌치를 사용하지 말고 손으로 조인다.", "렌치", ""), ("망치 없이 핀을 뺀다.", "망치", ""),
                                 ("드라이버와 토크 렌치를 쓰지 않고 손으로 돌린다.", "드라이버", ""), ("망치를 쓰지 말고 고무망치로 두드린다.", "망치", "고무망치"),
                                 ("망치 대신 고무망치로 두드린다.", "망치", "고무망치"), ("망치를 쓰지 말고 고무망치로 두드린다.", "고무망치", "고무망치"),
                                 # 쓰라는 말이거나 다른 것이 없다는 말
                                 ("렌치를 쓰지 않으면 안 된다.", "렌치", "렌치"), ("틈 없이 렌치로 조인다.", "렌치", "렌치"), ("드라이버로 풀고 망치를 쓰지 않는다.", "드라이버", "드라이버")):
            with self.subTest(row=row, value=value):
                self.assertEqual((self.step(row, tool=value)["tool"], self.step(row, tool=value)["issues"]), (tool, []))

    def test_size_after_a_change(self):
        for row, value, spec, asked in (
                ("퓨즈를 5 A에서 10 A로 바꾼다.", "5 A", "10 A", 0), ("퓨즈를 5 A에서 10 A로 바꾼다.", "10 A", "10 A", 0), ("퓨즈를 2.5 A에서 7.5 A로 교체한다.", "2.5 A", "7.5 A", 0),
                ("볼트를 M8에서 M10으로 변경한다.", "M8", "M10", 0), ("M8 볼트를 M10으로 바꾼다.", "", "M10", 0),
                ("퓨즈를 5 A에서 더 큰 것으로 바꾼다.", "5 A", "5 A", 1),
                ("퓨즈를 5 A에서 10 A로, 차단기를 20 A에서 30 A로 바꾼다.", "5 A", "10 A", 1),
                ("틈을 5 mm에서 10 mm 사이로 맞춘다.", "5 mm", "5 mm에서 10 mm", 0),
                # 바꾸는 값이 아니다.
                ("10 A 퓨즈를 새것으로 바꾼다.", "10 A", "10 A", 0), ("M8 볼트를 창고에서 꺼낸다.", "M8", "M8", 0), ("퓨즈를 5 A에서 10 A로 바꾸지 않는다.", "5 A", "5 A", 0)):
            with self.subTest(row=row, value=value):
                step = self.step(row, spec=value)
                self.assertEqual((step["spec"], len(step["issues"])), (spec, asked))

    def test_words_with_a_particle_are_not_part_of_a_tool(self):
        for row, value, tool in (("나사마다 페인트 마커로 점을 찍는다.", "나사마다 페인트 마커", "페인트 마커"), ("볼트를 토크 렌치로 조인다.", "볼트를 토크 렌치", "토크 렌치"),
                                 ("전동 임팩트 렌치로 조인다.", "전동 임팩트 렌치", "전동 임팩트 렌치")):
            with self.subTest(row=row):
                self.assertEqual((self.step(row)["tool"], self.step(row, tool=value)["tool"]), (tool, tool))

    def test_names_of_tool_labels(self):
        for label, value in (("필기구", "수성펜"), ("측정구", "버니어 캘리퍼스"), ("쓰는 연장", "고무 망치"), ("필요 연장", "렌치")):
            for text in (f"{label}  {value}", f"{label}: {value}"):
                with self.subTest(text=text):
                    self.assertEqual((self.step("표시한다.", text)["tool"], self.step("표시한다.", text, tool=text)["tool"]), (value, value))
        for text in ("연장 시간: 10분", "연장대: 두 개", "수명 연장: 1년"):
            with self.subTest(text=text):
                self.assertEqual(self.step("표시한다.", text)["tool"], "")

    def test_brushes_and_consoles(self):
        for name, tool in (("황동솔", "황동솔"), ("틈새솔", "틈새솔"), ("콘솔", ""), ("운전 콘솔", "")):
            with self.subTest(name=name):
                self.assertEqual([self.step(f"{name}로 녹을 턴다.", tool=value)["tool"] for value in ("", name)], [tool, tool])

    def test_fasteners_are_not_tools(self):
        for row, value, tool in (("받침에 스프링와셔를 끼운다.", "스프링와셔", ""), ("안쪽에 고정 볼트를 끼운다.", "고정 볼트", ""), ("홈에 오링을 넣는다.", "오링", ""),
                                 ("너트 드라이버로 조인다.", "너트 드라이버", "너트 드라이버")):
            with self.subTest(row=row):
                step = self.step(row, tool=value)
                self.assertEqual((step["tool"], step["issues"]), (tool, []))
        self.assertEqual(self.step("덮개를 든다.", "공구: 아이 볼트")["tool"], "아이 볼트")


if __name__ == "__main__":
    unittest.main()

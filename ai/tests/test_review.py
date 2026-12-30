"""값이 다름 검수의 후보 시험(ai/llm/pdf_review.py). DB와 실제 모델 없이 돈다. 실행: python -m unittest discover -s tests -p test_review.py"""
import json
import unittest
from unittest import mock

from ai.llm.local import LocalModelError
from ai.llm.pdf_review import (
    REVIEW_PROMPT, Evidence, _allowed, _chapters, _clause, _content, _context_pairs, _context_values, _different_work, _distinct_components, _naming, _observations,
    _only_here, _other_machines, _pairs, _quantities, _same_review_subject, _shown, _stem, _verified_conflicts, SameValue,
)
from ai.manuals import REVIEW_UNFINISHED, analyze_sections
from test_batches import FakeModel, page

HEADER = "번호 | 작업명 | 규격 | 토크(N·m) | 공구"


class Reviewer(FakeModel):
    """물어본 쌍을 모두 기록하고, 값이 둘 다 있으면 다르다고 답한다."""

    def __init__(self, answer="different"):
        super().__init__()
        self.pairs, self.names, self.answer = [], [], answer
        self.titles, self.machines = [], ()  # 기계인지 물은 장 제목, 기계라고 답할 제목
        self.values, self.batches, self.found = [], [], {}  # 한 번 더 물은 글, 한 번에 물은 쌍의 수, 한 번 더 물은 답

    def _handle(self, request):
        data = json.loads(json.loads(request.content)["messages"][1]["content"])
        if isinstance(data.get("left"), dict):
            self.values.append(data)
            found = {f"{side}_{part}": "없음" for part in ("object", "item", "when") for side in ("left", "right")} | dict.fromkeys(("object_same", "item_same", "when_same"), True)
            return self.reply(found | self.found)
        if "left" in data:
            self.names.append((data["left"], data["right"]))
            return self.reply({"left_part": "가", "right_part": "나", "answer": self.answer})
        if "titles" in data:
            self.titles.append([title["title"] for title in data["titles"]])
            return self.reply("형식이 다른 응답" if self.machines is None else {"machines": [title["id"] for title in data["titles"] if title["title"] in self.machines]})
        if "pairs" not in data:
            return super()._handle(request)
        self.pairs += data["pairs"]
        self.batches.append(len(data["pairs"]))
        missing = {pair["id"] for pair in data["pairs"] if pair["left"]["missing"]}
        return self.reply({"conflicts": [pair["id"] for pair in data["pairs"] if pair["id"] not in missing], "references": sorted(missing)})


def review(first, second, model=None):
    """두 쪽(둘째가 "|"로 적은 글이면 표)을 견준 (물어본 쌍, 단계의 확인 문구)."""
    model = model or Reviewer()
    other = ({"locator": "PDF 2쪽 1번 표", "text": f"{HEADER}\n{second}"} if isinstance(second, str) else page(2, *second))
    steps, _ = analyze_sections([page(1, *first), other], model.client)
    return model.pairs, [issue for step in steps for issue in step["issues"] if issue.startswith("AI 검수")]


def warned(*texts, answer="same", machines=()):
    """쪽마다 글 하나를 준 문서의 (모델, "값이 다름" 문구). machines: 기계 이름이 든 장 제목"""
    model = Reviewer(answer)
    model.machines = machines
    steps, notes = analyze_sections([page(number, text) for number, text in enumerate(texts, 1)], model.client)
    return model, [issue for issue in [issue for step in steps for issue in step["issues"]] + notes if "값이 다름" in issue]


class VerifiedConflictTest(unittest.TestCase):
    def test_cross_unit_limit_includes_boundary_when_exceeding_is_prohibited(self):
        caution = "주의: 배관 출구 압력은 800 kPa를 초과하지 않는다."
        for setting, expected in (("0.8", False), ("0.9", True)):
            sections = [page(1, f"배관 출구 압력을 {setting} MPa로 맞춘다.", caution)]
            self.assertEqual(bool(list(_verified_conflicts(sections, {}))), expected)
        for setting, expected in (("0.79", False), ("0.8", True)):
            sections = [page(1, f"배관 출구 압력을 {setting} MPa로 맞춘다.",
                             "주의: 배관 출구 압력은 800 kPa 미만으로 유지한다.")]
            self.assertEqual(bool(list(_verified_conflicts(sections, {}))), expected)

    def test_interval_outside_setting_and_different_positions(self):
        prose = page(1, "좌측 압착 롤러 간격을 7 mm로 설정한다.")
        for position, expected in (("좌측", True), ("우측", False)):
            limits = page(2, f"{position} 압착 롤러 간격을 확인한다.", "간격: 3~6 mm")
            self.assertEqual(bool(list(_verified_conflicts([prose, limits], {}))), expected)

    def test_compound_component_modifier_and_equivalent_technical_name(self):
        def spec(work):
            return Evidence("규격", "M6", "PDF 1쪽", work, None, work=work)

        self.assertTrue(_distinct_components(spec("받침 볼트를 조인다."), spec("받침판 볼트를 조인다.")))
        self.assertFalse(_distinct_components(spec("안내 롤러를 분리한다."), spec("안내 롤러를 설치한다.")))
        self.assertTrue(_same_review_subject(spec("날개차 고정 나사를 끼운다."), spec("임펠러 나사를 조인다.")))
        self.assertFalse(_same_review_subject(spec("날개차 고정 나사를 끼운다."), spec("임펠러 덮개를 조인다.")))

    def test_nominalized_release_and_fastening_use_separate_tools(self):
        def tool(work):
            return Evidence("공구", "렌치", "PDF 1쪽", work, None, work=work)

        self.assertTrue(_different_work(tool("브래킷 나사를 풂"), tool("브래킷 나사를 조임")))
        self.assertFalse(_different_work(tool("브래킷 나사를 조인다."), tool("브래킷 나사를 조임")))

    def test_fitting_model_and_thread_size_are_separate_specs(self):
        one = Evidence("규격", "V5-6", "PDF 1쪽", "", None, work="케이블 단자를 압착한다.")
        other = Evidence("규격", "M6", "PDF 1쪽", "", None, work="케이블 단자를 볼트로 조인다.")
        self.assertTrue(_distinct_components(one, other))
        other.work = "케이블 단자를 압착한다."
        self.assertFalse(_distinct_components(one, other))

    def test_unrelated_tables_do_not_supply_a_verified_conflict(self):
        a = page(1, "측정 항목 | 사용 기준", "커버 접합 간격 | 0.2 mm 이하")
        b = page(2, "측정 항목 | 사용 기준", "지지대 접합 간격 | 3~4 mm")
        self.assertEqual(list(_verified_conflicts([a, b], {})), [])


class AskedConflictTest(unittest.TestCase):
    """값이 다르다는 경고는 모델이 다르다고 답한 쌍에만 붙는다."""

    # 낱말과 설비 번호가 겹쳐도 대상이나 조건이 다른 값
    APART = (("건조기 입구 온도는 20~30 ℃로 맞춘다.", "건조기 출구 온도는 50~60 ℃로 맞춘다."),
             ("흡기 밸브 간극은 0.10~0.15 mm로 맞춘다.", "배기 밸브 간극은 0.20~0.25 mm로 맞춘다."),
             ("안내판 가로 길이는 300~310 mm로 자른다.", "안내판 세로 길이는 200~210 mm로 자른다."),
             ("지게차 앞바퀴 공기 압력은 700~750 kPa로 맞춘다.", "지게차 뒷바퀴 공기 압력은 800~850 kPa로 맞춘다."),
             ("TK-2 탱크 상한 수위를 900 mm로 맞춘다.", "TK-2 탱크 하한 수위를 200 mm로 맞춘다."),
             ("C-4 커버 바깥 볼트를 25 N·m로 조인다.", "C-4 커버 안쪽 볼트를 12 N·m로 조인다."))

    def warned(self, one, other, says):
        """says: 물어본 쌍마다 다르다고 답하는가"""
        model = Reviewer("same")
        if not says:
            reply = model.reply
            model.reply = lambda data: reply({"conflicts": [], "references": []} if "conflicts" in data else data)
        return model, review([f"1. {one}"], [f"2. {other}"], model)[1]

    def test_only_the_answer_of_the_model_makes_a_warning(self):
        same = (("좌측 압착 롤러 간격을 7 mm로 설정한다.", "좌측 압착 롤러 간격은 3~6 mm로 맞춘다."), ("커버 볼트를 10 N·m로 조인다.", "커버 볼트를 12 N·m로 조인다."),
                ("배관 출구 압력을 0.9 MPa로 맞춘다.", "배관 출구 압력은 700~800 kPa로 맞춘다."))
        for one, other in (*self.APART, *same):
            for says in (False, True):
                with self.subTest(one=one, says=says):
                    model, issues = self.warned(one, other, says)
                    again = not says and one == "커버 볼트를 10 N·m로 조인다."  # 첫째 검수에서 다르지 않다고 한 같은 대상은 한 번 더 묻는다.
                    self.assertEqual((len(model.pairs), len(issues)), (2 if again else 1, int(says)))

    def test_size_of_a_tool_is_not_asked_again_as_a_length(self):
        model = Reviewer("same")
        self.assertEqual(len(review(["1. 배유 마개 D1을 조인다.", "공구: 22 mm 소켓"], ["2. 배유 마개 D1을 조인다.", "공구: 24 mm 소켓"], model)[1]), 1)
        self.assertEqual([pair["field"] for pair in model.pairs], ["공구"])

    def test_same_machine_is_not_asked_by_name_again(self):
        """설비 번호가 같고 모델이 다르다고 답했으면 이름을 다시 묻지 않는다."""
        model = Reviewer("different")
        self.assertEqual(len(review(["1. C-4 커버 볼트를 25 N·m로 조인다."], ["2. C-4 커버 고정 볼트를 12 N·m로 조인다."], model)[1]), 1)
        self.assertEqual(model.names, [])

    def test_ranges_do_not_add_pairs_without_limit(self):
        for count in (10, 40):
            sections = [page(number, f"건조기 배기 온도는 {number * 10}~{number * 10 + 5} ℃로 맞춘다.") for number in range(1, count + 1)]
            self.assertLessEqual(len(list(_verified_conflicts(sections, {}))), 3 * count)


class AskedValueTest(unittest.TestCase):
    """값이 다른 쌍 가운데 모델에 묻는 것과 묻지 않는 것"""

    def asked(self, *texts, machines=()):
        """모델에 보인 두 값. 가짜 모델은 물은 쌍마다 다르다고 답한다."""
        model, _ = warned(*texts, machines=machines)
        return [(pair["left"]["value"], pair["right"]["value"]) for pair in model.pairs]

    def test_same_thing_with_another_value_is_asked(self):
        for one, other, values in (
                # 문장과 "이름: 값" 줄
                ("1. 인버터의 운전 주파수를 50 Hz로 설정한다.", "환기 팬 인버터 설정 기록\n운전 주파수: 60 Hz\n가속 시간: 10초", ("50 Hz", "60 Hz")),
                ("1. 제어반의 공급 전압이 24 V인지 잰다.", "제어반 사양\n공급 전압: 12 V\n소비 전류: 2 A", ("24 V", "12 V")),
                ("1. 송풍기 주파수를 45 Hz로 맞춘다.", "운전 기준\n송풍기 주파수: 55 Hz\n댐퍼 열림: 80%", ("45 Hz", "55 Hz")),
                ("1. 냉각수 밸브를 연다.\n2. 냉각수 유량을 8 L/min으로 조절한다.", "운전 일지 기준값\n냉각수 유량: 12 L/min\n냉각수 온도: 20 ℃", ("8 L/min", "12 L/min")),
                # 문장과 문장
                ("2.1 윤활 펌프를 켠다.\n2.2 토출 압력을 0.4 MPa로 조정한다.", "4.1 윤활 펌프를 다시 켠다.\n4.2 윤활 펌프의 토출 압력이 0.6 MPa인지 확인한다.", ("0.4 MPa", "0.6 MPa")),
                ("1. 문 닫힘 대기 시간을 3초로 설정한다.", "□ 문 닫힘 대기 시간이 5초인지 확인한다.", ("3초", "5초")),
                ("1) 진공 상태를 10분 동안 유지한다.", "□ 진공 상태를 20분 동안 유지했는지 확인한다.", ("10분", "20분")),
                # 문장과 표
                ("1. 교반기를 켠다.\n2. 응집제 2.5 L를 침전조에 넣는다.", "침전조 약품표\n약품 | 투입량\n응집제 | 3.5 L\n중화제 | 1.0 L", ("2.5 L", "3.5 L")),
                ("1. 건조실의 상대 습도를 40%로 맞춘다.", "건조실 운전 조건\n상대 습도 | 55%\n온도 | 35 ℃", ("40%", "55%")),
                ("1. 앞바퀴의 공기압을 230 kPa로 맞춘다.\n2. 뒷바퀴의 공기압을 210 kPa로 맞춘다.", "타이어 점검표\n위치 | 공기압\n앞바퀴 | 250 kPa\n뒷바퀴 | 210 kPa", ("230 kPa", "250 kPa")),
                ("베어링 급유\n1) 주입구 마개를 뗀다.\n2) 그리스 30 g을 천천히 주입한다.", "급유 기준\n부위 | 유종 | 주입량\n베어링 | 그리스 | 45 g", ("30 g", "45 g")),
                ("1. 작동유 40 L를 탱크에 채운다.", "정비 자료\n품명 | 양\n작동유 | 55 L", ("40 L", "55 L")),
                ("1. 흡입 필터를 3개월마다 바꾼다.", "소모품 교체 주기\n품명 | 주기\n흡입 필터 | 6개월", ("3개월", "6개월")),
                ("1. 배관 클램프를 1.5 m 간격으로 단다.", "배관 시공 기준\n클램프 간격 | 2.0 m", ("1.5 m", "2.0 m"))):
            with self.subTest(one=one):
                self.assertEqual(self.asked(one, other), [values])

    def test_values_that_can_both_be_right_are_not_asked(self):
        for one, other in (
                ("1호기 압축기 공기 압력을 0.7 MPa로 맞춘다.", "3호기 압축기 공기 압력을 650 kPa로 맞춘다."), ("1호 교반기를 60 rpm으로 돌린다.", "2호 교반기를 90 rpm으로 돌린다."),
                ("공기 탱크 압력을 0.55 MPa로 맞춘다.", "공기 탱크 압력이 420 kPa보다 낮아지면 경보가 울리는지 확인한다."),  # 맞추는 값과 알리는 값
                ("세정 펌프 압력을 0.6 MPa로 맞춘다.", "세정 펌프 압력을 600 kPa로 맞춘다."), ("세정 펌프 압력을 0.6 MPa로 맞춘다.", "냉각 장치 압력을 450 kPa로 맞춘다."),
                ("필터 세척 시간을 120초로 설정한다.", "필터 세척 시간을 2분으로 설정한다."), ("시료 20 g을 비커에 넣는다.", "시약 5 g을 비커에 넣는다.")):
            with self.subTest(one=one):
                self.assertEqual(self.asked(f"1. {one}", f"1. {other}"), [])

    def test_converted_value_is_shown_but_not_written_in_the_warning(self):
        model, issues = warned("1. 세정 펌프 압력을 0.6 MPa로 맞춘다.", "1. 세정 펌프 압력을 450 kPa로 맞춘다.")
        self.assertEqual([(pair["left"]["value"], pair["right"]["value"]) for pair in model.pairs], [("0.6 MPa", "0.45 MPa")])
        self.assertIn("「450 kPa」", issues[0])
        self.assertNotIn("0.45", issues[0])
        for part in ("text", "work"):
            self.assertIn("0.45 MPa", model.pairs[0]["right"][part])
            self.assertNotIn("kPa", model.pairs[0]["right"][part])
        self.assertEqual(self.asked("1. 공기 탱크 압력을 80 psi로 맞춘다.", "1. 공기 탱크 압력을 5 bar로 맞춘다."), [("80 psi", "72.5 psi")])
        self.assertEqual(self.asked("1. 윤활유 1.5 L를 탱크에 넣는다.", "급유 기준\n품명 | 양\n윤활유 | 2000 mL"), [("1.5 L", "2 L")])
        self.assertEqual(self.asked("1. 세정 펌프 압력을 0.6 MPa로 맞춘다.", "1. 세정 펌프 압력을 600.4 kPa로 맞춘다."), [("0.6 MPa", "0.6004 MPa")])  # 줄여서 같아지지 않는다.
        self.assertEqual(self.asked("1. 길이가 1.2 m인 유압 호스를 준비한다.", "자재 명세\n품명 | 길이\n유압 호스 | 1500 mm"), [("1.2 m", "1.5 m")])

    def test_removed_part_and_its_replacement(self):
        text = "1. 10 A 퓨즈를 뺀다.\n2. 덮개를 닫는다."
        self.assertEqual(self.asked(text, "교체 부품\n품명 | 정격 전류\n새 퓨즈 | 15 A"), [])
        self.assertEqual(self.asked(text.replace("뺀다", "끼운다"), "교체 부품\n품명 | 정격 전류\n새 퓨즈 | 15 A"), [("10 A", "15 A")])

    def test_size_of_a_tool_is_not_the_length_of_a_bolt(self):
        body = "아래 표는 본문의 작업 순번을 따른다.\n1. 전원을 끈다.\n2. 커버 볼트를 12 mm 스패너로 조인다.\n3. 덮개를 닫는다."
        table = "본문 순번 | 확인 항목 | 기준값\n1 | 전원 표시등 | 꺼짐\n2 | 볼트 길이 | 40 mm\n3 | 덮개 | 닫힘"
        model, issues = warned(body, table)
        self.assertEqual((model.pairs, issues), ([], []))
        self.assertEqual(self.asked("1. 커버 볼트를 12 mm 스패너로 조인다.", "1. 커버 볼트를 14 mm 스패너로 조인다."), [("12 mm", "14 mm")])
        # 토크와 간격은 뒤에 공구 이름이 와도 공구의 크기가 아니다.
        self.assertEqual(self.asked("1. 커버 볼트를 25 N·m 토크 렌치로 조인다.", "1. 커버 볼트를 30 N·m로 조인다."), [("25 N·m", "30 N·m")])
        self.assertEqual(self.asked("1. 전극 틈새를 2 mm로 게이지를 대고 맞춘다.", "1. 전극 틈새를 3 mm로 맞춘다."), [("2 mm", "3 mm")])

        # 상대가 그 공구의 이름을 말하면 견준다.
        self.assertEqual(self.asked("1. 6.5 mm 드릴로 고정 구멍을 뚫는다.", "작업 | 드릴 지름\n고정 구멍 | 7.0 mm"), [("6.5 mm", "7.0 mm")])

    def test_second_question(self):
        """다르다고 나온 쌍 가운데 양쪽에 서로 없는 이름말이 남는 것만 한 번 더 묻는다."""
        def ask(one, other, **found):
            model = Reviewer("same")
            model.found = found
            steps, notes = analyze_sections([page(1, one), page(2, other)], model.client)
            return model.values, sum("값이 다름" in issue for issue in [issue for step in steps for issue in step["issues"]] + notes)

        slow, fast = "1. 저속 운전 때 송풍기 회전수를 900 rpm으로 맞춘다.", "1. 고속 운전 때 송풍기 회전수를 1500 rpm으로 맞춘다."
        values, count = ask(slow, fast, left_when="저속 운전 때", right_when="고속 운전 때", when_same=False)
        self.assertEqual((values, count), ([{"left": {"text": slow.replace("900 rpm", "○")}, "right": {"text": fast.replace("1500 rpm", "○")}}], 0))
        self.assertEqual(ask(slow, fast)[1], 1)
        # 다르다고 해도 적은 낱말이 한쪽에만 남으면 같은 것으로 본다.
        self.assertEqual(ask(slow, fast, left_when="운전", right_when="고속 운전", when_same=False)[1], 1)
        # 한쪽에만 이름말이 남거나 풀이말만 다르면 묻지 않고 경고한다.
        self.assertEqual(ask("1. 배관 클램프 간격을 1.5 m로 맞춘다.", "1. 배관 클램프 간격이 2.0 m인지 줄자로 잰다."), ([], 1))
        # 표는 열 제목과 행을 보이고, 글에 없는 제목은 about에 적는다.
        values, _ = ask("1. 흡입 필터 청소를 3개월마다 한다.", "소모품\n품명 | 교체 주기\n흡입 필터 | 6개월")
        self.assertEqual(values[0]["right"], {"text": "품명 | 교체 주기\n흡입 필터 | ○", "about": "소모품 교체 주기 | 흡입 필터"})

    def test_second_question_has_a_limit_and_may_fail(self):
        slow, fast = "1. 저속 운전 때 송풍기 회전수를 900 rpm으로 맞춘다.", "1. 고속 운전 때 송풍기 회전수를 1500 rpm으로 맞춘다."
        with mock.patch("ai.llm.pdf_review.NAME_CHECKS", 0):
            model, issues = warned(slow, fast)
        self.assertEqual((model.values, len(issues)), ([], 1))
        model = Reviewer("same")
        model.found = {"object_same": "모름"}  # 약속한 모양이 아닌 답
        steps, notes = analyze_sections([page(1, slow), page(2, fast)], model.client)
        self.assertEqual(sum("값이 다름" in issue for issue in [issue for step in steps for issue in step["issues"]] + notes), 1)
        self.assertEqual(list(SameValue.model_fields), ["left_object", "right_object", "object_same", "left_item", "right_item", "item_same", "left_when", "right_when", "when_same"])

    def test_chapters_of_other_machines(self):
        def entry(*machines):
            return Evidence("길이", "10 mm", "PDF 1쪽 1행", "처짐을 10 mm로 맞춘다.", None, machines=frozenset(machines))

        for one, other, apart in ((["절단기"], ["포장기"], True), (["포장기"], ["포장기", "이송부"], False), (["포장기"], [], False), (["대회의실", "냉방기"], ["소회의실", "냉방기"], True)):
            with self.subTest(one=one, other=other):
                self.assertEqual(_other_machines(entry(*one), entry(*other)), apart)

    def test_names_told_apart_by_a_number(self):
        work = "{}펌프 토출 압력을 {} kPa로 맞춘다."
        for one, other in (("1호 ", "2호 "), ("1호기 ", "2호기 "), ("1번 ", "2번 "), ("1라인 ", "2라인 "), ("A라인 ", "B 라인 "), ("1조 ", "2조 "), ("1단 ", "2단 "), ("1차 ", "2차 "), ("가 호기 ", "나 호기 "), ("1호 ", "2호기 ")):
            with self.subTest(one=one):
                self.assertEqual(self.asked("1. " + work.format(one, 300), "1. " + work.format(other, 500)), [])
                self.assertEqual(self.asked("1. " + work.format(one, 300), f"점검표\n설비 | 토출 압력\n{other}펌프 | 500 kPa"), [])
                self.assertEqual(len(self.asked("1. " + work.format(one, 300), "1. " + work.format(one, 500))), 1)
                self.assertEqual(len(self.asked("1. " + work.format(one, 300), "1. " + work.format("", 500))), 1)  # 한쪽에만 있으면 묻는다.
        # 장 제목에만 있어도 가른다. 횟수와 "다 조인다"는 이름이 아니다.
        self.assertEqual(self.asked("1. 1호 펌프\n1.1 토출 압력을 300 kPa로 맞춘다.", "2. 2호 펌프\n2.1 토출 압력을 500 kPa로 맞춘다."), [])
        self.assertEqual(len(self.asked("1. 손잡이를 2번 돌린다. 펌프 토출 압력을 300 kPa로 맞춘다.", "1. 손잡이를 3번 돌린다. 펌프 토출 압력을 500 kPa로 맞춘다.")), 1)

    def test_same_work_in_the_chapter_of_each_machine(self):
        """기계 이름이 장 제목에만 있다. 어느 제목이 기계인지 문서마다 한 번만 묻는다."""
        machines = ("절단기", "포장기", "세척기 표준 조건")
        def pages(*tables):
            return [f"{number}. {name}\n{number}.1 유압 펌프 압력을 {value} MPa로 맞춘다.{table}" for number, (name, value, table) in enumerate(zip(machines, (5, 10, 15), tables), 1)]

        plain = pages("", "", "")
        model, issues = warned(*plain, machines=machines)
        self.assertEqual((model.titles, model.pairs, issues), ([list(machines)], [], []))
        self.assertEqual(len(warned(*plain)[1]), 3)  # 기계가 아니라고 하면 장이 달라도 묻는다.
        # 표의 행에 다른 기계의 이름이 있으면 그 기계의 값이다. 번호 없는 제목 아래의 표는 마지막 장의 것이 아니다.
        rows = "\n점검표\n기계 | 유압 펌프 압력\n절단기 | 6 MPa\n포장기 | 10 MPa\n세척기 조건 | 15 MPa"
        self.assertEqual(self.asked(*pages("", "", rows), machines=machines), [("5 MPa", "6 MPa")])
        # 기계일 수 있는 제목이 둘보다 적으면 묻지 않는다.
        self.assertEqual(warned("1. 절단기\n1.1 압력을 5 MPa로 맞춘다.", "2. 점검표\n2.1 압력을 6 MPa로 맞춘다.")[0].titles, [])
        # 묻지 못하면 기계 제목이 없는 것으로 본다.
        model = Reviewer("same")
        model.machines = None
        analyze_sections([page(number, text) for number, text in enumerate(plain, 1)], model.client)
        self.assertEqual(len(model.pairs), 3)

    def test_title_inside_a_step(self):
        """장 제목이 비면 단계의 첫 줄을 제목으로 쓴다."""
        step, other = {"title": "가"}, {"title": "나"}
        rows = {"PDF 1쪽": ["[대강당] 냉방기 켜기", "온도를 22 ℃로 맞춘다.", "온도를 24 ℃로 맞춘다."]}
        found = _chapters([page(1, *rows["PDF 1쪽"])], {("PDF 1쪽", 1): step, ("PDF 1쪽", 2): step, ("PDF 1쪽", 3): other})
        self.assertEqual([found[f"PDF 1쪽 {number}행"][0] for number in (2, 3)], ["[대강당] 냉방기 켜기", ""])

    def test_two_orders_in_one_chapter(self):
        """한 장 안에서 같은 물건을 다른 값으로 두 번 시키는 것은 따로 하는 일이다."""
        first, second = "가열로 온도를 200 ℃로 올린다.", "가열로 온도를 400 ℃로 {}."
        for one, other, count in ((f"1. {first}\n2. {second.format('올린다')}", "", 0), (f"가열\n1. {first}", f"2. {second.format('올린다')}", 0), (f"가열\n1. {first}", f"점검\n1. {second.format('올린다')}", 1),
                                  (f"1. {first}\n2. {second.format('올렸는지 확인한다')}", "", 1), (f"1. {first}", f"1. {second.format('올린다')}", 1)):
            with self.subTest(one=one, other=other):
                self.assertEqual(len(self.asked(one, other or "끝")), count)

    def test_work_numbers_are_not_values(self):
        for text, values in (("1.2 주축을 뺀다.", []), ("2.1 초기 압력을 맞춘다.", []), ("2.3 분리판을 끼운다.", []), ("1.3 일반 볼트를 끼운다.", []), ("2.1 V벨트를 건다.", []), ("1.2 주 펌프를 켠다.", []),
                             ("1.1 덮개를 3분의 1만 연다.", []), ("2.1 5분간 둔다.", ["5분"]), ("1주일마다 닦는다.", ["1주일"]), ("1.2 MPa로 맞춘다.", ["1.2 MPa"]), ("0.5 mm 이하", ["0.5 mm"]), ("30초 동안 누른다.", ["30초"]), ("2시간마다 본다.", ["2시간"])):
            with self.subTest(text=text):
                self.assertEqual([match[0] for match, *_ in _quantities(text)], values)

    def test_name_beside_the_value(self):
        for text, value, own, doing in (("틀을 덮고 증기를 25분 동안 쐰다.", "25분", {"증기"}, "쐰다"), ("증기를 40분 동안 쐬었는지 담당자에게 확인받는다.", "40분", {"증기"}, "쐰다"),
                                        ("염료를 넣고 6시간 둔다.", "6시간", {"염료"}, ""), ("망을 2주마다 열어 본다.", "2주", {"망"}, ""), ("센서 간격을 3 mm로 맞춘다.", "3 mm", {"센서", "간격"}, "")):
            with self.subTest(text=text):
                start = text.index(value)
                names, verb = _clause(text, start, start + len(value))
                self.assertEqual((_naming(names), verb), (own, {_stem(doing)} if doing else set()))
        self.assertEqual(self.asked("1. 틀을 덮고 증기를 25분 동안 쐰다.", "□ 증기를 40분 동안 쐬었는지 담당자에게 확인받는다."), [("25분", "40분")])

    def test_work_and_period_as_names(self):
        for one, other, values in (("떡을 8분 동안 말린다.", "기준\n항목 | 값\n말리는 시간 | 12분", ("8분", "12분")), ("풀을 20분 삶는다.", "풀 삶기 | 30분", ("20분", "30분")),
                                   ("소화기를 2개월마다 흔들어 준다.", "소화기 점검 주기: 6개월", ("2개월", "6개월"))):
            with self.subTest(one=one):
                self.assertEqual(self.asked(f"1. {one}", other), [values])
        for words in (("말린다", "말리는", "말리기", "말려졌는지"), ("달군다", "달궈졌는지")):
            self.assertEqual(len({_stem(word) for word in words}), 1, words)

    def test_names_with_a_number_are_words_in_common(self):
        table = "조임 토크\n단 | 토크\n2단 | 30 N·m\n3단 | 50 N·m"
        model, issues = warned("1. 누름쇠를 3단으로 40 N·m로 조인다.", table, answer="different")
        self.assertEqual(([(pair["left"]["value"], pair["right"]["value"]) for pair in model.pairs], model.names, len(issues)), ([("40 N·m", "50 N·m")], [], 1))
        self.assertEqual(self.asked("1. 겨울에는 온실을 18 ℃로 맞춘다.", "온실 기준\n계절 | 온도\n겨울 | 22 ℃\n여름 | 26 ℃"), [("18 ℃", "22 ℃")])

    def test_nearest_row_of_a_table(self):
        """겹치는 낱말이 같은 행 가운데 값이 맞는 행이 있으면 그 표와는 묻지 않는다."""
        table = "모델 | 가압 압력\nK-1 | 6 MPa\nK-2 | {} MPa\nK-3 | 12 MPa"
        self.assertEqual(self.asked("1. 가압 압력을 9 MPa로 맞춘다.", table.format(9)), [])
        self.assertTrue(self.asked("1. 가압 압력을 9 MPa로 맞춘다.", table.format(8)))

    def test_names_written_on_both_sides(self):
        """두 이름이 저마다 상대의 글에 다 있거나 한쪽에 이름이 없으면 묻지 않는다."""
        for one, other, names in (("1. 지름 8 mm 앵커를 벽 쪽 구멍에 박는다.", "자리 | 앵커 지름\n벽 쪽 구멍 | 10 mm", []), ("1. 받침대를 M5 나사로 고정한다.", "부품 | 규격\n받침대 나사 | M6", []),
                                  ("1. 재단 치수\n각목 길이: 620 mm", "1. 각목 받침 길이를 640 mm로 자른다.", [("각목", "각목 받침")]), ("1. 핀 지름을 8 mm로 깎는다.", "2. 홈 지름을 10 mm로 깎는다.", [("핀 지름", "홈 지름")])):
            with self.subTest(one=one):
                model, issues = warned(one, other, answer="different")
                self.assertEqual((len(model.pairs), model.names, len(issues)), (1, names, int(not names)))

    def test_name_in_the_clause_of_the_value(self):
        """목적어가 둘이어도 값이 딸린 토막의 이름으로 묻는다. 단계와 표의 제목은 이름이 아니다."""
        for table, names in (("부품 | 조임 토크\n뚜껑 나사 | 40 N·m", []), ("부품 | 조임 토크\n뚜껑 받침 나사 | 40 N·m", [("커버 나사", "커버 받침 나사")]), ("뚜껑 나사 성적표\n차수 | 토크\n1차 | 40 N·m", [])):
            with self.subTest(table=table):
                model, issues = warned("1. 조립\n뚜껑을 덮고 뚜껑 나사를 35 N·m로 조인다.", table, answer="different")
                self.assertEqual((len(model.pairs), model.names, len(issues)), (1, names, int(not names)))
        self.assertEqual(warned("1. 조립\n토크: 35 N·m", "부품 | 조임 토크\n조립 뚜껑 나사 | 40 N·m", answer="different")[0].names, [])

    def test_other_values_of_a_row_are_not_shown_again(self):
        model, _ = warned("1. 예비 펌프를 5분 동안 시험 운전한다.", "번호 | 설비 | 비고 | 시험 운전 | 점검 주기\n1 | 순환 펌프 | 없음 | 10분 | 6개월")
        self.assertEqual([(value["right"]["text"], value["right"].get("about")) for value in model.values], [("설비 | 시험 운전\n순환 펌프 | ○", "시험 운전 | 순환 펌프")])

    def test_name_of_the_value_alone_is_not_in_common(self):
        self.assertEqual(self.asked("□ 담근 시간이 40분인지 적는다.", "기준\n항목 | 값\n끓이는 시간 | 26분"), [])
        self.assertEqual(_content("물의 양, 돌린 수, 넣은 량") & {"양", "수", "량"}, set())

    def test_rows_of_other_models(self):
        table = "모델 | 가압 압력 | 비고\nZX-1 | 6 MPa | -\nZX-2 | 9 MPa | -\nZX-3 | 12 MPa | -"
        body = "{}1. 가압 압력을 7 MPa로 맞춘다."
        self.assertEqual(self.asked(body.format("적용 모델: ZX-2\n"), table), [("7 MPa", "9 MPa")])
        self.assertEqual(self.asked(body.format("적용 모델: ZX-2\n").replace("7 MPa", "9 MPa"), table), [])
        self.assertGreater(len(self.asked(body.format(""), table)), 1)
        self.assertEqual(self.asked("대상 제품: 보리빵\n1. 반죽을 20분 동안 굽는다.", "제품 | 굽는 시간\n호밀빵 | 40분\n보리빵 | 30분"), [("20분", "30분")])

    def test_what_is_left_for_the_second_question(self):
        self.assertTrue(_only_here("추를", "그리스를"))
        self.assertFalse(_only_here("추를", "추가"))
        for one, count in (("거름망을 1개월마다 씻는다.", 1), ("거름망을 1개월마다 확인한다.", 0)):
            model, _ = warned(f"1. {one}", "소모품\n품명 | 교환 주기\n거름망 | 6개월")
            self.assertEqual((len(model.pairs), len(model.values)), (1, count))

    def test_limits_on_the_same_side(self):
        for one, other, count in (("송풍기 소음이 75 dB 이하인지 확인한다.", "송풍기 소음: 85 dB 이하", 1), ("절연 저항이 100 MΩ 이상인지 확인한다.", "검사 기준\n절연 저항 | 10 MΩ 이상", 1),
                                  ("송풍기 소음이 75 dB 이하인지 확인한다.", "송풍기 소음: 75 dB 이하", 0), ("절연 저항이 100 MΩ 이하인지 확인한다.", "절연 저항: 10 MΩ 이상", 0)):
            with self.subTest(one=one):
                self.assertEqual(len(self.asked(f"1. {one}", other)), count)

    def test_values_written_as_a_condition(self):
        """두 길 모두 조건으로 적은 값은 맞추는 값과 견주지 않는다."""
        self.assertEqual(self.asked("1. 브레이크 패드가 12 mm보다 짧아졌으면 바꾼다.", "부품 기준\n품명 | 길이\n브레이크 패드 | 20 mm"), [])
        self.assertEqual(self.asked("1. 브레이크 패드를 12 mm로 자른다.", "부품 기준\n품명 | 길이\n브레이크 패드 | 20 mm"), [("12 mm", "20 mm")])

    def test_names_of_one_letter_and_endings_of_verbs(self):
        self.assertEqual(_content("추를"), _content("추가"))
        self.assertEqual(_content("휠을"), _content("휠이"))
        self.assertEqual(_content("힘을"), _content("힘이"))
        self.assertEqual(_content("길이를"), {"길이"})
        for words in (("기다린다", "기다리는", "기다렸는지"), ("굳힌다", "굳혔는지"), ("넣는다", "넣었는지"), ("채운다", "채웠는지"), ("닫고", "닫은"), ("돌린다", "돌리는")):
            self.assertEqual(len({_stem(word) for word in words}), 1, words)
        self.assertEqual(self.asked("1. 휠을 15 N·m로 조인다.", "1. 휠이 20 N·m로 조여졌는지 확인한다."), [("15 N·m", "20 N·m")])
        self.assertEqual(self.asked("1. 저울에 추를 200 g 올린다.", "1. 저울의 추가 250 g인지 확인한다."), [("200 g", "250 g")])
        self.assertEqual(self.asked("1. 접착제를 2시간 굳힌다.", "1. 접착제를 4시간 굳혔는지 확인한다."), [("2시간", "4시간")])
        self.assertEqual(self.asked("1. 접착제를 2시간 굳힌다.", "1. 접착제를 4시간 말린다."), [])
        self.assertEqual(self.asked("1. 전원을 끄고 5분 기다린다.\n2. 덮개를 연다.\n3. 전원을 켜고 10분 돌린다.", "점검표\n항목 | 기준\n전원 끈 뒤 기다리는 시간 | 5분"), [])

    def test_line_above_is_not_shown_as_the_work(self):
        """옛 길이 고른 쌍도 새로 읽은 기록으로 보인다."""
        model, _ = warned("1. 1호 교반기를 60 rpm으로 돌린다.\n2. 2호 교반기를 90 rpm으로 돌린다.", "운전 기준\n설비 | 회전수\n2호 교반기 | 100 rpm")
        self.assertEqual([pair["left"]["work"] for pair in model.pairs if pair["left"]["value"] == "90 rpm"], ["2호 교반기를 90 rpm으로 돌린다."])

    def test_pairs_are_asked_one_by_one_at_first(self):
        texts = [f"1. {name} 펌프 압력을 {number} kPa로 맞춘다." for number, name in enumerate(("세정", "냉각", "윤활", "급수", "배수", "순환", "이송", "보조", "주입", "진공"), 10)]
        others = [text.replace(" kPa", "0 kPa") for text in texts]
        with mock.patch("ai.llm.pdf_review.SINGLE_PAIRS", 3):
            model, _ = warned("\n".join(texts), "\n".join(others))
        self.assertEqual((len(model.pairs), model.batches), (10, [1, 1, 1, 6, 1]))  # 이름이 다른 펌프는 저마다 더 잘 맞는 문장이 있어 묻지 않는다.

    def test_quantities_in_a_line(self):
        for text, values in (
                ("1,200 kPa와 1.2 MPa", [("압력", 1200, 1200), ("압력", 1200, 1200)]), ("５ ㎜ ~ 10 mm", [("길이", .005, .01)]), ("20 ± 2 ℃", [("온도", 18, 22)]),
                ("50 µm, 50 μm", [("길이", .00005, .00005)] * 2), ("30 N·m로 조인다", []), ("2026년 3월 5일", []), ("30 mm × 40 mm", []), ("1시간 30분", []), ("3일차", []),
                ("4 mm²와 200 N", [("넓이", 4, 4), ("힘", 200, 200)]), ("M10, P-31 m", [])):
            with self.subTest(text=text):
                self.assertEqual([(kind, float(low), float(high)) for _, kind, low, high, _ in _quantities(text)], values)

    def test_value_that_already_has_a_better_match(self):
        """표의 3분은 1번과 맞으므로 "문"만 겹치는 8번의 15분과 견주지 않는다."""
        body = "1. 문을 닫고 3분 기다린다.\n2. 전원을 켠다.\n8. 문을 열고 15분 말린다."
        table = "점검표\n확인 항목 | 기준\n문 닫은 뒤 기다리는 시간 | {}\n표시등 | 켜짐"
        self.assertEqual(self.asked(body, table.format("3분")), [])
        _, issues = warned(body, table.format("5분"))
        self.assertTrue(any("「3분」" in issue and "「5분」" in issue for issue in issues), issues)

    def test_one_of_three_places_is_different(self):
        same = "세정 펌프 온도를 {} ℃로 맞춘다."
        for last in ("1. " + same.format(30), "운전 기준\n항목 | 온도\n세정 펌프 | 30 ℃", "운전 기준\n세정 펌프 온도: 30 ℃"):
            with self.subTest(last=last):
                _, issues = warned("1. " + same.format(25), "1. " + same.format(25), last)
                self.assertTrue(any("30 ℃" in issue for issue in issues))
        # 같은 값을 적은 표가 둘이어도 문장과 다르면 묻는다.
        table = "건조 조건\n공정 | 건조 시간\n도장 건조 | 45분"
        self.assertTrue(self.asked("1. 도장한 부품을 30분 동안 건조한다.", table, table))

    def test_number_of_pairs_for_one_value(self):
        for count in (10, 40):
            sections = [page(number, f"1. 세정 펌프 압력을 {number * 10} kPa로 맞춘다.") for number in range(1, count + 1)]
            self.assertLessEqual(len(list(_verified_conflicts(sections, {}))), count)


def _asked_twice(model, *texts):
    """model로 견준 문서의 "값이 다름" 문구 수"""
    steps, notes = analyze_sections([page(number, text) for number, text in enumerate(texts, 1)], model.client)
    return sum("값이 다름" in issue for issue in [issue for step in steps for issue in step["issues"]] + notes)


class ReadingValuesTest(unittest.TestCase):
    """값을 읽는 규칙과, 견주지 않을 값"""

    asked = AskedValueTest.asked

    def test_particle_of_the_value_is_not_a_name(self):
        text = "벨트 속도를 18 m/min으로 둔다."
        value = next(_quantities(text))[0]
        self.assertEqual(_content(_clause(text, *value.span())[0]), {"벨트", "속도"})

    def test_hours_and_minutes_are_one_value(self):
        self.assertEqual(list(_context_values("2시간 15분", cell=True)), [])
        self.assertEqual(list(_quantities("반죽을 2시간 15분 동안 재운다.")), [])
        self.assertEqual(self.asked("1. 반죽을 135분 동안 재운다.", "반죽 기준\n작업 | 시간\n반죽 재우기 | 2시간 15분"), [])

    def test_amount_per_time_is_not_a_length_or_a_volume(self):
        for text, unit in (("리프트가 분당 9 m로 오른다.", "m/min"), ("펌프가 분당 6 L를 보낸다.", "L/min"),
                           ("대차가 초당 약 2 m로 움직인다.", "m/s"), ("펌프가 시간당 40 L를 보낸다.", "L/h")):
            self.assertEqual([found[-1] for found in _quantities(text)], [unit], text)
        for text in ("시간당 70 g을 넣는다.", "초당 4 N씩 올린다."):  # 표에 없는 단위
            self.assertEqual(list(_quantities(text)), [], text)
            self.assertEqual(list(_context_values(text)), [], text)
        self.assertEqual(self.asked("1. 리프트 속도를 7 m/min으로 맞춘다.", "□ 리프트가 분당 9 m로 오르는지 확인한다."), [("7 m/min", "9 m")])

    def test_within_is_a_limit(self):
        for limit in ("이내", "안에", "내에"):
            table = f"□ 차단기가 9초 {limit} 닫히는지 확인한다."
            self.assertEqual(self.asked("1. 차단기를 6초 동안 닫는다.", table), [], limit)
            self.assertEqual(self.asked("1. 차단기를 14초 동안 닫는다.", table), [("14초", "9초")], limit)

    def test_period_is_not_the_time_of_one_work(self):
        self.assertEqual(self.asked("1. 집진 필터를 4주마다 턴다.", "집진 필터 털기\n집진 필터 터는 시간 | 25분"), [])
        self.assertEqual(self.asked("1. 윤활유를 40분 동안 순환시킨다.", "윤활유 순환 주기: 6일"), [])
        self.assertEqual(self.asked("1. 집진 필터를 4주마다 턴다.", "집진 필터 터는 주기 | 6주"), [("4주", "6주")])

    def test_other_sentence_of_a_chapter_that_already_matched(self):
        first = "1. 도자기 굽기\n1.1 유약을 바르고 {}분 말린다.\n1.2 받침을 닦고 40분 말린다."
        for other in ("확인 기준\n항목 | 기준\n말리는 시간 | 25분", "확인 기준\n말리는 시간: 25분"):
            with self.subTest(other=other):
                self.assertEqual(self.asked(first.format(25), other), [])  # 25분은 1.1의 값이므로 1.2와 견주지 않는다.
                self.assertIn(("35분", "25분"), self.asked(first.format(35), other))

    def test_value_that_is_waited_for_is_not_a_setting(self):
        table = "가마 기준\n가마 온도 | 850 ℃"
        for sentence in ("가마 온도가 90 ℃ 아래로 떨어질 때까지 둔다.", "가마 온도가 90 ℃로 떨어지면 문을 연다.", "가마 온도가 90 ℃까지 올라가면 뚜껑을 닫는다."):
            self.assertEqual(self.asked(f"1. {sentence}", table), [], sentence)
        self.assertEqual(self.asked("1. 가마 온도를 90 ℃로 맞춘다.", table), [("90 ℃", "850 ℃")])

    def test_chapter_named_after_a_row_of_a_table(self):
        chapters = ["1. 앞치마\n1.1 다림판 온도를 140 ℃로 맞춘다.", "2. 식탁보\n2.1 다림판 온도를 170 ℃로 맞춘다."]
        table = "다림질 기준\n품목 | 다림판 온도\n앞치마 | 150 ℃\n식탁보 | 170 ℃"
        self.assertEqual(self.asked(*chapters, table), [("140 ℃", "150 ℃")])  # 모델은 두 제목 모두 기계가 아니라고 답한다.
        self.assertIn(("140 ℃", "170 ℃"), self.asked(*chapters))  # 표에 없는 이름이면 가르지 않는다.

    def test_sentence_that_fits_best_in_its_chapter(self):
        chapter = "1. 병 준비\n1.1 병을 9분 동안 소독한다.\n1.2 병을 30분 동안 말린다."
        self.assertEqual(self.asked(chapter, "점검 기준\n병 소독 시간: 12분"), [("9분", "12분")])
        self.assertEqual(self.asked(chapter, "점검 기준\n병 말리는 시간: 45분"), [("30분", "45분")])

    def test_name_beside_the_value_in_a_cell(self):
        table = "재료표\n설비 | 넣는 것\n반죽기 | 소금 90 g\n숙성기 | 기름 40 g"
        self.assertEqual(self.asked("1. 소금 70 g을 넣는다.", table), [("70 g", "90 g")])

    def test_other_ways_to_say_what_is_waited_for(self):
        table = "건조실 기준\n건조실 습도 | 60 %"
        for sentence in ("건조실 습도가 35 % 아래로 내려갈 때까지 환기한다.", "건조실 습도가 35 % 밑으로 떨어지면 문을 닫는다.",
                         "건조실 습도가 35 %가 될 때까지 환기한다.", "건조실 습도가 35 %에 이를 때 문을 닫는다.", "건조실 습도가 35 %까지 올라갈 때 문을 연다.",
                         "건조실 습도가 35 %까지 오르면 문을 연다.", "건조실 습도가 35 %로 오를 때 문을 연다.",
                         "건조실 습도가 35 %로 낮아지면 문을 닫는다.", "건조실 습도가 35 %로 높아질 때까지 기다린다."):
            self.assertEqual(self.asked(f"1. {sentence}", table), [], sentence)

    def test_chapter_of_two_goods(self):
        table = "삶기 기준\n품목 | 삶는 솥 온도\n걸레 | 85 ℃\n수세미 | 70 ℃\n베갯잇 | 60 ℃"
        chapters = "1. 걸레와 수세미\n1.1 삶는 솥 온도를 85 ℃로 맞춘다.", "2. 수세미\n2.1 삶는 솥 온도를 70 ℃로 맞춘다."
        self.assertEqual(self.asked(*chapters, table), [("85 ℃", "70 ℃")])  # 베갯잇의 60 ℃와는 견주지 않는다.

    def test_chapters_that_match_equally_well(self):
        chapters = ("1. 나무 다듬기\n1.1 기름을 바르고 25분 말린다.\n1.2 옆판을 닦고 40분 말린다.",
                    "2. 천 다듬기\n2.1 풀을 먹이고 25분 말린다.\n2.2 안감을 털고 50분 말린다.")
        self.assertEqual(self.asked(*chapters, "확인 기준\n항목 | 기준\n말리는 시간 | 25분"), [])
        # "4초 안에"와 "4초"는 같은 숫자이므로 이미 맞은 값이다.
        self.assertEqual(self.asked("1. 셔터 점검\n1.1 문틀을 닦고 4초 안에 누른다.\n1.2 손잡이를 잡고 9초 동안 누른다.", "확인 기준\n누르는 시간: 4초"), [])

    def test_best_sentence_is_used_for_every_way_of_pairing(self):
        chapter = "1. 병 준비\n1.1 병을 9분 동안 소독한다.\n1.2 병을 엎어 30분 말린다."
        for table in ("병 기준\n항목 | 시간\n병 소독 | 12분", "병 기준\n병 소독 시간 | 12분"):
            self.assertEqual(self.asked(chapter, table), [("9분", "12분")], table)

    def test_helping_verbs_and_names_without_a_stem(self):
        self.assertEqual([_naming(text) for text in ("밀어 두는 거리", "접어 놓는 폭", "깎아 낸 깊이")], [{"밀어", "거리"}, {"접어", "폭"}, {"깎아", "깊이"}])
        self.assertTrue(_stem("면"))

    def test_work_told_in_a_row_of_a_table(self):
        self.assertEqual(self.asked("작업표\n작업 | 시간\n솜을 넣고 누빈다 | 6분", "점검 기준\n누비는 시간: 9분"), [("6분", "9분")])

    def test_two_verbs_after_the_value(self):
        text = "이음매를 2초 눌러 녹인다."
        self.assertEqual(_clause(text, 5, 7)[1], {_stem("누른다"), _stem("녹인다")})
        self.assertEqual([_stem(word) for word in ("골라", "발라")], [_stem(word) for word in ("고른다", "바른다")])
        self.assertEqual([_naming(name) for name in ("녹이는 시간", "종이는", "종이를", "휠이")], [{"녹이", "시간"}, {"종이"}, {"종이"}, {"휠"}])
        self.assertEqual(self.asked(f"1. {text}", "이음매 기준\n녹이는 시간 | 4초"), [("2초", "4초")])

    def test_words_shared_only_by_two_titles(self):
        first, table = "우산 조립 작업 기준\n1. {}풀을 바르고 35분 기다린다.", "우산 포장 설정값\n항목 | 값\n식히는 시간 | 8분"
        self.assertEqual(self.asked(first.format(""), table), [])
        self.assertEqual(self.asked(first.format("우산살에 "), table.replace("식히는", "우산살 식히는")), [("35분", "8분")])

    def test_title_of_the_whole_document_is_not_a_chapter_of_one_good(self):
        work = "보리차 덖기 작업 기준\n1. 식힌 보리를 자루에 담고 저울 눈금을 12 kg으로 맞춘다."
        table = "자루 설정표\n공정 | 저울 눈금\n덖기 | 5 kg\n담기 | 15 kg", "담기 기준\n자루를 묶는다."
        self.assertIn(("12 kg", "15 kg"), self.asked(work, *table))
        # 첫 장이 품목의 이름뿐이면 문서의 제목이 아니다. 다른 품목의 값과 견주지 않는다.
        table = "설정표\n기계 | 통 온도\n반죽기 | 25 ℃\n발효기 | 38 ℃"
        for first, second in (("1. 반죽기\n1.1 ", "2. 발효기\n2.1 "), ("반죽기\n1. ", "발효기\n1. ")):
            self.assertEqual(self.asked(f"{first}통 온도를 25 ℃로 맞춘다.", f"{second}통 온도를 35 ℃로 맞춘다.", table), [("35 ℃", "38 ℃")])

    def test_more_units(self):
        for one, other in (("3 kg/cm²", "3 kgf/cm²"), ("8 Torr", "8 mmHg"), ("2 CMM", "120 CMH"), ("700 mg", "0.7 g"), ("0.4 mS/cm", "400 µS/cm"),
                           ("6 dS/m", "6 mS/cm")):
            (_, kind, low, *_), (_, other_kind, other_low, *_) = (next(iter(_quantities(text))) for text in (one, other))
            self.assertEqual((kind, float(low)), (other_kind, float(other_low)), one)
        self.assertEqual([match[0] for match, *_ in _quantities("이송을 0.3 mm/rev로 맞춘다.")], ["0.3 mm/rev"])

    def test_names_of_other_columns_are_not_in_common(self):
        def pairs(sentence, table):
            entries = [entry for place, text in (("PDF 1쪽", sentence), ("PDF 2쪽 1번 표", table)) for entry in _observations({"locator": place, "text": text}, {})]
            return [(one.value, other.value) for one, other in _pairs(entries)]

        # "압착"은 두께 열의 이름일 뿐 70 mm와는 상관없다.
        table = "품명 | 압착 두께 | 길이\n전선 | 1.8 mm | 70 mm"
        self.assertEqual(pairs("압착 높이: 2.1 mm", table), [])
        self.assertEqual(pairs("전선 길이: 90 mm", table), [("90 mm", "70 mm")])

    def test_labels_side_by_side_are_different_things(self):
        def pairs(one, other, at="PDF 1쪽 2행"):
            entries = [Evidence("시간", value, place, f"{label}: {value}", None, work=f"{label}: {value}", label=label)
                       for (label, value), place in ((one, "PDF 1쪽 1행"), (other, at))]
            return len(list(_pairs(entries)))

        self.assertEqual(pairs(("월간 청소 시간", "3시간"), ("매일 청소 시간", "15분")), 0)
        self.assertEqual(pairs(("월간 청소 시간", "3시간"), ("매일 청소 시간", "15분"), "PDF 2쪽 2행"), 1)
        self.assertEqual(pairs(("월간 청소 시간", "3시간"), ("월간 청소 시간", "5시간")), 1)

    def test_tightening_lightly_first_is_another_turn(self):
        def compared(work):
            entries = [Evidence("토크", value, f"PDF {number}쪽 1행", text, None, work=text)
                       for number, (value, text) in enumerate((("30 N·m", work), ("85 N·m", "덮개 볼트를 85 N·m로 본조임한다.")), 1)]
            return len(list(_pairs(entries)))

        for word in ("먼저", "임시로", "가볍게", "살짝"):
            self.assertEqual(compared(f"덮개 볼트를 30 N·m로 {word} 조인다."), 0, word)
        self.assertEqual(compared("먼저 덮개 볼트를 30 N·m로 조인다."), 1)

    def test_what_the_document_covers(self):
        table = "종류 | 가열 온도\nPETG | 235 ℃\nTPU | 215 ℃"
        for line in ("적용 재료: PETG", "대상 수지: PETG", "해당 품종 | PETG", "형식: PETG", "품번: PETG"):
            with self.subTest(line=line):
                self.assertEqual(self.asked(f"{line}\n1. 가열 온도를 225 ℃로 맞춘다.", table), [("225 ℃", "235 ℃")])


class AskedTextTest(unittest.TestCase):
    """모델에 보이는 글과, 답을 읽는 규칙"""

    asked = AskedValueTest.asked

    def test_how_to_check_is_not_shown(self):
        text = "□ 벨트 처짐이 14 mm인지 강철자로 다시 잰다."
        self.assertEqual(_shown(Evidence("처짐", "14 mm", "PDF 2쪽 1행", text, None, work=text)), "□ 벨트 처짐이 ○인지 확인한다.")

    def test_value_over_several_cells_is_hidden(self):
        text = "공구: 니퍼 | 펜치"
        self.assertEqual(_shown(Evidence("공구", "니퍼 | 펜치", "PDF 1쪽 1행", text, None, work=text)), "공구: ○")
        warned("공구: 니퍼 | 펜치 | 집게\n1. 전선을 자른다.", "공구: 니퍼 | 가위 | 집게\n1. 전선을 자른다.")

    def test_steps_are_kept_when_the_review_breaks(self):
        text = "1. 덮개를 연다.\n2. 필터를 꺼낸다."
        with mock.patch("ai.manuals.review_pdf", side_effect=KeyError("낱말")), self.assertLogs(level="ERROR") as log:
            steps, notes = analyze_sections([page(1, text)], Reviewer().client)
        self.assertEqual((len(steps), notes.count(REVIEW_UNFINISHED)), (2, 1))
        self.assertIn("KeyError", log.output[0])
        with mock.patch("ai.manuals.review_pdf", side_effect=LocalModelError("연결이 끊겼습니다.")), self.assertRaises(LocalModelError):
            analyze_sections([page(1, text)], Reviewer().client)

    def test_pairs_of_one_thing_are_asked_again_one_by_one(self):
        class Unsure(Reviewer):
            """여섯씩 물으면 모두 같다고 하고, 하나씩 물으면 다르다고 하는 모델"""
            def _handle(self, request):
                messages = json.loads(request.content)["messages"]
                if "pairs" not in (data := json.loads(messages[1]["content"])):
                    return super()._handle(request)
                first = messages[0]["content"] == REVIEW_PROMPT.read_text(encoding="utf-8")
                self.batches.append(("첫째" if first else "둘째", [(pair["left"]["value"], pair["right"]["value"]) for pair in data["pairs"]]))
                return self.reply({"conflicts": [] if first else [pair["id"] for pair in data["pairs"]], "references": []})

        def asked(one, other):
            model = Unsure()
            pairs = _asked_twice(model, one, other)
            return pairs, model.batches

        pair = ("20 N·m", "26 N·m")
        self.assertEqual(asked("1. 받침 볼트를 20 N·m로 조인다.", "1. 받침 볼트를 26 N·m로 조이고 표시한다."), (1, [("첫째", [pair]), ("둘째", [pair])]))
        # 대상이 다르거나, 한쪽이 더 자세할 뿐이면 다시 묻지 않는다.
        for one, other in (("1. 받침 볼트를 20 N·m로 조인다.", "1. 받침 너트를 26 N·m로 조인다."),
                           ("1. 받침 볼트를 스패너로 조인다.\n공구: 스패너", "1. 받침 볼트를 스패너로 조인다.\n공구: 17 mm 스패너")):
            count, batches = asked(one, other)
            self.assertEqual((count, [turn for turn, _ in batches]), (0, ["첫째"]), one)

    def test_same_name_in_another_form_is_not_asked_about(self):
        model, issues = warned("1. 한 단을 400 mm 높이로 쌓는다.", "쌓기 기준\n한 단 쌓는 높이: 450 mm", answer="different")
        self.assertEqual((model.names, len(issues)), ([], 1))

    def test_machine_in_the_title_is_shown(self):
        pairs = warned("1. 세병기\n1.1 헹굼 수압을 0.3 MPa로 맞춘다.", "세병기 기준\n헹굼 수압 | 0.5 MPa", machines=("세병기",))[0].pairs
        self.assertIn("세병기", " ".join(pair[side]["work"] for pair in pairs for side in ("left", "right") if pair[side]["value"] == "0.3 MPa"))

    def warnings(self, one, other, **found):
        """한 번 더 물은 답이 found일 때 남은 경고의 수"""
        model = Reviewer("same")
        model.found = found
        steps, notes = analyze_sections([page(1, one), page(2, other)], model.client)
        self.assertTrue(model.values)
        return sum("값이 다름" in issue for issue in [issue for step in steps for issue in step["issues"]] + notes)

    def test_kind_of_the_value_is_not_a_difference(self):
        texts = "1. 예열 뒤 오븐 온도를 180 ℃로 맞춘다.", "1. 굽는 동안 오븐 온도를 210 ℃로 맞춘다."
        self.assertEqual(self.warnings(*texts, left_item="내부 온도", right_item="둔다", item_same=False), 1)
        self.assertEqual(self.warnings(*texts, left_when="예열", right_when="굽는 동안", when_same=False), 0)

    def test_name_written_in_the_other_text_is_not_a_difference(self):
        texts = "1. 저속 숙성 때 반죽 온도를 24 ℃로 맞춘다.", "1. 고속 숙성 때 반죽 온도를 29 ℃로 맞춘다."
        self.assertEqual(self.warnings(*texts, left_object="숙성", right_object="고속", object_same=False), 1)
        self.assertEqual(self.warnings(*texts, left_object="저속", right_object="고속", object_same=False), 0)

    def test_period_is_a_kind_of_value(self):
        self.assertEqual(_only_here("숙성 기간", "숙성 시간"), set())

    def test_kind_of_the_value_need_not_be_in_common(self):
        self.assertEqual(self.asked("1. 권취기 속도를 22 m/min으로 둔다.", "□ 권취기가 분당 26 m로 도는지 본다."), [("22 m/min", "26 m")])

    def test_same_act_in_other_words(self):
        for one, other in (("자른다", "절단"), ("말린다", "건조"), ("씻는다", "세척"), ("당겨", "당김"), ("식힌다", "냉각")):
            self.assertEqual(_stem(one), _stem(other), (one, other))
        for one, other in (("담근다", "담갔는지"), ("끄고", "껐는지"), ("숙성시킨다", "숙성"), ("건조시켰는지", "말린다")):
            self.assertEqual(_stem(one), _stem(other), (one, other))
        self.assertNotEqual(_stem("자른다"), _stem("건조"))
        self.assertEqual(_content("반죽을 숙성시킨다"), {"반죽", "숙성"})
        self.assertEqual(self.asked("1. 시편을 60 N으로 당겨 본다.", "시편 당김 시험 | 75 N"), [("60 N", "75 N")])

    def test_name_and_act_are_compared_by_their_stems(self):
        self.assertEqual(self.asked("1. 누설 시험기를 700 V로 맞춘다.", "누설 시험 전압: 900 V"), [("700 V", "900 V")])
        self.assertEqual(self.asked("1. 솜으로 덮고 표면을 35분 식힌다.", "솜 | 50분"), [])
        self.assertEqual(_content("솜으로 끈으로"), {"솜", "끈"})


class ContextReviewTest(unittest.TestCase):
    def test_specifications_from_statement_and_table_become_candidates(self):
        sections = [page(1, "인쇄기 시험", "정속 모드의 인쇄 속도를 2 m/s로 설정한다."),
                    page(2, "운전 조건 | 인쇄 속도", "정속 모드 | 90 m/min")]
        self.assertEqual([(one.value, other.value) for one, other, _ in _context_pairs(sections, {})],
                         [("2 m/s", "90 m/min")])
        sections[-1]["text"] = sections[-1]["text"].replace("90", "120")
        self.assertEqual(list(_context_pairs(sections, {})), [])

    def test_equal_setting_in_separate_alternative_excludes_other_row(self):
        sections = [page(1, "모드 | 시험 속도", "대기 | 8 rpm", "가속 | 16 rpm",
                         "가속 모드에서 회전수를 16 rpm으로 맞춘다.")]
        self.assertEqual(list(_context_pairs(sections, {})), [])

    def test_additional_pairs_do_not_confuse_safety_condition_and_operating_value(self):
        sections = [page(1, "주의: 압력이 0 MPa인지 확인하기 전에는 호스를 풀지 말 것."),
                    page(2, "항목 | 설정값", "운전 압력 | 0.7 MPa")]
        self.assertEqual(list(_context_pairs(sections, {})), [])

    def test_range_and_alternative_device_are_not_conflicts(self):
        sections = [page(1, "1. 프레스 A를 내린다.", "가압 시간: 12초"),
                    page(2, "장치 | 가압 시간", "프레스 A | 12초", "프레스 B | 20초")]
        self.assertEqual(list(_context_pairs(sections, {})), [])
        sections = [page(1, "분리기 온도를 65 °C로 설정한다."),
                    page(2, "구분 | 운전 범위", "분리기 온도 | 60~68 °C")]
        self.assertEqual(list(_context_pairs(sections, {})), [])

    def test_explicit_row_reference_preserves_tool_and_work_scope(self):
        sections = [page(1, "작업", "1) 북쪽 문에 기준선을 긋는다.", "기준선을 그을 때 쓰는 것  흑연 연필",
                         "2) 남쪽 문에 기준선을 긋는다.", "기준선을 그을 때 쓰는 것  분필",
                         "3) 대기한다.", "대기 시간: 15초"),
                    page(2, "괄호 안 숫자는 본문 작업 순번이다."),
                    {"locator": "PDF 2쪽 1번 표", "text": "대조 번호 | 작업명 | 작업 공구\n(1) | 기준선 긋기 | 마커\n(2) | 기준선 긋기 | 분필"},
                    {"locator": "PDF 3쪽 1번 표", "text": "대조 번호 | 작업명 | 대기 시간\n(3) | 대기 | 20초"}]
        pairs = list(_context_pairs(sections, {}))
        self.assertEqual([(one.value, other.value, linked) for one, other, linked in pairs],
                         [("흑연 연필", "마커", True), ("15초", "20초", True)])


class DifferentWorkTest(unittest.TestCase):
    def test_tools_for_different_kinds_of_parts_are_not_compared(self):
        first = ["1. 커버 볼트 M10 8개를 49 N·m로 조인다.", "공구: 토크 렌치"]
        self.assertEqual(review(first, "2 | 단자함 커버 체결 | - | - | 십자 드라이버"), ([], []))
        # 토크는 같은 이름표라도 버리지 않고 묻는다.
        self.assertEqual(len(review(first, "2 | 단자함 커버 체결 | - | 4 | -")[0]), 1)

    def test_things_told_apart_by_color(self):
        """흰색 전선과 빨간 전선의 길이는 달라도 된다. 백색과 흰색은 같은 색이다."""
        for one, two, count in (("흰색", "빨간", 0), ("백색", "청색", 0), ("백색", "흰색", 1), ("빨간", "적색", 1), ("흰색", "흰색", 1)):
            for rows in (("1. {} 전선의 피복을 8 mm 벗긴다.",), ("2. {} 전선의 피복을 10 mm 벗긴다.",)), (("1. {} 전선의 피복을 벗긴다.", "길이: 8 mm"), ("2. {} 전선의 피복을 벗긴다.", "길이: 10 mm")):
                with self.subTest(one=one, two=two, rows=rows):
                    pairs, issues = review(*([row.format(color) for row in part] for part, color in zip(rows, (one, two))), Reviewer("same"))
                    self.assertEqual((len(pairs), len(issues)), (count, count))

    def test_differently_named_parts_are_checked_before_a_warning(self):
        for first, second in (
                (["1. 드레인 플러그를 조인다.", "토크: 25 N·m"], "2 | 주입구 플러그 체결 | - | 18 | -"),
                (["1. 밸브 손잡이를 끼운다.", "규격: M5"], ["2. 밸브 덮개를 끼운다.", "규격: M6"]),
                (["1. 측정 센서 나사를 조인다.", "공구: 일자 드라이버"], "2 | 측정 기판 나사 조임 | - | - | 십자 드라이버")):
            with self.subTest(first=first):
                model = Reviewer()
                self.assertEqual((review(first, second, model)[1], len(model.names)), ([], 1))
                # 같은 물건의 다른 이름이거나 확인하지 못했으면 경고를 남긴다.
                for answer in ("same", "형식이 다른 응답"):
                    self.assertEqual(len(review(first, second, Reviewer(answer))[1]), 1)

    def test_names_that_are_not_the_same_are_asked(self):
        """대상이 둘 이상이거나 한쪽 이름이 다른 쪽에 들어 있어도 이름을 묻는다."""
        for first, second in (
                (["1. 덮개와 받침을 맞추고 나사를 끼운다.", "규격: M5"], ["2. 받침을 놓고 나사를 끼운다.", "규격: M6"]),
                (["1. 덮개를 끼운다.", "규격: M5"], ["2. 덮개 고정 나사를 끼운다.", "규격: M6"])):
            for answer, warned in (("different", 0), ("same", 1)):
                with self.subTest(first=first, answer=answer):
                    model = Reviewer(answer)
                    pairs, issues = review(first, second, model)
                    self.assertEqual((len(pairs), len(model.names), len(issues)), (1, 1, warned))
        # 대상을 하나로 정하지 못한 두 작업은 공구가 다른 것이 보통이다.
        model = Reviewer("same")
        self.assertEqual((review(["1. 받침의 높이를 읽는다.", "공구: 눈금자"], ["2. 낮은 쪽 다리를 돌려 높이를 맞춘다.", "공구: 스패너"], model), model.names), (([], []), []))
        model = Reviewer()  # 띄어쓰기만 다르면 같은 이름이다.
        self.assertEqual(len(review(["1. 전면커버를 끼운다.", "규격: M5"], ["2. 전면 커버를 끼운다.", "규격: M6"], model)[1]), 1)
        self.assertEqual(model.names, [])

    def test_other_words_for_the_same_part_are_compared(self):
        for one, other in (("브라켓을", "브래킷을"), ("덮개를", "커버를"), ("모터를", "전동기를"), ("손잡이를", "핸들을"), ("스크루를", "나사를"),
                           ("축받이를", "베어링을"), ("플러그를", "마개를"), ("힌지를", "경첩을")):
            with self.subTest(one=one):
                model = Reviewer()
                pairs, issues = review([f"1. {one} 조인다.", "토크: 10 N·m"], [f"2. {other} 체결한다.", "토크: 20 N·m"], model)
                self.assertEqual((len(pairs), model.names, len(issues)), (1, [], 1))
        for one, other in (("축을", "축받이를"), ("축을", "베어링을"), ("나사를", "나사산을")):
            with self.subTest(one=one, other=other):
                self.assertEqual(review([f"1. {one} 조인다.", "토크: 10 N·m"], [f"2. {other} 체결한다.", "토크: 20 N·m"])[0], [])

    def test_same_names_are_asked_once_and_not_without_limit(self):
        rows = lambda start, part: [text for n in range(3) for text in (f"{start + n}. {part} 볼트를 조인다.", f"토크: {start + n} N·m")]
        model = Reviewer()
        review(rows(1, "커버"), rows(4, "받침"), model)
        self.assertEqual(len(model.names), 1)
        with mock.patch("ai.llm.pdf_review.NAME_CHECKS", 0):
            model = Reviewer()
            self.assertTrue(review(rows(1, "커버"), rows(4, "받침"), model)[1])
        self.assertEqual(model.names, [])

    def test_loosening_and_tightening_use_their_own_tool_and_torque(self):
        for name, one, other in (("공구", "임팩트 렌치", "토크 렌치"), ("토크", "60 N·m", "45 N·m")):
            with self.subTest(name=name):
                self.assertEqual(review(["1. 허브 너트를 푼다.", f"{name}: {one}"], ["2. 허브 너트를 조인다.", f"{name}: {other}"])[0], [])
        # 같은 너트의 규격은 풀 때나 조일 때나 같아야 한다.
        self.assertEqual(len(review(["1. 허브 너트를 푼다.", "규격: M20"], ["2. 허브 너트를 조인다.", "규격: M22"])[1]), 1)

    def test_opposite_sides_and_turns_are_different_work(self):
        for one, other in (("흡입 플랜지 볼트를", "토출 플랜지 볼트를"), ("입력축 너트를", "출력축 너트를"),
                           ("허브 너트를 1차로", "허브 너트를 2차로"), ("허브 너트를 가조임으로", "허브 너트를 본조임으로")):
            with self.subTest(one=one):
                self.assertEqual(review([f"1. {one} 20 N·m로 조인다."], [f"2. {other} 45 N·m로 조인다."])[0], [])


class SameWorkTest(unittest.TestCase):
    def test_real_mismatches_are_still_reported(self):
        for first, second in (
                (["1. 커버 볼트를 10 N·m로 조인다."], "2 | 커버 볼트 체결 | - | 12 | -"),
                (["1. 커버 볼트를 10 N·m로 조인다."], ["2. 덮개 고정 볼트와 커버 볼트를 12 N·m로 조인다."]),
                (["1. 커버 볼트를 조인다.", "토크: 10 N·m"], ["2. 커버의 볼트를 대각선 순서로 조인다.", "토크: 12 N·m"]),
                (["1. 커버 볼트를 조인다.", "규격: M8"], "2 | 커버 볼트 체결 | M10 | - | -"),
                (["1. 전선 피복을 벗긴다.", "길이: 8 mm"], ["2. 전선 피복을 벗겨 둔다.", "길이: 12 mm"]),
                (["1. 커버 볼트를 조인다.", "공구: 17 mm 스패너"], "2 | 커버 볼트 체결 | - | - | 19 mm 스패너"),
                (["1. 덮개 볼트를 조인다.", "공구: 17 mm 스패너"], "2 | 커버 고정 볼트 체결 | - | - | 19 mm 스패너"),
                (["1. 전면커버 볼트를 조인다.", "공구: 17 mm 스패너"], ["2. 전면 커버 볼트를 다시 조인다.", "공구: 19 mm 스패너"])):
            with self.subTest(first=first, second=second):
                model = Reviewer("different")
                pairs, issues = review(first, second, model)
                self.assertEqual((len(pairs), len(issues), model.names), (1, 1, []))

    def test_similar_names_are_left_to_the_model(self):
        """토크와 규격은 물건 이름이 조금 달라도 코드에서 버리지 않고 묻는다."""
        pairs, _ = review(["1. 롤러 브래킷 볼트를 15 N·m로 조인다."], ["2. 센서 브래킷 볼트를 6 N·m로 조인다."])
        self.assertEqual([(pair["left"]["work"], pair["right"]["work"]) for pair in pairs],
                         [("롤러 브래킷 볼트를 15 N·m로 조인다.", "센서 브래킷 볼트를 6 N·m로 조인다.")])

    def test_work_names_the_operation_of_each_value(self):
        pairs, _ = review(["1. 커버 볼트를 조인다.", "토크: 10 N·m"], "2 | 커버 볼트 체결 | - | 12 | -")
        self.assertEqual((pairs[0]["left"]["work"], pairs[0]["right"]["work"]), ("커버 볼트를 조인다.", "커버 볼트 체결"))

    def test_blank_values_still_find_a_reference(self):
        for second in ("2 | 단자함 커버 체결 | - | - | 십자 드라이버", "2 | 커버 볼트 체결 | - | - | 십자 드라이버"):
            with self.subTest(second=second):
                pairs, issues = review(["1. 커버 볼트를 조인다.", "공구: ___"], second)
                self.assertEqual(len(pairs), 1)
                self.assertIn("참고 PDF 2쪽 1번 표 2행", issues[0])


class WrittenLabelsTest(unittest.TestCase):
    def test_specs_follow_the_work_and_are_compared_at_the_same_position(self):
        inner = ["1. 문 안쪽 손잡이를 고정한다.", "나사 규격 M4×12"]
        outer = ["2. 문 바깥쪽 손잡이를 고정한다.", "나사 규격 M4×18"]
        self.assertEqual(review(inner, outer, Reviewer("same")), ([], []))
        same = ["2. 문 안쪽 손잡이를 고정한다.", "나사 규격 M4×18"]
        pairs, issues = review(inner, same)
        self.assertEqual(len(issues), 1)
        self.assertEqual(pairs[0]["left"]["work"], "문 안쪽 손잡이를 고정한다.")
        self.assertEqual(len(review(
            ["1. 손잡이 간격을 맞춘다.", "길이 415 mm"],
            ["2. 손잡이 간격을 맞춘다.", "길이 410 mm"])[1]), 1)

    def test_colonless_labels_use_their_types_and_values(self):
        for field, label, first, second in (
                ("공구", "지정 공구", "십자드라이버", "일자드라이버"),
                ("시간", "가압 시간", "30초", "35초"),
                ("온도", "작업 온도", "45 °C", "50 °C"),
                ("압력", "가압 압력", "30 kPa", "35 kPa"),
                ("토크", "체결 토크", "12 N·m", "15 N·m")):
            with self.subTest(field=field):
                left = ["1. 패널을 고정한다.", f"{label} {first}"]
                right = ["2. 패널을 고정한다.", f"{label} {second}"]
                pairs, issues = review(left, right)
                self.assertEqual(len(issues), 1)
                self.assertEqual((pairs[0]["field"], pairs[0]["left"]["value"], pairs[0]["right"]["value"]),
                                 (field, first, second))
                self.assertEqual(review(left, [right[0], f"{label}: {first}"]), ([], []))
        self.assertEqual(review(["1. 규격 확인 및 공구 상자를 연다."],
                                ["2. 규격 확인 및 공구 상자를 닫는다."]), ([], []))


class ReviewScopeTest(unittest.TestCase):
    def test_record_revisions_do_not_change_the_work_turn(self):
        left = ["1. 구동축 볼트를 최종 체결한다.", "토크: 20 N·m", "비고: 1차 기록에서 인용"]
        right = ["2. 구동축 볼트를 최종 체결한다.", "토크: 30 N·m", "비고: 2차 기록에서 인용"]
        self.assertEqual(len(review(left, right)[1]), 1)
        self.assertEqual(review(["1. 구동축 볼트를 1차로 체결한다.", left[1]],
                                ["2. 구동축 볼트를 2차로 체결한다.", right[1]]), ([], []))

    def test_preventing_loosening_is_not_loosening(self):
        left = ["1. 고정핀을 홈에 밀어 넣어 연결한다.", "토크: 20 N·m"]
        right = ["2. 고정핀을 홈에 밀어 넣어 풀림을 막는다.", "토크: 30 N·m"]
        model = Reviewer("same")
        self.assertEqual((len(review(left, right, model)[1]), len(model.names)), (1, 1))
        self.assertEqual(review(left, ["2. 고정핀을 홈에서 뺀다.", right[1]]), ([], []))

    def test_record_number_does_not_repeat_name_checks(self):
        model = Reviewer("same")
        left = [text for n in range(1, 4) for text in (
            f"{n}. 기록 {n:03}번의 배유 플러그를 조인다.", "토크: 20 N·m")]
        right = [text for n in range(4, 7) for text in (
            f"{n}. 기록 {n:03}번의 드레인 플러그를 조인다.", "토크: 30 N·m")]
        self.assertTrue(review(left, right, model)[1])
        self.assertEqual(len(model.names), 1)
        model = Reviewer()
        self.assertFalse(review(left, right, model)[1])
        self.assertEqual(len(model.names), 1)

    def test_positions_distinguish_opposites_and_keep_synonyms(self):
        for first, opposite, synonym in (("안쪽", "바깥쪽", "내측"), ("상부", "아래쪽", "위쪽"),
                                         ("앞면", "뒷면", "전면")):
            with self.subTest(first=first):
                left = [f"1. 문 {first} 손잡이를 고정한다.", "규격: M4×12"]
                right = [f"2. 문 {opposite} 손잡이를 고정한다.", "규격: M4×18"]
                self.assertEqual(review(left, right, Reviewer("same")), ([], []))
                self.assertEqual(len(review(left, [right[0].replace(opposite, synonym), right[1]])[1]), 1)
        self.assertTrue(review(["1. 문 위쪽과 아래쪽 손잡이를 고정한다.", "규격: M4×12"],
                               ["2. 문 아래쪽 손잡이를 고정한다.", "규격: M4×18"], Reviewer("same"))[0])

    def test_tools_used_together_do_not_mask_alternative_tools(self):
        for first, second, conflict in (
                ("30 mm 소켓", "토크 렌치", False),
                ("19 mm 소켓", "토크 렌치 및 19 mm 소켓", False),
                ("토크 렌치", "토크렌치", False),
                ("24 mm 소켓", "22 mm 소켓", True),
                ("토크 렌치, 24 mm 소켓", "토크 렌치, 22 mm 소켓", True),
                ("토크 렌치", "육각 렌치", True),
                ("십자 드라이버", "육각 렌치", True)):
            with self.subTest(first=first, second=second):
                pairs, issues = review(["1. 패널 볼트를 조인다.", f"공구: {first}"],
                                       ["2. 패널 볼트를 조인다.", f"공구: {second}"])
                self.assertEqual((bool(pairs), bool(issues)), (conflict, conflict))


class ToolsTogetherTest(unittest.TestCase):
    def test_fittings_are_not_compared_with_what_holds_them(self):
        for one, other, asked in (
                ("30 mm 소켓", "토크 렌치", 0), ("24 mm 복스", "토크 렌치", 0), ("육각 비트", "전동 드릴", 0), ("연장대", "라쳇 핸들", 0), ("소켓 어댑터", "임팩트 렌치", 0),
                ("19 mm 소켓, 토크 렌치", "토크 렌치", 0), ("24 mm 소켓", "22 mm 소켓", 1), ("토크 렌치", "육각 렌치", 1), ("십자 드라이버", "육각 렌치", 1),
                ("24 mm 소켓", "십자 드라이버", 1)):
            with self.subTest(one=one, other=other):
                self.assertEqual(len(review(["1. 덮개 볼트를 조인다.", f"사용 공구: {one}"], ["2. 덮개 볼트를 조인다.", f"공구: {other}"])[1]), asked)

    def test_tools_of_one_step_are_compared_together(self):
        self.assertEqual(review(["1. 덮개 볼트를 조인다.", "공구: 스패너", "공구: 토크 렌치"], ["2. 덮개 볼트를 조인다.", "공구: 토크 렌치"]), ([], []))

    def test_columns_of_a_table_read_by_its_sentences(self):
        first, second = ({"locator": f"PDF {page}쪽 1번 표", "text": f"단계 | 조치 요령 | {name}\nA | 덮개 볼트를 조인다 | {tool}"}
                         for page, name, tool in ((1, "치공구", "24 mm 소켓"), (2, "사용 공구", "22 mm 소켓")))
        model = Reviewer()
        steps, _ = analyze_sections([first, second], model.client)
        self.assertEqual((len(model.pairs), len(steps[0]["issues"])), (1, 1))


class ValueNameTest(unittest.TestCase):
    """앞말이 붙은 값의 이름과 표의 머리글"""

    def pair(self, one, other, work="도장면을 말린다."):
        return len(warned(f"1. {work}\n{one}", f"2. {work}\n{other}")[1])

    def test_names_with_words_in_front(self):
        for one, other, count in (
                ("가압 유지 시간: 30초", "가압 유지 시간: 45초", 1), ("건조시간: 30분", "건조 시간: 50분", 1), ("최종 체결 토크 28 N·m", "체결 토크 35 N·m", 1),
                ("커버 온도: 60 °C", "덮개 온도: 80 °C", 1),
                ("1차 건조 시간: 30분", "1차 건조 시간: 50분", 1), ("1차 건조 시간: 30분", "2차 건조 시간: 50분", 0), ("건조 시간: 30분", "경화 시간: 50분", 0), ("건조시간: 30분", "경화시간: 50분", 0), ("1차 체결 토크: 10 N·m", "최종 체결 토크: 30 N·m", 0)):
            with self.subTest(one=one, other=other):
                self.assertEqual(self.pair(one, other), count)

    def test_turns_in_a_column_name(self):
        for turn, count in (("1차", 1), ("2차", 0)):
            tables = [{"locator": f"PDF {number}쪽 1번 표", "text": f"순서 | 할 일 | {name} 건조 시간\n1 | 도장면을 말린다 | {value}"}
                      for number, name, value in ((1, "1차", "30분"), (2, turn, "50분"))]
            with self.subTest(turn=turn):
                model = Reviewer("same")
                analyze_sections(tables, model.client)
                self.assertEqual(len(model.pairs), count)

    def test_column_names(self):
        body, table = "1. 클램프를 누른다.\n가압 유지 시간: 30초", "장치 | 가압 유지 시간\n클램프 | 45초"
        self.assertEqual(len(warned(body, table)[1]), 1)
        self.assertEqual(warned(body, table.replace("45", "30"))[1], [])
        # 표가 끝나면 다음 표에는 쓰지 않는다.
        model, found = warned(body, table.replace("45", "30") + "\n아래는 다른 표이다.\n클램프 | 90초")
        self.assertEqual((model.pairs, found), ([], []))
        # 점검 항목의 이름은 머리글이 아니다.
        model, _ = warned("1. 펌프를 켠다.\n토출 압력: 5 bar", "토출 압력 | 양호\n펌프 온도 | 60 °C\n펌프 소음 | 70 dB")
        self.assertEqual(model.pairs, [])

    def test_check_items_and_blanks(self):
        steps, notes = analyze_sections([page(1, "1. 펌프를 켠다.", "토출 압력: 5 bar"), page(2, "점검 항목 | 결과", "토출 압력 | 양호", "펌프 소음 | 7점")], Reviewer().client)
        self.assertFalse([issue for issue in [*steps[0]["issues"], *notes] if "AI 검수" in issue])
        _, notes = analyze_sections([page(1, "1. 전원을 끈다."), page(2, "장치 | 가압 유지 시간", "클램프 | 45초", "받침대 | ")], Reviewer().client)
        self.assertFalse([note for note in notes if "값이 없음" in note])


class AgreeingValuesTest(unittest.TestCase):
    """함께 성립하는 값"""

    def test_limits(self):
        bolt = "커버 볼트를 {} 조인다."
        for one, other, count in (
                (bolt.format("20 N·m로"), "커버 볼트의 토크는 25 N·m를 넘지 않는다.", 0), (bolt.format("30 N·m로"), "커버 볼트의 토크는 25 N·m를 넘지 않는다.", 1),
                (bolt.format("20 N·m로"), "커버 볼트를 25 N·m 이상으로 조이지 않는다.", 0), (bolt.format("30 N·m로"), "커버 볼트를 25 N·m 이상으로 조이지 않는다.", 1),
                (bolt.format("20 N·m 이하로"), bolt.format("25 N·m 이하로"), 1), (bolt.format("20 N·m 이상으로"), bolt.format("25 N·m 이하로"), 0),
                # 뒤에 이어진 다른 일의 "안전핀", "않게"는 한계를 말하지 않는다.
                ("커버 볼트를 10 N·m 이상으로 조이고 안전핀을 건다.", bolt.format("8 N·m로"), 1), ("커버 볼트를 10 N·m 이상으로 조이고 풀리지 않게 한다.", bolt.format("8 N·m로"), 1),
                ("커버 볼트를 10 N·m 이상으로 조이고 풀리지 않게 한다.", bolt.format("12 N·m로"), 0)):
            with self.subTest(one=one, other=other):
                self.assertEqual(len(warned(f"1. {one}", f"2. {other}")[1]), count)

    def test_more_detailed_values(self):
        for name, one, other, count in (
                ("규격", "M10×35", "M10×35, 강도 등급 10.9", 0), ("규격", "M10", "M10×30", 0), ("규격", "M10×35", "M10×30", 1), ("규격", "M10", "M12×30", 1),
                ("교체 주기", "500시간", "운전 500시간", 0), ("교체 주기", "운전 500시간", "1500시간", 1), ("교체 주기", "3개월", "1년 3개월", 1),
                ("유지 시간", "30분", "1시간 30분", 1)):
            with self.subTest(one=one, other=other):
                self.assertEqual(len(warned(f"1. 커버 볼트를 끼운다.\n{name}: {one}", f"2. 커버 볼트를 끼운다.\n{name}: {other}")[1]), count)

    def test_many_values_are_compared_in_time(self):
        """같은 낱말이 든 값이 많아도 쌍마다 값을 다시 읽지 않는다."""
        entries = [Evidence("토크", f"{number} N·m", f"PDF 1쪽 {number}행", "커버 볼트", {}, work="커버 볼트를 조인다.") for number in range(1, 101)]
        with mock.patch("ai.llm.pdf_review._allowed", wraps=_allowed) as read:
            self.assertTrue(list(_pairs(entries)))
        self.assertEqual(read.call_count, len(entries))


class PartNumberTest(unittest.TestCase):
    """번호와 표로 가르는 물건"""

    def test_numbers(self):
        for one, other, count in (
                ("밸브 V1을 잠근다.\n토크: 10 N·m", "밸브 V2를 잠근다.\n토크: 20 N·m", 0), ("밸브 V3을 잠근다.\n토크: 10 N·m", "밸브 V3을 잠근다.\n토크: 20 N·m", 1),
                ("압착판 A 볼트를 조인다.\n토크: 10 N·m", "압착판 B 볼트를 조인다.\n토크: 20 N·m", 0), ("압착판 A 볼트를 조인다.\n토크: 10 N·m", "압착판 1번 볼트를 조인다.\n토크: 20 N·m", 1),
                ("M8 커버 볼트를 조인다.\n토크: 10 N·m", "커버 볼트(품번 B-12)를 조인다.\n토크: 20 N·m", 1),
                ("커버 볼트를 2번 조인다.\n토크: 10 N·m", "커버 볼트를 3번 조인다.\n토크: 20 N·m", 1), ("1번 커버 볼트를 조인다.\n토크: 10 N·m", "2번 커버 볼트를 조인다.\n토크: 20 N·m", 0),
                ("30 A 퓨즈를 끼운다.\n길이: 10 mm", "60 V 퓨즈를 끼운다.\n길이: 20 mm", 1)):
            with self.subTest(one=one, other=other):
                self.assertEqual(len(warned(f"1. {one}", f"2. {other}")[1]), count)

    def test_same_number_or_noted_name_is_not_asked(self):
        for one, other in (("날개차 고정 너트(품번 B-12)를", "임펠러 너트(품번 B-12)를"), ("날개차 고정 너트(임펠러 너트)를", "임펠러 너트를")):
            with self.subTest(one=one):
                model, found = warned(f"1. {one} 조인다.\n토크: 10 N·m", f"2. {other} 조인다.\n토크: 20 N·m", answer="different")
                self.assertEqual((model.names, len(found)), ([], 1))
        self.assertEqual(warned("1. 커버 볼트(품번 B-12)를 조인다.\n토크: 10 N·m", "2. 커버 볼트(품번 B-31)를 조인다.\n토크: 20 N·m")[0].pairs, [])

    def test_only_names_are_sent(self):
        model, _ = warned("1. 임펠러 너트를 M12로 끼운다.\n토크: 10 N·m", "2. 날개차 너트를 20 N·m로 조인다.")
        self.assertEqual(model.names, [("임펠러 너트", "날개차 너트")])

    def test_rows_of_parts_tables(self):
        table, step = "부품 | 조임 토크\n커버 볼트 | {}\n받침 너트 | 30 N·m", "1. 전원을 끈다."  # 단계가 없는 문서는 검수하지 않는다.
        self.assertEqual(warned(step, table.format("10 N·m") + "\n커버 볼트 | 20 N·m")[0].pairs, [])  # 한 표의 두 행
        # 머리글이 같은 다른 표는 이름이 같은 행만 견준다.
        self.assertEqual([len(warned(step, table.format("10 N·m"), table.format(value))[0].pairs) for value in ("10 N·m", "20 N·m")], [0, 1])
        self.assertEqual(warned(step, "1. 펌프 조립\n" + table.format("10 N·m"), "2. 감속기 조립\n" + table.format("20 N·m"), machines=("펌프 조립", "감속기 조립"))[0].pairs, [])

    def test_name_from_the_title_of_a_table(self):
        model, found = warned("1. 실린더 헤드 볼트를 20 N·m로 1차 조인다.", "실린더 헤드 볼트 체결표\n차수 | 토크\n1차 | 35 N·m\n2차 | 60 N·m")
        self.assertEqual(([pair["right"]["value"] for pair in model.pairs], len(found)), (["35 N·m"], 1))
        self.assertIn("실린더 헤드 볼트", model.pairs[0]["right"]["work"])

    def test_motor_number_is_not_a_bolt_size(self):
        self.assertEqual(warned("1. 모터 M1을 끈다.", "2. 모터 M2를 끈다.")[0].pairs, [])
        self.assertEqual(len(warned("1. 커버 볼트 M8을 조인다.", "2. 커버 볼트 M10을 조인다.")[0].pairs), 1)


class ChapterTest(unittest.TestCase):
    """장이 다른 기계인가"""
    ROWS = "{0}.1 커버 볼트를 조인다.\n규격: {1}\n{0}.2 소음을 확인한다."

    def test_same_name_in_two_machines(self):
        for machines, count in ((("펌프 조립", "감속기 조립"), 0), ((), 1)):
            model, found = warned("1. 펌프 조립\n" + self.ROWS.format(1, "M8"), "2. 감속기 조립\n" + self.ROWS.format(2, "M10"), machines=machines)
            self.assertEqual((model.names, len(model.pairs), len(found)), ([], count, count))

    def test_chapters_that_tell_only_the_time_of_work(self):
        for one, other in (("조립", "점검"), ("조립 뒤 확인", "부품 목록"), ("펌프 조립", "펌프 점검")):
            with self.subTest(one=one, other=other):
                model, found = warned(f"1. {one}\n" + self.ROWS.format(1, "M8"), f"2. {other}\n" + self.ROWS.format(2, "M10"), answer="different")
                self.assertEqual((model.names, len(found)), ([], 1))

    def test_running_title_is_not_a_chapter(self):
        rows = [(section["locator"], section["text"]) for section in (page(1, "펌프 지침", "감속기 덮개", "가"), page(2, "펌프 지침", "나"))]
        found = _chapters([{"locator": at, "text": text} for at, text in rows], {})
        self.assertEqual([found[at][0] for at in ("PDF 1쪽 1행", "PDF 1쪽 3행", "PDF 2쪽 2행")], ["", "감속기 덮개", "감속기 덮개"])


if __name__ == "__main__":
    unittest.main()

"""모델 호출이 실패했을 때의 시험. DB와 실제 모델 없이 돈다. 실행: python -m unittest discover -s tests -p test_batches.py"""
import json
import unittest
from collections import Counter
from unittest import mock

import httpx

from ai import connect, manuals
from ai.llm.local import LocalModelError, OllamaClient
from ai.manuals import AFTER_UNREAD, BEFORE_UNREAD, analyze_sections
from test_parts import form

LOST = "AI가 읽지 못했습니다. 이 부분의 작업과 주의사항이 빠져 있으니 원문을 보고 추가하세요."


def page(number, *rows):
    return {"locator": f"PDF {number}쪽", "text": "\n".join(rows)}


def simple(count):
    """쪽마다 번호가 이어지는 작업 하나씩."""
    return [page(number, f"{number}. 부품 {number}번을 상자에 넣는다.") for number in range(1, count + 1)]


class FakeModel:
    """번호마다 한 단계로 묶는다. fail(행, 요청 순서)이 실패 종류를 주면 그 요청은 실패한다."""

    def __init__(self, fail=lambda rows, count: None, steps=None):
        self.fail, self.steps, self.sent = fail, steps, []
        self.client = OllamaClient(transport=httpx.MockTransport(self._handle))

    def _handle(self, request):
        data = json.loads(json.loads(request.content)["messages"][1]["content"])
        if "pairs" in data:
            return self.reply({"conflicts": [], "references": []})
        if "titles" in data:
            return self.reply({"machines": []})
        rows = [row["text"] for row in data["lines"]]
        self.sent.append(rows)
        code = self.fail(rows, len(self.sent))
        if code == "timeout":
            raise httpx.ReadTimeout("가짜 시간 초과")
        if code == "connection":
            raise httpx.ConnectError("가짜 연결 실패")
        if code and code.startswith("http_"):
            return httpx.Response(int(code[5:]))
        if code == "response":
            return httpx.Response(200, text="not json")
        if code:
            return self.reply("형식이 다른 응답", "length" if code == "incomplete" else "stop")
        if self.steps:
            return self.reply({"steps": self.steps(data)})
        ids, starts = [row["id"] for row in data["lines"]], data["numbered_line_ids"]
        ends = [ids[ids.index(start) - 1] for start in starts[1:]] + ids[-1:]
        return self.reply({"steps": [{"first": first, "last": last, "facts": None} for first, last in zip(starts, ends)]})

    @staticmethod
    def reply(result, reason="stop"):
        return httpx.Response(200, json={"done": True, "done_reason": reason, "message": {
            "role": "assistant", "content": json.dumps(result, ensure_ascii=False)}})


def has(word, code):
    """이 낱말이 든 요청은 언제나 실패한다."""
    return lambda rows, count: code if any(word in row for row in rows) else None


class RetryTest(unittest.TestCase):
    def test_nothing_changes_without_a_failure(self):
        model = FakeModel()
        steps, notes = analyze_sections(simple(20), model.client)
        self.assertEqual((notes, [step["issues"] for step in steps], len(model.sent)), ([], [[]] * 20, 20))
        self.assertTrue(all(step["ordered"] for step in steps))

    def test_one_failure_is_retried_and_nothing_else_is_sent_twice(self):
        expected = analyze_sections(simple(20), FakeModel().client)
        for code in ("timeout", "schema", "incomplete", "response", "http_500", "http_400"):
            with self.subTest(code=code):
                model = FakeModel(lambda rows, count: code if count == 12 else None)
                self.assertEqual(analyze_sections(simple(20), model.client), expected)
                counts = Counter(row for rows in model.sent for row in rows)
                self.assertEqual(counts.pop("12. 부품 12번을 상자에 넣는다."), 2)
                self.assertEqual((len(counts), set(counts.values())), (19, {1}))

    def test_failed_batch_is_divided_only_between_steps(self):
        rows = [text for number in range(1, 6) for text in (f"{number}. 볼트 {number}번을 조인다.", "공구: 렌치", "주의: 장갑을 낀다.")]
        model = FakeModel(lambda sent, count: "schema" if len(sent) > 9 else None)
        steps, notes = analyze_sections([page(1, *rows)], model.client)
        self.assertEqual((model.sent, notes), ([rows, rows[:6], rows[6:]], []))
        self.assertEqual([step["quote"] for step in steps], ["\n".join(rows[start:start + 3]) for start in range(0, 15, 3)])

    def test_only_the_unreadable_part_is_left_out(self):
        rows = [f"{number}. 볼트 {number}번을 조인다." for number in range(1, 17)]
        model = FakeModel(has("볼트 6번", "schema"))
        steps, notes = analyze_sections([page(1, *rows)], model.client)
        self.assertEqual([step["quote"] for step in steps], rows[:4] + rows[8:])
        self.assertEqual(notes, [f"PDF 1쪽 5~8행: {LOST}"])
        self.assertEqual(len(model.sent), 1 + manuals.BATCH_RETRIES)

    def test_page_that_keeps_failing_is_named_and_the_rest_is_kept(self):
        for code, calls in (("schema", 2), ("timeout", 2)):
            with self.subTest(code=code):
                model = FakeModel(has("부품 29번", code))
                steps, notes = analyze_sections(simple(30), model.client)
                self.assertEqual([step["locator"] for step in steps], [f"PDF {number}쪽" for number in (*range(1, 29), 30)])
                self.assertEqual(notes, [f"PDF 29쪽 1행: {LOST}"])
                self.assertEqual((steps[-1]["issues"], steps[-1]["ordered"]), ([AFTER_UNREAD], False))
                self.assertEqual(len(model.sent), 29 + calls)

    def test_end_of_the_document_is_not_lost_quietly(self):
        steps, notes = analyze_sections(simple(5), FakeModel(has("부품 5번", "schema")).client)
        self.assertEqual((notes, steps[-1]["issues"]), ([f"PDF 5쪽 1행: {LOST}"], [BEFORE_UNREAD]))

    def test_one_note_for_each_page(self):
        table = {"locator": "PDF 2쪽 1번 표", "text": "번호 | 작업명 | 규격\n1 | 덮개를 닫는다. | M8\n2 | 덮개를 잠근다. | M8"}
        body = [f"{number}. 나사 {number}번을 조인다." for number in range(1, 41)]
        steps, notes = analyze_sections([page(1, "1. 문을 연다."), page(2, *body), table],
                                        FakeModel(lambda rows, count: "schema" if "문을" not in rows[0] else None).client)
        self.assertEqual((len(steps), notes), (1, [f"PDF 2쪽 1~40행, 1번 표 2~3행: {LOST}"]))


class NeighborTest(unittest.TestCase):
    """읽지 못한 부분의 앞뒤 행이 다른 작업에 붙으면 안 된다."""

    def test_rows_after_a_lost_batch_do_not_join_an_earlier_step(self):
        # 3번 작업은 16행이 넘어 다음 묶음까지 이어진다. 그 앞부분을 읽지 못한다.
        long = ["3. 잠금쇠를 푼다.", *[f"공구: {number}번 렌치" for number in range(1, 16)]]
        rows = ["1. 문을 연다.", "2. 불을 켠다.", *long, "공구: 마지막 렌치", "주의: 손을 넣지 않는다.", "4. 문을 닫는다."]

        def attributes(data):  # 이어지는 행도 단계라고 답하는 모델
            ids, starts = [row["id"] for row in data["lines"]], data["numbered_line_ids"]
            starts = sorted({ids[0], *starts})
            return [{"first": first, "last": last, "facts": None}
                    for first, last in zip(starts, [ids[ids.index(start) - 1] for start in starts[1:]] + ids[-1:])]
        for answer in (None, attributes):
            with self.subTest(answer=bool(answer)):
                steps, notes = analyze_sections([page(1, *rows)], FakeModel(has("잠금쇠", "schema"), answer).client)
                self.assertEqual([step["quote"] for step in steps if step["quote"][0].isdigit()], [rows[0], rows[1], rows[-1]])
                self.assertEqual([step["caution"] for step in steps if step["quote"][0].isdigit()], ["", "", ""])
                self.assertEqual(steps[1]["issues"], [BEFORE_UNREAD])
                self.assertIn(AFTER_UNREAD, steps[2]["issues"])
                self.assertTrue(notes[0].startswith("PDF 1쪽 3~18행"), notes)
                shown = "\n".join(step["quote"] for step in steps)
                for number, row in enumerate(rows[18:20], 19):  # 단계에 있거나 안내에 있어야 한다.
                    self.assertTrue(row in shown or f"{number}행" in "\n".join(notes), (row, notes))

    def test_caution_of_a_lost_step_is_not_kept_alone_or_moved(self):
        rows = ["1. 문을 연다.", "2. 잠금쇠를 푼다.", "주의사항", "- 손을 넣지 않는다.", "3. 문을 닫는다."]
        steps, notes = analyze_sections([page(1, *rows)], FakeModel(has("잠금쇠", "schema")).client)
        self.assertEqual([(step["quote"], step["caution"]) for step in steps], [(rows[0], ""), (rows[4], "")])
        self.assertEqual(notes, [f"PDF 1쪽 2~4행: {LOST}"])

    def test_caution_blocks_in_a_row_are_kept_when_the_model_skips_their_step(self):
        rows = ["1. 덮개를 연다.", "2. 볼트를 조인다.", "주의사항", "- 손을 넣지 않는다.", "주의사항", "- 전원을 차단한다.", "3. 덮개를 닫는다."]
        model = FakeModel(steps=lambda data: [{"first": row["id"], "last": row["id"], "facts": None}
                                              for row in data["lines"] if row["id"] != 2])
        steps, notes = analyze_sections([page(1, *rows)], model.client)
        self.assertEqual([(step["quote"], step["caution"]) for step in steps], [
            (rows[0], ""), ("\n".join(rows[2:4]), rows[3]), ("\n".join(rows[4:6]), rows[5]), (rows[6], "")])
        self.assertEqual(notes, ["PDF 1쪽 2행: 번호가 있는 원문이 단계에서 누락됐습니다."])

    def test_number_after_a_lost_part_is_never_called_continuous(self):
        # 읽지 못한 쪽에서 번호가 다시 시작했을 수 있으므로, 우연히 이어져 보여도 확인하게 한다.
        sections = [page(1, "1. 문을 연다.", "2. 불을 켠다."), page(2, "3. 잠금쇠를 푼다."), page(3, "3. 문을 닫는다.", "4. 불을 끈다.")]
        steps, _ = analyze_sections(sections, FakeModel(has("잠금쇠", "schema")).client)
        self.assertEqual([(step["ordered"], step["issues"]) for step in steps],
                         [(True, []), (True, []), (False, [AFTER_UNREAD]), (True, [])])


class RecoveryCallTest(unittest.TestCase):
    """빠진 번호를 찾는 두 번째 호출만 실패한 경우."""
    ROWS = ["1. 문을 연다.", "2. 잠금쇠를 푼다.", "공구: 렌치", "3. 문을 닫는다."]

    def run_with(self, fail):
        def forgetful(data):  # 처음에는 2번을 빠뜨린다.
            rows = data["lines"]
            if len(rows) < 4:
                return [{"first": 2, "last": 3, "facts": None}]
            return [{"first": 1, "last": 1, "facts": None}, {"first": 4, "last": 4, "facts": None}]
        model = FakeModel(fail, forgetful)
        return model, analyze_sections([page(1, *self.ROWS)], model.client)

    def test_first_answer_is_kept_and_only_the_missing_rows_are_sent_again(self):
        model, (steps, notes) = self.run_with(lambda rows, count: "timeout" if count == 2 else None)
        self.assertEqual(model.sent, [self.ROWS, self.ROWS[1:3], self.ROWS[1:3]])
        self.assertEqual([step["quote"] for step in steps], [self.ROWS[0], "\n".join(self.ROWS[1:3]), self.ROWS[3]])
        self.assertEqual(notes, [])

    def test_missing_rows_are_named_when_they_keep_failing(self):
        for code in ("schema", "timeout"):
            with self.subTest(code=code):
                _, (steps, notes) = self.run_with(lambda rows, count: code if len(rows) < 4 else None)
                self.assertEqual([step["quote"] for step in steps], [self.ROWS[0], self.ROWS[3]])
                self.assertEqual(notes, [f"PDF 1쪽 2~3행: {LOST}"])

    def test_step_drawn_over_a_number_is_divided_without_a_second_call(self):
        rows = ["문을 연다.", "1. 잠금쇠를 푼다.", "공구: 렌치"]
        model = FakeModel(lambda sent, count: "schema" if len(sent) < 3 else None,
                          lambda data: [{"first": 1, "last": 3, "facts": None}])
        steps, notes = analyze_sections([page(1, *rows)], model.client)
        self.assertEqual([step["quote"] for step in steps], [rows[0], "\n".join(rows[1:])])
        self.assertEqual((notes, len(model.sent)), ([], 1))

    def test_step_drawn_under_the_missing_number_is_cut(self):
        rows = ["1. 문을 연다.", "2. 잠금쇠를 푼다.", "잠금쇠를 치운다."]
        model = FakeModel(lambda sent, count: "schema" if len(sent) < 3 else None,
                          lambda data: [{"first": 1, "last": 1, "facts": None}, {"first": 3, "last": 3, "facts": None}])
        steps, notes = analyze_sections([page(1, *rows)], model.client)
        self.assertEqual([step["quote"] for step in steps], [rows[0]])
        self.assertEqual(notes, [f"PDF 1쪽 2~3행: {LOST}"])

    def test_lost_connection_still_stops(self):
        with self.assertRaises(LocalModelError) as caught:
            self.run_with(lambda rows, count: "connection" if count == 2 else None)
        self.assertEqual(caught.exception.code, "connection")


class StopTest(unittest.TestCase):
<<<<<<< HEAD
    def stops(self, sections, fail, code, calls, kind=ValueError):
=======
    def stops(self, sections, fail, code, calls):
>>>>>>> 1365ca186f3b5abe861ecb04fe34c7d995c60272
        model = FakeModel(fail)
        with self.assertRaises(LocalModelError) as caught:
            analyze_sections(sections, model.client)
        self.assertEqual((caught.exception.code, len(model.sent)), (code, calls))
<<<<<<< HEAD
        # 서버가 부르는 함수에서는 이유를 적은 ValueError다. AI를 켜면 풀리는 실패는 서버가 기다리도록 ConnectionError다.
        with mock.patch.object(connect, "client", lambda: FakeModel(fail).client), self.assertRaises(kind) as shown:
=======
        # 서버가 부르는 함수에서는 지금처럼 이유를 적은 ValueError다.
        with mock.patch.object(connect, "client", lambda: FakeModel(fail).client), self.assertRaises(ValueError) as shown:
>>>>>>> 1365ca186f3b5abe861ecb04fe34c7d995c60272
            connect.make_steps(b"", sections, lambda text: None)
        return str(shown.exception)

    def test_useless_failures_stop_at_once(self):
<<<<<<< HEAD
        for code, kind, reason in (("connection", ConnectionError, "로컬 AI 서버 연결을 확인하세요."),
                                   ("http_404", ConnectionError, "로컬 모델 요청 실패 (HTTP 404). 모델과 서버 설정을 확인하세요."),
                                   ("http_401", ValueError, "모델에 연결하지 못했거나 시간이 초과됐습니다.")):
            with self.subTest(code=code):
                text = self.stops(simple(30), lambda rows, count: code if count >= 5 else None, code, 5, kind)
                self.assertEqual(text, reason)
=======
        for code in ("connection", "http_404", "http_401"):
            with self.subTest(code=code):
                text = self.stops(simple(30), lambda rows, count: code if count >= 5 else None, code, 5)
                self.assertEqual(text, "모델에 연결하지 못했거나 시간이 초과됐습니다.")
>>>>>>> 1365ca186f3b5abe861ecb04fe34c7d995c60272

    def test_three_silent_batches_stop(self):
        for code in ("timeout", "http_503"):
            with self.subTest(code=code):
                calls = 4 + manuals.STOP_AFTER_BATCHES * manuals.BATCH_SERVER_FAILURES
                text = self.stops(simple(30), lambda rows, count: code if count >= 5 else None, code, calls)
                self.assertEqual(text, "모델에 연결하지 못했거나 시간이 초과됐습니다.")

    def test_two_neighboring_pages_do_not_stop_the_document(self):
        fail = lambda rows, count: "timeout" if any(word in rows[0] for word in ("부품 3번", "부품 4번", "부품 6번")) else None
        steps, notes = analyze_sections(simple(10), FakeModel(fail).client)
        self.assertEqual((len(steps), [note[:7] for note in notes]), (7, ["PDF 3쪽 ", "PDF 4쪽 ", "PDF 6쪽 "]))

    def test_document_without_any_answer_ends_with_the_model_failure(self):
        text = self.stops(simple(4), lambda rows, count: "schema", "schema", 8)
        self.assertEqual(text, "모델 응답 형식이 올바르지 않습니다.")
        # 규칙만으로 찾은 주의사항이 남아도 작업을 하나도 읽지 못했으면 실패다.
        self.stops([*simple(2), page(3, "주의사항", "- 손을 넣지 않는다.")], lambda rows, count: "timeout", "timeout", 4)

    def test_model_that_never_answers_correctly_stops_early(self):
        limit = manuals.STOP_AFTER_FIRST_FAILURES
        for code in ("schema", "incomplete", "response"):
            with self.subTest(code=code):  # 쪽마다 작업이 하나라 묶음마다 두 번 부른다.
                self.stops(simple(160), lambda rows, count: code, code, limit * 2)
        # 공정표가 있어도 같다. 처음 난 실패를 돌려준다.
        self.stops([form(1), *simple(160)], lambda rows, count: "incomplete" if count == 1 else "schema", "incomplete", limit * 2)

    def test_failures_at_the_start_do_not_stop_a_readable_document(self):
        limit = manuals.STOP_AFTER_FIRST_FAILURES
        early = {f"{number}. 부품 {number}번을 상자에 넣는다." for number in range(1, limit)}
        steps, notes = analyze_sections(simple(30), FakeModel(lambda rows, count: "schema" if rows[0] in early else None).client)
        self.assertEqual((len(steps), len(notes)), (31 - limit, limit - 1))
        # 한 묶음이라도 읽었으면 뒤에서 더 많이 실패해도 멈추지 않는다.
        model = FakeModel(lambda rows, count: "schema" if count > 1 else None)
        steps, notes = analyze_sections(simple(30), model.client)
        self.assertEqual((len(steps), len(notes), len(model.sent)), (1, 29, 59))

    def test_no_steps_and_a_failure_is_a_model_failure(self):
        model = FakeModel(has("부품 2번", "schema"), lambda data: [])
        with self.assertRaises(LocalModelError) as caught:
            analyze_sections(simple(2), model.client)
        self.assertEqual(caught.exception.code, "schema")

    def test_process_sheets_are_kept_when_the_only_batch_fails(self):
        steps, notes = analyze_sections([form(1), page(2, "1. 문을 연다.")], FakeModel(lambda rows, count: "schema").client)
        self.assertEqual((len(steps), notes, steps[0]["issues"]), (1, [f"PDF 2쪽 1행: {LOST}"], [BEFORE_UNREAD]))


if __name__ == "__main__":
    unittest.main()

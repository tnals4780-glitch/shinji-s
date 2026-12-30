"""ai/manuals.py 시험. 임시 PostgreSQL과 합성 PDF만 쓴다. 실행: python -m unittest discover -s tests"""
import base64
import contextlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest import mock

import httpx

from ai import manuals, rag
from ai.llm.local import OllamaClient
from ai.manuals import ManualError, analyze_manual, ask_manual, get_manual
from pdf_maker import write_pdf as make_pdf

try:
    import psycopg
    from pg_temp import TempPostgres, find_bin
except ModuleNotFoundError as error:
    if error.name != "psycopg":
        raise
    raise unittest.SkipTest("psycopg가 없습니다. ai 폴더에서 설치하세요: "
                            "python -m pip install -r requirements.txt -r ../database/requirements.txt") from None

# A와 B는 같은 소유자, C는 다른 소유자의 문서다.
DOC_A = [
    ["1. 전원을 끄고 전면 덮개를 연다.", "부품: 전면 덮개", "2. M8 볼트를 체결 토크 12.5 N·m로 조인다.",
     "3. 냉각팬 전원선을 분리한다.", "주의: 냉각팬 날개가 멈춘 뒤 분리한다."],
    ["4. 접지선을 단자에 연결한다.", "공구: 십자 드라이버", "5. 냉각팬을 다시 고정한다.",
     "주의: 냉각팬 날개를 손으로 돌리지 않는다."],
    ["6. 전면 덮개를 닫고 표시등을 확인한다."],
]
DOC_B = [
    ["1. 유압 펌프의 압력을 뺀다.", "주의: 유압 펌프 호스에 얼굴을 가까이하지 않는다."],
    ["2. 여과기를 새것으로 교환한다.", "3. 작동유를 45 kg 채운다."],
]
DOC_C = [["1. 용접 지그에 시편을 올린다.", "2. 보호면을 쓰고 용접한다."], ["3. 비드 폭 7 mm를 잰다."]]

SERVER = None


def setUpModule():
    global SERVER
    bin_dir = find_bin()
    if bin_dir is None:
        raise unittest.SkipTest("PostgreSQL 서버 도구가 없습니다. WISYNC_TEST_PG_BIN을 지정하세요.")
    SERVER = TempPostgres(bin_dir)
    unittest.addModuleCleanup(SERVER.stop)
    SERVER.start()


class FakeModel:
    """Ollama 자리에 넣는 가짜 응답기. 실제 OllamaClient를 거치므로 보낸 내용이 그대로 기록된다."""

    def __init__(self, pick=None, reply=None, steps=None, image_lines=None, review=None):
        self.steps = steps  # 받은 행으로 단계 목록을 만드는 함수(기본: 번호마다 한 단계)
        self.pick = pick or (lambda evidence: list(evidence)[:6])
        self.reply = reply  # 정해 둔 HTTP 응답(오류 시험)
        self.requests = []
        self.image_lines = image_lines or {}
        self.review = review
        self.images = []
        self.client = OllamaClient(transport=httpx.MockTransport(self._handle))

    def _handle(self, request):
        # 모델을 부르는 동안에는 열린 DB 연결도, 서버에 남은 트랜잭션도 없어야 한다.
        assert SERVER.app_transactions() == 0, "모델 호출 중 트랜잭션이 열려 있음"
        assert SERVER.open_connections() == 0, "모델 호출 중 DB 연결이 열려 있음"
        body = json.loads(request.content)
        data = json.loads(body["messages"][1]["content"])
        self.requests.append(data)
        if self.reply:
            return self.reply
        if images := body["messages"][1].get("images"):
            self.images.append((data, base64.b64decode(images[0], validate=True)))
            result = {"lines": self.image_lines[data["page"]]}
        elif "pairs" in data:
            result = self.review(data["pairs"]) if self.review else {"conflicts": [], "references": []}
        elif "lines" in data:
            ids, starts = [row["id"] for row in data["lines"]], data["numbered_line_ids"]
            ends = [ids[ids.index(start) - 1] for start in starts[1:]] + ids[-1:]
            result = {"steps": [{"first": first, "last": last, "facts": None} for first, last in zip(starts, ends)]}
            if self.steps:
                result = {"steps": self.steps(data)}
        else:
            result = {"evidence_ids": [int(key) for key in self.pick(data["evidence"])]}
        return httpx.Response(200, json={"done": True, "done_reason": "stop", "message": {
            "role": "assistant", "content": json.dumps(result, ensure_ascii=False)}})


class ManualCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="wisync-files-")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve() / "root"
        self.root.mkdir()
        self.addCleanup(self.sql, "TRUNCATE wisync.manuals, wisync.user_accounts, wisync.employees CASCADE")
        department = self.sql("""INSERT INTO wisync.departments(code, name) VALUES ('T1', '가짜 부서')
            ON CONFLICT (code) DO UPDATE SET name = excluded.name RETURNING department_id""")["department_id"]
        self.owner, self.other, self.blocked = (self.account(department, number) for number in ("001", "002", "003"))
        self.admin = self.sql("""INSERT INTO wisync.user_accounts(admin_login_id, role_code, password_hash)
            VALUES ('fake-admin', 'server_admin', '$argon2id$fake') RETURNING account_id""")["account_id"]
        self.model = FakeModel()

    def sql(self, sql, *params):
        with SERVER.connect("wisync_owner") as db:
            cursor = db.execute(sql, params)
            return cursor.fetchone() if cursor.description else None

    def account(self, department, number):
        employee = self.sql("""INSERT INTO wisync.employees(employee_number, name, department_id)
            VALUES (%s, '가짜 사원', %s) RETURNING employee_id""", number, department)["employee_id"]
        return self.sql("""INSERT INTO wisync.user_accounts(employee_id, password_hash)
            VALUES (%s, '$argon2id$fake') RETURNING account_id""", employee)["account_id"]

    def block(self, account):
        self.sql("UPDATE wisync.user_accounts SET status = 'disabled' WHERE account_id = %s RETURNING 1", account)

    def rows(self):
        return self.sql("SELECT count(*) AS n FROM wisync.manuals")["n"]

    def analyze(self, name="a.pdf", pages=DOC_A, account=None, client=None, **options):
        path = f"manuals/{name}"
        if pages is not None:
            make_pdf(self.root / path, pages)
        return analyze_manual(SERVER.connect, client or self.model.client, self.root, **{
            "account_id": account or self.owner, "source_path": path, "title": "가짜 작업지침서",
            "version_label": "Rev.1", **options})

    def ask(self, manual_id, question, account=None, client=None):
        return ask_manual(SERVER.connect, client or self.model.client, self.root,
                          account_id=account or self.owner, manual_id=manual_id, question=question)

    def fails(self, code, function, *args, detail=None, **kwargs):
        with self.assertRaises(ManualError) as caught:
            function(*args, **kwargs)
        self.assertEqual(caught.exception.code, code)
        if detail:
            self.assertEqual(caught.exception.detail, detail)
        return caught.exception


class SaveAndReadTest(ManualCase):
    def test_app_role_is_not_superuser(self):
        with SERVER.connect() as db:
            row = db.execute("""SELECT current_user::text AS name, rolsuper AS super
                                FROM pg_roles WHERE rolname = current_user""").fetchone()
        self.assertEqual(row, {"name": "wisync_app", "super": False})

    def test_analysis_is_saved_and_read_back(self):
        saved = self.analyze(revision_date="2026-12-01")
        again = get_manual(SERVER.connect, account_id=self.owner, manual_id=saved.manual_id)
        self.assertEqual(again, saved)
        self.assertEqual((again.outline, again.source_path), (saved.outline, "manuals/a.pdf"))
        self.assertEqual([(step["locator"], step["quote"]) for step in saved.outline], [
            ("PDF 1쪽", "\n".join(DOC_A[0][:2])), ("PDF 1쪽", DOC_A[0][2]), ("PDF 1쪽", "\n".join(DOC_A[0][3:])),
            ("PDF 2쪽", "\n".join(DOC_A[1][:2])), ("PDF 2쪽", "\n".join(DOC_A[1][2:])), ("PDF 3쪽", DOC_A[2][0])])
        self.assertEqual(saved.outline[1], {
            "title": "M8 볼트를 체결 토크 12.5 N·m로 조인다.", "part": "", "tool": "", "spec": "M8",
            "condition": "", "direction": "", "caution": "", "locator": "PDF 1쪽", "quote": DOC_A[0][2],
            "detail": DOC_A[0][2], "ordered": True, "issues": []})
        row = self.sql("""SELECT owner_account_id, title, version_label, revision_date::text AS revision_date,
                                 source_filename, status FROM wisync.manuals""")
        self.assertEqual(row, {"owner_account_id": self.owner, "title": "가짜 작업지침서", "version_label": "Rev.1",
                               "revision_date": "2026-12-01", "source_filename": "a.pdf", "status": "draft"})

    def test_revision_date_may_be_date_or_empty(self):
        for name, value, saved in (("d.pdf", date(2026, 12, 1), "2026-12-01"), ("n.pdf", None, None)):
            manual = self.analyze(name, revision_date=value)
            self.assertEqual(self.sql("SELECT revision_date::text AS d FROM wisync.manuals WHERE manual_id = %s",
                                      manual.manual_id)["d"], saved)

    def test_any_json_outline_survives(self):
        outline = [{"title": "한글 \"따옴표\" \\ 100%s 🔧", "목록": [[1, [2.5, -3]], [], {"값": None}], "수": 12.50,
                    "큰수": 9007199254740993, "없음": None, "참": True, "줄": "첫째\n둘째"}]
        with mock.patch.object(manuals, "analyze_sections", return_value=(outline, [])):
            saved = self.analyze()
        again = get_manual(SERVER.connect, account_id=self.owner, manual_id=saved.manual_id)
        self.assertEqual(again.outline, outline)
        self.assertEqual(json.dumps(again.outline[0]["큰수"]), "9007199254740993")

    def test_values_not_in_source_are_dropped(self):
        steps = {"steps": [
            {"first": 1, "last": 2, "facts": {"title": "지어낸 제목", "part": "전면 덮개", "spec": "99 N·m"}},
            {"first": 2, "last": 3, "facts": None}, {"first": 4, "last": 90, "facts": None}]}
        model = FakeModel(reply=httpx.Response(200, json={
            "done": True, "message": {"content": json.dumps(steps, ensure_ascii=False)}}))
        saved = self.analyze(pages=[["1. 전원을 끄고 연다.", "부품: 전면 덮개"]], client=model.client)
        self.assertEqual(len(saved.outline), 1)
        self.assertEqual((saved.outline[0]["title"], saved.outline[0]["part"], saved.outline[0]["spec"]),
                         ("전원을 끄고 연다.", "전면 덮개", ""))
        self.assertEqual(saved.outline[0]["issues"], ["규격 항목의 근거가 없어 값을 제외했습니다."])
        self.assertTrue(any("행 범위" in text for text in saved.warnings))

    def test_long_page_is_split_without_losing_line_numbers(self):
        pages = [[f"{number}. 부품 {number}번을 상자에 넣는다." for number in range(1, 31)]]
        saved = self.analyze(pages=pages)
        self.assertEqual([len(request["lines"]) for request in self.model.requests], [16, 14])
        self.assertEqual([row["id"] for request in self.model.requests for row in request["lines"]], list(range(1, 31)))
        self.assertEqual([(step["locator"], step["quote"]) for step in saved.outline],
                         [("PDF 1쪽", line) for line in pages[0]])

    def test_same_source_cannot_be_registered_twice(self):
        self.analyze()
        calls = len(self.model.requests)
        for account in (self.owner, self.other):
            self.fails("source_in_use", self.analyze, pages=None, account=account)
        self.assertEqual((self.rows(), len(self.model.requests)), (1, calls))

    def test_source_registered_during_analysis(self):
        real = manuals.analyze_sections

        def race(*args):
            with mock.patch.object(manuals, "analyze_sections", real):
                self.analyze()
            return real(*args)
        with mock.patch.object(manuals, "analyze_sections", race):
            self.fails("source_in_use", self.analyze)
        self.assertEqual(self.rows(), 1)

    def test_bad_input_is_rejected_before_the_model(self):
        for options in ({"title": " "}, {"title": "가" * 201}, {"version_label": ""}, {"source_filename": "가" * 256},
                        *({"revision_date": value} for value in (
                            "2026-13-40", "2026-02-30", "20261201", "2026-W49-2", "2026-12-01 ", "", 20261201,
                            datetime(2026, 12, 1)))):
            with self.subTest(options=options), self.assertRaises(ValueError):
                self.analyze(**options)
        self.assertEqual((self.rows(), self.model.requests), (0, []))


class AskTest(ManualCase):
    def test_answer_and_page(self):
        manual = self.analyze()
        answer = self.ask(manual.manual_id, "M8 볼트 체결 토크는?")
        self.assertEqual((answer.status, answer.answer, answer.pages), ("answered", DOC_A[0][2], [1]))

    def test_answer_from_two_pages(self):
        manual = self.analyze()
        answer = self.ask(manual.manual_id, "냉각팬 주의사항은?")
        self.assertEqual((answer.status, answer.pages), ("answered", [1, 2]))
        self.assertIn(DOC_A[0][4], answer.answer)
        self.assertIn(DOC_A[1][3], answer.answer)

    def test_pages_come_from_selected_evidence_only(self):
        manual = self.analyze()
        self.model.pick = lambda evidence: [key for key, row in evidence.items() if "2쪽" in row["locator"]]
        self.assertEqual(self.ask(manual.manual_id, "냉각팬 주의사항은?").pages, [2])

    def test_order_question_uses_saved_outline(self):
        manual = self.analyze()
        calls = len(self.model.requests)
        answer = self.ask(manual.manual_id, "작업 순서 알려줘")
        self.assertEqual((answer.pages, len(answer.citations), len(self.model.requests)), ([1, 2, 3], 6, calls))

    def test_more_than_eight_batches_are_all_read(self):
        manual = self.analyze(pages=[[f"{page * 20 + row}. 밸브 {page * 20 + row}번을 잠근다." for row in range(1, 21)]
                                     for page in range(3)])
        calls = len(self.model.requests)
        answer = self.ask(manual.manual_id, "밸브 알려줘")
        self.assertEqual((len(answer.citations), len(self.model.requests) - calls), (60, 10))

    def test_no_evidence_does_not_call_model(self):
        manual = self.analyze()
        calls = len(self.model.requests)
        answer = self.ask(manual.manual_id, "도장 부스 온도는?")
        self.assertEqual((answer.status, answer.answer, answer.pages), ("no_evidence", "", []))
        self.assertEqual(len(self.model.requests), calls)

    def test_model_may_reject_all_evidence(self):
        manual = self.analyze()
        self.model.pick = lambda evidence: []
        self.assertEqual(self.ask(manual.manual_id, "M8 볼트 체결 토크는?").status, "no_evidence")

    def test_question_length(self):
        manual = self.analyze()
        for question in ("", "  ", "가" * 401, "토크 \ud800"):
            self.fails("invalid_question", self.ask, manual.manual_id, question)

    def test_documents_do_not_mix(self):
        ids = {"A": self.analyze("a.pdf", DOC_A).manual_id, "B": self.analyze("b.pdf", DOC_B).manual_id,
               "C": self.analyze("c.pdf", DOC_C, account=self.other).manual_id}
        docs = {"A": DOC_A, "B": DOC_B, "C": DOC_C}
        owners = {"A": self.owner, "B": self.owner, "C": self.other}
        questions = {"A": ["M8 볼트 체결 토크는?", "냉각팬 주의사항은?"],
                     "B": ["유압 펌프 주의사항은?", "작동유 수치는?"], "C": ["비드 폭 수치는?", "용접 방법은?"]}
        for name, manual_id in ids.items():
            allowed = {line for page in docs[name] for line in page}
            for source, texts in questions.items():
                for question in texts:
                    with self.subTest(document=name, question=question):
                        self.model.requests.clear()
                        answer = self.ask(manual_id, question, account=owners[name])
                        self.assertEqual(answer.status, "answered" if source == name else "no_evidence")
                        if source != name:
                            self.assertEqual(self.model.requests, [])
                        self.only_from(allowed)
            # 어느 문서에나 있는 낱말로 물어 모델이 불리는 경우도 본다.
            self.model.requests.clear()
            self.ask(manual_id, "주의사항과 조건은?", account=owners[name])
            self.assertEqual(bool(self.model.requests), name != "C")  # C에는 주의 문장이 없다
            found = self.ask(manual_id, "주의할 점은?", account=owners[name]).citations  # 주의사항 전체는 모델 없이 답한다
            cautions = [line for page in docs[name] for line in page if line.startswith("주의")]
            self.assertEqual([item["quote"] for item in found], cautions)
            self.assertEqual([(item["detail"], item["caution"]) for item in found], [("", line) for line in cautions])
            self.ask(manual_id, "작업 순서 알려줘", account=owners[name])
            self.only_from(allowed)

    def only_from(self, allowed):
        """모델이 받은 인용문은 모두 이 문서의 행이어야 하고, 질문 말고 다른 글은 없어야 한다."""
        for request in self.model.requests:
            self.assertEqual(set(request), {"question", "evidence"})
            for record in request["evidence"].values():
                self.assertLessEqual(set(record), {"locator", "quote", "header", "context"})
                for item in [record, *record.get("context", []), *filter(None, [record.get("header")])]:
                    self.assertRegex(item["locator"], r"^PDF \d+쪽 [\d-]+행$")
                    self.assertLessEqual(set(item["quote"].split("\n")), allowed)


class AccessTest(ManualCase):
    def test_all_denied_requests_look_the_same(self):
        mine = self.analyze().manual_id
        blocked = self.analyze("blocked.pdf", DOC_B, account=self.blocked).manual_id
        self.block(self.blocked)
        self.model.requests.clear()
        seen = set()
        for account, manual_id in ((self.other, mine), (self.admin, mine), (self.blocked, mine),
                                   (self.blocked, blocked), (999_999, mine), (self.owner, 999_999),
                                   (self.owner, 0), (self.owner, 2 ** 70), (self.owner, "1 OR 1=1"), (True, mine)):
            for call in (lambda: get_manual(SERVER.connect, account_id=account, manual_id=manual_id),
                         lambda: self.ask(manual_id, "M8 볼트 체결 토크는?", account=account),
                         lambda: self.ask(manual_id, "", account=account)):
                error = self.fails("not_found", call)
                seen.add((str(error), error.code, error.detail, error.__cause__))
        self.assertEqual(len(seen), 1)
        self.assertEqual(self.model.requests, [])

    def test_blocked_account_cannot_analyze(self):
        self.block(self.blocked)
        for account in (self.blocked, 999_999):
            self.fails("not_found", self.analyze, account=account)
        self.assertEqual((self.rows(), self.model.requests), (0, []))

    def test_account_blocked_during_analysis_saves_nothing(self):
        real = manuals.analyze_sections

        def block_first(*args):
            self.block(self.owner)
            return real(*args)
        with mock.patch.object(manuals, "analyze_sections", side_effect=block_first):
            self.fails("not_found", self.analyze)
        self.assertEqual(self.rows(), 0)


class FailureTest(ManualCase):
    def both(self, code, detail, client):
        """분석과 질의가 같은 오류로 끝나고, 실패한 분석은 행을 남기지 않는다."""
        manual = self.analyze()
        self.fails(code, self.analyze, "fail.pdf", client=client, detail=detail)
        self.assertEqual(self.rows(), 1)
        self.fails(code, self.ask, manual.manual_id, "M8 볼트 체결 토크는?", client=client, detail=detail)

    def test_closed_port(self):
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        self.both("model_unavailable", "connection", OllamaClient(port=port, timeout=5))

    def test_timeout(self):
        with socket.socket() as silent:
            silent.bind(("127.0.0.1", 0))
            silent.listen()
            self.both("model_unavailable", "timeout", OllamaClient(port=silent.getsockname()[1], timeout=0.3))

    def test_http_500(self):
        self.both("model_unavailable", "http_500", FakeModel(reply=httpx.Response(500)).client)

    def test_broken_json(self):
        reply = httpx.Response(200, json={"done": True, "message": {"content": '{"steps": [{"first": 1'}})
        self.both("model_response", "schema", FakeModel(reply=reply).client)

    def test_broken_server_body(self):
        self.both("model_response", "response", FakeModel(reply=httpx.Response(200, text="not json")).client)

    def test_unreadable_part_is_saved_for_review(self):
        real = self.model._handle
        broken = httpx.Response(200, json={"done": True, "message": {"content": "{"}})
        client = OllamaClient(transport=httpx.MockTransport(
            lambda request: broken if "접지선" in request.content.decode() else real(request)))
        saved = self.analyze(client=client)
        self.assertEqual(saved.warnings, ["PDF 2쪽 1~2행: AI가 읽지 못했습니다. 이 부분의 작업과 주의사항이 빠져 있으니 원문을 보고 추가하세요."])
        self.assertEqual([step["quote"].splitlines()[0] for step in saved.outline],
                         [DOC_A[0][0], DOC_A[0][2], DOC_A[0][3], DOC_A[1][2], DOC_A[2][0]])
        row = self.sql("SELECT status, error_message FROM wisync.manuals")
        self.assertEqual(row, {"status": "needs_review", "error_message": saved.warnings[0]})

    def test_unknown_evidence_number_is_not_no_evidence(self):
        manual = self.analyze()
        self.model.pick = lambda evidence: [99]
        self.fails("model_response", self.ask, manual.manual_id, "M8 볼트 체결 토크는?", detail="response")

    def test_missing_source_file(self):
        self.fails("source_missing", self.analyze, "none.pdf", pages=None)
        manual = self.analyze()
        (self.root / "manuals/a.pdf").unlink()
        self.fails("source_missing", self.ask, manual.manual_id, "M8 볼트 체결 토크는?")
        self.assertEqual(self.rows(), 1)

    def test_path_outside_root(self):
        make_pdf(self.root.parent / "outside.pdf", DOC_A)
        for path in ("../outside.pdf", "manuals/../../outside.pdf", "..\\outside.pdf", "/outside.pdf", "\\outside.pdf",
                     str(self.root.parent / "outside.pdf"), "C:outside.pdf", "//host/share/a.pdf", "a.pdf:x", "",
                     ".", "a\0.pdf", "a/" * 600 + "a.pdf"):
            with self.subTest(path=path):
                self.fails("source_path", self.analyze, pages=None, source_path=path, source_filename="a.pdf")
        self.assertEqual((self.rows(), self.model.requests), (0, []))

    def test_link_outside_root(self):
        manual = self.analyze()
        outside = self.root.parent / "outside"
        shutil.move(self.root / "manuals", outside)
        self.link(self.root / "manuals", outside)
        self.fails("source_path", self.ask, manual.manual_id, "M8 볼트 체결 토크는?")
        self.sql("DELETE FROM wisync.manuals RETURNING 1")
        self.fails("source_path", self.analyze, pages=None)

    def link(self, path, target):
        if sys.platform != "win32":
            path.symlink_to(target, target_is_directory=True)
        else:  # 정션은 관리자 권한 없이 만들 수 있다.
            subprocess.run(["cmd", "/c", "mklink", "/J", str(path), str(target)], check=True,
                           stdout=subprocess.DEVNULL)
            self.addCleanup(os.rmdir, path)

    def test_unreadable_or_empty_pdf_saves_nothing(self):
        (self.root / "manuals").mkdir()
        (self.root / "manuals/broken.pdf").write_bytes(b"not a pdf")
        self.fails("unreadable", self.analyze, "broken.pdf", pages=None)
        self.fails("unreadable", self.analyze, "blank.pdf", [[], []], detail="no_text")
        self.assertEqual(self.model.requests, [])
        self.fails("no_steps", self.analyze, "cover.pdf", [["가짜 작업지침서"]])
        self.assertEqual(self.rows(), 0)


FIELDS = ("part", "tool", "spec", "condition", "direction", "caution")
# 확인할 항목이 여러 가지 나오는 문서. 화면의 HTML 처리도 보도록 특수문자를 넣었다.
DOC_R = [
    ["1. 전원을 끄고 \"주\" 덮개를 <천천히> 연다.", "주의: 장갑 & 보안경을 쓴다.", "3. M8 볼트를 체결 토크 12.5 N·m로 조인다.",
     "표시등을 확인한다."],
    ["4. 접지선을 단자에 연결한다."],
]


def facts(**values):
    return {name: values.get(name, "") for name in ("title", *FIELDS)}


def steps_r(data):
    """DOC_R에 대한 응답: 지어낸 제목과 규격, 번호 없는 단계."""
    if len(data["lines"]) == 1:
        return [{"first": 1, "last": 1, "facts": None}]
    return [{"first": 1, "last": 2, "facts": facts(title="지어낸 제목", spec="99 mm")},
            {"first": 3, "last": 3, "facts": facts(spec="12.5 N·m")}, {"first": 4, "last": 4, "facts": None}]


ISSUES_R = [["규격 항목의 근거가 없어 값을 제외했습니다."], ["단계 번호가 연속적이지 않습니다."],
            ["작업 순서가 명확한지 확인하세요."], []]


def old_format(outline):
    """지난 패치의 형식: detail·issues·ordered 없음, 행 번호가 붙은 위치, 없는 값은 null."""
    return [{**{name: step[name] or None for name in FIELDS}, "title": step["title"], "quote": step["quote"],
             "locator": f"{step['locator']} 1행"} for step in outline]


class FormCase(ManualCase):
    def check_steps(self, outline):
        self.assertTrue(outline)
        for step in outline:
            self.assertEqual(set(step), {"title", "detail", "locator", "quote", "ordered", "issues", *FIELDS})
            for name, low, high in (("title", 1, 180), ("detail", 0 if step["caution"] else 1, 1600), ("quote", 1, 16000),
                                    *((name, 0, 4000 if name == "caution" else 300) for name in FIELDS)):
                self.assertIs(type(step[name]), str, name)
                self.assertTrue(low <= len(step[name]) <= high, name)
            # 제목·내용·주의사항은 모두 원문 글자 그대로이고, 주의사항은 내용에 섞이지 않는다.
            for line in [step["title"], *step["detail"].splitlines(), *step["caution"].splitlines()]:
                self.assertIn(line, step["quote"])
            self.assertFalse(step["caution"] and step["caution"] in step["detail"])
            self.assertRegex(step["locator"], r"\APDF [1-9][0-9]*쪽\Z")
            self.assertIs(type(step["ordered"]), bool)
            self.assertIs(type(step["issues"]), list)
            self.assertTrue(all(type(issue) is str and issue.strip() for issue in step["issues"]))
            self.assertTrue(len(set(step["issues"])) == len(step["issues"]) <= 16)

    def read(self, saved):
        again = get_manual(SERVER.connect, account_id=self.owner, manual_id=saved.manual_id)
        self.assertEqual(again, saved)
        return again

    def stored(self, saved):
        row = self.sql("SELECT status, error_message FROM wisync.manuals WHERE manual_id = %s", saved.manual_id)
        return row["status"], row["error_message"]


class FormatTest(FormCase):
    def test_every_saved_step_follows_the_screen_format(self):
        for name, pages, steps in (("a.pdf", DOC_A, None), ("b.pdf", DOC_B, None), ("r.pdf", DOC_R, steps_r)):
            saved = self.read(self.analyze(name, pages, client=FakeModel(steps=steps).client))
            self.check_steps(saved.outline)

    def test_old_format_fails_the_same_check(self):
        outline = self.analyze().outline
        self.check_steps(outline)
        broken = {"지난 형식": old_format(outline), "detail 없음": [{k: v for k, v in s.items() if k != "detail"} for s in outline],
                  "issues 없음": [{k: v for k, v in s.items() if k != "issues"} for s in outline],
                  "행 번호": [{**s, "locator": s["locator"] + " 1행"} for s in outline],
                  "null": [{**s, "spec": None} for s in outline]}
        for name, steps in broken.items():
            with self.subTest(name), self.assertRaises(AssertionError):
                self.check_steps(steps)

    def test_clean_document_has_no_warning(self):
        for name, pages in (("a.pdf", DOC_A), ("cover.pdf", [["가짜 작업지침서", "문서 번호 A-1"], *DOC_A])):
            saved = self.read(self.analyze(name, pages))
            self.assertEqual((saved.status, saved.warnings, self.stored(saved)), ("draft", [], ("draft", None)))
            self.assertEqual([(step["issues"], step["ordered"]) for step in saved.outline], [([], True)] * 6)

    def test_long_clean_page_is_not_cut_inside_a_step(self):
        page = [line for n in range(1, 13) for line in (f"{n}. 부품 {n}번을 넣는다.", f"부품: 상자 {n}")]
        saved = self.read(self.analyze(pages=[page]))
        self.assertEqual((len(saved.outline), saved.status, saved.warnings), (12, "draft", []))
        self.assertTrue(all(step["quote"].count("\n") == 1 for step in saved.outline))

    def test_issues_name_only_real_problems(self):
        saved = self.read(self.analyze(pages=DOC_R, client=FakeModel(steps=steps_r).client))
        self.assertEqual([step["issues"] for step in saved.outline], ISSUES_R)
        self.assertEqual([step["ordered"] for step in saved.outline], [True, False, False, True])
        self.assertEqual([step["spec"] for step in saved.outline], ["", "M8", "", ""])  # 토크는 규격이 아니다.
        self.assertEqual(saved.outline[0]["title"], "전원을 끄고 \"주\" 덮개를 <천천히> 연다.")
        self.assertEqual((saved.status, saved.warnings, self.stored(saved)), ("needs_review", [], ("needs_review", None)))

    def test_part_of_a_number_is_not_evidence(self):
        model = FakeModel(steps=lambda data: [{"first": 1, "last": 1, "facts": facts(spec="2.5 N·m", part="M8")}])
        step = self.analyze(pages=[["1. M80 볼트를 12.5 N·m로 조인다."]], client=model.client).outline[0]
        self.assertEqual((step["spec"], step["part"]), ("M80", ""))
        self.assertEqual(step["issues"], ["부품 항목의 근거가 없어 값을 제외했습니다."])

    def test_long_values_are_not_cut_silently(self):
        line, caution = "1. " + "가나다라마바사 " * 50 + "조인다.", "주의: " + "아자차카타파하 " * 65 + "만지지 않는다."
        model = FakeModel(steps=lambda data: [{"first": 1, "last": 2, "facts": facts(spec=line[3:], caution="요약한 주의")}])
        saved = self.read(self.analyze(pages=[[line, caution]], client=model.client))
        self.check_steps(saved.outline)
        step = saved.outline[0]
        self.assertGreater(len(caution), 500)
        self.assertEqual((step["detail"], step["spec"], step["caution"]), (line, "", caution))
        self.assertTrue(line[3:].startswith(step["title"]))
        self.assertEqual(step["issues"], ["단계 제목이 180자를 넘어 줄였습니다. 원문을 확인하세요.",
                                          "규격 항목이 300자를 넘어 비어 있습니다. 원문을 확인하세요."])

    def test_omitted_interval_is_saved_and_searchable(self):
        model = FakeModel(steps=lambda data: [{"first": n, "last": n, "facts": None}
                                              for n in data["numbered_line_ids"]])
        page = ["1. 필터를 청소한다.", "주기: 2주마다 1회", "2. 덮개를 닫는다."]
        saved = self.read(self.analyze(pages=[page], client=model.client))
        self.assertEqual(saved.status, "draft")
        self.assertEqual(saved.outline[0]["condition"], page[1])
        for key in ("detail", "quote"):
            self.assertEqual([step[key] for step in saved.outline], ["\n".join(page[:2]), page[2]])
        result = rag.search(SERVER.connect, account_id=self.owner, manual_id=saved.manual_id,
                            question="필터 청소 주기는?")
        self.assertEqual([source["detail"] for source in result.sources], ["\n".join(page[:2])])

    def test_interval_preserves_existing_spec_and_condition(self):
        page = ["1. 필터를 교체한다.", "규격: M8", "조건: 정지 시", "교체 주기：매월"]
        model = FakeModel(steps=lambda _: [{"first": 1, "last": 4,
                                            "facts": {"spec": "M8", "condition": "정지 시"}}])
        saved = self.read(self.analyze(pages=[page], client=model.client))
        step = saved.outline[0]
        self.assertEqual((step["spec"], step["condition"], step["detail"]), ("M8", "정지 시", "\n".join(page)))
        self.assertEqual(saved.status, "needs_review")
        self.assertIn("주기", step["issues"][0])

    def test_unassigned_rows_require_review(self):
        model = FakeModel(steps=lambda _: [{"first": 2, "last": 2, "facts": None}])
        page = ["점검 주기：매월", "1. 필터를 청소한다.", "교환 기준: 누적 500시간"]
        saved = self.read(self.analyze(pages=[page], client=model.client))
        self.assertEqual(saved.outline[0]["detail"], page[1])
        self.assertEqual([note.split(":")[0] for note in saved.warnings], ["PDF 1쪽 1행", "PDF 1쪽 3행"])
        self.assertEqual(self.stored(saved), ("needs_review", "\n".join(saved.warnings)))

    def test_review_search_uses_only_current_pdf_and_compatible_conditions(self):
        self.analyze("other.pdf", pages=[["1. 전면 단자 볼트를 조인다.", "토크: 999 N·m"]])
        pages = [
            ["1. 전면 단자 볼트를 조인다.", "토크: 10 N·m", "조건: 정지 시"],
            ["2. 전면 단자 볼트를 조인다.", "토크: 12 N·m", "조건: 정지 시"],
            ["3. 전면 단자 볼트를 조인다.", "토크: 18 N·m", "조건: 운전 시"],
            ["4. 측면 단자 볼트를 조인다.", "토크: 20 N·m", "조건: 정지 시"],
        ]
        model = FakeModel(review=lambda pairs: {"conflicts": [1, 91], "references": []})
        saved = self.read(self.analyze(pages=pages, client=model.client))
        requests = [request["pairs"] for request in model.requests if "pairs" in request]
        self.assertEqual([len(pairs) for pairs in requests], [1])
        self.assertNotIn("999", str(requests))
        self.assertEqual(saved.status, "needs_review")
        issues = [issue for step in saved.outline for issue in step["issues"]]
        self.assertEqual(issues, ["AI 검수: 값이 다름 · 토크 · PDF 1쪽 2행 「10 N·m」 ↔ PDF 2쪽 2행 「12 N·m」"])
        self.assertEqual([step["quote"] for step in saved.outline], ["\n".join(rows) for rows in pages])

    def test_review_blank_is_not_filled_from_another_page(self):
        model = FakeModel(review=lambda pairs: {"conflicts": [1], "references": [1, 34]})
        pages = [["1. 단자 볼트를 체결한다.", "규격:"], ["2. 단자 볼트를 체결한다.", "규격: M8"]]
        saved = self.read(self.analyze(pages=pages, client=model.client))
        step = saved.outline[0]
        self.assertEqual(step["issues"], ["AI 검수: 값이 없음 · 규격 · PDF 1쪽 2행 · 참고 PDF 2쪽 2행 「M8」"])
        self.assertEqual((step["spec"], step["detail"], step["quote"]), ("", "\n".join(pages[0]), "\n".join(pages[0])))

    def test_review_table_blanks_and_units_use_real_cells(self):
        section = {"locator": "PDF 4쪽 1번 표", "text": (
            "번호 | 작업명 | 규격 | 토크(N·m) | 비고\n"
            "1 | 덮개 조립 |  | 12 | \n"
            "2 | 후면 고정 |  |  | \n"
            "3 | 측면 고정 | 해당 없음 | 0 | "),
            "merged_cells": [[3, 3]]}
        steps, warnings = manuals.analyze_sections([section], self.model.client)
        self.assertEqual(warnings, [])
        self.assertEqual([step["issues"] for step in steps], [
            ["AI 검수: 값이 없음 · 규격 · PDF 4쪽 1번 표 2행"],
            ["AI 검수: 값이 없음 · 토크 · PDF 4쪽 1번 표 3행"], []])
        self.assertEqual(steps[0]["quote"], section["text"].splitlines()[1])
        self.assertEqual([step["spec"] for step in steps], ["", "", ""])

    def test_review_retrieves_the_matching_table_row_and_keeps_columns(self):
        sections = [{"locator": "PDF 1쪽", "text": "1. 전면 덮개 볼트를 12 N·m로 조인다."},
                    {"locator": "PDF 2쪽 1번 표", "text": "번호 | 작업명 | 규격 | 토크(N·m)\n2 | 전면 덮개 볼트 체결 | M8 | 15"}]
        model = FakeModel(steps=lambda data: [{"first": row, "last": row,
                                               "facts": {"spec": "15"} if "table_header" in data else None}
                                              for row in data["numbered_line_ids"]],
                          review=lambda pairs: {"conflicts": [1], "references": []})
        steps, warnings = manuals.analyze_sections(sections, model.client)
        self.assertEqual(warnings, [])
        self.assertEqual(steps[1]["spec"], "M8")
        self.assertEqual(steps[0]["issues"], [
            "AI 검수: 값이 다름 · 토크 · PDF 1쪽 1행 「12 N·m」 ↔ PDF 2쪽 1번 표 2행 「15」 (단위 N·m)"])

    def test_equivalent_units_and_unrelated_documents_need_no_review_call(self):
        pages = [["1. 전면 덮개 볼트를 12.0 N·m로 조인다."],
                 ["2. 전면 덮개 볼트를 12 Nm로 조인다.", "3. 급유한다. (규격: ___)"]]
        saved = self.analyze(pages=pages)
        self.assertFalse(any("pairs" in request for request in self.model.requests))
        self.assertEqual([s["issues"] for s in saved.outline], [
            [], [], ["AI 검수: 값이 없음 · 규격 · PDF 2쪽 2행 「___」"]])

    def test_review_preserves_wrapped_values_and_recognizes_missing_units(self):
        page = ["1. 볼트를 조인다.", "규격:", "M8", "토크: 10", "N·m", "2. 접지선을 25로 조인다.",
                "3. 스위치를 닫는다.", "4. 전원을 끈다.", "공구: ___"]
        saved = self.analyze(pages=[page])
        self.assertEqual([step["issues"] for step in saved.outline], [
            [], ["AI 검수: 값이 없음 · 토크 단위 · PDF 1쪽 6행 「25」"],
            [], ["AI 검수: 값이 없음 · 공구 · PDF 1쪽 9행 「___」"]])

    def test_review_rejects_fabricated_response_and_keeps_extracted_text(self):
        def invalid(pairs):
            return {"conflicts": [1], "references": [], "value": "임의의 교정값"}
        first = "1. 전면 단자 볼트를 10 N·m로 조인다."
        second = "2. 전면 단자 볼트를 12 N·m로 조인다."
        saved = self.analyze(pages=[[first], [second]], client=FakeModel(review=invalid).client)
        self.assertEqual([step["detail"] for step in saved.outline], [first, second])
        self.assertEqual(saved.warnings, ["PDF 1쪽 1행부터 관련 원문 비교를 완료하지 못했습니다."])
        self.assertNotIn("임의의 교정값", str(saved))

    def test_missing_source_rows_are_kept_as_warnings(self):
        def skip(data):
            return [] if len(data["lines"]) == 2 else [{"first": 1, "last": 1, "facts": None}]
        pages = [["1. 덮개를 연다.", "2. 볼트를 푼다.", "부품: 볼트"], ["3. 선을 뺀다.", "4. 판을 든다."], [], ["가짜 작업지침서"]]
        saved = self.read(self.analyze(pages=pages, client=FakeModel(steps=skip).client))
        expected = ["PDF 3쪽: 읽을 수 있는 텍스트가 없습니다. 스캔·벡터 영역은 미판독 상태입니다.",
                    "PDF 1쪽 2행: 번호가 있는 원문이 단계에서 누락됐습니다.", "PDF 1쪽 3행: 작업에 연결되지 않은 기술 항목을 확인하세요.",
                    "PDF 2쪽 1행: 번호가 있는 원문이 단계에서 누락됐습니다.", "PDF 2쪽 2행: 번호가 있는 원문이 단계에서 누락됐습니다.",
                    "PDF 2쪽 1행부터 작업 단계를 확인할 수 없습니다."]
        self.assertEqual((saved.warnings, saved.status), (expected, "needs_review"))
        self.assertEqual(self.stored(saved), ("needs_review", "\n".join(expected)))
        self.assertEqual([step["issues"] for step in saved.outline], [[]])

    def test_repeated_warning_is_stored_once(self):
        steps = [{"first": 1, "last": 1, "facts": None}, *[{"first": 2, "last": 9, "facts": None}] * 2]
        saved = self.read(self.analyze(pages=[["1. 덮개를 연다.", "부품: 볼트"]], client=FakeModel(steps=lambda _: steps).client))
        self.assertEqual(saved.warnings, ["PDF 1쪽 2행: 행 범위가 맞지 않는 단계를 제외했습니다.",
                                          "PDF 1쪽 2행: 작업에 연결되지 않은 기술 항목을 확인하세요."])


@unittest.skipUnless(shutil.which("node"), "Node가 없어 화면 코드를 돌리지 못함")
class ScreenTest(FormCase):
    def document(self, saved, outline=None):
        """서버가 화면에 줄 모양(back-end의 manuals.detail). 원문 목록(sections)은 같은 PDF에서 읽는다."""
        sections, _ = manuals._read_sections(self.root / saved.source_path)
        outline = [{**step, "id": number, "together": [], "from_image": False} for number, step in enumerate(outline or saved.outline, 1)]
        return {"id": str(saved.manual_id), "process": "가짜 작업지침서", "version": "Rev.1", "filename": "a.pdf",
                "status": saved.status, "error": "\n".join(saved.warnings), "outline": outline,
                "sections": sections, "assets": [], "revision": 0, "days_left": 7}

    def screen(self, document, *actions, fails=None):
        here = Path(__file__).resolve()
        done = subprocess.run(["node", str(here.with_name("screen_run.mjs")), str(here.parents[2] / "front-end")],
                              input=json.dumps({"doc": document, "actions": actions}, ensure_ascii=False),
                              capture_output=True, text=True, encoding="utf-8", timeout=30)
        if fails:
            self.assertNotEqual(done.returncode, 0)
            self.assertIn(fails, done.stderr)
            return None
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def check_screen(self, document, result):
        outline = document["outline"]
        issues = [(index, issue) for index, step in enumerate(outline) for issue in step["issues"]]
        self.assertEqual([(item["stepIndex"], item["issue"]) for item in result["items"]], issues)
        for item, html in zip(result["items"], result["review"]):
            self.assertTrue(item["candidates"])
            values = [value for value, *_ in item["candidates"]]
            self.assertTrue(all(isinstance(value, str) for value in values))
            self.assertEqual("(비어 있음)" in html, not all(value.strip() for value in values))
            self.assertIn(item["issue"], html)
        self.assertEqual(len(result["edit"]), len(outline))
        for step, html in zip(outline, result["edit"]):
            self.assertIn(f'<option value="{step["locator"]}" selected>', html)
            self.assertNotIn('<pre id="step-source"></pre>', html)
            self.assertRegex(html, r'name="(?:detail|caution)"[^>]*>[^<]')  # 작업 설명이나 주의사항이 보인다
            for issue in step["issues"]:
                self.assertIn(issue, html)
        for html in result["review"] + result["edit"]:
            self.assertNotRegex(html, r"\b(?:undefined|null|NaN)\b")

    def test_screens_read_the_saved_document(self):
        saved = self.read(self.analyze(pages=DOC_R, client=FakeModel(steps=steps_r).client))
        document = self.document(saved)
        result = self.screen(document)
        self.assertEqual([item["type"] for item in result["items"]], ["값이 없음", "뜻이 애매함", "뜻이 애매함"])
        self.check_screen(document, result)
<<<<<<< HEAD
        # 제목과 주의사항은 보여 주기만 하고 입력 칸이 없다.
        for html in result["edit"]:
            self.assertNotRegex(html, r'name="(?:title|caution)"')
        self.assertIn("주의: 장갑 &amp; 보안경을 쓴다.</p>", result["review"][0])
        self.assertIn("주의: 장갑 &amp; 보안경을 쓴다.</p>", result["edit"][0])
=======
        # 제목과 주의사항은 보여 주기만 하고 고칠 수 없다.
        for html in result["edit"]:
            self.assertRegex(html, r'name="title"[^>]* readonly>')
            self.assertRegex(html, r'name="caution"[^>]* readonly>')
        self.assertIn("주의: 장갑 &amp; 보안경을 쓴다.</dd>", result["review"][0])
        self.assertIn("주의: 장갑 &amp; 보안경을 쓴다.</textarea>", result["edit"][0])
>>>>>>> 1365ca186f3b5abe861ecb04fe34c7d995c60272

    def test_step_with_only_a_caution_can_be_confirmed(self):
        saved = self.read(self.analyze(pages=[["주의: 젖은 손으로 만지지 않는다.", "1. 덮개를 연다."]]))
        self.assertEqual([(step["detail"], step["caution"], step["ordered"], step["issues"]) for step in saved.outline],
                         [("", "주의: 젖은 손으로 만지지 않는다.", True, []), ("1. 덮개를 연다.", "", True, [])])
        self.check_steps(saved.outline)
        doc = self.document(saved, [{**saved.outline[0], "issues": ["원문 확인"]}, saved.outline[1]])
        result = self.screen(doc, {"do": "confirm", "issue": "원문 확인"})
        self.check_screen(doc, result)
        self.assertEqual(result["outline"], [{**saved.outline[0], "issues": []}, saved.outline[1]])

    def test_document_warning_is_shown_when_nothing_is_left(self):
        model = FakeModel(steps=lambda data: [{"first": 1, "last": 1, "facts": None}])
        saved = self.read(self.analyze(pages=[["1. 덮개를 연다.", "2. 볼트를 푼다."]], client=model.client))
        document = self.document(saved)
        result = self.screen(document)
        self.check_screen(document, result)
        self.assertEqual(result["items"], [])
        self.assertIn("PDF 1쪽 2행: 번호가 있는 원문이 단계에서 누락됐습니다.", result["review"][0])

    def test_spec_change_updates_review_edit_and_rag(self):
        line = "1. M8 볼트를 조인다. M80은 제외한다."
        saved = self.analyze(pages=[[line]])
        step = saved.outline[0]
        step.update(spec="M8", issues=["규격 확인"])
        doc = self.document(saved)
        for action in ({"do": "confirm", "issue": "규격 확인", "value": "M10"},
                       {"do": "edit", "step": 0, "typed": {"spec": "M10", "resolved": "on"}}):
            result = self.screen(doc, action)
            self.assertIn('name="spec"', result["edit"][0])
            changed = result["outline"][0]
            self.assertEqual(changed["spec"], "M10")
            self.assertEqual(changed["detail"], line.replace("M8 ", "M10 "))
            self.assertEqual((changed["title"], changed["quote"]), (step["title"], line))  # 제목은 원문 그대로다.
            self.assertEqual(changed["issues"], [])
            with SERVER.connect() as db:
                db.execute("UPDATE wisync.manuals SET outline = %s::jsonb WHERE manual_id = %s",
                           (json.dumps([changed]), saved.manual_id))
            found = rag.search(SERVER.connect, account_id=self.owner, manual_id=saved.manual_id,
                               question="M10 볼트 규격은?")
            self.assertEqual([source["spec"] for source in found.sources], ["M10"])
            self.assertNotIn("M8 ", found.sources[0]["title"])  # 옛 값이 남은 제목은 답에 쓰지 않는다.
            self.assertEqual(found.omitted, [])

        repeated = {**step, "detail": "M8 볼트를 조인다. M8 볼트를 확인한다."}
        doc = self.document(saved, [repeated])
        changed = self.screen(doc, {"do": "confirm", "issue": "규격 확인", "value": "M10"})["outline"][0]
        self.assertEqual(changed["detail"], repeated["detail"])
        correction = "M10 볼트를 조이고 체결 상태를 확인한다."
        changed = self.screen(doc, {"do": "edit", "step": 0, "typed": {"spec": "M10", "detail": correction}})["outline"][0]
        self.assertEqual((changed["title"], changed["detail"], changed["quote"]), (step["title"], correction, line))

    def test_confirm_hold_and_edit_survive_saving(self):
        saved = self.read(self.analyze(pages=DOC_R, client=FakeModel(steps=steps_r).client))
        correction = "4. 접지선을 단자에 끝까지 연결한다."
        result = self.screen(
            self.document(saved), {"do": "confirm", "issue": ISSUES_R[0][0]},
            {"do": "hold", "issue": ISSUES_R[1][0], "why": "현장 담당자 확인"},
            {"do": "edit", "step": 3, "typed": {"title": "고친 제목", "caution": "고친 주의", "detail": correction}})
        changed = result["outline"]
        self.assertEqual([step["issues"] for step in changed], [ISSUES_R[0][1:], *ISSUES_R[1:]])
        self.assertEqual(changed[1]["holds"], {ISSUES_R[1][0]: "현장 담당자 확인"})
        self.assertIn({"issue": ISSUES_R[1][0], "held": "현장 담당자 확인"}, result["left"])
        # 고치지 않은 칸은 화면을 거쳐도 그대로다(원문 위치가 빈 값으로 바뀌지 않는다).
        for index, (before, after) in enumerate(zip(saved.outline, changed)):
            for name in set(before) - {"issues"} - ({"detail"} if index == 3 else set()):
                self.assertEqual(after[name], before[name], (index, name))
        self.assertEqual(changed[3]["detail"], correction)

        with SERVER.connect() as db:  # 서버의 검토 저장을 대신해 앱 역할로 저장한다.
            db.execute("UPDATE wisync.manuals SET outline = %s::jsonb WHERE manual_id = %s AND owner_account_id = %s",
                       (json.dumps(changed, ensure_ascii=False), saved.manual_id, self.owner))
        again = get_manual(SERVER.connect, account_id=self.owner, manual_id=saved.manual_id)
        self.assertEqual(again.outline, changed)
        self.check_screen(self.document(again), self.screen(self.document(again)))
        self.assertEqual(self.ask(saved.manual_id, "M8 볼트 체결 토크는?").pages, [1])
        order = self.ask(saved.manual_id, "작업 순서 알려줘")
        self.assertEqual((order.pages, len(order.citations), order.omitted), ([1, 2], 4, []))

    def test_old_format_breaks_the_screens(self):
        saved = self.analyze(pages=DOC_R, client=FakeModel(steps=steps_r).client)
        self.screen(self.document(saved, old_format(saved.outline)), fails="TypeError")
        rows = self.document(saved, [{**step, "locator": step["locator"] + " 1행"} for step in saved.outline])
        no_detail = self.document(saved, [{k: v for k, v in step.items() if k != "detail"} for step in saved.outline])
        for document in (rows, no_detail):
            with self.assertRaises(AssertionError):
                self.check_screen(document, self.screen(document))
        # 행 번호가 붙은 위치는 직접 수정에서 저장할 때 빈 값이 된다.
        self.assertEqual(self.screen(rows, {"do": "edit", "step": 0, "typed": {}})["outline"][0]["locator"], "")


class PsycopgTest(FormCase):
    """실제 psycopg 3의 형 변환, 오류, 롤백과 서버가 본 트랜잭션."""

    def test_document_round_trip(self):
        with SERVER.connect() as db:
            self.assertIsInstance(db, psycopg.Connection)
            self.assertEqual(db.execute("SELECT session_user::text AS name").fetchone(), {"name": "wisync_app"})
        pages = [*DOC_R, [], ["5. 덮개를 닫는다."]]
        model = FakeModel(steps=lambda data: [] if "덮개를 닫" in data["lines"][0]["text"] else steps_r(data))
        saved = self.read(self.analyze(pages=pages, client=model.client))
        self.check_steps(saved.outline)
        self.assertEqual([step["issues"] for step in saved.outline], ISSUES_R)
        self.assertEqual((saved.outline[0]["detail"], saved.outline[0]["caution"]), tuple(DOC_R[0][:2]))
        self.assertEqual((saved.status, len(saved.warnings)), ("needs_review", 3))
        self.assertEqual(self.stored(saved), ("needs_review", "\n".join(saved.warnings)))
        answer = self.ask(saved.manual_id, "M8 볼트 체결 토크는?")
        self.assertEqual((answer.answer, answer.pages), (DOC_R[0][2], [1]))

    def test_revision_date_comes_back_as_date(self):
        for name, value in (("d.pdf", date(2026, 12, 1)), ("s.pdf", "2026-12-01"), ("n.pdf", None)):
            manual = self.analyze(name, revision_date=value)
            stored = self.sql("SELECT revision_date FROM wisync.manuals WHERE manual_id = %s", manual.manual_id)
            self.assertEqual(stored, {"revision_date": value and date(2026, 12, 1)})

    def test_json_types_survive(self):
        outline = [{"한글": "따옴표 \" ' \\ %s %% %(x)s 🔧", "중첩": [[1, [2, []]], {"값": [None]}], "없음": None,
                    "참": True, "거짓": False, "큰수": 12345678901234567890123, "음수": -7, "소수": [0.1, 12.5, 1.0]}]
        with mock.patch.object(manuals, "analyze_sections", return_value=(outline, [])):
            saved = self.read(self.analyze())
        again = get_manual(SERVER.connect, account_id=self.owner, manual_id=saved.manual_id).outline
        # 1과 True, 1과 1.0도 구분되도록 글자로 비교한다.
        self.assertEqual(json.dumps(again, sort_keys=True), json.dumps(outline, sort_keys=True))

    def test_unique_violation_rolls_back(self):
        real = manuals.analyze_sections

        def race(*args):
            with mock.patch.object(manuals, "analyze_sections", real):
                self.analyze()
            return real(*args)
        with mock.patch.object(manuals, "analyze_sections", race):
            error = self.fails("source_in_use", self.analyze)
        self.assertIs(type(error.__context__), psycopg.errors.UniqueViolation)
        self.assertEqual((error.__context__.sqlstate, self.rows()), ("23505", 1))
        self.analyze("next.pdf")
        self.assertEqual(self.rows(), 2)

    def test_check_violation_rolls_back(self):
        # outline이 배열이 아니면 004의 CHECK가 거부한다.
        with mock.patch.object(manuals, "analyze_sections", return_value=({"배열": "아님"}, ["경고"])), \
                self.assertRaises(psycopg.errors.CheckViolation) as caught:
            self.analyze()
        self.assertEqual((caught.exception.sqlstate, self.rows()), ("23514", 0))
        self.analyze()
        self.assertEqual(self.rows(), 1)

    def test_failure_after_insert_rolls_back(self):
        inserted = []

        @contextlib.contextmanager
        def failing():
            with SERVER.connect() as db:
                yield db
                if db.execute("SELECT count(*) AS n FROM wisync.manuals").fetchone()["n"]:
                    inserted.append(True)
                    raise ConnectionError("커밋 직전 실패")
        make_pdf(self.root / "manuals/a.pdf", DOC_A)
        with self.assertRaises(ConnectionError):
            analyze_manual(failing, self.model.client, self.root, account_id=self.owner,
                           source_path="manuals/a.pdf", title="가짜", version_label="Rev.1")
        self.assertEqual((inserted, self.rows()), ([True], 0))
        self.analyze()
        self.assertEqual(self.rows(), 1)

    def test_open_transaction_would_be_seen(self):
        """모델 호출마다 하는 pg_stat_activity 확인이 열린 트랜잭션을 실제로 찾는지 본다."""
        self.assertEqual((SERVER.app_transactions(), SERVER.open_connections()), (0, 0))
        with SERVER.connect() as db:
            db.execute("SELECT 1")
            self.assertEqual((SERVER.app_transactions(), SERVER.open_connections()), (1, 1))
            with self.assertRaisesRegex(AssertionError, "트랜잭션이 열려 있음"):
                self.model.client.chat("지시", "{}")
        self.assertEqual((SERVER.app_transactions(), SERVER.open_connections()), (0, 0))


class PdfReadTest(ManualCase):
    """pdfplumber로 읽은 글이 분석과 검색이 기대하는 줄 모양인지 본다."""

    def read_pdf(self, pages, **options):
        path = self.root / "read.pdf"
        make_pdf(path, pages, **options)
        sections, warnings = manuals._read_sections(path)
        return [section["text"].split("\n") for section in sections], warnings

    def test_korean_text_and_spaces(self):
        lines = ["1. \"주\" 덮개를 <천천히> 연다 & 닫는다.", "2)  M8 볼트를 12.5 N·m로 조인다.", "±0.5 mm ※ ℃ Ø10"]
        self.assertEqual(self.read_pdf([lines, lines[:1]]), ([lines, lines[:1]], []))

    def test_form_columns_keep_step_numbers(self):
        """번호와 작업명이 칸으로만 떨어진 공정표에서도 번호 있는 단계로 읽는다."""
        page = [[(40, "번호"), (100, "작업명"), (400, "토크")], [(40, "1"), (100, "M8 볼트를 조인다."), (400, "12.5 N·m")],
                [(40, "2"), (100, "덮개를 닫는다.")], [(40, "낱말"), (68, "사이")]]
        self.assertEqual(self.read_pdf([page])[0], [["번호  작업명  토크", "1  M8 볼트를 조인다.  12.5 N·m", "2  덮개를 닫는다.", "낱말 사이"]])
        self.analyze("form.pdf", [page[2:3]])
        self.assertEqual(self.model.requests[-1]["numbered_line_ids"], [1])

    def test_image_and_blank_pages_are_reported(self):
        # 2쪽의 이미지는 아주 작거나 쪽 밖에 있어 알리지 않는다.
        texts, warnings = self.read_pdf([["1. 연다.", {"image": (40, 100, 300, 300)}], ["2. 닫는다.", {"image": (40, 100, 50, 110)}, {"image": (900, 1200, 1000, 1300)}],
                                         [{"image": (0, 0, 595, 842)}], ["3. 조인다.", {"image": (400, 100, 1000, 400)}]])
        self.assertEqual(texts, [["1. 연다."], ["2. 닫는다."], [""], ["3. 조인다."]])
        self.assertEqual(warnings, ["PDF 1쪽: 이미지 안의 텍스트는 미판독 상태입니다. 원본을 확인하세요.",
                                    "PDF 3쪽: 읽을 수 있는 텍스트가 없습니다. 스캔·벡터 영역은 미판독 상태입니다.",
                                    "PDF 4쪽: 이미지 안의 텍스트는 미판독 상태입니다. 원본을 확인하세요."])

    def test_analysis_sends_mixed_and_scanned_pages_with_images(self):
        first, second, scanned = "1. 전면 덮개를 연다.", "2. 전면 덮개를 닫는다.", "3. M8 볼트를 조인다."
        picture = {"image": (0, 0, 595, 842)}
        model = FakeModel(image_lines={2: [second], 3: [scanned]})
        saved = self.analyze(pages=[[first], [second, picture], [picture]], client=model.client)
        self.assertEqual([data["page"] for data, _ in model.images], [2, 3])
        self.assertEqual([data["text_layer"] for data, _ in model.images], [second, ""])
        self.assertTrue(all(image.startswith(b"\xff\xd8\xff") for _, image in model.images))
        self.assertEqual([step["quote"] for step in saved.outline], [first, second, scanned])
        self.assertEqual(saved.status, "needs_review")
        self.assertEqual(saved.outline[-1]["locator"], "PDF 3쪽 이미지 판독")
        self.assertIn(manuals.IMAGE_REVIEW_ISSUE, saved.outline[-1]["holds"])
        found = rag.search(SERVER.connect, account_id=self.owner, manual_id=saved.manual_id, question="M8 볼트")
        self.assertEqual(found.sources, [])

    def test_image_only_pdf_can_be_analyzed(self):
        scanned = "1. M8 볼트를 조인다."
        model = FakeModel(image_lines={1: [scanned]})
        saved = self.analyze(pages=[[{"image": (0, 0, 595, 842)}]], client=model.client)
        self.assertEqual(saved.outline[0]["quote"], scanned)
        self.assertEqual(self.ask(saved.manual_id, "M8 볼트").status, "no_evidence")

    def test_review_scans_keep_numbering_and_show_both_pages(self):
        model = FakeModel(image_lines={1: ["1. 단자 볼트를 체결한다.", "토크: 10 N·m"],
                                       2: ["2. 단자 볼트를 체결한다.", "토크: 15 N·m"]},
                          review=lambda pairs: {"conflicts": [1], "references": []})
        saved = self.analyze(pages=[[{"image": (0, 0, 595, 842)}]] * 2, client=model.client)
        self.assertTrue(all(step["ordered"] for step in saved.outline))
        self.assertEqual(saved.outline[0]["issues"], [
            manuals.IMAGE_REVIEW_ISSUE,
            "AI 검수: 값이 다름 · 토크 · PDF 1쪽 이미지 판독 2행 「10 N·m」 ↔ PDF 2쪽 이미지 판독 2행 「15 N·m」"])

    def test_image_failure_preserves_text_analysis(self):
        line = "1. 전면 덮개를 연다."
        picture = {"image": (0, 0, 595, 842)}
        with mock.patch.object(self.model.client, 'run_image',
                               side_effect=manuals.LocalModelError('bad image output', code='schema')):
            saved = self.analyze(pages=[[line, picture]])
            self.fails("model_response", self.analyze, "scan.pdf", [[picture]], detail="schema")
        self.assertEqual(saved.outline[0]["quote"], line)
        self.assertTrue(any("이미지 판독에 실패" in warning for warning in saved.warnings))

    def test_glyph_without_unicode_is_unreadable(self):
        texts, warnings = self.read_pdf([["연다"]], unicode_map=False)
        self.assertEqual((texts, warnings), ([["\ufffd\ufffd"]], ["PDF 1쪽: 텍스트의 판독 불가 문자를 원문에서 확인하세요."]))

    def test_rotated_pages(self):
        # 가로 쪽: 옆으로 그린 글을 쪽 회전으로 바로 세운 PDF는 그대로 읽힌다.
        self.assertEqual(self.read_pdf([["1. 연다.", "2. 닫는다."]], rotate=90, sideways=True), ([["1. 연다.", "2. 닫는다."]], []))
        self.assertEqual(self.read_pdf([["1. 연다."]], sideways=True)[1],
                         ["PDF 1쪽: 옆으로 누운 글은 순서가 섞일 수 있습니다. 원문에서 확인하세요."])

    def test_password_is_unreadable(self):
        import pdfplumber
        from pdfminer.pdfdocument import PDFPasswordIncorrect
        with mock.patch.object(pdfplumber, "open", side_effect=PDFPasswordIncorrect):
            self.fails("unreadable", self.analyze, detail="password")
        self.assertEqual(self.rows(), 0)


class ImportTest(unittest.TestCase):
    def test_module_needs_neither_drivers_nor_environment(self):
        """psycopg와 pdfplumber가 없어도 불러올 수 있고, 모듈은 환경 변수를 읽지 않는다."""
        code = ("import sys; sys.modules.update(psycopg=None, pdfplumber=None); import ai.manuals")
        subprocess.run([sys.executable, "-c", code], check=True, cwd=Path(__file__).resolve().parents[1])
        source = Path(manuals.__file__).read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"environ|getenv|import psycopg", source))


if __name__ == "__main__":
    unittest.main()

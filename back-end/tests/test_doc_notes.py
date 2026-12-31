"""문서의 중요 경고가 남으면 승인과 게시를 막는 시험. 임시 PostgreSQL과 대역 AI, 합성 PDF만 쓴다.

실행: python -B -m unittest discover -s back-end/tests
"""
import json
import sys
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

import psycopg
from PIL import Image

sys.path.insert(0, str(Path(__file__).parent))
import test_scan_pdf as scan  # noqa: E402
from scan_pages import footer, lines, table, write_pdf  # noqa: E402
from test_waiting_and_cautions import Case, forget  # noqa: E402

COLUMN = 'PDF 1쪽 이미지 판독 2~6행: 「2」, 「3」, 「4」 열은 규격이나 공구로 읽지 않았습니다. 원문을 확인하세요.'  # 검증 보고서의 가로 7과 같은 문구
UNREAD = '그림에서 글자를 읽지 못한 쪽: 1~2쪽. 답이 너무 오래 걸려 멈췄어요. 빠진 작업이 있는지 원문에서 확인해 주세요.'
MISSED = 'PDF 2쪽 3행: 번호가 있는 원문이 단계에서 누락됐습니다.'
PHOTOS = '그림이 있는 쪽: 1~3, 7쪽 외 12쪽. 글자가 있는 쪽이라 그림 속 글자는 읽지 않았어요. 그림에만 있는 값이 있는지 원문에서 확인해 주세요.'
NO_PICTURE = '단계에 넣을 그림을 찾지 못했어요. 필요한 그림은 "전체 내용 보기·수정"에서 넣어 주세요.'
TITLES = '쪽 제목으로 보고 단계에 넣지 않은 글이 있는 쪽: 1~6, 9쪽. 작업이 적혀 있는지 원문에서 확인해 주세요.'
MANY = '3단계는 찾은 그림이 60개라 앞의 50개만 넣었어요.'
STEPS = '1. 받침대를 올린다.', '2. 덮개를 닫는다.'


def setUpModule():
    global notes
    forget()
    unittest.addModuleCleanup(forget)
    scan.setUpModule()
    import doc_notes as notes


class NoteCase(Case):
    def warn(self, *texts, key=None):
        scan.store.execute('UPDATE wisync.manuals SET error_message=%s WHERE manual_id=%s', ('\n'.join(texts), key or self.key))
        return self.get()

    def state(self):
        return scan.store.one('SELECT status, revision, error_message, outline FROM wisync.manuals WHERE manual_id=%s', (self.key,))

    def manual(self, *texts, pages=2):
        self.upload([lines(60, *(f'{n + 2 * at}. {text[3:]}' for n, text in enumerate(STEPS, 1))) for at in range(pages)])
        return self.warn(*texts)

    def request(self, doc, at=0, **changes):
        one = doc['notes']['important'][at]
        return {'revision': doc['revision'], 'reason': '원문과 비교해 빠진 작업이 없음', **{name: one[name] for name in ('id', 'text', 'pages', 'tables')}, **changes}

    def send(self, body, key=None, web=None):
        return (web or scan.web).post(f'/api/manuals/{key or self.key}/notes/confirm', json=body)

    def confirm(self, doc, at=0):
        done = self.send(self.request(doc, at))
        self.assertEqual(done.status_code, 200, done.text)
        self.assertEqual(done.json(), self.get())
        return done.json()

    def turned_away(self, code, body, **more):
        before, log = self.state(), self.log()
        done = self.send(body, **more)
        self.assertEqual(done.status_code, code, done.text)
        self.assertEqual((self.state(), self.log()), (before, log))
        return done

    def made(self):
        """지금 승인본으로 만든 자료의 번호"""
        self.course()
        return scan.store.one('SELECT max(generation_id) AS id FROM wisync.generations WHERE manual_id=%s', (self.key,))['id']

    def publish(self, course):
        return scan.web.post(f'/api/courses/{course}/publish', json={'same_name': 'keep'})

    def is_published(self, course):
        return scan.store.one('SELECT published_at IS NOT NULL AS yes FROM wisync.generations WHERE generation_id=%s', (course,))['yes']


class KindTest(unittest.TestCase):
    def test_only_whole_known_sentences_are_general(self):
        for text in (PHOTOS, PHOTOS.replace(' 외 12쪽', ''), TITLES, NO_PICTURE, MANY):
            self.assertTrue(notes.is_general(text), text)
            for changed in (text + ' ' + COLUMN, text + ' ', ' ' + text, text[:-1], text.replace('요', '오', 1), text + '\r' + COLUMN, text + '\u2028' + MISSED, text + '\n'):
                self.assertFalse(notes.is_general(changed), changed)
        self.assertFalse(notes.is_general(PHOTOS.replace('1~3, 7쪽', '1~3쪽 표의 작업')))
        self.assertFalse(notes.is_general('처음 보는 안내예요.'))

    def test_every_important_sentence_has_a_name(self):
        from ai import manuals as ai
        from ai.llm import pdf_grid, pdf_scan_tables as tables
        at = 'PDF 3쪽 2행: '
        kinds = {
            '읽지 못한 글': [UNREAD, 'PDF 3쪽 2~4행: AI가 읽지 못했습니다. 이 부분의 작업과 주의사항이 빠져 있으니 원문을 보고 추가하세요.', *(f'{name}: 3쪽. 원문에서 확인해 주세요.' for name in (
                '그림에 글이 보이는데 작업 내용을 읽지 못한 쪽', '그림에서 새로 읽은 글이 없는 쪽', '일부 글자를 알아보지 못한 쪽', '한 줄이 너무 길어 뺀 글이 있는 쪽'))],
            '읽지 않은 열': [COLUMN, f'PDF 3쪽 1번 표: 판정 {ai.UNKNOWN_COLUMN}'],
            '값의 자리': [f'PDF 3쪽 1번 표: {pdf_grid.UNSURE}', *(f'{name}: 3쪽. 원문에서 확인해 주세요.' for name in (tables.CHECK, tables.MERGED, tables.CONTINUED)),
                      'PDF 2쪽 1번 표: PDF 1쪽 1번 표에 이어진 표인지 확실하지 않아 따로 읽었습니다. 내용은 두 쪽의 원문을 확인하세요.',
                      'PDF 1쪽 1번 표: PDF 2쪽 1번 표에 이어진 공구 칸을 함께 읽었습니다. 두 쪽의 원문을 확인하세요.'],
            '빠진 작업': ['글자가 없어 읽지 못한 쪽: 3쪽. 빠진 작업이 있는지 원문에서 확인해 주세요.', f'PDF 3쪽 1번 표: {ai.NOT_WORK}', at + ai.CONTENTS, at + ai.UNLINKED, MISSED,
                      at + '어느 단계에도 포함되지 않은 원문을 확인하세요.', at + '분석할 수 없는 행을 제외했습니다.', at + '행 범위가 맞지 않는 단계를 제외했습니다.', 'PDF 3쪽 2행부터 작업 단계를 확인할 수 없습니다.'],
            '값 비교를 못 함': ['PDF 3쪽 2행부터 관련 원문 비교를 완료하지 못했습니다.', 'PDF 3쪽 2행부터 추가 설정값 비교를 완료하지 못했습니다.', ai.REVIEW_UNFINISHED],
            '원문의 값': ['AI 검수: 값이 다름 · 규격 · PDF 1쪽 2행 「M8」 ↔ PDF 3쪽 4행 「M6」', 'AI 검수: 값이 없음 · 규격 · PDF 3쪽 2행'],
            '원문 확인': ['처음 보는 안내예요.']}
        sections = [{'locator': f'PDF {n}쪽', 'text': '글'} for n in range(1, 5)]
        for kind, texts in kinds.items():
            for text in texts:
                with self.subTest(text):
                    one, = notes.split(1, 0, text, sections)['important']
                    self.assertEqual((one['kind'], one['text']), (kind, text))
                    self.assertEqual(bool(one['pages']), kind != '원문 확인' and text != ai.REVIEW_UNFINISHED)

    def test_pages(self):
        sections = [{'locator': f'PDF {n}쪽', 'text': '' if n in (2, 4, 20, 21) else '글'} for n in range(1, 25)]
        texts = notes.page_texts(sections)
        for text, wanted in ((UNREAD, [1, 2]), ('그림에서 글자를 읽지 못한 쪽: 1~3, 7, 9~10쪽. 까닭.', [1, 2, 3, 7, 9, 10]), ('AI 검수: 값이 다름 · 규격 · PDF 1쪽 2행 ↔ PDF 12쪽 1번 표', [1, 12]),
                             ('글자가 없어 읽지 못한 쪽: 2, 4쪽 외 2쪽. 빠진 작업이 있는지 원문에서 확인해 주세요.', [2, 4, 20, 21]),  # 쪽을 줄여 적은 예전 경고
                             ('PDF 99쪽: 없는 쪽', []), ('쪽: 1~999999999쪽. 까닭.', list(range(1, 25)))):
            self.assertEqual(notes.pages_of(text, texts), wanted, text)


class GateTest(NoteCase):
    def approve(self, doc, **more):
        return self.put(doc, doc['outline'], approve=True, **more)

    def test_every_way_to_approve_is_closed_until_the_last_warning(self):
        doc = self.manual(PHOTOS, COLUMN, MISSED, NO_PICTURE)
        self.assertEqual((len(doc['notes']['important']), doc['notes']['general']), (2, [PHOTOS, NO_PICTURE]))
        for left in (2, 1):
            for more in ({}, {'without_held': True}, {'together': True}, {'notes': [], 'error': '', 'pages': [1, 2], 'text': COLUMN}):
                before, log = self.state(), self.log()
                done = self.approve(doc, **more)
                self.assertEqual((done.status_code, '중요 경고' in done.json()['detail']), (409, True), done.text)
                self.assertEqual((self.state(), self.log()), (before, log))
            self.assertEqual(len(doc['notes']['important']), left)
            doc = self.confirm(doc)
        self.assertEqual(doc['error'], '\n'.join([PHOTOS, NO_PICTURE]))
        self.assertEqual(self.approve(doc).status_code, 200)
        self.assertEqual(self.publish(self.made()).status_code, 200)

    def test_saving_steps_is_open_and_leaves_the_warnings(self):
        doc = self.manual(COLUMN)
        doc['outline'][0]['spec'] = 'M8'
        done = self.fixed(doc, doc['outline'])
        self.assertEqual((done['revision'], done['error']), (1, COLUMN))

    def test_held_steps_do_not_open_it(self):
        self.manual(COLUMN)
        stored = self.stored()
        stored[1]['issues'] = ['단자 이름을 확인하세요.']
        scan.store.execute('UPDATE wisync.manuals SET outline=%s WHERE manual_id=%s', (scan.store.as_json(stored), self.key))
        doc = self.get()
        doc['outline'][1]['holds'] = {'단자 이름을 확인하세요.': '담당자 확인 중'}
        doc = self.saved(doc, doc['outline'])
        self.assertIn('보류한 항목이 있어요', self.approve(doc).json()['detail'])
        self.assertEqual((self.approve(doc, without_held=True).status_code, self.state()['status']), (409, 'needs_review'))
        self.assertEqual(self.approve(self.confirm(doc), without_held=True).status_code, 200)
        self.assertEqual(self.publish(self.made()).status_code, 200)  # 수치가 아닌 보류는 전처럼 게시된다

    def test_warning_that_comes_while_approving(self):
        doc = self.manual()
        def late(*_):
            self.warn(COLUMN)
        with mock.patch.object(scan.reviews.pictures, 'wrong_step', late):
            self.assertEqual(self.approve(doc).status_code, 409)
        self.assertEqual((self.state()['status'], self.state()['revision'], self.log()), (doc['status'], 0, []))
        self.assertIsNone(scan.store.one('SELECT 1 FROM wisync.approved_outlines WHERE manual_id=%s', (self.key,)))

    def test_manual_approved_before(self):
        """승인한 상태와 게시한 자료는 그대로다. 새로 게시하는 것만 막고, 경고를 풀면 다시 만들지 않고 게시한다."""
        doc = self.manual()
        doc = self.fixed(doc, doc['outline'], approve=True)
        course = self.made()
        doc = self.warn(COLUMN, PHOTOS)
        checks = scan.web.get(f'/api/courses/{course}/checks').json()
        self.assertEqual([one['id'] for one in checks['checks'] if not one['ok']], ['notes'])
        self.assertEqual((self.publish(course).status_code, self.is_published(course), doc['status'], doc['revision']), (409, False, 'approved', 1))
        doc = self.confirm(doc)
        self.assertEqual((doc['status'], doc['revision'], self.log()[-1]['항목']), ('approved', 1, '문서 경고 확인'))
        self.assertEqual(self.publish(course).status_code, 200)
        self.warn(COLUMN)
        self.assertTrue(self.is_published(course))
        self.assertEqual([one['id'] for one in scan.web.get('/api/courses').json() if one['status'] == 'published' and one['id'] == str(course)], [str(course)])
        self.assertEqual(scan.web.post(f'/api/courses/{course}/unpublish').status_code, 200)
        self.assertEqual(self.publish(course).status_code, 409)

    def test_warning_that_comes_after_the_check(self):
        doc = self.manual()
        self.fixed(doc, doc['outline'], approve=True)
        course, check = self.made(), scan.courses.run_checks
        def late(row):
            result = check(row)
            self.warn(COLUMN)
            return result
        with mock.patch.object(scan.courses, 'run_checks', late):
            done = self.publish(course)
        self.assertEqual((done.status_code, '중요 경고' in done.json()['detail'], self.is_published(course)), (409, True, False))


class ConfirmTest(NoteCase):
    def test_what_is_refused(self):
        doc = self.manual(UNREAD, MISSED)
        good = self.request(doc)
        self.assertEqual(good['pages'], [1, 2])
        for code, changes in ((400, {'reason': ''}), (400, {'reason': ' \n '}), (400, {'reason': '...'}), (400, {'reason': '_'}), (400, {'reason': '\u3164\u3164'}), (400, {'pages': [1]}), (400, {'pages': []}), (409, {'pages': [1, 2, 3]}), (409, {'text': MISSED}),
                              (409, {'id': '0' * 64}), (409, {'id': self.request(doc, 1)['id']}), (409, {'revision': 1}), (409, {'tables': ['PDF 1쪽 1번 표']}),
                              (400, {'pages': ['1', '2']}), (400, {'id': [good['id'], self.request(doc, 1)['id']]}), (400, {'all': True}), (400, {'reason': '가' * 501})):
            with self.subTest(changes):
                self.turned_away(code, {**good, **changes})
        self.turned_away(400, [good, self.request(doc, 1)])
        for name in good.keys() - {'tables'}:
            self.turned_away(400, {key: value for key, value in good.items() if key != name})

    def test_one_letter_is_enough(self):
        for reason in ('봄', 'ok', '3'):
            doc = self.manual(COLUMN)
            self.assertEqual(self.send(self.request(doc, reason=reason)).status_code, 200, reason)

    def test_many_warnings(self):
        """경고가 많아도 전체를 경고마다 다시 세지 않는다. id는 모두 다르고, 매뉴얼이나 저장 번호나 남은 경고가 달라지면 모두 바뀐다."""
        texts = [f'PDF {n // 8 + 1}쪽 이미지 판독 {n % 8 + 1}행: 어느 단계에도 포함되지 않은 원문을 확인하세요.' for n in range(2400)]
        sections = [{'locator': f'PDF {n}쪽', 'text': '글'} for n in range(1, 301)]
        ids = lambda manual, revision, left: {one['id'] for one in notes.split(manual, revision, '\n'.join(left), sections)['important']}
        with mock.patch.object(notes.json, 'dumps', wraps=json.dumps) as dumps:
            first = ids(1, 0, texts)
        self.assertEqual((len(first), sum(texts[-1] in str(call.args) for call in dumps.call_args_list)), (2400, 1))
        for other in ((2, 0, texts), (1, 1, texts), (1, 0, texts[:-1])):
            self.assertFalse(first & ids(*other))

    def test_only_an_admin(self):
        doc = self.manual(COLUMN)
        guest = type(scan.web)(scan.web.app, base_url='http://localhost')
        self.turned_away(401, self.request(doc), web=guest)
        self.assertTrue(scan.web.post('/api/members/add', json={'number': 'E-3001', 'name': '시험 직원', 'department': '시험반'}).is_success)
        self.assertTrue(guest.post('/api/signup', json={'number': 'E-3001', 'password': 'Test-Only-5678', 'agree': True}).is_success)
        self.assertTrue(guest.post('/api/login', json={'username': 'E-3001', 'password': 'Test-Only-5678'}).is_success)
        self.turned_away(403, self.request(doc), web=guest)

    def test_other_manual_and_already_done(self):
        other = self.manual(COLUMN)
        body = self.request(other)
        doc = self.manual(COLUMN)
        self.assertEqual(body['text'], self.request(doc)['text'])
        self.turned_away(409, body)
        body = self.request(doc)
        self.confirm(doc)
        self.turned_away(409, body)

    def test_the_same_words_twice(self):
        """글이 똑같은 경고는 고른 것 하나만 풀린다. 같은 요청을 다시 보내도 다른 하나가 풀리지 않는다."""
        for status in ('needs_review', 'approved'):
            with self.subTest(status):
                doc = self.manual(COLUMN, MISSED, COLUMN)
                if status == 'approved':
                    scan.store.execute("UPDATE wisync.manuals SET status='approved', revision=1 WHERE manual_id=%s", (self.key,))
                    doc = self.get()
                body = self.request(doc, 0)
                self.assertNotEqual(body['id'], self.request(doc, 2)['id'])
                self.assertEqual(self.confirm(doc, 0)['error'], '\n'.join([MISSED, COLUMN]))
                self.turned_away(409, body)

    def test_request_from_before_the_analysis_was_done_again(self):
        """다시 분석해 우연히 똑같은 경고가 나와도 전에 열어 둔 화면의 요청은 거절한다. 승인한 적이 없어도, 저장한 적이 없어도 같다."""
        for revision in (0, 3):
            with self.subTest(revision):
                self.manual(COLUMN)
                scan.store.execute('UPDATE wisync.manuals SET revision=%s WHERE manual_id=%s', (revision, self.key))
                doc = self.get()
                body = self.request(doc)
                scan.store.execute("UPDATE wisync.manuals SET status='unreadable' WHERE manual_id=%s", (self.key,))
                self.turned_away(409, body)
                self.assertEqual(scan.web.post(f'/api/manuals/{self.key}/retry').status_code, 200)
                self.convert()
                again = self.warn(COLUMN)
                self.assertEqual((again['outline'], again['sections'], again['notes']['important'][0]['text']), (doc['outline'], doc['sections'], COLUMN))
                self.turned_away(409, body)
                self.assertEqual(self.put(doc, doc['outline']).status_code, 409)  # 단계를 저장하는 요청도 같다
                self.confirm(again)

    def test_not_ready(self):
        doc = self.manual(COLUMN)
        for status in ('waiting', 'converting', 'unreadable'):
            scan.store.execute('UPDATE wisync.manuals SET status=%s WHERE manual_id=%s', (status, self.key))
            self.turned_away(409, self.request(doc))
        scan.store.execute('UPDATE wisync_server.manual_work SET deleted_at=now() WHERE manual_id=%s', (self.key,))
        self.assertEqual(self.send(self.request(doc)).status_code, 404)

    def test_two_admins_at_once(self):
        doc = self.manual(COLUMN, COLUMN, MISSED)
        ready = threading.Barrier(2)
        def go(_):
            ready.wait()
            return self.send(self.request(doc)).status_code
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(go, range(2))), [200, 409])
        self.assertEqual((self.state()['error_message'], len(self.log())), ('\n'.join([COLUMN, MISSED]), 1))

    def test_log(self):
        self.confirm(self.manual(UNREAD))
        row, = self.log()
        self.assertEqual([row[name] for name in ('담당자', '한 일', '단계', '항목', '전 값', '새 값', '사유', '원문 위치')],
                         ['reviewer', '확인', '', '문서 경고 확인', UNREAD, '원문 1, 2쪽을 봄', '원문과 비교해 빠진 작업이 없음', 'PDF 1쪽, PDF 2쪽'])
        self.assertTrue(row['일시'])

    def test_nothing_is_lifted_when_the_log_fails(self):
        doc = self.manual(COLUMN, MISSED)
        with mock.patch.object(notes, 'CONFIRMED', None), self.assertRaises(psycopg.errors.NotNullViolation):
            self.send(self.request(doc))
        self.assertEqual((self.get(), self.log()), (doc, []))
        self.confirm(doc)


def heading(page, total, *, name='페이지', part='받침 볼트 조이기', top=20):
    return table(40, top, [['문서번호', 'WI-000-0001', '제목', part], ['개정번호', 'Rev.3', name, f'{page} / {total}']])


class RepeatedTest(NoteCase):
    """쪽마다 되풀이되는 머리글 표의 경고는 똑같다고 확인된 것만 한 번에 본다."""
    def groups(self, *pages, **more):
        doc = self.upload([[*page, *lines(150, f'{n}. {n}번 받침대를 올린다.')] for n, page in enumerate(pages, 1)])
        self.found = doc['error']
        # 표의 글에 따라 이 경고가 나지 않기도 한다. 묶는 규칙만 보려고 모든 표에 붙인다
        doc = self.warn(*(f"{one['locator']}: 작업으로 보지 않은 표입니다. 작업이 들어 있는지 원문에서 확인하세요." for one in doc['sections'] if one['locator'].endswith('표')))
        self.left = doc['notes']['important']
        self.assertEqual(sum(len(one['at']) for one in self.left), len(doc['error'].split('\n')))
        return doc, [one['pages'] for one in self.left if one['tables']]

    def test_same_heading(self):
        doc, groups = self.groups(*(heading(n, 12) for n in range(1, 13)))
        self.assertEqual(self.found, doc['error'])  # 실제로도 쪽마다 난다
        self.assertEqual((groups, len(self.left)), ([list(range(1, 13))], 1))
        self.assertEqual(self.left[0]['tables'], [f'PDF {n}쪽 1번 표' for n in range(1, 13)])
        body = self.request(doc)
        doc = self.confirm(self.warn(*doc['error'].split('\n'), COLUMN), 0)
        self.assertEqual(doc['error'], COLUMN)  # 다른 경고는 그대로다
        self.turned_away(409, body)
        self.assertEqual([(row['원문 위치'], row['사유'], row['새 값']) for row in self.log()],
                         [(f'PDF {n}쪽', '원문과 비교해 빠진 작업이 없음', '12쪽에 똑같이 되풀이되는 머리글 표로 함께 확인') for n in range(1, 13)])

    def test_all_or_nothing(self):
        doc, _ = self.groups(*(heading(n, 4) for n in range(1, 5)))
        body = self.request(doc)
        self.turned_away(400, {**body, 'pages': [1, 2, 3]})
        for tables in ([], body['tables'][:3], body['tables'][::-1], [*body['tables'], 'PDF 5쪽 1번 표'], [*body['tables'][:3], 'PDF 4쪽 2번 표']):
            self.turned_away(409, {**body, 'tables': tables})
        self.warn(*doc['error'].split('\n')[1:])  # 그사이 목록이 바뀌었다
        self.turned_away(409, body)
        doc = self.warn(*doc['error'].split('\n'))
        with mock.patch.object(notes, 'CONFIRMED', None), self.assertRaises(psycopg.errors.NotNullViolation):
            self.send(body)
        self.assertEqual((self.get(), self.log()), (doc, []))

    def test_analysis_done_again(self):
        doc, _ = self.groups(*(heading(n, 3) for n in range(1, 4)))
        body = self.request(doc)
        scan.store.execute("UPDATE wisync.manuals SET status='unreadable' WHERE manual_id=%s", (self.key,))
        scan.web.post(f'/api/manuals/{self.key}/retry')
        self.assertEqual(self.convert()['error'], self.found)
        self.warn(*doc['error'].split('\n'))
        self.turned_away(409, body)
        self.confirm(self.get())

    def test_cover_that_is_not_counted(self):
        """표지를 세지 않은 쪽 번호는 순번과 전체 쪽수가 같은 만큼 어긋난다."""
        self.assertEqual(self.groups(lines(60, '0. 표지를 붙인다.'), *(heading(n, 3) for n in (1, 2, 3)))[1], [[2, 3, 4]])

    def test_what_is_not_grouped(self):
        logo, other = Image.effect_noise((60, 30), 50), Image.effect_noise((60, 30), 50)
        def pictured(n, image):
            return [*heading(n, 3), ('그림', 500, 22, 530, 37, image)]
        for name, pages, wanted in (
                ('쪽 번호가 순번과 다름', [heading(n, 3) for n in (1, 3, 2)], []),
                ('전체 쪽수가 다름', [heading(n, 9) for n in (1, 2, 3)], []),
                ('이름 없는 쪽 번호', [heading(n, 3, name='구분') for n in (1, 2, 3)], []),
                ('분수 규격', [heading(1, 3, name='크기', part='받침 조립'), heading(3, 4, name='크기', part='받침 조립')], []),
                ('쪽 번호 말고 분수 규격도 다름', [heading(n, 2, part=f'{size} 볼트 조립') for n, size in ((1, '1/4'), (2, '3/4'))], []),
                ('글자가 다름', [heading(n, 2, part=f'시험 공정 {n}호 조립 구역') for n in (1, 2)], []),
                ('그림이 다름', [pictured(1, logo), pictured(2, other), pictured(3, logo)], [[1, 3]]),
                ('그림이 있다 없음', [pictured(1, logo), pictured(2, logo), heading(3, 3)], [[1, 2]]),
                ('표 위에 다른 글', [[('글', 40, 5, '시험 회사'), *heading(n, 2)] for n in (1, 2)], []),
                ('같은 쪽에 표가 둘', [[*heading(n, 2), *heading(n, 2, top=90)] for n in (1, 2)], [[1, 2]])):
            with self.subTest(name):
                doc, groups = self.groups(*pages)
                self.assertGreaterEqual(len(doc['error'].split('\n')), len(pages))  # 경고는 쪽마다 난다
                self.assertEqual(groups, wanted)
                self.assertTrue(all(table.endswith(' 1번 표') for one in self.left for table in one['tables']))

    def test_table_in_the_middle_or_about_work(self):
        self.assertEqual(self.groups(*([*lines(30, f'{n + 5}. {n}번 전원을 끈다.'), *heading(n, 2, top=80)] for n in (1, 2)))[1], [])
        for text, wanted in (('문서번호 | W-1 | 개정번호 | 3', True), ('문서번호 | W-1 | 작업 내용 | 볼트 조립', False), ('문서번호 | W-1 | 개정번호 | 3 | 전원을 끈다.', False), ('적용 공정 | 볼트 조립', False),
                             ('문서번호: W-1 | 제목: 볼트 조립', True), ('문서번호 | W-1 | 볼트 조립', False), ('순서 | 문서번호 | 제목', False)):
            self.assertEqual(notes.is_heading(text), wanted, text)

    def test_page_number_cells(self):
        for text, wanted in (('쪽 | 3 / 9', '쪽 | #/9'), ('제목 | 가 | 페이지: 3/9 | 나', '제목 | 가 | 페이지: #/9 | 나'), ('Page No. | 3 / 9', 'Page No. | #/9'), ('Page 3/9\n가', 'Page #/9\n가')):
            self.assertEqual(notes.unnumbered(text, 3, 9), (wanted, '3/9'), text)
        for text in ('3 / 9', '크기 | 3 / 9', '쪽 | 가 | 3 / 9', '쪽 | 3 / 9 mm', '한쪽 | 3 / 9', '쪽 | 3', '쪽 | 3 / 9\n페이지 | 3 / 9', '쪽 | 4 / 9', '쪽 | 3 / 8'):
            self.assertEqual(notes.unnumbered(text, 3, 9), (text, ''), text)

    def test_only_this_warning(self):
        doc, _ = self.groups(*(heading(n, 2) for n in (1, 2)))
        doc = self.warn(*(f'PDF {n}쪽 1번 표: 쪽 열은 규격이나 공구로 읽지 않았습니다. 원문을 확인하세요.' for n in (1, 2)))
        self.assertEqual([one['tables'] for one in doc['notes']['important']], [[], []])

    def test_pdf_that_cannot_be_drawn(self):
        with mock.patch.object(notes, 'top_of', side_effect=ValueError), self.assertLogs(level='ERROR'):
            self.assertEqual(self.groups(*(heading(n, 5) for n in range(1, 6)))[1], [])
        self.assertEqual(len(self.left), 5)


if __name__ == '__main__':
    unittest.main()

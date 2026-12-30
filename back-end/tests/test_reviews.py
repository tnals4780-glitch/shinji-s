"""제목·내용·주의사항 나누기와 잠금 시험: 업로드, 정리, 내용 확인, 교육 자료, 질문까지. 임시 PostgreSQL과 가짜 AI만 쓴다.

실행: python -m unittest discover -s back-end/tests
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import httpx

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'back-end'), str(ROOT / 'ai'), str(ROOT / 'ai' / 'tests')]
from ai.llm.local import DEFAULT_MODEL, OllamaClient  # noqa: E402
from ai.llm.pdf_vision import IMAGE_REVIEW_ISSUE  # noqa: E402
from ai.manuals import AFTER_UNREAD  # noqa: E402
from pdf_maker import write_pdf  # noqa: E402
from pg_temp import TempPostgres, find_bin  # noqa: E402

if not find_bin():
    raise unittest.SkipTest('PostgreSQL 서버 도구(initdb)가 없어 시험하지 못함')

LINES = ['1. 덮개 분리', '1) 전원을 끈다. ※ 젖은 손으로 만지지 말 것', '2) 볼트를 푼다.',
         '2. M8 볼트를 12 N·m로 조인다.', '주의: 과토크 금지.', '주의사항', '- 보호구를 착용한다.', '- 장갑을 낀다.']
PARTS = [('덮개 분리', '1) 전원을 끈다.', '※ 젖은 손으로 만지지 말 것'), ('덮개 분리', '2) 볼트를 푼다.', ''),
         ('M8 볼트를 12 N·m로 조인다.', '2. M8 볼트를 12 N·m로 조인다.', '주의: 과토크 금지.'),
         ('주의사항', '', '- 보호구를 착용한다.\n- 장갑을 낀다.')]
BOLT, CAUTIONS = 2, 3  # PARTS에서의 자리
FOLDER = None


def setUpModule():
    """서버 모듈은 불러올 때 자료 폴더와 데이터베이스를 연다. 쓰던 자료에 닿지 않게 주소를 먼저 바꾼다."""
    global FOLDER, accounts, courses, llm, main, manuals, reviews, store
    folder = tempfile.TemporaryDirectory(prefix='wisync-web-', ignore_cleanup_errors=True)
    unittest.addModuleCleanup(folder.cleanup)
    FOLDER = Path(folder.name)
    server = TempPostgres(find_bin())
    unittest.addModuleCleanup(server.stop)
    server.start()
    server.psql('wisync_owner', 'wisync', '-f', ROOT / 'back-end' / 'tables.sql')
    address = f"host=127.0.0.1 port={server.port} dbname=wisync user=wisync_app password={server.passwords['wisync_app']}"
    changed = mock.patch.dict(os.environ, {'WISYNC_DATA_DIR': folder.name, 'WISYNC_CONTENT_DIR': '', 'DATABASE_URL': address,
                                           'WISYNC_MIGRATION_DATABASE_URL': ''})
    changed.start()
    unittest.addModuleCleanup(changed.stop)
    import courses
    import llm
    import main
    import manuals
    import reviews
    import store
    from database.db.directory import accounts
    unittest.addModuleCleanup(store.pool.close)
    with server.connect('wisync_owner') as db:
        accounts.create_admin(db, 'reviewer', 'Test-Only-1234')
        db.execute('UPDATE wisync.user_accounts SET must_change_password=false')


def answer(request):
    """번호마다 한 단계로 묶고, 질문에는 첫 근거로 답하는 가짜 AI."""
    if request.url.path == '/api/tags':
        return httpx.Response(200, json={'models': [{'name': DEFAULT_MODEL}]})
    data = json.loads(json.loads(request.content)['messages'][1]['content'])
    if 'pairs' in data:
        result = {'conflicts': [], 'references': []}
    elif 'question' in data:
        result = {'evidence_ids': [1], 'answer': data['evidence']['1']['detail'].split('. ', 1)[1]}
    else:
        ids, starts = [row['id'] for row in data['lines']], data['numbered_line_ids'] or [data['lines'][0]['id']]
        ends = [ids[ids.index(start) - 1] for start in starts[1:]] + ids[-1:]
        result = {'steps': [{'first': first, 'last': last, 'facts': None} for first, last in zip(starts, ends)]}
    return httpx.Response(200, json={'done': True, 'done_reason': 'stop', 'message': {
        'role': 'assistant', 'content': json.dumps(result, ensure_ascii=False)}})


def off(request):
    raise httpx.ConnectError('꺼짐')


def three(step):
    return step['title'], step['detail'], step['caution']


class WebTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fastapi.testclient import TestClient
        cls.web = TestClient(main.app, base_url='http://localhost')
        done = cls.web.post('/api/login', json={'username': 'reviewer', 'password': 'Test-Only-1234'})
        assert done.is_success, done.text

    def setUp(self):
        self.use_ai(answer)
        for name, value in (('Hybrid', lambda connect: None), ('read_image', lambda pdf, page, text: None)):
            self.enterContext(mock.patch.object(llm.module, name, value))
        self.enterContext(mock.patch.object(manuals, 'wait_for_ai', return_value=False))

    def use_ai(self, handler):
        self.enterContext(mock.patch.object(llm.module, 'client', lambda: OllamaClient(transport=httpx.MockTransport(handler))))

    def upload(self, *pages):
        path = FOLDER / 'manual.pdf'
        write_pdf(path, pages or [LINES])
        done = self.web.post('/api/manuals', data={'process': '덮개 조립', 'version': '1', 'revision_date': '2026-12-01'},
                             files={'file': ('manual.pdf', path.read_bytes(), 'application/pdf')})
        self.assertTrue(done.is_success, done.text)
        self.key = done.json()['id']
        while manuals.convert_next():
            pass
        return self.read()

    def read(self):
        return self.web.get(f'/api/manuals/{self.key}').json()

    def stored(self):
        return store.one('SELECT outline FROM wisync.manuals WHERE manual_id=%s', (self.key,))['outline']

    def save(self, steps, **options):
        return self.web.put(f'/api/manuals/{self.key}/review', json={'steps': steps, 'revision': self.read()['revision'], **options})

    def ask(self, question):
        done = self.web.post('/api/questions', json={'manual': int(self.key), 'question': question})
        self.assertEqual(done.status_code, 200, done.text)
        return done.json()

    def course(self):
        """승인한 매뉴얼로 교육 자료를 만든다."""
        def content(manual, steps, video, progress, sample):
            self.given = steps
            video.write_bytes(b'video')
            return {'scenes': [{'no': step['no'], 'start': index, 'end': index + 1} for index, step in enumerate(steps)], 'seconds': 4,
                    'quiz': [{'prompt': '문제', 'choices': ['가', '나'], 'correct': 0, 'explanation': '', 'step': steps[0]['no']}]}

        with mock.patch.object(llm, 'can_generate', True), mock.patch.object(llm, 'content_of', content):
            course = self.web.post(f'/api/manuals/{self.key}/generate').json()['id']
            courses.build(int(course))
        checks = {one['id']: one['ok'] for one in self.web.get(f'/api/courses/{course}/checks').json()['checks']}
        return self.web.get(f'/api/courses/{course}').json()['body'], checks


class ReviewTest(WebTest):
    def setUp(self):
        super().setUp()
        self.manual = self.upload()
        self.steps = self.manual['outline']

    def changed(self, place, **values):
        return [{**step, **values} if index == place else step for index, step in enumerate(self.steps)]

    def saved(self, steps, **options):
        done = self.save(steps, **options)
        self.assertEqual(done.status_code, 200, done.text)
        self.steps = done.json()['outline']
        return self.steps

    def refused(self, steps, message, **options):
        before = self.read()
        done = self.save(steps, **options)
        self.assertEqual(done.status_code, 400, done.text)
        self.assertIn(message, done.json()['detail'])
        self.assertEqual(self.read(), before)

    def test_upload_is_divided_in_three(self):
        self.assertEqual((self.manual['status'], self.manual['error']), ('draft', ''))
        self.assertEqual([three(step) for step in self.steps], PARTS)
        self.assertEqual(self.stored(), self.steps)  # 새로 정리한 매뉴얼에는 화면용 값이 붙지 않는다

    def test_title_and_caution_cannot_be_changed(self):
        for place, (title, _, caution) in enumerate(PARTS):
            for key, name, value in (('title', '제목은', title), ('caution', '주의사항은', caution)):
                for text in (value + ' 고침', '' if value else '새 글'):
                    if caution or text:
                        with self.subTest(place=place, key=key, text=text):
                            self.refused(self.changed(place, **{key: text}), f'{place + 1}단계의 {name} 원문 그대로')
        self.assertEqual(self.saved(self.changed(1, title='')), self.manual['outline'])  # 비워 보내면 원문에서 다시 채운다

    def test_cutting_the_source_cannot_drop_a_caution(self):
        """원문 근거는 행 단위로 저장하고, 주의사항이 어느 단계에도 남지 않으면 저장하지 않는다."""
        for quote in (LINES[3], 'M8 볼트를'):  # 주의사항 행을 뺀 근거
            self.refused(self.changed(BOLT, quote=quote), f'주의사항이 빠졌어요: 「{LINES[4]}」')
        self.refused(self.changed(CAUTIONS, quote=LINES[6]), f'주의사항이 빠졌어요: 「{LINES[7]}」')
        for quote in ('전원을', '끈다. ※ 젖은 손', '덮개 분리 1) 전원을 끈다.'):  # 행 가운데를 자른 근거
            with self.subTest(quote):
                step = self.saved(self.changed(0, quote=quote))[0]
                self.assertEqual(three(step), PARTS[0])
                self.assertIn(LINES[1], step['quote'])

    def test_caution_can_move_to_another_step(self):
        steps = self.changed(BOLT, quote=LINES[3])
        blank = {**self.steps[0], 'title': '', 'detail': '', 'caution': ''}
        saved = self.saved([*steps, {**blank, 'quote': '과토크'}])
        self.assertEqual([three(step) for step in saved], [*PARTS[:BOLT], (*PARTS[BOLT][:2], ''), PARTS[CAUTIONS], (LINES[4], '', LINES[4])])

    def test_step_added_from_a_used_source(self):
        """이미 쓴 근거로 단계를 더해도 원래 단계를 고친 것으로 보지 않는다."""
        blank = {**self.steps[0], 'title': '', 'detail': '와셔를 끼운다.', 'caution': ''}
        saved = self.saved([blank, *self.steps])
        self.assertEqual([three(step) for step in saved], [(PARTS[0][0], '와셔를 끼운다.', PARTS[0][2]), *PARTS])

    def test_content_can_be_changed(self):
        saved = self.saved(self.changed(1, detail='2) 볼트를 모두 푼다.'))
        self.assertEqual([three(step) for step in saved], [*PARTS[:1], ('덮개 분리', '2) 볼트를 모두 푼다.', ''), *PARTS[2:]])
        log = self.web.get(f'/api/manuals/{self.key}/review-log.csv').text.splitlines()
        self.assertEqual((len(log), log[1].split(',')[2:8]), (2, ['수정', '2', '덮개 분리', '내용', '2) 볼트를 푼다.', '2) 볼트를 모두 푼다.']))
        self.refused(self.changed(1, detail='  '), '2단계의 내용을 적어 주세요.')

    def test_new_value_keeps_the_title_and_shows_the_content(self):
        """내용의 값을 고쳐도 제목은 그대로 저장되고, 교육 자료에는 옛 값이 적힌 제목 대신 고친 내용이 들어간다."""
        changed = {'detail': '2. M8 볼트를 15 N·m로 조인다.'}
        done = self.save(self.changed(BOLT, **changed))
        self.assertEqual((done.status_code, [one['value'] for one in done.json()['mismatches']]), (422, ['15 N·m']))
        step = self.saved(self.changed(BOLT, **changed, confirmed={'15 N·m': '설계 변경'}), approve=True)[BOLT]
        shown = 'M8 볼트를 15 N·m로 조인다.'
        self.assertEqual((step['title'], step['shown_title'], step['caution']), (PARTS[BOLT][0], shown, PARTS[BOLT][2]))
        self.assertNotIn('shown_title', self.stored()[BOLT])
        body, checks = self.course()
        want = [*PARTS[:BOLT], (shown, changed['detail'], PARTS[BOLT][2]), PARTS[CAUTIONS]]
        for steps in (self.given, body['study_steps'], body['scenes']):
            self.assertEqual([three(step) for step in steps], want)
        self.assertEqual((checks['scenes'], checks['confirmed']), (True, True))

    def test_added_or_moved_step_is_read_from_the_source(self):
        """단계를 더하거나 원문 근거를 바꾸면, 보낸 글이 아니라 원문에서 제목과 주의사항을 가져온다."""
        blank = {**self.steps[0], 'title': '지어낸 제목', 'caution': '지어낸 주의', 'detail': ''}
        saved = self.saved([*self.steps, {**blank, 'quote': '\n'.join(LINES[3:5])}])
        self.assertEqual(three(saved[-1]), PARTS[BOLT])
        moved = {**saved[-1], 'quote': LINES[2], 'title': '지어낸 제목', 'caution': '지어낸 주의', 'detail': '볼트를 푼다.'}
        self.assertEqual(three(self.saved([*saved[:-1], moved])[-1]), ('덮개 분리', '볼트를 푼다.', ''))
        self.assertEqual(three(self.saved([*self.steps, {**blank, 'quote': LINES[6]}])[-1]), ('주의사항', '', LINES[6]))
        self.refused([*self.steps, {**blank, 'quote': '원문에 없는 글'}], '원문 근거가')
        self.refused([*self.steps, {**blank, 'quote': ' | '}], '원문 근거를 적어 주세요.')

    def test_step_with_only_a_caution_can_be_approved(self):
        self.assertEqual(self.steps[CAUTIONS]['detail'], '')
        done = self.save(self.steps, approve=True)
        self.assertEqual((done.status_code, done.json()['status']), (200, 'approved'), done.text)
        self.assertEqual([three(step) for step in done.json()['outline']], PARTS)


class OldManualTest(WebTest):
    """나누기 전에 정리한 매뉴얼. 내용에 주의사항이 섞여 있고, 제목과 주의사항을 고쳤을 수도 있다."""

    def setUp(self):
        super().setUp()
        self.old = [{**step, 'detail': step['quote'], 'caution': ''} for step in self.upload()['outline']]
        self.old[0]['caution'] = '젖은 손으로 만지지 말 것'
        self.store(self.old)

    def store(self, outline, status='draft'):
        store.execute('UPDATE wisync.manuals SET outline=%s, status=%s WHERE manual_id=%s', (store.as_json(outline), status, self.key))

    def test_cautions_are_taken_out_of_the_content(self):
        shown = self.read()['outline']
        self.assertEqual([three(step) for step in shown], PARTS)
        self.assertFalse(any('source_differs' in step for step in shown))
        self.assertEqual(self.stored(), self.old)  # 읽기만 해서는 저장된 글이 바뀌지 않는다
        self.assertEqual(self.save([{**shown[0], 'caution': '다른 주의'}, *shown[1:]]).status_code, 400)
        done = self.save(shown)
        self.assertEqual(done.status_code, 200, done.text)
        self.assertEqual([three(step) for step in self.stored()], PARTS)

    def test_own_words_stay_in_the_content(self):
        """원문에 없는 문장은 사람이 내용에 적은 것이라 주의사항으로 옮겨 잠그지 않는다."""
        detail = self.old[1]['detail'] + '\n주의: 볼트를 잃어버리지 않는다.'
        self.store([self.old[0], {**self.old[1], 'detail': detail}, self.old[2]])
        self.assertEqual(three(self.read()['outline'][1]), ('덮개 분리', detail, ''))

    def test_changed_title_and_caution_can_be_read_again(self):
        """잠그기 전에 고친 제목과 주의사항은 원문과 다르다고 알리고, 둘 다 비워 보내면 원문에서 채운다."""
        steps = [self.old[0], self.old[1], {**self.old[BOLT], 'title': '볼트 조이기', 'detail': PARTS[BOLT][1], 'caution': '살살 조인다', 'issues': ['확인할 것']}]
        self.store([{**steps[0], 'detail': PARTS[0][1], 'caution': ''}, *steps[1:]], 'needs_review')
        shown = self.read()['outline']
        self.assertEqual([step.get('source_differs') for step in shown], [['caution'], None, ['title', 'caution']])
        done = self.save([{**step, 'title': '', 'caution': ''} for step in shown])
        self.assertEqual(done.status_code, 200, done.text)
        shown = done.json()['outline']
        self.assertEqual([three(step) for step in shown], PARTS[:CAUTIONS])
        self.assertEqual((shown[BOLT]['issues'], done.json()['status']), (['확인할 것'], 'needs_review'))  # 확인할 항목은 남는다
        self.assertFalse(any('source_differs' in step for step in shown))
        log = self.web.get(f'/api/manuals/{self.key}/review-log.csv').text
        self.assertIn('수정,3,M8 볼트를 12 N·m로 조인다.,주의사항,살살 조인다,주의: 과토크 금지.', log)

    def test_course_approved_before_does_not_repeat_the_caution(self):
        steps = [{**step, 'caution': caution} for step, (_, _, caution) in zip(self.old, PARTS)]
        self.store(steps, 'approved')
        store.execute('INSERT INTO wisync.approved_outlines(manual_id, revision, outline) VALUES (%s, 1, %s)', (self.key, store.as_json(steps)))
        store.execute('UPDATE wisync.manuals SET revision=1 WHERE manual_id=%s', (self.key,))
        body, checks = self.course()
        self.assertEqual([(scene['detail'], scene['caution']) for scene in body['scenes']], [(step['quote'], '') for step in steps])
        self.assertTrue(checks['scenes'])


class AiTest(WebTest):
    def test_waits_while_the_ai_is_off(self):
        """AI가 꺼져 있으면 글자만 읽어 두고 기다리다가, 켜지면 서버를 다시 켜지 않아도 정리한다."""
        self.use_ai(off)
        manual = self.upload()
        self.assertEqual((manual['status'], manual['outline'], len(manual['sections'])), ('llm_wait', [], 1))
        self.assertEqual(self.save([]).status_code, 409)
        self.use_ai(lambda request: answer(request) if request.url.path == '/api/tags' else off(request))
        manuals.convert_next()  # 정리하는 중에 꺼졌다
        self.assertEqual(self.read()['status'], 'llm_wait')
        self.use_ai(answer)
        manuals.convert_next()
        self.assertEqual([three(step) for step in self.read()['outline']], PARTS)

    def test_other_errors_are_not_waited_for(self):
        self.use_ai(lambda request: answer(request) if request.url.path == '/api/tags' else httpx.Response(500))
        with self.assertLogs(level='WARNING'):
            manual = self.upload()
        self.assertEqual((manual['status'], manual['outline']), ('unreadable', []))

    def test_unread_part_is_named_and_the_rest_is_kept(self):
        """한 쪽을 끝내 읽지 못해도 나머지 단계는 남긴다. 빠진 곳을 알리고, 확인하기 전에는 승인되지 않는다."""
        self.use_ai(lambda request: httpx.Response(500) if '볼트를 푼다' in request.content.decode() else answer(request))
        manual = self.upload(['1. 덮개를 연다.'], ['2. 볼트를 푼다.', '주의: 장갑을 낀다.'], ['3. 덮개를 닫는다.'])
        self.assertEqual([step['quote'] for step in manual['outline']], ['1. 덮개를 연다.', '3. 덮개를 닫는다.'])
        self.assertEqual((manual['status'], manual['error'].split(':')[0]), ('needs_review', 'PDF 2쪽 1~2행'))
        self.assertEqual([step['issues'] for step in manual['outline']], [[], [AFTER_UNREAD]])
        self.assertEqual(self.save(manual['outline'], approve=True).status_code, 409)

    def test_text_in_a_picture_is_read_and_must_be_checked(self):
        """글자가 없는 쪽은 AI가 그림에서 읽는다. 읽은 단계는 원문과 대조할 때까지 승인되지 않는다."""
        seen = {'locator': 'PDF 2쪽 이미지 판독', 'text': '3. 라벨을 붙인다.\n주의: 삐뚤게 붙이지 말 것.'}
        with mock.patch.object(llm.module, 'read_image', lambda pdf, page, text: seen if page == 2 else None):
            manual = self.upload(LINES, [{'image': (0, 0, 595, 842)}])
        step = manual['outline'][-1]
        self.assertEqual(three(step), ('라벨을 붙인다.', '3. 라벨을 붙인다.', '주의: 삐뚤게 붙이지 말 것.'))
        self.assertEqual((step['locator'], step['issues'], step['source_detail']), (seen['locator'], [IMAGE_REVIEW_ISSUE], step['detail']))
        self.assertEqual((manual['status'], self.save(manual['outline'], approve=True).status_code), ('needs_review', 409))

    def test_question_keeps_the_caution_as_written(self):
        self.upload()
        found = self.ask('M8 볼트 토크는?')
        self.assertEqual((found['answer'], found['generated'], found['cautions_only']), ('M8 볼트를 12 N·m로 조인다.', True, False))
        self.assertEqual([(one['step'], *three(one), one['checks']) for one in found['sources']], [(3, *PARTS[BOLT], [])])
        found = self.ask('주의사항 알려줘')
        self.assertEqual((found['generated'], found['cautions_only']), (False, True))
        self.assertEqual([(one['step'], one['caution']) for one in found['sources']], [(1, PARTS[0][2]), (3, PARTS[BOLT][2]), (4, PARTS[CAUTIONS][2])])
        found = self.ask('작업 순서 알려줘')
        self.assertEqual((found['generated'], found['cautions_only'], [three(one) for one in found['sources']]), (False, False, PARTS))


class StepRuleTest(unittest.TestCase):
    def test_size_written_only_in_the_title(self):
        """규격이 제목에만 있어도 원문 근거를 바꿀 수 있다. 규격을 고치면 내용에 적어야 한다."""
        rows = ['1. M8 볼트 체결', '볼트를 끝까지 조인다.', '와셔를 확인한다.']
        section = {'locator': 'PDF 1쪽', 'text': '\n'.join(rows)}
        step = llm.Step(title='M8 볼트 체결', detail=rows[1], spec='M8', quote='\n'.join(rows[:2]), locator=section['locator']).model_dump()
        (saved,), wrong, _ = reviews.check_steps([step], [{**step, 'quote': section['text']}], [section])
        self.assertEqual((saved, wrong), ({**step, 'quote': section['text']}, []))
        with self.assertRaisesRegex(reviews.HTTPException, '규격과 내용이 달라요'):
            reviews.check_steps([step], [{**step, 'spec': 'M10'}], [section])

    def test_numbers_in_table_headers_are_source_values(self):
        section = {'locator': 'PDF 1쪽 1번 표', 'text': '번호 | 작업내용 | 2차 토크 | 주의사항 | 비고\n1 | 볼트를 조인다. | 12 N·m | 과토크 금지 | '}
        quote = section['text'].splitlines()[1]
        parts = reviews.parts_of(section, quote)
        self.assertEqual((parts.title, parts.detail, parts.caution), ('볼트를 조인다.', '작업내용: 볼트를 조인다.\n2차 토크: 12 N·m', '과토크 금지'))
        step = llm.Step(title=parts.title, detail=parts.detail, caution=parts.caution, quote=quote, locator=section['locator']).model_dump()
        self.assertEqual(reviews.check_steps([step], [step], [section], True), ([step], [], []))
        _, wrong, _ = reviews.check_steps([step], [{**step, 'detail': step['detail'].replace('12', '15')}], [section])
        self.assertEqual([one['value'] for one in wrong], ['15 N·m'])


if __name__ == '__main__':
    unittest.main()

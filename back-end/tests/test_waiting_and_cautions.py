"""AI 기다리기, 주의사항 그대로 답하기, 예전 매뉴얼 나누기, 교육 자료의 제목 시험. 임시 PostgreSQL과 대역 AI만 쓴다.

실행: python -B -m unittest discover -s back-end/tests
"""
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

import httpx

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
import test_scan_pdf as scan  # noqa: E402
from ai.llm.local import OllamaClient  # noqa: E402
from scan_pages import FULL, lines  # noqa: E402

LINES = ['1. 덮개 분리', '1) 전원을 끈다. ※ 젖은 손으로 만지지 말 것', '2) 볼트를 푼다.',
         '2. M8 볼트를 12 N·m로 조인다.', '주의: 과토크 금지.', '주의사항', '- 보호구를 착용한다.', '- 장갑을 낀다.']
PARTS = [('덮개 분리', '1) 전원을 끈다.', '※ 젖은 손으로 만지지 말 것'), ('덮개 분리', '2) 볼트를 푼다.', ''),
         ('M8 볼트를 12 N·m로 조인다.', '2. M8 볼트를 12 N·m로 조인다.', '주의: 과토크 금지.'),
         ('주의사항', '', '- 보호구를 착용한다.\n- 장갑을 낀다.')]
BOLT = 2  # PARTS에서의 자리
SERVER = {path.stem for path in HERE.parent.glob('*.py')}


def forget():
    """서버 모듈은 불러올 때 데이터베이스에 연결한다. 앞 시험의 것을 버리고 새로 불러오게 한다."""
    for name in SERVER & set(sys.modules):
        del sys.modules[name]


def setUpModule():
    forget()
    unittest.addModuleCleanup(forget)
    scan.setUpModule()


def three(step):
    return step['title'], step['detail'], step['caution']


class StandIn(scan.StandIn):
    """질문에도 답하는 대역 AI. on이 False면 꺼진 것이고, dies를 적으면 그것이 든 첫 물음에서 꺼진다(lines 단계, page 그림, pairs 값 비교)."""
    on, dies, installed, code = True, None, True, 200

    def __call__(self, request):
        data = json.loads(json.loads(request.content)['messages'][1]['content']) if request.content else {}
        if self.dies in data:
            self.on, self.dies = False, None
        if not self.on:
            raise httpx.ConnectError('꺼짐')
        if request.url.path == '/api/tags':
            return super().__call__(request) if self.installed else httpx.Response(200, json={'models': []})
        if self.code != 200:
            return httpx.Response(self.code)
        if 'question' in data:
            return scan.reply({'evidence_ids': [1], 'answer': data['evidence']['1']['detail'].split('. ', 1)[1]})
        return super().__call__(request)


class Case(scan.ScanCase):
    def setUp(self):
        super().setUp()
        self.ai = StandIn(default=scan.SCAN)
        self.waits = self.enterContext(mock.patch.object(scan.manuals, 'wait_for_ai', return_value=False))
        self.enterContext(mock.patch.object(scan.llm.module, 'Hybrid', lambda connect: None))
        scan.store.execute("UPDATE wisync_server.manual_work SET deleted_at=now() WHERE deleted_at IS NULL")  # 앞 시험에서 기다리던 것
        scan.manuals.ai_off.clear()

    def stored(self):
        return scan.store.one('SELECT outline FROM wisync.manuals WHERE manual_id=%s', (self.key,))['outline']

    def ask(self, question):
        done = scan.web.post('/api/questions', json={'manual': int(self.key), 'question': question})
        self.assertEqual(done.status_code, 200, done.text)
        return done.json()

    def course(self):
        """승인한 매뉴얼로 교육 자료를 만든다."""
        def content(manual, steps, video, progress, sample):
            self.given = steps
            video.write_bytes(b'video')
            return {'scenes': [{'no': step['no'], 'start': index, 'end': index + 1} for index, step in enumerate(steps)], 'seconds': 4,
                    'quiz': [{'prompt': '문제', 'choices': ['가', '나'], 'correct': 0, 'explanation': '', 'step': steps[0]['no']}]}

        with mock.patch.object(scan.llm, 'can_generate', True), mock.patch.object(scan.llm, 'content_of', content):
            course = scan.web.post(f'/api/manuals/{self.key}/generate').json()['id']
            scan.courses.build(int(course))
        checks = {one['id']: one['ok'] for one in scan.web.get(f'/api/courses/{course}/checks').json()['checks']}
        return scan.web.get(f'/api/courses/{course}').json()['body'], checks


class WaitTest(Case):
    def test_waits_while_the_ai_is_off(self):
        """AI가 꺼져 있으면 실패로 알리지 않고 기다리다가, 켜지면 서버를 다시 켜지 않아도 정리한다."""
        self.ai.on = False
        doc = self.upload([lines(60, *LINES)])
        self.assertEqual((doc['status'], doc['error'], doc['outline'], doc['ahead'], self.waits.call_count), ('llm_wait', '', [], 0, 1))
        self.assertEqual(self.put(doc, []).status_code, 409)
        self.ai.on = True
        doc = self.convert()
        self.assertEqual((doc['status'], doc['error']), ('draft', ''))
        self.assertEqual([three(step) for step in doc['outline']], PARTS)

    def test_scan_waits_and_is_read_when_the_ai_is_on(self):
        self.ai.on = False
        doc = self.upload([[FULL], [FULL]])
        self.assertEqual((doc['status'], doc['error'], self.ai.read), ('llm_wait', '', []))
        self.ai.on = True
        doc = self.convert()
        self.assertEqual((doc['status'], self.ai.read), ('needs_review', [1, 2]))
        self.assertTrue(all(step['from_image'] for step in doc['outline']))

    def test_ai_that_dies_halfway_starts_again(self):
        """글을 정리하거나 그림을 읽거나 값을 견주는 중에 꺼져도 처음부터 다시 한다."""
        values = [lines(60, f'{n}. 덮개를 조립한다.', f'덮개 볼트를 {n} N·m로 조인다.') for n in (1, 2)]
        for dies, pages, wanted in (('lines', [lines(60, *LINES)], []), ('page', [lines(60, *LINES), [FULL]], [2]), ('pairs', values, [])):
            with self.subTest(dies):
                self.ai.dies, self.ai.read = dies, []
                doc = self.upload(pages)
                self.assertEqual((doc['status'], doc['error'], doc['progress'], self.ai.read, self.ai.dies), ('llm_wait', '', '', [], None))
                self.ai.on = True
                doc = self.convert()
                self.assertIn(doc['status'], ('draft', 'needs_review'))
                self.assertEqual(self.ai.read, wanted)

    def test_missing_model_waits_and_says_why(self):
        self.ai.installed = False
        self.assertEqual(self.upload([lines(60, *LINES)])['status'], 'llm_wait')
        with mock.patch.object(sys.modules['questions'], 'client', scan.llm.module.client()):
            self.assertIn('AI 모델이 설치되지 않았어요', scan.web.get('/api/llm').json()['problem'])

    def test_other_errors_are_told_not_waited_for(self):
        self.ai.code = 500
        with self.assertLogs(level='WARNING'):
            doc = self.upload([lines(60, *LINES)])
        self.assertEqual((doc['status'], doc['outline'], self.waits.call_count), ('unreadable', [], 0))
        self.assertTrue(doc['error'])

    def test_example_goes_first_while_the_ai_is_off(self):
        self.ai.on = False
        self.upload([lines(60, *LINES)])
        first = self.key
        step = scan.llm.Step(title='볼트를 푼다.', detail='볼트를 푼다.', quote=LINES[2], locator='PDF 1쪽').model_dump()
        with mock.patch.object(scan.llm, 'sample_outline', return_value={'steps': [step], 'note': ''}):
            shown = scan.manuals.save_upload(scan.write_pdf([lines(60, *LINES)]), 'manual.pdf', '예시', '1', '2026-12-01', self.owner(), 'sample')
            self.assertEqual((shown['status'], shown['ahead']), ('waiting', 1))  # 다시 확인하기 전에는 앞에 하나가 있다
            self.key = shown['id']
            self.assertEqual(self.convert()['status'], 'draft')
        self.key = first
        self.assertEqual(self.get()['status'], 'llm_wait')

    def owner(self):
        return scan.store.one('SELECT owner_account_id AS id FROM wisync.manuals WHERE manual_id=%s', (self.key,))['id']

    def test_upload_and_retry_look_again(self):
        """마지막으로 봤을 때 꺼져 있었어도, 올린 바로 뒤에는 꺼졌다고 하지 않는다."""
        self.ai.on = False
        self.upload([lines(60, *LINES)])
        self.assertTrue(scan.manuals.ai_off.is_set())
        self.ai.on = True
        self.assertEqual(self.upload([lines(60, *LINES)], convert=False)['status'], 'waiting')
        self.assertEqual(self.convert()['status'], 'draft')
        self.ai.code = 500
        with self.assertLogs(level='WARNING'):
            self.assertEqual(self.upload([lines(60, *LINES)])['status'], 'unreadable')
        self.ai.code, self.ai.on = 200, False
        self.assertEqual(scan.web.post(f'/api/manuals/{self.key}/retry').json()['status'], 'waiting')
        self.assertEqual(self.convert()['status'], 'llm_wait')


class LookAgainTest(unittest.TestCase):
    def test_waiting_ends_at_once_for_a_new_upload(self):
        scan.manuals.wake.set()
        self.assertTrue(scan.manuals.wait_for_ai())
        self.assertFalse(scan.manuals.wake.is_set())


class QuestionTest(Case):
    def test_question_keeps_the_caution_as_written(self):
        self.upload([lines(60, *LINES)])
        found = self.ask('M8 볼트 토크는?')
        self.assertEqual((found['answer'], found['generated'], found['cautions_only']), ('M8 볼트를 12 N·m로 조인다.', True, False))
        self.assertEqual([(one['step'], *three(one), one['checks']) for one in found['sources']], [(3, *PARTS[BOLT], [])])
        found = self.ask('주의사항 알려줘')
        self.assertEqual((found['generated'], found['cautions_only']), (False, True))
        self.assertEqual([(one['step'], one['caution']) for one in found['sources']], [(1, PARTS[0][2]), (3, PARTS[BOLT][2]), (4, PARTS[3][2])])
        found = self.ask('작업 순서 알려줘')
        self.assertEqual((found['generated'], found['cautions_only'], [three(one) for one in found['sources']]), (False, False, PARTS))


class OldManualTest(Case):
    """나누기 전에 정리한 매뉴얼. 내용에 제목과 주의사항이 섞여 있다."""

    def setUp(self):
        super().setUp()
        self.old = [{**step, 'detail': step['quote'], 'caution': ''} for step in self.upload([lines(60, *LINES)])['outline']]
        self.old[0]['caution'] = '젖은 손으로 만지지 말 것'
        self.write(self.old)

    def write(self, outline, status='draft'):
        keys = scan.llm.Step.model_fields
        self.old = [{key: step[key] for key in keys} for step in outline]
        scan.store.execute('UPDATE wisync.manuals SET outline=%s, status=%s WHERE manual_id=%s', (scan.store.as_json(self.old), status, self.key))

    def test_cautions_are_taken_out_of_the_content(self):
        doc = self.get()
        self.assertEqual([three(step) for step in doc['outline']], PARTS)
        self.assertEqual(self.stored(), self.old)  # 읽기만 해서는 저장된 글이 바뀌지 않는다
        self.refused(doc, 0, '주의사항은 원문 글자를 그대로', caution='다른 주의')
        self.refused(doc, 1, '제목은 원문 글자를 그대로', title='다른 제목')
        steps = [dict(step) for step in doc['outline']]
        steps[1]['detail'] = '2) 볼트를 모두 푼다.'
        self.saved(doc, steps)
        self.assertEqual([three(step) for step in self.stored()], [PARTS[0], ('덮개 분리', '2) 볼트를 모두 푼다.', ''), *PARTS[2:]])
        self.assertEqual([(row['항목'], row['전 값'], row['새 값']) for row in self.log()], [('작업 설명', '2) 볼트를 푼다.', '2) 볼트를 모두 푼다.')])

    def test_saving_without_a_change_keeps_the_approval(self):
        self.write(self.old, 'approved')
        doc = self.get()
        self.assertEqual(self.saved(doc, doc['outline']), doc)
        self.assertEqual((doc['status'], self.stored()), ('approved', self.old))

    def test_own_words_stay_in_the_content(self):
        """원문에 없는 문장은 사람이 내용에 적은 것이라 주의사항으로 옮겨 잠그지 않는다."""
        detail = self.old[1]['detail'] + '\n주의: 볼트를 잃어버리지 않는다.'
        self.write([self.old[0], {**self.old[1], 'detail': detail}, *self.old[2:]])
        self.assertEqual(three(self.get()['outline'][1]), ('덮개 분리', detail, ''))

    def test_question_shows_the_divided_step(self):
        found = self.ask('작업 순서 알려줘')
        self.assertEqual([three(one) for one in found['sources']][:BOLT + 1], PARTS[:BOLT + 1])
        self.assertFalse(any(one['checks'] for one in found['sources']))

    def test_approved_course_is_left_as_it_was(self):
        """이미 승인한 내용은 나누지 않는다. 만들어 둔 자료와 견준 결과가 바뀌면 안 된다."""
        self.write(self.old, 'approved')
        scan.store.execute('INSERT INTO wisync.approved_outlines(manual_id, revision, outline) VALUES (%s, 1, %s)', (self.key, scan.store.as_json(self.old)))
        scan.store.execute('UPDATE wisync.manuals SET revision=1 WHERE manual_id=%s', (self.key,))
        body, checks = self.course()
        self.assertEqual([scene['detail'] for scene in body['scenes']], [step['quote'] for step in self.old])
        self.assertTrue(checks['scenes'])


class SourceTest(unittest.TestCase):
    """아무도 고치지 않은 단계에는 원문과 다르다고 하지 않고, 고친 값은 알린다."""

    def found(self, text, locator='PDF 1쪽', steps=None, **change):
        sections = [{'locator': locator, 'text': text}]
        steps = scan.llm.module.manuals.analyze_sections(sections, OllamaClient(transport=httpx.MockTransport(StandIn())))[0]
        source = scan.llm.source_of(sections)
        for step in steps:
            self.assertEqual(sys.modules['values'].differences(step, source(step)), [], step)
        step = steps[-1]
        for name, (old, new) in change.items():
            self.assertIn(old, step[name])
            step[name] = step[name].replace(old, new)
        return [value for value, _ in sys.modules['values'].differences(step, source(step))]

    def test_unit_written_only_in_the_table_header(self):
        table = '순번 | 작업내용 | 토크(N·m) | 온도(℃) | 주의사항\n1 | 브래킷 고정 | 12 | 25 | 과토크 금지\n2 | 커버 체결 | 4 | 120 | '
        self.assertEqual(self.found(table, 'PDF 1쪽 1번 표'), [])
        self.assertEqual(self.found(table, 'PDF 1쪽 1번 표', detail=(': 4', ': 40')), ['40 N·m'])
        self.assertEqual(self.found(table, 'PDF 1쪽 1번 표', detail=('120', '12')), ['12 °C'])

    def test_number_written_in_the_table_header(self):
        table = '순번 | 작업내용 | 1차 토크 | 2차 토크\n1 | 헤드 볼트를 조인다. | 20 N·m | 45 N·m'
        self.assertEqual(self.found(table, 'PDF 1쪽 1번 표'), [])
        self.assertTrue(self.found(table, 'PDF 1쪽 1번 표', detail=('45', '54')))
        self.assertTrue(self.found(table, 'PDF 1쪽 1번 표', detail=('1차 토크: 20 N·m\n2차 토크: 45 N·m', '1차 토크: 45 N·m\n2차 토크: 20 N·m')))

    def test_value_in_the_heading_above(self):
        text = '1. M8 볼트 체결 (12 N·m)\n1) 와셔를 끼운다.\n2) 볼트를 25 mm 깊이로 조인다.'
        self.assertEqual(self.found(text), [])
        self.assertEqual(self.found(text, detail=('25', '52')), ['52 mm'])

    def test_locked_title_does_not_hide_a_change(self):
        """제목은 원문 그대로 남으므로, 내용에서만 빠진 값과 '하지 않는다'도 알린다."""
        self.assertEqual(self.found('1. 토크는 25 N·m를 넘지 않는다.', detail=('넘지 않는다', '넘는다')), ['"넘지 않는다"'])
        self.assertEqual(self.found('1. 볼트를 12 N·m로 조인다.', detail=(' 12 N·m로', '')), ['12 N·m (원문에만 있음)'])

    def test_without_the_rules_only_the_quote_is_compared(self):
        step = scan.llm.Step(title='커버 체결', detail='토크(N·m): 4', quote='2 | 커버 체결 | 4', locator='PDF 1쪽 1번 표').model_dump()
        self.assertEqual([value for value, _ in sys.modules['values'].differences(step)], ['4 N·m'])


class LessonTitleTest(Case):
    def test_new_value_keeps_the_title_and_shows_the_content(self):
        """내용의 값을 고쳐도 제목은 그대로 저장되고, 교육 자료에는 옛 값이 적힌 제목 대신 고친 내용이 들어간다."""
        doc = self.upload([lines(60, *LINES)])
        steps = [dict(step) for step in doc['outline']]
        steps[BOLT].update(detail='2. M8 볼트를 15 N·m로 조인다.')
        done = self.put(doc, steps)
        self.assertEqual((done.status_code, [one['value'] for one in done.json()['mismatches']]), (422, ['15 N·m']))
        steps[BOLT]['confirmed'] = {'15 N·m': '설계 변경'}
        saved = self.saved(doc, steps, approve=True)
        self.assertEqual(three(saved['outline'][BOLT]), (PARTS[BOLT][0], steps[BOLT]['detail'], PARTS[BOLT][2]))
        body, checks = self.course()
        want = [*PARTS[:BOLT], ('M8 볼트를 15 N·m로 조인다.', steps[BOLT]['detail'], PARTS[BOLT][2]), PARTS[3]]
        for shown in (self.given, body['scenes']):
            self.assertEqual([three(step) for step in shown], want)
        self.assertEqual((checks['scenes'], checks['confirmed']), (True, True))

    def test_title_with_the_same_value_is_kept(self):
        self.saved(doc := self.upload([lines(60, *LINES)]), doc['outline'], approve=True)
        self.course()
        self.assertEqual([three(step) for step in self.given], PARTS)


if __name__ == '__main__':
    unittest.main()

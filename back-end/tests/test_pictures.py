"""단계의 그림 번호 시험: 저장, 승인, 다른 매뉴얼의 번호, 똑같은 줄, 예전 매뉴얼. 임시 PostgreSQL과 대역 AI만 쓴다.

실행: python -B -m unittest discover -s back-end/tests
"""
import io
import json
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

sys.path.insert(0, str(Path(__file__).parent))
import test_waiting_and_cautions as base  # noqa: E402
from scan_pages import lines, write_pdf  # noqa: E402

scan, setUpModule = base.scan, base.setUpModule
BOX = (36, 72.5, 300.25, 400)


def add(*args):
    return sys.modules['pictures'].add(*args)


class PictureTest(base.Case):
    def setUp(self):
        super().setUp()
        self.other = self.upload([lines(60, *base.LINES)])['id']
        self.doc = self.upload([lines(60, *base.LINES)])

    def steps(self, doc=None, **changes):
        steps = json.loads(json.dumps((doc or self.doc)['outline']))
        steps[0].update(changes)
        return steps

    def approved(self):
        return scan.store.one('SELECT outline FROM wisync.approved_outlines WHERE manual_id=%s ORDER BY revision DESC LIMIT 1', (self.key,))['outline']

    def test_same_row_gives_the_same_number(self):
        first = add(self.key, 1, BOX, '작업 위치')
        self.assertEqual(add(self.key, 1, BOX, ' 작업 위치 '), first)
        self.assertEqual(add(self.key, 1, (36.001, 72.504, 300.249, 400), '작업 위치'), first)  # 반올림하면 같은 자리
        renamed = add(self.key, 1, BOX, '볼트 위치')
        self.assertNotEqual(renamed, first)
        self.assertEqual(add(self.key, 1, BOX, '작업 위치'), first)  # 이름을 되돌린다
        self.assertNotIn(add(self.other, 1, BOX, '작업 위치'), (first, renamed))
        half = add(self.key, 1, (10.005, 10.015, 20.125, 20.135))
        self.assertEqual(add(self.key, 1, (10.005, 10.015, 20.125, 20.135)), half)

    def test_saved_approved_and_logged(self):
        one, two = add(self.key, 1, BOX), add(self.key, 1, BOX, '둘째')
        doc = self.saved(self.doc, self.steps(pictures=[two, one, two]))
        self.assertEqual([step['pictures'] for step in doc['outline']], [[two, one], [], [], []])
        self.assertEqual((self.log()[-1]['항목'], self.log()[-1]['전 값'], self.log()[-1]['새 값']), ('그림 번호', '', f'{two}, {one}'))
        doc = self.fixed(doc, self.steps(doc), approve=True)
        self.assertEqual((doc['status'], self.approved()[0]['pictures']), ('approved', [two, one]))
        doc = self.saved(doc, self.steps(doc, pictures=[one]))  # 그림을 바꾸면 다시 승인해야 한다
        self.assertEqual((doc['status'], self.approved()[0]['pictures']), ('draft', [two, one]))
        doc = self.saved(doc, self.steps(doc, pictures=[]))
        self.assertEqual(doc['outline'][0]['pictures'], [])

    def test_wrong_numbers_are_refused(self):
        theirs, mine = add(self.other, 1, BOX), add(self.key, 1, BOX)
        for wrong in ([theirs], [mine, theirs], [999999], [2 ** 63], [2 ** 70]):
            for approve in (False, True):
                with self.subTest(wrong=wrong, approve=approve):
                    done = self.put(self.doc, self.steps(pictures=wrong), approve=approve)
                    self.assertEqual((done.status_code, done.json()['detail'][:8]), (400, '1단계의 그림이'), done.text)
        for wrong in ([0], [-1], ['가'], [mine] * 51):
            self.assertEqual(self.put(self.doc, self.steps(pictures=wrong)).status_code, 400)
        self.assertEqual((self.get()['outline'], self.get()['revision']), (self.doc['outline'], self.doc['revision']))

    def test_approval_checks_numbers_already_stored(self):
        stored = self.stored()
        stored[1]['pictures'] = [add(self.other, 1, BOX)]
        scan.store.execute('UPDATE wisync.manuals SET outline=%s WHERE manual_id=%s', (scan.store.as_json(stored), self.key))
        doc = self.get()
        done = self.put(doc, self.steps(doc), approve=True)
        self.assertEqual((done.status_code, done.json()['detail'][:8]), (400, '2단계의 그림이'))

    def test_screen_that_does_not_send_pictures_keeps_them(self):
        one = add(self.key, 1, BOX)
        doc = self.saved(self.doc, self.steps(pictures=[one]))
        steps = self.steps(doc, detail='1) 전원을 끄고 기다린다.')
        for step in steps:
            del step['pictures']
        self.assertEqual(self.fixed(doc, steps)['outline'][0]['pictures'], [one])

    def test_old_manual_opens_and_stays_approved(self):
        """그림 번호 칸이 없던 때에 승인한 매뉴얼은 그대로 열리고, 바꾼 것 없이 저장해도 승인이 풀리지 않는다."""
        self.fixed(self.doc, self.steps(), approve=True)
        old = [{key: value for key, value in step.items() if key != 'pictures'} for step in self.stored()]
        scan.store.execute('UPDATE wisync.manuals SET outline=%s, revision=revision+1 WHERE manual_id=%s', (scan.store.as_json(old), self.key))
        scan.store.execute('''INSERT INTO wisync.approved_outlines(manual_id, revision, outline)
                              SELECT manual_id, revision, outline FROM wisync.manuals WHERE manual_id=%s''', (self.key,))
        doc = self.get()
        self.assertEqual([step['pictures'] for step in doc['outline']], [[]] * 4)
        self.assertEqual((self.saved(doc, self.steps(doc))['status'], self.get()['revision']), ('approved', doc['revision']))
        self.course()
        self.assertEqual(len(self.given), 4)
        self.assertEqual(self.saved(doc, self.steps(doc, image='사진 이름'))['outline'][0]['image'], '사진 이름')

    def test_numbers_return_with_a_deleted_step(self):
        """지운 단계를 다음 저장에서 같은 원문으로 다시 넣으면 그림 번호도 돌아온다. 그 뒤에 뺀 번호는 다시 돌아오지 않는다."""
        one, two, new = (add(self.key, 1, BOX, name) for name in ('하나', '둘', '새것'))
        doc = self.saved(self.doc, self.steps(pictures=[two, one]))
        gone = {key: value for key, value in self.steps(doc)[0].items() if key not in ('id', 'pictures')}
        doc = self.saved(doc, self.steps(doc)[1:], removed=[{'id': 1, 'reason': '필요 없음'}])
        self.assertIn(('지운 단계의 그림 번호', f'{two}, {one}', ''), [(row['항목'], row['전 값'], row['새 값']) for row in self.log()])
        self.assertEqual([step['pictures'] for step in doc['outline']], [[], [], []])
        back = self.fixed(doc, [gone, *self.steps(doc)])
        self.assertEqual([step['pictures'] for step in back['outline']], [[two, one], [], [], []])
        self.assertEqual((self.log()[-1]['항목'], self.log()[-1]['새 값']), ('그림 번호', f'{two}, {one}'))
        doc = self.saved(back, self.steps(back, pictures=[one]))
        self.assertEqual(self.saved(doc, self.steps(doc, detail='1) 전원을 끈다. '))['outline'][0]['pictures'], [one])
        doc = self.saved(doc, self.steps(doc)[1:], removed=[{'id': 1, 'reason': '또 지움'}])  # 마지막에 지운 때의 번호만 돌아온다
        doc = self.fixed(doc, [{**gone, 'pictures': [new]}, *self.steps(doc)])
        self.assertEqual(doc['outline'][0]['pictures'], [new, one])

    def test_too_many_returned_pictures(self):
        """되살린 그림까지 50개가 넘으면 알려 주고, 화면에서 줄이면 저장된다."""
        ids = [add(self.key, 1, (0, 0, 10 + at, 10)) for at in range(70)]
        doc = self.saved(self.doc, self.steps(pictures=ids[:40]))
        gone = {key: value for key, value in self.steps(doc)[0].items() if key not in ('id', 'pictures')}
        doc = self.saved(doc, self.steps(doc)[1:], removed=[{'id': 1, 'reason': '필요 없음'}])
        done = self.put(doc, [{**gone, 'pictures': ids[40:]}, *self.steps(doc)])
        self.assertEqual(done.status_code, 400)
        for part in ('1단계에', '그림 40개가 돌아와서', '모두 70개', '20개를 빼고'):
            self.assertIn(part, done.json()['detail'])
        self.assertEqual(self.get()['revision'], doc['revision'])
        doc = self.fixed(doc, [{**gone, 'pictures': ids[40:50]}, *self.steps(doc)])
        self.assertEqual(sorted(doc['outline'][0]['pictures']), ids[:50])
        self.assertEqual(self.saved(doc, self.steps(doc, pictures=ids[60:]))['outline'][0]['pictures'], ids[60:])

    def test_returned_pictures_alone_over_the_limit(self):
        """돌아오는 그림만으로 넘치면 화면에서 줄일 수 없으므로, 넘는 것은 기록에 적고 저장한다."""
        ids = [add(self.key, 1, (0, 0, 10 + at, 10)) for at in range(3)]
        doc = self.saved(self.doc, self.steps(pictures=ids))
        gone = {key: value for key, value in self.steps(doc)[0].items() if key not in ('id', 'pictures')}
        doc = self.saved(doc, self.steps(doc)[1:], removed=[{'id': 1, 'reason': '필요 없음'}])
        with mock.patch.object(sys.modules['reviews'], 'MAX_PICTURES', 2):
            doc = self.fixed(doc, [gone, *self.steps(doc)])
        self.assertEqual(doc['outline'][0]['pictures'], ids[:2])
        self.assertIn(('되살리지 못한 그림 번호', str(ids[2])), [(row['항목'], row['전 값']) for row in self.log()])

    def test_broken_log_does_not_stop_saving(self):
        ids = [add(self.key, 1, (0, 0, 10 + at, 10)) for at in range(2)]
        doc = self.saved(self.doc, self.steps(pictures=ids))
        gone = {key: value for key, value in self.steps(doc)[0].items() if key not in ('id', 'pictures')}
        doc = self.saved(doc, self.steps(doc)[1:], removed=[{'id': 1, 'reason': '필요 없음'}])
        theirs = add(self.other, 1, BOX)
        for wrong, back in {'': [], '가, 나': [], f'{ids[1]},, x3, {theirs}, 99999999999999999999, -1, {ids[0]}.5': [ids[1]], f'{ids[0]} {ids[1]}': ids}.items():
            with self.subTest(wrong=wrong):
                for item in ('단계 지우기', '지운 단계의 그림 번호'):  # 같은 단계를 또 지운 것처럼 적는다. 마지막 것만 본다
                    scan.store.execute('''INSERT INTO wisync.review_logs(manual_id, revision, actor_account_id, action, step, title, item, old_value, reason, locator)
                                          SELECT manual_id, revision, actor_account_id, action, step, title, item, CASE item WHEN '단계 지우기' THEN old_value ELSE %s END, reason, locator
                                          FROM wisync.review_logs WHERE manual_id=%s AND item=%s ORDER BY review_log_id LIMIT 1''', (wrong, self.key, item))
                old = self.get()
                now = self.fixed(old, [gone, *self.steps(old)])
                self.assertEqual(now['outline'][0]['pictures'], back)
                scan.store.execute('UPDATE wisync.manuals SET outline=%s WHERE manual_id=%s', (scan.store.as_json(self.stored()[1:]), self.key))

    def test_other_steps_do_not_get_returned_numbers(self):
        one = add(self.key, 1, BOX)
        doc = self.saved(self.doc, self.steps(pictures=[one]))
        doc = self.saved(doc, self.steps(doc)[1:], removed=[{'id': 1, 'reason': '필요 없음'}])
        doc = self.fixed(doc, self.steps(doc, detail='2) 볼트를 천천히 푼다.'))
        self.assertEqual([step['pictures'] for step in doc['outline']], [[], [], []])

    def test_add_says_what_is_wrong(self):
        error = sys.modules['pictures'].PictureError
        for why, args in {'200자까지': (1, BOX, '가' * 201), '2쪽이 없어요': (2, BOX), '0쪽이 없어요': (0, BOX), '1.5쪽이 없어요': (1.5, BOX), 'True쪽이 없어요': (True, BOX),
                          '자리가 1쪽을 벗어났어요': (1, (0, 0, 595.4, 100)), '1쪽을 벗어났어요': (1, (0, 0, 100, 9999)),
                          **{f'자리가 잘못됐어요.*{re.escape(str(box))}': (1, box) for box in (
                              (10, 10, 10, 20), (20, 10, 10, 20), (10, 20, 20, 10), (-1, 0, 5, 5), (5.001, 0, 5.004, 9), (0, 0, float('nan'), 5),
                              (float('nan'), 0, 5, 5), (0, 0, float('inf'), 5), (1, 2, 3), ('가', 0, 5, 5), (None, 0, 5, 5), None)}}.items():
            with self.subTest(why), self.assertRaisesRegex(error, why):
                add(self.key, *args)
        with self.assertRaisesRegex(error, '매뉴얼을 찾지'):
            add(99999, 1, BOX)
        self.assertEqual(scan.store.one('SELECT count(*) AS n FROM wisync.manual_pictures WHERE manual_id=%s', (self.key,))['n'], 0)
        add(self.key, 1, (0, 0, *scan.pdf.page_sizes(write_pdf([[]]))[0]), '가' * 200)  # 쪽 전체와 200자는 된다

    def test_wrong_number_from_the_ai(self):
        make = scan.llm.module.make_steps

        def with_picture(number):
            def steps(*args):
                result = make(*args)
                result['steps'][0]['pictures'] = [number, number]
                return result
            return mock.patch.object(scan.llm.module, 'make_steps', steps)

        with with_picture(add(self.other, 1, BOX)), self.assertLogs(level='ERROR'):
            self.assertEqual(self.upload([lines(60, *base.LINES)])['status'], 'unreadable')
        self.upload([lines(60, *base.LINES)], convert=False)
        mine = add(self.key, 1, BOX)
        with with_picture(mine):
            self.assertEqual(self.convert()['outline'][0]['pictures'], [mine])

    def found(self, find, texts=base.LINES, **kwargs):
        """find_pictures가 있는 AI로 정리한 매뉴얼."""
        with mock.patch.object(scan.llm.module, 'find_pictures', find, create=True):
            return self.upload([lines(60, *texts)], **kwargs)

    def rows(self):
        return scan.store.one('SELECT count(*) AS n FROM wisync.manual_pictures WHERE manual_id=%s', (self.key,))['n']

    def test_found_pictures_go_into_the_steps(self):
        given = []

        def find(source, steps):
            given.append((source[:5], [step['no'] for step in steps], steps[0]['quote'] != ''))
            return [[(1, BOX, '작업 위치'), [1, list(BOX), '작업 위치'], (1, (0, 0, 50, 50), '')], [(1, BOX, '작업 위치')], [], ()]

        doc = self.found(find)
        self.assertEqual(given, [(b'%PDF-', [1, 2, 3, 4], True)])
        one, two = doc['outline'][0]['pictures']
        self.assertEqual([step['pictures'] for step in doc['outline']], [[one, two], [one], [], []])
        self.assertEqual({row['id']: (row['page'], tuple(row['box']), row['label']) for row in doc['pictures']},
                         {one: (1, BOX, '작업 위치'), two: (1, (0, 0, 50, 50), '')})
        self.assertEqual((doc['status'], doc['error']), ('draft', ''))

    def test_a_wrong_picture_is_left_out(self):
        good = (1, BOX, '맞음')
        with self.assertLogs(level='WARNING') as logs:
            doc = self.found(lambda source, steps: [[(9, BOX, ''), good], [(1, (5, 5, 5, 5), '')], [None, 3, (1, BOX)], [(1, BOX, None), (1, BOX, '가' * 201)]])
        self.assertEqual([len(step['pictures']) for step in doc['outline']], [1, 0, 0, 0])
        self.assertEqual((doc['error'], self.rows(), len([line for line in logs.output if '그림을 넣지' in line])), ('', 1, 7))
        many = self.found(lambda source, steps: [[(1, (0, 0, 10 + at, 10), '') for at in range(60)]] + [[]] * 3)
        self.assertEqual((len(many['outline'][0]['pictures']), many['error']), (50, '1단계는 찾은 그림이 60개라 앞의 50개만 넣었어요.'))

    def test_failed_search_does_not_stop_the_manual(self):
        def fails(error):
            def find(source, steps):
                raise error
            return find

        for find in (fails(ValueError('이유')), fails(RuntimeError('고장')), lambda source, steps: None, lambda source, steps: [[]], lambda source, steps: [None] * 4):
            with self.subTest(find=find), self.assertLogs():
                doc = self.found(find)
                self.assertEqual(([base.three(step) for step in doc['outline']], doc['status']), (base.PARTS, 'needs_review'))
                self.assertIn('그림을 찾지 못했어요', doc['error'])
                self.assertEqual(self.fixed(doc, self.steps(doc), approve=True)['status'], 'approved')

    def test_steps_emptied_on_purpose_are_told_apart(self):
        """그림을 일부러 모두 뺀 단계와 아직 찾지 못한 단계."""
        doc = self.found(lambda source, steps: [[(1, BOX, '')], [], [], []])
        one, key = doc['outline'][0]['pictures'], 'no_pictures'
        flags = lambda doc: [step[key] for step in doc['outline']]
        self.assertEqual(flags(doc), [False] * 4)
        doc = self.saved(doc, self.steps(doc, pictures=[], no_pictures=False))
        self.assertEqual(flags(doc), [True, False, False, False])
        doc = self.fixed(doc, self.steps(doc, no_pictures=False), approve=True)  # 화면이 보낸 값으로 바뀌지 않는다
        self.assertEqual((flags(doc), [step[key] for step in self.approved()]), ([True, False, False, False],) * 2)
        gone = {name: value for name, value in self.steps(doc)[0].items() if name not in ('id', 'pictures', key)}
        doc = self.saved(doc, self.steps(doc)[1:], removed=[{'id': 1, 'reason': '필요 없음'}])
        self.assertEqual(flags(doc), [False] * 3)
        doc = self.fixed(doc, [gone, *self.steps(doc)])  # 지웠다가 다시 넣어도 남는다
        self.assertEqual(flags(doc), [True, False, False, False])
        doc = self.saved(doc, self.steps(doc, pictures=one))
        self.assertEqual((flags(doc), doc['outline'][0]['pictures']), ([False] * 4, one))

    def test_admin_adds_and_sees_a_picture(self):
        path = f'/api/manuals/{self.key}'
        size = scan.web.get(f'{path}/pages').json()
        self.assertEqual(size, [[595, 842]])
        new = scan.web.post(f'{path}/pictures', json={'page': 1, 'box': [10, 20, 110, 70], 'label': ' 볼트 위치 '})
        self.assertEqual(new.status_code, 200, new.text)
        new = new.json()
        self.assertEqual({**new, 'id': 0}, {'id': 0, 'page': 1, 'box': [10, 20, 110, 70], 'label': '볼트 위치'})
        self.assertEqual(self.get()['pictures'], [new])
        self.assertEqual(self.get()['outline'], self.doc['outline'])  # 단계에는 저장할 때 들어간다
        shown = scan.web.get(f"{path}/pictures/{new['id']}")
        image = Image.open(io.BytesIO(shown.content))
        self.assertEqual((shown.status_code, shown.headers['content-type'], round(image.width / image.height, 1)), (200, 'image/jpeg', 2.0))
        for box in ([0, 0, 595, 842], [594.99, 841.99, 595, 842], [0, 0, 0.01, 842], [0, 841.5, 595, 842]):
            with self.subTest(box=box):
                number = scan.web.post(f'{path}/pictures', json={'page': 1, 'box': box}).json()['id']
                self.assertEqual(scan.web.get(f'{path}/pictures/{number}').status_code, 200)
        for wrong in ({'page': 2}, {'box': [0, 0, 9999, 10]}, {'box': [1, 2, 3]}, {'label': '가' * 201}, {'page': 'x'}, {'page': '1'}, {'page': True}, {'page': 1.0}):
            self.assertEqual(scan.web.post(f'{path}/pictures', json={'page': 1, 'box': [0, 0, 9, 9], **wrong}).status_code, 400, wrong)
        for missing in (f"/api/manuals/{self.other}/pictures/{new['id']}", f'{path}/pictures/999999', '/api/manuals/99999/pages'):
            self.assertEqual(scan.web.get(missing).status_code, 404, missing)
        self.assertEqual(scan.web.post('/api/manuals/99999/pictures', json={'page': 1, 'box': [0, 0, 9, 9]}).status_code, 404)

    def test_pictures_are_for_admins(self):
        number, web = add(self.key, 1, BOX), type(scan.web)(scan.web.app)
        for done in (web.get(f'/api/manuals/{self.key}/pages'), web.get(f'/api/manuals/{self.key}/pictures/{number}'),
                     web.post(f'/api/manuals/{self.key}/pictures', json={'page': 1, 'box': [0, 0, 9, 9]})):
            self.assertEqual(done.status_code, 401)

    def test_crop_shows_the_chosen_place(self):
        """그림이 있는 자리는 회색, 빈자리는 흰색으로 잘린다."""
        self.upload([[*lines(60, *base.LINES), ('그림', 300, 400, 500, 600)]])
        for box, dark in {(310, 410, 490, 590): True, (310, 620, 490, 800): False}.items():
            image = Image.open(io.BytesIO(sys.modules['pictures'].image(self.key, add(self.key, 1, box)))).convert('L')
            self.assertEqual(image.getpixel((image.width // 2, image.height // 2)) < 200, dark)


if __name__ == '__main__':
    unittest.main()

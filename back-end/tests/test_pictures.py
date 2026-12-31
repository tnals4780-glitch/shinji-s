"""단계의 그림 번호 시험: 저장, 승인, 다른 매뉴얼의 번호, 똑같은 줄, 예전 매뉴얼. 임시 PostgreSQL과 대역 AI만 쓴다.

실행: python -B -m unittest discover -s back-end/tests
"""
import json
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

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
        self.assertEqual(self.get(), self.doc)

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

    def test_other_steps_do_not_get_returned_numbers(self):
        one = add(self.key, 1, BOX)
        doc = self.saved(self.doc, self.steps(pictures=[one]))
        doc = self.saved(doc, self.steps(doc)[1:], removed=[{'id': 1, 'reason': '필요 없음'}])
        doc = self.fixed(doc, self.steps(doc, detail='2) 볼트를 천천히 푼다.'))
        self.assertEqual([step['pictures'] for step in doc['outline']], [[], [], []])

    def test_add_says_what_is_wrong(self):
        error = sys.modules['pictures'].PictureError
        for why, args in {'200자까지': (1, BOX, '가' * 201), '2쪽이 없어요': (2, BOX), '0쪽이 없어요': (0, BOX), '1.5쪽이 없어요': (1.5, BOX),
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


if __name__ == '__main__':
    unittest.main()

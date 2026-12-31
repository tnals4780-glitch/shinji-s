"""승인한 매뉴얼로 영상과 퀴즈를 만들어 게시하고, 직원이 보고 푸는 데까지의 시험. LLM 담당의 make_content를 그대로 쓴다. 임시 PostgreSQL과 대역 AI만 쓴다.

실행: python -B -m unittest discover -s back-end/tests
"""
import sys
import unittest
from importlib.util import find_spec
from pathlib import Path
from unittest import mock

from PIL import Image

sys.path.insert(0, str(Path(__file__).parent))
import test_scan_pdf as scan  # noqa: E402
from scan_pages import lines  # noqa: E402
from test_waiting_and_cautions import Case, forget  # noqa: E402

LINES = ['1. 주 차단기를 내린다.', '공구: 검전기', '주의: 차단 후 5분 동안 기다린다.',
         '2. 부스바를 체결한다.', '공구: 토크 렌치', '규격: M8X25', '토크: 12 N·m',
         '3. 접지선을 연결한다.', '공구: 압착기', '주의: 젖은 손으로 만지지 않는다.',
         '4. 커버를 닫는다.', '공구: 십자 드라이버', '규격: M5X12', '토크: 3.5 N·m']


def setUpModule():
    forget()
    unittest.addModuleCleanup(forget)
    scan.setUpModule()


@unittest.skipUnless(find_spec('av'), '영상을 만드는 av가 없음(ai/requirements.txt)')
class MakeContentTest(Case):
    def approved(self, *texts):
        doc = self.upload([lines(60, *texts)])
        return self.fixed(doc, doc['outline'], approve=True)['outline']

    def make(self):
        course = scan.web.post(f'/api/manuals/{self.key}/generate').json()['id']
        self.assertTrue(scan.courses.make_next())
        return scan.web.get(f'/api/courses/{course}').json()

    def employee(self):
        self.assertTrue(scan.web.post('/api/members/add', json={'number': 'E-2001', 'name': '시험 직원', 'department': '시험반'}).is_success)
        web = type(scan.web)(scan.web.app, base_url='http://localhost')
        self.assertTrue(web.post('/api/signup', json={'number': 'E-2001', 'password': 'Test-Only-5678', 'agree': True}).is_success)
        self.assertTrue(web.post('/api/login', json={'username': 'E-2001', 'password': 'Test-Only-5678'}).is_success)
        return web

    def test_from_approval_to_the_last_quiz_answer(self):
        self.assertTrue(scan.web.get('/api/llm').json()['content'])
        steps = self.approved(*LINES)
        self.assertEqual(len(steps), 4)
        made = self.make()
        body, url = made['body'], f"/api/courses/{made['id']}"
        self.assertEqual((made['status'], made['error'], [scene['id'] for scene in body['scenes']]), ('review', '', [1, 2, 3, 4]))
        self.assertEqual(body['video_seconds'], body['scenes'][-1]['end'])  # 파일에서 잰 길이와 알려 준 시각이 같다
        self.assertGreaterEqual(len(body['quiz']), 4)
        checks = scan.web.get(url + '/checks').json()
        self.assertTrue(checks['passed'], checks['checks'])
        self.assertEqual(scan.web.post(url + '/publish', json={}).status_code, 200)

        web = self.employee()
        video = web.get(url + '/video', headers={'Range': 'bytes=0-99'})
        self.assertEqual((video.status_code, video.headers['content-type'], video.content[4:8]), (206, 'video/mp4', b'ftyp'))
        shown = web.get(url).json()['body']['quiz']
        self.assertEqual([set(one) for one in shown], [{'prompt', 'choices'}] * len(body['quiz']))  # 정답은 보내지 않는다
        right = [one['correct'] for one in body['quiz']]
        self.assertEqual(web.post(url + '/results/quiz', json={'answers': right}).status_code, 409)  # 영상을 다 봐야 푼다
        with mock.patch.object(scan.courses, 'FASTEST', 10 ** 9):
            web.post(url + '/position', json={'seconds': 1})
            self.assertEqual(web.post(url + '/position', json={'seconds': body['video_seconds']}).json()['seen'], body['video_seconds'])
        self.assertEqual(web.post(url + '/watched').status_code, 200)
        wrong = web.post(url + '/results/quiz', json={'answers': [(right[0] + 1) % len(body['quiz'][0]['choices']), *right[1:]], 'tries': 0}).json()
        self.assertEqual((wrong['score'], [one['correct'] for one in wrong['details']]), (len(right) - 1, [False] + [True] * (len(right) - 1)))
        self.assertNotIn('expected', wrong['details'][0])
        done = web.post(url + '/results/quiz', json={'answers': right, 'tries': 1}).json()
        self.assertEqual((done['score'], done['total']), (len(right), len(right)))
        self.assertTrue(all(one['explanation'].endswith('적혀 있어요.') for one in done['details']))
        self.assertEqual([(row['score'], row['total']) for row in scan.web.get('/api/results').json()], [(len(right), len(right)), (len(right) - 1, len(right))])

    def test_held_steps_are_left_out(self):
        self.upload([lines(60, *LINES)])
        stored = self.stored()
        stored[2]['issues'] = ['단자 이름을 확인하세요.']
        scan.store.execute('UPDATE wisync.manuals SET outline=%s WHERE manual_id=%s', (scan.store.as_json(stored), self.key))
        doc = self.get()
        doc['outline'][2]['holds'] = {'단자 이름을 확인하세요.': '담당자 확인 중'}
        self.fixed(doc, doc['outline'], approve=True, without_held=True)
        body = self.make()['body']
        self.assertEqual(([scene['id'] for scene in body['scenes']], [one['id'] for one in body['held']]), ([1, 2, 4], [3]))
        self.assertFalse([one['prompt'] for one in body['quiz'] if one['step'] == 3 or '3단계' in one['prompt'] or '접지선' in ' '.join(one['choices'])])

    def test_each_scene_shows_its_own_picture(self):
        """그림은 원문에서 바로 위에 적힌 단계의 장면에만 나온다. 보류하거나 지운 단계의 그림은 옆 단계에도 나오지 않는다."""
        import av
        blocks = LINES[:3], LINES[3:7], LINES[7:10], LINES[10:]
        page = [item for at, block in enumerate(blocks) for item in (
            *lines(60 + 180 * at, *block, gap=15), ('그림', 40, 125 + 180 * at, 200, 225 + 180 * at, Image.new('L', (32, 20), 60 + 40 * at)))]
        self.upload([page])
        stored = self.stored()
        self.assertEqual(len(stored), 4)
        stored[2]['issues'] = ['단자 이름을 확인하세요.']
        scan.store.execute('UPDATE wisync.manuals SET outline=%s WHERE manual_id=%s', (scan.store.as_json(stored), self.key))
        doc = self.get()
        doc['outline'][2]['holds'] = {'단자 이름을 확인하세요.': '담당자 확인 중'}
        self.fixed(doc, [one for one in doc['outline'] if one['id'] != 2], approve=True, without_held=True, removed=[{'id': 2, 'reason': '필요 없음'}])
        course = self.make()
        self.assertEqual([scene['id'] for scene in course['body']['scenes']], [1, 3])
        video = scan.store.one('SELECT v.file_path FROM wisync.content_videos v JOIN wisync.contents c ON c.content_id = v.content_id WHERE c.generation_id=%s', (course['id'],))
        shown = {scene['id']: set() for scene in course['body']['scenes']}
        with av.open(str(scan.store.FILES / video['file_path'])) as file:
            file.streams.video[0].codec_context.skip_frame = 'NONKEY'  # 장마다 첫 프레임만 본다
            for frame in file.decode(video=0):
                counts, at = frame.to_image().convert('L').histogram(), float(frame.pts * frame.time_base)
                for scene in course['body']['scenes']:
                    if scene['start'] <= at < scene['end']:
                        shown[scene['id']] |= {number for number in range(1, 5) if sum(counts[17 + 40 * number:24 + 40 * number]) > 20000}
        self.assertEqual(shown, {1: {1}, 3: {4}})

    def test_chosen_pictures_are_given(self):
        """고른 그림은 쪽, 자리, 이름으로 넘긴다. 일부러 모두 뺀 단계는 [], 아직 찾지 못한 단계에는 칸이 없다."""
        doc = self.upload([lines(60, *LINES)])
        add = sys.modules['pictures'].add
        one, two = add(self.key, 1, (40, 60.5, 200, 160.25), '그림 2 볼트 위치'), add(self.key, 1, (40, 200, 200, 300))
        steps = doc['outline']
        steps[0]['pictures'], steps[1]['pictures'] = [two, one], [one]
        doc = self.saved(doc, steps)
        doc['outline'][1]['pictures'] = []
        self.fixed(doc, doc['outline'], approve=True)
        with mock.patch.object(scan.llm.module, 'make_content', wraps=scan.llm.module.make_content) as given:
            self.assertEqual(self.make()['status'], 'review')
        self.assertEqual([step.get('picture_places', '없음') for step in given.call_args.args[1]],
                         [[(1, (40, 200, 200, 300), ''), (1, (40, 60.5, 200, 160.25), '그림 2 볼트 위치')], [], '없음', '없음'])

    def test_steps_approved_before_pictures(self):
        self.approved(*LINES)
        old = [{name: value for name, value in step.items() if name not in ('pictures', 'no_pictures')} for step in self.stored()]
        self.assertEqual(sys.modules['pictures'].with_places(self.key, old), old)

    def test_why_it_could_not_be_made_is_shown(self):
        self.approved('1. 바닥을 쓴다.')
        before = list(scan.store.FILES.rglob('*.mp4'))
        with self.assertLogs(level='WARNING'):
            made = self.make()
        self.assertEqual(made['status'], 'failed')
        self.assertIn('퀴즈로 낼 내용이 부족합니다', made['error'])
        self.assertEqual(list(scan.store.FILES.rglob('*.mp4')), before)  # 만들다 만 파일을 남기지 않는다


if __name__ == '__main__':
    unittest.main()

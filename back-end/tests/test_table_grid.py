"""표의 빈칸과 병합한 칸의 자리(grid) 시험. PDF에서 저장까지, 저장한 뒤 다시 나누기까지 본다. 이름과 값은 모두 지어냈다.

실행: python -m unittest discover -s back-end/tests -p test_table_grid.py
"""
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE)]
import test_scan_pdf as scan  # noqa: E402
from scan_pages import lines, table, write_pdf  # noqa: E402

SERVER = {path.stem for path in HERE.parent.glob('*.py')}
# (줄, 열, 차지한 줄 수, 차지한 열 수, 글). 여덟째 줄은 비어 있다. 2열과 4열은 늘 앞 열에 병합돼 있어 grid에서는 여섯 열이다
FORM = [(1, 1, 1, 2, '공정명'), (1, 3, 1, 6, '받침 조립.'),
        (2, 1, 1, 2, '사용 자재'), (2, 3, 1, 2, '품명'), (2, 5, 1, 2, '규격'), (2, 7, 1, 1, '수량'), (2, 8, 1, 1, '위치(사진)'),
        (3, 1, 1, 2, '받침'), (3, 3, 1, 2, 'BR-10'), (3, 5, 1, 2, ''), (3, 7, 1, 1, '1EA'), (3, 8, 3, 1, ''),
        (4, 1, 1, 7, '고정 및 체결 자재.'),
        (5, 1, 1, 2, 'M8 볼트'), (5, 3, 1, 2, '2EA'), (5, 5, 1, 2, 'M8 와셔'), (5, 7, 1, 1, '4EA'),
        (6, 1, 1, 2, 'BOLT TORQUE'), (6, 3, 1, 2, 'Target Time'), (6, 5, 1, 2, 'TOOL'), (6, 7, 1, 2, 'Note'),
        (7, 1, 3, 2, '13.5 N·m'), (7, 3, 3, 2, '1.0분'), (7, 5, 1, 1, '1'), (7, 6, 1, 1, '전동 드릴'), (7, 7, 1, 1, '1'), (7, 8, 1, 1, ''),
        (8, 5, 1, 1, ''), (8, 6, 1, 1, ''), (8, 7, 1, 1, ''), (8, 8, 1, 1, ''),
        (9, 5, 1, 1, '2'), (9, 6, 1, 1, '토크렌치'), (9, 7, 1, 1, '2'), (9, 8, 1, 1, '방향 주의')]
TEXT = """공정명 | 받침 조립.
사용 자재 | 품명 | 규격 | 수량 | 위치(사진)
받침 | BR-10 | 1EA
고정 및 체결 자재.
M8 볼트 | 2EA | M8 와셔 | 4EA
BOLT TORQUE | Target Time | TOOL | Note
13.5 N·m | 1.0분 | 1 | 전동 드릴 | 1
2 | 토크렌치 | 2 | 방향 주의"""
GRID = """##>>>>
###>##
##..#.
#>>>>^
###>#^
###>#>
#####.
^^####
128 128 64 64 64 64"""
DETAIL = """사용 자재: 받침 | 품명: BR-10 | 수량: 1EA
고정 및 체결 자재: M8 볼트 2EA | M8 와셔 4EA
BOLT TORQUE: 13.5 N·m
Target Time: 1.0분
TOOL: 전동 드릴 | 토크렌치"""


def drawn(cells, top=60, width=64, height=20):
    return [item for row, column, down, across, text in cells
            for x, y in [(40 + (column - 1) * width, top + (row - 1) * height)]
            for item in (('칸', x, y, x + across * width, y + down * height), ('글', x + 2, y + 4, text)) if item[0] == '칸' or text]


def row(top, edges, texts):
    """세로선 edges 사이의 칸들. 줄마다 세로선을 다르게 그을 때 쓴다"""
    return [item for left, right, text in zip(edges, edges[1:], texts)
            for item in (('칸', left, top, right, top + 24), ('글', left + 4, top + 6, text)) if item[0] == '칸' or text]


def forget():
    """서버 모듈은 불러올 때 데이터베이스에 연결한다. 앞 시험의 것을 버리고 새로 불러오게 한다."""
    for name in SERVER & set(sys.modules):
        del sys.modules[name]


def setUpModule():
    forget()
    unittest.addModuleCleanup(forget)
    scan.setUpModule()


class GridTest(unittest.TestCase):
    def read(self, *pages):
        return [part for page in scan.pdf.read_pages(write_pdf(pages)) for part in scan.pdf.sections(page)]

    def test_form(self):
        self.assertEqual(self.read(drawn(FORM)), [{'locator': 'PDF 1쪽', 'text': ''}, {'locator': 'PDF 1쪽 1번 표', 'text': TEXT, 'grid': GRID}])

    def test_table_with_every_cell_filled_has_no_grid(self):
        rows = [['순번', '작업', '공구'], ['1', '덮개를 연다.', '렌치'], ['2', '축을 닦는다.', '천']]
        self.assertEqual(self.read(table(40, 60, rows))[1], {'locator': 'PDF 1쪽 1번 표', 'text': '\n'.join(map(' | '.join, rows))})

    def test_blank_rows_and_blank_tables_do_not_shift_the_others(self):
        blank, rows = [['', ''], ['', '']], [['', ''], ['이름', '값'], ['', ''], ['', '3 mm']]
        page = [item for top, cells in ((60, blank), (160, rows)) for item in table(40, top, cells) if item[0] == '칸' or item[3]]
        self.assertEqual(self.read(page)[1:], [{'locator': 'PDF 1쪽 1번 표', 'text': '이름 | 값\n3 mm', 'grid': '##\n.#\n258 258'}])

    def test_text_is_kept_when_the_places_are_not_found(self):
        with mock.patch.object(scan.pdf, 'grid_of', side_effect=ValueError), self.assertLogs(level='ERROR'):
            self.assertEqual(self.read(drawn(FORM))[1], {'locator': 'PDF 1쪽 1번 표', 'text': TEXT})


class SheetTest(unittest.TestCase):
    """공정명 양식을 PDF로 그려 AI 매뉴얼 도우미가 나눈 [(제목, 내용, 주의사항)]까지 본다."""

    def steps(self, *rows):
        from ai.llm.pdf_parts import read_layout  # scan이 ai 폴더를 찾을 수 있게 한 뒤에 불러온다
        page = [item for at, (edges, texts) in enumerate(rows) for item in row(60 + 24 * at, edges, texts)]
        parts = [part for one in scan.pdf.read_pages(write_pdf([page])) for part in scan.pdf.sections(one)]
        self.grid = parts[1].get('grid', '')
        return [(block.parts.title, block.parts.detail, block.parts.caution) for part in parts for block in read_layout(part).blocks]

    def test_lines_that_do_not_meet_the_header(self):
        """값 줄의 세로선이 머리글과 조금 어긋나도 같은 열이다. 더 어긋나면 겹친 너비로 머리글을 찾는다."""
        for shift in (-15, -8, -5, -4, -3, -2, 0, 2, 3, 4, 5, 8, 15):
            with self.subTest(shift=shift):
                self.assertEqual(self.steps(
                    ([40, 200, 550], ['공정명', '센서 장착']), ([40, 200, 360, 550], ['토크', '공구', '주의사항']),
                    ([40, 200 + shift, 360 + shift, 550], ['12 N·m', '육각 렌치', '보안경을 착용한다.'])),
                    [('센서 장착', '토크: 12 N·m\n공구: 육각 렌치', '보안경을 착용한다.')])
                self.assertEqual(len(self.grid.splitlines()[-1].split()), 5 if abs(shift) == 15 else 3)

    def test_narrow_column_with_text_is_kept(self):
        """9pt 너비의 순번 칸은 좁아도 열이다."""
        self.steps(([40, 49, 200, 360], ['', '공구', '토크']), ([40, 49, 200, 360], ['1', '렌치', '']))
        self.assertEqual(self.grid, '.##\n##.\n9 151 160')

    def test_number_alone_under_a_wide_header(self):
        self.assertEqual(self.steps(
            ([40, 190, 550], ['공정명', '센서 장착']), ([40, 310, 550], ['토크 (N·m)', '공구']), ([40, 190, 310, 550], ['24', '', '육각 렌치'])),
            [('센서 장착', '토크 (N·m): 24\n공구: 육각 렌치', '')])

    def test_small_numbers_with_nothing_beside_them(self):
        """품명마다의 1과 2는 오른쪽 칸이 비어 있으면 순번처럼 이어져도 값이다."""
        for label in ('토크 (N·m)', '작업 시간 (초)', '수량', '횟수'):
            with self.subTest(label):
                self.assertEqual(self.steps(
                    ([40, 180, 550], ['공정명', '축 고정']), ([40, 180, 440, 550], ['품명', label, '주의사항']),
                    ([40, 180, 197, 440, 550], ['고정축 A', '1', '', '표시를 확인한다.']), ([40, 180, 197, 440, 550], ['고정축 B', '2', '', '흠집을 확인한다.'])),
                    [('축 고정', f'품명: 고정축 A | {label}: 1\n품명: 고정축 B | {label}: 2', '표시를 확인한다.\n흠집을 확인한다.')])

    def test_cells_merged_over_several_headers(self):
        """확인란과 옆 칸을 합친 칸은 확인란의 값이고, 온 너비로 합친 칸의 문장은 맨 왼쪽 머리글의 값이다."""
        for width in (12, 18, 20, 40):
            with self.subTest(width=width):
                lines = [40, 40 + width, 400, 550]
                self.assertEqual(self.steps(
                    ([40, 400, 550], ['공정명', '축 정렬']), (lines, ['검', '주의사항', '공구']), ([40, 400, 550], ['합', '']), (lines, ['○', '보안경을 착용한다.', '절연 렌치'])),
                    [('축 정렬', '검: 합 | ○\n공구: 절연 렌치', '보안경을 착용한다.')])
        self.assertEqual(self.steps(([40, 180, 550], ['공정명', '축 고정']), ([40, 420, 460, 500, 550], ['주의사항', '검사', '확인', '횟수']), ([40, 550], ['보안경을 착용한다.'])),
                         [('축 고정', '', '보안경을 착용한다.')])

    def test_two_forms_in_one_table(self):
        """둘째 양식을 들여 그리고 맨 아래에 문서번호를 적었거나, 둘째 공정명이 앞의 작업 방법과 같은 칸에 있어도 단계는 둘이다."""
        lines, inner, half = [40, 180, 410, 550], [40, 96, 370, 550], [40, 270, 550]
        works = ['커버를 고정한다.', '덮개의 흠집을 확인한다.']
        self.assertEqual(self.steps(
            ([40, 180, 550], ['공정명', '커버 장착']), (lines, ['작업 방법', '공구', '주의사항']), (lines, [works[0], '전동 드릴', '장갑을 착용한다.']),
            ([40, 96, 230, 550], ['', '공정명', '덮개 검사']), (inner, ['', '작업 방법', '주의사항']), (inner, ['', works[1], '보안경을 착용한다.']), ([40, 550], ['문서번호: FORM-Z26'])),
            [('커버 장착', f'작업 방법: {works[0]}\n공구: 전동 드릴', '장갑을 착용한다.'), ('덮개 검사', f'작업 방법: {works[1]}', '보안경을 착용한다.')])
        self.assertEqual(self.steps(
            ([40, 180, 550], ['공정명', '커버 장착']), (half, ['작업 방법', '주의사항']), (half, [works[0], '장갑을 착용한다.']),
            (half, ['공정명: 덮개 검사', '공구']), (half, ['작업 방법', '주의사항']), (half, [works[1], '보안경을 착용한다.'])),
            [('커버 장착', f'작업 방법: {works[0]}', '장갑을 착용한다.'), ('덮개 검사', f'작업 방법: {works[1]}', '보안경을 착용한다.')])

    def test_process_name_written_in_a_note(self):
        lines = [40, 190, 390, 550]
        self.assertEqual(self.steps(
            ([40, 190, 550], ['공정명', '센서 장착']), (lines, ['토크', '공구', '주의사항']), (lines, ['24 N·m', '육각 렌치', '']), ([40, 550], ['비고']),
            (lines, ['', '', '공정명: 포장']), (lines, ['규격', '작업 방법', '주의사항']), (lines, ['IP54', '커버를 덮는다.', '보안경을 착용한다.'])),
            [('센서 장착', '토크: 24 N·m\n공구: 육각 렌치\n비고: 공정명: 포장\n규격: IP54 | 작업 방법: 커버를 덮는다.', '보안경을 착용한다.')])

    def test_torque_merged_down_beside_numbered_tools(self):
        lines = [40, 140, 165, 290, 430]
        page = [*row(60, [40, 140, 430], ['공정명', '덮개 고정']), *row(84, [40, 140, 290, 430], ['토크 (N·m)', '공구', '작업 방법']),
                ('칸', 40, 108, 140, 156), ('글', 44, 114, '6'), *row(108, lines[1:], ['1', '플라이어', '위치를 맞춘다.']), *row(132, lines[1:], ['2', '육각 렌치', '덮개를 닫는다.'])]
        with mock.patch(f'{__name__}.row', side_effect=lambda *_: page):
            self.assertEqual(self.steps(([], [])), [('덮개 고정', '토크 (N·m): 6\n공구: 플라이어 | 육각 렌치\n작업 방법: 위치를 맞춘다. | 덮개를 닫는다.', '')])


class SidewaysGridTest(scan.ScanCase):
    """이름이 왼쪽에 있는 표를 올려 서버가 저장한 단계까지 본다."""
    WORKS = [['순번', '1', '2'], ['작업내용', '전선을 정리한다.', '덮개를 맞춘다.']]
    FIELDS = [['공구', '니퍼', '렌치'], ['주의사항', '손 끼임 주의', '맨손 금지']]

    def values(self, doc, *keys):
        return [tuple(step[key] for key in keys) for step in doc['outline']]

    def places(self, doc):
        return {section['locator']: section['text'] for section in doc['sections'] if section['locator'].endswith('표')}

    def test_transpose_keeps_steps_and_source(self):
        rows = [['순번', '작업내용', '공구', '주의사항', '규격'], ['1', '축을 먼저 닦는다.', '', '분진을 조심한다.', 'M4'], ['2', '덮개를 장착한다.', '십자 드라이버', '', 'M6']]
        up, left = self.upload([table(40, 60, rows)]), self.upload([table(40, 60, list(zip(*rows)))])
        keys = 'title', 'detail', 'tool', 'spec', 'caution', 'issues', 'ordered'
        self.assertEqual(self.values(left, *keys), self.values(up, *keys))
        self.assertEqual(self.values(left, 'tool', 'spec'), [('', 'M4'), ('십자 드라이버', 'M6')])
        self.assertTrue(all(step['quote'] in self.places(left)[step['locator']] for step in left['outline']))
        self.assertEqual(self.saved(left, left['outline'])['outline'], left['outline'])

    def test_rows_about_the_whole_work_above_the_steps(self):
        edges = [40, 120, 335, 550]
        doc = self.upload([[*row(60, [40, 120, 335, 400, 550], ['작업명', '덮개 교체', '작업자', '2명']),
                            *(item for at, texts in enumerate(self.WORKS + self.FIELDS, 1) for item in row(60 + 24 * at, edges, texts))]])
        self.assertEqual(self.places(doc)['PDF 1쪽 1번 표'].splitlines()[:2], ['작업명 덮개 교체 작업자 2명', '순번 | 작업내용 | 공구 | 주의사항'])
        self.assertEqual(self.values(doc, 'title', 'tool', 'caution'), [('전선을 정리한다.', '니퍼', '손 끼임 주의'), ('덮개를 맞춘다.', '렌치', '맨손 금지')])

    def test_quote_of_a_name_over_two_columns(self):
        """읽을 때 되풀이한 이름이 근거에 들어가면 check_outline이 변환 전체를 실패로 끝낸다."""
        doc = self.upload([[*row(60, [40, 180, 420, 550], ['공정명', '작업 방법', '공구']), *row(84, [40, 70, 180, 420, 550], ['1', '커버 분리', '커버의 나사를 푼다.', '육각 렌치'])]])
        self.assertEqual(self.values(doc, 'title', 'quote'), [('커버 분리', '1 | 커버 분리 | 커버의 나사를 푼다. | 육각 렌치')])
        self.assertEqual(self.saved(doc, doc['outline'])['outline'], doc['outline'])

    def test_adjacent_page_fields_are_recovered_and_table_numbers_stay(self):
        other = table(40, 180, [['코드', '값'], ['REF-A', 'AX']])
        doc = self.upload([table(40, 768, self.WORKS), [*table(40, 30, self.FIELDS), *other]])
        self.assertEqual(self.values(doc, 'tool', 'caution'), [('니퍼', '손 끼임 주의'), ('렌치', '맨손 금지')])
        self.assertEqual(list(self.places(doc)), ['PDF 1쪽 1번 표', 'PDF 2쪽 2번 표'])
        self.assertIn('PDF 1쪽 1번 표: PDF 2쪽 1번 표에 이어진 공구·주의사항 칸을 함께 읽었습니다.', doc['error'])
        self.assertEqual(self.saved(doc, doc['outline'])['outline'], doc['outline'])

    def test_other_names_and_repeated_rows_on_the_next_page(self):
        """규격과 토크만 이어져도, 순번 줄과 쪽마다의 머리글과 쪽 번호가 되풀이되어도 잇는다."""
        rows = [self.WORKS[0], ['규격', 'M4', 'M6'], ['토크', '5 N·m', '8 N·m']]
        pages = [[*lines(8, '가상 설비 조립 지침'), *table(40, top, cells), ('글', 280, 815, f'- {number} -')] for number, (top, cells) in enumerate(((760, self.WORKS), (30, rows)), 1)]
        doc = self.upload(pages)
        self.assertEqual(list(self.places(doc)), ['PDF 1쪽 1번 표'])
        self.assertEqual(self.values(doc, 'spec', 'detail'), [
            ('M4', '작업내용: 전선을 정리한다.\n규격: M4\n토크: 5 N·m'), ('M6', '작업내용: 덮개를 맞춘다.\n규격: M6\n토크: 8 N·m')])
        self.assertIn('규격·토크 칸을 함께 읽었습니다', doc['error'])

    def test_table_over_three_pages(self):
        doc = self.upload([table(40, 768, self.WORKS), *(table(40, 30, [one]) for one in self.FIELDS)])
        self.assertEqual(self.values(doc, 'tool', 'caution'), [('니퍼', '손 끼임 주의'), ('렌치', '맨손 금지')])
        self.assertEqual(list(self.places(doc)), ['PDF 1쪽 1번 표'])

    def test_steps_going_on_without_names(self):
        """이름 없이 3번부터 이어진 표에는 앞 쪽의 이름을 다시 적는다."""
        doc = self.upload([table(40, 740, self.WORKS + self.FIELDS[:1]), table(40, 30, [['3', '4'], ['벨트를 뺀다.', '축을 뺀다.'], ['지렛대', '']], width=343)])
        self.assertEqual(self.values(doc, 'title', 'tool'), [('전선을 정리한다.', '니퍼'), ('덮개를 맞춘다.', '렌치'), ('벨트를 뺀다.', '지렛대'), ('축을 뺀다.', '')])
        self.assertEqual(self.places(doc)['PDF 2쪽 1번 표'], '순번 | 작업내용 | 공구\n3 | 벨트를 뺀다. | 지렛대\n4 | 축을 뺀다.')

    def test_uncertain_table_is_read_apart_with_a_note(self):
        for name, later in (('세로선이 다름', table(40, 30, self.FIELDS, width=400)), ('사이에 다른 글', [*lines(8, '별도 교환 도구'), *table(40, 30, self.FIELDS)])):
            with self.subTest(name):
                doc = self.upload([table(40, 768, self.WORKS), later])
                self.assertEqual(self.values(doc, 'tool'), [('',), ('',)])
                self.assertEqual(list(self.places(doc)), ['PDF 1쪽 1번 표', 'PDF 2쪽 1번 표'])
                self.assertIn('PDF 2쪽 1번 표: PDF 1쪽 1번 표에 이어진 표인지 확실하지 않아 따로 읽었습니다.', doc['error'])

    def test_tables_are_read_even_if_joining_or_turning_fails(self):
        pages = [table(40, 768, self.WORKS), table(40, 30, self.FIELDS)]
        for name, count in (('continuation', 2), ('upright', 1)):
            with self.subTest(name), mock.patch.object(scan.pdf, name, side_effect=ValueError), self.assertLogs(level='ERROR'):
                parts = [part for page in scan.pdf.read_pages(write_pdf(pages)) for part in scan.pdf.sections(page)]
                self.assertEqual(sum(part['locator'].endswith('표') for part in parts), count)


class SavedFormTest(scan.ScanCase):
    def three(self, doc):
        return [(step['title'], step['detail'], step['caution'], step['tool']) for step in doc['outline']]

    def test_saved_form_is_divided_the_same_way(self):
        doc = self.upload([lines(60, *scan.STEPS), drawn(FORM)])
        self.assertEqual({part['locator']: part.get('grid') for part in doc['sections']}, {'PDF 1쪽': None, 'PDF 2쪽': None, 'PDF 2쪽 1번 표': GRID})
        sheet = doc['outline'][-1]
        self.assertEqual(self.three(doc)[-1], ('받침 조립.', DETAIL, '방향 주의', '전동 드릴 | 토크렌치'))
        self.assertEqual(sheet['quote'], TEXT)
        parts = scan.llm.source_of(doc['sections'])(sheet)
        self.assertEqual((parts.title, parts.detail, parts.caution), self.three(doc)[-1][:3])
        self.assertEqual(self.three(self.saved(doc, doc['outline'])), self.three(doc))
        self.assertEqual(self.log(), [])

    def test_manual_saved_without_places_opens_as_before(self):
        doc = self.upload([drawn(FORM)])
        plain = [{key: part[key] for key in ('locator', 'text')} for part in doc['sections']]
        scan.store.execute('UPDATE wisync_server.manual_work SET sections=%s WHERE manual_id=%s', (scan.store.as_json(plain), self.key))
        old = self.get()
        self.assertEqual((old['sections'], self.three(old)), (plain, self.three(doc)))
        self.assertEqual(self.three(self.saved(old, old['outline'])), self.three(doc))


if __name__ == '__main__':
    unittest.main()

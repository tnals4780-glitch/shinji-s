"""올리기 전 이름·개정일 찾기 시험. 이름, 번호, 날짜는 모두 지어낸 합성 PDF만 쓴다. 데이터베이스와 AI는 쓰지 않는다.

실행: python -B -m unittest back-end/tests/test_manual_info.py
"""
import datetime
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'back-end'), str(Path(__file__).parent)]
import manual_info  # noqa: E402
import pdf  # noqa: E402
from scan_pages import lines, table, write_pdf  # noqa: E402

LATEST = datetime.date(2027, 12, 31)


def found(*pages):
    source = write_pdf(list(pages))
    read = list(pdf.read_pages(source))[:manual_info.PAGES]
    return manual_info.find(read, LATEST)


def value(result, key):
    return (result.get(key) or {}).get('value')


class FindTest(unittest.TestCase):
    def test_header_table(self):
        got = found(table(40, 40, [['문서번호', 'WI-900-0001', '개정번호', 'Rev.3']])
                    + table(40, 60, [['문서명', '시험용 받침 조립 작업지침서']], height=20)
                    + table(40, 80, [['개정일', '2026. 1. 5.', '제정일', '2024-03-02', '출력일', '2026-12-30']])
                    + lines(200, '1. 받침을 놓는다.'))
        self.assertEqual(value(got, 'date'), '2026-01-05')
        self.assertEqual(value(got, 'name'), '시험용 받침 조립 작업지침서')
        self.assertIn('PDF 1쪽', got['date']['where'])

    def test_same_line_ignores_other_dates(self):
        got = found(lines(40, '제정일 2024.03.02 개정일자 2026년 2월 9일 시행일 2026.03.01', '문서 제목 : 판넬 체결 작업 표준서'))
        self.assertEqual(value(got, 'date'), '2026-02-09')
        self.assertEqual(value(got, 'name'), '판넬 체결 작업 표준서')

    def test_only_issue_and_print_dates(self):
        got = found(lines(40, '발행일 2026-01-01', '출력일: 2026-12-30', '작성일 2025.12.01'))
        self.assertNotIn('date', got)
        self.assertIn('찾지 못했어요', got['date_note'])

    def test_conflicting_revision_dates(self):
        got = found(lines(40, '개정일 2026-01-05'), lines(40, '개정일 2026-02-01'))
        self.assertNotIn('date', got)
        self.assertIn('여러 개', got['date_note'])

    def test_same_header_on_every_page(self):
        head = table(40, 40, [['개정일', '2026-04-10']])
        got = found(head + lines(100, '1. 볼트를 조인다.'), head + lines(100, '2. 덮개를 닫는다.'))
        self.assertEqual(value(got, 'date'), '2026-04-10')

    def test_impossible_date(self):
        got = found(table(40, 40, [['개정일', '2026-02-30']]))
        self.assertNotIn('date', got)
        self.assertIn('달력에 없거나', got['date_note'])

    def test_far_future_date(self):
        got = found(lines(40, '개정일 2031-01-01'))
        self.assertNotIn('date', got)

    def test_history_matches_current_revision(self):
        got = found(table(40, 40, [['개정번호', 'Rev.2']]),
                    table(40, 40, [['개정번호', '개정일자', '내용'], ['0', '2024-01-02', '제정'], ['1', '2025-05-06', '값 수정'],
                                   ['2', '2026-03-04', '순서 변경']]))
        self.assertEqual(value(got, 'date'), '2026-03-04')
        self.assertEqual(got['date']['how'], '개정 이력의 현재 판')

    def test_history_without_current_revision(self):
        got = found(table(40, 40, [['판', '일자', '내용'], ['1', '2025-05-06', '제정'], ['2', '2026-03-04', '수정']]))
        self.assertNotIn('date', got)

    def test_one_row_table_below(self):
        got = found(table(40, 40, [['문서명', '개정일'], ['도장 건조 지침서', '2026/07/08']]))
        self.assertEqual(value(got, 'date'), '2026-07-08')
        self.assertEqual(value(got, 'name'), '도장 건조 지침서')

    def test_cover_title(self):
        got = found(lines(40, '(주)시험정밀', '작업지침서', '레이저 마킹 작업지침서', '공정명: 마킹'))
        self.assertEqual(value(got, 'name'), '레이저 마킹 작업지침서')

    def test_generic_or_company_only(self):
        got = found(lines(40, '(주)시험정밀 작업지침서', '작업지침서', '공정명: 마킹', '1. 전원을 켠다.'))
        self.assertNotIn('name', got)
        self.assertIn('찾지 못했어요', got['name_note'])

    def test_two_cover_titles(self):
        got = found(lines(40, '레이저 마킹 작업지침서', '레이저 세척 작업지침서'))
        self.assertNotIn('name', got)
        self.assertIn('여러 개', got['name_note'])

    def test_name_and_date_independent(self):
        got = found(lines(40, '문서명: 와이어 압착 작업지침서', '1. 압착한다.'))
        self.assertEqual(value(got, 'name'), '와이어 압착 작업지침서')
        self.assertNotIn('date', got)
        got = found(lines(40, '개정일: 2026-05-06', '1. 압착한다.'))
        self.assertNotIn('name', got)
        self.assertEqual(value(got, 'date'), '2026-05-06')

    def test_label_and_value_on_one_line_without_colon(self):
        pages = [{'page': 1, 'lines': [], 'tables': [], 'scanned': ['문서명 스캔 시험 받침 조립 작업지침서', '개정일 2026-04-15', '제정일 2024-02-01']}]
        got = manual_info.find(pages, LATEST)
        self.assertEqual(value(got, 'name'), '스캔 시험 받침 조립 작업지침서')
        self.assertEqual(got['name']['how'], '문서명 표기')
        self.assertEqual(value(got, 'date'), '2026-04-15')
        got = found(lines(40, '제목 판넬 체결 작업 표준서'))
        self.assertEqual(value(got, 'name'), '판넬 체결 작업 표준서')

    def test_scanned_lines(self):
        pages = [{'page': 1, 'lines': [], 'tables': [], 'scanned': ['| 문서명 | 스캔 받침 작업지침서 |', '| 개정일 | 2026.08.09 |']}]
        got = manual_info.find(pages, LATEST)
        self.assertEqual(value(got, 'name'), '스캔 받침 작업지침서')
        self.assertEqual(value(got, 'date'), '2026-08-09')
        self.assertIn('그림', got['date']['where'])


class ReadTest(unittest.TestCase):
    """manuals.read_info가 부르는 길. 그림 읽기는 대역을 쓴다."""
    scan = [[('그림', 0, 0, 595, 842, __import__('PIL.Image').Image.new('L', (40, 40), 200))]]

    def test_not_pdf(self):
        with self.assertRaises(pdf.UnreadablePdf):
            manual_info.read(b'%PDF-broken', lambda: True, None, ValueError)

    def test_scan_without_ai(self):
        got = manual_info.read(write_pdf(self.scan), lambda: False, None, ValueError)
        self.assertNotIn('date', got)
        self.assertIn('AI로 읽지 못했어요', got['date_note'])

    def test_scan_with_reader(self):
        read = mock.Mock(return_value=['| 문서명 | 스캔 압착 작업지침서 |', '개정일: 2026.03.04'])
        got = manual_info.read(write_pdf(self.scan), lambda: True, read, ValueError)
        self.assertEqual(read.call_args.args[1], 1)
        self.assertEqual(value(got, 'name'), '스캔 압착 작업지침서')
        self.assertEqual(value(got, 'date'), '2026-03-04')

    def test_scan_reader_fails(self):
        got = manual_info.read(write_pdf(self.scan), lambda: True, mock.Mock(side_effect=ValueError('x')), ValueError)
        self.assertIn('AI로 읽지 못했어요', got['name_note'])

    def test_text_pdf_reads_only_first_pages(self):
        source = write_pdf([lines(40, '문서명: 시험 압착 작업지침서', '개정일: 2026-05-06')] + [lines(40, '개정일: 2026-09-09')] * 2
                           + [lines(40, '개정일: 2027-01-01')])
        got = manual_info.read(source, lambda: False, None, ValueError)
        self.assertEqual(value(got, 'name'), '시험 압착 작업지침서')
        self.assertIn('여러 개', got['date_note'])
        self.assertNotIn('2027-01-01', got['date_note'])


if __name__ == '__main__':
    unittest.main()

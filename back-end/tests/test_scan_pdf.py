"""스캔 PDF 시험: 쪽 고르기, 300쪽 한도, 겹침, 실패, 내용 확인과 승인까지. 임시 PostgreSQL과 대역 AI, 합성 PDF만 쓴다.

실행: python -B -m unittest discover -s back-end/tests
"""
import csv
import io
import json
import os
import random
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import httpx
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'back-end'), str(ROOT / 'ai'), str(ROOT / 'ai' / 'tests'), str(Path(__file__).parent)]
from ai.llm.local import DEFAULT_MODEL, OllamaClient  # noqa: E402
from pg_temp import TempPostgres, find_bin  # noqa: E402
import scan_pages as draw  # noqa: E402
from scan_pages import BODY, FULL, STEPS, W, footer, header_table, lines, long_header, number_only, table, tall_header, write_pdf  # noqa: E402

try:
    from ai.llm import pdf_vision as vision
except ImportError:  # LLM 담당의 그림 읽기가 아직 없는 QA. 글 시험과 WithoutVisionTest만 돈다
    vision = None

PHOTO = ('그림', 300, 300, 555, 560)
SHAPES = [('도형', 50 + column * 50, 120 + row * 30, 80 + column * 50, 135 + row * 30) for row in range(20) for column in range(9)]
LONG = ['주전원 차단기를 내리고 잠금 장치를 건 다음 잔류 전압이 없는지 측정기로 두 번 확인한다.',
        '받침대를 작업대 위에 올리고 네 모서리의 고정 구멍이 표시선과 맞는지 눈으로 확인한다.',
        'M8 볼트 네 개를 손으로 먼저 끼우고 대각선 차례로 토크 렌치를 써서 25 N·m로 조인다.',
        '조립한 받침을 손으로 흔들어 움직이지 않는지 보고 확인표에 작업자 이름과 시각을 적는다.']
UNIQUE_HEADER = ['시험용 받침 조립 품질 보증과 시범 작업 지침서 제목 및 적용 범위 안내 표지 자료',
                 '문서 관리 부서 시험 생산 기술 담당 문서 번호 WI-000-0001 개정 번호 Rev.703 시행 연도 이천이십육',
                 '배포 부서 시험 교육 실습실과 시험 품질 확인 담당 승인 구분 시범 사용 전용 사본']
SHORT = ['1. 로봇 전원을 끈다.', '2. 덮개 나사를 푼다.', '3. 벨트를 벗긴다.', '4. 새 벨트를 끼운다.', '5. 덮개를 닫는다.']
HALF = ('그림', 40, 420, 555, 800)
# 이름: (쪽들, 그림으로 읽어야 하는 쪽)
KINDS = {
    '글만 있는 문서': ([lines(60, *STEPS)] * 2, []),
    '글자가 없는 스캔': ([[FULL]] * 2, [1, 2]),
    '쪽 번호만 글자': ([number_only(n) for n in (1, 2, 3)], [1, 2, 3]),
    '짧은 머리글과 본문 스캔': ([[('글', 40, 20, '시험용 작업지침서 WI-000-0001'), BODY, footer(n)] for n in (1, 2, 3)], [1, 2, 3]),
    '표 머리글과 본문 스캔': ([[*header_table(n), BODY, footer(n)] for n in (1, 2, 3)], [1, 2, 3]),
    '표 머리글과 본문 스캔 한 쪽': ([[*header_table(1), BODY, footer(1)]], [1]),
    '높은 표 머리글과 스캔': ([tall_header(n) for n in (1, 2, 3)], [1, 2, 3]),
    '높은 표 머리글과 스캔 한 쪽': ([tall_header(1)], [1]),
    '되풀이되는 긴 표 머리글과 스캔': ([long_header(n) for n in (1, 2, 3)], [1, 2, 3]),
    '쪽 전체 스캔 위에 표 머리글': ([[FULL, *header_table(n)] for n in (1, 2)], [1, 2]),
    '머리글이 같은 글 쪽과 스캔 쪽': ([[*header_table(1), *lines(150, *STEPS)], [*header_table(2), BODY]], [2]),
    '쪽의 일부만 차지하는 스캔': ([[('그림', 36, 254, 576, 382)]], [1]),
    '띠로 조각난 스캔': ([[*(('그림', 0, y * 84, W, y * 84 + 84) for y in range(10)), footer(1)]], [1]),
    '글자를 도형으로 바꾼 쪽': ([[*SHAPES, footer(1)]], [1]),
    '그 쪽에만 있는 긴 머리글과 스캔': ([[*lines(40, *UNIQUE_HEADER), ('그림', 40, 290, 555, 700)]], [1]),
    '긴 머리글과 바닥글 사이의 스캔': ([[*lines(40, *UNIQUE_HEADER), ('그림', 40, 290, 555, 740), ('글', 40, 800, '시험 생산 기술 담당 부서 보관용 사본, 무단 복사와 외부 반출을 금함')]], [1]),
    '긴 머리글만 있고 그림이 없는 쪽': ([lines(40, *UNIQUE_HEADER)], []),
    '번호 붙은 작업 문장과 아래 큰 사진': ([[*lines(40, *(f'{n}. {text}' for n, text in enumerate(LONG, 1))), ('그림', 40, 290, 555, 740)]], []),
    '작업 문장 두 줄과 아래 큰 사진': ([[*lines(40, *LONG[:2]), ('그림', 40, 290, 555, 740)]], []),
    '작업 문장 한 줄과 아래 큰 그림': ([[*lines(40, LONG[0]), ('그림', 40, 290, 555, 740)]], [1]),  # 문장이 하나면 머리글과 가를 수 없어 읽는다
    '짧은 문장 다섯 줄과 반쪽 사진': ([[*lines(60, *SHORT), HALF]], []),
    '짧은 문장 세 줄과 반쪽 사진': ([[*lines(60, *SHORT[:3]), HALF]], []),
    '짧은 문장 두 줄과 반쪽 사진': ([[*lines(60, *SHORT[:2]), HALF]], []),
    '위 사진과 가운데 문장 네 줄': ([[('그림', 40, 60, 555, 400), *lines(430, *SHORT[:4])]], []),
    '짧은 문장 네 줄과 사진 두 장': ([[*lines(60, *SHORT[:4]), ('그림', 40, 200, 290, 780), ('그림', 300, 200, 555, 780)]], []),
    '제목 한 줄과 스캔한 표': ([[('글', 40, 30, '3. 배선 작업표'), ('그림', 30, 70, 565, 800)]], [1]),
    '같은 자리에 되풀이되는 문장 두 줄과 스캔': ([[*lines(40, '1. 보호구를 쓴다.', '2. 전원을 끈다.'), BODY]] * 2, [1, 2]),  # 되풀이되면 머리글이다
    '이름뿐인 표와 아래 큰 사진': ([[*table(40, 40, [['부품 이름', '규격과 재질', '필요한 수량', '보관 장소']] + [[f'시험용 부품 {n}', '표면 처리 강철', '네 개씩 한 묶음', '두 번째 서랍']
                                             for n in range(9)]), ('그림', 40, 290, 555, 740)]], [1]),  # 표 머리글과 가를 수 없어 읽는다
    '글 본문과 작은 사진': ([[*lines(60, *STEPS), PHOTO]], []),
    '글 본문과 반 넘는 사진': ([[*lines(60, *LONG), ('그림', 40, 300, 555, 790)]], []),
    '머리글이 같고 글 본문과 반 넘는 사진': ([[*header_table(n), *lines(120, *(f'{chr(0xAC00 + n)} 공정: {t}' for t in LONG)), footer(n),
                                     ('그림', 40, 230, 555, 790)] for n in (1, 2, 3)], []),
    '틀이 같고 수치만 다른 공정표': ([[*header_table(n), *table(40, 120, [[f'순서 {row}', '받침 볼트 조임', f'{n + row}.5 N·m', '토크 렌치 사용'] for row in range(1, 21)]),
                              ('그림', 40, 560, 555, 790)] for n in (1, 2, 3)], []),
    '사진이 반을 넘고 글이 몇 마디뿐인 쪽': ([[*lines(60, *STEPS), ('그림', 40, 230, 555, 790)]], []),
    '글 본문과 배경 그림': ([[FULL, *lines(100, *(LONG * 3))]], []),
    '글자층이 있는 스캔': ([[FULL, *lines(100, *LONG, *STEPS, *LONG, *LONG)]], []),
    '로고와 짧은 제목': ([[('그림', 40, 30, 120, 60), ('글', 200, 400, '시험 매뉴얼')]], []),
    '쪽 번호만 있는 빈 쪽': ([[footer(1)]], []),
}

# 작업 문장 두 줄 아래에 붙인 그림: 이름 → (그림, 읽어야 하는가)
INSIDE = {
    '스캔 본문': (draw.scanned_text, True),
    '스캔 표': (draw.scanned_table, True),
    '1도 기운 본문': (lambda: draw.tilted(draw.scanned_text(), 1), True),
    '반대로 기운 표': (lambda: draw.tilted(draw.scanned_table(), -1), True),
    '흐린 본문': (lambda: draw.blurred(draw.scanned_text(), 1.8), True),
    '흐리고 기운 표': (lambda: draw.blurred(draw.tilted(draw.scanned_table(), 1), 1.5), True),
    '회색 바탕 본문': (lambda: draw.scanned_text(190, 50), True),
    '회색 바탕에 기울고 흐린 본문': (lambda: draw.blurred(draw.tilted(draw.scanned_text(190, 50), -1, 190), 1.2), True),
    '한 줄': (lambda: draw.few_lines('Verify the scanned calibration value at 6.5 mm.'), True),
    '두 줄': (lambda: draw.few_lines(*draw.WORDS[:2]), True),
    '짧은 값 한 줄': (lambda: draw.few_lines('Torque: 18 N-m'), True),
    '회색 종이 한 줄': (lambda: draw.few_lines(draw.WORDS[0], paper=190), True),
    '기울고 흐린 두 줄': (lambda: draw.blurred(draw.tilted(draw.few_lines(*draw.WORDS[:2]), 1), 1.5), True),
    '빈 그림': (lambda: draw.few_lines(), False),
    '회색 빈 그림': (lambda: draw.few_lines(paper=190), False),
    '얼룩 하나': (draw.speck, False),
    '설명 한 줄 붙은 사진': (lambda: draw.captioned(draw.photo(40, 220)), False),
    '설명 한 줄 붙은 밝은 사진': (lambda: draw.captioned(draw.pale_photo()), False),
    '설명 한 줄 붙은 도면': (lambda: draw.captioned(draw.drawing(0)), False),
    '긴 설명이 붙은 원 하나': (lambda: draw.captioned(draw.one_circle(), 'Fig. 3  Seat of the bearing and the ring, seen from the front'), False),
    '사진': (lambda: draw.photo(40, 220), False),
    '어두운 사진': (lambda: draw.photo(5, 80), False),
    '선으로 그린 도면': (lambda: draw.drawing(0), False),
    '부품 번호와 치수가 흩어진 도면': (lambda: draw.drawing(18), False),
    '글이 빽빽한 도면': (lambda: draw.drawing(40), False),
    '글이 아주 빽빽한 도면': (lambda: draw.drawing(90), False),
    '기운 도면': (lambda: draw.tilted(draw.drawing(18), 1), False),
    '회로도': (draw.circuit, False),
    '이름이 줄지은 배선도': (draw.wiring, False),
    '지그재그': (draw.springs, False),
    '두세 낱말만 적힌 그림': (draw.few_words, False),
    '곡선 그래프': (draw.curve, False),
}


def two_lines(image):
    return [*lines(40, *SHORT[:2]), ('그림', 60, 150, 535, 750, image)]


WARNED = ['- 보호 장갑과 보안경을 착용한다.', '- 필터를 물로 씻지 않는다.', '- 에어건을 사람에게 향하지 않는다.', '- 커버에 손이 끼이지 않게 주의한다.', '- 볼트를 규정 토크보다 세게 조이지 않는다.', '- 젖은 손으로 만지지 않는다.',
          '- 이상이 있으면 작업을 멈추고 관리자에게 알린다.', '- 교육을 받은 사람만 작업한다.', '- 흘린 기름은 바로 닦는다.', '- 작업이 끝나면 공구 수량을 확인한다.', '- 회전체에 손을 대지 않는다.', '- 필터를 떨어뜨리지 않게 주의한다.']


def warned(count, top=30):
    """글자로 된 주의사항."""
    return lines(top, '※ 주의사항', *WARNED[:count], gap=16)


def pictured(rows, left, top, widths=(30, 190, 80), height=18, clean=lambda image: image):
    """작업표를 그림으로 만들어 (left, top)에 붙인다. 3배로 그린다."""
    image = Image.new('L', (sum(widths) * 3 + 3, len(rows) * height * 3 + 3), 255)
    pen = ImageDraw.Draw(image)
    for r, row in enumerate(rows):
        for c, text in enumerate(row):
            x, y = sum(widths[:c]) * 3, r * height * 3
            pen.rectangle((x, y, x + widths[c] * 3, y + height * 3), outline=0, width=2)
            pen.text((x + 9, y + 12), text, font=ImageFont.load_default(26), fill=0)
    return ('그림', left, top, left + sum(widths[:len(rows[0])]), top + len(rows) * height, clean(image))


DOWN = [['No', 'Work', 'Tool'], ['1', 'Turn the main switch off.', 'Lock'], ['2', 'Loosen the four cover bolts.', 'Wrench'], ['3', 'Lift the cover and remove it.', 'Gloves'], ['4', 'Blow the dust off the filter.', 'Air gun']]
ACROSS = [['No', '1', '2', '3'], ['Work', 'Turn the switch off.', 'Loosen four bolts.', 'Lift the cover off.'], ['Tool', 'Lock', 'Wrench', 'Gloves']]
FOUR = [('그림', 40 + at * 130, 640, 160 + at * 130, 730, draw.photo(40, 220)) for at in range(4)]


def strips(count, top=260):
    """단계마다 따로 붙인, 글 한 줄짜리 그림과 사진."""
    return [one for at in range(count) for one in (pictured([[DOWN[at + 1][1]]], 60, top + at * 100, (240,)), ('그림', 60, top + 22 + at * 100, 180, top + 90 + at * 100, draw.photo(40, 220)))]


# 주의사항만 글자인 쪽: 이름 → (쪽, 읽어야 하는가)
ONLY_WARNED = {
    **{f'주의사항 {count}줄과 표': ([*warned(count), pictured(DOWN, 60, 260)], True) for count in (1, 2, 3, 6, 12)},
    '표 아래의 주의사항': ([pictured(DOWN, 60, 40), *warned(6, 200)], True),
    '표 옆의 주의사항': ([pictured(DOWN, 20, 40), *[('글', 330, 40 + at * 16, text[:18]) for at, text in enumerate(WARNED[:6])]], True),
    '제목 없는 주의사항': ([*lines(30, *WARNED[:6]), pictured(DOWN, 60, 260)], True),
    '가로로 읽는 표': ([*warned(8), pictured(ACROSS, 60, 260, (40, 120, 120, 120))], True),
    '표 둘': ([*warned(8), pictured(DOWN[:3], 60, 260), pictured(DOWN[:1] + DOWN[3:], 60, 400)], True),
    '두 단계뿐인 표': ([*warned(8), pictured(DOWN[:3], 60, 260)], True),
    '한 단계뿐인 표': ([*warned(3), pictured(DOWN[:2], 60, 260)], True),
    '흐린 표': ([*warned(8), pictured(DOWN, 60, 260, clean=lambda image: draw.blurred(image, 1.5))], True),
    '기운 표': ([*warned(8), pictured(DOWN, 60, 260, clean=lambda image: draw.tilted(image, 1))], True),
    '회색 종이 표': ([*warned(8), pictured(DOWN, 60, 260, clean=lambda image: image.point(lambda value: 45 + value * 6 // 10))], True),
    '사진 넷과 작은 표': ([*warned(8), pictured(DOWN, 60, 260), *FOUR], True),
    '단계마다 따로인 그림': ([*warned(8), *strips(3)], True),
    '순번은 글자이고 작업 칸만 그림인 표': ([*warned(8), *table(40, 260, [['순번', '작업 내용', '공구'], ['1', '', '렌치'], ['2', '', '니퍼'], ['3', '', '천']]),
                                *(pictured([[DOWN[at][1]]], 215, 262 + at * 20, (168,), 16) for at in (1, 2, 3))], True),
    '사진 넷': ([*warned(8), *FOUR], False),
    **{f'주의사항과 {name}': ([*warned(8), ('그림', 60, 200, 535, 780, make())], False) for name, (make, wanted) in INSIDE.items() if not wanted},
}


def cells(top, widths, *rows):
    """너비가 다른 칸으로 된 표."""
    return [one for r, row in enumerate(rows) for c, text in enumerate(row) for x in [40 + sum(widths[:c])]
            for one in (('칸', x, top + r * 20, x + widths[c], top + r * 20 + 20), ('글', x + 3, top + r * 20 + 4, text))]


def form(number, filled=True):
    """공정 이름, 자재, 규격, 수량, 토크, 공구를 칸에 적는 양식. 작업 문장은 없다."""
    def value(text):
        return text if filled else ''
    return [*header_table(number), *cells(100, (70, 445), ('공정명', f'{number}호 전원부 커버')),
            *cells(120, (215, 150, 150), ('자재', '규격', '수량'), *((value(name), value(size), value(f'{number + at} EA')) for at, (name, size) in enumerate((('육각 볼트', 'M8 x 20'), ('평와셔', 'M8'))))),
            *cells(180, (215, 150, 150), ('공구', '토크', '작업 시간'), *((value(name), value(f'{number * 3 + at}.5 N·m'), value(f'{number}분')) for at, name in enumerate(('토크 렌치', '소켓 렌치 13 mm')))),
            *cells(240, (515,), ('작업 사진',)), footer(number),
            *cells(620, (515,), *((value(f'확인 {number}-{at}: 육각 볼트와 평와셔의 상태, 절연 캡의 위치'),) for at in range(4)))]


RAILS = [('그림', 45, 270, 295, 460, draw.rails()), ('그림', 300, 270, 550, 460, draw.rails(2))]
SMALL, LARGE = pictured(DOWN[:2], 60, 480), pictured(DOWN, 60, 480)
PAINTED = pictured([DOWN[0], DOWN[1], DOWN[3]], 60, 480, clean=lambda image: Image.composite(image, image.point(lambda value: value * 4 // 5), Image.linear_gradient('L').resize(image.size).point(lambda value: 255 * (value > 85))))


def plate(text, left, top, width, height, paper=255, ink=0, line=0):
    """이름만 적힌 그림: 로고, 이름표, 스티커. line은 테두리의 두께다."""
    image = Image.new('L', (width * 3, height * 3), 255)
    pen = ImageDraw.Draw(image)
    pen.rectangle((3, 3, width * 3 - 4, height * 3 - 4), fill=paper, outline=0 if line else paper, width=line)
    pen.text((width * 3 // 2, height * 3 // 2), text, font=ImageFont.load_default(32), fill=ink, anchor='mm')
    return ('그림', left, top, left + width, top + height, image)


def black_header(image):
    """머리줄이 검은 바탕에 흰 글인 표."""
    image.paste(image.crop((0, 0, image.width, 55)).point(lambda value: 255 - value), (0, 0))
    return image


def with_photos(count, left, top, widths=(30, 180, 170, 70), height=100):
    """순서, 사진, 작업 내용, 공구 칸이 있는 작업표를 통째로 그림 한 장으로 만든 것. 사진이 커서 종이로 보이지 않는다."""
    pick = random.Random(count)
    image = Image.new('L', (sum(widths) * 3 + 3, (18 + count * height) * 3 + 3), 255)
    pen = ImageDraw.Draw(image)
    for r, row in enumerate([['No', 'Photo', 'Work', 'Tool'], *([no, None, work, tool] for no, work, tool in DOWN[1:count + 1])]):
        y, high = (18 + (r - 1) * height, height) if r else (0, 18)
        for c, text in enumerate(row):
            x = sum(widths[:c])
            pen.rectangle((x * 3, y * 3, (x + widths[c]) * 3, (y + high) * 3), outline=0, width=2)
            if text is None:
                shot = pick.randrange(300)
                image.paste(draw.photo(40, 220).crop((shot, shot, shot + widths[1] * 3 - 30, shot + height * 3 - 30)), (x * 3 + 15, y * 3 + 15))
            else:
                pen.text((x * 3 + 9, (y + high / 2) * 3), text, font=ImageFont.load_default(26), fill=0, anchor='lm')
    return ('그림', left, top, left + sum(widths), top + 18 + count * height, image)


TITLE = lines(400, '시험용 받침 조립 작업지침서', '시험 생산 기술 담당 부서')
VALUES = cells(560, (215, 150, 150), ('자재', '규격', '수량'), *((f'육각 볼트와 평와셔 {at}번', 'M8 x 20', '4 EA') for at in range(1, 6)))
# 쪽에 글자로 있는 것과 그림: 이름 → (쪽, 읽어야 하는가)
TYPED = {
    '양식과 사진 두 장': ([*form(1), *RAILS], False),
    '양식과 한 단계뿐인 표 그림': ([*form(1), SMALL], False),
    '양식과 표 그림': ([*form(1), *RAILS, LARGE], True),
    '값이 빈 양식과 표 그림': ([*form(1, filled=False), SMALL], True),
    '자재표와 사진 두 장': ([*VALUES, *RAILS], False),
    '자재표와 한 단계뿐인 표 그림': ([*VALUES, SMALL], False),
    '글로 적은 값과 한 단계뿐인 표 그림': ([*lines(40, '토크: 12 N·m', '공구: 토크 렌치'), SMALL], False),
    '왼쪽에 이름이 있는 값과 한 단계뿐인 표 그림': ([*cells(300, (100, 158, 100, 157), ('규격', 'M8 x 20', '토크', '12 N·m')), SMALL], False),
    '보호구 표와 한 단계뿐인 표 그림': ([*cells(300, (215, 300), ('보호구', '주의사항'), ('안전모', '작업 구역에서 꼭 쓴다.')), SMALL], True),
    '제목과 작은 로고뿐인 표지': ([*TITLE, plate('ACME Co.', 260, 780, 80, 37)], False),
    '제목과 큰 로고뿐인 표지': ([*TITLE, plate('ACME MACHINERY', 180, 600, 240, 105)], False),
    '주의사항과 이름표 그림': ([*warned(8), plate('MODEL AX-200', 60, 300, 150, 40)], False),
    '주의사항과 큰 이름표 그림': ([*warned(8), plate('MODEL AX-200', 60, 300, 300, 100)], False),
    '제목과 상자 로고뿐인 표지': ([*TITLE, plate('ACME MACHINERY', 180, 600, 240, 40, line=9)], False),
    '주의사항과 검은 바탕 로고': ([*warned(8), plate('ACME MACHINERY', 60, 300, 240, 40, paper=30, ink=250)], False),
    '주의사항과 머리줄이 검은 한 단계 표': ([*warned(8), pictured(DOWN[:2], 60, 480, clean=black_header)], True),
    '작업 칸만 그림인 한 단계 표': ([*warned(8), *table(40, 260, [['순번', '작업 내용', '공구'], ['1', '', '렌치']]), pictured([[DOWN[1][1]]], 215, 282, (168,), 16)], True),
    '공구 칸이 없고 작업 칸만 그림인 한 단계 표': ([*warned(8), *table(40, 260, [['순번', '작업 내용'], ['1', '']]), pictured([[DOWN[1][1]]], 300, 282, (168,), 16)], True),
    '머리글 표의 로고': ([*table(40, 20, [['', '제목', '문서번호'], ['', '받침 조립 작업지침서', 'WI-1']]), plate('ACME Co.', 60, 22, 120, 16), *warned(8, 100)], False),
    '주의사항과 사진 칸이 있는 표': ([*warned(8), with_photos(3, 60, 300)], True),
    '주의사항과 사진 칸이 작은 표': ([*warned(8), with_photos(3, 60, 300, (30, 120, 190, 80), 80)], True),
    '작업 문장과 사진 칸이 작은 표': ([*lines(40, *LONG, *SHORT), with_photos(3, 60, 300, (30, 120, 190, 80), 80)], False),
    '작업 문장과 사진 칸이 있는 표': ([*lines(40, *LONG, *SHORT), with_photos(3, 60, 300)], False),
    '주의사항과 사진 두 장': ([*warned(8), *RAILS], False),
    '주의사항과 한 단계뿐인 표 그림': ([*warned(8), SMALL], True),
    '주의사항과 색칠한 표 그림': ([*warned(8), PAINTED], True),
    '문서 정보와 한 단계뿐인 표 그림': ([*header_table(1), SMALL], True),
    '제품 이름이 있는 문서 정보와 표 그림': ([*cells(20, (100, 158, 100, 157), ('문서번호', 'WI-1', '개정일', '2026-01-05'), ('품명', '시험용 펌프', '품번', 'P-100')), SMALL], True),
    '공정 이름뿐인 양식과 표 그림': ([*cells(40, (70, 445), ('공정명', '전원부 커버')), SMALL], True),
}


def setUpModule():
    """서버 모듈은 불러올 때 자료 폴더와 데이터베이스를 연다. 쓰던 자료에 닿지 않게 주소를 먼저 바꾼다."""
    global courses, llm, manuals, measures, pdf, reviews, store, web
    if not find_bin():
        raise unittest.SkipTest('PostgreSQL 서버 도구(initdb)가 없어 시험하지 못함')
    folder = tempfile.TemporaryDirectory(prefix='wisync-scan-', ignore_cleanup_errors=True)
    unittest.addModuleCleanup(folder.cleanup)
    server = TempPostgres(find_bin())
    unittest.addModuleCleanup(server.stop)
    server.start()
    server.psql('postgres', 'postgres', '-c', 'GRANT wisync_directory_operator TO wisync_app WITH INHERIT FALSE, SET TRUE')
    server.psql('wisync_owner', 'wisync', '-f', ROOT / 'back-end' / 'tables.sql')
    address = f"host=127.0.0.1 port={server.port} dbname=wisync user=wisync_app password={server.passwords['wisync_app']}"
    changed = mock.patch.dict(os.environ, {'WISYNC_DATA_DIR': folder.name, 'WISYNC_CONTENT_DIR': '', 'DATABASE_URL': address,
                                           'WISYNC_MIGRATION_DATABASE_URL': '', 'WISYNC_OLLAMA_PORT': '1'})  # 실제 AI를 부르지 않는다
    changed.start()
    unittest.addModuleCleanup(changed.stop)
    import courses
    import llm
    import main
    import manuals
    import pdf
    import reviews
    import store
    from database.db.directory import accounts
    from values import measures
    from fastapi.testclient import TestClient
    unittest.addModuleCleanup(main.local_db.lock.close)  # 열려 있으면 임시 폴더가 지워지지 않는다
    unittest.addModuleCleanup(store.pool.close)
    with server.connect('wisync_owner') as db:
        accounts.create_admin(db, 'reviewer', 'Test-Only-1234')
        db.execute('UPDATE wisync.user_accounts SET must_change_password=false')
    web = TestClient(main.app, base_url='http://localhost')
    done = web.post('/api/login', json={'username': 'reviewer', 'password': 'Test-Only-1234'})
    assert done.is_success, done.text


def reply(content, reason='stop'):
    return httpx.Response(200, json={'done': True, 'done_reason': reason, 'message': {
        'role': 'assistant', 'content': content if isinstance(content, str) else json.dumps(content, ensure_ascii=False)}})


class StandIn:
    """대역 AI. 그림은 answers의 {쪽: 줄 목록 또는 실패 이름}대로 답하고, 단계는 번호마다 하나로 묶는다."""

    def __init__(self, answers=None, default=()):
        self.answers, self.default, self.read, self.seen = answers or {}, default, [], lambda page: None

    def __call__(self, request):
        if request.url.path == '/api/tags':
            return httpx.Response(200, json={'models': [{'name': DEFAULT_MODEL}]})
        message = json.loads(request.content)['messages'][1]
        data = json.loads(message['content'])
        if message.get('images'):
            return self.image(data['page'])
        if 'pairs' in data:
            return reply({'conflicts': [], 'references': []})
        if 'titles' in data:
            return reply({'machines': []})
        if isinstance(data.get('left'), dict):
            return reply({f'{side}_{part}': '없음' for side in ('left', 'right') for part in ('object', 'item', 'when')} | dict.fromkeys(('object_same', 'item_same', 'when_same'), True))
        if 'left' in data:
            return reply({'left_part': '가', 'right_part': '나', 'answer': 'same'})
        ids, starts = [row['id'] for row in data['lines']], data.get('numbered_line_ids') or [row['id'] for row in data['lines'] if row['text'][0] in 'ⅠⅡⅢⅣ'] or [data['lines'][0]['id']]
        ends = [ids[ids.index(start) - 1] for start in starts[1:]] + ids[-1:]
        return reply({'steps': [{'first': first, 'last': last, 'facts': None} for first, last in zip(starts, ends)]})

    def image(self, page):
        self.read.append(page)
        self.seen(page)
        answer = self.answers.get(page, self.default)
        if answer == '시간 초과':
            raise httpx.ReadTimeout('늦음')
        if answer == '꺼짐':
            raise httpx.ConnectError('꺼짐')
        if answer == '너무 긴 답':
            return reply('{"lines": ["1. 볼트를', 'length')
        if answer == '줄이 너무 많음':
            return reply({'lines': [f'{n}행' for n in range(200)]})
        if answer == '빈 응답':
            return reply('')
        return reply({'lines': answer})


SCAN = ['1. 받침대를 작업대 위에 올린다.', '2. M8 볼트를 25 N·m로 조인다.', '주의: 전원을 켜지 않는다.']


class ScanCase(unittest.TestCase):
    def setUp(self):
        self.ai = StandIn(default=SCAN)
        if vision:
            self.enterContext(mock.patch.object(vision, 'page_image', return_value=b'jpeg'))  # 그리기는 RenderTest에서 본다
        self.enterContext(mock.patch.object(llm.module, 'client', lambda: OllamaClient(transport=httpx.MockTransport(lambda r: self.ai(r)))))

    def upload(self, pages, convert=True):
        source = pages if isinstance(pages, bytes) else write_pdf(pages)
        done = web.post('/api/manuals', data={'process': '시험용 받침 조립', 'version': '1', 'revision_date': '2026-12-01'},
                        files={'file': ('manual.pdf', source, 'application/pdf')})
        self.assertTrue(done.is_success, done.text)
        self.key = done.json()['id']
        return self.convert() if convert else self.get()

    def convert(self):
        while manuals.convert_next():
            pass
        return self.get()

    def get(self):
        return web.get(f'/api/manuals/{self.key}').json()

    def put(self, doc, steps, **more):
        return web.put(f'/api/manuals/{self.key}/review', json={'revision': doc['revision'], 'steps': steps, **more})

    def saved(self, doc, steps, **more):
        done = self.put(doc, steps, **more)
        self.assertEqual(done.status_code, 200, done.text)
        self.assertEqual(done.json(), self.get())  # 다시 열어도 같다
        return done.json()

    def fixed(self, doc, steps, **more):
        """사유를 묻는 값에는 사유를 적어 저장한다."""
        asked = self.put(doc, steps, **more)
        if asked.status_code == 422:
            for one in asked.json()['mismatches']:
                steps[one['step'] - 1]['confirmed'][one['value']] = '원문 그림 기준'
            return self.saved(doc, steps, **more)
        self.assertEqual(asked.status_code, 200, asked.text)
        return self.get()

    def log(self):
        return list(csv.DictReader(io.StringIO(web.get(f'/api/manuals/{self.key}/review-log.csv').text.lstrip('\ufeff'))))

    def refused(self, doc, index, why, **changes):
        """단계 하나를 바꾼 요청이 거절되고, 저장된 값과 이력이 그대로인지 본다."""
        steps, log = json.loads(json.dumps(doc['outline'])), self.log()
        steps[index].update(changes)
        done = self.put(doc, steps)
        self.assertIn(done.status_code, (400, 409), done.text)
        self.assertIn(why, done.json()['detail'])
        self.assertEqual((self.get(), self.log()), (doc, log))

    def texts(self, doc, page):
        return {section['locator'].removeprefix(f'PDF {page}쪽').strip(): section['text']
                for section in doc['sections'] if section['locator'].startswith(f'PDF {page}쪽')}


class ChooseTest(unittest.TestCase):
    def test_picks_scans_and_leaves_text_pages(self):
        for name, (pages, wanted) in KINDS.items():
            with self.subTest(name):
                found = list(pdf.read_pages(write_pdf(pages)))
                pdf.mark_scans(found)
                self.assertEqual([page['page'] for page in found if page['scan']], wanted)

    def test_looks_inside_the_picture_under_two_sentences(self):
        for name, (make, wanted) in INSIDE.items():
            with self.subTest(name):
                found = list(pdf.read_pages(write_pdf([two_lines(make())])))
                pdf.mark_scans(found)
                self.assertEqual(found[0]['scan'], wanted)

    def test_reads_work_in_a_picture_when_only_cautions_are_text(self):
        for name, (page, wanted) in ONLY_WARNED.items():
            with self.subTest(name):
                found = list(pdf.read_pages(write_pdf([page])))
                pdf.mark_scans(found)
                self.assertEqual(found[0]['scan'], wanted)
                self.assertEqual(found[0]['work'], [])

    def test_text_work_with_a_picture(self):
        """작업 내용이 글자로 있어도 그림에 글줄이 셋 넘게 나란하면 읽고, 한 줄짜리 이름이나 사진은 읽지 않는다."""
        native = lines(40, *LONG, *SHORT)
        for name, picture, wanted in (('표', [pictured(DOWN, 60, 300)], True), ('표와 사진 넷', [pictured(DOWN, 60, 300), *FOUR], True), ('본문', [('그림', 60, 300, 535, 780, draw.scanned_text())], True),
                                      ('이름이 적힌 큰 그림', [('그림', 60, 300, 535, 780, draw.few_lines('ACME MACHINERY CO.'))], False), ('사진 넷', FOUR, False),
                                      *((name, [('그림', 60, 300, 535, 780, make())], False) for name, (make, read) in INSIDE.items() if not read)):
            with self.subTest(name):
                found = list(pdf.read_pages(write_pdf([[*native, *picture]])))
                pdf.mark_scans(found)
                self.assertEqual(found[0]['scan'], wanted)
                self.assertTrue(found[0]['work'])

    def test_values_in_cells_are_work(self):
        """규격, 토크, 공구 칸에 값이 있으면 작업 문장이 없어도 글자로 된 작업 내용이다. 문서 정보와 이름뿐이면 아니다."""
        for name, (page, wanted) in TYPED.items():
            with self.subTest(name):
                found = list(pdf.read_pages(write_pdf([page])))
                pdf.mark_scans(found)
                self.assertEqual(found[0]['scan'], wanted)

    def test_cabinet_photos_are_not_tables(self):
        """배전반 사진은 레일과 덕트가 표의 줄처럼 지나도 표가 아니다. 사진이 밝거나 흐려도 같다."""
        for name, tone in (('그대로', lambda value: value), ('1.15배 밝게', lambda value: min(255, int(value * 1.15))),
                           ('대비 0.75배', lambda value: int(128 + (value - 128) * 0.75)), ('감마 0.7', lambda value: int(255 * (value / 255) ** 0.7))):
            photos = [('그림', 45 + at * 255, 270, 295 + at * 255, 460, draw.cabinet(at + 1).point(tone)) for at in range(2)]
            for typed, page in (('양식', form(1)), ('주의사항', warned(8))):
                with self.subTest(f'{typed}, {name}'):
                    found = list(pdf.read_pages(write_pdf([[*page, *photos]])))
                    pdf.mark_scans(found)
                    self.assertFalse(found[0]['scan'])

    def test_many_forms_with_photos_are_not_read(self):
        found = list(pdf.read_pages(write_pdf([[*form(number), *RAILS] for number in range(1, 7)])))
        pdf.mark_scans(found)
        self.assertEqual([page['page'] for page in found if page['scan']], [])

    def test_small_logo_on_every_page_is_not_read(self):
        logo = pictured([['ACME MACHINERY']], 440, 10, (110,), 20)
        found = list(pdf.read_pages(write_pdf([[logo, *warned(count)] for count in (6, 7, 8)] + [[logo, *lines(60, *STEPS)]])))
        pdf.mark_scans(found)
        self.assertEqual([page['scan'] for page in found], [False] * 4)

    def test_pages_without_text_or_pictures_are_not_looked_into(self):
        """글자가 전혀 없는 쪽과 그림이 없는 쪽은 그림 안을 보지 않고 정한다."""
        image = draw.scanned_text()
        for wanted, page in ((True, [('그림', 0, 0, W, 842, image)]), (False, lines(60, *STEPS))):
            with mock.patch.object(pdf, 'written_picture', side_effect=AssertionError) as looked:
                found = list(pdf.read_pages(write_pdf([page])))
            pdf.mark_scans(found)
            self.assertEqual((found[0]['scan'], looked.call_count), (wanted, 0))

    def test_text_layer_over_the_picture_is_not_counted(self):
        """글자층의 글은 이미 꺼냈으므로 그림의 글줄로 세지 않는다."""
        source = write_pdf([two_lines(draw.scanned_text())])
        with pdf.pdfplumber.open(io.BytesIO(source)) as document, pdf.drawn_from(source) as drawing:
            page = document.pages[0]
            self.assertTrue(pdf.written_picture(drawing(), page))
            cover = [{'x0': 60, 'x1': 535, 'top': 150, 'bottom': 750}]
            with mock.patch.object(type(page), 'chars', cover):
                self.assertFalse(pdf.written_picture(drawing(), page))

    def test_page_that_cannot_be_drawn_is_left_as_text(self):
        with mock.patch.object(pdf, 'written_picture', side_effect=ValueError), self.assertLogs(level='ERROR'):
            found = list(pdf.read_pages(write_pdf([two_lines(draw.scanned_text())])))
        pdf.mark_scans(found)
        self.assertFalse(found[0]['scan'])

    def test_page_that_cannot_be_parsed_is_read_as_picture(self):
        with mock.patch.object(pdf, 'read_page', side_effect=ValueError):
            found = list(pdf.read_pages(write_pdf([lines(60, *STEPS)])))
        pdf.mark_scans(found)
        self.assertTrue(found[0]['scan'])

    def test_page_ranges(self):
        self.assertEqual(manuals.page_ranges([1, 2, 3, 7, 9, 10]), '1~3, 7, 9~10쪽')
        self.assertEqual(manuals.page_ranges([1, 3, 5, 6, 7], 2), '1, 3쪽 외 3쪽')


class TextTest(ScanCase):
    def test_text_pdf_is_kept_as_it_was(self):
        doc = self.upload([lines(60, *STEPS[:2]), lines(60, *STEPS[2:])])
        self.assertEqual((self.ai.read, doc['error']), ([], ''))
        self.assertEqual([section['locator'] for section in doc['sections']], ['PDF 1쪽', 'PDF 2쪽'])
        self.assertEqual(doc['sections'][0]['text'], '\n'.join(STEPS[:2]))
        self.assertFalse(any('이미지' in issue for step in doc['outline'] for issue in step['issues']))

    def test_many_text_pages_with_pictures_get_one_notice(self):
        doc = self.upload([[*lines(60, *(f'{chr(0xAC00 + n)} 공정: {text}' for text in LONG)), PHOTO] for n in range(1, 41)])
        self.assertEqual(self.ai.read, [])
        notices = [line for line in doc['error'].split('\n') if '그림 속 글자는 읽지 않았어요' in line]
        self.assertEqual(len(notices), 1)
        self.assertIn('1~40쪽', notices[0])
        self.assertFalse(any('이미지 판독' in section['locator'] for section in doc['sections']))


class WithoutVisionTest(ScanCase):
    """LLM 담당의 그림 읽기가 아직 없는 QA. 이 묶음은 pdf_vision.py가 없는 AI에서도 돌아야 한다."""

    def setUp(self):
        super().setUp()
        self.enterContext(mock.patch.object(llm, 'vision', None, create=True))

    def test_mixed_pdf_keeps_text_and_names_the_unread_page(self):
        doc = self.upload([lines(60, *STEPS), [BODY]])
        self.assertIn(doc['status'], ('draft', 'needs_review'))
        self.assertIn('그림에서 글자를 읽지 못한 쪽: 2쪽', doc['error'])
        self.assertTrue(doc['outline'])
        self.assertEqual(self.ai.read, [])

    def test_text_pdf_is_the_same(self):
        self.assertEqual(self.upload([lines(60, *STEPS)])['error'], '')

    def test_scan_only_is_refused_as_before(self):
        doc = self.upload([[FULL]] * 2)
        self.assertEqual((doc['status'], doc['error']), ('unreadable', '글자를 읽을 수 없는 스캔본이에요. 텍스트형 PDF로 다시 올려 주세요.'))


class ImageCase(ScanCase):
    def setUp(self):
        super().setUp()
        if not vision:
            self.skipTest('LLM 담당의 그림 읽기(pdf_vision.py)가 없음')


class ReadTest(ImageCase):
    def test_scan_process_pairs_use_written_labels_without_rotating_source(self):
        source = ['공정명 | 베어링 교체', '실시 요령 | 베어링을 새것으로 교체한다.',
                  '치공구 | 풀러', '판정 기준 | 누유 없음', '규격 | 6204',
                  '주의사항 | 손 끼임 주의', '작성: 설비팀']
        self.ai.answers[1] = source
        doc = self.upload([[FULL]])
        self.assertEqual(self.texts(doc, 1)['이미지 판독'], '\n'.join(source))
        stage, = self.get()['outline']
        self.assertEqual((stage['title'], stage['tool'], stage['spec'], stage['caution']),
                         ('베어링 교체', '풀러', '6204', '손 끼임 주의'))
        self.assertEqual(stage['quote'], '\n'.join(source))
        self.assertNotIn('작성:', stage['detail'])

    def test_scan_compact_process_form_keeps_tool_and_source(self):
        source = ['공정명 | 축 고정', '작업내용 | 공구 | 주의사항',
                  '나사를 푼다. | 렌치 | 손 끼임 주의', '축을 닦는다. | 천']
        self.ai.answers[1] = source
        doc = self.upload([[FULL]])
        self.assertEqual(self.texts(doc, 1)['이미지 판독'], '\n'.join(source))
        self.assertEqual(len(doc['outline']), 1)
        self.assertEqual(doc['outline'][0]['tool'], '렌치 | 천')

    def test_scan_numbered_heading_stays_with_table(self):
        source = ['3. 덮개 교체', '순번 | 작업내용 | 공구',
                  '1 | 나사를 푼다. | 렌치', '2 | 덮개를 연다. | 니퍼']
        self.ai.answers[1] = source
        doc = self.upload([[FULL]])
        self.assertEqual(self.texts(doc, 1)['이미지 판독'], '\n'.join(source))
        self.assertEqual([step['title'] for step in doc['outline']], ['나사를 푼다.', '덮개를 연다.'])

    def test_scan_mixed_blank_rows_keep_separator_positions(self):
        source = ['순번 | 작업내용 | 규격 | 공구 | 주의사항',
                  '1 | 나사를 푼다. | M8X20 | 렌치 | 손 끼임 주의',
                  '2 | 덮개를 연다. |  | 니퍼 | 맨손 금지',
                  '3 | 축을 닦는다. | 마른 천 | 분진 주의']
        self.ai.answers[1] = source
        doc = self.upload([[FULL]])
        self.assertEqual(self.texts(doc, 1)['이미지 판독'], '\n'.join(' '.join(row.split()) for row in source))
        self.assertEqual(len(doc['outline']), 3)
        self.assertEqual(doc['outline'][1]['tool'], '니퍼')
        self.assertEqual(doc['outline'][1]['caution'], '맨손 금지')

    def test_scan_repeated_rows_are_deduplicated_in_120_variants(self):
        rng = random.Random(1088)
        page = {'page': 1, 'body': 0, 'lines': [], 'tables': []}
        with mock.patch.object(manuals.store, 'one', return_value={'ok': 1}), \
                mock.patch.object(llm, 'read_image') as read_image:
            for case in range(120):
                with self.subTest(case=case):
                    horizontal = bool(case % 2)
                    count = rng.randint(2, 5)
                    work = [f'{i}번 나사를 푼다.' for i in range(1, count + 1)]
                    tools = [f'렌치 {i}' for i in range(1, count + 1)]
                    rows = ['순번 | 작업내용 | 공구', *[f'{i} | {act} | {tool}' for i, (act, tool) in enumerate(zip(work, tools), 1)]]
                    source = rows if not horizontal else [
                        ' | '.join(['순번', *map(str, range(1, count + 1))]),
                        ' | '.join(['작업내용', *work]), ' | '.join(['공구', *tools]),
                    ]
                    read_image.return_value = source + source[rng.randrange(len(source)):] * rng.randint(1, 4)
                    found, _, _ = manuals.read_images(1, b'', [page])
                    self.assertEqual(found[1], '\n'.join(rows))

    def test_scan_outer_bars_are_borders_not_blanks(self):
        across = ['3. 덮개 교체', '| 순번 | 1 | 2 | 3 |', '|---|---|---|---|', '| 작업내용 | 나사를 푼다. | 덮개를 연다. | 축을 닦는다. |', '| 공구 | 렌치 | | 천 |']
        down = ['| 순번 | 작업내용 | 공구 |', '|---|---|---|', '| 1 | 볼트를 조인다. | |', '| 2 | 덮개를 닫는다. | 니퍼 |']
        self.ai.answers.update({1: across, 2: down})
        doc = self.upload([[FULL], [FULL]])
        self.assertEqual(self.texts(doc, 1)['이미지 판독'], '3. 덮개 교체\n순번 | 작업내용 | 공구\n1 | 나사를 푼다. | 렌치\n2 | 덮개를 연다. |\n3 | 축을 닦는다. | 천')
        self.assertEqual(self.texts(doc, 2)['이미지 판독'], '\n'.join(down))
        self.assertEqual([(step['title'], step['tool']) for step in self.get()['outline']],
                         [('나사를 푼다.', '렌치'), ('덮개를 연다.', ''), ('축을 닦는다.', '천'), ('볼트를 조인다.', ''), ('덮개를 닫는다.', '니퍼')])
        self.assertNotIn('스캔 표', doc['error'])

    def test_scan_short_row_inside_a_table_does_not_cut_it(self):
        source = ['순번 | 1 | 2', '작업내용 | 나사를 푼다. | 덮개를 연다.', '작업 시간 | 68초', '토크 | 10 N·m | 12 N·m']
        self.ai.answers.update({1: source, 2: ['순번 | 작업내용', '1 | 축을 닦는다.', '2 | 볼트를 조인다.']})
        doc = self.upload([[FULL], [FULL]])
        self.assertEqual(self.texts(doc, 1)['이미지 판독'], '\n'.join(source))
        self.assertIn('스캔 표의 방향이나 빈칸 위치를 정하지 못해 읽은 순서를 유지한 쪽: 1쪽', doc['error'])

    def test_scan_values_that_are_also_names_do_not_cut_the_table(self):
        self.ai.answers.update({1: ['순번 | 1 | 2', '작업내용 | 나사를 푼다. | 덮개를 연다.', '사용 공구 | 측정기 | 수공구',
                                    '확인 항목 | 온도 | 압력', '주의사항 | 손 끼임 주의 | 장갑을 착용한다.'],
                                2: ['순번 | 1 | 2', '작업내용 | 축을 닦는다. | 볼트를 조인다.', '사용 공구 | 계측기 | 전용공구',
                                    '측정 항목 | 온도 | 압력 | 토크', '기준값 | 60 ℃ | 0.6 MPa | 25 N·m']})  # 칸 수가 다른 줄부터는 다른 표다
        doc = self.upload([[FULL], [FULL]])
        self.assertEqual([(step['title'], step['tool'], step['caution']) for step in doc['outline']],
                         [('나사를 푼다.', '측정기', '손 끼임 주의'), ('덮개를 연다.', '수공구', '장갑을 착용한다.'),
                          ('축을 닦는다.', '계측기', ''), ('볼트를 조인다.', '전용공구', '')])

    def test_scan_page_stays_as_read_when_turning_fails(self):
        source = ['순번 | 작업내용 | 공구', '1 | 나사를 푼다. | 렌치', '2 | 덮개를 연다. | 니퍼']
        self.ai.answers[1] = source
        with mock.patch('ai.llm.pdf_scan_tables.turn_page', side_effect=IndexError), self.assertLogs(level='ERROR'):
            doc = self.upload([[FULL]])
        self.assertEqual(self.texts(doc, 1)['이미지 판독'], '\n'.join(source))
        self.assertEqual(len(doc['outline']), 2)

    def test_scan_merged_value_keeps_source_and_warns(self):
        source = ['순번 | 작업내용 | 공구', '1 | 나사를 푼다. | 렌치', '2 | 덮개를 연다. | [병합]']
        self.ai.answers[1] = source
        doc = self.upload([[FULL]])
        self.assertEqual(self.texts(doc, 1)['이미지 판독'], '\n'.join(source))
        self.assertIn('[병합]', doc['error'])

    def test_scan_only(self):
        doc = self.upload([[FULL], [FULL]])
        self.assertEqual(self.ai.read, [1, 2])
        self.assertEqual(self.texts(doc, 1), {'': '', '이미지 판독': '\n'.join(SCAN)})
        self.assertEqual({step['locator'] for step in doc['outline']}, {'PDF 1쪽 이미지 판독', 'PDF 2쪽 이미지 판독'})
        for step in doc['outline']:
            self.assertEqual(len([issue for issue in step['issues'] if '이미지에서 읽은' in issue]), 1)
            self.assertEqual(step['holds'], {})
        bolt = next(step for step in doc['outline'] if '25' in step['detail'])
        self.assertIn('이미지에서 읽은 수치를 원본과 대조하세요: 25 N·m', bolt['issues'])

    def test_header_only_scan_is_read(self):
        doc = self.upload([[*header_table(n), BODY, footer(n)] for n in (1, 2)])
        self.assertEqual(self.ai.read, [1, 2])
        self.assertIn('이미지 판독', self.texts(doc, 2))
        self.assertIn('WI-000-0001', self.texts(doc, 2)['1번 표'])  # 머리글도 그대로 남는다

    def test_mixed_page_has_each_row_once(self):
        native = ['1. 간격재를 끼운다.', '토크: 12.5 N·m']
        self.ai.answers[1] = ['1. 간격재를  끼운다', '토크 | 12.5 N·m', '1. 간격재를 끼운다. 토크: 12.5 N·m', '간격: 2.5 mm', '간격: 2.5 mm',
                              '토크: 2.5 N·m']
        doc = self.upload([[*lines(60, *native), BODY]])
        self.assertEqual(self.texts(doc, 1), {'': '\n'.join(native), '이미지 판독': '간격: 2.5 mm\n토크: 2.5 N·m'})
        self.assertEqual(sum('간격재를 끼운다' in step['quote'] for step in doc['outline']), 1)

    def test_rows_with_different_cells_or_values_are_both_kept(self):
        for native, seen, kept in (('게이지 | 12.5 | mm', '게이지 | 2.5 | mm', True), ('핀 | 12.5 | mm', '핀 |  | mm', True),
                                   ('가 | 1 | 23', '가 | 12 | 3', True), ('핀 | 3 | 나', '나 | 3 | 핀', True),
                                   ('게이지 12.5 mm', '게이지 | 12.5 | mm', False), ('가 | 3', '가 | [병합] | 3', False),
                                   ('AB | C | 2.5 mm', 'A | BC | 2.5 mm', True), ('A | BC | 2.5 mm', 'A | BC | | 2.5 mm', False),
                                   ('ABC 2.5 mm', 'A | BC | 2.5 mm', False), ('AB | C | 2.5 mm', 'ABC 2.5 mm', False),
                                   ('핀 | 3\n볼트 | 4', '핀 | 3 | 볼트 | 4', False), ('핀 | 3\n볼트 | 4', '핀 | 3 볼트 | 4', False),
                                   ('핀 | 3\n볼트 | 4', '핀 3 | 볼트 | 4', True), ('길이: | 3.', '길이 | 3', False)):
            with self.subTest(seen):
                self.assertEqual(manuals.new_rows([seen], native), [seen] if kept else [])

    def test_all_repeated_rows_give_no_notice(self):
        self.ai.answers[1] = STEPS[:1]
        doc = self.upload([[*lines(60, *STEPS[:1]), BODY]])
        self.assertEqual((self.ai.read, doc['error']), ([1], ''))
        self.assertEqual(len(doc['outline']), 1)

    def test_text_pages_with_photos_are_told_not_read(self):
        """문장이 둘 이상 글자로 있으면 그림을 읽지 않는다. 그림에만 있는 값은 사람이 보도록 반드시 알린다."""
        names = [name for name, (pages, want) in KINDS.items() if name.startswith(('짧은 문장', '위 사진', '작업 문장 두', '사진이 반을')) and not want]
        self.assertEqual(len(names), 7)
        for name in names:
            with self.subTest(name):
                doc = self.upload(KINDS[name][0])
                self.assertEqual(self.ai.read, [])
                self.assertIn('그림이 있는 쪽: 1쪽.', doc['error'])
                self.assertIn('그림에만 있는 값이 있는지 원문에서 확인해 주세요.', doc['error'])

    def test_table_with_photos_under_text_work_is_told_not_read(self):
        """작업 문장이 글자로 있는 쪽의 사진 든 표는 읽지 않지만, 읽지 않았다고 알린다."""
        doc = self.upload(TYPED['작업 문장과 사진 칸이 있는 표'][:1])
        self.assertEqual(self.ai.read, [])
        self.assertIn('그림이 있는 쪽: 1쪽. 글자가 있는 쪽이라 그림 속 글자는 읽지 않았어요.', doc['error'])

    def test_scan_under_two_sentences_is_read_and_photo_is_told(self):
        self.ai.answers[1] = [SHORT[1], '3. 간격 6.5 mm를 확인한다.']
        doc = self.upload([two_lines(draw.scanned_text()), [*lines(40, *SHORT[2:4]), ('그림', 60, 150, 535, 750, draw.photo(40, 220))]])
        self.assertEqual(self.ai.read, [1])
        self.assertEqual(self.texts(doc, 1), {'': '\n'.join(SHORT[:2]), '이미지 판독': '3. 간격 6.5 mm를 확인한다.'})  # 원래 글은 남고 겹친 행은 더하지 않는다
        self.assertIn('그림이 있는 쪽: 2쪽.', doc['error'])
        self.assertEqual([step['from_image'] for step in doc['outline'] if '6.5 mm' in step['quote']], [True])

    def test_one_scanned_line_under_two_sentences_is_read(self):
        self.ai.answers[1] = ['3. 교정 값 6.5 mm를 확인한다.']
        doc = self.upload([two_lines(draw.few_lines('Verify the scanned calibration value at 6.5 mm.')), [*lines(40, *SHORT[2:4]), ('그림', 60, 150, 535, 750, draw.few_lines())]])
        self.assertEqual(self.ai.read, [1])
        self.assertEqual([step['from_image'] for step in doc['outline'] if '6.5 mm' in step['quote']], [True])

    def test_progress_tells_which_page(self):
        seen = []
        self.ai.seen = lambda page: seen.append((self.get()['progress'], self.get()['status']))
        doc = self.upload([lines(60, *STEPS), [FULL], [FULL]])
        self.assertEqual(seen, [('스캔한 쪽을 읽는 중 · 2쪽 가운데 1번째 (원문 2쪽)', 'converting'),
                                ('스캔한 쪽을 읽는 중 · 2쪽 가운데 2번째 (원문 3쪽)', 'converting')])
        self.assertEqual((doc['progress'], manuals.progress), ('', {}))

    def test_scans_read_after_ai_is_connected(self):
        with mock.patch.object(llm, 'module', None):
            doc = self.upload([lines(60, *STEPS), [FULL]])
            self.assertEqual(doc['status'], 'llm_wait')
        doc = self.convert()
        self.assertEqual(self.ai.read, [2])
        self.assertIn('이미지 판독', self.texts(doc, 2))
        self.assertEqual(doc['error'], '')

    def test_deleting_stops_reading(self):
        self.ai.seen = lambda page: web.delete(f'/api/manuals/{self.key}')
        self.upload([[FULL]] * 5, convert=False)
        while manuals.convert_next():
            pass
        self.assertEqual(self.ai.read, [1])


class PictureWorkTest(ImageCase):
    """주의사항은 글자이고 작업 내용은 그림으로 붙인 표인 쪽을 올리기부터 단계까지 본다. 표의 글은 대역 AI가 답한다."""
    ROWS = ['순번 | 작업 내용 | 공구', '1 | 스위치를 내린다. | 자물쇠', '2 | 볼트 4개를 푼다. | 렌치', '3 | 커버를 들어 올린다. | 장갑', '4 | 필터의 먼지를 턴다. | 에어건']
    TITLES = ['스위치를 내린다.', '볼트 4개를 푼다.', '커버를 들어 올린다.', '필터의 먼지를 턴다.']

    def titles(self, doc):
        return [step['title'] for step in doc['outline'] if step['title'] != '주의사항']

    def test_table_becomes_steps_and_cautions_stay_as_they_are(self):
        across = ['순번 | 1 | 2 | 3 | 4', '작업 내용 | ' + ' | '.join(self.TITLES), '공구 | 자물쇠 | 렌치 | 장갑 | 에어건']
        for answer in (self.ROWS, across, ['주의사항', *(text[2:] for text in WARNED[:8]), *self.ROWS], [*WARNED[:8], *self.ROWS]):
            with self.subTest(answer[0]):
                self.ai.answers[1] = answer
                doc = self.upload([[*warned(8), pictured(DOWN, 60, 260)]])
                self.assertEqual(self.titles(doc), self.TITLES)
                self.assertEqual([step['caution'] for step in doc['outline'] if step['title'] == '주의사항'], ['\n'.join(WARNED[:8])])  # 한 번만, 원문 그대로
                self.assertEqual([step['tool'] for step in doc['outline'][1:]], ['자물쇠', '렌치', '장갑', '에어건'])
                self.assertEqual(self.texts(doc, 1)['이미지 판독'], '\n'.join(self.ROWS))
                self.assertEqual(doc['error'], '')

    def test_steps_follow_the_page(self):
        """글자와 그림에 나뉜 단계는 쪽에 놓인 차례대로 나온다."""
        native = ['1. 전원을 끈다.', '2. 문을 연다.', '3. 덮개를 뗀다.', '4. 벨트를 벗긴다.']
        for name, page, wanted in (('그림이 아래', [*lines(40, *native), pictured(DOWN, 60, 300)], [text[3:] for text in native] + self.TITLES),
                                   ('그림이 위', [pictured(DOWN, 60, 40), *lines(300, *native)], self.TITLES + [text[3:] for text in native])):
            with self.subTest(name):
                self.ai.answers[1] = self.ROWS
                doc = self.upload([page])
                self.assertEqual(self.titles(doc), wanted)
                self.assertEqual(doc['error'], '')

    def test_unread_work_is_told_apart_from_other_pictures(self):
        """작업 내용이 그림에만 있는데 단계로 만들지 못한 쪽은 사진이 있는 쪽의 안내에 묻히지 않는다. 사진뿐인 쪽은 전과 같은 안내다."""
        photo = ('그림', 60, 300, 400, 600, draw.photo(40, 220))
        for name, picture, answer, why in (('빈 답', pictured(DOWN, 60, 260), [], '그림에 글이 보이는데 작업 내용을 읽지 못한 쪽: 1쪽. 원문에서 확인해 주세요.'),
                                           ('주의사항만 읽음', pictured(DOWN, 60, 260), WARNED[:8], '그림에 글이 보이는데 작업 내용을 읽지 못한 쪽: 1쪽. 원문에서 확인해 주세요.'),
                                           ('시간 초과', pictured(DOWN, 60, 260), '시간 초과', '그림에서 글자를 읽지 못한 쪽: 1쪽. 답이 너무 오래 걸려'),
                                           ('사진', photo, None, '')):
            with self.subTest(name):
                self.ai = StandIn({1: answer})
                doc = self.upload([[*warned(8), picture], [*lines(40, *LONG), photo]])
                self.assertEqual(self.ai.read, [] if answer is None else [1])
                self.assertIn(why, doc['error'])
                self.assertIn(f"그림이 있는 쪽: {'1~2' if name == '사진' else '2'}쪽. 글자가 있는 쪽이라", doc['error'])
                self.assertEqual(len(doc['error'].split('\n')), 1 if name == '사진' else 2)
                self.assertEqual(doc['status'], 'needs_review')

    def test_nothing_is_told_when_the_picture_was_read(self):
        """작업이 문장이 아니라 이름이어도, 새 글을 읽었으면 빠졌다고 알리지 않는다."""
        self.ai.answers[1] = ['순번 | 작업 내용', '1 | 커버 분리', '2 | 필터 청소']
        self.assertEqual(self.upload([[*warned(8), pictured(DOWN, 60, 260)]])['error'], '')

    def test_text_work_survives_when_no_picture_is_read(self):
        self.ai.answers[1] = '시간 초과'
        doc = self.upload([[*lines(40, *SHORT), pictured(DOWN, 60, 300)]])
        self.assertEqual(self.titles(doc), [text[3:] for text in SHORT])
        self.assertIn('그림에서 글자를 읽지 못한 쪽: 1쪽.', doc['error'])

    def test_marks_before_a_line_are_not_new_text(self):
        for native, seen, kept in (('- 장갑을 낀다.', '장갑을 낀다.', False), ('※ 주의사항', '주의사항', False), ('장갑을 낀다.', '• 장갑을 낀다.', False), ('-5 ℃', '5 ℃', True), ('- 5 mm', '5 mm', True)):
            with self.subTest(seen):
                self.assertEqual(manuals.new_rows([seen], native), [seen] if kept else [])


class LimitTest(ImageCase):
    """대상의 차례로 300쪽까지. 앞쪽 하나가 실패해도 301번째는 부르지 않는다."""

    def check(self, count):
        self.ai.default = ['1. 볼트를 조인다.']
        self.ai.answers = {7: '시간 초과'}
        text = {n: lines(60, f'{n}. 글로 적은 단계를 한다.') for n in (1, 101, 202)}  # 대상이 아닌 쪽
        pages, scans = [], 0
        while scans < count:
            page = text.get(len(pages) + 1)
            scans += page is None
            pages.append(page or [FULL])
        pages.append(lines(60, '9. 마지막 글 쪽이다.'))
        targets = [n for n in range(1, len(pages)) if n not in text]
        doc = self.upload(pages)
        self.assertEqual(self.ai.read, targets[:300])
        self.assertIn('그림에서 글자를 읽지 못한 쪽: 7쪽. 답이 너무 오래 걸려', doc['error'])
        self.assertEqual(self.texts(doc, len(pages))[''], '9. 마지막 글 쪽이다.')
        over = f'그림에서 글자를 읽지 못한 쪽: {targets[-1]}쪽. 그림으로 읽는 것은 문서 하나에 300쪽까지예요.'
        (self.assertIn if count > 300 else self.assertNotIn)(over, doc['error'])
        self.assertEqual('300쪽까지' in doc['error'], count > 300)

    def test_299(self):
        self.check(299)

    def test_300(self):
        self.check(300)

    def test_301(self):
        self.check(301)


class FailureTest(ImageCase):
    def test_other_pages_survive_and_reasons_are_shown(self):
        self.ai.answers = {2: '시간 초과', 3: '너무 긴 답', 4: '줄이 너무 많음', 5: '빈 응답', 6: [], 7: ['[판독불가]'], 8: ['2. 핀을 끼운다.', '간격 | [판독불가]'],
                           9: ['3. 덮개를 닫는다.', '가' * 1001]}
        doc = self.upload([[FULL]] * 10)
        self.assertEqual(self.ai.read, list(range(1, 11)))
        for pages, why in (('2쪽', '오래 걸려'), ('3쪽', '중간에 끊겼어요'), ('4쪽', '줄이 너무 많아요'), ('5쪽', '빈 답'), ('6~7쪽', '글자를 찾지 못했어요')):
            self.assertRegex(doc['error'], f'그림에서 글자를 읽지 못한 쪽: {pages}\\. [^\n]*{why}')
        self.assertIn('일부 글자를 알아보지 못한 쪽: 7~8쪽', doc['error'])
        self.assertIn('한 줄이 너무 길어 뺀 글이 있는 쪽: 9쪽', doc['error'])
        self.assertEqual({step['locator'].split('쪽')[0] for step in doc['outline']}, {'PDF 1', 'PDF 8', 'PDF 9', 'PDF 10'})
        self.assertEqual(doc['status'], 'needs_review')

    def test_render_failure_is_one_page_only(self):
        with mock.patch.object(vision, 'page_image', side_effect=[None, RuntimeError('깨짐'), b'jpeg']):
            doc = self.upload([[FULL]] * 3)
        self.assertIn('그림에서 글자를 읽지 못한 쪽: 1~2쪽. 쪽을 그림으로 바꾸지 못했어요.', doc['error'])
        self.assertEqual(self.ai.read, [3])

    def test_all_failed_tells_why_and_retry_starts_clean(self):
        for name, pages in {'글자 없음': [[FULL]] * 2, '머리글만': [[*header_table(n), BODY] for n in (1, 2)]}.items():
            with self.subTest(name):
                self.ai = StandIn(default='시간 초과')
                doc = self.upload(pages)
                self.assertEqual(doc['status'], 'unreadable')
                self.assertIn('스캔한 쪽에서 글자를 읽지 못했어요. 답이 너무 오래 걸려', doc['error'])
                self.ai = StandIn(default=SCAN)
                self.assertEqual(web.post(f'/api/manuals/{self.key}/retry').status_code, 200)
                doc = self.convert()
                self.assertEqual(doc['status'], 'needs_review')
                self.assertNotIn('읽지 못', doc['error'])  # 지난 실패 안내가 남지 않는다
                self.assertEqual(sum(section['locator'] == 'PDF 1쪽 이미지 판독' for section in doc['sections']), 1)

    def test_no_steps_also_tells_the_unread_pages(self):
        self.ai.answers[2] = '시간 초과'
        doc = self.upload([[('글', 40, 60, '시험 매뉴얼')], [FULL]])
        self.assertEqual(doc['status'], 'unreadable')
        self.assertIn('작업 단계를 찾지 못했습니다', doc['error'])
        self.assertIn('그림에서 글자를 읽지 못한 쪽: 2쪽. 답이 너무 오래 걸려', doc['error'])

    def test_empty_answer_on_a_text_page_is_not_a_failure(self):
        self.ai.answers[2] = []
        doc = self.upload([lines(60, *STEPS), [*lines(60, '5. 결과를 적는다.'), BODY]])
        self.assertIn('그림에서 새로 읽은 글이 없는 쪽: 2쪽', doc['error'])
        self.assertNotIn('읽지 못한', doc['error'])

    def test_ai_off_says_the_same_as_for_a_text_pdf(self):
        self.ai = StandIn(default='꺼짐')
        with mock.patch.object(StandIn, '__call__', lambda ai, request: ai.image(0)), mock.patch.object(manuals, 'wait_for_ai', return_value=False):
            text = self.upload([lines(60, *STEPS)])
            scan = self.upload([[FULL]] * 5)
        self.assertEqual((scan['status'], scan['error']), (text['status'], text['error']))
        self.assertEqual(scan['status'], 'llm_wait')
        self.assertEqual(self.ai.read.count(0), len(self.ai.read))
        self.ai = StandIn(default=SCAN)  # 켜지면 둘 다 이어서 정리한다
        self.assertEqual((self.convert()['status'], self.ai.read), ('needs_review', [1, 2, 3, 4, 5]))

    def test_ai_off_stops_at_the_first_page(self):
        self.ai = StandIn(default='꺼짐')
        self.assertEqual(self.upload([[FULL]] * 5)['status'], 'unreadable')
        self.assertEqual(self.ai.read, [1])


class ReviewTest(ImageCase):
    def test_misread_values_fixed_reopened_and_fixed_again(self):
        """판독이 틀린 제목, 주의사항, 규격을 고쳐 저장하고, 다시 열어 또 고친 뒤 승인한다."""
        self.ai.answers[1] = ['1. 모형 잠금퓐 확인 8.5 mm', '주의: 전원을 켠다.', '2. 덮개를 닫는다.']
        doc = self.upload([[FULL]])
        first, second = doc['outline']
        read = first['quote']
        image = next(issue for issue in first['issues'] if '이미지에서 읽은 수치' in issue)
        self.assertEqual(self.put(doc, doc['outline'], approve=True).status_code, 409)  # 확인하기 전에는 승인되지 않는다

        # 수치 항목을 보류하고 제목과 주의사항을 고친다. 원문에 없는 글이라 사유를 받는다
        first['holds'] = {image: '도면 담당자 확인'}
        first.update(title='모형 잠금핀 확인', caution='주의: 전원을 켜지 않는다.', fix_reading=True)
        asked = self.put(doc, [first, second])
        self.assertEqual((asked.status_code, asked.json()['code']), (422, 'source_mismatch'))
        first['confirmed'] = {one['value']: '원문 그림 기준' for one in asked.json()['mismatches']}
        doc = self.saved(doc, [first, second])
        first, second = doc['outline']
        self.assertEqual((first['title'], first['caution'], first['holds']), ('모형 잠금핀 확인', '주의: 전원을 켜지 않는다.', {image: '도면 담당자 확인'}))
        self.assertEqual(first['quote'], read)  # AI가 읽은 글은 그대로 남아 고친 내용과 구분된다
        self.assertTrue(any(courses.NUMERIC.search(f"{first['title']} {issue}") for issue in first['holds']))  # 보류한 수치는 게시를 막는다

        # 다른 단계를 고쳐도 보류가 남는다
        second['tool'] = '손'
        doc = self.fixed(doc, [first, second])
        first, second = doc['outline']
        self.assertEqual(first['holds'], {image: '도면 담당자 확인'})

        # 수치를 고치고 그 항목만 푼다. 다시 열어 한 번 더 고친다
        for wrong, right in (('8.5', '4.5'), ('4.5', '3.5')):
            first['detail'], first['spec'] = first['detail'].replace(wrong, right), f'{right} mm'
            first['issues'] = [issue for issue in first['issues'] if issue != image]
            first['holds'] = {}
            doc = self.fixed(doc, [first, second])
            first, second = doc['outline']
            self.assertEqual((first['spec'], first['title'], first['caution']), (f'{right} mm', '모형 잠금핀 확인', '주의: 전원을 켜지 않는다.'))
        old = {**doc, 'revision': doc['revision'] - 1}
        self.assertEqual(self.put(old, doc['outline']).status_code, 409)

        for step in doc['outline']:
            step['confirmed'].update({issue: '원문 그림과 비교함' for issue in step['issues']})
            step['issues'] = []
        doc = self.fixed(doc, doc['outline'], approve=True)
        self.assertEqual(doc['status'], 'approved')
        log = self.log()
        self.assertIn(('수정', '규격', '4.5 mm', '3.5 mm'), [(row['한 일'], row['항목'], row['전 값'], row['새 값']) for row in log])
        self.assertIn(('보류', image, '도면 담당자 확인'), [(row['한 일'], row['항목'], row['사유']) for row in log])


class HoldTest(ImageCase):
    """그림에서 읽은 수치를 보류하면 모르는 단위라도 게시를 막는다. 승인, 자료 만들기, 점검, 게시는 서버의 진짜 경로다."""
    NUMBERS = ('45 N', '5 kN', '60 dB', '200 Ω', '50 lx', '3.5 mm', '12 V', '60도',
               '45 [N]', '45(N)', '75 %RH', '3 인치', '5 톤', '5 킬로뉴턴', '3 메가파스칼', '220 볼트', '1/2"', '15˚', '1500 min⁻¹', '3 inches', '7 psig', 'pH 7',
               'HRC 60', 'Ra ≤ 1.6', 'rpm 1500', 'N·m 40', '섭씨 30', 'φ10', '3 rev/min', '10 s⁻¹')

    def setUp(self):
        super().setUp()
        self.enterContext(mock.patch.object(llm, 'can_generate', True))
        self.enterContext(mock.patch.object(llm.module, 'make_content', self.content, create=True))

    @staticmethod
    def content(manual, steps, path, progress):
        Path(path).write_bytes(bytes.fromhex('0000000866726565'))
        return {'scenes': [{'no': step['no'], 'start': at, 'end': at + 1} for at, step in enumerate(steps)], 'seconds': len(steps),
                'quiz': [{'prompt': '무엇을 쓰나요?', 'choices': ['시험용 표시', '파란 상자'], 'correct': 0, 'step': steps[0]['no'], 'explanation': '시험용'}]}

    def read(self, text):
        self.ai.answers[2] = [f'2. {text}']
        doc = self.upload([lines(60, '1. 받침대를 작업대 위에 올린다.'), [FULL]])
        self.assertEqual([step['from_image'] for step in doc['outline']], [False, True])
        return doc

    def published(self, doc, hold, old_issue=None):
        """그림 단계를 보류하거나 확인해 승인하고 만든 뒤 (보류 점검을 통과했는가, 게시 응답)을 돌려준다."""
        first, second = doc['outline']
        first.update(issues=[], confirmed={issue: '맞음' for issue in first['issues']})
        if old_issue:  # 고치기 전에 일반 문구로 저장된 단계
            stored = store.one('SELECT outline FROM wisync.manuals WHERE manual_id=%s', (self.key,))['outline']
            stored[1]['issues'] = second['issues'] = [old_issue]
            store.execute('UPDATE wisync.manuals SET outline=%s WHERE manual_id=%s', (store.as_json(stored), self.key))
        if hold:
            second['holds'] = {issue: '도면 확인' for issue in second['issues']}
        else:
            second.update(issues=[], confirmed={issue: '원문 그림과 비교함' for issue in second['issues']})
        doc = self.fixed(doc, doc['outline'], approve=True, without_held=hold)
        self.assertEqual(doc['status'], 'approved')
        made = web.post(f'/api/manuals/{self.key}/generate')
        self.assertTrue(made.is_success, made.text)
        while courses.make_next():
            pass
        checks = {one['id']: one['ok'] for one in web.get(f"/api/courses/{made.json()['id']}/checks").json()['checks']}
        done = web.post(f"/api/courses/{made.json()['id']}/publish", json={'same_name': 'keep'})
        self.assertEqual({name for name, ok in checks.items() if not ok}, set() if checks['holds'] else {'holds'})
        return checks['holds'], done.status_code

    def test_held_numbers_stop_publishing(self):
        for number in self.NUMBERS:
            with self.subTest(number):
                doc = self.read(f'손잡이를 {number}에 맞춘다.')
                self.assertTrue(any('이미지에서 읽은 수치' in issue and re.search(r'\d+', number)[0] in issue for issue in doc['outline'][1]['issues']), doc['outline'][1]['issues'])
                self.assertEqual(self.published(doc, True), (False, 409))

    def test_confirmed_numbers_are_published(self):
        for number in self.NUMBERS:
            with self.subTest(number):
                self.assertEqual(self.published(self.read(f'손잡이를 {number}에 맞춘다.'), False), (True, 200))

    def test_step_from_a_table_under_cautions(self):
        """주의사항만 글자인 쪽의 표 그림에서 읽은 단계도 보류하면 막히고, 확인하면 게시된다."""
        self.ai.answers[1] = ['순번 | 작업 내용 | 공구', '1 | 손잡이를 45 N으로 누른다. | 렌치']
        for hold, wanted in ((True, (False, 409)), (False, (True, 200))):
            with self.subTest(hold=hold):
                doc = self.upload([[*warned(8), pictured(DOWN, 60, 260)]])
                self.assertEqual([step['from_image'] for step in doc['outline']], [False, True])
                self.assertEqual(self.published(doc, hold), wanted)

    def test_hold_saved_with_the_old_words_is_stopped_too(self):
        for text, wanted in (('손잡이를 45 N으로 누른다.', (False, 409)), ('손잡이를 끝까지 누른다.', (True, 200))):
            with self.subTest(text):
                self.assertEqual(self.published(self.read(text), True, vision.IMAGE_REVIEW_ISSUE), wanted)

    def test_numbers_without_a_unit_are_as_before(self):
        for text in ('고리 4개를 건다.', '3쪽 그림을 본다.', '6번 단자를 잇는다.', '2 LED를 본다.', '스위치 "1"을 누른다.', '6각 볼트를 끼운다.',
                     'HV 3호기를 끈다.', 'HB 2번 통을 연다.', 'A 3 용지를 넣는다.', 'SUS 304 판을 놓는다.'):
            with self.subTest(text):
                doc = self.read(text)
                self.assertIn(vision.IMAGE_REVIEW_ISSUE, doc['outline'][1]['issues'])
                self.assertEqual(self.published(doc, True), (True, 200))

    def test_text_steps_are_as_before(self):
        """글자로 읽은 단계의 보류는 전처럼 제목과 문구로만 본다."""
        step = {**{name: '' for name in ('part', 'tool', 'spec', 'condition', 'direction', 'caution')}, 'title': '손잡이를 45 N으로 누른다.', 'detail': '손잡이를 45 N으로 누른다.',
                'quote': '손잡이를 45 N으로 누른다.', 'issues': ['작업 순서를 확인하세요.'], 'holds': {'작업 순서를 확인하세요.': '확인 중'}, 'confirmed': {}, 'no': 2}
        for locator, wanted in (('PDF 2쪽', True), ('PDF 2쪽 이미지 판독', False)):
            row = {'id': 0, 'manual': 0, 'revision': 1, 'status': 'review', 'error': ''}
            with mock.patch.object(courses, 'approved_steps', return_value=([], [{**step, 'locator': locator}])), \
                    mock.patch.object(courses, 'body_of', return_value={}), mock.patch.object(courses, 'video_path', return_value=None), \
                    mock.patch.object(store, 'one', return_value={'status': 'approved', 'revision': 1, 'error_message': ''}):
                self.assertEqual({one['id']: one['ok'] for one in courses.run_checks(row)['checks']}['holds'], wanted)

    def test_what_counts_as_a_number(self):
        def found(text):
            return measures({**{name: '' for name in ('part', 'tool', 'spec', 'condition', 'direction', 'caution')}, 'title': text, 'detail': '', 'quote': text})
        for text in ('45N', '5kN으로 누른다', '200 \u2126', '30 ㎛', '10 ㏀', '힘 | 45 | N', '하중(kN) | 5', '10-20 kN', '-5 dB', '5 kgf/cm²', '60도에서', '볼트 M8을 45 N으로',
                     '45 (N)', '45 [kN]', '45 (N·m)', '45 [kgf/cm²]', '1500 (r/min)', '힘 45 | [N]', '목표 45 (N)', '75% RH', '3인치를', '3 피트', '5톤으로', '5 킬로그램', '5 킬로와트', '3 마이크로미터', '2 기압',
                     '3 파운드', '3 갤런', '3 칼로리', '3 루멘', '3 제곱미터', '높이 | 3 | 인치', '1-1/2" 관', '30"', '1/2” 관', '"준비"를 누르고 1/2" 관', '스위치 "1"과 30" 관', '15˚로',
                     '1500 min-1', '20 liters', '5 tons', 'pH: 6.5', 'pH7', '24볼트로', '단자 220 볼트',
                     'HRC60', 'HRC 58~62', '경도 | HRC | 60', '경도(HRC) 60', 'HBW 200', 'Hv 500', '쇼어 A 70', 'Shore D 50', 'Ra1.6', 'Ra=3.2', 'Rmax 12.5', 'RPM: 1500', '회전수 rpm | 1500', 'MPa 0.5', 'mm 10', '영하 5',
                     'Ø10 구멍', 'φ10 볼트', '300 룩스', '50 프로만', '3 줄/초로', '5 h⁻¹'):
            self.assertTrue(found(text), text)
        self.assertEqual([found(text) for text in ('경도(HRC) 60', '경도 [HRC]: 60', '힘 45 [N]')], [['HRC 60'], ['HRC: 60'], ['45 [N]']])  # 확인 문구에 괄호 한쪽만 남지 않는다
        for text in ('4. 볼트를 조인다.', '볼트 M8 4개', '4 M3 나사', 'WI-000-0001 Rev.3', '1. LED 확인', '① LED를 본다', '2 PCS', 'M8x20 볼트', 'A4 용지',
                     '볼트 4개', 'M8 볼트', '6각 볼트', '3번 볼트', 'M8 × 20 볼트', '2 | 볼트 | 4', '그림 5 볼트', '2 | 인치 렌치 | 1', '3 | 톤백 | 1', '4. 인치 나사', '그림 5(A)', '표 3 (N)',
                     '볼트 4 (EA)', '4 (개)', '10 (분)', '2 (예비)', '스위치 "1"을', '스위치 “1”을', "스위치 '1'을", '"LED 2", "LED 3"', '스위치 1 "켜짐"', '3개 "정상"', '2차 조임', '3호기', '2층', '2시간', '2026-12-29', 'WI-31-07', 'PH 2 드라이버',
                     'HV 30호기', 'HB 2번 통', 'A 3 용지', 'R3 단추', 'SUS 304', 'KS B 1002', 'RS-232', 'CH 2', 'HR 3', 'HMI 2', 'HRC 표를 1장', '단위 mm²', '3 프로그램', '3 프로파일'):
            self.assertEqual(found(text), [], text)


class LockTest(ScanCase):
    """글자로 읽은 단계의 제목과 주의사항은 화면을 거치지 않은 요청으로도 바뀌지 않는다. 그림 읽기가 없는 AI에서도 돈다."""

    def test_text_title_and_caution_are_refused(self):
        doc = self.upload([lines(60, *STEPS, '주의: 전원을 켜지 않는다.')])
        for key in ('title', 'caution'):
            for flag in ({}, {'fix_reading': True}, {'fix_reading': True, 'from_image': True}):
                with self.subTest(key=key, flag=flag):
                    self.refused(doc, -1, '원문 글자를 그대로 가져온', **{key: '바꾼 글'}, **flag)

    def test_text_step_other_fields_are_saved_as_before(self):
        doc = self.upload([lines(60, *STEPS)])
        title, detail = doc['outline'][0]['title'], doc['outline'][0]['detail']
        doc['outline'][0].update(detail=detail + ' 두 번 확인한다.', spec='M8', tool='렌치')
        doc = self.fixed(doc, doc['outline'])
        self.assertEqual([doc['outline'][0][key] for key in ('title', 'detail', 'spec', 'tool')], [title, detail + ' 두 번 확인한다.', 'M8', '렌치'])
        self.assertEqual([row['항목'] for row in self.log() if row['한 일'] == '수정'], ['작업 설명', '공구', '규격'])

    def test_added_step_writes_its_own_title(self):
        doc = self.upload([lines(60, *STEPS)])
        new = {'title': '관리자가 적은 제목', 'detail': STEPS[0], 'caution': '관리자가 적은 주의', 'quote': STEPS[0][:8], 'locator': 'PDF 1쪽'}
        doc = self.fixed(doc, [{**new, 'confirmed': {}}, *doc['outline']])
        self.assertEqual((doc['outline'][0]['title'], doc['outline'][0]['caution']), (new['title'], new['caution']))
        self.refused(doc, 0, '원문 글자를 그대로 가져온', title='나중에 바꾼 제목')

    # ---- 지우고 다시 더하기 ----
    TEXT = ['1. 받침대를 올린다.', '공구: 렌치', '2. 볼트를 끼운다.', '공구: 렌치', '3. 덮개를 닫는다.', '주의: 손을 넣지 않는다.', '비고: 두 사람이 한다.', '4. 표를 적는다.']

    def new(self, step, **changes):
        return {**step, 'id': 0, 'confirmed': {}, 'issues': [], 'holds': {}, **changes}

    def again(self, doc, step, *words, removed=()):
        """단계를 더하는 요청이 거절되고, 저장된 값과 이력이 그대로인지 본다."""
        log, gone = self.log(), {one['id'] for one in removed}
        done = self.put(doc, [*(one for one in doc['outline'] if one['id'] not in gone), step], removed=list(removed))
        self.assertEqual(done.status_code, 400, done.text)
        for word in words:
            self.assertIn(word, done.json()['detail'])
        self.assertEqual((self.get(), self.log()), (doc, log))

    def test_deleted_text_step_cannot_return_with_other_words(self):
        doc = self.upload([lines(40, *self.TEXT)])
        third = doc['outline'][2]
        self.assertEqual(third['locator'], 'PDF 1쪽')
        original = f"제목은 「{third['title']}」"
        cut = [{'id': 3, 'reason': '제목 정리'}]
        rows = third['quote'].split('\n')
        changes = [dict(title='바꾼 제목'), dict(caution='바꾼 주의'), dict(caution='새 주의' if not third['caution'] else ''),
                   dict(title='바꾼 제목', quote=third['quote'][:-1]), dict(title='바꾼 제목', quote=rows[0]), dict(title='바꾼 제목', quote=rows[-1]),
                   dict(title='바꾼 제목', quote=rows[0][3:6]), dict(title='바꾼 제목', quote='  '.join(rows)),
                   dict(title='바꾼 제목', quote='\n'.join(self.TEXT[3:5])), dict(title='바꾼 제목', quote='\n'.join([rows[-1], self.TEXT[-1]]))]
        for change in changes:
            with self.subTest('한 번에', change=change):
                self.again(doc, self.new(third, **change), '지운 단계와 같은 원문', original, removed=cut)
        doc = self.fixed(doc, [one for one in doc['outline'] if one['id'] != 3], removed=cut)
        self.assertEqual(len(doc['outline']), 3)  # 지우기만 하는 것은 된다
        for change in changes:
            with self.subTest('나중에', change=change):
                self.again(doc, self.new(third, **change), '지운 단계와 같은 원문', original)
        # 다른 것을 저장한 뒤에도 막는다
        doc['outline'][0]['tool'] = '손'
        doc = self.fixed(doc, doc['outline'])
        self.again(doc, self.new(third, title='바꾼 제목'), original)

    def test_other_orders_do_not_open_the_same_way(self):
        doc = self.upload([lines(40, *self.TEXT)])
        third = doc['outline'][2]
        cut = [{'id': 3, 'reason': '정리'}]
        # 먼저 다른 제목으로 더하고 원래 단계를 나중에 지운다
        added = self.fixed(doc, [*doc['outline'], self.new(third, title='바꾼 제목')])
        done = self.put(added, [one for one in added['outline'] if one['id'] != 3], removed=cut)
        self.assertEqual(done.status_code, 400, done.text)
        self.assertIn('같은 원문', done.json()['detail'])
        # 더한 단계를 먼저 지우면 된다
        doc = self.fixed(added, added['outline'][:-1], removed=[{'id': 5, 'reason': '겹침'}])
        # 다른 근거로 더한 뒤 근거를 지운 단계의 글로 옮긴다
        doc = self.fixed(doc, [*(one for one in doc['outline'] if one['id'] != 3), self.new(third, title='따로 적은 제목', caution='', quote=self.TEXT[1] + self.TEXT[2])], removed=cut)
        moved = json.loads(json.dumps(doc['outline']))
        moved[-1]['quote'] = third['quote']
        done = self.put(doc, moved)
        self.assertEqual(done.status_code, 400, done.text)
        self.assertIn('같은 원문', done.json()['detail'])
        self.assertEqual(self.get(), doc)

    def test_moving_the_source_before_deleting_is_refused(self):
        doc = self.upload([lines(40, *self.TEXT)])
        third = json.loads(json.dumps(doc['outline'][2]))
        doc['outline'][2]['quote'] = self.TEXT[-1]
        doc = self.fixed(doc, doc['outline'])
        doc = self.fixed(doc, [one for one in doc['outline'] if one['id'] != 3], removed=[{'id': 3, 'reason': '정리'}])
        self.again(doc, self.new(third, title='바꾼 제목'), '같은 원문')

    def test_same_title_twice_does_not_release_the_original(self):
        doc = self.upload([lines(40, *self.TEXT)])
        third = doc['outline'][2]
        doc = self.fixed(doc, [*doc['outline'], self.new(third)])
        doc = self.fixed(doc, [one for one in doc['outline'] if one['id'] not in (3, 5)], removed=[{'id': 3, 'reason': '정리'}, {'id': 5, 'reason': '정리'}])
        self.again(doc, self.new(third, title='바꾼 제목'), '같은 원문')

    def test_deleted_step_comes_back_with_its_own_words(self):
        for once in (True, False):
            with self.subTest(once=once):
                doc = self.upload([lines(40, *self.TEXT)])
                third = doc['outline'][2]
                cut, rest = [{'id': 3, 'reason': '잘못 지움'}], [one for one in doc['outline'] if one['id'] != 3]
                back = self.new(third, detail=third['detail'] + ' 천천히 한다.')
                if once:
                    doc = self.fixed(doc, [*rest[:2], back, *rest[2:]], removed=cut)
                else:
                    doc = self.fixed(doc, rest, removed=cut)
                    doc = self.fixed(doc, [*doc['outline'][:2], back, *doc['outline'][2:]])
                step = doc['outline'][2]
                self.assertEqual([step[key] for key in ('title', 'caution', 'quote', 'detail')], [third['title'], third['caution'], third['quote'], back['detail']])
                step['tool'] = '손'  # 되살린 뒤에도 나머지 칸은 고친다
                doc = self.fixed(doc, doc['outline'])
                gone, back = (next(row for row in self.log() if word in (row['한 일'], row['항목'])) for word in ('단계 지우기', '단계 추가'))
                self.assertEqual(gone['사유'], '잘못 지움')
                for text in (gone['전 값'], back['새 값']):
                    self.assertIn(f"제목: {third['title']}", text)
                    if third['caution']:  # 예전 AI는 이 칸을 채우지 않는다
                        self.assertIn(f"주의사항: {third['caution']}", text)

    # ---- 지운 단계의 확인할 항목과 보류 ----
    def open_third(self):
        """셋째 단계에 확인할 항목이 둘 있고 하나는 보류한 매뉴얼. 다른 단계의 항목은 없앤다."""
        doc = self.upload([lines(40, *self.TEXT)])
        stored = store.one('SELECT outline FROM wisync.manuals WHERE manual_id=%s', (self.key,))['outline']
        for number, step in enumerate(stored, 1):
            step.update(issues=['토크 확인', '순서 확인'] if number == 3 else [], holds={'토크 확인': '도면 담당자 확인'} if number == 3 else {})
        store.execute('UPDATE wisync.manuals SET outline=%s WHERE manual_id=%s', (store.as_json(stored), self.key))
        doc = self.get()
        return doc, json.loads(json.dumps(doc['outline'][2]))

    def cut(self, doc, *numbers):
        return self.fixed(doc, [one for one in doc['outline'] if one['id'] not in numbers], removed=[{'id': number, 'reason': '정리'} for number in numbers])

    def check_back(self, doc, place=-1):
        step = doc['outline'][place]
        self.assertEqual((step['issues'], step['holds']), (['토크 확인', '순서 확인'], {'토크 확인': '도면 담당자 확인'}))
        self.assertEqual(self.put(doc, doc['outline'], approve=True, without_held=True).status_code, 409)  # 남은 항목이 승인을 막는다

    def test_open_checks_come_back_in_a_later_save(self):
        for quote in (None, lambda text: text[:-1], lambda text: text.split('\n')[0]):  # 근거를 조금 줄여 넣어도 같다
            with self.subTest(quote=quote):
                doc, third = self.open_third()
                doc = self.cut(doc, 3)
                gone = [(row['전 값'], row['사유']) for row in self.log() if row['항목'] == '지운 단계의 확인할 항목']
                self.assertEqual(gone, [('토크 확인', '도면 담당자 확인'), ('순서 확인', '')])
                doc['outline'][0]['tool'] = '손'
                doc = self.fixed(doc, doc['outline'])  # 사이에 다른 것을 저장해도 같다
                doc = self.fixed(doc, [*doc['outline'], self.new(third, **({'quote': quote(third['quote'])} if quote else {}))])
                self.check_back(doc)

    def test_open_checks_come_back_in_other_orders(self):
        doc, third = self.open_third()  # 같은 단계를 먼저 더하고 원래 단계를 지운다
        doc = self.fixed(doc, [*doc['outline'], self.new(third)])
        self.assertEqual(doc['outline'][-1]['issues'], [])
        self.check_back(self.cut(doc, 3))
        doc, third = self.open_third()  # 다른 근거로 더한 뒤 지운 단계의 원문으로 옮긴다
        doc = self.cut(doc, 3)
        doc = self.fixed(doc, [*doc['outline'], self.new(third, quote=self.TEXT[0])])
        self.assertEqual(doc['outline'][-1]['issues'], [])
        doc['outline'][-1]['quote'] = third['quote']
        self.check_back(self.fixed(doc, doc['outline']))

    def test_returned_checks_can_be_solved_once(self):
        doc, third = self.open_third()
        doc = self.cut(doc, 3)
        doc = self.fixed(doc, [*doc['outline'], self.new(third)])
        doc['outline'][-1].update(issues=[], holds={})
        doc = self.fixed(doc, doc['outline'])
        doc['outline'][-1]['quote'] = third['quote'].split('\n')[0]  # 푼 뒤에 근거를 고쳐도 다시 묻지 않는다
        doc = self.fixed(doc, doc['outline'])
        self.assertEqual(doc['outline'][-1]['issues'], [])
        self.assertEqual(self.fixed(doc, doc['outline'], approve=True)['status'], 'approved')

    def test_checked_step_comes_back_without_checks(self):
        doc, third = self.open_third()
        second = doc['outline'][1]  # 둘째 단계에는 항목이 없다
        doc = self.cut(doc, 2)
        doc = self.fixed(doc, [*doc['outline'], self.new(second)])
        self.assertEqual((doc['outline'][-1]['issues'], doc['outline'][-1]['holds']), ([], {}))

    def test_other_sources_can_be_added_after_deleting(self):
        doc = self.upload([lines(40, *self.TEXT), lines(40, *self.TEXT)])
        third = doc['outline'][2]
        doc = self.fixed(doc, [one for one in doc['outline'] if one['id'] != 3], removed=[{'id': 3, 'reason': '정리'}])
        for quote, locator in ((self.TEXT[0], 'PDF 1쪽'), ('\n'.join(self.TEXT[:2]), 'PDF 1쪽'), (third['quote'], 'PDF 2쪽')):  # 남은 단계의 글, 다른 쪽의 같은 글
            doc = self.fixed(doc, [*doc['outline'], self.new(third, title='따로 적은 제목', caution='', quote=quote, locator=locator)])
        self.assertEqual([one['title'] for one in doc['outline'][-3:]], ['따로 적은 제목'] * 3)

    def test_typo_in_an_added_step_can_be_replaced(self):
        """AI가 만든 단계가 아니라 관리자가 새 근거로 더한 단계는, 지우고 제목을 다시 적을 수 있다."""
        doc = self.upload([lines(40, '머리말 글이다', '여기에도 글이 있다', *self.TEXT)])
        free = next(line for line in ('머리말 글이다', '여기에도 글이 있다') if not any(line in one['quote'] for one in doc['outline']))
        new = {'title': '오타 제몯', 'detail': free, 'caution': '적은 주의', 'quote': free, 'locator': 'PDF 1쪽'}
        doc = self.fixed(doc, [*doc['outline'], {**new, 'confirmed': {}}])
        self.assertIn('주의사항: 적은 주의', next(row for row in self.log() if row['한 일'] == '단계 추가')['새 값'])
        doc = self.fixed(doc, doc['outline'][:-1], removed=[{'id': len(doc['outline']), 'reason': '오타'}])
        doc = self.fixed(doc, [*doc['outline'], {**new, 'title': '오타 제목', 'confirmed': {}}])
        self.assertEqual(doc['outline'][-1]['title'], '오타 제목')

    def test_quote_must_have_letters(self):
        doc = self.upload([lines(40, *self.TEXT)])
        self.again(doc, self.new(doc['outline'][0], title='바꾼 제목', quote='|'), '원문 근거')

    def test_provenance_rules(self):
        sections = [{'locator': 'PDF 1쪽', 'text': '볼트를 조인다.'}, {'locator': 'PDF 1쪽 1번 표', 'text': '토크 | 12 N·m'},
                    {'locator': 'PDF 1쪽 이미지 판독', 'text': '볼트를 조인다. 핀을 끼운다.'}, {'locator': 'PDF 11쪽', 'text': '핀을 끼운다.'}]
        for locator, quote, wanted in (('PDF 1쪽', '볼트를 조인다.', False), ('PDF 1쪽 이미지 판독', '핀을 끼운다.', True),
                                       ('PDF 1쪽 이미지 판독', '볼트를  조인다.', False), ('PDF 1쪽 이미지 판독', '토크 12 N·m', False),
                                       ('PDF 1쪽 이미지 판독', '|', False)):
            with self.subTest(locator=locator, quote=quote):
                self.assertIs(manuals.read_from_image({'locator': locator, 'quote': quote}, sections), wanted)


class LeftoverTest(ScanCase):
    """지우지 못해 적어 둔 파일이라도 데이터베이스가 쓰고 있으면 지우지 않는다(백업을 되살린 뒤)."""

    def test_used_files_are_not_deleted(self):
        self.upload([lines(60, *STEPS)])
        path = store.one('SELECT source_path FROM wisync.manuals WHERE manual_id=%s', (self.key,))['source_path']
        (store.FILES / 'videos' / 'old.mp4').write_bytes(b'x')
        store.LEFTOVERS.write_text(f'{path}\nvideos/old.mp4\n', encoding='utf-8')
        store.remove_leftovers()
        self.assertTrue((store.FILES / path).is_file())
        self.assertFalse((store.FILES / 'videos' / 'old.mp4').exists())
        self.assertFalse(store.LEFTOVERS.exists())


class RosterWordingTest(unittest.TestCase):
    def test_new_messages_are_in_our_words(self):
        from auth import worded
        from database.db.directory import roster
        for text in (roster.NUMBER_RULE, roster.ADMIN_RULE):
            self.assertTrue(worded(text).endswith('주세요.') and worded(text) != text, text)


class FixReadingTest(ImageCase):
    """그림에서 읽은 단계만, 판독 고치기로 보낼 때만 제목과 주의사항이 바뀐다."""

    def mixed(self):
        """1쪽은 글자 단계 하나, 2쪽에는 글자 단계 하나와 그림 단계 둘이 섞여 있다."""
        self.ai.answers[2] = ['8. 모형 잠금퓐 확인', '주의: 85도에서 만지지 않는다.', '9. 덮개를 닫는다.']
        doc = self.upload([lines(60, '1. 간격재를 끼운다.'), [*lines(60, '2. 판을 놓는다.'), BODY]])
        self.assertEqual([step['from_image'] for step in doc['outline']], [False, False, True, True])
        return doc

    def test_mixed_page_allows_only_the_image_step(self):
        doc = self.mixed()
        for text in (0, 1):  # 그림 단계와 다른 쪽, 같은 쪽
            self.refused(doc, text, '원문 글자를 그대로 가져온', title='바꾼 제목', fix_reading=True)
            self.refused(doc, text, '원문 글자를 그대로 가져온', caution='바꾼 주의', fix_reading=True)
        for change in ({'title': '8. 모형 잠금핀 확인'}, {'caution': '주의: 35도에서 만지지 않는다.'}, {'caution': ''}):
            self.refused(doc, 2, '판독 고치기', **change)
        # 그림 단계를 고치면서 글자 단계도 바꾸면 모두 저장하지 않는다
        both = json.loads(json.dumps(doc['outline']))
        both[2].update(title='8. 모형 잠금핀 확인', fix_reading=True)
        both[0]['title'] = '바꾼 제목'
        self.assertEqual(self.put(doc, both).status_code, 400)
        self.assertEqual(self.get(), doc)

    def test_changing_the_source_does_not_open_the_lock(self):
        doc = self.mixed()
        text, image = doc['outline'][1], doc['outline'][2]
        source = {'locator': image['locator'], 'quote': image['quote']}
        for change in (source, {**source, 'title': image['title'], 'fix_reading': True}, {**source, 'from_image': True, 'fix_reading': True, 'title': '바꾼 제목'},
                       {'locator': image['locator'], 'title': '바꾼 제목', 'fix_reading': True}):
            self.refused(doc, 0, '', **change)
            self.refused(doc, 1, '', **change)
        self.refused(doc, 0, '', id=3, **source, title='바꾼 제목', fix_reading=True)  # 다른 단계의 번호를 쓴다
        self.refused(doc, 2, '사이에서 바꿀 수 없어요', locator=text['locator'], quote=text['quote'])
        self.refused(doc, 2, '함께 바꿀 수 없어요', quote=image['quote'][:6], title='8. 모형 잠금핀 확인', fix_reading=True)
        swapped = json.loads(json.dumps(doc['outline']))
        swapped[0]['id'], swapped[2]['id'] = 3, 1
        swapped[0]['fix_reading'] = swapped[2]['fix_reading'] = True
        self.assertEqual(self.put(doc, swapped).status_code, 400)
        self.assertEqual((self.get(), self.log()), (doc, []))

    def test_fix_reopen_fix_again_keeps_history_and_first_reading(self):
        doc = self.mixed()
        first, source = doc['outline'][2], doc['sections']
        original = store.one('SELECT source_path FROM wisync.manuals WHERE manual_id=%s', (self.key,))['source_path']
        before = (store.FILES / original).read_bytes()
        image = next(issue for issue in first['issues'] if '이미지에서 읽은' in issue)
        doc['outline'][2]['holds'] = {image: '도면 확인'}
        doc = self.saved(doc, doc['outline'])
        values = [(first['title'], first['caution'])]
        for title, caution in (('8. 모형 잠금핀 확인', '주의: 35도에서 만지지 않는다.'), ('8. 모형 잠금 핀 확인', '주의: 45도에서 만지지 않는다.')):
            doc['outline'][2].update(title=title, caution=caution, fix_reading=True, holds={}, issues=[])  # 보류와 항목을 빠뜨리고 보내도 남는다
            doc = self.fixed(doc, doc['outline'])
            values.append((title, caution))
            step = doc['outline'][2]
            self.assertEqual((step['title'], step['caution'], step['quote'], step['holds']), (title, caution, first['quote'], {image: '도면 확인'}))
            self.assertNotIn('fix_reading', step)  # 다음에 고칠 때 다시 골라야 한다
            self.assertEqual([bool(one['holds']) for one in doc['outline']], [False, False, True, False])
        self.refused(doc, 2, '판독 고치기', title='표시 없이 바꾼 제목')
        self.assertEqual(doc['sections'], source)
        self.assertEqual((store.FILES / original).read_bytes(), before)
        log = [row for row in self.log() if row['한 일'] == '수정']
        self.assertEqual([(row['항목'], row['전 값'], row['새 값']) for row in log],
                         [one for old, new in zip(values, values[1:]) for one in (('제목', old[0], new[0]), ('주의사항', old[1], new[1]))])
        for row in log:
            self.assertEqual((row['담당자'], row['단계'], row['사유'], row['원문 위치']), ('reviewer', '3', '이미지 판독 오류 정정', 'PDF 2쪽 이미지 판독'))
            self.assertRegex(row['일시'], r'^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d$')

    def test_fix_still_works_after_deleting_a_text_step(self):
        doc = self.mixed()
        doc = self.fixed(doc, doc['outline'][1:], removed=[{'id': 1, 'reason': '정리'}])
        doc['outline'][1].update(title='8. 모형 잠금핀 확인', caution='주의: 35도에서 만지지 않는다.', fix_reading=True)
        doc = self.fixed(doc, doc['outline'])
        self.assertEqual((doc['outline'][1]['title'], doc['outline'][1]['caution']), ('8. 모형 잠금핀 확인', '주의: 35도에서 만지지 않는다.'))

    def test_order_and_holds_survive_deleting(self):
        doc = self.mixed()
        image = doc['outline'][2]
        image['holds'] = {image['issues'][0]: '확인 중'}
        doc = self.fixed(doc, doc['outline'])
        held, rest = doc['outline'][2], doc['outline'][1:]
        doc = self.fixed(doc, rest[::-1], removed=[{'id': 1, 'reason': '정리'}])
        self.assertEqual([one['title'] for one in doc['outline']], [one['title'] for one in rest[::-1]])
        self.assertEqual([one['holds'] for one in doc['outline']], [{}, held['holds'], {}])
        self.assertIn('확인 중', [row['사유'] for row in self.log() if row['한 일'] == '보류'])

    def test_roman_numbers_become_steps(self):
        self.ai.answers[2] = ['Ⅲ. 덮개를 닫는다.', 'Ⅳ. 표를 적는다.']
        doc = self.upload([lines(60, 'Ⅰ. 받침대를 올린다.', 'Ⅱ. 볼트를 끼운다.'), [FULL]])
        self.assertIn(doc['status'], ('draft', 'needs_review'), doc['error'])
        self.assertEqual([(step['quote'], step['from_image']) for step in doc['outline']],
                         [('Ⅰ. 받침대를 올린다.', False), ('Ⅱ. 볼트를 끼운다.', False), ('Ⅲ. 덮개를 닫는다.', True), ('Ⅳ. 표를 적는다.', True)])

    def test_only_an_admin_can_fix(self):
        doc = self.mixed()
        doc['outline'][2].update(title='8. 모형 잠금핀 확인', fix_reading=True)
        body = {'revision': doc['revision'], 'steps': doc['outline']}
        nobody = type(web)(web.app, base_url='http://localhost')
        self.assertEqual(nobody.put(f'/api/manuals/{self.key}/review', json=body).status_code, 401)
        done = web.post('/api/members/add', json={'number': 'E-1001', 'name': '시험 직원', 'department': '시험반'})
        self.assertTrue(done.is_success, done.text)
        self.assertTrue(nobody.post('/api/signup', json={'number': 'E-1001', 'password': 'Test-Only-5678', 'agree': True}).is_success)
        nobody.post('/api/login', json={'username': 'E-1001', 'password': 'Test-Only-5678'})
        self.assertEqual(nobody.get('/api/session').json()['role'], 'learner')
        self.assertEqual(nobody.put(f'/api/manuals/{self.key}/review', json=body).status_code, 403)
        self.assertNotEqual(self.get()['outline'][2]['title'], '8. 모형 잠금핀 확인')
        self.assertEqual(self.log(), [])


class RenderTest(unittest.TestCase):
    def test_one_pdfium_lock(self):
        if not vision:
            self.skipTest('LLM 담당의 그림 읽기(pdf_vision.py)가 없음')
        self.assertIs(pdf.pdfium_lock, vision.PDFIUM_LOCK)

    def test_page_pictures_for_the_screen(self):
        source = write_pdf([[FULL], lines(60, *STEPS)])
        self.assertEqual(pdf.page_image(source, 1)[:2], b'\xff\xd8')
        self.assertIsNone(pdf.page_image(source, 3))


if __name__ == '__main__':
    unittest.main()

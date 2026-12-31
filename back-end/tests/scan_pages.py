"""시험용 합성 PDF와 쪽 모음. 이름, 문서 번호, 값은 모두 지어냈다. 추가 패키지 없이 글, 그림, 칸, 도형을 그린다."""
import math
import random
import zlib

from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 595, 842  # A4 세로


def write_pdf(pages):
    """pages는 쪽마다 그릴 것 목록. 좌표는 왼쪽 위에서 잰다.

    ('글', x, 위, 글) · ('그림', x0, 위, x1, 아래[, 회색 Pillow 그림]) · ('칸', x0, 위, x1, 아래) · ('도형', x0, 위, x1, 아래)
    """
    letters = sorted({letter for page in pages for item in page if item[0] == '글' for letter in item[3]})
    pairs = [f'<{ord(letter):04X}> <{ord(letter):04X}>' for letter in letters]
    blocks = '\n'.join(f'{len(pairs[at:at + 100])} beginbfchar\n' + '\n'.join(pairs[at:at + 100]) + '\nendbfchar'
                       for at in range(0, len(pairs), 100))
    cmap = ('/CIDInit /ProcSet findresource begin 12 dict begin begincmap /CMapName /T def /CMapType 2 def\n'
            f'1 begincodespacerange <0000> <FFFF> endcodespacerange\n{blocks}\nendcmap end end')
    objects = [
        b'<< /Type /Catalog /Pages 2 0 R >>', b'',
        b'<< /Type /Font /Subtype /Type0 /BaseFont /Test /Encoding /Identity-H /DescendantFonts [4 0 R] /ToUnicode 5 0 R >>',
        b'<< /Type /Font /Subtype /CIDFontType2 /BaseFont /Test /CIDSystemInfo << /Registry (Adobe) /Ordering (Identity) '
        b'/Supplement 0 >> /DW 1000 /W [32 126 500] /FontDescriptor << /Type /FontDescriptor /FontName /Test /Flags 4 '
        b'/Ascent 880 /Descent -120 /FontBBox [0 -120 1000 880] >> >>',
        stream(cmap.encode()),
        stream(b'\x80' * 12, b'/Type /XObject /Subtype /Image /Width 2 /Height 2 /BitsPerComponent 8 /ColorSpace /DeviceRGB')]
    kids = []
    for page in pages:
        page, names = list(page), ''
        for at, item in enumerate(page):
            if item[0] == '그림' and len(item) > 5:  # 진짜 그림
                image = item[5]
                objects.append(stream(image.tobytes(), b'/Type /XObject /Subtype /Image /Width %d /Height %d /BitsPerComponent 8 '
                                      b'/ColorSpace /DeviceGray' % image.size))
                names += f' /P{at} {len(objects)} 0 R'
                page[at] = (*item[:5], f'P{at}')
        objects.append(stream('\n'.join(map(drawn, page)).encode()))
        objects.append((f'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {W} {H}] /Contents {len(objects)} 0 R '
                       '/Resources << /Font << /F 3 0 R >> /XObject << /I 6 0 R' + names + ' >> >> >>').encode())
        kids.append(f'{len(objects)} 0 R')
    objects[1] = f'<< /Type /Pages /Count {len(kids)} /Kids [{" ".join(kids)}] >>'.encode()
    data, places = b'%PDF-1.7\n', []
    parts, size = [data], len(data)
    for number, body in enumerate(objects, 1):
        places.append(size)
        parts.append(b'%d 0 obj\n' % number + body + b'\nendobj\n')
        size += len(parts[-1])
    parts.append(b'xref\n0 %d\n0000000000 65535 f \n' % (len(objects) + 1) + b''.join(b'%010d 00000 n \n' % at for at in places)
                 + b'trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n' % (len(objects) + 1, size))
    return b''.join(parts)


def stream(data, extra=b''):
    data = zlib.compress(data)
    return b'<< ' + extra + b' /Filter /FlateDecode /Length %d >>\nstream\n' % len(data) + data + b'\nendstream'


def drawn(item):
    kind, x0, top, *rest = item
    if kind == '글':
        return f'BT /F 10 Tf 1 0 0 1 {x0} {H - top - 10} Tm <{rest[0].encode("utf-16-be").hex()}> Tj ET'
    x1, bottom, name = *rest[:2], rest[2] if len(rest) > 2 else 'I'
    if kind == '그림':
        return f'q {x1 - x0} 0 0 {bottom - top} {x0} {H - bottom} cm /{name} Do Q'
    if kind == '칸':
        return f'{x0} {H - bottom} {x1 - x0} {bottom - top} re S'
    return f'{x0} {H - top} m {x1} {H - top} {x1} {H - bottom} {x0} {H - bottom} c S'  # 도형: 굽은 선


def table(x0, top, rows, width=515, height=20):
    """칸마다 테두리가 있는 표."""
    cell = width / len(rows[0])
    return [item for r, row in enumerate(rows) for c, text in enumerate(row)
            for item in (('칸', x0 + c * cell, top + r * height, x0 + (c + 1) * cell, top + (r + 1) * height),
                         ('글', x0 + c * cell + 3, top + r * height + 4, text))]


def lines(top, *texts, gap=20):
    return [('글', 40, top + gap * at, text) for at, text in enumerate(texts)]


FULL = ('그림', 0, 0, W, H)
BODY = ('그림', 60, 150, 535, 780)  # 머리글 아래 본문 자리에 붙인 스캔


def footer(number):
    return ('글', 280, 810, f'- {number} -')


def header_table(number, height=20):
    return table(40, 20, [['문서번호', 'WI-000-0001', '개정번호', 'Rev.3'], ['제목', '시험용 받침 조립 작업지침서', '개정일', '2026-01-05'],
                          ['적용 공정', '시험 공정 3호 조립 구역', '쪽', f'{number} / 9'],
                          ['작성: 가나다', '검토: 라마바', '승인: 사아자', '배포: 시험 부서 전체']], height=height)


STEPS = ('1. 받침대를 작업대 위에 올린다.', '2. M8 볼트 4개를 손으로 끼운다.', '3. 토크 렌치로 25 N·m로 조인다.', '주의: 장갑을 착용한다.')


def number_only(number):
    return [FULL, footer(number)]


def tall_header(number):
    """표로 된 머리글이 쪽의 위 3분의 1을 차지하는 스캔."""
    return [*header_table(number, height=62), ('그림', 40, 280, 555, 790), footer(number)]


def long_header(number):
    """결재 칸과 개정 이력까지 200자 넘게 글자로 남은 머리글. 여러 쪽에 되풀이된다."""
    return [*header_table(number), *table(40, 100, [
        ['개정 이력: 1차 시험용 양식 신규 작성', '2차 받침 치수 표기 방법 변경', '3차 공정 이름과 배포 부서 정리'],
        ['시험 설비: 가상 조립대 가 호기와 나 호기', '보관 장소: 시험 자료실 두 번째 서랍', '보존 기간: 개정 뒤 삼 년 동안 보관'],
        ['주관 부서: 시험 생산 기술 담당 부서', '협조 부서: 시험 품질 확인 담당 부서', '비고: 무단 복사와 외부 반출을 금함']]),
        ('그림', 60, 190, 535, 780), footer(number)]


# ---- 스캔과 사진, 도면. 크기는 990x1250이고 475x600포인트 자리에 붙인다 ----
WORDS = ['3. Check the gap with a feeler gauge (6.5 mm).', '4. Close the cover and tighten the screws.', 'Caution: keep hands away from sharp edges.',
         '5. Turn on the power and check the green lamp.', '6. Record the noise level (60 dB or less).', '7. Write the date and your name on the sheet.']
CELLS = [['Item', 'Standard', 'Tool'], ['Bolt M8', '25 N-m', 'Torque wrench'], ['Cover gap', '6.5 mm', 'Feeler gauge'], ['Supply voltage', '24 V', 'Multimeter']]


def sheet(paper=255):
    image = Image.new('L', (990, 1250), paper)
    return image, ImageDraw.Draw(image)


def font(size):
    return ImageFont.load_default(size * 990 / 475)


def scanned_text(paper=255, ink=20):
    image, draw = sheet(paper)
    for at, text in enumerate(WORDS):
        draw.text((60, 60 + at * 38), text, font=font(10), fill=ink)
    return image


def few_lines(*texts, paper=255):
    """한두 줄만 스캔한 그림."""
    image, draw = sheet(paper)
    for at, text in enumerate(texts):
        draw.text((60, 60 + at * 38), text, font=font(10), fill=20)
    return image


def captioned(image, text='Fig. 2  Front cover opened'):
    """사진이나 도면 아래에 설명 한 줄을 붙인다."""
    image = image.copy()
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 1170, 990, 1250), fill=255)
    draw.text((60, 1190), text, font=font(10), fill=20)
    return image


def pale_photo():
    """밝고 매끈한 사진. 회색 종이와 헷갈리기 쉽다."""
    image = Image.new('L', (99, 125))
    image.putdata([int(207 + 27 * math.sin(x / 15) * math.cos(y / 40)) for y in range(125) for x in range(99)])
    return image.resize((990, 1250), Image.BICUBIC)


def one_circle():
    image, draw = sheet()
    draw.ellipse((300, 400, 500, 600), outline=0, width=2)
    return image


def speck():
    image, draw = sheet()
    draw.ellipse((400, 400, 440, 420), fill=30)
    return image


def scanned_table():
    image, draw = sheet()
    for row in range(8):
        for column, text in enumerate(CELLS[row % 4]):
            x, y = 40 + column * 300, 60 + row * 50
            draw.rectangle((x, y, x + 300, y + 50), outline=30, width=2)
            draw.text((x + 12, y + 12), text, font=font(10), fill=20)
    return image


def tilted(image, angle, paper=255):
    return image.rotate(angle, Image.BICUBIC, fillcolor=paper)


def blurred(image, size):
    return image.filter(ImageFilter.GaussianBlur(size))


def photo(low, high):
    """크고 작은 얼룩에 잡음을 얹은 사진."""
    pick, (image, draw) = random.Random(7), sheet((low + high) // 2)
    for _ in range(160):
        x, y = pick.randint(-50, 990), pick.randint(-50, 1250)
        draw.ellipse((x, y, x + pick.randint(10, 260), y + pick.randint(10, 260)), fill=pick.randint(low, high))
    draw = blurred(image, 2)
    grain = Image.frombytes('L', image.size, pick.randbytes(990 * 1250)).point(lambda value: value // 16)
    return Image.blend(draw, grain, 0.1)


def rails(rows=1):
    """배전반 사진: 밝기가 조금씩 다른 벽에 가로 레일이 있고 그 사이에 납작한 부품이 있다. 글이 한두 줄 적힌 표와 닮았다."""
    pick, image = random.Random(rows), Image.linear_gradient('L').resize((1000, 760)).point(lambda value: 120 + value * 90 // 255)
    draw = ImageDraw.Draw(image)
    for at in range(rows):
        y = 200 + at * 260
        for edge in (y, y + 74):
            draw.rectangle((40, edge, 960, edge + 5), fill=45)
        for part in range(70, 860, 270):
            for x in range(part, part + 220, 13):
                draw.rectangle((x, y + 24 + pick.randrange(6), x + pick.randrange(4, 9), y + 50 - pick.randrange(6)), fill=60)
    return blurred(image, 1)


def cabinet(seed=1):
    """배전반 사진: 가로 레일과 세로 덕트가 엇갈리고 둘레에 표의 칸 줄이 걸려 있다. 단자대와 이름표는 칸에 적힌 글과 닮았다."""
    pick, image = random.Random(seed), Image.linear_gradient('L').rotate(90 * seed).resize((1000, 760)).point(lambda value: 125 + value * 70 // 255)
    draw = ImageDraw.Draw(image)
    for x in (250, 520, 790):
        draw.rectangle((x, 0, x + 5, 760), fill=55)
    for y in (60, 230, 400, 570, 720):
        draw.rectangle((0, y, 1000, y + 5), fill=45)
    for y in (60, 230, 400, 570):
        for x in (20, 275, 545, 815):
            for pin in range(x, x + 160, 13):
                draw.rectangle((pin, y + 60 + pick.randrange(6), pin + pick.randrange(4, 9), y + 86 - pick.randrange(6)), fill=60)
        x = pick.choice((20, 275, 545, 815))
        draw.rectangle((x, y + 105, x + 130, y + 145), fill=235)
        draw.text((x + 8, y + 108), pick.choice(('TB1-04', 'MC-3', 'RY-12')), font=ImageFont.load_default(28), fill=20)
    image = blurred(image, 1)
    ImageDraw.Draw(image).rectangle((0, 0, 999, 759), outline=0, width=3)
    return image


def drawing(marks):
    """상자와 원으로 된 도면. marks만큼 부품 번호와 치수를 흩어 적는다."""
    pick, (image, draw) = random.Random(marks), sheet()
    for _ in range(7):
        x, y, w, h = pick.randint(60, 600), pick.randint(60, 900), pick.randint(80, 330), pick.randint(60, 300)
        draw.rectangle((x, y, x + w, y + h), outline=0, width=2)
        draw.ellipse((x + w / 2 - 40, y + h / 2 - 40, x + w / 2 + 40, y + h / 2 + 40), outline=0, width=2)
    for at in range(marks):
        x, y = pick.randint(30, 760), pick.randint(30, 1180)
        draw.line((x, y, x + 150, y), fill=0, width=2)
        draw.text((x + 40, y - 24), pick.choice(('125.5', '35 H7', 'M8x20', 'R12.5')), font=font(9), fill=0)
        draw.text((x + 160, y - 10), str(at + 1), font=font(9), fill=0)
    return image


def circuit():
    pick, (image, draw) = random.Random(4), sheet()
    for at in range(45):
        x, y = 100 + 130 * pick.randrange(6), 100 + 110 * pick.randrange(10)
        draw.line([(x, y), (x + 30, y), *((x + 30 + k * 7, y + (-9 if k % 2 else 9)) for k in range(8)), (x + 86, y), (x + 130, y)], fill=0, width=2)
        draw.text((x + 26, y - 38), f'R{at} 4.7k', font=font(8), fill=0)
        draw.line((x, y, x, y + 110), fill=0, width=2)
    return image


def wiring():
    """이름이 줄지어 있는 배선도."""
    image, draw = sheet()
    for at in range(13):
        y, other = 120 + at * 80, 120 + at * 5 % 13 * 80
        for x, name in ((90, f'X{at + 1}'), (790, f'TB-{at + 1}')):
            draw.rectangle((x, y - 20, x + 110, y + 20), outline=0, width=2)
            draw.text((x + 10, y - 13), name, font=font(8), fill=0)
        draw.line([(200, y), (300 + at * 30, y), (300 + at * 30, other), (790, other)], fill=0, width=2)
    return image


def springs():
    """글줄처럼 납작한 지그재그가 줄지어 있다."""
    image, draw = sheet()
    for y in range(100, 1100, 34):
        draw.line([(150 + k * 8, y + (0 if k % 2 else 18)) for k in range(80)], fill=0, width=2)
    return image


def few_words():
    image, draw = sheet()
    draw.ellipse((200, 200, 700, 700), outline=0, width=3)
    for at, text in enumerate(('Fig. 3', 'Front view', 'Scale 1:2')):
        draw.text((60, 1000 + at * 36), text, font=font(11), fill=0)
    return image


def curve():
    image, draw = sheet()
    draw.line([(120 + x, 950 - 700 * (1 - math.exp(-x / 200))) for x in range(0, 780, 5)], fill=0, width=4)
    return image

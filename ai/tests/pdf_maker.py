"""시험용 합성 PDF. 추가 패키지 없이 한국어 글, 칸 위치, 이미지, 쪽 회전을 만든다."""
import zlib


def write_pdf(path, pages, *, rotate=0, sideways=False, unicode_map=True):
    """pages는 쪽마다 줄 목록. 줄은 글자열, [(x, 글)...] 칸 목록, 이미지 자리 {"image": (x0, top, x1, bottom)}, 또는 table()이 만든 표의 행."""
    pages = [[row for line in lines for row in (line if isinstance(line, tuple) else [line])] for lines in pages]  # 표는 행으로 편다.
    texts = [text for lines in pages for line in lines if not isinstance(line, dict)
             for text in ([line] if isinstance(line, str) else [cell[1] for cell in line])]
    objects = _start("".join(texts), unicode_map)
    objects.append(_stream(b"\x80" * 12, b"/Type /XObject /Subtype /Image /Width 2 /Height 2 /BitsPerComponent 8 /ColorSpace /DeviceRGB"))
    kids = []
    for lines in pages:
        width = max([595, *(80 + 11 * len(line) for line in lines if isinstance(line, str))])
        drawn = []
        for index, line in enumerate(lines):
            if isinstance(line, dict):
                x0, top, x1, bottom = line["image"]
                drawn.append(f"q {x1 - x0} 0 0 {bottom - top} {x0} {842 - bottom} cm /I Do Q")
                continue
            for x, text, *cell in [(40, line)] if isinstance(line, str) else line:
                y = 782 - 24 * index
                if cell:  # 표의 칸 테두리
                    drawn.append(f"0.5 w {x - 5} {y - 8} {cell[0]} 24 re S")
                place = f"0 1 -1 0 {842 - y} {x}" if sideways else f"1 0 0 1 {x} {y}"
                drawn.append(f"BT /F 11 Tf {place} Tm <{text.encode('utf-16-be').hex()}> Tj ET")
        objects.append(_stream("\n".join(drawn).encode()))
        objects.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {width} 842] /Rotate {rotate} /Contents "
                       f"{len(objects)} 0 R /Resources << /Font << /F 3 0 R >> /XObject << /I 6 0 R >> >> >>".encode())
        kids.append(len(objects))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_file(objects, kids))


def placed_pdf(*pages, rotate=0, crop=None):
    """쪽마다 원하는 자리에 그린 PDF(A4 세로)의 바이트. 자리는 왼쪽 위에서 잰다.

    ("글", x, 위, 글[, "숨김"]) · ("그림", x0, 위, x1, 아래, Pillow 그림[, 자르고 남긴 곳]) · ("칸", x0, 위, x1, 아래) · ("동그라미", x0, 위, x1, 아래) · ("선", x0, y0, x1, y1)
    ("묶음", 배율, [글이 아닌 것, ...])은 자리와 크기에 모두 배율을 곱해 그린다. 동그라미와 선은 빨간색이다. crop은 쪽에서 보이는 곳(x0, 위, x1, 아래)이다."""
    objects, kids = _start("".join(item[3] for page in pages for item in page if item[0] == "글")), []

    def drawn(items):
        """(그리는 명령, 그 안에서 쓰는 그림과 묶음의 이름)"""
        commands, names = [], ""
        for kind, *at in items:
            if kind == "글":
                x, top, letters, *hidden = at
                commands.append(f"BT {3 if hidden else 0} Tr /F 10 Tf 1 0 0 1 {x} {842 - top - 8.8} Tm <{letters.encode('utf-16-be').hex()}> Tj ET")
                continue
            if kind == "묶음":
                scale, inside = at
                body, used = drawn(inside)
                objects.append(_stream(body.encode(), f"/Type /XObject /Subtype /Form /BBox [0 -9999 9999 842] /Resources << /XObject <<{used} >> >>".encode()))
                names += f" /I{len(objects)} {len(objects)} 0 R"
                commands.append(f"q {scale} 0 0 {scale} 0 {842 - 842 * scale} cm /I{len(objects)} Do Q")
                continue
            x0, top, x1, bottom, *more = at
            wide, tall, y = x1 - x0, bottom - top, 842 - bottom
            if kind == "그림":
                image, *left = more
                image = image.convert("RGB")
                objects.append(_stream(image.tobytes(), b"/Type /XObject /Subtype /Image /Width %d /Height %d /BitsPerComponent 8 /ColorSpace /DeviceRGB" % image.size))
                names += f" /I{len(objects)} {len(objects)} 0 R"
                cut = "".join(f"{one[0]} {842 - one[3]} {one[2] - one[0]} {one[3] - one[1]} re W n " for one in left)
                commands.append(f"q {cut}{wide} 0 0 {tall} {x0} {y} cm /I{len(objects)} Do Q")
            elif kind == "칸":
                commands.append(f"q 0.5 w {x0} {y} {wide} {tall} re S Q")
            elif kind == "동그라미":  # 굽은 선 네 개
                commands.append(f"q {wide} 0 0 {tall} {x0} {y} cm 0.02 w 1 0 0 RG 1 0.5 m 1 0.78 0.78 1 0.5 1 c 0.22 1 0 0.78 0 0.5 c 0 0.22 0.22 0 0.5 0 c 0.78 0 1 0.22 1 0.5 c h S Q")
            else:
                commands.append(f"q 2 w 1 0 0 RG {x0} {842 - top} m {x1} {842 - bottom} l S Q")
        return "\n".join(commands), names

    for page in pages:
        body, names = drawn(page)
        objects.append(_stream(body.encode()))
        view = f" /CropBox [{crop[0]} {842 - crop[3]} {crop[2]} {842 - crop[1]}]" if crop else ""
        objects.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842]{view} /Rotate {rotate} /Contents {len(objects)} 0 R "
                       f"/Resources << /Font << /F 3 0 R >> /XObject <<{names} >> >> >>".encode())
        kids.append(len(objects))
    return _file(objects, kids)


def _start(text, unicode_map=True):
    """목록과 한글 글꼴까지의 다섯 객체. 둘째(쪽 모음)는 _file이 채운다."""
    letters = sorted(set(text))
    pairs = [f"<{ord(letter):04X}> <{ord(letter):04X}>" for letter in letters]
    blocks = "\n".join(f"{len(pairs[i:i + 100])} beginbfchar\n" + "\n".join(pairs[i:i + 100]) + "\nendbfchar"
                       for i in range(0, len(pairs), 100))
    cmap = ("/CIDInit /ProcSet findresource begin 12 dict begin begincmap /CMapName /T def /CMapType 2 def\n"
            f"1 begincodespacerange <0000> <FFFF> endcodespacerange\n{blocks}\nendcmap end end")
    return [b"<< /Type /Catalog /Pages 2 0 R >>", b"",
            b"<< /Type /Font /Subtype /Type0 /BaseFont /Test /Encoding /Identity-H /DescendantFonts [4 0 R]"
            + (b" /ToUnicode 5 0 R" if unicode_map else b"") + b" >>",
            b"<< /Type /Font /Subtype /CIDFontType2 /BaseFont /Test /CIDSystemInfo << /Registry (Adobe) "
            b"/Ordering (Identity) /Supplement 0 >> /DW 1000 /W [32 126 500] /FontDescriptor << /Type "
            b"/FontDescriptor /FontName /Test /Flags 4 /Ascent 880 /Descent -120 /FontBBox [0 -120 1000 880] >> >>",
            _stream(cmap.encode())]


def _file(objects, kids):
    objects[1] = f"<< /Type /Pages /Count {len(kids)} /Kids [{' '.join(f'{number} 0 R' for number in kids)}] >>".encode()
    data, offsets = b"%PDF-1.7\n", []
    for number, body in enumerate(objects, 1):
        offsets.append(len(data))
        data += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    start = len(data)
    data += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    data += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    return data + b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, start)


def table(*rows):
    """테두리를 그린 표. "칸 | 칸" 글을 write_pdf가 받는 행으로 바꾼다. 행마다 칸 수가 같아야 한다."""
    cells = [[cell.strip() for cell in row.split("|")] for row in rows]
    widths = [14 + 11 * max(map(len, column)) for column in zip(*cells)]
    return tuple([(45 + sum(widths[:place]), cell, widths[place]) for place, cell in enumerate(row)] for row in cells)


def _stream(data, extra=b""):
    data = zlib.compress(data)
    return b"<< " + extra + b" /Filter /FlateDecode /Length %d >>\nstream\n" % len(data) + data + b"\nendstream"

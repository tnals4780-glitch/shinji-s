"""시험용 합성 PDF. 추가 패키지 없이 한국어 글, 칸 위치, 이미지, 쪽 회전을 만든다."""
import zlib


def write_pdf(path, pages, *, rotate=0, sideways=False, unicode_map=True):
    """pages는 쪽마다 줄 목록. 줄은 글자열, [(x, 글)...] 칸 목록, 이미지 자리 {"image": (x0, top, x1, bottom)}, 또는 table()이 만든 표의 행."""
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", b"", b"", b"", b"", b""]
    pages = [[row for line in lines for row in (line if isinstance(line, tuple) else [line])] for lines in pages]  # 표는 행으로 편다.
    texts = [text for lines in pages for line in lines if not isinstance(line, dict)
             for text in ([line] if isinstance(line, str) else [cell[1] for cell in line])]
    letters = sorted(set("".join(texts)))
    pairs = [f"<{ord(letter):04X}> <{ord(letter):04X}>" for letter in letters]
    blocks = "\n".join(f"{len(pairs[i:i + 100])} beginbfchar\n" + "\n".join(pairs[i:i + 100]) + "\nendbfchar"
                       for i in range(0, len(pairs), 100))
    cmap = ("/CIDInit /ProcSet findresource begin 12 dict begin begincmap /CMapName /T def /CMapType 2 def\n"
            f"1 begincodespacerange <0000> <FFFF> endcodespacerange\n{blocks}\nendcmap end end")
    objects[2] = (b"<< /Type /Font /Subtype /Type0 /BaseFont /Test /Encoding /Identity-H /DescendantFonts [4 0 R]"
                  + (b" /ToUnicode 5 0 R" if unicode_map else b"") + b" >>")
    objects[3] = (b"<< /Type /Font /Subtype /CIDFontType2 /BaseFont /Test /CIDSystemInfo << /Registry (Adobe) "
                  b"/Ordering (Identity) /Supplement 0 >> /DW 1000 /W [32 126 500] /FontDescriptor << /Type "
                  b"/FontDescriptor /FontName /Test /Flags 4 /Ascent 880 /Descent -120 /FontBBox [0 -120 1000 880] >> >>")
    objects[4] = _stream(cmap.encode())
    objects[5] = _stream(b"\x80" * 12, b"/Type /XObject /Subtype /Image /Width 2 /Height 2 /BitsPerComponent 8 /ColorSpace /DeviceRGB")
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
        kids.append(f"{len(objects)} 0 R")
    objects[1] = f"<< /Type /Pages /Count {len(kids)} /Kids [{' '.join(kids)}] >>".encode()

    data, offsets = b"%PDF-1.7\n", []
    for number, body in enumerate(objects, 1):
        offsets.append(len(data))
        data += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    start = len(data)
    data += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    data += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    data += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, start)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def table(*rows):
    """테두리를 그린 표. "칸 | 칸" 글을 write_pdf가 받는 행으로 바꾼다. 행마다 칸 수가 같아야 한다."""
    cells = [[cell.strip() for cell in row.split("|")] for row in rows]
    widths = [14 + 11 * max(map(len, column)) for column in zip(*cells)]
    return tuple([(45 + sum(widths[:place]), cell, widths[place]) for place, cell in enumerate(row)] for row in cells)


def _stream(data, extra=b""):
    data = zlib.compress(data)
    return b"<< " + extra + b" /Filter /FlateDecode /Length %d >>\nstream\n" % len(data) + data + b"\nendstream"

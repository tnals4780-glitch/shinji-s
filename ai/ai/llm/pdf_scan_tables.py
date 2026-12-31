"""Read clear horizontal OCR tables without changing other lines on the page."""
from dataclasses import replace
from itertools import groupby

from ai.llm.pdf_grid import (
    SIDE, UNKNOWN, _bare, _field, _own_value, _pure, continuation, named, named_again, upright,
)
from ai.llm.pdf_parts import PROCESS_NAME, _forms, _split_table, column_values
from ai.llm.pdf_tables import DOCUMENT, is_beside, work_cell

CHECK = "스캔 표의 방향이나 빈칸 위치를 정하지 못해 읽은 순서를 유지한 쪽"
MERGED = "스캔 표의 [병합] 칸에서 위쪽 값이 이어지는지 확인할 쪽"
CONTINUED = "스캔 표의 공구·주의사항 등이 앞쪽에 이어지는지 확인할 쪽"


def _rows(lines):
    """Split lines into cells. A "|" at the edge of every row of a table is a border, not an empty cell."""
    rows = [[cell.strip() for cell in line.split("|")] for line in lines]
    for _, table in groupby(rows, lambda row: len(row) > 1):
        table = list(table)
        for edge in (0, -1):
            if all(len(row) > 1 and not row[edge] for row in table):
                for row in table:
                    del row[edge]
    return rows


def _metadata(row):
    def label(cell):
        return _field(cell) == "title" or is_beside(cell)

    return (DOCUMENT.fullmatch(_bare(row[0])) or len(row) == 2 and label(row[0])
            or len(row) >= 4 and label(row[0]) and label(row[2]) and not named(row[1]))


def _header(row, width):
    """Does a new table start here? A row as wide as the table above, such as "사용 공구 | 측정기" or "확인 항목 | 온도", belongs to that table."""
    cells = list(filter(None, row))
    return (len(cells) > 1 and all(_pure(cell) or DOCUMENT.fullmatch(_bare(cell)) for cell in cells)
            and not (len(row) == width and all(_own_value(cells[0], cell) for cell in cells[1:])))


def _resumes(rows, at, width):
    """Does the table go on below the short row? Then the row belongs to it and only lacks a blank cell."""
    for row in rows[at + 1:]:
        if len(row) == 1 or _header(row, width):
            return False
        if len(row) == width and not _metadata(row):
            return True
    return False


def _blocks(rows):
    start = None
    for at, row in enumerate(rows):
        # Keep a bare field between two table rows in the candidate. A missing
        # separator then prevents turning any part of that table.
        field = (0 < at < len(rows) - 1 and named(row[0])
                 and len(rows[at - 1]) > 1 and len(rows[at + 1]) > 1
                 and not _metadata(rows[at - 1]) and not _metadata(rows[at + 1]))
        if len(row) == 1 and not field:
            if start is not None:
                yield start, at
                start = None
            continue
        if start is not None:
            header = rows[start]
            boundary = _header(row, len(header)) or len(row) != len(header) and (
                _metadata(header) or _metadata(row) and not _resumes(rows, at, len(header)))
            if boundary or len(row) >= 3 and _metadata(header) and not _metadata(row):
                yield start, at
                start = None
        if start is None:
            start = at
    if start is not None:
        yield start, len(rows)


def _placed(rows):
    marks = ["".join("#" if cell else "." for cell in row) for row in rows]
    return [[cell for cell in row if cell] for row in rows], "\n".join([*marks, " ".join(["60"] * len(rows[0]))])


def read_process_pairs(lines, blocks):
    """Interpret clear label/value pairs in a stored scanned process form."""
    if not blocks:
        return blocks
    rows = _rows(lines)
    candidates = {start + 1: end for start, end in _blocks(rows)
                  if len(rows[start]) == 2 and PROCESS_NAME.fullmatch(rows[start][0])}
    result = []
    for block in blocks:
        end = candidates.get(block.first, 0)
        pairs = rows[block.first - 1:end]
        if (end <= block.last and len(pairs) > 1
                and all(len(row) == 2 and named(row[0]) and row[1] not in ("[병합]", "[판독불가]") for row in pairs)
                and any(_field(label) == "work" and work_cell(value) for label, value in pairs)
                and upright(*_placed(pairs))[2] == SIDE):
            labels, values = zip(*pairs)
            parts = _split_table(" | ".join(labels), [" | ".join(values)])
            if parts and (parts.detail or parts.caution):
                # Keep the claimed rows so the form's footer cannot become a separate step.
                block = replace(block, quote="\n".join(lines[block.first - 1:block.last]), parts=parts,
                                facts=column_values(labels, [values]),
                                cells=tuple((at, label, value) for at, (label, value) in enumerate(pairs, block.first)))
        result.append(block)
    return result


def turn_page(lines, previous=None):
    """Return the deduplicated lines with only confirmed horizontal blocks replaced."""
    rows = _rows(lines)
    result, notes, cursor, last = [], set(), 0, None
    for start, end in _blocks(rows):
        result.extend(lines[cursor:start])
        cursor = end
        block = [row for row in rows[start:end] if any(cell.strip("-:") for cell in row)]  # without Markdown "---|---" rules
        original = lines[start:end]
        last = None
        if any("[병합]" in row for row in block):
            notes.add(MERGED)
        elif len({len(row) for row in block}) != 1:
            notes.add(CHECK)
        elif (len(block[0]) == 2 and PROCESS_NAME.fullmatch(block[0][0])
              and _forms({"text": "\n".join(original)}, original)):
            notes.add(CHECK)  # A two-column process form can resemble a one-step horizontal table.
        elif len(block[0]) > 1 and not all(map(_metadata, block)) and (len(block) > 1 or previous and start == 0):
            placed = _placed(block)
            turned, grid, way = upright(*placed) if len(block) > 1 and all(row[0] for row in block) else (None, "", UNKNOWN)
            if previous and start == 0 and way != SIDE:
                if named_block := named_again(*previous, *placed):
                    placed = named_block
                    turned, grid, way = upright(*placed)
                elif continuation(*previous, *placed):
                    notes.add(CONTINUED)
            if way == SIDE:
                marks = grid.splitlines()[:-1] if grid else ["#" * len(row) for row in turned]
                if all(set(mark) <= {"#", "."} for mark in marks):
                    if start and len(rows[start - 1]) > 1 and result[-1]:
                        result.append("")
                    for row, mark in zip(turned, marks):
                        values = iter(row)
                        result.append(" ".join(" | ".join(next(values) if cell == "#" else "" for cell in mark).split()))
                    if end < len(rows) and len(rows[end]) > 1:
                        result.append("")
                    last = placed if end == len(rows) else None
                    continue
                notes.add(CHECK)
            elif way == UNKNOWN:
                notes.add(CHECK)
        result.extend(original)
    result.extend(lines[cursor:])
    return result, notes, last

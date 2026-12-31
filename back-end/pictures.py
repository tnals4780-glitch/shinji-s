"""매뉴얼 그림 목록(wisync.manual_pictures). 그림 파일은 없고, 원문 PDF의 몇 쪽 어느 자리인지만 적는다.

단계의 pictures 칸에 이 표의 번호(picture_id)를 적는다. 줄은 고치거나 지우지 못한다. 자리나 이름을 고칠 때는 add로 새 번호를 받는다.
"""
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from functools import lru_cache

import pdf
import store

MAX_LABEL = 200  # 데이터베이스의 규칙(013)과 같다


class PictureError(ValueError):
    """add에 준 쪽, 자리, 이름이 잘못됐다. 화면에 그대로 보여 줘도 된다."""


def rounded(value):
    """데이터베이스에 적히는 모양(소수 둘째 자리)."""
    return Decimal(str(value)).quantize(Decimal('0.01'), ROUND_HALF_UP)


@lru_cache(8)
def page_sizes(path):
    """그림이 많은 매뉴얼에서 PDF를 여러 번 열지 않게 기억한다. 저장한 PDF는 바뀌지 않는다."""
    return pdf.page_sizes((store.FILES / path).read_bytes())


def place(manual, page, box):
    """확인하고 반올림한 (x0, y0, x1, y1)."""
    row = store.one('SELECT source_path FROM wisync.manuals WHERE manual_id=%s', (manual,))
    if not row:
        raise PictureError('그림을 넣을 매뉴얼을 찾지 못했어요.')
    try:
        sizes = page_sizes(row['source_path'])
    except FileNotFoundError:
        raise PictureError('매뉴얼의 원문 PDF 파일이 없어요.') from None
    if type(page) is not int or not 1 <= page <= len(sizes):
        raise PictureError(f'원문에 {page}쪽이 없어요. 이 매뉴얼은 {len(sizes)}쪽까지예요.')
    try:
        x0, y0, x1, y1 = map(rounded, box)
        good = 0 <= x0 < x1 and 0 <= y0 < y1
    except (InvalidOperation, TypeError, ValueError):  # 숫자가 아니거나 넷이 아니다
        good = False
    if not good:
        raise PictureError(f'그림의 자리가 잘못됐어요. 왼쪽 위와 오른쪽 아래를 (x0, y0, x1, y1)로 적어 주세요. 받은 값: {box}')
    width, height = map(rounded, sizes[page - 1])
    if x1 > width or y1 > height:
        raise PictureError(f'그림의 자리가 {page}쪽을 벗어났어요. 쪽의 크기는 {width} × {height}예요. 받은 값: {box}')
    return x0, y0, x1, y1


def add(manual, page, box, label=''):
    """그림 하나를 적고 번호를 돌려준다. 똑같은 줄이 이미 있으면 그 번호를 돌려준다. 값이 잘못되면 PictureError.

    box는 쪽의 왼쪽 위에서 잰 (x0, y0, x1, y1), 단위는 pt.
    """
    label = store.clean(label).strip()
    if len(label) > MAX_LABEL:
        raise PictureError(f'그림 이름은 {MAX_LABEL}자까지 쓸 수 있어요. 지금은 {len(label)}자예요.')
    values = (manual, page, *place(manual, page, box), label)
    with store.tx() as db:
        row = db.execute('''INSERT INTO wisync.manual_pictures(manual_id, page_no, x0, y0, x1, y1, label)
                            VALUES (%s, %s, %s, %s, %s, %s, %s)
                            ON CONFLICT (manual_id, page_no, x0, y0, x1, y1, label) DO NOTHING RETURNING picture_id''', values).fetchone() \
            or db.execute('''SELECT picture_id FROM wisync.manual_pictures
                             WHERE manual_id=%s AND page_no=%s AND x0=%s AND y0=%s AND x1=%s AND y1=%s AND label=%s''', values).fetchone()
    return row['picture_id']


def of_manual(manual):
    """이 매뉴얼에 적은 그림 모두. 지금 단계에 넣지 않은 것도 있다."""
    return store.many('''SELECT picture_id AS id, page_no AS page, ARRAY[x0, y0, x1, y1]::float8[] AS box, label
                         FROM wisync.manual_pictures WHERE manual_id=%s ORDER BY page_no, y0, x0, picture_id''', (manual,))


@lru_cache(64)
def cropped(path, page, box):
    return pdf.crop_image((store.FILES / path).read_bytes(), page, box)


def ids(manual):
    return {row['picture_id'] for row in store.many('SELECT picture_id FROM wisync.manual_pictures WHERE manual_id=%s', (manual,))}


def image(manual, number):
    """그림의 자리를 원문에서 잘라 낸 JPEG. 이 매뉴얼의 그림이 아니면 None."""
    row = store.one('''SELECT m.source_path, p.page_no, ARRAY[p.x0, p.y0, p.x1, p.y1]::float8[] AS box FROM wisync.manual_pictures p
                       JOIN wisync.manuals m USING (manual_id) WHERE p.manual_id=%s AND p.picture_id=%s''', (manual, number))
    return row and cropped(row['source_path'], row['page_no'], tuple(row['box']))


def with_places(manual, steps):
    """단계마다 영상에 넣을 그림을 picture_places에 [(쪽, (x0, y0, x1, y1), 이름), ...]으로 적는다.

    관리자가 일부러 모두 뺀 단계는 []이다. 아직 그림을 찾지 못한 단계에는 이 칸이 없고, 영상을 만드는 기능이 찾는다. 예전에 승인한 단계에는 두 칸이 없다.
    """
    known = {row['id']: (row['page'], tuple(row['box']), row['label']) for row in of_manual(manual)}
    return [{**step, 'picture_places': [known[number] for number in step.get('pictures', [])]}
            if step.get('pictures') or step.get('no_pictures') else step for step in steps]


def wrong_step(manual, steps):
    """이 매뉴얼의 것이 아닌 그림 번호가 있는 첫 단계의 차례. 모두 맞으면 None."""
    wanted = list({number for step in steps for number in step['pictures']})
    if not wanted:
        return None
    known = {row['picture_id'] for row in store.many(
        'SELECT picture_id FROM wisync.manual_pictures WHERE manual_id=%s AND picture_id = ANY(%s)', (manual, wanted))}
    return next((at for at, step in enumerate(steps, 1) if not known.issuperset(step['pictures'])), None)

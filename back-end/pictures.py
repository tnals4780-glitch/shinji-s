"""매뉴얼 그림 목록(wisync.manual_pictures). 그림 파일은 없고, 원문 PDF의 몇 쪽 어느 자리인지만 적는다.

단계의 pictures 칸에 이 표의 번호(picture_id)를 적는다. 줄은 고치거나 지우지 못한다. 자리나 이름을 고칠 때는 add로 새 번호를 받는다.
"""
import store


def add(manual, page, box, label=''):
    """그림 하나를 적고 번호를 돌려준다. 똑같은 줄이 이미 있으면 그 번호를 돌려준다.

    box는 쪽의 왼쪽 위에서 잰 (x0, y0, x1, y1), 단위는 pt. 데이터베이스가 소수 둘째 자리로 반올림하므로 견줄 때도 똑같이 바꾼다.
    """
    values = (manual, page, *box, store.clean(label).strip())
    with store.tx() as db:
        row = db.execute('''INSERT INTO wisync.manual_pictures(manual_id, page_no, x0, y0, x1, y1, label)
                            VALUES (%s, %s, %s::numeric(7,2), %s::numeric(7,2), %s::numeric(7,2), %s::numeric(7,2), %s)
                            ON CONFLICT (manual_id, page_no, x0, y0, x1, y1, label) DO NOTHING RETURNING picture_id''', values).fetchone() \
            or db.execute('''SELECT picture_id FROM wisync.manual_pictures
                             WHERE manual_id=%s AND page_no=%s AND x0=%s::numeric(7,2) AND y0=%s::numeric(7,2)
                               AND x1=%s::numeric(7,2) AND y1=%s::numeric(7,2) AND label=%s''', values).fetchone()
    return row['picture_id']


def wrong_step(manual, steps):
    """이 매뉴얼의 것이 아닌 그림 번호가 있는 첫 단계의 차례. 모두 맞으면 None."""
    wanted = list({number for step in steps for number in step['pictures']})
    if not wanted:
        return None
    known = {row['picture_id'] for row in store.many(
        'SELECT picture_id FROM wisync.manual_pictures WHERE manual_id=%s AND picture_id = ANY(%s)', (manual, wanted))}
    return next((at for at, step in enumerate(steps, 1) if not known.issuperset(step['pictures'])), None)

"""데이터베이스가 서버를 켤 준비가 됐는지 읽기만 하며 점검한다. 값은 하나도 바꾸지 않는다.

운영 데이터베이스에 손으로 반영할 때 쓴다(front-end/README.md의 "운영 데이터베이스에 반영하기").
    python back-end/check_db.py before   반영하기 전: 예전 값이 새 규칙(007)에 맞는지
    python back-end/check_db.py after    반영한 뒤: 표, 칼럼, 권한이 모두 있는지
스키마 소유자의 접속 주소(WISYNC_MIGRATION_DATABASE_URL)를 쓴다. 문제가 있으면 1로 끝난다.
서버(store.py)도 켤 때 같은 점검을 한다.
"""
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OWNER_URL = 'WISYNC_MIGRATION_DATABASE_URL'
APP_ROLE = 'wisync_app_runtime'
ACTIONS = ('단계 추가', '수정', '확인', '보류', '원문과 다른 값 확정', '승인')  # 007의 review_logs가 받는 낱말
MAX_SECONDS = Decimal('999999.99')  # numeric(8, 2)

# 서버가 쓰는 자리 가운데 나중에 생긴 것: (스키마, 표, 칼럼, 만드는 파일)
NEEDED = [
    ('wisync', 'manuals', 'revision', '005'),
    ('wisync', 'generations', 'manual_revision', '007'),
    ('wisync', 'video_scenes', 'end_seconds', '007'),
    ('wisync', 'content_results', 'details', '007'),
    ('wisync', 'approved_outlines', 'outline', '007'),
    ('wisync', 'review_logs', 'action', '007'),
    ('wisync_server', 'manual_work', 'sections', 'tables.sql'),
    ('wisync_server', 'manual_work', 'deleted_at', 'tables.sql'),
    ('wisync_server', 'manual_work', 'deleted_by', 'tables.sql'),
    ('wisync_server', 'generation_work', 'replaced', 'tables.sql'),
    ('wisync_server', 'generation_work', 'note', 'tables.sql'),
    ('wisync', 'video_watches', 'position_seconds', '008'),
    ('wisync', 'video_watches', 'seen_seconds', '008'),
    ('wisync', 'video_watches', 'watched_at', '008'),
    ('wisync', 'video_scenes', 'caution', '011'),
    ('wisync', 'video_parts', 'part_no', '013'),
    ('wisync', 'video_parts', 'file_path', '013'),
    ('wisync', 'video_parts', 'start_seconds', '013'),
    ('wisync', 'video_parts', 'duration_seconds', '013'),
    ('wisync', 'scene_stands', 'stand_x', '014'),
    ('wisync', 'scene_stands', 'stand_y', '014'),
    ('wisync', 'scene_stands', 'row_version', '014'),
    ('wisync_server', 'generation_work', 'source_generation_id', 'tables.sql'),
    ('wisync_server', 'generation_work', 'stands', 'tables.sql'),
    ('wisync_server', 'step_embeddings', 'embedding', 'tables.sql'),
    ('wisync_server', 'quiz_checks', 'decision', 'tables.sql'),
    ('wisync_server', 'signup_requests', 'place', 'tables.sql'),
]
# 서버가 부르는 함수: (이름, 만드는 파일)
FUNCTIONS = [('wisync_server.reject_signup(bigint)', 'tables.sql')]
# 서버가 표마다 실제로 쓰는 권한: (표 전체의 권한, 고치는 칼럼). 쓰는 SQL이 바뀌면 여기도 바꾼다
READ_ADD = ('SELECT', 'INSERT')
USES = {
    ('wisync', 'manuals'): (READ_ADD, ('outline', 'status', 'error_message', 'revision')),
    ('wisync', 'generations'): ((*READ_ADD, 'DELETE'), ('status', 'finished_at', 'error_message', 'published_at')),
    # 예전 자료를 치우기 전에 줄을 잠근다(courses.py의 clean_old). FOR UPDATE에는 UPDATE 권한이 있어야 한다
    ('wisync', 'contents'): ((*READ_ADD, 'UPDATE'), ()),
    ('wisync', 'content_videos'): ((*READ_ADD, 'UPDATE'), ()),
    ('wisync', 'video_parts'): (READ_ADD, ()),
    ('wisync', 'scene_stands'): ((*READ_ADD, 'DELETE'), ('stand_x', 'stand_y', 'saved_by', 'saved_at', 'row_version')),
    ('wisync', 'video_scenes'): (READ_ADD, ()),
    ('wisync', 'content_results'): (READ_ADD, ()),
    ('wisync', 'approved_outlines'): (READ_ADD, ()),
    ('wisync', 'review_logs'): (READ_ADD, ()),
    ('wisync', 'video_watches'): (READ_ADD, ('position_seconds', 'seen_seconds', 'watched_at')),
    ('wisync_server', 'manual_work'): (READ_ADD, ('sections', 'deleted_at', 'deleted_by')),
    ('wisync_server', 'generation_work'): (READ_ADD, ('replaced', 'note', 'stands')),  # source_generation_id는 넣을 때만 쓴다
    ('wisync_server', 'step_embeddings'): (READ_ADD, ('text_hash', 'model_digest', 'embedding')),
    ('wisync_server', 'quiz_checks'): ((*READ_ADD, 'DELETE'), ('decision', 'account_id', 'decided_at')),
    ('wisync_server', 'signup_requests'): ((*READ_ADD, 'DELETE'), ()),
}
# tables.sql이 값을 옮기고 지우는 예전 자리. 남아 있으면 아직 옮기지 않은 것이다
OLD = [('manual_work', 'revision'), ('approved_outlines', 'outline'), ('review_logs', 'action'),
       ('generation_work', 'revision'), ('generation_work', 'scene_times'), ('result_details', 'details'),
       ('video_views', 'watched_at')]


def columns(db):
    """{(스키마, 표, 칼럼)}. 권한이 없는 표도 보이도록 information_schema 대신 pg_catalog를 읽는다."""
    return {(row['nspname'], row['relname'], row['attname']) for row in db.execute('''
        SELECT n.nspname, c.relname, a.attname FROM pg_catalog.pg_attribute a
        JOIN pg_catalog.pg_class c ON c.oid = a.attrelid AND c.relkind IN ('r', 'p')
        JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname IN ('wisync', 'wisync_server') AND a.attnum > 0 AND NOT a.attisdropped''')}


def not_ready(db, role=None):
    """서버를 켜기에 모자란 것: [안내]. role을 주지 않으면 접속한 계정의 권한을 본다."""
    found = columns(db)
    result = [f'{schema}.{table}의 {column} 칼럼이 없어요. ({where})'
              for schema, table, column, where in NEEDED if (schema, table, column) not in found]
    result += [f'wisync_server.{table}의 {column}에 예전 값이 남아 있어요. (tables.sql)'
               for table, column in OLD if ('wisync_server', table, column) in found]
    for (schema, table), (needs, changes) in USES.items():
        if not any(one[:2] == (schema, table) for one in found):
            continue
        changes = [column for column in changes if (schema, table, column) in found]  # 없는 칼럼은 위에서 알린다
        row = db.execute('''SELECT has_schema_privilege(coalesce(%(role)s, current_user), n.oid, 'USAGE') AS inside,
                                   ARRAY(SELECT need FROM unnest(%(needs)s::text[]) AS need
                                         WHERE NOT has_table_privilege(coalesce(%(role)s, current_user), c.oid, need))
                                   || ARRAY(SELECT 'UPDATE ' || name FROM unnest(%(changes)s::text[]) AS name
                                            WHERE NOT has_column_privilege(coalesce(%(role)s, current_user), c.oid, name, 'UPDATE')) AS lacks
                            FROM pg_catalog.pg_class c JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
                            WHERE n.nspname=%(schema)s AND c.relname=%(table)s''',
                         {'role': role, 'needs': list(needs), 'changes': changes, 'schema': schema, 'table': table}).fetchone()
        if not row['inside'] or row['lacks']:
            result.append(f"{schema}.{table} 표를 쓸 권한이 없어요. ({', '.join(row['lacks']) or 'USAGE'})")
    for name, where in FUNCTIONS:
        row = db.execute('''SELECT to_regprocedure(%(name)s) IS NOT NULL AS made,
                                   to_regprocedure(%(name)s) IS NOT NULL
                                   AND has_function_privilege(coalesce(%(role)s, current_user), to_regprocedure(%(name)s), 'EXECUTE') AS usable''',
                         {'name': name, 'role': role}).fetchone()
        if not row['made']:
            result.append(f'{name} 함수가 없어요. ({where})')
        elif not row['usable']:
            result.append(f'{name} 함수를 쓸 권한이 없어요. (EXECUTE)')
    return result


def seconds(value):
    try:
        return round(Decimal(str(value)), 2)
    except InvalidOperation:
        return None


def bad_scene(times):
    """옮길 수 없는 장면 시각이면 이유. times는 [시작, 끝]."""
    start, end = (times + [None, None])[:2] if isinstance(times, list) else (None, None)
    if start is None and end is None:
        return ''  # 시각이 빈 장면으로 옮겨진다
    if start is None or end is None:
        return '시작과 끝 가운데 하나만 있어요'
    start, end = seconds(start), seconds(end)
    if start is None or end is None or not start.is_finite() or not end.is_finite():
        return '숫자가 아니에요'
    if start < 0:
        return '시작이 0보다 작아요'
    if end < start:
        return '끝이 시작보다 앞서요'
    return '너무 큰 숫자예요' if end > MAX_SECONDS else ''


def old_values(db):
    """007과 tables.sql을 멈추게 하는 예전 값: [어디의 무엇이 왜]. 이미 옮긴 데이터베이스면 빈 목록이다."""
    found, result = columns(db), []
    has = lambda schema, table, column: (schema, table, column) in found  # noqa: E731
    if has('wisync', 'generations', 'published_at'):
        for row in db.execute('''SELECT manual_id, array_agg(generation_id ORDER BY generation_id) AS made FROM wisync.generations
                                 WHERE published_at IS NOT NULL GROUP BY manual_id HAVING count(*) > 1 ORDER BY manual_id'''):
            result.append(f"wisync.generations 매뉴얼 {row['manual_id']}: 게시본이 둘 이상이에요. 생성 번호 {', '.join(map(str, row['made']))}")
    if has('wisync_server', 'manual_work', 'revision'):
        for row in db.execute('SELECT manual_id, revision FROM wisync_server.manual_work WHERE revision < 0 ORDER BY manual_id'):
            result.append(f"wisync_server.manual_work 매뉴얼 {row['manual_id']}: 저장 번호가 0보다 작아요. ({row['revision']})")
    if has('wisync_server', 'approved_outlines', 'revision'):
        for row in db.execute('SELECT manual_id, revision FROM wisync_server.approved_outlines WHERE revision < 1 ORDER BY 1, 2'):
            result.append(f"wisync_server.approved_outlines 매뉴얼 {row['manual_id']}: 저장 번호가 1보다 작아요. ({row['revision']})")
        if has('wisync', 'approved_outlines', 'revision'):
            for row in db.execute('''SELECT manual_id, revision FROM wisync_server.approved_outlines
                                     JOIN wisync.approved_outlines USING (manual_id, revision) ORDER BY 1, 2'''):
                result.append(f"wisync_server.approved_outlines 매뉴얼 {row['manual_id']}, 저장 번호 {row['revision']}: wisync에 같은 번호가 이미 있어요.")
    if has('wisync_server', 'review_logs', 'action'):
        for row in db.execute('''SELECT review_log_id AS id, manual_id, action, revision, step FROM wisync_server.review_logs
                                 WHERE action <> ALL(%s) OR revision < 1 OR step < 1 ORDER BY review_log_id''', (list(ACTIONS),)):
            why = [f"동작 이름이 정해진 낱말이 아니에요. ('{row['action']}')"] if row['action'] not in ACTIONS else []
            why += [f"저장 번호가 1보다 작아요. ({row['revision']})"] if row['revision'] < 1 else []
            why += [f"단계 번호가 1보다 작아요. ({row['step']})"] if row['step'] is not None and row['step'] < 1 else []
            result.append(f"wisync_server.review_logs 기록 {row['id']} (매뉴얼 {row['manual_id']}): {' '.join(why)}")
    if has('wisync_server', 'generation_work', 'revision'):
        for row in db.execute('SELECT generation_id, revision FROM wisync_server.generation_work WHERE revision < 0 ORDER BY 1'):
            result.append(f"wisync_server.generation_work 생성 {row['generation_id']}: 저장 번호가 0보다 작아요. ({row['revision']})")
    if has('wisync_server', 'generation_work', 'scene_times'):
        for row in db.execute('''SELECT w.generation_id AS id, s.scene_no AS no, w.scene_times -> s.scene_no::text AS times
                                 FROM wisync_server.generation_work w JOIN wisync.contents c ON c.generation_id = w.generation_id
                                 JOIN wisync.video_scenes s ON s.content_id = c.content_id
                                 WHERE w.scene_times ? s.scene_no::text ORDER BY 1, 2'''):
            if why := bad_scene(row['times']):
                result.append(f"wisync_server.generation_work 생성 {row['id']}, 장면 {row['no']}: {why}. ({row['times']})")
    if has('wisync_server', 'video_views', 'watched_at'):
        for row in db.execute('''SELECT account_id, generation_id FROM wisync_server.video_views v WHERE NOT EXISTS (
                                     SELECT 1 FROM wisync.contents c JOIN wisync.content_videos USING (content_id)
                                     WHERE c.generation_id = v.generation_id) ORDER BY 1, 2'''):
            result.append(f"wisync_server.video_views 계정 {row['account_id']}, 생성 {row['generation_id']}: 영상이 없는 자료의 시청 기록이에요.")
    return result


def main():
    sys.path.append(str(ROOT))
    from database.db.directory.postgres import MIGRATIONS, DirectoryError, connect
    import psycopg
    if sys.argv[1:] not in (['before'], ['after']):
        sys.exit('사용법: python back-end/check_db.py before 또는 after')
    try:
        with connect(OWNER_URL) as db:
            db.read_only = True
            if sys.argv[1] == 'before':
                problems, good = old_values(db), '예전 값이 모두 새 규칙에 맞아요. 반영해도 돼요.'
            else:
                problems, good = [], '표, 칼럼, 권한이 모두 있어요. 서버를 켜도 돼요.'
                applied = {row['name'] for row in db.execute('SELECT name FROM wisync.schema_migrations')} \
                    if ('wisync', 'schema_migrations', 'name') in columns(db) else set()
                problems += [f'{path.name}을 적용하지 않았어요.' for path in sorted(MIGRATIONS.glob('*.sql')) if path.name not in applied]
                problems += not_ready(db, APP_ROLE)
    except (DirectoryError, psycopg.Error) as err:
        sys.exit(f'점검하지 못했어요. 접속 주소와 권한을 확인해 주세요.\n{err}')
    if problems:
        print(f'문제가 {len(problems)}개 있어요.')
        print(*(f'- {one}' for one in problems), sep='\n')
        sys.exit(1)
    print(good)


if __name__ == '__main__':
    main()

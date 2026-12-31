"""올리기 전에 PDF 앞쪽에서 매뉴얼 이름과 개정일을 찾는다. 저장하지 않는다.

이름과 개정일은 따로 판단한다. 근거가 분명한 것만 쓰고, 없거나 둘 이상이 엇갈리면 None과 까닭을 돌려준다(화면이 직접 입력을 받는다).
- 개정일: '개정일·개정일자·최종 개정일' 같은 표기 바로 옆(같은 줄, 표의 오른쪽 칸, 한 줄짜리 표의 아래 칸)의 날짜.
  그런 표기가 없으면 '개정번호 Rev.3'처럼 현재 판이 적혀 있고 개정 이력 표에 그 판의 행이 하나뿐일 때 그 행의 날짜.
  제정일·발행일·시행일·출력일·작성일 등은 쓰지 않고, 파일 속성(만든 날짜 등)도 보지 않는다.
- 이름: '문서명·지침서명·제목' 같은 표기 옆의 글. 없으면 1쪽에서 '…작업지침서'처럼 문서 종류로 끝나는 제목이 하나뿐일 때 그 줄.
  파일명·회사명·공정명·'작업지침서'만 있는 머리말은 이름으로 쓰지 않는다. 원문 글자는 띄어쓰기만 하나로 줄이고 그대로 둔다.
"""
import datetime
import logging
import re

import pdf

PAGES = 3  # 표지, 머리글, 개정 이력은 대개 앞 세 쪽 안에 있다
SCAN_PAGES = 2  # 그림으로 읽는 것은 한 쪽에 10초 넘게 걸려서 앞 두 쪽만
NAME_MAX = 120  # 서버가 받는 매뉴얼 이름 길이

SPACE = r'[\s\u3000]*'
# 날짜 모양. 2026-01-05, 2026.1.5, 2026. 1. 5., 2026/01/05, 2026년 1월 5일
DATE = re.compile(r'(?<!\d)((?:19|20)\d{2})\s*(?:[-./]|년)\s*(\d{1,2})\s*(?:[-./]|월)\s*(\d{1,2})(?:\s*일|\s*\.)?(?!\d)')
REVISION = re.compile(r'(?:최종' + SPACE + r')?개' + SPACE + '정' + SPACE + r'(?:일' + SPACE + r'자|일|날' + SPACE + r'짜|년' + SPACE + r'월' + SPACE + r'일)'
                      r'|revision\s*date|rev\.?\s*date|date\s+of\s+revision|revised\s*(?:on|date)?', re.I)
# 다른 날짜 표기. 개정일과 같은 칸에 있으면 그 표기 뒤의 날짜는 개정일이 아니다
OTHER_DATE = re.compile('(?:제' + SPACE + '정|발' + SPACE + '행|시' + SPACE + '행|출' + SPACE + '력|작' + SPACE + '성|승' + SPACE + '인|검' + SPACE + '토|인' + SPACE + '쇄|등' + SPACE + '록|배' + SPACE + '포)'
                        + SPACE + r'(?:일' + SPACE + r'자|일|날' + SPACE + r'짜)|issue[d]?\s*date|effective\s*date|print(?:ed)?\s*(?:date|on)|created|approved', re.I)
# 개정 이력 표의 칸 이름
HISTORY_REV = re.compile(r'^(?:개' + SPACE + '정' + SPACE + r'(?:번' + SPACE + r'호|차' + SPACE + r'수|판)|판|rev(?:ision)?\.?\s*(?:no\.?)?|버' + SPACE + r'전)$', re.I)
HISTORY_DATE = re.compile(r'^(?:(?:개' + SPACE + '정' + SPACE + r')?(?:일' + SPACE + r'자|일|날' + SPACE + r'짜|년' + SPACE + r'월' + SPACE + r'일)|date)$', re.I)
CURRENT_REV = re.compile(r'(?:개' + SPACE + '정' + SPACE + r'(?:번' + SPACE + r'호|차' + SPACE + r'수)|rev(?:ision)?\.?\s*no\.?)\s*[:：]?\s*(\S+)', re.I)

NAME_LABEL = re.compile(r'^(?:문' + SPACE + r'서' + SPACE + r'(?:명|이름|제목)|(?:작업' + SPACE + r')?(?:지' + SPACE + r'침' + SPACE + r'서|표' + SPACE + r'준' + SPACE + r'서|매' + SPACE + r'뉴' + SPACE + r'얼)'
                        + SPACE + r'(?:명|이름|제목)|제' + SPACE + r'목|표' + SPACE + r'제|document\s*(?:title|name)|title)$', re.I)
# 문서 종류로 끝나는 표지 제목. '작업지침서'만 있으면 범용 머리말이라 쓰지 않는다
KIND = re.compile(r'(?:작업' + SPACE + r')?(?:지' + SPACE + r'침' + SPACE + r'서|표' + SPACE + r'준' + SPACE + r'서|절' + SPACE + r'차' + SPACE + r'서|기' + SPACE + r'준' + SPACE + r'서|설' + SPACE + r'명' + SPACE + r'서|매' + SPACE + r'뉴' + SPACE + r'얼|instruction|manual|procedure|sop)$', re.I)
COMPANY = re.compile(r'주식회사|\(주\)|㈜|co\.?,?\s*ltd|inc\.?$|corp', re.I)
NOT_NAME = re.compile(r'[:：]|' + DATE.pattern + r'|^\d+$|쪽|page', re.I)


LABELS = re.compile(r'^(?:문서' + SPACE + r'번호|공정' + SPACE + r'명?|부' + SPACE + r'서|작' + SPACE + r'성' + SPACE + r'자|검' + SPACE + r'토' + SPACE + r'자|승' + SPACE + r'인' + SPACE + r'자|쪽|페이지|page|내' + SPACE + r'용|비' + SPACE + r'고)$', re.I)


def is_label(text):
    label = label_of(text)
    return bool(label) and any(one.fullmatch(label) for one in (REVISION, OTHER_DATE, NAME_LABEL, HISTORY_REV, HISTORY_DATE, LABELS))


def name_label(text):
    """줄 앞의 문서명 표기('문서명', '문서 제목' 등)와 뒤따르는 띄어쓰기. 없으면 빈 글자."""
    words = text.split(' ')
    for count in range(min(3, len(words) - 1), 0, -1):
        if NAME_LABEL.match(label_of(' '.join(words[:count]))):
            return ' '.join(words[:count]) + ' '
    return ''


def tidy(text):
    return ' '.join(str(text or '').split())


def label_of(text):
    """'개정일 :' 같은 칸 글에서 표기만 남긴다."""
    return tidy(re.sub(r'[\s:：.\-·]+$', '', tidy(text)))


def a_date(text, latest):
    """글 안의 날짜들 [(ISO 날짜 또는 None(달력에 없는 날짜), 원문)]. latest보다 늦은 날짜도 None."""
    found = []
    for match in DATE.finditer(text):
        year, month, day = map(int, match.groups())
        try:
            day = datetime.date(year, month, day)
        except ValueError:
            found.append((None, match.group(0)))
            continue
        found.append((day.isoformat() if day <= latest else None, match.group(0)))
    return found


def after_label(text, latest):
    """한 칸이나 한 줄 안에서 개정일 표기 바로 뒤의 날짜들. 다른 날짜 표기가 나오면 거기서 끊는다."""
    found = []
    for match in REVISION.finditer(text):
        rest = text[match.end():]
        if stop := OTHER_DATE.search(rest):
            rest = rest[:stop.start()]
        if more := REVISION.search(rest):
            rest = rest[:more.start()]
        found += a_date(rest, latest)
    return found


def tables_of(page):
    return [[[tidy(cell) for cell in row] for row in table] for table in page.get('tables', [])]


class Finder:
    def __init__(self, latest):
        self.latest = latest
        self.dates = {}  # 개정일 표기 옆에서 찾은 날짜: 처음 찾은 곳
        self.bad = []  # 표기 옆에 있지만 달력에 없거나 너무 먼 날짜
        self.names = {}
        self.cover = {}  # 1쪽의 표지 제목 후보
        self.revs = set()  # 머리글에 적힌 현재 판
        self.history = []  # (판, 날짜, 곳)

    def add_dates(self, found, where):
        for value, raw in found:
            if value:
                self.dates.setdefault(value, where)
            else:
                self.bad.append(raw)

    def add_name(self, text, where):
        text = tidy(text)
        if text and len(text) <= NAME_MAX and not NOT_NAME.search(text) and not COMPANY.search(text) and not KIND.fullmatch(text):
            self.names.setdefault(text, where)

    def line(self, text, where):
        self.add_dates(after_label(text, self.latest), where)
        if match := re.match(r'^(.{1,20}?)\s*[:：]\s*(.+)$', text):
            if NAME_LABEL.match(label_of(match.group(1))):
                self.add_name(match.group(2), where)
        elif label := name_label(text):  # '문서명 판넬 조립 지침서'처럼 표기와 값이 띄어쓰기로만 나뉜 줄(그림에서 읽은 표에 흔하다)
            self.add_name(text[len(label):], where)
        for match in CURRENT_REV.finditer(text):
            self.revs.add(rev_key(match.group(1)))

    def table(self, table, where):
        for r, row in enumerate(table):
            for c, cell in enumerate(row):
                if not cell:
                    continue
                self.line(cell, where)
                label = label_of(cell)
                right = next((one for one in row[c + 1:] if one), '')
                if is_label(right):  # 머리 칸만 늘어선 행이다. 값은 아래 칸에 있다
                    right = ''
                below = [other[c] for other in table[r + 1:] if c < len(other) and other[c]]
                if REVISION.fullmatch(label):
                    if right:
                        self.add_dates(a_date(right, self.latest), where)
                    elif len(below) == 1:  # 한 줄짜리 표의 머리 칸. 여러 줄이면 개정 이력 표다
                        self.add_dates(a_date(below[0], self.latest), where)
                if NAME_LABEL.match(label):
                    if right:
                        self.add_name(right, where)
                    elif len(below) == 1:
                        self.add_name(below[0], where)
                if HISTORY_REV.match(label) and right and not a_date(right, self.latest) and not HISTORY_DATE.match(label_of(right)) and not REVISION.search(right):
                    self.revs.add(rev_key(right))
        self.history_table(table, where)

    def history_table(self, table, where):
        """머리 행에 판과 날짜 칸이 있는 표. 행이 둘 이상이어야 이력으로 본다."""
        for r, head in enumerate(table):
            labels = [label_of(cell) for cell in head]
            rev = next((c for c, label in enumerate(labels) if HISTORY_REV.match(label)), None)
            day = next((c for c, label in enumerate(labels) if HISTORY_DATE.match(label) or REVISION.fullmatch(label)), None)
            if rev is None or day is None:
                continue
            body = [row for row in table[r + 1:] if max(rev, day) < len(row) and row[rev]]
            if len(body) < 2:
                return
            for row in body:
                dates = a_date(row[day], self.latest)
                if len(dates) == 1 and dates[0][0]:
                    self.history.append((rev_key(row[rev]), dates[0][0], where))
            return

    def cover_title(self, lines, where):
        for text in lines[:15]:
            text = tidy(text)
            if KIND.search(text) and not KIND.fullmatch(text) and not name_label(text):
                self.add_cover(text, where)

    def add_cover(self, text, where):
        if len(text) <= NAME_MAX and not NOT_NAME.search(text) and not COMPANY.search(text):
            self.cover.setdefault(text, where)

    def result(self):
        out = {}
        if len(self.dates) == 1:
            value, where = next(iter(self.dates.items()))
            out['date'] = {'value': value, 'where': where, 'how': '개정일 표기'}
        elif len(self.dates) > 1:
            out['date_note'] = '개정일로 적힌 날짜가 여러 개예요(' + ', '.join(self.dates) + '). 맞는 날짜를 골라 입력해 주세요.'
        elif self.bad:
            out['date_note'] = f"개정일 칸의 '{self.bad[0]}'은(는) 달력에 없거나 너무 먼 날짜예요. 직접 입력해 주세요."
        else:
            matched = {(day, where) for rev, day, where in self.history if rev in self.revs}
            days = {day for day, _ in matched}
            if len(days) == 1:
                day, where = sorted(matched)[0]
                out['date'] = {'value': day, 'where': where, 'how': '개정 이력의 현재 판'}
            elif len(days) > 1:
                out['date_note'] = '개정 이력에서 현재 판의 날짜가 여러 개예요. 직접 입력해 주세요.'
            else:
                out['date_note'] = 'PDF에서 개정일을 찾지 못했어요. 직접 입력해 주세요.'
        if len(self.names) == 1:
            value, where = next(iter(self.names.items()))
            out['name'] = {'value': value, 'where': where, 'how': '문서명 표기'}
        elif len(self.names) > 1:
            out['name_note'] = '문서명이 여러 가지로 적혀 있어요. 맞는 이름을 입력해 주세요.'
        elif len(self.cover) == 1:
            value, where = next(iter(self.cover.items()))
            out['name'] = {'value': value, 'where': where, 'how': '표지 제목'}
        elif self.cover:
            out['name_note'] = '제목으로 보이는 글이 여러 개예요. 맞는 이름을 입력해 주세요.'
        else:
            out['name_note'] = 'PDF에서 매뉴얼 이름을 찾지 못했어요. 직접 입력해 주세요.'
        return out


def rev_key(text):
    """'Rev.3', 'REV 03', '3' → '3'. 비교할 때만 쓴다."""
    text = tidy(text).lower()
    text = re.sub(r'^(?:rev(?:ision)?\.?\s*(?:no\.?)?|개정\s*번호|판)\s*[:：]?\s*', '', text)
    return text.lstrip('0') or text


def find(pages, latest=None):
    """pages: [{page, lines, tables, scanned(그림에서 읽은 줄, 없으면 None)}]. {'name'|'name_note', 'date'|'date_note'}."""
    if latest is None:
        today = datetime.date.today()
        try:
            latest = today.replace(year=today.year + 1)  # 1년 뒤 같은 날짜까지. 서버의 manuals.upload와 같다
        except ValueError:
            latest = today.replace(year=today.year + 1, day=28)
    finder = Finder(latest)
    for page in pages:
        where = f"PDF {page['page']}쪽"
        for table in tables_of(page):
            finder.table(table, f'{where} 표')
        for text in page.get('lines', []):
            finder.line(tidy(text), where)
        scanned = page.get('scanned') or []
        if scanned:
            # 그림에서 읽은 줄. '|'로 나뉜 줄은 표의 행으로 본다
            rows = [[tidy(cell) for cell in text.strip('|').split('|')] for text in scanned if '|' in text]
            if rows:
                finder.table(rows, f'{where} 그림')
            for text in scanned:
                finder.line(tidy(text), f'{where} 그림')
        if page['page'] == 1:
            finder.cover_title(page.get('lines', []) + scanned, where)
    return finder.result()


def read(source, can_read_images, read_image, image_errors):
    """PDF 앞쪽을 읽어 find의 답을 돌려준다. 스캔한 쪽은 read_image(source, 쪽 번호, 이미 꺼낸 글)로 읽는다(manuals.read_text와 같은 길)."""
    pdf.page_count(source)  # 열 수 없으면 pdf.UnreadablePdf
    pages = []
    try:
        reader = pdf.read_pages(source)
        try:
            for page in reader:
                pages.append(page)
                if len(pages) >= PAGES:
                    break
        finally:
            reader.close()
    except Exception:
        logging.exception('올리기 전 PDF를 읽지 못함')
        return {'name_note': 'PDF에서 이름을 읽지 못했어요. 직접 입력해 주세요.', 'date_note': 'PDF에서 개정일을 읽지 못했어요. 직접 입력해 주세요.'}
    pdf.mark_scans(pages)
    unread = False
    for page in [page for page in pages if page['scan']][:SCAN_PAGES]:
        if not can_read_images():
            unread = True
            break
        text = '\n'.join(section['text'] for section in pdf.sections(page))
        try:
            page['scanned'] = [' '.join(line.split()) for line in read_image(source, page['page'], text)]
        except image_errors:
            unread = True
    found = find(pages)
    if unread:  # 스캔한 쪽을 읽지 못해 못 찾았을 수 있다
        for key in ('name', 'date'):
            if key + '_note' in found:
                found[key + '_note'] += ' (스캔한 쪽은 지금 AI로 읽지 못했어요.)'
    return found

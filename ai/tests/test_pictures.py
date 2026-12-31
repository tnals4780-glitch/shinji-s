"""원문의 그림을 맞는 단계에 붙이는지의 시험. DB와 모델 없이 돈다. 실행: python -m unittest discover -s tests -p test_pictures.py

그림마다 색을 달리 칠하고, 영상에 넣을 그림을 실제로 그려 그 색으로 어느 그림인지 알아본다."""
import unittest
from unittest import mock

import pypdfium2
from PIL import Image, ImageDraw

from ai import connect, pictures
from pdf_maker import placed_pdf

COLORS = {"파랑": (20, 60, 200), "초록": (0, 140, 60), "노랑": (225, 190, 0), "보라": (130, 0, 150), "갈색": (120, 70, 20), "하늘": (90, 190, 230)}
BLUE, GREEN, YELLOW, PURPLE, BROWN, SKY = COLORS


def step(no, *quote, page=1, seen=False):
    """quote의 첫 줄이 제목이다. seen이면 스캔한 쪽을 눈으로 읽은 단계다."""
    return {"no": no, "title": quote[0].split(" | ")[-1], "quote": "\n".join(quote), "locator": f"PDF {page}쪽{' 이미지 판독' if seen else ''}"}


def photo(color, x0, top, x1, bottom):
    return "그림", x0, top, x1, bottom, Image.new("RGB", (60, 45), COLORS[color])


def text(x, top, *lines):
    return [("글", x, top + 14 * at, line) for at, line in enumerate(lines)]


def table(top, widths, *rows, high=90):
    """칸마다 테두리가 있는 표. 칸에는 글이나 색을 적는다. 색이면 칸보다 조금 작은 그림이다."""
    items = []
    for at, row in enumerate(rows):
        x, y = 40, top + at * high
        for width, value in zip(widths, row):
            items.append(("칸", x, y, x + width, y + high))
            if value in COLORS:
                items.append(photo(value, x + 3, y + 3, x + width - 3, y + high - 3))
            elif value:
                items += text(x + 4, y + 6, value)
            x += width
    return items


def shown(pdf, steps, left_out=()):
    """{단계 번호: 그 단계에 보여 줄 그림의 색들}"""
    def color(picture):
        r, g, b = pictures.draw(pdf, picture, 40, 30).getpixel((13, 11))
        return min(COLORS, key=lambda name: sum(abs(x - y) for x, y in zip((r, g, b), COLORS[name])))

    return {no: [color(one) for one in some] for no, some in pictures.find(pdf, steps, left_out).items()}


class CutTest(unittest.TestCase):
    """그림마다 자르는 자리."""

    def boxes(self, *page):
        return [[round(side) for side in one.box] for one in pictures.find(placed_pdf([*text(50, 60, "1. 커버를 연다."), *page]), [step(1, "1. 커버를 연다.")])[1]]

    def assertNear(self, box, want):
        for side, place in zip(box, want, strict=True):
            self.assertAlmostEqual(side, place, delta=4)

    def test_marks_and_names_around_the_picture_come_along(self):
        page = [("칸", 40, 60, 320, 420), ("칸", 320, 60, 500, 420), *text(50, 70, "1. 커버를 연다."), photo(BLUE, 140, 150, 280, 270),
                ("동그라미", 250, 240, 318, 300), ("선", 80, 200, 160, 210), *text(60, 194, "CN1"), ("선", 200, 130, 200, 200),
                *text(150, 303, "손잡이를 두 손으로 잡고 천천히 당겨서 연다."), *text(322, 262, "니퍼")]  # 이름이 아닌 긴 글과 옆 칸의 글
        pdf = placed_pdf(page)
        [one] = pictures.find(pdf, [step(1, "1. 커버를 연다.")])[1]
        self.assertNear(one.box, (60, 130, 318, 300))  # 왼쪽은 이름, 위는 선, 오른쪽과 아래는 동그라미까지
        image = pictures.draw(pdf, one, 516, 340)
        red = [(x, y) for x in range(516) for y in range(340) if (dot := image.getpixel((x, y)))[0] > 200 and dot[1] < 90 and dot[2] < 90]
        self.assertLess(min(red)[0], 60)
        self.assertGreater(max(red)[0], 490)
        self.assertGreater(max(y for _, y in red), 320)

    def test_the_picture_alone_when_nothing_is_drawn_on_it(self):
        under = [("칸", 200, 120, 300, 160)]  # 그림 밑에 깔린 상자
        rows = table(100, (200, 200), ("1. 커버를 연다.", ""), ("2. 필터를 뺀다.", ""), high=150)
        lines = [("선", 40, 100, 440, 100), ("선", 240, 100, 240, 400), ("동그라미", 60, 130, 120, 180)]
        page = [*under, photo(BLUE, 243, 103, 437, 247), photo(GREEN, 232, 253, 437, 397), *rows, *lines]  # 두 번째 그림은 옆 칸으로 조금 넘어갔다
        found = pictures.find(placed_pdf(page), [step(1, "1. 커버를 연다."), step(2, "2. 필터를 뺀다.")])
        self.assertEqual([[[round(side) for side in one.box] for one in found[no]] for no in (1, 2)], [[[243, 103, 437, 247]], [[232, 253, 437, 397]]])

    def test_pieces_of_one_picture_are_joined(self):
        strips = [photo(BLUE, 100, 200 + 30 * at, 300, 230 + 30 * at) for at in range(4)]
        self.assertEqual(self.boxes(*strips), [[100, 200, 300, 320]])
        self.assertNear(*self.boxes(*strips, ("동그라미", 280, 210, 340, 250), photo(GREEN, 110, 290, 160, 340)), (100, 200, 340, 340))  # 표시한 뒤에 겹쳐 놓은 작은 그림
        self.assertNear(*self.boxes(photo(BLUE, 60, 200, 200, 320), photo(GREEN, 300, 200, 440, 320), ("선", 150, 250, 350, 262)), (60, 200, 440, 320))  # 선으로 이은 두 그림
        self.assertEqual(self.boxes(photo(BLUE, 100, 200, 300, 320), photo(GREEN, 295, 200, 495, 320)), [[100, 200, 300, 320], [295, 200, 495, 320]])  # 살짝 닿은 두 그림

    def test_trimmed_and_grouped_pictures(self):
        trimmed = (*photo(BLUE, 100, 200, 300, 350), (180, 210, 295, 320)), *text(110, 240, "공구: 니퍼")  # 잘라서 보이지 않는 곳에 글이 있다
        first, second = self.boxes(*trimmed, ("묶음", 0.5, [photo(GREEN, 200, 800, 600, 1100), ("동그라미", 500, 1000, 700, 1160)]))
        self.assertNear(first, (180, 210, 295, 320))
        self.assertNear(second, (100, 400, 350, 580))

    def test_logos_blanks_and_backgrounds_are_not_pictures(self):
        white = ("그림", 300, 300, 500, 450, Image.new("RGB", (9, 9), "white"))
        pages = [[("그림", 0, 0, 595, 842, Image.new("RGB", (9, 9), (240, 246, 255))), photo(SKY, 40, 20, 130, 60), photo(GREEN, 400, 20, 560, 100), white,
                  *text(50, 150, f"{no}. {name}"), photo(color, 50, 180, 250, 330)] for no, name, color in ((1, "커버를 연다.", BLUE), (2, "필터를 뺀다.", PURPLE))]
        pages[0].append(photo(BROWN, 300, 200, 360, 260))  # 한 쪽에만 있는 도장
        self.assertEqual(shown(placed_pdf(*pages), [step(1, "1. 커버를 연다."), step(2, "2. 필터를 뺀다.", page=2)]), {1: [BLUE], 2: [PURPLE]})

    def test_pictures_as_thin_as_a_line(self):
        self.assertEqual(self.boxes(photo(BLUE, 100, 200, 300, 350), photo(GREEN, 40, 190, 500, 190.2), photo(GREEN, 60, 200, 60.3, 600)), [[100, 200, 300, 350]])
        page = pypdfium2.PdfDocument.new().new_page(3000, 4000)
        self.assertEqual({pictures.visible(page, (x + 0.5, 20, x + 6, 3900)) for x in range(9)}, {None})  # 큰 쪽의 가늘고 긴 그림도 오류 없이 본다

    def test_the_same_picture_on_a_few_pages_is_not_a_logo(self):
        steps = [step(no, f"{no}. {name}", page=no) for no, name in enumerate((*MatchTest.NAMES, "바닥을 닦는다."), 1)]
        pages = [[*([photo(GREEN, 50, 60, 210, 160)] if no < 3 else []), *text(50, 170, one["quote"])] for no, one in enumerate(steps, 1)]
        self.assertEqual(shown(placed_pdf(*pages), steps), {1: [GREEN], 2: [GREEN], 3: [], 4: [], 5: []})

    def test_a_big_picture_is_not_a_scanned_page(self):
        self.assertEqual(self.boxes(photo(BLUE, 40, 120, 560, 560)), [[40, 120, 560, 560]])

    def test_turned_and_trimmed_pages(self):
        page, steps = [*text(100, 200, "1. 커버를 연다."), photo(BLUE, 100, 230, 300, 380), photo(GREEN, 100, 420, 300, 570)], [step(1, "1. 커버를 연다.")]
        for how in ({"rotate": 90}, {"rotate": 180}, {"rotate": 270}, {"crop": (60, 150, 400, 700)}, {"rotate": 90, "crop": (60, 150, 400, 700)}):
            with self.subTest(how):
                self.assertEqual(sorted(shown(placed_pdf(page, **how), steps)[1]), sorted([BLUE, GREEN]))

    def test_a_page_that_cannot_be_read_has_no_pictures(self):
        with self.assertLogs(level="ERROR"):
            self.assertEqual(pictures.find(b"", [step(1, "1. 커버를 연다.")]), {1: []})
        self.assertEqual(pictures.find(placed_pdf([*text(50, 150, "1. 커버를 연다.")]), [step(1, "1. 커버를 연다."), step(2, "2. 없는 쪽", page=9)]), {1: [], 2: []})


class MatchTest(unittest.TestCase):
    """그림마다 어느 단계의 것인가."""
    NAMES = ("커버를 연다.", "필터를 뺀다.", "새 필터를 끼운다.", "커버를 닫는다.")
    STEPS = [step(no, f"{no}. {name}") for no, name in enumerate(NAMES, 1)]

    def assertShown(self, want, *pages, steps=None, left_out=()):
        self.assertEqual(shown(placed_pdf(*pages), steps or self.STEPS[:len(want)], left_out), want)

    def paged(self, *numbers):
        """차례대로 그 쪽에 있는 단계들."""
        return [step(no, one["quote"], page=page) for no, (one, page) in enumerate(zip(self.STEPS, numbers), 1)]

    # ---- 표 ----
    def test_rows_of_a_table(self):
        rows = [("1", "커버를 연다.", BLUE, "니퍼"), ("2", "필터를 뺀다.", "", "장갑"), ("3", "새 필터를 끼운다.", GREEN, "니퍼")]
        steps = [step(no, " | ".join((str(no), name, tool))) for no, (_, name, _, tool) in enumerate(rows, 1)]
        self.assertShown({1: [BLUE], 2: [], 3: [GREEN]}, table(100, (30, 180, 70, 100), *rows, high=60), steps=steps)  # 칸이 작아 그림도 도장만 하다

    def test_steps_side_by_side(self):
        for order in ((0, 1, 2), (1, 0, 2)):  # 그림이 글의 아래나 위에 있다
            rows = [("작업", *self.NAMES[:3]), ("사진", BLUE, "", GREEN), ("공구", "니퍼", "니퍼", "장갑")]
            steps = [step(no, name, "니퍼" if no < 3 else "장갑") for no, name in enumerate(self.NAMES[:3], 1)]
            with self.subTest(order):
                self.assertShown({1: [BLUE], 2: [], 3: [GREEN]}, table(100, (60, 140, 140, 140), *(rows[at] for at in order)), steps=steps)

    def test_cells_that_hold_both_text_and_pictures(self):
        cards = [("칸", 40, 80, 290, 300), *text(50, 90, "1. 커버를 연다."), photo(BLUE, 60, 110, 270, 280), ("칸", 300, 80, 550, 300), *text(310, 90, "2. 필터를 뺀다."), photo(GREEN, 320, 110, 530, 280)]
        self.assertShown({1: [BLUE], 2: [GREEN]}, cards)
        frame = [("칸", 40, 60, 560, 500), *text(50, 100, "1. 커버를 연다."), photo(BLUE, 300, 70, 500, 190), *text(50, 280, "2. 필터를 뺀다."), photo(GREEN, 300, 250, 500, 370)]
        self.assertShown({1: [BLUE], 2: [GREEN]}, frame)
        self.assertShown({1: [BLUE], 2: [GREEN], 3: [YELLOW]}, [*frame, ("칸", 40, 520, 560, 700), *text(50, 530, "3. 새 필터를 끼운다."), photo(YELLOW, 50, 550, 250, 690)])

    def test_one_picture_for_several_steps(self):
        both = [step(no, f"{no} | {name}") for no, name in enumerate(self.NAMES[:2], 1)]
        merged = [*table(100, (30, 180), ("1", self.NAMES[0]), ("2", self.NAMES[1])), ("칸", 250, 100, 450, 280), photo(BLUE, 260, 120, 440, 260)]  # 줄을 합친 칸
        self.assertShown({1: [BLUE], 2: [BLUE]}, merged, steps=both)
        self.assertShown({1: [BLUE], 2: [BLUE]}, [*merged, ("칸", 260, 120, 440, 260)], steps=both)  # 그림에 테두리를 둘렀다
        above = [("칸", 40, 80, 500, 260), photo(BLUE, 60, 90, 240, 250), photo(GREEN, 260, 90, 440, 250), *table(260, (30, 430), ("1", self.NAMES[0]), ("2", self.NAMES[1]), high=40)]
        self.assertShown({1: [BLUE, GREEN], 2: [BLUE, GREEN]}, above, steps=both)
        pages = [[("칸", 40, 80, 500, 260), photo(color, 60, 90, 240, 250), *table(260, (30, 430), *((str(no), self.NAMES[no - 1]) for no in some), high=40)] for color, some in ((BLUE, (1, 2)), (YELLOW, (3, 4)))]
        self.assertShown({1: [BLUE], 2: [BLUE], 3: [YELLOW], 4: [YELLOW]}, *pages, steps=[step(no, f"{no} | {name}", page=1 + no // 3) for no, name in enumerate(self.NAMES, 1)])
        below = [("칸", 40, 80, 500, 160), *text(50, 90, "1. 커버를 연다.", "2. 필터를 뺀다."), ("칸", 40, 160, 500, 340), photo(BLUE, 60, 170, 240, 330)]
        self.assertShown({1: [BLUE], 2: [BLUE]}, below)

    def test_every_cell_of_a_page_for_one_step(self):
        pages = [table(80, (300,), ("1. 커버를 연다.",), (BLUE,), ("주의: 손이 끼이지 않게 한다.",), (GREEN,)), table(80, (300,), (YELLOW,), ("2. 필터를 뺀다.",), (PURPLE,)),
                 [*text(50, 80, "3. 새 필터를 끼운다."), photo(SKY, 50, 100, 250, 220), *text(50, 250, "4. 커버를 닫는다."), photo(BROWN, 50, 270, 250, 390)]]
        self.assertShown({1: [BLUE, GREEN], 2: [YELLOW, PURPLE], 3: [SKY], 4: [BROWN]}, *pages, steps=[step(1, "1. 커버를 연다.", "주의: 손이 끼이지 않게 한다."), *self.paged(1, 2, 3, 3)[1:]])

    def test_rows_torn_across_two_pages(self):
        """글은 앞쪽에 남고 그림만 다음 쪽 맨 위로 넘어갔다."""
        wide, texts = (30, 180, 140), [("1", self.NAMES[0]), ("2", self.NAMES[1]), ("3", self.NAMES[2]), ("4", self.NAMES[3])]
        rows = [(*texts[0], BLUE), (*texts[1], GREEN), (*texts[2], "")], [("", "", YELLOW), (*texts[3], PURPLE)]
        steps = [step(no, " | ".join(texts[no - 1]), page=1 + no // 4) for no in range(1, 5)]
        self.assertShown({1: [BLUE], 2: [GREEN], 3: [YELLOW], 4: [PURPLE]}, table(500, wide, *rows[0]), table(60, wide, *rows[1]), steps=steps)
        bands = [(self.STEPS[0]["quote"],), (BLUE,), (self.STEPS[1]["quote"],), (GREEN,), (self.STEPS[2]["quote"],)], [(YELLOW,), (self.STEPS[3]["quote"],), (PURPLE,)]
        self.assertShown({1: [BLUE], 2: [GREEN], 3: [YELLOW], 4: [PURPLE]}, table(300, (300,), *bands[0]), table(60, (300,), *bands[1]), steps=self.paged(1, 1, 1, 2))

    def test_the_same_words_and_short_numbers(self):
        def rows(*some, numbers):
            page = table(80, (30, 180, 140), *((str(no), name, color) for (no, name), color in zip(some, (BLUE, GREEN, YELLOW, PURPLE))))
            return page, [step(at, f"{no} | {name}" if numbers else name) for at, (no, name) in enumerate(some, 1)]

        for numbers, some in ((True, ((12, "커버를 조립한다."), (13, "볼트를 체결한다."), (14, "볼트를 12 N·m로 조인다."), (15, "볼트를 체결한다."))),
                              (False, ((1, "커버를 연다."), (2, "나사 4개를 푼다."), (3, "필터를 뺀다."), (4, "커버를 닫는다.")))):  # 4는 "나사 4개"가 아니다
            page, steps = rows(*some, numbers=numbers)
            with self.subTest(numbers=numbers):
                self.assertShown({1: [BLUE], 2: [GREEN], 3: [YELLOW], 4: [PURPLE]}, page, steps=steps)
        page, steps = rows((1, "커버 조립"), (2, "볼트 체결"), (3, "덮개 조립"), (4, "볼트 체결"), numbers=False)
        self.assertShown({1: [BLUE], 2: [GREEN, PURPLE], 3: [YELLOW], 4: [GREEN, PURPLE]}, page, steps=steps)  # 글로는 가릴 수 없으면 모두 보여 준다

    def test_words_on_a_picture_do_not_give_it_to_another_step(self):
        steps = [step(1, "1. 커버를 연다."), step(2, "2. 커버 고정 나사를 푼다.")]
        self.assertShown({1: [BLUE], 2: [GREEN]}, [*table(100, (200, 200), (steps[0]["title"], BLUE), (steps[1]["title"], GREEN)), *text(270, 140, "커버 고정 나사")], steps=steps)

    # ---- 위아래로 이어지는 글과 그림 ----
    def test_pictures_below_their_text(self):
        page = [*text(50, 80, "1. 커버를 연다."), photo(BLUE, 50, 100, 250, 220), *text(50, 250, "2. 필터를 뺀다."), *text(50, 280, "3. 새 필터를 끼운다."),
                photo(YELLOW, 260, 300, 460, 420), photo(GREEN, 50, 300, 250, 420), *text(50, 450, "4. 커버를 닫는다.")]
        self.assertShown({1: [BLUE], 2: [], 3: [GREEN, YELLOW], 4: []}, page)

    def test_pictures_above_their_text(self):
        page = [photo(BLUE, 50, 80, 250, 200), *text(50, 206, "1. 커버를 연다."), photo(GREEN, 50, 240, 250, 360), *text(50, 366, "2. 필터를 뺀다.")]
        self.assertShown({1: [BLUE], 2: [GREEN]}, page)
        pages = [[photo(BLUE, 50, 80, 250, 200), *text(50, 206, "1. 커버를 연다."), photo(GREEN, 50, 600, 250, 720)], [*text(50, 80, "2. 필터를 뺀다."), photo(YELLOW, 50, 120, 250, 240), *text(50, 246, "3. 새 필터를 끼운다.")]]
        self.assertShown({1: [BLUE], 2: [GREEN], 3: [YELLOW]}, *pages, steps=self.paged(1, 2, 2))  # 그림과 그 글 사이에서 쪽이 나뉘었다

    def test_long_sentences_and_pictures_in_the_middle(self):
        steps = [self.STEPS[0], step(2, "2. 필터를 빼고 먼지가 떨어지지 않게 봉투에 담은 다음 새 필터를 꺼내 놓는다."), self.STEPS[2]]
        page = [*text(50, 80, steps[0]["quote"]), photo(BLUE, 220, 100, 380, 200), *text(50, 230, steps[1]["quote"]), photo(GREEN, 220, 250, 380, 350), *text(50, 380, steps[2]["quote"]), photo(YELLOW, 400, 400, 540, 500)]
        self.assertShown({1: [BLUE], 2: [GREEN], 3: [YELLOW]}, page, steps=steps)

    def test_two_columns(self):
        page = [photo(BLUE, 45, 75, 229, 167), *text(40, 173, "1. 커버를 연다."), photo(GREEN, 45, 221, 270, 302), *text(40, 308, "2. 필터를 뺀다."),
                photo(YELLOW, 315, 75, 521, 182), *text(310, 188, "3. 새 필터를 끼운다."), photo(PURPLE, 315, 230, 526, 324), *text(310, 330, "4. 커버를 닫는다.")]
        self.assertShown({1: [BLUE], 2: [GREEN], 3: [YELLOW], 4: [PURPLE]}, page)
        page = [*text(40, 40, "1. 커버를 연다."), photo(BLUE, 45, 60, 229, 120), *text(40, 126, "2. 필터를 뺀다."), photo(GREEN, 45, 200, 270, 260), *text(40, 266, "3. 새 필터를 끼운다."),
                photo(PURPLE, 315, 150, 526, 420), *text(310, 426, "4. 커버를 닫는다.")]  # 오른쪽 단의 큰 그림과 높이가 겹친다
        self.assertShown({1: [], 2: [BLUE], 3: [GREEN], 4: [PURPLE]}, page)

    def test_how_text_and_pictures_take_turns(self):
        def turns(*kinds, gaps, no=0):
            """1번 작업부터 차례로 글과 그림을 놓는다. gaps는 글과 그 아래 그림, 그림과 그 아래 글의 사이다."""
            page, y, last = [], 60, None
            for kind in kinds:
                y += gaps[last != "글"] if last and (kind == "글") != (last == "글") else 0
                if kind == "글":
                    page += text(50, y, self.STEPS[no]["quote"])
                    no += 1
                else:
                    page.append(photo(kind, 50, y, 210, y + 100))
                y, last = y + (10 if kind == "글" else 100), kind
            return page

        for name, want, page in (
                ("글로 시작해 그림으로 끝나면 아래 글에 더 가까워도 글이 먼저다", {1: [BLUE], 2: [GREEN], 3: [YELLOW]}, turns("글", BLUE, "글", GREEN, "글", YELLOW, gaps=(30, 4))),
                ("그림으로 시작해 그림으로 끝나면 가까운 글을 따른다", {1: [SKY, BLUE], 2: [GREEN], 3: [YELLOW]}, turns(SKY, "글", BLUE, "글", GREEN, "글", YELLOW, gaps=(4, 30))),
                ("글로 시작해 글로 끝나도 가까운 글을 따른다", {1: [], 2: [BLUE], 3: [GREEN]}, turns("글", BLUE, "글", GREEN, "글", gaps=(30, 4))),
                ("사이가 같으면 그림으로 시작해 글로 끝나는지 본다", {1: [BLUE], 2: [GREEN], 3: [YELLOW]}, turns(BLUE, "글", GREEN, "글", YELLOW, "글", gaps=(6, 6))),
                ("그것도 아니면 글이 먼저다", {1: [BLUE], 2: [GREEN], 3: []}, turns("글", BLUE, "글", GREEN, "글", gaps=(6, 6)))):
            with self.subTest(name):
                self.assertShown(want, page)
                self.assertShown(want, [*page, *(("칸", *one[1:5]) for one in page if one[0] == "그림"), ("칸", 30, 45, 570, 800), photo(BROWN, 480, 600, 540, 650)])  # 그림과 쪽에 테두리를 두르고 도장을 찍었다
        with self.subTest("그림이 없는 첫 쪽과 마지막 쪽까지 본다"):
            pages = turns(BLUE, "글", GREEN, "글", YELLOW, gaps=(6, 6)), turns("글", gaps=(6, 6), no=2)
            self.assertShown({1: [BLUE], 2: [GREEN], 3: [YELLOW]}, *pages, steps=self.paged(1, 1, 2))
            pages = turns("글", gaps=(30, 4)), turns(BLUE, "글", GREEN, "글", YELLOW, gaps=(30, 4), no=1)
            self.assertShown({1: [BLUE], 2: [GREEN], 3: [YELLOW]}, *pages, steps=self.paged(1, 2, 2))
        with self.subTest("나란히 있는 그림들은 함께 본다"):  # 낮은 그림은 아래의 글과 멀다
            page = [*text(50, 60, "1. 커버를 연다."), photo(BLUE, 50, 85, 210, 185), photo(SKY, 220, 85, 380, 135), *text(50, 189, "2. 필터를 뺀다."), photo(GREEN, 50, 214, 210, 314), photo(BROWN, 220, 214, 380, 264), *text(50, 318, "3. 새 필터를 끼운다.")]
            self.assertShown({1: [], 2: [BLUE, SKY], 3: [GREEN, BROWN]}, page)
        with self.subTest("사이가 같으면 그림으로 시작하는 쪽이 많은지 본다"):
            pages = turns("글", BLUE, "글", gaps=(6, 6)), turns(GREEN, "글", gaps=(6, 6), no=2), turns(YELLOW, "글", gaps=(6, 6), no=3)
            self.assertShown({1: [], 2: [BLUE], 3: [GREEN], 4: [YELLOW]}, *pages, steps=self.paged(1, 1, 2, 3))
        with self.subTest("표의 칸 안에서는 가까운지 보지 않는다"):  # 글이 칸의 아래쪽에 붙어 있다
            page = [item for at, color in enumerate((BLUE, GREEN, YELLOW)) for item in (("칸", 40, 60 + 180 * at, 300, 180 + 180 * at), photo(color, 43, 63 + 180 * at, 297, 177 + 180 * at),
                                                                                       ("칸", 40, 180 + 180 * at, 300, 240 + 180 * at), *text(50, 224 + 180 * at, self.STEPS[at]["quote"]))]
            self.assertShown({1: [BLUE], 2: [GREEN], 3: [YELLOW]}, page)

    def test_names_under_the_pictures_do_not_pull_them_to_the_next_step(self):
        for name in ("그림 1. 커버", "커버 위치", "[그림 1] 커버를 여는 손잡이와 고정 나사 네 개의 자리, 그리고 나사를 푸는 차례"):
            page = [photo(SKY, 50, 40, 250, 160), *text(50, 180, "1. 커버를 연다."), photo(BLUE, 50, 215, 250, 320), *text(60, 324, name), *text(50, 370, "2. 필터를 뺀다."), photo(GREEN, 50, 405, 250, 520)]
            with self.subTest(name):
                steps = [step(1, "1. 커버를 연다.", name), self.STEPS[1]]
                self.assertShown({1: [BLUE, SKY] if "위치" in name else [SKY, BLUE], 2: [GREEN]}, page, steps=steps)  # 위치를 알리는 그림이 먼저다
                found = pictures.find(placed_pdf([*page, ("칸", 30, 30, 570, 800)]), steps)
                self.assertEqual((sorted(one.label for one in found[1]), [one.label for one in found[2]]), (["", name], [""]))

    def test_the_text_of_a_step_is_not_the_name_of_its_picture(self):
        page = [*text(50, 80, "1. 부품 위치를 확인한다."), photo(BLUE, 50, 100, 250, 220), *text(50, 250, "2. 필터를 뺀다."), photo(GREEN, 50, 270, 250, 390)]
        self.assertShown({1: [BLUE], 2: [GREEN]}, page, steps=[step(1, "1. 부품 위치를 확인한다."), self.STEPS[1]])

    def test_words_that_several_steps_share_do_not_tell_whose_picture_it_is(self):
        page = [*text(50, 80, "1. 커버를 연다."), photo(BLUE, 50, 100, 250, 220), *text(270, 150, "공구: 니퍼"), *text(50, 250, "2. 필터를 뺀다."), photo(GREEN, 50, 270, 250, 390), *text(270, 320, "공구: 니퍼")]
        steps = [step(no, one["quote"], "공구: 니퍼") for no, one in enumerate(self.STEPS[:2], 1)]
        self.assertShown({1: [BLUE], 2: [GREEN]}, page, steps=steps)
        self.assertShown({1: [BLUE], 2: [GREEN]}, table(80, (250, 150), ("1. 커버를 연다.", ""), (BLUE, "공구: 니퍼"), ("2. 필터를 뺀다.", ""), (GREEN, "공구: 니퍼")), steps=steps)

    def test_pictures_carried_over_to_the_next_page(self):
        pages = [[*text(50, 80, "1. 커버를 연다."), photo(BLUE, 50, 100, 250, 220), *text(50, 250, "2. 필터를 뺀다."), photo(GREEN, 50, 270, 250, 390), *text(50, 780, "3. 새 필터를 끼운다.")],
                 [photo(YELLOW, 50, 80, 250, 200), *text(50, 230, "4. 커버를 닫는다.")], [photo(PURPLE, 50, 80, 250, 200)]]
        self.assertShown({1: [BLUE], 2: [GREEN], 3: [YELLOW], 4: [PURPLE]}, *pages, steps=self.paged(1, 1, 1, 2))
        self.assertShown({1: [BLUE], 2: [GREEN], 3: [YELLOW], 4: [PURPLE]}, pages[0], [*pages[1], ("칸", 40, 60, 500, 300)], pages[2], steps=self.paged(1, 1, 1, 2))  # 글과 그림을 함께 두른 칸
        pages[2] += text(50, 300, *["검사 기록표에 날짜와 이름을 적고 담당자에게 확인을 받는다."] * 3)  # 다른 내용의 쪽
        self.assertShown({1: [BLUE], 2: [GREEN], 3: [YELLOW], 4: []}, *pages, steps=self.paged(1, 1, 1, 2))

    def test_steps_that_are_left_out_keep_their_pictures(self):
        page = [*text(50, 80, "1. 커버를 연다."), photo(BLUE, 50, 100, 250, 220), *text(50, 250, "2. 필터를 뺀다."), photo(GREEN, 50, 270, 250, 390), *text(50, 420, "3. 새 필터를 끼운다."), photo(YELLOW, 50, 440, 250, 560)]
        one, two, three, _ = self.STEPS
        self.assertShown({1: [BLUE], 3: [YELLOW]}, page, steps=[one, three], left_out=[two])
        self.assertShown({1: [BLUE], 3: [YELLOW], 4: []}, page, steps=[one, three, step(4, "檢査", page=2)], left_out=[two])  # 견줄 글자가 없는 원문
        self.assertShown({1: [BLUE], 2: [GREEN], 3: [YELLOW]}, page, left_out=[{**two, "title": "예전 제목"}])  # 지웠다가 같은 원문으로 다시 넣은 단계

    def test_the_picture_of_the_place_comes_first(self):
        page = [*table(100, (200, 200), ("", "작 업 위 치 (사진)"), high=24), *table(124, (200, 200), (BLUE, GREEN), high=160), *text(50, 300, "커버를 연다.")]
        self.assertEqual([one.label for one in pictures.find(placed_pdf(page), [step(1, "커버를 연다.")])[1]], ["작업위치 (사진)", ""])


class ScanTest(unittest.TestCase):
    """쪽 전체가 그림인 문서. 글은 가는 획, 사진은 색으로 꽉 찬 네모로 그린다."""
    PHOTOS = (BLUE, (330, 100, 530, 220)), (GREEN, (330, 230, 530, 350)), (YELLOW, (330, 360, 530, 480))

    def page(self, photos):
        image = Image.new("RGB", (1190, 1684), (243, 243, 240))
        draw = ImageDraw.Draw(image)
        for y in range(120, 1500, 30):  # 글줄
            for x in range(100, 560, 14):
                draw.line((x, y, x + 6, y + 14), (30, 30, 30), 2)
        for band in ((80, 60, 1110, 96), (80, 300, 659, 330), (80, 1540, 1110, 1620)):  # 색을 칠한 칸. 하나는 첫 사진에 닿아 있다
            draw.rectangle(band, (205, 205, 205))
        draw.rectangle((90, 100, 230, 200), COLORS[PURPLE])  # 회사 마크
        for y in (100, 450, 712, 970):
            draw.line((80, y, 1110, y), (0, 0, 0), 2)
        for color, (x0, top, x1, bottom) in photos:
            draw.rectangle((x0 * 2, top * 2, x1 * 2, bottom * 2), COLORS[color])
            for x in range(x0 * 2 + 20, x1 * 2 - 10, 40):  # 사진 속의 흰 점
                for y in range(top * 2 + 20, bottom * 2 - 10, 40):
                    draw.rectangle((x, y, x + 9, y + 9), (255, 255, 255))
        return "그림", 0, 0, 595, 842, image

    def steps(self, count):
        return [step(no, f"{no}. {name}", seen=True) for no, name in enumerate(MatchTest.NAMES[:count], 1)]

    def test_photos_are_cut_out_of_the_page(self):
        pdf = placed_pdf([self.page(self.PHOTOS)])
        found = pictures.find(pdf, self.steps(1))[1]
        self.assertEqual((shown(pdf, self.steps(1)), {one.label for one in found}), ({1: [BLUE, GREEN, YELLOW]}, {""}))
        for one, (_, box) in zip(found, self.PHOTOS):
            wider = [box[0] - one.box[0], box[1] - one.box[1], one.box[2] - box[2], one.box[3] - box[3]]
            self.assertTrue(4 <= min(wider) and max(wider) <= 12, wider)  # 가장자리에 걸친 표시까지 들어가게 조금 넉넉하다

    def test_photos_and_steps_are_paired_only_when_the_numbers_match(self):
        pdf = placed_pdf([self.page(self.PHOTOS)])
        self.assertEqual(shown(pdf, self.steps(3)), {1: [BLUE], 2: [GREEN], 3: [YELLOW]})
        every = [BLUE, GREEN, YELLOW]
        self.assertEqual(shown(pdf, self.steps(2)), {1: every, 2: every})
        self.assertEqual(shown(pdf, self.steps(2), [step(9, "3. 새 필터를 끼운다.", seen=True)]), {1: every, 2: every})
        self.assertEqual({one.label for one in pictures.find(pdf, self.steps(2))[1]}, {"원문 1쪽의 그림"})

    def test_a_scan_with_hidden_letters_is_matched_by_their_places(self):
        letters = [("글", 50, 104 + 130 * at, f"{no}. {name}", "숨김") for at, (no, name) in enumerate(((1, MatchTest.NAMES[0]), (2, MatchTest.NAMES[1]), (3, MatchTest.NAMES[2])))]
        steps = [step(no, f"{no}. {name}") for no, name in enumerate(MatchTest.NAMES[:3], 1)]
        self.assertEqual(shown(placed_pdf([self.page((self.PHOTOS[0], self.PHOTOS[2])), *letters]), steps), {1: [BLUE], 2: [], 3: [YELLOW]})


class NumberTest(unittest.TestCase):
    """"그림 1 참고"처럼 번호로 가리키는 그림."""
    NAMES = ("커버를 연다", "필터를 뺀다", "새 필터를 끼운다", "커버를 닫는다")
    COLORS = (BLUE, GREEN, YELLOW, PURPLE)

    def steps(self, *points, page=1, first=1):
        return [step(no, f"{no}. {name}. {point}".strip(), page=page) for no, (name, point) in enumerate(zip(self.NAMES, points), first)]

    def body(self, steps, top=60):
        return [item for at, one in enumerate(steps) for item in text(50, top + 20 * at, one["quote"])]

    def gallery(self, names, top=300, colors=COLORS):
        """그림을 한곳에 모으고 바로 아래에 이름을 적는다."""
        return [item for at, (name, color) in enumerate(zip(names, colors)) for x, y in [(50 + at % 2 * 250, top + at // 2 * 170)] for item in (photo(color, x, y, x + 200, y + 130), *text(x, y + 134, name))]

    def test_how_numbers_are_written(self):
        one, two, three = ("그림", (1,)), ("그림", (2,)), ("그림", (3,))
        for written, want in {"그림1 참고": [one], "(그림 1)": [one], "[그림 1]과 같이": [one], "그림 1, 2 참고": [one, two], "그림 1~3": [one, two, three], "그림 1 ∼ 그림 3을 본다": [one, two, three], "그림 1과 3을 본다": [one, three],
                              "그림 2-1": [("그림", (2, 1))], "그림 2-1~2-3": [("그림", (2, at)) for at in (1, 2, 3)], "그림 3a": [("그림", (3, "a"))], "사진 1": [("사진", (1,))], "Fig. 1": [one], "Figure 2": [two], "그림 ①": [one], "그림 １": [one],
                              "그림 1, 2.5 mm 렌치": [one], "그림 1, 4개를 푼다": [one], "사진 2장을 찍는다": [], "사진 12장": [], "각도 30도 2회": [], "온도 1": [], "config 1": [], "그림을 본다. 2. 다음": []}.items():
            with self.subTest(written):
                self.assertEqual([key for _, _, keys in pictures.mentions(pictures.plain(written)) for key in keys], want)
        for name in ("그림 1. 커버 분리", "[그림 1] 커버", "그림 1 커버 분리", "Fig. 1 Cover", "그림 1"):
            self.assertTrue(pictures.named(name), name)
        for point in ("그림 1 참고", "(그림 1 참조)", "그림 1과 같이 연다.", "[그림 1]의 볼트", "1. 그림 1", "커버(그림 1)"):
            self.assertFalse(pictures.named(point), point)

    def test_pictures_go_to_the_steps_that_point_at_them(self):
        points, names = ("(그림 3 참고)", "그림 1, 2 참고", "", "그림 3과 같이 한다"), ["그림 1. 커버", "그림 2. 필터", "그림 3. 나사", "그림 4. 전경"]
        want = {1: [YELLOW], 2: [BLUE, GREEN], 3: [], 4: [YELLOW]}  # 아무도 가리키지 않는 네 번째 그림은 마지막 단계에 붙지 않는다
        steps = self.steps(*points)
        self.assertEqual(shown(placed_pdf(self.body(steps) + self.gallery(names)), steps), want)
        steps[3]["quote"] += "\n" + "\n".join(names)  # 이름은 원문 근거에 들어 있어도 가리키는 말이 아니다
        self.assertEqual(shown(placed_pdf(self.body(self.steps(*points)) + self.gallery(names)), steps), want)
        other = text(50, 60, *["검사 기록표에 날짜와 이름을 적고 담당자에게 확인을 받는다."] * 5)
        self.assertEqual(shown(placed_pdf(self.body(self.steps(*points)), other, other, self.gallery(names, 80)), self.steps(*points)), want)  # 문서 끝의 그림 모음

    def test_a_broken_page_on_the_way(self):
        steps, blank = self.steps("그림 1 참고"), text(50, 60, "검사 기록표")
        pdf = placed_pdf(self.body(steps), blank, blank, self.gallery(["그림 1. 커버"], 80)).replace(b"/Type /Page /Parent 2 0 R", b"/Type /Junk /Parent 2 0 R", 3).replace(b"/Junk", b"/Page", 2)
        with self.assertLogs(level="ERROR"):
            self.assertEqual(shown(pdf, steps), {1: [BLUE]})
        with self.assertLogs(level="WARNING"):
            self.assertEqual([one.page for one in pictures.chosen(pdf, [(4, (50, 80, 250, 210), ""), (3, (0, 0, 9, 9), "")])], [4])  # 깨지지 않은 쪽의 그림은 쓴다

    def test_names_that_are_only_a_number(self):
        steps, names = self.steps("그림 2 참고", "그림 1처럼", "", ""), ["그림 1", "그림 2"]
        page = self.body(steps) + self.gallery(names)
        steps[3]["quote"] += "\n그림 1\n그림 2"
        self.assertEqual(shown(placed_pdf(page), steps), {1: [GREEN], 2: [BLUE], 3: [], 4: []})
        rows = [(str(no), name, f"그림 {3 - no}") for no, name in enumerate(self.NAMES[:2], 1)]  # 표의 칸에 번호만 적었다
        self.assertEqual(shown(placed_pdf(table(60, (30, 180, 80), *rows, high=30) + self.gallery(names)), [step(no, " | ".join(row)) for no, row in enumerate(rows, 1)]), {1: [GREEN], 2: [BLUE]})

    def test_the_same_number_in_every_chapter(self):
        for before in (False, True):  # 그림을 글의 뒤에 모은 문서와 앞에 모은 문서
            pages, steps = [], []
            for chapter in range(2):
                some = self.steps("그림 2 참고", "그림 1 참고", page=2 * chapter + 1 + before, first=2 * chapter + 1)
                both = [self.body(some), self.gallery(["그림 1. 커버", "그림 2. 필터"], 80, self.COLORS[2 * chapter:])]
                pages += both[::-1] if before else both
                steps += some
            with self.subTest(before=before):
                self.assertEqual(shown(placed_pdf(*pages), steps), {1: [GREEN], 2: [BLUE], 3: [PURPLE], 4: [YELLOW]})

    def test_a_drawing_without_a_photo_is_not_replaced_by_another_chapter(self):
        steps = [*self.steps("그림 1 참고"), *self.steps("그림 1 참고", page=2, first=2)]
        pages = [*self.body(steps[:1]), ("동그라미", 50, 100, 250, 220), *text(50, 224, "그림 1. 회로도")], self.body(steps[1:]) + self.gallery(["그림 1. 커버"])  # 선으로만 그린 도면
        self.assertEqual(shown(placed_pdf(*pages), steps), {1: [], 2: [BLUE]})

    def test_numbered_pictures_nobody_points_at(self):
        steps = self.steps("", "", "", "")
        self.assertEqual(shown(placed_pdf(self.body(steps) + self.gallery(["그림 1", "그림 2", "그림 3"])), steps), {no: [] for no in range(1, 5)})
        page = [item for at, one in enumerate(steps) for item in (*text(50, 50 + 180 * at, one["quote"]), photo(self.COLORS[at], 50, 66 + 180 * at, 250, 190 + 180 * at), *text(50, 194 + 180 * at, f"그림 {at + 1}. 모습"))]
        self.assertEqual(shown(placed_pdf(page), steps), {no: [color] for no, color in enumerate(self.COLORS, 1)})  # 제 글 아래에 있으면 자리로 안다


class TouchTest(unittest.TestCase):
    """화살표가 단계의 글에 닿은 쪽."""

    def test_the_text_of_a_step_is_not_cut_with_its_picture(self):
        steps = [step(no, f"{no}. {name}.", "CN1") for no, name in enumerate(NumberTest.NAMES[:3], 1)]
        for end in (64, 72, 80):  # 화살표가 글 위, 글 바로 아래, 조금 아래에서 끝난다
            page = [item for at, color in enumerate((BLUE, GREEN, YELLOW)) for y in [200 * at] for item in (
                *text(50, 60 + y, steps[at]["title"]), photo(color, 50, 110 + y, 250, 220 + y), *([("선", 230, 150 + y, 100, end + y)] if at != 1 else []), ("선", 200, 170 + y, 290, 176 + y), *text(292, 170 + y, "CN1"))]
            with self.subTest(end):
                found = pictures.find(placed_pdf(page), steps)
                self.assertEqual(shown(placed_pdf(page), steps), {1: [BLUE], 2: [GREEN], 3: [YELLOW]})
                for at, no in enumerate(found):
                    self.assertGreaterEqual(found[no][0].box[1], 69 + 200 * at)  # 글은 들어가지 않고
                    self.assertGreater(found[no][0].box[2], 300)  # 화살표 끝의 이름은 들어간다


class PastedTest(unittest.TestCase):
    """작업 내용이 글로 된 표를 그림으로 붙인 쪽. 표 그림은 그 단계의 그림이 아니다."""

    def sheet(self, *photos):
        image = Image.new("RGB", (1000, 500), "white")
        draw = ImageDraw.Draw(image)
        for y in range(0, 500, 100):
            draw.rectangle((0, y, 999, y + 99), outline=(0, 0, 0), width=2)
            for x in range(20, 600, 14):  # 글
                draw.line((x, y + 40, x + 6, y + 60), (30, 30, 30), 2)
        for color, box in photos:
            draw.rectangle(box, COLORS[color])
        return "그림", 50, 300, 550, 550, image

    def test_the_pasted_table_is_not_a_picture(self):
        seen = [step(no, f"{no}. {name}.", seen=True) for no, name in enumerate(NumberTest.NAMES[2:], 3)]
        cautions = text(50, 60, "주의: 손이 끼이지 않게 한다.", "주의: 장갑을 낀다.")
        both = (BLUE, (700, 10, 990, 190)), (GREEN, (700, 260, 990, 440))
        self.assertEqual(shown(placed_pdf([*cautions, self.sheet()]), seen), {3: [], 4: []})
        self.assertEqual(shown(placed_pdf([*cautions, self.sheet(*both)]), seen), {3: [BLUE], 4: [GREEN]})
        written = [step(no, f"{no}. {name}.") for no, name in enumerate(NumberTest.NAMES[:2], 1)]
        page = [*text(50, 60, written[0]["quote"]), photo(YELLOW, 50, 80, 200, 170), *text(50, 190, written[1]["quote"]), self.sheet(*both), photo(PURPLE, 50, 580, 250, 700)]
        self.assertEqual(shown(placed_pdf(page), written + seen), {1: [YELLOW], 2: [], 3: [BLUE], 4: [GREEN]})  # 표 그림 아래의 사진은 누구의 것인지 모른다
        self.assertEqual(shown(placed_pdf([*cautions, photo(BLUE, 50, 100, 250, 230)]), seen[:1]), {3: [BLUE]})  # 사진은 그대로 쓴다
        spots = Image.new("RGB", (200, 130))  # 밝고 어두운 곳이 잘게 섞인 사진
        spots.putdata([(shade,) * 3 for y in range(130) for x in range(200) for shade in [40 + (x // 5 * 37 + y // 5 * 61) % 180]])
        gray = Image.new("RGB", (200, 130), (135,) * 3)  # 회색이 넓은 어두운 사진
        gray.paste((60,) * 3, (20, 20, 90, 60))
        for image in (spots, gray):
            self.assertEqual(len(pictures.find(placed_pdf([*cautions, ("그림", 50, 100, 250, 230, image)]), seen[:1])[3]), 1)


class PlacesTest(unittest.TestCase):
    """서버와 주고받는 모양."""

    def test_find_pictures(self):
        steps = [{key: value for key, value in one.items() if key != "no"} for one in (step(1, "1. 커버를 연다."), step(2, "2. 필터를 뺀다."), step(3, "3. 없는 쪽", page=9))]
        name = "그림 1. " + "가" * 300
        pdf = placed_pdf([*text(50, 60, "1. 커버를 연다."), photo(BLUE, 50, 80, 250, 200), *text(50, 204, name), *text(50, 260, "2. 필터를 뺀다.")])
        [[(page, box, label)], *rest] = connect.find_pictures(pdf, steps)
        self.assertEqual((page, [round(side) for side in box], label, rest), (1, [50, 80, 250, 200], name[:200], [[], []]))
        self.assertEqual(connect.find_pictures(pdf, []), [])

    def test_nothing_stops_the_conversion(self):
        steps = [{"title": "커버를 연다.", "quote": "커버를 연다.", "locator": "PDF 1쪽"}, {"title": None}]
        with self.assertLogs(level="ERROR"):
            self.assertEqual(connect.find_pictures(b"%PDF-1.7 broken", steps), [[], []])
        with self.assertLogs(level="ERROR"), mock.patch.object(pictures, "find", side_effect=RuntimeError):
            self.assertEqual(connect.find_pictures(b"", steps), [[], []])

    def test_places_chosen_by_the_manager(self):
        pdf = placed_pdf([photo(BLUE, 50, 80, 250, 200)])
        good = (1, (300, 80, 400, 200), "둘째"), [1, ["50", 80, 250, 200], None]  # 차례는 준 그대로다
        out = (1, (500, 800, 700, 900), "")
        with self.assertLogs(level="WARNING"):
            found = pictures.chosen(pdf, [*good, out, (2, (0, 0, 9, 9), ""), (0, (0, 0, 9, 9), ""), (1, (600, 0, 700, 50), ""), (1, (9, 9, 9, 50), ""), (1, (float("nan"),) * 4, ""), (1, None, ""), None])
        self.assertEqual([tuple(one) for one in found], [(1, (300, 80, 400, 200), "둘째"), (1, (50, 80, 250, 200), ""), (1, (500, 800, 595, 842), "")])
        with self.assertLogs(level="ERROR"):
            self.assertEqual(pictures.chosen(b"", good), [])
        for thin in ((0, 0, 1, 842), (0, 0, 595, 1)):
            self.assertEqual(pictures.draw(pdf, *pictures.chosen(pdf, [(1, thin, "")]), 1, 1).size, (1, 1))


if __name__ == "__main__":
    unittest.main()

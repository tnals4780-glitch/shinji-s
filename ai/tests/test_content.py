"""승인한 단계로 만드는 퀴즈와 영상의 시험. DB와 모델 없이 돈다. 실행: python -m unittest discover -s tests -p test_content.py"""
import random
import re
import tempfile
import unittest
from importlib.util import find_spec
from pathlib import Path
from unittest import mock

from PIL import Image

from ai import connect, quiz, video
from ai.pictures import Picture
from pdf_maker import placed_pdf


def step(no, title, detail, **fields):
    made = {"no": no, "title": title, "detail": detail, "part": "", "tool": "", "spec": "", "condition": "", "direction": "", "caution": "",
            "locator": f"PDF {no}쪽", "image": "", "ordered": True, "issues": [], "holds": {}, "confirmed": {}, **fields}
    return {"quote": "\n".join((f"{no}. {title}", detail, made["tool"], made["caution"])), **made}


PANEL = [
    step(1, "전원 차단", "주 차단기를 내리고 잠금 장치를 건다.", tool="검전기", caution="차단 후 5분 동안 기다린다."),
    step(2, "하부 프레임 설치", "프레임을 작업대 중앙에 놓고 수평을 맞춘다.", part="하부 프레임", tool="고무 망치 | 수평계", caution="모서리에 손이 끼이지 않게 한다."),
    step(3, "부스바 체결", "규격: M8X25 | 토크: 12 N·m | 수량: 4개\n대각선 순서로 두 번에 나누어 조인다.", tool="토크 렌치", spec="M8X25"),
    step(4, "접지선 연결", "피복 길이: 10 mm\n당겨서 빠지지 않는지 확인한다.", part="접지선", tool="압착기", spec="6 SQ", caution="젖은 손으로 만지지 않는다."),
    step(5, "커버 닫기", "규격: M5X12 | 토크: 3.5 N·m\n나사를 네 모서리부터 조인다.", part="앞 커버", tool="십자 드라이버", spec="M5X12"),
    step(7, "시험 운전", "온도: 40 ℃ 이하\n전원을 켜고 10분 동안 소리를 듣는다.", tool="온도계", condition="커버를 모두 닫은 뒤", caution="이상한 소리가 나면 바로 멈춘다."),
]
PHOTO = Image.new("RGB", (60, 45), (0, 140, 60))
# 쪽마다 단계 하나. 3단계는 그림이 두 장이고, 6쪽의 단계는 보류했다
MANUAL = {"name": "제어반 조립", "version": "Rev.3", "pdf": placed_pdf(*(
    [("글", 50, 80, f"{no}. 작업"), ("그림", 50, 110, 250, 260, PHOTO), *([("그림", 270, 110, 370, 260, PHOTO)] if no == 3 else [])] for no in range(1, 8)))}


def every(steps, seeds=30):
    """여러 번 만든 문제를 모두 모은다."""
    return [one for seed in range(seeds) for one in quiz.make(steps, random.Random(seed))]


def found(steps, kind=None):
    """그 단계들로 낼 수 있는 모든 문제."""
    return [one for seed in range(5) for one in quiz.candidates(steps, random.Random(seed)) if kind in (None, one["kind"])]


class QuizTest(unittest.TestCase):
    def test_answers_are_written_in_the_step_and_wrong_choices_are_not(self):
        steps = {one["no"]: one for one in PANEL}
        for one in every(PANEL):
            text = quiz.bare(" ".join(steps[one["step"]][name] for name in quiz.FIELDS))
            answer, others = one["choices"][one["correct"]], [text for at, text in enumerate(one["choices"]) if at != one["correct"]]
            with self.subTest(one["prompt"], choices=one["choices"]):
                self.assertIn(quiz.bare(answer), text)
                self.assertEqual((len(one["choices"]), len(set(one["choices"]))), (4, 4))
                self.assertFalse([other for other in others if quiz.written(other, text)])

    def test_one_question_for_each_step_up_to_ten(self):
        many = [step(no, f"{no}번 덮개 조립", f"토크: {no + 4} N·m", tool=f"M{no + 2} 소켓") for no in range(1, 41)]
        self.assertEqual([len(quiz.make(steps)) for steps in (PANEL[:3], PANEL, many)], [3, 6, 10])
        for seed in range(10):  # 앞쪽만 묻지 않고 매뉴얼 전체에서 고루 낸다
            asked = [int(re.match(r"\d+", one["prompt"])[0]) for one in quiz.make(many, random.Random(seed))]
            self.assertEqual([(no - 1) // 4 for no in asked], list(range(10)))

    def test_the_next_step_is_asked_only_where_the_order_is_certain(self):
        self.assertEqual({(one["about"], one["step"], one["answer"]) for one in found(PANEL, "next")},
                         {(no, no + 1, PANEL[no]["title"]) for no in (1, 2, 3, 4)})  # 6단계는 보류라 5단계 다음을 묻지 않는다
        self.assertFalse(found([{**one, "ordered": False} for one in PANEL], "next"))
        again = [step(1, "준비", "재료를 놓는다."), step(2, "조립", "맞춘다."), step(3, "청소", "닦는다.", quote="1. 청소\n닦는다."), step(4, "정리", "치운다.", quote="2. 정리\n치운다.")]
        self.assertEqual({one["about"] for one in found(again, "next")}, {1, 3})  # 원문의 번호가 1로 돌아가면 다른 작업이다

    def test_only_one_exact_value_is_asked(self):
        def asked(*lines):
            return {one["answer"] for one in found([step(1, "체결", "\n".join(lines)), PANEL[4]], "number") if one["about"] == 1}

        self.assertEqual(asked("토크: 40 N·m"), {"40 N·m"})
        self.assertEqual(asked("볼트를 40 N·m로 조인다."), {"40 N·m"})
        self.assertEqual(asked("BOLT TORQUE: 1,200 kgf·cm"), {"1,200 kgf·cm"})
        self.assertEqual(asked("작업 온도: 120℃"), {"120℃"})
        for lines in (["토크: 35~45 N·m"], ["토크: 40 N·m 이상"], ["토크: 40±2 N·m"], ["볼트를 약 40 N·m로 조인다."], ["볼트를 40 N·m 이상으로 조인다."],
                      ["토크: 5 N·m", "토크: 40 N·m"], ["처음에 5 N·m, 다시 40 N·m로 조인다."], ["작업 시간: 5 분"], ["수량: 4 개"]):
            with self.subTest(lines):
                self.assertFalse(asked(*lines))

    def test_choices_that_could_also_be_right_are_not_used(self):
        others = [step(2, "나", "토크: 5 N·m", tool="L 렌치 | 전동 드라이버"), step(3, "다", "토크: 8 N·m", tool="육각렌치 5 mm | 붓"), step(4, "라", "한다.", tool="M10 소켓")]
        wrong = {text for one in found([step(1, "가", "니퍼로 자르고 붓으로 턴다.\n먼저 5 N·m로 조인다.\n토크: 10 N·m", tool="육각 렌치 | M8 소켓"), *others]) if one["about"] == 1 for text in one["wrong"]}
        self.assertLessEqual({"M10 소켓", "8 N·m"}, wrong)  # 크기가 다르면 다른 공구다
        self.assertFalse(wrong & {"L 렌치", "육각렌치 5 mm", "육각 렌치", "M8 소켓", "니퍼", "붓", "5 N·m"})
        steps = [step(no, name, "한다.", caution=text) for no, name, text in (
            (1, "가", "전원을 먼저 끈다."), (2, "나", "작업 전에 전원을 차단한다."), (3, "다", "보호 장갑을 착용한다."), (4, "라", "젖은 손으로 만지지 않는다."))]
        wrong = {text for one in found(steps, "caution") if one["about"] == 1 for text in one["wrong"]}
        self.assertEqual(wrong, {"보호 장갑을 착용한다.", "젖은 손으로 만지지 않는다."})

    def test_the_answer_is_blanked_in_the_title(self):
        steps = [step(1, "M8 볼트를 12 N·m로 조인다.", "1. M8 볼트를 12 N·m로 조인다."), step(2, "토크렌치로 다시 조인다", "2. 토크렌치로 다시 조인다.", tool="토크 렌치", spec="M10"), step(3, "M10", "3. M10", spec="M10")]
        self.assertEqual({(one["about"], one["prompt"], one["answer"]) for kind in ("number", "tool", "spec") for one in found(steps, kind)},
                         {(1, "1단계 「M8 볼트를 ( ? )로 조인다」의 토크 값은 얼마인가요?", "12 N·m"), (2, "2단계 「( ? )로 다시 조인다」에 쓰는 공구는 무엇인가요?", "토크 렌치"),
                          (2, "2단계 「토크렌치로 다시 조인다」에 적힌 규격은 무엇인가요?", "M10")})  # 제목이 정답뿐인 3단계의 규격은 묻지 않는다

    def test_the_answer_is_not_shown_in_another_question(self):
        titled = [step(no, title, title) for no, title in enumerate(("전원을 끈다", "덮개를 연다", "볼트를 5 N·m로 조인다", "볼트를 9 N·m로 더 조인다", "덮개를 닫는다", "전원을 켠다"), 1)]
        for steps in (PANEL, titled):
            for seed in range(60):
                made = quiz.make(steps, random.Random(seed))
                self.assertGreaterEqual(len(made), 3)
                for one in made:
                    answer, others = one["choices"][one["correct"]], [other for other in made if other is not one]
                    if "작업은" in one["prompt"]:  # 제목이 정답이면 그 단계의 제목이 다른 문제에 없어야 한다
                        self.assertFalse([other for other in others if re.match(rf"{one['step']}단계 「", other["prompt"])], one)
                    elif quiz.BLANK in one["prompt"]:
                        title = next(each["title"] for each in steps if each["no"] == one["step"])
                        self.assertFalse([other for other in others if title in " ".join((other["prompt"], *other["choices"]))], (one, others))

    def test_part_numbers_amounts_and_blanks_are_not_asked(self):
        self.assertEqual(quiz.items("AB123C-DE456-F789 G01 | 4개 | 없음 | - | N/A | 1. 니퍼 | ② 줄자, 토크 렌치(5~50 N·m)"), ["니퍼", "줄자", "토크 렌치(5~50 N·m)"])
        self.assertEqual(quiz.items("M8X20"), ["M8X20"])

    def test_cautions_are_asked_one_sentence_at_a_time(self):
        text = "주의: 전원을 끈다. 손을 뗀다.\n- 과토크 금지\n※ 주의사항 : 장갑을 낀다.\n[주의] 물기를 닦는다.\n경고: 뜨거운 곳을 만지지 않는다.\n주의 표지를 붙인다.\n주의"
        self.assertEqual(quiz.cautions(step(1, "가", "한다.", caution=text)),
                         ["전원을 끈다.", "손을 뗀다.", "과토크 금지", "장갑을 낀다.", "물기를 닦는다.", "경고: 뜨거운 곳을 만지지 않는다.", "주의 표지를 붙인다."])

    def test_a_short_manual_is_asked_which_work_comes_at_which_step(self):
        steps = [step(no, title, "한다.", ordered=False) for no, title in ((1, "재료 준비"), (2, "섞기"), (3, "굳히기"))]
        made = quiz.make(steps, random.Random(1))
        self.assertEqual([(one["prompt"], one["choices"][one["correct"]], one["step"]) for one in made],
                         [(f"{one['no']}단계에서 하는 작업은 무엇인가요?", one["title"], one["no"]) for one in steps])
        plain = [step(1, "작업", "한다.", ordered=False), step(2, "조립", "한다.", ordered=False)]
        self.assertEqual([one["prompt"] for one in quiz.make(plain)], ["2단계에서 하는 작업은 무엇인가요?"])  # 1단계는 문제에 정답이 보인다
        with self.assertRaisesRegex(ValueError, "퀴즈로 낼 내용이 부족합니다"):
            quiz.make(steps[:1])

    def test_the_source_page_is_named_only_when_the_answer_is_there(self):
        changed = [step(1, "체결", "토크: 40 N·m", quote="1. 체결\n토크: 140 N·m"), step(2, "조임", "토크: 25 N·m")]  # 관리자가 1단계의 값을 고쳤다
        self.assertEqual({one["about"]: one["explanation"] for one in found(changed, "number")},
                         {1: "승인한 매뉴얼의 1단계에 적혀 있어요.", 2: "원문 PDF 2쪽에 적혀 있어요."})

    def test_a_very_long_manual_does_not_take_long(self):
        steps = [step(no, f"{no}번 부품 조립", f"토크: {no} N·m", tool=f"M{no} 소켓", spec=f"M{no}X20", caution=f"{no}번 부품의 날카로운 곳을 조심한다.") for no in range(1, 5001)]
        with mock.patch.object(quiz, "question", wraps=quiz.question) as question:
            self.assertEqual(len(quiz.make(steps, random.Random(1))), 10)
        self.assertLess(question.call_count, 6 * quiz.LOOK)


class Paper:
    """그리는 대신 적힌 글과 자리를 모은다."""

    def __init__(self):
        self.texts = []

    def text(self, place, text, color, face, anchor="la"):
        x, y = place
        wide, tall = face.getlength(text), face.size * 1.3
        self.texts.append((text, x - wide if anchor[0] == "r" else x, y - tall / 2 if anchor[1] == "m" else y, wide, tall))

    def rectangle(self, *args):
        pass

    line = rectangle


def papers(slides):
    for slide in slides:
        paper = Paper()
        slide.paint(paper)
        yield paper


def written(one):
    return ["\n".join(text for text, *_ in paper.texts) for paper in papers(video.slides_of(one))]


LONG = step(12, "아주 긴 제목이 붙은 작업이라 단계 번호 옆에 한 줄로 다 들어가지 않아 아래에 여러 줄로 나누어 적어야 하는 단계", "\n".join(
    [f"항목 {no}: 값 {no * 7} mm | 규격 {no}: M{no}X{no * 5}" for no in range(1, 30)] + [f"{no}번째 문장은 볼트를 대각선 순서로 두 번에 나누어 끝까지 조이고 표시한다." for no in range(30, 60)]
    + ["띄어쓰기없이" * 40, "AB-" * 60]), caution="\n".join(f"{no}번째 주의: 손이 끼이지 않게 하고 전원이 꺼져 있는지 다시 확인한다." for no in range(1, 12)))


class SlideTest(unittest.TestCase):
    def test_every_word_is_written_and_nothing_goes_outside(self):
        for one in (*PANEL, LONG):
            pages = list(papers(video.slides_of(one)))
            text = re.sub(r"\s", "", "".join(text for paper in pages for text, *_ in paper.texts))
            parts = [part for name in ("title", "detail", "caution", "part", "tool", "spec", "condition", "direction") for line in one[name].splitlines() for part in line.split("|")]
            for part in parts:
                for word in quiz.pair(part) or (part,):
                    self.assertIn(re.sub(r"\s", "", word), text)
            for paper in pages:
                for text, x, y, wide, tall in paper.texts:
                    with self.subTest(one["no"], text=text):
                        self.assertTrue(video.EDGE <= x and x + wide <= video.WIDTH - video.EDGE + 1 and video.BAR < y and y + tall <= video.HEIGHT - 8, (x, y, wide, tall))
        self.assertGreater(len(pages), 5)

    def test_pictures_are_beside_the_words_and_none_is_missing(self):
        shapes = ((200, 150), (90, 300), (420, 70), (200, 150), (30, 31), (500, 400))
        for one in (*PANEL, LONG):
            for count in range(1 if one in PANEL else len(shapes), len(shapes) + 1):
                found = [Picture(1, (0, 0, *shape), "◎ 작업 위치 (사진) " * at) for at, shape in enumerate(shapes[:count])]
                slides = video.slides_of(one, found)
                with self.subTest(one["no"], count=count):
                    self.assertEqual({picture for slide in slides for picture, _ in slide.pictures}, set(found))
                    self.assertTrue(all(slide.pictures for slide in slides))
                    for slide, paper in zip(slides, papers(slides)):
                        names = [box for text, *box in paper.texts if text.startswith("◎")]
                        boxes = [*(box for _, box in slide.pictures), *names, *(box for text, *box in paper.texts if not text.startswith("◎"))]
                        for at, (x, y, wide, tall) in enumerate(boxes):
                            self.assertTrue(video.EDGE <= x and x + wide <= video.WIDTH - video.EDGE + 1 and video.BAR < y and y + tall <= video.HEIGHT - 8, boxes[at])
                            for x2, y2, wide2, tall2 in boxes[at + 1:] if at < len(slide.pictures) + len(names) else []:
                                self.assertFalse(x < x2 + wide2 and x2 < x + wide and y < y2 + tall2 and y2 < y + tall, (boxes[at], (x2, y2, wide2, tall2)))
        self.assertGreater(min(tall for slide in slides for _, (_, _, _, tall) in slide.pictures), 80)

    def test_a_picture_not_shown_before_gets_more_time(self):
        found = [Picture(no, (0, 0, 4, 3), "") for no in (1, 2)]
        slides = video.slides_of(LONG, found)
        with mock.patch.object(video, "LOOK", 0):
            more = [round(one.seconds - other.seconds, 3) for one, other in zip(slides, video.slides_of(LONG, found))]
        self.assertEqual([at for at, seconds in enumerate(more) if seconds == 2], [0, (len(slides) + 1) // 2])
        self.assertEqual(sum(more), 4)

    def test_the_words_are_larger_when_there_are_more_pictures(self):
        one, found = step(1, "체결", "볼트를 대각선 순서로 나누어 조인다. " * 6), [Picture(no, (0, 0, 4, 3), "") for no in (1, 2, 3)]
        sizes = [max(tall for paper in papers(video.slides_of(one, found[:count])) for text, *_, tall in paper.texts if "볼트" in text) for count in (1, 3)]
        self.assertLess(*sizes)

    def test_a_very_long_title_is_alone_on_the_first_slide(self):
        found = [Picture(1, (0, 0, 4, 3), "")]
        long, short = (video.slides_of(step(1, title, "조인다."), found) for title in ("아주긴제목" * 40, "가"))
        self.assertEqual([slide.pictures for slide in long], [[], short[0].pictures])

    def test_the_caution_comes_before_the_work(self):
        for one in (PANEL[0], PANEL[1], PANEL[5]):
            text = written(one)[0]
            self.assertLess(text.index("주의사항"), text.index(one["detail"].splitlines()[-1][:8]))
        self.assertNotIn("주의사항", written(PANEL[2])[0])

    def test_lines_already_shown_are_not_repeated(self):
        one = step(1, "전원 차단", "1. 전원 차단\n공구: 검전기\n손을 뗀다.\n주 차단기를 내린다.", tool="검전기", spec="AC 220 V", caution="손을 뗀다.")
        self.assertEqual(video.contents(one), [("cells", [("규격", "AC 220 V"), ("공구", "검전기")]), ("text", "주 차단기를 내린다.")])

    def test_labels_and_times(self):
        self.assertEqual(video.contents(step(1, "가", "공구: 토크 렌치 | 니퍼 | 토크: 12 N·m\n오전 10:30에 시작한다.\n다음을 확인한다: 배선\n비율 1:10 | 물")),
                         [("cells", [("공구", "토크 렌치 | 니퍼"), ("토크", "12 N·m")]), ("text", "오전 10:30에 시작한다."), ("text", "다음을 확인한다: 배선"), ("text", "비율 1:10 | 물")])

    def test_letters_missing_from_the_font_are_replaced(self):
        self.assertEqual(video.clean("−10 ℃, 12 N⋅m, ⌀8, 𝑀8, ❷ ⚠ 가"), "-10 ℃, 12 N·m, Ø8, M8, ② ※ 가")

    def test_a_missing_font_is_explained(self):
        video.font.cache_clear()
        self.addCleanup(video.font.cache_clear)
        with mock.patch.object(video, "FONTS", [(Path("없는 글꼴.ttf"),) * 2]), self.assertRaisesRegex(ValueError, "맑은 고딕"):
            video.slides_of(PANEL[0])

    def test_longer_text_is_shown_longer(self):
        short, long = (video.slides_of(step(1, "가", text))[0].seconds for text in ("조인다.", "볼트를 대각선 순서로 두 번에 나누어 끝까지 조이고 표시한다. " * 3))
        self.assertEqual(short, video.SHORTEST)
        self.assertTrue(short < long <= video.LONGEST)


class FileTest(unittest.TestCase):
    def make(self, steps):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path, said = Path(folder.name) / "영상.mp4", []
        with mock.patch.object(connect, "client", side_effect=AssertionError("모델을 부르지 않는다")):
            return connect.make_content(MANUAL, steps, str(path), said.append), path, said

    @unittest.skipUnless(find_spec("av"), "영상을 만드는 av가 없음(requirements.txt)")
    def test_scenes_match_the_file(self):
        import av
        made, path, said = self.make(PANEL)
        scenes = made["scenes"]
        self.assertEqual([one["no"] for one in scenes], [1, 2, 3, 4, 5, 7])
        self.assertEqual(scenes[0]["start"], video.INTRO)
        self.assertEqual([one["end"] for one in scenes], [one["start"] for one in scenes[1:]] + [made["seconds"]])
        with av.open(str(path)) as file:
            stream = file.streams.video[0]
            codec = stream.codec_context
            self.assertEqual((codec.name, codec.pix_fmt, codec.width, codec.height), ("h264", "yuv420p", video.WIDTH, video.HEIGHT))
            self.assertAlmostEqual(float(stream.duration * stream.time_base), made["seconds"], 2)
            keys = {round(float(packet.pts * packet.time_base), 2) for packet in file.demux(stream) if packet.is_keyframe}
        self.assertLessEqual({round(one["start"], 2) for one in scenes}, keys)  # 장면을 누르면 바로 옮겨 간다
        data = path.read_bytes()
        self.assertLess(data.find(b"moov"), data.find(b"mdat"))  # 다 받기 전에 재생을 시작할 수 있다
        self.assertEqual((*said[:2], said[-1]), ("퀴즈를 만드는 중", "원문에서 그림을 찾는 중", "영상을 그리는 중 · 8장 가운데 8번째"))
        self.assertEqual(len(made["quiz"]), 6)

    @unittest.skipUnless(find_spec("av"), "영상을 만드는 av가 없음(requirements.txt)")
    def test_every_scene_shows_the_pictures_of_its_step(self):
        import av
        made, path, _ = self.make(PANEL)
        with av.open(str(path)) as file:
            file.streams.video[0].codec_context.skip_frame = "NONKEY"  # 장마다 첫 프레임만 본다
            shots = [(float(frame.pts * frame.time_base), frame.to_image().resize((64, 36))) for frame in file.decode(video=0)]
        green = [(at, sum(g > r + 60 and g > b + 40 for r, g, b in (image.getpixel((x, y)) for x in range(64) for y in range(36))) / 64 / 36) for at, image in shots]
        self.assertFalse([at for at, share in green if at < video.INTRO and share])
        for scene in made["scenes"]:
            self.assertGreater(min(share for at, share in green if scene["start"] <= at < scene["end"]), 0.08, scene)

    def test_the_picture_of_a_step_that_is_left_out_is_not_shown(self):
        pdf = placed_pdf([("글", 50, 80, "1. 전원 차단"), ("그림", 50, 110, 250, 260, PHOTO), ("글", 50, 300, "2. 시험"), ("그림", 50, 330, 250, 480, PHOTO)])
        shown, held = (step(no, title, "", locator="PDF 1쪽") for no, title in ((1, "전원 차단"), (2, "시험")))
        with mock.patch.object(video, "encode"), mock.patch.object(video, "slides_of", wraps=video.slides_of) as slides:
            video.make({**MANUAL, "pdf": pdf, "left_out": [held]}, [shown], "")
        self.assertEqual([round(one.box[3]) for one in slides.call_args.args[1]], [260])

    def test_pictures_chosen_by_the_manager(self):
        """고른 그림은 그 차례대로, 빈 목록이면 없이, 고르지 않은 단계는 모든 단계의 글 자리를 보고 찾은 그림으로 만든다."""
        pdf = placed_pdf([("글", 50, 80, "1. 전원 차단"), ("그림", 50, 110, 250, 260, PHOTO), ("글", 50, 300, "2. 시험"), ("그림", 50, 330, 250, 480, PHOTO), ("글", 50, 520, "3. 정리"), ("그림", 50, 550, 250, 700, PHOTO)])
        steps = [step(no, title, "", locator="PDF 1쪽") for no, title in ((1, "전원 차단"), (2, "시험"), (3, "정리"))]

        def used(*chosen):
            some = [one if places == "없음" else {**one, "picture_places": places} for one, places in zip(steps, chosen)]
            with mock.patch.object(video, "encode", side_effect=lambda path, images: list(images)), mock.patch.object(video, "slides_of", wraps=video.slides_of) as slides:
                video.make({**MANUAL, "pdf": pdf}, some, "")
            return [[round(one.box[3]) for one in call.args[1]] for call in slides.call_args_list]

        self.assertEqual(used("없음", None, "없음"), [[260], [480], [700]])
        self.assertEqual(used([(1, (50, 550, 250, 700), "나"), (1, (50, 110, 250, 200), "")], "없음", []), [[700, 200], [480], []])
        self.assertEqual(used([], [], []), [[], [], []])
        with self.assertLogs(level="WARNING"):
            self.assertEqual(used([(9, (0, 0, 9, 9), "없는 쪽"), (1, (500, 800, 900, 900), "쪽을 벗어남"), (1, (0, 0, 595, 1), "")], None, "없음"), [[842, 1], [480], [700]])

    def test_a_missing_program_is_explained(self):
        with mock.patch.dict("sys.modules", {"av": None}), self.assertRaisesRegex(ValueError, "서버를 다시 켜 주세요"):
            self.make(PANEL)


if __name__ == "__main__":
    unittest.main()

"""LLM 담당의 기능을 불러오는 자리. 문서 정리, 퀴즈, 영상은 여기서 만들지 않는다.

LLM 담당이 ai/ai/connect.py에 아래 함수를 만들면 서버를 다시 켤 때 저절로 연결된다. 둘은 따로 연결되고, make_steps가 먼저 있어야 한다.
    make_steps(pdf, sections, progress)                → {'steps': [...], 'note': ''}
    make_content(manual, steps, video_path, progress)  → {'scenes': [...], 'quiz': [...], 'seconds': 123.4}
                 manual은 {'name', 'version', 'pdf', 'left_out'}. pdf는 원문 파일, left_out은 보류하거나 지워서 넣지 않는 단계들이다
                 steps의 picture_places는 그 단계에 넣을 그림 [(쪽, (x0, y0, x1, y1), 이름), ...]이다. []이면 일부러 모두 뺀 것이고, 없으면 make_content가 찾는다
없거나 AI가 꺼져 있으면 올린 PDF는 'AI 연결 대기'로 남고, 자료 폴더의 sample 안에 있는 예시 자료로 나머지 화면을 확인한다.
스캔 쪽은 ai/ai/llm/pdf_vision.py의 지시문과 connect.client()의 모델로 읽는다. 그 파일이 없으면 읽지 않고 어느 쪽인지 알린다.
find_pictures(pdf, steps)도 있으면 정리한 단계에 원문 그림을 넣는다. 단계 순서대로, 단계마다 [(쪽, (x0, y0, x1, y1), 이름), ...]을 돌려준다.
"""
import importlib
import json
import logging
import shutil
from functools import lru_cache
from importlib.util import find_spec
from typing import Annotated

from pydantic import AfterValidator, BaseModel, Field, ValidationError

from store import DATA, clean
from values import flat

try:
    from ai.llm import pdf_vision as vision
except ImportError:  # LLM 담당의 그림 읽기가 아직 없다
    vision = None
try:
    from ai import rag
    from ai.llm import pdf_parts
except ImportError:  # LLM 담당의 나누기 규칙이 아직 없다
    rag = pdf_parts = None
IMAGE_SUFFIX = getattr(vision, 'IMAGE_LOCATOR_SUFFIX', ' 이미지 판독')  # 그림에서 읽은 글의 원문 위치 끝에 붙는다

MAX_SECONDS = 999999  # 데이터베이스의 시각 칸이 담는 가장 큰 초
SAMPLE = DATA / 'sample'  # manual.pdf, info.json, steps.json, content.json, video.mp4


class LlmError(ValueError):
    """관리자 화면에 그대로 보여 줄 문구."""


class UnreadImage(ValueError):
    """그림 한 쪽을 읽지 못했다. 나머지 쪽은 계속 읽고, 내용 확인 화면에 까닭을 보여 준다."""


MAX_PICTURES = 50
# wisync.manual_pictures의 picture_id들. 겹친 번호는 하나만 남긴다
PictureIds = Annotated[list[Annotated[int, Field(ge=1)]], Field(max_length=MAX_PICTURES), AfterValidator(lambda numbers: list(dict.fromkeys(numbers)))]


class Step(BaseModel):
    title: str = Field(max_length=200)
    detail: str = Field(max_length=16000)
    part: str = Field('', max_length=4000)
    tool: str = Field('', max_length=4000)
    spec: str = Field('', max_length=4000)
    condition: str = Field('', max_length=4000)
    direction: str = Field('', max_length=4000)
    caution: str = Field('', max_length=4000)
    quote: str = Field(max_length=16000)
    locator: str = Field(max_length=100)
    image: str = Field('', max_length=200)  # 작업 사진 이름. pictures와 다른 칸이다
    pictures: PictureIds = []  # 이 단계의 그림 번호들
    no_pictures: bool = False  # 관리자가 그림을 일부러 모두 뺐다. pictures가 비었는데 이것도 아니면 아직 찾지 못한 단계다. 서버가 정한다(reviews.py)
    ordered: bool = False
    issues: list[str] = Field([], max_length=50)
    holds: dict[str, str] = {}
    confirmed: dict[str, str] = {}


class Outline(BaseModel):
    steps: list[Step] = Field(min_length=1, max_length=5000)
    note: str = ''


class Scene(BaseModel):
    no: int
    start: float
    end: float


class Question(BaseModel):
    prompt: str = Field(min_length=1)
    choices: list[str] = Field(min_length=2)
    correct: int = Field(ge=0)
    explanation: str = ''
    step: int


class Content(BaseModel):
    scenes: list[Scene]
    quiz: list[Question] = Field(min_length=1, max_length=100)
    seconds: float = Field(ge=0.01, le=MAX_SECONDS)


def load():
    if not find_spec('ai.connect'):
        print('LLM: 연결 대기 (ai/ai/connect.py가 아직 없어요). 올린 PDF는 연결될 때까지 기다려요.', flush=True)
        return None
    try:
        module = importlib.import_module('ai.connect')
        if callable(getattr(module, 'make_steps', None)):
            print('LLM: 연결됐어요.', flush=True)
            return module
    except Exception:
        logging.exception('LLM: ai/ai/connect.py를 불러오지 못했어요. 고치고 서버를 다시 켜 주세요.')
    return None


module = load()
can_generate = callable(getattr(module, 'make_content', None))


def can_make(mode):
    """승인한 매뉴얼로 영상·퀴즈를 만들 수 있는지. 예시 자료는 LLM 담당의 기능이 없어도 된다."""
    return can_generate or mode == 'sample'


def broken(why, step=None, say=''):
    """LLM 담당의 기능이 준 값이 'LLM 연결 형식'과 다르다. 자세한 까닭은 서버 창에만 남기고 화면에는 할 일을 알려 준다."""
    logging.error('LLM 결과의 형식이 맞지 않아요: %s', why)
    if say:
        return LlmError(say)
    if step:
        return LlmError(f'AI가 정리한 {step}단계에 빠지거나 잘못된 내용이 있어요. 다시 시도해 주세요.')
    return LlmError('AI가 만든 내용에 빠지거나 잘못된 곳이 있어요. 다시 해도 안 되면 서버 담당자에게 알려 주세요.')


def shaped(kind, result):
    try:
        return clean(kind.model_validate(result).model_dump())
    except ValidationError as err:
        first = err.errors()[0]
        where = first['loc']
        step = where[1] + 1 if len(where) > 1 and where[0] == 'steps' and isinstance(where[1], int) else None
        raise broken(f"{'.'.join(map(str, where)) or '전체'} ({first['msg']})", step) from None


def call(function, *args):
    """LLM 담당 코드가 ValueError('문구')를 내면 그 문구를 화면에 보여 주고, 다른 오류는 서버 창에 남긴다."""
    try:
        return function(*args)
    except ValueError as err:
        logging.warning('LLM 오류: %s', err, exc_info=True)
        raise LlmError(str(err) or 'AI가 결과를 만들지 못했어요.') from err
    except Exception as err:
        logging.exception('LLM 오류')
        raise LlmError('AI가 결과를 만들지 못했어요. 계속 안 되면 서버 담당자에게 알려 주세요.') from err


AI_OFF = ('connection', 'missing_model', 'http_404')  # 다음 쪽도 모두 실패한다. 404는 모델이 설치되지 않았을 때 온다
IMAGE_ERRORS = {'timeout': '답이 너무 오래 걸려 멈췄어요.', 'incomplete': '글이 너무 많아 답이 중간에 끊겼어요.',
                'schema': '답의 형식이 맞지 않거나 줄이 너무 많아요.', 'response': 'AI가 빈 답이나 잘못된 답을 보냈어요.'}


def is_on():
    """올린 PDF를 지금 정리할 수 있는가. 꺼진 것이 아닌 오류는 정리할 때 화면에 알린다."""
    if not module:
        return False
    try:
        module.client().check_model()
    except Exception as err:
        return getattr(err, 'code', '') not in AI_OFF
    return True


def place_of(section):
    """기억해 둘 수 있게 글자열로만 적은 section: (위치, 글, 표의 칸 자리)"""
    return section['locator'], section['text'], section.get('grid', '')


def section_of(locator, text, grid=''):
    return {'locator': locator, 'text': text, **({'grid': grid} if grid else {})}


@lru_cache(5000)
def cut(title, detail, quote, caution, locator, text, grid=''):
    """단계의 (내용, 주의사항)을 AI 매뉴얼 도우미와 같은 규칙으로 나눈다. 검토 화면을 열고 저장할 때마다 모든 단계를 쓰므로 기억해 둔다."""
    step = {'title': title, 'detail': detail, 'quote': quote, 'caution': caution}
    split, source = rag.divided(step, text and section_of(locator, text, grid)), flat(quote + caution)
    # 원문에 없는 문장은 사람이 내용에 적은 것이라 옮기지 않는다
    same = all(flat(line) in source for line in split['caution'].splitlines())
    return (split['detail'], split['caution']) if same else (detail, caution)


def divided(outline, sections):
    """예전에 정리한 단계는 내용에 제목과 주의사항이 섞여 있다. 저장된 글은 두고, 읽을 때 나눈다."""
    outline = [{'pictures': [], 'no_pictures': False, **step} for step in outline]  # 그림 칸이 생기기 전에 저장한 단계
    if not hasattr(rag, 'divided'):
        return outline
    places, result = {section['locator']: place_of(section) for section in sections}, []
    for step in outline:
        detail, caution = cut(*(step[key] for key in ('title', 'detail', 'quote', 'caution')), *places.get(step['locator'], (step['locator'], None)))
        result.append({**step, 'detail': detail, 'caution': caution})
    return result


@lru_cache(8)
def carried_in(*places):
    """{위치: 앞 쪽에서 이어진 표}. 문서 전체를 읽어야 해서 긴 문서는 1초쯤 걸린다. places는 place_of들."""
    return pdf_parts.carried_tables([section_of(*place) for place in places])


def source_of(sections):
    """단계의 원문 근거를 분석할 때와 같은 규칙으로 제목·내용·주의사항으로 나누는 함수(values.differences에 준다). 규칙이 없으면 늘 None을 준다."""
    places, carried = {section['locator']: section for section in sections}, {}

    def source(step):
        section = places.get(step['locator'])
        if not section or not hasattr(pdf_parts, 'carried_tables'):
            return None
        if not carried:  # 쓰지 않을 때도 있어 처음 쓸 때 찾는다
            carried.update(carried_in(*map(place_of, sections)))
        return pdf_parts.parts_of(section, step['quote'], step['caution'], carried=carried[step['locator']])

    return source


def lesson_title(step):
    """교육 자료에 쓸 제목. 승인한 제목은 원문 그대로라, 고친 내용과 값이 어긋나면 내용의 첫 줄을 쓴다."""
    show = getattr(rag, 'shown_title', None)
    return show(step) if show else step['title']


def can_read_images():
    return bool(module and vision and callable(getattr(module, 'client', None)))


def read_image(source, number, text):
    """스캔 쪽에서 읽은 글 줄 목록. text는 그 쪽에서 이미 꺼낸 글이다. AI가 꺼져 있으면 단계를 정리할 때와 같은 문구로 알린다."""
    try:
        image = vision.page_image(source, number)
    except Exception:
        logging.exception('%s쪽을 그림으로 바꾸지 못했어요.', number)
        image = None
    if not image:
        raise UnreadImage('쪽을 그림으로 바꾸지 못했어요.')
    try:
        return module.client().run_image(vision.PROMPT, {'page': number, 'text_layer': text[:3000]}, image, vision.ImageText).lines
    except Exception as err:
        code = getattr(err, 'code', '')
        if code in AI_OFF:
            raise LlmError(str(module.ManualError('model_unavailable'))) from err
        logging.warning('%s쪽의 그림을 읽지 못했어요: %s', number, code or type(err).__name__)
        raise UnreadImage(IMAGE_ERRORS.get(code, 'AI가 읽지 못했어요.')) from err


def outline_of(pdf, sections, progress):
    return shaped(Outline, call(module.make_steps, pdf, sections, progress))


def pictures_of(pdf, steps):
    """단계마다 찾은 그림 [(쪽, 자리, 이름), ...]. LLM 담당의 기능이 아직 없으면 None."""
    find = getattr(module, 'find_pictures', None)
    if not callable(find):
        return None
    found = call(find, pdf, [{**step, 'no': number} for number, step in enumerate(steps, 1)])
    if not isinstance(found, (list, tuple)) or len(found) != len(steps) or not all(isinstance(some, (list, tuple)) for some in found):
        raise broken(f'find_pictures는 단계 {len(steps)}개의 그림 목록을 단계 순서대로 돌려줘야 해요.')
    return found


def content_of(manual, steps, video, progress, sample=False):
    """영상은 video 자리에 mp4 파일로 만들어지고, 장면 시간과 퀴즈는 확인해서 돌려준다."""
    result = shaped(Content, sample_content(steps, video) if sample else
                    call(module.make_content, manual, steps, str(video), progress))
    numbers = [step['no'] for step in steps]
    if [scene['no'] for scene in result['scenes']] != numbers:
        raise broken('영상 장면이 승인한 단계와 달라요.')
    for scene in result['scenes']:
        if not 0 <= scene['start'] <= scene['end'] <= MAX_SECONDS:  # 데이터베이스의 규칙(007)과 같다
            raise broken(f"{scene['no']}단계 장면의 시각이 맞지 않아요. start {scene['start']}, end {scene['end']}",
                         say=f"AI가 만든 영상에서 {scene['no']}단계 장면의 시작과 끝 시각이 맞지 않아요. 다시 만들어 주세요. 계속 안 되면 서버 담당자에게 알려 주세요.")
    for number, one in enumerate(result['quiz'], 1):
        if one['correct'] >= len(one['choices']) or len(set(one['choices'])) < len(one['choices']) or one['step'] not in numbers \
                or not all(text.strip() for text in (one['prompt'], *one['choices'])):
            raise broken(f'퀴즈 {number}번의 문제, 보기, 정답 번호, 단계를 확인해 주세요.')
    if not video.is_file() or not video.stat().st_size:
        raise broken('영상 파일이 없거나 비어 있어요.')
    return result


# ---- 예시 자료 ----
def sample_ready():
    return all((SAMPLE / name).is_file() for name in ('manual.pdf', 'info.json', 'steps.json', 'content.json', 'video.mp4'))


def sample_json(name):
    return json.loads((SAMPLE / name).read_text(encoding='utf-8'))


def sample_outline():
    return shaped(Outline, sample_json('steps.json'))


def sample_content(steps, video):
    ready = sample_json('content.json')
    numbers = {step['no'] for step in steps}
    if not numbers <= {scene['no'] for scene in ready['scenes']}:
        raise LlmError('예시 자료는 단계를 더 넣으면 영상을 만들 수 없어요. 예시를 지우고 다시 넣어 주세요.')
    shutil.copyfile(SAMPLE / 'video.mp4', video)
    return {**ready, 'scenes': [scene for scene in ready['scenes'] if scene['no'] in numbers],
            'quiz': [one for one in ready['quiz'] if one['step'] in numbers]}

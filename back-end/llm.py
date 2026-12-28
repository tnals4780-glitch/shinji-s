"""LLM 담당의 기능을 불러오는 자리. 문서 정리, 퀴즈, 영상은 여기서 만들지 않는다.

LLM 담당이 ai/ai/connect.py에 아래 함수를 만들면 서버를 다시 켤 때 저절로 연결된다. 둘은 따로 연결되고, make_steps가 먼저 있어야 한다.
    make_steps(pdf, sections, progress)                → {'steps': [...], 'note': ''}
    make_content(manual, steps, video_path, progress)  → {'scenes': [...], 'quiz': [...], 'seconds': 123.4}
단계는 제목(title), 내용(detail), 주의사항(caution)으로 나뉜다. 제목과 주의사항은 원문 그대로 쓰고, 주의사항만 있는 단계는 내용이 빈 글자다.
없어도 되는 함수: read_image(pdf, page, text) → {'locator': ..., 'text': ...}는 쪽의 그림에만 있는 글을 읽고, check()는 AI가 켜져 있는지 본다.
make_steps가 없거나 AI가 꺼져 있으면(ConnectionError) 올린 PDF는 'AI 연결 대기'로 남아 기다린다.
그동안 자료 폴더의 sample 안에 있는 예시 자료로 나머지 화면을 확인한다.
"""
import importlib
import json
import logging
import shutil
from importlib.util import find_spec

from pydantic import BaseModel, Field, ValidationError

from store import DATA, clean

MAX_SECONDS = 999999  # 데이터베이스의 시각 칸이 담는 가장 큰 초
SAMPLE = DATA / 'sample'  # manual.pdf, info.json, steps.json, content.json, video.mp4


class LlmError(ValueError):
    """관리자 화면에 그대로 보여 줄 문구."""


class AiOff(LlmError):
    """AI가 꺼져 있다. 올린 PDF는 실패가 아니라 AI가 켜질 때까지 기다린다."""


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
    image: str = Field('', max_length=200)
    ordered: bool = False
    issues: list[str] = Field([], max_length=50)
    holds: dict[str, str] = {}
    confirmed: dict[str, str] = {}


class Section(BaseModel):
    locator: str = Field(min_length=1, max_length=100)
    text: str = ''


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
        return LlmError(f'AI가 정리한 {step}단계에 빠지거나 잘못된 내용이 있어요. 매뉴얼을 다시 올려 주세요.')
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
    except ConnectionError as err:
        raise AiOff('AI가 꺼져 있어요. 서버 PC에서 AI를 켜 주세요.') from err
    except ValueError as err:
        logging.warning('LLM 오류: %s', err, exc_info=True)
        raise LlmError(str(err) or 'AI가 결과를 만들지 못했어요.') from err
    except Exception as err:
        logging.exception('LLM 오류')
        raise LlmError('AI가 결과를 만들지 못했어요. 계속 안 되면 서버 담당자에게 알려 주세요.') from err


def is_on():
    """올린 PDF를 지금 정리할 수 있는가. 꺼진 것이 아닌 오류는 정리할 때 화면에 알린다."""
    try:
        getattr(module, 'check', lambda: None)()
    except ConnectionError:
        return False
    except Exception:
        logging.warning('AI가 켜져 있는지 확인하지 못했어요.', exc_info=True)
    return bool(module)


def read_image(pdf, page, text):
    """쪽의 그림에만 있는 글 {locator, text}. 읽는 기능이 없으면 None."""
    function = getattr(module, 'read_image', None)
    return shaped(Section, call(function, pdf, page, text)) if function else None


def outline_of(pdf, sections, progress):
    return shaped(Outline, call(module.make_steps, pdf, sections, progress))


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

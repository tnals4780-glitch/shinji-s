"""Local-only chat and structured inference shared by WI-sync agents."""
import asyncio
import base64
import json
import math
import re
import threading
from pathlib import Path
from typing import Any, TypeVar

import httpx
from pydantic import BaseModel

from ai.llm.pdf_retrieval import (
    STEP_PROMPT, ground_pdf_step_spans, merge_pdf_step_recovery, missing_numbered_step_input,
    prepare_pdf_step_input,
)

Result = TypeVar("Result", bound=BaseModel)
# One model serves text, PDF, RAG and image review so Ollama never swaps models between them.
DEFAULT_MODEL = "qwen3.5:9b"
# Qwen3 family (qwen3, qwen3.5, qwen3-vl) templates may emit a reasoning prefix even with think=False.
_THINKING_FAMILY = re.compile(r"qwen3(?:[.:-]|$)")
# Keep the model in memory between calls; Ollama unloads it after 5 minutes by default and a cold 9B load can pass the timeout.
KEEP_ALIVE = "30m"
WARM_UP_TIMEOUT = 300


class LocalModelError(ValueError):
    def __init__(self, message: str, *, code: str = "model_error"):
        super().__init__(message)
        self.code = code
        self.partial = None  # 빠진 번호를 다시 묻다가 실패했을 때: (첫 응답의 결과, 다시 물은 행 번호)


class LocalModel:
    """Compatibility client for local OpenAI-compatible chat servers."""

    endpoint = "/v1/chat/completions"

    def __init__(self, port: int = 11435, model: str = DEFAULT_MODEL, *,
                 timeout: float = 110, transport: httpx.BaseTransport | None = None):
        if type(port) is not int or not 1 <= port <= 65535:
            raise ValueError("Invalid local model port")
        if (not isinstance(model, str) or not re.fullmatch(r"[\w][\w./:-]*", model)
                or "cloud" in re.split(r"[-:./_]", model.lower())):
            raise ValueError("Expected a local model name")
        if (isinstance(timeout, bool) or not isinstance(timeout, (int, float))
                or not math.isfinite(timeout) or timeout <= 0):
            raise ValueError("Invalid model timeout")
        self._base_url = f"http://127.0.0.1:{port}"
        self.url = self._base_url + self.endpoint
        self.model = model
        self.timeout = timeout
        self._transport = transport
        self._usage = threading.local()

    def last_usage(self) -> dict | None:
        """Token counts of this thread's latest chat response, for callers that check truncation."""
        return getattr(self._usage, "value", None)

    def _record_usage(self, body: dict, payload: dict) -> None:
        usage = body.get("usage") if isinstance(body.get("usage"), dict) else {}
        self._usage.value = {
            "prompt_eval_count": body.get("prompt_eval_count", usage.get("prompt_tokens")),
            "eval_count": body.get("eval_count", usage.get("completion_tokens")),
            "done_reason": body.get("done_reason", (body.get("choices") or [{}])[0].get("finish_reason")
                                    if isinstance(body.get("choices"), list) else None),
            "num_ctx": (payload.get("options") or {}).get("num_ctx"),
        }

    def _payload(self, messages: list[dict], schema: dict | None) -> dict:
        body = {"model": self.model, "messages": messages, "temperature": 0, "stream": False}
        if schema is not None:
            messages[0]["content"] += "\nReturn only JSON conforming to: " + json.dumps(schema, ensure_ascii=False)
            body["response_format"] = {"type": "json_object"}
        return body

    def _content(self, body: dict) -> str:
        choice = body["choices"][0]
        if choice.get("finish_reason") not in (None, "stop"):
            raise LocalModelError("응답이 중단됐습니다. 입력을 나눠 주세요.", code="incomplete")
        return choice["message"]["content"]

    def _send(self, method: str, path: str, *, timeout: float, **kwargs) -> httpx.Response:
        try:
            with httpx.Client(trust_env=False, follow_redirects=False, timeout=timeout,
                              transport=self._transport) as client:
                response = client.request(method, self._base_url + path, **kwargs)
                response.raise_for_status()
                return response
        except httpx.TimeoutException:
            raise LocalModelError("로컬 모델 응답 시간이 초과됐습니다.", code="timeout") from None
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            raise LocalModelError(f"로컬 모델 요청 실패 (HTTP {status}). 모델과 서버 설정을 확인하세요.",
                                  code=f"http_{status}") from None
        except httpx.HTTPError:
            raise LocalModelError("로컬 AI 서버 연결을 확인하세요.", code="connection") from None

    def _request(self, system: str, user: str, schema: dict | None, *, images=None) -> str:
        if not all(isinstance(text, str) and text.strip() for text in (system, user)):
            raise LocalModelError("빈 지시문이나 입력은 사용할 수 없습니다.", code="input")
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        if images:
            messages[1]["images"] = [base64.b64encode(image).decode("ascii") for image in images]
        payload = self._payload(messages, schema)
        self._usage.value = None
        response = self._send("POST", self.endpoint, timeout=self.timeout, json=payload)
        try:
            body = response.json()
            if isinstance(body, dict):
                self._record_usage(body, payload)
            text = self._content(body)
        except LocalModelError:
            raise
        except (KeyError, TypeError, IndexError, AttributeError, ValueError):
            raise LocalModelError("서버 응답 형식이 올바르지 않습니다.", code="response") from None
        if not isinstance(text, str) or not text.strip():
            raise LocalModelError("모델의 텍스트 응답이 비어 있습니다.", code="response")
        return text

    def chat(self, system: str, user: str) -> str:
        return self._request(system, user, None)

    def run(self, prompt: Path, data: Any, schema: type[Result]) -> Result:
        """Pass source data only as a user message. Prompt paths are application-owned."""
        if prompt != STEP_PROMPT:
            return self._run_structured(prompt, data, schema)
        data, blocked_starts = prepare_pdf_step_input(data)
        if not data["lines"]:
            return schema.model_validate({"steps": []}, strict=True)
        result = self._run_structured(prompt, data, schema)
        steps = ground_pdf_step_spans(result.steps, data, blocked_starts)
        if retry := missing_numbered_step_input(steps, data):
            retry, retry_blocked = prepare_pdf_step_input(retry)
        if retry and retry["lines"]:
            try:
                prompted = self._run_structured(prompt, retry, schema)
            except LocalModelError as exc:
                exc.partial = result.model_copy(update={"steps": steps}), [row["id"] for row in retry["lines"]]
                raise
            recovered = ground_pdf_step_spans(prompted.steps, retry, retry_blocked)
            steps = merge_pdf_step_recovery(steps, recovered, retry)
        return result.model_copy(update={"steps": steps})

    def _run_structured(self, prompt: Path, data: Any, schema: type[Result]) -> Result:
        try:
            system = prompt.read_text(encoding="utf-8-sig")
            user = json.dumps(data, ensure_ascii=False, allow_nan=False)
        except (OSError, ValueError, TypeError):
            raise LocalModelError("프롬프트 파일과 JSON 입력을 확인하세요.", code="input") from None
        text = self._request(system, user, schema.model_json_schema())
        try:
            return schema.model_validate_json(text, strict=True)
        except ValueError:
            # Validation errors may contain proprietary source text.
            raise LocalModelError("모델 출력이 요구한 JSON 구조와 다릅니다.", code="schema") from None

    async def arun(self, prompt: Path, data: Any, schema: type[Result]) -> Result:
        return await asyncio.to_thread(self.run, prompt, data, schema)


class OllamaClient(LocalModel):
    """Native Ollama chat using constrained JSON output for agent calls."""

    endpoint = "/api/chat"
    # Extra sampling options (e.g. {"temperature": 0.7, "seed": n}) so a regenerated quiz differs from the last one.
    sampling: dict = {}

    def run_image(self, prompt: Path, data: Any, image: bytes, schema: type[Result]) -> Result:
        try:
            system = prompt.read_text(encoding="utf-8-sig")
            user = json.dumps(data, ensure_ascii=False, allow_nan=False)
            # Validate locally because this runner can fail with multimodal grammar constraints.
            system += "\nReturn only a JSON object matching this schema: " + json.dumps(schema.model_json_schema(), ensure_ascii=False)
            raw = self._request(system, user, None, images=[image]).strip()
            if raw.startswith("```") and raw.endswith("```"):
                raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.I)
            elif not raw.startswith("{") and "{" in raw and "}" in raw:
                raw = raw[raw.index("{"):raw.rindex("}") + 1]
            return schema.model_validate_json(raw, strict=True)
        except LocalModelError:
            raise
        except (OSError, ValueError, TypeError):
            raise LocalModelError("이미지 검수 결과 형식을 확인해 주세요.", code="schema") from None

    def check_model(self) -> None:
        """Check installation without loading the model into GPU memory."""
        response = self._send("GET", "/api/tags", timeout=min(self.timeout, 5))
        try:
            models = response.json()["models"]
            if not isinstance(models, list):
                raise TypeError
            names = [entry["name"] for entry in models]
        except (KeyError, TypeError, ValueError):
            raise LocalModelError("Ollama 모델 목록을 확인할 수 없습니다.", code="response") from None
        if self.model not in names:
            raise LocalModelError("설정한 모델이 설치되지 않았습니다.", code="missing_model")

    def warm_up(self, timeout: float = WARM_UP_TIMEOUT) -> None:
        """Load the model without a prompt so the first real request does not pay the load time."""
        self._send("POST", "/api/generate", timeout=max(timeout, self.timeout),
                   json={"model": self.model, "keep_alive": KEEP_ALIVE, "stream": False})

    def _payload(self, messages: list[dict], schema: dict | None) -> dict:
        body = {"model": self.model, "messages": messages, "stream": False, "think": False, "keep_alive": KEEP_ALIVE,
                "options": {"temperature": 0, "num_ctx": 4096, **self.sampling}}
        if schema is not None:
            body["format"] = schema
        return body

    def _content(self, body: dict) -> str:
        if body.get("done") is not True or body.get("done_reason") not in (None, "stop"):
            raise LocalModelError("응답이 중단됐습니다. 입력을 나눠 주세요.", code="incomplete")
        text = body["message"]["content"]
        if isinstance(text, str) and _THINKING_FAMILY.match(self.model.lower()):
            if "</think>" in text and not text.lstrip().startswith(("{", "[")):
                text = text.partition("</think>")[2].strip()
            if text.lstrip().startswith("<think>"):
                raise LocalModelError("모델이 최종 응답을 반환하지 않았습니다.", code="incomplete")
        return text

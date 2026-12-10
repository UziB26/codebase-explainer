"""Async SSE-enabled OpenAI-compatible LLM client with Spark telemetry and 35B JSON repair."""

from __future__ import annotations

import asyncio
import json
import random
import re
import uuid
from collections.abc import AsyncIterable
from dataclasses import dataclass, field
from email.utils import parsedate_to_datetime
from typing import Any, TypeVar

import httpx
from openai import APIConnectionError, APIStatusError, APITimeoutError, AsyncOpenAI
from pydantic import BaseModel, ValidationError

from app.config import Settings

TModel = TypeVar("TModel", bound=BaseModel)

SPARK_CLIENT_NAME = "codebase-explainer"
SPARK_PROMPT_VERSION = "1.0.0"

_FENCED_BLOCK_RE = re.compile(r"```(?:json|JSON)?\s*\n(.*?)```", re.DOTALL)
_THINK_TAG_RE = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)


@dataclass
class ToolCallItem:
    """Reassembled function tool call."""

    id: str
    name: str
    arguments: str
    type: str = "function"
    extra_content: dict[str, Any] | None = None

    def to_openai_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "id": self.id,
            "type": self.type,
            "function": {
                "name": self.name,
                "arguments": self.arguments,
            },
        }
        if self.extra_content:
            payload["extra_content"] = self.extra_content
        return payload


@dataclass
class LLMResponse:
    """Normalized response from either streaming (SSE) or non-streaming chat completions."""

    content: str = ""
    reasoning_content: str = ""
    tool_calls: list[ToolCallItem] = field(default_factory=list)
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    finish_reason: str | None = None

    def to_assistant_message(self) -> dict[str, Any]:
        msg: dict[str, Any] = {
            "role": "assistant",
            "content": self.content or None,
        }
        if self.tool_calls:
            msg["tool_calls"] = [tc.to_openai_dict() for tc in self.tool_calls]
        return msg


def _get_attr_or_key(obj: Any, key: str, default: Any = None) -> Any:
    """Read an attribute or dictionary key safely across SDK objects, SimpleNamespaces, and dicts."""
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(key, default)
    val = getattr(obj, key, None)
    if val is not None:
        return val
    extra = getattr(obj, "model_extra", None)
    if isinstance(extra, dict) and key in extra:
        return extra[key]
    return default


async def reassemble_sse_stream(stream: AsyncIterable[Any]) -> LLMResponse:
    """Consume an async SSE chunk stream and reassemble content, reasoning, tool_calls, and usage."""
    content_parts: list[str] = []
    reasoning_parts: list[str] = []
    tool_builders: dict[int, dict[str, Any]] = {}
    prompt_tokens = 0
    completion_tokens = 0
    total_tokens = 0
    finish_reason: str | None = None

    async for chunk in stream:
        usage = _get_attr_or_key(chunk, "usage")
        if usage is not None:
            p_tok = _get_attr_or_key(usage, "prompt_tokens")
            c_tok = _get_attr_or_key(usage, "completion_tokens")
            t_tok = _get_attr_or_key(usage, "total_tokens")
            if p_tok is not None:
                prompt_tokens = int(p_tok)
            if c_tok is not None:
                completion_tokens = int(c_tok)
            if t_tok is not None:
                total_tokens = int(t_tok)
            elif p_tok is not None or c_tok is not None:
                total_tokens = prompt_tokens + completion_tokens

        choices = _get_attr_or_key(chunk, "choices") or []
        if not choices:
            continue

        choice = choices[0]
        fr = _get_attr_or_key(choice, "finish_reason")
        if fr:
            finish_reason = str(fr)

        delta = _get_attr_or_key(choice, "delta")
        if delta is None:
            continue

        text_delta = _get_attr_or_key(delta, "content")
        if text_delta:
            content_parts.append(str(text_delta))

        reasoning_delta = _get_attr_or_key(delta, "reasoning_content") or _get_attr_or_key(
            delta, "reasoning"
        )
        if reasoning_delta:
            reasoning_parts.append(str(reasoning_delta))

        delta_tool_calls = _get_attr_or_key(delta, "tool_calls") or []
        for tc in delta_tool_calls:
            idx = int(_get_attr_or_key(tc, "index", 0) or 0)
            builder = tool_builders.setdefault(
                idx,
                {
                    "id": "",
                    "type": "function",
                    "name": "",
                    "arguments": "",
                    "extra_content": None,
                },
            )
            tc_id = _get_attr_or_key(tc, "id")
            if tc_id:
                builder["id"] = str(tc_id)
            tc_type = _get_attr_or_key(tc, "type")
            if tc_type:
                builder["type"] = str(tc_type)
            tc_extra = _get_attr_or_key(tc, "extra_content")
            if isinstance(tc_extra, dict) and tc_extra:
                builder["extra_content"] = tc_extra
            fn = _get_attr_or_key(tc, "function")
            if fn is not None:
                fn_name = _get_attr_or_key(fn, "name")
                if fn_name:
                    builder["name"] += str(fn_name)
                fn_args = _get_attr_or_key(fn, "arguments")
                if fn_args:
                    builder["arguments"] += str(fn_args)

    tool_calls = [
        ToolCallItem(
            id=builder["id"] or f"call_{idx}",
            name=builder["name"],
            arguments=builder["arguments"],
            type=builder["type"],
            extra_content=builder["extra_content"],
        )
        for idx, builder in sorted(tool_builders.items())
        if builder["name"]
    ]

    if total_tokens == 0 and (prompt_tokens or completion_tokens):
        total_tokens = prompt_tokens + completion_tokens

    return LLMResponse(
        content="".join(content_parts),
        reasoning_content="".join(reasoning_parts),
        tool_calls=tool_calls,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=total_tokens,
        finish_reason=finish_reason,
    )


def extract_json_payload(raw_text: str) -> dict[str, Any]:
    """Extract a JSON object from LLM output using reverse fenced-block scan + raw_decode.

    Specifically tuned for 35B models (`ornith-1.5-35b`) that may include reasoning prose,
    earlier illustrative snippets, or trailing notes around the final JSON block.
    """
    cleaned = _THINK_TAG_RE.sub("", raw_text or "").strip()
    if not cleaned:
        raise ValueError("Model returned empty content; expected a JSON object.")

    decoder = json.JSONDecoder()

    # 1. Reverse scan fenced code blocks (preferring the last valid JSON object block)
    fenced_blocks = _FENCED_BLOCK_RE.findall(cleaned)
    for block in reversed(fenced_blocks):
        candidate = block.strip()
        if not candidate:
            continue
        parsed = _decode_first_dict(candidate, decoder)
        if parsed is not None:
            return parsed

    # 2. Try direct parse of the entire cleaned text
    try:
        direct = json.loads(cleaned)
        if isinstance(direct, dict):
            return direct
    except json.JSONDecodeError:
        pass

    # 3. Scan `{` positions in reverse via JSONDecoder.raw_decode to recover the final JSON object
    brace_indices = [idx for idx, ch in enumerate(cleaned) if ch == "{"]
    best_obj: dict[str, Any] | None = None
    best_span = -1
    for start in brace_indices:
        try:
            obj, end = decoder.raw_decode(cleaned, start)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict):
            span = end - start
            # Prefer a top-level object (largest span; tie-break by later occurrence)
            if span >= best_span:
                best_obj = obj
                best_span = span

    if best_obj is not None:
        return best_obj

    snippet = cleaned[:300].replace("\n", " ")
    raise ValueError(f"Could not extract a valid JSON object from model output: {snippet!r}")


def _decode_first_dict(text: str, decoder: json.JSONDecoder) -> dict[str, Any] | None:
    try:
        direct = json.loads(text)
        if isinstance(direct, dict):
            return direct
    except json.JSONDecodeError:
        pass
    for idx, ch in enumerate(text):
        if ch == "{":
            try:
                obj, _ = decoder.raw_decode(text, idx)
                if isinstance(obj, dict):
                    return obj
            except json.JSONDecodeError:
                continue
    return None


def _compute_retry_delay(attempt: int, exc: Exception, base_delay: float = 1.5, max_delay: float = 30.0) -> float:
    """Compute Retry-After aware jittered exponential backoff delay in seconds."""
    response = getattr(exc, "response", None)
    headers = getattr(response, "headers", None) if response is not None else None
    if headers:
        retry_after = headers.get("retry-after") or headers.get("Retry-After")
        if retry_after:
            try:
                seconds = float(retry_after)
                if seconds >= 0:
                    return min(seconds, max_delay) + random.uniform(0.05, 0.35)
            except ValueError:
                try:
                    dt = parsedate_to_datetime(retry_after)
                    delta = dt.timestamp() - asyncio.get_event_loop().time()
                    if delta > 0:
                        return min(delta, max_delay)
                except (TypeError, ValueError):
                    pass

    exp = min(base_delay * (2**attempt), max_delay)
    return exp + random.uniform(0.1, 0.75)


class AsyncLLMClient:
    """Async OpenAI-compatible client with SSE streaming, Spark headers, and retries."""

    def __init__(
        self,
        config: Settings,
        *,
        trace_id: str | None = None,
        client: AsyncOpenAI | Any | None = None,
        max_attempts: int = 4,
    ) -> None:
        self.config = config
        self.trace_id = trace_id or str(uuid.uuid4())
        self.max_attempts = max(1, max_attempts)
        self.total_tokens: int = 0
        self._owns_client = client is None

        if client is not None:
            self._client = client
        else:
            api_key = config.LLM_API_KEY or "not-configured"
            http_client = httpx.AsyncClient(
                timeout=httpx.Timeout(
                    timeout=config.LLM_TIMEOUT_SECONDS,
                    connect=15.0,
                )
            )
            self._client = AsyncOpenAI(
                api_key=api_key,
                base_url=config.LLM_BASE_URL or None,
                max_retries=0,
                http_client=http_client,
            )

    def build_headers(self, stage: str) -> dict[str, str]:
        """Build provider-specific telemetry headers (Spark by Elenjical attribution)."""
        if not self.config.is_spark:
            return {}
        return {
            "X-Elenjical-Client": SPARK_CLIENT_NAME,
            "X-Elenjical-Prompt": f"{SPARK_CLIENT_NAME}:{stage}",
            "X-Elenjical-Prompt-Version": SPARK_PROMPT_VERSION,
            "X-Elenjical-Trace": self.trace_id,
        }

    async def close(self) -> None:
        """Close the underlying AsyncOpenAI HTTP client if owned by this wrapper."""
        if self._owns_client and hasattr(self._client, "close"):
            await self._client.close()

    async def __aenter__(self) -> AsyncLLMClient:
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.close()

    async def chat_completion(
        self,
        messages: list[dict[str, Any]],
        *,
        stage: str,
        tools: list[dict[str, Any]] | None = None,
        temperature: float = 0.1,
        max_tokens: int | None = None,
    ) -> LLMResponse:
        """Execute a chat completion request with retry backoff and optional SSE reassembly."""
        extra_headers = self.build_headers(stage)
        use_stream = self.config.resolved_stream

        kwargs: dict[str, Any] = {
            "model": self.config.LLM_MODEL,
            "messages": messages,
            "temperature": temperature,
            "stream": use_stream,
        }
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"
        if max_tokens is not None:
            kwargs["max_tokens"] = max_tokens
        if extra_headers:
            kwargs["extra_headers"] = extra_headers
        if self.config.LLM_REASONING_EFFORT:
            kwargs["extra_body"] = {"reasoning_effort": self.config.LLM_REASONING_EFFORT}
        if use_stream:
            kwargs["stream_options"] = {"include_usage": True}

        last_exc: Exception | None = None
        for attempt in range(self.max_attempts):
            try:
                raw_resp = await self._client.chat.completions.create(**kwargs)
                if use_stream:
                    result = await reassemble_sse_stream(raw_resp)
                else:
                    result = self._parse_non_stream_response(raw_resp)
                self.total_tokens += result.total_tokens
                return result
            except APIStatusError as exc:
                last_exc = exc
                is_retryable = exc.status_code == 429 or 500 <= exc.status_code < 600
                if not is_retryable or attempt >= self.max_attempts - 1:
                    raise
                delay = _compute_retry_delay(attempt, exc)
                await asyncio.sleep(delay)
            except (APITimeoutError, APIConnectionError, httpx.TimeoutException) as exc:
                last_exc = exc
                if attempt >= self.max_attempts - 1:
                    raise
                delay = _compute_retry_delay(attempt, exc)
                await asyncio.sleep(delay)

        assert last_exc is not None
        raise last_exc

    @staticmethod
    def _parse_non_stream_response(raw_resp: Any) -> LLMResponse:
        choices = _get_attr_or_key(raw_resp, "choices") or []
        content = ""
        reasoning_content = ""
        tool_calls: list[ToolCallItem] = []
        finish_reason: str | None = None

        if choices:
            choice = choices[0]
            finish_reason = _get_attr_or_key(choice, "finish_reason")
            message = _get_attr_or_key(choice, "message")
            if message is not None:
                content = str(_get_attr_or_key(message, "content") or "")
                reasoning_content = str(
                    _get_attr_or_key(message, "reasoning_content")
                    or _get_attr_or_key(message, "reasoning")
                    or ""
                )
                raw_tcs = _get_attr_or_key(message, "tool_calls") or []
                for idx, tc in enumerate(raw_tcs):
                    fn = _get_attr_or_key(tc, "function")
                    fn_name = str(_get_attr_or_key(fn, "name") or "")
                    fn_args = str(_get_attr_or_key(fn, "arguments") or "")
                    if fn_name:
                        tc_extra = _get_attr_or_key(tc, "extra_content")
                        tool_calls.append(
                            ToolCallItem(
                                id=str(_get_attr_or_key(tc, "id") or f"call_{idx}"),
                                name=fn_name,
                                arguments=fn_args,
                                type=str(_get_attr_or_key(tc, "type") or "function"),
                                extra_content=tc_extra if isinstance(tc_extra, dict) else None,
                            )
                        )

        usage = _get_attr_or_key(raw_resp, "usage")
        prompt_tokens = int(_get_attr_or_key(usage, "prompt_tokens") or 0)
        completion_tokens = int(_get_attr_or_key(usage, "completion_tokens") or 0)
        total_tokens = int(_get_attr_or_key(usage, "total_tokens") or (prompt_tokens + completion_tokens))

        return LLMResponse(
            content=content,
            reasoning_content=reasoning_content,
            tool_calls=tool_calls,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
            finish_reason=str(finish_reason) if finish_reason else None,
        )

    async def complete_structured(
        self,
        messages: list[dict[str, Any]],
        response_model: type[TModel],
        *,
        stage: str,
        json_template: dict[str, Any],
        temperature: float = 0.1,
    ) -> TModel:
        """Request a strict Pydantic v2 structured output with concrete instance template & 1 repair retry."""
        template_str = json.dumps(json_template, indent=2)
        format_instruction = (
            "Return ONLY a single valid JSON object (no markdown commentary outside the JSON) "
            "matching the exact field names and value types of this concrete example template "
            "(do NOT return a JSON Schema with 'properties'/'type' definitions):\n"
            f"```json\n{template_str}\n```"
        )

        working_messages = list(messages)
        working_messages.append({"role": "user", "content": format_instruction})

        response = await self.chat_completion(
            working_messages,
            stage=stage,
            tools=None,
            temperature=temperature,
        )

        try:
            payload = extract_json_payload(response.content)
            return response_model.model_validate(payload)
        except (ValueError, ValidationError) as first_err:
            # 1 automatic format-repair retry tuned for 35B models
            repair_messages = list(working_messages)
            repair_messages.append({"role": "assistant", "content": response.content})
            repair_messages.append(
                {
                    "role": "user",
                    "content": (
                        "Your previous JSON output failed validation with the following error:\n"
                        f"{first_err}\n\n"
                        "Please repair the JSON and output ONLY a single valid JSON object matching "
                        "the exact concrete template keys and types. Do not include any explanatory text."
                    ),
                }
            )
            repaired = await self.chat_completion(
                repair_messages,
                stage=stage,
                tools=None,
                temperature=0.0,
            )
            payload = extract_json_payload(repaired.content)
            return response_model.model_validate(payload)

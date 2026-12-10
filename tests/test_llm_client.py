"""Unit tests for Spark auto-detection, SSE chunk reassembly, and 35B JSON repair."""

from __future__ import annotations

from collections.abc import AsyncIterator
from types import SimpleNamespace
from typing import Any

import pytest
from pydantic import BaseModel

from app.config import DEFAULT_SPARK_BASE_URL, DEFAULT_SPARK_MODEL, Settings
from app.llm_client import AsyncLLMClient, extract_json_payload, reassemble_sse_stream


def test_spark_auto_detection_from_ej_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    for var in ("LLM_PROVIDER", "LLM_API_KEY", "ELENJICAL_API_KEY", "SPARK_API_KEY", "LLM_BASE_URL", "ELENJICAL_API_URL", "LLM_MODEL", "LLM_STREAM"):
        monkeypatch.delenv(var, raising=False)

    cfg = Settings(_env_file=None, LLM_API_KEY="ej_test_key_123")
    assert cfg.resolved_provider == "spark"
    assert cfg.is_spark is True
    assert cfg.LLM_BASE_URL == DEFAULT_SPARK_BASE_URL
    assert cfg.LLM_MODEL == DEFAULT_SPARK_MODEL
    assert cfg.resolved_stream is True


def test_spark_auto_detection_from_model_prefix_and_url_normalization(monkeypatch: pytest.MonkeyPatch) -> None:
    for var in ("LLM_PROVIDER", "LLM_API_KEY", "ELENJICAL_API_KEY", "SPARK_API_KEY", "LLM_BASE_URL", "ELENJICAL_API_URL", "LLM_MODEL", "LLM_STREAM"):
        monkeypatch.delenv(var, raising=False)

    cfg = Settings(
        _env_file=None,
        ELENJICAL_API_KEY="my_key",
        ELENJICAL_API_URL="https://spark.elenjical.example.com/",
        LLM_MODEL="elenjical/ornith-1.5-35b",
    )
    assert cfg.resolved_provider == "spark"
    assert cfg.LLM_API_KEY == "my_key"
    assert cfg.LLM_BASE_URL == "https://spark.elenjical.example.com/v1"
    assert cfg.LLM_MODEL == "ornith-1.5-35b"
    assert cfg.resolved_stream is True


def test_spark_attribution_headers_injected_with_shared_trace() -> None:
    cfg = Settings(_env_file=None, LLM_API_KEY="ej_123")
    client = AsyncLLMClient(cfg, trace_id="trace-abc-123", client=SimpleNamespace())

    h1 = client.build_headers("investigate")
    h2 = client.build_headers("synthesize")
    assert h1 == {
        "X-Elenjical-Client": "codebase-explainer",
        "X-Elenjical-Prompt": "codebase-explainer:investigate",
        "X-Elenjical-Prompt-Version": "1.0.0",
        "X-Elenjical-Trace": "trace-abc-123",
    }
    assert h2["X-Elenjical-Prompt"] == "codebase-explainer:synthesize"
    assert h2["X-Elenjical-Trace"] == "trace-abc-123"


async def test_sse_chunk_reassembly_tool_calls_reasoning_and_usage() -> None:
    async def _chunk_stream() -> AsyncIterator[dict[str, Any]]:
        chunks = [
            {
                "choices": [
                    {
                        "delta": {"reasoning_content": "Inspecting entry point... "},
                        "finish_reason": None,
                    }
                ]
            },
            {
                "choices": [
                    {
                        "delta": {
                            "content": "Checking routes.",
                            "tool_calls": [
                                {
                                    "index": 0,
                                    "id": "call_001",
                                    "type": "function",
                                    "function": {"name": "read_file_", "arguments": '{"file_path":'},
                                }
                            ],
                        },
                        "finish_reason": None,
                    }
                ]
            },
            {
                "choices": [
                    {
                        "delta": {
                            "tool_calls": [
                                {
                                    "index": 0,
                                    "function": {"name": "lines", "arguments": ' "src/api.py", "start_line": 1, "end_line": 20}'},
                                },
                                {
                                    "index": 1,
                                    "id": "call_002",
                                    "type": "function",
                                    "function": {"name": "search_symbol", "arguments": '{"query": "trade"}'},
                                },
                            ]
                        },
                        "finish_reason": "tool_calls",
                    }
                ]
            },
            {
                "choices": [],
                "usage": {
                    "prompt_tokens": 120,
                    "completion_tokens": 45,
                    "total_tokens": 165,
                },
            },
        ]
        for ch in chunks:
            yield ch

    resp = await reassemble_sse_stream(_chunk_stream())
    assert resp.content == "Checking routes."
    assert resp.reasoning_content == "Inspecting entry point... "
    assert resp.finish_reason == "tool_calls"
    assert resp.prompt_tokens == 120
    assert resp.completion_tokens == 45
    assert resp.total_tokens == 165
    assert len(resp.tool_calls) == 2
    assert resp.tool_calls[0].id == "call_001"
    assert resp.tool_calls[0].name == "read_file_lines"
    assert resp.tool_calls[0].arguments == '{"file_path": "src/api.py", "start_line": 1, "end_line": 20}'
    assert resp.tool_calls[1].name == "search_symbol"


def test_extract_json_payload_prefers_last_fenced_block_and_strips_think() -> None:
    raw = """
<think>Let me sketch an earlier draft: {"draft": true}</think>
Here is a rough illustration:
```json
{"draft": true}
```
And here is the final verified output:
```json
{"repo_name": "fx-engine", "count": 42}
```
Hope that helps!
"""
    parsed = extract_json_payload(raw)
    assert parsed == {"repo_name": "fx-engine", "count": 42}


def test_extract_json_payload_raw_decode_without_fences() -> None:
    raw = 'Sure! Here is the JSON payload: {"answer": "validated", "confidence": 0.95} -- end.'
    parsed = extract_json_payload(raw)
    assert parsed == {"answer": "validated", "confidence": 0.95}


async def test_complete_structured_performs_automatic_repair_retry() -> None:
    class SimpleSchema(BaseModel):
        title: str
        score: int

    responses = [
        # First attempt returns invalid type for `score`
        {
            "choices": [{"message": {"content": '{"title": "Trade Flow", "score": "not-an-int"}'}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 50, "completion_tokens": 20, "total_tokens": 70},
        },
        # Repair retry returns valid JSON
        {
            "choices": [{"message": {"content": '```json\n{"title": "Trade Flow", "score": 9}\n```'}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 80, "completion_tokens": 15, "total_tokens": 95},
        },
    ]

    class _FakeCompletions:
        def __init__(self) -> None:
            self.calls = 0

        async def create(self, **_: Any) -> dict[str, Any]:
            resp = responses[self.calls]
            self.calls += 1
            return resp

    fake_openai = SimpleNamespace(chat=SimpleNamespace(completions=_FakeCompletions()))
    cfg = Settings(_env_file=None, LLM_PROVIDER="openai", LLM_API_KEY="sk-test", LLM_STREAM="false")
    llm = AsyncLLMClient(cfg, client=fake_openai)

    result = await llm.complete_structured(
        [{"role": "user", "content": "Give score"}],
        SimpleSchema,
        stage="synthesize",
        json_template={"title": "Example", "score": 10},
    )
    assert result == SimpleSchema(title="Trade Flow", score=9)
    assert llm.total_tokens == 165


async def test_tool_call_preserves_gemini_thought_signature_extra_content() -> None:
    sig_payload = {"google": {"thought_signature": "sig_abc_123"}}
    non_stream = {
        "choices": [
            {
                "message": {
                    "content": None,
                    "tool_calls": [
                        {
                            "id": "call_1",
                            "type": "function",
                            "function": {"name": "list_directory", "arguments": "{}"},
                            "extra_content": sig_payload,
                        }
                    ],
                },
                "finish_reason": "tool_calls",
            }
        ],
        "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
    }
    parsed = AsyncLLMClient._parse_non_stream_response(non_stream)
    assert parsed.tool_calls[0].extra_content == sig_payload
    assert parsed.to_assistant_message()["tool_calls"][0]["extra_content"] == sig_payload

    stream_chunks = [
        {
            "choices": [
                {
                    "delta": {
                        "tool_calls": [
                            {
                                "index": 0,
                                "id": "call_2",
                                "type": "function",
                                "function": {"name": "list_directory", "arguments": "{}"},
                                "extra_content": sig_payload,
                            }
                        ]
                    },
                    "finish_reason": "tool_calls",
                }
            ]
        }
    ]
    async def _gen() -> Any:
        for ch in stream_chunks:
            yield ch

    streamed = await reassemble_sse_stream(_gen())
    assert streamed.tool_calls[0].extra_content == sig_payload
    assert streamed.to_assistant_message()["tool_calls"][0]["extra_content"] == sig_payload

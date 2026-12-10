"""End-to-end mocked tests for exploration, Mermaid sanitization, export, and FastAPI viewer."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from fastapi.testclient import TestClient

from app.config import Settings
from app.explorer import ask_codebase, generate_onboarding_pack, sanitize_mermaid
from app.exporter import export_html, export_markdown
from app.llm_client import AsyncLLMClient
from app.main import create_app


def _make_trade_repo(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "pyproject.toml").write_text('[project]\nname = "trade-lifecycle-demo"\n', encoding="utf-8")
    (root / "app").mkdir()
    (root / "app" / "routes.py").write_text(
        "from fastapi import FastAPI\n"
        "from app.settlement import settle_trade\n\n"
        "api = FastAPI()\n\n"
        '@api.post("/trades")\n'
        "def submit_trade(trade_id: str, notional: float):\n"
        "    return settle_trade(trade_id, notional)\n",
        encoding="utf-8",
    )
    (root / "app" / "settlement.py").write_text(
        "import httpx\n\n"
        "def settle_trade(trade_id: str, notional: float) -> dict:\n"
        "    if notional <= 0:\n"
        "        raise ValueError('Notional must be positive')\n"
        "    return {'trade_id': trade_id, 'status': 'SETTLED'}\n",
        encoding="utf-8",
    )
    return root


def _sse_stream_from_dicts(chunks: list[dict[str, Any]]) -> AsyncIterator[dict[str, Any]]:
    async def _gen() -> AsyncIterator[dict[str, Any]]:
        for ch in chunks:
            yield ch

    return _gen()


def test_sanitize_mermaid_cleans_fences_quotes_and_brackets() -> None:
    dirty = '''```mermaid
flowchart TD
    A[Trade API (FastAPI) "v1"] --> B[Risk [Engine] <Core>]
    B --> C[PostgreSQL DB]
```'''
    cleaned = sanitize_mermaid(dirty)
    assert not cleaned.startswith("```")
    assert "```" not in cleaned
    assert cleaned.startswith("flowchart TD")
    assert 'A["Trade API (FastAPI) \'v1\'"]' in cleaned
    assert 'B["Risk (Engine) Core"]' in cleaned

    seq = sanitize_mermaid("```mermaid\nsequenceDiagram\n    Client->>API: \"Submit\";\n```", "sequenceDiagram")
    assert seq.startswith("sequenceDiagram")
    assert 'Client->>API: \'Submit\'' in seq
    assert ";" not in seq


async def test_end_to_end_mocked_exploration_and_exports(tmp_path: Path) -> None:
    repo = _make_trade_repo(tmp_path / "trade-lifecycle-demo")
    out_dir = tmp_path / "out"

    pack_json = json.dumps(
        {
            "repo_name": "trade-lifecycle-demo",
            "executive_overview": "Handles inbound trade submission and immediate settlement.",
            "domain_and_lifecycle_summary": "Trades arrive via POST /trades and move directly to SETTLED after notional checks.",
            "architecture_mermaid": '```mermaid\nflowchart TD\n    API[Trade API (FastAPI)] --> Settle[Settlement Engine]\n```',
            "data_flow_mermaid": "sequenceDiagram\n    Client->>API: POST /trades\n    API->>Settlement: settle_trade()",
            "key_modules": [
                {
                    "path": "app/routes.py",
                    "responsibility": "HTTP trade ingestion endpoint.",
                    "domain_role": "Inbound API",
                    "key_symbols": ["submit_trade"],
                },
                {
                    "path": "app/settlement.py",
                    "responsibility": "Validates notional and finalizes settlement status.",
                    "domain_role": "Settlement Engine",
                    "key_symbols": ["settle_trade"],
                },
            ],
            "critical_flows": [
                {
                    "flow_name": "Trade Submission & Settlement",
                    "trigger": "POST /trades (app/routes.py:6)",
                    "business_purpose": "Validates notional and transitions a trade to SETTLED.",
                    "step_by_step_trace": [
                        "1. submit_trade receives request (app/routes.py:6-8).",
                        "2. settle_trade validates positive notional (app/settlement.py:3-6).",
                    ],
                    "inputs": ["trade_id", "notional"],
                    "outputs_and_sinks": ["JSON settlement confirmation"],
                    "failure_modes_and_retries": "Raises ValueError on non-positive notional; no retry logic.",
                }
            ],
            "external_dependencies": [
                {
                    "system_type": "http_api",
                    "name_or_target": "httpx HTTP Client",
                    "evidence_locations": ["app/settlement.py:1"],
                }
            ],
            "risks_and_gotchas": [
                {
                    "severity": "medium",
                    "title": "No persistence before confirming settlement",
                    "location": "app/settlement.py:6",
                    "impact_explanation": "Trade state is lost on process restart.",
                }
            ],
            "first_day_reading_order": [
                "pyproject.toml - Project metadata and dependencies.",
                "app/routes.py - Inbound HTTP contract.",
                "app/settlement.py - Core validation and settlement logic.",
            ],
        }
    )

    recorded_headers: list[dict[str, str]] = []

    class _MockSparkCompletions:
        def __init__(self) -> None:
            self.step = 0

        async def create(self, **kwargs: Any) -> AsyncIterator[dict[str, Any]]:
            recorded_headers.append(kwargs.get("extra_headers", {}))
            self.step += 1
            if self.step == 1:
                # Investigation turn 1: call read_file_lines via SSE chunks
                return _sse_stream_from_dicts(
                    [
                        {
                            "choices": [
                                {
                                    "delta": {
                                        "tool_calls": [
                                            {
                                                "index": 0,
                                                "id": "call_read_1",
                                                "type": "function",
                                                "function": {
                                                    "name": "read_file_lines",
                                                    "arguments": '{"file_path": "app/settlement.py", "start_line": 1, "end_line": 20}',
                                                },
                                            }
                                        ]
                                    },
                                    "finish_reason": "tool_calls",
                                }
                            ],
                            "usage": {"prompt_tokens": 100, "completion_tokens": 30, "total_tokens": 130},
                        }
                    ]
                )
            if self.step == 2:
                # Investigation turn 2: return verified dossier
                return _sse_stream_from_dicts(
                    [
                        {
                            "choices": [
                                {
                                    "delta": {
                                        "content": "Verified app/routes.py:6-8 calls app/settlement.py:3-6."
                                    },
                                    "finish_reason": "stop",
                                }
                            ],
                            "usage": {"prompt_tokens": 140, "completion_tokens": 40, "total_tokens": 180},
                        }
                    ]
                )
            # Synthesis turn 3: return OnboardingPack JSON
            return _sse_stream_from_dicts(
                [
                    {
                        "choices": [
                            {
                                "delta": {"content": f"```json\n{pack_json}\n```"},
                                "finish_reason": "stop",
                            }
                        ],
                        "usage": {"prompt_tokens": 200, "completion_tokens": 150, "total_tokens": 350},
                    }
                ]
            )

    cfg = Settings(_env_file=None, LLM_API_KEY="ej_mock_spark_key")
    mock_client = AsyncLLMClient(
        cfg,
        trace_id="test-trace-uuid",
        client=SimpleNamespace(chat=SimpleNamespace(completions=_MockSparkCompletions())),
    )

    pack = await generate_onboarding_pack(
        repo,
        cfg,
        focus_topic="trade settlement",
        llm_client=mock_client,
    )

    assert pack.repo_name == "trade-lifecycle-demo"
    assert pack.tool_calls_count == 1
    assert pack.total_tokens == 660
    assert pack.elapsed_seconds >= 0.0
    assert "```" not in pack.architecture_mermaid
    assert 'API["Trade API (FastAPI)"]' in pack.architecture_mermaid
    assert len(pack.critical_flows) == 1

    # Verify Spark telemetry headers shared trace across investigate & synthesize stages
    assert recorded_headers[0]["X-Elenjical-Prompt"] == "codebase-explainer:investigate"
    assert recorded_headers[2]["X-Elenjical-Prompt"] == "codebase-explainer:synthesize"
    assert {h["X-Elenjical-Trace"] for h in recorded_headers} == {"test-trace-uuid"}

    # Verify Markdown and HTML exports
    md_file = export_markdown(pack, out_dir / "ARCHITECTURE_ONBOARDING.md")
    html_file = export_html(pack, out_dir / "ARCHITECTURE_ONBOARDING.html")

    md_text = md_file.read_text(encoding="utf-8")
    assert "# Architecture & Lifecycle Onboarding Pack: `trade-lifecycle-demo`" in md_text
    assert "```mermaid" in md_text
    assert "Trade Submission & Settlement" in md_text
    assert "No persistence before confirming settlement" in md_text

    html_text = html_file.read_text(encoding="utf-8")
    assert "https://cdn.jsdelivr.net/npm/mermaid/dist/mermaid.min.js" in html_text
    assert '<pre class="mermaid">' in html_text
    assert "trade-lifecycle-demo" in html_text

    # Verify FastAPI viewer renders the report cleanly
    web_app = create_app(repo, config=cfg, pack=pack)
    test_client = TestClient(web_app)
    health = test_client.get("/health")
    assert health.status_code == 200
    assert health.json()["has_pack"] is True

    home = test_client.get("/")
    assert home.status_code == 200
    assert "Interactive Cited Q&amp;A" in home.text
    assert "Trade Submission &amp; Settlement" in home.text


async def test_ask_codebase_returns_cited_answer(tmp_path: Path) -> None:
    repo = _make_trade_repo(tmp_path / "qa-demo")

    qa_payload = json.dumps(
        {
            "question": "How is notional validated?",
            "answer_markdown": "Notional is checked inside `settle_trade` (`app/settlement.py:3-5`), raising `ValueError` when `<= 0`.",
            "citations": ["app/settlement.py:3-5"],
            "confidence": 0.96,
        }
    )

    class _MockQACompletions:
        def __init__(self) -> None:
            self.step = 0

        async def create(self, **_: Any) -> dict[str, Any]:
            self.step += 1
            if self.step == 1:
                return {
                    "choices": [
                        {
                            "message": {
                                "content": "Found validation in app/settlement.py:3-5.",
                                "tool_calls": [],
                            },
                            "finish_reason": "stop",
                        }
                    ],
                    "usage": {"prompt_tokens": 50, "completion_tokens": 20, "total_tokens": 70},
                }
            return {
                "choices": [{"message": {"content": qa_payload}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 60, "completion_tokens": 30, "total_tokens": 90},
            }

    cfg = Settings(_env_file=None, LLM_PROVIDER="openai", LLM_API_KEY="sk-test", LLM_STREAM="false")
    mock_client = AsyncLLMClient(
        cfg,
        client=SimpleNamespace(chat=SimpleNamespace(completions=_MockQACompletions())),
    )

    answer = await ask_codebase(repo, "How is notional validated?", cfg, llm_client=mock_client)
    assert answer.question == "How is notional validated?"
    assert answer.citations == ["app/settlement.py:3-5"]
    assert answer.confidence == 0.96

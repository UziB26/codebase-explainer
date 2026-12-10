"""Multi-stage bottom-up -> top-down codebase exploration and synthesis engine."""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any

from app.config import Settings
from app.llm_client import AsyncLLMClient
from app.schemas import CitedAnswer, OnboardingPack, StaticRepoMap
from app.static_scanner import scan_repository
from app.tools import ReadOnlyExplorerTools

_MERMAID_FENCE_RE = re.compile(r"^```(?:mermaid)?\s*\n?|```\s*$", re.IGNORECASE | re.MULTILINE)
_VALID_MERMAID_HEADERS = (
    "flowchart ",
    "graph ",
    "sequencediagram",
    "statediagram",
    "classdiagram",
    "erdiagram",
)
_NODE_ID_START_RE = re.compile(r"\b([A-Za-z0-9_]+)\[")
_NODE_PAREN_LABEL_RE = re.compile(r"(\b[A-Za-z0-9_]+)\(([^\(\)]+)\)")


def _sanitize_square_bracket_nodes(line: str) -> str:
    """Replace `NodeId[...]` labels (including nested brackets) with quoted safe labels."""
    out: list[str] = []
    pos = 0
    n = len(line)

    while pos < n:
        match = _NODE_ID_START_RE.search(line, pos)
        if not match:
            out.append(line[pos:])
            break
        out.append(line[pos : match.start()])
        node_id = match.group(1)
        bracket_start = match.end() - 1
        depth = 0
        end_idx = -1
        for i in range(bracket_start, n):
            ch = line[i]
            if ch == "[":
                depth += 1
            elif ch == "]":
                depth -= 1
                if depth == 0:
                    end_idx = i
                    break

        if end_idx == -1:
            out.append(line[match.start() :])
            break

        raw_label = line[bracket_start + 1 : end_idx].strip()
        if raw_label.startswith('"') and raw_label.endswith('"') and len(raw_label) >= 2:
            raw_label = raw_label[1:-1]
        safe_label = (
            raw_label.replace('"', "'")
            .replace("[", "(")
            .replace("]", ")")
            .replace("<", "")
            .replace(">", "")
            .strip()
        )
        out.append(f'{node_id}["{safe_label}"]')
        pos = end_idx + 1

    return "".join(out)

# Concrete instance templates prevent 35B models (ornith-1.5-35b) from echoing JSON Schema.
ONBOARDING_PACK_TEMPLATE: dict[str, Any] = {
    "repo_name": "trade-settlement-service",
    "executive_overview": (
        "Plain-English summary explaining what this system does, who uses it, "
        "and how its core components fit together."
    ),
    "domain_and_lifecycle_summary": (
        "Describes the business domain and end-to-end lifecycle stages "
        "(e.g., trade capture -> validation -> enrichment -> booking -> settlement)."
    ),
    "architecture_mermaid": (
        "flowchart TD\n"
        '    A["Upstream Order Feed"] --> B["Trade API"]\n'
        '    B --> C["Validation Engine"]\n'
        '    C --> D["Trade Database"]'
    ),
    "data_flow_mermaid": (
        "sequenceDiagram\n"
        "    participant Client\n"
        "    participant API\n"
        "    participant DB\n"
        "    Client->>API: Submit Trade\n"
        "    API->>DB: Persist Validated Trade"
    ),
    "key_modules": [
        {
            "path": "src/api/routes.py",
            "responsibility": "Exposes REST endpoints for trade ingestion and status queries.",
            "domain_role": "Inbound API Gateway",
            "key_symbols": ["create_trade", "get_trade_status"],
        }
    ],
    "critical_flows": [
        {
            "flow_name": "Trade Ingestion & Enrichment",
            "trigger": "POST /trades (src/api/routes.py:24)",
            "business_purpose": "Validates incoming trades, enriches counterparty data, and persists them.",
            "step_by_step_trace": [
                "1. Request enters create_trade handler (src/api/routes.py:24-40).",
                "2. Payload is validated against schema and desk limits (src/services/validator.py:15-52).",
                "3. Enriched trade is committed to PostgreSQL (src/db/repository.py:30-61).",
            ],
            "inputs": ["JSON TradeRequest payload"],
            "outputs_and_sinks": ["PostgreSQL trades table", "Kafka trade.booked topic"],
            "failure_modes_and_retries": (
                "Validation errors return HTTP 422; DB write failures roll back with no automatic retry."
            ),
        }
    ],
    "external_dependencies": [
        {
            "system_type": "database",
            "name_or_target": "PostgreSQL",
            "evidence_locations": ["src/db/repository.py:12"],
        }
    ],
    "risks_and_gotchas": [
        {
            "severity": "high",
            "title": "Unbounded retry loop on downstream settlement timeout",
            "location": "src/workers/settlement.py:88",
            "impact_explanation": "Can exhaust worker threads during downstream maintenance windows.",
        }
    ],
    "first_day_reading_order": [
        "1. README.md - High-level setup and local run instructions.",
        "2. src/api/routes.py - Primary inbound endpoints and request contracts.",
        "3. src/services/validator.py - Core business rules and lifecycle transitions.",
    ],
}

CITED_ANSWER_TEMPLATE: dict[str, Any] = {
    "question": "How does trade validation work?",
    "answer_markdown": (
        "Trade validation runs synchronously inside `validate_trade` (`src/services/validator.py:15-52`), "
        "checking notional limits and settlement dates before persisting to the database."
    ),
    "citations": [
        "src/api/routes.py:24-40",
        "src/services/validator.py:15-52",
    ],
    "confidence": 0.92,
}


def sanitize_mermaid(diagram: str, default_header: str = "flowchart TD") -> str:
    """Clean and sanitize a Mermaid diagram so Mermaid.js parses it reliably."""
    text = (diagram or "").strip()
    text = _MERMAID_FENCE_RE.sub("", text).strip()
    # Normalize smart quotes and stray control characters
    text = (
        text.replace("\u201c", "'")
        .replace("\u201d", "'")
        .replace("\u2018", "'")
        .replace("\u2019", "'")
        .replace("\r\n", "\n")
    )

    raw_lines = [line.rstrip() for line in text.splitlines() if line.strip()]
    if not raw_lines:
        if default_header.lower().startswith("sequencediagram"):
            return "sequenceDiagram\n    participant Caller\n    participant System\n    Caller->>System: Request"
        return f'{default_header}\n    A["Entry Point"] --> B["Core Processing"]'

    first_lower = raw_lines[0].strip().lower()
    if not any(first_lower.startswith(hdr) for hdr in _VALID_MERMAID_HEADERS):
        raw_lines.insert(0, default_header)
        first_lower = default_header.lower()

    is_sequence = first_lower.startswith("sequencediagram")
    sanitized_lines: list[str] = [raw_lines[0].strip()]

    for line in raw_lines[1:]:
        stripped = line.strip()
        if not stripped or stripped.startswith("%%"):
            continue

        if is_sequence:
            # Strip trailing semicolons and unescaped quotes in message text
            cleaned = stripped.rstrip(";").replace('"', "'")
            sanitized_lines.append(f"    {cleaned}")
            continue

        # Preserve structural flowchart directives intact
        lower_line = stripped.lower()
        if lower_line.startswith(("subgraph ", "end", "classdef ", "class ", "style ", "linkstyle ", "click ")):
            cleaned = stripped.replace('"', "'") if not lower_line.startswith("subgraph ") else stripped
            sanitized_lines.append(f"    {cleaned}")
            continue

        # Sanitize square-bracket node labels (including nested brackets)
        cleaned = _sanitize_square_bracket_nodes(stripped)

        # Sanitize rounded-paren node labels outside double-quoted labels
        if '"' not in cleaned:
            def _clean_paren_label(match: re.Match[str]) -> str:
                node_id = match.group(1)
                raw_label = match.group(2).strip()
                if raw_label.startswith('"') and raw_label.endswith('"') and len(raw_label) >= 2:
                    raw_label = raw_label[1:-1]
                safe_label = raw_label.replace('"', "'").replace("[", "").replace("]", "").strip()
                return f'{node_id}("{safe_label}")'

            cleaned = _NODE_PAREN_LABEL_RE.sub(_clean_paren_label, cleaned)
        sanitized_lines.append(f"    {cleaned}")

    return "\n".join(sanitized_lines)


def format_static_map_brief(static_map: StaticRepoMap) -> str:
    """Format a StaticRepoMap into a concise, structured briefing for the LLM."""
    langs = ", ".join(f"{ext}: {cnt}" for ext, cnt in list(static_map.language_breakdown.items())[:15])
    manifests = ", ".join(static_map.manifests[:25]) or "None detected"

    ep_lines = [
        f"- [{ep.kind}] {ep.file_path}:{ep.line_number} -> {ep.symbol_or_route}"
        for ep in static_map.entry_points[:40]
    ]
    if len(static_map.entry_points) > 40:
        ep_lines.append(f"... ({len(static_map.entry_points) - 40} more entry points)")

    integ_lines = [
        f"- [{item.system_type}] {item.name_or_target} (evidence: {', '.join(item.evidence_locations[:5])})"
        for item in static_map.detected_integrations[:25]
    ]

    hotspot_lines = [
        f"- {path} ({commits} commits)" for path, commits in static_map.git_hotspots[:10]
    ]

    sections = [
        f"# Static Repository Blueprint: {static_map.repo_name}",
        f"Language/File Breakdown: {langs or 'Unknown'}",
        f"Manifests & Build Files: {manifests}",
        "",
        "## Directory Tree",
        static_map.directory_tree_summary,
        "",
        "## Detected Entry Points",
        "\n".join(ep_lines) if ep_lines else "None statically detected.",
        "",
        "## Detected External Integrations & I/O Boundaries",
        "\n".join(integ_lines) if integ_lines else "None statically detected.",
        "",
        "## Git Hotspots (Top Recently Modified Files)",
        "\n".join(hotspot_lines) if hotspot_lines else "Git history unavailable.",
    ]
    return "\n".join(sections)


async def _run_agentic_investigation(
    llm: AsyncLLMClient,
    tools: ReadOnlyExplorerTools,
    *,
    system_prompt: str,
    user_prompt: str,
    stage: str,
    max_iterations: int,
) -> str:
    """Execute a bounded read-only tool-calling investigation loop."""
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]
    tool_schemas = tools.get_openai_tool_schemas()

    for _ in range(max_iterations):
        response = await llm.chat_completion(
            messages,
            stage=stage,
            tools=tool_schemas,
            temperature=0.1,
        )
        messages.append(response.to_assistant_message())

        if not response.tool_calls:
            return response.content

        for tc in response.tool_calls:
            tool_output = tools.execute_tool(tc.name, tc.arguments)
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "content": tool_output,
                }
            )

    # Budget reached while still invoking tools: ask for a consolidated investigation dossier
    messages.append(
        {
            "role": "user",
            "content": (
                "You have reached the tool-call budget. Consolidate all verified findings from "
                "the files you read so far into a structured investigation dossier with exact "
                "`file_path:line` citations. Do not invent any file paths or symbols."
            ),
        }
    )
    final_response = await llm.chat_completion(
        messages,
        stage=stage,
        tools=None,
        temperature=0.1,
    )
    return final_response.content


async def generate_onboarding_pack(
    repo_root: Path,
    config: Settings,
    focus_topic: str | None = None,
    *,
    llm_client: AsyncLLMClient | None = None,
    cached_map: StaticRepoMap | None = None,
) -> OnboardingPack:
    """Run the 3-phase exploration and synthesis pipeline to produce an OnboardingPack."""
    start_time = time.perf_counter()
    root = Path(repo_root).resolve()

    # Phase 1: Deterministic Static Topology Pre-Scan
    static_map = cached_map or scan_repository(root, ignore_dirs=config.IGNORE_DIRS)
    static_brief = format_static_map_brief(static_map)

    tools = ReadOnlyExplorerTools(root, ignore_dirs=config.IGNORE_DIRS)
    owns_client = llm_client is None
    llm = llm_client or AsyncLLMClient(config)

    try:
        # Phase 2: Agentic Deep-Dive Investigation (bottom-up -> top-down)
        focus_directive = (
            f"\nSpecial Focus Topic requested by the consultant: **{focus_topic}**.\n"
            "Prioritize tracing modules, business rules, and lifecycle transitions related to this focus topic."
            if focus_topic
            else ""
        )

        investigate_system = (
            "You are a Principal Financial Systems & Legacy Codebase Architect. "
            "Your job is to inspect a codebase using strictly read-only tools and map its real "
            "architecture, business/trade lifecycle flows, external sinks, and operational risks.\n"
            "Methodology (bottom-up -> top-down):\n"
            "1. Start from the detected manifests, entry points, and git hotspots in the static map.\n"
            "2. Use `read_file_lines`, `search_symbol`, `list_directory`, and `git_file_history` to "
            "verify actual code paths—never guess.\n"
            f"3. Trace up to {config.MAX_FLOWS_TO_TRACE} critical end-to-end execution flows from "
            "trigger -> validation/business logic -> persistence/outbound sinks, recording exact `file:line` citations.\n"
            "4. Identify concrete risks, gotchas, silent error handling, missing retries, or tech debt with exact file locations.\n"
            "5. When you have sufficient verified evidence, stop calling tools and summarize your complete findings."
        )

        investigate_user = (
            f"Inspect the repository below and produce a detailed, citation-backed technical dossier.\n"
            f"{focus_directive}\n\n"
            f"{static_brief}"
        )

        dossier = await _run_agentic_investigation(
            llm,
            tools,
            system_prompt=investigate_system,
            user_prompt=investigate_user,
            stage="investigate",
            max_iterations=config.MAX_EXPLORATION_ITERATIONS,
        )

        # Phase 3: Architecture & Mermaid Synthesis
        visited_summary = ", ".join(sorted(tools.visited_files)) or "(static map only)"
        synthesize_system = (
            "You are a Principal Systems Architect creating a consultant-ready Legacy Codebase "
            "Onboarding Pack.\n"
            "Rules:\n"
            "- Write clear, executive-friendly AND engineer-accurate explanations.\n"
            "- Every step in `critical_flows[*].step_by_step_trace` MUST cite real `file:line` references "
            "verified during the investigation.\n"
            "- Every item in `risks_and_gotchas` MUST cite a real file location.\n"
            "- `architecture_mermaid` MUST be a valid Mermaid `flowchart TD` diagram using simple alphanumeric "
            "node IDs and double-quoted labels without nested double quotes or HTML tags.\n"
            "- `data_flow_mermaid` MUST be a valid Mermaid `sequenceDiagram` or `flowchart LR` showing the "
            "primary business/trade lifecycle flow.\n"
            "- `first_day_reading_order` should list 4-8 files in the best order for a new engineer to read."
        )

        synthesize_user = (
            f"Repository: {static_map.repo_name}\n"
            f"Focus Topic: {focus_topic or 'Full System & Lifecycle Overview'}\n"
            f"Files Directly Verified During Investigation: {visited_summary}\n\n"
            f"=== STATIC TOPOLOGY SUMMARY ===\n{static_brief}\n\n"
            f"=== INVESTIGATION DOSSIER ===\n{dossier}"
        )

        pack = await llm.complete_structured(
            [
                {"role": "system", "content": synthesize_system},
                {"role": "user", "content": synthesize_user},
            ],
            OnboardingPack,
            stage="synthesize",
            json_template=ONBOARDING_PACK_TEMPLATE,
            temperature=0.1,
        )

        # Post-process: enforce repo name, sanitize Mermaid diagrams, backfill integrations & telemetry
        pack.repo_name = static_map.repo_name
        pack.architecture_mermaid = sanitize_mermaid(
            pack.architecture_mermaid, default_header="flowchart TD"
        )
        pack.data_flow_mermaid = sanitize_mermaid(
            pack.data_flow_mermaid, default_header="sequenceDiagram"
        )
        if not pack.external_dependencies and static_map.detected_integrations:
            pack.external_dependencies = list(static_map.detected_integrations)

        pack.total_tokens = llm.total_tokens
        pack.tool_calls_count = tools.tool_calls_count
        pack.elapsed_seconds = round(time.perf_counter() - start_time, 2)
        return pack
    finally:
        if owns_client:
            await llm.close()


async def ask_codebase(
    repo_root: Path,
    question: str,
    config: Settings,
    cached_map: StaticRepoMap | None = None,
    *,
    llm_client: AsyncLLMClient | None = None,
) -> CitedAnswer:
    """Answer a targeted onboarding question about the repository with exact file:line citations."""
    root = Path(repo_root).resolve()
    static_map = cached_map or scan_repository(root, ignore_dirs=config.IGNORE_DIRS)
    static_brief = format_static_map_brief(static_map)

    tools = ReadOnlyExplorerTools(root, ignore_dirs=config.IGNORE_DIRS)
    owns_client = llm_client is None
    llm = llm_client or AsyncLLMClient(config)

    try:
        qa_system = (
            "You are a Senior Staff Engineer answering a consultant's question about a codebase. "
            "Use the read-only exploration tools (`search_symbol`, `read_file_lines`, `list_directory`, "
            "`git_file_history`) to locate and read the exact source lines that answer the question. "
            "Never speculate about code you have not inspected. Record exact `file_path:line_start-line_end` "
            "citations for every factual claim."
        )
        qa_user = (
            f"Question: {question}\n\n"
            f"Repository Static Map:\n{static_brief}\n\n"
            "Investigate the relevant files and then summarize your findings with exact file and line citations."
        )

        findings = await _run_agentic_investigation(
            llm,
            tools,
            system_prompt=qa_system,
            user_prompt=qa_user,
            stage="qa",
            max_iterations=config.MAX_EXPLORATION_ITERATIONS,
        )

        answer = await llm.complete_structured(
            [
                {
                    "role": "system",
                    "content": (
                        "Format the verified investigation findings into a concise, accurate Markdown answer "
                        "with exact `file_path:line_start-line_end` citations and a calibrated confidence score (0.0 to 1.0)."
                    ),
                },
                {
                    "role": "user",
                    "content": (
                        f"Original Question: {question}\n"
                        f"Visited Files: {json.dumps(sorted(tools.visited_files))}\n\n"
                        f"Verified Investigation Notes:\n{findings}"
                    ),
                },
            ],
            CitedAnswer,
            stage="qa",
            json_template=CITED_ANSWER_TEMPLATE,
            temperature=0.0,
        )
        answer.question = question
        return answer
    finally:
        if owns_client:
            await llm.close()

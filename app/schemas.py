"""Strict Pydantic v2 schemas for static topology, onboarding packs, and cited Q&A."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class EntryPoint(BaseModel):
    """Executable entry point discovered in the repository."""

    file_path: str
    line_number: int = Field(ge=1)
    kind: Literal[
        "http_route",
        "cli_command",
        "scheduler_cron",
        "queue_consumer",
        "main_entrypoint",
        "script",
    ]
    symbol_or_route: str


class ExternalIntegration(BaseModel):
    """External I/O boundary or integration detected in the codebase."""

    system_type: Literal[
        "database",
        "message_queue",
        "http_api",
        "fix_or_trading_protocol",
        "file_storage",
        "cache",
        "other",
    ]
    name_or_target: str
    evidence_locations: list[str] = Field(default_factory=list)


class StaticRepoMap(BaseModel):
    """Deterministic pre-scan structural blueprint of a target repository."""

    repo_name: str
    root_path: str
    language_breakdown: dict[str, int] = Field(default_factory=dict)
    manifests: list[str] = Field(default_factory=list)
    directory_tree_summary: str
    entry_points: list[EntryPoint] = Field(default_factory=list)
    detected_integrations: list[ExternalIntegration] = Field(default_factory=list)
    git_hotspots: list[tuple[str, int]] = Field(default_factory=list)


class ModuleRole(BaseModel):
    """High-level architectural role of a key module or package."""

    path: str
    responsibility: str
    domain_role: str
    key_symbols: list[str] = Field(default_factory=list)


class ExecutionFlow(BaseModel):
    """End-to-end execution path traced from trigger through business rules to sinks."""

    flow_name: str
    trigger: str
    business_purpose: str
    step_by_step_trace: list[str] = Field(default_factory=list)
    inputs: list[str] = Field(default_factory=list)
    outputs_and_sinks: list[str] = Field(default_factory=list)
    failure_modes_and_retries: str


class RiskOrTechDebtItem(BaseModel):
    """Identified operational risk, gotcha, or technical debt item."""

    severity: Literal["high", "medium", "low"]
    title: str
    location: str
    impact_explanation: str


class OnboardingPack(BaseModel):
    """Complete synthesized architectural onboarding deliverable."""

    repo_name: str
    executive_overview: str
    domain_and_lifecycle_summary: str
    architecture_mermaid: str
    data_flow_mermaid: str
    key_modules: list[ModuleRole] = Field(default_factory=list)
    critical_flows: list[ExecutionFlow] = Field(default_factory=list)
    external_dependencies: list[ExternalIntegration] = Field(default_factory=list)
    risks_and_gotchas: list[RiskOrTechDebtItem] = Field(default_factory=list)
    first_day_reading_order: list[str] = Field(default_factory=list)
    total_tokens: int = Field(default=0, ge=0)
    tool_calls_count: int = Field(default=0, ge=0)
    elapsed_seconds: float = Field(default=0.0, ge=0.0)


class CitedAnswer(BaseModel):
    """Structured answer to a repository onboarding question with file:line citations."""

    question: str
    answer_markdown: str
    citations: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0)

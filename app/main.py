"""Lightweight FastAPI server for viewing onboarding reports and asking cited questions."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from app.config import Settings, get_settings
from app.explorer import ask_codebase, generate_onboarding_pack
from app.exporter import render_html_report
from app.schemas import CitedAnswer, OnboardingPack, StaticRepoMap
from app.static_scanner import scan_repository


class AskRequest(BaseModel):
    """Payload for `POST /api/ask`."""

    question: str = Field(min_length=2, max_length=2000)


class GenerateRequest(BaseModel):
    """Optional payload for `POST /api/generate`."""

    focus_topic: str | None = None


def load_pack_if_available(pack_path: Path | None) -> OnboardingPack | None:
    """Load a previously serialized OnboardingPack JSON file if it exists."""
    if pack_path is None or not pack_path.is_file():
        return None
    try:
        return OnboardingPack.model_validate_json(pack_path.read_text(encoding="utf-8"))
    except Exception:
        return None


def create_app(
    repo_root: Path,
    *,
    config: Settings | None = None,
    pack: OnboardingPack | None = None,
    pack_path: Path | None = None,
) -> FastAPI:
    """Create a FastAPI viewer and interactive cited Q&A app for a repository."""
    resolved_root = Path(repo_root).resolve()
    settings = config or get_settings()
    static_map: StaticRepoMap = scan_repository(resolved_root, ignore_dirs=settings.IGNORE_DIRS)

    state: dict[str, Any] = {
        "repo_root": resolved_root,
        "settings": settings,
        "static_map": static_map,
        "pack": pack or load_pack_if_available(pack_path),
    }

    api = FastAPI(
        title=f"Codebase Explainer — {static_map.repo_name}",
        version="1.0.0",
        description="Interactive Legacy Codebase & Trade-Lifecycle Onboarding Viewer and Cited Q&A API.",
    )

    @api.get("/health")
    async def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "repo_name": state["static_map"].repo_name,
            "provider": state["settings"].resolved_provider,
            "model": state["settings"].LLM_MODEL,
            "has_pack": state["pack"] is not None,
        }

    @api.get("/", response_class=HTMLResponse)
    async def index() -> HTMLResponse:
        html_doc = render_html_report(
            state["pack"],
            static_map=state["static_map"],
            interactive_qa=True,
        )
        return HTMLResponse(content=html_doc)

    @api.post("/api/ask", response_model=CitedAnswer)
    async def api_ask(payload: AskRequest) -> CitedAnswer:
        try:
            return await ask_codebase(
                state["repo_root"],
                payload.question,
                state["settings"],
                cached_map=state["static_map"],
            )
        except Exception as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    @api.post("/api/generate", response_model=OnboardingPack)
    async def api_generate(payload: GenerateRequest | None = None) -> OnboardingPack:
        try:
            focus = payload.focus_topic if payload else None
            generated = await generate_onboarding_pack(
                state["repo_root"],
                state["settings"],
                focus_topic=focus,
                cached_map=state["static_map"],
            )
            state["pack"] = generated
            return generated
        except Exception as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    return api


def _default_app() -> FastAPI:
    env_repo = os.environ.get("CODEBASE_EXPLAINER_REPO", ".")
    return create_app(Path(env_repo))

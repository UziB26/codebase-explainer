"""FastAPI server for the interactive visual Codebase Explainer workspace and API."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel, Field

from app.config import Settings, get_settings
from app.explorer import ask_codebase, generate_onboarding_pack
from app.exporter import render_html_report, render_markdown
from app.schemas import CitedAnswer, OnboardingPack, StaticRepoMap
from app.static_scanner import scan_repository
from app.tools import (
    MAX_READ_LINES,
    ReadOnlyExplorerTools,
    _is_secret_env_file,
    _mask_secret_line,
)
from app.ui import render_workspace_ui

_REPO_MARKERS = {
    ".git",
    "pyproject.toml",
    "package.json",
    "go.mod",
    "Cargo.toml",
    "pom.xml",
    "build.gradle",
    "build.gradle.kts",
    "Makefile",
    "Gemfile",
    "composer.json",
}


class AskRequest(BaseModel):
    """Payload for `POST /api/ask`."""

    question: str = Field(min_length=2, max_length=2000)


class GenerateRequest(BaseModel):
    """Optional payload for `POST /api/generate`."""

    focus_topic: str | None = None


class SwitchRepoRequest(BaseModel):
    """Payload for `POST /api/repo` to load another local repository."""

    repo_path: str = Field(min_length=1, max_length=2000)
    pack_path: str | None = None


def load_pack_if_available(pack_path: Path | None) -> OnboardingPack | None:
    """Load a previously serialized OnboardingPack JSON file if it exists."""
    if pack_path is None or not pack_path.is_file():
        return None
    try:
        return OnboardingPack.model_validate_json(pack_path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _is_likely_repo(directory: Path) -> bool:
    """Return True if `directory` contains a common VCS or build manifest marker."""
    try:
        for marker in _REPO_MARKERS:
            if (directory / marker).exists():
                return True
    except OSError:
        return False
    return False


def _serialize_workspace_state(state: dict[str, Any]) -> dict[str, Any]:
    """Build the JSON state snapshot consumed by the visual web workspace."""
    settings: Settings = state["settings"]
    static_map: StaticRepoMap = state["static_map"]
    pack: OnboardingPack | None = state["pack"]
    qa_history: list[CitedAnswer] = state["qa_history"]
    return {
        "repo_root": str(state["repo_root"]),
        "repo_name": static_map.repo_name,
        "provider": settings.resolved_provider,
        "model": settings.LLM_MODEL,
        "stream": settings.resolved_stream,
        "has_api_key": bool(settings.LLM_API_KEY.strip()),
        "static_map": static_map.model_dump(mode="json"),
        "pack": pack.model_dump(mode="json") if pack is not None else None,
        "qa_history": [item.model_dump(mode="json") for item in qa_history],
    }


def _load_matching_pack(repo_name: str, explicit_path: Path | None = None) -> OnboardingPack | None:
    """Load an explicit pack file or a matching default onboarding pack if present."""
    if explicit_path is not None:
        return load_pack_if_available(explicit_path)
    default_candidate = Path("./onboarding-output/onboarding_pack.json")
    loaded = load_pack_if_available(default_candidate)
    if loaded is not None and loaded.repo_name == repo_name:
        return loaded
    return None


def create_app(
    repo_root: Path | None = None,
    *,
    config: Settings | None = None,
    pack: OnboardingPack | None = None,
    pack_path: Path | None = None,
) -> FastAPI:
    """Create the FastAPI visual onboarding workspace and interactive cited Q&A app."""
    resolved_root = Path(repo_root if repo_root is not None else ".").expanduser().resolve()
    if not resolved_root.exists() or not resolved_root.is_dir():
        raise FileNotFoundError(f"Repository directory not found: {resolved_root}")

    settings = config or get_settings()
    static_map: StaticRepoMap = scan_repository(resolved_root, ignore_dirs=settings.IGNORE_DIRS)

    initial_pack = pack if pack is not None else load_pack_if_available(pack_path)
    state: dict[str, Any] = {
        "repo_root": resolved_root,
        "settings": settings,
        "static_map": static_map,
        "pack": initial_pack,
        "qa_history": [],
    }

    api = FastAPI(
        title=f"Codebase Explainer — {static_map.repo_name}",
        version="1.1.0",
        description="Interactive Visual Legacy Codebase & Trade-Lifecycle Onboarding Workspace.",
    )

    def _get_tools() -> ReadOnlyExplorerTools:
        return ReadOnlyExplorerTools(state["repo_root"], ignore_dirs=state["settings"].IGNORE_DIRS)

    @api.get("/health")
    async def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "repo_name": state["static_map"].repo_name,
            "repo_root": str(state["repo_root"]),
            "provider": state["settings"].resolved_provider,
            "model": state["settings"].LLM_MODEL,
            "has_api_key": bool(state["settings"].LLM_API_KEY.strip()),
            "has_pack": state["pack"] is not None,
        }

    @api.get("/", response_class=HTMLResponse)
    async def index() -> HTMLResponse:
        html_doc = render_workspace_ui(
            _serialize_workspace_state(state),
            static_map=state["static_map"],
            pack=state["pack"],
        )
        return HTMLResponse(content=html_doc)

    @api.get("/api/state")
    async def api_state() -> dict[str, Any]:
        return _serialize_workspace_state(state)

    @api.post("/api/repo")
    async def api_switch_repo(payload: SwitchRepoRequest) -> dict[str, Any]:
        candidate = Path(payload.repo_path).expanduser().resolve()
        if not candidate.exists() or not candidate.is_dir():
            raise HTTPException(
                status_code=400,
                detail=f"Directory does not exist: {candidate}",
            )

        new_map = scan_repository(candidate, ignore_dirs=state["settings"].IGNORE_DIRS)
        explicit_pack = (
            Path(payload.pack_path).expanduser().resolve() if payload.pack_path else None
        )
        state["repo_root"] = candidate
        state["static_map"] = new_map
        state["pack"] = _load_matching_pack(new_map.repo_name, explicit_pack)
        state["qa_history"] = []
        return _serialize_workspace_state(state)

    @api.get("/api/browse")
    async def api_browse_dirs(
        path: str | None = Query(default=None, description="Directory path to list subdirectories."),
    ) -> dict[str, Any]:
        target = (
            Path(path).expanduser().resolve()
            if path and path.strip()
            else state["repo_root"].parent
        )
        if not target.exists() or not target.is_dir():
            raise HTTPException(status_code=400, detail=f"Directory not found: {target}")

        directories: list[dict[str, Any]] = []
        try:
            for entry in sorted(target.iterdir(), key=lambda p: p.name.lower()):
                if entry.name.startswith("."):
                    continue
                if entry.is_dir():
                    directories.append(
                        {
                            "name": entry.name,
                            "path": str(entry.resolve()),
                            "is_repo": _is_likely_repo(entry),
                        }
                    )
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=f"Permission denied: {target}") from exc

        parent = str(target.parent) if target.parent != target else None
        return {
            "current_path": str(target),
            "parent_path": parent,
            "is_repo": _is_likely_repo(target),
            "directories": directories[:200],
        }

    @api.get("/api/files")
    async def api_list_files(
        rel_dir: str = Query(default=".", alias="dir", description="Repo-relative directory."),
    ) -> dict[str, Any]:
        tools = _get_tools()
        try:
            target = tools._resolve_safe_path(rel_dir)
        except (PermissionError, ValueError) as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc

        if not target.exists() or not target.is_dir():
            raise HTTPException(status_code=404, detail=f"Directory not found: {rel_dir}")

        rel_posix = target.relative_to(tools.repo_root).as_posix()
        entries: list[dict[str, Any]] = []
        for entry in sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
            if entry.name in tools.ignore_dirs:
                continue
            entry_rel = entry.relative_to(tools.repo_root).as_posix()
            if entry.is_dir():
                entries.append({"name": entry.name, "path": entry_rel, "is_dir": True, "size": 0})
            else:
                try:
                    size = entry.stat().st_size
                except OSError:
                    size = 0
                entries.append({"name": entry.name, "path": entry_rel, "is_dir": False, "size": size})

        return {"dir": rel_posix, "entries": entries}

    @api.get("/api/file")
    async def api_read_file(
        path: str = Query(..., description="Repository-relative file path."),
        start: int = Query(default=1, ge=1),
        end: int = Query(default=200, ge=1),
    ) -> dict[str, Any]:
        tools = _get_tools()
        try:
            target = tools._resolve_safe_path(path)
        except (PermissionError, ValueError) as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc

        if not target.exists():
            raise HTTPException(status_code=404, detail=f"File not found: {path}")
        if not target.is_file():
            raise HTTPException(status_code=400, detail=f"Path is a directory: {path}")

        rel_posix = target.relative_to(tools.repo_root).as_posix()
        try:
            raw_text = target.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            raise HTTPException(status_code=500, detail=f"Unable to read file: {exc}") from exc

        all_lines = raw_text.splitlines()
        total_lines = len(all_lines)
        clamped_start = max(1, min(start, max(1, total_lines)))
        requested_end = max(clamped_start, end)
        max_window_end = clamped_start + MAX_READ_LINES - 1
        actual_end = min(requested_end, max_window_end, total_lines)

        is_env = _is_secret_env_file(target)
        lines = [
            {"num": lineno, "text": _mask_secret_line(all_lines[lineno - 1], is_env)}
            for lineno in range(clamped_start, actual_end + 1)
        ]

        return {
            "path": rel_posix,
            "start_line": clamped_start,
            "end_line": actual_end,
            "total_lines": total_lines,
            "truncated": actual_end < total_lines,
            "lines": lines,
        }

    @api.get("/api/search")
    async def api_search(
        q: str = Query(..., min_length=1, max_length=200),
        glob: str | None = Query(default=None, max_length=100),
    ) -> dict[str, Any]:
        tools = _get_tools()
        try:
            raw = tools.search_symbol(q, file_glob=glob or None)
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc

        matches: list[dict[str, Any]] = []
        note = ""
        if raw.startswith("No matches found") or raw.startswith("Error:") or raw.startswith("Search error:"):
            note = raw
        else:
            for line in raw.splitlines():
                if line.startswith("... ("):
                    note = line
                    continue
                parts = line.split(":", 2)
                if len(parts) == 3 and parts[1].isdigit():
                    matches.append(
                        {
                            "file_path": parts[0],
                            "line_number": int(parts[1]),
                            "preview": parts[2].strip(),
                        }
                    )
        return {"query": q, "glob": glob, "matches": matches, "note": note}

    @api.post("/api/ask", response_model=CitedAnswer)
    async def api_ask(payload: AskRequest) -> CitedAnswer:
        try:
            answer = await ask_codebase(
                state["repo_root"],
                payload.question,
                state["settings"],
                cached_map=state["static_map"],
            )
            state["qa_history"].append(answer)
            return answer
        except Exception as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    @api.post("/api/qa/clear")
    async def api_qa_clear() -> dict[str, str]:
        state["qa_history"] = []
        return {"status": "cleared"}

    @api.post("/api/generate", response_model=OnboardingPack)
    async def api_generate(payload: GenerateRequest | None = None) -> OnboardingPack:
        try:
            focus = payload.focus_topic.strip() if payload and payload.focus_topic else None
            generated = await generate_onboarding_pack(
                state["repo_root"],
                state["settings"],
                focus_topic=focus or None,
                cached_map=state["static_map"],
            )
            state["pack"] = generated
            return generated
        except Exception as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    @api.get("/api/export/markdown")
    async def api_export_markdown() -> Response:
        current_pack: OnboardingPack | None = state["pack"]
        if current_pack is None:
            raise HTTPException(
                status_code=404,
                detail="No onboarding pack generated yet. Click 'Generate AI Pack' first.",
            )
        md_content = render_markdown(current_pack)
        filename = f"{current_pack.repo_name}_ARCHITECTURE_ONBOARDING.md"
        return Response(
            content=md_content,
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    @api.get("/api/export/html")
    async def api_export_html() -> Response:
        current_pack: OnboardingPack | None = state["pack"]
        if current_pack is None:
            raise HTTPException(
                status_code=404,
                detail="No onboarding pack generated yet. Click 'Generate AI Pack' first.",
            )
        html_content = render_html_report(current_pack, static_map=state["static_map"], interactive_qa=False)
        filename = f"{current_pack.repo_name}_ARCHITECTURE_ONBOARDING.html"
        return Response(
            content=html_content,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    return api


def _default_app() -> FastAPI:
    env_repo = os.environ.get("CODEBASE_EXPLAINER_REPO", ".")
    return create_app(Path(env_repo))

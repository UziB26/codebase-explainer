"""Unit tests for the deterministic static topology pre-scanner."""

from __future__ import annotations

from pathlib import Path

from app.static_scanner import scan_repository


def _create_fixture_repo(root: Path) -> Path:
    (root / "pyproject.toml").write_text('[project]\nname = "trade-svc"\n', encoding="utf-8")
    (root / "Dockerfile").write_text("FROM python:3.12-slim\n", encoding="utf-8")
    (root / ".gitignore").write_text("*.log\nignored_dir/\n", encoding="utf-8")

    # Ignored directories that must be filtered out
    (root / "node_modules" / "pkg").mkdir(parents=True)
    (root / "node_modules" / "pkg" / "index.js").write_text("console.log('ignored');\n", encoding="utf-8")
    (root / "__pycache__").mkdir()
    (root / "__pycache__" / "cached.pyc").write_bytes(b"\x00\x01")
    (root / "ignored_dir").mkdir()
    (root / "ignored_dir" / "secret.py").write_text("x = 1\n", encoding="utf-8")
    (root / "runtime.log").write_text("log line\n", encoding="utf-8")

    # Application source files
    (root / "src").mkdir()
    (root / "src" / "api.py").write_text(
        '''
from fastapi import FastAPI
import httpx
from sqlalchemy import create_engine

app = FastAPI()
engine = create_engine("postgresql://user:pass@db.internal:5432/trades")

@app.post("/trades")
async def ingest_trade(payload: dict):
    async with httpx.AsyncClient() as client:
        await client.post("https://risk.internal/check", json=payload)
    return {"status": "booked"}
'''.lstrip(),
        encoding="utf-8",
    )

    (root / "src" / "cli.py").write_text(
        '''
import typer

cli = typer.Typer()

@cli.command("settle")
def run_settlement():
    """Run EOD trade settlement."""
    pass

if __name__ == "__main__":
    cli()
'''.lstrip(),
        encoding="utf-8",
    )

    (root / "src" / "fix_gateway.py").write_text(
        '''
import quickfix

def handle_message(raw: str) -> bool:
    return "8=FIX.4.4" in raw
'''.lstrip(),
        encoding="utf-8",
    )

    (root / "sql").mkdir()
    (root / "sql" / "schema.sql").write_text(
        "CREATE TABLE trades (id INT PRIMARY KEY);\n",
        encoding="utf-8",
    )

    return root


def test_static_scanner_counts_languages_and_filters_ignore_dirs(tmp_path: Path) -> None:
    repo = _create_fixture_repo(tmp_path)
    repo_map = scan_repository(repo)

    assert repo_map.repo_name == repo.name
    # 3 Python files in src/ (ignored_dir/secret.py excluded via .gitignore)
    assert repo_map.language_breakdown.get(".py") == 3
    assert repo_map.language_breakdown.get(".sql") == 1
    # node_modules/*.js, __pycache__/*.pyc, runtime.log must be ignored
    assert ".js" not in repo_map.language_breakdown
    assert ".pyc" not in repo_map.language_breakdown
    assert ".log" not in repo_map.language_breakdown

    assert "pyproject.toml" in repo_map.manifests
    assert "Dockerfile" in repo_map.manifests
    assert "node_modules" not in repo_map.directory_tree_summary
    assert "ignored_dir" not in repo_map.directory_tree_summary
    assert "src/" in repo_map.directory_tree_summary


def test_static_scanner_detects_fastapi_cli_and_main_entrypoints(tmp_path: Path) -> None:
    repo = _create_fixture_repo(tmp_path)
    repo_map = scan_repository(repo)

    kinds = {(ep.file_path, ep.kind) for ep in repo_map.entry_points}
    assert ("src/api.py", "http_route") in kinds
    assert ("src/cli.py", "cli_command") in kinds
    assert ("src/cli.py", "main_entrypoint") in kinds

    http_eps = [ep for ep in repo_map.entry_points if ep.kind == "http_route"]
    assert any("/trades" in ep.symbol_or_route and "ingest_trade" in ep.symbol_or_route for ep in http_eps)


def test_static_scanner_detects_db_http_and_fix_integrations(tmp_path: Path) -> None:
    repo = _create_fixture_repo(tmp_path)
    repo_map = scan_repository(repo)

    detected_types = {item.system_type for item in repo_map.detected_integrations}
    assert "database" in detected_types
    assert "http_api" in detected_types
    assert "fix_or_trading_protocol" in detected_types

    db_items = [item for item in repo_map.detected_integrations if item.system_type == "database"]
    assert any(
        any(loc.startswith("src/api.py:") for loc in item.evidence_locations)
        for item in db_items
    )


def test_static_scanner_custom_ignore_dirs(tmp_path: Path) -> None:
    repo = _create_fixture_repo(tmp_path)
    repo_map = scan_repository(repo, ignore_dirs=["node_modules", "__pycache__", "sql"])

    assert ".sql" not in repo_map.language_breakdown
    assert "schema.sql" not in repo_map.directory_tree_summary

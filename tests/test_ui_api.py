"""Tests for the visual web workspace UI and FastAPI workspace endpoints."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.schemas import ExecutionFlow, OnboardingPack


def _create_sample_repo(root: Path, name: str) -> Path:
    repo = root / name
    repo.mkdir(parents=True, exist_ok=True)
    (repo / "pyproject.toml").write_text(f'[project]\nname = "{name}"\n', encoding="utf-8")
    (repo / ".env").write_text("ELENJICAL_API_KEY=ej_super_secret_token_12345\nPORT=8080\n", encoding="utf-8")
    (repo / "src").mkdir()
    (repo / "src" / "engine.py").write_text(
        "def match_order(order_id: str, qty: int) -> dict:\n"
        "    if qty <= 0:\n"
        "        raise ValueError('qty must be positive')\n"
        "    return {'order_id': order_id, 'status': 'FILLED'}\n",
        encoding="utf-8",
    )
    return repo


def _sample_pack(repo_name: str) -> OnboardingPack:
    return OnboardingPack(
        repo_name=repo_name,
        executive_overview="Matches inbound trade orders.",
        domain_and_lifecycle_summary="Orders enter match_order and transition to FILLED.",
        architecture_mermaid="flowchart TD\n    API[Order API] --> Engine[Match Engine]",
        data_flow_mermaid="sequenceDiagram\n    Client->>Engine: match_order()",
        critical_flows=[
            ExecutionFlow(
                flow_name="Order Matching Flow",
                trigger="match_order (src/engine.py:1)",
                business_purpose="Validates quantity and fills order.",
                step_by_step_trace=["1. Checks positive qty (src/engine.py:2-3)."],
                inputs=["order_id", "qty"],
                outputs_and_sinks=["FILLED status dict"],
                failure_modes_and_retries="Raises ValueError on invalid qty.",
            )
        ],
    )


def test_workspace_ui_state_files_search_and_exports(tmp_path: Path) -> None:
    repo_a = _create_sample_repo(tmp_path, "repo-alpha")
    repo_b = _create_sample_repo(tmp_path, "repo-beta")
    cfg = Settings(_env_file=None, LLM_API_KEY="ej_test_key")

    web_app = create_app(repo_a, config=cfg, pack=_sample_pack("repo-alpha"))
    client = TestClient(web_app)

    # 1. Home UI renders cleanly
    home = client.get("/")
    assert home.status_code == 200
    assert "Interactive Cited Q&amp;A" in home.text
    assert "Order Matching Flow" in home.text
    assert "Generate AI Pack" in home.text

    # 2. State endpoint
    state = client.get("/api/state")
    assert state.status_code == 200
    state_data = state.json()
    assert state_data["repo_name"] == "repo-alpha"
    assert state_data["has_api_key"] is True
    assert state_data["pack"]["repo_name"] == "repo-alpha"

    # 3. File listing & path jail
    files_resp = client.get("/api/files", params={"dir": "."})
    assert files_resp.status_code == 200
    names = [e["name"] for e in files_resp.json()["entries"]]
    assert "src" in names
    assert "pyproject.toml" in names

    escape_files = client.get("/api/files", params={"dir": ".."})
    assert escape_files.status_code == 403

    # 4. File reading, secret masking, and path jail
    code_resp = client.get("/api/file", params={"path": "src/engine.py", "start": 1, "end": 10})
    assert code_resp.status_code == 200
    code_data = code_resp.json()
    assert code_data["total_lines"] == 4
    assert code_data["lines"][0]["num"] == 1
    assert "match_order" in code_data["lines"][0]["text"]

    env_resp = client.get("/api/file", params={"path": ".env", "start": 1, "end": 10})
    assert env_resp.status_code == 200
    env_texts = "\n".join(line["text"] for line in env_resp.json()["lines"])
    assert "ej_super_secret_token_12345" not in env_texts
    assert "***REDACTED***" in env_texts

    escape_file = client.get("/api/file", params={"path": "../repo-beta/pyproject.toml"})
    assert escape_file.status_code == 403

    # 5. Symbol search
    search_resp = client.get("/api/search", params={"q": "match_order", "glob": "*.py"})
    assert search_resp.status_code == 200
    matches = search_resp.json()["matches"]
    assert len(matches) >= 1
    assert matches[0]["file_path"] == "src/engine.py"
    assert matches[0]["line_number"] == 1

    # 6. Export Markdown and HTML
    md_resp = client.get("/api/export/markdown")
    assert md_resp.status_code == 200
    assert "Order Matching Flow" in md_resp.text
    assert "attachment" in md_resp.headers["content-disposition"]

    html_resp = client.get("/api/export/html")
    assert html_resp.status_code == 200
    assert "Order Matching Flow" in html_resp.text

    # 7. Browse local directories & switch repository
    browse_resp = client.get("/api/browse", params={"path": str(tmp_path)})
    assert browse_resp.status_code == 200
    dirs = {d["name"]: d for d in browse_resp.json()["directories"]}
    assert "repo-beta" in dirs
    assert dirs["repo-beta"]["is_repo"] is True

    switch_resp = client.post("/api/repo", json={"repo_path": str(repo_b)})
    assert switch_resp.status_code == 200
    switched = switch_resp.json()
    assert switched["repo_name"] == "repo-beta"
    assert switched["pack"] is None

    # Export returns 404 when new repo has no generated pack yet
    no_pack_export = client.get("/api/export/markdown")
    assert no_pack_export.status_code == 404

    # Clear QA history endpoint
    clear_resp = client.post("/api/qa/clear")
    assert clear_resp.status_code == 200
    assert clear_resp.json()["status"] == "cleared"

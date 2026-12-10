"""Unit tests for path-jailed read-only exploration tools."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.tools import MAX_READ_LINES, ReadOnlyExplorerTools


@pytest.fixture
def sample_repo(tmp_path: Path) -> Path:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "settlement.py").write_text(
        "\n".join(f"line_{i} = 'settle_trade_{i}'" for i in range(1, 301)) + "\n",
        encoding="utf-8",
    )
    (tmp_path / "src" / "validator.py").write_text(
        "def validate_notional(amount: float) -> bool:\n"
        "    return amount > 0\n",
        encoding="utf-8",
    )
    (tmp_path / ".env").write_text(
        "LLM_API_KEY=ej_super_secret_token_12345\n"
        "DB_PASSWORD=topsecret\n",
        encoding="utf-8",
    )
    return tmp_path


def test_path_traversal_is_rejected(sample_repo: Path) -> None:
    tools = ReadOnlyExplorerTools(sample_repo)

    with pytest.raises(PermissionError):
        tools.read_file_lines("../outside.txt", 1, 10)

    with pytest.raises(PermissionError):
        tools.read_file_lines("src/../../etc/passwd", 1, 5)

    with pytest.raises(PermissionError):
        tools.list_directory("..")

    with pytest.raises(PermissionError):
        tools.search_symbol("root", file_glob="../../*")


def test_read_file_lines_clamps_to_200_lines_and_tracks_visited(sample_repo: Path) -> None:
    tools = ReadOnlyExplorerTools(sample_repo)

    result = tools.read_file_lines("src/settlement.py", 1, 500)
    lines = result.splitlines()
    # 1 header line + MAX_READ_LINES numbered source lines
    assert len(lines) == MAX_READ_LINES + 1
    assert "clamped to max 200 lines" in lines[0]
    assert "   1 | line_1 = 'settle_trade_1'" in lines[1]
    assert " 200 | line_200 = 'settle_trade_200'" in lines[-1]
    assert "src/settlement.py" in tools.visited_files


def test_read_file_lines_masks_env_secrets(sample_repo: Path) -> None:
    tools = ReadOnlyExplorerTools(sample_repo)

    result = tools.read_file_lines(".env", 1, 10)
    assert "ej_super_secret_token_12345" not in result
    assert "topsecret" not in result
    assert "LLM_API_KEY=***REDACTED***" in result
    assert "DB_PASSWORD=***REDACTED***" in result


def test_search_symbol_finds_matches_and_respects_glob(sample_repo: Path) -> None:
    tools = ReadOnlyExplorerTools(sample_repo)

    matches = tools.search_symbol("validate_notional", file_glob="*.py")
    assert "src/validator.py:1:" in matches
    assert "def validate_notional" in matches

    no_matches = tools.search_symbol("validate_notional", file_glob="*.sql")
    assert "No matches found" in no_matches


def test_list_directory_and_execute_tool_dispatcher(sample_repo: Path) -> None:
    tools = ReadOnlyExplorerTools(sample_repo)

    listing = tools.list_directory("src")
    assert "settlement.py" in listing
    assert "validator.py" in listing

    # Dispatcher increments tool_calls_count and safely traps PermissionError
    err = tools.execute_tool("read_file_lines", '{"file_path": "../escape.txt", "start_line": 1, "end_line": 5}')
    assert "Access denied" in err
    assert tools.tool_calls_count == 1

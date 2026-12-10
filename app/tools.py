"""Path-jailed, strictly read-only codebase investigation tools."""

from __future__ import annotations

import fnmatch
import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from app.config import DEFAULT_IGNORE_DIRS

MAX_READ_LINES = 200
MAX_SEARCH_MATCHES_PER_FILE = 40
MAX_SEARCH_TOTAL_LINES = 120
MAX_TOOL_OUTPUT_CHARS = 16_000

_ENV_ASSIGNMENT_RE = re.compile(r"^(\s*(?:export\s+)?[A-Za-z_][A-Za-z0-9_]*\s*=\s*)(.+)$")
_SECRET_TOKEN_RE = re.compile(
    r"\b(?:ej_[A-Za-z0-9_\-]{6,}|sk-[A-Za-z0-9_\-]{10,}|ghp_[A-Za-z0-9]{10,}|AKIA[0-9A-Z]{16})\b"
)


def _is_secret_env_file(path: Path) -> bool:
    name = path.name.lower()
    if name in {".env.example", ".env.sample", ".env.template"}:
        return False
    return name == ".env" or name.startswith(".env.")


def _mask_secret_line(line: str, is_env_file: bool) -> str:
    if is_env_file:
        match = _ENV_ASSIGNMENT_RE.match(line)
        if match:
            prefix, value = match.groups()
            stripped_val = value.strip()
            if stripped_val and not stripped_val.startswith("#"):
                return f"{prefix}***REDACTED***"
    return _SECRET_TOKEN_RE.sub("***REDACTED***", line)


class ReadOnlyExplorerTools:
    """Strictly read-only exploration toolkit jailed to a single repository root."""

    def __init__(self, repo_root: Path, ignore_dirs: list[str] | None = None) -> None:
        resolved = Path(repo_root).resolve()
        if not resolved.exists() or not resolved.is_dir():
            raise FileNotFoundError(f"Repository root not found: {resolved}")
        self.repo_root: Path = resolved
        self.ignore_dirs: set[str] = set(
            ignore_dirs if ignore_dirs is not None else DEFAULT_IGNORE_DIRS
        )
        self.tool_calls_count: int = 0
        self.visited_files: set[str] = set()

    def _resolve_safe_path(self, rel_path: str) -> Path:
        """Resolve `rel_path` strictly inside `self.repo_root`, raising PermissionError on escape."""
        if not rel_path or not isinstance(rel_path, str):
            raise ValueError("Path must be a non-empty string.")
        candidate = Path(rel_path)
        target = candidate.resolve() if candidate.is_absolute() else (self.repo_root / candidate).resolve()
        try:
            target.relative_to(self.repo_root)
        except ValueError as exc:
            raise PermissionError(
                f"Access denied: path '{rel_path}' escapes repository root '{self.repo_root}'."
            ) from exc
        return target

    def search_symbol(self, query: str, file_glob: str | None = None) -> str:
        """Search for symbols, callers, SQL queries, or config keys inside `repo_root`."""
        cleaned_query = query.strip()
        if not cleaned_query:
            return "Error: search query must be non-empty."

        if file_glob is not None and (
            ".." in file_glob or file_glob.startswith("/") or file_glob.startswith("\\")
        ):
            raise PermissionError(f"Access denied: unsafe file_glob '{file_glob}'.")

        rg_bin = shutil.which("rg")
        if rg_bin:
            return self._search_with_rg(rg_bin, cleaned_query, file_glob)
        return self._search_python_fallback(cleaned_query, file_glob)

    def _search_with_rg(self, rg_bin: str, query: str, file_glob: str | None) -> str:
        cmd: list[str] = [
            rg_bin,
            "-n",
            "--max-count",
            str(MAX_SEARCH_MATCHES_PER_FILE),
            "--no-heading",
            "--color",
            "never",
        ]
        for ignored in sorted(self.ignore_dirs):
            cmd.extend(["--glob", f"!{ignored}/**"])
        if file_glob:
            cmd.extend(["--glob", file_glob])
        cmd.extend(["--", query, "."])

        try:
            proc = subprocess.run(
                cmd,
                cwd=self.repo_root,
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            return f"Search error: {exc}"

        if proc.returncode not in (0, 1):
            # Retry as fixed-string search if regex syntax failed
            fixed_cmd = cmd[:1] + ["-F"] + cmd[1:]
            proc = subprocess.run(
                fixed_cmd,
                cwd=self.repo_root,
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )

        raw_lines = [line for line in proc.stdout.splitlines() if line.strip()]
        if not raw_lines:
            return f"No matches found for '{query}'."

        normalized: list[str] = []
        for line in raw_lines[:MAX_SEARCH_TOTAL_LINES]:
            cleaned_line = line[2:] if line.startswith("./") else line
            normalized.append(_SECRET_TOKEN_RE.sub("***REDACTED***", cleaned_line))

        output = "\n".join(normalized)
        if len(raw_lines) > MAX_SEARCH_TOTAL_LINES:
            output += f"\n... ({len(raw_lines) - MAX_SEARCH_TOTAL_LINES} additional matches omitted)"
        return output[:MAX_TOOL_OUTPUT_CHARS]

    def _search_python_fallback(self, query: str, file_glob: str | None) -> str:
        try:
            pattern = re.compile(query)
        except re.error:
            pattern = re.compile(re.escape(query))

        matches: list[str] = []
        total_overflow = 0

        for current_root, dirnames, filenames in os.walk(self.repo_root, topdown=True):
            dirnames[:] = sorted(d for d in dirnames if d not in self.ignore_dirs)
            current_path = Path(current_root)
            for filename in sorted(filenames):
                file_path = current_path / filename
                rel_posix = file_path.relative_to(self.repo_root).as_posix()
                if file_glob and not (
                    fnmatch.fnmatch(filename, file_glob) or fnmatch.fnmatch(rel_posix, file_glob)
                ):
                    continue
                try:
                    if file_path.stat().st_size > 512 * 1024:
                        continue
                    text = file_path.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue

                is_env = _is_secret_env_file(file_path)
                file_hits = 0
                for lineno, line in enumerate(text.splitlines(), start=1):
                    if pattern.search(line):
                        file_hits += 1
                        if len(matches) < MAX_SEARCH_TOTAL_LINES:
                            safe_line = _mask_secret_line(line, is_env)
                            matches.append(f"{rel_posix}:{lineno}:{safe_line}")
                        else:
                            total_overflow += 1
                        if file_hits >= MAX_SEARCH_MATCHES_PER_FILE:
                            break

        if not matches:
            return f"No matches found for '{query}'."

        output = "\n".join(matches)
        if total_overflow > 0:
            output += f"\n... ({total_overflow} additional matches omitted)"
        return output[:MAX_TOOL_OUTPUT_CHARS]

    def read_file_lines(self, file_path: str, start_line: int, end_line: int) -> str:
        """Read up to 200 lines from a file inside `repo_root` with 1-based line numbers."""
        target = self._resolve_safe_path(file_path)
        if not target.exists():
            raise FileNotFoundError(f"File not found: {file_path}")
        if not target.is_file():
            raise IsADirectoryError(f"Path is a directory, not a file: {file_path}")

        rel_posix = target.relative_to(self.repo_root).as_posix()
        self.visited_files.add(rel_posix)

        clamped_start = max(1, int(start_line))
        requested_end = max(clamped_start, int(end_line))
        was_clamped = (requested_end - clamped_start + 1) > MAX_READ_LINES
        clamped_end = min(requested_end, clamped_start + MAX_READ_LINES - 1)

        all_lines = target.read_text(encoding="utf-8", errors="replace").splitlines()
        total_lines = len(all_lines)
        if total_lines == 0:
            return f"[{rel_posix}] (empty file)"

        actual_end = min(clamped_end, total_lines)
        if clamped_start > total_lines:
            return f"[{rel_posix}] Requested start_line={clamped_start} exceeds file length ({total_lines} lines)."

        is_env = _is_secret_env_file(target)
        formatted = [
            f"{lineno:4d} | {_mask_secret_line(all_lines[lineno - 1], is_env)}"
            for lineno in range(clamped_start, actual_end + 1)
        ]

        header = f"[{rel_posix} | lines {clamped_start}-{actual_end} of {total_lines}]"
        if was_clamped:
            header += f" (clamped to max {MAX_READ_LINES} lines)"
        return "\n".join([header, *formatted])[:MAX_TOOL_OUTPUT_CHARS]

    def list_directory(self, rel_dir: str = ".") -> str:
        """List subdirectories and files at `rel_dir` inside `repo_root`."""
        target = self._resolve_safe_path(rel_dir)
        if not target.exists():
            raise FileNotFoundError(f"Directory not found: {rel_dir}")
        if not target.is_dir():
            raise NotADirectoryError(f"Not a directory: {rel_dir}")

        rel_posix = target.relative_to(self.repo_root).as_posix()
        dirs: list[str] = []
        files: list[str] = []

        for entry in sorted(target.iterdir(), key=lambda p: p.name):
            if entry.name in self.ignore_dirs:
                continue
            if entry.is_dir():
                dirs.append(f"{entry.name}/")
            else:
                try:
                    size = entry.stat().st_size
                except OSError:
                    size = 0
                files.append(f"{entry.name} ({size} bytes)")

        lines = [f"Directory: {rel_posix}"]
        lines.extend(dirs)
        lines.extend(files)
        if len(lines) == 1:
            lines.append("(empty)")
        return "\n".join(lines)[:MAX_TOOL_OUTPUT_CHARS]

    def git_file_history(self, file_path: str, limit: int = 8) -> str:
        """Run `git log -n <limit> --oneline -- <file_path>` for recent file evolution."""
        target = self._resolve_safe_path(file_path)
        rel_posix = target.relative_to(self.repo_root).as_posix()
        clamped_limit = max(1, min(int(limit), 50))

        try:
            proc = subprocess.run(
                [
                    "git",
                    "-C",
                    str(self.repo_root),
                    "log",
                    "-n",
                    str(clamped_limit),
                    "--oneline",
                    "--",
                    rel_posix,
                ],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            return f"Git history unavailable: {exc}"

        if proc.returncode != 0:
            return f"Git history unavailable for '{rel_posix}' (not a git repository or no commits)."

        output = proc.stdout.strip()
        if not output:
            return f"No git commits found for '{rel_posix}'."
        return f"Git history for {rel_posix}:\n{output}"

    @staticmethod
    def get_openai_tool_schemas() -> list[dict[str, Any]]:
        """Return OpenAI-compatible function tool definitions for all read-only tools."""
        return [
            {
                "type": "function",
                "function": {
                    "name": "search_symbol",
                    "description": (
                        "Search for symbol definitions, callers, SQL queries, routes, or config keys "
                        "across the repository using ripgrep."
                    ),
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "query": {
                                "type": "string",
                                "description": "Regex or literal string to search for.",
                            },
                            "file_glob": {
                                "type": "string",
                                "description": "Optional glob filter such as '*.py' or '*.sql'.",
                            },
                        },
                        "required": ["query"],
                        "additionalProperties": False,
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "read_file_lines",
                    "description": (
                        "Read up to 200 lines from a file inside the repository with 1-based line numbers."
                    ),
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "file_path": {
                                "type": "string",
                                "description": "Repository-relative file path.",
                            },
                            "start_line": {
                                "type": "integer",
                                "description": "1-based start line number.",
                            },
                            "end_line": {
                                "type": "integer",
                                "description": "1-based end line number (inclusive, max 200 lines).",
                            },
                        },
                        "required": ["file_path", "start_line", "end_line"],
                        "additionalProperties": False,
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "list_directory",
                    "description": "List files and subdirectories at a repository-relative directory path.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "rel_dir": {
                                "type": "string",
                                "description": "Repository-relative directory path (default '.').",
                            }
                        },
                        "required": [],
                        "additionalProperties": False,
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "git_file_history",
                    "description": "Retrieve recent git commit subjects for a file to understand its history and intent.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "file_path": {
                                "type": "string",
                                "description": "Repository-relative file path.",
                            },
                            "limit": {
                                "type": "integer",
                                "description": "Maximum number of commits to show (default 8).",
                            },
                        },
                        "required": ["file_path"],
                        "additionalProperties": False,
                    },
                },
            },
        ]

    def execute_tool(self, name: str, arguments: dict[str, Any] | str) -> str:
        """Dispatch an LLM tool call safely and return a string result."""
        self.tool_calls_count += 1
        if isinstance(arguments, str):
            try:
                parsed_args: dict[str, Any] = json.loads(arguments) if arguments.strip() else {}
            except json.JSONDecodeError as exc:
                return f"Tool argument JSON error: {exc}"
        else:
            parsed_args = arguments

        try:
            if name == "search_symbol":
                return self.search_symbol(
                    query=str(parsed_args.get("query", "")),
                    file_glob=parsed_args.get("file_glob"),
                )
            if name == "read_file_lines":
                return self.read_file_lines(
                    file_path=str(parsed_args.get("file_path", "")),
                    start_line=int(parsed_args.get("start_line", 1)),
                    end_line=int(parsed_args.get("end_line", 120)),
                )
            if name == "list_directory":
                return self.list_directory(rel_dir=str(parsed_args.get("rel_dir", ".")))
            if name == "git_file_history":
                return self.git_file_history(
                    file_path=str(parsed_args.get("file_path", "")),
                    limit=int(parsed_args.get("limit", 8)),
                )
            return f"Unknown tool: {name}"
        except (PermissionError, FileNotFoundError, IsADirectoryError, NotADirectoryError, ValueError) as exc:
            return f"Tool error ({name}): {exc}"

"""Deterministic zero-LLM static topology pre-scanner for repositories."""

from __future__ import annotations

import ast
import fnmatch
import os
import re
import subprocess
from collections import Counter, defaultdict
from pathlib import Path
from typing import Literal

from app.config import DEFAULT_IGNORE_DIRS
from app.schemas import EntryPoint, ExternalIntegration, StaticRepoMap

MAX_TREE_LINES = 150
MAX_SCAN_FILE_BYTES = 512 * 1024  # 512 KB per file
MAX_EVIDENCE_PER_INTEGRATION = 10

MANIFEST_FILENAMES = {
    "pyproject.toml",
    "requirements.txt",
    "requirements-dev.txt",
    "setup.py",
    "setup.cfg",
    "pipfile",
    "package.json",
    "pom.xml",
    "build.gradle",
    "build.gradle.kts",
    "cargo.toml",
    "go.mod",
    "dockerfile",
    "docker-compose.yml",
    "docker-compose.yaml",
    "makefile",
}

TEXT_SOURCE_EXTENSIONS = {
    ".py",
    ".js",
    ".jsx",
    ".ts",
    ".tsx",
    ".java",
    ".kt",
    ".go",
    ".rs",
    ".rb",
    ".cs",
    ".php",
    ".scala",
    ".sql",
    ".sh",
    ".bash",
    ".yml",
    ".yaml",
    ".xml",
    ".toml",
    ".ini",
    ".cfg",
    ".conf",
    ".properties",
}

HTTP_DECORATOR_METHODS = {
    "get",
    "post",
    "put",
    "delete",
    "patch",
    "options",
    "head",
    "route",
    "api_route",
    "websocket",
}
CLI_DECORATOR_NAMES = {"command", "callback", "group"}
SCHEDULER_DECORATOR_NAMES = {
    "task",
    "shared_task",
    "scheduled_job",
    "periodic_task",
    "cron",
    "job",
}
QUEUE_DECORATOR_NAMES = {"subscriber", "consumer", "agent", "listener"}

# Multi-language regex entry point patterns
REGEX_ENTRYPOINT_PATTERNS: list[
    tuple[
        Literal[
            "http_route",
            "cli_command",
            "scheduler_cron",
            "queue_consumer",
            "main_entrypoint",
            "script",
        ],
        re.Pattern[str],
    ]
] = [
    (
        "http_route",
        re.compile(
            r"""@\w+\.(?:get|post|put|delete|patch|route|api_route)\s*\(\s*['"]([^'"]+)['"]"""
        ),
    ),
    (
        "http_route",
        re.compile(
            r"""@(?:Get|Post|Put|Delete|Patch|Request)Mapping\s*\(\s*(?:value\s*=\s*)?['"]([^'"]+)['"]"""
        ),
    ),
    (
        "http_route",
        re.compile(
            r"""\b(?:app|router)\.(?:get|post|put|delete|patch)\s*\(\s*['"]([^'"]+)['"]"""
        ),
    ),
    (
        "cli_command",
        re.compile(r"""@\w+\.command\s*\(([^)]*)\)"""),
    ),
    (
        "scheduler_cron",
        re.compile(r"""@(?:Scheduled|celery\.\w*task|shared_task)\b([^\n]*)"""),
    ),
    (
        "queue_consumer",
        re.compile(r"""@(?:KafkaListener|RabbitListener|JmsListener)\s*\(([^)]*)\)"""),
    ),
    (
        "main_entrypoint",
        re.compile(r"""if\s+__name__\s*==\s*['"]__main__['"]\s*:"""),
    ),
]

IntegrationSystemType = Literal[
    "database",
    "message_queue",
    "http_api",
    "fix_or_trading_protocol",
    "file_storage",
    "cache",
    "other",
]

# (system_type, canonical_name, regex)
INTEGRATION_RULES: list[tuple[IntegrationSystemType, str, re.Pattern[str]]] = [
    # Databases
    (
        "database",
        "SQLAlchemy / ORM",
        re.compile(r"\b(?:sqlalchemy|create_engine|sessionmaker|DeclarativeBase)\b"),
    ),
    (
        "database",
        "PostgreSQL",
        re.compile(r"\b(?:psycopg2?|asyncpg)\b|postgresql(?:\+\w+)?://", re.IGNORECASE),
    ),
    (
        "database",
        "MySQL / MariaDB",
        re.compile(r"\b(?:pymysql|mysqlclient|aiomysql)\b|mysql(?:\+\w+)?://", re.IGNORECASE),
    ),
    (
        "database",
        "Oracle / Sybase / ODBC",
        re.compile(r"\b(?:cx_Oracle|oracledb|pyodbc|pymssql)\b|jdbc:oracle", re.IGNORECASE),
    ),
    (
        "database",
        "SQLite",
        re.compile(r"\bsqlite3\b|sqlite(?:\+\w+)?://", re.IGNORECASE),
    ),
    (
        "database",
        "MongoDB",
        re.compile(r"\b(?:pymongo|motor|mongoose)\b|mongodb(?:\+srv)?://", re.IGNORECASE),
    ),
    (
        "database",
        "Raw SQL Query",
        re.compile(r"""['"]\s*(?:SELECT\s+.+?\s+FROM|INSERT\s+INTO|UPDATE\s+\w+\s+SET)\b""", re.IGNORECASE),
    ),
    # Caches
    (
        "cache",
        "Redis",
        re.compile(r"\b(?:import\s+redis|from\s+redis|aioredis|Redis\s*\()\b|redis://", re.IGNORECASE),
    ),
    (
        "cache",
        "Memcached",
        re.compile(r"\b(?:pymemcache|memcache)\b", re.IGNORECASE),
    ),
    # Message queues
    (
        "message_queue",
        "Kafka",
        re.compile(r"\b(?:confluent_kafka|aiokafka|KafkaProducer|KafkaConsumer|kafka)\b"),
    ),
    (
        "message_queue",
        "RabbitMQ / AMQP",
        re.compile(r"\b(?:pika|aio_pika|kombu|RabbitListener)\b|amqps?://", re.IGNORECASE),
    ),
    (
        "message_queue",
        "Celery Task Queue",
        re.compile(r"\b(?:from\s+celery|import\s+celery|Celery\s*\()\b"),
    ),
    (
        "message_queue",
        "IBM MQ / JMS / ActiveMQ",
        re.compile(r"\b(?:pymqi|stomp|JmsListener|ActiveMQ)\b", re.IGNORECASE),
    ),
    (
        "message_queue",
        "AWS SQS / SNS",
        re.compile(r"""boto3\.client\s*\(\s*['"](?:sqs|sns)['"]"""),
    ),
    # HTTP APIs
    (
        "http_api",
        "httpx HTTP Client",
        re.compile(r"\b(?:import\s+httpx|from\s+httpx|httpx\.(?:Async)?Client|httpx\.(?:get|post|put|delete))\b"),
    ),
    (
        "http_api",
        "requests HTTP Client",
        re.compile(r"\b(?:import\s+requests|from\s+requests|requests\.(?:get|post|put|delete|patch|Session))\b"),
    ),
    (
        "http_api",
        "aiohttp HTTP Client",
        re.compile(r"\b(?:import\s+aiohttp|from\s+aiohttp|ClientSession)\b"),
    ),
    (
        "http_api",
        "HTTP Client (axios / fetch / RestTemplate)",
        re.compile(r"\b(?:axios\.(?:get|post|put|delete)|RestTemplate|WebClient\.builder)\b"),
    ),
    # FIX / Trading / Financial protocols
    (
        "fix_or_trading_protocol",
        "FIX Protocol",
        re.compile(r"\b(?:quickfix|simplefix|FIX\.4\.[24]|FIXT\.1\.1|8=FIX)\b"),
    ),
    (
        "fix_or_trading_protocol",
        "SWIFT / ISO20022 / FpML",
        re.compile(r"\b(?:FpML|ISO20022|MT54[0-9]|MT300|MT103|SWIFT)\b", re.IGNORECASE),
    ),
    (
        "fix_or_trading_protocol",
        "Market Data / OMS (Bloomberg / Refinitiv / Murex)",
        re.compile(r"\b(?:blpapi|refinitiv|murex|calypso|sophis|kondor)\b", re.IGNORECASE),
    ),
    (
        "fix_or_trading_protocol",
        "SOAP / XML Messaging",
        re.compile(r"\b(?:zeep|suds|lxml\.etree|xml\.etree\.ElementTree)\b"),
    ),
    # File storage / File drops
    (
        "file_storage",
        "SFTP / FTP File Transfer",
        re.compile(r"\b(?:paramiko|pysftp|ftplib|SFTPClient)\b"),
    ),
    (
        "file_storage",
        "AWS S3 / Cloud Object Storage",
        re.compile(r"""boto3\.client\s*\(\s*['"]s3['"]|\bs3://|google\.cloud\.storage|azure\.storage\.blob"""),
    ),
    (
        "file_storage",
        "Batch File Drop / CSV / Parquet",
        re.compile(r"\b(?:csv\.DictReader|csv\.writer|read_parquet|to_parquet|watchdog\.observers)\b"),
    ),
]


def _load_gitignore_patterns(repo_root: Path) -> list[str]:
    """Load non-comment patterns from the repository root `.gitignore`, if present."""
    gitignore_path = repo_root / ".gitignore"
    if not gitignore_path.is_file():
        return []
    patterns: list[str] = []
    try:
        for raw_line in gitignore_path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or line.startswith("!"):
                continue
            patterns.append(line)
    except OSError:
        return []
    return patterns


def _is_gitignored(rel_posix: str, name: str, is_dir: bool, patterns: list[str]) -> bool:
    """Best-effort matcher for `.gitignore` patterns."""
    for raw in patterns:
        dir_only = raw.endswith("/")
        pattern = raw.rstrip("/")
        if dir_only and not is_dir:
            # Also match children of an ignored directory
            if rel_posix == pattern or rel_posix.startswith(f"{pattern}/"):
                return True
            continue
        anchored = pattern.startswith("/")
        clean_pattern = pattern.lstrip("/")
        if anchored:
            if fnmatch.fnmatch(rel_posix, clean_pattern) or rel_posix.startswith(
                f"{clean_pattern}/"
            ):
                return True
        else:
            if (
                fnmatch.fnmatch(name, clean_pattern)
                or fnmatch.fnmatch(rel_posix, clean_pattern)
                or fnmatch.fnmatch(rel_posix, f"*/{clean_pattern}")
            ):
                return True
    return False


def _is_manifest(filename: str) -> bool:
    lower = filename.lower()
    if lower in MANIFEST_FILENAMES:
        return True
    return lower.startswith("dockerfile.") or (
        lower.startswith("requirements") and lower.endswith(".txt")
    )


def _extract_decorator_name(node: ast.expr) -> tuple[str | None, str | None, str]:
    """Return (owner_name, attr_or_func_name, first_string_arg) for a decorator expression."""
    call_arg = ""
    target = node
    if isinstance(node, ast.Call):
        target = node.func
        if node.args and isinstance(node.args[0], ast.Constant) and isinstance(
            node.args[0].value, str
        ):
            call_arg = node.args[0].value
        else:
            for kw in node.keywords:
                if (
                    kw.arg in {"path", "name", "rule"}
                    and isinstance(kw.value, ast.Constant)
                    and isinstance(kw.value.value, str)
                ):
                    call_arg = kw.value.value
                    break
    if isinstance(target, ast.Attribute):
        owner = target.value.id if isinstance(target.value, ast.Name) else None
        return owner, target.attr, call_arg
    if isinstance(target, ast.Name):
        return None, target.id, call_arg
    return None, None, call_arg


def _scan_python_ast(rel_posix: str, content: str) -> list[EntryPoint]:
    """Use Python's `ast` module to accurately detect entry points in Python files."""
    entry_points: list[EntryPoint] = []
    tree = ast.parse(content, filename=rel_posix)

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for dec in node.decorator_list:
                owner, attr, first_arg = _extract_decorator_name(dec)
                if not attr:
                    continue
                lower_attr = attr.lower()
                if lower_attr in HTTP_DECORATOR_METHODS:
                    method = lower_attr.upper() if lower_attr != "route" else "ROUTE"
                    route_label = f"{method} {first_arg} ({node.name})" if first_arg else f"{method} ({node.name})"
                    entry_points.append(
                        EntryPoint(
                            file_path=rel_posix,
                            line_number=dec.lineno,
                            kind="http_route",
                            symbol_or_route=route_label,
                        )
                    )
                elif lower_attr in CLI_DECORATOR_NAMES:
                    cmd_label = first_arg or node.name
                    prefix = f"{owner}." if owner else ""
                    entry_points.append(
                        EntryPoint(
                            file_path=rel_posix,
                            line_number=dec.lineno,
                            kind="cli_command",
                            symbol_or_route=f"{prefix}{attr}:{cmd_label}",
                        )
                    )
                elif lower_attr in SCHEDULER_DECORATOR_NAMES:
                    entry_points.append(
                        EntryPoint(
                            file_path=rel_posix,
                            line_number=dec.lineno,
                            kind="scheduler_cron",
                            symbol_or_route=f"@{attr} {node.name}",
                        )
                    )
                elif lower_attr in QUEUE_DECORATOR_NAMES:
                    label = f"@{attr}({first_arg}) {node.name}" if first_arg else f"@{attr} {node.name}"
                    entry_points.append(
                        EntryPoint(
                            file_path=rel_posix,
                            line_number=dec.lineno,
                            kind="queue_consumer",
                            symbol_or_route=label,
                        )
                    )

        elif isinstance(node, ast.If):
            # Detect: if __name__ == "__main__":
            test = node.test
            if isinstance(test, ast.Compare) and len(test.ops) == 1 and isinstance(
                test.ops[0], ast.Eq
            ):
                left = test.left
                right = test.comparators[0] if test.comparators else None
                is_name_main = (
                    isinstance(left, ast.Name)
                    and left.id == "__name__"
                    and isinstance(right, ast.Constant)
                    and right.value == "__main__"
                ) or (
                    isinstance(right, ast.Name)
                    and right.id == "__name__"
                    and isinstance(left, ast.Constant)
                    and left.value == "__main__"
                )
                if is_name_main:
                    entry_points.append(
                        EntryPoint(
                            file_path=rel_posix,
                            line_number=node.lineno,
                            kind="main_entrypoint",
                            symbol_or_route='if __name__ == "__main__"',
                        )
                    )

        elif isinstance(node, ast.Call):
            func = node.func
            call_name = ""
            if isinstance(func, ast.Attribute):
                call_name = func.attr
            elif isinstance(func, ast.Name):
                call_name = func.id

            if call_name == "ArgumentParser":
                entry_points.append(
                    EntryPoint(
                        file_path=rel_posix,
                        line_number=node.lineno,
                        kind="cli_command",
                        symbol_or_route="argparse.ArgumentParser",
                    )
                )
            elif call_name in {"KafkaConsumer", "AIOKafkaConsumer", "basic_consume"}:
                entry_points.append(
                    EntryPoint(
                        file_path=rel_posix,
                        line_number=node.lineno,
                        kind="queue_consumer",
                        symbol_or_route=call_name,
                    )
                )
            elif call_name == "add_job":
                entry_points.append(
                    EntryPoint(
                        file_path=rel_posix,
                        line_number=node.lineno,
                        kind="scheduler_cron",
                        symbol_or_route="scheduler.add_job",
                    )
                )

    return entry_points


def _scan_regex_entrypoints(rel_posix: str, lines: list[str], suffix: str) -> list[EntryPoint]:
    """Detect entry points via regex for non-Python files or unparseable legacy Python."""
    entry_points: list[EntryPoint] = []
    if suffix in {".sh", ".bash"} and lines and lines[0].startswith("#!"):
        entry_points.append(
            EntryPoint(
                file_path=rel_posix,
                line_number=1,
                kind="script",
                symbol_or_route=lines[0].strip(),
            )
        )
    for lineno, line in enumerate(lines, start=1):
        for kind, pattern in REGEX_ENTRYPOINT_PATTERNS:
            match = pattern.search(line)
            if match:
                symbol = match.group(1).strip() if match.lastindex else match.group(0).strip()
                entry_points.append(
                    EntryPoint(
                        file_path=rel_posix,
                        line_number=lineno,
                        kind=kind,
                        symbol_or_route=symbol or match.group(0).strip(),
                    )
                )
    return entry_points


def _scan_integrations(
    rel_posix: str,
    lines: list[str],
    bucket: dict[tuple[IntegrationSystemType, str], list[str]],
) -> None:
    """Scan lines of a file for external I/O and integration signatures."""
    for lineno, line in enumerate(lines, start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or stripped.startswith("//"):
            continue
        for system_type, label, pattern in INTEGRATION_RULES:
            if pattern.search(line):
                evidence_list = bucket[(system_type, label)]
                loc = f"{rel_posix}:{lineno}"
                if loc not in evidence_list and len(evidence_list) < MAX_EVIDENCE_PER_INTEGRATION:
                    evidence_list.append(loc)


def _get_git_hotspots(repo_root: Path, top_n: int = 10) -> list[tuple[str, int]]:
    """Return top-N most frequently modified files over the last 100 commits."""
    try:
        proc = subprocess.run(
            ["git", "-C", str(repo_root), "log", "--format=format:", "--name-only", "-n", "100"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return []

    if proc.returncode != 0:
        return []

    counts: Counter[str] = Counter()
    for line in proc.stdout.splitlines():
        cleaned = line.strip()
        if cleaned:
            counts[cleaned] += 1
    return counts.most_common(top_n)


def _build_directory_tree(repo_root: Path, rel_paths: list[str], rel_dirs: list[str]) -> str:
    """Build a bounded, indented ASCII directory tree (max MAX_TREE_LINES lines)."""
    children_dirs: dict[str, list[str]] = defaultdict(list)
    children_files: dict[str, list[str]] = defaultdict(list)

    for d in sorted(set(rel_dirs)):
        parent = str(Path(d).parent.as_posix())
        if parent == ".":
            parent = ""
        children_dirs[parent].append(d)

    for f in sorted(set(rel_paths)):
        parent = str(Path(f).parent.as_posix())
        if parent == ".":
            parent = ""
        children_files[parent].append(f)

    lines: list[str] = [f"{repo_root.name}/"]
    truncated = False

    def _walk(parent_key: str, prefix: str) -> None:
        nonlocal truncated
        if truncated:
            return
        dirs = children_dirs.get(parent_key, [])
        files = children_files.get(parent_key, [])
        entries: list[tuple[bool, str]] = [(True, d) for d in dirs] + [(False, f) for f in files]

        for idx, (is_dir, rel) in enumerate(entries):
            if len(lines) >= MAX_TREE_LINES - 1:
                truncated = True
                return
            is_last = idx == len(entries) - 1
            connector = "└── " if is_last else "├── "
            name = Path(rel).name + ("/" if is_dir else "")
            lines.append(f"{prefix}{connector}{name}")
            if is_dir:
                next_prefix = prefix + ("    " if is_last else "│   ")
                _walk(rel, next_prefix)
                if truncated:
                    return

    _walk("", "")
    if truncated:
        lines.append(f"... (tree truncated at {MAX_TREE_LINES} lines)")
    return "\n".join(lines)


def scan_repository(
    repo_root: Path,
    ignore_dirs: list[str] | None = None,
) -> StaticRepoMap:
    """Perform a fast, deterministic, zero-LLM topology pre-scan of a repository."""
    root = Path(repo_root).resolve()
    if not root.exists() or not root.is_dir():
        raise FileNotFoundError(f"Repository path does not exist or is not a directory: {root}")

    ignore_set = set(ignore_dirs if ignore_dirs is not None else DEFAULT_IGNORE_DIRS)
    gitignore_patterns = _load_gitignore_patterns(root)

    ext_counter: Counter[str] = Counter()
    manifests: list[str] = []
    rel_files: list[str] = []
    rel_dirs: list[str] = []
    entry_points: list[EntryPoint] = []
    integrations_bucket: dict[tuple[IntegrationSystemType, str], list[str]] = defaultdict(list)

    for current_root, dirnames, filenames in os.walk(root, topdown=True):
        current_path = Path(current_root)
        rel_dir_path = current_path.relative_to(root)

        # Prune ignored directories in-place (sorted for deterministic traversal)
        kept_dirs: list[str] = []
        for dirname in sorted(dirnames):
            if dirname in ignore_set:
                continue
            candidate_rel = (
                dirname if rel_dir_path == Path(".") else f"{rel_dir_path.as_posix()}/{dirname}"
            )
            if _is_gitignored(candidate_rel, dirname, True, gitignore_patterns):
                continue
            kept_dirs.append(dirname)
            rel_dirs.append(candidate_rel)
        dirnames[:] = kept_dirs

        for filename in sorted(filenames):
            file_path = current_path / filename
            rel_posix = (
                filename if rel_dir_path == Path(".") else f"{rel_dir_path.as_posix()}/{filename}"
            )
            if _is_gitignored(rel_posix, filename, False, gitignore_patterns):
                continue

            rel_files.append(rel_posix)

            # Language/extension breakdown
            suffix = file_path.suffix.lower()
            ext_key = suffix if suffix else filename
            ext_counter[ext_key] += 1

            # Build & dependency manifests
            if _is_manifest(filename):
                manifests.append(rel_posix)

            # Inspect source files for entry points and integrations
            if suffix in TEXT_SOURCE_EXTENSIONS or filename.lower() in {"dockerfile", "makefile"}:
                try:
                    if file_path.stat().st_size > MAX_SCAN_FILE_BYTES:
                        continue
                    content = file_path.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue

                lines = content.splitlines()
                if suffix == ".py":
                    try:
                        entry_points.extend(_scan_python_ast(rel_posix, content))
                    except SyntaxError:
                        entry_points.extend(_scan_regex_entrypoints(rel_posix, lines, suffix))
                else:
                    entry_points.extend(_scan_regex_entrypoints(rel_posix, lines, suffix))

                _scan_integrations(rel_posix, lines, integrations_bucket)

    # Deduplicate entry points while preserving order
    seen_eps: set[tuple[str, int, str, str]] = set()
    unique_entry_points: list[EntryPoint] = []
    for ep in entry_points:
        key = (ep.file_path, ep.line_number, ep.kind, ep.symbol_or_route)
        if key not in seen_eps:
            seen_eps.add(key)
            unique_entry_points.append(ep)

    detected_integrations = [
        ExternalIntegration(
            system_type=sys_type,
            name_or_target=name,
            evidence_locations=locs,
        )
        for (sys_type, name), locs in sorted(
            integrations_bucket.items(),
            key=lambda item: (-len(item[1]), item[0][0], item[0][1]),
        )
    ]

    language_breakdown = dict(ext_counter.most_common())
    tree_summary = _build_directory_tree(root, rel_files, rel_dirs)
    git_hotspots = _get_git_hotspots(root, top_n=10)

    return StaticRepoMap(
        repo_name=root.name,
        root_path=str(root),
        language_breakdown=language_breakdown,
        manifests=sorted(manifests),
        directory_tree_summary=tree_summary,
        entry_points=unique_entry_points,
        detected_integrations=detected_integrations,
        git_hotspots=git_hotspots,
    )

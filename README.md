# Legacy Codebase & Trade-Lifecycle Explainer

A production-grade, standalone Python tool for rapidly onboarding onto legacy repositories and financial trade-lifecycle systems. It combines a deterministic zero-LLM static topology pre-scanner, strictly read-only path-jailed investigation tools, first-class **Spark by Elenjical (`ornith-1.5-35b`)** SSE streaming support, Mermaid diagram synthesis, Markdown + self-contained HTML export, and an interactive cited Q&A CLI & FastAPI web viewer.

## Features

- **Deterministic Static Pre-Scanner (`app/static_scanner.py`)**: Builds a structural blueprint before any LLM call—counting extensions, discovering build manifests, building a bounded directory tree (<= 150 lines), detecting HTTP/CLI/cron/queue/main entry points via Python AST & regex, flagging external I/O boundaries (databases, message queues, HTTP clients, FIX/SWIFT/FpML trading protocols, caches, file drops), and identifying top Git hotspots.
- **Path-Jailed Read-Only Tools (`app/tools.py`)**: Exposes `search_symbol` (`rg -n --max-count 40` with pure-Python fallback), `read_file_lines` (capped at 200 lines with `.env` secret masking), `list_directory`, and `git_file_history`. Every path is strictly verified to stay within `repo_root`.
- **First-Class Spark by Elenjical Support (`app/config.py`, `app/llm_client.py`)**:
  - Automatic provider detection (`ej_` API keys, `ELENJICAL_API_KEY`/`SPARK_API_KEY`, Spark URLs, `ornith*`/`elenjical/*` models).
  - Automatic Spark attribution headers (`X-Elenjical-Client`, `X-Elenjical-Prompt`, `X-Elenjical-Prompt-Version`, shared per-run `X-Elenjical-Trace`).
  - SSE streaming chunk reassembly (`tool_calls`, `content`, `reasoning_content`, and `usage`), `Retry-After` + jittered exponential backoff on `429`/`5xx`, and reverse fenced-block JSON extraction with 1 automatic format-repair retry tuned for `ornith-1.5-35b`.
- **Deliverable Export & Web Viewer (`app/exporter.py`, `app/main.py`)**: Exports `ARCHITECTURE_ONBOARDING.md`, self-contained single-file HTML with Mermaid.js rendering, and a local FastAPI viewer with live cited Q&A (`POST /api/ask`).

## Setup

```bash
cd codebase-explainer
cp .env.example .env
# Add your Spark (ELENJICAL_API_KEY=ej_...) or OpenAI/Gemini/Groq credentials to .env
uv sync
```

## Usage

### 1. Map a Repository & Export Onboarding Pack
```bash
uv run python cli.py map /path/to/legacy-repo --focus "trade settlement lifecycle" --out-dir ./onboarding-output --html
```

### 2. Ask Cited Onboarding Questions
```bash
uv run python cli.py ask /path/to/legacy-repo "How does trade validation work and where are failed messages retried?"
```

### 3. Serve the Interactive Web Viewer & Q&A UI
```bash
uv run python cli.py serve /path/to/legacy-repo --port 8080
```

## Testing & Linting

```bash
uv run pytest
uv run ruff check .
```

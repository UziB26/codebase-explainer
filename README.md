# Legacy Codebase & Trade-Lifecycle Explainer

A production-grade, standalone Python tool for rapidly onboarding onto legacy repositories and financial trade-lifecycle systems. It combines a deterministic zero-LLM static topology pre-scanner, strictly read-only path-jailed investigation tools, first-class **Spark by Elenjical (`ornith-1.5-35b`)** & **Google Gemini (`gemini-2.5-flash`)** support, Mermaid diagram synthesis, Markdown + self-contained HTML export, and an **interactive visual web workspace** that pops open automatically in your browser.

## Features

- **Interactive Visual Web Workspace (`app/ui.py`, `app/main.py`)**:
  - **One-Command Auto-Open Launch**: Running `uv run python cli.py` starts the local FastAPI server (auto-selecting a free port if `8080` is busy) and automatically opens the UI in your default browser across Linux, macOS, Windows, and WSL2.
  - **Repository Switcher**: Paste any local path or browse folders visually (`REPO` badges highlight detected repositories) without returning to the terminal.
  - **One-Click AI Pack Generator**: Trigger full multi-phase investigation & synthesis with an optional focus topic (e.g., *"trade settlement lifecycle"*).
  - **Complete Onboarding Dashboard**:
    - **Overview**: KPI cards, Executive Overview, Domain & Lifecycle Summary, Day-1 Reading Order, Language Breakdown bars, and clickable Git Hotspots.
    - **Diagrams**: Interactive System Architecture & Data/Lifecycle Mermaid diagrams with zoom controls (`-` / `Reset` / `+`) and Copy Mermaid source.
    - **Execution Flows**: End-to-end traced flows with triggers, inputs, outputs/sinks, failure modes, and clickable `file:line` trace steps.
    - **Modules & Risks**: Filterable key modules table, severity-filterable risks & technical debt (`HIGH`/`MEDIUM`/`LOW`), and external dependencies.
    - **Topology & Files**: Path-jailed interactive file browser, live symbol/code search with glob filter, clickable entry points, and bounded directory tree.
  - **Persistent Cited Q&A Dock**: Chat-style question panel with starter prompts, formatted Markdown rendering, confidence badges, and clickable `file:line` citation chips.
  - **Slide-Over Source Code Viewer**: Clicking any citation, module, entry point, risk location, search match, or file opens the exact line range highlighted in a read-only, secret-masked viewer.
  - **In-Browser Exports**: Download `ARCHITECTURE_ONBOARDING.md` or a standalone self-contained `.html` report directly from the top bar.
- **Deterministic Static Pre-Scanner (`app/static_scanner.py`)**: Builds a structural blueprint before any LLM call—counting extensions, discovering build manifests, building a bounded directory tree (`<= 150` lines), detecting HTTP/CLI/cron/queue/main entry points via Python AST & regex, flagging external I/O boundaries (databases, message queues, HTTP clients, FIX/SWIFT/FpML trading protocols, caches, file drops), and identifying top Git hotspots.
- **Path-Jailed Read-Only Tools (`app/tools.py`)**: Exposes `search_symbol` (`rg -n --max-count 40` with pure-Python fallback), `read_file_lines` (capped at 200 lines with `.env` secret masking), `list_directory`, and `git_file_history`. Every path is strictly verified to stay within `repo_root`.
- **Multi-Provider LLM Client (`app/config.py`, `app/llm_client.py`)**:
  - **Spark by Elenjical**: Automatic provider detection (`ej_` API keys, `ELENJICAL_API_KEY`/`SPARK_API_KEY`, Spark URLs, `ornith*`/`elenjical/*` models), automatic Spark attribution headers (`X-Elenjical-Client`, `X-Elenjical-Prompt`, `X-Elenjical-Prompt-Version`, shared per-run `X-Elenjical-Trace`), SSE streaming chunk reassembly, and reverse fenced-block JSON extraction with 1 automatic format-repair retry tuned for `ornith-1.5-35b`.
  - **Google Gemini, OpenAI & Groq**: Full OpenAI-compatible tool calling and structured output support, including Gemini 2.5 `thought_signature` (`extra_content`) preservation across multi-turn tool loops and `Retry-After` + jittered exponential backoff on `429`/`5xx`.

## Setup

```bash
cd codebase-explainer
cp .env.example .env
uv sync
```

Configure your preferred LLM provider in `.env` (gitignored):

**Option A — Spark by Elenjical (`ornith-1.5-35b`)**
```env
LLM_PROVIDER=auto
ELENJICAL_API_KEY=ej_your_spark_key
```

**Option B — Google Gemini (`gemini-2.5-flash`)**
```env
LLM_PROVIDER=gemini
LLM_API_KEY=your_gemini_api_key
LLM_MODEL=gemini-2.5-flash
```

**Option C — OpenAI / Groq**
```env
LLM_PROVIDER=openai   # or groq
LLM_API_KEY=your_api_key
```

## Usage

### 1. Launch the Visual Workspace (Auto-Opens in Browser)
```bash
# Opens the visual UI in your browser for the current directory (switch repos inside the UI anytime)
uv run python cli.py

# Or target a specific repository directly
uv run python cli.py ui /path/to/legacy-repo

# Customize port or disable auto-opening the browser
uv run python cli.py ui /path/to/legacy-repo --port 8080 --no-open
```

### 2. Map a Repository & Export Onboarding Pack (CLI)
```bash
uv run python cli.py map /path/to/legacy-repo --focus "trade settlement lifecycle" --out-dir ./onboarding-output --html

# Add --open to automatically open the generated pack in the visual workspace when finished
uv run python cli.py map /path/to/legacy-repo --html --open
```

### 3. Ask Cited Onboarding Questions (CLI)
```bash
uv run python cli.py ask /path/to/legacy-repo "How does trade validation work and where are failed messages retried?"
```

### 4. Serve Headless (Without Auto-Opening Browser)
```bash
uv run python cli.py serve /path/to/legacy-repo --port 8080 --no-open
```

## Workspace API Endpoints

| Endpoint | Description |
| --- | --- |
| `GET /` | Interactive visual web workspace UI |
| `GET /health` | Server health, active repository, and provider metadata |
| `GET /api/state` | Current repository static topology, onboarding pack, and session Q&A history |
| `POST /api/repo` | Switch the active local repository dynamically |
| `GET /api/browse` | Browse local directories for the repository switcher modal |
| `GET /api/files` | List files/directories inside `repo_root` (path-jailed) |
| `GET /api/file` | Read numbered lines from a file inside `repo_root` (path-jailed, secrets masked) |
| `GET /api/search` | Search symbols or text across `repo_root` with optional glob filter |
| `POST /api/generate` | Run multi-phase AI investigation and synthesize an `OnboardingPack` |
| `POST /api/ask` | Ask a question against the active repository with verified `file:line` citations |
| `POST /api/qa/clear` | Clear in-memory session Q&A history |
| `GET /api/export/markdown` | Download `ARCHITECTURE_ONBOARDING.md` |
| `GET /api/export/html` | Download standalone self-contained `ARCHITECTURE_ONBOARDING.html` |

## Testing & Linting

```bash
uv run pytest
uv run ruff check .
```

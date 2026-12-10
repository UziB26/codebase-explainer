"""Typer CLI for Legacy Codebase & Trade-Lifecycle Explainer (`ui`, `map`, `ask`, `serve`)."""

from __future__ import annotations

import asyncio
import os
import shutil
import socket
import subprocess
import threading
import time
import webbrowser
from pathlib import Path
from typing import Annotated

import typer
import uvicorn
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.table import Table

from app.config import get_settings
from app.explorer import ask_codebase, generate_onboarding_pack
from app.exporter import export_html, export_markdown
from app.main import create_app
from app.schemas import OnboardingPack
from app.static_scanner import scan_repository

app = typer.Typer(
    name="codebase-explainer",
    help="Legacy Codebase & Trade-Lifecycle Explainer with visual web workspace and Spark by Elenjical support.",
)
console = Console()


def _find_available_port(host: str, preferred_port: int) -> int:
    """Return `preferred_port` if free, otherwise find the next available local port."""
    bind_host = host or "127.0.0.1"
    for candidate in range(preferred_port, preferred_port + 25):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.bind((bind_host, candidate))
                return candidate
            except OSError:
                continue
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind((bind_host, 0))
        return int(sock.getsockname()[1])


def _is_wsl() -> bool:
    """Return True when running inside Windows Subsystem for Linux (WSL)."""
    if os.environ.get("WSL_DISTRO_NAME") or os.environ.get("WSL_INTEROP"):
        return True
    try:
        return "microsoft" in Path("/proc/version").read_text(encoding="utf-8", errors="ignore").lower()
    except OSError:
        return False


def _open_url_in_browser(url: str) -> None:
    """Open `url` in the host browser, with WSL2 Windows-browser support."""
    if _is_wsl():
        for cmd in (
            ([shutil.which("wslview"), url] if shutil.which("wslview") else None),
            ([shutil.which("explorer.exe"), url] if shutil.which("explorer.exe") else None),
            (
                [shutil.which("cmd.exe"), "/c", "start", "", url]
                if shutil.which("cmd.exe")
                else None
            ),
        ):
            if cmd:
                try:
                    subprocess.Popen(
                        cmd,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
                    return
                except OSError:
                    continue
    webbrowser.open(url, new=2)


def _open_browser_when_ready(host: str, port: int, timeout: float = 10.0) -> None:
    """Wait until the local HTTP server accepts connections, then open the default browser."""
    connect_host = "127.0.0.1" if host in {"0.0.0.0", "::", ""} else host
    url = f"http://{connect_host}:{port}"

    def _worker() -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                with socket.create_connection((connect_host, port), timeout=0.25):
                    _open_url_in_browser(url)
                    return
            except OSError:
                time.sleep(0.15)

    threading.Thread(target=_worker, name="open-browser", daemon=True).start()


def _launch_visual_workspace(
    repo_path: Path,
    *,
    host: str = "127.0.0.1",
    port: int = 8080,
    pack_file: Path | None = None,
    pack: OnboardingPack | None = None,
    open_browser: bool = True,
) -> None:
    """Start the FastAPI visual workspace and optionally pop open the browser."""
    settings = get_settings()
    resolved_repo = repo_path.expanduser().resolve()

    resolved_pack_file = pack_file
    if pack is None and resolved_pack_file is None:
        default_candidate = Path("./onboarding-output/onboarding_pack.json")
        if default_candidate.is_file():
            resolved_pack_file = default_candidate

    fastapi_app = create_app(
        resolved_repo,
        config=settings,
        pack=pack,
        pack_path=resolved_pack_file,
    )

    actual_port = _find_available_port(host, port)
    if actual_port != port:
        console.print(f"[yellow]Port {port} is busy; using available port {actual_port}.[/yellow]")

    display_host = "127.0.0.1" if host in {"0.0.0.0", "::", ""} else host
    url = f"http://{display_host}:{actual_port}"

    console.print(
        Panel.fit(
            f"[bold cyan]Repository:[/bold cyan] {resolved_repo}\n"
            f"[bold cyan]Provider:[/bold cyan] {settings.resolved_provider} "
            f"([bold]{settings.LLM_MODEL}[/bold], stream={settings.resolved_stream})\n"
            f"[bold cyan]Visual UI:[/bold cyan] [bold underline]{url}[/bold underline]\n"
            f"[dim]Press Ctrl+C to stop the server.[/dim]",
            title="Codebase Explainer — Visual Workspace",
            border_style="cyan",
        )
    )

    if open_browser:
        _open_browser_when_ready(host, actual_port)

    uvicorn.run(fastapi_app, host=host, port=actual_port)


@app.callback(invoke_without_command=True)
def main_callback(
    ctx: typer.Context,
    repo: Annotated[
        Path,
        typer.Option("--repo", help="Initial repository path to open in the visual UI."),
    ] = Path("."),
    port: Annotated[
        int,
        typer.Option("--port", help="Port for the local visual web workspace."),
    ] = 8080,
    host: Annotated[
        str,
        typer.Option("--host", help="Bind host address."),
    ] = "127.0.0.1",
    open_browser: Annotated[
        bool,
        typer.Option("--open/--no-open", help="Automatically pop open the UI in your browser."),
    ] = True,
) -> None:
    """Launch the visual Codebase Explainer UI when invoked without a subcommand."""
    if ctx.invoked_subcommand is None:
        _launch_visual_workspace(
            repo,
            host=host,
            port=port,
            open_browser=open_browser,
        )


@app.command("ui")
def launch_ui(
    repo_path: Annotated[
        Path,
        typer.Argument(
            exists=True,
            file_okay=False,
            dir_okay=True,
            resolve_path=True,
            help="Target repository directory (defaults to current directory; can switch inside the UI).",
        ),
    ] = Path("."),
    port: Annotated[
        int,
        typer.Option("--port", help="Port for the local visual workspace."),
    ] = 8080,
    host: Annotated[
        str,
        typer.Option("--host", help="Bind host address."),
    ] = "127.0.0.1",
    pack_file: Annotated[
        Path | None,
        typer.Option("--pack-file", help="Optional path to a generated onboarding_pack.json."),
    ] = None,
    open_browser: Annotated[
        bool,
        typer.Option("--open/--no-open", help="Automatically pop open the UI in your browser."),
    ] = True,
) -> None:
    """Launch the visual Codebase Explainer workspace and pop it open in your browser."""
    _launch_visual_workspace(
        repo_path,
        host=host,
        port=port,
        pack_file=pack_file,
        open_browser=open_browser,
    )


@app.command("map")
def map_repository(
    repo_path: Annotated[
        Path,
        typer.Argument(
            exists=True,
            file_okay=False,
            dir_okay=True,
            resolve_path=True,
            help="Path to the target repository to analyze.",
        ),
    ],
    focus: Annotated[
        str | None,
        typer.Option("--focus", help="Optional domain or lifecycle focus topic."),
    ] = None,
    out_dir: Annotated[
        Path,
        typer.Option("--out-dir", help="Output directory for generated onboarding deliverables."),
    ] = Path("./onboarding-output"),
    html: Annotated[
        bool,
        typer.Option("--html", help="Also generate a standalone HTML report with Mermaid rendering."),
    ] = False,
    open_ui: Annotated[
        bool,
        typer.Option("--open", help="Open the interactive visual workspace with the generated pack when done."),
    ] = False,
    port: Annotated[
        int,
        typer.Option("--port", help="Port to use if --open is enabled."),
    ] = 8080,
) -> None:
    """Run static topology pre-scan + AI deep-dive to generate an onboarding pack."""
    settings = get_settings()
    console.print(
        Panel.fit(
            f"[bold cyan]Target Repo:[/bold cyan] {repo_path}\n"
            f"[bold cyan]Provider:[/bold cyan] {settings.resolved_provider} "
            f"([bold]{settings.LLM_MODEL}[/bold], stream={settings.resolved_stream})\n"
            f"[bold cyan]Focus:[/bold cyan] {focus or 'Full System & Lifecycle Overview'}",
            title="Legacy Codebase & Trade-Lifecycle Explainer",
            border_style="cyan",
        )
    )

    with console.status("[bold green]Phase 1/3: Running deterministic static topology pre-scan...[/bold green]"):
        static_map = scan_repository(repo_path, ignore_dirs=settings.IGNORE_DIRS)

    console.print(
        f"[green]Static scan complete:[/green] "
        f"{sum(static_map.language_breakdown.values())} files, "
        f"{len(static_map.entry_points)} entry points, "
        f"{len(static_map.detected_integrations)} external integrations."
    )

    with console.status("[bold green]Phases 2-3/3: Tracing flows & synthesizing onboarding pack...[/bold green]"):
        pack = asyncio.run(
            generate_onboarding_pack(
                repo_path,
                settings,
                focus_topic=focus,
                cached_map=static_map,
            )
        )

    out_dir.mkdir(parents=True, exist_ok=True)
    md_path = export_markdown(pack, out_dir / "ARCHITECTURE_ONBOARDING.md")
    json_path = out_dir / "onboarding_pack.json"
    json_path.write_text(pack.model_dump_json(indent=2), encoding="utf-8")

    html_path: Path | None = None
    if html:
        html_path = export_html(pack, out_dir / "ARCHITECTURE_ONBOARDING.html")

    summary_table = Table(title=f"Onboarding Summary — {pack.repo_name}", show_header=True)
    summary_table.add_column("Metric", style="bold cyan")
    summary_table.add_column("Details", style="white")

    top_langs = ", ".join(
        f"{ext} ({cnt})" for ext, cnt in list(static_map.language_breakdown.items())[:6]
    )
    high_risks = sum(1 for r in pack.risks_and_gotchas if r.severity == "high")
    med_risks = sum(1 for r in pack.risks_and_gotchas if r.severity == "medium")
    low_risks = sum(1 for r in pack.risks_and_gotchas if r.severity == "low")

    summary_table.add_row("Detected Stack", top_langs or "N/A")
    summary_table.add_row("Entry Points", str(len(static_map.entry_points)))
    summary_table.add_row("Traced Flows", str(len(pack.critical_flows)))
    summary_table.add_row(
        "Risks & Tech Debt",
        f"High: {high_risks} | Medium: {med_risks} | Low: {low_risks}",
    )
    summary_table.add_row(
        "Telemetry",
        f"{pack.total_tokens:,} tokens | {pack.tool_calls_count} tool calls | {pack.elapsed_seconds:.2f}s",
    )
    summary_table.add_row("Markdown Report", str(md_path.resolve()))
    if html_path is not None:
        summary_table.add_row("HTML Report", str(html_path.resolve()))

    console.print(summary_table)

    if open_ui:
        _launch_visual_workspace(repo_path, port=port, pack=pack, open_browser=True)


@app.command("ask")
def ask_question(
    repo_path: Annotated[
        Path,
        typer.Argument(
            exists=True,
            file_okay=False,
            dir_okay=True,
            resolve_path=True,
            help="Path to the target repository.",
        ),
    ],
    question: Annotated[
        str,
        typer.Argument(help="Onboarding or lifecycle question to answer with file:line citations."),
    ],
) -> None:
    """Ask a targeted onboarding question against a repository with exact file:line citations."""
    settings = get_settings()
    with console.status(f"[bold green]Investigating {repo_path.name} to answer your question...[/bold green]"):
        answer = asyncio.run(ask_codebase(repo_path, question, settings))

    console.print(
        Panel(
            Markdown(answer.answer_markdown),
            title=f"Answer ({answer.confidence:.0%} confidence)",
            subtitle=repo_path.name,
            border_style="green",
        )
    )

    if answer.citations:
        citations_text = "\n".join(f"• {cit}" for cit in answer.citations)
        console.print(Panel(citations_text, title="Verified Citations", border_style="cyan"))


@app.command("serve")
def serve_viewer(
    repo_path: Annotated[
        Path,
        typer.Argument(
            exists=True,
            file_okay=False,
            dir_okay=True,
            resolve_path=True,
            help="Path to the target repository (defaults to current directory).",
        ),
    ] = Path("."),
    port: Annotated[
        int,
        typer.Option("--port", help="Port for the local FastAPI viewer."),
    ] = 8080,
    host: Annotated[
        str,
        typer.Option("--host", help="Bind host address."),
    ] = "127.0.0.1",
    pack_file: Annotated[
        Path | None,
        typer.Option("--pack-file", help="Optional path to a generated onboarding_pack.json."),
    ] = None,
    open_browser: Annotated[
        bool,
        typer.Option("--open/--no-open", help="Automatically pop open the UI in your browser."),
    ] = True,
) -> None:
    """Launch the local FastAPI interactive onboarding viewer & cited Q&A interface."""
    _launch_visual_workspace(
        repo_path,
        host=host,
        port=port,
        pack_file=pack_file,
        open_browser=open_browser,
    )


if __name__ == "__main__":
    app()

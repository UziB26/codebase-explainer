"""Typer CLI for Legacy Codebase & Trade-Lifecycle Explainer (`map`, `ask`, `serve`)."""

from __future__ import annotations

import asyncio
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
from app.static_scanner import scan_repository

app = typer.Typer(
    name="codebase-explainer",
    help="Legacy Codebase & Trade-Lifecycle Explainer with Spark by Elenjical support.",
    no_args_is_help=True,
)
console = Console()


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

    # Rich summary table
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
            help="Path to the target repository.",
        ),
    ],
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
) -> None:
    """Launch the local FastAPI interactive onboarding viewer & cited Q&A interface."""
    settings = get_settings()
    resolved_pack_file = pack_file
    if resolved_pack_file is None:
        default_candidate = Path("./onboarding-output/onboarding_pack.json")
        if default_candidate.is_file():
            resolved_pack_file = default_candidate

    fastapi_app = create_app(
        repo_path,
        config=settings,
        pack_path=resolved_pack_file,
    )
    console.print(
        f"[bold green]Serving interactive onboarding viewer for[/bold green] [cyan]{repo_path}[/cyan] "
        f"at [bold underline]http://{host}:{port}[/bold underline]"
    )
    uvicorn.run(fastapi_app, host=host, port=port)


if __name__ == "__main__":
    app()

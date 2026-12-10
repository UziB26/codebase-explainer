"""Export OnboardingPack deliverables to Markdown and self-contained HTML with Mermaid rendering."""

from __future__ import annotations

import html
from pathlib import Path

from app.schemas import OnboardingPack, StaticRepoMap

MERMAID_CDN_URL = "https://cdn.jsdelivr.net/npm/mermaid/dist/mermaid.min.js"


def render_markdown(pack: OnboardingPack) -> str:
    """Render an OnboardingPack to an executive-and-engineer-friendly Markdown document."""
    lines: list[str] = [
        f"# Architecture & Lifecycle Onboarding Pack: `{pack.repo_name}`",
        "",
        (
            f"> **Telemetry:** {pack.total_tokens:,} tokens | "
            f"{pack.tool_calls_count} read-only tool calls | "
            f"{pack.elapsed_seconds:.2f}s elapsed"
        ),
        "",
        "## 1. Executive Overview",
        "",
        pack.executive_overview.strip(),
        "",
        "## 2. Domain & Lifecycle Summary",
        "",
        pack.domain_and_lifecycle_summary.strip(),
        "",
        "## 3. System Architecture Diagram",
        "",
        "```mermaid",
        pack.architecture_mermaid.strip(),
        "```",
        "",
        "## 4. Data & Lifecycle Flow Diagram",
        "",
        "```mermaid",
        pack.data_flow_mermaid.strip(),
        "```",
        "",
        "## 5. Key Modules & Responsibilities",
        "",
    ]

    if pack.key_modules:
        lines.extend(
            [
                "| Module Path | Domain Role | Responsibility | Key Symbols |",
                "| --- | --- | --- | --- |",
            ]
        )
        for mod in pack.key_modules:
            symbols = ", ".join(f"`{sym}`" for sym in mod.key_symbols) if mod.key_symbols else "—"
            resp = mod.responsibility.replace("|", "\\|").replace("\n", " ")
            role = mod.domain_role.replace("|", "\\|").replace("\n", " ")
            lines.append(f"| `{mod.path}` | {role} | {resp} | {symbols} |")
    else:
        lines.append("_No key modules catalogued._")

    lines.extend(["", "## 6. Critical End-to-End Execution Flows", ""])
    if pack.critical_flows:
        for idx, flow in enumerate(pack.critical_flows, start=1):
            lines.extend(
                [
                    f"### 6.{idx}. {flow.flow_name}",
                    "",
                    f"- **Trigger:** {flow.trigger}",
                    f"- **Business Purpose:** {flow.business_purpose}",
                    f"- **Inputs:** {', '.join(flow.inputs) if flow.inputs else 'None documented'}",
                    f"- **Outputs & Sinks:** {', '.join(flow.outputs_and_sinks) if flow.outputs_and_sinks else 'None documented'}",
                    f"- **Failure Modes & Retries:** {flow.failure_modes_and_retries}",
                    "",
                    "**Step-by-Step Trace:**",
                    "",
                ]
            )
            if flow.step_by_step_trace:
                for step in flow.step_by_step_trace:
                    cleaned = step.lstrip("-* ").strip()
                    lines.append(f"- {cleaned}")
            else:
                lines.append("- _No trace steps recorded._")
            lines.append("")
    else:
        lines.extend(["_No execution flows recorded._", ""])

    lines.extend(["## 7. External Dependencies & Integration Boundaries", ""])
    if pack.external_dependencies:
        lines.extend(
            [
                "| System Type | Target / System | Evidence Locations |",
                "| --- | --- | --- |",
            ]
        )
        for dep in pack.external_dependencies:
            evidence = (
                ", ".join(f"`{loc}`" for loc in dep.evidence_locations)
                if dep.evidence_locations
                else "—"
            )
            target = dep.name_or_target.replace("|", "\\|")
            lines.append(f"| `{dep.system_type}` | {target} | {evidence} |")
    else:
        lines.append("_No external integrations detected._")

    lines.extend(["", "## 8. Risks, Gotchas & Technical Debt", ""])
    if pack.risks_and_gotchas:
        for risk in pack.risks_and_gotchas:
            badge = risk.severity.upper()
            lines.extend(
                [
                    f"- **[{badge}] {risk.title}** (`{risk.location}`)",
                    f"  - {risk.impact_explanation}",
                ]
            )
    else:
        lines.append("_No significant risks flagged._")

    lines.extend(["", "## 9. Recommended Day-1 Reading Order", ""])
    if pack.first_day_reading_order:
        for idx, item in enumerate(pack.first_day_reading_order, start=1):
            cleaned = item.strip()
            # Avoid double-numbering if item already begins with "1."
            if cleaned and cleaned[0].isdigit() and ". " in cleaned[:5]:
                lines.append(cleaned)
            else:
                lines.append(f"{idx}. {cleaned}")
    else:
        lines.append("1. Start with repository manifests and entry points.")

    lines.append("")
    return "\n".join(lines)


def export_markdown(pack: OnboardingPack, output_path: Path) -> Path:
    """Write `ARCHITECTURE_ONBOARDING.md` to `output_path`."""
    dest = Path(output_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(render_markdown(pack), encoding="utf-8")
    return dest


def render_html_report(
    pack: OnboardingPack | None,
    *,
    static_map: StaticRepoMap | None = None,
    interactive_qa: bool = False,
) -> str:
    """Render a self-contained single-file HTML onboarding report with Mermaid.js rendering."""
    esc = html.escape
    repo_name = pack.repo_name if pack else (static_map.repo_name if static_map else "Repository")

    body_sections: list[str] = []

    if pack is not None:
        # Telemetry pills
        body_sections.append(
            f"""
            <div class="telemetry-bar">
                <span class="pill">Tokens: <strong>{pack.total_tokens:,}</strong></span>
                <span class="pill">Tool Calls: <strong>{pack.tool_calls_count}</strong></span>
                <span class="pill">Elapsed: <strong>{pack.elapsed_seconds:.2f}s</strong></span>
                <span class="pill">Flows Traced: <strong>{len(pack.critical_flows)}</strong></span>
                <span class="pill">Risks Identified: <strong>{len(pack.risks_and_gotchas)}</strong></span>
            </div>
            """
        )

        # Executive Overview & Domain Lifecycle
        body_sections.append(
            f"""
            <section class="card">
                <h2>1. Executive Overview</h2>
                <p class="prose">{esc(pack.executive_overview)}</p>
            </section>
            <section class="card">
                <h2>2. Domain &amp; Lifecycle Summary</h2>
                <p class="prose">{esc(pack.domain_and_lifecycle_summary)}</p>
            </section>
            """
        )

        # Mermaid Diagrams
        body_sections.append(
            f"""
            <section class="card">
                <h2>3. System Architecture</h2>
                <div class="mermaid-wrap">
                    <pre class="mermaid">{esc(pack.architecture_mermaid)}</pre>
                </div>
            </section>
            <section class="card">
                <h2>4. Data &amp; Lifecycle Flow</h2>
                <div class="mermaid-wrap">
                    <pre class="mermaid">{esc(pack.data_flow_mermaid)}</pre>
                </div>
            </section>
            """
        )

        # Key Modules Table
        module_rows = "".join(
            f"""
            <tr>
                <td><code>{esc(m.path)}</code></td>
                <td>{esc(m.domain_role)}</td>
                <td>{esc(m.responsibility)}</td>
                <td>{" ".join(f'<code>{esc(s)}</code>' for s in m.key_symbols) or "—"}</td>
            </tr>
            """
            for m in pack.key_modules
        )
        body_sections.append(
            f"""
            <section class="card">
                <h2>5. Key Modules &amp; Responsibilities</h2>
                <div class="table-wrap">
                    <table>
                        <thead>
                            <tr><th>Path</th><th>Domain Role</th><th>Responsibility</th><th>Key Symbols</th></tr>
                        </thead>
                        <tbody>{module_rows or '<tr><td colspan="4">No key modules recorded.</td></tr>'}</tbody>
                    </table>
                </div>
            </section>
            """
        )

        # Critical Execution Flows
        flow_cards: list[str] = []
        for idx, flow in enumerate(pack.critical_flows, start=1):
            steps_html = "".join(f"<li>{esc(step)}</li>" for step in flow.step_by_step_trace)
            inputs_html = ", ".join(esc(i) for i in flow.inputs) or "None documented"
            sinks_html = ", ".join(esc(o) for o in flow.outputs_and_sinks) or "None documented"
            flow_cards.append(
                f"""
                <article class="subcard">
                    <h3>6.{idx}. {esc(flow.flow_name)}</h3>
                    <div class="meta-grid">
                        <div><strong>Trigger:</strong> <code>{esc(flow.trigger)}</code></div>
                        <div><strong>Inputs:</strong> {inputs_html}</div>
                        <div><strong>Outputs &amp; Sinks:</strong> {sinks_html}</div>
                        <div><strong>Failure Modes &amp; Retries:</strong> {esc(flow.failure_modes_and_retries)}</div>
                    </div>
                    <p class="prose"><strong>Business Purpose:</strong> {esc(flow.business_purpose)}</p>
                    <h4>Step-by-Step Trace</h4>
                    <ol class="trace-list">{steps_html or "<li>No trace steps recorded.</li>"}</ol>
                </article>
                """
            )
        body_sections.append(
            f"""
            <section class="card">
                <h2>6. Critical End-to-End Execution Flows</h2>
                {"".join(flow_cards) or "<p>No flows traced.</p>"}
            </section>
            """
        )

        # External Dependencies
        dep_rows = "".join(
            f"""
            <tr>
                <td><span class="tag">{esc(dep.system_type)}</span></td>
                <td>{esc(dep.name_or_target)}</td>
                <td>{" ".join(f'<code>{esc(loc)}</code>' for loc in dep.evidence_locations) or "—"}</td>
            </tr>
            """
            for dep in pack.external_dependencies
        )
        body_sections.append(
            f"""
            <section class="card">
                <h2>7. External Dependencies &amp; Integrations</h2>
                <div class="table-wrap">
                    <table>
                        <thead>
                            <tr><th>System Type</th><th>Target</th><th>Evidence Locations</th></tr>
                        </thead>
                        <tbody>{dep_rows or '<tr><td colspan="3">No external dependencies detected.</td></tr>'}</tbody>
                    </table>
                </div>
            </section>
            """
        )

        # Risks & Tech Debt
        risk_items = "".join(
            f"""
            <div class="risk-item risk-{esc(risk.severity)}">
                <div class="risk-header">
                    <span class="badge badge-{esc(risk.severity)}">{esc(risk.severity.upper())}</span>
                    <strong>{esc(risk.title)}</strong>
                    <code>{esc(risk.location)}</code>
                </div>
                <p>{esc(risk.impact_explanation)}</p>
            </div>
            """
            for risk in pack.risks_and_gotchas
        )
        body_sections.append(
            f"""
            <section class="card">
                <h2>8. Risks, Gotchas &amp; Tech Debt</h2>
                {risk_items or "<p>No significant risks flagged.</p>"}
            </section>
            """
        )

        # Day-1 Reading Order
        reading_items = "".join(f"<li>{esc(item)}</li>" for item in pack.first_day_reading_order)
        body_sections.append(
            f"""
            <section class="card">
                <h2>9. Recommended Day-1 Reading Order</h2>
                <ol class="reading-list">{reading_items or "<li>Start with manifests and entry points.</li>"}</ol>
            </section>
            """
        )
    elif static_map is not None:
        langs_html = "".join(
            f'<span class="pill">{esc(k)}: <strong>{v}</strong></span>'
            for k, v in list(static_map.language_breakdown.items())[:12]
        )
        ep_rows = "".join(
            f"<tr><td><span class='tag'>{esc(ep.kind)}</span></td>"
            f"<td><code>{esc(ep.file_path)}:{ep.line_number}</code></td>"
            f"<td>{esc(ep.symbol_or_route)}</td></tr>"
            for ep in static_map.entry_points[:40]
        )
        body_sections.append(
            f"""
            <section class="card">
                <h2>Static Topology Snapshot</h2>
                <p class="prose">No synthesized onboarding pack has been loaded yet. You can ask questions directly below or generate the full AI onboarding pack using <code>cli.py map</code>.</p>
                <div class="telemetry-bar">{langs_html}</div>
                <h3>Directory Tree</h3>
                <pre class="code-block">{esc(static_map.directory_tree_summary)}</pre>
                <h3>Detected Entry Points</h3>
                <div class="table-wrap">
                    <table>
                        <thead><tr><th>Kind</th><th>Location</th><th>Symbol / Route</th></tr></thead>
                        <tbody>{ep_rows or '<tr><td colspan="3">None detected.</td></tr>'}</tbody>
                    </table>
                </div>
            </section>
            """
        )

    qa_section = ""
    if interactive_qa:
        qa_section = """
        <section class="card qa-card" id="qa-panel">
            <h2>Interactive Cited Q&amp;A</h2>
            <p class="prose">Ask targeted onboarding questions against this repository. Every answer cites exact <code>file:line</code> ranges.</p>
            <form id="qa-form" class="qa-form">
                <input id="qa-input" type="text" placeholder="e.g., How does trade validation work? Where are retries handled?" required />
                <button type="submit" id="qa-submit">Ask Codebase</button>
            </form>
            <div id="qa-status" class="qa-status"></div>
            <div id="qa-result" class="qa-result" hidden>
                <div class="qa-meta">
                    <span id="qa-confidence" class="pill"></span>
                </div>
                <pre id="qa-answer" class="qa-answer"></pre>
                <div id="qa-citations" class="qa-citations"></div>
            </div>
        </section>
        <script>
        (function() {
            const form = document.getElementById("qa-form");
            const input = document.getElementById("qa-input");
            const btn = document.getElementById("qa-submit");
            const status = document.getElementById("qa-status");
            const resultBox = document.getElementById("qa-result");
            const answerEl = document.getElementById("qa-answer");
            const citationsEl = document.getElementById("qa-citations");
            const confidenceEl = document.getElementById("qa-confidence");

            form.addEventListener("submit", async (e) => {
                e.preventDefault();
                const q = input.value.trim();
                if (!q) return;
                btn.disabled = true;
                status.textContent = "Investigating repository...";
                resultBox.hidden = true;
                try {
                    const resp = await fetch("/api/ask", {
                        method: "POST",
                        headers: {"Content-Type": "application/json"},
                        body: JSON.stringify({question: q})
                    });
                    const data = await resp.json();
                    if (!resp.ok) {
                        throw new Error(data.detail || "Request failed");
                    }
                    confidenceEl.textContent = "Confidence: " + Math.round((data.confidence || 0) * 100) + "%";
                    answerEl.textContent = data.answer_markdown || "";
                    citationsEl.innerHTML = "";
                    (data.citations || []).forEach((cit) => {
                        const code = document.createElement("code");
                        code.className = "citation-chip";
                        code.textContent = cit;
                        citationsEl.appendChild(code);
                    });
                    status.textContent = "";
                    resultBox.hidden = false;
                } catch (err) {
                    status.textContent = "Error: " + err.message;
                } finally {
                    btn.disabled = false;
                }
            });
        })();
        </script>
        """

    return f"""<!DOCTYPE html>
<html lang="en" data-theme="auto">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>Onboarding Pack — {esc(repo_name)}</title>
<style>
:root {{
    --bg: #f8fafc;
    --surface: #ffffff;
    --surface-alt: #f1f5f9;
    --text: #0f172a;
    --muted: #475569;
    --border: #e2e8f0;
    --accent: #2563eb;
    --accent-hover: #1d4ed8;
    --high: #dc2626;
    --medium: #d97706;
    --low: #0284c7;
}}
@media (prefers-color-scheme: dark) {{
    :root[data-theme="auto"] {{
        --bg: #0b1120;
        --surface: #111827;
        --surface-alt: #1e293b;
        --text: #f1f5f9;
        --muted: #94a3b8;
        --border: #334155;
        --accent: #3b82f6;
        --accent-hover: #60a5fa;
    }}
}}
:root[data-theme="dark"] {{
    --bg: #0b1120;
    --surface: #111827;
    --surface-alt: #1e293b;
    --text: #f1f5f9;
    --muted: #94a3b8;
    --border: #334155;
    --accent: #3b82f6;
    --accent-hover: #60a5fa;
}}
* {{ box-sizing: border-box; }}
body {{
    margin: 0;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Inter, sans-serif;
    background: var(--bg);
    color: var(--text);
    line-height: 1.6;
}}
header {{
    background: var(--surface);
    border-bottom: 1px solid var(--border);
    padding: 1.25rem 2rem;
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 1rem;
    position: sticky;
    top: 0;
    z-index: 10;
}}
header h1 {{
    margin: 0;
    font-size: 1.35rem;
}}
.subtitle {{
    color: var(--muted);
    font-size: 0.9rem;
}}
.theme-btn {{
    background: var(--surface-alt);
    color: var(--text);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 0.45rem 0.85rem;
    cursor: pointer;
    font-weight: 500;
}}
main {{
    max-width: 1120px;
    margin: 1.75rem auto 3rem;
    padding: 0 1.25rem;
    display: flex;
    flex-direction: column;
    gap: 1.25rem;
}}
.card {{
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 1.4rem 1.6rem;
    box-shadow: 0 1px 3px rgba(0, 0, 0, 0.05);
}}
.card h2 {{
    margin-top: 0;
    font-size: 1.2rem;
    border-bottom: 1px solid var(--border);
    padding-bottom: 0.5rem;
}}
.subcard {{
    background: var(--surface-alt);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 1rem 1.25rem;
    margin-bottom: 1rem;
}}
.subcard h3 {{ margin-top: 0; }}
.prose {{ white-space: pre-wrap; margin: 0.5rem 0; }}
.telemetry-bar {{
    display: flex;
    flex-wrap: wrap;
    gap: 0.6rem;
}}
.pill {{
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 999px;
    padding: 0.3rem 0.85rem;
    font-size: 0.85rem;
    color: var(--muted);
}}
.pill strong {{ color: var(--text); }}
.mermaid-wrap {{
    overflow-x: auto;
    padding: 0.75rem;
    background: var(--surface-alt);
    border-radius: 8px;
}}
.table-wrap {{ overflow-x: auto; }}
table {{
    width: 100%;
    border-collapse: collapse;
    font-size: 0.92rem;
}}
th, td {{
    text-align: left;
    padding: 0.65rem 0.75rem;
    border-bottom: 1px solid var(--border);
    vertical-align: top;
}}
th {{ color: var(--muted); font-weight: 600; }}
code {{
    background: var(--surface-alt);
    border: 1px solid var(--border);
    border-radius: 4px;
    padding: 0.1rem 0.35rem;
    font-size: 0.86em;
}}
.code-block {{
    background: var(--surface-alt);
    padding: 1rem;
    border-radius: 8px;
    overflow-x: auto;
    font-size: 0.85rem;
}}
.meta-grid {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
    gap: 0.5rem 1rem;
    font-size: 0.9rem;
    margin-bottom: 0.75rem;
}}
.tag {{
    display: inline-block;
    background: var(--surface-alt);
    border: 1px solid var(--border);
    border-radius: 6px;
    padding: 0.15rem 0.5rem;
    font-size: 0.8rem;
    font-family: monospace;
}}
.risk-item {{
    border-left: 4px solid var(--border);
    background: var(--surface-alt);
    padding: 0.75rem 1rem;
    border-radius: 0 8px 8px 0;
    margin-bottom: 0.75rem;
}}
.risk-high {{ border-left-color: var(--high); }}
.risk-medium {{ border-left-color: var(--medium); }}
.risk-low {{ border-left-color: var(--low); }}
.risk-header {{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.5rem;
    margin-bottom: 0.35rem;
}}
.badge {{
    color: #fff;
    border-radius: 4px;
    padding: 0.12rem 0.45rem;
    font-size: 0.75rem;
    font-weight: 700;
}}
.badge-high {{ background: var(--high); }}
.badge-medium {{ background: var(--medium); }}
.badge-low {{ background: var(--low); }}
.qa-form {{
    display: flex;
    gap: 0.65rem;
    margin-top: 0.75rem;
}}
.qa-form input {{
    flex: 1;
    padding: 0.65rem 0.9rem;
    border: 1px solid var(--border);
    border-radius: 8px;
    background: var(--bg);
    color: var(--text);
    font-size: 0.95rem;
}}
.qa-form button {{
    background: var(--accent);
    color: #fff;
    border: none;
    border-radius: 8px;
    padding: 0.65rem 1.2rem;
    font-weight: 600;
    cursor: pointer;
}}
.qa-form button:hover {{ background: var(--accent-hover); }}
.qa-form button:disabled {{ opacity: 0.6; cursor: wait; }}
.qa-status {{ margin-top: 0.65rem; color: var(--muted); font-size: 0.9rem; }}
.qa-result {{
    margin-top: 1rem;
    background: var(--surface-alt);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 1rem;
}}
.qa-answer {{
    white-space: pre-wrap;
    font-family: inherit;
    margin: 0.75rem 0;
}}
.qa-citations {{
    display: flex;
    flex-wrap: wrap;
    gap: 0.4rem;
}}
.citation-chip {{ font-size: 0.82rem; }}
</style>
</head>
<body>
<header>
    <div>
        <h1>Legacy Codebase &amp; Trade-Lifecycle Onboarding Pack</h1>
        <div class="subtitle">Repository: <strong>{esc(repo_name)}</strong></div>
    </div>
    <button class="theme-btn" id="theme-toggle" type="button">Toggle Theme</button>
</header>
<main>
    {qa_section}
    {"".join(body_sections)}
</main>
<script src="{MERMAID_CDN_URL}"></script>
<script>
(function() {{
    const root = document.documentElement;
    const isDark = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
    if (window.mermaid) {{
        mermaid.initialize({{
            startOnLoad: true,
            securityLevel: "strict",
            theme: isDark ? "dark" : "default"
        }});
    }}
    const toggle = document.getElementById("theme-toggle");
    if (toggle) {{
        toggle.addEventListener("click", () => {{
            const current = root.getAttribute("data-theme");
            if (current === "dark") {{
                root.setAttribute("data-theme", "light");
            }} else if (current === "light") {{
                root.setAttribute("data-theme", "dark");
            }} else {{
                root.setAttribute("data-theme", isDark ? "light" : "dark");
            }}
        }});
    }}
}})();
</script>
</body>
</html>
"""


def export_html(pack: OnboardingPack, output_path: Path) -> Path:
    """Write a self-contained single-file HTML onboarding report with Mermaid rendering."""
    dest = Path(output_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(render_html_report(pack, interactive_qa=False), encoding="utf-8")
    return dest

"""Interactive visual web workspace renderer for the local FastAPI UI."""

from __future__ import annotations

import html
import json
from typing import Any

from app.exporter import MERMAID_CDN_URL
from app.schemas import OnboardingPack, StaticRepoMap


def _safe_json_for_script(data: dict[str, Any]) -> str:
    """Serialize JSON safely for embedding inside a `<script type="application/json">` tag."""
    return json.dumps(data, ensure_ascii=False).replace("</", "<\\/")


def _render_ssr_summary(static_map: StaticRepoMap | None, pack: OnboardingPack | None) -> str:
    """Render minimal accessible initial HTML summary before client JS hydrates."""
    esc = html.escape
    parts: list[str] = []
    if pack is not None:
        flow_titles = "".join(f"<li>{esc(flow.flow_name)}</li>" for flow in pack.critical_flows)
        parts.append(
            f"<div class='ssr-fallback'>"
            f"<h2>{esc(pack.repo_name)}</h2>"
            f"<p>{esc(pack.executive_overview)}</p>"
            f"<ul>{flow_titles}</ul>"
            f"</div>"
        )
    elif static_map is not None:
        parts.append(
            f"<div class='ssr-fallback'>"
            f"<h2>{esc(static_map.repo_name)}</h2>"
            f"<p>Static topology loaded ({sum(static_map.language_breakdown.values())} files).</p>"
            f"</div>"
        )
    return "".join(parts)


_UI_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en" data-theme="auto">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>Codebase Explainer — __REPO_NAME__</title>
<style>
:root {
    --bg: #f1f5f9;
    --surface: #ffffff;
    --surface-2: #f8fafc;
    --surface-3: #e2e8f0;
    --text: #0f172a;
    --text-2: #334155;
    --muted: #64748b;
    --border: #dbe3ee;
    --accent: #4f46e5;
    --accent-hover: #4338ca;
    --accent-soft: rgba(79, 70, 229, 0.1);
    --green: #059669;
    --green-soft: rgba(5, 150, 105, 0.12);
    --amber: #d97706;
    --amber-soft: rgba(217, 119, 6, 0.14);
    --red: #dc2626;
    --red-soft: rgba(220, 38, 38, 0.12);
    --blue: #0284c7;
    --blue-soft: rgba(2, 132, 199, 0.12);
    --code-bg: #f8fafc;
    --highlight: rgba(250, 204, 21, 0.28);
    --shadow-sm: 0 1px 2px rgba(15, 23, 42, 0.05);
    --shadow-lg: 0 18px 42px rgba(15, 23, 42, 0.18);
    --radius: 12px;
    --font-sans: Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    --font-mono: "JetBrains Mono", "Fira Code", ui-monospace, SFMono-Regular, Menlo, monospace;
}
@media (prefers-color-scheme: dark) {
    :root[data-theme="auto"] {
        --bg: #090e1a;
        --surface: #111827;
        --surface-2: #172033;
        --surface-3: #243047;
        --text: #f1f5f9;
        --text-2: #cbd5e1;
        --muted: #94a3b8;
        --border: #273449;
        --accent: #6366f1;
        --accent-hover: #818cf8;
        --accent-soft: rgba(99, 102, 241, 0.18);
        --code-bg: #0c1322;
        --highlight: rgba(234, 179, 8, 0.24);
        --shadow-lg: 0 22px 48px rgba(0, 0, 0, 0.55);
    }
}
:root[data-theme="dark"] {
    --bg: #090e1a;
    --surface: #111827;
    --surface-2: #172033;
    --surface-3: #243047;
    --text: #f1f5f9;
    --text-2: #cbd5e1;
    --muted: #94a3b8;
    --border: #273449;
    --accent: #6366f1;
    --accent-hover: #818cf8;
    --accent-soft: rgba(99, 102, 241, 0.18);
    --code-bg: #0c1322;
    --highlight: rgba(234, 179, 8, 0.24);
    --shadow-lg: 0 22px 48px rgba(0, 0, 0, 0.55);
}
* { box-sizing: border-box; }
html, body { height: 100%; margin: 0; }
body {
    font-family: var(--font-sans);
    background: var(--bg);
    color: var(--text);
    line-height: 1.55;
    display: flex;
    flex-direction: column;
    overflow: hidden;
}

/* Top Bar */
.topbar {
    height: 60px;
    flex: 0 0 60px;
    background: var(--surface);
    border-bottom: 1px solid var(--border);
    padding: 0 16px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    z-index: 20;
}
.brand-group {
    display: flex;
    align-items: center;
    gap: 12px;
    min-width: 0;
}
.brand-logo {
    width: 34px;
    height: 34px;
    border-radius: 9px;
    background: linear-gradient(135deg, var(--accent), #0ea5e9);
    color: #fff;
    display: grid;
    place-items: center;
    font-weight: 800;
    font-size: 14px;
    flex-shrink: 0;
    letter-spacing: -0.02em;
}
.brand-text { min-width: 0; }
.brand-title {
    font-weight: 700;
    font-size: 14px;
    letter-spacing: -0.01em;
    white-space: nowrap;
}
.repo-chip {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    background: var(--surface-2);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 5px 10px;
    font-size: 13px;
    color: var(--text);
    cursor: pointer;
    max-width: 340px;
    transition: border-color 0.15s, background 0.15s;
}
.repo-chip:hover { border-color: var(--accent); background: var(--accent-soft); }
.repo-chip-name { font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.repo-chip-action { color: var(--accent); font-size: 11px; font-weight: 600; flex-shrink: 0; }

.topbar-actions {
    display: flex;
    align-items: center;
    gap: 8px;
    flex-shrink: 0;
}
.model-pill {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 5px 10px;
    border-radius: 999px;
    font-size: 12px;
    background: var(--surface-2);
    border: 1px solid var(--border);
    color: var(--text-2);
}
.status-dot {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: var(--green);
}
.status-dot.warn { background: var(--amber); }

.btn {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    border-radius: 8px;
    padding: 7px 12px;
    font-size: 13px;
    font-weight: 600;
    cursor: pointer;
    border: 1px solid var(--border);
    background: var(--surface-2);
    color: var(--text);
    transition: all 0.15s ease;
    white-space: nowrap;
}
.btn:hover:not(:disabled) { border-color: var(--accent); color: var(--accent); }
.btn:disabled { opacity: 0.48; cursor: not-allowed; }
.btn-primary {
    background: var(--accent);
    color: #fff;
    border-color: transparent;
}
.btn-primary:hover:not(:disabled) { background: var(--accent-hover); color: #fff; }
.btn-sm { padding: 4px 9px; font-size: 12px; border-radius: 6px; }
.btn-ghost { background: transparent; border-color: transparent; }
.btn-ghost:hover:not(:disabled) { background: var(--surface-2); border-color: var(--border); }

/* Shell */
.workspace {
    flex: 1;
    display: grid;
    grid-template-columns: 230px minmax(0, 1fr) 410px;
    min-height: 0;
    overflow: hidden;
}
.workspace.qa-collapsed {
    grid-template-columns: 230px minmax(0, 1fr) 0px;
}

/* Sidebar */
.sidebar {
    background: var(--surface);
    border-right: 1px solid var(--border);
    padding: 14px 10px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    overflow-y: auto;
}
.nav-section-label {
    font-size: 11px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: var(--muted);
    padding: 4px 10px 8px;
}
.nav-list { display: flex; flex-direction: column; gap: 4px; }
.nav-item {
    display: flex;
    align-items: center;
    justify-content: space-between;
    width: 100%;
    padding: 9px 11px;
    border: 1px solid transparent;
    border-radius: 9px;
    background: transparent;
    color: var(--text-2);
    font-size: 13.5px;
    font-weight: 500;
    cursor: pointer;
    text-align: left;
    transition: all 0.12s;
}
.nav-item:hover { background: var(--surface-2); color: var(--text); }
.nav-item.active {
    background: var(--accent-soft);
    color: var(--accent);
    border-color: rgba(99, 102, 241, 0.25);
    font-weight: 600;
}
.nav-count {
    font-size: 11px;
    padding: 1px 7px;
    border-radius: 999px;
    background: var(--surface-2);
    border: 1px solid var(--border);
    color: var(--muted);
    font-weight: 600;
}
.nav-item.active .nav-count {
    background: var(--accent);
    color: #fff;
    border-color: transparent;
}
.sidebar-footer {
    border-top: 1px solid var(--border);
    padding: 12px 8px 4px;
    font-size: 12px;
    color: var(--muted);
    display: flex;
    flex-direction: column;
    gap: 6px;
}
.sidebar-path {
    font-family: var(--font-mono);
    font-size: 11px;
    word-break: break-all;
    color: var(--text-2);
    background: var(--surface-2);
    padding: 6px 8px;
    border-radius: 6px;
    border: 1px solid var(--border);
}

/* Main Canvas */
.canvas {
    overflow-y: auto;
    padding: 20px 24px 40px;
    display: flex;
    flex-direction: column;
    gap: 16px;
    min-width: 0;
}
.banner {
    background: linear-gradient(135deg, var(--accent-soft), rgba(14, 165, 233, 0.08));
    border: 1px solid rgba(99, 102, 241, 0.28);
    border-radius: var(--radius);
    padding: 16px 18px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 16px;
    flex-wrap: wrap;
}
.banner h3 { margin: 0 0 4px; font-size: 15px; }
.banner p { margin: 0; font-size: 13px; color: var(--text-2); }
.banner-warn {
    background: var(--amber-soft);
    border-color: rgba(217, 119, 6, 0.35);
}

.kpi-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
    gap: 12px;
}
.kpi-card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: 14px 16px;
    box-shadow: var(--shadow-sm);
}
.kpi-label { font-size: 12px; color: var(--muted); font-weight: 500; }
.kpi-value { font-size: 22px; font-weight: 700; margin-top: 2px; letter-spacing: -0.02em; }
.kpi-sub { font-size: 11.5px; color: var(--muted); margin-top: 2px; }

.card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: 18px 20px;
    box-shadow: var(--shadow-sm);
}
.card-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    margin-bottom: 12px;
    padding-bottom: 10px;
    border-bottom: 1px solid var(--border);
    flex-wrap: wrap;
}
.card-header h2 {
    margin: 0;
    font-size: 15.5px;
    font-weight: 700;
}
.prose { margin: 0; color: var(--text-2); white-space: pre-wrap; font-size: 14px; }
.two-col {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
    gap: 16px;
}

/* Language bars & Hotspots */
.bar-list { display: flex; flex-direction: column; gap: 9px; }
.bar-row { display: flex; flex-direction: column; gap: 4px; }
.bar-meta { display: flex; justify-content: space-between; align-items: center; gap: 8px; font-size: 12.5px; }
.bar-track {
    height: 7px;
    border-radius: 999px;
    background: var(--surface-2);
    overflow: hidden;
}
.bar-fill {
    height: 100%;
    border-radius: 999px;
    background: linear-gradient(90deg, var(--accent), #0ea5e9);
}

/* Mermaid Diagrams */
.diagram-toolbar { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.diagram-viewport {
    background: var(--surface-2);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 16px;
    overflow: auto;
    min-height: 240px;
    max-height: 620px;
}
.diagram-inner {
    transform-origin: top left;
    transition: transform 0.15s ease;
    display: inline-block;
    min-width: 100%;
}
.diagram-inner svg { max-width: none; height: auto; }

/* Tables & Chips */
.table-wrap { overflow-x: auto; }
table { width: 100%; border-collapse: collapse; font-size: 13px; }
th, td {
    text-align: left;
    padding: 9px 10px;
    border-bottom: 1px solid var(--border);
    vertical-align: top;
}
th { color: var(--muted); font-weight: 600; font-size: 12px; text-transform: uppercase; letter-spacing: 0.04em; }
tr:last-child td { border-bottom: none; }

code {
    font-family: var(--font-mono);
    font-size: 12px;
    background: var(--surface-2);
    border: 1px solid var(--border);
    border-radius: 5px;
    padding: 1px 5px;
}
.file-link {
    font-family: var(--font-mono);
    font-size: 12px;
    background: var(--accent-soft);
    color: var(--accent);
    border: 1px solid rgba(99, 102, 241, 0.25);
    border-radius: 5px;
    padding: 2px 7px;
    cursor: pointer;
    display: inline-flex;
    align-items: center;
    gap: 4px;
    text-decoration: none;
    transition: background 0.12s, transform 0.1s;
}
.file-link:hover { background: var(--accent); color: #fff; }
.tag {
    display: inline-block;
    font-family: var(--font-mono);
    font-size: 11px;
    padding: 2px 7px;
    border-radius: 6px;
    background: var(--surface-2);
    border: 1px solid var(--border);
    color: var(--text-2);
}

/* Flow Cards */
.flow-card {
    background: var(--surface-2);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 16px;
    margin-bottom: 12px;
}
.flow-card:last-child { margin-bottom: 0; }
.flow-title { margin: 0 0 10px; font-size: 15px; display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.meta-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
    gap: 8px 14px;
    font-size: 13px;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 10px 12px;
    margin-bottom: 10px;
}
.trace-list { margin: 8px 0 0; padding-left: 20px; font-size: 13.5px; color: var(--text-2); }
.trace-list li { margin-bottom: 6px; }

/* Risk Cards */
.risk-item {
    border-left: 4px solid var(--border);
    background: var(--surface-2);
    border-radius: 0 9px 9px 0;
    padding: 12px 14px;
    margin-bottom: 10px;
}
.risk-high { border-left-color: var(--red); }
.risk-medium { border-left-color: var(--amber); }
.risk-low { border-left-color: var(--blue); }
.risk-head { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-bottom: 6px; }
.badge {
    font-size: 10.5px;
    font-weight: 700;
    padding: 2px 7px;
    border-radius: 5px;
    color: #fff;
    letter-spacing: 0.04em;
}
.badge-high { background: var(--red); }
.badge-medium { background: var(--amber); }
.badge-low { background: var(--blue); }
.badge-repo { background: var(--green); }

/* File Explorer & Search */
.explorer-grid {
    display: grid;
    grid-template-columns: minmax(250px, 1fr) minmax(300px, 1.4fr);
    gap: 16px;
}
.file-browser-list {
    max-height: 360px;
    overflow-y: auto;
    border: 1px solid var(--border);
    border-radius: 8px;
    background: var(--surface-2);
}
.file-row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 7px 11px;
    border-bottom: 1px solid var(--border);
    font-size: 13px;
    cursor: pointer;
    gap: 8px;
}
.file-row:last-child { border-bottom: none; }
.file-row:hover { background: var(--accent-soft); }
.file-row-name { font-family: var(--font-mono); font-size: 12.5px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.file-row-meta { font-size: 11px; color: var(--muted); flex-shrink: 0; }
.search-bar { display: flex; gap: 8px; margin-bottom: 10px; flex-wrap: wrap; }
.input {
    background: var(--bg);
    color: var(--text);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 8px 11px;
    font-size: 13px;
    font-family: inherit;
    outline: none;
    transition: border-color 0.15s;
}
.input:focus { border-color: var(--accent); }
.input-grow { flex: 1; min-width: 160px; }
.tree-pre {
    margin: 0;
    padding: 12px;
    background: var(--code-bg);
    border: 1px solid var(--border);
    border-radius: 8px;
    font-family: var(--font-mono);
    font-size: 12px;
    overflow: auto;
    max-height: 360px;
    line-height: 1.45;
}

/* Right Q&A Dock */
.qa-dock {
    background: var(--surface);
    border-left: 1px solid var(--border);
    display: flex;
    flex-direction: column;
    min-height: 0;
    overflow: hidden;
}
.workspace.qa-collapsed .qa-dock { display: none; }
.qa-header {
    padding: 14px 16px;
    border-bottom: 1px solid var(--border);
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
}
.qa-header h2 { margin: 0; font-size: 14.5px; font-weight: 700; }
.qa-sub { font-size: 12px; color: var(--muted); }
.qa-feed {
    flex: 1;
    overflow-y: auto;
    padding: 14px 16px;
    display: flex;
    flex-direction: column;
    gap: 14px;
}
.qa-empty {
    margin-top: 8px;
    display: flex;
    flex-direction: column;
    gap: 10px;
    color: var(--muted);
    font-size: 13px;
}
.starter-list { display: flex; flex-direction: column; gap: 7px; }
.starter-chip {
    text-align: left;
    background: var(--surface-2);
    border: 1px solid var(--border);
    border-radius: 9px;
    padding: 9px 11px;
    font-size: 12.5px;
    color: var(--text-2);
    cursor: pointer;
    transition: border-color 0.15s, background 0.15s;
}
.starter-chip:hover { border-color: var(--accent); background: var(--accent-soft); color: var(--text); }
.qa-turn { display: flex; flex-direction: column; gap: 8px; }
.qa-user-bubble {
    align-self: flex-end;
    max-width: 90%;
    background: var(--accent);
    color: #fff;
    padding: 9px 13px;
    border-radius: 12px 12px 3px 12px;
    font-size: 13.5px;
}
.qa-assistant-card {
    background: var(--surface-2);
    border: 1px solid var(--border);
    border-radius: 12px 12px 12px 3px;
    padding: 12px 14px;
    font-size: 13.5px;
}
.qa-meta-row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    margin-bottom: 8px;
    font-size: 11.5px;
    color: var(--muted);
}
.conf-pill {
    background: var(--green-soft);
    color: var(--green);
    font-weight: 700;
    padding: 2px 8px;
    border-radius: 999px;
    font-size: 11px;
}
.md-body p { margin: 0 0 8px; }
.md-body p:last-child { margin-bottom: 0; }
.md-body ul, .md-body ol { margin: 4px 0 8px; padding-left: 18px; }
.md-body li { margin-bottom: 4px; }
.md-body h3, .md-body h4 { margin: 10px 0 5px; font-size: 13.5px; }
.md-body pre {
    background: var(--code-bg);
    border: 1px solid var(--border);
    border-radius: 7px;
    padding: 9px;
    overflow-x: auto;
    font-family: var(--font-mono);
    font-size: 12px;
    margin: 6px 0;
}
.qa-citations {
    margin-top: 10px;
    padding-top: 8px;
    border-top: 1px dashed var(--border);
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    align-items: center;
}
.qa-citations-label { font-size: 11px; color: var(--muted); font-weight: 600; }
.qa-composer {
    border-top: 1px solid var(--border);
    padding: 12px 14px;
    background: var(--surface);
    display: flex;
    flex-direction: column;
    gap: 8px;
}
.qa-input-row { display: flex; gap: 8px; align-items: flex-end; }
.qa-textarea {
    flex: 1;
    resize: none;
    min-height: 42px;
    max-height: 120px;
    padding: 9px 11px;
    border-radius: 9px;
    border: 1px solid var(--border);
    background: var(--bg);
    color: var(--text);
    font-family: inherit;
    font-size: 13.5px;
    outline: none;
}
.qa-textarea:focus { border-color: var(--accent); }
.qa-status { font-size: 12px; color: var(--muted); min-height: 16px; }

/* Modals & Code Drawer */
.backdrop {
    position: fixed;
    inset: 0;
    background: rgba(9, 14, 26, 0.58);
    backdrop-filter: blur(3px);
    z-index: 50;
    display: flex;
    align-items: center;
    justify-content: center;
    padding: 20px;
}
.backdrop[hidden] { display: none; }
.modal {
    width: 100%;
    max-width: 640px;
    max-height: 85vh;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 14px;
    box-shadow: var(--shadow-lg);
    display: flex;
    flex-direction: column;
    overflow: hidden;
}
.modal-head {
    padding: 14px 18px;
    border-bottom: 1px solid var(--border);
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
}
.modal-head h3 { margin: 0; font-size: 15.5px; }
.modal-body { padding: 16px 18px; overflow-y: auto; display: flex; flex-direction: column; gap: 12px; }
.modal-foot {
    padding: 12px 18px;
    border-top: 1px solid var(--border);
    display: flex;
    justify-content: flex-end;
    gap: 8px;
}

.drawer-backdrop {
    position: fixed;
    inset: 0;
    background: rgba(9, 14, 26, 0.5);
    z-index: 60;
    display: flex;
    justify-content: flex-end;
}
.drawer-backdrop[hidden] { display: none; }
.code-drawer {
    width: min(760px, 95vw);
    height: 100%;
    background: var(--surface);
    border-left: 1px solid var(--border);
    box-shadow: var(--shadow-lg);
    display: flex;
    flex-direction: column;
}
.code-table-wrap {
    flex: 1;
    overflow: auto;
    background: var(--code-bg);
    font-family: var(--font-mono);
    font-size: 12.5px;
}
.code-line {
    display: flex;
    padding: 1px 14px;
    white-space: pre;
    line-height: 1.55;
}
.code-line.hl { background: var(--highlight); }
.code-ln {
    width: 48px;
    flex-shrink: 0;
    color: var(--muted);
    user-select: none;
    text-align: right;
    padding-right: 14px;
}
.code-txt { flex: 1; color: var(--text); }

.spinner {
    display: inline-block;
    width: 14px;
    height: 14px;
    border: 2px solid currentColor;
    border-right-color: transparent;
    border-radius: 50%;
    animation: spin 0.7s linear infinite;
}
@keyframes spin { to { transform: rotate(360deg); } }

.ssr-fallback { display: none; }
.muted { color: var(--muted); }
.filter-row { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }

@media (max-width: 1120px) {
    body { overflow: auto; }
    .workspace, .workspace.qa-collapsed {
        grid-template-columns: 1fr;
        overflow: visible;
    }
    .sidebar { border-right: none; border-bottom: 1px solid var(--border); }
    .nav-list { flex-direction: row; flex-wrap: wrap; }
    .nav-item { width: auto; }
    .qa-dock { border-left: none; border-top: 1px solid var(--border); min-height: 460px; }
    .explorer-grid { grid-template-columns: 1fr; }
}
</style>
</head>
<body>
<header class="topbar">
    <div class="brand-group">
        <div class="brand-logo">CE</div>
        <div class="brand-text">
            <div class="brand-title">Codebase Explainer</div>
        </div>
        <button class="repo-chip" id="open-repo-modal" type="button" title="Switch target repository">
            <span class="repo-chip-name" id="header-repo-name">__REPO_NAME__</span>
            <span class="repo-chip-action">Switch</span>
        </button>
    </div>
    <div class="topbar-actions">
        <span class="model-pill" id="model-pill" title="Configured LLM provider &amp; model">
            <span class="status-dot" id="api-key-dot"></span>
            <span id="model-label">__PROVIDER__ · __MODEL__</span>
        </span>
        <button class="btn btn-primary" id="open-generate-modal" type="button">Generate AI Pack</button>
        <button class="btn" id="export-md-btn" type="button" title="Download ARCHITECTURE_ONBOARDING.md">Export MD</button>
        <button class="btn" id="export-html-btn" type="button" title="Download standalone HTML report">Export HTML</button>
        <button class="btn" id="toggle-qa-btn" type="button" title="Show or hide Q&amp;A panel">Q&amp;A Panel</button>
        <button class="btn" id="theme-toggle" type="button" title="Switch light / dark theme">Theme</button>
    </div>
</header>

<div class="workspace" id="workspace">
    <aside class="sidebar">
        <div>
            <div class="nav-section-label">Workspace Views</div>
            <nav class="nav-list" id="nav-list">
                <button class="nav-item active" data-tab="overview" type="button">
                    <span>Overview</span>
                </button>
                <button class="nav-item" data-tab="diagrams" type="button">
                    <span>Diagrams</span>
                    <span class="nav-count" id="badge-diagrams">0</span>
                </button>
                <button class="nav-item" data-tab="flows" type="button">
                    <span>Execution Flows</span>
                    <span class="nav-count" id="badge-flows">0</span>
                </button>
                <button class="nav-item" data-tab="modules" type="button">
                    <span>Modules &amp; Risks</span>
                    <span class="nav-count" id="badge-modules">0</span>
                </button>
                <button class="nav-item" data-tab="topology" type="button">
                    <span>Topology &amp; Files</span>
                    <span class="nav-count" id="badge-files">0</span>
                </button>
            </nav>
        </div>
        <div class="sidebar-footer">
            <div><strong>Active Repository</strong></div>
            <div class="sidebar-path" id="sidebar-repo-path"></div>
            <div id="sidebar-stats"></div>
        </div>
    </aside>

    <main class="canvas" id="main-canvas">
        __SSR_SUMMARY__
    </main>

    <aside class="qa-dock" id="qa-panel">
        <div class="qa-header">
            <div>
                <h2>Interactive Cited Q&amp;A</h2>
                <div class="qa-sub">Ask anything — every answer cites clickable <code>file:line</code> ranges</div>
            </div>
            <button class="btn btn-sm btn-ghost" id="qa-clear-btn" type="button" title="Clear conversation">Clear</button>
        </div>
        <div class="qa-feed" id="qa-feed"></div>
        <form class="qa-composer" id="qa-form">
            <div class="qa-input-row">
                <textarea
                    id="qa-input"
                    class="qa-textarea"
                    rows="2"
                    placeholder="Ask about flows, validation, integrations, or risks... (Enter to send)"
                    required
                ></textarea>
                <button class="btn btn-primary" id="qa-submit" type="submit">Ask</button>
            </div>
            <div class="qa-status" id="qa-status"></div>
        </form>
    </aside>
</div>

<!-- Switch Repository Modal -->
<div class="backdrop" id="repo-modal" hidden>
    <div class="modal">
        <div class="modal-head">
            <h3>Open Local Repository</h3>
            <button class="btn btn-sm btn-ghost" id="close-repo-modal" type="button">Close</button>
        </div>
        <div class="modal-body">
            <form id="repo-path-form" class="search-bar" style="margin-bottom:0;">
                <input id="repo-path-input" class="input input-grow" type="text" placeholder="/path/to/your/repository" required />
                <button class="btn btn-primary" type="submit">Open Path</button>
            </form>
            <div id="repo-modal-error" class="muted" style="color:var(--red);font-size:12.5px;"></div>
            <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;">
                <div style="font-size:12px;color:var(--muted);">Browse folders: <code id="browse-current-path"></code></div>
                <div style="display:flex;gap:6px;">
                    <button class="btn btn-sm" id="browse-up-btn" type="button">Up One Level</button>
                    <button class="btn btn-sm btn-primary" id="browse-select-current" type="button">Open Current Folder</button>
                </div>
            </div>
            <div class="file-browser-list" id="browse-list"></div>
        </div>
    </div>
</div>

<!-- Generate AI Onboarding Pack Modal -->
<div class="backdrop" id="generate-modal" hidden>
    <div class="modal">
        <div class="modal-head">
            <h3>Generate AI Onboarding Pack</h3>
            <button class="btn btn-sm btn-ghost" id="close-generate-modal" type="button">Close</button>
        </div>
        <form id="generate-form">
            <div class="modal-body">
                <p class="prose" style="font-size:13px;">
                    Runs the multi-phase read-only investigation agent to trace end-to-end execution flows, synthesize Mermaid architecture diagrams, identify risks, and create a Day-1 reading guide.
                </p>
                <label style="font-size:12.5px;font-weight:600;" for="focus-input">Optional Focus Topic</label>
                <input
                    id="focus-input"
                    class="input"
                    type="text"
                    placeholder="e.g., trade settlement lifecycle, order validation, message retries (leave blank for full overview)"
                />
                <div id="generate-status" style="font-size:13px;color:var(--muted);"></div>
            </div>
            <div class="modal-foot">
                <button class="btn" id="cancel-generate-btn" type="button">Cancel</button>
                <button class="btn btn-primary" id="confirm-generate-btn" type="submit">Start Generation</button>
            </div>
        </form>
    </div>
</div>

<!-- Slide-Over Source Code Viewer Drawer -->
<div class="drawer-backdrop" id="code-drawer-backdrop" hidden>
    <div class="code-drawer">
        <div class="modal-head">
            <div style="min-width:0;">
                <h3 id="code-drawer-title" style="font-family:var(--font-mono);font-size:13.5px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;"></h3>
                <div id="code-drawer-meta" style="font-size:12px;color:var(--muted);"></div>
            </div>
            <div style="display:flex;gap:6px;flex-shrink:0;">
                <button class="btn btn-sm" id="code-prev-btn" type="button">Prev 200</button>
                <button class="btn btn-sm" id="code-next-btn" type="button">Next 200</button>
                <button class="btn btn-sm btn-ghost" id="close-code-drawer" type="button">Close</button>
            </div>
        </div>
        <div class="code-table-wrap" id="code-drawer-body"></div>
    </div>
</div>

<script id="initial-state" type="application/json">__INITIAL_JSON__</script>
<script src="__MERMAID_CDN_URL__"></script>
<script>
(function() {
    "use strict";

    let appState = JSON.parse(document.getElementById("initial-state").textContent);
    let activeTab = "overview";
    let currentBrowsePath = null;
    let currentFileDir = ".";
    let moduleFilter = "";
    let riskFilter = "all";
    let diagramZoom = { arch: 1, flow: 1 };
    let drawerState = { path: "", start: 1, end: 200, total: 0, hlStart: null, hlEnd: null };

    const $ = (id) => document.getElementById(id);

    function esc(str) {
        return String(str ?? "")
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;")
            .replace(/'/g, "&#39;");
    }

    function parseCitation(raw) {
        const cleaned = String(raw || "").trim().replace(/^`|`$/g, "");
        const m = cleaned.match(/^([A-Za-z0-9_./\\-]+\.[A-Za-z0-9_+-]+)(?::(\d+)(?:-(\d+))?)?$/);
        if (!m) return null;
        return {
            path: m[1].replace(/\\/g, "/"),
            start: m[2] ? parseInt(m[2], 10) : 1,
            end: m[3] ? parseInt(m[3], 10) : (m[2] ? parseInt(m[2], 10) : null)
        };
    }

    function linkifyText(text) {
        const safe = esc(text);
        return safe.replace(
            /\b([A-Za-z0-9_.-]+(?:\/[A-Za-z0-9_.-]+)*\.[A-Za-z0-9_+-]+):(\d+)(?:-(\d+))?\b/g,
            (match, filePath, s, e) => {
                const endAttr = e ? ` data-hl-end="${e}"` : ` data-hl-end="${s}"`;
                return `<button type="button" class="file-link" data-open-file="${filePath}" data-hl-start="${s}"${endAttr}>${match}</button>`;
            }
        );
    }

    function renderMarkdownSafe(md) {
        const text = String(md || "").replace(/\r\n/g, "\n");
        const blocks = [];
        const codeBlocks = [];

        const placeholderText = text.replace(/```([a-zA-Z0-9_-]*)\n([\s\S]*?)```/g, (_, _lang, code) => {
            const idx = codeBlocks.length;
            codeBlocks.push(`<pre><code>${esc(code.trimEnd())}</code></pre>`);
            return `@@CODEBLOCK_${idx}@@`;
        });

        function formatInline(s) {
            let out = esc(s);
            out = out.replace(/`([^`]+)`/g, (_, inner) => {
                const cit = parseCitation(inner);
                if (cit) {
                    const endVal = cit.end || cit.start;
                    return `<button type="button" class="file-link" data-open-file="${esc(cit.path)}" data-hl-start="${cit.start}" data-hl-end="${endVal}">${esc(inner)}</button>`;
                }
                return `<code>${inner}</code>`;
            });
            out = out.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
            out = out.replace(/\*([^*]+)\*/g, "<em>$1</em>");
            return out;
        }

        const lines = placeholderText.split("\n");
        let i = 0;
        while (i < lines.length) {
            const line = lines[i].trim();
            if (!line) { i++; continue; }
            if (/^@@CODEBLOCK_(\d+)@@$/.test(line)) {
                const idx = parseInt(line.match(/^@@CODEBLOCK_(\d+)@@$/)[1], 10);
                blocks.push(codeBlocks[idx]);
                i++;
                continue;
            }
            if (/^###\s+/.test(line)) {
                blocks.push(`<h4>${formatInline(line.replace(/^###\s+/, ""))}</h4>`);
                i++;
                continue;
            }
            if (/^##?\s+/.test(line)) {
                blocks.push(`<h3>${formatInline(line.replace(/^##?\s+/, ""))}</h3>`);
                i++;
                continue;
            }
            if (/^[-*]\s+/.test(line)) {
                const items = [];
                while (i < lines.length && /^[-*]\s+/.test(lines[i].trim())) {
                    items.push(`<li>${formatInline(lines[i].trim().replace(/^[-*]\s+/, ""))}</li>`);
                    i++;
                }
                blocks.push(`<ul>${items.join("")}</ul>`);
                continue;
            }
            if (/^\d+\.\s+/.test(line)) {
                const items = [];
                while (i < lines.length && /^\d+\.\s+/.test(lines[i].trim())) {
                    items.push(`<li>${formatInline(lines[i].trim().replace(/^\d+\.\s+/, ""))}</li>`);
                    i++;
                }
                blocks.push(`<ol>${items.join("")}</ol>`);
                continue;
            }
            const para = [];
            while (
                i < lines.length &&
                lines[i].trim() &&
                !/^(?:@@CODEBLOCK_|#{1,3}\s+|[-*]\s+|\d+\.\s+)/.test(lines[i].trim())
            ) {
                para.push(formatInline(lines[i].trim()));
                i++;
            }
            blocks.push(`<p>${para.join("<br/>")}</p>`);
        }
        return blocks.join("");
    }

    function isDarkMode() {
        const t = document.documentElement.getAttribute("data-theme");
        if (t === "dark") return true;
        if (t === "light") return false;
        return window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
    }

    function initMermaidTheme() {
        if (!window.mermaid) return;
        window.mermaid.initialize({
            startOnLoad: false,
            securityLevel: "strict",
            theme: isDarkMode() ? "dark" : "default"
        });
    }

    async function renderMermaidDiagrams() {
        const nodes = document.querySelectorAll("#main-canvas .mermaid[data-source]");
        if (!window.mermaid) {
            nodes.forEach((el) => {
                const src = el.getAttribute("data-source") || "";
                el.innerHTML = `<pre class="tree-pre">${esc(src)}</pre><div class="muted" style="font-size:12px;margin-top:6px;">Mermaid CDN unavailable offline — displaying diagram source.</div>`;
            });
            return;
        }
        initMermaidTheme();
        for (let idx = 0; idx < nodes.length; idx++) {
            const el = nodes[idx];
            const source = el.getAttribute("data-source") || "";
            if (!source.trim()) continue;
            try {
                const uid = "mmd_" + Date.now() + "_" + idx;
                const rendered = await window.mermaid.render(uid, source);
                el.innerHTML = rendered.svg;
            } catch (err) {
                el.innerHTML = `<pre class="tree-pre">${esc(source)}</pre><div class="muted" style="font-size:12px;margin-top:6px;">Diagram render fallback: ${esc(err.message || err)}</div>`;
            }
        }
    }

    function updateHeaderAndSidebar() {
        const sm = appState.static_map;
        const pack = appState.pack;
        const totalFiles = Object.values(sm.language_breakdown || {}).reduce((a, b) => a + b, 0);

        document.title = `Codebase Explainer — ${appState.repo_name}`;
        $("header-repo-name").textContent = appState.repo_name;
        $("sidebar-repo-path").textContent = appState.repo_root;
        $("sidebar-stats").textContent = `${totalFiles} files · ${(sm.entry_points || []).length} entry points · ${(sm.detected_integrations || []).length} integrations`;
        $("model-label").textContent = `${appState.provider} · ${appState.model}`;
        $("api-key-dot").className = "status-dot" + (appState.has_api_key ? "" : " warn");
        $("model-pill").title = appState.has_api_key
            ? `Provider: ${appState.provider} | Model: ${appState.model} | Streaming: ${appState.stream}`
            : "No LLM API key detected in .env — static topology & file browsing still work!";

        $("export-md-btn").disabled = !pack;
        $("export-html-btn").disabled = !pack;

        $("badge-diagrams").textContent = pack ? "2" : "0";
        $("badge-flows").textContent = pack ? String((pack.critical_flows || []).length) : "0";
        $("badge-modules").textContent = pack
            ? String((pack.key_modules || []).length + (pack.risks_and_gotchas || []).length)
            : String((sm.detected_integrations || []).length);
        $("badge-files").textContent = String(totalFiles);

        document.querySelectorAll("#nav-list .nav-item").forEach((btn) => {
            btn.classList.toggle("active", btn.getAttribute("data-tab") === activeTab);
        });
    }

    function renderOverviewTab() {
        const sm = appState.static_map;
        const pack = appState.pack;
        const langs = Object.entries(sm.language_breakdown || {});
        const totalFiles = langs.reduce((acc, [, n]) => acc + n, 0);
        const maxLang = langs.length ? langs[0][1] : 1;

        const apiWarning = !appState.has_api_key
            ? `<div class="banner banner-warn">
                <div>
                    <h3>LLM API Key Not Configured</h3>
                    <p>Add <code>ELENJICAL_API_KEY</code> or <code>LLM_API_KEY</code> to <code>.env</code> and restart to unlock AI Onboarding Pack generation and Cited Q&amp;A. Static topology, symbol search, and file browsing work offline right now.</p>
                </div>
               </div>`
            : "";

        const ctaBanner = !pack
            ? `<div class="banner">
                <div>
                    <h3>Static Topology Ready — Generate Full AI Onboarding Pack</h3>
                    <p>Trace critical trade/business execution flows, render interactive Mermaid architecture diagrams, and surface risks for <strong>${esc(appState.repo_name)}</strong>.</p>
                </div>
                <button class="btn btn-primary" type="button" data-action="open-generate">Generate AI Pack</button>
               </div>`
            : "";

        const highRisks = pack ? (pack.risks_and_gotchas || []).filter((r) => r.severity === "high").length : 0;
        const kpis = `
            <div class="kpi-grid">
                <div class="kpi-card">
                    <div class="kpi-label">Total Files</div>
                    <div class="kpi-value">${totalFiles.toLocaleString()}</div>
                    <div class="kpi-sub">${(sm.manifests || []).length} build manifests</div>
                </div>
                <div class="kpi-card">
                    <div class="kpi-label">Entry Points</div>
                    <div class="kpi-value">${(sm.entry_points || []).length}</div>
                    <div class="kpi-sub">HTTP, CLI, cron, main</div>
                </div>
                <div class="kpi-card">
                    <div class="kpi-label">Integrations</div>
                    <div class="kpi-value">${(sm.detected_integrations || []).length}</div>
                    <div class="kpi-sub">DB, MQ, HTTP, FIX/SWIFT</div>
                </div>
                <div class="kpi-card">
                    <div class="kpi-label">Traced Flows</div>
                    <div class="kpi-value">${pack ? (pack.critical_flows || []).length : "—"}</div>
                    <div class="kpi-sub">${pack ? `${pack.tool_calls_count} read-only tool calls` : "Run Generate AI Pack"}</div>
                </div>
                <div class="kpi-card">
                    <div class="kpi-label">Risks Flagged</div>
                    <div class="kpi-value">${pack ? (pack.risks_and_gotchas || []).length : "—"}</div>
                    <div class="kpi-sub">${pack ? `${highRisks} high severity` : "Pending AI scan"}</div>
                </div>
            </div>
        `;

        let packCards = "";
        if (pack) {
            const readingItems = (pack.first_day_reading_order || [])
                .map((item) => `<li>${linkifyText(item)}</li>`)
                .join("");
            packCards = `
                <section class="card">
                    <div class="card-header">
                        <h2>Executive Overview</h2>
                        <span class="tag">${pack.total_tokens.toLocaleString()} tokens · ${pack.elapsed_seconds.toFixed(1)}s</span>
                    </div>
                    <p class="prose">${linkifyText(pack.executive_overview)}</p>
                </section>
                <section class="card">
                    <div class="card-header">
                        <h2>Domain &amp; Lifecycle Summary</h2>
                        <button class="btn btn-sm" type="button" data-goto-tab="diagrams">View Diagrams</button>
                    </div>
                    <p class="prose">${linkifyText(pack.domain_and_lifecycle_summary)}</p>
                </section>
                <section class="card">
                    <div class="card-header">
                        <h2>Recommended Day-1 Reading Order</h2>
                    </div>
                    <ol class="trace-list">${readingItems || "<li>Start with manifests and entry points.</li>"}</ol>
                </section>
            `;
        }

        const langBars = langs.slice(0, 10).map(([ext, cnt]) => {
            const pct = Math.max(4, Math.round((cnt / maxLang) * 100));
            return `
                <div class="bar-row">
                    <div class="bar-meta"><span><code>${esc(ext)}</code></span><span class="muted">${cnt} files</span></div>
                    <div class="bar-track"><div class="bar-fill" style="width:${pct}%"></div></div>
                </div>
            `;
        }).join("");

        const hotspots = (sm.git_hotspots || []).slice(0, 10);
        const maxHot = hotspots.length ? hotspots[0][1] : 1;
        const hotspotBars = hotspots.length
            ? hotspots.map(([fp, count]) => {
                const pct = Math.max(6, Math.round((count / maxHot) * 100));
                return `
                    <div class="bar-row">
                        <div class="bar-meta">
                            <button type="button" class="file-link" data-open-file="${esc(fp)}" data-hl-start="1">${esc(fp)}</button>
                            <span class="muted">${count} commits</span>
                        </div>
                        <div class="bar-track"><div class="bar-fill" style="width:${pct}%"></div></div>
                    </div>
                `;
            }).join("")
            : `<p class="muted" style="font-size:13px;">No git commit history found for hotspots.</p>`;

        const manifestsHtml = (sm.manifests || []).length
            ? (sm.manifests || []).map((m) => `<button type="button" class="file-link" data-open-file="${esc(m)}" data-hl-start="1">${esc(m)}</button>`).join(" ")
            : `<span class="muted">None detected</span>`;

        return `
            ${apiWarning}
            ${ctaBanner}
            ${kpis}
            ${packCards}
            <div class="two-col">
                <section class="card">
                    <div class="card-header"><h2>Language Breakdown</h2></div>
                    <div class="bar-list">${langBars || '<span class="muted">No files detected.</span>'}</div>
                    <div style="margin-top:14px;padding-top:10px;border-top:1px solid var(--border);font-size:12.5px;">
                        <strong>Manifests:</strong> <span style="display:inline-flex;flex-wrap:wrap;gap:6px;margin-top:4px;">${manifestsHtml}</span>
                    </div>
                </section>
                <section class="card">
                    <div class="card-header">
                        <h2>Git Hotspots</h2>
                        <button class="btn btn-sm" type="button" data-goto-tab="topology">Browse Files</button>
                    </div>
                    <div class="bar-list">${hotspotBars}</div>
                </section>
            </div>
        `;
    }

    function renderDiagramsTab() {
        const pack = appState.pack;
        if (!pack) {
            return `
                <section class="card">
                    <div class="card-header"><h2>Architecture &amp; Lifecycle Diagrams</h2></div>
                    <p class="prose">Generate an AI Onboarding Pack to synthesize interactive Mermaid system architecture and end-to-end data/trade lifecycle diagrams.</p>
                    <div style="margin-top:14px;">
                        <button class="btn btn-primary" type="button" data-action="open-generate">Generate AI Pack</button>
                    </div>
                </section>
            `;
        }
        return `
            <section class="card">
                <div class="card-header">
                    <h2>System Architecture Diagram</h2>
                    <div class="diagram-toolbar">
                        <button class="btn btn-sm" type="button" data-zoom="arch:-0.15">-</button>
                        <button class="btn btn-sm" type="button" data-zoom="arch:0">Reset</button>
                        <button class="btn btn-sm" type="button" data-zoom="arch:0.15">+</button>
                        <button class="btn btn-sm" type="button" data-copy-mermaid="arch">Copy Mermaid</button>
                    </div>
                </div>
                <div class="diagram-viewport">
                    <div class="diagram-inner" id="diagram-inner-arch" style="transform:scale(${diagramZoom.arch})">
                        <div class="mermaid" data-source="${esc(pack.architecture_mermaid)}">Rendering diagram...</div>
                    </div>
                </div>
            </section>
            <section class="card">
                <div class="card-header">
                    <h2>Data &amp; Lifecycle Flow Diagram</h2>
                    <div class="diagram-toolbar">
                        <button class="btn btn-sm" type="button" data-zoom="flow:-0.15">-</button>
                        <button class="btn btn-sm" type="button" data-zoom="flow:0">Reset</button>
                        <button class="btn btn-sm" type="button" data-zoom="flow:0.15">+</button>
                        <button class="btn btn-sm" type="button" data-copy-mermaid="flow">Copy Mermaid</button>
                    </div>
                </div>
                <div class="diagram-viewport">
                    <div class="diagram-inner" id="diagram-inner-flow" style="transform:scale(${diagramZoom.flow})">
                        <div class="mermaid" data-source="${esc(pack.data_flow_mermaid)}">Rendering diagram...</div>
                    </div>
                </div>
            </section>
        `;
    }

    function renderFlowsTab() {
        const pack = appState.pack;
        if (!pack) {
            return `
                <section class="card">
                    <div class="card-header"><h2>Critical End-to-End Execution Flows</h2></div>
                    <p class="prose">No execution flows have been synthesized yet. Click below to trace triggers through business rules, persistence, and failure modes.</p>
                    <div style="margin-top:14px;">
                        <button class="btn btn-primary" type="button" data-action="open-generate">Generate AI Pack</button>
                    </div>
                </section>
            `;
        }
        const cards = (pack.critical_flows || []).map((flow, idx) => {
            const steps = (flow.step_by_step_trace || [])
                .map((st) => `<li>${linkifyText(st)}</li>`)
                .join("");
            const inputs = (flow.inputs || []).map((i) => `<span class="tag">${esc(i)}</span>`).join(" ") || '<span class="muted">None</span>';
            const outputs = (flow.outputs_and_sinks || []).map((o) => `<span class="tag">${esc(o)}</span>`).join(" ") || '<span class="muted">None</span>';
            return `
                <article class="flow-card">
                    <h3 class="flow-title">
                        <span class="badge" style="background:var(--accent);">${idx + 1}</span>
                        <span>${esc(flow.flow_name)}</span>
                    </h3>
                    <p class="prose" style="margin-bottom:10px;">${linkifyText(flow.business_purpose)}</p>
                    <div class="meta-grid">
                        <div><strong>Trigger:</strong> ${linkifyText(flow.trigger)}</div>
                        <div><strong>Inputs:</strong> ${inputs}</div>
                        <div><strong>Outputs &amp; Sinks:</strong> ${outputs}</div>
                        <div><strong>Failure Modes &amp; Retries:</strong> ${linkifyText(flow.failure_modes_and_retries)}</div>
                    </div>
                    <strong style="font-size:12.5px;color:var(--muted);text-transform:uppercase;letter-spacing:0.04em;">Step-by-Step Trace</strong>
                    <ol class="trace-list">${steps || "<li>No trace steps recorded.</li>"}</ol>
                </article>
            `;
        }).join("");

        return `
            <section class="card">
                <div class="card-header">
                    <h2>Critical End-to-End Execution Flows</h2>
                    <span class="tag">${(pack.critical_flows || []).length} traced</span>
                </div>
                ${cards || '<p class="muted">No flows recorded.</p>'}
            </section>
        `;
    }

    function renderModulesTab() {
        const pack = appState.pack;
        const sm = appState.static_map;
        const deps = pack && (pack.external_dependencies || []).length
            ? pack.external_dependencies
            : (sm.detected_integrations || []);

        let modulesSection = "";
        let risksSection = "";

        if (pack) {
            const q = moduleFilter.trim().toLowerCase();
            const filteredMods = (pack.key_modules || []).filter((m) => {
                if (!q) return true;
                return (
                    m.path.toLowerCase().includes(q) ||
                    m.domain_role.toLowerCase().includes(q) ||
                    m.responsibility.toLowerCase().includes(q) ||
                    (m.key_symbols || []).some((s) => s.toLowerCase().includes(q))
                );
            });
            const modRows = filteredMods.map((m) => `
                <tr>
                    <td><button type="button" class="file-link" data-open-file="${esc(m.path)}" data-hl-start="1">${esc(m.path)}</button></td>
                    <td><strong>${esc(m.domain_role)}</strong></td>
                    <td>${linkifyText(m.responsibility)}</td>
                    <td>${(m.key_symbols || []).map((s) => `<code>${esc(s)}</code>`).join(" ") || "—"}</td>
                </tr>
            `).join("");

            modulesSection = `
                <section class="card">
                    <div class="card-header">
                        <h2>Key Modules &amp; Responsibilities</h2>
                        <input id="module-filter-input" class="input" style="padding:5px 10px;width:240px;" type="text" placeholder="Filter modules or symbols..." value="${esc(moduleFilter)}" />
                    </div>
                    <div class="table-wrap">
                        <table>
                            <thead><tr><th>Module Path</th><th>Domain Role</th><th>Responsibility</th><th>Key Symbols</th></tr></thead>
                            <tbody>${modRows || '<tr><td colspan="4" class="muted">No matching modules.</td></tr>'}</tbody>
                        </table>
                    </div>
                </section>
            `;

            const filteredRisks = (pack.risks_and_gotchas || []).filter(
                (r) => riskFilter === "all" || r.severity === riskFilter
            );
            const riskCards = filteredRisks.map((r) => {
                const cit = parseCitation(r.location);
                const locHtml = cit
                    ? `<button type="button" class="file-link" data-open-file="${esc(cit.path)}" data-hl-start="${cit.start}" data-hl-end="${cit.end || cit.start}">${esc(r.location)}</button>`
                    : `<code>${esc(r.location)}</code>`;
                return `
                    <div class="risk-item risk-${esc(r.severity)}">
                        <div class="risk-head">
                            <span class="badge badge-${esc(r.severity)}">${esc(r.severity.toUpperCase())}</span>
                            <strong>${esc(r.title)}</strong>
                            ${locHtml}
                        </div>
                        <p class="prose" style="font-size:13px;">${linkifyText(r.impact_explanation)}</p>
                    </div>
                `;
            }).join("");

            risksSection = `
                <section class="card">
                    <div class="card-header">
                        <h2>Risks, Gotchas &amp; Technical Debt</h2>
                        <div class="filter-row">
                            ${["all", "high", "medium", "low"].map((sev) => `
                                <button type="button" class="btn btn-sm ${riskFilter === sev ? "btn-primary" : ""}" data-risk-filter="${sev}">${sev.toUpperCase()}</button>
                            `).join("")}
                        </div>
                    </div>
                    ${riskCards || '<p class="muted">No risks matching this filter.</p>'}
                </section>
            `;
        } else {
            modulesSection = `
                <section class="card">
                    <div class="card-header"><h2>Key Modules &amp; Risks</h2></div>
                    <p class="prose">Generate an AI Onboarding Pack to catalogue module responsibilities and operational risks. Detected external integrations from the static pre-scan are shown below.</p>
                    <div style="margin-top:12px;">
                        <button class="btn btn-primary" type="button" data-action="open-generate">Generate AI Pack</button>
                    </div>
                </section>
            `;
        }

        const depRows = deps.map((d) => {
            const locs = (d.evidence_locations || []).map((loc) => {
                const cit = parseCitation(loc);
                if (cit) {
                    return `<button type="button" class="file-link" data-open-file="${esc(cit.path)}" data-hl-start="${cit.start}" data-hl-end="${cit.end || cit.start}">${esc(loc)}</button>`;
                }
                return `<code>${esc(loc)}</code>`;
            }).join(" ");
            return `
                <tr>
                    <td><span class="tag">${esc(d.system_type)}</span></td>
                    <td><strong>${esc(d.name_or_target)}</strong></td>
                    <td>${locs || "—"}</td>
                </tr>
            `;
        }).join("");

        return `
            ${modulesSection}
            ${risksSection}
            <section class="card">
                <div class="card-header">
                    <h2>External Dependencies &amp; Integration Boundaries</h2>
                    <span class="tag">${deps.length} detected</span>
                </div>
                <div class="table-wrap">
                    <table>
                        <thead><tr><th>System Type</th><th>Target / System</th><th>Evidence Locations</th></tr></thead>
                        <tbody>${depRows || '<tr><td colspan="3" class="muted">No external integrations detected.</td></tr>'}</tbody>
                    </table>
                </div>
            </section>
        `;
    }

    function renderTopologyTab() {
        const sm = appState.static_map;
        const epRows = (sm.entry_points || []).map((ep) => `
            <tr>
                <td><span class="tag">${esc(ep.kind)}</span></td>
                <td>
                    <button type="button" class="file-link" data-open-file="${esc(ep.file_path)}" data-hl-start="${ep.line_number}" data-hl-end="${ep.line_number}">
                        ${esc(ep.file_path)}:${ep.line_number}
                    </button>
                </td>
                <td><code>${esc(ep.symbol_or_route)}</code></td>
            </tr>
        `).join("");

        return `
            <div class="explorer-grid">
                <section class="card">
                    <div class="card-header">
                        <h2>File Browser</h2>
                        <div style="display:flex;gap:6px;align-items:center;">
                            <code id="file-browser-dir">${esc(currentFileDir)}</code>
                            <button class="btn btn-sm" id="file-browser-up" type="button">Up</button>
                        </div>
                    </div>
                    <div class="file-browser-list" id="repo-file-list">
                        <div class="file-row"><span class="muted">Loading files...</span></div>
                    </div>
                </section>
                <section class="card">
                    <div class="card-header"><h2>Symbol &amp; Code Search</h2></div>
                    <form id="repo-search-form" class="search-bar">
                        <input id="repo-search-q" class="input input-grow" type="text" placeholder="Search functions, routes, SQL, symbols..." required />
                        <input id="repo-search-glob" class="input" style="width:110px;" type="text" placeholder="*.py" />
                        <button class="btn btn-primary" type="submit">Search</button>
                    </form>
                    <div id="repo-search-results" class="file-browser-list" style="max-height:305px;">
                        <div class="file-row"><span class="muted">Enter a symbol or keyword to search inside the repository.</span></div>
                    </div>
                </section>
            </div>
            <section class="card">
                <div class="card-header">
                    <h2>Detected Entry Points</h2>
                    <span class="tag">${(sm.entry_points || []).length} found</span>
                </div>
                <div class="table-wrap">
                    <table>
                        <thead><tr><th>Kind</th><th>Location</th><th>Symbol / Route</th></tr></thead>
                        <tbody>${epRows || '<tr><td colspan="3" class="muted">No entry points detected.</td></tr>'}</tbody>
                    </table>
                </div>
            </section>
            <section class="card">
                <div class="card-header"><h2>Bounded Directory Tree</h2></div>
                <pre class="tree-pre">${esc(sm.directory_tree_summary || "")}</pre>
            </section>
        `;
    }

    async function loadRepoDirectory(relDir) {
        currentFileDir = relDir || ".";
        const listEl = $("repo-file-list");
        const dirEl = $("file-browser-dir");
        if (!listEl) return;
        if (dirEl) dirEl.textContent = currentFileDir;
        listEl.innerHTML = '<div class="file-row"><span class="muted">Loading...</span></div>';
        try {
            const resp = await fetch(`/api/files?dir=${encodeURIComponent(currentFileDir)}`);
            const data = await resp.json();
            if (!resp.ok) throw new Error(data.detail || "Failed to list directory");
            if (!data.entries.length) {
                listEl.innerHTML = '<div class="file-row"><span class="muted">(empty directory)</span></div>';
                return;
            }
            listEl.innerHTML = data.entries.map((entry) => {
                const icon = entry.is_dir ? "📁" : "📄";
                const meta = entry.is_dir ? "dir" : `${entry.size.toLocaleString()} B`;
                return `
                    <div class="file-row" data-browse-entry="${esc(entry.path)}" data-is-dir="${entry.is_dir ? "1" : "0"}">
                        <span class="file-row-name">${icon} ${esc(entry.name)}${entry.is_dir ? "/" : ""}</span>
                        <span class="file-row-meta">${meta}</span>
                    </div>
                `;
            }).join("");
        } catch (err) {
            listEl.innerHTML = `<div class="file-row"><span style="color:var(--red);">${esc(err.message)}</span></div>`;
        }
    }

    function renderMainCanvas() {
        const canvas = $("main-canvas");
        if (activeTab === "overview") {
            canvas.innerHTML = renderOverviewTab();
        } else if (activeTab === "diagrams") {
            canvas.innerHTML = renderDiagramsTab();
            renderMermaidDiagrams();
        } else if (activeTab === "flows") {
            canvas.innerHTML = renderFlowsTab();
        } else if (activeTab === "modules") {
            canvas.innerHTML = renderModulesTab();
            const filterEl = $("module-filter-input");
            if (filterEl) {
                filterEl.addEventListener("input", (e) => {
                    moduleFilter = e.target.value;
                    renderMainCanvas();
                    const refocus = $("module-filter-input");
                    if (refocus) {
                        refocus.focus();
                        refocus.setSelectionRange(refocus.value.length, refocus.value.length);
                    }
                });
            }
        } else if (activeTab === "topology") {
            canvas.innerHTML = renderTopologyTab();
            loadRepoDirectory(currentFileDir);
            const upBtn = $("file-browser-up");
            if (upBtn) {
                upBtn.addEventListener("click", () => {
                    if (currentFileDir === "." || !currentFileDir) return;
                    const parts = currentFileDir.split("/");
                    parts.pop();
                    loadRepoDirectory(parts.length ? parts.join("/") : ".");
                });
            }
            const searchForm = $("repo-search-form");
            if (searchForm) {
                searchForm.addEventListener("submit", async (e) => {
                    e.preventDefault();
                    const q = $("repo-search-q").value.trim();
                    const glob = $("repo-search-glob").value.trim();
                    if (!q) return;
                    const out = $("repo-search-results");
                    out.innerHTML = '<div class="file-row"><span class="muted">Searching...</span></div>';
                    try {
                        const params = new URLSearchParams({ q });
                        if (glob) params.set("glob", glob);
                        const resp = await fetch(`/api/search?${params.toString()}`);
                        const data = await resp.json();
                        if (!resp.ok) throw new Error(data.detail || "Search failed");
                        if (!data.matches.length) {
                            out.innerHTML = `<div class="file-row"><span class="muted">${esc(data.note || "No matches found.")}</span></div>`;
                            return;
                        }
                        out.innerHTML = data.matches.map((m) => `
                            <div class="file-row" data-open-file="${esc(m.file_path)}" data-hl-start="${m.line_number}" data-hl-end="${m.line_number}">
                                <span class="file-row-name"><strong>${esc(m.file_path)}:${m.line_number}</strong> — ${esc(m.preview)}</span>
                            </div>
                        `).join("") + (data.note ? `<div class="file-row"><span class="muted">${esc(data.note)}</span></div>` : "");
                    } catch (err) {
                        out.innerHTML = `<div class="file-row"><span style="color:var(--red);">${esc(err.message)}</span></div>`;
                    }
                });
            }
        }
    }

    function renderQAFollowUps() {
        const feed = $("qa-feed");
        const history = appState.qa_history || [];
        if (!history.length) {
            const starters = [
                "Walk me through the main execution flow from entry point to output.",
                "What external systems, databases, or protocols does this codebase integrate with?",
                "Where are validation errors, retries, or failure modes handled?",
                "Which files should a new engineer read first on Day 1?"
            ];
            feed.innerHTML = `
                <div class="qa-empty">
                    <div>Ask any architecture, onboarding, or lifecycle question about <strong>${esc(appState.repo_name)}</strong>.</div>
                    <div class="starter-list">
                        ${starters.map((s) => `<button type="button" class="starter-chip" data-starter-q="${esc(s)}">${esc(s)}</button>`).join("")}
                    </div>
                </div>
            `;
            return;
        }

        feed.innerHTML = history.map((item) => {
            const confPct = Math.round((item.confidence || 0) * 100);
            const cits = (item.citations || []).map((c) => {
                const parsed = parseCitation(c);
                if (parsed) {
                    return `<button type="button" class="file-link" data-open-file="${esc(parsed.path)}" data-hl-start="${parsed.start}" data-hl-end="${parsed.end || parsed.start}">${esc(c)}</button>`;
                }
                return `<code>${esc(c)}</code>`;
            }).join("");

            return `
                <div class="qa-turn">
                    <div class="qa-user-bubble">${esc(item.question)}</div>
                    <div class="qa-assistant-card">
                        <div class="qa-meta-row">
                            <span>Codebase Investigator</span>
                            <span class="conf-pill">${confPct}% confidence</span>
                        </div>
                        <div class="md-body">${renderMarkdownSafe(item.answer_markdown)}</div>
                        ${cits ? `<div class="qa-citations"><span class="qa-citations-label">Citations:</span>${cits}</div>` : ""}
                    </div>
                </div>
            `;
        }).join("");
        feed.scrollTop = feed.scrollHeight;
    }

    function renderAll() {
        updateHeaderAndSidebar();
        renderMainCanvas();
        renderQAFollowUps();
    }

    /* Source Code Drawer */
    async function openCodeDrawer(filePath, hlStart = 1, hlEnd = null) {
        const startLine = Math.max(1, (hlStart || 1) - 15);
        const endLine = startLine + 199;
        drawerState = {
            path: filePath,
            start: startLine,
            end: endLine,
            total: 0,
            hlStart: hlStart || null,
            hlEnd: hlEnd || hlStart || null
        };
        $("code-drawer-backdrop").hidden = false;
        await fetchCodeWindow();
    }

    async function fetchCodeWindow() {
        $("code-drawer-title").textContent = drawerState.path;
        $("code-drawer-meta").textContent = "Loading...";
        $("code-drawer-body").innerHTML = '<div style="padding:18px;" class="muted">Reading file...</div>';
        try {
            const params = new URLSearchParams({
                path: drawerState.path,
                start: String(drawerState.start),
                end: String(drawerState.end)
            });
            const resp = await fetch(`/api/file?${params.toString()}`);
            const data = await resp.json();
            if (!resp.ok) throw new Error(data.detail || "Unable to read file");

            drawerState.start = data.start_line;
            drawerState.end = data.end_line;
            drawerState.total = data.total_lines;

            $("code-drawer-meta").textContent = `Lines ${data.start_line}–${data.end_line} of ${data.total_lines} (read-only · secrets masked)`;
            $("code-prev-btn").disabled = data.start_line <= 1;
            $("code-next-btn").disabled = !data.truncated;

            const htmlLines = data.lines.map((ln) => {
                const inHl = drawerState.hlStart !== null && ln.num >= drawerState.hlStart && ln.num <= (drawerState.hlEnd || drawerState.hlStart);
                return `<div class="code-line${inHl ? " hl" : ""}" data-line="${ln.num}"><span class="code-ln">${ln.num}</span><span class="code-txt">${esc(ln.text)}</span></div>`;
            }).join("");

            $("code-drawer-body").innerHTML = htmlLines || '<div style="padding:18px;" class="muted">(empty file)</div>';
            if (drawerState.hlStart) {
                const target = $("code-drawer-body").querySelector(`.code-line[data-line="${drawerState.hlStart}"]`);
                if (target) target.scrollIntoView({ block: "center" });
            }
        } catch (err) {
            $("code-drawer-meta").textContent = "Error";
            $("code-drawer-body").innerHTML = `<div style="padding:18px;color:var(--red);">${esc(err.message)}</div>`;
        }
    }

    /* Repo Switcher Modal */
    async function loadBrowsePath(dirPath) {
        $("repo-modal-error").textContent = "";
        $("browse-list").innerHTML = '<div class="file-row"><span class="muted">Loading folders...</span></div>';
        try {
            const qs = dirPath ? `?path=${encodeURIComponent(dirPath)}` : "";
            const resp = await fetch(`/api/browse${qs}`);
            const data = await resp.json();
            if (!resp.ok) throw new Error(data.detail || "Cannot list directory");
            currentBrowsePath = data.current_path;
            $("browse-current-path").textContent = data.current_path;
            $("browse-up-btn").disabled = !data.parent_path;
            $("browse-up-btn").dataset.parent = data.parent_path || "";

            if (!data.directories.length) {
                $("browse-list").innerHTML = '<div class="file-row"><span class="muted">No subdirectories here.</span></div>';
                return;
            }
            $("browse-list").innerHTML = data.directories.map((d) => `
                <div class="file-row">
                    <span class="file-row-name" data-browse-dir="${esc(d.path)}" style="flex:1;">
                        📁 ${esc(d.name)} ${d.is_repo ? '<span class="badge badge-repo" style="margin-left:6px;">REPO</span>' : ""}
                    </span>
                    <button class="btn btn-sm" type="button" data-select-repo="${esc(d.path)}">Open</button>
                </div>
            `).join("");
        } catch (err) {
            $("repo-modal-error").textContent = err.message;
            $("browse-list").innerHTML = "";
        }
    }

    async function switchRepository(repoPath) {
        $("repo-modal-error").textContent = "";
        try {
            const resp = await fetch("/api/repo", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ repo_path: repoPath })
            });
            const data = await resp.json();
            if (!resp.ok) throw new Error(data.detail || "Failed to switch repository");
            appState = data;
            currentFileDir = ".";
            activeTab = "overview";
            $("repo-modal").hidden = true;
            renderAll();
        } catch (err) {
            $("repo-modal-error").textContent = err.message;
        }
    }

    /* Ask Q&A */
    async function submitQuestion(qText) {
        const q = qText.trim();
        if (!q) return;
        $("qa-submit").disabled = true;
        $("qa-status").innerHTML = '<span class="spinner"></span> Investigating repository with read-only tools...';
        try {
            const resp = await fetch("/api/ask", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ question: q })
            });
            const data = await resp.json();
            if (!resp.ok) throw new Error(data.detail || "Question failed");
            appState.qa_history = appState.qa_history || [];
            appState.qa_history.push(data);
            $("qa-input").value = "";
            $("qa-status").textContent = "";
            renderQAFollowUps();
        } catch (err) {
            $("qa-status").textContent = "Error: " + err.message;
        } finally {
            $("qa-submit").disabled = false;
        }
    }

    /* Event Listeners */
    $("nav-list").addEventListener("click", (e) => {
        const btn = e.target.closest(".nav-item[data-tab]");
        if (!btn) return;
        activeTab = btn.getAttribute("data-tab");
        updateHeaderAndSidebar();
        renderMainCanvas();
    });

    document.addEventListener("click", async (e) => {
        const fileBtn = e.target.closest("[data-open-file]");
        if (fileBtn) {
            const fp = fileBtn.getAttribute("data-open-file");
            const s = parseInt(fileBtn.getAttribute("data-hl-start") || "1", 10);
            const en = parseInt(fileBtn.getAttribute("data-hl-end") || String(s), 10);
            openCodeDrawer(fp, s, en);
            return;
        }
        const browseEntry = e.target.closest("[data-browse-entry]");
        if (browseEntry) {
            const p = browseEntry.getAttribute("data-browse-entry");
            if (browseEntry.getAttribute("data-is-dir") === "1") {
                loadRepoDirectory(p);
            } else {
                openCodeDrawer(p, 1, null);
            }
            return;
        }
        const gotoBtn = e.target.closest("[data-goto-tab]");
        if (gotoBtn) {
            activeTab = gotoBtn.getAttribute("data-goto-tab");
            updateHeaderAndSidebar();
            renderMainCanvas();
            return;
        }
        const genAction = e.target.closest('[data-action="open-generate"]');
        if (genAction) {
            $("generate-status").textContent = "";
            $("generate-modal").hidden = false;
            $("focus-input").focus();
            return;
        }
        const riskBtn = e.target.closest("[data-risk-filter]");
        if (riskBtn) {
            riskFilter = riskBtn.getAttribute("data-risk-filter");
            renderMainCanvas();
            return;
        }
        const zoomBtn = e.target.closest("[data-zoom]");
        if (zoomBtn) {
            const [key, deltaStr] = zoomBtn.getAttribute("data-zoom").split(":");
            const delta = parseFloat(deltaStr);
            diagramZoom[key] = delta === 0 ? 1 : Math.min(2.4, Math.max(0.45, +(diagramZoom[key] + delta).toFixed(2)));
            const inner = $(`diagram-inner-${key}`);
            if (inner) inner.style.transform = `scale(${diagramZoom[key]})`;
            return;
        }
        const copyBtn = e.target.closest("[data-copy-mermaid]");
        if (copyBtn && appState.pack) {
            const key = copyBtn.getAttribute("data-copy-mermaid");
            const src = key === "arch" ? appState.pack.architecture_mermaid : appState.pack.data_flow_mermaid;
            try {
                await navigator.clipboard.writeText(src);
                const old = copyBtn.textContent;
                copyBtn.textContent = "Copied!";
                setTimeout(() => { copyBtn.textContent = old; }, 1400);
            } catch (_) {}
            return;
        }
        const starter = e.target.closest("[data-starter-q]");
        if (starter) {
            const q = starter.getAttribute("data-starter-q");
            $("qa-input").value = q;
            submitQuestion(q);
            return;
        }
        const browseDir = e.target.closest("[data-browse-dir]");
        if (browseDir) {
            loadBrowsePath(browseDir.getAttribute("data-browse-dir"));
            return;
        }
        const selectRepo = e.target.closest("[data-select-repo]");
        if (selectRepo) {
            switchRepository(selectRepo.getAttribute("data-select-repo"));
            return;
        }
    });

    $("open-repo-modal").addEventListener("click", () => {
        $("repo-path-input").value = appState.repo_root;
        $("repo-modal").hidden = false;
        loadBrowsePath(appState.repo_root);
    });
    $("close-repo-modal").addEventListener("click", () => { $("repo-modal").hidden = true; });
    $("repo-path-form").addEventListener("submit", (e) => {
        e.preventDefault();
        switchRepository($("repo-path-input").value.trim());
    });
    $("browse-up-btn").addEventListener("click", () => {
        const parent = $("browse-up-btn").dataset.parent;
        if (parent) loadBrowsePath(parent);
    });
    $("browse-select-current").addEventListener("click", () => {
        if (currentBrowsePath) switchRepository(currentBrowsePath);
    });

    $("open-generate-modal").addEventListener("click", () => {
        $("generate-status").textContent = "";
        $("generate-modal").hidden = false;
        $("focus-input").focus();
    });
    $("close-generate-modal").addEventListener("click", () => { $("generate-modal").hidden = true; });
    $("cancel-generate-btn").addEventListener("click", () => { $("generate-modal").hidden = true; });

    $("generate-form").addEventListener("submit", async (e) => {
        e.preventDefault();
        const btn = $("confirm-generate-btn");
        const statusEl = $("generate-status");
        const focus = $("focus-input").value.trim();
        btn.disabled = true;
        const started = Date.now();
        const timer = setInterval(() => {
            const secs = ((Date.now() - started) / 1000).toFixed(0);
            statusEl.innerHTML = `<span class="spinner"></span> Investigating repository &amp; synthesizing onboarding pack... (${secs}s)`;
        }, 500);
        statusEl.innerHTML = '<span class="spinner"></span> Investigating repository &amp; synthesizing onboarding pack...';
        try {
            const resp = await fetch("/api/generate", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ focus_topic: focus || null })
            });
            const data = await resp.json();
            if (!resp.ok) throw new Error(data.detail || "Generation failed");
            appState.pack = data;
            $("generate-modal").hidden = true;
            activeTab = "overview";
            renderAll();
        } catch (err) {
            statusEl.innerHTML = `<span style="color:var(--red);">Error: ${esc(err.message)}</span>`;
        } finally {
            clearInterval(timer);
            btn.disabled = false;
        }
    });

    $("export-md-btn").addEventListener("click", () => { window.location.href = "/api/export/markdown"; });
    $("export-html-btn").addEventListener("click", () => { window.location.href = "/api/export/html"; });

    $("toggle-qa-btn").addEventListener("click", () => {
        $("workspace").classList.toggle("qa-collapsed");
    });

    $("theme-toggle").addEventListener("click", () => {
        const root = document.documentElement;
        const cur = root.getAttribute("data-theme");
        const next = cur === "dark" ? "light" : (cur === "light" ? "dark" : (isDarkMode() ? "light" : "dark"));
        root.setAttribute("data-theme", next);
        if (activeTab === "diagrams") renderMermaidDiagrams();
    });

    $("qa-form").addEventListener("submit", (e) => {
        e.preventDefault();
        submitQuestion($("qa-input").value);
    });
    $("qa-input").addEventListener("keydown", (e) => {
        if (e.key === "Enter" && !e.shiftKey) {
            e.preventDefault();
            submitQuestion($("qa-input").value);
        }
    });
    $("qa-clear-btn").addEventListener("click", async () => {
        await fetch("/api/qa/clear", { method: "POST" });
        appState.qa_history = [];
        renderQAFollowUps();
    });

    $("close-code-drawer").addEventListener("click", () => { $("code-drawer-backdrop").hidden = true; });
    $("code-drawer-backdrop").addEventListener("click", (e) => {
        if (e.target === $("code-drawer-backdrop")) $("code-drawer-backdrop").hidden = true;
    });
    $("code-prev-btn").addEventListener("click", () => {
        drawerState.start = Math.max(1, drawerState.start - 200);
        drawerState.end = drawerState.start + 199;
        fetchCodeWindow();
    });
    $("code-next-btn").addEventListener("click", () => {
        drawerState.start = drawerState.end + 1;
        drawerState.end = drawerState.start + 199;
        fetchCodeWindow();
    });

    document.addEventListener("keydown", (e) => {
        if (e.key === "Escape") {
            $("repo-modal").hidden = true;
            $("generate-modal").hidden = true;
            $("code-drawer-backdrop").hidden = true;
        }
    });

    renderAll();
})();
</script>
</body>
</html>
"""


def render_workspace_ui(
    initial_state: dict[str, Any],
    *,
    static_map: StaticRepoMap | None = None,
    pack: OnboardingPack | None = None,
) -> str:
    """Render the full interactive visual Codebase Explainer workspace."""
    esc = html.escape
    repo_name = esc(str(initial_state.get("repo_name", "Repository")))
    provider = esc(str(initial_state.get("provider", "openai")))
    model = esc(str(initial_state.get("model", "")))
    initial_json = _safe_json_for_script(initial_state)
    ssr_summary = _render_ssr_summary(static_map, pack)

    return (
        _UI_TEMPLATE.replace("__REPO_NAME__", repo_name)
        .replace("__PROVIDER__", provider)
        .replace("__MODEL__", model)
        .replace("__INITIAL_JSON__", initial_json)
        .replace("__SSR_SUMMARY__", ssr_summary)
        .replace("__MERMAID_CDN_URL__", MERMAID_CDN_URL)
    )

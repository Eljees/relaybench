"""Self-contained HTML, Markdown, and terminal before/after RelayBench comparison reports."""

from __future__ import annotations

import html
import json
from collections.abc import Mapping
from importlib import resources
from pathlib import Path
from typing import Any


def load_run_source(source: str | Path) -> tuple[dict[str, Any], str]:
    """Load an evaluation JSON artifact from a path or bundled `demo:base` / `demo:candidate`."""
    raw = str(source)
    if raw.startswith("demo:"):
        key = raw.split(":", 1)[1].strip()
        filename = {"base": "base.json", "candidate": "candidate.json"}.get(key)
        if not filename:
            raise FileNotFoundError(f"Unknown demo run: {raw!r}. Try demo:base or demo:candidate.")
        data_file = resources.files("tbench_relay").joinpath("data", filename)
        return json.loads(data_file.read_text(encoding="utf-8")), raw
    p = Path(source)
    return json.loads(p.read_text(encoding="utf-8")), str(p)


def load_demo_handoff() -> str:
    return resources.files("tbench_relay").joinpath("data", "HANDOFF.md").read_text(encoding="utf-8")


def build_comparison(candidate: Mapping[str, Any], baseline: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Build structured task-by-task delta comparison between candidate and optional baseline."""
    base_tasks = {str(t["slug"]): t for t in (baseline.get("tasks") or [])} if baseline else {}
    rows: list[dict[str, Any]] = []
    for task in candidate.get("tasks") or []:
        slug = str(task["slug"])
        b = base_tasks.get(slug)
        c_mean = float(task.get("mean_partial_credit", 0.0))
        b_mean = float(b.get("mean_partial_credit", 0.0)) if b else None
        c_pass = float(task.get("pass_at_1_rate", 0.0))
        b_pass = float(b.get("pass_at_1_rate", 0.0)) if b else None
        rows.append(
            {
                "slug": slug,
                "domain": task.get("domain", ""),
                "candidate_mean_score": c_mean,
                "baseline_mean_score": b_mean,
                "delta_mean_pp": round((c_mean - b_mean) * 100.0, 2) if b_mean is not None else None,
                "candidate_pass_rate": c_pass,
                "baseline_pass_rate": b_pass,
                "delta_pass_pp": round((c_pass - b_pass) * 100.0, 2) if b_pass is not None else None,
                "candidate_cost_usd": float(task.get("mean_cost_usd", 0.0)),
                "baseline_cost_usd": float(b.get("mean_cost_usd", 0.0)) if b else None,
            }
        )
    return {
        "candidate_run_id": candidate.get("run_id"),
        "baseline_run_id": baseline.get("run_id") if baseline else None,
        "candidate_execution": candidate.get("execution") or {},
        "baseline_execution": baseline.get("execution") if baseline else None,
        "candidate_overall": candidate.get("overall") or {},
        "baseline_overall": baseline.get("overall") if baseline else None,
        "rows": rows,
    }


def render_comparison_markdown(comp: Mapping[str, Any]) -> str:
    ce = comp.get("candidate_execution") or {}
    co = comp.get("candidate_overall") or {}
    bo = comp.get("baseline_overall") or {}
    lines = [
        "# Tbench RelayBench Evaluation Report",
        "",
        f"- **Candidate run:** `{comp.get('candidate_run_id')}` (`provenance={ce.get('provenance')}`, `coverage={ce.get('coverage')}`, `driver={ce.get('driver_actual')}`)",
    ]
    if comp.get("baseline_run_id"):
        lines.append(f"- **Baseline run:** `{comp.get('baseline_run_id')}`")
    lines.extend(
        [
            f"- **Overall Mean Partial Credit:** `{float(co.get('mean_partial_credit', 0.0)) * 100:.1f}%`"
            + (
                f" (baseline `{float(bo.get('mean_partial_credit', 0.0)) * 100:.1f}%`, delta `{(float(co.get('mean_partial_credit', 0.0)) - float(bo.get('mean_partial_credit', 0.0))) * 100:+.1f}pp`)"
                if bo
                else ""
            ),
            f"- **Overall Pass@1 Rate:** `{float(co.get('pass_at_1_rate', 0.0)) * 100:.1f}%`",
            "",
            "| Suite | Baseline Score | Candidate Score | Delta | Candidate Pass@1 | Mean Cost |",
            "|---|---:|---:|---:|---:|---:|",
        ]
    )
    for r in comp.get("rows") or []:
        b_str = f"{r['baseline_mean_score'] * 100:.1f}%" if r["baseline_mean_score"] is not None else "-"
        d_str = f"{r['delta_mean_pp']:+.1f}pp" if r["delta_mean_pp"] is not None else "-"
        lines.append(
            f"| `{r['slug']}` | {b_str} | {r['candidate_mean_score'] * 100:.1f}% | {d_str} | "
            f"{r['candidate_pass_rate'] * 100:.1f}% | ${r['candidate_cost_usd']:.4f} |"
        )
    return "\n".join(lines) + "\n"


def render_comparison_html(comp: Mapping[str, Any]) -> str:
    """Render a zero-dependency self-contained dark-mode HTML comparison report."""
    ce = comp.get("candidate_execution") or {}
    co = comp.get("candidate_overall") or {}
    bo = comp.get("baseline_overall") or {}
    esc = html.escape
    rows_html: list[str] = []
    for r in comp.get("rows") or []:
        b_str = f"{r['baseline_mean_score'] * 100:.1f}%" if r["baseline_mean_score"] is not None else "-"
        d_val = r["delta_mean_pp"]
        d_cls = "pos" if (d_val is not None and d_val > 0) else ("neg" if (d_val is not None and d_val < 0) else "neu")
        d_str = f"{d_val:+.1f}pp" if d_val is not None else "-"
        rows_html.append(
            "<tr>"
            f"<td><code>{esc(str(r['slug']))}</code></td>"
            f"<td>{b_str}</td>"
            f"<td><strong>{r['candidate_mean_score'] * 100:.1f}%</strong></td>"
            f"<td class='{d_cls}'>{d_str}</td>"
            f"<td>{r['candidate_pass_rate'] * 100:.1f}%</td>"
            f"<td>${r['candidate_cost_usd']:.4f}</td>"
            "</tr>"
        )

    c_pct = float(co.get("mean_partial_credit", 0.0)) * 100.0
    b_pct = float(bo.get("mean_partial_credit", 0.0)) * 100.0 if bo else None
    delta_badge = f"{c_pct - b_pct:+.1f}pp vs baseline" if b_pct is not None else "Single run"
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>RelayBench Report - {esc(str(comp.get('candidate_run_id') or 'run'))}</title>
<style>
  :root {{ --bg:#0b0f17; --card:#121826; --border:#232c3d; --fg:#e5e7eb; --muted:#9ca3af; --pos:#22c55e; --neg:#ef4444; --acc:#60a5fa; }}
  body {{ margin:0; padding:32px; font-family:ui-sans-serif,system-ui,-apple-system,Segoe UI,Roboto,sans-serif; background:var(--bg); color:var(--fg); }}
  .wrap {{ max-width:960px; margin:0 auto; }}
  h1 {{ margin:0 0 8px; font-size:24px; letter-spacing:-0.02em; }}
  .sub {{ color:var(--muted); font-size:14px; margin-bottom:24px; }}
  .cards {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(200px,1fr)); gap:12px; margin-bottom:24px; }}
  .card {{ background:var(--card); border:1px solid var(--border); border-radius:10px; padding:16px; }}
  .label {{ font-size:12px; color:var(--muted); text-transform:uppercase; letter-spacing:0.06em; }}
  .val {{ font-size:26px; font-weight:700; margin-top:6px; }}
  table {{ width:100%; border-collapse:collapse; background:var(--card); border:1px solid var(--border); border-radius:10px; overflow:hidden; }}
  th, td {{ text-align:left; padding:12px 14px; border-bottom:1px solid var(--border); font-size:14px; }}
  th {{ color:var(--muted); font-weight:600; font-size:12px; text-transform:uppercase; }}
  code {{ font-family:ui-monospace,SFMono-Regular,Menlo,monospace; font-size:13px; color:var(--acc); }}
  .pos {{ color:var(--pos); font-weight:600; }}
  .neg {{ color:var(--neg); font-weight:600; }}
  .neu {{ color:var(--muted); }}
</style>
</head>
<body>
<div class="wrap">
  <h1>Tbench RelayBench Diff Report</h1>
  <div class="sub">
    Candidate <code>{esc(str(comp.get('candidate_run_id')))}</code> ·
    Provenance <code>{esc(str(ce.get('provenance')))}</code> ·
    Coverage <code>{esc(str(ce.get('coverage')))}</code> ·
    Leaderboard Eligible <code>{esc(str(ce.get('leaderboard_eligible')))}</code>
  </div>
  <div class="cards">
    <div class="card"><div class="label">Mean Partial Credit</div><div class="val">{c_pct:.1f}%</div></div>
    <div class="card"><div class="label">Comparison</div><div class="val">{esc(delta_badge)}</div></div>
    <div class="card"><div class="label">Pass@1 Rate</div><div class="val">{float(co.get('pass_at_1_rate', 0.0)) * 100:.1f}%</div></div>
    <div class="card"><div class="label">Executed Trials</div><div class="val">{esc(str(ce.get('trials_executed', 0)))} / {esc(str(ce.get('trials_expected', 0)))}</div></div>
  </div>
  <table>
    <thead><tr><th>Suite</th><th>Baseline</th><th>Candidate</th><th>Delta</th><th>Pass@1</th><th>Mean Cost</th></tr></thead>
    <tbody>{''.join(rows_html)}</tbody>
  </table>
</div>
</body>
</html>
"""

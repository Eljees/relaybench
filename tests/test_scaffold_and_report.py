"""Tests for `new-task` scaffolding wizard and HTML/Markdown diff report generation."""

from __future__ import annotations

from pathlib import Path

from tbench_relay.report import (
    build_comparison,
    load_run_source,
    render_comparison_html,
    render_comparison_markdown,
)
from tbench_relay.scaffold import scaffold_new_task
from tbench_relay.verify import verify_suites


def test_scaffolded_task_immediately_passes_full_nine_phase_verification(tmp_path: Path) -> None:
    task_dir = scaffold_new_task("demo-billing-relay", out_root=tmp_path, stages=3)
    assert (task_dir / "task.toml").is_file()
    report = verify_suites([str(task_dir)], static_only=False, sandbox="local")
    assert report["all_passed"] is True, f"Scaffolded task failed verify: {report}"


def test_demo_comparison_renders_markdown_and_self_contained_html() -> None:
    base, _ = load_run_source("demo:base")
    cand, _ = load_run_source("demo:candidate")
    comp = build_comparison(cand, base)
    assert len(comp["rows"]) == 3
    md = render_comparison_markdown(comp)
    assert "ledger-settlement-relay" in md
    assert "+33.3pp" in md
    html_out = render_comparison_html(comp)
    assert "<!doctype html>" in html_out.lower()
    assert "Tbench RelayBench Diff Report" in html_out

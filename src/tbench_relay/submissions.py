"""Deterministic RelayBench leaderboard submission pack builder and integrity verifier."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from . import RELAY_SCORER_VERSION, RELAY_SPEC_VERSION, RELAY_VERIFIER_VERSION
from .report import load_run_source

SUBMISSION_SCHEMA_VERSION = "relaybench.submission.v1"
_SLUG_RE = re.compile(r"[^a-z0-9]+")

_LEAK_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("openrouter_gen_id", re.compile(r"\bgen-[A-Za-z0-9_-]{8,}\b")),
    ("openai_api_key", re.compile(r"\bsk-(?:proj-|or-v1-)?[A-Za-z0-9_-]{16,}\b")),
    ("github_token", re.compile(r"\b(?:ghp|gho|ghu|ghs|github_pat)_[A-Za-z0-9_]{16,}\b")),
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("private_key_header", re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")),
    ("windows_user_path", re.compile(r"[A-Za-z]:\\Users\\[^\\\s\"']+")),
)

_FORBIDDEN_KEYS: frozenset[str] = frozenset(
    {
        "generation_id",
        "generation_ids",
        "sample_generation_ids",
        "provider_billing_id",
        "api_key",
        "authorization",
    }
)


def _slugify(text: str) -> str:
    cleaned = _SLUG_RE.sub("-", (text or "").strip().lower()).strip("-")
    return cleaned or "submission"


def _find_forbidden_keys(obj: Any, prefix: str = "") -> list[str]:
    hits: list[str] = []
    if isinstance(obj, Mapping):
        for k, v in obj.items():
            key_str = str(k)
            path = f"{prefix}.{key_str}" if prefix else key_str
            if key_str.lower() in _FORBIDDEN_KEYS:
                hits.append(path)
            hits.extend(_find_forbidden_keys(v, path))
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            hits.extend(_find_forbidden_keys(item, f"{prefix}[{idx}]"))
    return hits


def _assert_clean_public_payload(payload: Any) -> None:
    forbidden = _find_forbidden_keys(payload)
    if forbidden:
        raise ValueError(f"Submission contains forbidden private/billing keys: {forbidden}")
    serialized = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    hits = [name for name, pat in _LEAK_PATTERNS if pat.search(serialized)]
    if hits:
        raise ValueError(f"Submission failed public leak check: {hits}")


def _extract_task_summaries(report: Mapping[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    raw_tasks = report.get("tasks")
    if not isinstance(raw_tasks, list) or not raw_tasks:
        raise ValueError("Evaluation artifact must contain a non-empty `tasks` list.")

    summaries: list[dict[str, Any]] = []
    all_scores: list[float] = []
    all_passes: list[bool] = []
    all_costs: list[float] = []
    all_identities_ok = True

    for idx, t in enumerate(raw_tasks):
        if not isinstance(t, Mapping):
            raise ValueError(f"Task entry at index {idx} must be a JSON object.")
        slug = str(t.get("slug") or "").strip()
        if not slug:
            raise ValueError(f"Task entry at index {idx} is missing `slug`.")
        trials = t.get("trials")
        if not isinstance(trials, list) or not trials:
            raise ValueError(f"Task `{slug}` must contain a non-empty `trials` list.")

        t_scores: list[float] = []
        t_passes: list[bool] = []
        t_costs: list[float] = []
        for tr_idx, tr in enumerate(trials):
            if not isinstance(tr, Mapping):
                raise ValueError(f"Task `{slug}` trial {tr_idx} must be a JSON object.")
            score = float(tr.get("final_score", 0.0))
            if not (0.0 <= score <= 1.0):
                raise ValueError(f"Task `{slug}` trial {tr_idx} has out-of-range final_score: {score}")
            passed = tr.get("passed")
            if not isinstance(passed, bool):
                raise ValueError(f"Task `{slug}` trial {tr_idx} must have strict boolean `passed`.")
            cost = float(tr.get("cost_usd", 0.0))
            if cost < 0.0:
                raise ValueError(f"Task `{slug}` trial {tr_idx} has negative cost_usd: {cost}")
            for leg in tr.get("legs") or []:
                if isinstance(leg, Mapping):
                    ident = leg.get("identity")
                    if isinstance(ident, Mapping) and ident.get("identity_verified") is False:
                        all_identities_ok = False
            t_scores.append(score)
            t_passes.append(passed)
            t_costs.append(cost)

        all_scores.extend(t_scores)
        all_passes.extend(t_passes)
        all_costs.extend(t_costs)
        summaries.append(
            {
                "slug": slug,
                "domain": str(t.get("domain") or ""),
                "n_trials": len(trials),
                "mean_partial_credit": round(sum(t_scores) / len(t_scores), 4),
                "pass_at_1_rate": round(sum(1 for p in t_passes if p) / len(t_passes), 4),
                "mean_cost_usd": round(sum(t_costs) / len(t_costs), 6),
            }
        )

    total_trials = len(all_scores)
    metrics = {
        "total_suites": len(summaries),
        "suites_covered": sorted(s["slug"] for s in summaries),
        "total_trials": total_trials,
        "passes": sum(1 for p in all_passes if p),
        "mean_partial_credit": round(sum(all_scores) / total_trials, 4),
        "pass_at_1_rate": round(sum(1 for p in all_passes if p) / total_trials, 4),
        "mean_cost_usd": round(sum(all_costs) / total_trials, 6),
        "all_identities_verified": all_identities_ok,
    }
    return summaries, metrics


def _compute_submission_sha256(pack: Mapping[str, Any]) -> str:
    seal_obj = {
        "schema_version": pack.get("schema_version"),
        "spec_version": pack.get("spec_version"),
        "verifier_version": pack.get("verifier_version"),
        "scorer_version": pack.get("scorer_version"),
        "submission_id": pack.get("submission_id"),
        "org": pack.get("org"),
        "target": pack.get("target"),
        "weight_class": pack.get("weight_class"),
        "repo_url": pack.get("repo_url"),
        "source_run_id": pack.get("source_run_id"),
        "provenance": pack.get("provenance"),
        "source_leaderboard_eligible": pack.get("source_leaderboard_eligible"),
        "maintainer_verified": pack.get("maintainer_verified"),
        "execution": pack.get("execution"),
        "metrics": pack.get("metrics"),
        "tasks": pack.get("tasks"),
    }
    canonical = json.dumps(seal_obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def build_submission_pack(
    *,
    org: str,
    target: str,
    input_source: str,
    weight_class: str = "hybrid",
    repo_url: str = "",
    notes: str = "",
) -> dict[str, Any]:
    """Build a SHA-256 sealed RelayBench leaderboard submission bundle from an eval JSON artifact."""
    org_clean = (org or "").strip()
    target_clean = (target or "").strip()
    if not org_clean:
        raise ValueError("`--org` is required and must be non-empty.")
    if not target_clean:
        raise ValueError("`--target` is required and must be non-empty.")
    if weight_class not in {"closed_api", "open_weights", "hybrid"}:
        raise ValueError("`--weight-class` must be one of: closed_api, open_weights, hybrid.")

    report, label = load_run_source(input_source)
    if not isinstance(report, Mapping):
        raise ValueError("Evaluation artifact must be a JSON object.")

    execution = report.get("execution")
    if not isinstance(execution, Mapping):
        raise ValueError("Evaluation artifact is missing `execution` provenance object.")

    task_summaries, metrics = _extract_task_summaries(report)
    is_demo = input_source.startswith("demo:")
    provenance = "demo_fixture" if is_demo else str(execution.get("provenance") or "unverified_local")
    source_eligible = False if is_demo else bool(execution.get("leaderboard_eligible", False))
    submission_id = f"{_slugify(org_clean)}-{_slugify(target_clean)}"

    pack: dict[str, Any] = {
        "schema_version": SUBMISSION_SCHEMA_VERSION,
        "spec_version": str(report.get("spec_version") or RELAY_SPEC_VERSION),
        "verifier_version": str(report.get("verifier_version") or RELAY_VERIFIER_VERSION),
        "scorer_version": RELAY_SCORER_VERSION,
        "submission_id": submission_id,
        "submitted_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "org": org_clean,
        "target": target_clean,
        "weight_class": weight_class,
        "repo_url": (repo_url or "").strip(),
        "notes": (notes or "").strip()[:500],
        "source_label": label if is_demo else Path(input_source).name,
        "source_run_id": str(report.get("run_id") or "unknown"),
        "provenance": provenance,
        "source_leaderboard_eligible": source_eligible,
        "maintainer_verified": False,
        "execution": dict(execution),
        "metrics": metrics,
        "tasks": task_summaries,
        "raw_tasks": report.get("tasks"),
    }

    _assert_clean_public_payload(pack)
    pack["submission_sha256"] = _compute_submission_sha256(pack)
    return pack


def verify_submission_pack(pack: Mapping[str, Any]) -> dict[str, Any]:
    """Verify schema, leak hygiene, task metric recomputation, and SHA-256 integrity."""
    errors: list[str] = []

    if not isinstance(pack, Mapping):
        return {"valid": False, "errors": ["Submission payload must be a JSON object."], "summary": {}}

    if pack.get("schema_version") != SUBMISSION_SCHEMA_VERSION:
        errors.append(
            f"Unsupported schema_version: {pack.get('schema_version')!r} (expected {SUBMISSION_SCHEMA_VERSION!r})."
        )

    for req_field in ("submission_id", "org", "target", "weight_class", "provenance", "submission_sha256"):
        val = pack.get(req_field)
        if not isinstance(val, str) or not val.strip():
            errors.append(f"Missing or empty required string field `{req_field}`.")

    if pack.get("weight_class") not in {"closed_api", "open_weights", "hybrid"}:
        errors.append(f"Invalid weight_class: {pack.get('weight_class')!r}.")

    try:
        _assert_clean_public_payload(pack)
    except ValueError as exc:
        errors.append(str(exc))

    recomputed_metrics: dict[str, Any] = {}
    try:
        raw_tasks = pack.get("raw_tasks")
        recomputed_tasks, recomputed_metrics = _extract_task_summaries({"tasks": raw_tasks})
        if pack.get("tasks") != recomputed_tasks:
            errors.append("Reported `tasks` summaries do not match recomputed values from `raw_tasks`.")
        if pack.get("metrics") != recomputed_metrics:
            errors.append("Reported `metrics` do not match recomputed values from `raw_tasks`.")
    except ValueError as exc:
        errors.append(str(exc))

    expected_sha = _compute_submission_sha256(pack)
    actual_sha = str(pack.get("submission_sha256") or "")
    if actual_sha != expected_sha:
        errors.append(f"SHA-256 mismatch: expected {expected_sha}, got {actual_sha or '<missing>'}.")

    ex = pack.get("execution") if isinstance(pack.get("execution"), Mapping) else {}
    summary = {
        "submission_id": pack.get("submission_id", ""),
        "org": pack.get("org", ""),
        "target": pack.get("target", ""),
        "weight_class": pack.get("weight_class", ""),
        "provenance": pack.get("provenance", ""),
        "coverage": ex.get("coverage", "-"),
        "driver_actual": ex.get("driver_actual", "-"),
        "total_suites": recomputed_metrics.get("total_suites", 0),
        "total_trials": recomputed_metrics.get("total_trials", 0),
        "mean_partial_credit": recomputed_metrics.get("mean_partial_credit", 0.0),
        "pass_at_1_rate": recomputed_metrics.get("pass_at_1_rate", 0.0),
        "mean_cost_usd": recomputed_metrics.get("mean_cost_usd", 0.0),
        "all_identities_verified": recomputed_metrics.get("all_identities_verified", False),
        "submission_sha256": actual_sha,
    }
    return {"valid": len(errors) == 0, "errors": errors, "summary": summary}


def verify_submission_file(path: Path) -> dict[str, Any]:
    """Load and verify a submission JSON file on disk."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    result = verify_submission_pack(raw)
    result["path"] = str(path)
    return result


def render_submission_markdown(verification: Mapping[str, Any]) -> str:
    """Render a compact Markdown verification table for GitHub PR comments."""
    s = verification.get("summary") or {}
    status = "VALID" if verification.get("valid") else "INVALID"
    lines = [
        f"### RelayBench Submission Verification: `{status}`",
        "",
        "| Field | Value |",
        "| --- | --- |",
        f"| Submission | `{s.get('submission_id', '-')}` ({s.get('org', '-')} / {s.get('target', '-')}) |",
        f"| Weight Class / Driver | `{s.get('weight_class', '-')}` / `{s.get('driver_actual', '-')}` |",
        f"| Provenance / Coverage | `{s.get('provenance', '-')}` / `{s.get('coverage', '-')}` |",
        f"| Suites / Trials | {s.get('total_suites', 0)} suites ({s.get('total_trials', 0)} trials) |",
        f"| Mean Partial Credit | **{float(s.get('mean_partial_credit', 0.0)) * 100:.1f}%** |",
        f"| Pass@1 Rate | **{float(s.get('pass_at_1_rate', 0.0)) * 100:.1f}%** |",
        f"| Mean Cost / Trial | `${float(s.get('mean_cost_usd', 0.0)):.4f}` |",
        f"| Identities Verified | `{s.get('all_identities_verified', False)}` |",
        f"| SHA-256 | `{str(s.get('submission_sha256', ''))[:16]}...` |",
    ]
    if verification.get("errors"):
        lines.append("")
        lines.append("Errors:")
        for err in verification["errors"]:
            lines.append(f"- {err}")
    return "\n".join(lines) + "\n"

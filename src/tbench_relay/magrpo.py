"""True newline-delimited JSONL MAGRPO trajectory & group-relative advantage exporter.

Fixes the historical monorepo defect where `.jsonl` exports wrote a single pretty-printed
JSON object with alternating synthetic oracle/partial policies. Exports one JSON record per
line computed directly from executed evaluation trials.
"""

from __future__ import annotations

import json
import math
from collections.abc import Mapping
from pathlib import Path
from typing import Any


def _compute_reward_vector(trial: Mapping[str, Any], *, max_cost_usd: float = 1.0) -> dict[str, float]:
    legs = list(trial.get("legs") or [])
    final_score = float(trial.get("final_score", 0.0))
    mean_leg = (sum(float(lg.get("score", 0.0)) for lg in legs) / len(legs)) if legs else final_score
    mean_handoff = (
        sum(float(lg.get("handoff_doc_score", 0.0)) / 100.0 for lg in legs) / len(legs)
        if legs
        else 0.0
    )
    no_regression = 1.0
    for prev, curr in zip(legs, legs[1:]):
        if float(curr.get("score", 0.0)) + 1e-6 < float(prev.get("score", 0.0)) * 0.5:
            no_regression = 0.0
    cost = float(trial.get("cost_usd", 0.0))
    budget_eff = max(0.0, min(1.0, 1.0 - (cost / max(max_cost_usd, 1e-6))))
    identities_ok = 1.0 if all(bool((lg.get("identity") or {}).get("identity_verified", False)) for lg in legs) else 0.0

    return {
        "stage_pass": round(mean_leg, 4),
        "final_chain_pass": round(final_score, 4),
        "handoff_doc_quality": round(mean_handoff, 4),
        "no_regression": no_regression,
        "budget_efficiency": round(budget_eff, 4),
        "identity_verified": identities_ok,
        "all_pass_binary": 1.0 if final_score >= 1.0 - 1e-9 else 0.0,
    }


def _scalar_reward(vec: Mapping[str, float]) -> float:
    return round(
        0.45 * vec["final_chain_pass"]
        + 0.25 * vec["stage_pass"]
        + 0.15 * vec["handoff_doc_quality"]
        + 0.10 * vec["no_regression"]
        + 0.05 * vec["budget_efficiency"],
        6,
    )


def export_magrpo_jsonl(
    eval_report: Mapping[str, Any],
    out_path: Path,
    *,
    max_cost_usd: float = 1.0,
) -> dict[str, Any]:
    """Export one newline-delimited JSON rollout record per trial with group-relative advantage."""
    records: list[dict[str, Any]] = []
    run_id = str(eval_report.get("run_id") or "unknown")
    execution = eval_report.get("execution") or {}

    for task in eval_report.get("tasks") or []:
        slug = str(task.get("slug") or "unknown")
        trials = list(task.get("trials") or [])
        if not trials:
            continue

        vectors = [_compute_reward_vector(t, max_cost_usd=max_cost_usd) for t in trials]
        scalars = [_scalar_reward(v) for v in vectors]
        mean_r = sum(scalars) / len(scalars)
        var_r = sum((r - mean_r) ** 2 for r in scalars) / len(scalars)
        std_r = math.sqrt(var_r)

        for idx, (trial, rvec, rscalar) in enumerate(zip(trials, vectors, scalars)):
            advantage = round((rscalar - mean_r) / std_r, 6) if std_r > 1e-9 else 0.0
            records.append(
                {
                    "schema": "relay-magrpo-jsonl/0.2",
                    "run_id": run_id,
                    "group_id": f"{run_id}:{slug}",
                    "task_slug": slug,
                    "trial_index": int(trial.get("trial_index", idx)),
                    "group_size": len(trials),
                    "driver": execution.get("driver_actual", "unknown"),
                    "provenance": execution.get("provenance", "unverified_local"),
                    "reward_scalar": rscalar,
                    "group_mean_reward": round(mean_r, 6),
                    "group_std_reward": round(std_r, 6),
                    "group_relative_advantage": advantage,
                    "reward_vector": rvec,
                    "legs": trial.get("legs") or [],
                }
            )

    if not records:
        raise ValueError("Evaluation report contains zero trial trajectories to export.")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8", newline="\n") as fh:
        for rec in records:
            fh.write(json.dumps(rec, separators=(",", ":"), ensure_ascii=False) + "\n")

    return {
        "out_path": str(out_path),
        "records_written": len(records),
        "groups": len({r["group_id"] for r in records}),
    }

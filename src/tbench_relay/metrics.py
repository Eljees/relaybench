"""Single-source-of-truth RelayBench reliability, partial-credit, and multi-trial aggregation metrics.

Resolves the historical discrepancy between continuous score averaging and binary
all-trials-pass reliability by reporting both explicitly alongside exact Wilson CIs.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any


def wilson_95(successes: int, trials: int) -> dict[str, Any]:
    """Exact 95% Wilson score confidence interval."""
    if trials <= 0:
        return {"successes": 0, "trials": 0, "rate": 0.0, "lower": 0.0, "upper": 0.0}
    z = 1.959963984540054
    k = max(0, min(successes, trials))
    n = float(trials)
    p = k / n
    z2 = z * z
    denom = 1.0 + z2 / n
    center = (p + z2 / (2.0 * n)) / denom
    margin = (z / denom) * math.sqrt((p * (1.0 - p) / n) + (z2 / (4.0 * n * n)))
    return {
        "successes": k,
        "trials": trials,
        "rate": round(p, 4),
        "lower": round(max(0.0, center - margin), 4),
        "upper": round(min(1.0, center + margin), 4),
    }


def compute_relay_metrics(
    trial_scores: Sequence[float],
    *,
    k: int | None = None,
    pass_threshold: float = 1.0 - 1e-9,
    trial_passed_flags: Sequence[bool] | None = None,
) -> dict[str, Any]:
    """Compute unified single-contract Relay^k and partial-credit metrics for one task's trials.

    All scores are expected in ``[0.0, 1.0]``.
    - ``mean_partial_credit``: arithmetic mean of continuous trial scores in ``[0, 1]``.
    - ``pass_at_1_rate``: fraction of trials meeting ``score >= pass_threshold`` (and explicit ``passed`` flag if given).
    - ``combinatorial_pass_pow_k``: unbiased tau-bench estimator ``C(c, k) / C(n, k)``
      (exact probability that ``k`` sampled trials without replacement all pass).
    - ``empirical_p_pow_k``: plug-in ``(c / n) ** k`` estimator.
    - ``all_trials_passed``: True iff every executed trial met ``pass_threshold`` and passed cleanly.
    """
    if not trial_scores:
        raise ValueError("Require at least one trial score.")
    clamped = [max(0.0, min(1.0, float(s))) for s in trial_scores]
    n = len(clamped)
    if trial_passed_flags is not None and len(trial_passed_flags) != n:
        raise ValueError("trial_passed_flags must have the same length as trial_scores.")
    eff_k = n if k is None else int(k)
    if eff_k < 1:
        raise ValueError("k must be >= 1.")

    if trial_passed_flags is None:
        passes = sum(1 for s in clamped if s >= pass_threshold)
    else:
        passes = sum(1 for s, ok in zip(clamped, trial_passed_flags) if bool(ok) and s >= pass_threshold)
    pass_rate = passes / float(n)
    mean_partial = sum(clamped) / float(n)

    if n >= eff_k:
        comb_pass_k = math.comb(passes, eff_k) / float(math.comb(n, eff_k)) if passes >= eff_k else 0.0
    else:
        comb_pass_k = None

    emp_p_k = pass_rate ** eff_k
    return {
        "n_trials": n,
        "k": eff_k,
        "passes": passes,
        "mean_partial_credit": round(mean_partial, 4),
        "pass_at_1_rate": round(pass_rate, 4),
        "combinatorial_pass_pow_k": round(comb_pass_k, 4) if comb_pass_k is not None else None,
        "empirical_p_pow_k": round(emp_p_k, 4),
        "all_trials_passed": passes == n,
        "wilson_95": wilson_95(passes, n),
    }


def aggregate_task_trials(trials: Sequence[Mapping[str, Any]], *, k: int | None = None) -> dict[str, Any]:
    """Aggregate all trials explicitly - never borrowing trial-0 cost, duration, or leg metrics."""
    if not trials:
        raise ValueError("Cannot aggregate empty trial list.")

    scores = [float(t.get("final_score", 0.0)) for t in trials]
    passed_flags = [
        bool(t.get("passed", True)) and bool(t.get("grader_ok", True)) and not t.get("error")
        for t in trials
    ]
    costs = [float(t.get("cost_usd", 0.0)) for t in trials]
    durations = [float(t.get("duration_sec", 0.0)) for t in trials]
    rel = compute_relay_metrics(scores, k=k, trial_passed_flags=passed_flags)

    # Aggregate per-leg scores explicitly across all trials
    per_leg_scores: dict[str, list[float]] = {}
    for t in trials:
        for leg in t.get("legs") or []:
            lid = str(leg.get("stage_id", "unknown"))
            per_leg_scores.setdefault(lid, []).append(float(leg.get("score", 0.0)))

    leg_summary = [
        {
            "stage_id": lid,
            "mean_score": round(sum(vals) / len(vals), 4),
            "min_score": round(min(vals), 4),
            "max_score": round(max(vals), 4),
            "trials": len(vals),
        }
        for lid, vals in per_leg_scores.items()
    ]

    return {
        **rel,
        "total_cost_usd": round(sum(costs), 6),
        "mean_cost_usd": round(sum(costs) / len(costs), 6),
        "total_duration_sec": round(sum(durations), 3),
        "mean_duration_sec": round(sum(durations) / len(durations), 3),
        "leg_summary": leg_summary,
        "trials": list(trials),
    }

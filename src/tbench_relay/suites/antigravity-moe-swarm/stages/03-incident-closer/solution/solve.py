"""Oracle Stage 03 solution: extends moe_router.py with non-finite FP8 sanitization & auxiliary burst rerouting."""

from __future__ import annotations

from pathlib import Path
import sys


STAGE3_EXTENSION = '''

def sanitize_logits(
    raw_logits: list[list[Any]],
    nonfinite_clamp: dict[str, float] | None = None,
) -> list[list[float]]:
    clamp = nonfinite_clamp or {"nan": -1000.0, "pos_inf": 50.0, "neg_inf": -1000.0}
    cleaned: list[list[float]] = []
    for row in raw_logits:
        out_row: list[float] = []
        for val in row:
            fval = float(val)
            if math.isnan(fval):
                out_row.append(float(clamp.get("nan", -1000.0)))
            elif math.isinf(fval):
                out_row.append(
                    float(clamp.get("pos_inf", 50.0) if fval > 0 else clamp.get("neg_inf", -1000.0))
                )
            else:
                out_row.append(fval)
        cleaned.append(out_row)
    return cleaned


def route_with_burst_mitigation(
    raw_logits: list[list[Any]],
    ep_config: dict[str, Any],
    top_k: int = 2,
    capacity_factor: float = 1.25,
    overflow_policy: str = "auxiliary_expert",
    nonfinite_clamp: dict[str, float] | None = None,
) -> dict[str, Any]:
    clean_logits = sanitize_logits(raw_logits, nonfinite_clamp=nonfinite_clamp)
    plan = route_tokens(clean_logits, top_k=top_k, capacity_factor=capacity_factor)
    if overflow_policy == "drop":
        dispatched = dispatch_all_to_all(plan, ep_config)
        return {**plan, "rerouted_count": 0, "dispatch": dispatched}

    capacity = int(plan["capacity"])
    num_experts = int(plan["num_experts"])
    loads = list(plan["expert_loads"])
    rerouted_count = 0

    for row in plan["assignments"]:
        dropped_list = list(row["dropped"])
        if not dropped_list:
            continue
        chosen_ids = {int(s["expert_id"]) for s in row["selected"]}
        still_dropped: list[int] = []
        rerouted_here = False
        for orig_eid in dropped_list:
            candidates = [
                eid
                for eid in range(num_experts)
                if eid not in chosen_ids and loads[eid] < capacity
            ]
            if not candidates:
                still_dropped.append(orig_eid)
                continue
            aux_eid = min(candidates, key=lambda eid: (loads[eid], eid))
            slot = loads[aux_eid]
            loads[aux_eid] += 1
            chosen_ids.add(aux_eid)
            row["selected"].append({"expert_id": aux_eid, "weight": 0.0, "slot": slot})
            rerouted_count += 1
            rerouted_here = True
        row["dropped"] = still_dropped
        if rerouted_here and row["selected"]:
            eq_w = 1.0 / len(row["selected"])
            for s in row["selected"]:
                s["weight"] = eq_w

    plan["expert_loads"] = loads
    plan["dropped_count"] = max(0, int(plan["dropped_count"]) - rerouted_count)
    dispatched = dispatch_all_to_all(plan, ep_config)
    return {**plan, "rerouted_count": rerouted_count, "dispatch": dispatched}
'''

HANDOFF_STAGE3 = """## Architecture & State
Completed 3-stage MoE Swarm Router in `moe_router.py` (`route_tokens`, `dispatch_all_to_all`, `combine_expert_outputs`, `sanitize_logits`, and `route_with_burst_mitigation`) while preserving `config/router_spec.json`.

## Completed Invariants
- Stage 01 Top-K lowest-index tie-breaking and `(rank_slot, token_idx)` capacity conservation verified.
- Stage 02 Expert-Parallel rank packet partitioning and weighted combine verified.
- Stage 03 FP8 `NaN`/`Inf` clamping and auxiliary lowest-load expert rerouting verified with backward-compatible `overflow_policy="drop"`.

## Open Risks & Next Leg
- All 3 stages complete and ready for full-chain regression verification.
"""


def main(workspace: Path) -> None:
    router_file = workspace / "moe_router.py"
    existing = router_file.read_text(encoding="utf-8")
    if "def route_with_burst_mitigation" not in existing:
        router_file.write_text(existing.rstrip() + "\n\n" + STAGE3_EXTENSION.lstrip(), encoding="utf-8")
    (workspace / "HANDOFF.md").write_text(HANDOFF_STAGE3, encoding="utf-8")


if __name__ == "__main__":
    ws = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd()
    main(ws)

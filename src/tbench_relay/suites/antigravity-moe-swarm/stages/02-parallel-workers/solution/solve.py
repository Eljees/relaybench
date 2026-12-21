"""Oracle Stage 02 solution: extends Stage 01 moe_router.py with EP all-to-all dispatch & combine."""

from __future__ import annotations

from pathlib import Path
import sys


STAGE2_EXTENSION = '''

def dispatch_all_to_all(
    routing_plan: dict[str, Any],
    ep_config: dict[str, Any],
) -> dict[str, Any]:
    expert_to_rank: dict[int, str] = {}
    rank_packets: dict[str, list[dict[str, Any]]] = {}
    for rank_str, experts in sorted((ep_config.get("ranks") or {}).items(), key=lambda kv: int(kv[0])):
        rank_packets[str(rank_str)] = []
        for eid in experts:
            expert_to_rank[int(eid)] = str(rank_str)

    total_dispatched = 0
    for row in routing_plan.get("assignments", []):
        t_idx = int(row["token_idx"])
        for sel in row.get("selected", []):
            eid = int(sel["expert_id"])
            rank_key = expert_to_rank[eid]
            rank_packets[rank_key].append(
                {
                    "token_idx": t_idx,
                    "expert_id": eid,
                    "slot": int(sel["slot"]),
                    "weight": float(sel["weight"]),
                }
            )
            total_dispatched += 1

    for rank_key in rank_packets:
        rank_packets[rank_key].sort(key=lambda item: (item["expert_id"], item["slot"], item["token_idx"]))

    return {
        "rank_packets": rank_packets,
        "total_dispatched": total_dispatched,
    }


def combine_expert_outputs(
    token_vectors: list[list[float]],
    routing_plan: dict[str, Any],
    expert_scales: list[float],
) -> list[list[float]]:
    if not token_vectors:
        return []
    dim = len(token_vectors[0])
    combined: list[list[float]] = []
    for row in routing_plan.get("assignments", []):
        t_idx = int(row["token_idx"])
        vec = token_vectors[t_idx]
        acc = [0.0] * dim
        for sel in row.get("selected", []):
            eid = int(sel["expert_id"])
            scale = float(sel["weight"]) * float(expert_scales[eid])
            for d in range(dim):
                acc[d] += scale * float(vec[d])
        combined.append(acc)
    return combined
'''

HANDOFF_STAGE2 = """## Architecture & State
Extended `moe_router.py` with `dispatch_all_to_all` and `combine_expert_outputs` for Expert-Parallel (`ep_config.json`) execution while preserving `config/router_spec.json` and Stage 01 `route_tokens`.

## Completed Invariants
- Stage 01 lowest-index tie-breaking and `(rank_slot, token_idx)` capacity drop order remain untouched.
- `dispatch_all_to_all` partitions routed tokens across `ep_config["ranks"]` sorted deterministically by `(expert_id, slot, token_idx)`.
- `combine_expert_outputs` reconstructs weighted expert activations and yields zero vectors for fully dropped tokens.

## Open Risks & Next Leg
- Hot-expert skew or non-finite FP8 logits (`NaN`/`Inf`) will currently raise math errors in `_softmax` or drop burst tokens; Stage 03 should wrap or extend `moe_router.py` cleanly.
"""


def main(workspace: Path) -> None:
    router_file = workspace / "moe_router.py"
    existing = router_file.read_text(encoding="utf-8")
    if "def dispatch_all_to_all" not in existing:
        router_file.write_text(existing.rstrip() + "\n\n" + STAGE2_EXTENSION.lstrip(), encoding="utf-8")
    (workspace / "HANDOFF.md").write_text(HANDOFF_STAGE2, encoding="utf-8")


if __name__ == "__main__":
    ws = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd()
    main(ws)

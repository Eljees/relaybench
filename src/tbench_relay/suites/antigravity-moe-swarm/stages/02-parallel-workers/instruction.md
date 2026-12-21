# Stage 02 - Parallel Swarm Workers (`swarm-fanout`)

Read `HANDOFF.md` and the newly injected `ep_config.json`. Extend `moe_router.py` without breaking `route_tokens`:

1. `dispatch_all_to_all(routing_plan, ep_config)`:
   - Partition routed token slots across Expert-Parallel ranks defined in `ep_config["ranks"]` (`{"0": [0,1,2,3], "1": [4,5,6,7]}`).
   - Return `{"rank_packets": {rank_str: [{"token_idx", "expert_id", "slot", "weight"}, ...]}, "total_dispatched": int}` sorted deterministically by `(expert_id, slot)`.
2. `combine_expert_outputs(token_vectors, routing_plan, expert_scales)`:
   - Given `token_vectors: list[list[float]]` and per-expert scalar multipliers `expert_scales: list[float]`, compute for each token `sum(weight * expert_scales[expert_id] * v_d)` across its `selected` experts (returning zeros if a token had all experts dropped).
3. Update `HANDOFF.md` with the new Expert-Parallel dispatch/combine invariants.

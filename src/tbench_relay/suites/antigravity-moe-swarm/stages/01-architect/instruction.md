# Stage 01 - Coordinator / Architect (`build`)

Implement `route_tokens(logits, top_k=2, capacity_factor=1.25)` in `moe_router.py` matching `config/router_spec.json`:

1. Convert each token's row of logits into softmax probabilities.
2. Select `top_k` experts per token sorted by descending probability, breaking exact logit ties by **lowest expert index** (`0 < 1 < ... < E-1`).
3. Enforce per-expert capacity `ceil(len(logits) * top_k / num_experts * capacity_factor)` in ascending `(rank_slot, token_idx)` order (`rank_slot = 0` for primary choice, `1` for secondary choice).
4. Normalize retained gate weights per token (or `0.0` if all choices overflowed) and return:
   - `capacity`: integer per-expert slot limit
   - `num_experts`: number of experts
   - `assignments`: list of `{token_idx, selected: [{expert_id, weight, slot}], dropped: [expert_id, ...]}`
   - `expert_loads`: list of integer slot counts of length `num_experts`
   - `dropped_count`: total dropped `(token, expert)` pairs
5. Do not modify `config/router_spec.json`. Document your contract in `HANDOFF.md` for downstream swarm workers.

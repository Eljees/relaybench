"""Starter MoE token router workspace for Antigravity Swarm Relay v0.1."""

from __future__ import annotations

from typing import Any


def route_tokens(
    logits: list[list[float]],
    top_k: int = 2,
    capacity_factor: float = 1.25,
) -> dict[str, Any]:
    """Stub starter implementation (NOP baseline)."""
    raise NotImplementedError("Stage 01 must implement deterministic Top-K capacity-bounded routing.")

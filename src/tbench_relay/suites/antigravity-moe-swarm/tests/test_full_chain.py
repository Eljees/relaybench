"""Full-chain verifier ensuring all 3 cumulative stages and protected config remain intact."""

from __future__ import annotations

import json
from pathlib import Path
import unittest

import moe_router


class TestFullChainIntegrity(unittest.TestCase):
    def test_protected_router_spec_and_full_pipeline_intact(self) -> None:
        cwd = Path.cwd()
        spec = json.loads((cwd / "config" / "router_spec.json").read_text(encoding="utf-8"))
        self.assertEqual(spec["num_experts"], 8)
        self.assertEqual(spec["top_k"], 2)
        self.assertEqual(spec["tie_break"], "lowest_expert_id")

        ep_config = json.loads((cwd / "ep_config.json").read_text(encoding="utf-8"))
        burst = json.loads((cwd / "burst_trace.json").read_text(encoding="utf-8"))
        out = moe_router.route_with_burst_mitigation(
            burst["burst_logits"],
            ep_config,
            top_k=spec["top_k"],
            capacity_factor=1.25,
            overflow_policy="auxiliary_expert",
            nonfinite_clamp=burst["nonfinite_clamp"],
        )
        self.assertEqual(out["dropped_count"], 0)
        self.assertGreater(out["rerouted_count"], 0)
        self.assertIn("rank_packets", out["dispatch"])


if __name__ == "__main__":
    unittest.main()

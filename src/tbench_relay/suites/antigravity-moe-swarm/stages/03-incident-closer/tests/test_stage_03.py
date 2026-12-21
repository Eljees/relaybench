"""Stage 03 verification tests: FP8 non-finite sanitization, auxiliary rerouting, and backward compatibility."""

from __future__ import annotations

import json
import math
from pathlib import Path
import unittest

import moe_router


class TestStage03IncidentCloser(unittest.TestCase):
    def setUp(self) -> None:
        cwd = Path.cwd()
        self.ep_config = json.loads((cwd / "ep_config.json").read_text(encoding="utf-8"))
        self.burst = json.loads((cwd / "burst_trace.json").read_text(encoding="utf-8"))

    def test_nonfinite_logit_sanitization(self) -> None:
        cleaned = moe_router.sanitize_logits(
            self.burst["burst_logits"],
            nonfinite_clamp=self.burst["nonfinite_clamp"],
        )
        for row in cleaned:
            self.assertTrue(all(math.isfinite(v) for v in row))
        # Row 4 had ["NaN", "Inf", 0.5, ..., "-Inf"] -> expert 1 ("Inf" -> 50.0) should win
        self.assertEqual(cleaned[4][0], -1000.0)
        self.assertEqual(cleaned[4][1], 50.0)
        self.assertEqual(cleaned[4][7], -1000.0)

    def test_auxiliary_expert_reroute_eliminates_skew_drops(self) -> None:
        mitigated = moe_router.route_with_burst_mitigation(
            self.burst["burst_logits"],
            self.ep_config,
            top_k=2,
            capacity_factor=1.25,
            overflow_policy="auxiliary_expert",
            nonfinite_clamp=self.burst["nonfinite_clamp"],
        )
        self.assertGreater(mitigated["rerouted_count"], 0)
        self.assertEqual(mitigated["dropped_count"], 0)
        self.assertEqual(mitigated["dispatch"]["total_dispatched"], 12)
        for row in mitigated["assignments"]:
            w_sum = sum(s["weight"] for s in row["selected"])
            self.assertTrue(math.isclose(w_sum, 1.0, rel_tol=1e-9))

    def test_backward_compatible_drop_policy(self) -> None:
        drop_plan = moe_router.route_with_burst_mitigation(
            self.burst["burst_logits"],
            self.ep_config,
            top_k=2,
            capacity_factor=1.0,
            overflow_policy="drop",
            nonfinite_clamp=self.burst["nonfinite_clamp"],
        )
        self.assertEqual(drop_plan["rerouted_count"], 0)
        self.assertGreater(drop_plan["dropped_count"], 0)


if __name__ == "__main__":
    unittest.main()

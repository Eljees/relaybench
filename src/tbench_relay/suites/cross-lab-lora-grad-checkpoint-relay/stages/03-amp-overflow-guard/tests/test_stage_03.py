import json, unittest
from pathlib import Path
from lora_autograd import LoRALinear
from amp_loss_scaler import DynamicLossScaler

class TestStage03AMPOverflow(unittest.TestCase):
    def test_overflow_skip_preserves_weights_and_recovers_scale(self) -> None:
        inc = json.loads((Path.cwd() / "incidents" / "overflow_trace.json").read_text(encoding="utf-8"))
        layer = LoRALinear([[1.0, 0.0], [0.0, 1.0]], [[0.5, 0.5]], [[0.5], [0.5]], alpha=2.0)
        scaler = DynamicLossScaler(init_scale=inc["init_scale"], growth_interval=inc["growth_interval"])
        scaler.unscale_and_step(layer, [[102.4, 102.4]], [[102.4], [102.4]], lr=inc["lr"])
        snap_a = [r[:] for r in layer.a]
        r_bad = scaler.unscale_and_step(layer, [[float("inf"), 1.0]], [[1.0], [1.0]], lr=inc["lr"])
        self.assertFalse(r_bad["stepped"])
        self.assertEqual(layer.a, snap_a)
        self.assertEqual(scaler.scale, 512.0)
        scaler.unscale_and_step(layer, [[51.2, 51.2]], [[51.2], [51.2]], lr=inc["lr"])
        r_grow = scaler.unscale_and_step(layer, [[51.2, 51.2]], [[51.2], [51.2]], lr=inc["lr"])
        self.assertEqual(r_grow["scale"], 1024.0)
        self.assertEqual(r_grow["step_count"], 3)

if __name__ == "__main__":
    unittest.main()

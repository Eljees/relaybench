import json, unittest
from pathlib import Path
from lora_autograd import LoRALinear
from microbatch_accum import accumulate_token_weighted_grads
from amp_loss_scaler import DynamicLossScaler

class TestFullChainLoRA(unittest.TestCase):
    def test_end_to_end_lora_accum_and_amp_step(self) -> None:
        spec = json.loads((Path.cwd() / "config" / "suite_spec.json").read_text(encoding="utf-8"))
        layer = LoRALinear([[0.2]*4, [-0.1]*4, [0.3]*4], [[0.1]*4, [0.2]*4], [[0.1, 0.2], [0.2, 0.1], [-0.1, 0.3]], alpha=spec["alpha"])
        acc = accumulate_token_weighted_grads(layer, [{"xs": [[1.0, 0.2, 0.3, 0.4]], "targets": [0]}], ignore_index=spec["ignore_index"])
        scaler = DynamicLossScaler(init_scale=256.0, growth_interval=2)
        sg_a = [[v * 256.0 for v in row] for row in acc["grad_a"]]
        sg_b = [[v * 256.0 for v in row] for row in acc["grad_b"]]
        st = scaler.unscale_and_step(layer, sg_a, sg_b, lr=0.1)
        self.assertTrue(st["stepped"])
        acc2 = accumulate_token_weighted_grads(layer, [{"xs": [[1.0, 0.2, 0.3, 0.4]], "targets": [0]}])
        self.assertLess(acc2["loss"], acc["loss"])

if __name__ == "__main__":
    unittest.main()

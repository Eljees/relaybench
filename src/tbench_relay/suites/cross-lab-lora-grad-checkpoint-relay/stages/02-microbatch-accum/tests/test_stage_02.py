import json, unittest
from pathlib import Path
from lora_autograd import LoRALinear
from microbatch_accum import accumulate_token_weighted_grads

class TestStage02MicrobatchAccum(unittest.TestCase):
    def test_split_microbatches_match_concatenated_exact_average(self) -> None:
        data = json.loads((Path.cwd() / "data" / "varlen_batches.json").read_text(encoding="utf-8"))
        layer = LoRALinear(
            [[0.3, -0.1, 0.2, 0.4], [-0.2, 0.5, 0.1, -0.3], [0.1, 0.2, -0.4, 0.6]],
            [[0.2, 0.1, -0.2, 0.3], [-0.1, 0.4, 0.2, -0.2]],
            [[0.3, -0.1], [0.2, 0.4], [-0.3, 0.2]],
            alpha=4.0,
        )
        split = accumulate_token_weighted_grads(layer, data["microbatches"])
        combined_xs = data["microbatches"][0]["xs"] + data["microbatches"][1]["xs"]
        combined_tgts = data["microbatches"][0]["targets"] + data["microbatches"][1]["targets"]
        single = accumulate_token_weighted_grads(layer, [{"xs": combined_xs, "targets": combined_tgts}])
        self.assertEqual(split["valid_tokens"], 3)
        self.assertAlmostEqual(split["loss"], single["loss"], places=12)
        self.assertAlmostEqual(split["grad_a"][0][0], single["grad_a"][0][0], places=12)

if __name__ == "__main__":
    unittest.main()

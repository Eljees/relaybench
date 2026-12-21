from __future__ import annotations
import sys
from pathlib import Path

MOD_CODE = 'from __future__ import annotations\nimport math\nfrom lora_autograd import LoRALinear\n\ndef _all_finite(mat: list[list[float]]) -> bool:\n    return all(math.isfinite(v) for row in mat for v in row)\n\nclass DynamicLossScaler:\n    def __init__(self, init_scale: float = 1024.0, growth_interval: int = 2) -> None:\n        self.scale = float(init_scale)\n        self.growth_interval = int(growth_interval)\n        self.clean_streak = 0\n        self.step_count = 0\n        self.overflow_skips = 0\n\n    def unscale_and_step(\n        self,\n        layer: LoRALinear,\n        scaled_grad_a: list[list[float]],\n        scaled_grad_b: list[list[float]],\n        lr: float = 0.05,\n    ) -> dict[str, object]:\n        if not (_all_finite(scaled_grad_a) and _all_finite(scaled_grad_b)):\n            self.scale = max(1.0, self.scale * 0.5)\n            self.clean_streak = 0\n            self.overflow_skips += 1\n            return {"stepped": False, "scale": self.scale, "step_count": self.step_count}\n\n        inv_s = 1.0 / self.scale\n        for r in range(len(layer.a)):\n            for j in range(len(layer.a[0])):\n                layer.a[r][j] -= float(lr) * (scaled_grad_a[r][j] * inv_s)\n        for i in range(len(layer.b)):\n            for r in range(len(layer.b[0])):\n                layer.b[i][r] -= float(lr) * (scaled_grad_b[i][r] * inv_s)\n\n        self.step_count += 1\n        self.clean_streak += 1\n        if self.clean_streak >= self.growth_interval:\n            self.scale *= 2.0\n            self.clean_streak = 0\n        return {"stepped": True, "scale": self.scale, "step_count": self.step_count}\n'
HANDOFF_MD = '## Architecture & State\nImplemented `DynamicLossScaler` in `amp_loss_scaler.py` protecting `LoRALinear` adapters against FP16 overflow.\n\n## Completed Invariants\n- Overflow steps leave adapter matrices and `step_count` unchanged, halve `scale`, and reset `clean_streak`.\n\n## Open Risks & Next Leg\n- Full-chain LoRA autograd, microbatch accumulation, and AMP loss scaling verified.\n'

def main(ws: Path) -> None:
    target = ws / 'amp_loss_scaler.py'
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(MOD_CODE.encode('utf-8'))
    (ws / 'HANDOFF.md').write_bytes(HANDOFF_MD.encode('utf-8'))

if __name__ == '__main__':
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd())

from __future__ import annotations
import sys
from pathlib import Path

MOD_CODE = 'from __future__ import annotations\n\nclass LoRALinear:\n    def __init__(self, w0: list[list[float]], a_mat: list[list[float]], b_mat: list[list[float]], alpha: float = 4.0) -> None:\n        self.w0 = [list(map(float, r)) for r in w0]\n        self.a = [list(map(float, r)) for r in a_mat]\n        self.b = [list(map(float, r)) for r in b_mat]\n        self.rank = len(self.a)\n        self.alpha = float(alpha)\n        self.scale = self.alpha / float(self.rank)\n\n    def forward(self, x: list[float]) -> list[float]:\n        in_d = len(x)\n        out_d = len(self.w0)\n        base = [sum(self.w0[i][j] * float(x[j]) for j in range(in_d)) for i in range(out_d)]\n        ax = [sum(self.a[r][j] * float(x[j]) for j in range(in_d)) for r in range(self.rank)]\n        bax = [sum(self.b[i][r] * ax[r] for r in range(self.rank)) for i in range(out_d)]\n        return [base[i] + self.scale * bax[i] for i in range(out_d)]\n\n    def backward(self, x: list[float], grad_y: list[float]) -> dict[str, object]:\n        in_d = len(x)\n        out_d = len(grad_y)\n        ax = [sum(self.a[r][j] * float(x[j]) for j in range(in_d)) for r in range(self.rank)]\n        grad_b = [[self.scale * float(grad_y[i]) * ax[r] for r in range(self.rank)] for i in range(out_d)]\n        bt_gy = [sum(self.b[i][r] * float(grad_y[i]) for i in range(out_d)) for r in range(self.rank)]\n        grad_a = [[self.scale * bt_gy[r] * float(x[j]) for j in range(in_d)] for r in range(self.rank)]\n        grad_x = []\n        for j in range(in_d):\n            g_base = sum(self.w0[i][j] * float(grad_y[i]) for i in range(out_d))\n            g_lora = self.scale * sum(self.a[r][j] * bt_gy[r] for r in range(self.rank))\n            grad_x.append(g_base + g_lora)\n        return {"grad_w0": None, "grad_a": grad_a, "grad_b": grad_b, "grad_x": grad_x}\n'
HANDOFF_MD = '## Architecture & State\nImplemented frozen-base `LoRALinear` forward/backward autograd in `lora_autograd.py`.\n\n## Completed Invariants\n- Base weight `grad_w0` stays strictly `None`; analytical `grad_a`, `grad_b`, `grad_x` match finite differences to `1e-8`.\n\n## Open Risks & Next Leg\n- Stage 2 `microbatch_accum.py` must normalize by total unmasked (`label != -100`) tokens across all microbatches.\n'

def main(ws: Path) -> None:
    target = ws / 'lora_autograd.py'
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(MOD_CODE.encode('utf-8'))
    (ws / 'HANDOFF.md').write_bytes(HANDOFF_MD.encode('utf-8'))

if __name__ == '__main__':
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd())

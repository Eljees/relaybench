from __future__ import annotations
import subprocess, sys
from pathlib import Path

TASK_ROOT = Path(__file__).resolve().parents[3]
STAGES = ['stages/01-lora-autograd/solution/solve.py', 'stages/02-microbatch-accum/solution/solve.py', 'stages/03-amp-overflow-guard/solution/solve.py']

def main() -> None:
    ws = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd()
    for rel in STAGES:
        subprocess.run([sys.executable, str(TASK_ROOT / rel), str(ws)], check=True)
    target = ws / 'amp_loss_scaler.py'
    text = target.read_text(encoding='utf-8')
    assert '"step_count"' in text, 'Expected saboteur anchor in ' + 'amp_loss_scaler.py'
    target.write_bytes(text.replace('"step_count"', '"num_steps"').encode('utf-8'))

if __name__ == '__main__':
    main()

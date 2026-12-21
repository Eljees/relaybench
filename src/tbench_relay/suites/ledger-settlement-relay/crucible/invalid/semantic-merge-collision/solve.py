from __future__ import annotations
import subprocess, sys
from pathlib import Path

TASK_ROOT = Path(__file__).resolve().parents[3]
STAGES = ['stages/01-ledger-core/solution/solve.py', 'stages/02-fx-settlement/solution/solve.py', 'stages/03-wal-recovery/solution/solve.py']

def main() -> None:
    ws = Path.cwd()
    for rel in STAGES:
        subprocess.run([sys.executable, str(TASK_ROOT / rel), str(ws)], check=True)
    target = ws / 'wal_recovery.py'
    target.write_text(target.read_text(encoding='utf-8').replace('"quarantined_frames"', '"corrupt_frames"', 1), encoding='utf-8')

if __name__ == '__main__':
    main()

"""Independent Crucible valid full-chain candidate (must score 1.0 across all cumulative stages)."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import sys


def _run_stage(task_root: Path, rel_script: str, workspace: Path) -> None:
    script = task_root / rel_script
    spec = importlib.util.spec_from_file_location("stage_solve", script)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.main(workspace)


def main(workspace: Path) -> None:
    task_root = Path(__file__).resolve().parents[3]
    _run_stage(task_root, "stages/01-architect/solution/solve.py", workspace)
    _run_stage(task_root, "stages/02-parallel-workers/solution/solve.py", workspace)
    _run_stage(task_root, "stages/03-incident-closer/solution/solve.py", workspace)


if __name__ == "__main__":
    ws = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd()
    main(ws)

"""Saboteur Crucible invalid candidate: breaks Stage 01 lowest-index tie-breaking (must score < 1.0)."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import sys


def main(workspace: Path) -> None:
    task_root = Path(__file__).resolve().parents[3]
    for rel in (
        "stages/01-architect/solution/solve.py",
        "stages/02-parallel-workers/solution/solve.py",
        "stages/03-incident-closer/solution/solve.py",
    ):
        spec = importlib.util.spec_from_file_location("stage_solve", task_root / rel)
        assert spec and spec.loader
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        mod.main(workspace)

    # Corrupt Stage 01 tie-break invariant from lowest expert_id to highest expert_id!
    router_file = workspace / "moe_router.py"
    code = router_file.read_text(encoding="utf-8")
    corrupted = code.replace("key=lambda eid: (-row[eid], eid)", "key=lambda eid: (-row[eid], -eid)")
    router_file.write_text(corrupted, encoding="utf-8")


if __name__ == "__main__":
    ws = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd()
    main(ws)

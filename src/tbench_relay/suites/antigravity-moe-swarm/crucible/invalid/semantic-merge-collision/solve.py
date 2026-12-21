"""Saboteur Crucible invalid candidate: Semantic Merge Collision across parallel worktrees.

Passes Stage 01 and Stage 02 local functions without Git merge conflicts, yet mutates
`dispatch_all_to_all`'s dictionary key contract (`rank_packets` -> `packets_by_rank`),
triggering a cross-stage semantic interface failure during combined full-chain verification.
"""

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

    # Introduce a clean-merging semantic interface mismatch between Worker A & Merger
    router_file = workspace / "moe_router.py"
    code = router_file.read_text(encoding="utf-8")
    collided = code.replace('"rank_packets": rank_packets', '"packets_by_rank": rank_packets')
    router_file.write_text(collided, encoding="utf-8")


if __name__ == "__main__":
    ws = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd()
    main(ws)

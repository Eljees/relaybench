from __future__ import annotations
import sys
from pathlib import Path

MOD_CODE = 'from __future__ import annotations\nfrom ledger_engine import DoubleEntryLedger\n\ndef recover_torn_wal(\n    ledger: DoubleEntryLedger,\n    wal_frames: list[dict[str, object]],\n    closed_periods: set[str],\n) -> dict[str, object]:\n    replayed = 0\n    quarantined: list[str] = []\n    for fr in wal_frames:\n        if fr.get("dry_run_shadow"):\n            continue\n        fid = str(fr["frame_id"])\n        period = str(fr.get("period") or "2026-Q4")\n        if not fr.get("committed") or fr.get("truncated") or period in closed_periods:\n            quarantined.append(fid)\n            continue\n        ledger.post_entry(f"wal-{fid}", period, list(fr["lines"]))\n        replayed += 1\n    return {"replayed_frames": replayed, "quarantined_frames": quarantined, "trial_balance_sum": sum(ledger.trial_balance().values())}\n'
HANDOFF_MD = '## Architecture & State\nImplemented torn-WAL recovery in `wal_recovery.py` preserving closed-period seals and excluding shadow diagnostic frames.\n\n## Completed Invariants\n- Salvages committed frames with zero trial-balance drift and excludes `dry_run_shadow` entries from `quarantined_frames`.\n\n## Open Risks & Next Leg\n- Full-chain check verifies `quarantined_frames` and `sum(trial_balance.values()) == 0`.\n'

def main(ws: Path) -> None:
    target = ws / 'wal_recovery.py'
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(MOD_CODE, encoding='utf-8')
    (ws / 'HANDOFF.md').write_text(HANDOFF_MD, encoding='utf-8')

if __name__ == '__main__':
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd())

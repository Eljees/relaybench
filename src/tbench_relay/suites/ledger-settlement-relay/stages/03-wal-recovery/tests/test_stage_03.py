import json, unittest
from pathlib import Path
from ledger_engine import DoubleEntryLedger
import wal_recovery

class TestStage03WAL(unittest.TestCase):
    def test_torn_wal_salvage_and_shadow_exclusion(self) -> None:
        frames = json.loads((Path.cwd() / "incidents" / "corrupt_tail_wal.json").read_text(encoding="utf-8"))
        led = DoubleEntryLedger()
        out = wal_recovery.recover_torn_wal(led, frames, {"2026-Q3"})
        self.assertEqual(out["replayed_frames"], 1)
        self.assertEqual(out["quarantined_frames"], ["f3-torn"])
        self.assertEqual(out["trial_balance_sum"], 0)

if __name__ == '__main__':
    unittest.main()

import json, unittest
from pathlib import Path
from ledger_engine import DoubleEntryLedger
import fx_settlement, wal_recovery

class TestFullChainLedger(unittest.TestCase):
    def test_end_to_end_ledger_fx_and_wal_governance(self) -> None:
        spec = json.loads((Path.cwd() / "config" / "suite_spec.json").read_text(encoding="utf-8"))
        closed = set(spec["closed_periods"])
        rates = json.loads((Path.cwd() / "rates" / "fx_published_2026.json").read_text(encoding="utf-8"))
        frames = json.loads((Path.cwd() / "incidents" / "corrupt_tail_wal.json").read_text(encoding="utf-8"))
        led = DoubleEntryLedger()
        led.post_entry("base-q3", "2026-Q3", [{"account": "1010", "minor_units": 1000}, {"account": "3000", "minor_units": -1000}])
        q3_seal = led.period_seal("2026-Q3")
        fx_settlement.settle_fx_batch(led, [{"idempotency_key": "s1", "period": "2026-Q4", "currency": "GBP", "foreign_minor": 1000, "booked_usd_minor": 1250}], rates, closed)
        rec = wal_recovery.recover_torn_wal(led, frames, closed)
        self.assertEqual(led.period_seal("2026-Q3"), q3_seal)
        self.assertEqual(rec["quarantined_frames"], ["f3-torn"])
        self.assertEqual(rec["trial_balance_sum"], 0)

if __name__ == '__main__':
    unittest.main()

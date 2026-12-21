import json, unittest
from pathlib import Path
from ledger_engine import DoubleEntryLedger
import fx_settlement

class TestStage02FX(unittest.TestCase):
    def test_fx_gain_loss_and_closed_q3_lock(self) -> None:
        rates = json.loads((Path.cwd() / "rates" / "fx_published_2026.json").read_text(encoding="utf-8"))
        led = DoubleEntryLedger()
        led.post_entry("q3-1", "2026-Q3", [{"account": "1200", "minor_units": 10000}, {"account": "3000", "minor_units": -10000}])
        seal_before = led.period_seal("2026-Q3")
        res = fx_settlement.settle_fx_batch(
            led,
            [
                {"idempotency_key": "fx-q3", "period": "2026-Q3", "currency": "EUR", "foreign_minor": 10000, "booked_usd_minor": 10800},
                {"idempotency_key": "fx-q4", "period": "2026-Q4", "currency": "EUR", "foreign_minor": 10000, "booked_usd_minor": 10800},
            ],
            rates,
            {"2026-Q3"},
        )
        self.assertEqual(res["posted"], 1)
        self.assertEqual(res["skipped_closed"], 1)
        self.assertEqual(led.period_seal("2026-Q3"), seal_before)
        self.assertEqual(led.trial_balance()["4910"], -55)

if __name__ == '__main__':
    unittest.main()

import unittest
from ledger_engine import DoubleEntryLedger

class TestStage01Ledger(unittest.TestCase):
    def test_balanced_posting_and_idempotency(self) -> None:
        led = DoubleEntryLedger()
        e1 = led.post_entry("k1", "2026-Q3", [{"account": "1010", "minor_units": 5000}, {"account": "2010", "minor_units": -5000}])
        e2 = led.post_entry("k1", "2026-Q3", [{"account": "1010", "minor_units": 5000}, {"account": "2010", "minor_units": -5000}])
        self.assertEqual(e1["seq"], e2["seq"])
        self.assertEqual(sum(led.trial_balance().values()), 0)

if __name__ == '__main__':
    unittest.main()

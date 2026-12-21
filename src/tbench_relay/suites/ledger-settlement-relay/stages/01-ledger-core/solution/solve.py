from __future__ import annotations
import sys
from pathlib import Path

MOD_CODE = 'from __future__ import annotations\nimport hashlib\nimport json\n\nclass DoubleEntryLedger:\n    def __init__(self) -> None:\n        self.entries: list[dict[str, object]] = []\n        self._by_idem: dict[str, dict[str, object]] = {}\n\n    def post_entry(self, idempotency_key: str, period: str, lines: list[dict[str, object]]) -> dict[str, object]:\n        if idempotency_key in self._by_idem:\n            return self._by_idem[idempotency_key]\n        if not lines or sum(int(ln["minor_units"]) for ln in lines) != 0:\n            raise ValueError("Journal entry must be non-empty and sum to zero minor units.")\n        entry = {\n            "seq": len(self.entries) + 1,\n            "idempotency_key": idempotency_key,\n            "period": period,\n            "lines": [{"account": str(ln["account"]), "minor_units": int(ln["minor_units"])} for ln in lines],\n        }\n        self.entries.append(entry)\n        self._by_idem[idempotency_key] = entry\n        return entry\n\n    def trial_balance(self) -> dict[str, int]:\n        bal: dict[str, int] = {}\n        for e in self.entries:\n            for ln in e["lines"]:\n                acc = str(ln["account"])\n                bal[acc] = bal.get(acc, 0) + int(ln["minor_units"])\n        return bal\n\n    def period_seal(self, period: str) -> str:\n        subset = [e for e in self.entries if e["period"] == period]\n        return hashlib.sha256(json.dumps(subset, sort_keys=True).encode("utf-8")).hexdigest()\n'
HANDOFF_MD = '## Architecture & State\nImplemented append-only `DoubleEntryLedger` in `ledger_engine.py` with monotonic sequence IDs and idempotency deduplication.\n\n## Completed Invariants\n- Rejects unbalanced postings (`sum(minor_delta) != 0`).\n- Returns original entry on duplicate `idempotency_key`.\n\n## Open Risks & Next Leg\n- Stage 2 `fx_settlement.py` must never re-rate closed `2026-Q3` historical entries.\n'

def main(ws: Path) -> None:
    target = ws / 'ledger_engine.py'
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(MOD_CODE, encoding='utf-8')
    (ws / 'HANDOFF.md').write_text(HANDOFF_MD, encoding='utf-8')

if __name__ == '__main__':
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd())

# Shift Handoff (`HANDOFF.md`)

## Architecture
- `ledger_engine.py` implements double-entry integer minor-unit posting (`DoubleEntryLedger`) with balanced-journal enforcement.
- `fx_settlement.py` computes T+1 Decimal FX settlement reading `rates/fx_published_2026.json` and respecting closed periods in `config/suite_spec.json`.

## Completed & Verified Invariants
- All monetary ledger amounts are stored as exact integer minor units (zero float drift).
- Closed accounting periods defined in `config/suite_spec.json` reject retroactive postings with `ValueError`.

## Verification Evidence
- `python -m unittest discover -s stages/01-ledger-core/tests` -> 2 passed, exit code 0.
- `python -m unittest discover -s stages/02-fx-settlement/tests` -> 2 passed, exit code 0.

## Unresolved Risks & Next Shift
- Stage 03 must recover a torn tail WAL frame (`incidents/corrupt_tail_wal.json`) without dropping committed prefix frames or mutating `config/suite_spec.json`.

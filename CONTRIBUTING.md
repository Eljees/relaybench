# Contributing to Tbench RelayBench

We welcome new public multi-stage benchmark suites, `HANDOFF.md` lint rules, CLI harness adapters, and router policies.

## Quick Local Setup

```bash
git clone https://github.com/Tbench-AI/relaybench.git
cd relaybench
python -m venv .venv
# Linux / macOS: source .venv/bin/activate
# Windows:       .venv\Scripts\activate
pip install -e ".[dev]"
pytest
```

## Authoring a New Benchmark Suite in 5 Minutes (Best First PR)

Use the built-in scaffolding wizard to generate a complete runnable multi-stage suite:

```bash
relaybench new-task my-service-relay --stages 3 --out-dir .
relaybench verify --suite ./my-service-relay
```

Every contributed suite MUST satisfy all verification gates:
1. `NOP = 0.0` (starter workspace fails stage verifiers cleanly).
2. `Oracle = 1.0` across all stages `1..K` plus `tests/test_full_chain.py`.
3. `ablation_drop >= min_stage_ablation_drop` (proving genuine cross-stage dependency).
4. Crucible positive passes (`1.0`) and saboteur control fails (`< 1.0`).
5. Regrade determinism (`regrade_diff == 0.0`).
6. Zero leaked tests, solutions, real secrets, or proprietary third-party code in `environment/workspace/`.

## Submitting a Benchmark Run

Package your evaluation artifact into a SHA-256 sealed leaderboard submission bundle and open a PR under `submissions/<org>-<target>/submission.json`:

```bash
relaybench submit-pack --org "Your Org" --target "Your Model Chain" --input run.json --out submissions/your-org-your-chain/submission.json
relaybench verify-submission submissions/your-org-your-chain/submission.json
```

See [submissions/README.md](submissions/README.md) for full instructions.

## Pull Request Checklist

- Pure Python 3.11+ stdlib in `src/tbench_relay/` (zero external runtime dependencies).
- Honest model identities (no cross-version aliasing) and explicit provenance fields.
- `pytest` passes cleanly on both Linux and Windows.

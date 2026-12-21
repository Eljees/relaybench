"""Tests for deterministic RelayBench leaderboard submission packing and verification."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from tbench_relay.cli import main
from tbench_relay.submissions import (
    SUBMISSION_SCHEMA_VERSION,
    build_submission_pack,
    render_submission_markdown,
    verify_submission_pack,
)


def test_submit_pack_and_verify_demo_roundtrip(tmp_path: Path) -> None:
    out_file = tmp_path / "submissions" / "acme-chain" / "submission.json"
    rc = main(
        [
            "submit-pack",
            "--org",
            "Acme Labs",
            "--target",
            "Architect-Worker Chain",
            "--input",
            "demo:candidate",
            "--weight-class",
            "open_weights",
            "--repo-url",
            "https://github.com/example/acme-agent",
            "--out",
            str(out_file),
        ]
    )
    assert rc == 0
    assert out_file.is_file()

    payload = json.loads(out_file.read_text(encoding="utf-8"))
    assert payload["schema_version"] == SUBMISSION_SCHEMA_VERSION
    assert payload["provenance"] == "demo_fixture"
    assert payload["maintainer_verified"] is False
    assert payload["metrics"]["total_suites"] == 3
    assert payload["metrics"]["total_trials"] == 9
    assert payload["metrics"]["passes"] == 7

    rc_verify = main(["verify-submission", str(out_file), "--format", "markdown"])
    assert rc_verify == 0


def test_verify_submission_detects_tampering(tmp_path: Path) -> None:
    pack = build_submission_pack(
        org="Acme Labs",
        target="Relay Chain",
        input_source="demo:candidate",
        weight_class="hybrid",
    )
    assert verify_submission_pack(pack)["valid"] is True

    tampered = copy.deepcopy(pack)
    tampered["metrics"]["pass_at_1_rate"] = 1.0
    res = verify_submission_pack(tampered)
    assert res["valid"] is False
    assert any("metrics" in e for e in res["errors"])
    assert any("SHA-256" in e for e in res["errors"])

    tampered_file = tmp_path / "tampered.json"
    tampered_file.write_text(json.dumps(tampered), encoding="utf-8")
    assert main(["verify-submission", str(tampered_file)]) == 1


def test_submit_pack_blocks_secrets_and_billing_ids(tmp_path: Path) -> None:
    leaked_eval = {
        "run_id": "rly-leaktest",
        "execution": {"provenance": "unverified_local", "coverage": "partial", "driver_actual": "cli"},
        "tasks": [
            {
                "slug": "ledger-settlement-relay",
                "domain": "Systems",
                "trials": [
                    {
                        "trial_index": 0,
                        "final_score": 1.0,
                        "passed": True,
                        "cost_usd": 0.1,
                        "generation_id": "gen-abcdef1234567890",
                    }
                ],
            }
        ],
    }
    bad_path = tmp_path / "leaked.json"
    bad_path.write_text(json.dumps(leaked_eval), encoding="utf-8")

    with pytest.raises(ValueError, match="forbidden"):
        build_submission_pack(org="Acme", target="Leaky", input_source=str(bad_path))


def test_render_submission_markdown_contains_scores() -> None:
    pack = build_submission_pack(org="Acme", target="Chain", input_source="demo:candidate")
    res = verify_submission_pack(pack)
    md = render_submission_markdown(res)
    assert "RelayBench Submission Verification: `VALID`" in md
    assert "77.8%" in md

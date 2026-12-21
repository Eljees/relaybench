"""Honest multi-trial RelayBench evaluation engine with strict execution provenance.

Every output bundle records:
    tasks_expected, tasks_executed, trials_expected, trials_executed, coverage,
    driver_actual, worker_sandbox, grader_sandbox, topology_actual, provenance,
    and leaderboard_eligible.
"""

from __future__ import annotations

import hashlib
import json
import os
import shlex
import shutil
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from . import RELAY_SPEC_VERSION, RELAY_VERIFIER_VERSION
from .handoff import audit_handoff
from .metrics import aggregate_task_trials, compute_relay_metrics
from .models import classify_chain, resolve_model, verify_leg_identity
from .suites import discover_suites, materialize_suite, select_suites
from .verify import _copy_inject_dir, _run_solve_script, grade_cumulative_workspace


def _apply_file_blocks(response_text: str, workspace: Path) -> list[str]:
    """Parse strict `=== FILE: relative/path === ... === END FILE ===` edits from an LLM response."""
    written: list[str] = []
    ws_root = workspace.resolve()
    lines = response_text.splitlines()
    idx = 0
    while idx < len(lines):
        line = lines[idx].strip()
        if line.startswith("=== FILE:") and line.endswith("==="):
            rel = line[len("=== FILE:") : -len("===")].strip().replace("\\", "/")
            idx += 1
            buf: list[str] = []
            while idx < len(lines) and lines[idx].strip() != "=== END FILE ===":
                buf.append(lines[idx])
                idx += 1
            if rel and not rel.startswith("/") and ".." not in Path(rel).parts:
                target = (ws_root / rel).resolve()
                try:
                    target.relative_to(ws_root)
                except ValueError:
                    pass
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_text("\n".join(buf) + "\n", encoding="utf-8")
                    written.append(rel)
        idx += 1
    return written


def _run_openrouter_stage(
    *,
    model_id: str,
    instruction_text: str,
    workspace: Path,
    api_key: str,
    base_url: str = "https://openrouter.ai/api/v1/chat/completions",
    timeout_sec: float = 120.0,
) -> tuple[str | None, float, str]:
    """Execute one clean-context stage against an OpenAI-compatible API using stdlib urllib."""
    files_ctx: list[str] = []
    for fp in sorted(workspace.rglob("*")):
        if fp.is_file() and fp.stat().st_size <= 64_000 and "__pycache__" not in fp.parts:
            rel = fp.relative_to(workspace).as_posix()
            files_ctx.append(f"--- {rel} ---\n{fp.read_text(encoding='utf-8', errors='replace')}")
    user_prompt = (
        f"{instruction_text}\n\n"
        "Current workspace files:\n"
        + "\n\n".join(files_ctx)
        + "\n\nEmit every created or updated file (including `HANDOFF.md`) wrapped in:\n"
        "=== FILE: relative/path.py ===\n<file contents>\n=== END FILE ===\n"
    )
    payload = json.dumps(
        {
            "model": model_id,
            "temperature": 0.0,
            "messages": [
                {"role": "system", "content": "You are a senior software engineer completing one clean-context RelayBench shift."},
                {"role": "user", "content": user_prompt},
            ],
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        base_url,
        data=payload,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://relay.tbench.in",
            "X-Title": "Tbench RelayBench OSS",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    returned_model = str(data.get("model") or "") or None
    content = str(((data.get("choices") or [{}])[0].get("message") or {}).get("content") or "")
    usage = data.get("usage") or {}
    # Never record raw provider generation_id in public artifacts!
    spec = resolve_model(model_id, allow_unregistered_provider_slug=True)
    cost = (
        (float(usage.get("prompt_tokens") or 0) / 1_000_000.0) * spec.input_usd_per_1m
        + (float(usage.get("completion_tokens") or 0) / 1_000_000.0) * spec.output_usd_per_1m
    )
    _apply_file_blocks(content, workspace)
    return returned_model, round(cost, 6), content[:200]


def _run_cli_stage(
    *,
    cli_template: str,
    model_id: str,
    instruction_path: Path,
    workspace: Path,
    timeout_sec: float = 300.0,
) -> tuple[bool, str]:
    """Invoke a user-supplied CLI command template in an isolated stage workspace."""
    rendered = cli_template.format(
        model=model_id,
        workspace=str(workspace),
        instruction=str(instruction_path),
    )
    args = shlex.split(rendered, posix=(os.name != "nt"))
    proc = subprocess.run(args, cwd=str(workspace), capture_output=True, text=True, timeout=timeout_sec, check=False)
    return proc.returncode == 0, (proc.stdout + "\n" + proc.stderr).strip()[:300]


def _verify_git_worktree_support(workspace: Path) -> None:
    """Fail explicitly when isolated swarm git-worktree execution is requested but unavailable."""
    git_bin = shutil.which("git")
    if not git_bin:
        raise RuntimeError(
            "Swarm worktree isolation requested (`--topology swarm_worktree`), but `git` is not on PATH. "
            "Refusing to fall back silently to a shared workspace."
        )
    proc = subprocess.run([git_bin, "--version"], cwd=str(workspace), capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError("`git --version` failed; refusing to silently degrade swarm isolation.")


def run_evaluation(
    *,
    suite_selectors: Sequence[str] = (),
    extra_dir: Path | None = None,
    driver: str = "oracle",
    chain: Sequence[str] = (),
    trials: int = 1,
    sandbox: str = "local",
    topology: str = "sequential",
    cli_template: str | None = None,
    api_base_url: str = "https://openrouter.ai/api/v1/chat/completions",
    api_key: str | None = None,
) -> dict[str, Any]:
    """Run multi-trial evaluation with strict execution provenance and per-leg identity verification."""
    if driver not in {"oracle", "nop", "openrouter", "cli"}:
        raise ValueError(f"Unsupported driver: {driver!r}")
    if trials < 1:
        raise ValueError("trials must be >= 1.")
    if driver == "openrouter" and not (api_key or os.environ.get("OPENROUTER_API_KEY")):
        raise ValueError("OPENROUTER_API_KEY (or --api-key) is required for `--driver openrouter`.")
    if driver == "cli" and not cli_template:
        raise ValueError("--cli-template is required for `--driver cli`.")
    if topology == "swarm_worktree":
        raise NotImplementedError(
            "Isolated git-worktree swarm fan-out execution is not enabled in the single-process CLI driver yet; "
            "use `--topology sequential` so reported topology matches observed execution."
        )

    canonical_public = discover_suites(extra_dir=None)
    selected = select_suites(suite_selectors, extra_dir=extra_dir)
    tasks_expected = len(canonical_public)
    trials_expected = tasks_expected * max(trials, 3)

    resolved_api_key = api_key or os.environ.get("OPENROUTER_API_KEY") or ""
    task_results: list[dict[str, Any]] = []
    all_identities_verified = True
    all_stages_executed_ok = True
    all_packaged_suites = all(m.get("source_kind") == "packaged" for m in selected)
    total_trials_executed = 0

    for meta in selected:
        stage_models = list(chain) if chain else list(meta["default_chain"])
        if len(stage_models) < len(meta["stages"]):
            stage_models.extend([stage_models[-1]] * (len(meta["stages"]) - len(stage_models)))
        resolved_specs = [resolve_model(m, allow_unregistered_provider_slug=True) for m in stage_models[: len(meta["stages"])]]

        trial_records: list[dict[str, Any]] = []
        with tempfile.TemporaryDirectory(prefix=f"relay_eval_{meta['slug']}_") as tmp_str:
            suite_dir = materialize_suite(meta, Path(tmp_str))

            for trial_idx in range(trials):
                t0 = time.monotonic()
                ws = Path(tmp_str) / f"trial_{trial_idx}"
                shutil.copytree(suite_dir / "environment" / "workspace", ws)

                if topology == "swarm_worktree":
                    _verify_git_worktree_support(ws)

                leg_records: list[dict[str, Any]] = []
                trial_cost = 0.0

                for st_idx, (st, spec) in enumerate(zip(meta["stages"], resolved_specs)):
                    if st.get("inject_dir"):
                        _copy_inject_dir(suite_dir / st["inject_dir"], ws)
                    leg_t0 = time.monotonic()
                    returned_model: str | None = None
                    leg_cost = 0.0

                    if driver == "oracle":
                        ok, _ = _run_solve_script(
                            suite_dir / st["solution"], ws, suite_root=suite_dir, sandbox=sandbox
                        )
                        if not ok:
                            all_stages_executed_ok = False
                        returned_model = None
                    elif driver == "nop":
                        returned_model = None
                    elif driver == "openrouter":
                        inst_txt = (suite_dir / st["instruction"]).read_text(encoding="utf-8")
                        returned_model, leg_cost, _ = _run_openrouter_stage(
                            model_id=spec.model_id,
                            instruction_text=inst_txt,
                            workspace=ws,
                            api_key=resolved_api_key,
                            base_url=api_base_url,
                        )
                    elif driver == "cli":
                        assert cli_template is not None
                        ok, _ = _run_cli_stage(
                            cli_template=cli_template,
                            model_id=spec.model_id,
                            instruction_path=suite_dir / st["instruction"],
                            workspace=ws,
                        )
                        if not ok:
                            all_stages_executed_ok = False
                        returned_model = None  # CLI cannot self-attest provider model identity

                    identity = verify_leg_identity(
                        requested_model=stage_models[st_idx],
                        resolved_model=spec.model_id,
                        returned_model=returned_model,
                        driver=driver,
                    )
                    if not identity.identity_verified:
                        all_identities_verified = False

                    grade = grade_cumulative_workspace(
                        suite_dir,
                        meta,
                        ws,
                        through_stage_index=st_idx,
                        include_full_chain=(st_idx == len(meta["stages"]) - 1),
                        sandbox=sandbox,
                    )
                    grader_ok = bool(grade.get("harness_ok", False))
                    if not grader_ok:
                        all_stages_executed_ok = False
                    ho_path = ws / meta["handoff_path"]
                    ho_score = (
                        audit_handoff(
                            ho_path.read_text(encoding="utf-8", errors="replace"),
                            root=ws,
                            max_bytes=meta["handoff_max_bytes"],
                        )["score"]
                        if ho_path.is_file()
                        else 0
                    )
                    trial_cost += leg_cost
                    leg_records.append(
                        {
                            "stage_id": st["id"],
                            "role": st.get("role", "worker"),
                            "identity": identity.to_dict(),
                            "grader_ok": grader_ok,
                            "score": float(grade["score"]) if grade["score"] is not None else 0.0,  # strictly [0.0, 1.0] fraction!
                            "passed_tests": grade["passed_tests"],
                            "total_tests": grade["total_tests"],
                            "handoff_doc_score": ho_score,
                            "cost_usd": round(leg_cost, 6),
                            "duration_sec": round(time.monotonic() - leg_t0, 3),
                        }
                    )

                final_score = leg_records[-1]["score"] if leg_records else 0.0
                trial_graders_ok = bool(leg_records) and all(bool(lg["grader_ok"]) for lg in leg_records)
                final_all_passed = bool(grade["all_passed"]) if leg_records else False
                trial_records.append(
                    {
                        "trial_index": trial_idx,
                        "final_score": final_score,
                        "grader_ok": trial_graders_ok,
                        "passed": trial_graders_ok and final_all_passed and final_score >= 1.0 - 1e-9,
                        "cost_usd": round(trial_cost, 6),
                        "duration_sec": round(time.monotonic() - t0, 3),
                        "legs": leg_records,
                    }
                )
                total_trials_executed += 1

        agg = aggregate_task_trials(trial_records, k=trials)
        task_results.append(
            {
                "slug": meta["slug"],
                "name": meta["name"],
                "domain": meta["domain"],
                "topology_declared": meta["topology"],
                "chain_profile": classify_chain([s.model_id for s in resolved_specs]),
                **agg,
            }
        )

    tasks_executed = len(task_results)
    canonical_slugs = {s["slug"] for s in canonical_public}
    executed_slugs = {r["slug"] for r in task_results}
    coverage = (
        "full"
        if (all_packaged_suites and executed_slugs == canonical_slugs and total_trials_executed >= trials_expected)
        else "partial"
    )
    observed_worker_sandbox = "host" if driver == "cli" else ("openrouter_api" if driver == "openrouter" else sandbox)
    official_provider_endpoint = api_base_url.startswith("https://openrouter.ai/")
    if driver in {"oracle", "nop"}:
        provenance = "calibration"
        leaderboard_eligible = False
    elif (
        driver == "openrouter"
        and official_provider_endpoint
        and all_packaged_suites
        and all_stages_executed_ok
        and coverage == "full"
        and all_identities_verified
        and sandbox == "docker"
    ):
        provenance = "live_verified"
        leaderboard_eligible = True
    else:
        provenance = "unverified_local"
        leaderboard_eligible = False

    all_trial_scores = [t["final_score"] for r in task_results for t in r["trials"]]
    all_trial_passed_flags = [
        bool(t.get("passed", False)) and bool(t.get("grader_ok", True)) and not t.get("error")
        for r in task_results
        for t in r["trials"]
    ]
    overall = compute_relay_metrics(all_trial_scores, k=trials, trial_passed_flags=all_trial_passed_flags)
    run_id = f"rly-{uuid.uuid4().hex[:12]}"
    created_at = datetime.now(UTC).isoformat().replace("+00:00", "Z")

    execution_contract = {
        "tasks_expected": tasks_expected,
        "tasks_executed": tasks_executed,
        "trials_expected": trials_expected,
        "trials_executed": total_trials_executed,
        "coverage": coverage,
        "driver_actual": driver,
        "worker_sandbox": observed_worker_sandbox,
        "grader_sandbox": sandbox,
        "topology_actual": "sequential",
        "all_packaged_suites": all_packaged_suites,
        "all_stages_executed_ok": all_stages_executed_ok,
        "all_identities_verified": all_identities_verified,
        "provenance": provenance,
        "leaderboard_eligible": leaderboard_eligible,
    }
    seal_payload = {
        "spec_version": RELAY_SPEC_VERSION,
        "verifier_version": RELAY_VERIFIER_VERSION,
        "run_id": run_id,
        "execution": execution_contract,
        "overall": overall,
    }
    receipt_sha = hashlib.sha256(
        json.dumps(seal_payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()

    return {
        "spec_version": RELAY_SPEC_VERSION,
        "verifier_version": RELAY_VERIFIER_VERSION,
        "run_id": run_id,
        "created_at": created_at,
        "execution": execution_contract,
        "overall": overall,
        "tasks": task_results,
        "receipt_sha256": receipt_sha,
    }

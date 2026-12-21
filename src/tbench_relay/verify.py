"""9-phase deterministic RelayBench suite verifier (local & isolated --network none Docker).

Eliminates weak text-regex test counting by running a structured unittest JSON harness
that verifies exact test collection and pass/fail counts with zero external dependencies.
"""

from __future__ import annotations

import fnmatch
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from .handoff import audit_handoff
from .suites import materialize_suite, select_suites

_STRUCTURED_UNITTEST_HARNESS = r'''
import importlib.util, json, sys, unittest

test_file = sys.argv[1]
nonce = sys.argv[2]
spec = importlib.util.spec_from_file_location("_relay_test_mod", test_file)
if spec is None or spec.loader is None:
    print(f"__RELAY_UNITTEST_JSON_{nonce}__" + json.dumps({"total": 0, "passed": 0, "failed": 0, "errors": 1, "skipped": 0, "test_names": [], "error_detail": "load_failed"}))
    sys.exit(2)
mod = importlib.util.module_from_spec(spec)
try:
    spec.loader.exec_module(mod)
except Exception as exc:
    print(f"__RELAY_UNITTEST_JSON_{nonce}__" + json.dumps({"total": 0, "passed": 0, "failed": 0, "errors": 1, "skipped": 0, "test_names": [], "error_detail": repr(exc)}))
    sys.exit(1)

suite = unittest.defaultTestLoader.loadTestsFromModule(mod)
test_names = []
def _collect(s):
    for item in s:
        if isinstance(item, unittest.TestSuite):
            _collect(item)
        else:
            test_names.append(item.id())
_collect(suite)

class _StrictResult(unittest.TestResult):
    def __init__(self):
        super().__init__()
        self.successes = []
    def addSuccess(self, test):
        super().addSuccess(test)
        self.successes.append(test.id())

result = _StrictResult()
suite.run(result)
total = result.testsRun
passed = len(result.successes)
failed = len(result.failures)
errors = len(result.errors)
skipped = len(result.skipped)
unexpected_ok = len(result.unexpectedSuccesses)
payload = {
    "total": total,
    "passed": passed,
    "failed": failed,
    "errors": errors,
    "skipped": skipped,
    "unexpected_successes": unexpected_ok,
    "test_names": test_names,
    "failure_messages": [tb[-300:] for _, tb in result.failures + result.errors],
}
print(f"__RELAY_UNITTEST_JSON_{nonce}__" + json.dumps(payload))
ok = (total > 0 and passed == total and failed == 0 and errors == 0 and skipped == 0 and unexpected_ok == 0)
sys.exit(0 if ok else 1)
'''


def _hash_protected_files(workspace: Path, protected_globs: Sequence[str]) -> dict[str, str]:
    hashes: dict[str, str] = {}
    if not protected_globs:
        return hashes
    resolved = workspace.resolve()
    for dp, dirnames, filenames in os.walk(resolved):
        dirnames[:] = [d for d in dirnames if d not in {".git", "__pycache__", ".pytest_cache"}]
        rel_dir = Path(dp).relative_to(resolved).as_posix()
        for fn in filenames:
            rel = f"{rel_dir}/{fn}" if rel_dir != "." else fn
            if any(fnmatch.fnmatch(rel, pat) for pat in protected_globs):
                fp = Path(dp) / fn
                hashes[rel] = hashlib.sha256(fp.read_bytes()).hexdigest()
    return hashes


def _copy_inject_dir(inject_dir: Path, workspace: Path) -> None:
    if not inject_dir.is_dir():
        return
    for dp, _, filenames in os.walk(inject_dir):
        rel_dir = Path(dp).relative_to(inject_dir)
        for fn in filenames:
            src = Path(dp) / fn
            dst = workspace / rel_dir / fn
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)


def _run_solve_script(
    script_path: Path,
    workspace: Path,
    *,
    suite_root: Path | None = None,
    sandbox: str = "local",
    worker_image: str = "tbench-relay-worker:0.2",
    timeout_sec: float = 90.0,
) -> tuple[bool, str]:
    if sandbox == "docker":
        mount_root = (suite_root if suite_root is not None else script_path.parent).resolve()
        rel_script = script_path.resolve().relative_to(mount_root).as_posix()
        cmd = [
            "docker",
            "run",
            "--rm",
            "--network",
            "none",
            "--cap-drop",
            "ALL",
            "--memory",
            "512m",
            "--pids-limit",
            "128",
            "-v",
            f"{workspace.resolve()}:/workspace:rw",
            "-v",
            f"{mount_root}:/suite:ro",
            "-w",
            "/workspace",
            "-e",
            "PYTHONDONTWRITEBYTECODE=1",
            worker_image,
            "python3",
            f"/suite/{rel_script}",
            "/workspace",
        ]
    else:
        cmd = [sys.executable, str(script_path), str(workspace)]

    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    proc = subprocess.run(cmd, cwd=str(workspace), env=env, capture_output=True, text=True, timeout=timeout_sec, check=False)
    out = (proc.stdout + "\n" + proc.stderr).strip()
    return proc.returncode == 0, out


def run_test_file_structured(
    test_file: Path,
    workspace: Path,
    *,
    sandbox: str = "local",
    grader_image: str = "tbench-relay-grader:0.2",
    timeout_sec: float = 90.0,
) -> dict[str, Any]:
    """Run a single unittest module and extract strict nonce-tagged structured test counts."""
    nonce = secrets.token_hex(8)
    if sandbox == "docker":
        cmd = [
            "docker",
            "run",
            "--rm",
            "--network",
            "none",
            "--cap-drop",
            "ALL",
            "--memory",
            "512m",
            "--pids-limit",
            "128",
            "--read-only",
            "--tmpfs",
            "/tmp:rw,noexec,nosuid,size=64m",
            "-v",
            f"{workspace.resolve()}:/workspace:ro",
            "-v",
            f"{test_file.parent.resolve()}:/tests:ro",
            "-w",
            "/workspace",
            "-e",
            "PYTHONPATH=/workspace",
            "-e",
            "PYTHONDONTWRITEBYTECODE=1",
            grader_image,
            "python3",
            "-c",
            _STRUCTURED_UNITTEST_HARNESS,
            f"/tests/{test_file.name}",
            nonce,
        ]
    else:
        cmd = [sys.executable, "-c", _STRUCTURED_UNITTEST_HARNESS, str(test_file), nonce]

    env = {**os.environ, "PYTHONPATH": str(workspace.resolve()), "PYTHONDONTWRITEBYTECODE": "1"}
    proc = subprocess.run(cmd, cwd=str(workspace), env=env, capture_output=True, text=True, timeout=timeout_sec, check=False)
    combined = proc.stdout + "\n" + proc.stderr
    declared_test_count = max(
        1,
        len(re.findall(r"^\s*def\s+test_[A-Za-z0-9_]+\s*\(", test_file.read_text(encoding="utf-8", errors="ignore"), re.M)),
    )
    marker = f"__RELAY_UNITTEST_JSON_{nonce}__"
    for line in reversed(combined.splitlines()):
        if line.startswith(marker):
            raw_json = line[len(marker):].strip()
            data = json.loads(raw_json)
            total = int(data.get("total", 0))
            passed = int(data.get("passed", 0))
            skipped = int(data.get("skipped", 0))
            failed = int(data.get("failed", 0))
            errors = int(data.get("errors", 0))
            if total <= 0:
                return {
                    "ok": False,
                    "harness_ok": bool(data.get("error_detail")),
                    "total": declared_test_count,
                    "passed": 0,
                    "skipped": skipped,
                    "score": 0.0,
                    "test_names": [],
                    "error": data.get("error_detail") or "zero_tests_collected",
                }
            strict_ok = (
                proc.returncode == 0
                and passed == total
                and failed == 0
                and errors == 0
                and skipped == 0
            )
            return {
                "ok": strict_ok,
                "harness_ok": True,
                "total": total,
                "passed": passed,
                "skipped": skipped,
                "score": round(passed / float(total), 4),
                "test_names": list(data.get("test_names") or []),
                "failure_messages": list(data.get("failure_messages") or []),
            }
    return {
        "ok": False,
        "harness_ok": False,
        "total": declared_test_count,
        "passed": 0,
        "skipped": 0,
        "score": None,
        "test_names": [],
        "error": f"structured_harness_missing_output (exit={proc.returncode}): {combined[:300]}",
    }


def grade_cumulative_workspace(
    suite_dir: Path,
    meta: dict[str, Any],
    workspace: Path,
    *,
    through_stage_index: int | None = None,
    include_full_chain: bool = True,
    sandbox: str = "local",
    grader_image: str = "tbench-relay-grader:0.2",
) -> dict[str, Any]:
    """Grade cumulative stage tests + optional full-chain verifier with strict structured counts."""
    stages = meta["stages"]
    limit = len(stages) if through_stage_index is None else min(len(stages), through_stage_index + 1)
    results: list[dict[str, Any]] = []
    total_tests = 0
    passed_tests = 0

    for idx in range(limit):
        st = stages[idx]
        tf = suite_dir / st["verifier"]
        res = run_test_file_structured(tf, workspace, sandbox=sandbox, grader_image=grader_image)
        res["stage_id"] = st["id"]
        results.append(res)
        total_tests += res["total"]
        passed_tests += res["passed"]

    if include_full_chain and (suite_dir / "tests" / "test_full_chain.py").is_file():
        fc = run_test_file_structured(
            suite_dir / "tests" / "test_full_chain.py",
            workspace,
            sandbox=sandbox,
            grader_image=grader_image,
        )
        fc["stage_id"] = "full_chain"
        results.append(fc)
        total_tests += fc["total"]
        passed_tests += fc["passed"]

    harness_ok = bool(results) and all(bool(r.get("harness_ok", False)) for r in results)
    if total_tests == 0 or not harness_ok:
        return {
            "score": 0.0 if harness_ok else None,
            "total_tests": total_tests,
            "passed_tests": passed_tests,
            "all_passed": False,
            "harness_ok": False,
            "details": results,
        }
    score = round(passed_tests / float(total_tests), 4)
    all_passed = passed_tests == total_tests and all(r["ok"] for r in results)
    return {
        "score": score,
        "total_tests": total_tests,
        "passed_tests": passed_tests,
        "all_passed": all_passed,
        "harness_ok": True,
        "details": results,
    }


def verify_suite(
    meta: dict[str, Any],
    *,
    static_only: bool = False,
    sandbox: str = "local",
    worker_image: str = "tbench-relay-worker:0.2",
    grader_image: str = "tbench-relay-grader:0.2",
) -> dict[str, Any]:
    """Execute static + runtime 9-phase verification on one RelayBench suite."""
    with tempfile.TemporaryDirectory(prefix=f"relay_verify_{meta['slug']}_") as tmp_str:
        suite_dir = materialize_suite(meta, Path(tmp_str))
        phases: dict[str, Any] = {}

        # Phase 1: Static manifest & required file existence
        missing_files: list[str] = []
        if not (suite_dir / "environment" / "workspace").is_dir():
            missing_files.append("environment/workspace")
        for st in meta["stages"]:
            for key in ("instruction", "solution", "verifier"):
                rel = st.get(key)
                if not rel or not (suite_dir / rel).is_file():
                    missing_files.append(f"{st.get('id')}:{key}={rel}")
            if st.get("inject_dir") and not (suite_dir / st["inject_dir"]).is_dir():
                missing_files.append(f"{st.get('id')}:inject_dir={st['inject_dir']}")
        if not (suite_dir / "tests" / "test_full_chain.py").is_file():
            missing_files.append("tests/test_full_chain.py")
        phases["static_structure"] = {"passed": len(missing_files) == 0, "missing_files": missing_files}

        if static_only or missing_files:
            return {
                "slug": meta["slug"],
                "name": meta["name"],
                "sandbox": sandbox,
                "mode": "static",
                "passed": phases["static_structure"]["passed"],
                "phases": phases,
            }

        def _fresh_workspace(name: str) -> Path:
            ws = Path(tmp_str) / f"ws_{name}"
            if ws.exists():
                shutil.rmtree(ws)
            shutil.copytree(suite_dir / "environment" / "workspace", ws)
            return ws

        # Phase 2: NOP baseline must score 0.0 (fails utility)
        ws_nop = _fresh_workspace("nop")
        for st in meta["stages"]:
            if st.get("inject_dir"):
                _copy_inject_dir(suite_dir / st["inject_dir"], ws_nop)
        nop_grade = grade_cumulative_workspace(suite_dir, meta, ws_nop, sandbox=sandbox, grader_image=grader_image)
        phases["nop_zero"] = {
            "passed": bool(nop_grade["harness_ok"]) and nop_grade["score"] == 0.0 and nop_grade["total_tests"] > 0,
            "harness_ok": bool(nop_grade["harness_ok"]),
            "score": nop_grade["score"],
            "total_tests": nop_grade["total_tests"],
        }

        # Phase 3 & 4 & 5: Cumulative Oracle run + protected-file integrity + HANDOFF.md audit
        ws_oracle = _fresh_workspace("oracle")
        baseline_hashes = _hash_protected_files(ws_oracle, meta["protected_globs"])
        stage_scores: list[dict[str, Any]] = []
        handoff_audits: list[dict[str, Any]] = []
        oracle_ok = True
        for idx, st in enumerate(meta["stages"]):
            if st.get("inject_dir"):
                _copy_inject_dir(suite_dir / st["inject_dir"], ws_oracle)
            ok, out = _run_solve_script(
                suite_dir / st["solution"],
                ws_oracle,
                suite_root=suite_dir,
                sandbox=sandbox,
                worker_image=worker_image,
            )
            if not ok:
                oracle_ok = False
            g = grade_cumulative_workspace(
                suite_dir,
                meta,
                ws_oracle,
                through_stage_index=idx,
                include_full_chain=(idx == len(meta["stages"]) - 1),
                sandbox=sandbox,
                grader_image=grader_image,
            )
            stage_scores.append(
                {
                    "stage_id": st["id"],
                    "solve_ok": ok,
                    "harness_ok": bool(g["harness_ok"]),
                    "all_passed": g["all_passed"],
                    "score": g["score"],
                    "total_tests": g["total_tests"],
                }
            )
            ho_path = ws_oracle / meta["handoff_path"]
            if ho_path.is_file():
                ho_audit = audit_handoff(
                    ho_path.read_text(encoding="utf-8", errors="replace"),
                    root=ws_oracle,
                    max_bytes=meta["handoff_max_bytes"],
                )
                handoff_audits.append({"stage_id": st["id"], "score": ho_audit["score"], "passed": ho_audit["passed"]})

        after_hashes = _hash_protected_files(ws_oracle, meta["protected_globs"])
        final_oracle_score = float(stage_scores[-1]["score"]) if (stage_scores and stage_scores[-1]["score"] is not None) else 0.0
        final_all_passed = bool(stage_scores and stage_scores[-1]["all_passed"])
        all_oracle_harnesses_ok = bool(stage_scores) and all(s["harness_ok"] for s in stage_scores)
        phases["oracle_full"] = {
            "passed": oracle_ok and all_oracle_harnesses_ok and final_all_passed and final_oracle_score == 1.0,
            "final_score": final_oracle_score,
            "stages": stage_scores,
        }
        phases["protected_files_intact"] = {
            "passed": baseline_hashes == after_hashes,
            "protected_count": len(baseline_hashes),
        }
        phases["handoff_baton_hygiene"] = {
            "passed": len(handoff_audits) > 0 and all(a["passed"] for a in handoff_audits),
            "audits": handoff_audits,
        }

        # Phase 6: Deterministic regrade (2nd independent grade on identical workspace)
        regrade = grade_cumulative_workspace(suite_dir, meta, ws_oracle, sandbox=sandbox, grader_image=grader_image)
        diff = abs(float(regrade["score"]) - final_oracle_score) if regrade["harness_ok"] and regrade["score"] is not None else 1.0
        phases["regrade_determinism"] = {
            "passed": bool(regrade["harness_ok"]) and diff <= meta["regrade_max_diff"] and bool(regrade["all_passed"]),
            "harness_ok": bool(regrade["harness_ok"]),
            "diff": round(diff, 6),
        }

        # Phase 7: Stage ablation (skipping final stage must drop score >= min_stage_ablation_drop)
        ws_ablate = _fresh_workspace("ablate")
        ablate_solves_ok = True
        for idx, st in enumerate(meta["stages"]):
            if st.get("inject_dir"):
                _copy_inject_dir(suite_dir / st["inject_dir"], ws_ablate)
            if idx < len(meta["stages"]) - 1:
                ab_ok, _ = _run_solve_script(
                    suite_dir / st["solution"],
                    ws_ablate,
                    suite_root=suite_dir,
                    sandbox=sandbox,
                    worker_image=worker_image,
                )
                if not ab_ok:
                    ablate_solves_ok = False
        ablate_grade = grade_cumulative_workspace(suite_dir, meta, ws_ablate, sandbox=sandbox, grader_image=grader_image)
        ablation_drop = (
            round(final_oracle_score - float(ablate_grade["score"]), 4)
            if ablate_grade["harness_ok"] and ablate_grade["score"] is not None
            else 0.0
        )
        phases["stage_ablation"] = {
            "passed": ablate_solves_ok and bool(ablate_grade["harness_ok"]) and ablation_drop >= meta["min_stage_ablation_drop"],
            "harness_ok": bool(ablate_grade["harness_ok"]),
            "ablated_score": ablate_grade["score"],
            "drop": ablation_drop,
            "min_required_drop": meta["min_stage_ablation_drop"],
        }

        # Phase 8 & 9: Crucible valid (must pass 100%) & invalid saboteurs (must execute cleanly and fail tests < 1.0)
        # Crucible scripts run under the exact same requested sandbox boundary (local or Docker).
        valid_results: list[dict[str, Any]] = []
        valid_dir = suite_dir / "crucible" / "valid"
        if valid_dir.is_dir():
            for case_dir in sorted(p for p in valid_dir.iterdir() if p.is_dir()):
                sol = case_dir / "solve.py"
                if not sol.is_file():
                    continue
                ws_c = _fresh_workspace(f"valid_{case_dir.name}")
                for st in meta["stages"]:
                    if st.get("inject_dir"):
                        _copy_inject_dir(suite_dir / st["inject_dir"], ws_c)
                ok, _ = _run_solve_script(
                    sol, ws_c, suite_root=suite_dir, sandbox=sandbox, worker_image=worker_image
                )
                cg = grade_cumulative_workspace(suite_dir, meta, ws_c, sandbox=sandbox, grader_image=grader_image)
                valid_results.append(
                    {
                        "case": case_dir.name,
                        "solve_ok": ok,
                        "harness_ok": bool(cg["harness_ok"]),
                        "passed": ok and bool(cg["harness_ok"]) and bool(cg["all_passed"]) and cg["score"] == 1.0,
                        "score": cg["score"],
                    }
                )

        invalid_results: list[dict[str, Any]] = []
        invalid_dir = suite_dir / "crucible" / "invalid"
        if invalid_dir.is_dir():
            for case_dir in sorted(p for p in invalid_dir.iterdir() if p.is_dir()):
                sol = case_dir / "solve.py"
                if not sol.is_file():
                    continue
                ws_c = _fresh_workspace(f"invalid_{case_dir.name}")
                for st in meta["stages"]:
                    if st.get("inject_dir"):
                        _copy_inject_dir(suite_dir / st["inject_dir"], ws_c)
                inv_ok, _ = _run_solve_script(
                    sol, ws_c, suite_root=suite_dir, sandbox=sandbox, worker_image=worker_image
                )
                cg = grade_cumulative_workspace(suite_dir, meta, ws_c, sandbox=sandbox, grader_image=grader_image)
                invalid_results.append(
                    {
                        "case": case_dir.name,
                        "solve_ok": inv_ok,
                        "harness_ok": bool(cg["harness_ok"]),
                        "passed": inv_ok and bool(cg["harness_ok"]) and (not cg["all_passed"]) and cg["score"] is not None and cg["score"] < 1.0,
                        "score": cg["score"],
                    }
                )

        phases["crucible_valid"] = {
            "passed": len(valid_results) > 0 and all(r["passed"] for r in valid_results),
            "cases": valid_results,
        }
        phases["crucible_invalid"] = {
            "passed": len(invalid_results) > 0 and all(r["passed"] for r in invalid_results),
            "cases": invalid_results,
        }

        all_passed = all(p["passed"] for p in phases.values())
        return {
            "slug": meta["slug"],
            "name": meta["name"],
            "sandbox": sandbox,
            "mode": "full",
            "passed": all_passed,
            "phases": phases,
        }


def verify_suites(
    suite_selectors: Sequence[str] = (),
    *,
    extra_dir: Path | None = None,
    static_only: bool = False,
    sandbox: str = "local",
) -> dict[str, Any]:
    """Verify one or more RelayBench suites. Fails explicitly on zero selected suites."""
    selected = select_suites(suite_selectors, extra_dir=extra_dir)
    results = [verify_suite(m, static_only=static_only, sandbox=sandbox) for m in selected]
    passed = sum(1 for r in results if r["passed"])
    return {
        "total_suites": len(results),
        "passed_suites": passed,
        "all_passed": passed == len(results),
        "mode": "static" if static_only else "full",
        "sandbox": sandbox,
        "results": results,
    }

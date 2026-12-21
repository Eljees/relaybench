"""Dynamic RelayBench suite discovery from wheel resources or external directories."""

from __future__ import annotations

import shutil
import tomllib
from collections.abc import Sequence
from importlib import resources
from pathlib import Path
from typing import Any


def _parse_manifest(slug: str, toml_text: str, source_kind: str, fs_path: Path | None = None) -> dict[str, Any]:
    raw = tomllib.loads(toml_text)
    task = raw.get("task") or {}
    relay = raw.get("relay") or {}
    env = raw.get("environment") or {}
    verifier = raw.get("verifier") or {}
    stages = list(relay.get("stages") or [])
    return {
        "slug": slug,
        "name": str(task.get("name") or f"tbench-relay/{slug}"),
        "domain": str(task.get("domain") or "General"),
        "ecosystem_focus": str(task.get("ecosystem_focus") or "Cross-Lab"),
        "description": str(task.get("description") or ""),
        "visibility": "public_reference" if source_kind == "packaged" else "local",
        "source_kind": source_kind,
        "fs_path": str(fs_path) if fs_path is not None else None,
        "schema_version": str(raw.get("schema_version") or "relay-0.1"),
        "topology": str(relay.get("topology") or "sequential"),
        "handoff_path": str(relay.get("handoff_path") or "HANDOFF.md"),
        "handoff_max_bytes": int(relay.get("handoff_max_bytes") or 16_384),
        "min_stage_ablation_drop": float(relay.get("min_stage_ablation_drop") or 0.25),
        "regrade_max_diff": float(relay.get("regrade_max_diff") or 0.0),
        "default_chain": list(relay.get("default_chain") or []),
        "protected_globs": list(env.get("protected_globs") or []),
        "network_mode": str(verifier.get("network_mode") or env.get("network_mode") or "no-network"),
        "stages": stages,
        "stage_count": len(stages),
    }


def discover_suites(extra_dir: Path | None = None) -> list[dict[str, Any]]:
    """Discover all packaged public_reference suites (and optional local suites directory)."""
    suites: list[dict[str, Any]] = []
    seen_slugs: set[str] = set()

    if extra_dir is not None:
        base = extra_dir.resolve()
        if (base / "task.toml").is_file():
            meta = _parse_manifest(base.name, (base / "task.toml").read_text(encoding="utf-8"), "local", base)
            suites.append(meta)
            seen_slugs.add(meta["slug"])
        elif base.is_dir():
            for child in sorted(base.iterdir(), key=lambda p: p.name):
                tf = child / "task.toml"
                if child.is_dir() and tf.is_file():
                    meta = _parse_manifest(child.name, tf.read_text(encoding="utf-8"), "local", child)
                    suites.append(meta)
                    seen_slugs.add(meta["slug"])

    pkg_root = resources.files("tbench_relay").joinpath("suites")
    for entry in sorted(pkg_root.iterdir(), key=lambda p: p.name):
        tf = entry.joinpath("task.toml")
        if entry.is_dir() and tf.is_file() and entry.name not in seen_slugs:
            meta = _parse_manifest(entry.name, tf.read_text(encoding="utf-8"), "packaged", None)
            suites.append(meta)
            seen_slugs.add(meta["slug"])

    suites.sort(key=lambda s: s["slug"])
    return suites


def select_suites(
    suite_selectors: Sequence[str] = (),
    *,
    extra_dir: Path | None = None,
) -> list[dict[str, Any]]:
    """Select suites by slug or path. Raises ValueError on empty match (never silently succeeds)."""
    available = discover_suites(extra_dir=extra_dir)
    if not suite_selectors:
        if not available:
            raise ValueError("No RelayBench suites discovered.")
        return available

    selected: list[dict[str, Any]] = []
    seen: set[str] = set()
    for sel in suite_selectors:
        cand_path = Path(sel)
        if cand_path.is_dir() and (cand_path / "task.toml").is_file():
            meta = _parse_manifest(
                cand_path.resolve().name,
                (cand_path / "task.toml").read_text(encoding="utf-8"),
                "local",
                cand_path.resolve(),
            )
            if meta["slug"] not in seen:
                selected.append(meta)
                seen.add(meta["slug"])
            continue
        match = next(
            (s for s in available if s["slug"] == sel or s["name"] == sel),
            None,
        )
        if match is None:
            known = ", ".join(s["slug"] for s in available)
            raise ValueError(f"Unknown RelayBench suite {sel!r}. Available: {known}")
        if match["slug"] not in seen:
            selected.append(match)
            seen.add(match["slug"])

    if not selected:
        raise ValueError("Empty suite selection; refusing to report empty success.")
    return selected


def materialize_suite(meta: dict[str, Any], dest_dir: Path) -> Path:
    """Copy a packaged or local suite cleanly into a writable temporary directory."""
    target = dest_dir / meta["slug"]
    if target.exists():
        shutil.rmtree(target)
    if meta["source_kind"] == "local" and meta["fs_path"]:
        shutil.copytree(
            Path(meta["fs_path"]),
            target,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache"),
        )
        return target

    pkg_suite = resources.files("tbench_relay").joinpath("suites", meta["slug"])

    def _copy_traversable(src: Any, dst: Path) -> None:
        dst.mkdir(parents=True, exist_ok=True)
        for item in src.iterdir():
            if item.name in {"__pycache__", ".pytest_cache"} or item.name.endswith(".pyc"):
                continue
            out = dst / item.name
            if item.is_dir():
                _copy_traversable(item, out)
            else:
                out.write_bytes(item.read_bytes())

    _copy_traversable(pkg_suite, target)
    return target

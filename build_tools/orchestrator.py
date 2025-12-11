#!/usr/bin/env python3
"""
Distributed Build Orchestrator
Discovers Bazel C++ targets, builds them in parallel, and records telemetry.
Supports content-addressable build caching via cache_manager.
"""

import json
import os
import shutil
import subprocess
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cache_manager

WORKSPACE_ROOT = Path(__file__).resolve().parent.parent
METRICS_FILE = WORKSPACE_ROOT / "build_metrics.json"
BAZEL_PACKAGE = "//services/..."


def find_bazel() -> str:
    """Locate the bazel/bazelisk binary."""
    explicit = os.environ.get("BAZEL_BIN")
    if explicit and shutil.which(explicit):
        return explicit

    for candidate in ("bazel", "bazelisk"):
        path = shutil.which(candidate)
        if path:
            return path

    home_bin = Path.home() / "bin" / "bazel"
    if home_bin.is_file() and os.access(home_bin, os.X_OK):
        return str(home_bin)

    print("ERROR: Could not find bazel or bazelisk on PATH.", file=sys.stderr)
    sys.exit(1)


def discover_targets(bazel: str) -> list[str]:
    """Use `bazel query` to find all cc_binary targets under services/."""
    cmd = [
        bazel, "query",
        f'kind("cc_binary", {BAZEL_PACKAGE})',
        "--output=label",
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, cwd=WORKSPACE_ROOT)
    if result.returncode != 0:
        print(f"ERROR: bazel query failed:\n{result.stderr}", file=sys.stderr)
        sys.exit(1)

    targets = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    return sorted(targets)


def build_target(bazel: str, target: str) -> dict:
    """Build a single Bazel target with cache support, return telemetry data."""
    start = datetime.now(timezone.utc)

    # --- Cache lookup ---
    is_hit, content_hash = cache_manager.lookup(target)

    if is_hit:
        cache_manager.restore(target, content_hash)
        end = datetime.now(timezone.utc)
        duration = (end - start).total_seconds()
        print(f"  \u26a1  {target}  CACHE HIT  ({duration:.4f}s)")
        return {
            "target": target,
            "status": "success",
            "cache": "hit",
            "content_hash": content_hash[:12],
            "start_time": start.isoformat(),
            "end_time": end.isoformat(),
            "duration_seconds": round(duration, 3),
        }

    # --- Cache miss: full Bazel build ---
    result = subprocess.run(
        [bazel, "build", target],
        capture_output=True,
        text=True,
        cwd=WORKSPACE_ROOT,
    )

    end = datetime.now(timezone.utc)
    duration = (end - start).total_seconds()
    status = "success" if result.returncode == 0 else "fail"

    record = {
        "target": target,
        "status": status,
        "cache": "miss",
        "content_hash": content_hash[:12] if content_hash else "",
        "start_time": start.isoformat(),
        "end_time": end.isoformat(),
        "duration_seconds": round(duration, 3),
    }

    if status == "fail":
        record["error"] = result.stderr[-500:] if result.stderr else ""

    if status == "success" and content_hash:
        cache_manager.store(target, content_hash)

    label = "\u2705" if status == "success" else "\u274c"
    print(f"  {label}  {target}  CACHE MISS  ({duration:.2f}s)")

    return record


def load_existing_metrics() -> list[dict]:
    """Load existing metrics from the JSON file, or return an empty list."""
    if METRICS_FILE.exists():
        try:
            with open(METRICS_FILE, "r") as f:
                data = json.load(f)
            if isinstance(data, list):
                return data
        except (json.JSONDecodeError, IOError):
            pass
    return []


def save_metrics(runs: list[dict]) -> None:
    """Write the full metrics history to disk."""
    with open(METRICS_FILE, "w") as f:
        json.dump(runs, f, indent=2)


def main() -> None:
    bazel = find_bazel()
    print(f"Using Bazel: {bazel}")
    print(f"Workspace:   {WORKSPACE_ROOT}\n")

    # --- Discovery ---
    print("Discovering targets...")
    targets = discover_targets(bazel)
    if not targets:
        print("No cc_binary targets found.")
        sys.exit(0)
    print(f"Found {len(targets)} target(s): {', '.join(targets)}\n")

    # --- Parallel Build ---
    print("Building targets in parallel...\n")
    run_start = datetime.now(timezone.utc)
    results: list[dict] = []

    max_workers = min(len(targets), os.cpu_count() or 4)
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = {pool.submit(build_target, bazel, t): t for t in targets}
        for future in as_completed(futures):
            results.append(future.result())

    run_end = datetime.now(timezone.utc)
    total_duration = (run_end - run_start).total_seconds()

    # --- Telemetry ---
    cache_hits = sum(1 for r in results if r.get("cache") == "hit")
    cache_misses = sum(1 for r in results if r.get("cache") == "miss")
    hit_rate = (cache_hits / len(results) * 100) if results else 0

    run_record = {
        "run_id": str(uuid.uuid4())[:8],
        "timestamp": run_start.isoformat(),
        "total_duration_seconds": round(total_duration, 3),
        "targets_built": len(results),
        "targets_passed": sum(1 for r in results if r["status"] == "success"),
        "targets_failed": sum(1 for r in results if r["status"] == "fail"),
        "cache_hits": cache_hits,
        "cache_misses": cache_misses,
        "cache_hit_rate_pct": round(hit_rate, 1),
        "builds": sorted(results, key=lambda r: r["target"]),
    }

    history = load_existing_metrics()
    history.append(run_record)
    save_metrics(history)

    # --- Summary ---
    passed = run_record["targets_passed"]
    failed = run_record["targets_failed"]
    cs = cache_manager.cache_stats()
    print(f"\n{'='*55}")
    print(f"  Run {run_record['run_id']} complete in {total_duration:.2f}s")
    print(f"  Passed: {passed}  |  Failed: {failed}  |  Total: {len(results)}")
    print(f"  Cache:  {cache_hits} hits, {cache_misses} misses  ({hit_rate:.0f}% hit rate)")
    print(f"  Cache store: {cs['entries']} artifacts, {cs['total_size_mb']} MB")
    print(f"  Metrics saved to {METRICS_FILE.name}")
    print(f"{'='*55}\n")

    if failed > 0:
        sys.exit(1)


if __name__ == "__main__":
    main()

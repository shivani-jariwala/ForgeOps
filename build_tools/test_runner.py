#!/usr/bin/env python3
"""
Dependency-Aware Test Runner
Given a list of modified files, traverses the dependency graph to identify
affected services and runs tests only for those, skipping the rest.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Set

WORKSPACE_ROOT = Path(__file__).resolve().parent.parent
DEP_GRAPH_FILE = WORKSPACE_ROOT / "dependency_graph.json"
METRICS_FILE = WORKSPACE_ROOT / "build_metrics.json"


def find_bazel() -> str:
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
    print("ERROR: Could not find bazel.", file=sys.stderr)
    sys.exit(1)


def load_dep_graph() -> Dict[str, List[str]]:
    if not DEP_GRAPH_FILE.exists():
        print(f"ERROR: {DEP_GRAPH_FILE} not found.", file=sys.stderr)
        sys.exit(1)
    with open(DEP_GRAPH_FILE) as f:
        graph = json.load(f)
    graph.pop("_comment", None)
    return graph


def resolve_affected_targets(modified_files: List[str], graph: Dict[str, List[str]]) -> Set[str]:
    """Walk the dependency graph and collect all targets affected by modified files."""
    affected: Set[str] = set()
    for modified in modified_files:
        normalized = modified.lstrip("./")
        if normalized in graph:
            affected.update(graph[normalized])
        else:
            print(f"  [warn] '{normalized}' not in dependency graph, skipping.")
    return affected


def discover_all_targets(bazel: str) -> List[str]:
    result = subprocess.run(
        [bazel, "query", 'kind("cc_binary", //services/...)', "--output=label"],
        capture_output=True, text=True, cwd=WORKSPACE_ROOT,
    )
    if result.returncode != 0:
        print(f"ERROR: bazel query failed:\n{result.stderr}", file=sys.stderr)
        sys.exit(1)
    return sorted(line.strip() for line in result.stdout.splitlines() if line.strip())


def estimate_build_time(target: str) -> float:
    """Look up average build duration for a target from historical metrics."""
    if not METRICS_FILE.exists():
        return 1.5  # reasonable default
    try:
        with open(METRICS_FILE) as f:
            runs = json.load(f)
    except (json.JSONDecodeError, IOError):
        return 1.5

    durations = []
    for run in runs:
        for build in run.get("builds", []):
            if build["target"] == target and build.get("cache") != "hit":
                durations.append(build["duration_seconds"])
    return sum(durations) / len(durations) if durations else 1.5


def run_target_test(bazel: str, target: str) -> dict:
    """Build and run a target as a test. Returns result dict."""
    start = time.monotonic()

    build_result = subprocess.run(
        [bazel, "build", target],
        capture_output=True, text=True, cwd=WORKSPACE_ROOT,
    )

    if build_result.returncode != 0:
        duration = time.monotonic() - start
        return {"target": target, "status": "build_failed", "duration": round(duration, 3)}

    binary = target.split(":")[-1]
    bin_path = WORKSPACE_ROOT / "bazel-bin" / "services" / binary

    run_result = subprocess.run(
        [str(bin_path)], capture_output=True, text=True, timeout=10,
    )

    duration = time.monotonic() - start
    status = "passed" if run_result.returncode == 0 else "failed"

    return {"target": target, "status": status, "duration": round(duration, 3)}


def print_summary(
    modified_files: List[str],
    all_targets: List[str],
    affected: Set[str],
    results: List[dict],
    skipped: List[str],
    time_saved: float,
):
    skipped_set = set(skipped)
    w = 55

    print(f"\n{'=' * w}")
    print("  DEPENDENCY-AWARE TEST RESULTS")
    print(f"{'=' * w}")

    print(f"\n  Modified files:")
    for f in modified_files:
        print(f"    \u2022 {f}")

    print(f"\n  Affected targets ({len(affected)}):")
    for t in sorted(affected):
        print(f"    \u27a1 {t}")

    print(f"\n  Skipped targets ({len(skipped)}):")
    for t in sorted(skipped):
        print(f"    \u23e9 {t}")

    print(f"\n  {'─' * (w - 2)}")
    print(f"  Test Results:")
    for r in results:
        icon = "\u2705" if r["status"] == "passed" else "\u274c"
        print(f"    {icon} {r['target']}  ({r['duration']:.3f}s)  [{r['status']}]")

    total_test_time = sum(r["duration"] for r in results)
    passed = sum(1 for r in results if r["status"] == "passed")
    failed = len(results) - passed

    print(f"\n  {'─' * (w - 2)}")
    print(f"  Total targets:     {len(all_targets)}")
    print(f"  Tested:            {len(results)}")
    print(f"  Skipped:           {len(skipped)}")
    print(f"  Passed:            {passed}")
    print(f"  Failed:            {failed}")
    print(f"  Test time:         {total_test_time:.3f}s")
    print(f"  Est. time saved:   {time_saved:.3f}s")
    print(f"{'=' * w}\n")

    return {
        "modified_files": modified_files,
        "total_targets": len(all_targets),
        "tested": len(results),
        "skipped": len(skipped),
        "passed": passed,
        "failed": failed,
        "test_duration_seconds": round(total_test_time, 3),
        "estimated_time_saved_seconds": round(time_saved, 3),
    }


def main():
    parser = argparse.ArgumentParser(description="Dependency-aware selective test runner")
    parser.add_argument(
        "--modified", nargs="+", required=True,
        help="List of modified file paths (relative to workspace root)",
    )
    args = parser.parse_args()

    bazel = find_bazel()
    graph = load_dep_graph()

    print(f"Using Bazel: {bazel}")
    print(f"Dep graph:   {DEP_GRAPH_FILE.name}\n")

    # --- Resolve affected targets ---
    print("Resolving dependencies...")
    all_targets = discover_all_targets(bazel)
    affected = resolve_affected_targets(args.modified, graph)

    if not affected:
        print("\nNo targets affected by the modified files. Nothing to test.")
        sys.exit(0)

    skipped = [t for t in all_targets if t not in affected]

    # --- Estimate time saved ---
    time_saved = sum(estimate_build_time(t) for t in skipped)

    # --- Run tests for affected targets ---
    print(f"\nRunning tests for {len(affected)} affected target(s)...\n")
    results = []
    for target in sorted(affected):
        result = run_target_test(bazel, target)
        icon = "\u2705" if result["status"] == "passed" else "\u274c"
        print(f"  {icon}  {result['target']}  ({result['duration']:.3f}s)")
        results.append(result)

    # --- Summary ---
    summary = print_summary(args.modified, all_targets, affected, results, skipped, time_saved)

    # --- Save test results to metrics ---
    test_record = {
        "type": "test_run",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        **summary,
    }
    metrics_path = WORKSPACE_ROOT / "test_metrics.json"
    history = []
    if metrics_path.exists():
        try:
            with open(metrics_path) as f:
                history = json.load(f)
        except (json.JSONDecodeError, IOError):
            pass
    history.append(test_record)
    with open(metrics_path, "w") as f:
        json.dump(history, f, indent=2)

    if summary["failed"] > 0:
        sys.exit(1)


if __name__ == "__main__":
    main()

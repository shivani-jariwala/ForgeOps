#!/usr/bin/env python3
"""
ForgeOps Build Dashboard
Live terminal UI displaying build telemetry, cache performance,
and dependency-aware test selection metrics.
"""

import json
import time
from datetime import datetime
from pathlib import Path
from typing import List

from rich.console import Console
from rich.layout import Layout
from rich.live import Live
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

WORKSPACE_ROOT = Path(__file__).resolve().parent.parent
BUILD_METRICS = WORKSPACE_ROOT / "build_metrics.json"
TEST_METRICS = WORKSPACE_ROOT / "test_metrics.json"
REFRESH_INTERVAL = 2


def _load_json(path: Path) -> list:
    if not path.exists():
        return []
    try:
        with open(path, "r") as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except (json.JSONDecodeError, IOError):
        return []


def load_build_metrics() -> list:
    return _load_json(BUILD_METRICS)


def load_test_metrics() -> list:
    return _load_json(TEST_METRICS)


# ──────────────────────────────────────────────────────────────────
# Header
# ──────────────────────────────────────────────────────────────────

def render_header() -> Panel:
    title = Text("ForgeOps Build Dashboard", style="bold cyan")
    subtitle = Text(
        f"  refreshing every {REFRESH_INTERVAL}s  |  Ctrl+C to exit",
        style="dim",
    )
    return Panel(
        Text.assemble(title, "\n", subtitle),
        style="bright_blue",
        padding=(0, 2),
    )


# ──────────────────────────────────────────────────────────────────
# Build Summary (left)
# ──────────────────────────────────────────────────────────────────

def render_build_summary(runs: list) -> Panel:
    if not runs:
        return Panel(
            "[dim]No build data yet.[/dim]",
            title="Build Summary",
            border_style="yellow",
        )

    all_builds = [b for r in runs for b in r.get("builds", [])]
    total_targets = len(all_builds)
    passed = sum(1 for b in all_builds if b["status"] == "success")
    failed = total_targets - passed
    pass_rate = (passed / total_targets * 100) if total_targets else 0

    durations = [b["duration_seconds"] for b in all_builds]
    avg_dur = sum(durations) / len(durations) if durations else 0
    min_dur = min(durations) if durations else 0
    max_dur = max(durations) if durations else 0

    run_durs = [r["total_duration_seconds"] for r in runs]
    avg_run = sum(run_durs) / len(run_durs) if run_durs else 0

    pr_style = "[green]" if pass_rate == 100 else "[yellow]"
    fl_style = "[green]" if failed == 0 else "[red]"

    grid = Table.grid(padding=(0, 2))
    grid.add_column(style="bold white", justify="right")
    grid.add_column(style="cyan")

    grid.add_row("Total Runs:",      str(len(runs)))
    grid.add_row("Targets Built:",   str(total_targets))
    grid.add_row("Pass Rate:",       f"{pr_style}{pass_rate:.1f}%[/]")
    grid.add_row("Failed:",          f"{fl_style}{failed}[/]")
    grid.add_row("Avg Compile:",     f"{avg_dur:.3f}s")
    grid.add_row("Min / Max:",       f"{min_dur:.3f}s / {max_dur:.3f}s")
    grid.add_row("Avg Run:",         f"{avg_run:.3f}s")

    return Panel(grid, title="Build Summary", border_style="green", padding=(1, 1))


# ──────────────────────────────────────────────────────────────────
# Optimization Metrics (right)
# ──────────────────────────────────────────────────────────────────

def render_optimization_panel(build_runs: list, test_runs: list) -> Panel:
    grid = Table.grid(padding=(0, 2))
    grid.add_column(style="bold white", justify="right")
    grid.add_column(style="cyan")

    # --- Cache metrics ---
    total_hits = sum(r.get("cache_hits", 0) for r in build_runs)
    total_misses = sum(r.get("cache_misses", 0) for r in build_runs)
    total_cache = total_hits + total_misses
    overall_hit_rate = (total_hits / total_cache * 100) if total_cache else 0

    hit_durations = [
        b["duration_seconds"]
        for r in build_runs for b in r.get("builds", [])
        if b.get("cache") == "hit"
    ]
    miss_durations = [
        b["duration_seconds"]
        for r in build_runs for b in r.get("builds", [])
        if b.get("cache") == "miss"
    ]
    avg_hit = sum(hit_durations) / len(hit_durations) if hit_durations else 0
    avg_miss = sum(miss_durations) / len(miss_durations) if miss_durations else 0

    hr_style = "[green]" if overall_hit_rate >= 50 else "[yellow]"

    grid.add_row("", "[bold underline]Build Cache[/]")
    grid.add_row("Hit Rate:",       f"{hr_style}{overall_hit_rate:.1f}%[/]")
    grid.add_row("Hits / Misses:",  f"{total_hits} / {total_misses}")
    grid.add_row("Avg Hit Time:",   f"[green]{avg_hit:.4f}s[/]")
    grid.add_row("Avg Miss Time:",  f"[yellow]{avg_miss:.3f}s[/]")

    # --- Test selection metrics ---
    total_time_saved = sum(r.get("estimated_time_saved_seconds", 0) for r in test_runs)
    total_tested = sum(r.get("tested", 0) for r in test_runs)
    total_skipped = sum(r.get("skipped", 0) for r in test_runs)
    total_test_targets = total_tested + total_skipped
    skip_rate = (total_skipped / total_test_targets * 100) if total_test_targets else 0

    grid.add_row("", "")
    grid.add_row("", "[bold underline]Test Selection[/]")
    grid.add_row("Test Runs:",      str(len(test_runs)))
    grid.add_row("Skip Rate:",      f"[green]{skip_rate:.1f}%[/]" if skip_rate > 0 else "[dim]0%[/]")
    grid.add_row("Time Saved:",     f"[green]{total_time_saved:.3f}s[/]")

    return Panel(grid, title="Optimizations", border_style="bright_cyan", padding=(1, 1))


# ──────────────────────────────────────────────────────────────────
# Build History Table
# ──────────────────────────────────────────────────────────────────

def render_build_history(runs: list) -> Panel:
    table = Table(expand=True, row_styles=["", "dim"])
    table.add_column("Run", style="bold magenta", width=10)
    table.add_column("Time", style="white")
    table.add_column("Tgts", justify="center")
    table.add_column("Pass", justify="center", style="green")
    table.add_column("Fail", justify="center", style="red")
    table.add_column("Cache", justify="center")
    table.add_column("Dur", justify="right", style="cyan")

    if not runs:
        table.add_row("—", "—", "—", "—", "—", "—", "—")
        return Panel(table, title="Build History", border_style="blue")

    for run in reversed(runs[-8:]):
        try:
            ts = datetime.fromisoformat(run["timestamp"]).strftime("%H:%M:%S")
        except (ValueError, TypeError, KeyError):
            ts = "—"

        hits = run.get("cache_hits", 0)
        misses = run.get("cache_misses", 0)
        if hits + misses > 0:
            rate = hits / (hits + misses) * 100
            cache_str = f"{rate:.0f}%"
        else:
            cache_str = "—"

        table.add_row(
            run.get("run_id", "?"),
            ts,
            str(run.get("targets_built", 0)),
            str(run.get("targets_passed", 0)),
            str(run.get("targets_failed", 0)),
            cache_str,
            f"{run.get('total_duration_seconds', 0):.3f}s",
        )

    return Panel(table, title="Build History", border_style="blue")


# ──────────────────────────────────────────────────────────────────
# Target Breakdown Table
# ──────────────────────────────────────────────────────────────────

def render_target_breakdown(runs: list) -> Panel:
    table = Table(expand=True)
    table.add_column("Target", style="bold white")
    table.add_column("Status", justify="center")
    table.add_column("Cache", justify="center")
    table.add_column("Dur", justify="right", style="cyan")
    table.add_column("Run", style="dim magenta")

    if not runs:
        table.add_row("—", "—", "—", "—", "—")
        return Panel(table, title="Target Breakdown", border_style="magenta")

    for run in reversed(runs[-4:]):
        run_id = run.get("run_id", "?")
        for build in run.get("builds", []):
            name = build["target"].replace("//services:", "")
            status_badge = "[green]PASS[/]" if build["status"] == "success" else "[red]FAIL[/]"

            cache_val = build.get("cache", "—")
            if cache_val == "hit":
                cache_badge = "[green]\u26a1 HIT[/]"
            elif cache_val == "miss":
                cache_badge = "[yellow]MISS[/]"
            else:
                cache_badge = "—"

            table.add_row(
                name,
                status_badge,
                cache_badge,
                f"{build['duration_seconds']:.3f}s",
                run_id,
            )

    return Panel(table, title="Target Breakdown", border_style="magenta")


# ──────────────────────────────────────────────────────────────────
# Test Selection History
# ──────────────────────────────────────────────────────────────────

def render_test_history(test_runs: list) -> Panel:
    table = Table(expand=True, row_styles=["", "dim"])
    table.add_column("Modified Files", style="white", ratio=3)
    table.add_column("Tested", justify="center", style="cyan")
    table.add_column("Skipped", justify="center", style="green")
    table.add_column("Passed", justify="center", style="green")
    table.add_column("Failed", justify="center", style="red")
    table.add_column("Duration", justify="right", style="cyan")
    table.add_column("Saved", justify="right", style="bright_green")

    if not test_runs:
        table.add_row("No test runs yet", "—", "—", "—", "—", "—", "—")
        return Panel(table, title="Test Selection History", border_style="bright_yellow")

    for run in reversed(test_runs[-6:]):
        files = ", ".join(
            f.replace("services/", "").replace("common/", "")
            for f in run.get("modified_files", [])
        )
        table.add_row(
            files,
            str(run.get("tested", 0)),
            str(run.get("skipped", 0)),
            str(run.get("passed", 0)),
            str(run.get("failed", 0)),
            f"{run.get('test_duration_seconds', 0):.3f}s",
            f"{run.get('estimated_time_saved_seconds', 0):.3f}s",
        )

    return Panel(table, title="Test Selection History", border_style="bright_yellow")


# ──────────────────────────────────────────────────────────────────
# Layout Assembly
# ──────────────────────────────────────────────────────────────────

def build_dashboard() -> Layout:
    build_runs = load_build_metrics()
    test_runs = load_test_metrics()

    layout = Layout()
    layout.split_column(
        Layout(name="header", size=4),
        Layout(name="top_panels", size=14),
        Layout(name="mid_tables"),
        Layout(name="test_history", size=10),
    )

    layout["top_panels"].split_row(
        Layout(name="build_summary"),
        Layout(name="optimizations"),
    )

    layout["mid_tables"].split_row(
        Layout(name="build_history"),
        Layout(name="target_breakdown"),
    )

    layout["header"].update(render_header())
    layout["build_summary"].update(render_build_summary(build_runs))
    layout["optimizations"].update(render_optimization_panel(build_runs, test_runs))
    layout["build_history"].update(render_build_history(build_runs))
    layout["target_breakdown"].update(render_target_breakdown(build_runs))
    layout["test_history"].update(render_test_history(test_runs))

    return layout


def main() -> None:
    console = Console()
    console.print("[dim]Starting dashboard... press Ctrl+C to exit.[/dim]\n")

    try:
        with Live(build_dashboard(), console=console, refresh_per_second=1, screen=True) as live:
            while True:
                time.sleep(REFRESH_INTERVAL)
                live.update(build_dashboard())
    except KeyboardInterrupt:
        console.print("\n[dim]Dashboard stopped.[/dim]")


if __name__ == "__main__":
    main()

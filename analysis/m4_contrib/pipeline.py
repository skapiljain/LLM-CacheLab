"""End-to-end M4 analysis pipeline for LLM-CacheLab."""

import csv
from pathlib import Path

from analysis.m4_contrib.pairing import collect_runs, pair_runs
from analysis.m4_contrib.parser import load_trace_manifest
from analysis.m4_contrib.plotting import plot_context_vs_mpki, plot_paired_speedup

DEFAULT_RUN_IDS = (
    "short-baseline-p01",
    "short-off-p01",
    "long-baseline-p01",
    "long-off-p01",
)

SUMMARY_FIELDS = (
    "run_id",
    "trace_id",
    "sha256",
    "source",
    "model_id",
    "prompt_id",
    "context_tokens",
    "window",
    "complete_measured_tokens",
    "variant",
    "simulator_commit",
    "simulator_patch_sha256",
    "requested_warmup_instructions",
    "warmup_instructions",
    "requested_measured_instructions",
    "measured_instructions",
    "cycles",
    "cache_level",
    "demand_accesses",
    "demand_misses",
    "demand_miss_rate",
    "ipc",
    "demand_mpki",
    "cycles_per_token",
    "demand_misses_per_token",
    "counter_note",
    "raw_log",
    "stats_path",
)

PAIR_FIELDS = (
    "trace_id",
    "sha256",
    "context_tokens",
    "baseline_run_id",
    "off_run_id",
    "baseline_cycles",
    "off_cycles",
    "off_speedup",
    "baseline_ipc",
    "off_ipc",
    "baseline_mpki",
    "off_mpki",
)


def _write_csv(path, fields, rows):
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    pending = target.with_suffix(".tmp")
    with pending.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fields, extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    pending.replace(target)


def _discover_run_ids(raw_dir):
    raw_path = Path(raw_dir)
    if not raw_path.exists():
        return []
    return sorted(entry.name for entry in raw_path.iterdir() if entry.is_dir())


def run_pipeline(
    raw_dir=Path("results/raw"),
    manifest_path=Path("traces/manifest.csv"),
    output_dir=Path("results/m4_analysis"),
    plots_dir=Path("plots/m4_analysis"),
    run_ids=DEFAULT_RUN_IDS,
    discover_all=False,
    verify_checksums=True,
):
    """Execute log parsing, validation, CSV generation, and Matplotlib graph generation."""
    raw_path = Path(raw_dir)
    out_path = Path(output_dir)
    plot_root = Path(plots_dir)

    selected_ids = tuple(_discover_run_ids(raw_path) if discover_all else run_ids)
    manifest = load_trace_manifest(manifest_path)

    rows, configs, collect_issues = collect_runs(
        raw_path,
        selected_ids,
        manifest=manifest,
        verify_checksums=verify_checksums,
    )
    pairs, pair_issues = pair_runs(rows, configs)
    issues = [*collect_issues, *pair_issues]

    summary_csv = out_path / "summary.csv"
    pairs_csv = out_path / "pairs.csv"
    validation_txt = out_path / "validation.txt"

    _write_csv(summary_csv, SUMMARY_FIELDS, rows)
    _write_csv(pairs_csv, PAIR_FIELDS, pairs)

    mpki_plot = plot_context_vs_mpki(summary_csv, plot_root / "context_vs_llc_mpki.png")
    speedup_plot = plot_paired_speedup(pairs_csv, plot_root / "prefetch_speedup.png")

    summary_line = f"{len(rows)}/{len(selected_ids)} verified runs, {len(pairs)} matched pairs"
    validation_lines = [summary_line, *issues]
    out_path.mkdir(parents=True, exist_ok=True)
    validation_txt.write_text("\n".join(validation_lines) + "\n", encoding="utf-8")

    return {
        "verified_runs": rows,
        "requested_run_ids": selected_ids,
        "pairs": pairs,
        "issues": issues,
        "summary_csv": summary_csv,
        "pairs_csv": pairs_csv,
        "validation_txt": validation_txt,
        "mpki_plot": mpki_plot,
        "speedup_plot": speedup_plot,
    }

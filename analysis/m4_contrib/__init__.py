"""Shreya's M4 LLM-CacheLab Python performance analysis package."""

from analysis.m4_contrib.metrics import (
    compute_ipc,
    compute_llc_capacity_speedup,
    compute_miss_rate,
    compute_mpki,
    compute_paired_speedup,
    enrich_run_metrics,
)
from analysis.m4_contrib.pairing import pair_llc_capacity_runs, pair_runs
from analysis.m4_contrib.parser import (
    infer_prefetch_variant,
    load_trace_manifest,
    parse_champsim_outputs,
    read_verified_attempt,
)
from analysis.m4_contrib.pipeline import DEFAULT_RUN_IDS, run_pipeline
from analysis.m4_contrib.plotting import plot_context_vs_mpki, plot_paired_speedup

__all__ = [
    "DEFAULT_RUN_IDS",
    "compute_ipc",
    "compute_llc_capacity_speedup",
    "compute_miss_rate",
    "compute_mpki",
    "compute_paired_speedup",
    "enrich_run_metrics",
    "infer_prefetch_variant",
    "load_trace_manifest",
    "pair_llc_capacity_runs",
    "pair_runs",
    "parse_champsim_outputs",
    "plot_context_vs_mpki",
    "plot_paired_speedup",
    "read_verified_attempt",
    "run_pipeline",
]

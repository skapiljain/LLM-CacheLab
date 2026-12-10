"""Run collection, duplicate detection, and trace-pair matching."""

from pathlib import Path

from analysis.m4_contrib.metrics import (
    compute_llc_capacity_speedup,
    compute_paired_speedup,
    enrich_run_metrics,
)
from analysis.m4_contrib.parser import read_verified_attempt


def collect_runs(raw_dir, run_ids, manifest=None, cache="LLC", verify_checksums=True):
    """Scan attempt directories for each requested run_id, detecting duplicates and errors."""
    raw_path = Path(raw_dir)
    rows = []
    configs = {}
    issues = []
    seen_run_ids = set()

    for run_id in run_ids:
        if run_id in seen_run_ids:
            issues.append(f"{run_id}: duplicate run ID in requested run list")
            continue
        seen_run_ids.add(run_id)

        run_dir = raw_path / run_id
        if not run_dir.exists():
            issues.append(f"{run_id}: missing raw run directory ({run_dir.as_posix()})")
            continue

        attempts = sorted(run_dir.glob("attempt-*"))
        if not attempts:
            issues.append(f"{run_id}: no attempt directories found")
            continue

        verified = []
        for attempt_dir in attempts:
            try:
                details, config = read_verified_attempt(
                    attempt_dir,
                    manifest=manifest,
                    cache=cache,
                    verify_checksums=verify_checksums,
                )
                if details.get("source") != "real_decode" or not int(details.get("context_tokens") or 0):
                    raise ValueError("pilot analysis requires source='real_decode' and positive context_tokens")
                enriched = enrich_run_metrics(details)
                verified.append((enriched, config))
            except (OSError, KeyError, IndexError, TypeError, ValueError) as exc:
                issues.append(f"{attempt_dir.as_posix()}: {exc}")

        if not verified:
            issues.append(f"{run_id}: no verified attempt available")
            continue

        if len(verified) > 1:
            issues.append(
                f"{run_id}: duplicate valid attempts ({len(verified)}); selected {verified[0][0]['attempt_dir']}"
            )

        selected_row, selected_config = verified[0]
        if selected_row.get("counter_note"):
            issues.append(f"{run_id}: {selected_row['counter_note']}")

        rows.append(selected_row)
        configs[run_id] = selected_config

    return rows, configs, issues


def pair_runs(rows, configs):
    """Match baseline and prefetch-off runs by trace ID, hash, and window, validating pairs."""
    by_trace_variant = {}
    issues = []
    pairs = []

    for row in rows:
        key = (row["trace_id"], row["variant"])
        if key in by_trace_variant:
            issues.append(
                f"{row['trace_id']} ({row['variant']}): duplicate run for same trace and variant "
                f"({by_trace_variant[key]['run_id']} and {row['run_id']})"
            )
            continue
        by_trace_variant[key] = row

    trace_ids = sorted(
        {row["trace_id"] for row in rows},
        key=lambda tid: (int(by_trace_variant.get((tid, "baseline"), by_trace_variant.get((tid, "off")))["context_tokens"]), tid),
    )

    for trace_id in trace_ids:
        baseline = by_trace_variant.get((trace_id, "baseline"))
        off = by_trace_variant.get((trace_id, "off"))
        if baseline is None or off is None:
            present = "baseline" if baseline is not None else "off"
            missing = "off" if baseline is not None else "baseline"
            issues.append(f"{trace_id}: missing {missing} run (only {present} found); cannot pair")
            continue

        base_id = baseline["run_id"]
        off_id = off["run_id"]
        try:
            ratio = compute_paired_speedup(
                baseline,
                off,
                baseline_config=configs.get(base_id),
                off_config=configs.get(off_id),
            )
        except (KeyError, ValueError) as exc:
            issues.append(f"{trace_id} ({base_id} vs {off_id}): invalid pair ({exc})")
            continue

        pairs.append({
            "trace_id": trace_id,
            "sha256": baseline["sha256"],
            "context_tokens": baseline["context_tokens"],
            "baseline_run_id": base_id,
            "off_run_id": off_id,
            "baseline_cycles": baseline["cycles"],
            "off_cycles": off["cycles"],
            "off_speedup": ratio,
            "baseline_ipc": baseline["ipc"],
            "off_ipc": off["ipc"],
            "baseline_mpki": baseline["demand_mpki"],
            "off_mpki": off["demand_mpki"],
        })

    return pairs, issues


def pair_llc_capacity_runs(rows, configs):
    """Match 3 MiB baseline and 6 MiB llc-large runs by trace ID, hash, and window."""
    by_trace_variant = {}
    issues = []
    pairs = []

    for row in rows:
        key = (row["trace_id"], row["variant"])
        if key in by_trace_variant:
            issues.append(
                f"{row['trace_id']} ({row['variant']}): duplicate run for same trace and variant "
                f"({by_trace_variant[key]['run_id']} and {row['run_id']})"
            )
            continue
        by_trace_variant[key] = row

    trace_ids = sorted(
        {row["trace_id"] for row in rows},
        key=lambda tid: (
            int(by_trace_variant.get((tid, "baseline"), by_trace_variant.get((tid, "llc-large")))["context_tokens"]),
            tid,
        ),
    )

    for trace_id in trace_ids:
        baseline = by_trace_variant.get((trace_id, "baseline"))
        large = by_trace_variant.get((trace_id, "llc-large"))
        if baseline is None or large is None:
            present = "baseline" if baseline is not None else "llc-large"
            missing = "llc-large" if baseline is not None else "baseline"
            issues.append(f"{trace_id}: missing {missing} run (only {present} found); cannot pair")
            continue

        base_id = baseline["run_id"]
        large_id = large["run_id"]
        try:
            ratio = compute_llc_capacity_speedup(
                baseline,
                large,
                baseline_config=configs.get(base_id),
                large_llc_config=configs.get(large_id),
            )
        except (KeyError, ValueError) as exc:
            issues.append(f"{trace_id} ({base_id} vs {large_id}): invalid LLC capacity pair ({exc})")
            continue

        pairs.append({
            "trace_id": trace_id,
            "sha256": baseline["sha256"],
            "context_tokens": baseline["context_tokens"],
            "baseline_run_id": base_id,
            "llc_large_run_id": large_id,
            "baseline_llc_mib": baseline.get("llc_capacity_mib", 3.0),
            "llc_large_mib": large.get("llc_capacity_mib", 6.0),
            "baseline_cycles": baseline["cycles"],
            "llc_large_cycles": large["cycles"],
            "llc_large_speedup": ratio,
            "baseline_misses": baseline["demand_misses"],
            "llc_large_misses": large["demand_misses"],
            "baseline_miss_rate": baseline["demand_miss_rate"],
            "llc_large_miss_rate": large["demand_miss_rate"],
            "baseline_mpki": baseline["demand_mpki"],
            "llc_large_mpki": large["demand_mpki"],
            "baseline_ipc": baseline["ipc"],
            "llc_large_ipc": large["ipc"],
        })

    return pairs, issues

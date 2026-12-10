import argparse
from collections import defaultdict
import csv
import math
from pathlib import Path
import sys

import matplotlib
from matplotlib.ticker import FuncFormatter

from analysis.m4_contrib.pairing import collect_runs, pair_llc_capacity_runs
from analysis.m4_contrib.parser import load_trace_manifest
from analysis.m4_contrib.pipeline import SUMMARY_FIELDS

P15_LLC_RUN_IDS = tuple(
    f"p15-{depth}-{prompt}-{variant}"
    for depth in ("short", "middle", "long")
    for prompt in ("p01", "p02", "p03", "p04", "p05")
    for variant in ("baseline", "llc-large")
)

LLC_SUMMARY_FIELDS = tuple(SUMMARY_FIELDS) + ("llc_sets", "llc_ways", "block_size", "llc_capacity_mib")

LLC_PAIR_FIELDS = (
    "trace_id",
    "sha256",
    "context_tokens",
    "baseline_run_id",
    "llc_large_run_id",
    "baseline_llc_mib",
    "llc_large_mib",
    "baseline_cycles",
    "llc_large_cycles",
    "llc_large_speedup",
    "baseline_misses",
    "llc_large_misses",
    "baseline_miss_rate",
    "llc_large_miss_rate",
    "baseline_mpki",
    "llc_large_mpki",
    "baseline_ipc",
    "llc_large_ipc",
)

CONTEXT_SUMMARY_FIELDS = (
    "context_tokens",
    "pair_count",
    "mean_3mib_cycles",
    "mean_6mib_cycles",
    "mean_3mib_misses",
    "mean_6mib_misses",
    "mean_3mib_mpki",
    "mean_6mib_mpki",
    "mean_3mib_ipc",
    "mean_6mib_ipc",
    "geomean_speedup_6mib_vs_3mib",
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


def _geomean(values):
    """Return geometric mean for positive values; None if unavailable."""
    values = [float(v) for v in values]
    if not values or any(not math.isfinite(v) or v <= 0 for v in values):
        return None
    return math.exp(sum(math.log(v) for v in values) / len(values))


def summarize_by_context(pairs):
    """Aggregate 3 MiB vs. 6 MiB metrics by context length."""
    grouped = defaultdict(list)
    for pair in pairs:
        grouped[int(pair["context_tokens"])].append(pair)

    summary = []
    for depth in sorted(grouped):
        items = grouped[depth]
        n = len(items)
        summary.append({
            "context_tokens": depth,
            "pair_count": n,
            "mean_3mib_cycles": round(sum(int(i["baseline_cycles"]) for i in items) / n, 1),
            "mean_6mib_cycles": round(sum(int(i["llc_large_cycles"]) for i in items) / n, 1),
            "mean_3mib_misses": round(sum(int(i["baseline_misses"]) for i in items) / n, 1),
            "mean_6mib_misses": round(sum(int(i["llc_large_misses"]) for i in items) / n, 1),
            "mean_3mib_mpki": round(sum(float(i["baseline_mpki"]) for i in items) / n, 4),
            "mean_6mib_mpki": round(sum(float(i["llc_large_mpki"]) for i in items) / n, 4),
            "mean_3mib_ipc": round(sum(float(i["baseline_ipc"]) for i in items) / n, 4),
            "mean_6mib_ipc": round(sum(float(i["llc_large_ipc"]) for i in items) / n, 4),
            "geomean_speedup_6mib_vs_3mib": (
                round(value, 6) if (value := _geomean(
                    [float(i["llc_large_speedup"]) for i in items]
                )) is not None else ""
            ),
        })
    return summary


def plot_llc_capacity_comparison(pairs_csv, output_path):
    """Plot 3 MiB vs. 6 MiB cycles, LLC demand misses, and speedup strictly from pairs.csv."""
    with Path(pairs_csv).open("r", encoding="utf-8", newline="") as stream:
        pairs = list(csv.DictReader(stream))
    if not pairs:
        return None

    # Ignore malformed rows rather than crashing the entire plot.
    required = ("context_tokens", "trace_id", "baseline_cycles", "llc_large_cycles",
                "baseline_misses", "llc_large_misses", "llc_large_speedup")
    pairs = [row for row in pairs if all(row.get(key, "") != "" for key in required)]
    if not pairs:
        return None

    pairs.sort(key=lambda r: (int(r["context_tokens"]), r["trace_id"]))
    by_depth = defaultdict(list)
    for row in pairs:
        by_depth[int(row["context_tokens"])].append(row)

    depths = sorted(by_depth)
    mean_3m_cyc = [sum(int(r["baseline_cycles"]) for r in by_depth[d]) / len(by_depth[d]) for d in depths]
    mean_6m_cyc = [sum(int(r["llc_large_cycles"]) for r in by_depth[d]) / len(by_depth[d]) for d in depths]
    mean_3m_miss = [sum(int(r["baseline_misses"]) for r in by_depth[d]) / len(by_depth[d]) for d in depths]
    mean_6m_miss = [sum(int(r["llc_large_misses"]) for r in by_depth[d]) / len(by_depth[d]) for d in depths]

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig = plt.figure(figsize=(11.4, 7.6), dpi=160)
    gs = fig.add_gridspec(2, 2, height_ratios=[1.0, 1.05], hspace=0.42, wspace=0.28)
    fig.subplots_adjust(left=0.09, right=0.97, bottom=0.14, top=0.83)

    ax_cyc = fig.add_subplot(gs[0, 0])
    ax_miss = fig.add_subplot(gs[0, 1])
    ax_spd = fig.add_subplot(gs[1, :])

    x = list(range(len(depths)))
    width = 0.34
    c3 = "#165C80"
    c6 = "#2E8B57"

    b1 = ax_cyc.bar([i - width / 2 for i in x], [v / 1000.0 for v in mean_3m_cyc], width, color=c3, label="3 MiB LLC (4,096 sets)")
    b2 = ax_cyc.bar([i + width / 2 for i in x], [v / 1000.0 for v in mean_6m_cyc], width, color=c6, label="6 MiB LLC (8,192 sets)")
    ax_cyc.set_title("Mean simulated cycles (thousands)", fontsize=10.5, color="#192A32", pad=8)
    ax_cyc.set_ylabel("Cycles (×1,000)")
    ax_cyc.set_xticks(x, [f"{d:,} tok" for d in depths])
    ax_cyc.set_ylim(0, max(max(mean_3m_cyc), max(mean_6m_cyc)) / 1000.0 * 1.24)
    for bar, raw_val in zip(b1, mean_3m_cyc):
        ax_cyc.annotate(f"{raw_val / 1000:.1f}k", (bar.get_x() + bar.get_width() / 2, raw_val / 1000), xytext=(0, 4), textcoords="offset points", ha="center", fontsize=8, color=c3, weight="bold")
    for bar, raw_val in zip(b2, mean_6m_cyc):
        ax_cyc.annotate(f"{raw_val / 1000:.1f}k", (bar.get_x() + bar.get_width() / 2, raw_val / 1000), xytext=(0, 4), textcoords="offset points", ha="center", fontsize=8, color=c6, weight="bold")
    ax_cyc.legend(frameon=False, loc="upper left", fontsize=8.5)

    m1 = ax_miss.bar([i - width / 2 for i in x], mean_3m_miss, width, color=c3, label="3 MiB LLC (4,096 sets)")
    m2 = ax_miss.bar([i + width / 2 for i in x], mean_6m_miss, width, color=c6, label="6 MiB LLC (8,192 sets)")
    ax_miss.set_title("Mean LLC demand misses (900k-inst window)", fontsize=10.5, color="#192A32", pad=8)
    ax_miss.set_ylabel("LLC demand misses")
    ax_miss.set_xticks(x, [f"{d:,} tok" for d in depths])
    ax_miss.set_ylim(0, max(max(mean_3m_miss), max(mean_6m_miss)) * 1.24)
    for bar, raw_val in zip(m1, mean_3m_miss):
        ax_miss.annotate(f"{raw_val:,.0f}", (bar.get_x() + bar.get_width() / 2, raw_val), xytext=(0, 4), textcoords="offset points", ha="center", fontsize=8, color=c3, weight="bold")
    for bar, raw_val in zip(m2, mean_6m_miss):
        ax_miss.annotate(f"{raw_val:,.0f}", (bar.get_x() + bar.get_width() / 2, raw_val), xytext=(0, 4), textcoords="offset points", ha="center", fontsize=8, color=c6, weight="bold")

    ratios = [float(r["llc_large_speedup"]) for r in pairs]
    pos = list(range(len(pairs)))
    labels = [f"{r['trace_id']}\n({int(r['context_tokens']):,})" for r in pairs]
    ax_spd.bar(pos, ratios, width=0.52, color=c6, label="6 MiB LLC speedup (3 MiB cycles / 6 MiB cycles)", zorder=3)
    ax_spd.axhline(1.0, color="#556F7B", linestyle="--", linewidth=1.2, label="3 MiB baseline parity (1.0000×)", zorder=2)
    ax_spd.set_title("Speedup of 6 MiB LLC relative to 3 MiB LLC per matched trace", fontsize=10.5, color="#192A32", pad=8)
    ax_spd.set_ylabel("Speedup (×)")
    ax_spd.set_xticks(pos, labels)
    ax_spd.tick_params(axis="x", labelsize=7.5)
    for tick in ax_spd.get_xticklabels():
        tick.set_rotation(30)
        tick.set_horizontalalignment("right")
    # Dynamic limits keep all measured speedups visible, including meaningful
    # deviations from parity. Include 1.0× for the baseline reference.
    low = min(min(ratios), 1.0)
    high = max(max(ratios), 1.0)
    span = high - low
    pad = max(span * 0.15, 0.002)
    ax_spd.set_ylim(low - pad, high + pad)
    ax_spd.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:.4f}×"))
    for p, val in zip(pos, ratios):
        ax_spd.annotate(f"{val:.4f}×", (p, val), xytext=(0, 5), textcoords="offset points", ha="center", rotation=90, va="bottom", fontsize=7.5, color="#192A32", weight="bold")
    ax_spd.legend(frameon=False, loc="lower left", fontsize=8.5)

    for ax in (ax_cyc, ax_miss, ax_spd):
        ax.grid(axis="y", linewidth=0.7, color="#D9E3E8")
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.spines["left"].set_color("#C8D5DA")
        ax.spines["bottom"].set_color("#C8D5DA")

    fig.text(0.09, 0.93, "Effect of LLC capacity (3 MiB vs. 6 MiB) on LLM decode", size=15.5, weight="bold", color="#192A32")
    fig.text(0.09, 0.885, f"{len(pairs)} matched trace pairs · values computed from validated pairs.csv", size=9.8, color="#465D68")

    dest = Path(output_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(dest)
    plt.close(fig)
    return dest


def run_llc_study(
    raw_dir=Path("results/p15/raw"),
    manifest_path=Path("results/p15/manifest.csv"),
    output_dir=Path("results/m4_llc_study"),
    plots_dir=Path("plots/m4_llc_study"),
    run_ids=P15_LLC_RUN_IDS,
):
    """Run the 3 MiB vs. 6 MiB LLC capacity analysis end-to-end."""
    manifest = load_trace_manifest(manifest_path)
    rows, configs, collect_issues = collect_runs(raw_dir, run_ids, manifest=manifest)
    pairs, pair_issues = pair_llc_capacity_runs(rows, configs)
    issues = [*collect_issues, *pair_issues]
    by_context = summarize_by_context(pairs)

    out_path = Path(output_dir)
    summary_csv = out_path / "summary.csv"
    pairs_csv = out_path / "pairs.csv"
    context_csv = out_path / "capacity_by_context.csv"
    validation_txt = out_path / "validation.txt"

    _write_csv(summary_csv, LLC_SUMMARY_FIELDS, rows)
    _write_csv(pairs_csv, LLC_PAIR_FIELDS, pairs)
    _write_csv(context_csv, CONTEXT_SUMMARY_FIELDS, by_context)

    coverage = f"{len(rows)}/{len(run_ids)} verified runs, {len(pairs)}/{len(run_ids) // 2} matched 3MiB/6MiB pairs"
    if not rows:
        issues.append("No verified run records were collected. Check raw logs, run IDs, and manifest.")
    if not pairs:
        issues.append("No valid matched LLC-capacity pairs were produced; charts and summaries may be empty.")
    validation_txt.write_text("\n".join([coverage, *issues]) + "\n", encoding="utf-8")

    plot_path = plot_llc_capacity_comparison(
        pairs_csv, Path(plots_dir) / "llc_capacity_comparison.png"
    )

    return {
        "verified_runs": rows,
        "pairs": pairs,
        "by_context": by_context,
        "issues": issues,
        "summary_csv": summary_csv,
        "pairs_csv": pairs_csv,
        "context_csv": context_csv,
        "validation_txt": validation_txt,
        "plot_path": plot_path,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", type=Path, default=Path("results/p15/raw"))
    parser.add_argument("--manifest", type=Path, default=Path("results/p15/manifest.csv"))
    parser.add_argument("--output", type=Path, default=Path("results/m4_llc_study"))
    parser.add_argument("--plots", type=Path, default=Path("plots/m4_llc_study"))
    args = parser.parse_args()

    res = run_llc_study(args.raw, args.manifest, args.output, args.plots)
    print(f"Verified runs: {len(res['verified_runs'])}, Matched pairs: {len(res['pairs'])}")
    for row in res["by_context"]:
        print(
            f"  [{row['context_tokens']} tok, n={row['pair_count']}] "
            f"cycles {row['mean_3mib_cycles']} -> {row['mean_6mib_cycles']} | "
            f"misses {row['mean_3mib_misses']} -> {row['mean_6mib_misses']} | "
            f"MPKI {row['mean_3mib_mpki']} -> {row['mean_6mib_mpki']} | "
            f"geomean speedup={row['geomean_speedup_6mib_vs_3mib']}x"
        )
    print(f"Plot: {res['plot_path'].as_posix() if res['plot_path'] else 'none'}")
    if not res["pairs"]:
        print(f"No matched pairs. See {res['validation_txt']} for details.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

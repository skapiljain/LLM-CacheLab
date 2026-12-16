"""Reproducible context-length prefetching study using Shreya's M4 analysis module."""

from collections import defaultdict
import csv
import math
from pathlib import Path

import matplotlib
from matplotlib.ticker import FuncFormatter

from analysis.m4_contrib.pipeline import DEFAULT_RUN_IDS, run_pipeline

P15_PREFETCH_RUN_IDS = tuple(
    f"p15-{depth}-{prompt}-{variant}"
    for depth in ("short", "middle", "long")
    for prompt in ("p01", "p02", "p03", "p04", "p05")
    for variant in ("baseline", "off")
)

COMPARISON_FIELDS = (
    "study_window",
    "context_tokens",
    "pair_count",
    "mean_baseline_cycles",
    "mean_off_cycles",
    "mean_baseline_ipc",
    "mean_off_ipc",
    "mean_baseline_mpki",
    "mean_off_mpki",
    "geomean_off_speedup",
    "geomean_baseline_gain_over_off",
    "mean_cycle_reduction_pct",
)


def _geomean(values):
    return math.exp(sum(math.log(v) for v in values) / len(values))


def _summarize_pairs(study_label, pairs):
    by_depth = defaultdict(list)
    for pair in pairs:
        by_depth[int(pair["context_tokens"])].append(pair)

    rows = []
    for depth in sorted(by_depth):
        group = by_depth[depth]
        base_cycles = [int(item["baseline_cycles"]) for item in group]
        off_cycles = [int(item["off_cycles"]) for item in group]
        base_ipcs = [float(item["baseline_ipc"]) for item in group]
        off_ipcs = [float(item["off_ipc"]) for item in group]
        base_mpkis = [float(item["baseline_mpki"]) for item in group]
        off_mpkis = [float(item["off_mpki"]) for item in group]
        off_speedups = [float(item["off_speedup"]) for item in group]
        baseline_gains = [o / b for b, o in zip(base_cycles, off_cycles)]
        reductions = [100.0 * (o - b) / o for b, o in zip(base_cycles, off_cycles)]

        rows.append({
            "study_window": study_label,
            "context_tokens": depth,
            "pair_count": len(group),
            "mean_baseline_cycles": round(sum(base_cycles) / len(group), 1),
            "mean_off_cycles": round(sum(off_cycles) / len(group), 1),
            "mean_baseline_ipc": round(sum(base_ipcs) / len(group), 4),
            "mean_off_ipc": round(sum(off_ipcs) / len(group), 4),
            "mean_baseline_mpki": round(sum(base_mpkis) / len(group), 4),
            "mean_off_mpki": round(sum(off_mpkis) / len(group), 4),
            "geomean_off_speedup": round(_geomean(off_speedups), 4),
            "geomean_baseline_gain_over_off": round(_geomean(baseline_gains), 4),
            "mean_cycle_reduction_pct": round(sum(reductions) / len(group), 2),
        })
    return rows


def plot_context_benefit(comparison_csv, output_path):
    """Plot prefetching benefit (off_cycles / baseline_cycles) across context lengths."""
    with Path(comparison_csv).open("r", encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    if not rows:
        return None

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.5, 4.4), dpi=160)
    fig.subplots_adjust(left=0.08, right=0.97, bottom=0.18, top=0.76, wspace=0.28)

    styles = {
        "pilot_prefix (p01 setup window)": ("Pilot + 1,024 prefix (p01)", "#556F7B", "s", "--"),
        "p15_token2_decode (5 prompts)": ("P15 token-2 compute (5 prompts)", "#165C80", "o", "-"),
    }

    depths_all = sorted({int(r["context_tokens"]) for r in rows})
    for study, (label, color, marker, linestyle) in styles.items():
        subset = sorted((r for r in rows if r["study_window"] == study), key=lambda r: int(r["context_tokens"]))
        if not subset:
            continue
        depths = [int(r["context_tokens"]) for r in subset]
        gains = [float(r["geomean_baseline_gain_over_off"]) for r in subset]
        reductions = [float(r["mean_cycle_reduction_pct"]) for r in subset]

        ax1.plot(depths, gains, color=color, marker=marker, linestyle=linestyle, linewidth=2.1, markersize=7, label=label)
        ax2.plot(depths, reductions, color=color, marker=marker, linestyle=linestyle, linewidth=2.1, markersize=7, label=label)

        y_off = 9 if "p15" in study else -14
        for d, g, red in zip(depths, gains, reductions):
            ax1.annotate(f"{g:.2f}×", (d, g), xytext=(0, y_off), textcoords="offset points", ha="center", fontsize=8.5, color=color, weight="bold")
            ax2.annotate(f"{red:.1f}%", (d, red), xytext=(0, y_off), textcoords="offset points", ha="center", fontsize=8.5, color=color, weight="bold")

    fig.text(0.08, 0.90, "Does CPU prefetching benefit change with LLM context length?", size=15, weight="bold", color="#192A32")
    fig.text(0.08, 0.83, "Comparison derived strictly from audited ChampSim logs (900,000 measured instructions per run)", size=9.5, color="#465D68")

    for ax, ylabel, title in (
        (ax1, "Baseline speedup over prefetch-off (×)", "Relative speedup (off cycles / baseline cycles)"),
        (ax2, "Simulated cycle reduction (%)", "Cycles saved by enabling prefetching (%)"),
    ):
        ax.set_title(title, fontsize=10.5, color="#192A32", pad=10)
        ax.set_xlabel("Context length (prompt tokens)", labelpad=8)
        ax.set_ylabel(ylabel, labelpad=8)
        ax.set_xticks(depths_all, [f"{d:,}" for d in depths_all])
        ax.set_xlim(min(depths_all) - 220, max(depths_all) + 220)
        ax.grid(axis="y", linewidth=0.7, color="#D9E3E8")
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.spines["left"].set_color("#C8D5DA")
        ax.spines["bottom"].set_color("#C8D5DA")

    ax1.axhline(1.0, color="#93A5AE", linestyle=":", linewidth=1.1)
    ax1.set_ylim(0.95, 1.95)
    ax1.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:.2f}×"))
    ax2.set_ylim(0, 52)
    ax2.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:.0f}%"))
    ax1.legend(frameon=False, loc="upper left", fontsize=8.5)

    dest = Path(output_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(dest)
    plt.close(fig)
    return dest


def main():
    pilot = run_pipeline(
        raw_dir=Path("results/raw"),
        manifest_path=Path("traces/manifest.csv"),
        output_dir=Path("results/m4_analysis"),
        plots_dir=Path("plots/m4_analysis"),
        run_ids=DEFAULT_RUN_IDS,
    )
    ext = run_pipeline(
        raw_dir=Path("results/extension-1024/raw"),
        manifest_path=Path("results/extension-1024/manifest.csv"),
        output_dir=Path("results/m4_study/extension_1024"),
        plots_dir=Path("plots/m4_study/extension_1024"),
        run_ids=("middle-baseline-p01", "middle-off-p01"),
    )
    p15 = run_pipeline(
        raw_dir=Path("results/p15/raw"),
        manifest_path=Path("results/p15/manifest.csv"),
        output_dir=Path("results/m4_study/p15_prefetch"),
        plots_dir=Path("plots/m4_study/p15_prefetch"),
        run_ids=P15_PREFETCH_RUN_IDS,
    )

    summary_rows = [
        *_summarize_pairs("pilot_prefix (p01 setup window)", [*pilot["pairs"], *ext["pairs"]]),
        *_summarize_pairs("p15_token2_decode (5 prompts)", p15["pairs"]),
    ]

    comparison_csv = Path("results/m4_study/context_comparison.csv")
    comparison_csv.parent.mkdir(parents=True, exist_ok=True)
    with comparison_csv.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, COMPARISON_FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(summary_rows)

    benefit_plot = plot_context_benefit(
        comparison_csv, Path("plots/m4_study/prefetch_benefit_by_context.png")
    )

    print(f"Saved comparison table: {comparison_csv.as_posix()}")
    for row in summary_rows:
        print(
            f"  [{row['study_window']}] {row['context_tokens']} tok (n={row['pair_count']}): "
            f"MPKI {row['mean_baseline_mpki']}->{row['mean_off_mpki']}, "
            f"off_speedup={row['geomean_off_speedup']}x, "
            f"baseline_gain={row['geomean_baseline_gain_over_off']}x "
            f"(+{row['mean_cycle_reduction_pct']}% cycles saved)"
        )
    if benefit_plot is not None:
        print(f"Saved comparison plot: {benefit_plot.as_posix()}")
    else:
        print("Skipped comparison plot: no verified matched pairs available.")


if __name__ == "__main__":
    main()

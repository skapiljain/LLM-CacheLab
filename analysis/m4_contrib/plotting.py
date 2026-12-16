"""Matplotlib plots generated strictly from the audited CSV outputs."""

from collections import defaultdict
import csv
from pathlib import Path

import matplotlib
from matplotlib.ticker import FuncFormatter

BASELINE_COLOR = "#165C80"
OFF_COLOR = "#C85A32"
REF_COLOR = "#556F7B"


def _pyplot():
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    return plt


def _read_csv_rows(csv_path):
    with Path(csv_path).open("r", encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def plot_context_vs_mpki(summary_csv, output_path):
    """Plot Graph 1: Context length (prompt tokens) vs LLC demand misses per 1,000 instructions."""
    rows = _read_csv_rows(summary_csv)
    grouped = {}
    for variant in ("baseline", "off"):
        by_depth = defaultdict(list)
        for row in rows:
            if row.get("variant") == variant and row.get("demand_mpki"):
                by_depth[int(row["context_tokens"])].append(float(row["demand_mpki"]))
        if by_depth:
            grouped[variant] = dict(sorted(by_depth.items()))

    if not grouped:
        return None

    plt = _pyplot()
    fig, ax = plt.subplots(figsize=(7.8, 4.8), dpi=160)
    fig.subplots_adjust(left=0.13, right=0.95, bottom=0.16, top=0.80)

    styles = {
        "baseline": ("Baseline prefetching (Berti + Pythia)", BASELINE_COLOR, "o", -15),
        "off": ("Prefetching off (no L1D/L2C prefetcher)", OFF_COLOR, "s", 10),
    }

    all_depths = sorted({depth for by_depth in grouped.values() for depth in by_depth})
    all_mpki = [val for by_depth in grouped.values() for vals in by_depth.values() for val in vals]
    multi_sample = any(len(vals) > 1 for by_depth in grouped.values() for vals in by_depth.values())

    for variant, by_depth in grouped.items():
        label, color, marker, y_offset = styles[variant]
        depths = list(by_depth.keys())
        means = [sum(by_depth[d]) / len(by_depth[d]) for d in depths]
        if multi_sample:
            scatter_x = [d for d in depths for _ in by_depth[d]]
            scatter_y = [val for d in depths for val in by_depth[d]]
            ax.scatter(scatter_x, scatter_y, color=color, marker=marker, s=30, alpha=0.45, zorder=2)
            series_label = f"{label} (mean across prompts)"
        else:
            series_label = label

        ax.plot(depths, means, color=color, marker=marker, linewidth=2.1, markersize=7, label=series_label, zorder=3)
        for depth, mean_val in zip(depths, means):
            ax.annotate(
                f"{mean_val:.2f}",
                (depth, mean_val),
                xytext=(0, y_offset),
                textcoords="offset points",
                ha="center",
                fontsize=9,
                color=color,
                weight="bold",
            )

    fig.text(0.13, 0.91, "Context length vs. LLC demand MPKI", size=16, weight="bold", color="#192A32")
    subtitle = (
        "Mean across prompts with individual prompt points shown (900k-inst windows)"
        if multi_sample
        else "Measured 900,000-instruction decode windows from saved summary CSV"
    )
    fig.text(0.13, 0.845, subtitle, size=10, color="#465D68")
    ax.set_xlabel("Context length (prompt tokens)", labelpad=10)
    ax.set_ylabel("LLC demand misses per 1,000 instructions (MPKI)", labelpad=10)
    ax.set_xticks(all_depths, [f"{depth:,}" for depth in all_depths])
    if len(all_depths) > 1:
        pad = max(160, (max(all_depths) - min(all_depths)) * 0.16)
        ax.set_xlim(min(all_depths) - pad, max(all_depths) + pad)
    else:
        ax.set_xlim(all_depths[0] - 256, all_depths[0] + 256)
    ax.set_ylim(0, max(all_mpki) * 1.28 or 1.0)
    ax.grid(axis="y", linewidth=0.7, color="#D9E3E8")
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color("#C8D5DA")
    ax.spines["bottom"].set_color("#C8D5DA")
    ax.legend(frameon=False, loc="upper left", fontsize=9)

    dest = Path(output_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(dest)
    plt.close(fig)
    return dest


def plot_paired_speedup(pairs_csv, output_path):
    """Plot Graph 2: Baseline vs prefetch-off simulated speedup for each matched trace."""
    pairs = _read_csv_rows(pairs_csv)
    if not pairs:
        return None

    pairs.sort(key=lambda row: (int(row["context_tokens"]), row["trace_id"]))
    many = len(pairs) > 6
    if many:
        labels = [f"{row['trace_id']}\n({int(row['context_tokens']):,})" for row in pairs]
    else:
        labels = [f"{row['trace_id']}\n({int(row['context_tokens']):,} tokens)" for row in pairs]
    ratios = [float(row["off_speedup"]) for row in pairs]
    positions = list(range(len(pairs)))

    plt = _pyplot()
    figsize = (11.2, 5.2) if many else (7.6, 4.6)
    fig, ax = plt.subplots(figsize=figsize, dpi=160)
    fig.subplots_adjust(
        left=0.09 if many else 0.13,
        right=0.97 if many else 0.95,
        bottom=0.25 if many else 0.19,
        top=0.80,
    )

    bars = ax.bar(
        positions,
        ratios,
        width=0.55 if many else 0.45,
        color=BASELINE_COLOR,
        label="Prefetch-off speedup (baseline cycles / off cycles)",
        zorder=3,
    )
    ax.axhline(1.0, color=REF_COLOR, linestyle="--", linewidth=1.3, label="Baseline parity (1.00×)", zorder=2)

    left_margin = 0.09 if many else 0.13
    fig.text(left_margin, 0.91, "Baseline vs. prefetch-off simulated speedup", size=16, weight="bold", color="#192A32")
    fig.text(
        left_margin,
        0.845,
        "Values > 1.00× indicate prefetch-off finished faster; < 1.00× indicates baseline prefetching won",
        size=9.5,
        color="#465D68",
    )
    ax.set_xlabel("Matched decode trace (context length in prompt tokens)", labelpad=10)
    ax.set_ylabel("Simulated speedup (× vs. baseline)", labelpad=10)
    ax.set_xticks(positions, labels)
    if many:
        ax.tick_params(axis="x", labelsize=7.8)
        for tick in ax.get_xticklabels():
            tick.set_rotation(35)
            tick.set_horizontalalignment("right")
    high = max(1.0, *ratios)
    ax.set_ylim(0, max(1.22, high * 1.24))
    ax.yaxis.set_major_formatter(FuncFormatter(lambda value, _: f"{value:.2f}×"))
    ax.grid(axis="y", linewidth=0.7, color="#D9E3E8")
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color("#C8D5DA")
    ax.spines["bottom"].set_color("#C8D5DA")

    for bar, ratio in zip(bars, ratios):
        ax.annotate(
            f"{ratio:.3f}×" if many else f"{ratio:.4f}×",
            (bar.get_x() + bar.get_width() / 2.0, ratio),
            xytext=(0, 5),
            textcoords="offset points",
            ha="center",
            rotation=90 if many else 0,
            va="bottom",
            fontsize=8.0 if many else 9.5,
            color="#192A32",
            weight="bold",
        )

    ax.legend(frameon=False, loc="upper right", fontsize=9)

    dest = Path(output_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(dest)
    plt.close(fig)
    return dest

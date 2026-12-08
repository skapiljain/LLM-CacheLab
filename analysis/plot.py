"""Draw the two pilot figures from the audited CSV tables."""

import argparse
import csv
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter

BLUE = "#165C80"


def rows(path):
    with path.open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def figure(title, subtitle, ylabel):
    fig, ax = plt.subplots(figsize=(7.5, 4.5), dpi=160)
    fig.subplots_adjust(left=0.14, right=0.94, bottom=0.19, top=0.77)
    fig.text(0.14, 0.91, title, size=18, weight="bold", color="#192A32")
    fig.text(0.14, 0.845, subtitle, size=10, color="#465D68")
    ax.set_xlabel("Context length (prompt tokens)", labelpad=10)
    ax.set_ylabel(ylabel, labelpad=10)
    ax.grid(axis="y", linewidth=0.7, color="#D9E3E8")
    ax.spines[["top", "right", "left"]].set_visible(False)
    ax.spines["bottom"].set_color("#C8D5DA")
    ax.tick_params(length=0, pad=6)
    return fig, ax


def render(results, destination):
    destination.mkdir(parents=True, exist_ok=True)
    baseline = [row for row in rows(results / "summary.csv") if row["variant"] == "baseline"]
    per_token = bool(baseline) and all(row["complete_measured_tokens"] for row in baseline)
    field = "demand_misses_per_token" if per_token else "demand_mpki"
    samples = sorted((int(row["context_tokens"]), float(row[field])) for row in baseline if row[field])
    if samples:
        unit = "generated token" if per_token else "1,000 instructions"
        subtitle = "Baseline prefetching · " + ("complete tokens" if per_token else "partial decode windows")
        fig, ax = figure("LLC demand misses by context", subtitle, f"Misses per {unit}")
        depths, misses = zip(*samples)
        ax.scatter(depths, misses, color=BLUE, s=65, zorder=3)
        ax.set_xticks(depths, [f"{depth:,}" for depth in depths])
        ax.set_xlim(min(depths) - 230, max(depths) + 230)
        ax.set_ylim(0, max(misses) * 1.25 or 1)
        for depth, value in samples:
            ax.annotate(f"{value:,.2f}", (depth, value), xytext=(0, 9), textcoords="offset points", ha="center", color=BLUE)
        path = destination / "llc-misses.png"
        fig.savefig(path)
        plt.close(fig)
        print(f"Saved {path.resolve()}")

    pairs = rows(results / "pairs.csv")
    if pairs:
        pairs.sort(key=lambda row: int(row["context_tokens"]))
        fig, ax = figure("Simulated speedup by context", "Prefetching off · baseline fixed at 1.00×", "Speedup vs. baseline")
        ratios = [float(row["off_speedup"]) for row in pairs]
        positions = list(range(len(pairs)))
        ax.axhline(1, color="#556F7B", linestyle="--", linewidth=1.2)
        ax.scatter(positions, ratios, color=BLUE, s=65, zorder=3)
        ax.set_xticks(positions, [f"{int(row['context_tokens']):,}" for row in pairs])
        ax.set_xlim(-0.45, len(pairs) - 0.55)
        low, high = min(1, *ratios), max(1, *ratios)
        pad = max(0.04, (high - low) * 0.3)
        ax.set_ylim(max(0, low - pad), high + pad)
        ax.yaxis.set_major_formatter(FuncFormatter(lambda value, _: f"{value:.2f}×"))
        for position, ratio in zip(positions, ratios):
            ax.annotate(f"{ratio:.4f}×", (position, ratio), xytext=(0, 9), textcoords="offset points", ha="center", color=BLUE)
        path = destination / "prefetch-speedup.png"
        fig.savefig(path)
        plt.close(fig)
        print(f"Saved {path.resolve()}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, default=Path("results"))
    parser.add_argument("--output", type=Path, default=Path("plots"))
    args = parser.parse_args()
    render(args.results, args.output)

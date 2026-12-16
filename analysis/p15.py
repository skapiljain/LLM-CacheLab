"""Regenerate the P15 tables and figures from checksum-verified saved runs."""

import argparse
from collections import defaultdict
import json
from math import exp, log
from pathlib import Path
import random

from analysis.diagnosis import ROOT as DIAGNOSIS, PILOT, audit, read_csv, table
from analysis.report import read_attempt, report
from analysis import roofline
from experiments.run import p15_counters
from experiments.study import SAMPLES, STUDY, VARIANTS

LABELS = {"baseline": "DPC-4 baseline", "off": "Prefetch off",
          "page-blocked": "Berti same page", "llc-large": "6 MiB LLC"}


def selected(parent, run_id):
    failures = []
    for attempt in sorted((parent / run_id).glob("attempt-*")):
        try:
            record, config = read_attempt(attempt)
            evidence = p15_counters(Path(record["raw_log"]), record)
            if any(record[key] != value for key, value in evidence.items()):
                raise ValueError("recorded P15 metrics disagree with raw logs")
            return record, config
        except (OSError, KeyError, ValueError) as error:
            failures.append(str(error))
    raise ValueError(f"{run_id}: no verified P15 run ({'; '.join(failures)})")


def verify_pair(baseline, variant, base_config, variant_config):
    for field in ("sha256", "trace_id", "context_tokens", "window", "warmup_instructions", "measured_instructions",
                  "simulator_commit", "simulator_patch_sha256", "compiler", "region_map_sha256"):
        if baseline[field] != variant[field]:
            raise ValueError(f"{variant['run_id']}: pair differs in {field}")
    expected = json.loads(json.dumps(base_config))
    expected["executable_name"] = variant_config["executable_name"]
    if variant["variant"] == "off":
        for level in ("L1D", "L2C"):
            expected[level]["prefetcher"] = "no"
    elif variant["variant"] == "llc-large":
        expected["LLC"]["sets"] *= 2
    if expected != variant_config:
        raise ValueError(f"{variant['run_id']}: configuration changed beyond its assigned factor")
    expected_page = "blocked" if variant["variant"] == "page-blocked" else "enabled"
    if variant["runtime_settings"]["CACHELAB_PAGE_CROSSING"] != expected_page:
        raise ValueError(f"{variant['run_id']}: unexpected Berti page control")


def bootstrap(groups, seed=15, draws=10_000):
    """Resample independent prompt blocks, carrying every matched pair in a block."""
    if len(groups) < 2:
        raise ValueError("at least two independent prompt groups are required")
    blocks = [tuple(map(log, samples)) for _, samples in sorted(groups.items())]
    rng = random.Random(seed)
    def estimate(sampled):
        return exp(sum(map(sum, sampled)) / sum(map(len, sampled)))
    samples = sorted(estimate(rng.choices(blocks, k=len(blocks))) for _ in range(draws))
    return estimate(blocks), samples[int(0.025 * draws)], samples[int(0.975 * draws) - 1]


def dram_bytes(record, config):
    phase, = (row for row in json.loads(Path(record["stats_path"]).read_text()) if row["name"] == "Simulation")
    counters = ("RQ ROW_BUFFER_HIT", "RQ ROW_BUFFER_MISS", "WQ ROW_BUFFER_HIT", "WQ ROW_BUFFER_MISS")
    return config["block_size"] * sum(channel[key] for channel in phase["roi"]["DRAM"] for key in counters)


def measured(raw=STUDY / "raw", *, write=True):
    pairs, measured_runs, regions = [], [], []
    statistics = defaultdict(lambda: defaultdict(list))
    for sample in read_csv(SAMPLES):
        trace = sample["trace_id"]
        depth = int(sample["context_tokens"])
        family = sample["prompt_family"]
        baseline, base_config = selected(raw, f"{trace}-baseline")
        if (baseline["context_tokens"], baseline["warmup_instructions"], baseline["measured_instructions"]) != (
            sample["context_tokens"], int(sample["warmup_instructions"]), int(sample["measured_instructions"])
        ):
            raise ValueError(f"{trace}: actual window differs from the preselected manifest")

        for variant in VARIANTS:
            record, config = (baseline, base_config) if variant == "baseline" else selected(raw, f"{trace}-{variant}")
            verify_pair(baseline, record, base_config, config)
            ratio = record["ipc"] / baseline["ipc"]
            measured_runs.append({
                "trace_id": trace, "trace_sha256": record["sha256"], "prompt_family": family,
                "context_tokens": depth, "variant": variant,
                "warmup_instructions": record["warmup_instructions"], "measured_instructions": record["measured_instructions"],
                "cycles": record["cycles"], "ipc": record["ipc"], "llc_demand_accesses": record["demand_accesses"],
                "llc_demand_misses": record["demand_misses"], "llc_mpki": record["demand_mpki"],
                "llc_repeated_demands": record["llc_repeated_demands"],
                "berti_cross_candidates": record["berti_cross_candidates"],
                "berti_cross_permitted": record["berti_cross_permitted"],
                "berti_cross_issued": record["berti_cross_issued"], "dram_bytes": dram_bytes(record, config),
                "raw_log": record["raw_log"],
            })
            if variant != "baseline":
                pairs.append({"trace_id": trace, "prompt_family": family, "context_tokens": depth, "variant": variant,
                              "baseline_cycles": baseline["cycles"], "variant_cycles": record["cycles"],
                              "baseline_ipc": baseline["ipc"], "variant_ipc": record["ipc"], "speedup": ratio})
                statistics[depth, variant][family].append(ratio)
                statistics["all", variant][family].append(ratio)
            for region, counts in record["llc_regions"].items():
                hit, miss = counts["hits"], counts["misses"]
                regions.append({"trace_id": trace, "context_tokens": depth, "variant": variant, "region": region,
                                "accesses": hit + miss, "misses": miss, "miss_rate": miss / (hit + miss) if hit + miss else None})
    summary = []
    for (depth, variant), groups in statistics.items():
        estimate, low, high = bootstrap(groups)
        summary.append({"context_tokens": depth, "variant": variant,
                        "pairs": sum(map(len, groups.values())), "independent_prompts": len(groups),
                        "geomean_speedup": estimate, "ci95_low": low, "ci95_high": high})
    if not write:
        return measured_runs, summary
    for name, records in (("runs", measured_runs), ("pairs", pairs), ("bootstrap", summary), ("regions", regions)):
        table(STUDY / f"{name}.csv", records)
    grouped = defaultdict(lambda: [0, 0])
    for row in regions:
        key = row["context_tokens"], row["variant"], row["region"]
        grouped[key][0] += row["accesses"]
        grouped[key][1] += row["misses"]
    totals = [
        {"context_tokens": context, "variant": variant, "region": region,
         "accesses": access, "misses": miss, "miss_rate": miss / access if access else None}
        for (context, variant, region), (access, miss) in grouped.items()
    ]
    table(STUDY / "region-totals.csv", totals)
    return measured_runs, summary


def public_table():
    manifest = STUDY / "public-manifest.csv"
    if not manifest.is_file():
        return
    entries = []
    for row in read_csv(manifest):
        trace = row["trace_id"]
        record, _ = selected(STUDY / "public/raw", f"{trace}-baseline")
        entries.append({"trace_id": trace, "warmup_instructions": record["warmup_instructions"],
                        "measured_instructions": record["measured_instructions"], "ipc": record["ipc"],
                        "llc_mpki": record["demand_mpki"], "raw_log": record["raw_log"]})
    table(STUDY / "public-comparison.csv", entries)


def plots(runs, summary):
    from analysis.plot import figure, plt
    from statistics import mean

    out = STUDY / "plots"
    out.mkdir(exist_ok=True)
    palette = ("#165C80", "#B35420", "#47724B", "#6D548C")
    depths = (512, 1024, 2048)
    positions = range(len(depths))
    fig, ax = figure("Paired speedup by prompt length",
                     "Geometric means and 95% bootstrap intervals · five prompt families", "Variant IPC / baseline IPC")
    ax.axhline(1, color="#63737A", linewidth=1, linestyle="--")
    for offset, variant, color in zip((-0.16, 0, 0.16), VARIANTS[1:], palette[1:]):
        variant_rows = sorted((row for row in summary if row["variant"] == variant and row["context_tokens"] != "all"),
                              key=lambda row: row["context_tokens"])
        x = [position + offset for position in positions]
        ax.vlines(x, [row["ci95_low"] for row in variant_rows], [row["ci95_high"] for row in variant_rows], color=color)
        ax.scatter(x, [row["geomean_speedup"] for row in variant_rows], color=color, label=LABELS[variant], zorder=3)
    ax.set_xticks(list(positions), [f"{n:,}" for n in depths])
    ax.legend(loc="best", frameon=False, fontsize=8)
    fig.savefig(out / "speedup.png")
    plt.close(fig)

    fig, ax = figure("LLC demand misses by prompt length",
                     "Five held-out prompts at each length · measured compute windows", "LOAD + RFO misses / 1,000 instructions")
    for variant, color in zip(VARIANTS, palette):
        mpki = [mean(row["llc_mpki"] for row in runs if row["context_tokens"] == depth and row["variant"] == variant)
                for depth in depths]
        ax.plot(depths, mpki, marker="o", label=LABELS[variant], color=color)
    ax.set_xticks(depths, [f"{n:,}" for n in depths])
    ax.legend(loc="best", frameon=False, fontsize=8)
    fig.savefig(out / "llc-mpki.png")
    plt.close(fig)


def main():
    from analysis.plot import render

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify-replay", type=Path, help="compare a scratch replay directory to archived results")
    args = parser.parse_args()
    if args.verify_replay:
        replayed, _ = measured(args.verify_replay, write=False)
        originals = read_csv(STUDY / "runs.csv")
        for old, new in zip(originals, replayed, strict=True):
            if any(old[key] != str(value) for key, value in new.items() if key != "raw_log"):
                raise ValueError(f"{new['trace_id']} {new['variant']}: replay disagrees with the saved row")
        print(f"{len(replayed)} matched the archive, including cycles, LLC demand counters and crossing statistics.")
        return
    if not report(Path("results/raw"), Path("results"), ("short", "long")):
        raise ValueError("core pilot logs are incomplete")
    extension = Path("results/extension-1024")
    if not report(extension / "raw", extension, ("middle",)):
        raise ValueError("middle pilot extension logs are incomplete")
    audit(PILOT, DIAGNOSIS / "pilot-llc.csv")
    runs, summary = measured()
    public_table()
    render(Path("results"), Path("plots"))
    plots(runs, summary)
    if roofline.COUNTS.is_file():
        roofline.plot(roofline.estimate(runs))
    print(f"Verified {len(runs)} P15 runs. Tables and plots are in {STUDY.resolve()}.")


if __name__ == "__main__":
    main()

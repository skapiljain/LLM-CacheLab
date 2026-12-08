"""Verify and summarize saved CacheLab pilot runs."""

import argparse
import csv
import json
from pathlib import Path
import sys

from analysis.metrics import read_metrics, speedup
from configs.resolve import data_prefetch_pair
from experiments.records import sha256

RUN_FIELDS = (
    "run_id", "trace_id", "sha256", "source", "model_id", "prompt_id", "context_tokens", "window",
    "complete_measured_tokens", "variant", "simulator_commit", "simulator_patch_sha256", "requested_warmup_instructions",
    "warmup_instructions", "requested_measured_instructions", "measured_instructions", "cycles",
    "cache_level", "demand_accesses", "demand_misses", "demand_miss_rate", "ipc", "demand_mpki",
    "cycles_per_token", "demand_misses_per_token", "counter_note", "raw_log", "stats_path",
)
PAIR_FIELDS = ("trace_id", "context_tokens", "baseline_run_id", "off_run_id",
               "baseline_cycles", "off_cycles", "off_speedup")


def read_attempt(directory):
    details = json.loads((directory / "run.json").read_text(encoding="utf-8"))
    if details["status"] != "complete":
        raise ValueError(details.get("error", details["status"]))
    if details["run_id"] != directory.parent.name:
        raise ValueError("run ID does not match its directory")

    stats, stdout, config = (directory / name for name in ("stats.json", "stdout.log", "config.json"))
    for path, key in ((stats, "stats_sha256"), (stdout, "stdout_sha256"), (config, "config_sha256")):
        if sha256(path) != details[key]:
            raise ValueError(f"evidence checksum mismatch: {path}")
    metrics = read_metrics(stats, stdout)
    if any(details[key] != value for key, value in metrics.items()):
        raise ValueError("parsed measured counters disagree with the run record")
    if any(metrics[key] != details[f"requested_{key}"] for key in ("warmup_instructions", "measured_instructions")):
        raise ValueError("actual retirement window differs from the requested window")
    access, misses = metrics["demand_accesses"], metrics["demand_misses"]
    instructions, cycles = metrics["measured_instructions"], metrics["cycles"]
    tokens = int(details["complete_measured_tokens"] or 0)
    if tokens < 0:
        raise ValueError("complete measured token count must be positive when supplied")
    details.update(
        demand_miss_rate=misses / access if access else None,
        ipc=instructions / cycles,
        demand_mpki=1000 * misses / instructions if misses is not None else None,
        cycles_per_token=cycles / tokens if tokens else None,
        demand_misses_per_token=misses / tokens if tokens and misses is not None else None,
        raw_log=stdout.as_posix(), stats_path=stats.as_posix(),
    )
    return details, json.loads(config.read_text(encoding="utf-8"))


def write_csv(path, fields, rows):
    pending = path.with_suffix(".tmp")
    with pending.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fields, extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    pending.replace(path)


def report(raw, output, depths):
    run_ids = [f"{depth}-{variant}-p01" for depth in depths for variant in ("baseline", "off")]
    rows, pairs, issues = [], [], []
    chosen = {}
    for run_id in run_ids:
        accepted = []
        for directory in sorted((raw / run_id).glob("attempt-*")):
            try:
                row, config = read_attempt(directory)
                if row["source"] != "real_decode" or not int(row["context_tokens"]):
                    raise ValueError("pilot reports require a real decode trace with a context length")
                accepted.append((row, config))
            except (OSError, KeyError, IndexError, TypeError, ValueError) as error:
                issues.append(f"{directory.as_posix()}: {error}")
        if not accepted:
            issues.append(f"{run_id}: no verified attempt")
            continue
        chosen[run_id] = accepted[0]
        rows.append(accepted[0][0])
        if len(accepted) > 1:
            issues.append(f"{run_id}: selected first verified attempt of {len(accepted)}")
        if accepted[0][0]["counter_note"]:
            issues.append(f"{run_id}: {accepted[0][0]['counter_note']}")

    for depth in depths:
        base_id, off_id = (f"{depth}-{variant}-p01" for variant in ("baseline", "off"))
        if base_id not in chosen or off_id not in chosen:
            continue
        baseline, baseline_config = chosen[base_id]
        off, off_config = chosen[off_id]
        try:
            data_prefetch_pair(baseline_config, off_config)
            ratio = speedup(baseline, off)
        except (KeyError, ValueError) as error:
            issues.append(f"{depth}: {error}")
            continue
        pairs.append({
            "trace_id": baseline["trace_id"], "context_tokens": baseline["context_tokens"],
            "baseline_run_id": base_id, "off_run_id": off_id, "baseline_cycles": baseline["cycles"],
            "off_cycles": off["cycles"], "off_speedup": ratio,
        })

    output.mkdir(parents=True, exist_ok=True)
    write_csv(output / "summary.csv", RUN_FIELDS, rows)
    write_csv(output / "pairs.csv", PAIR_FIELDS, pairs)
    coverage = f"{len(rows)}/{len(run_ids)} verified runs, {len(pairs)}/{len(depths)} matched pairs"
    (output / "validation.txt").write_text(
        coverage + "\n" + "".join(f"{line}\n" for line in issues), encoding="utf-8",
    )
    print(coverage)
    return len(pairs) == len(depths) and all(row["demand_misses"] is not None for row in rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", type=Path, default=Path("results/raw"))
    parser.add_argument("--output", type=Path, default=Path("results"))
    parser.add_argument("--depths", nargs="+", choices=("short", "middle", "long"), default=("short", "long"))
    args = parser.parse_args()
    return not report(args.raw, args.output, tuple(dict.fromkeys(args.depths)))


if __name__ == "__main__":
    sys.exit(main())

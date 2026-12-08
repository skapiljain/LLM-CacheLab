"""Replay one verified trace and retain an independent, inspectable attempt."""

import argparse
import csv
import json
from pathlib import Path
import sys

from analysis.metrics import read_metrics
from configs.resolve import data_prefetch_pair
from experiments.records import attempt, execute, identifier, sha256, write_json

BUILD = Path(".cache/build/simulator")
PILOT_MANIFEST = Path("traces/manifest.csv")
REVISION = "6513c5c45212ca677a9f046a51f278a70b0360f0"


def run(trace_id, variant, run_id, manifest, raw=None):
    with manifest.open(newline="", encoding="utf-8") as source:
        matches = [row for row in csv.DictReader(source) if row["trace_id"] == trace_id]
    if len(matches) != 1:
        raise ValueError(f"expected one manifest entry for {trace_id}")
    trace, = matches
    output = {"real_decode": Path("results/raw"), "public": Path("checks/public/raw"),
              "tool_test": Path("checks/tracer/raw")}[trace["source"]]
    directory = attempt(raw or output, run_id)
    details = dict(trace, run_id=run_id, variant=variant)
    record_file = directory / "run.json"
    try:
        revision = (BUILD / "revision.txt").read_text().strip()
        if revision != REVISION:
            raise ValueError("unexpected simulator source revision")
        configs = {name: json.loads((BUILD / f"{name}.json").read_text()) for name in ("baseline", "off")}
        data_prefetch_pair(configs["baseline"], configs["off"])
        config = configs[variant]
        binary = BUILD / config["executable_name"]
        hashes = dict(line.split(maxsplit=1)[::-1] for line in (BUILD / "binaries.sha256").read_text().splitlines())
        binary_hash = sha256(binary)
        if hashes[binary.name] != binary_hash:
            raise ValueError(f"binary changed since configuration build: {binary}")
        if sha256(trace["path"]) != trace["sha256"]:
            raise ValueError(f"recording SHA-256 mismatch: {trace_id}")
        warmup, measured = int(trace["warmup_instructions"]), int(trace["measured_instructions"])
        if warmup < 0 or measured < 1:
            raise ValueError("invalid requested window")
        write_json(directory / "config.json", config)
        stats = directory / "stats.json"
        command = [binary, "--warmup-instructions", warmup, "--simulation-instructions", measured,
                   "--json", stats, trace["path"]]
        details.update(
            simulator_commit=revision, compiler=(BUILD / "compiler.txt").read_text().strip(),
            simulator_patch_sha256=(BUILD / "patch.sha256").read_text().strip(),
            binary_sha256=binary_hash, config_sha256=sha256(directory / "config.json"),
            requested_warmup_instructions=warmup, requested_measured_instructions=measured,
        )
        details = execute(command, directory, "stdout.log", "stderr.log", details)
        if details["status"] != "failed":
            metrics = read_metrics(stats, directory / "stdout.log")
            details.update(metrics)
            if (metrics["warmup_instructions"], metrics["measured_instructions"]) != (warmup, measured):
                raise ValueError("actual retirement window does not equal the requested warm-up and measurement window")
            if trace["trace_instructions"] and metrics["warmup_instructions"] + metrics["measured_instructions"] + 1024 >= int(trace["trace_instructions"]):
                raise ValueError("trace lacks sufficient lookahead after the actual replay window")
            details.update(status="complete", stats_sha256=sha256(stats), stdout_sha256=sha256(directory / "stdout.log"))
    except (OSError, KeyError, IndexError, TypeError, ValueError) as error:
        details.update(status="failed", error=str(error))
    write_json(record_file, details)
    print(f"{details['status']} {directory}")
    if "error" in details:
        print(details["error"], file=sys.stderr)
    return details["status"] != "complete"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace_id", type=identifier)
    parser.add_argument("variant", choices=("baseline", "off"))
    parser.add_argument("run_id", type=identifier)
    parser.add_argument("--manifest", type=Path, default=PILOT_MANIFEST)
    parser.add_argument("--raw", type=Path, help="override the output directory for an independent replay")
    args = parser.parse_args()
    return run(args.trace_id, args.variant, args.run_id, args.manifest, args.raw)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError) as error:
        sys.exit(str(error))

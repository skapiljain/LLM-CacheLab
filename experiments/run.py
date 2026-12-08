"""Replay one verified trace and retain an independent, inspectable attempt."""

import argparse
import csv
import json
from pathlib import Path
import re
import sys

from analysis.metrics import read_metrics
from configs.resolve import data_prefetch_pair
from experiments.records import attempt, execute, identifier, sha256, write_json

BUILD = Path(".cache/build/simulator")
P15_BUILD = Path(".cache/build/p15-simulator")
PILOT_MANIFEST = Path("traces/manifest.csv")
REVISION = "6513c5c45212ca677a9f046a51f278a70b0360f0"


def p15_counters(log, metrics):
    text = log.read_text(encoding="utf-8")
    regions = {
        name: {"hits": int(hits), "misses": int(misses)}
        for name, hits, misses in re.findall(r"^P15 region (\w+) hits=(\d+) misses=(\d+)$", text, re.MULTILINE)
    }
    if set(regions) != {"weight", "kv", "other"}:
        raise ValueError("missing P15 LLC region buckets")
    hits = sum(group["hits"] for group in regions.values())
    misses = sum(group["misses"] for group in regions.values())
    if (hits + misses, misses) != (metrics["demand_accesses"], metrics["demand_misses"]):
        raise ValueError("P15 region totals disagree with the LLC LOAD/RFO counters")
    repeats, unique = map(int, re.search(r"^P15 LLC repeats=(\d+) unique=(\d+)$", text, re.MULTILINE).groups())
    candidates, permitted, issued = map(int, re.search(
        r"^P15 Berti crossing candidates=(\d+) permitted=(\d+) issued=(\d+)$", text, re.MULTILINE
    ).groups())
    if repeats + unique != hits + misses or not 0 <= issued <= permitted <= candidates:
        raise ValueError("inconsistent P15 LLC line or Berti crossing counts")
    return {"llc_regions": regions, "llc_repeated_demands": repeats, "llc_unique_demand_lines": unique,
            "berti_cross_candidates": candidates, "berti_cross_permitted": permitted, "berti_cross_issued": issued}


def run(trace_id, variant, run_id, manifest, raw=None, *, study=False):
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
        build = P15_BUILD if study else BUILD
        revision = (build / "revision.txt").read_text().strip()
        if revision != REVISION:
            raise ValueError("unexpected simulator source revision")
        configs = {name: json.loads((build / f"{name}.json").read_text()) for name in ("baseline", "off")}
        data_prefetch_pair(configs["baseline"], configs["off"])
        if variant == "llc-large" and study:
            config = json.loads((build / "llc-large.json").read_text())
            expected = json.loads(json.dumps(configs["baseline"]))
            expected["executable_name"] = config["executable_name"]
            expected["LLC"]["sets"] *= 2
            if expected != config:
                raise ValueError("larger LLC variant changes settings beyond LLC sets")
        else:
            config = configs["baseline" if variant == "page-blocked" and study else variant]
        binary = build / config["executable_name"]
        hashes = dict(line.split(maxsplit=1)[::-1] for line in (build / "binaries.sha256").read_text().splitlines())
        binary_hash = sha256(binary)
        if hashes[binary.name] != binary_hash:
            raise ValueError(f"binary changed since configuration build: {binary}")
        if sha256(trace["path"]) != trace["sha256"]:
            raise ValueError(f"recording SHA-256 mismatch: {trace_id}")
        warmup, measured = int(trace["warmup_instructions"]), int(trace["measured_instructions"])
        if warmup < 0 or measured < 1:
            raise ValueError("invalid requested window")
        write_json(directory / "config.json", config)
        environment = None
        if study:
            labels = trace["region_labels"]
            environment = {"CACHELAB_PAGE_CROSSING": "blocked" if variant == "page-blocked" else "enabled",
                           "CACHELAB_REGIONS": "" if labels == "unavailable" else labels}
            details["runtime_settings"] = environment
            if environment["CACHELAB_REGIONS"]:
                capture_record = json.loads((Path(labels).parent / "run.json").read_text())
                if sha256(labels) != capture_record["region_map_sha256"] or capture_record["trace_sha256"] != trace["sha256"]:
                    raise ValueError("tensor map does not match the archived trace")
                details["region_map_sha256"] = capture_record["region_map_sha256"]
        stats = directory / "stats.json"
        command = [binary, "--warmup-instructions", warmup, "--simulation-instructions", measured,
                   "--json", stats, trace["path"]]
        details.update(
            simulator_commit=revision, compiler=(build / "compiler.txt").read_text().strip(),
            simulator_patch_sha256=(build / "patch.sha256").read_text().strip(),
            binary_sha256=binary_hash, config_sha256=sha256(directory / "config.json"),
            requested_warmup_instructions=warmup, requested_measured_instructions=measured,
        )
        details = execute(command, directory, "stdout.log", "stderr.log", details, environment=environment)
        if details["status"] != "failed":
            metrics = read_metrics(stats, directory / "stdout.log")
            details.update(metrics)
            if (metrics["warmup_instructions"], metrics["measured_instructions"]) != (warmup, measured):
                raise ValueError("actual retirement window does not equal the requested warm-up and measurement window")
            if trace["trace_instructions"] and metrics["warmup_instructions"] + metrics["measured_instructions"] + 1024 >= int(trace["trace_instructions"]):
                raise ValueError("trace lacks sufficient lookahead after the actual replay window")
            if study:
                details.update(p15_counters(directory / "stdout.log", metrics))
                if variant == "page-blocked" and details["berti_cross_issued"]:
                    raise ValueError("page-blocked Berti issued a cross-page request")
            details.update(status="complete", stats_sha256=sha256(stats), stdout_sha256=sha256(directory / "stdout.log"))
    except (AttributeError, OSError, KeyError, IndexError, TypeError, ValueError) as error:
        details.update(status="failed", error=str(error))
    write_json(record_file, details)
    print(f"{details['status']} {directory}")
    if "error" in details:
        print(details["error"], file=sys.stderr)
    return details["status"] != "complete"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace_id", type=identifier)
    parser.add_argument("variant", choices=("baseline", "off", "page-blocked", "llc-large"))
    parser.add_argument("run_id", type=identifier)
    parser.add_argument("--manifest", type=Path, default=PILOT_MANIFEST)
    parser.add_argument("--raw", type=Path, help="override the output directory for an independent replay")
    parser.add_argument("--p15", action="store_true", help="use the instrumented P15 build")
    args = parser.parse_args()
    return run(args.trace_id, args.variant, args.run_id, args.manifest, args.raw, study=args.p15)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError) as error:
        sys.exit(str(error))

"""Count the functions and threads executed within one marked decode."""

import argparse
from collections import Counter
import csv
from pathlib import Path
import re
import sys

from experiments.records import attempt, execute, sha256, write_json
from tracing.capture import BUILD, PIN
from workload.run import DEPTHS, invocation, verify


def run(depth, decode, interval):
    app, metadata = invocation(depth)
    if interval < 1 or not 2 <= decode <= metadata["requested_generated_tokens"]:
        raise ValueError("select an available generated token index and a positive interval")
    directory = attempt("results/p15/diagnosis/profiles", f"{depth}-decode-{decode}")
    stats = directory / "functions.tsv"
    tool = BUILD / "obj-intel64/cachelab_tracer.so"
    pin = [PIN, "-t", tool, "-p15_symbols", stats, "-p15_decode", decode, "-p15_interval", interval, "--"]
    metadata.update(decode_index=decode, interval=interval, pin_build="4.4-99977",
                    tracer_sha256=sha256(tool), profile_thread_policy="all application threads")
    record = execute([*pin, *app], directory, "events.jsonl", "profile.log", metadata)
    try:
        if record["status"] == "failed":
            raise ValueError(record["error"])
        marker = re.search(
            rf"^cachelab_profile token={decode} owner=(\d+) marker_end=1 output_ok=1$",
            (directory / "profile.log").read_text(encoding="utf-8"), re.MULTILINE,
        )
        if not marker:
            raise ValueError("Pin did not confirm the selected marker pair")
        totals = Counter()
        windows = Counter()
        unresolved = Counter()
        with stats.open(newline="", encoding="utf-8") as stream:
            for row in csv.DictReader(stream, delimiter="\t"):
                thread, start, stop, count = map(int, (row["thread"], row["start"], row["stop"], row["instructions"]))
                windows[thread, start, stop] += count
                totals[thread] += count
                if row["function"] == "[unresolved]":
                    unresolved[thread] += count
        owner = int(marker[1])
        if owner not in totals or any(count != stop - start for (_, start, stop), count in windows.items()):
            raise ValueError("profile intervals do not reconcile with per-thread instruction counts")
        record.update(verify(directory / "events.jsonl", metadata))
        record.update(status="complete", marker_owner=owner, thread_instructions=dict(totals),
                      unresolved_instructions=dict(unresolved), profile_sha256=sha256(stats))
    except (OSError, ValueError, KeyError) as error:
        record.update(status="failed", error=str(error))
    write_json(directory / "run.json", record)
    print(f"{record['status']} {directory}")
    if "error" in record:
        print(record["error"], file=sys.stderr)
    return record["status"] != "complete"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("depth", choices=DEPTHS)
    parser.add_argument("--decode", type=int, default=2)
    parser.add_argument("--interval", type=int, default=100_000)
    args = parser.parse_args()
    sys.exit(run(args.depth, args.decode, args.interval))

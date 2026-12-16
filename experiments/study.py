"""Pre-register and replay the bounded P15 study on the local toolchain."""

import argparse
from pathlib import Path
from time import monotonic, sleep

from analysis.diagnosis import read_csv, table
from experiments.records import sha256
from experiments.run import run
from workload.run import DEPTHS, MODEL_SHA, invocation

STUDY = Path("results/p15")
SAMPLES = STUDY / "preselected.csv"
TRACES = STUDY / "manifest.csv"
VARIANTS = ("baseline", "off", "page-blocked", "llc-large")


def freeze():
    rows = []
    for depth, context in DEPTHS.items():
        for prompt in sorted(Path("workload/prompts").glob("p[0-9][0-9].txt")):
            rows.append({
                "trace_id": f"p15-{depth}-{prompt.stem}", "depth": depth, "context_tokens": context,
                "prompt_family": prompt.stem, "prompt": prompt.as_posix(), "prompt_sha256": sha256(prompt),
                "model_sha256": MODEL_SHA, "seed": 42, "threads": 1, "generated_index": 2,
                "tracer_skip": 2_900_000, "trace_instructions": 1_100_000, "warmup_instructions": 100_000,
                "measured_instructions": 900_000, "split": "held-out",
            })
    if len(rows) != 15:
        raise ValueError("expected five preselected prompt families at each of three contexts")
    if SAMPLES.exists():
        if read_csv(SAMPLES) != [{key: str(value) for key, value in row.items()} for row in rows]:
            raise ValueError("existing pre-registration conflicts with the requested sample set")
    else:
        table(SAMPLES, rows)
    print(SAMPLES)


def do_capture(samples, manifest):
    from tracing.capture import capture

    known = {row["trace_id"]: row for row in read_csv(manifest)} if manifest.exists() else {}
    for entry in samples:
        trace_id = entry["trace_id"]
        prompt = Path(entry["prompt"])
        if sha256(prompt) != entry["prompt_sha256"] or entry["model_sha256"] != MODEL_SHA:
            raise ValueError(f"{trace_id}: preselected input changed")
        if trace_id in known:
            if sha256(known[trace_id]["path"]) != known[trace_id]["sha256"]:
                raise ValueError(f"{trace_id}: registered trace changed")
            continue
        workload = invocation(entry["depth"], prompt=prompt, seed=int(entry["seed"]), sample=entry["prompt_family"])
        if capture(entry["depth"], trace_id, int(entry["trace_instructions"]), int(entry["warmup_instructions"]),
                   int(entry["measured_instructions"]), manifest, decode=int(entry["generated_index"]),
                   skip=int(entry["tracer_skip"]), regions=True, workload=workload):
            return 1
    return 0


def do_run(samples, variants, wait, raw, manifest):
    for entry in samples:
        trace_id = entry["trace_id"]
        deadline = monotonic() + wait
        while not manifest.exists() or not any(row["trace_id"] == trace_id for row in read_csv(manifest)):
            if monotonic() >= deadline:
                raise ValueError(f"{trace_id}: capture did not enter the manifest")
            sleep(5)
        for variant in variants:
            if run(trace_id, variant, f"{trace_id}-{variant}", manifest, raw, study=True):
                return 1
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("freeze", "capture", "run"))
    parser.add_argument("--depth", choices=DEPTHS, help="run one context at a time")
    parser.add_argument("--variants", nargs="+", choices=VARIANTS, default=VARIANTS)
    parser.add_argument("--wait-for-capture", type=int, default=0,
                        help="seconds to wait per trace when capture is running separately")
    parser.add_argument("--raw", type=Path, default=STUDY / "raw")
    parser.add_argument("--manifest", type=Path, default=TRACES)
    args = parser.parse_args()
    if args.action == "freeze":
        freeze()
    else:
        samples = [row for row in read_csv(SAMPLES) if not args.depth or row["depth"] == args.depth]
        raise SystemExit(do_capture(samples, args.manifest) if args.action == "capture"
                         else do_run(samples, args.variants, args.wait_for_capture, args.raw, args.manifest))

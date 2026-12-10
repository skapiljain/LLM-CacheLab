"""Experiment runner for Shreya's LLC capacity study (3 MiB vs. 6 MiB LLC)."""

import argparse
import csv
from pathlib import Path
import sys

from configs.m4_llc_capacity.prepare import build_configs
from experiments.records import sha256
from experiments.run import P15_BUILD, PILOT_MANIFEST, run

LLC_STUDY_RUNS = (
    ("short-decode-p01", "baseline", "m4-short-llc3m-p01"),
    ("short-decode-p01", "llc-large", "m4-short-llc6m-p01"),
    ("long-decode-p01", "baseline", "m4-long-llc3m-p01"),
    ("long-decode-p01", "llc-large", "m4-long-llc6m-p01"),
)


def check_readiness(manifest_path=PILOT_MANIFEST, build_dir=P15_BUILD):
    """Verify trace checksums, isolated LLC configs, and whether Linux ChampSim binaries exist."""
    base_cfg, large_cfg = build_configs()
    with Path(manifest_path).open("r", encoding="utf-8", newline="") as stream:
        manifest = {row["trace_id"]: row for row in csv.DictReader(stream)}

    trace_status = []
    for trace_id in ("short-decode-p01", "long-decode-p01"):
        row = manifest.get(trace_id)
        if not row:
            trace_status.append((trace_id, False, "missing from manifest"))
            continue
        trace_file = Path(row["path"])
        if not trace_file.exists():
            trace_status.append((trace_id, False, f"missing file {trace_file.as_posix()}"))
            continue
        actual_sha = sha256(trace_file)
        ok = actual_sha == row["sha256"]
        trace_status.append((trace_id, ok, actual_sha if ok else f"sha256 mismatch: {actual_sha}"))

    binaries_ok = (build_dir / "1C.fullBW.baseline").exists() and (build_dir / "1C.fullBW.llc-large").exists()
    return {
        "configs": (base_cfg, large_cfg),
        "traces": trace_status,
        "binaries_ready": binaries_ok,
        "build_dir": build_dir,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("check", "run"), nargs="?", default="check")
    parser.add_argument("--manifest", type=Path, default=PILOT_MANIFEST)
    parser.add_argument("--raw", type=Path, default=Path("results/m4_llc_study/raw"))
    args = parser.parse_args(argv)

    status = check_readiness(args.manifest)
    print(f"LLC Configs : {status['configs'][0].as_posix()}, {status['configs'][1].as_posix()}")
    for trace_id, ok, detail in status["traces"]:
        print(f"Trace [{ 'OK' if ok else 'ERR' }] {trace_id}: {detail}")

    if not status["binaries_ready"]:
        print(
            f"BLOCKED: P15 ChampSim binaries not found in {status['build_dir'].as_posix()} "
            "(ChampSim builds require Ubuntu/WSL x86-64: run `bash experiments/fetch.sh sources` "
            "and `bash configs/build_p15.sh`)."
        )
        return 0 if args.action == "check" else 2

    if args.action == "check":
        print("Ready to execute live ChampSim runs with `python -m experiments.m4_llc_capacity run`.")
        return 0

    for trace_id, variant, run_id in LLC_STUDY_RUNS:
        exit_code = run(trace_id, variant, run_id, args.manifest, args.raw, study=True)
        if exit_code:
            return exit_code
    return 0


if __name__ == "__main__":
    sys.exit(main())

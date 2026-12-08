"""Capture a bounded ChampSim trace after the application's start marker."""

import argparse
import csv
import fcntl
import lzma
from pathlib import Path
import re
import shutil
import sys

from experiments.records import attempt, execute, identifier, sha256, write_json
from workload.run import DEPTHS, invocation, verify

PIN = Path(".cache/upstream/pin-external-4.4-99977-g54fbb8814-gcc-linux/pin")
BUILD = Path(".cache/build/tracing")
MANIFEST = Path("traces/manifest.csv")
PUBLIC_URL = "https://traces.rbera.com/dpc4/SPEC17/649.fotonik3d_s-1B.champsimtrace.xz"


def register(path, row):
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.with_suffix(path.suffix + ".lock")
    with lock_path.open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        source = path if path.is_file() else MANIFEST
        with source.open(newline="", encoding="utf-8") as stream:
            reader = csv.DictReader(stream)
            columns = reader.fieldnames
            rows = list(reader) if source == path else []
        if any(previous["trace_id"] == row["trace_id"] for previous in rows):
            raise ValueError(f"trace ID {row['trace_id']} is already registered")
        pending = path.with_suffix(".tmp")
        with pending.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, columns)
            writer.writeheader()
            writer.writerows([*rows, row])
        pending.replace(path)


def capture(kind, trace_id, count, warmup, measured, manifest, *, decode=2, skip=0, regions=False, workload=None):
    if count <= warmup + measured + 1024 or warmup < 0 or measured < 1:
        raise ValueError("capture must include the requested window plus more than 1,024 lookahead records")
    is_model = kind in DEPTHS
    app, metadata = (workload or invocation(kind)) if is_model else ([BUILD / "tiny"], {})
    if skip < 0 or decode < 2 or (is_model and decode > metadata["requested_generated_tokens"]):
        raise ValueError("invalid decode index or instruction skip")
    destination = Path("traces/captures" if is_model else "checks/tracer/captures")
    directory = attempt(destination, trace_id)
    if 128 * count + 512 * 1024**2 > shutil.disk_usage(directory).free:
        raise ValueError("insufficient free disk space for the raw trace and its compressed copy")
    raw = directory / "decode.champsimtrace"
    compressed = raw.with_suffix(".champsimtrace.xz")
    tool = BUILD / "obj-intel64/cachelab_tracer.so"
    metadata.update(trace_id=trace_id, pin_build="4.4-99977", tracer_sha256=sha256(tool),
                    capture_limit=count, decode_index=decode, skipped_instructions=skip,
                    capture_thread_policy="marker owner only")
    command = [PIN, "-t", tool, "-o", raw, "-t", count, "-p15_skip", skip, "-p15_decode", decode]
    region_map = directory / "regions.tsv"
    if regions:
        command.extend(("-p15_regions", region_map))
    command.extend(("--", *app))
    record = execute(command, directory, "events.jsonl", "capture.log", metadata)
    try:
        if record["status"] == "failed":
            raise ValueError(record["error"])
        diagnostic = (directory / "capture.log").read_text(encoding="utf-8", errors="replace")
        match = re.search(
            rf"^cachelab_trace records={count} marker_end=1 output_ok=1 token={decode} owner=(\d+) skipped={skip}$",
            diagnostic, re.MULTILINE,
        )
        if not match:
            raise ValueError("Pin did not confirm a full instruction slice and marker exit")
        record["capture_thread"] = int(match[1])
        if raw.stat().st_size != 64 * count:
            raise ValueError("incorrect trace record count")
        if is_model:
            record.update(verify(directory / "events.jsonl", metadata))
        if regions:
            with region_map.open(newline="", encoding="utf-8") as stream:
                ranges = list(csv.DictReader(stream, delimiter="\t"))
            if sum(row["region"] == "kv" for row in ranges) != 48 or not any(row["region"] == "weight" for row in ranges):
                raise ValueError("runtime map does not contain Qwen's 48 KV tensors and model weights")
            if any(int(row["start"]) <= 0 or int(row["end"]) <= int(row["start"]) for row in ranges):
                raise ValueError("runtime map contains an invalid tensor range")
            record.update(region_map_sha256=sha256(region_map), region_tensors=len(ranges))
        with raw.open("rb") as source, lzma.open(compressed, "wb", preset=1) as output:
            shutil.copyfileobj(source, output)
        record.update(trace_sha256=sha256(compressed), compressed_bytes=compressed.stat().st_size)
        register(manifest, {
            "trace_id": trace_id,
            "source": "real_decode" if is_model else "tool_test",
            "sha256": record["trace_sha256"],
            "path": compressed.as_posix(),
            "retrieval": "regenerate using command in capture run.json",
            "workload_id": metadata.get("workload_id"),
            "model_id": metadata.get("model_id"),
            "prompt_id": metadata.get("prompt_id"),
            "context_tokens": metadata.get("context_tokens"),
            "window": f"decode index {decode}, owner-thread skip {skip}" if is_model else f"marked loop {decode}, skip {skip}",
            "trace_instructions": count,
            "warmup_instructions": warmup,
            "measured_instructions": measured,
            "region_labels": region_map.as_posix() if regions else "unavailable",
        })
        raw.unlink()
        record["status"] = "complete"
    except (OSError, IndexError, KeyError, ValueError) as error:
        record.update(status="failed", error=str(error))
    write_json(directory / "run.json", record)
    print(f"{record['status']} {directory}")
    return record["status"] != "complete"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=["public", "tiny", *DEPTHS])
    parser.add_argument("trace_id", type=identifier)
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--count", type=int, default=1_100_000)
    parser.add_argument("--warmup", type=int, default=100_000)
    parser.add_argument("--measured", type=int, default=900_000)
    parser.add_argument("--decode", type=int, default=2)
    parser.add_argument("--skip", type=int, default=0)
    parser.add_argument("--regions", action="store_true")
    args = parser.parse_args()
    if args.kind == "public":
        trace = Path(".cache/downloads/fotonik3d.champsimtrace.xz")
        register(args.manifest or Path("checks/public/manifest.csv"), {
            "trace_id": args.trace_id, "source": "public", "path": trace.as_posix(),
            "sha256": sha256(trace), "retrieval": PUBLIC_URL, "window": "public trace prefix",
            "warmup_instructions": args.warmup, "measured_instructions": args.measured,
            "region_labels": "unavailable",
        })
        return 0
    manifest = args.manifest or (Path("checks/tracer/manifest.csv") if args.kind == "tiny" else MANIFEST)
    return capture(args.kind, args.trace_id, args.count, args.warmup, args.measured, manifest,
                   decode=args.decode, skip=args.skip, regions=args.regions)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError) as error:
        sys.exit(str(error))

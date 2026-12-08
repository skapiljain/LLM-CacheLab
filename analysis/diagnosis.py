"""Audit the pilot counters and symbolize captured ChampSim instruction records."""

import argparse
from bisect import bisect_right
from collections import Counter
import csv
from itertools import islice
import json
import lzma
from pathlib import Path
import re
import struct
import subprocess

from experiments.records import sha256

PC = struct.Struct("<Q56x")
PILOT = ("results/summary.csv", "results/extension-1024/summary.csv")
PILOT_MANIFESTS = ("traces/manifest.csv", "results/extension-1024/manifest.csv")
ROOT = Path("results/p15/diagnosis")


def read_csv(path, delimiter=","):
    with Path(path).open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream, delimiter=delimiter))


def table(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def audit(paths, output):
    rows = []
    for path in paths:
        for run in read_csv(path):
            phases = json.loads(Path(run["stats_path"]).read_text(encoding="utf-8"))
            measured, = (phase["roi"] for phase in phases if phase["name"] == "Simulation")
            llc = measured["LLC"]
            for traffic in ("LOAD", "RFO", "PREFETCH", "WRITE", "TRANSLATION"):
                hit, = llc[traffic]["hit"]
                miss, = llc[traffic]["miss"]
                rows.append({
                    "context_tokens": run["context_tokens"], "run_id": run["run_id"],
                    "traffic": traffic, "accesses": hit + miss, "hits": hit, "misses": miss,
                    "mshr_merges": llc[traffic]["mshr_merge"][0],
                    "dram_row_write_commands": sum(
                        channel["WQ ROW_BUFFER_HIT"] + channel["WQ ROW_BUFFER_MISS"]
                        for channel in measured["DRAM"]
                    ),
                })
            demand = rows[-5:-3]
            if (sum(x["accesses"] for x in demand), sum(x["misses"] for x in demand)) != (
                int(run["demand_accesses"]), int(run["demand_misses"])
            ):
                raise ValueError(f"{run['run_id']}: raw demand counters and reported counters disagree")
    table(output, rows)


def trace_pcs(path, start=0, count=None):
    """Yield recorded PCs from a compressed standard 64-byte trace."""
    with lzma.open(path, "rb") as stream:
        stream.seek(start * PC.size)
        remaining = count
        while remaining is None or remaining > 0:
            records = min(32768, remaining) if remaining is not None else 32768
            data = stream.read(records * PC.size)
            if not data:
                break
            for pc, in PC.iter_unpack(data):
                yield pc
            if remaining is not None:
                remaining -= len(data) // PC.size
        if remaining:
            raise ValueError(f"{path}: fewer records than the requested window")


def symbols(binary):
    listing = subprocess.check_output(
        ["nm", "-nS", "--defined-only", "--demangle", binary], text=True
    )
    pattern = re.compile(r"^([0-9a-f]+) ([0-9a-f]+) [tTwW] (.+)$")
    return [(int(m[1], 16), int(m[2], 16), m[3])
            for line in listing.splitlines() if (m := pattern.match(line))]


def pilot_bias(path, functions):
    prefix = list(islice(trace_pcs(path), 24))
    starts = {name: address for address, _, name in functions}
    # The recorded prefix enters these two calls at indices 1 and 22. Verify both anchors.
    bias = prefix[1] - starts["llama_batch_get_one"]
    if bias % 4096 or prefix[22] - bias != starts["llama_decode"]:
        raise ValueError(f"{path}: archived PC anchors did not match the workload ELF")
    return bias


def classify(name):
    if name == "[unresolved]":
        return "unresolved"
    if name.startswith(("ggml_vec_dot", "ggml_vec_mad", "ggml_vec_cpy", "ggml_vec_scale",
                        "ggml_vec_sum", "ggml_vec_acc", "quantize_row", "dequantize_row",
                        "ggml_compute_forward_", "llamafile_", "ggml_cpu_flash_attn")):
        return "compute or tensor movement"
    if name.startswith(("ggml_graph_compute", "ggml_backend_sched", "ggml_threadpool",
                        "ggml_graph_plan", "ggml_backend_graph_compute")):
        return "graph execution or scheduling"
    if name.startswith(("llama_", "ggml_new_tensor", "ggml_gallocr", "ggml_hash", "main",
                        "ggml_graph_", "ggml_build_", "ggml_set_", "ggml_is_", "ggml_op_",
                        "ggml_visit_parents", "ggml_format_name", "ggml_new_object")):
        return "decode control or graph setup"
    return "other"


def summarize(context, window, owner, counts):
    total = sum(counts.values())
    return [
        {"context_tokens": context, "window": window, "thread": owner, "function": name,
         "category": classify(name), "instructions": n, "percent": round(100 * n / total, 6)}
        for name, n in counts.most_common()
    ]


def sample(path, first, count, functions, bias):
    addresses = [address for address, _, _ in functions]
    pcs = Counter(trace_pcs(path, first, count))
    counts = Counter()
    for pc, n in pcs.items():
        address = pc - bias
        index = bisect_right(addresses, address) - 1
        name = "[unresolved]"
        if index >= 0:
            start, size, candidate = functions[index]
            if address < start + size:
                name = candidate
        counts[name] += n
    return counts


def compare(binary, candidate, output):
    functions = symbols(binary)
    rows = []
    binary_hash = sha256(binary)
    for manifest in PILOT_MANIFESTS:
        for entry in read_csv(manifest):
            path = Path(entry["path"])
            metadata = json.loads((path.parent / "run.json").read_text(encoding="utf-8"))
            if binary_hash != metadata["binary_sha256"] or sha256(path) != entry["sha256"]:
                raise ValueError(f"{path}: archive or workload ELF SHA-256 mismatch")
            start = int(entry["warmup_instructions"])
            count = int(entry["measured_instructions"])
            bias = pilot_bias(path, functions)
            rows += summarize(entry["context_tokens"], "pilot", 0, sample(path, start, count, functions, bias))
    if candidate:
        for entry in read_csv(candidate):
            path = Path(entry["path"])
            metadata = json.loads((path.parent / "run.json").read_text(encoding="utf-8"))
            if binary_hash != metadata["binary_sha256"] or sha256(path) != entry["sha256"]:
                raise ValueError(f"{path}: archive or workload ELF SHA-256 mismatch")
            start, count = int(entry["warmup_instructions"]), int(entry["measured_instructions"])
            image = re.search(r"^cachelab_image main_bias=(\d+)$",
                              (path.parent / "capture.log").read_text(encoding="utf-8"), re.MULTILINE)
            if image is None:
                raise ValueError(f"{path}: missing workload ELF load bias")
            counts = sample(path, start, count, functions, int(image[1]))
            rows += summarize(entry["context_tokens"], "candidate", metadata["capture_thread"], counts)
    table(output, rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    raw = sub.add_parser("audit")
    raw.add_argument("--summary", action="append")
    raw.add_argument("--output", type=Path, default=ROOT / "pilot-llc.csv")
    functions = sub.add_parser("functions")
    functions.add_argument("--binary", type=Path, default=Path(".cache/build/workload/cachelab-decode"))
    functions.add_argument("--candidates", type=Path)
    functions.add_argument("--output", type=Path, default=ROOT / "window-functions.csv")
    args = parser.parse_args()
    if args.command == "audit":
        audit(args.summary or PILOT, args.output)
    else:
        compare(args.binary, args.candidates, args.output)

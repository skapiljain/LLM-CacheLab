"""Estimate a counted FP arithmetic roofline from the same measured window."""

from collections import Counter
import json
from pathlib import Path
import re
import subprocess

from analysis.diagnosis import read_csv, table, trace_pcs
from experiments.records import sha256

ROOT = Path("results/p15")
COUNTS = ROOT / "operation-counts.csv"
INSTRUCTION = re.compile(r"^\s*([a-f0-9]+):\s+([a-z0-9]+)\s*(.*)$")
FLOAT_ARITHMETIC = re.compile(r"v?(add|addsub|sub|mul|div|sqrt|fmadd\w*|fmsub\w*|fnmadd\w*|fnmsub\w*)(ps|pd|ss|sd)$")


def arithmetic(mnemonic, operands):
    width = 512 if "zmm" in operands else 256 if "ymm" in operands else 128
    fp = FLOAT_ARITHMETIC.fullmatch(mnemonic)
    if fp:
        operation, suffix = fp.groups()
        lanes = 1 if suffix.startswith("s") else width // (32 if suffix == "ps" else 64)
        return lanes * (2 if operation.startswith(("fm", "fnm")) else 1), 0
    if mnemonic in ("vpmaddubsw", "vpmaddwd", "pmaddubsw", "pmaddwd"):
        return 0, width // (16 if "ubsw" in mnemonic else 32) * 3
    if mnemonic in ("vpdpbusd", "vpdpbusds", "vpdpwssd", "vpdpwssds"):
        return 0, width // 32 * (8 if "bus" in mnemonic else 4)
    return 0, 0


def disassembly(binary):
    mapping = {}
    process = subprocess.Popen(["objdump", "-d", "-M", "intel", "--no-show-raw-insn", binary],
                               stdout=subprocess.PIPE, text=True, encoding="utf-8")
    with process.stdout:
        for line in process.stdout:
            match = INSTRUCTION.match(line)
            if match:
                mapping[int(match[1], 16)] = arithmetic(match[2], match[3])
    if process.wait() or not mapping:
        raise ValueError("unable to disassemble the archived workload ELF")
    return mapping


def count(manifest):
    binary = Path(".cache/build/workload/cachelab-decode")
    binary_hash = sha256(binary)
    mapping = disassembly(binary)
    rows = []
    for entry in read_csv(manifest):
        path = Path(entry["path"])
        metadata = json.loads((path.parent / "run.json").read_text())
        if metadata["binary_sha256"] != binary_hash or sha256(path) != entry["sha256"]:
            raise ValueError(f"{path}: archived recording or workload differs")
        capture_log = (path.parent / "capture.log").read_text()
        bias = int(re.search(r"^cachelab_image main_bias=(\d+)$", capture_log, re.M)[1])
        pcs = Counter(trace_pcs(path, int(entry["warmup_instructions"]), int(entry["measured_instructions"])))
        fp_ops = dot_ops = unresolved = 0
        for pc, repetitions in pcs.items():
            counts = mapping.get(pc - bias)
            if counts is None:
                unresolved += repetitions
                continue
            fp_ops += counts[0] * repetitions
            dot_ops += counts[1] * repetitions
        rows.append({"trace_id": entry["trace_id"], "trace_sha256": entry["sha256"], "fp_ops": fp_ops,
                     "selected_integer_dot_ops": dot_ops, "unresolved_pcs": unresolved})
    table(COUNTS, rows)


def estimate(runs):
    counts = {row["trace_id"]: row for row in read_csv(COUNTS)}
    output = []
    for row in runs:
        if row["variant"] != "baseline":
            continue
        info = counts[row["trace_id"]]
        if info["trace_sha256"] != row["trace_sha256"]:
            raise ValueError("operation counts describe a different trace")
        fp = int(info["fp_ops"])
        if not fp or not row["dram_bytes"]:
            raise ValueError("roofline point requires FP operations and serviced DRAM bytes")
        intensity = fp / row["dram_bytes"]
        # An assumed 4 GHz core with two 256-bit FP32 FMAs per cycle and one DDR channel.
        compute = 4 * 32
        bandwidth = 4800 * 8 / 1000
        output.append({"trace_id": row["trace_id"], "context_tokens": row["context_tokens"],
                       "fp_ops": fp, "selected_integer_dot_ops": info["selected_integer_dot_ops"],
                       "unresolved_pcs": info["unresolved_pcs"], "dram_bytes": row["dram_bytes"],
                       "fp_ops_per_dram_byte": intensity, "assumed_compute_Gflops": compute,
                       "assumed_DRAM_GB_per_second": bandwidth,
                       "estimated_ceiling_Gflops": min(compute, bandwidth * intensity),
                       "simulated_counted_Gflops": fp * 4 / row["cycles"]})
    table(ROOT / "roofline.csv", output)
    return output


def plot(rows):
    from analysis.plot import figure, plt

    x = [row["fp_ops_per_dram_byte"] for row in rows]
    fig, ax = figure("Estimated FP roofline for decode windows",
                     "Counted floating-point operations · simulated DRAM traffic", "Counted GFLOP/s")
    bandwidth, compute = rows[0]["assumed_DRAM_GB_per_second"], rows[0]["assumed_compute_Gflops"]
    ridge = compute / bandwidth
    limits = [min(min(x), ridge) * 0.6, ridge, max(max(x), ridge) * 1.6]
    ax.plot(limits, [min(t * bandwidth, compute) for t in limits], color="#607680", linestyle="--")
    for length, color in zip((512, 1024, 2048), ("#165C80", "#B35420", "#47724B")):
        selected = [row for row in rows if row["context_tokens"] == length]
        ax.scatter([row["fp_ops_per_dram_byte"] for row in selected],
                   [row["simulated_counted_Gflops"] for row in selected], color=color, label=f"{length:,} tokens")
    ax.set(xscale="log", yscale="log", xlabel="Counted FP operations per DRAM byte")
    ax.legend(frameon=False, fontsize=8)
    fig.savefig(ROOT / "plots/roofline.png")
    plt.close(fig)


if __name__ == "__main__":
    count(ROOT / "manifest.csv")

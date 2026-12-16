"""Parser for ChampSim stats.json, stdout.log, config.json, run.json and traces/manifest.csv."""

import csv
import json
from pathlib import Path
import re

from analysis.m4_contrib.metrics import require_int
from experiments.records import sha256

DEMAND_TYPES = ("LOAD", "RFO")
WARMUP_COMPLETE_RE = re.compile(
    r"^Warmup complete CPU 0 instructions:\s*(\d+)\s+cycles:\s*(\d+)\b",
    re.MULTILINE,
)
SIM_COMPLETE_RE = re.compile(
    r"^Simulation complete CPU 0 instructions:\s*(\d+)\s+cycles:\s*(\d+)\b",
    re.MULTILINE,
)


def load_trace_manifest(manifest_path):
    """Load traces/manifest.csv keyed by trace_id, rejecting duplicate trace_id rows."""
    path = Path(manifest_path)
    if not path.exists():
        return {}
    entries = {}
    with path.open("r", encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            trace_id = (row.get("trace_id") or "").strip()
            if not trace_id:
                continue
            if trace_id in entries:
                raise ValueError(f"duplicate trace_id in manifest {path}: {trace_id}")
            entries[trace_id] = row
    return entries


def parse_champsim_outputs(stats_path, stdout_path, cache="LLC"):
    """Parse ChampSim Simulation ROI JSON and stdout completion lines."""
    stats_file = Path(stats_path)
    stdout_file = Path(stdout_path)
    if not stats_file.exists():
        raise ValueError(f"missing stats.json: {stats_file}")
    if not stdout_file.exists():
        raise ValueError(f"missing stdout.log: {stdout_file}")

    phases = json.loads(stats_file.read_text(encoding="utf-8"))
    if not isinstance(phases, list):
        raise ValueError("stats.json must contain a JSON list of simulation phases")

    sim_rois = [
        phase.get("roi")
        for phase in phases
        if isinstance(phase, dict) and phase.get("name") == "Simulation"
    ]
    if len(sim_rois) != 1 or not isinstance(sim_rois[0], dict):
        raise ValueError("incomplete simulation: expected exactly one 'Simulation' phase with 'roi'")
    measured = sim_rois[0]

    cores = measured.get("cores")
    if not isinstance(cores, list) or len(cores) != 1 or not isinstance(cores[0], dict):
        raise ValueError("incomplete simulation: expected single-core 'cores[0]' ROI entry")
    core = cores[0]

    logs = stdout_file.read_text(encoding="utf-8", errors="replace")
    warmup_matches = WARMUP_COMPLETE_RE.findall(logs)
    sim_matches = SIM_COMPLETE_RE.findall(logs)
    if len(warmup_matches) != 1:
        raise ValueError(
            f"incomplete stdout.log: expected 1 warmup completion line, found {len(warmup_matches)}"
        )
    if len(sim_matches) != 1:
        raise ValueError(
            f"incomplete stdout.log: expected 1 simulation completion line, found {len(sim_matches)}"
        )

    warmup_instructions = require_int(int(warmup_matches[0][0]), minimum=0, label="warmup instructions")
    instructions = require_int(core.get("instructions"), minimum=1, label="measured instructions")
    cycles = require_int(core.get("cycles"), minimum=1, label="simulated cycles")

    log_instructions, log_cycles = map(int, sim_matches[0])
    if (instructions, cycles) != (log_instructions, log_cycles):
        raise ValueError(
            f"stats.json ({instructions} inst, {cycles} cycles) disagrees with "
            f"stdout.log ({log_instructions} inst, {log_cycles} cycles)"
        )

    cache_block = measured.get(cache)
    if not isinstance(cache_block, dict):
        return {
            "warmup_instructions": warmup_instructions,
            "measured_instructions": instructions,
            "cycles": cycles,
            "cache_level": cache,
            "demand_accesses": None,
            "demand_misses": None,
            "counter_note": f"missing {cache} section in Simulation ROI",
        }

    try:
        hits = 0
        misses = 0
        for kind in DEMAND_TYPES:
            entry = cache_block[kind]
            hits += require_int(entry["hit"][0], minimum=0, label=f"{cache}.{kind}.hit[0]")
            misses += require_int(entry["miss"][0], minimum=0, label=f"{cache}.{kind}.miss[0]")
        accesses = hits + misses
        note = "" if accesses > 0 else f"zero {cache} demand accesses"
    except (KeyError, TypeError, IndexError, ValueError) as exc:
        accesses = None
        misses = None
        note = f"unavailable {cache} LOAD/RFO counter ({exc})"

    return {
        "warmup_instructions": warmup_instructions,
        "measured_instructions": instructions,
        "cycles": cycles,
        "cache_level": cache,
        "demand_accesses": accesses,
        "demand_misses": misses,
        "counter_note": note,
    }


def infer_prefetch_variant(config, expected_variant=None):
    """Identify prefetcher/capacity variant from ChampSim config.json and verify metadata."""
    try:
        prefetchers = [config[level]["prefetcher"] for level in ("L1D", "L2C", "LLC")]
    except (KeyError, TypeError) as exc:
        raise ValueError(f"config.json missing L1D/L2C/LLC prefetcher fields ({exc})") from exc

    llc_sets = (config.get("LLC") or {}).get("sets")
    if prefetchers == ["berti", "pythia", "no"]:
        inferred = "llc-large" if llc_sets == 8192 else "baseline"
    elif prefetchers == ["no", "no", "no"]:
        inferred = "off"
    else:
        raise ValueError(f"unsupported prefetcher configuration: {prefetchers!r}")

    if expected_variant is not None and expected_variant != inferred:
        raise ValueError(
            f"variant mismatch: run.json says {expected_variant!r}, config.json has {inferred!r}"
        )
    return inferred


def read_verified_attempt(attempt_dir, manifest=None, cache="LLC", verify_checksums=True):
    """Read, validate, and enrich one ChampSim attempt directory."""
    directory = Path(attempt_dir)
    run_file = directory / "run.json"
    if not run_file.exists():
        raise ValueError(f"missing run.json in {directory}")

    details = json.loads(run_file.read_text(encoding="utf-8"))
    if details.get("status") != "complete":
        raise ValueError(details.get("error") or f"incomplete status: {details.get('status')!r}")
    if details.get("exit_code", 0) != 0:
        raise ValueError(f"non-zero exit_code: {details.get('exit_code')!r}")
    if details.get("run_id") != directory.parent.name:
        raise ValueError(
            f"run_id {details.get('run_id')!r} does not match directory {directory.parent.name!r}"
        )

    stats_path = directory / "stats.json"
    stdout_path = directory / "stdout.log"
    config_path = directory / "config.json"
    if not config_path.exists():
        raise ValueError(f"missing config.json in {directory}")

    if verify_checksums:
        for path, key in (
            (stats_path, "stats_sha256"),
            (stdout_path, "stdout_sha256"),
            (config_path, "config_sha256"),
        ):
            expected_hash = details.get(key)
            if expected_hash and path.exists() and sha256(path) != expected_hash:
                raise ValueError(f"evidence checksum mismatch for {path.name}")

    config = json.loads(config_path.read_text(encoding="utf-8"))
    variant = infer_prefetch_variant(config, details.get("variant"))
    details["variant"] = variant

    llc_cfg = config.get("LLC") or {}
    llc_sets = llc_cfg.get("sets")
    llc_ways = llc_cfg.get("ways")
    block_size = config.get("block_size")
    if all(isinstance(v, int) and v > 0 for v in (llc_sets, llc_ways, block_size)):
        details["llc_sets"] = llc_sets
        details["llc_ways"] = llc_ways
        details["block_size"] = block_size
        details["llc_capacity_mib"] = (llc_sets * llc_ways * block_size) / (1024 * 1024)

    parsed = parse_champsim_outputs(stats_path, stdout_path, cache=cache)
    for key, value in parsed.items():
        if key in details and details[key] != value:
            raise ValueError(
                f"parsed {key}={value!r} disagrees with run.json {key}={details[key]!r}"
            )
    details.update(parsed)

    for window_key in ("warmup_instructions", "measured_instructions"):
        requested_key = f"requested_{window_key}"
        if requested_key in details and details[window_key] != details[requested_key]:
            raise ValueError(
                f"actual {window_key}={details[window_key]} differs from "
                f"{requested_key}={details[requested_key]}"
            )

    if manifest and details.get("trace_id") in manifest:
        manifest_row = manifest[details["trace_id"]]
        for field in ("sha256", "source", "context_tokens", "window"):
            if manifest_row.get(field) and str(details.get(field)) != str(manifest_row[field]):
                raise ValueError(
                    f"metadata {field}={details.get(field)!r} disagrees with manifest "
                    f"{manifest_row[field]!r}"
                )

    details["raw_log"] = stdout_path.as_posix()
    details["stats_path"] = stats_path.as_posix()
    details["attempt_dir"] = directory.as_posix()
    return details, config

"""Metric calculations and pair validation for ChampSim cache analysis."""

from configs.m4_llc_capacity.prepare import validate_llc_capacity_pair
from configs.resolve import data_prefetch_pair


PAIR_MATCH_KEYS = (
    "trace_id",
    "sha256",
    "source",
    "window",
    "context_tokens",
    "complete_measured_tokens",
    "warmup_instructions",
    "measured_instructions",
    "requested_warmup_instructions",
    "requested_measured_instructions",
    "simulator_commit",
    "simulator_patch_sha256",
    "compiler",
    "cache_level",
)


def require_int(value, *, minimum=0, label="counter"):
    """Validate an integer counter without accepting booleans or floats."""
    if type(value) is not int or value < minimum:
        raise ValueError(f"expected integer {label} >= {minimum}, got {value!r}")
    return value


def compute_ipc(measured_instructions, simulated_cycles):
    """Return IPC = measured instructions / simulated cycles, or None on invalid/zero denominator."""
    if measured_instructions is None or simulated_cycles is None:
        return None
    if measured_instructions <= 0 or simulated_cycles <= 0:
        return None
    return measured_instructions / simulated_cycles


def compute_miss_rate(demand_misses, demand_accesses):
    """Return LLC demand miss rate = misses / accesses, or None if unavailable or zero accesses."""
    if demand_misses is None or demand_accesses is None:
        return None
    if demand_accesses <= 0 or demand_misses < 0:
        return None
    return demand_misses / demand_accesses


def compute_mpki(demand_misses, measured_instructions):
    """Return misses per 1,000 instructions, or None if unavailable or zero instructions."""
    if demand_misses is None or measured_instructions is None:
        return None
    if measured_instructions <= 0 or demand_misses < 0:
        return None
    return 1000.0 * demand_misses / measured_instructions


def enrich_run_metrics(details):
    """Compute derived metrics on a run record safely, returning a new dict."""
    record = dict(details)
    instructions = record.get("measured_instructions")
    cycles = record.get("cycles")
    accesses = record.get("demand_accesses")
    misses = record.get("demand_misses")
    raw_tokens = record.get("complete_measured_tokens")
    tokens = int(raw_tokens) if raw_tokens not in (None, "") else 0
    if tokens < 0:
        raise ValueError(f"complete_measured_tokens must be non-negative, got {tokens!r}")

    record["ipc"] = compute_ipc(instructions, cycles)
    record["demand_miss_rate"] = compute_miss_rate(misses, accesses)
    record["demand_mpki"] = compute_mpki(misses, instructions)
    record["cycles_per_token"] = (cycles / tokens) if (tokens > 0 and cycles is not None) else None
    record["demand_misses_per_token"] = (
        (misses / tokens) if (tokens > 0 and misses is not None) else None
    )
    return record


def compute_paired_speedup(baseline, off, baseline_config=None, off_config=None):
    """Return baseline_cycles / off_cycles after verifying the two runs form a valid matched pair."""
    if baseline.get("variant") != "baseline" or off.get("variant") != "off":
        raise ValueError("expected a baseline and prefetch-off pair")
    for key in PAIR_MATCH_KEYS:
        if baseline.get(key) != off.get(key):
            raise ValueError(f"mismatched pair on {key}: {baseline.get(key)!r} vs {off.get(key)!r}")
    if baseline_config is not None and off_config is not None:
        data_prefetch_pair(baseline_config, off_config)
    base_cycles = require_int(baseline.get("cycles"), minimum=1, label="baseline cycles")
    off_cycles = require_int(off.get("cycles"), minimum=1, label="off cycles")
    return base_cycles / off_cycles


def compute_llc_capacity_speedup(baseline, large_llc, baseline_config=None, large_llc_config=None):
    """Return baseline_cycles / large_llc_cycles after verifying doubled LLC capacity only."""
    if baseline.get("variant") != "baseline" or large_llc.get("variant") != "llc-large":
        raise ValueError("expected a baseline (3 MiB) and llc-large (6 MiB) pair")
    for key in PAIR_MATCH_KEYS:
        if baseline.get(key) != large_llc.get(key):
            raise ValueError(
                f"mismatched pair on {key}: {baseline.get(key)!r} vs {large_llc.get(key)!r}"
            )
    if baseline_config is not None and large_llc_config is not None:
        validate_llc_capacity_pair(baseline_config, large_llc_config)
    base_cycles = require_int(baseline.get("cycles"), minimum=1, label="baseline cycles")
    large_cycles = require_int(large_llc.get("cycles"), minimum=1, label="large LLC cycles")
    return base_cycles / large_cycles

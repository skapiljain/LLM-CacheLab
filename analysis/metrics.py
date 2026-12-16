"""Extract measured counters from the pinned DPC-4 ChampSim JSON output."""

import json
import re

DEMAND_TYPES = ("LOAD", "RFO")


def counter(value, *, minimum=0):
    if type(value) is not int or value < minimum:
        raise ValueError(f"expected an integer counter >= {minimum}, got {value!r}")
    return value


def read_metrics(stats_path, stdout_path, cache="LLC"):
    phases = json.loads(stats_path.read_text(encoding="utf-8"))
    measured, = (phase["roi"] for phase in phases if phase["name"] == "Simulation")
    core, = measured["cores"]
    logs = stdout_path.read_text(encoding="utf-8", errors="replace")
    warmup, = re.findall(r"^Warmup complete CPU 0 instructions: (\d+) ", logs, re.MULTILINE)
    finished, = re.findall(r"^Simulation complete CPU 0 instructions: (\d+) cycles: (\d+) ", logs, re.MULTILINE)
    instructions = counter(core["instructions"], minimum=1)
    cycles = counter(core["cycles"], minimum=1)
    if (instructions, cycles) != tuple(map(int, finished)):
        raise ValueError("measured JSON instructions/cycles disagree with the completion log")

    counters = measured.get(cache, {})
    try:
        demand = {
            name: sum(counter(counters[kind][name][0]) for kind in DEMAND_TYPES)
            for name in ("hit", "miss")
        }
        accesses, misses = demand["hit"] + demand["miss"], demand["miss"]
        reason = "" if accesses else "zero LLC demand accesses"
    except (KeyError, ValueError, TypeError, IndexError) as error:
        accesses = misses = None
        reason = f"unavailable {cache} LOAD/RFO counter ({error})"
    return {
        "warmup_instructions": int(warmup),
        "measured_instructions": instructions,
        "cycles": cycles,
        "cache_level": cache,
        "demand_accesses": accesses,
        "demand_misses": misses,
        "counter_note": reason,
    }


def speedup(baseline, off):
    keys = (
        "trace_id", "sha256", "source", "window", "context_tokens", "complete_measured_tokens",
        "warmup_instructions", "measured_instructions",
        "requested_warmup_instructions", "requested_measured_instructions",
        "simulator_commit", "simulator_patch_sha256", "compiler", "cache_level",
    )
    if baseline["variant"] != "baseline" or off["variant"] != "off":
        raise ValueError("expected a baseline/off pair")
    for key in keys:
        if baseline[key] != off[key]:
            raise ValueError(f"pair differs in {key}")
    return counter(baseline["cycles"], minimum=1) / counter(off["cycles"], minimum=1)

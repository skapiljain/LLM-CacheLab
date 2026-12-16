"""Generate and validate isolated 3 MiB vs. 6 MiB LLC capacity configs for ChampSim."""

import json
from pathlib import Path

REFERENCE_CONFIG = Path("results/raw/short-baseline-p01/attempt-002/config.json")
OUTPUT_DIR = Path("configs/m4_llc_capacity")


def validate_llc_capacity_pair(baseline_cfg, large_cfg):
    """Verify two ChampSim configs differ only in executable_name and doubled LLC sets."""
    if baseline_cfg["LLC"]["sets"] != 4096 or baseline_cfg["LLC"]["ways"] != 12 or baseline_cfg["block_size"] != 64:
        raise ValueError("unexpected baseline LLC geometry (expected 4096 sets x 12 ways x 64B = 3 MiB)")
    expected = json.loads(json.dumps(baseline_cfg))
    expected["executable_name"] = large_cfg["executable_name"]
    expected["LLC"]["sets"] *= 2
    if expected != large_cfg:
        raise ValueError("larger LLC config changes parameters beyond LLC sets and executable_name")
    return True


def build_configs(reference_path=REFERENCE_CONFIG, out_dir=OUTPUT_DIR):
    """Write 3 MiB (baseline) and 6 MiB (double LLC sets) config files from the pinned reference."""
    base_cfg = json.loads(Path(reference_path).read_text(encoding="utf-8"))
    large_cfg = json.loads(json.dumps(base_cfg))
    large_cfg["executable_name"] = "1C.fullBW.llc-large"
    large_cfg["LLC"]["sets"] = base_cfg["LLC"]["sets"] * 2

    validate_llc_capacity_pair(base_cfg, large_cfg)

    target = Path(out_dir)
    target.mkdir(parents=True, exist_ok=True)
    base_out = target / "1C.fullBW.llc-3mib.json"
    large_out = target / "1C.fullBW.llc-6mib.json"
    base_out.write_text(json.dumps(base_cfg, indent=2) + "\n", encoding="utf-8")
    large_out.write_text(json.dumps(large_cfg, indent=2) + "\n", encoding="utf-8")
    return base_out, large_out


if __name__ == "__main__":
    base_file, large_file = build_configs()
    print(f"Generated {base_file.as_posix()} (3 MiB) and {large_file.as_posix()} (6 MiB)")

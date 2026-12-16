"""Freeze the two DPC-4 single-core full-bandwidth build inputs."""

import json
from pathlib import Path
import sys


def data_prefetch_pair(baseline, off):
    reference = json.loads(json.dumps(baseline))
    if [reference[level]["prefetcher"] for level in ("L1D", "L2C", "LLC")] != ["berti", "pythia", "no"]:
        raise ValueError("unexpected DPC-4 baseline data prefetchers")
    for level in ("L1D", "L2C"):
        reference[level]["prefetcher"] = "no"
    reference["executable_name"] = off["executable_name"]
    if reference != off:
        raise ValueError("configuration difference extends beyond the two data prefetchers")


if __name__ == "__main__":
    source, output = map(Path, sys.argv[1:3])
    baseline = json.loads((source / "dpc4/1C.fullBW.baseline.json").read_text())
    off = json.loads((source / "dpc4/1C.fullBW.nopref.json").read_text())
    # Upstream also changes L1D's address mode. Hold it fixed to isolate the modules.
    off["L1D"]["virtual_prefetch"] = baseline["L1D"]["virtual_prefetch"]
    data_prefetch_pair(baseline, off)
    configs = {"baseline": baseline, "off": off}
    if sys.argv[3:] == ["--p15"]:
        larger = json.loads(json.dumps(baseline))
        larger["executable_name"] = "1C.fullBW.llc-large"
        larger["LLC"]["sets"] *= 2
        configs["llc-large"] = larger
    for name, config in configs.items():
        (output / f"{name}.json").write_text(json.dumps(config, indent=2) + "\n")

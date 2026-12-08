"""Check a skipped slice and a different marked invocation on a fixed-address program."""

from pathlib import Path
from tempfile import mkdtemp

from analysis.diagnosis import read_csv, trace_pcs
from tracing.capture import capture


if __name__ == "__main__":
    manifest = Path(mkdtemp(prefix="window-check-", dir=".cache")) / "manifest.csv"
    for name, count, skip, decode in (("prefix", 7000, 0, 2), ("slice", 5000, 1111, 2),
                                      ("second", 5000, 0, 3)):
        if capture("tiny", f"p15-{name}", count, 0, 1500, manifest, skip=skip, decode=decode):
            raise SystemExit(1)
    prefix, sliced, second = (list(trace_pcs(row["path"])) for row in read_csv(manifest))
    if sliced != prefix[1111:6111] or second == prefix[:5000]:
        raise SystemExit("decode index or skip did not select the expected program counters")
    print("Exact 5,000-record slice matched its prefix offset; decode index 3 selected different instructions.")

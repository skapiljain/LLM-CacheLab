"""Prepare bounded DPC-4 excerpts and a same-instruction warm-up check."""

import argparse
import gzip
import json
import lzma
from pathlib import Path
import re
import subprocess

from analysis.diagnosis import read_csv, table
from experiments.records import sha256, write_json
from tracing.capture import PUBLIC_URL

ROOT = Path("results/p15")
CACHE = Path(".cache/downloads/p15")
BASE = "https://pub-c31f67d79d1b4cd28ff320612b1a9f84.r2.dev"
SOURCES = {
    "dpc4-llama2": "ai-ml/llama2.c-llama2_7b.14.champsimtrace.gz",
    "dpc4-stable-diffusion": "ai-ml/stable-diffusion.cpp-v1-5-pruned-emaonly.1.champsimtrace.gz",
}
COUNT = 1_100_000
SIZE = 16 * 1024**2


def archive_prefix(name, url):
    path = CACHE / f"{name}.champsimtrace.xz"
    metadata = ROOT / "public" / f"{name}.json"
    if path.is_file() and metadata.is_file():
        previous = json.loads(metadata.read_text())
        if previous["sha256"] != sha256(path):
            raise ValueError("cached DPC-4 excerpt checksum changed")
        return path
    part, headers = (CACHE / f"{name}.{suffix}" for suffix in ("gzip-prefix", "headers"))
    subprocess.run(["curl", "--fail", "--silent", "--show-error", "--max-time", "90",
                    "--range", f"0-{SIZE - 1}", "--max-filesize", str(SIZE),
                    "--dump-header", headers, "--output", part, url], check=True)
    header = headers.read_text()
    content_range = re.search(r"^Content-Range: (bytes 0-\d+/\d+)$", header, flags=re.I | re.M)
    if not content_range or not content_range[1].startswith(f"bytes 0-{SIZE - 1}/") or part.stat().st_size != SIZE:
        raise ValueError("mirror did not return the complete bounded byte-range request")
    with gzip.open(part, "rb") as source, lzma.open(path, "wb", preset=1) as output:
        for start in range(0, COUNT, 8192):
            expected = 64 * min(8192, COUNT - start)
            data = source.read(expected)
            if len(data) != expected or any(data[i] > 1 for i in range(8, len(data), 64)):
                raise ValueError("unexpected standard 64-byte ChampSim trace format")
            output.write(data)
    write_json(metadata, {"url": url, "content_range": content_range[1], "records": COUNT,
                          "sha256": sha256(path), "archive": path.as_posix()})
    return path


def prepare():
    CACHE.mkdir(parents=True, exist_ok=True)
    (ROOT / "public").mkdir(exist_ok=True)
    records = [
        ("dpc4-fotonik3d-longer", Path(".cache/downloads/fotonik3d.champsimtrace.xz"), PUBLIC_URL,
         "", 1_000_000, 5_000_000),
    ]
    for name, trace in SOURCES.items():
        url = f"{BASE}/{trace}"
        records.append((name, archive_prefix(name, url), url, COUNT, 100_000, 900_000))
    entries = []
    for name, path, url, available, warm, measured in records:
        entries.append({
            "trace_id": name, "source": "public", "sha256": sha256(path), "path": path.as_posix(),
            "retrieval": url, "workload_id": "", "model_id": "", "prompt_id": "", "context_tokens": "",
            "window": "bounded public prefix", "trace_instructions": available, "warmup_instructions": warm,
            "measured_instructions": measured, "complete_measured_tokens": "", "region_labels": "unavailable",
        })
    table(ROOT / "public-manifest.csv", entries)


def cold():
    entry = next(row for row in read_csv(ROOT / "diagnosis/candidate-manifest.csv")
                 if row["trace_id"] == "short-p15-candidate")
    source = Path(entry["path"])
    if sha256(source) != entry["sha256"]:
        raise ValueError("candidate archive checksum mismatch")
    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / "short-candidate-cold.champsimtrace.xz"
    warm = int(entry["warmup_instructions"])
    with lzma.open(source, "rb") as stream, lzma.open(path, "wb", preset=1) as sink:
        stream.seek(warm * 64)
        while chunk := stream.read(2**20):
            sink.write(chunk)
    # The simulator sees precisely the same measured instruction sequence, without warm-up.
    # Region maps are omitted for this derived archive and the original run provides attribution.
    entry.update(trace_id="short-candidate-cold", sha256=sha256(path), path=path.as_posix(),
                 warmup_instructions=0, trace_instructions=int(entry["trace_instructions"]) - warm,
                 region_labels="unavailable", window="same measured interval as short candidate, zero warm-up")
    table(ROOT / "diagnosis/cold-manifest.csv", [entry])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("public", "cold"))
    args = parser.parse_args()
    (prepare if args.action == "public" else cold)()

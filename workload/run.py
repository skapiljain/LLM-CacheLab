"""Record and verify the CPU workload's token boundaries."""

import argparse
import json
from pathlib import Path
import sys

from experiments.records import attempt, execute, sha256, write_json

MODEL = Path(".cache/downloads/qwen2.5-0.5b-instruct-q4_k_m.gguf")
MODEL_SHA = "74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db"
MODEL_ID = "Qwen/Qwen2.5-0.5B-Instruct-GGUF:q4_k_m"
MODEL_REVISION = "9217f5db79a29953eb74d5343926648285ec7e67"
BUILD = Path(".cache/build/workload")
PROMPT = Path("workload/history.txt")
DEPTHS = {"short": 512, "middle": 1024, "long": 2048}


def invocation(depth, *, prompt=PROMPT, seed=42, sample="p01"):
    context_tokens, generated = DEPTHS[depth], 4
    if sha256(MODEL) != MODEL_SHA:
        raise ValueError("model SHA-256 mismatch")
    binary = BUILD / "cachelab-decode"
    command = [binary, MODEL, prompt, context_tokens, generated, seed]
    return command, {
        "workload_id": f"{depth}-{sample}",
        "prompt_id": f"{prompt.stem}-{depth}-{sample}" if prompt != PROMPT else f"observatory-{depth}-{sample}",
        "prompt_sha256": sha256(prompt),
        "model_id": MODEL_ID,
        "model_revision": MODEL_REVISION,
        "model_sha256": MODEL_SHA,
        "llama_cpp_commit": (BUILD / "revision.txt").read_text().strip(),
        "binary_sha256": sha256(binary),
        "context_tokens": context_tokens,
        "requested_generated_tokens": generated,
        "seed": seed,
        "sampler": "top-k 40 followed by seeded sampling",
        "capture_boundary": "cachelab_decode_begin/end surround the llama_decode call for generated token 2",
    }


def verify(events_path, metadata):
    events = [json.loads(line) for line in events_path.read_text(encoding="utf-8").splitlines()]
    settings = events[0]
    expected_depth = metadata["context_tokens"]
    if (settings["event"], settings["gpu_layers"], settings["threads"], settings["threads_batch"]) != ("settings", 0, 1, 1):
        raise ValueError("unexpected workload settings")
    if settings["context_tokens"] != expected_depth or len(settings["prompt_tokens"]) != expected_depth:
        raise ValueError("unexpected prompt token count")
    generated = metadata["requested_generated_tokens"]
    expected = [("prefill_end", None), ("generated", 1)]
    for index in range(2, generated + 1):
        expected.extend((("decode_begin", index), ("decode_end", index), ("generated", index)))
    if [(entry["event"], entry.get("generated_index", entry.get("index"))) for entry in events[1:]] != expected:
        raise ValueError("missing or out-of-order workload token boundary")
    return {"generated_tokens": generated, "threads": 1, "gpu_layers": 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("depth", choices=DEPTHS)
    args = parser.parse_args()
    command, metadata = invocation(args.depth)
    directory = attempt("workload/runs", metadata["workload_id"])
    record = execute(command, directory, "events.jsonl", "llama.log", metadata)
    if record["status"] != "failed":
        try:
            record.update(verify(directory / "events.jsonl", metadata), status="complete")
        except (IndexError, KeyError, ValueError) as error:
            record.update(status="failed", error=str(error))
        write_json(directory / "run.json", record)
    print(f"{record['status']} {directory}")
    return record["status"] != "complete"


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError) as error:
        sys.exit(str(error))

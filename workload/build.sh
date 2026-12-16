#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
source_dir="$root/.cache/upstream/llama.cpp"
build="$root/.cache/build/workload"
revision=a7a98e0fffed794396b3fbad4dcdbbc184963645
test "$(git -C "$source_dir" rev-parse HEAD)" = "$revision"
cmake -S "$root/workload" -B "$build" -G Ninja -DCMAKE_BUILD_TYPE=Release -DLLAMA_SOURCE="$source_dir"
cmake --build "$build" --target cachelab-decode -j "${JOBS:-3}"
printf '%s\n' "$revision" > "$build/revision.txt"

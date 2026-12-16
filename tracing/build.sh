#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
downloads="$root/.cache/upstream"
pin="$downloads/pin-external-4.4-99977-g54fbb8814-gcc-linux"
build="$root/.cache/build/tracing"
mkdir -p "$build"
cp "$root/tracing/Makefile" "$root/tracing/cachelab_tracer.cpp" "$build/"
make -C "$build" PIN_ROOT="$pin" CHAMPSIM_ROOT="$downloads/champsim" LLAMA_ROOT="$downloads/llama.cpp"
g++ -O2 -rdynamic -no-pie "$root/tracing/tiny.cpp" -o "$build/tiny"

#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
cache="$PWD/.cache"
mkdir -p "$cache/upstream" "$cache/downloads"

fetch() {
    local url=$1 dest="$cache/downloads/$2" hash=$3 part
    if [[ ! -f $dest ]]; then
        part="$(mktemp "$dest.part.XXXXXX")"
        curl --fail --location --silent --show-error --retry 2 "$url" -o "$part"
        printf '%s  %s\n' "$hash" "$part" | sha256sum -c
        mv "$part" "$dest"
    fi
    printf '%s  %s\n' "$hash" "$dest" | sha256sum -c
}

checkout() {
    local url=$1 dest="$cache/upstream/$2" revision=$3
    if [[ ! -d $dest/.git ]]; then
        git init "$dest"
        git -C "$dest" remote add origin "$url"
    fi
    if [[ $(git -C "$dest" rev-parse --verify HEAD 2>/dev/null || true) != "$revision" ]]; then
        git -C "$dest" fetch --depth 1 origin "$revision"
        git -C "$dest" checkout --detach FETCH_HEAD
    fi
    test "$(git -C "$dest" rev-parse HEAD)" = "$revision"
}

case "${1:-sources}" in
sources)
    checkout https://github.com/CMU-SAFARI/ChampSim.git champsim 6513c5c45212ca677a9f046a51f278a70b0360f0
    checkout https://github.com/ggml-org/llama.cpp.git llama.cpp a7a98e0fffed794396b3fbad4dcdbbc184963645
    ;;
model)
    model=qwen2.5-0.5b-instruct-q4_k_m.gguf
    fetch "https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/resolve/9217f5db79a29953eb74d5343926648285ec7e67/$model?download=true" \
        "$model" 74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db
    ;;
pin)
    release=pin-external-4.4-99977-g54fbb8814-gcc-linux
    fetch "https://software.intel.com/sites/landingpage/pintool/downloads/$release.tar.gz" pin-4.4.tar.gz \
        3138183a5d2b51ea5c8f29edd148b67ac9c249e2c510cc0e9e2a5880f523a34c
    if [[ ! -f $cache/upstream/$release/pin ]]; then
        tar -xzf "$cache/downloads/pin-4.4.tar.gz" -C "$cache/upstream"
    fi
    ;;
public)
    fetch https://traces.rbera.com/dpc4/SPEC17/649.fotonik3d_s-1B.champsimtrace.xz fotonik3d.champsimtrace.xz \
        ecdc1feb586b636273bc7f7572d181a2358c9f5680fbe97eb22002ed4763fa6e
    ;;
*)
    echo "usage: bash experiments/fetch.sh [sources|model|pin|public]" >&2
    exit 2
    ;;
esac

#!/usr/bin/env bash
set -uo pipefail
cd "$(dirname "$0")/.."
manifest="${1:-traces/manifest.csv}"
raw="${2:-results/raw}"
failed=0
for depth in short long; do
    for variant in baseline off; do
        python3 -m experiments.run "$depth-decode-p01" "$variant" "$depth-$variant-p01" \
            --manifest "$manifest" --raw "$raw" || failed=1
    done
done
exit "$failed"

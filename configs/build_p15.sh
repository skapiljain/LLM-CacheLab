#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
upstream="$root/.cache/upstream/champsim"
output="$root/.cache/build/p15-simulator"
source_dir="$output/source"
revision=6513c5c45212ca677a9f046a51f278a70b0360f0
test "$(git -C "$upstream" rev-parse HEAD)" = "$revision"
mkdir -p "$source_dir"

# Isolate the study builds from the pinned pilot binaries and source edits.
if [[ ! -e "$source_dir/.cachelab-source" ]]; then
    git -C "$upstream" archive "$revision" | tar -x -C "$source_dir"
    printf '%s\n' "$revision" > "$source_dir/.cachelab-source"
fi
cd "$source_dir"
test "$(cat .cachelab-source)" = "$revision"
for patch in exact-retirement p15-runtime; do
    file="$root/configs/$patch.patch"
    if patch -p1 --forward --dry-run --silent < "$file" >/dev/null 2>&1; then
        patch -p1 --forward --silent < "$file"
    else
        patch -p1 --reverse --dry-run --silent < "$file"
    fi
done
cp "$root/configs/p15_evidence.h" inc/
sed -e 's/-lCLI11 //g' \
    -e '/^-include /s/foreach build_id,TEST /foreach build_id,/' \
    -e '/^-include /s/ $(test_base_objs)//' Makefile > CacheLab.mk
sed -i 's/^-g3$/-g0/' global.options
python3 "$root/configs/resolve.py" "$source_dir" "$output" --p15
./config.sh --join chain --no-compile-all-modules "$output/baseline.json" "$output/off.json" "$output/llc-large.json"
printf '%s\n' "-I$source_dir/inc" > absolute.options
make -f CacheLab.mk -j "${JOBS:-2}"
cp bin/1C.fullBW.baseline bin/1C.fullBW.nopref bin/1C.fullBW.llc-large "$output/"
(
    cd "$output"
    sha256sum 1C.fullBW.baseline 1C.fullBW.nopref 1C.fullBW.llc-large > binaries.sha256
    printf '%s\n' "$revision" > revision.txt
    cat "$root/configs/exact-retirement.patch" "$root/configs/p15-runtime.patch" "$root/configs/p15_evidence.h" |
        sha256sum | cut -d ' ' -f 1 > patch.sha256
    g++ --version | head -1 > compiler.txt
)

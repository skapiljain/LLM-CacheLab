#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
source_dir="$root/.cache/upstream/champsim"
output="$root/.cache/build/simulator"
revision=6513c5c45212ca677a9f046a51f278a70b0360f0
test "$(git -C "$source_dir" rev-parse HEAD)" = "$revision"
mkdir -p "$output"

# The Ubuntu CLI11 package is header-only. Filter just its redundant link flag.
cd "$source_dir"
patch_file="$root/configs/exact-retirement.patch"
if git apply --check "$patch_file" 2>/dev/null; then
    git apply "$patch_file"
else
    git apply --reverse --check "$patch_file"
fi
# The pilot build also skips dependency scans for upstream's separate test targets.
sed -e 's/-lCLI11 //g' \
    -e '/^-include /s/foreach build_id,TEST /foreach build_id,/' \
    -e '/^-include /s/ $(test_base_objs)//' Makefile > CacheLab.mk
python3 "$root/configs/resolve.py" "$source_dir" "$output"
./config.sh --join chain --no-compile-all-modules "$output/baseline.json" "$output/off.json"
sed -i 's/ -isystem *$//' absolute.options
make -f CacheLab.mk -j "${JOBS:-3}"
cp bin/1C.fullBW.baseline bin/1C.fullBW.nopref "$output/"
(
    cd "$output"
    sha256sum 1C.fullBW.baseline 1C.fullBW.nopref > binaries.sha256
    printf '%s\n' "$revision" > revision.txt
    sha256sum "$patch_file" | cut -d ' ' -f 1 > patch.sha256
    g++ --version | head -1 > compiler.txt
)

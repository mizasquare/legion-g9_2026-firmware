#!/bin/bash
# Disassemble and decompile a decrypted G9 image with Ghidra (headless).
#   GHIDRA=~/ghidra_11.3.1_PUBLIC tools/re/analyze.sh ota_plain.bin out_dir tag
# Writes out_dir/tag.lst (listing), tag.c (decompiler output) and tag.funcs (function list with callers
# and callees). ota_plain.bin comes from `tools/g9fw2026.py decrypt` (2025: `tools/g9fw.py`). Needs the pi32v2 language of
# quarkslab/ghidra-jieli installed in Ghidra and fixed with patch_ghidra_jieli.py: see docs/stock-firmware.md.
set -euo pipefail
G=${GHIDRA:?set GHIDRA to the Ghidra install directory}
IMAGE=$(realpath "${1:?usage: analyze.sh <decrypted ota.bin> <out dir> <tag>}")
OUT=$(realpath -m "${2:?out dir}")
TAG=${3:?tag}
HERE=$(cd "$(dirname "$0")" && pwd)
PROJECT=$(mktemp -d)
trap 'rm -rf "$PROJECT"' EXIT
mkdir -p "$OUT"
# The whole ota.bin is mapped at 0x1dfc000, so that file offset = address - 0x1dfc000 as in the patches.
"$G/support/analyzeHeadless" "$PROJECT" g9 -import "$IMAGE" \
  -loader BinaryLoader -loader-baseAddr 0x1dfc000 -processor pi32v2:LE:32:default \
  -scriptPath "$HERE" -preScript G9Setup.py -postScript G9Export.py "$OUT" "$TAG" \
  > "$OUT/$TAG.log" 2>&1
grep -E "^(RAM image|app\.bin|seed pass|instructions|functions)" "$OUT/$TAG.log"

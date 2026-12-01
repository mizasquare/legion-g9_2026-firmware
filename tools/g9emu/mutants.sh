#!/bin/bash
# Negative tests: run deliberately broken 0.14 images and check the emulator notices each one.
S=$(cd "$(dirname "$0")" && pwd)
F=${F:-$S/../../../firmware2026}
O=$S/results/mutants
mkdir -p $O
python3 -I $S/mutate.py $F/ota_combo2026_plain.bin $F/mut > $O/mutants.tsv || exit 1
export G9_POKES="5f3d=1,6058=10000:4,61c4=0:4"
export G9_INJECT=30000000
export G9_CASES=$S/cases.txt
one() {  # name image
  G9_RAMDUMP=$O/$1.ram bash $S/run.sh "$2" 40000000 2>&1 | grep -E '^(UART|INJECT|CASE|     send|FAULT|STUCK|final)' > $O/$1.txt
}
export -f one; export S O
{ echo "baseline ota_combo2026_plain.bin"; cut -f1 $O/mutants.tsv | sed 's|.*|& mut/&.bin|'; } \
  | xargs -P 7 -L 1 bash -c 'one "$0" "$1"'
python3 -I $S/verdict.py $O $O/mutants.tsv | tee $O/verdict.txt

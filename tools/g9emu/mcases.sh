#!/bin/bash
# Glue cases with the key handler's pressed word 0x6000 forced to M (bit 30), on 0.14, 0.15, 0.17, 0.18.
# cases.sh leaves 0x6000 at 0, so the stock M gate (0x1e1d364 / 0x1e1e110) never closes there.
S=$(cd "$(dirname "$0")" && pwd)
export G9_POKES="5f3d=1,6058=10000:4,61c4=0:4,6000=40000000:4"
export G9_INJECT=30000000
export G9_CASES=$S/cases.txt
for img in ota_combo2026_plain.bin:014 ota_combo2026_015_plain.bin:015 ota_combo2026_017_plain.bin:017 ota_combo2026_018_plain.bin:018; do
  bash $S/run.sh ${img%%:*} 40000000 | grep -E '^(INJECT|CASE|     send|FAULT)' > $S/results/mcases_${img##*:}.txt
done
for v in 014 015 017 018; do echo "=== $v with M in pressed word"; cat $S/results/mcases_$v.txt; done

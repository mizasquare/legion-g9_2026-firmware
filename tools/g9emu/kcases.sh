#!/bin/bash
# Boot each image to idle, then drive the key handler 0x1e1964a with M/Home combos; report sends and RAM changes.
S=$(cd "$(dirname "$0")" && pwd)
export G9_POKES="5f3d=1"
export G9_INJECT=30000000
export G9_CASES=$S/kcases.txt
export G9_FN=1e1964a
export G9_JIFFIES=4350:1
export G9_RAMDIFF=1
export G9_RAW2=6024
export G9_COUNT=1e19b32,1e19b38,1e19ce4,1e19d34,1e19e50,1e19ec6,1e19ef0,1e19fe2,1e1a07a,1e1a1ea
for img in combined2026_plain.bin:stock ota_combo2026_plain.bin:014; do
  bash $S/run.sh ${img%%:*} 40000000 | grep -E '^(INJECT|CASE|     send|     ram|FAULT)' > $S/kcases_${img##*:}.txt
done
echo "################ STOCK 0.10"; cat $S/kcases_stock.txt
echo "################ 0.14"; cat $S/kcases_014.txt

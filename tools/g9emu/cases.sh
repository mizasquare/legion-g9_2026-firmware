#!/bin/bash
# Boot each image to idle, then drive the glue (input -> HID report path) with the cases in cases.txt.
S=$(cd "$(dirname "$0")" && pwd)
export G9_POKES="5f3d=1,6058=10000:4,61c4=0:4"
export G9_INJECT=30000000
export G9_CASES=$S/cases.txt
export G9_COUNT=1e19b32,1e19b38,1e1d1ea,1e1d2aa,1e1d926,1e1dfd4,1e1e036,1e1e03c,1e1a3f2,1e1a410
for img in combined2026_plain.bin:stock ota_combo2026_plain.bin:014; do
  bash $S/run.sh ${img%%:*} 40000000 | grep -E '^(INJECT|CASE|     send|FAULT)' > $S/cases_${img##*:}.txt
done
echo "################ STOCK 0.10"; cat $S/cases_stock.txt
echo "################ 0.14"; cat $S/cases_014.txt

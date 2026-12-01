#!/bin/bash
# Boot stock 0.10 and the 0.14 candidate under identical emulation; compare UART logs.
S=$(cd "$(dirname "$0")" && pwd)
STEPS=${1:-40000000}
export G9_COUNT=1e1964a,1e19b32,1e19b38,1e19ce4,1e19d34,1e19e50,1e19ec6,1e19ef0,1e19fe2,1e1a07a,1e1a1ea,1e1d322,1e1d926,1e1dfd4,1e1e036,1e1e03c,1e1d1ea,1e1d2aa,1e1d0f4,1e180c8
bash $S/run.sh combined2026_plain.bin $STEPS > $S/log_stock.txt 2>&1
bash $S/run.sh ota_combo2026_plain.bin $STEPS > $S/log_014.txt 2>&1
for f in stock 014; do
  echo "=== $f: $(grep -c '^UART' $S/log_$f.txt) UART lines; $(grep -E '^(FAULT|STUCK|final|swi entries)' $S/log_$f.txt | tr '\n' ' ')"
done
echo "=== UART diff (stock vs 0.14):"
diff <(grep '^UART' $S/log_stock.txt) <(grep '^UART' $S/log_014.txt) && echo "identical UART output"
echo "=== hot-PC report diff:"
diff <(grep '^\[' $S/log_stock.txt) <(grep '^\[' $S/log_014.txt) && echo "identical hot-PC samples"
echo "=== patched-site coverage (stock | 0.14):"
paste <(grep '^COUNT' $S/log_stock.txt) <(grep '^COUNT' $S/log_014.txt | sed 's/^COUNT [0-9a-f]* = /=> /')

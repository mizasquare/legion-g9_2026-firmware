#!/bin/bash
# usage: [ENV=..] run.sh IMAGE_NAME STEPS [extra args]   (forces from forces.txt are added)
S=$(cd "$(dirname "$0")" && pwd)
F=${F:-$S/../../../firmware2026}
img=$1; shift
steps=$1; shift
forces=$(grep -v '^#' $S/forces.txt 2>/dev/null | awk '{print "force="$1}' | tr '\n' ' ')
cd ~/src/g9-emu
timeout 300 ./target/release/examples/g9boot "$F/$img" "$steps" $forces "$@"

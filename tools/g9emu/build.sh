#!/bin/bash
set -e
S=$(cd "$(dirname "$0")" && pwd)
E=~/src/g9-emu
cp $S/g9.rs $E/src/g9.rs
cp $S/g9boot.rs $E/examples/g9boot.rs
grep -q 'pub mod g9;' $E/src/lib.rs || python3 $S/patch.py $E
python3 $S/patch2.py $E
python3 $S/patch3.py $E
python3 $S/patch4.py $E
python3 $S/patch5.py $E
python3 $S/patch6.py $E
cd $E
export PATH=$HOME/.cargo/bin:$PATH
cargo build --release --example g9boot 2>&1 | grep -E '^(error|warning: unused)|-->|^\s+Finished' | head -40

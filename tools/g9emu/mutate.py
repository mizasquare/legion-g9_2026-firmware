"""Write deliberately broken copies of the 0.14 plaintext image (negative tests for the emulator).

usage: python -I mutate.py <ota_combo2026_plain.bin> <outdir>
Each mutant changes a few bytes at a virtual address (file offset = va - 0x1dfc000) and records
what the emulator is expected to show.
"""
import os, sys

BASE = 0x1dfc000
# name: (va, original bytes, new bytes, where it runs, expected)
MUTANTS = {
    "boot_undef":      (0x1e07122, "c4ff00080100", "ffffffffffff", "main() during boot",          "boot fault"),
    "boot_wrongcall":  (0x1e0711e, "8fea10e2",     "8fea14e2",     "main() call into RAM code",   "boot fault/divergence"),
    "nav_selfloop":    (0x1e1e03c, "0021",         "f79f",         "nav entry, every report",     "glue never returns"),
    "nav_undef":       (0x1e1e07c, "1516",         "ffff",         "nav consumer send path",      "fault on M+Left/Down/Right"),
    "nav_wrongbit":    (0x1e1e058, "4130",         "4128",         "M+Left usage bit",            "M+Left sends 03 08"),
    "nav_stackclobber":(0x1e1e080, "dee94600",     "dee94c00",     "nav writes b[sp+76]",         "ABI violation (saved r4)"),
    "nav_badret":      (0x1e1e0ae, "c0ea2500",     "c0ea2600",     "nav exit lands mid-insn",     "fault/divergence"),
    "pd_rawaddr":      (0x1e1a3f2, "41e0b064",     "41e0b464",     "paddle 1/2 read wrong word",  "paddles 1/2 missing"),
    "pd_wrongret":     (0x1e1a40c, "c0eaef16",     "c0eaf116",     "pd returns 4 bytes late",     "divergence/fault"),
    "hk_noret":        (0x1e1a43a, "c0ea3817",     "00000000",     "hk falls into stale bytes",   "fault/divergence"),
    "vol_badtarget":   (0x1e19b38, "c0ea6700",     "c0ea6800",     "key handler (runs at boot)",  "divergence/fault"),
    "m5_badtarget":    (0x1e19ec6, "c0ea1000",     "ffffffff",     "key handler M+Select branch", "NOT reached by harness"),
    "desc_corrupt":    (0x1e324d5, "05",           "00",           "HID report descriptor",       "NOT visible (no USB host)"),
}

def main():
    src, out = sys.argv[1], sys.argv[2]
    img = bytearray(open(src, "rb").read())
    os.makedirs(out, exist_ok=True)
    for name, (va, old, new, where, exp) in MUTANTS.items():
        off = va - BASE
        o, n = bytes.fromhex(old), bytes.fromhex(new)
        assert img[off:off + len(o)] == o, f"{name}: bytes at {va:#x} are {img[off:off+len(o)].hex()}, expected {old}"
        m = bytearray(img)
        m[off:off + len(n)] = n
        open(os.path.join(out, name + ".bin"), "wb").write(m)
        print(f"{name}\t{va:#x}\t{old}->{new}\t{where}\t{exp}")

if __name__ == "__main__":
    main()

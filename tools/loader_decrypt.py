#!/usr/bin/env python3
"""Decrypt the loader (bootloader) zone of a Legion G9 ota.bin.

`g9fw.py decrypt` only decrypts the *app* zone (file offset >= 0x4000); it leaves the loader zone
below 0x4000 untouched, because the loader uses a different cipher. This tool recovers that loader
zone so the `user_boot` bootloader can be disassembled.

  py -3 loader_decrypt.py legion-g9_firmware_0.48.zip loader_plain.bin
  py -3 loader_decrypt.py ota.bin loader_plain.bin
  # full plaintext image for Ghidra (loader + app), given an app-plain made by `g9fw.py decrypt`:
  py -3 loader_decrypt.py legion-g9_firmware_0.48.zip combined.bin --app-plain ota_plain.bin

Loader-zone cipher (recovered 2026-11, NOT the app zone's per-block SFC scheme):
  - layout: 0x00-0x1f header (plaintext: `XJG9`@0x4, `AC695X_TRANS`@0xf),
            0x20-ENC_HI encrypted code, ENC_HI-0x4000 plaintext config (`UPDATE_JUMP`, `RESET`...).
  - ONE continuous LFSR (poly 0x1021) over the whole encrypted region, NOT reseeded per block.
  - state starts at 0xcfea at file offset 0x20; keystream byte = (state & 0xff) ^ 0x1f.
  - advance: state = ((state << 1) & 0xffff) ^ (0x1021 if state & 0x8000 else 0).
  - plain[i] = cipher[i] ^ keystream   for i in [0x20, ENC_HI).

ENC_HI (end of encrypted region) differs slightly by model:
  - legion-g9 (2025), ota.bin 0x40000 bytes: ENC_HI = 0x3700
  - legion-g9-2026,    ota.bin 0x3f000 bytes: ENC_HI = 0x3800
Verified: both decrypt to clean strings (XJG9, user_boot, JL_SU_CMD_*, the \\G9\\g8boot\\...\\user_boot
build path, UPDATE_JUMP). See docs/dfu-entry-analysis.md and handoff/README.md.
"""
import argparse
import sys
import zipfile

POLY = 0x1021
STATE0 = 0xCFEA   # LFSR state at file offset ENC_LO
KS_XOR = 0x1F     # constant post-XOR applied to every keystream byte
ENC_LO = 0x20


def read_ota(path):
    if path.lower().endswith(".zip"):
        with zipfile.ZipFile(path) as zf:
            names = [n for n in zf.namelist() if n.endswith("ota.bin")]
            if not names:
                sys.exit("no ota.bin inside the zip")
            return zf.read(names[0])
    with open(path, "rb") as f:
        return f.read()


def default_enc_hi(size):
    # 2025 image is 0x40000, 2026 is 0x3f000 (trimmed at the end).
    return 0x3700 if size >= 0x40000 else 0x3800


def decrypt_loader(ota, enc_hi):
    out = bytearray(ota)
    state = STATE0
    for i in range(ENC_LO, enc_hi):
        out[i] = ota[i] ^ ((state & 0xFF) ^ KS_XOR)
        state = ((state << 1) & 0xFFFF) ^ (POLY if state & 0x8000 else 0)
    return bytes(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input", help="ota.bin or a firmware .zip")
    ap.add_argument("output", help="output image with the loader zone decrypted")
    ap.add_argument("--enc-hi", type=lambda x: int(x, 0), default=None,
                    help="end of encrypted loader region (default: 0x3700 for 2025, 0x3800 for 2026)")
    ap.add_argument("--app-plain", default=None,
                    help="an app-zone-plaintext ota (from `g9fw.py decrypt`); when given, the output is a "
                         "fully plaintext image: loader_plain[0:enc_hi] + app_plain[enc_hi:]")
    args = ap.parse_args()

    ota = read_ota(args.input)
    enc_hi = args.enc_hi if args.enc_hi is not None else default_enc_hi(len(ota))
    loader_plain = decrypt_loader(ota, enc_hi)

    if args.app_plain:
        app = read_ota(args.app_plain)
        if len(app) != len(ota):
            sys.exit(f"app-plain size 0x{len(app):x} != ota size 0x{len(ota):x}")
        image = bytearray(app)
        image[:enc_hi] = loader_plain[:enc_hi]
        out = bytes(image)
    else:
        out = loader_plain

    with open(args.output, "wb") as f:
        f.write(out)
    print(f"ota 0x{len(ota):x}, enc region [0x{ENC_LO:x}, 0x{enc_hi:x}) decrypted -> {args.output}"
          + (" (combined loader+app plaintext)" if args.app_plain else " (loader plaintext; app zone unchanged)"))


if __name__ == "__main__":
    main()

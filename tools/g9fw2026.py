#!/usr/bin/env python3
"""Legion G9 **2026** firmware tool (`legion-g9-2026`, USB 3537:1136, DFU 3537:2003).

Companion to g9fw.py, which is hard-wired to the 2025 image (0.48, ota 0x40000). The 2026 image is
0x3f000 bytes and has its own hashes, but uses the *same* app-zone SFC cipher (keys are not
model-specific, per docs/dfu-entry-analysis.md). This tool reuses g9fw.py's crypto and only swaps the
model constants, so it fetches / verifies / decrypts / repackages / builds 2026 images.

  py -3 g9fw2026.py fetch                                             # official legion-g9-2026_firmware_0.10.zip
  py -3 g9fw2026.py recovery legion-g9-2026_firmware_0.10.zip         # stock, renamed to 0.11 (safe re-flash)
  py -3 g9fw2026.py repackage legion-g9-2026_firmware_0.10.zip 0.11   # same as recovery, explicit version
  py -3 g9fw2026.py decrypt legion-g9-2026_firmware_0.10.zip ota_plain.bin
  py -3 g9fw2026.py build legion-g9-2026_firmware_0.10.zip 0.11 ../patches/<name>/edits2026.txt

The loader zone (file 0x0-0x4000) is never modified by `build`, so an app-zone patch can't hard-brick
the device (MaskROM stays reachable); a logically-broken app can still boot-loop -> FTDI/RP2040
recovery. 2025 edits.txt files target 2025 offsets and MUST NOT be used here (the code has drifted).
"""
import argparse
import hashlib
import io
import os
import sys
import urllib.request
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from g9fw import decrypt, apply_edits, read_edits, write_zip, check_target, APP0  # model-independent

MODEL = "legion-g9-2026"
STOCK_VERSION = "0.10"
STOCK_URL = f"https://lenovoapi.vgabc.com/firmware/update/x1/download/{MODEL}_firmware_{STOCK_VERSION}.zip"
STOCK_OTA_SHA256 = "3b3f0b6ebd3a54af29b8454487606046439f157430dc3fd9da4e8d188651957d"
OTA_SIZE = 0x3F000


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def read_stock(path):
    """Accept the official 2026 zip or a raw ota.bin; verify by the ota.bin hash (robust to re-zipping)."""
    if path.lower().endswith(".zip"):
        with zipfile.ZipFile(path) as zf:
            names = [n for n in zf.namelist() if n.endswith("ota.bin")]
            if not names:
                sys.exit("no ota.bin inside the zip")
            ota = zf.read(names[0])
    else:
        ota = open(path, "rb").read()
    if len(ota) != OTA_SIZE:
        sys.exit(f"{path}: ota.bin is 0x{len(ota):x} bytes, expected 0x{OTA_SIZE:x} (not the 2026 image?)")
    if sha256(ota) != STOCK_OTA_SHA256:
        sys.exit(f"{path}: ota.bin sha256 {sha256(ota)} != official 2026 {STOCK_OTA_SHA256}")
    return ota


def _zip_name(version):
    return f"{MODEL}_firmware_{version}.zip"


def check_version(version):
    try:
        if float(version) <= float(STOCK_VERSION):
            sys.exit(f"version must be above {STOCK_VERSION}, or the Legion app will not flash it")
    except ValueError:
        sys.exit("version must be a plain number like 0.11 (the Legion app does not accept letters)")


def cmd_fetch(args):
    print(f"downloading {STOCK_URL}")
    data = urllib.request.urlopen(STOCK_URL, timeout=60).read()
    ota = zipfile.ZipFile(io.BytesIO(data)).read("ota.bin")
    if sha256(ota) != STOCK_OTA_SHA256:
        sys.exit(f"downloaded ota.bin sha256 {sha256(ota)} unexpected: not saved")
    open(args.out, "wb").write(data)
    print(f"saved {args.out} (ota.bin sha256 ok)")


def cmd_repackage(args):
    ota = read_stock(args.stock)
    version = getattr(args, "version", None) or "0.11"
    check_version(version)
    out = args.out or _zip_name(version)
    write_zip(out, ota)
    print(f"wrote {out}: official {STOCK_VERSION} image unchanged, named {version} (safe re-flash, no behaviour change)")


def cmd_build(args):
    ota = read_stock(args.stock)
    check_version(args.version)
    for path in args.edits:
        check_target(path, MODEL, STOCK_VERSION, STOCK_OTA_SHA256)
    edits = [edit for path in args.edits for edit in read_edits(path)]
    spans = sorted((offset, offset + len(data)) for offset, data in edits)
    for (_, end), (start, _) in zip(spans, spans[1:]):
        if start < end:
            sys.exit(f"the patches overlap at file offset 0x{start:x}")
    for offset, _ in edits:
        if offset >= OTA_SIZE:
            sys.exit(f"edit offset 0x{offset:x} is past the 2026 image end 0x{OTA_SIZE:x}")
    patched, changed, blocks = apply_edits(ota, edits)
    if patched[:APP0] != ota[:APP0]:
        sys.exit("internal error: loader zone changed")
    out = args.out or _zip_name(args.version)
    write_zip(out, patched)
    print(f"wrote {out}: {changed} bytes changed in {blocks} blocks, ota.bin sha256 {sha256(patched)}")


def cmd_decrypt(args):
    ota = read_stock(args.stock) if args.stock.lower().endswith(".zip") else open(args.stock, "rb").read()
    open(args.out, "wb").write(decrypt(ota))
    print(f"wrote {args.out} (app zone decrypted, loader zone as is)")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)

    p = sub.add_parser("fetch", help="download the official 2026 firmware zip and check its ota hash")
    p.add_argument("--out", default=_zip_name(STOCK_VERSION))
    p.set_defaults(func=cmd_fetch)

    p = sub.add_parser("recovery", help="stock 2026 image renamed to 0.11 (safe re-flash)")
    p.add_argument("stock")
    p.add_argument("--out")
    p.set_defaults(func=cmd_repackage)

    p = sub.add_parser("repackage", help="stock 2026 image renamed to a chosen version (safe re-flash)")
    p.add_argument("stock")
    p.add_argument("version")
    p.add_argument("--out")
    p.set_defaults(func=cmd_repackage)

    p = sub.add_parser("build", help="apply 2026 edits files to the official 2026 image")
    p.add_argument("stock")
    p.add_argument("version", help="version in the zip name, above 0.10 (e.g. 0.11)")
    p.add_argument("edits", nargs="+", help="2026 edits files (NOT the 2025 ones)")
    p.add_argument("--out")
    p.set_defaults(func=cmd_build)

    p = sub.add_parser("decrypt", help="write the decrypted image (app zone) for disassembly")
    p.add_argument("stock", help="official 2026 zip, or a raw ota.bin")
    p.add_argument("out")
    p.set_defaults(func=cmd_decrypt)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()

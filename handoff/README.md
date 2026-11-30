# Handoff — continuing this project on another machine

This is the pick-up guide for the Legion G9 firmware reverse-engineering + patching work. It covers the
environment, the exact toolchain, the workflow, what is already known, and the open decisions. The
detailed findings live in `docs/`; this file is the map and the setup.

> **Nothing here has been flashed to hardware beyond the original author's two shipped patches
> (`perled`, `paddles`). The 2026 DFU/combo work is reverse-engineering + an UNTESTED prototype plan.**

---

## 1. What this project is

Patches for the **Lenovo Legion G9** controller firmware. The chip is a **JieLi AC695X (BR23 family),
CPU `pi32v2`** (JieLi's custom Blackfin-influenced 32-bit core — not ARM/MIPS/RISC-V). The controller
takes firmware as an `ota.bin` (256 KiB on 2025, ~252 KiB on 2026) inside a zip; the Legion app flashes
any `legion-g9*_firmware_<ver>.zip` whose version is above the installed one, over **USB-HID**. There is
**no cryptographic signature** — the only gate is the version number in the filename.

Two device lines matter:
- **G9 2025** — `legion-g9`, USB `3537:1134` (DFU `3537:2002`). The original author's patches target this.
- **G9 2026** — `legion-g9-2026`, USB `3537:1136` (DFU `3537:2003`). **This is the only device we
  physically have.** Verified to use the *same structure and same cipher keys* as 2025.

Current focus (this fork): reverse-engineer the update/DFU entry and, on the 2026 base, prototype a
button-combo → update-mode hook. Status: **analysis complete, prototype not built.** See §6.

## 2. Repo layout

```
README.md                     original project readme (perled + paddles patches, 2025)
.gitignore                    *.zip *.bin __pycache__  AND the regenerable Ghidra dumps (tools/g9_*.txt)
docs/
  recovery.md                 back-to-stock + UBOOT recovery (original)
  sfc-key.md                  app-zone cipher writeup (original)
  perled.md, paddles.md       the two shipped patches (original)
  dfu-entry-analysis.md       ★ DFU/update entry RE, loader cipher, 2026 verify, implant plan, recovery
  emulation-and-testing.md    ★ emulator feasibility (full-system No, p-code function-level Yes)
patches/
  perled/  paddles/           edits.txt (fileoffset:hexbytes) + .s + .ld per patch
tools/
  g9fw.py                     fetch / recovery / decrypt(app zone) / build  — the main tool
  loader_decrypt.py           ★ decrypt the LOADER zone (g9fw.py does not) — recovered cipher
  assemble.sh                 assemble a patch .s with the JieLi toolchain
  ghidra/                     ★ Ghidra headless dump scripts (see §4)
  tablet/                     unrelated tablet-side helpers (original)
handoff/
  README.md                   this file
```
★ = added by this fork. Firmware images and the large Ghidra text dumps are **never committed**
(gitignored); you regenerate them (§3–§4).

## 3. Firmware workflow (no firmware is stored in git)

Python: use a real CPython 3.x. On the dev Windows box the `python`/`python3` on PATH are the Microsoft
Store stubs that do nothing — use **`py -3`** instead (or run inside WSL). Run tools on downloaded
firmware with `-I` (isolated) as a habit.

```sh
# 1. fetch the official image (downloads from Lenovo's update server, checks sha256)
py -3 tools/g9fw.py fetch                                    # -> legion-g9_firmware_0.48.zip (2025)
#    2026 is not in g9fw.py's fetch; its URL (verified):
#    https://lenovoapi.vgabc.com/firmware/update/x1/download/legion-g9-2026_firmware_0.10.zip

# 2. decrypt the APP zone (file offset >= 0x4000)
py -3 tools/g9fw.py decrypt legion-g9_firmware_0.48.zip ota_plain.bin

# 3. decrypt the LOADER zone (below 0x4000) — g9fw.py leaves this alone
py -3 tools/loader_decrypt.py legion-g9_firmware_0.48.zip loader_plain.bin
#    or a single fully-plaintext image for Ghidra (loader + app):
py -3 tools/loader_decrypt.py legion-g9_firmware_0.48.zip combined.bin --app-plain ota_plain.bin

# 4. build a patched/recovery image
py -3 tools/g9fw.py recovery legion-g9_firmware_0.48.zip     # stock, renamed to 0.49
py -3 tools/g9fw.py build legion-g9_firmware_0.48.zip 0.50 ../patches/perled/edits.txt ../patches/paddles/edits.txt
```

**Ciphers** (both are obscurity, not protection):
- App zone (0x4000+): per-32-byte-block LFSR, poly 0x1021, key `0x2496 ^ index`, `index = off>>2`
  (minus 0x2000 in even 16 KiB segments from 0x8000). Implemented in `g9fw.py`; writeup in
  `docs/sfc-key.md`.
- Loader zone (0x20–ENC_HI): **one continuous** LFSR, poly 0x1021, state starts `0xcfea` at 0x20,
  keystream byte `= (state & 0xff) ^ 0x1f`. ENC_HI = **0x3700 (2025)** / **0x3800 (2026)**. Recovered
  in this fork; implemented in `loader_decrypt.py`; writeup in `docs/dfu-entry-analysis.md` §"Loader-zone
  cipher". Decrypts cleanly on both models (`XJG9`, `user_boot`, `JL_SU_CMD_*`, the
  `\G9\g8boot\...\user_boot\app\src\hid.c` build path, `UPDATE_JUMP`).

## 4. Reverse-engineering environment (how to rebuild it)

The `pi32v2` core has no QEMU/Unicorn/public-emulator target. The only machine-readable semantics are
the Ghidra SLEIGH spec from **`edco/ghidra-jieli`**. We run Ghidra **headless** under WSL.

1. **WSL Ubuntu** (the Windows box used `~/g9tools/` as the working root).
2. **JDK 25** (Temurin). Ghidra 12.2 **requires JDK 25** — JDK 21 is rejected with "unsupported java
   version". `~/g9tools/jdk25`.
3. **Ghidra 12.2 PUBLIC** at `~/g9tools/ghidra_12.2_PUBLIC`. (If `unzip` is missing, extract with the
   bundled `jar xf`.)
4. **`edco/ghidra-jieli`** module cloned/copied into `Ghidra/Processors/ghidra-jieli` inside that
   Ghidra. Gives language id **`pi32v2:LE:32:default`**.
5. Import the plaintext image as **Raw Binary** with `-loader BinaryLoader`, base **0x1dfc000**,
   processor `pi32v2:LE:32:default`, then run a dump script from `tools/ghidra/`.

Addressing: **XIP base 0x1dfc000**, so `vaddr = 0x1dfc000 + file_off`. App zone file 0x4000 →
vaddr 0x1e00000. For the loader (runs in SRAM) use a combined image based at 0x1df8000 so the app still
lands at 0x1e00000 (see `docs/dfu-entry-analysis.md` §"Combined fully-plaintext image").

Example headless run (adjust paths):
```sh
~/g9tools/ghidra_12.2_PUBLIC/support/analyzeHeadless /tmp/proj g9 \
  -import /mnt/c/.../combined.bin -loader BinaryLoader -loader-baseAddr 0x1dfc000 \
  -processor pi32v2:LE:32:default \
  -scriptPath /mnt/c/g9/legion-g9_2026-firmware/tools/ghidra \
  -postScript G9Dump2.java -deleteProject
```

**`tools/ghidra/` scripts** (each **hardcodes its output path** to
`/mnt/c/g9/legion-g9_2026-firmware/tools/g9_*.txt` near the top — edit that line for your machine; those
`.txt` dumps are gitignored):
- `G9Dump2.java` — app zone: linear-sweep disassemble, `analyzeAll`, dump key functions + string xrefs
  (2025; the general-purpose one).
- `G9Dump2026.java` — app zone sweep + full annotated dump for the 2026 image.
- `G9Loader.java` — loader zone disassembly (base 0x1df8000).

Most log strings are loaded as `base+offset` (rodata base often `0x1e2f400`), not inline imm32, so a
plain imm-scan misses them — the dump scripts resolve references after `analyzeAll`.

## 5. Key findings (source of truth: `docs/dfu-entry-analysis.md`)

- **No button-combo → DFU/update anywhere in stock firmware**, 2025 *or* 2026, runtime *or* power-on.
  Runtime combos only switch USB input mode (XInput/DInput/Legion-HID 4/6/7), record remaps, clear
  pairing. The loader (`user_boot`) has no button/GPIO scan in its boot decision.
- **Real update entry is HID-vendor-command driven** (= the app's `switchDeviceToOta`): handler at
  app `0x1e15f3c`/`0x1e16210`, opcode base **0x5a00**, magic **0x5441 ("TA")** at report[+6], sub-cmd
  idx 0..0xd → writes `vm_update_param` (via `0x1e15a0a`) and reboots → loader re-enters DFU. Also a
  UART update path (enij90's FTDI route) and the ROM MaskROM USB download mode.
- **Hook point for an implant**: key event handler app `0x1e198e0` (2025) / `≈0x1e198aa` (2026), on a
  RAW-button mask (RAM `0x6430`) → build the 0x5a00/0x5441 request into `vm_update_param` + reboot.
  Feasible (no signature gate). **Prototype is UNTESTED** — plan in `docs/dfu-entry-analysis.md`
  §"Implanting a combo → update on 2026".
- **2026 == 2025**: identical header, identical app + loader ciphers (keys are NOT model-specific),
  same XIP base. 2026 ota.bin = 0x3f000 (0x1000 shorter, trimmed at the end). 2026 hook addresses drift
  a few bytes; listed in the doc and in memory `g9-ota-protocol`.

## 6. Open decisions / next steps (deferred by the user)

The prototype was explicitly paused. When resuming, decide:

1. **Scope of the first patch** — minimal reversible hook (prove the mechanism on the combo→HID path)
   **vs** full combo→DFU implant. Recommendation: minimal, auditable hook first.
2. **Build the p-code test harness first?** — function-level emulation via Ghidra `EmulatorHelper` is
   feasible and would pre-filter the patch-bug classes that cause boot-loops (bad branch offset, stack
   imbalance, clobbered register, mis-encoded instruction) *before* flashing. Full-system emulation is
   **not** practical. Design in `docs/emulation-and-testing.md`.
3. Then: assemble (`tools/assemble.sh`) → `g9fw.py build` → emulate → flash 2026 → verify on device.

## 7. Safety / hard constraints (carry these over)

- **Never commit firmware or the large dumps.** `.gitignore` covers `*.zip`, `*.bin`, `__pycache__/`,
  and `tools/g9_*.txt`.
- **Downloaded firmware is untrusted data**: keep it in its own dir, run readers with `py -3 -I`, pass
  paths as args (don't run interpreters from inside the firmware dir).
- **Only flash matching-model, higher-version images.** 2025 patches must NOT go on 2026/Wuji and vice
  versa.
- **Recovery reality** (`docs/dfu-entry-analysis.md` §"Recovery reality"): the loader checks only
  CRC/app_dir (catches torn writes, **not** a CRC-valid-but-logic-broken app), and there is **no
  reboot-loop → DFU guard**. So a complete-but-buggy app can boot-loop. `g9fw.py build` never touches the
  loader zone, so an app-zone patch is never a *hard* brick — but the realistic failure of a bad patch
  is a boot-loop that needs **MaskROM USB-key recovery** (RP2040/FTDI bit-banging the USB D+/D- lines at
  power-on; the G9 is bus-powered so the rig must power + signal + flash in one session). Keep that rig
  ready before flashing. Take a **full flash backup via UBOOT first** (per-unit key calibration is
  unique and can't be regenerated); **never** write eFuse/key.
- The RE knowledge and these constraints are also mirrored in the user's auto-memory
  (`g9-ota-protocol`, `g9-bricking-recovery`, `g9-firmware-project`).

## 8. Prior art / references

- `edco/ghidra-jieli` — the pi32v2 SLEIGH module (required).
- `kagaimiq/jl-uboot-tool` + `kagaimiq`'s JieLi CPU notes — UBOOT recovery, pi32v2 background.
- `enij90` — original G9 2025 patches and the FTDI/UART update route; the Armada tablet port.
- `kursh/ghidraemu` — generic p-code emulation plugin (for the proposed harness).
- App RE: `com.legion.xtouch` "Ultra Control" APK (GameSir/Xiaoji `com.xj.*` SDK); OTA via
  `JieLiUsbOTA` → `HidClient.tryToUpgrade`.

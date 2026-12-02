# PC flasher — G9 2026 update protocol   STATUS: used on the device (0.15 flashed 2026-12-01, Windows)

Tool: `tools/g9flash.py` (hidapi; run with `py -3 -I`). Protocol recovered from the Legion "Ultra
Controller" app 2.0.51 (`Legion_2.0.51_20260824_175720.apk`, sha256 2f204ea1…549afb):
`com.xj.ota.set.legion.G9_2026OTA` → `com.xj.ota.set.zhiwan.JieLiUsbOTA` → `com.jieli.bootloader.hid.HidClient`
→ native `libJieLiUsbOta.so` (`JL_Bootloader::*`). Cross-checked against the decrypted G9 2026 bootloader:
the key bytes `4e 61 bc 00` (file 0x37a0, right after the JL_SU_CMD strings), the `0x55AA` header constant
and a `cmd - 0xC0` switch are all present.

## Stage 1 — app firmware → bootloader (DFU)

- Device in app mode: `3537:1136` "Legion Gaming Controller G9 2026". The app opens the **last interface with
  IN+OUT endpoints** = IF1, the vendor HID interface (usage page 0xff7a, unnumbered 64-byte in/out reports,
  EP83 IN / EP03 OUT).
- Command: interrupt-OUT `03 01` (the app sends 2 bytes; on Windows hidapi it goes out as a 64-byte report
  `00 | 03 01 00…`). The app then waits ~2 s for `3537:2003` "Legion Gaming Controller G9 2026_DFU".
- (Earlier notes were wrong: `0x5a00…` + magic `0x5441` is the firmware's internal `UPDATA_PARM` block for
  the bootloader, not a host packet.)

## Stage 2 — bootloader protocol (`3537:2003`, IF0, usage page 0xff00, 64-byte in/out reports)

Packet (always 64 bytes):

    0  AA 55
    2  LEN  u16 LE = len(payload) + 2
    4  CMD
    5  STATUS (0 in requests; result code in replies)
    6  payload
    4+LEN  CRC16 LE over bytes 0 .. 4+LEN-1 (computed after the XOR)
    rest zero

Bytes 4 .. 4+LEN-1 (CMD, STATUS, payload) are XORed with the repeating key `4e 61 bc 00` (0x00BC614E).
CRC is CRC-16/XMODEM (poly 0x1021, init 0). Replies: the app XOR-decodes bytes 4..63 and reads CMD/STATUS/
payload; it does not check the reply CRC.

| cmd | name | request payload | reply payload |
|---|---|---|---|
| C0 | device init | 16-byte name `"app_dir_head"` (NUL padded) + u8 0 | u32 upgrade_addr (offset into the file), u32 upgrade_len, u32 eoffset (flash address), u32 flash_alignsize (block) |
| C4 | flash CRC list | u32 addr, u32 len (= block·n, n ≤ 16), u32 block | n × u16 CRC16 of each block |
| C2 | erase | u32 addr, u32 type (1 = 256 B, 2 = 4 KB, 3 = 64 KB) | – (status) |
| C3 | write | u32 addr, u32 len (≤ 41), data | – (status) |
| CA | reboot | – | none (not read) |

Sequence (`JL_Bootloader::startUpgrading`): C0 (retry ×5, 200 ms); data = file[upgrade_addr:] padded with
0xFF to whole blocks; local per-block CRC16 vs C4 list; if all equal → CA. Otherwise erase block 0 first, then
for blocks 1..n-1 that differ: erase (4 KB steps, or one 256 B erase) + write in 41-byte packets; write
block 0 last; C4 again and compare all; CA. Block 0 being written last keeps the app invalid (bootloader
stays in DFU) if the update is interrupted — except during block 0's own write (see safety rules below).

## Loader side (2026 user_boot disassembly, loader SRAM base 0x3f50)

- Dispatch `cmd - 0xC0` → C0 0x5dc4, C1 0x5df0 (device check, unused by the app), C2 0x62b0, C3 0x624c,
  C4 0x61da, CA 0x6316.
- C0: upgrade_addr/upgrade_len = the `app_dir_head` entry of the top-level flash directory (expected 0x4000 /
  0xffffffff), eoffset = code base 0x1000, align = flash-header byte × 256 (expected 0x1000; can never be
  0x10000, and C4 has only a 4 KB buffer). Not in ota.bin, so the real values are read on the first run.
- C2/C3/C4 addresses are **zone-relative** (flash = base + addr − 0x1000); the host cannot reach below the
  app directory, so the loader zone (file 0x0-0x4000) is never written. C3 copies the packet offset into
  the zone cursor, so writes may come in any order. C3 writes raw bytes (no transform); C4 reads raw bytes.
- Boot decision (0x5a84-0x5ae8): header CRCs of the flash header, `app_dir_head` and `app_area_head` (the
  first 32 bytes of file 0x4000), plus RAM magic `ubootZst` at 0x10800 (DFU request; RAM, so a power cycle
  returns to the app). **No data CRC, hash or signature over the app** — 0.14's stale `app.bin` /
  `app_area_head` data CRCs are not checked (same as the 2025 builds that booted on hardware).
- Stage 1 `03 01` = vendor cmd 3 / sub 1 → `sdk_api_boot` (0x1e1f3dc) writes `ubootZst` and resets. It is
  handled only in USB modes 7 and 11. The older `0x5a00`/`0x5441` path in dfu-entry-analysis.md is a
  different (UPDATA_PARM) update route.
- CA does not reset the chip; it jumps to the entry cached at boot. If DFU was entered because the app
  header was invalid (interrupted flash), that entry is 0 and the pad may hang after a successful
  recovery flash → unplug/replug (cold boot is fine).
- Flash is 512 KB: the image ends at the VM start (0x40000) exactly.

## Safety rules in g9flash.py (beyond the APK)

- Rejects any file whose loader zone is not the stock 2026 one or whose encrypted app header at 0x4000 is
  not stock (catches the decrypted working files sitting next to the real zips); unknown builds need
  `--unknown-image` (known: 0.10, 0.14, 0.15, 0.17, 0.18 by sha256).
- Stops before erasing unless C0 returns the expected zone (`--accept-zone` overrides).
- **Block 0 header chunk written last.** The APK writes block 0 front to back, so after its first
  41-byte packet the header is valid over a still-empty block → a cut there boots into 0xFF code with no
  DFU (MaskROM rig). We write block 0 bytes 41.. first and bytes 0..40 last; the selftest checks after
  every packet that a valid header never sits over a half-written app.
- Abort before any erase (declined, C0/C4 failure) sends CA so the pad goes back to its app; C0 timeouts
  are retried like the APK; interfaces are chosen by usage page (IF4 with a headset in the 3.5 mm jack,
  −1 if the DFU device is not composite on Windows). `reboot` sends CA by itself.

## Status / what is verified

- `g9flash.py selftest`: packet encode/decode, CRC-16/XMODEM check value, and full upgrades against a
  strict simulated bootloader (erased, partly different and identical flash; 4 KB and 256 B blocks).
- `g9flash.py dryrun 0.15.zip --current 0.10.zip` (0.14 gives the same numbers) (zone 0x4000/0x1000/0x1000): 5 of 59 blocks differ →
  6 erases, 600 writes; power-cut states 5 old app / 605 stay-in-DFU / 5 new app / 0 unsafe.
- `g9flash.py dryrun 0.17.zip --current 0.15.zip`: 2 of 59 blocks differ → 3 erases, 300 writes;
  5 old app / 302 stay-in-DFU / 5 new app / 0 unsafe.
- `g9flash.py dryrun 0.18.zip --current 0.15.zip`: 3 of 59 blocks differ → 4 erases, 400 writes;
  5 old app / 403 stay-in-DFU / 5 new app / 0 unsafe.
- Use: `switch --yes`, then `flash <zip>` without `--yes`; check the printed zone is
  `upgrade_addr=0x4000 eoffset=0x1000 align=0x1000` before typing YES. Mains-powered PC, no hub.

## First real run (2026-12-01, Windows 11, hidapi 0.15)

- `switch --yes`: `03 01` on IF1 → `3537:2003` appeared; `probe` in DFU showed one interface, IF0, usage
  page 0xff00, as expected.
- C0 returned exactly the expected zone (`upgrade_addr=0x4000, upgrade_len=0xffffffff, eoffset=0x1000,
  align=0x1000`); the first C0 needed one retry.
- The pad was on the **factory 0.08** firmware, not 0.10, so C4 showed 56 of 59 blocks different (the
  `--current 0.10` dry run predicts 5). A dry run without `--current` (all 59 differ) still gives
  0 unsafe power-cut states. Declining at the YES prompt (Ctrl-C) erased nothing; `reboot` returned
  the pad to app mode.
- Flash: 56 blocks written, `update ok`, the pad came back as `3537:1136` without a replug. The patched
  descriptors and button reports were confirmed afterwards (README, "On the device").
- Version check: the firmware version is byte 11 of the 20-byte GCM info reply to `01 01` (handler
  0x1e1fa48; a constant, 0x0A in 0.10 and 0.15). GCM replies are shorter than the 64-byte IF1 input
  report, so Windows hidapi never receives them; read the version from Android (raw USB) instead.
  Lenovo's server has only `legion-g9-2026_firmware_0.08.zip` and `..._0.10.zip`.

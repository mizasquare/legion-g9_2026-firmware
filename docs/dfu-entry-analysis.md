# DFU / update-mode entry — disassembly analysis (G9 0.48 app image)

Question: does the **stock** firmware have a **key-combo → update/DFU mode** entry, and can such a
path be **implanted** (patched in)?

This is a static analysis of the decrypted official `ota.bin` (`legion-g9_firmware_0.48.zip`,
`tools/g9fw.py decrypt`). XIP base `0x1dfc000` (file offset = vaddr − `0x1dfc000`), CPU pi32v2,
disassembled in Ghidra with the `edco/ghidra-jieli` pi32v2 processor module. Addresses below are vaddrs.

## Answer in short

| | verdict |
|---|---|
| Runtime (in-session) key-combo → DFU/update, in the **app** image | **No** — not present |
| Power-on (loader-level) key-combo → download mode | **Not found** — loader zone now decrypted & read; no button/key check |
| Normal update entry | **HID vendor-command driven** (app `switchDeviceToOta`) + UART, not a combo |
| Can a combo→update be implanted | **Yes** — feasible; all building blocks exist and are located below |

**Bottom line:** the stock G9 firmware (both the application and the bootloader) has **no
button-combo → update/DFU entry**, at runtime or at power-on. This differs from some GameSir siblings
(Cyclone 2 `Logo+=`, Nova 2 Lite `M+X+B`). DFU is reached only by (1) the app's HID command, (2) a UART
update command, or (3) the chip's ROM UBOOT (USB_KEY, hardware).

## What the runtime key combos actually do

The app key path is: dispatcher `app_key_evnet` (log stub `0x1e1692e`) → key event handler
**`0x1e198e0`** (2860 bytes) → action helpers in `0x1e17xxx`/`0x1e18xxx`.

The combos reachable from the key handler do **only**:

- **USB input-mode switch** — handler calls `usb_mode_set(0x1e189ca)` with mode `4 / 6 / 7`
  (XInput / DInput / Legion-HID; "mode 7" is the HID gamepad report mode the paddles patch hooks).
  `0x1e189ca` logs `m_xj_usb_mode=%d`, stores the mode and calls the re-config path
  `0x1e16dde → 0x1e16cb8 / 0x1e16db4` (USB **re-enumerate**, *not* a reboot).
  Callers pass only 4/6/7 — there is **no DFU/bootloader mode value**.
- **Remap recording** (M + paddle → `m_def_record`), which the paddles patch already neutralises.
- **Pairing clear** (`KEY_EVT_CLEAN_PARING` `0x1e25b5c`).

None of these sets an update flag or reboots to the bootloader. So a held-combo while the controller
is already running does **not** put it into DFU.

## How the real update entry works (command-driven)

The update command handler is `0x1e15f3c` / `0x1e16210`. The vendor command it parses:

- opcode base `0x5a00` (`sub r0,#0x5a00; ja r0,0xd` → command index `0..0xd`),
- magic `0x5441` (`"TA"`) checked at report offset `+6`,
- on the update command it writes **`vm_update_param`** (ota_addr / type) to the VM / non-volatile
  config via `0x1e15a0a` (`"vm_update_param write err"` `0x1e16200`,
  `"vm_update_param.ota_addr:0x%x type:0x%x"`), then the device reboots and the **loader** re-enters
  in the DFU PID (`3537:2002`) where the app flashes `ota.bin` over USB-HID.

This is exactly the `switchDeviceToOta` path the Ultra Control APK uses — an **app/USB command**, not a
button combo. Post-reboot result handling is in the boot init `0x1e07606`
(`update_result_deal`, `"single bank update"`, `uboot uart upgrade succ"` `0x1e0713c`). The loader's
boot config carries an `UPDATE_JUMP` key (plaintext at file `0x376d`) — the flag the loader checks to
stay in update mode.

## The loader zone (decrypted here) — it is the update bootloader, no button check

The zone below file `0x4000` (which `g9fw.py decrypt` leaves alone, "another cipher") was decrypted and
disassembled for this analysis. It is the **`user_boot` bootloader** — the string
`\G9\g8boot\fw-Bootloader\fw-Bootloader\user_boot\app\src\hid.c` is in it. Its whole job is firmware
update + booting the app:

- **JieLi "SU" update protocol over USB-HID**: `JL_SU_CMD_DEVICE_INIT / FLASH_CRC / WRITE / ERASE /
  DEVICE_CHECK / REBOOT`, `hid_endpoint_init`, `hid.c`. This is the DFU the app flashes into after it
  sets the loader's `UPDATE_JUMP` flag and reboots.
- **UART update**: `UARTUPDATE`, `UART_UPDATE_CUSTOM` — the serial path (enij90 drove this with an FTDI
  adapter for recovery).
- **App boot**: `app_dir_head` / `app_area_head` / `uboot_zone` — read the app directory and jump to it.

There is **no** string for a key/button/combo/hold/press, and the reset→boot-decision code shows no
GPIO button scan: the reset stub just sets the stack (`ssp=0x7860`, `sp=0x7a60`), clears BSS
(`0x7660`, len `0x1a60`) and runs the update/boot logic in SRAM. So the loader has **no power-on
button combo** either — update entry is the `UPDATE_JUMP` flag (set by the app) or a UART command.

### Loader-zone cipher (recovered — `g9fw.py decrypt` does not do this one)

The app zone uses a per-32-byte-block LFSR reseeded by index (`0x2496 ^ (off>>2)`). The loader zone
(file `0x20`–`0x3700`; header `0x0`–`0x1f` and config `0x3700`–`0x4000` are plaintext) uses a
**single continuous LFSR stream**, not reseeded per block:

- LFSR: `poly = 0x1021`, continuous state starting at **`0xcfea`** at file offset `0x20`.
- keystream byte = `(state & 0xff) ^ 0x1f`, then `state = ((state<<1) & 0xffff) ^ (0x1021 if state&0x8000 else 0)`.
- `plain[i] = cipher[i] ^ keystream` for `i = 0x20 .. 0x3700`.

(Found by brute-forcing the LFSR phase against pi32v2 / printable-text markers; the constant `^0x1f`
showed up because `<Error>` decoded as `#Zmmpm` — a uniform 1-byte offset.)

## Implanting a combo → update (feasible)

The image has no signature gate (version-in-filename only; `g9fw.py build` rebuilds freely), so a patch
in pi32v2 asm can add a combo. Concrete hook points found here:

- **Key handler `0x1e198e0`** / its helpers — add a branch: when the chosen RAW button mask
  (RAW word at RAM `0x6430`, same word the paddles patch reads) matches a combo, jump to the
  update-trigger.
- **Update trigger** — reuse the command path: build the `0x5a00`/`0x5441` update request into
  `vm_update_param` (`0x1e15f3c`/`0x1e15a0a`) and reboot, i.e. call the same routine
  `switchDeviceToOta` reaches. That lands the device in the DFU PID with no app involved.
- Brick-safety: this is an **app-level** combo (runs only once the app is up), so it is good for
  re-flashing a *working* pad, not for hard-brick recovery. The brick-proof path remains the ROM UBOOT
  download mode over the USB lines (FTDI, per `docs/recovery.md`).

## Reproduce

```sh
cd tools
python3 g9fw.py fetch
python3 g9fw.py decrypt legion-g9_firmware_0.48.zip ota_plain.bin
# Ghidra 12.2 (JDK 25) + edco/ghidra-jieli module, import raw @ base 0x1dfc000, language pi32v2:LE:32:default
```

Notes: the above is the **2025** `legion-g9` image (what `g9fw.py` fetches and what enij90's patches
target). The **G9 2026** was then verified directly — see below.

## G9 2026 (`legion-g9-2026`) — same structure, same decryption

Fetched `legion-g9-2026_firmware_0.10.zip` (latest; 0.08 also exists) from the same server:
`https://lenovoapi.vgabc.com/firmware/update/x1/download/legion-g9-2026_firmware_0.10.zip`
(the app's firmware-check picks `DefaultFirmwareCheck` for G9; there is no G9-specific check class).

- `ota.bin` is **0x3f000** (258048) — 0x1000 **smaller** than the 2025 image (0x40000), trimmed at the
  end; XIP base is the **same 0x1dfc000** (app at 0x1e00000). sha256
  `3b3f0b6ebd3a54af29b8454487606046439f157430dc3fd9da4e8d188651957d`.
- **Identical header** (`XJG9`, `AC695X_TRANS`) and layout: loader 0x0–0x4000 (header 0x0–0x1f,
  encrypted 0x20–~0x3800, plaintext config 0x3800+), app 0x4000–0x3f000.
- **Both ciphers are the same, keys are not model-specific**: app zone decrypts with the 2025 SFC
  scheme (`0x2496 ^ index`), loader zone with the continuous LFSR (seed `0xcfea`, `^0x1f`). Every
  structural string is present after decrypt (`xj_usbd_mode_switch`, `app_key_evnet`,
  `key_pressed_double_b`, `vm_update_param`, `wkup_hold`, `user_boot`, `JL_SU_CMD_REBOOT`, …).
- Loader config carries the DFU USB product name **`LEGION GAMING CONTROLLER G9 2026_DFU`**.
- The verdict is unchanged for 2026: **no button-combo → update** in app or bootloader; update entry is
  the HID vendor command (opcode base `0x5a00`, magic `0x5441`; handler `0x1e15f40`, sub-cmds `0x5a02`
  / `0x5a05`), and the boot path carries a `0x5a00` / `0x5a5a5a5a` update-request magic
  (`0x1e07bc0`). Hook sites (2026 addresses, ±a few bytes from 2025): key handler ≈ `0x1e198aa`,
  `app_key_evnet` log `0x1e1692a`, update handler `0x1e15f40`.

### Combined fully-plaintext image for tooling

`combined2026_plain.bin` = app-zone-decrypted image with the decrypted loader (0x20–0x3800) overlaid;
import raw at base `0x1dfc000`, language `pi32v2:LE:32:default`.

## Implanting a combo → update on 2026 (prototype plan — UNTESTED)

Feasible and the same shape as the 2025 analysis above, but **cannot be hardware-tested here** and the
2026 pad is the owner's only device, so any build is **untested** and carries brick risk (recovery =
UART/FTDI into the bootloader, per `docs/recovery.md`). Plan:

1. Hook an instruction in the key handler (`≈0x1e198aa`) → `goto` a code cave.
2. In the cave: read the RAW button word (RAM; 2025 used `0x6430` — confirm for 2026), test the chosen
   combo mask; if not matched, run the displaced instruction and return.
3. If matched: trigger the existing update entry — write the `0x5a..` update-request magic / call the
   same routine the `0x5a00`/`0x5441` HID command uses, then reset → bootloader DFU.
4. Assemble with Ghidra's pi32v2 assembler (no JieLi toolchain needed), emit `edits.txt`
   (`fileoffset:bytes`), build with `g9fw.py build`, then decrypt+disassemble the result to verify.

## Recovery reality — what a bad flash actually means

This matters because it bounds the risk of flashing any patch. There are **two update layers**, and a
grep of the decrypted loader + app settles how forgiving they are.

- **Layer 1 — `user_boot` bootloader USB-HID update.** The bootloader itself does JieLi-SU firmware
  update over USB (`hid.c`, `JL_SU_CMD_*`) and over UART. If you can *get into* it, re-flashing is a
  pure-USB operation from a host. You get into it when: the app sets `UPDATE_JUMP` and reboots
  (`switchDeviceToOta`), or the loader decides the app is bad.
- **But the loader's app check is CRC/dir only** (`JL_SU_CMD_FLASH_CRC`, `app_dir_head`), which catches a
  **torn / partially-written** image — *not* a CRC-valid-but-logically-broken app. And there is **no
  reboot-loop → DFU guard**: the only reset-related code is logging (`WDT`, `power_reset_src`,
  `Reset Source: 0x%x`), no boot counter, no "N reboots in T seconds → enter update". So a complete but
  buggy app that boot-loops (splash → reboot) will **not** auto-drop into USB update.
- **Layer 2 — MaskROM USB download (the real backstop).** JieLi's on-chip ROM enters USB download mode
  when a clock/toggle pattern is keyed on the USB **D+/D-** line at power-on (the "USB_KEY"). G9 is
  AC695X, so the mechanism is standard. enij90 used an FTDI adapter on the USB lines +
  `jl-uboot-tool`; the same is doable with an RP2040 bit-banging a few-Hz signal on D+. No case-opening
  if D+/D- are reachable at the USB-C port — but the G9 is **bus-powered**, so the recovery rig has to
  power, signal and flash together (the "key it, unplug, move to another host" dance loses power and
  fails).

**Implication for patches.** `g9fw.py build` refuses to modify the loader zone (file `0x0–0x4000`), so
an app-zone patch can **never hard-brick** the device — MaskROM is always reachable. The realistic worst
case of a *buggy* patch is a boot-loop that needs the Layer-2 USB-key recovery (RP2040/FTDI), **not** a
trivial host re-flash. Therefore: keep patches minimal and auditable, verify them in emulation first
(see `emulation-and-testing.md`), and have the USB-key recovery rig ready before the first flash.

# Legion G9 2026 — custom firmware

Custom firmware for the **Lenovo Legion G9 2026** controller (`legion-g9-2026`, USB `3537:1136`). It
makes the back paddles work as their own buttons and turns the **M** button into a navigation modifier,
so the pad is more useful on Steam/handheld Linux and on Android without the Legion app in the loop.

No firmware is stored in this repo. The build tool downloads the official Lenovo image, checks its
hash, and applies only our patch bytes on top of it.

> **Status: 0.18 is on a physical pad** (one device, flashed with the PC flasher). The current image is
> **`legion-g9-2026_firmware_0.18.zip`**, with the M layer on the face buttons (M + X/A/B/Y), so it
> works without letting go of the right grip. Its predecessor 0.15 (same firmware, M layer on the
> d-pad) was checked button by button on the device, idle sleep/wake included; 0.18 changes only the
> layer, so its other items were not re-checked one by one (see [On the device](#on-the-device)).
> On the test tablet M + Y opens the app list instead of the notification shade (kernel limit, see
> below); a key-remapping app turns it into the shade. On Android only two of the four paddles are
> usable (a platform limit, explained below).
> Flashing is still the only step that can brick a pad; read
> [docs/recovery.md](docs/recovery.md) and keep a recovery rig ready before you flash.
> **Only for the G9 2026** (`3537:1136`): do not flash it on a 2025 G9 or a G9 Wuji.

## What it changes

**Back paddles** — the four paddles become four independent HID buttons instead of copies of other
buttons, so Steam, DroidDeck and InputPlumber can bind them on their own. The M button no longer starts
the controller's macro/remap recording.

**Home button** — becomes a plain gamepad button (button 13) that is always reported:

| stock | this firmware |
|---|---|
| 150 ms delay before Home registers | registers immediately |
| Home hidden when pressed with other buttons | stays in the report (Steam Guide chords work) |
| Home + d-pad Up/Down = volume (and freezes the pad) | nothing — volume stays on the phone/headset |

**M button** — reworked from a pile of stock shortcuts into a clean navigation modifier:

| press | does |
|---|---|
| M + X / A / B (left / bottom / right face button) | Android **Back** / **Home** / **Recent apps** |
| M + Y (top face button) | Android **notification shade** (HID consumer 0x2A2, see below) |
| M + Start | HID **button 19** (Steam Quick Access) |
| M double-press (hold) | **screenshot** — kept from stock |
| everything else M did | removed (turbo, LED adjust, vibration step, quick-trigger, profile toggle) |

M is on the left grip and the layer is on the right-hand face buttons, so it works with both hands on
the grips. While M is held, A/B/X/Y and Start are taken out of the gamepad report, so these never leak as
game input; a chord of two face buttons does nothing. The d-pad, the other buttons and the sticks keep
working while M is held (stock froze the whole gamepad report). (0.15 had this layer on the d-pad:
M + d-pad Left/Down/Right/Up. Both thumbs then had to be on the left side, which is awkward in practice.
0.17 had button 19 on M + Y.)

M + Y sends HID consumer usage 0x2A2 (AC Desktop Show All Applications). Linux turns it into
`KEY_ALL_APPLICATIONS` (204), and AOSP `Generic.kl` maps key 204 to `NOTIFICATION`, which toggles the
notification shade. The same `Generic.kl` also has a fallback rule that maps usage 0x0c02A2 to
`ALL_APPS`; if that rule wins on a given phone, M + Y opens the app list instead.

On the test tablet M + Y opens the **app list**. The kernel's `hid-input.c` maps consumer 0x2A2 to a
key only from Linux 6.1 on (v5.10 and v5.15 have no `case 0x2a2`), so on an older kernel Android gets
no key code and falls back to the `ALL_APPS` usage rule. No other HID usage reaches key 204 on those
kernels, so the firmware cannot open the shade there. Workaround that works: remap the app-list key to
"open notification shade" with [Key Mapper](https://github.com/keymapperorg/KeyMapper) (accessibility
service, no root). On a 6.1+ kernel the shade should open without it (not tried).

Details and the exact patch sites are in each patch's design note:
[patches/paddles2026/DESIGN.txt](patches/paddles2026/DESIGN.txt),
[patches/homem2026/DESIGN.txt](patches/homem2026/DESIGN.txt).

The 2025 G9 patches inherited from upstream ([patches/perled/](patches/perled/),
[patches/paddles/](patches/paddles/), [docs/perled.md](docs/perled.md), [docs/paddles.md](docs/paddles.md),
[tools/tablet/](tools/tablet/)) are kept for reference only. They are not part of the 2026 build, and
per-LED lighting is not a goal of this Android-oriented firmware.

## Build

Needs a real Python 3 (on Windows use `py -3`; the `python` on PATH may be the Store stub).

```sh
py -3 tools/g9fw2026.py fetch                      # official legion-g9-2026_firmware_0.10.zip, hash checked
py -3 tools/g9fw2026.py build legion-g9-2026_firmware_0.10.zip 0.18 \
        patches/paddles2026/edits.txt patches/homem2026/edits.txt
# -> legion-g9-2026_firmware_0.18.zip
#    ota.bin sha256 490e71bdb29e52b224cce9768774c7ffc3d40cf51daaaa4910f48aaad57b58be
```

To go back to stock, repackage the official image under a higher version the app will accept:

```sh
py -3 tools/g9fw2026.py recovery legion-g9-2026_firmware_0.10.zip   # stock image as ..._0.11.zip
```

The patch bytes assembled from the `.s` sources are committed in each `edits.txt`, so building does not
need the JieLi toolchain; `tools/assemble.sh <name>` regenerates them. The loader zone is never
touched, so a patched app can never hard-brick the pad (MaskROM stays reachable). Each `edits.txt`
starts with a `#target` line naming the official image its offsets belong to, and both build tools
refuse a file made for the other model (2025 patches on the 2026 image or the reverse) or without one.

## Flashing

Two routes, both over USB-C:

- **Legion Android app** (`com.legion.xtouch`): put the zip in `Download/legion`, open the app, firmware
  update → **Local file**. The app only flashes a version above the installed one; 0.18 > 0.10 works.
- **PC flasher** — [`tools/g9flash.py`](tools/g9flash.py), no phone needed. It drives the JieLi
  bootloader over USB-HID directly, writes the header block last so an interrupted flash stays
  recoverable, and refuses non-stock loader zones. Protocol and safety rules:
  [docs/pc-flasher-notes.md](docs/pc-flasher-notes.md). Used for the first real flash (Windows,
  mains-powered PC, no hub):

  ```sh
  py -3 -I tools/g9flash.py switch --yes                                 # app -> bootloader (3537:2003)
  py -3 -I tools/g9flash.py flash legion-g9-2026_firmware_0.18.zip       # check the zone line, type YES
  ```

  A pad still on the factory 0.08 firmware differs from 0.10 in almost every block, so expect ~56 of
  59 blocks to be rewritten (~5 from 0.10, 3 from 0.15).

The firmware's version byte is unchanged, so after flashing, the Legion app reports the pad as **0.10**.

## Tested before flashing

Because there is only one device, the firmware is checked two ways before it ever reaches hardware:

- **Static**: every patch site re-disassembled; only the intended plaintext bytes change; the loader
  zone is byte-for-byte stock; the HID report descriptor is parsed with `hid-tools`.
- **Emulation** — [`tools/g9emu/`](tools/g9emu/) boots both the stock and the patched image on a
  `pi32v2` interpreter (same core as the chip) to the FreeRTOS idle task with identical logs, then runs
  the input path for every button case. A negative-test suite breaks the patch 13 ways and confirms the
  harness catches 10 of them (the 3 it misses are a provable no-op, a branch this harness can't reach,
  and a descriptor byte checked statically instead).

Emulation is strong evidence the patched code runs and returns correctly; it is **not** proof the real
chip behaves identically.

## On the device

**0.18 (current).** On the pad now. On an Android tablet M + Y opens the app list (see M button above).
The rest of the face-button layer is the 0.15 send path with other buttons tested, and has not been
re-checked item by item.

**0.15 (earlier d-pad layer).** Flashed on 2026-12-01 to a pad that ran the factory 0.08 firmware,
then checked by reading its HID reports on a PC. The M rows below are for the d-pad layer that 0.17
replaced with M + X/A/B/Y:

| check | result |
|---|---|
| report descriptors | gamepad has buttons 17-20; consumer has AC Back and Recent apps |
| Home / Home + A | button 13 at once; stays in the report with A |
| four paddles | buttons 6, 3, 17, 18, each on its own |
| M + d-pad Left / Down / Right | AC Back / AC Home / Recent apps, once, then release; no d-pad leak |
| M + d-pad Up | button 19 only |
| M + A | A still reported (no freeze while M is held) |
| M + right stick | LED colour unchanged |
| M double-press | screenshot chord (Vol- + Power), as stock |

On an Android tablet: M + d-pad gives Back / Home / Recent apps as intended, and idle sleep and wake-up
work as on stock. In use, M + d-pad turned out awkward (M and the d-pad are both on the left), so 0.17
moves the layer to M + X/A/B/Y. Only the layer code changed (the same send path, now testing the face
buttons). 0.18 adds M + Y = notification shade (one more consumer bit, made room for by dropping two
redundant items from the report descriptor; total length unchanged) and moves button 19 to M + Start.

**Android limit:** Android names only HID gamepad buttons 1-15. The kernel turns buttons 17-20 into
`BTN_TRIGGER_HAPPY*`, which AOSP `Generic.kl` does not map, so apps get keycode 0 ("Btn0" in Steam).
Two paddles (buttons 3 / 6 → `BUTTON_C` / `BUTTON_Z`) work on Android. The other two (buttons 17 / 18)
and button 19 (M + Start; M + Y in 0.17, M + Up in 0.15) do not. They are only usable where the raw HID report is read, such as Steam on
a PC or on Linux. Android has no other free gamepad keycode, so this cannot be fixed in the firmware.

## Internals

- [handoff/README.md](handoff/README.md) — environment setup and workflow to continue on another machine.
- [docs/stock-firmware.md](docs/stock-firmware.md) — how the stock 2025 and 2026 firmware work (input
  path, M gate, Home handling, lighting, second chip), with the Ghidra scripts in [tools/re/](tools/re/).
- [docs/dfu-entry-analysis.md](docs/dfu-entry-analysis.md) — update/DFU-entry reverse engineering and the
  recovered loader-zone cipher.
- [docs/sfc-key.md](docs/sfc-key.md) — the app-zone encryption (an obfuscation, not real protection).
- [docs/recovery.md](docs/recovery.md) — back-to-stock and MaskROM (UBOOT) recovery if a flash goes bad.

## Thanks

This work started from [enij90](https://github.com/enij90)'s G9 2025 patches — thank you. It also leans
on [kagaimiq/jl-uboot-tool](https://github.com/kagaimiq/jl-uboot-tool) for download-mode recovery and
`edco/ghidra-jieli` for the `pi32v2` disassembler.

Lenovo, Legion and GameSir are trademarks of their owners. Not affiliated with them.

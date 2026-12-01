# Legion G9 2026 — custom firmware

Custom firmware for the **Lenovo Legion G9 2026** controller (`legion-g9-2026`, USB `3537:1136`). It
makes the back paddles work as their own buttons and turns the **M** button into a navigation modifier,
so the pad is more useful on Steam/handheld Linux and on Android without the Legion app in the loop.

No firmware is stored in this repo. The build tool downloads the official Lenovo image, checks its
hash, and applies only our patch bytes on top of it.

> **Status: flashed to a physical pad and working** (2026-12-01, one device, via the PC flasher). The
> final image is `legion-g9-2026_firmware_0.15.zip`. Every button and M function checked on the device
> behaves as designed, idle sleep/wake included (see [On the device](#on-the-device)). On Android only
> two of the four paddles are usable (a platform limit, explained there). Flashing is still the only step that can brick a pad; read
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
| M + d-pad Left / Down / Right | Android **Back** / **Home** / **Recent apps** |
| M + d-pad Up | HID **button 19** (Steam Quick Access) |
| M double-press (hold) | **screenshot** — kept from stock |
| everything else M did | removed (turbo, LED adjust, vibration step, quick-trigger, profile toggle) |

While M is held, the d-pad is taken out of the gamepad report, so these never leak as stick/hat input.
The other buttons and the sticks keep working while M is held (stock froze the whole gamepad report).

Details and the exact patch sites are in each patch's design note:
[patches/paddles2026/DESIGN.txt](patches/paddles2026/DESIGN.txt),
[patches/homem2026/DESIGN.txt](patches/homem2026/DESIGN.txt).

## Build

Needs a real Python 3 (on Windows use `py -3`; the `python` on PATH may be the Store stub).

```sh
py -3 tools/g9fw2026.py fetch                      # official legion-g9-2026_firmware_0.10.zip, hash checked
py -3 tools/g9fw2026.py build legion-g9-2026_firmware_0.10.zip 0.15 \
        patches/paddles2026/edits.txt patches/homem2026/edits.txt
# -> legion-g9-2026_firmware_0.15.zip
#    ota.bin sha256 e071ab9cc8a5095252693fa5949b868838606627de5d5e1a5f6ce2ca6b64d652
```

To go back to stock, repackage the official image under a higher version the app will accept:

```sh
py -3 tools/g9fw2026.py recovery legion-g9-2026_firmware_0.10.zip   # stock image as ..._0.11.zip
```

The patch bytes assembled from the `.s` sources are committed in each `edits.txt`, so building does not
need the JieLi toolchain; `tools/assemble.sh <name>` regenerates them. The loader zone is never
touched, so a patched app can never hard-brick the pad (MaskROM stays reachable).

## Flashing

Two routes, both over USB-C:

- **Legion Android app** (`com.legion.xtouch`): put the zip in `Download/legion`, open the app, firmware
  update → **Local file**. The app only flashes a version above the installed one; 0.15 > 0.10 works.
- **PC flasher** — [`tools/g9flash.py`](tools/g9flash.py), no phone needed. It drives the JieLi
  bootloader over USB-HID directly, writes the header block last so an interrupted flash stays
  recoverable, and refuses non-stock loader zones. Protocol and safety rules:
  [docs/pc-flasher-notes.md](docs/pc-flasher-notes.md). Used for the first real flash (Windows,
  mains-powered PC, no hub):

  ```sh
  py -3 -I tools/g9flash.py switch --yes                                 # app -> bootloader (3537:2003)
  py -3 -I tools/g9flash.py flash legion-g9-2026_firmware_0.15.zip       # check the zone line, type YES
  ```

  A pad still on the factory 0.08 firmware differs from 0.10 in almost every block, so expect ~56 of
  59 blocks to be rewritten (only ~5 from 0.10).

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

0.15 was flashed on 2026-12-01 to a pad that ran the factory 0.08 firmware, then checked by reading
its HID reports on a PC:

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
work as on stock.

**Android limit:** Android names only HID gamepad buttons 1-15. The kernel turns buttons 17-20 into
`BTN_TRIGGER_HAPPY*`, which AOSP `Generic.kl` does not map, so apps get keycode 0 ("Btn0" in Steam).
Two paddles (buttons 3 / 6 → `BUTTON_C` / `BUTTON_Z`) work on Android. The other two (buttons 17 / 18)
and M + Up (button 19) do not. They are only usable where the raw HID report is read, such as Steam on
a PC or on Linux. Android has no other free gamepad keycode, so this cannot be fixed in the firmware.

## Internals

- [handoff/README.md](handoff/README.md) — environment setup and workflow to continue on another machine.
- [docs/dfu-entry-analysis.md](docs/dfu-entry-analysis.md) — update/DFU-entry reverse engineering and the
  recovered loader-zone cipher.
- [docs/sfc-key.md](docs/sfc-key.md) — the app-zone encryption (an obfuscation, not real protection).
- [docs/recovery.md](docs/recovery.md) — back-to-stock and MaskROM (UBOOT) recovery if a flash goes bad.

## Thanks

This work started from [enij90](https://github.com/enij90)'s G9 2025 patches — thank you. It also leans
on [kagaimiq/jl-uboot-tool](https://github.com/kagaimiq/jl-uboot-tool) for download-mode recovery and
`edco/ghidra-jieli` for the `pi32v2` disassembler.

Lenovo, Legion and GameSir are trademarks of their owners. Not affiliated with them.

# Legion G9 2026 firmware patches

Patches for the firmware of the **Lenovo Legion G9 2026** controller, ported from the patches for the
original G9 (2025). There are two patches, and you can build an image with either one or with both:

- **Per-LED lighting**: each of the 10 LEDs on the grips can be set on its own, with its own color and
  brightness, instead of one color per side. Made for
  [Colores](https://github.com/Hooandee/decky-colores), for an ambilight where every LED follows its own
  piece of the screen edge, and the Legion button follows the LED next to it.
- **Independent back paddles and M button**: the four paddles become buttons of their own (L4, R4, L5
  and R5 on a Steam Deck layout) instead of copies of other buttons, and the M button opens the Quick
  Access menu.

**Not tested on hardware yet.** The port was checked on the firmware images only: see
[Porting to the G9 2026](docs/porting-2026.md) for what was checked and what to test first. Read
[Recovery](docs/recovery.md) before flashing.

**Only for the G9 2026**: USB `3537:1136`, product name "Legion Gaming Controller G9 2026", firmware
line `legion-g9-2026`. The original G9 (`3537:1134`, `legion-g9`) and the G9 Wuji run different
firmware: do not flash this on them. The 2025 patches are in
`tools/tests/g9-2025/` (as the assembler's test data) and in the repository this one is forked from.

This repository has no firmware in it. The tool downloads the official Lenovo firmware from the same
update server the Legion app uses, checks its hash, and applies only the patch bytes on top of it.

## Which image

| you want | patches | zip version | tested |
|---|---|---|---|
| per-LED lighting and the paddles | `perled` + `paddles` | 0.50 | no |
| only the paddles and M | `paddles` | 0.51 | no |
| only per-LED lighting | `perled` | 0.52 | no |
| the stock firmware back | none | 0.49 | stock image, renamed |

You can build either patch on its own: with only the paddles patch the lights work as with the stock
firmware, and with only the per-LED patch the buttons do.

## Build

Needs Python 3 (standard library only).

1. Download the official firmware:

   ```sh
   cd tools
   python3 g9fw.py fetch    # official legion-g9-2026_firmware_0.10.zip, hash checked
   ```

2. Build the image you chose. `build` applies only the patches listed at the end of the command:

   ```sh
   # per-LED lighting + paddles and M
   python3 g9fw.py build legion-g9-2026_firmware_0.10.zip 0.50 ../patches/perled/edits.txt ../patches/paddles/edits.txt
   # paddles and M only
   python3 g9fw.py build legion-g9-2026_firmware_0.10.zip 0.51 ../patches/paddles/edits.txt
   # per-LED lighting only
   python3 g9fw.py build legion-g9-2026_firmware_0.10.zip 0.52 ../patches/perled/edits.txt
   ```

   Each command writes `legion-g9-2026_firmware_<version>.zip`. The version is only a number for the
   Legion app (see [Flash](#flash)), and it must be a plain number: the app does not accept letters
   in it. Do not rename the zip, since the app reads the version from the file name.

To go back to the stock firmware:

```sh
python3 g9fw.py recovery legion-g9-2026_firmware_0.10.zip    # stock image as legion-g9-2026_firmware_0.49.zip
```

The version only changes the zip name, so `ota.bin` is the same whatever number you build it with:

| patches | `ota.bin` sha256 |
|---|---|
| per-LED + paddles and M | `909da216ccde54c50ba82aabe66873ce1e72345f0b796221a0c07468f6c65ba8` |
| paddles and M only | `18f87b963d35c2c22b5ae06e92843ab0bad60ca2c3dc03ed818d1f75f7ccd78a` |
| per-LED only | `a525ab4cc83e7ef8183fe3bb2a38bfd51e623dc083b36331b4d68eeb10b219b5` |

## Flash

You need the official Legion controller app for Android (package `com.legion.xtouch`). It is not on the
Play Store; Lenovo's download page is <https://lenovoshare.vgabc.com/download.html> (in Chinese: the
**下载G9安装包** button, "download the G9 package"). The 2025 patches were flashed with version 2.0.51 of
the app; check that your version lists the G9 2026 and offers a local firmware file.

1. Copy the zip to the `Download/legion` folder of the phone with the Legion app.
2. Connect the G9 2026 to the phone, open the app, go to the firmware update and choose **Local file**,
   then pick the zip.

The app takes the version from the file name and only flashes a version above the one the controller
reports. The controller reports 0.10 with the patches too, so the fixed numbers above keep working:
you can flash 0.50 again over 0.50, or switch to 0.51 and back, and the stock recovery zip named 0.49
always goes in. This is how it worked on the 2025 G9; it has not been tried on the 2026 yet.

## Using per-LED

Per-LED needs the per-LED build of Colores by the author of the 2025 patches, which samples 5 points
per side of the screen and drives each LED:

1. Download `Colores.zip` from the
   [release of that fork](https://github.com/enij90/decky-colores/releases/latest) and install it in Decky
   (developer mode, install from file). The source is the
   [`g9-perled`](https://github.com/enij90/decky-colores/tree/g9-perled) branch.
2. Per-LED is off by default: create an empty file named `g9-perled` in the plugin settings folder
   (`~/homebrew/settings/Colores/`) and restart Decky.

Only enable it with an image that has the per-LED patch. On any other firmware, including the
paddles-only image, each per-LED command paints the whole grip, and the grips jump between colors.
Colores was written for the 2025 G9: if it looks the controller up by USB ID, it needs to accept
`3537:1136` too.

The Legion button takes the color of the 4th LED from the bottom of the right grip, the one next to
it. Everything else (effects, single colors, the Legion app) is meant to work as with the stock
firmware, as it did on the 2025 G9; on the 2026 this is the first thing to test. To drive
the LEDs from your own program, the protocol is in [docs/perled.md](docs/perled.md).

## Using the paddles and M

Leave the paddles **unmapped** in the Legion app. The four paddles and M then send buttons of their own
(`BTN_Z`, `BTN_C` and `BTN_TRIGGER_HAPPY1`–`3`); for the last three the patch turns 4 unused padding
bits of the report into new HID buttons. On Linux they need InputPlumber map entries to show up as L5,
R5 and the Quick Access button: see [docs/paddles.md](docs/paddles.md).

M no longer starts the controller's own remapping (M + paddle): it only reaches the system as a
button. Paddle mappings can only be changed from the Legion app.

**On the 2025 G9, M did not register every press**: now and then a press was lost, and every press
reached the system held for about 0.6–0.7 s. M comes from the controller's second chip, whose firmware
is not in this image. Whether the 2026, with its new switches, does the same is not known yet. See
[docs/paddles.md](docs/paddles.md).

The Armada port for the Legion Tab Gen 3 maps all five on the 2025 G9. Its InputPlumber profile may
match the controller by USB ID, so on the 2026 check that it also matches `3537:1136`; other
distributions need the G9 profile from Armada, adapted as described in
[docs/paddles.md](docs/paddles.md#other-distributions-with-inputplumber).

## How it was made

The patches are written in pi32v2 assembly ([patches/perled/perled.s](patches/perled/perled.s),
[patches/paddles/paddles.s](patches/paddles/paddles.s)). The 2025 patches were assembled with the Jieli
toolchain; the 2026 ones with `tools/pi32asm.py`, a small assembler for just the instructions the
patches use, which reproduces the toolchain's output for the 2025 sources byte for byte
(`python3 tools/pi32asm.py --check`). The assembled bytes are committed in each `edits.txt`, so
building the firmware needs neither:

```sh
python3 tools/pi32asm.py patches/perled/perled.s patches/perled/perled.ld -o patches/perled/edits.txt
```

How the addresses, RAM layout and registers were matched between the two firmware lines, and two
problems of the 2025 layout that the port avoids, are in [docs/porting-2026.md](docs/porting-2026.md).

The author of the 2025 patches found that half of the firmware image is encrypted with a shifted key,
which every earlier tool decrypted wrong: see [docs/sfc-key.md](docs/sfc-key.md). The 2026 image uses
the same key and rule. `tools/g9fw.py decrypt` writes the correct plain image for disassembly.

## Credits

- The 2025 G9 patches by [enij90](https://github.com/enij90), the repository this one is forked from
  and ports: per-LED lighting, the paddles, the SFC key and the tools.

- [Colores](https://github.com/Hooandee/decky-colores) by Hooandee, and the Armada OS fork by
  [jl-casella](https://github.com/jl-casella/decky-colores) that my branch builds on: the lighting
  plugin the per-LED mode was made for.
- [kagaimiq/jl-uboot-tool](https://github.com/kagaimiq/jl-uboot-tool): flash access through the Jieli
  download mode, the last-resort recovery.
- [dank0i/cyclone2](https://github.com/dank0i/cyclone2): reverse engineering of a twin GameSir controller,
  a great map of this firmware family.
- [Armada](https://github.com/armada-os/armada) and
  [its port to the Legion Tab Gen 3](https://github.com/enij90/armada-tb321fu).

Lenovo, Legion and GameSir are trademarks of their owners. Not affiliated with them.

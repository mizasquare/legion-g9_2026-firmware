# Legion G9 firmware patches

> **This is a fork targeting the Legion G9 2026 (`legion-g9-2026`, USB `3537:1136`)** — the device I
> have. Its focus is different from upstream: reverse-engineering the firmware's **update / DFU-entry**
> path and building patches on the **2026** base, rather than the 2025 lighting/paddle features. The
> 2026 firmware is verified to share the same structure and the same ciphers as 2025, so the upstream
> tooling and method below still apply.
>
> New work in this fork:
> - [`handoff/README.md`](handoff/README.md) — setup, workflow, findings and next steps (start here).
> - [`docs/dfu-entry-analysis.md`](docs/dfu-entry-analysis.md) — update/DFU entry, the recovered
>   loader-zone cipher, 2026 verification, and an **untested** combo→update implant plan.
> - [`docs/emulation-and-testing.md`](docs/emulation-and-testing.md) — emulator feasibility for
>   pre-flash patch testing.
> - [`tools/loader_decrypt.py`](tools/loader_decrypt.py) — decrypts the loader zone that `g9fw.py`
>   leaves alone.
>
> Everything below this line is the upstream project by [enij90](https://github.com/enij90), kept as
> reference and as the patching method. **Its patches and version table are for the 2025 G9** — do not
> assume the prebuilt 2025 images flash on a 2026.

Patches for the firmware of the **Lenovo Legion G9** controller (2025), the one that docks to the
Legion Tab Gen 3 (Legion Y700 2025). There are two patches, and you can build an image with either
one or with both:

- **Per-LED lighting**: each of the 10 LEDs on the grips can be set on its own, with its own color and
  brightness, instead of one color per side. I use it with
  [Colores](https://github.com/Hooandee/decky-colores) for an ambilight where every LED follows its own
  piece of the screen edge, and the Legion button follows the LED next to it.
- **Independent back paddles and M button**: the four paddles become buttons of their own (L4, R4, L5
  and R5 on a Steam Deck layout) instead of copies of other buttons, and the M button opens the Quick
  Access menu.

Per-LED lighting with Colores, each grip LED following its own piece of the screen edge:

https://github.com/user-attachments/assets/490ddd0e-5a0a-4dd6-ab39-dcf86cef98fa

I run them on my [Armada port for the Legion Tab Gen 3](https://github.com/enij90/armada-tb321fu).

**Experimental**: so far tested only on my own controller. Read [Recovery](docs/recovery.md) before
flashing.

**Only for the original G9 (2025)**: USB `3537:1134`, product name "Legion Gaming Controller G9",
firmware line `legion-g9`. The **G9 2026** and the **G9 Wuji** run different firmware
(`legion-g9-2026`, `legion-g9-wuji`): do not flash this on them.

This repository has no firmware in it. The tool downloads the official Lenovo firmware from the same
update server the Legion app uses, checks its hash, and applies only my patch bytes on top of it.

## Which image

| you want | patches | zip version | tested |
|---|---|---|---|
| per-LED lighting and the paddles | `perled` + `paddles` | 0.50 | yes |
| only the paddles and M | `paddles` | 0.51 | yes |
| only per-LED lighting | `perled` | 0.52 | not in this form (an older per-LED-only image was) |
| the stock firmware back | none | 0.49 | yes |

You can build either patch on its own: with only the paddles patch the lights work as with the stock
firmware, and with only the per-LED patch the buttons do.

When I update a patch, its image keeps the same version number (0.50, 0.51 or 0.52). To tell one
build from another, compare the sha256 of its `ota.bin` with the table in [Build](#build).

## Build

Needs Python 3 (standard library only).

1. Download the official firmware:

   ```sh
   cd tools
   python3 g9fw.py fetch    # official legion-g9_firmware_0.48.zip, hash checked
   ```

2. Build the image you chose. `build` applies only the patches listed at the end of the command:

   ```sh
   # per-LED lighting + paddles and M
   python3 g9fw.py build legion-g9_firmware_0.48.zip 0.50 ../patches/perled/edits.txt ../patches/paddles/edits.txt
   # paddles and M only
   python3 g9fw.py build legion-g9_firmware_0.48.zip 0.51 ../patches/paddles/edits.txt
   # per-LED lighting only
   python3 g9fw.py build legion-g9_firmware_0.48.zip 0.52 ../patches/perled/edits.txt
   ```

   Each command writes `legion-g9_firmware_<version>.zip`. The version is only a number for the
   Legion app (see [Flash](#flash)), and it must be a plain number: the app does not accept letters
   in it. Do not rename the zip, since the app reads the version from the file name.

To go back to the stock firmware:

```sh
python3 g9fw.py recovery legion-g9_firmware_0.48.zip    # stock image as legion-g9_firmware_0.49.zip
```

The images I tested, newest first. The version only changes the zip name, so `ota.bin` is the same
whatever number you build it with:

| patches | `ota.bin` sha256 |
|---|---|
| per-LED + paddles and M (M + paddle no longer remaps) | `52b0f1dff6e5923037d205535a93c86304436325eda9dfd6b1676121e8ce22ee` |
| per-LED (Legion button follows the right grip) + paddles and M | `9c8e280f1de747de77e03496d4a18f4ce9a48a58931ac8ae7b7a8e0d7d21bff4` |
| paddles and M only | `4f0a5345d75a050248e76d2fe92921c8ddb8e552f0014ad102be0e46c01e4b74` |
| per-LED (off on black) + paddles and M | `10ca54870a83c2b8ba403e664c803b5403ee370c89adf0f8027611ecb797b5cd` |
| per-LED + paddles and M | `eae7b77f90ec4738fed115eb278d0d9dd1597a450b72eaa46bdfbd9ec6261097` |
| per-LED only (older patch) | `d0acd4d869bb500a8f2a8a75797694a203172d7aa04841df21baeccac2f94a75` |

## Flash

You need the official Legion controller app for Android (package `com.legion.xtouch`). It is not on the
Play Store; Lenovo's download page is <https://lenovoshare.vgabc.com/download.html> (in Chinese: the
**下载G9安装包** button, "download the G9 package"). I flashed with version 2.0.51 of the app; the page
currently offers 2.0.31.

1. Copy the zip to the `Download/legion` folder of the phone with the Legion app.
2. Connect the G9 to the phone, open the app, go to the firmware update and choose **Local file**, then
   pick the zip.

The app takes the version from the file name and only flashes a version above the one the controller
reports. The controller reports 0.48 with the patches too, so the fixed numbers above keep working:
you can flash 0.50 again over 0.50, or switch to 0.51 and back, and the stock recovery zip named 0.49
always goes in.

## Using per-LED

Per-LED needs my build of Colores, which samples 5 points per side of the screen and drives each LED:

1. Download `Colores.zip` from the
   [release on my fork](https://github.com/enij90/decky-colores/releases/latest) and install it in Decky
   (developer mode, install from file). The source is the
   [`g9-perled`](https://github.com/enij90/decky-colores/tree/g9-perled) branch.
2. Per-LED is off by default: create an empty file named `g9-perled` in the plugin settings folder
   (`~/homebrew/settings/Colores/`) and restart Decky.

Only enable it with an image that has the per-LED patch. On any other firmware, including the
paddles-only image, each per-LED command paints the whole grip, and the grips jump between colors.

The Legion button takes the color of the 4th LED from the bottom of the right grip, the one next to
it. Everything else (effects, single colors, the Legion app) works as with the stock firmware. To drive
the LEDs from your own program, the protocol is in [docs/perled.md](docs/perled.md).

## Using the paddles and M

Leave the paddles **unmapped** in the Legion app. The four paddles and M then send buttons of their own
(`BTN_Z`, `BTN_C` and `BTN_TRIGGER_HAPPY1`–`3`); for the last three the patch turns 4 unused padding
bits of the report into new HID buttons. On Linux they need InputPlumber map entries to show up as L5,
R5 and the Quick Access button: see [docs/paddles.md](docs/paddles.md).

M no longer starts the controller's own remapping (M + paddle): it only reaches the system as a
button. Paddle mappings can only be changed from the Legion app.

**M does not register every press**: now and then a press is lost, and every press reaches the system
held for about 0.6–0.7 s, however short it was. M comes from the controller's second chip, whose
firmware is not in this image, and as far as I can tell it already arrives that way. See
[docs/paddles.md](docs/paddles.md).

My Armada port maps all five. Other distributions using InputPlumber need the G9 profile from
Armada, adapted as described in
[docs/paddles.md](docs/paddles.md#other-distributions-with-inputplumber).

## How it was made

The patches are written in pi32v2 assembly ([patches/perled/perled.s](patches/perled/perled.s),
[patches/paddles/paddles.s](patches/paddles/paddles.s)) and assembled with the Jieli toolchain. The
assembled bytes are committed in each `edits.txt`, so building the firmware does not need the toolchain;
`tools/assemble.sh <name>` regenerates them.

Along the way I found that half of the firmware image is encrypted with a shifted key, which every
earlier tool decrypted wrong: see [docs/sfc-key.md](docs/sfc-key.md). `tools/g9fw.py decrypt` writes
the correct plain image for disassembly.

## Credits

- [Colores](https://github.com/Hooandee/decky-colores) by Hooandee, and the Armada OS fork by
  [jl-casella](https://github.com/jl-casella/decky-colores) that my branch builds on: the lighting
  plugin the per-LED mode was made for.
- [kagaimiq/jl-uboot-tool](https://github.com/kagaimiq/jl-uboot-tool): flash access through the Jieli
  download mode, my last-resort recovery.
- [dank0i/cyclone2](https://github.com/dank0i/cyclone2): reverse engineering of a twin GameSir controller,
  a great map of this firmware family.
- [Armada](https://github.com/armada-os/armada), the OS I run the G9 with, and
  [my port of it to the Legion Tab Gen 3](https://github.com/enij90/armada-tb321fu).

Lenovo, Legion and GameSir are trademarks of their owners. Not affiliated with them.

# Porting the 2025 patches to the G9 2026

The 2026 controller (USB `3537:1136`, "Legion Gaming Controller G9 2026", firmware line
`legion-g9-2026`) runs a rebuild of the same firmware as the 2025 G9 (`3537:1134`, `legion-g9`).
This page records how the 2025 patches (over `legion-g9` 0.48) were moved to `legion-g9-2026` 0.10, and
what is still unverified.

## Firmware

| | 2025 | 2026 |
|---|---|---|
| file | `legion-g9_firmware_0.48.zip` | `legion-g9-2026_firmware_0.10.zip` (0.08 also exists) |
| `ota.bin` | 256 KiB | 252 KiB (`0x3f000`) |
| SFC key and shifted index rule | `0x2496` | the same ([sfc-key.md](sfc-key.md)) |
| loader zone | | differs, never touched |
| XIP base | `0x1dfc000` | the same |

About 144 000 bytes of the decrypted image differ, but most of it is code that moved. The functions the
patches touch are instruction for instruction the same as in 0.48, apart from the changes below.

## What changed under the patches

**Code addresses.** Every hook site was found by aligning the two images instruction by instruction
(the length of a pi32v2 instruction is known from its high byte: below `0xe0` 2 bytes, `0xff` 6 bytes,
else 4). The shifts are local: `+0x90` around the HID report builder, `+0x7d` for the report descriptor,
`-0x20` for the remap test, `+0x110` around the colour command, `-0x408` to `-0x41a` in the lighting
task.

**RAM.** The data moved in pieces: `+0x20` up to `0x4fff`, `+0x80` from `0x53f2` to `0x64d8`, `+0x38`
after that, `-0xc8` from `0x6f00`. Inside the lighting state at `0x4eb4` (now `0x4ed4`) something grew,
so its fields moved by another `0x60`:

| | 0.48 | 2026 0.10 |
|---|---|---|
| lighting state | `0x4eb4` | `0x4ed4` |
| left mode / per-LED speed / right mode | `+1379` / `+1382` / `+1388` | `+1475` / `+1478` / `+1484` |
| colour handler state pointer (`r4 = r? + …`) | `r5 + 1372` | `r11 + 1468` |
| channel states (`0x1c` each, same fields) | `0x7128` | `0x7060` |
| RAW button word (`0x5ea0 + 0x590`) | `0x6430` | `0x64b0` (`0x5f20 + 0x590`) |

Moving only the base addresses would have read the wrong bytes: the `+0x60` inside the structure was
found by matching every immediate load of the old offsets with its 2026 counterpart.

**Registers.** In the colour command handler the compiler now keeps the packet pointer in `r15` (was
`r13`) and the state pointer in `r11` (was `r5`). The per-LED hook reads the packet through `r15`.

**Unchanged.** The HID report builder (`FUN_01e1d0f4`, was `FUN_01e1d064`), the report descriptor, the
M remap test, the remap recording block, `SETCH` (`0x1e1a91a`) and the steady render path are the same
code with new constants. The paddle bits (23–26) and M (30) are the ones the remap code tests in both.

## Layout: two problems of the 2025 layout, avoided here

The lighting task repaints a strip, when its dirty flag is set, by the strip's mode:

- right strip: a jump table, `0x1e23950` in 0.48 (`0x1e23548` in 2026): mode 0 at `+0x00` of the
  "static block", **mode 1 at `+0x30`**, mode 2 at `+0x88`, mode 3 at `+0x176`;
- left strip: `if (mode == 1) goto 0x1e23892` (0.48), **inside** the left block the per-LED patch uses.

The 2025 patches put their code over these blocks, assuming each was a single block:

- paddles: 68 bytes from `0x1e23964` cover the right mode-1 entry `0x1e23990`. With the right strip in
  mode 1 and dirty, the lighting task would run the paddle code from its middle (a store to `sp+5` and a
  jump into the HID report builder);
- per-LED: the cave from `0x1e23804` covers the left mode-1 entry `0x1e23892`, which then lands in the
  per-LED render loop with whatever is in `r4` and `r5`.

Which effect gives mode 1 is not known (a guess is breathing), and the 2025 builds were tested with
effects, so either mode 1 is rare on that path or it was not exercised. In the 2026 port neither can
happen:

- **paddles**: the code lives in the remap-recording block at `0x1e1a3f2` (88 bytes, between a return
  and the next function). Its only entry is the M test that the same patch turns into a fall-through,
  so it is dead code in every image with the paddles patch. The paddles patch no longer touches the
  lighting code at all.
- **per-LED**: the left cave stops at `0x1e2348a`, right before the left mode-1 entry (142 bytes, all
  used), and the render loop goes into the right mode-0 block (`0x1e23558`, 44 of 48 bytes, the mode-1
  entry is at `0x1e23588`). The right mode-0 block is the one the 2025 paddles patch already disabled
  (its repaint is redundant with the steady path), so per-LED now disables the left block and the right
  mode-0 block, like the 2025 combined image did.

To fit 142 bytes, the Legion button copy (channel 3 to channels 5 and 6) moves a pointer and uses
16-bit stores instead of ten 32-bit stores; it does the same thing.

## Without the Jieli toolchain

`tools/pi32asm.py` assembles the `.s` files of this repository. It knows only the instruction forms the
patches use, with encodings taken from the bytes the Jieli toolchain produced for the 2025 patches and
from the stock image. `python3 tools/pi32asm.py --check` assembles the 2025 sources (kept in
`tools/tests/g9-2025/`) and compares them with the toolchain's output: both are byte for byte the same.

Encodings that the 2025 patches did not use and that the 2026 per-LED patch needs:

| instruction | bytes | based on |
|---|---|---|
| `r1 = b[r2+9](u)` | `29 49` | 16-bit byte load/store: 6 forms in the 2025 output (`4949`, `c948`, `ab45`, …) |
| `b[r2+9] = r1` | `a9 49` | same |
| `r2 = r2 + 56` | `02 e1 38 20` | `rd = rs + imm` as in `04e1 5c55` and the stock `04e1 bcb5` |
| `if (r1 != 227) goto` (local) | `91 f8 11 c6` | the `f8`/`f9` compare-and-branch with immediate bit 7 in the first halfword, as in `90f9 02c0` (`r0 < 224`) |

`tools/assemble.sh` still works with the toolchain; it may choose other encodings of the same
instructions, and the layout above has no spare bytes, so check the section sizes if you use it.

## Checked, and not checked

Checked on the images (no hardware): the stock bytes at every hook, every branch target of the
patched code, that every changed byte is inside a declared region, that no region covers a known
block entry, and that the loader zone is untouched.

Not checked, to test on a G9 2026 (in this order: stock recovery, paddles only, per-LED only, both):

1. The paddles and M report on the bits above. The RAW bits were found on the 2025 controller with
   diagnostic builds; on the 2026 the remap code tests the same bits, but the switches are new.
2. The 2026 colour branch ends with `0x1e21ce8` (`5494`, read as the jump to the shared reply). The
   per-LED hook continues there, as the 2025 hook continued at the reply after the same painter calls.
   The 2026 branch also sets `r13` in the code the hook skips; nothing after the jump is known to use it.
3. The per-LED render loop uses `r4` and `r5` before the steady path's end, as in 2025. The steady path
   is the same code, but the code after it was compiled with other registers.
4. Breathing and the other effects on both grips, with and without per-LED, since this is the path where
   the 2025 layout had the problems above.

# How the stock firmware works: G9 (2025) and G9 2026

Notes from reading the two official images side by side, before porting any patch to the 2026 model.

| | G9 (2025) | G9 2026 |
|---|---|---|
| firmware | 0.48, built May 30 2025 | 0.10, built May 13 2026 (0.08 from Feb 3 2026 also exists) |
| USB id in HID mode | `3537:1134` | `3537:1136` |
| product string | Legion Gaming Controller G9 | Legion Gaming Controller G9 2026 |
| `ota.bin` | 0x40000 bytes | 0x3F000 bytes (0.08: 0x40000) |
| RAM image copied to address 0 at boot | from `0x1e36ae4`, 0x4520 bytes | from `0x1e365f4`, 0x4540 bytes |

**Written before anything was run on hardware.** It is static analysis with a community disassembler that had several
decoding bugs (fixed in `tools/re/patch_ghidra_jieli.py`). Each section says what was checked directly in
the listing and what is inferred. Addresses are in the decrypted image (`file offset = address - 0x1dfc000`).
Where two addresses are given as `a / b`, the first is 2025 and the second is 2026.

## Getting the images

The update server lists firmware by USB product string:

```sh
curl 'https://lenovoapi.vgabc.com/firmware/update/x1/?name=Legion%20Gaming%20Controller%20G9%202026'
curl -O https://lenovoapi.vgabc.com/firmware/update/x1/download/legion-g9-2026_firmware_0.10.zip
```

| zip | zip md5 (as listed by the server) | `ota.bin` sha256 |
|---|---|---|
| `legion-g9-2026_firmware_0.10.zip` | `3166d06ee5ecaf71b3da56ab717ecd51` | `3b3f0b6ebd3a54af29b8454487606046439f157430dc3fd9da4e8d188651957d` |
| `legion-g9-2026_firmware_0.08.zip` | `652537cf4c66c21f1263138c27882b62` | `cfb91ad0357e04e8ca8da40a376dca0bdcffd4794f0f6d25dd2167e5225ad2f7` |

The 2026 images use the same SFC key and the same shifted index rule as 2025 ([sfc-key.md](sfc-key.md)), so
`tools/g9fw.py decrypt ota.bin plain.bin` works on them as it is. To disassemble, see
[Reproducing the analysis](#reproducing-the-analysis).

## The picture

```mermaid
flowchart LR
  subgraph left["Left half: second chip (firmware not in ota.bin)"]
    LB["L1 L2 L3, D-pad, SELECT,<br/>left paddles, M, left stick, left trigger"]
    LLED["5 left grip LEDs"]
    CFG[("settings block<br/>mapping, macros, lighting")]
  end
  subgraph right["Right half: main chip, Jieli AC695x (ota.bin)"]
    GPIO["own GPIO: A B X Y R1 R2 R3,<br/>START, HOME, right paddles<br/>ADC: right stick, right trigger"]
    SCAN["scan<br/>raw word = uart word | gpio word"]
    EV["event engine, 10 ms<br/>hold levels, click, double click,<br/>all button combos"]
    MAP["mapper<br/>remap, turbo, macro playback"]
    CONV["mode conversion<br/>drops bits with no table entry"]
    REP["report builder"]
    VEND["vendor command handler"]
    LED["lighting engine<br/>20 ms tick"]
    WIRE["one-wire LED stream<br/>right grip + logo"]
  end
  HOST(["USB host"])
  LB -- "UART 1 Mbaud: A5 0E 02 buttons, stick, trigger" --> SCAN
  GPIO --> SCAN --> EV --> MAP --> CONV --> REP -- "EP 0x81: gamepad report ID 1" --> HOST
  EV -- "EP 0x81: consumer report ID 3" --> HOST
  HOST -- "EP 0x03 / 0x83: vendor 0xFF7A" --> VEND
  VEND --> LED
  EV -- "M + sticks" --> LED
  LED --> WIRE
  LED -- "UART F7: 5 LEDs" --> LLED
  VEND -- "UART F9 save" --> CFG
  CFG -- "UART FA load at boot" --> VEND
```

The controller is two halves joined by a UART. The image we can patch is the right half. The left half has
its own microcontroller whose firmware is not in `ota.bin` and is not updated by it. That second chip owns
the left-side inputs, the five left grip LEDs and, less obviously, the storage of every setting.

## 2025 and 2026 are the same program

- 58% of the 12-byte windows of the 2025 app zone occur exactly once in 2026, at a small offset. The rest
  differs mostly by register allocation and by RAM addresses that moved. (checked)
- All HID report descriptors are byte-identical. (checked)
- RAM globals: 2026 address = 2025 address + 0x80 in general. The settings block moved from `0x4eb4` to
  `0x4ed4` and grew from 0x576 to 0x5D6 bytes, so offsets inside it are +0x60 after the macro table. (checked
  for the lighting fields)
- The lighting engine is the same engine. A byte-pattern search finds nothing because the compiler picked
  other registers, but every hook point of the 2025 per-LED patch has a 1:1 counterpart. (checked)
- The bootloader zone below `0x4000` is a different build. Its configuration block gained three entries:
  `DFU_USB_VID` 0x3537, `DFU_USB_PID` 0x2003, `DFU_PRODUCT_STR` "LEGION GAMING CONTROLLER G9 2026_DFU".
  The 2025 loader has none of these. (checked)
- No trace of the mechanical switches in this image: same pins, same polarity, same pull-ups, same debounce
  constants. Any adaptation for the left half would be in the second chip. (analyst report)

## Inputs

### Raw button word

RAM `0x6430 / 0x64b0`. It is the first word of a 0x1c-byte input block (then four s16 stick values, LT, RT).
`raw = word from the second chip (0x5fa4 / 0x6024) | word from the main chip's GPIO (0x5fd4 / 0x6054)`,
plus bits 8 and 9 from the analog triggers. Names are the firmware's own debug names (2025 only).

| bit | name | source |
|---|---|---|
| 0, 1, 3, 4 | A, B, X, Y | main chip PB11, PB10, PB9, PB8 |
| 2, 5 | C, Z | second-chip word only, no button known |
| 6 | L1 | second chip |
| 7 | R1 | main chip PB3 |
| 8 | L2 | second chip, or left trigger analog not zero |
| 9 | R2 | main chip PC1, or right trigger analog not zero |
| 10 | SELECT | second chip |
| 11, 12 | START, HOME | main chip PB2, PB1 |
| 13 | L3 | second chip |
| 14 | R3 | main chip PA3 |
| 15 | CAPTURE | second chip (also set by firmware in PS mode) |
| 16-19 | D-pad up, down, left, right | second chip |
| 20-22 | BACK, MODE, MENU | second chip, no button known |
| 23 | M1, left top paddle | second chip |
| 24 | M2, right top paddle | main chip PA7 |
| 25 | M3, left bottom paddle | second chip |
| 26 | M4, right bottom paddle | main chip PA8 |
| 27-29 | M5-M7 | second chip, no button known |
| 30 | M8, the M button | second chip |
| 31 | POWER | second chip |

Main-chip pins are active low with pull-up, sampled every 2 ms and accepted when two samples agree. The
second-chip word is not debounced on this side. Pins, bits and constants are identical in 2026. (analyst
report, the paddle and M bits agree with the upstream author's hardware tests)

### Link to the second chip

UART at 1,000,000 baud on PA9 (TX) and PA10 (RX). Frame: `A5 <len> <type> <payload> <sum>`, sum = low byte
of the sum of all bytes before it. `A4` frames are fragments of a long message.

| direction | type | content |
|---|---|---|
| second chip to main | `02` | u32 buttons, left stick X/Y, left trigger (`A5 0E 02 ...`) |
| second chip to main | `FA` | the whole settings block (answer to a request) |
| second chip to main | `0F` | unique id |
| main to second chip | `FA` | settings request, repeated every 501 ms until answered |
| main to second chip | `F9` | save the whole settings block |
| main to second chip | `F7` | 15 bytes = the five left grip LEDs |
| main to second chip | `F1` | left motor level |

The main chip keeps almost nothing in its own flash. Mapping, macros, dead zones, lighting and the USB mode
all live in one block that the second chip stores. A save is sent about 0.5 s (2026: 1 s) after the last
change. (the `F9` send with the block address and size was checked, the rest is analyst report)

### Event engine and button combos

Every 10 ms the scan derives, per bit: pressed (`0x5f80 / 0x6000`), held 200 ms (`0x5f8c`), 2 s (`0x5f88`),
5 s (`0x5f84`), 10 s (`0x5f90`), single click (`0x5f94`), double click (`0x5f98`), click pending (`0x5f9c`).
All combos hang off these words, in the scan function (`0x1e194dc / 0x1e1964a`) and in the frame function
(`0x1e1d292 / 0x1e1d322`).

Combos with M (bit 30):

| combo | effect | address 2025 / 2026 |
|---|---|---|
| M + paddle, release | start macro recording for that paddle. Press the paddle again to stop | `0x1e1a20a / 0x1e1a1ea` |
| M + A B X Y L1 R1 L2 R2 | toggle turbo on that button, logo blinks red or green | `0x1e19d54 / 0x1e19d34` |
| M + HOME 2 s | clear all turbo | `0x1e19cfc / 0x1e19cdc` |
| M + A 2 s | swap A/B and X/Y for the current mode | `0x1e19e6a / 0x1e19e4a` |
| M + SELECT, M + START | vibration strength down, up | `0x1e19edc / 0x1e19ebc` |
| M + L2 2 s, M + R2 2 s | toggle a hair-trigger mode for that trigger | `0x1e19ff8 / 0x1e19fd8` |
| M 200 ms + left stick X | lighting effect previous, next | `0x1e1d874 / 0x1e1d922` |
| M 200 ms + left stick Y | brightness step 0, 0x40, 0x80, 0xc0, 0xff | `0x1e1d96a / 0x1e1da36` |
| M + right stick | hue from the stick angle | `0x1e1d9c2 / 0x1e1da8a` |
| M 200 ms + D-pad up, down (bits 16, 17) | lighting saturation, steps of 25, solid and breathing only | `0x1e1e0ba / 0x1e1e186` |
| M double tap and hold, nothing else held | HID mode: consumer report `03 05 00` (volume down + power, a screenshot on Android), toggled every 500 ms. PS mode: touchpad click | `0x1e1dd6c / 0x1e1de38` |
| M alone held | logo shows the mode colour | `0x1e23b2a / 0x1e23710` |

M + D-pad left and M + D-pad right have no action in either image. M + D-pad up and down are taken by
saturation. A single short press of M sends nothing to the host.

Combos without M: HOME + D-pad up or down sends volume up or down (HID mode). SELECT + START 2 s cycles
the USB mode 7, 6, 4. HOME 5 s sleeps. SELECT + START + HOME 2 s starts stick calibration. HOME itself is
handled in the frame function, see below.

### HOME in the gamepad report

Read in the 2026 listing (`0x1e1dfc6`-`0x1e1e17e`). What the host sees depends on the submode set with
vendor command `08 02`:

- **Submode 1 (after power-on).** HOME pressed alone is held back for 150 ms, then reported as button 13.
  HOME pressed together with another button is removed from the report. A double tap of HOME sends
  consumer AC Home for about 200 ms instead, and HOME stays out of the gamepad report while it is held.
- **Submode 3 (the official app sets it when it connects).** HOME is removed from the gamepad report
  (`0x1e1e164`) and goes to the app in `43` packets. It is let through only while it has been held for
  1.5 to 3 s (`0x1e1cfe4`-`0x1e1d02e`). This matches what G9 Control measured: a tap sends nothing, a hold
  of about 1.7 s sends the button.

### The M gate on the gamepad report

While M is in the pressed word, and for 200 ms after it leaves, the frame function sends **no gamepad
report at all**, unless bit 15 of the button word is set (the PS-mode touchpad click that M double tap
makes):

```
2026                                         2025
0x1e1d364  r0 = b[0x6003]                    0x1e1d2fe
0x1e1d368  if (bit 6 set) goto set flag      (bit 6 of the top byte = M)
           ... flag 0x619c = 0 once 201 ms have passed since M was last seen
0x1e1d386  flag 0x619c = 1, time stamp
...
0x1e1e110  if (flag 0x619c) {                0x1e1e044
0x1e1e11a      r0 = h[sp+4] (s)              low half of the button word
0x1e1e11e      ifs (r0 > -1) goto return     no report unless bit 15 is set
           }
```

So the host keeps seeing the last report from before M went down. Consumer reports are not gated.

This explains the upstream note on the 2025 paddles patch that "M does not register every press" and
that every press looks 0.6 to 0.7 s long: the patch copies the raw M bit into the report, but the report
only goes out in the short window between the raw bit and the pressed word, and the release is seen only
when the gate opens again. It is this chip, not the second one. It also means that a patch which reports
something only while M is held (such as "M + D-pad up = button 19") will not reach the host unless the
gate is removed. The flag has no other reader, so making the branch at `0x1e1d368` never taken removes
it.

Confirmed on a G9 2026 (2026-12-01): build 0.15 removes the gate this way (`homem2026` `.m9`). With it,
M + A still reports A and the M-layer button 19 reaches the host (in 0.14, without `.m9`, button 19
never did).

(The M double-tap block, the M + D-pad saturation block, the HOME + D-pad block and the consumer sender
were checked in the listing. The rest is analyst report, with the bit tests re-read after the disassembler
fix.)

## Mapping, macros, reports

### Mapper (`0x1e1bb9a / 0x1e1bbc0`)

Works on a copy of the raw word and keeps its layout.

1. Turbo: buttons in the turbo mask are toggled on a 50 ms timer.
2. Remap table: profile + 0x98 + 4 * bit = {type, target bit, stick direction, unused}. Type 1 replaces
   the source bit by the target. Any other type leaves the bit alone. So an unmapped paddle is still in
   bits 23-26 after the mapper.
3. Macro playback: ORs the current step into the low 24 bits.

### Mode conversion (`FUN_01e1d024 / FUN_01e1d0b4`)

A 20-entry table per mode moves mapped bits to report bits. For HID mode the table (`0x1e2e368 /
0x1e2e378`, byte-identical) passes bits 0, 1, 3, 4, 6-14 unchanged and moves the D-pad from 16-19 to
20-23. Bits with no entry are dropped here: the paddles 23-26, M, and bit 15. This is where unmapped
paddles disappear, which is why the paddles patch reads the raw word again in the report builder. (checked)

### USB modes

Mode byte at RAM `0x4315 / 0x4335`, saved in the settings block.

| mode | identity | gamepad report |
|---|---|---|
| 7, default | `3537:1134 / 3537:1136`, HID gamepad + consumer on interface 0, vendor `0xFF7A` on interface 1 | 10 bytes, ID 1 |
| 6 | `045e:028e` Xbox 360 | 20 bytes |
| 4 | `054c:0ce6` DualSense | 64 bytes |
| 0x0b | same USB id as mode 7, a touchscreen + consumer, pad state in a vendor packet (touch mapping for the Legion app) | none |
| 0x0f | `413d:2106`, vendor HID only | none |

With a headset plugged into the controller, the configuration becomes an audio composite and the HID
interfaces move up by three. (analyst report)

### HID mode report, ID 1 (`0x1e1d064 / 0x1e1d0f4`)

`01 LX LY RX RY <hat> <buttons lo> <buttons hi> RT LT`. The builder is identical in both images apart from
addresses. The two stores the paddles patch hooks:

| store | 2025 | 2026 |
|---|---|---|
| `h[sp+6] = r0`, button word | `0x1e1d15a` | `0x1e1d1ea` |
| `b[sp+5] = r0`, hat byte | `0x1e1d21a` | `0x1e1d2aa` |
| gamepad report descriptor | `0x1e32423` | `0x1e324a0` |
| M + paddle recording branch | `0x1e1a20a` | `0x1e1a1ea` |

(checked, same bytes at each site)

### Consumer report, ID 3

`03 <bits> 00` on the same endpoint as the gamepad report. The descriptor (34 bytes, `0x1e32480 /
0x1e324fd`) declares four 1-bit usages and four padding bits: bit 0 volume down (0xEA), bit 1 volume up
(0xE9), bit 2 power (0x30), bit 3 AC Home (0x223). The mouse descriptor (ID 2) is never used.

### Macros

Four records in the settings block, one per paddle, up to 24 steps. Recorded on the device (M + paddle) or
uploaded by the app (vendor command `53`). A step holds a time, a 24-bit button word and four stick bytes.

| | 2025 | 2026 |
|---|---|---|
| record size | 0xFE | 0x112 |
| header | 14 bytes | 10 bytes |
| step | 10 bytes, time packed in 12 bits | 11 bytes, time is a full 16 bits |

This is the 0.10 changelog item about interval and duration: in 2025 any time above 4095 ms was cut.
(analyst report)

## Vendor protocol

Interface with usage page `0xFF7A`, 64-byte reports without ID. Packet: `<cmd> <sub> <len> <op> ... <sum>`,
last byte = 8-bit sum of the bytes before it, op 0 read, 1 write, 2 reset. The command set is the same in
both images. (analyst report, the lighting branch was checked)

| cmd | function |
|---|---|
| `01` | base info: firmware version (0x30 / 0x0A), date |
| `03 01` | enter bootloader |
| `04` | vibrate now |
| `05 0C` | grip lighting, see below |
| `05 08` | logo button light |
| `07 <1..8>` | stick and trigger dead zones |
| `08 02` | USB mode: 1 = HID, 2 = touch mapping, 6 = DualSense, 8 or 12 = Xbox |
| `15` | selective reset of settings |
| `1E` | A/B X/Y layout |
| `1F` | paddle remap, keys 1-4 |
| `21` | hair-trigger mode |
| `25 01` | vibration strength |
| `50`, `51`, `52` | unique id, challenge, factory info |
| `53` | macro upload, read, erase, attributes |

No sleep or idle timeout command was found.

## Lighting

`05 0C 0C 01 <strip> <H> <S> <B> <effect> <speed> <rainbow brightness> <sum>`. Strip 0 = both grips,
1 = left, 2 = right. Effect 1 solid, 2 breathing, 4 rainbow, 0xFF off.

- 12 channels of 0x1c bytes at `0x7128 / 0x7060`: right grip 4..0, logo 5 and 6, left grip 7..11.
- The colour is stored as RGB at full value. B becomes a separate brightness byte, `B * 255 / 100`.
  Output = `colour * (brightness + 1) >> 8`. No gamma table.
- Settings in the block (2026 = 2025 + 0x80): left colour `0x5413`, effect `0x5417`, brightness `0x5418`,
  saturation `0x5419`, speed `0x541a`. Right: `0x541c`, `0x5420`, `0x5421`, `0x5422`, `0x5423`. Logo colour
  `0x5408`, logo brightness `0x540d`.
- Factory default: both grips cyan, solid, brightness 0x66. Logo white, full.
- The lowest brightness the host can set is B = 1, which gives brightness byte 2. In 2025 that is used as
  it is. **2026 raises a grip brightness of exactly 2 to 5** (`0x1e1afdc`). There is no other floor. (checked)
- The M + stick brightness steps are 0, 0x40, 0x80, 0xc0, 0xff. Nothing lower than 0x40 except off.
- Output: the right grip and the logo go out as a WS2812-style one-wire stream bit-banged from RAM code
  (`FUN_020008d8`). The left grip's five LEDs are sent to the second chip as UART type `F7`.
- 2026 sends the frame on every 20 ms tick. 2025 sent it only when it changed.

Hook points of the 2025 per-LED patch and where they are in 2026 (all checked in the listing):

| role | 2025 | 2026 |
|---|---|---|
| command hook after HSB to RGB | `0x1e21b90` (`r4 = r5 + 0x55c`) | `0x1e21ca0` (`r4 = r11 + 0x5bc`) |
| dirty flag test, jumps past the repaint blocks | `0x1e2374e` to `0x1e23b1a` | `0x1e23338` to `0x1e23700` |
| left static repaint block (code cave) | `0x1e23804` | `0x1e233fc` |
| right static repaint block (code cave) | `0x1e23960` | `0x1e23558` |
| steady path | `0x1e23b62` | `0x1e23748` |
| set channel colour | `0x1e1a946` | `0x1e1a91a` |
| whole-strip painter | `0x1e1cbec` | `0x1e1cc48` |

In the 2026 handler the packet pointer is r15 (r13 in 2025), and r13 must hold `0x5f20` when rejoining the
reply code.

## The second chip

Its firmware is in no package: the G9 and G9 2026 zips hold only `ota.bin`, which is the main chip's image,
and the image has no blob for another processor. So everything below is what the main chip's side of the
UART shows. Every send site and the whole receive parser were read (2025 `0x1e22672`-`0x1e2281e`, sends
through `FUN_01e18252` with channel `0x6264`), so the message list is complete for this firmware.

What it does:

| job | message | detail |
|---|---|---|
| left-side inputs | `02`, to main | one packet with a 32-bit button word, left stick X and Y, left trigger. The analog values are raw: calibration and dead zones are applied by the main chip. The button word is used as it comes, the main chip does not debounce it |
| identity | `0F`, to main | a 4 or 8 byte unique id and one more byte. The main chip acknowledges with a 1-byte `0F`. The id is what vendor command `50` returns as the "chip ID". The extra byte is copied to RAM `0x5eb2` and goes out in the factory ident reply next to the main firmware version, so it is probably the second chip's firmware version (inferred) |
| settings storage | `FA` both ways, `F9` to it | it keeps the settings block (0x576 bytes on 2025, 0x5D6 on 2026) and hands it back at boot. The main chip checks the block itself (first-boot marker, CRC16 of the profile and of each macro) and resets what fails |
| left grip LEDs | `F7`, to it | 15 bytes, final G R B values for five LEDs. Effects and brightness are computed on the main chip |
| left motor | `F1`, to it | one byte, the level |

What it does not do: it is never told the USB mode, the remap table, macros, turbo, dead zones or lighting
settings in any form it could act on. There is no message for them. Remap, macros, turbo, dead zones,
quick trigger, lighting effects and the USB modes all run in the main chip, on data that happens to be
stored on the other side. There is also no update message, so this firmware cannot reflash the second chip.

Consequences:

- Settings survive a reflash of the main chip, in both directions. A patched image starts with whatever
  the stock one saved, and the stock image later sees whatever a patched one saved.
- The block layout differs between the models (size, macro record size, offsets after the macro table). A
  2025 image on 2026 hardware would read and write the wrong layout. Do not cross-flash.
- M, the D-pad and the left paddles arrive in the same `02` packet, so a combo of M and a D-pad direction
  has no skew between the two halves. The stretched and lost M presses the upstream author saw on 2025
  come from the main chip (see "The M gate on the gamepad report").

Not known: the chip type, its packet rate, its own debounce, whether it can be updated at all.
For comparison, the G9 Pro package has `main.bin` and `dsp.bin` and the G7 package has three images, so
other models of the family do ship firmware for more than one chip. The G9 packages do not.

### Watching the second chip's inputs without a patch

Vendor command `08 02` takes a submode. With submode 2 (`08 02 07 01 01 02 15`) the main chip stops sending
the gamepad report and instead sends its input state on the vendor interface, at most every 4 ms and only
when something changed (2026 `0x1e1ceb4`):

```
43 A1 C8 <w0 w1 w2 w3> <LX hi lo> <LY hi lo> <RX hi lo> <RY hi lo> <LT> <RT> 00 00 ...   37 bytes
```

`w0..w3` is the button word after the mapper and before the mode conversion, little endian, so it still
has the paddles (bit 23 = `w2` bit 7, bits 24-26 = `w3` bits 0-2) and M (bit 30 = `w3` bit 6). Timestamping
these packets shows how M and the left paddles really arrive. `08 02 07 01 01 01 14` goes back to normal.
This is read from the code and has not been tried.

### Cross-check with G9 Control

[JRobertoMA/g9-control-center](https://github.com/JRobertoMA/g9-control-center) documents the vendor
protocol ("GCM") from tests on real controllers. Its command list, frame format, lighting and macro
packets match what the code shows here. Two of its observations are explained by the code:

- "The DS5 mode value leads to Xbox": for mode value 8 with submode 1 the handler switches to mode 4 and
  then falls through into the branch that switches to mode 6 (2025 `0x1e21530`-`0x1e2155c`).
- "Ring byte 10 is ignored": by the code it is stored only when the written effect is rainbow, and used
  as the brightness in that effect. With any other effect the write is dropped, which is what they saw.

Everything that app configures is stored by the second chip and executed by the main chip.

## Open points that need the hardware

1. **Image integrity.** The file table holds a CRC16 of the plain `app.bin` (`0x494e` for 2025 0.48,
   `0xd806` for 2026 0.10, both match). `g9fw.py` does not update it, and the 2025 controller runs patched
   images anyway. The 2026 loader was since disassembled ([pc-flasher-notes.md](pc-flasher-notes.md)): its
   boot decision checks header CRCs only, not the data CRC. Answered on the device: `g9fw2026.py` does
   not update the CRC either, and the patched 0.15 and 0.18 boot and run on a G9 2026.
2. **Recovery.** Answered in [dfu-entry-analysis.md](dfu-entry-analysis.md) and
   [pc-flasher-notes.md](pc-flasher-notes.md): DFU (`3537:2003`) is entered by vendor command `03 01` from
   a running app, or by the loader when the app header is invalid. An app that starts and then hangs does
   not fall back to DFU.
3. **Second chip.** Its firmware version and its own debounce. The stretched and lost M presses seen on
   2025 are explained by the M gate above and need no second-chip cause.
4. **Legion app.** Whether the 2026 controller accepts a local zip with a higher version number the way
   the 2025 one does.

## Reproducing the analysis

Needs Ghidra 11.3 and JDK 21.

```sh
git clone https://github.com/quarkslab/ghidra-jieli
python3 tools/re/patch_ghidra_jieli.py ghidra-jieli/data/languages
mkdir -p $GHIDRA/Ghidra/Processors/JieLi
cp -r ghidra-jieli/data ghidra-jieli/Module.manifest $GHIDRA/Ghidra/Processors/JieLi/
python3 tools/g9fw2026.py decrypt legion-g9-2026_firmware_0.10.zip plain.bin   # 2025: tools/g9fw.py
GHIDRA=$GHIDRA tools/re/analyze.sh plain.bin out g26_010
```

`analyze.sh` writes a listing, the decompiler output and a function list with callers and callees. About
74% of the code area decodes. What is left is data plus a few vector instructions the module does not know
(shown as `unk7`). Read the listing when the decompiled C looks odd.

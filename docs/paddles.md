# Independent back paddles and M button

## What it does

With the stock firmware, the four back paddles can only copy another button (you map them in the
Legion app, or with M + paddle + button), and the M button is not reported at all. The patch makes the
four paddles and M buttons of their own:

| button | report bit | HID button | Linux key code | Steam Deck (InputPlumber) |
|---|---|---|---|---|
| left top paddle | byte 6, bit 5 | 6 | `BTN_Z` | L4 |
| right top paddle | byte 6, bit 2 | 3 | `BTN_C` | R4 |
| left bottom paddle | byte 5, bit 4 | 17 | `BTN_TRIGGER_HAPPY1` | L5 |
| right bottom paddle | byte 5, bit 5 | 18 | `BTN_TRIGGER_HAPPY2` | R5 |
| M | byte 5, bit 6 | 19 | `BTN_TRIGGER_HAPPY3` | Quick Access menu (…) |

Leave the paddles **unmapped** in the Legion app: a mapped paddle also sends the button it is mapped
to. M no longer starts the controller's own remapping (M + paddle): it only reaches the system as a
button. Paddle mappings can only be changed from the Legion app.

**M did not register every press on the 2025 G9.** Measured on the tablet: about 7–8 presses out of 10 arrive, and
every press is held for about 0.6–0.7 s in the report, however short it was (L4, for comparison, follows
the finger and arrives every time). The report and evdev agree, so nothing is lost on the Linux side. M
reaches the main chip in the button word of the UART packet from the second chip (see below), and from
there goes into the report with no timer in between, so the stretch and the lost presses most likely
come from the second chip, whose firmware is not in this image. Not yet confirmed by sniffing the UART
while pressing M.

This is for the controller's HID mode (report ID 1, 10 bytes), the one it uses with Linux and PCs.

## Report descriptor

Only two bits of the 16 HID buttons were free (buttons 3 and 6). The 4 bits after the hat were
constant padding; the patch rewrites that part of the report descriptor so they become HID buttons
17–20, with the same descriptor length (22 bytes replaced by 22 bytes) and the same report size:

```
was: 75 04 95 01 81 01                     4-bit padding
     05 09 19 01 29 10 15 00 25 01 75 01 95 10 81 02    buttons 1-16
now: 05 09 19 11 29 14 25 01 75 01 95 04 81 02          buttons 17-20
     19 01 29 10 95 10 81 02                            buttons 1-16
```

The logical minimum 0 is still set by the hat item before. On Linux, buttons above 16 of a gamepad
become `BTN_TRIGGER_HAPPY1` and up, so no udev rule is needed. Firmware updates go through the vendor
interface (the second HID interface), which the patch does not touch.

## Linux side

The InputPlumber capability map of the G9 in my Armada port maps all five: `BTN_Z` and `BTN_C` to
`LeftPaddle1` and `RightPaddle1`, and the three new buttons with these entries:

```yaml
  - name: Left Paddle 2
    source_events:
      - evdev:
          event_type: KEY
          event_code: BTN_TRIGGER_HAPPY1
          value_type: button
    target_event:
      gamepad:
        button: LeftPaddle2
  - name: Right Paddle 2
    source_events:
      - evdev:
          event_type: KEY
          event_code: BTN_TRIGGER_HAPPY2
          value_type: button
    target_event:
      gamepad:
        button: RightPaddle2
  - name: M button
    source_events:
      - evdev:
          event_type: KEY
          event_code: BTN_TRIGGER_HAPPY3
          value_type: button
    target_event:
      gamepad:
        button: QuickAccess
```

If you added them by hand in `/etc/inputplumber/capability_maps.d/zz-lenovo_legion_g9.yaml` before
the Armada update, remove that file.

### Other distributions with InputPlumber

The firmware side is the same on any system; what turns the new buttons into L4, R4, L5, R5 and the
Quick Access button is the G9 profile for InputPlumber, which ships with my Armada port. On another
distribution that uses InputPlumber, take the two files from Armada and adapt the device profile:

- copy [`05-lenovo-legion-g9.yaml`](https://github.com/enij90/armada-tb321fu/blob/main/system_files/usr/share/inputplumber/devices/05-lenovo-legion-g9.yaml)
  to `/etc/inputplumber/devices.d/` and
  [`lenovo_legion_g9.yaml`](https://github.com/enij90/armada-tb321fu/blob/main/system_files/usr/share/inputplumber/capability_maps/lenovo_legion_g9.yaml)
  to `/etc/inputplumber/capability_maps.d/`;
- in the device profile, change the devicetree `model` under `matches` to yours
  (`cat /sys/firmware/devicetree/base/model`), remove the `TB321FU IMU` source (Armada's IMU bridge),
  and fix or remove the two `aw86937-haptics` sources if your kernel names the vibration motors
  differently.

I have not tested this outside Armada.

## How it works

Addresses are in the decrypted 2026 0.10 image (`file offset = address - 0x1dfc000`); the 2025
(0.48) addresses are in brackets. See [porting-2026.md](porting-2026.md) for how they were matched.

- The button scan writes a 32-bit raw button word at RAM `0x64b0` (`0x6430`, in both `base + 0x590`);
  the paddles are bits 23 (left top), 24 (right top), 25 (left bottom) and 26 (right bottom), M is bit 30.
- `FUN_01e1d322` (`FUN_01e1d292`) copies it, runs the button mapper and then the report builder
  `FUN_01e1d0f4` (`FUN_01e1d064`). The mapper drops unmapped paddles and M, and the HID report (mode 7)
  takes only the low 16 bits of the mapped word (`h[sp+6] = r0` at `0x1e1d1ea`, was `0x1e1d15a`) and the
  hat, stored in byte 5 at `0x1e1d2aa` (`0x1e1d21a`, `b[sp+5] = r0`, the only store of that byte).
- The patch replaces both stores with jumps to new code that reads the raw word again: bits 23 and 24
  go into bits 5 and 2 of the button word, bits 25, 26 and 30 into bits 4, 5 and 6 of the hat byte.
  Then it does the original store and jumps back. The hat value (low 4 bits) is untouched.
- The remap recording starts in the button scan at `0x1e1a1ea` (`0x1e1a20a`): if M (bit 30 of the
  debounced word) is pressed, it jumps to `0x1e1a3f2` (`0x1e1a412`), which starts `m_def_record` when a
  paddle (mask `0x7800000`) is pressed too. The patch turns that jump into a goto to the next instruction.
- That makes the block at `0x1e1a3f2` unreachable: it is entered only from that jump, follows a return
  and ends at the next function (`0x1e1a44a`). The new code (68 bytes) lives there. The 2025 patch used
  the right strip's repaint block of the lighting task instead, which also holds the entry of another
  mode (see [porting-2026.md](porting-2026.md)); the 2026 paddles patch does not touch the lighting code.
- The report descriptor is at `0x1e324a0` (`0x1e32423`); the patched part starts at `0x1e324d5`.
- M, like the left paddles, is not one of the GPIO pins the scan reads: on the 2025 G9 it comes from
  the word the main chip receives from the second chip in the type 2 packet (`A5 0E 02 …`).

The bits were found on the 2025 G9 with two diagnostic builds that put bits 16–31 of the mapped word and
of the raw word into the report, read on the tablet while pressing each paddle. On the 2026 the remap
code tests the same bits, but this has not been confirmed on the controller.

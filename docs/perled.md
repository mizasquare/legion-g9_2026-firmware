# Per-LED lighting

## Using it

The G9 takes lighting commands on its vendor HID interface (usage page `0xFF7A`), as output reports
without a report ID:

```
05 0C 0C 01 <strip> <H> <S> <B> <effect> <speed> <brightness> <sum>
```

`H` is the hue scaled to a byte, `S` and `B` are 0–100, `effect` 1 solid, 2 breathing, 4 rainbow,
`0xFF` off, `sum` the byte sum of the payload. Strips are `1` (left grip) and `2` (right grip).

With the patch, a **solid** command on strip **0** whose **speed** byte is `0xE0 + channel` sets one LED:

```
05 0C 0C 01 00 <H> <S> <B> 01 <0xE0 + channel> FF <sum>
```

- `H`/`S` as usual, `B` is the brightness of that LED alone.
- `B = 0` is ignored by the firmware (the LED keeps its color): send `B = 1` for a dark LED:
  it turns the LED off (earlier builds of the patch showed a faint white).
- Channels, top-down: left grip `7 8 9 10 11`, right grip `4 3 2 1 0`. `5` and `6` are the two
  halves of the Legion button: they follow channel `3` (4th from the bottom of the right grip, next to
  the button). Earlier builds of the patch left the button off while per-LED was active.
- One command per LED. The controller handles about 100 commands a second without dropping off USB.
- Any normal command (speed `0x80`, an effect, off) on strip 0 or 1 leaves per-LED mode.

`tools/tablet/perledtest.py` (`static`, `wave SECONDS`, `stock`) and `tools/tablet/px.py` show it from a
Linux host; they need write access to the G9 hidraw node.

## How the patch works

Addresses are in the decrypted 2026 0.10 image (`file offset = address - 0x1dfc000`); the 2025 (0.48)
addresses are in brackets. See [porting-2026.md](porting-2026.md) for how they were matched.

- **Color command** (`0x1e21ca0`, was `0x1e21b90`; strip-0 color branch, right after the HSB→RGB
  conversion): if the packet speed is `0xE0`–`0xEB`, the converted color and the LED brightness
  (`B * 5 / 2`) go into spare bytes of that channel's state (`+5..+7` color, `+9` brightness, channel
  state at `0x7060 + ch * 0x1c`, was `0x7128`; channel 3 also goes into channels 5 and 6). The handler
  then continues after the stock code that repaints the whole strip after every command (`0x1e1cc48`,
  the per-channel brightness refresh and `0x1e1f6b8`), which otherwise shows as flicker.
- **Render task, steady path** (`0x1e23748`, was `0x1e23b62`): in static mode with a per-LED speed
  stored, every tick clears each channel's animation mode and redraws it from its spare bytes
  (`FUN_01e1a91a`), instead of painting the strip color.
- **Render task, dirty path** (`0x1e23338`, code in the free bytes at `0x1e000f8`): skips the
  whole-strip repaint blocks in per-LED mode.
- The new code is in two repaint blocks of the dirty path that the steady path makes redundant: the
  left one at `0x1e233fc` (142 bytes, up to the entry of the left mode-1 block) and the right mode-0 block
  at `0x1e23558` (44 of its 48 bytes). In 2025 the code was in one left block that also covered the
  entry of the left mode-1 block; see [porting-2026.md](porting-2026.md).

Everything else is stock: USB, input, update and the normal lighting modes.

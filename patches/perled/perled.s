/* Legion G9 2026 per-LED lighting, over the official legion-g9-2026 0.10 firmware. */
/* Port of the 2025 patch (G9 firmware 0.48); addresses are in the decrypted image. What changed from 2025: */
/*   RAM: lighting state 0x4eb4 -> 0x4ed4, its fields +0x60 (speed 1382 -> 1478, mode 1379 -> 1475, */
/*        right mode 1388 -> 1484), channel states 0x7128 -> 0x7060 (same 0x1c stride and fields). */
/*   Colour handler: the state base is r11 (was r5) and the packet pointer r15 (was r13). */
/*   Layout: the 2025 cave covered the entry of the left mode-1 block (0x1e23892 in 0.48, reached when */
/*   the left strip is in mode 1 and dirty). Here the cave stops right before it (0x1e2348a), and the */
/*   render loop lives in the right mode-0 block (0x1e23558, 48 bytes, before the mode-1 entry 0x1e23588). */
/* Store = spare bytes +5..+7 (R,G,B) and +9 (brightness) of each channel state (CHBASE + ch*0x1c). */
/* Handler (strip 0 colour branch): packet speed b[r15+9] in 0xE0..0xEB -> stash[speed-0xE0] = colour, */
/* brightness (ch 3 also to ch 5 and 6, the Legion button); then skip the stock whole-strip repaint. */
/* Render (steady), static mode + stored speed in range: per ch 0-11 anim mode [CHBASE+ch*0x1c]=0, SETCH. */
/* Render (dirty): skip the whole-strip repaint blocks in per-LED mode. See docs/perled.md. */
	.set HOOK_RET,    0x1e21ca4
	.set SKIP_END,    0x1e21ce8
	.set RIGHT_A_DISP,0x1e2353a
	.set RIGHT_END,   0x1e236ee
	.set STEADY_DISP, 0x1e23750
	.set STEADY_R0,   0x1e23756
	.set STEADY_END,  0x1e2386e
	.set SETCH,       0x1e1a91a
	.set CHBASE,      0x7060

	.set STOCK_A,     0x1e2333e
	.set AFTER_A,     0x1e23700

	.section .p1,"ax"
/* @0x1e23338, replaces: if (r0 == 0) goto AFTER_A (6 B); r0 = dirty flag */
	goto c1
	nop

	.section .cave2,"ax"
/* @0x1e000f8 (free 0xFF padding before entry): skip dirty A blocks in per-LED mode */
c1:	if (r0 == 0) goto la
	r0 = 20180
	r1 = 1475
	r1 = b[r0+r1](u)
	if (r1 != 0) goto ls
	r1 = 1478
	r0 = b[r0+r1](u)
	if (r0 < 224) goto ls
la:	goto AFTER_A
ls:	goto STOCK_A

	.section .h1,"ax"
/* @0x1e21ca0, replaces: r4 = r11 + 1468 */
	goto hk

	.section .p2,"ax"
/* @0x1e23748, replaces: r0 = 1484; r0 = b[r4+r0](u) */
	goto c2
	nop
	nop

	.section .lcave,"ax"
/* @0x1e233fc: left repaint block up to the left mode-1 entry 0x1e2348a (142 bytes, all used) */
	goto RIGHT_A_DISP
hk:	r4 = r11 + 1468
	r1 = b[r15+9](u)
	if (r1 < 224) goto HOOK_RET
	if (r1 > 235) goto HOOK_RET
/* r1 = 0xE0 + ch, so r1 * 0x1C + (CHBASE - 0xE0 * 0x1C) = CHBASE + ch * 0x1C */
	r2 = r1 * 0x1C
	r3 = CHBASE - 0xE0 * 0x1C
	r2 = r2 + r3
	r3 = r0 >> 16
	b[r2+5] = r3
	r3 = r0 >> 8
	b[r2+6] = r3
	b[r2+7] = r0
	r3 = b[r15+7](u)
	r3 = r3 * 0x5
	r3 = r3 >> 1
/* B = 1 (B = 0 is not accepted, so this is the lowest) turns the LED off instead of a faint white */
	if (r3 >= 3) goto hb
	r3 = 0
hb:	b[r2+9] = r3
/* ch 3 (4th from the bottom of the right grip, next to the Legion button) also goes to the button, */
/* ch 5 (+2 * 0x1C) and ch 6 (+3 * 0x1C) */
	if (r1 != 227) goto hx
	r1 = b[r2+9](u)
	r2 = r2 + 56
	b[r2+9] = r1
	r3 = r0 >> 16
	b[r2+5] = r3
	r3 = r0 >> 8
	b[r2+6] = r3
	b[r2+7] = r0
	r2 = r2 + 28
	b[r2+9] = r1
	r3 = r0 >> 16
	b[r2+5] = r3
	r3 = r0 >> 8
	b[r2+6] = r3
	b[r2+7] = r0
/* per-LED: skip the stock painters (0x1e1ae92, 0x1e1cc48, 0x1e1af9a x2, 0x1e1f6b8); continue after them */
hx:	goto SKIP_END
c2:	r0 = 1484
	r0 = b[r4+r0](u)
	if (r0 != 0) goto STEADY_DISP
	r0 = 1478
	r0 = b[r4+r0](u)
	if (r0 < 224) goto STEADY_R0
	r5 = 0
	r4 = CHBASE
	goto lp

	.section .rcave,"ax"
/* @0x1e23558: right mode-0 repaint block (48 bytes, redundant with the steady path) */
	goto RIGHT_END
lp:	r2 = 0
	[r4+0] = r2
	r1 = b[r4+9](u)
	b[r4+8] = r1
	r1 = b[r4+7](u)
	r2 = b[r4+6](u)
	r3 = b[r4+5](u)
	r1 <= insert(r2, p:8, l:8)
	r1 <= insert(r3, p:16, l:8)
	r0 = r5
	call SETCH
	r4 += 0x1C
	r5 += 1
	if (r5 != 12) goto lp
	goto STEADY_END

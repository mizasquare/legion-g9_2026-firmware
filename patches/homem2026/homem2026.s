/* Legion G9 2026 (legion-g9-2026 0.10): Home as a plain gamepad button, M reassigned to Android */
/* navigation. Builds on top of patches/paddles2026 (no overlapping bytes). See DESIGN.txt.      */
/* RAW button word layout (verified): A0 B1 X3 Y4 L1=6 R1=7 R2=8 L2=9 Select10 Start11 Home12     */
/* L3=13 R3=14, d-pad Up16 Down17 Left18 Right19, paddles 23-26, M 30.                            */
/* Consumer report ID 3 (after .cdesc): b0 Vol-, b1 Vol+, b2 Power, b3 AC Home, b4 AC Back,        */
/* b5 Recent apps (AC Desktop Show All Applications, Android RECENT_APPS).                       */

	.set SEND,       0x1e180c8	/* HID report send (handle, buf, len) */
	.set NAV_RET,    0x1e1e0fc	/* glue: continues after the old Home double-tap block */
	.set MHOME_NO,   0x1e19d10	/* key handler "not matched" continuations ... */
	.set MA_NO,      0x1e19ea8
	.set MSEL_NO,    0x1e19eea
	.set MSTART_NO,  0x1e19fc0
	.set MR2_NO,     0x1e1a054
	.set ML2_NO,     0x1e1a0e0

/* ---------------- Home ---------------- */

	.section .h1,"ax"
/* @0x1e19b32 (key handler). Stock: r1 = 1, stored to b[r15+46] = "Home is the held 2nd press of  */
/* a double tap" (USB modes 7/11). The glue then sends consumer AC Home (Android HOME / Windows   */
/* browser) and hides Home from the gamepad report. Now the flag is always 0.                     */
	r1 = 0

	.set H2_TO,      0x1e1dff8	/* glue: path that leaves the Home bit untouched */
	.set VOL_TO,     0x1e19c0a	/* key handler: continuation after the Home+Up/Down volume section */

	.section .h2,"ax"
/* @0x1e1dfd4 (glue). Stock 6-byte `if (raw != Home) goto 0x1e1dff8`; when Home is the only button  */
/* its bit was cleared for the first 150 ms (hold-back for double-tap / Home combos). Now always    */
/* goes to the untouched path: Home reports immediately. The 2 leftover bytes are unreachable.      */
	goto H2_TO

	.section .h3,"ax"
/* @0x1e1e036 (glue). Stock `if (r5 != 0) goto 0x1e1e03a`, else r0 = raw & ~Home: Home was hidden   */
/* whenever it was pressed together with another button. Now always skips the strip (2-byte goto   */
/* +2), so Home stays in the report in chords. The state-2 strip (r0 = r1 above) is kept.           */
	.byte 0x04, 0x81

	.section .vol,"ax"
/* @0x1e19b38 (key handler). Stock `if (mode != 7) goto 0x1e19c0a` guarding Home+Up = Vol+ /       */
/* Home+Down = Vol- (consumer 03 02 / 03 01) and the gamepad-report freeze flag b[+576]. Now the    */
/* section is always skipped: no Home volume combos, no freeze, b[+576] stays 0.                    */
	goto VOL_TO

/* ---------------- M: remove every stock M function except double-press screenshot ---------------- */

	.section .m1,"ax"
/* @0x1e1d926 (glue). Stock: if (M held) goto LED-adjust (M + left stick = LED mode/colour,      */
/* M + d-pad up/down = brightness 25/50/75/100). Now never taken.                               */
	nop
	nop

	.section .m2,"ax"
/* @0x1e19d34 (key handler). Stock: if (M held) goto record turbo buttons (M + A/B/X/Y/L1/R1/   */
/* R2/L2 toggles turbo on release). Now never taken; turbo set from the app still works.        */
	nop
	nop

	.section .m3,"ax"
/* @0x1e19ce4. Stock: if (long[] != M|Home) goto MHOME_NO, else clear all turbo. Now always.    */
	goto MHOME_NO

	.section .m4,"ax"
/* @0x1e19e50. Stock: if (long[] != M|A) goto MA_NO, else toggle a profile setting + white blink */
	goto MA_NO

	.section .m5,"ax"
/* @0x1e19ec6. Stock: if (pressed[] != M|Select) goto MSEL_NO, else vibration strength -1.      */
	goto MSEL_NO

	.section .m6,"ax"
/* @0x1e19ef0. Stock: if (pressed[] != M|Start) goto MSTART_NO, else vibration strength +1.     */
	goto MSTART_NO

	.section .m7,"ax"
/* @0x1e19fe2. Stock: if (long[] != M|R2) goto MR2_NO, else toggle R2 quick trigger.             */
	goto MR2_NO

	.section .m8,"ax"
/* @0x1e1a07a. Stock: if (long[] != M|L2) goto ML2_NO, else toggle L2 quick trigger.             */
	goto ML2_NO

	.set HUE_NO,     0x1e1dbc2	/* glue: continuation after the M + right stick hue block */

	.section .m9,"ax"
/* @0x1e1d368 (glue). Stock: if (pressed[] & M) goto set b[r14+636] = 1 (+ timestamp); the flag   */
/* stays set until ~200 after M is released, and while it is set 0x1e1e110 returns before the    */
/* report builder unless bit 15 (mode-4 BTN16) is set: the gamepad report is frozen while M is   */
/* held. That also swallowed button 19 (M + d-pad Up, built inside the builder). Now the flag is  */
/* never set (its only reader is 0x1e1e114), so gamepad reports keep flowing while M is held.     */
	nop
	nop

	.section .m10,"ax"
/* @0x1e1da8e (glue). Stock: if (!(pressed[] & M)) goto HUE_NO, else M + right stick past +-18000 */
/* sets the LED hue (LED modes 0/1). Reached from both paths after .m1, so it was still live.    */
/* Now always skipped (same displacement as the stock branch).                                   */
	goto HUE_NO

/* ---------------- M + d-pad navigation ---------------- */

	.section .nav,"ax"
/* @0x1e1e03c (glue): replaces the stock Home double-tap -> consumer AC Home block              */
/* (0x1e1e03c..0x1e1e0fb, 192 bytes; its only entry is the code right before it).               */
/* In: [sp+4] = RAW button copy that later goes to the mapper/report builder, r4 = USB mode,     */
/* r14 = 0x5f20 state block. Clobbers r0-r3, r5 (the stock block clobbered the same).           */
/* b[r14+56] = consumer bits last sent by this block (stock used it as the AC Home toggle).      */
nav:	r0 = [sp+4]
	r1 = 0
	/* report 3 only exists in the Legion-HID modes 7/11 */
	if (r4 == 11) goto nmode
	if (r4 != 7) goto ndone
	/* M not held: release whatever we held */
nmode:	if ((r0 & 0x40000000) == 0) goto nsend
	/* d-pad bits, exact match so diagonals do nothing */
	r2 = r0 & 0xF0000
	/* Left  -> AC Back */
	r3 = 0x40000
	if (r2 != r3) goto n1
	r1 = 16
	/* Down  -> AC Home */
n1:	r3 = 0x20000
	if (r2 != r3) goto n2
	r1 = 8
	/* Right -> Recent apps */
n2:	r3 = 0x80000
	if (r2 != r3) goto n3
	r1 = 32
	/* while M is held the d-pad belongs to this layer */
n3:	r0 = r0 & 0xFFF0FFFF
	[sp+4] = r0
nsend:	r2 = b[r14+56] (u)
	if (r1 == r2) goto ndone
	r5 = r1
	r0 = 0
	b[sp+70] = r0
	b[sp+69] = r1
	r0 = 3
	/* report id 3, bits, 0 -- same layout as the stock sends */
	b[sp+68] = r0
	if (r4 == 7) goto n4
	/* stock: h[r14+984] = 3 in mode 7, 5 otherwise */
	r0 = 5
n4:	r3 = 492
	h[r14+r3<<1] = r0
	r0 = r14 + 976
	r1 = sp + 68
	r2 = 3
	call SEND
	if (r0 == 0) goto ndone
	b[r14+56] = r5
ndone:	goto NAV_RET

/* ---------------- consumer report descriptor ---------------- */

	.section .cdesc,"a"
/* @0x1e324eb: the triggers item + the whole consumer collection (52 bytes, same length).      */
/* Dropped 3 redundant items (triggers' Logical Min 0, consumer's Logical Min 0 and the padding's */
/* Report Size 1; all already in effect) to make room for AC Back (0x224) and 0x29F.             */
	.byte 0x05, 0x02, 0x26, 0xff, 0x00, 0x09, 0xc4, 0x09, 0xc5, 0x95, 0x02, 0x75, 0x08, 0x81, 0x02, 0xc0
	.byte 0x05, 0x0c, 0x09, 0x01, 0xa1, 0x01, 0x85, 0x03
	.byte 0x09, 0xea, 0x09, 0xe9, 0x09, 0x30, 0x0a, 0x23, 0x02, 0x0a, 0x24, 0x02, 0x0a, 0x9f, 0x02
	.byte 0x75, 0x01, 0x95, 0x06, 0x25, 0x01, 0x81, 0x02
	.byte 0x95, 0x02, 0x81, 0x01, 0xc0

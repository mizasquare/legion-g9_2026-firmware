/* Legion G9 2026 independent back paddles (HID mode, report ID 1), over the official 0.10 firmware. */
/* Port of patches/paddles (2025, 0.48) to legion-g9-2026. Same logic, 2026 addresses. */
/* The paddles reach the RAW button word (2026: 0x64b0, the 2025 0x6430 moved +0x80) at bits 23-26, */
/* M at bit 30. When the HID report is built (report builder 0x1e1d0f4, mode 7), copy them into bits */
/* nothing else uses: left top 23 -> button bit 5 (BTN_Z), right top 24 -> bit 2 (BTN_C); */
/* the hat byte's 4 padding bits become HID buttons 17-20 via the descriptor edit: */
/*   left bottom 25 -> 4 (button 17), right bottom 26 -> 5 (button 18), M + Start -> 6 (button 19). */
/* M + paddle no longer starts the firmware's own remap recording. */
/* CAVE: the M+paddle remap-record block at 0x1e1a3f2..0x1e1a449 (88 bytes). Its ONLY entry is the */
/* branch at 0x1e1a1ea that .mrec turns into a plain goto, so the block is dead (verified: no other */
/* branch, jump-table entry or pointer targets it). See DESIGN.txt. */
	.set BTN_RET,   0x1e1d1ee
	.set HAT_RET,   0x1e1d2ae
	.set RAW,       0x64b0
	.set MREC_NO,   0x1e1a1f0

	.section .pb,"ax"
/* @0x1e1d1ea, replaces: h[sp+6] = r0 (r0 = mapped 32-bit button word, used again for the hat after) */
	goto pd

	.section .ph,"ax"
/* @0x1e1d2aa, replaces: b[sp+5] = r0 (hat, the only store of byte 5 of the report) */
	goto hk

	.section .desc,"a"
/* Report descriptor of report ID 1, after the hat. Was: 4-bit constant padding, then buttons 1-16. */
/* Now buttons 17-20 in those 4 bits, then buttons 1-16. Same 22 bytes. Stock position 0x1e324d5;   */
/* since 0.18 at 0x1e324d2 because homem2026 .rd1 shortens the sticks/hat part in front of it by 3  */
/* bytes (build the two patches together).                                                          */
	.byte 0x05, 0x09, 0x19, 0x11, 0x29, 0x14, 0x25, 0x01, 0x75, 0x01, 0x95, 0x04, 0x81, 0x02
	.byte 0x19, 0x01, 0x29, 0x10, 0x95, 0x10, 0x81, 0x02

	.section .mrec,"ax"
/* @0x1e1a1ea, replaces the 6-byte "if M (bit 30) is pressed, goto 0x1e1a3f2" (remap recording). */
/* Now always falls through; the 2 leftover bytes at 0x1e1a1ee are never executed. */
	goto MREC_NO

	.section .pcave,"ax"
/* @0x1e1a3f2: the now-dead M+paddle remap-record block (88 bytes) */
pd:	r1 = RAW
	r1 = [r1+0]
	r2 = uextra(r1, p:23, l:1)
	r0 <= insert(r2, p:5, l:1)
	r2 = uextra(r1, p:24, l:1)
	r0 <= insert(r2, p:2, l:1)
	h[sp+6] = r0
	goto BTN_RET

/* hat byte: r0 = hat (0-7, 15 = centred); r1 and r2 are free here */
hk:	r1 = RAW
	r1 = [r1+0]
	r2 = uextra(r1, p:25, l:1)
	r0 <= insert(r2, p:4, l:1)
	r2 = uextra(r1, p:26, l:1)
	r0 <= insert(r2, p:5, l:1)
/* button 19 (BTN_TRIGGER_HAPPY3, Steam Quick Access) = M held + Start (bit 11). M alone is not    */
/* reported: M is the navigation modifier (patches/homem2026), which also hides A/B/X/Y and Start */
/* from the report while M is held, so M+Start sends only button 19. (M + Y until 0.17.)          */
	r2 = uextra(r1, p:30, l:1)
	if (r2 == 0) goto hk_out
	r2 = uextra(r1, p:11, l:1)
	r0 <= insert(r2, p:6, l:1)
hk_out:	b[sp+5] = r0
	goto HAT_RET

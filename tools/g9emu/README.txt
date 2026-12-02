G9 2026 emulator harness (boot + input-path test)            NOT committed; GPL-3.0 (derived from fm1-emulator)

WHAT IT IS
  The fm1-emulator's pi32v2 interpreter (WSL ~/src/fm1-emulator/rust-emulator, AC79 / FM-1) runs G9 code
  unchanged: same CPU core. We fork it to WSL ~/src/g9-emu and lay a G9 (AC695X / br23) memory map over the
  FM-1 bus. The fm1 checkout itself is not modified.

  g9.rs       G9 memory: RAM 0..0x300000 (minus SFR windows), plaintext flash XIP at 0x1dfc000,
              25-bit address wrap (flash->RAM-code calls go via 0x2000000+x), core SFR 0x100000-0x11ffff and
              peripheral SFR 0x1e0000-0x1fffff as a read-back store, br23 MMU (virtual 0x200000.., 128-byte
              pages, SFR 0x100300 enable / 0x100304 table base, entry bit13 valid + 13-bit phys page),
              UART0 TX (0x1e200c) printed as "UART[...]: ..."
  g9boot.rs   driver (examples/g9boot): boots from the app entry 0x1e00120, mask-ROM stand-ins for the jump
              table 0x1127a8.. (memcpy/memmove/memset/memcmp/strcmp/strlen/strncmp), interrupts from the
              vector table 0x2bf00 (OS tick = vector 3, jiffies timer = vector 5, swi n = vector 60+n), FreeRTOS
              critical sections honoured through the priority mask SFR 0x10f1a8, stuck-loop detector, and the
              G9_INJECT harness that calls the glue 0x1e1d322 / key handler 0x1e1964a from the booted idle
              state and captures HID sends through 0x1e180c8.
  patch*.py   CPU fixes applied to the fork: pre-decrement register-list store/load (eb4x-eb7x), signed
              6-bit store-immediate offset (ea60-ea7f), thread-mode rti (vPortStartFirstTask), g9_irq/g9_wake.
  forces.txt  forced "done" bits for polled SFRs (UART TX, SPI, ADC, clock/power status).

USAGE (from PowerShell; everything runs in WSL)
  wsl.exe bash tools/g9emu/build.sh                      fork patches + cargo build (once)
  wsl.exe bash tools/g9emu/both.sh 40000000              boot stock 0.10 and 0.14 side by side, diff UART/IRQ
  wsl.exe bash tools/g9emu/cases.sh                      glue cases (cases.txt) on both images
  wsl.exe bash tools/g9emu/kcases.sh                     key-handler cases (kcases.txt) on both images
  Images come from firmware2026/: combined2026_plain.bin (stock) and ota_combo2026_plain.bin (0.14 build).

RESULTS (2026-12-01, results/)
  Boot: stock 0.10 and 0.14 both boot to the FreeRTOS idle task (setup_arch, board_init, app_main, audio,
    joystick deadzone/curve init, "otg busy" USB detection) with identical UART output (206 lines),
    identical IRQ/swi counts and step counts, no CPU exception. VM/cfg errors are expected (flash file system
    not modelled; the firmware falls back to defaults).
  Glue (mode 7 = 10-byte report 1), 0.14 vs stock, no faults:
    Home -> BTN13 at once (stock holds it back); Home+A / Home+Up keep BTN13
    M+Left/Down/Right -> 03 10 / 03 08 / 03 20 once, 03 00 on release; d-pad hidden while M held
    M+Up -> button 19 (hat byte 0x4f); M+Up+Left -> nothing (diagonals ignored); M alone -> nothing
    paddles 23/24/25/26 -> buttons 6/3/17/18; all four -> 0x3f / 0x24
    mode 11: M+Left -> 03 10 then 03 00; mode 4 (64-byte report): identical to stock
  Key handler: runs without faults and changes RAM identically in stock and 0.14 for every case, but its
    M-combo branches were not reached (they need more state than this harness sets), so .h1/.m2-.m8 are
    still verified only statically. .vol (0x1e19b38) executes in both runs.

M GATE (added 2026-12-01 after an external review; mcases.sh, results/mcases_*.txt)
  cases.sh sets only the RAW word 0x64b0; the key handler's pressed word 0x6000 stays 0, so the stock
  M gate (glue 0x1e1d364 sets b[0x5f20+636] while M is held; 0x1e1e110 then skips the report builder)
  never closed and the "M+Up -> button 19" result above was not meaningful for hardware. mcases.sh
  re-pokes 0x6000 = M before every call: 0.14 sends no gamepad report in any case (only nav consumer
  sends), 0.15 (.m9) sends all of them and M+Up as hat 0x4f. 0.15 boot: UART output identical to 0.14,
  no exceptions; plain cases.sh output identical to 0.14 (results/cases_015.txt, log_015.txt).
  .m10 (M + right stick hue) is verified statically only.

0.17 FACE-BUTTON LAYER (2026-12-02; mcases.sh now runs 0.14 / 0.15 / 0.17, 8 cases added to cases.txt)
  Image: firmware2026/ota_combo2026_017_plain.bin (g9fw2026.py decrypt of the 0.17 ota.bin). No faults.
  0.17: M+X / M+A / M+B -> 03 10 / 03 08 / 03 20 then 03 00, face byte 0 while M held; M+Y -> hat 0x4f
  (button 19 only); M+X+A -> nothing; M+Left / M+Up -> plain hat 06 / 00; mode 11 M+X -> 03 10, 03 00.
  0.15 on the same cases: face buttons pass through, M+Left still nav, M+Up button 19 (unchanged).

0.18 (2026-12-02; mcases.sh runs 0.14 / 0.15 / 0.17 / 0.18, 4 cases added)
  Image: firmware2026/ota_combo2026_018_plain.bin. No faults. M+X / M+A / M+B unchanged from 0.17.
  M+Y -> 03 40 (consumer 0x2A2) then 03 00, no button 19; M+Start -> hat 0x4f (button 19 only), Start
  bit hidden; Start alone -> Start reported. The report descriptor change (.rd1/.cdesc, 0x2A2) is not
  modelled here; checked with hidtools (report 1 = 10 bytes, report 3 = 2 bytes, 03 40 = 0x2A2).

NEGATIVE TESTS (mutants.sh; mutate.py + verdict.py, results/mutants/verdict.txt)
  13 deliberately broken copies of 0.14, each compared with the unbroken 0.14 baseline (boot log, idle RAM
  image, glue cases with an ABI check that r4-r14/sp survive the call). The baseline passes all 24 cases.
  Caught (10): undefined insn in main (boot fault), wrong call into the task-queue list init (idle RAM differs:
    9 bytes, list head left 0 so an insert wrote to 0x4), nav self-loop (glue never returns), undefined insn on
    the nav send path (fault only on M+Left), nav AC Back -> AC Home bit (03 08 sent), nav stack write over the
    saved r4 (ABI violation), nav exit 2 bytes late (fault), pd reading the wrong RAW word (paddles 1/2 gone),
    hk missing its return (fault, also changes the boot log), .vol jump 2 bytes late (boot fault).
  Not caught (3): pd returning 4 bytes late (skips a mask that is a no-op for these inputs: no behaviour
    change), key-handler M+Select branch (that branch is never reached here), report descriptor byte (no USB
    host model; descriptors are checked statically with hid-tools instead).

LIMITS
  No USB device model (enumeration is skipped by poking the connected/configured state), no flash VM, GPIO
  and ADC are stubs, ROM functions are stand-ins, timings are not cycle-accurate. Passing here is
  strong evidence the patched code runs and returns correctly; it is not proof the real chip behaves the same.

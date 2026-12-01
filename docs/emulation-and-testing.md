# Emulation & auto-testing feasibility (pi32v2 / JieLi AC695X)

Goal considered: an emulator-driven loop where patches are auto-tested **before** flashing (an agent
assembles a patch, runs it in an emulator, asserts behaviour, and only then flashes the device for final
verification). Verdict split by layer:

| Scope | Feasible? |
| :--- | :--- |
| Full-system "boot the whole firmware like a device" | **No** (not practically) |
| CPU / function-level execution of a specific code path | **Yes** — builds on the Ghidra setup already in use |

## Why full-system emulation is not practical

- **pi32v2 is a custom core.** It is JieLi's own 32-bit design (Blackfin-influenced), not ARM/MIPS/RISC-V.
  QEMU and Unicorn have **no pi32v2 target**, and adding one means writing a new CPU frontend, not
  configuring an existing one. No public pi32v2/JieLi emulator exists.
- **The SoC, not the CPU, is the wall.** The firmware calls **ROM/SDK routines at `0x0200xxxx` that are
  not in the image** (e.g. `call 0x2001830`, `0x2003302`, `0x020018be`), and depends on GPIO, USB, the
  SPI-flash controller (SFC), PLL/clocks, DAC/audio, the BT radio, and an RTOS. Booting to a "working
  controller" state would mean modelling all of that plus the missing ROM. No public JieLi SoC model
  exists.
- This is also exactly where whole-boot / uninitialised-memory / timing bugs live — the class that is
  hardest to reproduce off-device.

## Why function-level emulation works

- The only machine-readable semantics for pi32v2 are the **Ghidra SLEIGH spec** (`edco/ghidra-jieli`),
  which this project already runs under Ghidra 12.2. SLEIGH carries instruction **semantics**
  (`{ regA = imm32; }`, `{ goto jaddr; }`, …), not just disassembly.
- **Ghidra's p-code emulator** (`EmulatorHelper`, Java or Python/Jython headless) executes that p-code
  for any SLEIGH processor, pi32v2 included. (`pypcode` does the SLEIGH→p-code lift in Python; angr can
  symbolically execute p-code — but concrete emulation via `EmulatorHelper` is simpler and enough here.)
- So we can set registers + the specific RAM/SFR a code path reads, execute that path, and read back the
  result — no SoC model required.

## Proposed patch-test harness (not built yet)

A Ghidra-headless (or pypcode) harness that, per candidate patch:

1. Assemble the patch and build the image (`g9fw.py build`).
2. Load it into the p-code emulator; set the program counter to the hook.
3. Inject the **RAW button word** (RAM) with each test vector: the target combo, and representative
   non-combo states.
4. Stub the handful of ROM/SFR calls and the update-entry routine the path reaches.
5. Assert:
   - **non-combo** → the displaced original instruction still executes, the function returns cleanly,
     and no register/stack is clobbered;
   - **combo** → control reaches the update-entry with the right arguments.

This catches the patch-bug classes that cause boot-loops: a wrong displaced instruction, a bad branch
offset, a stack imbalance in the code cave, a clobbered register, a mis-encoded instruction.

## What it will and won't catch

- **Catches:** encoding / control-flow / stack / register errors in the patch itself — most of what makes
  a hand-written hook crash.
- **Does not catch:** whole-boot, interrupt/DMA, timing, peripheral-state and uninitialised/garbage-memory
  bugs — i.e. the "garbage not cleared → infinite boot" class. Those only surface on the real device, so
  **on-device verification stays mandatory**; the emulator is a pre-filter, not a replacement.

## Caveats for the p-code route

- **Unimplemented userops.** If an emulated path hits a custom p-code op (SIMD/MAC/Cordic, delayed jumps
  `j.f`/`call.f`, hardware `rep` loops), the emulator stops with "unimplemented userop" and that op must
  be stubbed. A simple combo hook (loads / compares / branches / calls) is unlikely to hit these; the
  update-entry path might, and would be stubbed anyway.
- **Delay slots** on pi32v2 need care in the emulation loop.
- Prior art to build on, not from scratch: `kursh/ghidraemu` is a generic native p-code emulation plugin
  that works for any Ghidra-supported processor.

## Recommended workflow

minimal, auditable hook → **emulate** (this harness) → **verify on device** with the USB-key recovery rig
ready (see `dfu-entry-analysis.md` → "Recovery reality"). The emulator removes most of the boot-loop risk
before the first flash; the device step remains the only check for the stateful/boot class.

---

Sources consulted: kagaimiq's JieLi CPU notes (pi32v2 = custom Blackfin-influenced core);
Ghidra Debugger p-code emulation docs and `EmulatorHelper`; `angr/pypcode`; `kursh/ghidraemu`.

## Hardware limit the emulator does not enforce

The app arms a PC-range guard early in startup (0x1e0756a → 0x1e164c0 writes 0x1e00120 / 0x1e365f4 to
SFRs 0x101070/0x101074, JieLi `pc_rang_limit`). On hardware, executing code at or above 0x1e365f4 (file
0x3a5f4, the .data load image and the tail) faults; the emulator treats those SFRs as plain storage. All
0.14 code is below the limit; any future code cave must be too.

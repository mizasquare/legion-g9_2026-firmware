#!/usr/bin/env python3
"""Minimal pi32v2 assembler for the patches in this repository (no Jieli toolchain needed).

It understands only the instruction forms the patches use, in the Jieli syntax of the .s files, and
the linker scripts' `.section ADDRESS` lines. Every encoding was worked out from bytes the Jieli
toolchain produced (the committed 2025 edits) and from the stock firmware, and `--check` proves it:

  python3 pi32asm.py ../patches/perled/perled.s ../patches/perled/perled.ld          # print edits
  python3 pi32asm.py ../patches/perled/perled.s ../patches/perled/perled.ld -o edits.txt
  python3 pi32asm.py --check     # assemble the 2025 sources in tests/ and compare with their edits

Branches get the shortest encoding that reaches (16, 32 or 48 bits), like the toolchain does.
"""
import argparse
import os
import re
import sys

XIP = 0x1DFC000          # file offset = address - XIP
REG = r"r(\d+)"


def sx(value, bits):
    return value - (1 << bits) if value & (1 << (bits - 1)) else value


def h(*halfwords):
    return b"".join(x.to_bytes(2, "little") for x in halfwords)


class AsmError(Exception):
    pass


def reg(text):
    m = re.fullmatch(REG, text.strip())
    if not m or int(m.group(1)) > 15:
        raise AsmError(f"bad register {text!r}")
    return int(m.group(1))


class Assembler:
    def __init__(self, ld_text):
        self.sections = {}                       # name -> address, in linker script order
        for m in re.finditer(r"^\s*(\.[a-z0-9_]+)\s+(0x[0-9a-fA-F]+)\s*:", ld_text, re.M):
            self.sections[m.group(1)] = int(m.group(2), 16)
        self.symbols = {}

    # ---- expressions -------------------------------------------------------------------------
    def value(self, text):
        text = text.strip()
        names = dict(self.symbols)
        try:
            return int(eval(text, {"__builtins__": {}}, names))
        except NameError as error:
            raise AsmError(f"unknown symbol in {text!r}: {error}")

    # ---- parsing -----------------------------------------------------------------------------
    def parse(self, source):
        source = re.sub(r"/\*.*?\*/", "", source, flags=re.S)
        items, section = [], None
        for line in source.splitlines():
            line = line.split("#", 1)[0].strip() if not line.strip().startswith(".") else line.strip()
            if not line:
                continue
            m = re.match(r"\.set\s+(\w+)\s*,\s*(.+)$", line)
            if m:
                self.symbols[m.group(1)] = self.value(m.group(2))
                continue
            m = re.match(r"\.section\s+(\.[a-z0-9_]+)", line)
            if m:
                section = m.group(1)
                if section not in self.sections:
                    raise AsmError(f"section {section} not in the linker script")
                continue
            while True:
                m = re.match(r"(\w+):\s*(.*)$", line)
                if not m:
                    break
                items.append((section, "label", m.group(1)))
                line = m.group(2).strip()
            if line:
                if section is None:
                    raise AsmError(f"instruction outside a section: {line}")
                items.append((section, "insn", line))
        return items

    # ---- encoding ----------------------------------------------------------------------------
    def encode(self, text, address, labels, size_hint=None):
        """Return the bytes of one instruction at `address`. `labels` maps names to addresses
        (possibly provisional in early relaxation passes)."""
        t = re.sub(r"\s+", " ", text.strip())

        def target(name):
            name = name.strip()
            if name in labels:
                return labels[name]
            return self.value(name)

        if t == "nop":
            return h(0x0000)
        if t.startswith(".byte "):
            return bytes(self.value(x) & 0xFF for x in t[6:].split(","))

        m = re.fullmatch(r"(goto|call) (\w+)", t)
        if m:
            offset = (target(m.group(2)) - (address + 4)) // 2
            if not -(1 << 21) <= offset < (1 << 21):
                raise AsmError(f"{t}: out of range")
            v = offset & 0x3FFFFF
            return bytes([(0xC0 if m.group(1) == "goto" else 0x80) | (v >> 16), 0xEA, v & 0xFF, (v >> 8) & 0xFF])

        m = re.fullmatch(r"if \(" + REG + r" (==|!=|<|>=|>) (.+?)\) goto (\w+)", t)
        if m:
            return self.cond_branch(int(m.group(1)), m.group(2), self.value(m.group(3)), target(m.group(4)),
                                    address, size_hint)

        m = re.fullmatch(REG + r" = b\[" + REG + r"\+" + REG + r"\]\(u\)", t)
        if m:
            d, base, index = map(int, m.groups())
            return h(0xEED8, d << 12 | index << 8 | base << 4)

        m = re.fullmatch(REG + r" = b\[" + REG + r"\+(.+?)\]\(u\)", t)
        if m:
            return self.byte_mem(False, int(m.group(1)), int(m.group(2)), self.value(m.group(3)))
        m = re.fullmatch(r"b\[" + REG + r"\+(.+?)\] = " + REG, t)
        if m:
            return self.byte_mem(True, int(m.group(3)), int(m.group(1)), self.value(m.group(2)))

        m = re.fullmatch(r"\[" + REG + r"\+0\] = " + REG, t)
        if m:
            base, s = int(m.group(1)), int(m.group(2))
            if base > 7 or s > 7:
                raise AsmError(t)
            return h(0x6000 | 0x80 | base << 4 | s)
        m = re.fullmatch(REG + r" = \[" + REG + r"\+0\]", t)
        if m:
            d, base = int(m.group(1)), int(m.group(2))
            if base > 7 or d > 7:
                raise AsmError(t)
            return h(0x6000 | base << 4 | d)

        m = re.fullmatch(REG + r" <= insert\(" + REG + r", p:(\d+), l:(\d+)\)", t)
        if m:
            d, s, p, l = map(int, m.groups())
            return h(0xE1A0 | d, s << 12 | p << 7 | l << 2)
        m = re.fullmatch(REG + r" = uextra\(" + REG + r", p:(\d+), l:(\d+)\)", t)
        if m:
            d, s, p, l = map(int, m.groups())
            return h(0xE1B0 | d, s << 12 | p << 7 | l << 2)

        m = re.fullmatch(REG + r" = " + REG + r" >> (.+)", t)
        if m:
            d, s, n = int(m.group(1)), int(m.group(2)), self.value(m.group(3))
            if d > 7 or s > 7 or not 0 < n < 32:
                raise AsmError(t)
            return h((0xA0 | n) << 8 | 0x80 | s << 4 | d)
        m = re.fullmatch(REG + r" = " + REG + r" \* (.+)", t)
        if m:
            d, s, n = int(m.group(1)), int(m.group(2)), self.value(m.group(3))
            if not 0 <= n < 0x1000:
                raise AsmError(t)
            return h(0xE1E0 | d, s << 12 | n)
        m = re.fullmatch(REG + r" = " + REG + r" \+ " + REG, t)
        if m:
            # only the form the toolchain produced for us
            if tuple(map(int, m.groups())) == (2, 2, 3):
                return h(0x1CAA)
            raise AsmError(f"{t}: register add form not known")
        m = re.fullmatch(REG + r" = " + REG + r" \+ (.+)", t)
        if m:
            d, s, n = int(m.group(1)), int(m.group(2)), self.value(m.group(3))
            if not 0 <= n < 0x800:
                raise AsmError(f"{t}: immediate out of range")
            return h(0xE100 | d, s << 12 | n)
        m = re.fullmatch(REG + r" \+= (.+)", t)
        if m:
            known = {(4, 0x1C): 0x9C4C, (5, 1): 0x815D}
            key = (int(m.group(1)), self.value(m.group(2)))
            if key in known:
                return h(known[key])
            raise AsmError(f"{t}: add-immediate form not known")
        m = re.fullmatch(REG + r" = " + REG, t)
        if m:
            return h(0x1600 | int(m.group(2)) << 4 | int(m.group(1)))
        m = re.fullmatch(REG + r" = (.+)", t)
        if m:
            d, n = int(m.group(1)), self.value(m.group(2))
            if 0 <= n < 32 and d < 16:
                return h((0x20 | n) << 8 | 0x40 | d)
            if 0 <= n < 0x10000:
                return h(0xE040 | d, n)
            raise AsmError(f"{t}: immediate out of range")
        stack = {"h[sp+6] = r0": h(0xE9D8, 0x0007), "b[sp+5] = r0": h(0xE9DE, 0x0005)}
        if t in stack:
            return stack[t]
        raise AsmError(f"unknown instruction: {text}")

    @staticmethod
    def byte_mem(store, r, base, offset):
        if r < 8 and base < 8 and 0 <= offset < 16:
            return h((0x40 | offset) << 8 | (0x80 if store else 0) | base << 4 | 0x8 | r)
        if not 0 <= offset < 256:
            raise AsmError("byte offset out of range")
        return h(0xEE52 if store else 0xEE50, r << 12 | (offset >> 4) << 8 | base << 4 | (offset & 0xF))

    @staticmethod
    def cond_branch(r, op, imm, dest, address, size_hint):
        sizes = [size_hint] if size_hint else [2, 4, 6]
        for size in sizes:
            offset = dest - (address + size)
            if offset % 2:
                raise AsmError("odd branch target")
            offset //= 2
            if size == 2 and imm == 0 and op in ("==", "!=") and 0 <= offset < 32 and r < 16:
                return h((0x40 | offset) << 8 | (0x80 if op == "!=" else 0) | r)
            if size == 4 and op in ("==", "!=", "<", ">=") and 0 <= imm < 1024 and -256 <= offset < 256 and r < 16:
                high = 0xF8 if op in ("==", "!=") else 0xF9
                flag = 0x80 if op in ("!=", "<") else 0
                return h(high << 8 | flag | ((imm >> 7) & 7) << 4 | r, (imm & 0x7F) << 9 | (offset & 0x1FF))
            if size == 6 and op in ("!=", "<", ">") and 0 <= imm < 0x1000 and -(1 << 15) <= offset < (1 << 15):
                cond = {"!=": 0x01, "<": 0x03, ">": 0x08}[op]
                return h(0xFF00 | cond, r << 12 | imm, offset & 0xFFFF)
        raise AsmError(f"no encoding for if (r{r} {op} {imm}) goto {dest:#x} at {address:#x}")

    # ---- layout with branch relaxation -------------------------------------------------------
    def assemble(self, source):
        items = self.parse(source)
        sizes = {}
        for _ in range(20):
            labels, cursor, placed = {}, dict(self.sections), []
            for index, (section, kind, text) in enumerate(items):
                if kind == "label":
                    labels[text] = cursor[section]
                else:
                    placed.append((index, section, cursor[section], text))
                    cursor[section] += sizes.get(index, 6 if text.startswith("if ") else 4)
            new_sizes = {}
            for index, section, address, text in placed:
                try:
                    new_sizes[index] = len(self.encode(text, address, labels))
                except AsmError:
                    new_sizes[index] = 6 if text.startswith("if ") else sizes.get(index, 4)
            if new_sizes == sizes:
                break
            sizes = new_sizes
        out = {name: bytearray() for name in self.sections}
        for index, section, address, text in placed:
            code = self.encode(text, address, labels, size_hint=None)
            if len(code) != sizes[index]:
                raise AsmError(f"relaxation did not settle at {text}")
            out[section] += code
        return out, labels


def edits_text(assembler, out):
    lines = []
    for name, address in assembler.sections.items():
        if out[name]:
            lines.append(f"{address - XIP:x}:{out[name].hex()}")
    return "\n".join(lines) + "\n"


def build(source_path, ld_path):
    assembler = Assembler(open(ld_path).read())
    out, labels = assembler.assemble(open(source_path).read())
    return assembler, out, labels


def check():
    """Assemble the 2025 patch sources kept in tests/ and compare with the toolchain's bytes."""
    here = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tests", "g9-2025")
    ok = True
    for name in ("perled", "paddles"):
        assembler, out, _ = build(os.path.join(here, f"{name}.s"), os.path.join(here, f"{name}.ld"))
        got = edits_text(assembler, out)
        want = open(os.path.join(here, f"{name}.edits.txt")).read()
        same = got == want
        ok &= same
        print(f"{name}: {'identical to the Jieli toolchain output' if same else 'DIFFERENT'}")
        if not same:
            print("  got: ", got, "\n  want:", want)
    return ok


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("source", nargs="?")
    parser.add_argument("ld", nargs="?")
    parser.add_argument("-o", "--out")
    parser.add_argument("--check", action="store_true", help="self-test against the 2025 toolchain output")
    parser.add_argument("--list", action="store_true", help="print labels and section usage")
    args = parser.parse_args()
    if args.check:
        sys.exit(0 if check() else 1)
    if not args.source or not args.ld:
        parser.error("source and linker script needed")
    assembler, out, labels = build(args.source, args.ld)
    text = edits_text(assembler, out)
    if args.list:
        for name, address in assembler.sections.items():
            print(f"  {name:8} {address:#x}..{address + len(out[name]):#x} ({len(out[name])} bytes)")
        for name, address in sorted(labels.items(), key=lambda x: x[1]):
            print(f"  {name:8} {address:#x}")
    if args.out:
        open(args.out, "w").write(text)
        print(f"wrote {args.out}")
    else:
        sys.stdout.write(text)


if __name__ == "__main__":
    main()

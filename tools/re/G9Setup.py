# Ghidra pre-script: memory map and entry point for a decrypted G9 ota.bin mapped at 0x1dfc000.
# The startup code copies a RAM image (data and code) from flash to address 0. It is mapped twice:
# at 0 as data, and at 0x2000000 as code, because the firmware calls RAM code through that alias
# (addresses wrap at 25 bits).
#@category G9
import struct, jarray
mem = currentProgram.getMemory()
sp = currentProgram.getAddressFactory().getDefaultAddressSpace()
def A(x): return sp.getAddress(x)
flash = None
for blk in mem.getBlocks():
    blk.setName("flash"); blk.setRead(True); blk.setWrite(False); blk.setExecute(True); flash = blk
def rd(addr, n):
    b = jarray.zeros(n, 'b'); mem.getBytes(A(addr), b)
    return ''.join(chr(x & 0xff) for x in b)
# startup: mov r1,#src (c1 ff imm32) @0x1e00188 ; mov r2,#len (c2 ff imm32) @0x1e0018e ; dest r4 = 0
assert rd(0x1e00188, 2) == "\xc1\xff" and rd(0x1e0018e, 2) == "\xc2\xff"
src = struct.unpack("<I", rd(0x1e0018a, 4))[0]
ln = struct.unpack("<I", rd(0x1e00190, 4))[0]
print("RAM image: flash %x len %x" % (src, ln))
raw = jarray.zeros(ln, 'b'); mem.getBytes(A(src), raw)
def add_init(name, start, data, x):
    b = mem.createInitializedBlock(name, A(start), len(data), 0, monitor, False)
    mem.setBytes(A(start), data)
    b.setRead(True); b.setWrite(True); b.setExecute(x)
def add(name, start, size):
    b = mem.createUninitializedBlock(name, A(start), size, False)
    b.setRead(True); b.setWrite(True); b.setExecute(False)
add_init("ram_init", 0x0, raw, False)
add("ram", ln, 0x30000 - ln)
add_init("ram_code", 0x2000000, raw, True)
add("coreperiph", 0x100000, 0x10000)
add("lsb", 0x1e0000, 0x10000)
add("hsb", 0x1f0000, 0x10000)
entry = A(0x1e00120)
disassemble(entry)
createFunction(entry, "entry")
currentProgram.getSymbolTable().addExternalEntryPoint(entry)

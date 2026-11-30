# Ghidra post-script: find the functions that are only reached through pointers, then export a listing,
# the decompiler output and a function list. Arguments: <out dir> <tag>.
# Functions are seeded from code pointers in the image and from push prologues, in passes, until no
# new one turns up.
#@category G9
import struct
from ghidra.app.decompiler import DecompInterface
from ghidra.util.task import ConsoleTaskMonitor
from ghidra.program.model.address import AddressSet
args = getScriptArgs()
outdir = args[0]; tag = args[1]
mem = currentProgram.getMemory()
listing = currentProgram.getListing()
fm = currentProgram.getFunctionManager()
sp = currentProgram.getAddressFactory().getDefaultAddressSpace()
def A(x): return sp.getAddress(x)
flash = mem.getBlock("flash")
base = flash.getStart().getOffset(); size = flash.getSize()
import jarray
buf = jarray.zeros(size, 'b')
flash.getBytes(flash.getStart(), buf)
data = ''.join(chr(b & 0xff) for b in buf)
# app.bin range from the app_area_head file table
app_off = 0x4000 + struct.unpack_from("<I", data, 0x4024)[0]
app_len = struct.unpack_from("<I", data, 0x4028)[0]
lo, hi = base + app_off, base + app_off + app_len
print("app.bin %x-%x" % (lo, hi))
def seed_pass():
    n = 0
    for off in range(app_off, app_off + app_len - 3, 4):
        v = struct.unpack_from("<I", data, off)[0]
        if lo <= v < hi and (v & 1) == 0:
            src = A(base + off)
            if listing.getInstructionContaining(src) is not None: continue
            t = A(v)
            if listing.getInstructionContaining(t) is not None:
                if fm.getFunctionAt(t) is None and listing.getInstructionAt(t) is not None and fm.getFunctionContaining(t) is None:
                    createFunction(t, None); n += 1
                continue
            if listing.getDefinedDataContaining(t) is not None: continue
            if disassemble(t):
                ins = listing.getInstructionAt(t)
                if ins is not None:
                    createFunction(t, None); n += 1
    return n
def prologue_pass():
    n = 0
    for off in range(app_off, app_off + app_len - 1, 2):
        w = ord(data[off]) | (ord(data[off+1]) << 8)
        if not (0x0460 <= w <= 0x047f or w == 0x0410): continue
        t = A(base + off)
        if listing.getInstructionContaining(t) is not None:
            continue
        if listing.getDefinedDataContaining(t) is not None: continue
        if disassemble(t) and listing.getInstructionAt(t) is not None:
            createFunction(t, None); n += 1
    return n
for i in range(8):
    n = seed_pass()
    m = prologue_pass()
    print("seed pass %d: %d pointer, %d prologue" % (i, n, m))
    analyzeAll(currentProgram)
    if n + m == 0: break
# listing
f = open("%s/%s.lst" % (outdir, tag), "w")
it = listing.getInstructions(True)
prev_fn = None
ninstr = 0
while it.hasNext():
    ins = it.next()
    a = ins.getAddress()
    fn = fm.getFunctionContaining(a)
    if fn is not None and fn.getEntryPoint() == a:
        f.write("\n; ---- %s ----\n" % fn.getName())
    bs = ''.join("%02x" % (b & 0xff) for b in ins.getBytes())
    refs = [r for r in ins.getReferencesFrom()]
    rs = ""
    if refs:
        rs = "  ; " + ", ".join("%s:%s" % (r.getReferenceType().getName(), r.getToAddress()) for r in refs)
    f.write("%s  %-12s %s%s\n" % (a, bs, ins.toString(), rs))
    ninstr += 1
f.close()
print("instructions: %d" % ninstr)
# decompile
di = DecompInterface(); di.openProgram(currentProgram)
mon = ConsoleTaskMonitor()
f = open("%s/%s.c" % (outdir, tag), "w")
g = open("%s/%s.funcs" % (outdir, tag), "w")
nf = 0; bad = 0
for fn in fm.getFunctions(True):
    body = fn.getBody()
    callers = sorted(set(str(c.getEntryPoint()) for c in fn.getCallingFunctions(mon)))
    callees = sorted(set(str(c.getEntryPoint()) for c in fn.getCalledFunctions(mon)))
    g.write("%s %d callers=%s callees=%s\n" % (fn.getEntryPoint(), body.getNumAddresses(), ",".join(callers), ",".join(callees)))
    res = di.decompileFunction(fn, 60, mon)
    f.write("\n// ==== %s @ %s size %d ====\n" % (fn.getName(), fn.getEntryPoint(), body.getNumAddresses()))
    if res is not None and res.decompileCompleted():
        f.write(res.getDecompiledFunction().getC())
    else:
        bad += 1
        f.write("// DECOMPILE FAILED: %s\n" % (res.getErrorMessage() if res is not None else "none"))
    nf += 1
f.close(); g.close()
print("functions: %d, failed decompiles: %d" % (nf, bad))

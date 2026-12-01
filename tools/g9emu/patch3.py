import sys, pathlib
root = pathlib.Path(sys.argv[1])
d = root / "src/decode.rs"
s = d.read_text()
if "G9 port: store immediate" not in s:
    old = """    if h & 0xffe0 == 0xea40 {
        return Wide::StoreImmediate;"""
    assert old in s
    s = s.replace(old, """    if h & 0xffc0 == 0xea40 {
        // G9 port: store immediate offset is a signed 6-bit word index (ea60..ea7f negative).
        return Wide::StoreImmediate;""", 1)
    d.write_text(s)
e = root / "src/extended.rs"
t = e.read_text()
old = "cpu.write(cpu.r[d].wrapping_add((h & 31) * 4), packed(x))?;"
if old in t:
    t = t.replace(old, "cpu.write(cpu.r[d].wrapping_add((signed(h & 63, 6) * 4) as u32), packed(x))?;", 1)
    e.write_text(t)
print("patch3 ok")

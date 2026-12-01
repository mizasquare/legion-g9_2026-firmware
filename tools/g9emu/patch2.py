import sys, pathlib
root = pathlib.Path(sys.argv[1])
d = root / "src/decode.rs"
s = d.read_text()
if "eb6X" not in s:
    s = s.replace("""    if h & 0xffe0 == 0xeb20 && x != 0 {""", """    if (h & 0xffe0 == 0xeb20 || h & 0xffe0 == 0xeb60) && x != 0 {
        // G9 port: [-rN] = {...} (eb6X) and [--rN] = {...} (eb7X) as well.""", 1)
    s = s.replace("""    if h & 0xffe0 == 0xeb00 && x != 0 {""", """    if (h & 0xffe0 == 0xeb00 || h & 0xffe0 == 0xeb40) && x != 0 {
        // G9 port: {...} = [-rN] (eb4X/eb5X) as well (eb6X noted above).""", 1)
    d.write_text(s)
e = root / "src/extended.rs"
t = e.read_text()
old_s = """                Wide::StoreRegisterList => {
                    let mut address = cpu.r[n];"""
new_s = """                Wide::StoreRegisterList => {
                    let mut address = cpu.r[n];
                    if h & 0x40 != 0 {
                        address = address.wrapping_sub(4 * (x as u32 & 0xffff).count_ones());
                        if h & 0x10 != 0 {
                            cpu.r[n] = address;
                        }
                    }
                    let pre = h & 0x40 != 0;"""
old_l = """                Wide::LoadRegisterList => {
                    let mut address = cpu.r[n];"""
new_l = """                Wide::LoadRegisterList => {
                    let mut address = cpu.r[n];
                    if h & 0x40 != 0 {
                        address = address.wrapping_sub(4 * (x as u32 & 0xffff).count_ones());
                        if h & 0x10 != 0 {
                            cpu.r[n] = address;
                        }
                    }
                    let pre = h & 0x40 != 0;"""
if "let pre = h & 0x40" not in t:
    assert old_s in t and old_l in t
    t = t.replace(old_s, new_s, 1).replace(old_l, new_l, 1)
    # writeback after the list only for the post-increment forms
    t = t.replace("""                    // [rN++] = {...} (EB3X): the base advances past the list.
                    if h & 0x10 != 0 {""", """                    // [rN++] = {...} (EB3X): the base advances past the list.
                    if h & 0x10 != 0 && !pre {""", 1)
    t = t.replace("""                    // {...} = [rN++] (EB1X), as the store.
                    if h & 0x10 != 0 {""", """                    // {...} = [rN++] (EB1X), as the store.
                    if h & 0x10 != 0 && !pre {""", 1)
    e.write_text(t)
print("patch2 ok")

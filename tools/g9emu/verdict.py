"""Compare mutant runs against the unbroken 0.14 baseline. usage: python -I verdict.py <dir> <mutants.tsv>"""
import os, sys

d, tsv = sys.argv[1], sys.argv[2]

def load(name):
    lines = open(os.path.join(d, name + ".txt"), errors="replace").read().splitlines()
    boot = [l for l in lines if l.startswith("UART")]
    pre = []
    for l in lines:
        if l.startswith("INJECT"):
            break
        pre.append(l)
    fault = [l for l in pre if l.startswith(("FAULT", "STUCK"))]
    cases, cur = {}, None
    for l in lines:
        if l.startswith("CASE"):
            cur = l.split()[1]
            # drop the per-site hit counts: a mutant may legitimately visit sites differently
            cases[cur] = [l.split(" | sites")[0]]
        elif cur and l.startswith("     "):
            cases[cur].append(l.strip())
    return boot, fault, any(l.startswith("INJECT") for l in lines), cases

bb, bf, binj, bc = load("baseline")
assert binj and not bf, "baseline did not boot cleanly"
print(f"{'mutant':18} {'expected':28} detected  how")
undetected = []
for row in open(tsv):
    name, va, chg, where, exp = row.rstrip("\n").split("\t")
    mb, mf, minj, mc = load(name)
    how = []
    if mf:
        how.append("boot: " + mf[0][:90])
    elif not minj:
        how.append("boot: never reached idle")
    elif mb != bb:
        i = next((k for k, (a, b) in enumerate(zip(mb, bb)) if a != b), min(len(mb), len(bb)))
        how.append(f"boot log differs at UART line {i}")
    # RAM at the idle point vs baseline (silent corruption that changes no output)
    rb, rm = os.path.join(d, "baseline.ram"), os.path.join(d, name + ".ram")
    if not how and os.path.exists(rb) and os.path.exists(rm):
        a, b = open(rb, "rb").read(), open(rm, "rb").read()
        diff = [k for k in range(min(len(a), len(b))) if a[k] != b[k]]
        if diff:
            how.append(f"idle RAM differs: {len(diff)} bytes, first at {diff[0]:#x}")
    for c, v in bc.items():
        m = mc.get(c)
        if m is None:
            if minj:
                how.append(f"case {c}: missing")
            break
        if m != v:
            detail = next((x for x in m if "FAULT" in x), None) or " / ".join(x for x in m[1:] if x not in v)[:80] or m[0][-60:]
            how.append(f"case {c}: {detail}")
            break
    det = "YES" if how else "no"
    if not how:
        undetected.append(name)
    print(f"{name:18} {exp:28} {det:9} {'; '.join(how)[:160]}")
print("\nundetected:", ", ".join(undetected) or "none")

import sys, pathlib
root = pathlib.Path(sys.argv[1])
c = root / "src/cpu.rs"
s = c.read_text()
if "pub fn g9_wake" not in s:
    old = """    pub fn halted(&self) -> bool {"""
    s = s.replace(old, """    /// G9 port: leave the idle (halted) state without an interrupt (harness-injected calls).
    pub fn g9_wake(&mut self) {
        self.idle = false;
        self.idle_wake_delay = 0;
    }

""" + old, 1)
    c.write_text(s)
print("patch6 ok")

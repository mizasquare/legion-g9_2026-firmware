import sys, pathlib
root = pathlib.Path(sys.argv[1])
c = root / "src/cpu.rs"
s = c.read_text()
marker = "// G9 port: thread-mode rti"
if marker not in s:
    old = """            First::Cli => {
                self.interrupts_enabled = false;"""
    assert old in s
    s = s.replace(old, """            First::Rti if self.bus.g9.is_some() => {
                // G9 port: thread-mode rti (FreeRTOS vPortStartFirstTask): jump to reti, keep the
                // task stack just restored into sp, enable interrupts.
                next = self.sr[0];
                self.interrupts_enabled = true;
                op = "rti_thread";
            }
""" + old, 1)
    c.write_text(s)
print("patch4 ok")

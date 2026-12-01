import sys, pathlib
root = pathlib.Path(sys.argv[1])
c = root / "src/cpu.rs"
s = c.read_text()
if "pub fn g9_irq" not in s:
    old = """    pub fn halted(&self) -> bool {"""
    assert old in s
    s = s.replace(old, """    /// G9 port: enter an interrupt handler like dispatch_interrupt (usp = sp, sp = ssp,
    /// reti = return_pc), for vectors the harness raises itself (swi, timer tick).
    pub fn g9_irq(&mut self, handler: u32, return_pc: u32, source: u32) {
        self.sr[12] = self.sr[14];
        self.sr[14] = self.sr[13];
        self.sr[0] = return_pc;
        self.pc = handler;
        self.sr[11] = (self.sr[11] & !0x077f04ff) | ((source & 0x7f) << 16);
        self.in_interrupt = true;
        self.interrupts_enabled = false;
        self.idle = false;
        self.irq_predicate = self.predicate_skip.take();
        self.irq_repeat = self.repeat.take();
        self.irq_entries += 1;
    }
    /// G9 port: whether a block (rep / predicated bundle) is in progress.
    pub fn g9_in_block(&self) -> bool {
        self.repeat.is_some() || self.predicate_skip.is_some()
    }

""" + old, 1)
    c.write_text(s)
print("patch5 ok")

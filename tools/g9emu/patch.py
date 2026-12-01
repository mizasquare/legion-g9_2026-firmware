import sys, re, pathlib
root = pathlib.Path(sys.argv[1])
bus = root / "src/bus.rs"
s = bus.read_text()
def rep(old, new, count=1):
    global s
    assert s.count(old) >= 1, old
    s = s.replace(old, new, count)
rep("pub struct Bus {\n    pub flash: Vec<u8>,", "pub struct Bus {\n    pub flash: Vec<u8>,\n    pub g9: Option<Box<crate::g9::G9Mem>>,")
rep("let mut bus = Self {\n            flash,", "let mut bus = Self {\n            flash,\n            g9: None,")
rep("pub(crate) fn read_fast(&self, address: u32, size: usize) -> Option<u32> {\n",
    "pub(crate) fn read_fast(&self, address: u32, size: usize) -> Option<u32> {\n        if self.g9.is_some() {\n            return None;\n        }\n")
rep("""    ) -> Result<u32, AccessFault> {
        Self::check(address, size, operation)?;
        let ram_offset""", """    ) -> Result<u32, AccessFault> {
        Self::check(address, size, operation)?;
        if let Some(g) = &self.g9 {
            return g.read(address, size).map_err(|r| Self::fault(address, size, operation, r));
        }
        let ram_offset""")
rep("pub(crate) fn write_fast(&mut self, address: u32, value: u32, size: usize) -> bool {\n",
    "pub(crate) fn write_fast(&mut self, address: u32, value: u32, size: usize) -> bool {\n        if self.g9.is_some() {\n            return false;\n        }\n")
rep("""    fn write_slow(&mut self, address: u32, value: u32, size: usize) -> Result<(), AccessFault> {
        Self::check(address, size, "write")?;
""", """    fn write_slow(&mut self, address: u32, value: u32, size: usize) -> Result<(), AccessFault> {
        Self::check(address, size, "write")?;
        if let Some(g) = self.g9.as_mut() {
            return g.write(address, value, size).map_err(|r| Self::fault(address, size, "write", r));
        }
""")
rep("pub(crate) fn irq_possible(&mut self) -> bool {\n", "pub(crate) fn irq_possible(&mut self) -> bool {\n        if self.g9.is_some() {\n            return false;\n        }\n")
bus.write_text(s)
lib = root / "src/lib.rs"
t = lib.read_text()
if "pub mod g9;" not in t:
    t = t.replace("pub mod gpio;", "pub mod g9;\npub mod gpio;")
lib.write_text(t)
print("patched")

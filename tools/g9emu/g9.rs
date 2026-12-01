// G9 2026 (JieLi AC695X) memory map, overlaid on the FM-1 bus.
// RAM: 0x0..0x1e0000 (generous; real SRAM is smaller), 0x800000..0x810000.
// Flash XIP: plaintext combined image at 0x1dfc000.
// SFR 0x1e0000..0x200000: sparse read-back store, every access logged.
use std::cell::RefCell;
use std::collections::{BTreeMap, HashMap};

pub const FLASH_BASE: u32 = 0x1dfc000;
pub const RAM_END: u32 = 0x300000; // minus the SFR windows (is_sfr); FreeRTOS heap sits at 0x20f000..
pub const RAM2: u32 = 0x800000;
pub const RAM2_LEN: u32 = 0x10000;

/// Core registers (0x100000..0x120000) and peripheral SFRs (0x1e0000..0x200000).
pub fn is_sfr(a: u32) -> bool {
    (0x100000..0x120000).contains(&a) || (0x1e0000..0x200000).contains(&a)
}

pub struct G9Mem {
    pub ram: Vec<u8>,
    pub ram2: Vec<u8>,
    pub flash: Vec<u8>,
    pub sfr: HashMap<u32, u32>,
    /// Forced SFR read values (address -> (and_mask, or_mask)) applied on top of the store.
    pub force: HashMap<u32, (u32, u32)>,
    pub sfr_reads: RefCell<BTreeMap<u32, u64>>,
    pub sfr_writes: BTreeMap<u32, u64>,
    pub flash_writes: u64,
    pub pc: std::cell::Cell<u32>,
    pub uart_line: Vec<u8>,
}

impl G9Mem {
    pub fn new(flash: Vec<u8>) -> Self {
        Self {
            ram: vec![0; RAM_END as usize],
            ram2: vec![0; RAM2_LEN as usize],
            flash,
            sfr: HashMap::new(),
            force: HashMap::new(),
            sfr_reads: RefCell::new(BTreeMap::new()),
            sfr_writes: BTreeMap::new(),
            flash_writes: 0,
            pc: Default::default(),
            uart_line: Vec::new(),
        }
    }
    /// br23 MMU: virtual 0x200000.. in 128-byte pages. SFR 0x100300 bit0 = enable,
    /// 0x100304 = table base (halfword entries: bits 0-12 physical page, bit 13 valid).
    fn translate(&self, a: u32) -> Result<u32, &'static str> {
        if !(0x200000..0x300000).contains(&a) {
            return Ok(a);
        }
        let ctrl = *self.sfr.get(&0x100300).unwrap_or(&0);
        if ctrl & 1 == 0 {
            return Ok(a);
        }
        let base = *self.sfr.get(&0x100304).unwrap_or(&0);
        let end = *self.sfr.get(&0x100308).unwrap_or(&0);
        let ea = base + 2 * ((a - 0x200000) >> 7);
        if ea + 1 > end || (ea as usize + 2) > self.ram.len() {
            return Err("G9: MMU virtual address beyond table");
        }
        let e = Self::le(&self.ram, ea as usize, 2);
        if e & 0x2000 == 0 {
            return Err("G9: MMU page not mapped");
        }
        Ok(((e & 0x1fff) << 7) | (a & 127))
    }
    fn le(bytes: &[u8], off: usize, size: usize) -> u32 {
        let mut v = 0u32;
        for i in 0..size {
            v |= (bytes[off + i] as u32) << (8 * i);
        }
        v
    }
    pub fn read(&self, a: u32, size: usize) -> Result<u32, &'static str> {
        // 25-bit address space: relative calls from flash into RAM code wrap past 0x2000000.
        let a = self.translate(a & 0x1ff_ffff)?;
        if a < RAM_END && !is_sfr(a) && (a as usize + size) <= self.ram.len() {
            return Ok(Self::le(&self.ram, a as usize, size));
        }
        if (RAM2..RAM2 + RAM2_LEN).contains(&a) {
            return Ok(Self::le(&self.ram2, (a - RAM2) as usize, size));
        }
        if a >= FLASH_BASE && ((a - FLASH_BASE) as usize + size) <= self.flash.len() {
            return Ok(Self::le(&self.flash, (a - FLASH_BASE) as usize, size));
        }
        if is_sfr(a) {
            let w = a & !3;
            let n = {
                let mut r = self.sfr_reads.borrow_mut();
                let e = r.entry(w).or_default();
                *e += 1;
                *e
            };
            self.pc.set(w);
            let mut v = *self.sfr.get(&w).unwrap_or(&0);
            if let Some((and, or)) = self.force.get(&w) {
                if *and == 0x7fff_ffff {
                    // toggle mode: `or` bits flip on every read
                    v = if n & 1 == 1 { v | or } else { v & !or };
                } else {
                    v = (v & and) | or;
                }
            }
            let sh = (a & 3) * 8;
            let mask = if size == 4 { u32::MAX } else { (1u32 << (size * 8)) - 1 };
            return Ok((v >> sh) & mask);
        }
        Err("G9: unmapped address")
    }
    pub fn write(&mut self, a: u32, value: u32, size: usize) -> Result<(), &'static str> {
        let bytes = value.to_le_bytes();
        let a = self.translate(a & 0x1ff_ffff)?;
        if a < RAM_END && !is_sfr(a) && (a as usize + size) <= self.ram.len() {
            self.ram[a as usize..a as usize + size].copy_from_slice(&bytes[..size]);
            return Ok(());
        }
        if (RAM2..RAM2 + RAM2_LEN).contains(&a) {
            let o = (a - RAM2) as usize;
            self.ram2[o..o + size].copy_from_slice(&bytes[..size]);
            return Ok(());
        }
        if a >= FLASH_BASE && ((a - FLASH_BASE) as usize) < self.flash.len() {
            self.flash_writes += 1;
            return Err("G9: write to XIP flash");
        }
        if is_sfr(a) {
            let w = a & !3;
            *self.sfr_writes.entry(w).or_default() += 1;
            if w == 0x1e200c || w == 0x1e210c || w == 0x1e220c {
                let c = value as u8;
                if c == b'\n' {
                    println!("UART[{:x}]: {}", w, String::from_utf8_lossy(&self.uart_line));
                    self.uart_line.clear();
                } else if c != b'\r' {
                    self.uart_line.push(c);
                }
            }
            let sh = (a & 3) * 8;
            let mask = if size == 4 { u32::MAX } else { ((1u32 << (size * 8)) - 1) << sh };
            let old = *self.sfr.get(&w).unwrap_or(&0);
            self.sfr.insert(w, (old & !mask) | ((value << sh) & mask));
            return Ok(());
        }
        Err("G9: unmapped address")
    }
}

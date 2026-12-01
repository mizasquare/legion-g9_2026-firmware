// Boot a decrypted G9 2026 combined image (based at 0x1dfc000) from the app entry.
// usage: g9boot IMAGE [STEPS] [force=ADDR:AND:OR ...]
use fm1_emu::bus::Bus;
use fm1_emu::cpu::Cpu;
use fm1_emu::g9::G9Mem;
use std::collections::HashMap;

const SENTINEL: u32 = 0x1e00002;
const GLUE: u32 = 0x1e1d322;
const RAW: u32 = 0x64b0;
const MODE: u32 = 0x4335;
const SEND: u32 = 0x1e180c8;

/// High-level stand-ins for the mask-ROM jump table (contents not available).
fn rom_hle(cpu: &mut Cpu, mpc: u32) {
            let (a0, a1, a2) = (cpu.r[0], cpu.r[1], cpu.r[2]);
            let rb = |c: &Cpu, a: u32| c.bus.read(a, 1).unwrap_or(0) as u8;
    let ret: u32 = match mpc {
                0x1127a8 | 0x1127ac | 0x1127bc => {
                    let tmp: Vec<u8> = (0..a2).map(|k| rb(cpu, a1.wrapping_add(k))).collect();
                    for (k, b) in tmp.iter().enumerate() {
                        if cpu.bus.write(a0.wrapping_add(k as u32), *b as u32, 1).is_err() {
                            println!("ROM memcpy write fault dst={:x} len={:x} from {:x}", a0, a2, cpu.sr[3]);
                            break;
                        }
                    }
                    a0
                }
                0x1127b4 => {
                    for k in 0..a2 {
                        if cpu.bus.write(a0.wrapping_add(k), a1 & 0xff, 1).is_err() {
                            println!("ROM memset write fault dst={:x} len={:x} from {:x}", a0, a2, cpu.sr[3]);
                            break;
                        }
                    }
                    a0
                }
                0x1127b0 | 0x1127c4 => {
                    let mut r = 0i32;
                    for k in 0..a2 {
                        let x = rb(cpu, a0.wrapping_add(k)) as i32;
                        let y = rb(cpu, a1.wrapping_add(k)) as i32;
                        if x != y {
                            r = x - y;
                            break;
                        }
                        if mpc == 0x1127c4 && x == 0 {
                            break;
                        }
                    }
                    r as u32
                }
                0x1127b8 => {
                    let mut r = 0i32;
                    for k in 0..4096u32 {
                        let x = rb(cpu, a0.wrapping_add(k)) as i32;
                        let y = rb(cpu, a1.wrapping_add(k)) as i32;
                        if x != y {
                            r = x - y;
                            break;
                        }
                        if x == 0 {
                            break;
                        }
                    }
                    r as u32
                }
                0x1127c0 => {
                    let mut n = 0;
                    while n < 4096 && rb(cpu, a0.wrapping_add(n)) != 0 {
                        n += 1;
                    }
                    n
                }
                _ => {
                    println!("ROM call {:x} (r0={:x} r1={:x} r2={:x}) from {:x} unknown, returning 0", mpc, a0, a1, a2, cpu.sr[3]);
                    if mpc == 0x1127f0 {
                        println!("  (0x1127f0 precedes the reset/power-off spin)");
                    }
                    0
                }
            };
    cpu.r[0] = ret;
    cpu.pc = cpu.sr[3];
}

fn hexbytes(cpu: &Cpu, a: u32, n: u32) -> String {
    (0..n).map(|k| format!("{:02x}", cpu.bus.read(a + k, 1).unwrap_or(0))).collect::<Vec<_>>().join(" ")
}

/// Call the glue once from the booted idle state (system stack, interrupts held off).
/// Returns the sends made through the HID send function and any fault.
fn call_glue(cpu: &mut Cpu, sites: &[u32], hits: &mut HashMap<u32, u64>) -> (Vec<String>, Option<String>) {
    let (r, sr, pc) = (cpu.r, cpu.sr, cpu.pc);
    let ie = cpu.interrupts_enabled;
    cpu.sr[14] = 0x4d50 - 16;
    cpu.sr[3] = SENTINEL;
    cpu.pc = std::env::var("G9_FN").ok().map_or(GLUE, |v| u32::from_str_radix(&v, 16).unwrap());
    cpu.interrupts_enabled = false;
    cpu.g9_wake();
    let mut sends = Vec::new();
    let mut fault = None;
    let mut n = 0u64;
    while cpu.pc != SENTINEL {
        let p = cpu.pc & 0x1ff_ffff;
        if sites.contains(&p) {
            *hits.entry(p).or_default() += 1;
        }
        if p == SEND {
            let (h, b, l) = (cpu.r[0], cpu.r[1], cpu.r[2]);
            sends.push(format!("send(h={:x}, len={}) = [{}]", h, l, hexbytes(cpu, b, l.min(16))));
            cpu.r[0] = l; // pretend the endpoint accepted it
            cpu.pc = cpu.sr[3];
            continue;
        }
        if (0x100000..0x1d0000).contains(&p) {
            rom_hle(cpu, p);
            continue;
        }
        if p == 0x1e1844a {
            // gpio_read(pin): every GPIO key released (high); real keys come from the RAW words
            cpu.r[0] = 1;
            cpu.pc = cpu.sr[3];
            continue;
        }
        let before = cpu.pc;
        if std::env::var("G9_GLUEPCS").is_ok() && (0x1e1d322..0x1e1e300).contains(&(before & 0x1ff_ffff)) {
            print!("{:x} ", before);
        }
        match cpu.step() {
            Err(f) => {
                fault = Some(format!("{f}"));
                break;
            }
            Ok(op) => {
                if op.contains("call") && std::env::var("G9_GLUECALLS").is_ok() {
                    println!("       call {:x} -> {:x} r0={:x} r1={:x} r2={:x} r3={:x}", before, cpu.pc, cpu.r[0], cpu.r[1], cpu.r[2], cpu.r[3]);
                }
            }
        }
        n += 1;
        if n > 2_000_000 {
            fault = Some(format!("glue did not return within 2M steps (pc={:x})", cpu.pc));
            break;
        }
    }
    // ABI check: the called function must hand back r4-r14 and sp unchanged (callee-saved).
    if fault.is_none() {
        let bad: Vec<String> = (4..=14)
            .filter(|&k| cpu.r[k] != r[k])
            .map(|k| format!("r{k} {:x}->{:x}", r[k], cpu.r[k]))
            .chain((cpu.sr[14] != 0x4d50 - 16).then(|| format!("sp {:x}->{:x}", 0x4d50 - 16, cpu.sr[14])))
            .collect();
        if !bad.is_empty() {
            fault = Some(format!("ABI violation: {}", bad.join(", ")));
        }
    }
    cpu.r = r;
    cpu.sr = sr;
    cpu.pc = pc;
    cpu.interrupts_enabled = ie;
    (sends, fault)
}

/// Cases from G9_CASES: lines "name mode raw_hex calls" (raw = 32-bit RAW button word).
fn run_cases(cpu: &mut Cpu) {
    let path = std::env::var("G9_CASES").expect("G9_CASES");
    let sites: Vec<u32> = std::env::var("G9_COUNT")
        .map(|v| v.split(',').map(|x| u32::from_str_radix(x, 16).unwrap()).collect())
        .unwrap_or_default();
    println!("INJECT: booted idle state reached, running glue cases");
    for line in std::fs::read_to_string(path).unwrap().lines() {
        let f: Vec<&str> = line.split_whitespace().collect();
        if f.is_empty() || f[0].starts_with('#') {
            continue;
        }
        let mode = u32::from_str_radix(f[1], 10).unwrap();
        // RAW sequence: "hex" or "hex*N,hex*N,..." (one glue/handler call per step)
        let default_calls: u32 = f.get(3).map_or(1, |x| x.parse().unwrap());
        let seq: Vec<u32> = f[2]
            .split(',')
            .flat_map(|item| {
                let (h, n) = item.split_once('*').map_or((item, default_calls), |(h, n)| (h, n.parse().unwrap()));
                std::iter::repeat(u32::from_str_radix(h, 16).unwrap()).take(n as usize)
            })
            .collect();
        let raw = seq[0];
        let calls = seq.len() as u32;
        cpu.bus.write(MODE, mode, 1).unwrap();
        // extra pokes "addr=val" (hex; byte) or "addr=val:4" (word) from the case line and
        // G9_POKES, re-applied before every call
        let pokes = std::env::var("G9_POKES").unwrap_or_default();
        let plist: Vec<String> = f.iter().skip(4).map(|x| x.to_string())
            .chain(pokes.split(',').filter(|x| !x.is_empty()).map(|x| x.to_string())).collect();
        let mut hits = HashMap::new();
        let mut all = Vec::new();
        let mut fault = None;
        // RAM snapshot of the globals (outside the system stack) to report what the case changed
        let snap: Vec<u8> = (0x4d50u32..0x9000).map(|a| cpu.bus.read(a, 1).unwrap_or(0) as u8).collect();
        // "addr:inc" (hex addr, decimal increment per call)
        let jif = std::env::var("G9_JIFFIES").ok().map(|v| {
            let (a, n) = v.split_once(':').unwrap_or((&v, "10"));
            (u32::from_str_radix(a, 16).unwrap(), n.parse::<u32>().unwrap())
        });
        for k in 0..calls {
            cpu.bus.write(RAW, seq[k as usize], 4).unwrap();
            if let Ok(extra) = std::env::var("G9_RAW2") {
                // the key handler's own copy of the button word
                cpu.bus.write(u32::from_str_radix(&extra, 16).unwrap(), seq[k as usize], 4).unwrap();
            }
            if let Some((j, inc)) = jif {
                // advance the firmware's clock between calls (key-handler timing)
                let t = cpu.bus.read(j, 4).unwrap_or(0);
                cpu.bus.write(j, t.wrapping_add(inc), 4).unwrap();
            }
            for p in &plist {
                if let Some((a, v)) = p.split_once('=') {
                    let (v, w) = v.split_once(':').map_or((v, 1), |(v, w)| (v, w.parse().unwrap()));
                    cpu.bus.write(u32::from_str_radix(a, 16).unwrap(), u32::from_str_radix(v, 16).unwrap(), w).unwrap();
                }
            }
            let (s, f) = call_glue(cpu, &sites, &mut hits);
            all.extend(s);
            if f.is_some() {
                fault = f;
                break;
            }
        }
        let mut hv: Vec<_> = hits.iter().map(|(a, n)| format!("{:x}x{}", a, n)).collect();
        hv.sort();
        println!("CASE {:<14} mode={} raw={:08x} calls={} -> {} | sites {}", f[0], mode, raw, calls,
            if let Some(x) = &fault { format!("FAULT {x}") } else { format!("{} sends", all.len()) },
            hv.join(" "));
        for s in all {
            println!("     {s}");
        }
        if std::env::var("G9_RAMDIFF").is_ok() {
            let skip = [0x64b0u32..0x64b4, 0x4335..0x4336];
            let changed: Vec<String> = (0x4d50u32..0x9000)
                .filter(|a| !skip.iter().any(|r| r.contains(a)))
                .filter_map(|a| {
                    let old = snap[(a - 0x4d50) as usize];
                    let new = cpu.bus.read(a, 1).unwrap_or(0) as u8;
                    (old != new).then(|| format!("{:x}:{:02x}>{:02x}", a, old, new))
                })
                .collect();
            println!("     ram changes: {}", changed.join(" "));
        }
        // release everything between cases
        cpu.bus.write(RAW, 0, 4).unwrap();
        let _ = call_glue(cpu, &sites, &mut HashMap::new());
    }
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let img = std::fs::read(&args[1]).expect("image");
    let limit: u64 = args.get(2).map(|s| s.parse().unwrap()).unwrap_or(20_000_000);
    let mut g = G9Mem::new(img);
    for a in args.iter().skip(3) {
        if let Some(f) = a.strip_prefix("force=") {
            let p: Vec<u32> = f.split(':').map(|x| u32::from_str_radix(x.trim_start_matches("0x"), 16).unwrap()).collect();
            g.force.insert(p[0], (p[1], p[2]));
        }
    }
    let mut bus = Bus::new(vec![0; 4]).unwrap();
    bus.g9 = Some(Box::new(g));
    let mut cpu = Cpu::new(bus, 0x1e00120);
    cpu.spin_skip = false;
    cpu.sr[13] = 0x4d50;
    cpu.sr[14] = 0x4d50;
    let mut ring = [0u32; 48];
    let mut calls: HashMap<u32, u64> = HashMap::new();
    let mut hist: HashMap<u32, u64> = HashMap::new();
    let mut last_report = 0u64;
    let mut prev_pc = cpu.pc;
    let mut i = 0u64;
    let mut rom_calls: HashMap<u32, u64> = HashMap::new();
    let tick: u64 = std::env::var("G9_TICK").ok().and_then(|v| v.parse().ok()).unwrap_or(100_000);
    let mut next_tick = tick;
    let mut swis = 0u64;
    let mut ticks = 0u64;
    let mut pending_tick = false;
    let mut pending_soft: Option<u32> = None;
    let mut next_os_tick = tick / 2;
    let mut pending_os_tick = false;
    let mut os_ticks = 0u64;
    let mut sched_started = false;
    let watch: Vec<u32> = std::env::var("G9_WATCH")
        .map(|v| v.split(',').map(|x| u32::from_str_radix(x, 16).unwrap()).collect())
        .unwrap_or_default();
    let mut count: std::collections::BTreeMap<u32, u64> = std::env::var("G9_COUNT")
        .map(|v| v.split(',').map(|x| (u32::from_str_radix(x, 16).unwrap(), 0u64)).collect())
        .unwrap_or_default();
    let mut first_hit: HashMap<u32, u64> = HashMap::new();
    let inject_at: Option<u64> = std::env::var("G9_INJECT").ok().and_then(|v| v.parse().ok());
    while i < limit {
        let pc = cpu.pc;
        let mpc = pc & 0x1ff_ffff;
        if inject_at.map_or(false, |s| i >= s) && mpc == 0x365a && !cpu.in_interrupt() {
            if let Ok(path) = std::env::var("G9_RAMDUMP") {
                // RAM image at the booted idle point, for comparing against the baseline
                let g = cpu.bus.g9.as_ref().unwrap();
                std::fs::write(path, &g.ram[..0x50000]).unwrap();
            }
            run_cases(&mut cpu);
            break;
        }
        if let Some(c) = count.get_mut(&mpc) {
            if *c == 0 {
                first_hit.insert(mpc, i);
            }
            *c += 1;
        }
        if watch.contains(&mpc) {
            println!("WATCH {i} pc={:x} r={:x?} sp={:x} rets={:x}", pc, cpu.r, cpu.sr[14], cpu.sr[3]);
            let sp = cpu.sr[14];
            let st: Vec<String> = (0..40u32)
                .map(|k| cpu.bus.read(sp + 4 * k, 4).unwrap_or(0))
                .filter(|v| (0x1e00000..0x1e40000).contains(&(v & 0x1ffffff)) || (v & 0x1ffffff) < 0x4540 && *v > 0x100)
                .map(|v| format!("{:x}", v))
                .collect();
            println!("   stack code-like words: {}", st.join(" "));
            let tcb = cpu.bus.read(0x3ce8, 4).unwrap_or(0);
            let bytes: String = (0..120u32)
                .map(|k| cpu.bus.read(tcb + k, 1).unwrap_or(0) as u8)
                .map(|b| if (0x20..0x7f).contains(&b) { b as char } else { '.' })
                .collect();
            println!("   current TCB {:x}: {}", tcb, bytes);
            let mut e = cpu.bus.read(0x8944, 4).unwrap_or(0);
            let mut n = 0;
            print!("   taskq list:");
            while e != 0x8944 && e != 0 && n < 20 {
                print!(" [{:x} h={:x}]", e, cpu.bus.read(e + 8, 4).unwrap_or(0));
                e = cpu.bus.read(e, 4).unwrap_or(0);
                n += 1;
            }
            println!();
        }
        if i >= next_tick {
            next_tick += tick;
            pending_tick = true;
        }
        if i >= next_os_tick {
            next_os_tick += tick;
            pending_os_tick = true;
        }
        // Critical sections raise the interrupt priority mask (SFR 0x10f1a8) instead of cli.
        let ipmask = cpu.bus.g9.as_ref().unwrap().sfr.get(&0x10f1a8).copied().unwrap_or(0);
        let deliverable = cpu.interrupts_enabled && !cpu.in_interrupt() && !cpu.g9_in_block() && ipmask == 0;
        if pending_os_tick && deliverable && sched_started {
            let h = cpu.bus.read(0x2bf00 + 3 * 4, 4).unwrap_or(0);
            if h != 0 {
                pending_os_tick = false;
                os_ticks += 1;
                cpu.g9_irq(h, pc, 3);
                continue;
            }
        }
        if pending_tick && deliverable {
            let h = cpu.bus.read(0x2bf00 + 5 * 4, 4).unwrap_or(0);
            if h != 0 {
                pending_tick = false;
                ticks += 1;
                cpu.g9_irq(h, pc, 5);
                continue;
            }
        }
        if let Some(v) = pending_soft {
            if deliverable {
                pending_soft = None;
                let h = cpu.bus.read(0x2bf00 + v * 4, 4).unwrap_or(0);
                cpu.g9_irq(h, pc, v);
                continue;
            }
        }
        let insn = cpu.bus.read(pc & !1, 2).unwrap_or(0);
        if (0x00a0..=0x00a3).contains(&insn) {
            let v = 60 + (insn & 3);
            let h = cpu.bus.read(0x2bf00 + v * 4, 4).unwrap_or(0);
            swis += 1;
            if std::env::var("G9_SWILOG").is_ok() {
                println!("SWI {i} pc={:x} ie={} inirq={} rets={:x}", pc, cpu.interrupts_enabled, cpu.in_interrupt(), cpu.sr[3]);
            }
            if h == 0 {
                println!("swi {} at {:x} with no handler", insn & 3, pc);
                break;
            }
            if !deliverable {
                // taken once the running handler returns / interrupts are re-enabled
                pending_soft = Some(v);
                cpu.pc = pc + 2;
            } else {
                cpu.g9_irq(h, pc + 2, v);
            }
            i += 1;
            continue;
        }
        if (0x100000..0x1d0000).contains(&mpc) {
            // High-level stand-ins for the mask-ROM jump table (contents not available).
            *rom_calls.entry(mpc).or_default() += 1;
            rom_hle(&mut cpu, mpc);
            i += 1;
            continue;
        }
        ring[(i % 48) as usize] = pc;
        let r = cpu.step();
        match r {
            Err(f) => {
                println!("FAULT after {i} steps: {f}");
                for k in 0..48u64 {
                    let idx = ((i + 1 + k) % 48) as usize;
                    print!("{:x} ", ring[idx]);
                }
                println!();
                break;
            }
            Ok(op) => {
                if op == "rti_thread" {
                    sched_started = true;
                }
                if op.contains("call") {
                    let e = calls.entry(cpu.pc).or_default();
                    if *e == 0 && std::env::var("G9_CALLS").is_ok() {
                        println!("call {:x} -> {:x} [{}] step {}", pc, cpu.pc, op, i);
                    }
                    *e += 1;
                }
                if std::env::var("G9_TRACE_FROM").ok().and_then(|v| v.parse::<u64>().ok()).map_or(false, |s| i >= s) {
                    println!("{i} {:x} {op} r={:x?} sp={:x}", pc, cpu.r, cpu.sr[14]);
                }
            }
        }
        if i % 97 == 0 {
            *hist.entry(pc).or_default() += 1;
        }
        prev_pc = pc;
        i += 1;
        if i - last_report >= limit / 10 {
            last_report = i;
            let mut h: Vec<_> = hist.iter().collect();
            h.sort_by(|a, b| b.1.cmp(a.1));
            print!("[{i}] pc={:x} hot:", cpu.pc);
            for (p, n) in h.iter().take(8) {
                print!(" {:x}({})", p, n);
            }
            println!();
            let stuck = hist.len() <= 6 && limit >= 10_000_000;
            hist.clear();
            if stuck {
                let g = cpu.bus.g9.as_ref().unwrap();
                let w = g.pc.get();
                println!("STUCK at pc={:x}; last SFR read {:x} = {:x}", cpu.pc, w, g.sfr.get(&w).unwrap_or(&0));
                break;
            }
        }
    }
    let _ = prev_pc;
    println!("ROM calls: {:x?}", rom_calls);
    println!("swi entries {swis}, timer ticks delivered {ticks}, os ticks {os_ticks}");
    for (a, n) in &count {
        println!("COUNT {:x} = {} (first at step {})", a, n, first_hit.get(a).map_or("-".to_string(), |s| s.to_string()));
    }
    print!("vector table 0x2bf00:");
    for k in 0..64u32 {
        let v = cpu.bus.read(0x2bf00 + 4 * k, 4).unwrap_or(0);
        if v != 0 {
            print!(" [{k}]={v:x}");
        }
    }
    println!();
    let g = cpu.bus.g9.as_ref().unwrap();
    let mut c: Vec<_> = calls.iter().collect();
    c.sort_by(|a, b| b.1.cmp(a.1));
    println!("distinct call targets: {}", c.len());
    let mut tg: Vec<_> = calls.keys().copied().collect();
    tg.sort();
    println!("call targets: {}", tg.iter().map(|x| format!("{:x}", x)).collect::<Vec<_>>().join(" "));
    let reads = g.sfr_reads.borrow();
    let mut rv: Vec<_> = reads.iter().collect();
    rv.sort_by(|a, b| b.1.cmp(a.1));
    print!("top SFR reads:");
    for (a, n) in rv.iter().take(25) {
        print!(" {:x}={}({:x})", a, n, g.sfr.get(a).unwrap_or(&0));
    }
    println!();
    println!("SFR writes: {} distinct, flash writes {}", g.sfr_writes.len(), g.flash_writes);
    println!("final pc={:x} sp={:x} steps={} irq_entries={} exceptions={}", cpu.pc, cpu.sr[14], cpu.steps, cpu.irq_entries, cpu.exception_entries);
}

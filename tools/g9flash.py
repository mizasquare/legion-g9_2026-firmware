"""PC flasher for the Legion G9 2026 controller (JieLi AC695X user_boot USB-HID update).

Protocol recovered from the Legion "Ultra Controller" app 2.0.51 (com.xj.ota.set.zhiwan.JieLiUsbOTA,
com.jieli.bootloader.hid.HidClient, libJieLiUsbOta.so) and cross-checked against the G9 2026 bootloader
disassembly (see docs/pc-flasher-notes.md).

  Stage 1  normal mode 3537:1136, vendor HID interface (usage page 0xff7a; IF1, or IF4 when a headset
           is plugged in): send 03 01 -> controller reboots into the bootloader, 3537:2003 "..._DFU".
           Works only in the Legion-HID USB modes (7 / 11), as with the stock app.
  Stage 2  DFU mode 3537:2003, HID usage page 0xff00, 64-byte reports:
           C0 device init "app_dir_head" -> zone info; C4 CRC list; C2 erase; C3 write; CA reboot.

Safety rules enforced here (stricter than the APK):
  - the file must carry the stock 2026 loader zone and the stock encrypted app header (rejects
    decrypted working files and 2025 images); unknown builds need --unknown-image
  - the zone from C0 must be the expected one (file 0x4000 -> flash offset 0x1000, block 0x1000 or
    0x100, length covering the image) or the run stops before erasing; --accept-zone overrides
  - block 0 (app directory + entry code) is erased first and written last, and within block 0 the
    chunk holding the app_area_head header goes out LAST, so a cut at any point leaves either the old
    app or an invalid header (loader stays in DFU) - never a valid header over missing code
  - an abort before anything is erased sends CA so the pad goes back to its old app

usage (Python with hidapi; run with -I):
  g9flash.py selftest                      encode/decode + flashes and power cuts against a simulated loader
  g9flash.py dryrun  FW [--current OLD]    same simulation for FW (zip or ota.bin); OLD = what the
                                           simulated device holds (default: stock 0.10 if given, else erased)
  g9flash.py probe                         list G9 HID interfaces (read-only, sends nothing)
  g9flash.py switch  --yes                 stage 1 only: put a running controller into DFU mode
  g9flash.py flash   FW [--switch] [--yes] stage 2 (optionally stage 1 first); asks before erasing
  g9flash.py reboot                        DFU only: send CA (leave DFU without flashing)
"""
import argparse, hashlib, struct, sys, time, zipfile

VID = 0x3537
PID_APP, PID_DFU = 0x1136, 0x2003
UP_APP, UP_DFU = 0xff7a, 0xff00          # HID usage pages of the vendor / bootloader interfaces
KEY = bytes.fromhex('4e61bc00')        # 0x00BC614E (= 12345678), XOR over cmd..data
CMD_INIT, CMD_ERASE, CMD_WRITE, CMD_CRC, CMD_REBOOT = 0xC0, 0xC2, 0xC3, 0xC4, 0xCA
SWITCH_TO_DFU = bytes([0x03, 0x01])
WRITE_CHUNK = 0x29                     # 41 data bytes per write packet (app value)
OTA_SIZE = 0x3f000
APP_ZONE = 0x4000                      # file offset of the app directory (= update zone start)
# Expected C0 reply (loader disassembly: base = app_dir_head entry addr, eoffset = 0x1000 code base).
EXPECTED_UPGRADE_ADDR, EXPECTED_EOFFSET, EXPECTED_ALIGNS = 0x4000, 0x1000, (0x1000, 0x100)
# The stock 2026 loader zone (file 0x0-0x4000), identical in every image we build.
LOADER_SHA256 = '215df937f172ce2305e57811779bb13bfc17f9ed0c2a98127dfb1aa3f41a29f3'
# The encrypted app_area_head header at file 0x4000 (our patches never touch block 0x4000-0x5000).
APP_HEAD = bytes.fromhex('bf0e969a2307cd7a27213c5f3da29a174f2cc80ec317aff577198784ae94d7af')
KNOWN_IMAGES = {
    '3b3f0b6ebd3a54af29b8454487606046439f157430dc3fd9da4e8d188651957d': 'official 0.10 (stock)',
    'ddc96d641bcd66fa5815cec88c7ed3416375bbe49ac6ce9f1882561a1bb00e91': '0.14 (paddles2026 + homem2026, superseded)',
    'e071ab9cc8a5095252693fa5949b868838606627de5d5e1a5f6ce2ca6b64d652': '0.15 (paddles2026 + homem2026 incl. m9/m10, M + d-pad)',
    '7a3527f8a2fa7dd3cf67f27c4ee4483e55ce92527d53c9e745593890016e93fd': '0.17 (paddles2026 + homem2026, M + X/A/B/Y)',
    '490e71bdb29e52b224cce9768774c7ffc3d40cf51daaaa4910f48aaad57b58be':
        '0.18 (paddles2026 + homem2026, M + Y notification shade, M + Start button 19)',
}


def crc16(data, crc=0):
    """CRC-16/XMODEM (poly 0x1021, init 0), as JL_Bootloader::crc16."""
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xffff if crc & 0x8000 else (crc << 1) & 0xffff
    return crc


def xor_key(buf, start, count):
    for i in range(count):
        buf[start + i] ^= KEY[i & 3]


def make_command(cmd, payload=b''):
    """64-byte packet: AA 55 | len(LE16)=payload+2 | cmd | 0 | payload | crc16(LE) | zero pad."""
    n = len(payload) + 2
    if 6 + len(payload) + 2 > 64:
        raise ValueError('payload too long')
    buf = bytearray(64)
    buf[0:2] = b'\xaa\x55'
    buf[2:4] = struct.pack('<H', n)
    buf[4] = cmd
    buf[5] = 0
    buf[6:6 + len(payload)] = payload
    xor_key(buf, 4, n)
    c = crc16(buf[:4 + n])
    buf[4 + n:4 + n + 2] = struct.pack('<H', c)
    return bytes(buf)


def parse_reply(raw):
    """Decrypt bytes 4..63 (as JL_Bootloader::readData) -> (cmd, status, payload58, crc_ok).

    The payload is always the 58 bytes after cmd/status, like the APK (which copies fixed sizes and
    ignores LEN); callers slice what they need."""
    if raw is None or len(raw) < 64:
        raise IOError(f'short reply ({0 if raw is None else len(raw)} bytes)')
    buf = bytearray(raw[:64])
    crc_ok = None
    n = struct.unpack_from('<H', buf, 2)[0]
    if 2 <= n <= 58:
        crc_ok = crc16(buf[:4 + n]) == struct.unpack_from('<H', buf, 4 + n)[0]
    xor_key(buf, 4, 60)
    if buf[0:2] != b'\xaa\x55':
        raise IOError(f'bad reply header {buf[:6].hex()}')
    return buf[4], buf[5], bytes(buf[6:64]), crc_ok


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def load_firmware(path, allow_unknown=False):
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as z:
            data = z.read('ota.bin')
    else:
        data = open(path, 'rb').read()
    if len(data) != OTA_SIZE or data[4:8] != b'XJG9' or data[0x10:0x1c] != b'AC695X_TRANS':
        raise SystemExit(f'{path}: not a G9 2026 ota.bin (size {len(data):#x}, header {data[:0x1c]!r})')
    if sha256(data[:APP_ZONE]) != LOADER_SHA256:
        raise SystemExit(f'{path}: loader zone (0x0-0x4000) is not the stock 2026 one '
                         '(a decrypted working file?) - refusing')
    if data[APP_ZONE:APP_ZONE + 32] != APP_HEAD:
        raise SystemExit(f'{path}: app header at 0x4000 is not the stock encrypted one '
                         '(decrypted app zone, or a patch touching the app directory) - refusing')
    label = KNOWN_IMAGES.get(sha256(data))
    if label is None and not allow_unknown:
        raise SystemExit(f'{path}: unknown image sha256 {sha256(data)}; pass --unknown-image if you built it')
    return data, label or f'unknown build {sha256(data)[:16]}'


class Bootloader:
    """Host side of the user_boot protocol over a transport with xfer(packet64) -> reply64|None."""

    def __init__(self, transport, log=print):
        self.t, self.log = transport, log

    def cmd(self, cmd, payload=b'', want_reply=True):
        raw = self.t.xfer(make_command(cmd, payload), want_reply)
        if not want_reply:
            return None
        rcmd, status, data, crc_ok = parse_reply(raw)
        if rcmd != cmd:
            raise IOError(f'reply to {cmd:#x} has cmd {rcmd:#x}')
        if crc_ok is False:
            self.log(f'warning: reply CRC mismatch on cmd {cmd:#x}')
        return status, data

    def device_init(self, name=b'app_dir_head', arg=0, tries=5):
        payload = name[:15].ljust(16, b'\0') + bytes([arg])
        last = None
        for k in range(tries):
            try:
                status, data = self.cmd(CMD_INIT, payload)
            except IOError as e:          # no reply yet (APK: pre-filled 0xFF status -> retry)
                status, last = None, e
            else:
                if status == 0:
                    addr, length, eoff, align = struct.unpack_from('<4I', data)
                    return dict(upgrade_addr=addr, upgrade_len=length, eoffset=eoff, align=align)
                last = f'rsp {status}'
            self.log(f'device init: {last}, retry {k + 1}')
            time.sleep(0.2)
        raise IOError(f'device init failed ({last})')

    def crc_list(self, addr, count, block):
        out = []
        while count:
            n = min(count, 16)
            status, data = self.cmd(CMD_CRC, struct.pack('<III', addr, block * n, block))
            if status:
                raise IOError(f'crc list rsp {status}')
            out += list(struct.unpack_from(f'<{n}H', data))
            addr += block * n
            count -= n
        return out

    def erase(self, addr, size):
        kinds = {0x100: 1, 0x1000: 2}
        step = 0x100 if size == 0x100 else 0x1000
        for a in range(addr, addr + size, step):
            status, _ = self.cmd(CMD_ERASE, struct.pack('<II', a, kinds[step]))
            if status:
                raise IOError(f'erase {a:#x} rsp {status}')

    def write(self, addr, data):
        for o in range(0, len(data), WRITE_CHUNK):
            part = data[o:o + WRITE_CHUNK]
            status, _ = self.cmd(CMD_WRITE, struct.pack('<II', addr + o, len(part)) + part)
            if status:
                raise IOError(f'write {addr + o:#x} rsp {status}')

    def reboot(self):
        self.cmd(CMD_REBOOT, want_reply=False)

    def check_zone(self, info, image_len):
        """Problems with the C0 zone (empty list = the expected zone)."""
        bad = []
        if info['upgrade_addr'] != EXPECTED_UPGRADE_ADDR:
            bad.append(f"upgrade_addr {info['upgrade_addr']:#x} != {EXPECTED_UPGRADE_ADDR:#x}")
        if info['eoffset'] != EXPECTED_EOFFSET:
            bad.append(f"eoffset {info['eoffset']:#x} != {EXPECTED_EOFFSET:#x}")
        if info['align'] not in EXPECTED_ALIGNS:
            bad.append(f"align {info['align']:#x} not in {[hex(a) for a in EXPECTED_ALIGNS]}")
        elif info['upgrade_addr'] < image_len:
            need = -(-(image_len - info['upgrade_addr']) // info['align']) * info['align']
            if info['upgrade_len'] < need:
                bad.append(f"upgrade_len {info['upgrade_len']:#x} < image data {need:#x}")
        return bad

    def upgrade(self, image, confirm=lambda info: True, progress=lambda f: None, accept_zone=False):
        """JL_Bootloader::startUpgrading (app 2.0.51), with the safety rules in the module doc."""
        erased = False
        try:
            info = self.device_init()
            self.log('zone: ' + ', '.join(f'{k}={v:#x}' for k, v in info.items()))
            base, eoff, block = info['upgrade_addr'], info['eoffset'], info['align']
            bad = self.check_zone(info, len(image))
            if bad and not (accept_zone and block in EXPECTED_ALIGNS and 0 < base < len(image) and eoff):
                raise IOError('unexpected zone (' + '; '.join(bad) + ') - nothing erased')
            if bad:
                self.log('WARNING: accepting unexpected zone: ' + '; '.join(bad))
            data = bytearray(image[base:])
            n = -(-len(data) // block)
            data += b'\xff' * (n * block - len(data))
            local = [crc16(data[i * block:(i + 1) * block]) for i in range(n)]
            chip = self.crc_list(eoff, n, block)
            changed = [i for i in range(n) if local[i] != chip[i]]
            self.log(f'{n} blocks of {block:#x} at flash offset {eoff:#x}; {len(changed)} differ')
            if not changed:
                self.log('same crc, no need to upgrade; rebooting')
                self.reboot()
                return True
            todo = sorted(set(changed) | {0})
            ranges = ', '.join(f'{eoff + i * block:#x}-{eoff + (i + 1) * block - 1:#x}' for i in todo)
            if not confirm(dict(info, blocks=n, changed=len(changed), ranges=ranges, todo=len(todo))):
                raise IOError('aborted by user before erasing anything')
            # Block 0 is erased first and written last, so the app stays invalid until the end.
            erased = True
            self.erase(eoff, block)
            for i in range(1, n):
                if local[i] != chip[i]:
                    self.erase(eoff + i * block, block)
                    self.write(eoff + i * block, data[i * block:(i + 1) * block])
                progress(i / n)
            # Within block 0, the first chunk (app_area_head header, the only thing the loader checks
            # before jumping) goes last: a cut before it leaves an invalid header -> loader stays in DFU.
            self.write(eoff + WRITE_CHUNK, data[WRITE_CHUNK:block])
            self.write(eoff, data[:WRITE_CHUNK])
            if self.crc_list(eoff, n, block) != local:
                raise IOError('update failed, crc mismatch after write (pad stays in DFU; rerun flash)')
            progress(1.0)
            self.log('update ok; rebooting')
            self.reboot()
            return True
        except (IOError, struct.error) as e:
            if not erased:
                self.log(f'{e}; flash untouched, sending reboot so the pad returns to its app')
                try:
                    self.reboot()
                except Exception:
                    pass
            raise IOError(str(e)) from e


class SimBootloader:
    """Simulated user_boot (loader disassembly model) for dry runs and tests.

    `flash` is indexed by FILE offset. Packet address A maps to file offset upgrade_addr + A - eoffset
    (loader: base + pos - code base). `check` is called after every packet (power-cut tests)."""

    def __init__(self, flash, upgrade_addr=EXPECTED_UPGRADE_ADDR, eoffset=EXPECTED_EOFFSET,
                 align=0x1000, upgrade_len=0xffffffff, check=None):
        self.flash = bytearray(flash) + b'\xff' * 0x10000     # the chip goes on past the image (VM)
        self.size = len(flash)
        self.base, self.eoff, self.align = upgrade_addr, eoffset, align
        self.info = (upgrade_addr, upgrade_len, eoffset, align)
        self.stats = {}
        self.rebooted = False
        self.check = check

    def _at(self, addr, size):
        assert addr >= self.eoff, f'address {addr:#x} below the zone'
        o = self.base + addr - self.eoff
        assert o + size <= len(self.flash), f'address {addr:#x} past the flash end'
        return o

    def xfer(self, pkt, want_reply=True):
        assert len(pkt) == 64 and pkt[:2] == b'\xaa\x55', pkt[:4].hex()
        n = struct.unpack_from('<H', pkt, 2)[0]
        assert crc16(pkt[:4 + n]) == struct.unpack_from('<H', pkt, 4 + n)[0], 'bad CRC'
        buf = bytearray(pkt)
        xor_key(buf, 4, n)
        cmd, data = buf[4], bytes(buf[6:4 + n])
        assert buf[5] == 0
        self.stats[cmd] = self.stats.get(cmd, 0) + 1
        out = b''
        if cmd == CMD_INIT:
            assert data[:12] == b'app_dir_head' and len(data) == 17
            out = struct.pack('<4I', *self.info)
        elif cmd == CMD_CRC:
            addr, length, block = struct.unpack('<III', data)
            assert block <= 0x1000 and length // block <= 16
            o = self._at(addr, length)
            out = b''.join(struct.pack('<H', crc16(self.flash[a:a + block])) for a in range(o, o + length, block))
        elif cmd == CMD_ERASE:
            addr, kind = struct.unpack('<II', data)
            size = {1: 0x100, 2: 0x1000, 3: 0x10000}[kind]
            o = self._at(addr, size)
            assert o % self.align == 0 and size % self.align == 0
            self.flash[o:o + size] = b'\xff' * size
        elif cmd == CMD_WRITE:
            addr, length = struct.unpack_from('<II', data)
            chunk = data[8:8 + length]
            assert len(chunk) == length
            o = self._at(addr, length)
            assert all(b == 0xff for b in self.flash[o:o + length]), f'write to unerased {addr:#x}'
            self.flash[o:o + length] = chunk
        elif cmd == CMD_REBOOT:
            self.rebooted = True
            return None
        else:
            raise AssertionError(f'unknown cmd {cmd:#x}')
        if self.check:
            self.check(self.flash)
        rep = bytearray(64)
        rep[0:2] = b'\xaa\x55'
        rep[2:4] = struct.pack('<H', len(out) + 2)
        rep[4], rep[5] = cmd, 0
        rep[6:6 + len(out)] = out
        xor_key(rep, 4, len(out) + 2)
        rep[6 + len(out):8 + len(out)] = struct.pack('<H', crc16(rep[:6 + len(out)]))
        return bytes(rep)


def boot_state_checker(old, new):
    """Power-cut invariant: whenever the app header (file 0x4000-0x401f) is intact, the app zone must be
    the whole old or the whole new image; otherwise the loader would jump into a half-written app."""
    states = {'dfu': 0, 'old': 0, 'new': 0}

    heads = {h for h in (old[APP_ZONE:APP_ZONE + 32], new[APP_ZONE:APP_ZONE + 32]) if h != b'\xff' * 32}

    def check(flash):
        app = flash[APP_ZONE:len(new)]
        if bytes(flash[APP_ZONE:APP_ZONE + 32]) not in heads:
            states['dfu'] += 1
        elif app == old[APP_ZONE:]:
            states['old'] += 1
        elif app == new[APP_ZONE:]:
            states['new'] += 1
        else:
            raise AssertionError('valid app header over a half-written app (power cut here = boot loop)')
    return check, states


class HidTransport:
    def __init__(self, dev, timeout_ms=1000):
        self.dev, self.timeout = dev, timeout_ms

    def xfer(self, pkt, want_reply=True):
        if self.dev.write(b'\x00' + pkt) < 0:
            raise IOError('hid write failed')
        if not want_reply:
            return None
        for _ in range(3):
            r = self.dev.read(64, self.timeout)
            if len(r) >= 64:
                return bytes(r)
            time.sleep(0.001)
        raise IOError('no reply from bootloader')


def hid_list():
    import hid
    return [d for d in hid.enumerate(VID, 0) if d['product_id'] in (PID_APP, PID_DFU)]


def hid_find(pid, usage_page, iface):
    """Pick the interface by usage page (interface numbers move: IF4 with a headset, -1 if the DFU
    device is not composite); fall back to the interface number. Refuse if ambiguous."""
    devs = [d for d in hid_list() if d['product_id'] == pid]
    hits = [d for d in devs if d['usage_page'] == usage_page] or \
           [d for d in devs if d['interface_number'] == iface]
    paths = {d['path'] for d in hits}
    if len(paths) > 1:
        raise SystemExit(f'{len(paths)} candidate interfaces for {pid:04x}; run probe and report')
    return hits[0] if hits else None


def hid_open(pid, usage_page, iface):
    import hid
    d = hid_find(pid, usage_page, iface)
    if d is None:
        return None
    dev = hid.device()
    dev.open_path(d['path'])
    return dev


def wait_for(pid, seconds):
    for _ in range(int(seconds * 2)):
        time.sleep(0.5)
        if any(d['product_id'] == pid for d in hid_list()):
            return True
    return False


def cmd_probe(_):
    devs = hid_list()
    if not devs:
        print('no G9 2026 found (3537:1136 / 3537:2003)')
    for d in devs:
        mode = 'DFU' if d['product_id'] == PID_DFU else 'app'
        print(f"{mode}  {d['vendor_id']:04x}:{d['product_id']:04x} if{d['interface_number']} "
              f"usage {d['usage_page']:#06x}/{d['usage']:#x}  {d['product_string']!r}")


def do_switch():
    dev = hid_open(PID_APP, UP_APP, 1)
    if dev is None:
        raise SystemExit('controller in app mode (3537:1136, vendor usage page 0xff7a) not found '
                         '(is it in the Legion-HID USB mode? run probe)')
    try:
        n = dev.write(b'\x00' + SWITCH_TO_DFU + bytes(62))
    finally:
        dev.close()
    print(f'sent switch-to-DFU ({n} bytes); waiting for 3537:2003 ...')
    if wait_for(PID_DFU, 20):
        print('DFU device present')
        return
    raise SystemExit('DFU device did not appear within 20 s (pad must be in USB mode 7/11)')


def cmd_switch(a):
    if not a.yes:
        raise SystemExit('refusing without --yes (this reboots the controller into its bootloader)')
    do_switch()


def open_dfu():
    dev = hid_open(PID_DFU, UP_DFU, 0)
    if dev is None:
        raise SystemExit('DFU device 3537:2003 not found (use --switch, or the app); run probe')
    return dev


def cmd_flash(a):
    image, label = load_firmware(a.firmware, a.unknown_image)
    print(f'image: {label}')
    if a.switch:
        if not a.yes:
            raise SystemExit('--switch needs --yes')
        do_switch()
        time.sleep(1.0)
    dev = open_dfu()

    def confirm(info):
        print(f"about to erase+write {info['todo']} of {info['blocks']} blocks ({info['align']:#x} each; "
              f"{info['changed']} differ, block 0 always): flash offsets {info['ranges']}; "
              f"data from file offset {info['upgrade_addr']:#x}")
        return a.yes or input('type YES to continue: ').strip() == 'YES'

    try:
        ok = Bootloader(HidTransport(dev)).upgrade(
            image, confirm, lambda f: print(f'\r{f * 100:5.1f}%', end='', flush=True), a.accept_zone)
    except IOError as e:
        print()
        raise SystemExit(f'FAILED: {e}')
    finally:
        dev.close()
    print()
    if ok:
        if wait_for(PID_APP, 10):
            print('controller is back in app mode (3537:1136)')
        else:
            print('controller did not come back within 10 s: unplug and replug it '
                  '(after a recovery flash the loader can hang on the reboot jump; a cold boot is fine)')
    raise SystemExit(0 if ok else 1)


def cmd_reboot(_):
    dev = open_dfu()
    try:
        Bootloader(HidTransport(dev)).reboot()
    finally:
        dev.close()
    print('CA sent' + ('; back in app mode' if wait_for(PID_APP, 10) else '; no app yet - unplug/replug'))


def cmd_dryrun(a):
    image, label = load_firmware(a.firmware, a.unknown_image)
    cur = load_firmware(a.current, True)[0] if a.current else b'\xff' * len(image)
    if not a.current:
        cur = image[:APP_ZONE] + cur[APP_ZONE:]      # the loader zone is always on the chip
    check, states = boot_state_checker(cur, image)
    sim = SimBootloader(cur, upgrade_addr=a.upgrade_addr, eoffset=a.eoffset, align=a.align, check=check)
    ok = Bootloader(sim).upgrade(image, accept_zone=True)
    assert ok and sim.rebooted and bytes(sim.flash[:sim.size]) == image, 'simulated flash does not hold the image'
    names = {CMD_INIT: 'init', CMD_CRC: 'crc', CMD_ERASE: 'erase', CMD_WRITE: 'write', CMD_REBOOT: 'reboot'}
    print(f'image: {label}')
    print('packets:', ', '.join(f'{names[k]} {v}' for k, v in sorted(sim.stats.items())))
    print(f"power-cut states after each packet: {states['old']} old app, {states['dfu']} stay-in-DFU, "
          f"{states['new']} new app, 0 unsafe")
    print('dry run OK: simulated flash holds the new image, loader zone untouched')


def cmd_selftest(_):
    quiet = lambda *x: None
    # framing vectors
    p = make_command(CMD_REBOOT)
    assert p[:8].hex() == 'aa550200' + bytes(x ^ y for x, y in zip(b'\xca\x00', KEY)).hex() + \
        struct.pack('<H', crc16(p[:6])).hex(), p[:8].hex()
    assert crc16(b'123456789') == 0x31C3          # CRC-16/XMODEM check value
    st, cmd = SimBootloader(b'\xff' * 0x6000), make_command(CMD_INIT, b'app_dir_head'.ljust(16, b'\0') + b'\0')
    c, s, d, ok = parse_reply(st.xfer(cmd))
    assert (c, s, ok) == (CMD_INIT, 0, True) and len(d) == 58
    # full upgrades with the real zone geometry, power-cut invariant checked after every packet
    import random
    rnd = random.Random(1)
    size = 0x4000 + 0x9100
    img = bytes(rnd.randrange(256) for _ in range(size))
    for name, cur, align in (('erased', img[:0x4000] + b'\xff' * (size - 0x4000), 0x1000),
                             ('partly different', img[:0x9000] + b'\0' * (size - 0x9000), 0x1000),
                             ('one late block', img[:0xb000] + b'\0' * 0x1000 + img[0xc000:], 0x1000),
                             ('identical', img, 0x1000),
                             ('erased, 256 B blocks', img[:0x4000] + b'\xff' * (size - 0x4000), 0x100)):
        check, states = boot_state_checker(cur, img)
        sim = SimBootloader(cur, align=align, check=check)
        assert Bootloader(sim, log=quiet).upgrade(img), name
        assert bytes(sim.flash[:sim.size]) == img and sim.rebooted, name
    # an unexpected zone stops before anything is erased, and the pad is sent back to its app
    for kw in (dict(upgrade_addr=0, eoffset=0), dict(eoffset=0), dict(align=0x10000),
               dict(upgrade_len=0x1000)):
        sim = SimBootloader(img, **kw)
        try:
            Bootloader(sim, log=quiet).upgrade(img[:0x4000] + bytes(len(img) - 0x4000))
            raise AssertionError(f'zone {kw} accepted')
        except IOError:
            pass
        assert CMD_ERASE not in sim.stats and CMD_WRITE not in sim.stats and sim.rebooted, kw
    # a declined confirmation also erases nothing and reboots
    sim = SimBootloader(img)
    try:
        Bootloader(sim, log=quiet).upgrade(img[:0x4000] + bytes(len(img) - 0x4000), confirm=lambda i: False)
        raise AssertionError('decline ignored')
    except IOError:
        pass
    assert CMD_ERASE not in sim.stats and sim.rebooted
    # the old strict-order writer WOULD violate the invariant (proves the checker catches it)
    check, _ = boot_state_checker(img[:0x4000] + b'\xff' * (size - 0x4000), img)
    sim = SimBootloader(img[:0x4000] + b'\xff' * (size - 0x4000), check=check)
    bl = Bootloader(sim, log=quiet)
    sim.check = None
    bl.erase(0x1000, 0x1000)
    for i in range(1, 10):
        bl.erase(0x1000 + i * 0x1000, 0x1000)
        bl.write(0x1000 + i * 0x1000, img[0x4000 + i * 0x1000:0x5000 + i * 0x1000])
    sim.check = check
    try:
        bl.write(0x1000, img[0x4000:0x5000])
        raise AssertionError('checker missed the unsafe order')
    except AssertionError as e:
        assert 'half-written' in str(e), e
    print('selftest OK')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest='cmd', required=True)
    sp.add_parser('selftest').set_defaults(fn=cmd_selftest)
    sp.add_parser('probe').set_defaults(fn=cmd_probe)
    sp.add_parser('reboot').set_defaults(fn=cmd_reboot)
    s = sp.add_parser('switch'); s.add_argument('--yes', action='store_true'); s.set_defaults(fn=cmd_switch)
    f = sp.add_parser('flash'); f.add_argument('firmware'); f.add_argument('--switch', action='store_true')
    f.add_argument('--yes', action='store_true')
    f.add_argument('--unknown-image', action='store_true', help='allow an image not in KNOWN_IMAGES')
    f.add_argument('--accept-zone', action='store_true', help='continue with an unexpected C0 zone')
    f.set_defaults(fn=cmd_flash)
    d = sp.add_parser('dryrun'); d.add_argument('firmware'); d.add_argument('--current')
    d.add_argument('--unknown-image', action='store_true')
    d.add_argument('--upgrade-addr', type=lambda x: int(x, 0), default=EXPECTED_UPGRADE_ADDR)
    d.add_argument('--eoffset', type=lambda x: int(x, 0), default=EXPECTED_EOFFSET)
    d.add_argument('--align', type=lambda x: int(x, 0), default=0x1000)
    d.set_defaults(fn=cmd_dryrun)
    a = ap.parse_args()
    a.fn(a)


if __name__ == '__main__':
    main()

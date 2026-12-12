"""swd_common.py: what the SWD tools share (not a program): finding OpenOCD, the TCL client, the command
guard, and the session that runs a program from the SRAM of the MCU.

Every command for OpenOCD passes a guard before it is sent. The guard here lets writes go only to SRAM, to
GPIOB_BOP (panel output enable), to DBG_CTL (watchdog stops with the core), and to the few exact register values
that silence the interrupts of the interrupted program. The OpenOCD configuration has no flash bank, so the MCU
flash cannot be written through this session. fw_flash.py uses its own, separate guard.
"""
import os
import shutil
import signal
import socket
import struct
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKUP = ROOT / "backup"            # git-ignored: dumps hold private data
WORK = BACKUP / "logs"              # OpenOCD logs and scratch files of fw_ram.py and fw_flash.py
CFG = ROOT / "tools" / "openocd" / "gd32f105_ram.cfg"
PORT = int(os.environ.get("OPENOCD_PORT", 50666))  # TCL server, 127.0.0.1 only

SRAM = (0x20000000, 0x20010000)
DBG_ID, DBG_CTL, GPIOB_BOP = 0xE0042000, 0xE0042004, 0x40010C10
DHCSR, VTOR, RSTSCK, AIRCR = 0xE000EDF0, 0xE000ED08, 0x40021024, 0xE000ED0C
GD32F105 = 0x13090418               # DBG_ID of the GD32F105RBT6
S_HALT = 1 << 17                    # DHCSR
FWDGT_HOLD = 0x100                  # DBG_CTL: the watchdog stops while the core is halted
WRITABLE = [SRAM, (GPIOB_BOP, GPIOB_BOP + 4), (DBG_CTL, DBG_CTL + 4)]
# Silences the interrupts of the interrupted program: NVIC_ICER0-2 and NVIC_ICPR0-2 = all ones, SysTick CSR = 0,
# ICSR = PENDSVCLR | PENDSTCLR. PRIMASK alone is not enough: a factory interrupt taken at the moment of the halt
# still ran after the resume and wrote into the loaded program.
SILENCE = {(0xE000E180 + 4 * i, 0xFFFFFFFF) for i in range(3)} | {(0xE000E280 + 4 * i, 0xFFFFFFFF) for i in range(3)} \
    | {(0xE000E010, 0), (0xE000ED04, 0x0A000000)}
CUSTOM = (b"DFW1", b"LEDPACK-")     # in every image of the custom firmware: DBG_MAGIC, WIFI_SSID_PREFIX
TCL_SPECIAL = set(';[]$"\\\n\r\x1a')  # would let a second command hide inside an allowed one


def is_custom(app):
    """Application area of the MCU flash -> does it hold the custom firmware? The factory version strings are no sign
    of the factory firmware: they lie at 0x08017FFC, behind the pages that the custom image replaces."""
    return any(m in app for m in CUSTOM)


def plain_name(s):
    return "/" not in s and ".." not in s


def guard(cmd, folder=Path(".")):
    """PermissionError if the command could write anything but SRAM, GPIOB_BOP, DBG_CTL, and the SILENCE values.

    One more exception: AIRCR with VECTCLRACTIVE alone (bit 1; it clears the "active" state of an interrupted
    exception while the core is halted). SYSRESETREQ and VECTRESET through mww are refused."""
    t = cmd.replace("{", " ").replace("}", " ").split()
    fits = lambda a, n: any(lo <= a and a + n <= hi for lo, hi in WRITABLE)  # noqa: E731
    k = t[0] if t and not TCL_SPECIAL & set(cmd) else ""
    if k == "read_memory":
        ok = True
    elif k in ("halt", "resume", "shutdown"):
        ok = len(t) == 1
    elif k == "dump_image":
        ok = plain_name(t[1])
    elif k == "reg":  # read any; write pc and xpsr, set primask
        ok = len(t) == 2 or (len(t) == 3 and t[1] in ("pc", "xpsr")) or t[1:] == ["primask", "1"]
    elif k == "reset":  # "halt": stop on the first instruction of the bootloader
        ok = t[1:] in (["run"], ["halt"])
    elif k == "mww":
        a, v = (int(x, 0) for x in t[1:3]) if len(t) == 3 else (0, 0)
        ok = len(t) == 3 and (fits(a, 4) or (a == AIRCR and v & 0xFFFF00FF == 0x05FA0002) or (a, v) in SILENCE)
    elif k == "write_memory":
        ok = t[2] == "32" and fits(int(t[1], 0), 4 * (len(t) - 3))
    elif k == "load_image":
        ok = len(t) == 4 and t[3] == "bin" and plain_name(t[1]) and \
            fits(int(t[2], 0), (folder / t[1]).stat().st_size)
    else:
        ok = False
    if not ok:
        raise PermissionError(f"the guard refused: {cmd}")


def find_openocd(path=None):
    """--openocd, then the variable OPENOCD, then PATH -> absolute path of the program."""
    found = shutil.which(path or os.environ.get("OPENOCD") or "openocd")
    if not found:
        sys.exit("OpenOCD not found: install it, then give --openocd PATH, set the variable OPENOCD, or add it to PATH "
                 "(these tools were tested with xPack OpenOCD 0.12.0-7)")
    return os.path.abspath(found)


def new_folder(kind):
    """backup/<date-time>-<kind>/, with a number in the name if a run in the same second made one already."""
    base, n = time.strftime("%Y%m%d-%H%M%S"), 0
    while True:
        folder, n = BACKUP / (f"{base}-{n}-{kind}" if n else f"{base}-{kind}"), n + 1
        if not folder.exists():
            folder.mkdir(parents=True)
            return folder


def port_free(port):
    with socket.socket() as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)  # TIME_WAIT of an earlier session is no obstacle
        try:
            s.bind(("127.0.0.1", port))
            s.listen(1)
            return True
        except OSError:
            return False


def ready(openocd=None):
    """What must be true before any work starts -> the OpenOCD program."""
    program = find_openocd(openocd)
    if not port_free(PORT):
        sys.exit(f"port {PORT} is in use (another OpenOCD?); the variable OPENOCD_PORT selects another one")
    return program


def options(ap):
    """The options of every tool that opens a Session."""
    ap.add_argument("--openocd", metavar="PATH", help="the OpenOCD program (default: $OPENOCD, then PATH)")
    ap.add_argument("--khz", type=int, default=950, choices=[240, 480, 950, 1800], help="SWD clock (default 950)")


class Ocd:
    """Client of OpenOCD's TCL server (command + 0x1a, answer + 0x1a). o("command") passes the guard first."""

    def __init__(self, folder, port, p, check=guard):
        self.folder, self.check, self.stop = folder, check, False
        for _ in range(150):
            if p.poll() is not None:
                raise RuntimeError("OpenOCD ended: is the ST-Link plugged in, are GND, SWCLK, and SWDIO connected, is "
                                   "the backpack on, may you use the USB device (Linux: udev rules)? (An OpenOCD "
                                   "older than xPack 0.12.0-7 may not know all commands of the configuration.)")
            try:
                self.s = socket.create_connection(("127.0.0.1", port), timeout=60)
                return
            except OSError:
                time.sleep(0.1)
        raise RuntimeError("no connection to the TCL server of OpenOCD")

    def raw(self, cmd):
        self.s.sendall(cmd.encode() + b"\x1a")
        b = b""
        while not b.endswith(b"\x1a"):
            d = self.s.recv(1 << 16)
            if not d:
                raise RuntimeError("OpenOCD closed the connection")
            b += d
        return b[:-1].decode(errors="replace").strip()

    def ctrl_c(self, *_):
        """Signal handler: the command in progress ends first, the next one raises KeyboardInterrupt. Cleaning up then
        still works, because no answer is left behind. A second Ctrl-C acts at once."""
        if self.stop:
            raise KeyboardInterrupt
        self.stop = True

    def __call__(self, cmd):
        self.check(cmd, self.folder)
        if self.stop:
            self.stop = False
            raise KeyboardInterrupt
        rc = self.raw(f"catch {{{cmd}}} ::_w")
        out = self.raw("set ::_w")
        if rc != "0":
            raise RuntimeError(f"{cmd}: {out}")
        return out

    def rd(self, addr, n=1):
        return [int(v, 16) for v in self(f"read_memory {addr:#x} 32 {n}").split()]


class Session:
    """OpenOCD running in `folder` (its files have relative names: a path with spaces would break the TCL
    commands). `with Session(...) as o` gives the Ocd client; leaving the block ends OpenOCD."""

    def __init__(self, openocd=None, khz=950, folder=WORK, log="openocd_ram.log", check=guard, extra=()):
        program = ready(openocd)
        folder.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(CFG, folder / CFG.name)
        self.log = folder / log
        with open(self.log, "ab") as f:
            f.write(f"\n==== {time.strftime('%Y-%m-%d %H:%M:%S')} ====\n".encode())
            f.flush()
            # HLA 1: the older ST-Link driver of OpenOCD holds 950 kHz here, the newer one only 100 kHz
            self.p = subprocess.Popen([program, "-c", "set HLA 1", "-c", f"set KHZ {khz}", "-c", f"set PORT {PORT}",
                                       "-f", CFG.name] + [x for c in extra for x in ("-c", c)],
                                      cwd=folder, stdout=f, stderr=subprocess.STDOUT,
                                      start_new_session=True)  # Ctrl-C must not end it: the tool cleans up through it
        self.o = self.sigint = None
        try:
            self.o = Ocd(folder, PORT, self.p, check)
            chip = self.o.rd(DBG_ID)[0]
            if chip != GD32F105:
                raise RuntimeError(f"DBG_ID {chip:#010x} is not the GD32F105 of this board ({GD32F105:#010x})")
        except BaseException as e:
            self.__exit__()
            if isinstance(e, RuntimeError):
                raise RuntimeError(f"{e} Log: {self.log}") from None
            raise

    def __enter__(self):
        self.sigint = signal.signal(signal.SIGINT, self.o.ctrl_c)
        return self.o

    def __exit__(self, *_):
        if self.sigint:
            signal.signal(signal.SIGINT, self.sigint)
        try:
            if self.o:
                self.o.raw("shutdown")
                self.o.s.close()
            else:
                self.p.terminate()
        except (OSError, RuntimeError):
            pass  # it is gone already
        try:
            self.p.wait(30)  # a flash write in progress ends first (120 KB take about 8 s)
        except subprocess.TimeoutExpired:
            self.p.kill()


def after_reset(o):
    """Waits until the installed program runs (VTOR = 0x08002000, core not halted); None if it does not."""
    for _ in range(60):
        time.sleep(0.1)
        try:
            v, d, r = o.rd(VTOR)[0], o.rd(DHCSR)[0], o.rd(RSTSCK)[0]
        except RuntimeError:
            continue
        if v == 0x08002000 and not d & S_HALT:
            return {"VTOR": f"{v:#010x}", "DHCSR": f"{d:#010x}", "RCU_RSTSCK": f"{r:#010x}"}
    return None


def load(o, file):
    """Runs a program from SRAM: reset halt, image, check, start. The MCU flash is not touched."""
    image = Path(file).read_bytes()
    if len(image) < 8:
        sys.exit(f"{file}: not a program")
    entry = struct.unpack_from("<II", image)[1]
    if not (len(image) <= 0xA000 and entry & 1 and SRAM[0] < entry < SRAM[0] + len(image)):
        sys.exit(f"{file} is not a program for SRAM (reset vector outside the image, or larger than 40 KB)")
    (o.folder / "program.bin").write_bytes(image)
    dbg = o.rd(DBG_CTL)[0]
    o(f"mww {DBG_CTL:#x} {dbg | FWDGT_HOLD:#x}")
    # Not "halt": an interrupt taken at the moment of the halt (ICSR.ISRPREEMPT) runs after the resume in spite of
    # PRIMASK = 1 and ISER = 0, and the factory handlers write where the program is now. "reset halt" stops on the
    # first instruction of the bootloader: clean NVIC and peripherals, watchdog not started.
    o("reset halt")
    try:
        if not o.rd(DHCSR)[0] & S_HALT:
            raise RuntimeError("the core did not halt")
        # OE = 1. Without effect right after a reset: GPIOB has no clock and PB7 is an input, so the panel lines float
        # until the program sets them up (about 0.6 s: loading and reading back the image)
        o(f"mww {GPIOB_BOP:#x} 0x80")
        o(f"mww {AIRCR:#x} {0x05FA0002 | o.rd(AIRCR)[0] & 0x700:#x}")  # VECTCLRACTIVE
        for a, v in sorted(SILENCE):
            o(f"mww {a:#x} {v:#x}")
        o(f"load_image program.bin {SRAM[0]:#x} bin")
        o(f"dump_image check.tmp {SRAM[0]:#x} {len(image)}")
        if (o.folder / "check.tmp").read_bytes() != image:
            raise RuntimeError("the image in SRAM differs from the file")
        o(f"reg pc {entry & ~1:#x}")
        o("reg xpsr 0x01000000")
        o("reg primask 1")
        o("resume")
    except BaseException:  # Ctrl-C too: the core must not stay halted
        print("error before the start of the program: resetting the MCU (the installed firmware starts)")
        o("reset run")
        print(f"after the reset: {after_reset(o)}")
        raise
    finally:
        (o.folder / "check.tmp").unlink(missing_ok=True)
        o(f"mww {DBG_CTL:#x} {dbg:#x}")

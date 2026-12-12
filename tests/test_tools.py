#!/usr/bin/env python3
"""test_tools.py: the programs in tools/ without hardware. Runs on macOS and Linux in under a minute.

The SWD tools talk to fake_openocd.py, restore_spi.py and panel_test.py to the firmware simulator built from
firmware/sim.c. Everything runs in a temporary copy of the repository, so that nothing is written to backup/.
With the factory images next to this repository (../ledpack-factory-firmware), the tests use them; without
them, random data.

  python3 tests/test_tools.py [-v]
"""
import contextlib
import hashlib
import io
import json
import os
import random
import re
import shutil
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
FACTORY = REPO.parent / "ledpack-factory-firmware" / "images"
FONTS = FACTORY / "exyw-a_v2.7.4_spi-fonts-0x000000.bin"
MCU = FACTORY / "exyw-a_v2.7.4_mcu-flash-128k.bin"
APP, PAGE = 0x2000, 2048
rnd = random.Random(3)
tmp = root = port = None  # the temporary folder, the copy of the repository in it, the port of the fake OpenOCD


def free_port(kind):
    with socket.socket(socket.AF_INET, kind) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def setUpModule():
    global tmp, root, port
    signal.signal(signal.SIGINT, signal.default_int_handler)  # a background shell ignores Ctrl-C; children inherit that
    port = free_port(socket.SOCK_STREAM)
    tmp = Path(tempfile.mkdtemp(prefix="ledpack tools "))  # a space in the path, on purpose
    root = tmp / "repo"
    for d in ("tools", "driver", "firmware/prebuilt"):
        shutil.copytree(REPO / d, root / d, ignore=shutil.ignore_patterns("__pycache__", "build"))
    program = tmp / "openocd"
    program.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{HERE / "fake_openocd.py"}" "$@"\n')
    program.chmod(0o755)
    sys.path.insert(0, str(root / "tools"))


def tearDownModule():
    shutil.rmtree(tmp, ignore_errors=True)


def mcu_flash():
    """A made-up 128 KB flash: bootloader, parameter page, a 40 KB application, blank rest."""
    b = bytearray(rnd.randbytes(0x1800)) + bytearray(0x800) + bytearray(rnd.randbytes(40960))
    struct.pack_into("<I", b, 0x1810, 3)
    struct.pack_into("<II", b, APP, 0x2000FDB8, 0x08002AED)
    b[APP + 30000:APP + 30018] = b"EXYW-A#GGMJXZ#V08\0"  # behind the custom image, as in the real one
    b[APP + 30100:APP + 30107] = b"V2.7.4\0"
    return bytes(b) + b"\xff" * ((1 << 17) - len(b))


class Case(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(dir=tmp))

    def tool(self, *args, fault="", program="openocd", ctrl_c_at=None):
        """Runs a tool from the root of the copy -> (exit code, output). ctrl_c_at: Ctrl-C (a signal to the whole
        process group, as from a terminal) while OpenOCD carries out this command."""
        env = dict(os.environ, OPENOCD=str(tmp / program), FAKE_DIR=str(self.dir), FAKE_FAULT=fault,
                   OPENOCD_PORT=str(port), PYTHONDONTWRITEBYTECODE="1")
        with subprocess.Popen([sys.executable] + [str(a) for a in args], cwd=root, env=env, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, text=True, start_new_session=True) as p:
            if ctrl_c_at:
                end = time.monotonic() + 20
                while not any(c.startswith(ctrl_c_at) for c in self.commands()) and time.monotonic() < end:
                    time.sleep(0.02)
                os.killpg(p.pid, signal.SIGINT)
            out = p.communicate(timeout=120)[0]
        return p.returncode, out

    def commands(self):
        log = self.dir / "commands.log"
        return log.read_text().splitlines() if log.exists() else []

    def results(self, out):
        return Path(re.search(r"^Results: (.*)$", out, re.M)[1])


class Offline(Case):
    def test_selftests_and_help(self):
        for t in ("swd_read.py", "spi_dump.py", "panel_probe.py"):
            rc, out = self.tool("tools/" + t, "--selftest", program="missing")
            self.assertEqual(rc, 0, out)
            self.assertIn("selftest OK", out)
        for t in ("swd_read", "spi_dump", "fw_ram", "fw_flash", "restore_spi", "panel_test", "panel_probe"):
            rc, out = self.tool(f"tools/{t}.py", "--help", program="missing")
            self.assertEqual(rc, 0, out)

    def test_no_openocd(self):
        rc, out = self.tool("tools/fw_ram.py", "status", program="missing")
        self.assertEqual(rc, 1)
        self.assertIn("OpenOCD not found", out)

    def test_flash_guard(self):
        from fw_flash import guard_flash
        (self.dir / "image.bin").write_bytes(bytes(4096))
        good = ["flash erase_address 0x08002000 0x800", "flash erase_address 0x8002000 0x1e000",
                "flash write_image image.bin 0x08002000 bin", "flash write_image image.bin 0x0801f000 bin",
                "verify_image image.bin 0x08002000 bin", "dump_image x.bin 0x08000000 0x2000",
                "reset halt", "reset run", "flash probe 0", "flash info 0", "read_memory 0x08000000 32 4", "shutdown"]
        bad = ["flash erase_address 0x08000000 0x800", "flash erase_address 0x08001800 0x800",
               "flash erase_address 0x08001800 0x1000", "flash erase_address 0x08002400 0x800",
               "flash erase_address 0x08002000 0x400", "flash erase_address 0x08002000 0",
               "flash erase_address 0x08002000 0x1e800", "flash erase_address unlock 0x08002000 0x800",
               "flash erase_address 0x1ffff800 0x800", "flash erase_sector 0 0 0",
               "flash write_image image.bin 0x08000000 bin", "flash write_image image.bin 0x08001800 bin",
               "flash write_image image.bin 0x0801f800 bin", "flash write_image image.bin 0x1ffff800 bin",
               "flash write_image erase image.bin 0x08002000 bin", "flash write_image /etc/hosts 0x08002000 bin",
               "flash write_image missing.bin 0x08002000 bin", "flash protect 0 0 1 off", "flash fillw 0x08002000 0 1",
               "mww 0x08000000 0", "mww 0x1ffff800 0", "mww 0x40022004 0x45670123", "mww 0x40022010 0x10",
               "mww 0x20000000 0", "write_memory 0x40022010 32 {0x10}", "stm32f1x unlock 0", "stm32f1x mass_erase 0",
               "stm32f1x options_write 0 0xff", "load_image image.bin 0x08002000 bin", "program image.bin",
               "reset", "reset init", "halt", "resume", "reset run; mww 0x40022010 0x10",
               "read_memory [mww 0x40022010 0x10] 32 1", ""]
        for c in good:
            guard_flash(c, self.dir)
        for c in bad:
            with self.assertRaises((PermissionError, ValueError), msg=c):
                guard_flash(c, self.dir)

    def test_ram_guard(self):  # the long lists are in "spi_dump.py --selftest"
        from swd_common import guard
        fmc = range(0x40022000, 0x40022024, 4)
        for a in (0x08000000, 0x08001FFC, 0x08002000, 0x0801FFFC, 0x1FFFF800, 0x1FFFF80C, *fmc):
            for c in (f"mww {a:#x} 0", f"write_memory {a:#x} 32 {{0}}", f"load_image x {a:#x} bin"):
                with self.assertRaises((PermissionError, OSError), msg=c):
                    guard(c, self.dir)

    def test_probe_symbols(self):
        """The addresses in panel_probe.py belong to the prebuilt image (needs a build of it)."""
        build = REPO / "firmware" / "build"
        if not (build / "fw_probe.sym").exists() or \
                (build / "fw_probe.bin").read_bytes() != (REPO / "firmware/prebuilt/fw_probe.bin").read_bytes():
            self.skipTest("no firmware/build with the same fw_probe.bin")
        from panel_probe import SYMBOLS, symbols
        self.assertEqual(symbols(build / "fw_probe.sym"), SYMBOLS)


class Flash(Case):
    """fw_flash.py. The made-up bootloader needs its own hash in the copy of the tool."""

    def setUp(self):
        super().setUp()
        self.old = mcu_flash()
        self.image = (REPO / "firmware/prebuilt/fw_flash.bin").read_bytes()
        self.backup = self.dir / "my backup.bin"
        self.backup.write_bytes(self.old)
        (self.dir / "flash.bin").write_bytes(self.old)
        src = (REPO / "tools/fw_flash.py").read_text()
        known = re.search(r'BOOT_SHA256 = "([0-9a-f]{64})"', src)[1]
        mine = hashlib.sha256(self.old[:0x1800]).hexdigest()
        (root / "tools/fw_flash_test.py").write_text(src.replace(known, mine))

    def run_flash(self, *args, tool="tools/fw_flash_test.py", **more):
        rc, out = self.tool(tool, args[0], "--backup", self.backup, *args[1:], **more)
        return rc, out, (self.dir / "flash.bin").read_bytes()

    def assert_refused(self, rc, out, now, text):
        self.assertEqual(rc, 1, out)
        self.assertIn(text, out)
        self.assertIn("Nothing was written", out)
        self.assertEqual(now, self.old)
        self.assertFalse([c for c in self.commands() if c.startswith("flash erase") or c.startswith("flash write")])
        self.assertNotIn("reset run", self.commands())

    def test_install_then_restore(self):
        param = bytearray(self.old)
        param[0x1820:0x1830] = b"another unit ..."  # the parameter page may differ from the backup
        (self.dir / "flash.bin").write_bytes(param)
        rc, out, now = self.run_flash("install")
        self.assertEqual(rc, 0, out)
        n = -(-len(self.image) // PAGE) * PAGE
        self.assertEqual(now[:APP], bytes(param[:APP]))
        self.assertEqual(now[APP:APP + n], self.image.ljust(n, b"\xff"))
        self.assertEqual(now[APP + n:], self.old[APP + n:])
        self.assertIn("EXYW-A#GGMJXZ#V08 V2.7.4", out)
        self.assertEqual([c for c in self.commands() if not c.startswith(("dump_image", "read_memory"))], [
            "reset halt", "flash probe 0", "flash info 0", f"flash erase_address 0x8002000 {n:#x}",
            "flash write_image image.bin 0x8002000 bin", "verify_image image.bin 0x8002000 bin", "reset run"])
        rc, out, now = self.run_flash("restore")
        self.assertEqual(rc, 0, out)
        self.assertEqual(now, bytes(param[:APP]) + self.old[APP:])
        self.assertEqual(self.commands()[-1], "reset run")

    def test_unknown_bootloader(self):
        self.assert_refused(*self.run_flash("install", tool="tools/fw_flash.py"), "is not CL_IAP V0.3")

    def test_bootloader_differs_from_backup(self):
        self.backup.write_bytes(b"\0" + self.old[1:])
        self.assert_refused(*self.run_flash("install"), "differs from the one in the backup")

    def test_backup_of_the_custom_firmware(self):
        """Dumped after the installation: the factory version strings behind the image are still in it."""
        self.backup.write_bytes(self.old[:APP] + self.image + self.old[APP + len(self.image):])
        self.assertIn(b"EXYW-A#", self.old[APP + len(self.image):])
        for action in ("install", "restore"):
            self.assert_refused(*self.run_flash(action), "the backup holds the custom firmware")
        self.backup.write_bytes(self.old[:APP] + b"\xff" * (len(self.old) - APP))
        self.assert_refused(*self.run_flash("install"), "the application area of the backup is not a program")
        self.assertEqual(self.commands(), [])  # refused before OpenOCD was started

    def test_backup_of_another_factory_program(self):
        self.backup.write_bytes(self.old.replace(b"V2.7.4", b"V2.7.5"))
        self.assert_refused(*self.run_flash("install"), "not the one in the backup")

    def test_second_try(self):
        """An installation that stopped in the middle does not block the next one."""
        half = self.old[:APP] + self.image[:PAGE].ljust(len(self.image) // PAGE * PAGE + PAGE, b"\xff")
        (self.dir / "flash.bin").write_bytes(half + self.old[len(half):])
        rc, out, now = self.run_flash("install")
        self.assertEqual(rc, 0, out)
        self.assertEqual(now[APP:APP + len(self.image)], self.image)

    def test_ctrl_c(self):
        """Ctrl-C while the flash is written: the write ends, and the tool says what to do."""
        rc, out, now = self.run_flash("install", fault="slow", ctrl_c_at="flash write_image")
        self.assertEqual(rc, 1, out)
        self.assertIn("fw_flash: interrupted", out)
        self.assertIn("left halted", out)
        self.assertEqual(now[APP:APP + len(self.image)], self.image)
        self.assertEqual(self.commands()[-1].split()[:2], ["flash", "write_image"])

    def test_restart_fails(self):
        rc, out, now = self.run_flash("install", fault="run")
        self.assertEqual(rc, 1, out)
        self.assertIn("only the restart failed", out)
        self.assertEqual(now[APP:APP + len(self.image)], self.image)

    def test_update_waiting(self):
        self.old = self.old[:0x1800] + struct.pack("<I", 0x5A3CA5C3) + self.old[0x1804:]
        (self.dir / "flash.bin").write_bytes(self.old)
        self.assert_refused(*self.run_flash("install"), "has an update to install")

    def test_bad_files(self):
        ram_image = REPO / "firmware/prebuilt/fw_ram.bin"
        self.assert_refused(*self.run_flash("install", ram_image), "is not a program for 0x08002000")
        big = self.dir / "big.bin"
        big.write_bytes(self.image.ljust(0x1E001, b"\0"))
        self.assert_refused(*self.run_flash("install", big), "must be 8 to 122880 B")
        self.backup.write_bytes(self.old[:-1])
        self.assert_refused(*self.run_flash("restore"), "131071 B")
        self.assertEqual(self.commands(), [])  # refused before OpenOCD was started

    def test_errors_leave_the_core_halted(self):
        for fault in ("erase", "verify", "app", "behind", "boot", "param"):
            with self.subTest(fault):
                (self.dir / "flash.bin").write_bytes(self.old)
                (self.dir / "commands.log").unlink(missing_ok=True)
                rc, out, _ = self.run_flash("install", fault=fault)
                self.assertEqual(rc, 1, out)
                self.assertIn("left halted", out)
                self.assertIn("fw_flash.py restore", out)
                self.assertIn("flash erase_address 0x8002000 0x4800", self.commands())
                self.assertNotIn("reset run", self.commands())
                self.assertNotIn("resume", self.commands())
        rc, out, now = self.run_flash("restore")  # the way out that the message names
        self.assertEqual(rc, 0, out)
        self.assertEqual(now[APP:], self.old[APP:])

    @unittest.skipUnless(MCU.exists(), "factory images not here")
    def test_factory_image(self):
        self.old = MCU.read_bytes()
        self.backup.write_bytes(self.old)
        (self.dir / "flash.bin").write_bytes(self.old)
        rc, out, now = self.run_flash("install", tool="tools/fw_flash.py")
        self.assertEqual(rc, 0, out)
        self.assertTrue(now[APP:].startswith(self.image))
        rc, out, now = self.run_flash("restore", tool="tools/fw_flash.py")
        self.assertEqual((rc, now), (0, self.old), out)


class Read(Case):
    def setUp(self):
        super().setUp()
        from swd_read import REGISTERS
        self.regs = {f"{a:#x}": v for _, a, v, _ in REGISTERS if v is not None}
        self.regs.update({"0x1ffff7e0": 0x00400080, "0x1ffff800": 0xFFFF5AA5, "0x4002201c": 0x03FFFFFC})
        self.flash = mcu_flash()
        (self.dir / "flash.bin").write_bytes(self.flash)
        self.set_regs()

    def set_regs(self, **change):
        (self.dir / "regs.json").write_text(json.dumps(dict(self.regs, **change)))

    def test_probe_id_registers(self):
        rc, out = self.tool("tools/swd_read.py", "probe")
        self.assertEqual(rc, 0, out)
        self.assertIn("V2J29S7", out)
        rc, out = self.tool("tools/swd_read.py", "id")
        self.assertEqual(rc, 0, out)
        self.assertIn("read protection is off", out)
        self.assertIn("flash 128 KB, SRAM 64 KB", out)
        rc, out = self.tool("tools/swd_read.py", "registers")
        self.assertEqual(rc, 0, out)
        self.assertIn("FACTORY firmware", out)
        self.assertIn("different: 0", out)
        self.assertIn("about 83 Hz", out)
        self.set_regs(**{"0x40004408": 0x75})
        self.assertIn("different: 1 ['USART1_BAUD']", self.tool("tools/swd_read.py", "registers")[1])

    def test_dump(self):
        rc, out = self.tool("tools/swd_read.py", "dump")
        self.assertEqual(rc, 0, out)
        self.assertIn("Do not publish", out)
        folder = self.results(out)
        self.assertTrue(folder.name.endswith("-mcu"))
        self.assertEqual((folder / "flash.bin").read_bytes(), self.flash)
        self.assertEqual({f.name for f in folder.glob("*.bin")}, {"flash.bin", "bootrom.bin", "sram.bin"})
        self.assertEqual([(folder / n).stat().st_size for n in ("bootrom.bin", "sram.bin")], [18432, 65536])
        self.assertEqual((folder / "SHA256SUMS").read_text().splitlines()[0],
                         f"{hashlib.sha256(self.flash).hexdigest()}  flash.bin")
        self.assertEqual(json.loads((folder / "result.json").read_text())["stage"], "dump")
        self.assertNotIn("NOT a backup", out)
        image = (REPO / "firmware/prebuilt/fw_flash.bin").read_bytes()
        (self.dir / "flash.bin").write_bytes(self.flash[:APP] + image + self.flash[APP + len(image):])
        self.assertIn("NOT a backup of the factory firmware", self.tool("tools/swd_read.py", "dump")[1])

    def test_read_protection(self):
        for obstat, option in ((0x03FFFFFE, 0xFFFF5A00), (0x03FFFFFE, 0xFFFF5AA5)):  # on; contradiction
            self.set_regs(**{"0x4002201c": obstat, "0x1ffff800": option})
            rc, out = self.tool("tools/swd_read.py", "dump")
            self.assertEqual(rc, 1, out)
            self.assertIn("No dump", out)
        self.assertFalse([c for c in self.commands() if c.startswith("dump_region")])


class Ram(Case):
    def setUp(self):
        super().setUp()
        self.flash = mcu_flash()
        (self.dir / "flash.bin").write_bytes(self.flash)

    def test_start_status_reset(self):
        rc, out = self.tool("tools/fw_ram.py", "start")
        self.assertEqual(rc, 0, out)
        self.assertIn("panel: ", out)
        image = (REPO / "firmware/prebuilt/fw_test.bin").read_bytes()
        sram = (self.dir / "sram.bin").read_bytes()
        self.assertEqual(sram[:0x200] + sram[0x204:len(image)], image[:0x200] + image[0x204:])  # 0x200: the mailbox
        self.assertEqual([c for c in self.commands() if "reset" in c or "halt" in c], ["reset halt"])
        rc, out = self.tool("tools/fw_ram.py", "reset")
        self.assertEqual(rc, 0, out)
        rc, out = self.tool("tools/fw_ram.py", "status")
        self.assertIn("not running", out)
        self.assertEqual((self.dir / "flash.bin").read_bytes(), self.flash)

    def test_damaged_load(self):
        rc, out = self.tool("tools/fw_ram.py", "start", "firmware/prebuilt/fw_probe.bin", fault="sram")
        self.assertEqual(rc, 1, out)
        self.assertIn("differs from the file", out)
        self.assertNotIn("resume", self.commands())
        self.assertIn("reset run", self.commands())

    def test_ctrl_c(self):
        """The core must not stay halted."""
        rc, out = self.tool("tools/fw_ram.py", "start", fault="slow", ctrl_c_at="load_image")
        self.assertEqual(rc, 1, out)
        self.assertIn("interrupted", out)
        self.assertIn("0x08002000", out)  # VTOR after the reset
        self.assertNotIn("resume", self.commands())
        self.assertIn("reset run", self.commands())

    def test_status_of_a_halted_core(self):
        (self.dir / "regs.json").write_text(json.dumps({"0xE000EDF0": 1 << 17, "0x20000200": 0x31574644}))
        rc, out = self.tool("tools/fw_ram.py", "status")
        self.assertEqual(rc, 1, out)
        self.assertIn("the core is halted", out)

    def test_flash_image_refused(self):
        rc, out = self.tool("tools/fw_ram.py", "start", "firmware/prebuilt/fw_flash.bin")
        self.assertEqual(rc, 1, out)
        self.assertIn("not a program for SRAM", out)
        self.assertNotIn("reset halt", self.commands())

    def test_other_chip(self):
        (self.dir / "regs.json").write_text('{"0xE0042000": 1}')
        rc, out = self.tool("tools/fw_ram.py", "start")
        self.assertEqual(rc, 1, out)
        self.assertIn("is not the GD32F105", out)
        self.assertEqual(len(self.commands()), 1)


class SpiDump(Case):
    def setUp(self):
        super().setUp()
        (self.dir / "flash.bin").write_bytes(mcu_flash())
        self.spi = (rnd.randbytes(3 << 20) + bytes(1 << 20)).ljust(1 << 24, b"\xff")
        (self.dir / "spi.bin").write_bytes(self.spi)

    def test_dump(self):
        rc, out = self.tool("tools/spi_dump.py", fault="spi")
        self.assertEqual(rc, 0, out)
        self.assertEqual(out.count("attempt 1: CRC after the SWD transfer"), 1)
        self.assertIn("16/16 MB match", out)
        self.assertIn("Do not publish", out)
        folder = self.results(out)
        self.assertEqual((folder / "spi.bin").read_bytes(), self.spi)
        self.assertEqual({f.name for f in folder.iterdir()},
                         {"spi.bin", "sfdp.bin", "result.json", "SHA256SUMS", "openocd_spi.log"})
        self.assertIn(hashlib.sha256(self.spi).hexdigest() + "  spi.bin", (folder / "SHA256SUMS").read_text())

    def test_resume(self):
        folder = root / "backup" / "interrupted-spi"
        folder.mkdir(parents=True)
        done = 500  # blocks that are there already; number 3 is damaged: only the last check can find that
        part = bytearray(self.spi[:done * 0x8000].ljust(1 << 24, b"\0"))
        part[3 * 0x8000] ^= 1
        (folder / "spi.part").write_bytes(part)
        (folder / "progress.json").write_text(json.dumps({str(i): "" for i in range(done)}))
        rc, out = self.tool("tools/spi_dump.py", "--resume", folder)
        self.assertEqual(rc, 0, out)
        self.assertIn("15/16 MB match, bad: [0]", out)
        self.assertEqual((folder / "spi.bin").read_bytes(), self.spi)
        self.assertEqual(self.tool("tools/spi_dump.py", "--resume", folder)[0], 1)  # nothing left to continue

    def test_ctrl_c_then_resume(self):
        rc, out = self.tool("tools/spi_dump.py", ctrl_c_at="write_memory 0x20000f0c 32 {0x2 0x400000")
        self.assertEqual(rc, 1, out)
        self.assertIn("after the reset: {'VTOR': '0x08002000'", out)
        folder = self.results(out)
        self.assertFalse((folder / "spi.bin").exists())
        (folder / "progress.json").write_text('{"0": "00')  # cut off in the middle of writing
        rc, out = self.tool("tools/spi_dump.py", "--resume", folder)
        self.assertEqual(rc, 0, out)
        self.assertEqual((folder / "spi.bin").read_bytes(), self.spi)


class Simulator(Case):
    """Tools that use the driver, against the portable part of the firmware (firmware/sim.c)."""

    @classmethod
    def setUpClass(cls):
        cls.exe = tmp / "sim"
        subprocess.run(["cc", "-O2", "-std=c11", "-D_DEFAULT_SOURCE", "-o", str(cls.exe)] +
                       [str(REPO / "firmware" / f) for f in ("sim.c", "store.c", "play.c", "proto.c")], check=True)

    def setUp(self):
        super().setUp()
        self.port = free_port(socket.SOCK_DGRAM)
        self.flash = self.dir / "sim_flash.bin"
        self.flash.write_bytes(rnd.randbytes(4096) * 4096)  # a used flash: every sector holds old data
        self.sim = subprocess.Popen([str(self.exe), str(self.port), str(self.flash), str(self.dir / "frame.ppm")],
                                    stdout=subprocess.PIPE, text=True)
        self.assertTrue(self.sim.stdout.readline().startswith("sim: 127.0.0.1"))

    def tearDown(self):
        self.sim.kill()
        self.sim.wait()
        self.sim.stdout.close()

    def restore(self, data, *more):
        file = self.dir / "file.bin"
        file.write_bytes(data)
        return self.tool("tools/restore_spi.py", file, "--host", "127.0.0.1", "--port", self.port, *more)

    def test_fonts(self):
        data = FONTS.read_bytes() if FONTS.exists() else rnd.randbytes(1961984)
        before = self.flash.read_bytes()
        rc, out = self.restore(data)
        self.assertEqual(rc, 1, out)
        self.assertIn("add --yes", out)
        self.assertEqual(self.flash.read_bytes(), before)
        rc, out = self.restore(data, "--yes")
        self.assertEqual(rc, 0, out)
        self.assertIn("fw_flash.py restore", out)
        now = self.flash.read_bytes()
        self.assertEqual(now[:len(data)], data)
        self.assertEqual(now[len(data):0xFD0000], before[len(data):0xFD0000])
        rc, out = self.restore(data, "--yes")  # a second run replaces the item at address 0 again
        self.assertEqual(rc, 0, out)

    def test_whole_dump(self):
        data = bytearray(rnd.randbytes(0x200123).ljust(1 << 24, b"\xff"))
        data[0x200122] = 0
        data[0xFE0000] = 1
        rc, out = self.restore(bytes(data), "--yes")
        self.assertEqual(rc, 0, out)
        self.assertIn("WARNING: the dump has data at or above 0xfd0000", out)
        self.assertEqual(self.flash.read_bytes()[:0x200123], data[:0x200123])

    def test_refusals(self):
        self.assertIn("131072 bytes", self.restore(bytes(131072), "--yes")[1])
        self.assertIn("blank", self.restore(b"\xff" * (1 << 24), "--yes")[1])
        custom = bytearray(rnd.randbytes(1 << 22).ljust(1 << 24, b"\xff"))
        custom[0xFF4000:0xFF4004] = b"CAT1"  # a dump made with the custom firmware in use
        self.assertIn("holds the library of the custom firmware", self.restore(custom, "--yes")[1])
        import restore_spi
        real = restore_spi.ledfw.Dev

        def run(call):
            class Dev(real):
                def __del__(self):
                    self.sock.close()
            Dev.call = call
            argv, sys.argv = sys.argv, ["restore_spi.py", str(self.dir / "file.bin"), "--yes", "--host", "127.0.0.1",
                                        "--port", str(self.port)]
            restore_spi.ledfw.Dev = Dev
            try:
                with self.assertRaises(SystemExit) as e, contextlib.redirect_stdout(io.StringIO()):
                    restore_spi.main()
                return str(e.exception)
            finally:
                sys.argv, restore_spi.ledfw.Dev = argv, real
        (self.dir / "file.bin").write_bytes(bytes(1961984))
        cmd, sent = restore_spi.ledfw.CMD, []

        def read_only(dev, c, p=b""):  # as firmware built with SPI_READONLY
            if c == cmd["format"]:
                raise restore_spi.ledfw.DevError("flash error")
            return real.call(dev, c, p)

        def wrong_address(dev, c, p=b""):
            sent.append(c)
            return struct.pack("<HI", 1, 4096) if c == cmd["put_begin"] else real.call(dev, c, p)
        self.assertIn("fw_test.bin keeps it read-only", run(read_only))
        self.assertIn("start at 0x1000, not at 0", run(wrong_address))
        self.assertNotIn(cmd["put_data"], sent)

    def test_panel_test(self):
        at = ("--host", "127.0.0.1", "--port", self.port)
        self.assertEqual(self.tool("driver/ledfw.py", *at, "format", "--yes")[0], 0)
        for n in ("1", "2"):
            rc, out = self.tool("tools/panel_test.py", n, *at)
            self.assertEqual(rc, 0, out)
            self.assertIn("loops on the panel", out)
        import panel_test
        dev = panel_test.ledfw.Dev("127.0.0.1", self.port)
        panel_test.stream(dev, [(f, 1, b) for f, _, b in panel_test.rounds(1)[3]], 0.001)  # round 3 without its pauses
        dev.sock.close()
        rc, out = self.tool("tools/panel_test.py", "end", *at)
        self.assertEqual(rc, 0, out)
        self.assertIn("0 items", self.tool("driver/ledfw.py", *at, "ls")[1])


if __name__ == "__main__":
    unittest.main()

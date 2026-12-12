#!/usr/bin/env python3
"""fake_openocd.py: a small stand-in for OpenOCD + ST-Link + GD32F105, for test_tools.py. No hardware.

It takes the command line of the tools in tools/ and behaves like the parts of OpenOCD they use: the one-shot
commands of gd32f105_read.cfg, or the TCL server of gd32f105_ram.cfg. The chip is a folder, FAKE_DIR:
  flash.bin     128 KB MCU flash (erase to 0xFF in 2 KB pages, programming only an erased place)
  sram.bin      64 KB SRAM
  spi.bin       16 MB SPI flash, served by an imitation of the mailbox of tools/spi_helper (reads only)
  regs.json     {address: value} of registers; every other register reads 0
  commands.log  every command that arrived, one per line
FAKE_FAULT makes one thing go wrong: erase, verify, app, behind, boot, param (a byte of that area changes after
the verification), sram (a byte differs after load_image), slow (load_image and write_image take 2 s), spi (one
transfer of a block is damaged once), run (no program starts after a reset).
"""
import json
import os
import socket
import sys
import time
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
DIR, FAULT = os.environ["FAKE_DIR"], os.environ.get("FAKE_FAULT", "")
PAGE, MB = 2048, 0x20000F00
DHCSR, VTOR, DBG_CTL = 0xE000EDF0, 0xE000ED08, 0xE0042004


def load(name, size):
    path = os.path.join(DIR, name)
    if not os.path.exists(path):
        return bytearray(size)
    with open(path, "rb") as fh:
        return bytearray(fh.read())


class Chip:
    def __init__(self, bank):
        self.flash, self.sram = load("flash.bin", 1 << 17), load("sram.bin", 1 << 16)
        self.bank, self.fault = bank, FAULT
        self.spi = None  # loaded on demand
        self.rom = bytes(range(256)) * 72  # 18 KB in place of the GigaDevice boot ROM
        self.regs = {0xE0042000: 0x13090418, VTOR: 0x08002000}
        path = os.path.join(DIR, "regs.json")
        if os.path.exists(path):
            with open(path) as fh:
                self.regs.update({int(k, 16): v for k, v in json.load(fh).items()})
        self.pc = 0

    def save(self):
        for name, data in (("flash.bin", self.flash), ("sram.bin", self.sram)):
            with open(os.path.join(DIR, name), "wb") as fh:
                fh.write(data)

    def region(self, a, n):
        for base, mem in ((0x08000000, self.flash), (0x1FFFB000, self.rom), (0x20000000, self.sram)):
            if base <= a and a + n <= base + len(mem):
                return mem, a - base
        raise ValueError(f"Failed to access memory at {a:#010x}")

    def word(self, a):
        if a in self.regs:
            return self.regs[a]
        try:
            mem, i = self.region(a, 4)
            return int.from_bytes(mem[i:i + 4], "little")
        except ValueError:
            return 0

    def put(self, a, v):
        if 0x20000000 <= a < 0x20010000:
            i = a - 0x20000000
            self.sram[i:i + 4] = v.to_bytes(4, "little")
            if a == MB + 8 and self.pc:
                self.helper(v)
        else:
            self.regs[a] = v

    def halt(self, on):
        self.regs[DHCSR] = 1 << 17 if on else 1

    def reset(self, mode):
        self.sram[:0x1200] = bytes(0x1200)  # as the bootloader
        self.pc = 0
        self.halt(mode == "halt")
        self.regs[VTOR] = 0 if mode == "halt" else 0x08002000

    def helper(self, seq):
        """The order loop of spi_helper.c."""
        if self.spi is None:
            self.spi = load("spi.bin", 1 << 24)
        cmd, a, n = (self.word(MB + o) for o in (0x0C, 0x10, 0x14))
        if cmd == 9:
            return self.reset("run")
        d = b"SFDP" + bytes(252) if cmd == 1 else bytes(self.spi[a:a + n])
        crc = zlib.crc32(d)
        if cmd in (1, 2):
            self.sram[0x1000:0x1000 + len(d)] = d
            if cmd == 2 and a and self.fault == "spi":
                self.fault = ""
                self.sram[0x1234] ^= 1
        for o, v in ((0x2C, 0xC84018), (0x30, 0x400000), (0x20, crc), (0x24, crc), (0x38, a), (0x3C, n), (0x18, seq)):
            self.put(MB + o, v)

    def run(self, cmd):
        """One command -> its output; an exception is a Tcl error."""
        t = cmd.replace("{", " ").replace("}", " ").split()
        name = lambda s: os.path.join(os.getcwd(), s)  # noqa: E731
        if t[0] == "read_memory":
            return " ".join(f"{self.word(int(t[1], 0) + 4 * i):#x}" for i in range(int(t[3])))
        if t[0] == "mww":
            self.put(int(t[1], 0), int(t[2], 0))
        elif t[0] == "write_memory":
            for i, v in enumerate(t[3:]):
                self.put(int(t[1], 0) + 4 * i, int(v, 0))
        elif t[0] == "dump_image":
            mem, i = self.region(int(t[2], 0), int(t[3], 0))
            with open(name(t[1]), "wb") as fh:
                fh.write(mem[i:i + int(t[3], 0)])
        elif t[0] == "load_image":
            with open(name(t[1]), "rb") as fh:
                d = bytearray(fh.read())
            if self.fault == "slow":
                time.sleep(2)
            if self.fault == "sram":
                d[100] ^= 1
            mem, i = self.region(int(t[2], 0), len(d))
            mem[i:i + len(d)] = d
        elif t[0] == "halt":
            self.halt(True)
        elif t[0] == "reg":
            if t[1] == "pc" and len(t) == 3:
                self.pc = int(t[2], 0)
            return f"{t[1]} (/32): {self.pc if t[1] == 'pc' else 0:#010x}"
        elif t[0] == "resume":
            self.halt(False)
            self.regs[VTOR] = 0x20000000
            with open(os.path.join(HERE, "..", "tools", "spi_helper", "spi_helper.bin"), "rb") as fh:
                is_helper = self.sram.startswith(fh.read())
            self.put(MB if is_helper else 0x20000200, 0x53504948 if is_helper else 0x31574644)
        elif t[0] == "reset":
            if t[1] == "run" and self.fault == "run":
                raise ValueError("timed out while waiting for target")
            self.reset(t[1])
        elif t[0] == "flash" and self.bank:
            return self.flash_cmd(t[1:], name)
        elif t[0] == "verify_image" and self.bank:
            with open(name(t[1]), "rb") as fh:
                d = fh.read()
            mem, i = self.region(int(t[2], 0), len(d))
            if mem[i:i + len(d)] != d or self.fault == "verify":
                raise ValueError("checksum mismatch - contents differ")
            at = {"app": i + 100, "behind": len(self.flash) - 1, "boot": 0x100, "param": 0x1900}.get(self.fault)
            if at is not None:
                self.flash[at] ^= 1
        else:
            raise ValueError(f'invalid command name "{t[0]}"')
        return ""

    def flash_cmd(self, t, name):
        if t == ["probe", "0"]:
            return "flash 'stm32f1x' found at 0x08000000"
        if t == ["info", "0"]:
            return "#0 : stm32f1x at 0x08000000, size 0x00020000, buswidth 0, chipwidth 0\n" + \
                "\n".join(f"\t#{i:3d}: {i * 4096:#010x} (0x1000 4kB) not protected" for i in range(32))
        if t[0] == "erase_address":
            a, n = int(t[1], 0) - 0x08000000, int(t[2], 0)
            if a % PAGE or n % PAGE or not 0 <= a < a + n <= len(self.flash):
                raise ValueError("address range is not on a page boundary")
            if self.fault == "erase":
                raise ValueError("stm32x device protected")
            self.flash[a:a + n] = b"\xff" * n
        elif t[0] == "write_image":
            if self.fault == "slow":
                time.sleep(2)
            with open(name(t[1]), "rb") as fh:
                d = fh.read()
            a = int(t[2], 0) - 0x08000000
            if self.flash[a:a + len(d)] != b"\xff" * len(d):
                raise ValueError("error writing to flash: not erased")
            self.flash[a:a + len(d)] = d
        else:
            raise ValueError("wrong flash command")
        return ""


def one_shot(chip, commands):
    """The commands given with -c after gd32f105_read.cfg."""
    print("Info : STLINK V2J29S7 (API v2) VID:PID 0483:3748\nInfo : Target voltage: 3.264\n"
          "Info : SWD DPIDR 0x1ba01477\nInfo : [gd32.cpu] Cortex-M3 r2p1 processor detected")
    for c in commands:
        t = c.split()
        if t[0] == "rd":
            print("MEM", t[1], chip.run(f"read_memory {t[1]} 32 {t[2]}"))
        elif t[0] == "dump_region":
            try:
                chip.run(f"dump_image {t[1]} {t[2]} {t[3]}")
                print("DUMP", t[2], t[3], t[1])
            except ValueError as e:
                print("ERR", t[2], e)


def serve(chip, port, log):
    s = socket.socket()
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(("127.0.0.1", port))
    s.listen(1)
    c, buf, result = s.accept()[0], b"", ""
    while True:
        while b"\x1a" not in buf:
            d = c.recv(65536)
            if not d:
                return
            buf += d
        cmd, buf = buf.split(b"\x1a", 1)
        cmd, answer = cmd.decode(), ""
        if cmd == "set ::_w":
            answer = result
        elif cmd == "shutdown":
            return
        else:
            assert cmd.startswith("catch {") and cmd.endswith("} ::_w"), cmd
            cmd = cmd[7:-6]
            log.write(cmd + "\n")
            try:
                answer, result = "0", chip.run(cmd)
            except (ValueError, OSError) as e:
                answer, result = "1", str(e)
        c.sendall(answer.encode() + b"\x1a")


def main():
    args = [v for k, v in zip(sys.argv[1::2], sys.argv[2::2]) if k == "-c"]
    var = {c.split()[1]: int(c.split()[2]) for c in args if c.startswith("set ")}
    rest = [c for c in args if not c.startswith("set ")]
    chip = Chip(any(c.startswith("flash bank ") for c in rest))
    with open(os.path.join(DIR, "commands.log"), "a", buffering=1) as log:
        if "PORT" in var:
            try:
                serve(chip, var["PORT"], log)
            finally:
                chip.save()
        else:
            log.write("".join(c + "\n" for c in rest))
            one_shot(chip, rest)


if __name__ == "__main__":
    main()

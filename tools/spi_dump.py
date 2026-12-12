#!/usr/bin/env python3
"""Backs up the SPI flash of the backpack (GD25Q127C, 16 MB) over SWD. The MCU flash is not touched.

  python3 tools/spi_dump.py                 # whole dump and check (about 6 minutes at 950 kHz)
  python3 tools/spi_dump.py --resume DIR    # continue an interrupted dump in the folder DIR
  python3 tools/spi_dump.py --selftest      # no hardware: the command guard

Steps: watchdog held while the core is halted, core halted, panel dark (OE = 1), helper program
tools/spi_helper/spi_helper.bin to SRAM and start. The MCU reads every 32 KB block twice (compared byte by byte,
CRC-32), this program checks the CRC-32 after the SWD transfer and the echo of the address. At the end the MCU
computes the CRC of every 1 MB from one more, independent read, and resets itself: the installed firmware starts
again. Without commands from this program, the helper resets the MCU by itself after about 30 s.

The helper sends only read commands to the SPI flash. Every command for OpenOCD passes the guard in
swd_common.py: writes go only to SRAM, GPIOB_BOP (OE), and DBG_CTL, plus a few fixed values that silence interrupts;
the OpenOCD configuration has no flash bank.

Results: backup/<date-time>-spi/ with spi.bin, sfdp.bin, result.json, and SHA256SUMS. An unfinished dump is named
spi.part. spi.bin holds the Wi-Fi password and the device ID: do not publish it.
"""
import argparse
import hashlib
import json
import shutil
import struct
import sys
import time
import zlib
from pathlib import Path

from swd_common import (CFG, DBG_CTL, DHCSR, FWDGT_HOLD, GPIOB_BOP, ROOT, S_HALT, SILENCE, SRAM, Session, after_reset,
                        guard, new_folder, options, ready)

HELPER = ROOT / "tools" / "spi_helper" / "spi_helper.bin"
MB, BUF, BLOCK, SIZE = 0x20000F00, 0x20001000, 0x8000, 0x1000000  # mailbox and buffer: spi_helper.ld
MAGIC, JEDEC_GD25Q127C = 0x53504948, 0xC84018
FIELDS = "magic version seq cmd addr len done status crc crc2 differ jedec sr loops e_addr e_len".split()
STATUS = {1: "unknown command", 2: "bad arguments", 3: "SPI timeout", 4: "SPI flash busy (WIP)",
          5: "SPI command not allowed", 0xF0: "CPU exception"}
CUSTOM_MAGIC = (0x20000200, 0x31574644)  # debug mailbox of the custom firmware (firmware/regs.h)


class Helper:
    """Orders for the helper program through its mailbox."""

    def __init__(self, o):
        self.o, self.seq = o, 0

    def mailbox(self):
        return dict(zip(FIELDS, self.o.rd(MB, len(FIELDS))))

    def order(self, cmd, addr=0, n=0, timeout=10.0, wait=True):
        self.seq += 1
        self.o(f"write_memory {MB + 0x0C:#x} 32 {{{cmd:#x} {addr:#x} {n:#x}}}")
        self.o(f"mww {MB + 0x08:#x} {self.seq:#x}")  # seq last: the order is complete
        if not wait:
            return None
        t0 = time.time()
        while True:
            m = self.mailbox()
            if m["magic"] != MAGIC:
                raise RuntimeError("the helper program is gone from SRAM (MCU reset?)")
            if m["done"] == self.seq:
                break
            if time.time() - t0 > timeout:
                raise TimeoutError(f"order {cmd} @ {addr:#x}: no answer")
            time.sleep(0.003)
        if (m["e_addr"], m["e_len"]) != (addr, n):
            raise RuntimeError(f"echo of the arguments: {m['e_addr']:#x}/{m['e_len']:#x}")
        if m["status"]:
            raise RuntimeError(f"MCU: {STATUS.get(m['status'], m['status'])}")
        return m


def usage_map(data):
    """1 character = 64 KB: '.' only 0xFF, '0' only 0x00, '#' > 90 % data, '+' the rest; one line = 1 MB."""
    lines = []
    for mb in range(0, len(data), 1 << 20):
        z = ""
        for a in range(mb, mb + (1 << 20), 1 << 16):
            b = data[a:a + (1 << 16)]
            ff = b.count(0xFF)
            z += "." if ff == len(b) else "0" if b.count(0) == len(b) else "#" if ff < len(b) // 10 else "+"
        lines.append(f"{mb >> 20:2d} MB {z}")
    return lines


def start_helper(o, helper, entry):
    """Loads and starts the helper; the core is halted."""
    o(f"mww {GPIOB_BOP:#x} 0x80")  # OE = 1: panel dark
    for a, v in sorted(SILENCE):
        o(f"mww {a:#x} {v:#x}")
    o(f"write_memory {MB:#x} 32 {{{' '.join(['0'] * len(FIELDS))}}}")
    o(f"load_image {HELPER.name} {SRAM[0]:#x} bin")
    o(f"dump_image check.tmp {SRAM[0]:#x} {len(helper)}")
    if (o.folder / "check.tmp").read_bytes() != helper:
        raise RuntimeError("the helper program in SRAM differs from the file")
    o(f"reg pc {entry & ~1:#x}")
    o("reg xpsr 0x01000000")
    o("reg primask 1")  # else pending interrupts of the old program run before the first instruction
    o("resume")


def copy_blocks(h, part, progress, save, result):
    """Reads every block that is not in `progress` yet into the file `part`."""
    folder, t0, start_n = h.o.folder, time.time(), len(progress)
    with open(part, "r+b") as f:
        for i in range(SIZE // BLOCK):
            if str(i) in progress:
                continue
            for attempt in range(1, 7):
                try:
                    m = h.order(2, i * BLOCK, BLOCK)
                    if m["differ"] or m["crc"] != m["crc2"]:
                        raise RuntimeError(f"two reads of the SPI flash differ ({m['differ']} B)")
                    h.o(f"dump_image block.tmp {BUF:#x} {BLOCK}")
                    data = (folder / "block.tmp").read_bytes()
                    if len(data) != BLOCK or zlib.crc32(data) != m["crc"]:
                        raise RuntimeError("CRC after the SWD transfer")
                    break
                except (RuntimeError, TimeoutError) as e:
                    result["errors"].append(f"block {i} attempt {attempt}: {e}")
                    print(f"  block {i} ({i * BLOCK:#08x}) attempt {attempt}: {e}", flush=True)
                    if attempt == 6:
                        raise
                    time.sleep(0.5)
            f.seek(i * BLOCK)
            f.write(data)
            progress[str(i)] = f"{m['crc']:08x}"
            if i % 16 == 15:
                f.flush()
                save()
            if i % 32 == 31:
                dt, n = time.time() - t0, len(progress) - start_n
                left = (SIZE // BLOCK - len(progress)) * dt / max(n, 1)
                print(f"  {(i + 1) * BLOCK >> 20:2d}/16 MB  {n * BLOCK / 1000 / dt:5.1f} kB/s"
                      f"  about {left / 60:.1f} min left", flush=True)
    save()


def dump(a):
    helper = HELPER.read_bytes()
    entry = struct.unpack_from("<II", helper)[1]
    if not (len(helper) <= MB - SRAM[0] and entry & 1 and SRAM[0] < entry < SRAM[0] + len(helper)):
        sys.exit("spi_helper.bin looks wrong (build it: tools/spi_helper/build.sh)")
    ready(a.openocd)  # before a folder is made
    if a.resume:
        folder = Path(a.resume).resolve()
        if not (folder / "spi.part").is_file():
            sys.exit(f"{folder}: no spi.part here, nothing to continue")
        if (folder / "spi.part").stat().st_size != SIZE:
            sys.exit(f"{folder / 'spi.part'} does not have {SIZE} bytes: start a new dump")
    else:
        folder = new_folder("spi")
    part, progress_file = folder / "spi.part", folder / "progress.json"
    try:
        progress = json.loads(progress_file.read_text())
    except (FileNotFoundError, ValueError):  # a new dump, or the tool ended while it wrote the file: read everything
        progress = {}
    if not part.exists():
        with open(part, "wb") as f:
            f.truncate(SIZE)
    shutil.copyfile(HELPER, folder / HELPER.name)
    w = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "khz": a.khz, "errors": [],
         "helper_sha256": hashlib.sha256(helper).hexdigest()}
    print(f"Results: {folder}")

    def save():
        progress_file.write_text(json.dumps(progress))

    try:
        with Session(a.openocd, a.khz, folder, "openocd_spi.log") as o:
            h, state, dbg = Helper(o), "start", o.rd(DBG_CTL)[0]
            w["dbg_ctl_before"] = f"{dbg:#010x}"
            if o.rd(CUSTOM_MAGIC[0])[0] == CUSTOM_MAGIC[1]:
                print("NOTE: the custom firmware is running: this dump holds its library, not the original content. "
                      "Disconnect every computer from its Wi-Fi: packets can disturb the transfer.")
            try:
                o(f"mww {DBG_CTL:#x} {dbg | FWDGT_HOLD:#x}")
                o("halt")
                state = "halted"
                if not o.rd(DHCSR)[0] & S_HALT:
                    raise RuntimeError("the core did not halt")
                start_helper(o, helper, entry)
                state = "helper"
                for _ in range(100):
                    if h.mailbox()["magic"] == MAGIC:
                        break
                    time.sleep(0.03)
                else:
                    raise RuntimeError("the helper program did not start")

                m = h.order(1)
                o(f"dump_image sfdp.bin {BUF:#x} 256")
                sfdp = (folder / "sfdp.bin").read_bytes()
                w.update(jedec=f"{m['jedec']:06x}", sr1=f"{m['sr'] & 0xFF:#04x}", sr2=f"{m['sr'] >> 8 & 0xFF:#04x}",
                         sr3=f"{m['sr'] >> 16 & 0xFF:#04x}",
                         sfdp_ok=zlib.crc32(sfdp) == m["crc"] and sfdp[:4] == b"SFDP")
                print(f"JEDEC {w['jedec']}, SR1-3 {w['sr1']} {w['sr2']} {w['sr3']}, "
                      f"SFDP {'OK' if w['sfdp_ok'] else 'ERROR'}")
                if m["jedec"] != JEDEC_GD25Q127C:
                    raise RuntimeError("the JEDEC ID is not that of a GD25Q127C (C84018)")

                t0 = time.time()
                for rnd in range(3):
                    copy_blocks(h, part, progress, save, w)
                    data = part.read_bytes()
                    bad = []
                    for k in range(SIZE >> 20):  # independent read: the MCU computes the CRC of every 1 MB
                        m = h.order(3, k << 20, 1 << 20, timeout=60)
                        if m["crc"] != zlib.crc32(data[k << 20:(k + 1) << 20]):
                            bad.append(k)
                    w[f"check_round{rnd + 1}"] = f"{16 - len(bad)}/16 MB match" + (f", bad: {bad}" if bad else "")
                    print(f"Check (third read, CRC of 16 x 1 MB): {w[f'check_round{rnd + 1}']}")
                    if not bad:
                        break
                    for k in bad:
                        for i in range(k * 32, k * 32 + 32):
                            progress.pop(str(i), None)
                    save()
                else:
                    raise RuntimeError("the check failed in 3 rounds")

                w["seconds"] = round(time.time() - t0, 1)
                w["sha256"] = hashlib.sha256(data).hexdigest()
                w["map_64k"] = usage_map(data)
                part.rename(folder / "spi.bin")
                (folder / "SHA256SUMS").write_text(f"{w['sha256']}  spi.bin\n"
                                                   f"{hashlib.sha256(sfdp).hexdigest()}  sfdp.bin\n")
                h.order(9, wait=False)  # system reset from the helper program
                state = "reset"
                w["after_reset"] = after_reset(o)
                if not w["after_reset"]:
                    raise RuntimeError(f"the dump is complete ({folder / 'spi.bin'}), but the installed firmware did "
                                       "not start after the reset: switch the backpack off and on")
                state = "done"
                print(f"Reset: the installed firmware runs ({w['after_reset']}).")
            finally:
                if state in ("halted", "helper", "reset"):
                    print(f"Cleaning up after an error (state: {state}): system reset", flush=True)
                    try:
                        if state == "helper":
                            h.order(9, wait=False)
                            w["after_reset"] = after_reset(o)
                        if state != "helper" or not w.get("after_reset"):
                            o("reset run")
                            w["after_reset"] = after_reset(o)
                        print(f"  after the reset: {w.get('after_reset')}")
                    except Exception as e:  # noqa: BLE001 - cleaning up: as good as possible
                        print(f"  the reset failed ({e}); the helper program resets the MCU by itself after about "
                              "30 s, switching the backpack off and on does the same")
                try:
                    o(f"mww {DBG_CTL:#x} {dbg:#x}")
                except Exception as e:  # noqa: BLE001
                    print(f"  DBG_CTL not restored: {e}")
    finally:
        for t in ("block.tmp", "check.tmp"):
            (folder / t).unlink(missing_ok=True)
        (folder / "result.json").write_text(json.dumps(w, indent=1) + "\n")
        if part.exists():
            print(f"Not finished. Continue with: python3 tools/spi_dump.py --resume \"{folder}\"")
    for t in (HELPER.name, CFG.name, progress_file.name):  # only needed to continue
        (folder / t).unlink(missing_ok=True)
    print("\n".join(w["map_64k"]))
    print(f"SHA256 {w['sha256']}  ({folder / 'spi.bin'})")
    print("PRIVATE: spi.bin holds the Wi-Fi password and the device ID. Do not publish it.")


def selftest():
    folder = HELPER.parent
    good = ["read_memory 0x08000000 32 4", "halt", "resume", "reg pc", "reg pc 0x20000150",
            "reg xpsr 0x01000000", "reg primask 1", "mww 0xe000e180 0xffffffff", "mww 0xe000e010 0",
            "mww 0x40010c10 0x80", "mww 0xe000ed0c 0x05fa0302", "mww 0xe0042004 0x107", "mww 0x20000f08 0x1",
            "write_memory 0x20000f0c 32 {0x2 0x0 0x8000}", "dump_image block.tmp 0x20001000 32768",
            "load_image spi_helper.bin 0x20000000 bin", "reset run", "reset halt", "shutdown"]
    bad = ["mww 0x08000000 0", "mww 0x08002000 0", "mww 0x40022004 0x45670123", "mww 0x1ffff800 0",
           "mww 0x2000fffd 0", "write_memory 0x2000fff8 32 {1 2 3}", "load_image spi_helper.bin 0x2000ff00 bin",
           "load_image spi_helper.bin 0x08000000 bin", "flash erase_sector 0 0 0", "program x.bin",
           "reset", "reset init", "reg primask 0", "reg control 2", "mww 0xe000e100 0xffffffff",
           "mww 0xe000e010 7", "mww 0xe000ed04 0x10000000", "mww 0xe000ed0c 0x05fa0004", "mww 0xe000ed0c 0x05fa0001",
           "mww 0xe000ed0c 0x05fa0006", "reg sp 0", "mwb 0x20000000 0", "dump_image /tmp/x 0 4",
           "stm32f1x unlock 0", "write_memory 0x40022004 32 {0x45670123}", "halt; mww 0x40022004 1",
           "read_memory [mww 0x40022004 1] 32 1", "halt mww", ""]
    for c in good:
        guard(c, folder)
    for c in bad:
        try:
            guard(c, folder)
        except (PermissionError, IndexError, ValueError):
            continue
        sys.exit(f"selftest: the guard let {c!r} pass")
    assert usage_map(b"\xff" * (1 << 20))[0].endswith("." * 16)
    print(f"selftest OK ({len(good)} commands allowed, {len(bad)} refused)")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], epilog=__doc__.split("\n\n", 1)[1],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--resume", metavar="DIR")
    ap.add_argument("--selftest", action="store_true")
    options(ap)
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    try:
        dump(a)
    except (RuntimeError, OSError, KeyboardInterrupt) as e:  # TimeoutError and PermissionError are OSErrors
        sys.exit(f"spi_dump: {str(e) or 'interrupted'}")


if __name__ == "__main__":
    main()

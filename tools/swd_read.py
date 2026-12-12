#!/usr/bin/env python3
"""Reads the GD32F105 of the backpack over SWD (ST-Link V2 + OpenOCD). READ ONLY.

  python3 tools/swd_read.py probe        # ST-Link only, no board needed: version and target voltage
  python3 tools/swd_read.py id           # chip ID, option bytes, read protection; reads no program flash
  python3 tools/swd_read.py registers    # registers of the running program compared with the FACTORY firmware
  python3 tools/swd_read.py dump         # id first; then the flash twice (compared), the boot ROM, and SRAM
  python3 tools/swd_read.py --selftest   # no hardware

Options: --hla (ST-Link firmware older than V2J24), --khz N (SWD clock, default 100: with wires pressed into the
open holes of J4, 480 kHz did not connect), --openocd PATH (default: the variable OPENOCD, then PATH).

Results: backup/<date-time>-<stage>/, for "dump" backup/<date-time>-mcu/ with flash.bin (128 KB), bootrom.bin,
sram.bin, result.json, and SHA256SUMS. They hold private data (Wi-Fi password, device ID, chip ID) and code of
other vendors: do not publish them.

The core is neither halted nor reset, and no memory or peripheral register is written (OpenOCD itself only switches
the debug unit of the core on): only commands on the ALLOWED list reach OpenOCD, and its configuration is checked for
write commands and has no "flash bank".
"""
import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from swd_common import ROOT, find_openocd, is_custom, new_folder

CFG = ROOT / "tools" / "openocd" / "gd32f105_read.cfg"
ALLOWED = {"set", "init", "rd", "dump_region", "shutdown"}
FORBIDDEN_IN_CFG = re.compile(r"^\s*(flash\s+bank|mww|mwh|mwb|mmw|halt|reset\s|reset$|load_image|program)", re.M)

# Stage id: nothing from the main flash (with read protection on, reading it ends in a bus error).
# UM = GD32F10x User Manual Rev 3.0.
ID = [
    ("DBG_ID", 0xE0042000, 1),
    ("DBG_CTL", 0xE0042004, 1),
    ("CPUID", 0xE000ED00, 1),
    ("DHCSR", 0xE000EDF0, 1),
    ("DENSITY", 0x1FFFF7E0, 1),       # [31:16] SRAM KB, [15:0] flash KB (UM p. 42)
    ("UID", 0x1FFFF7E8, 3),
    ("OPTION_BYTES", 0x1FFFF800, 4),  # byte 0 = SPC: 0xA5 = no read protection (UM p. 51)
    ("FMC_OBSTAT", 0x4002201C, 1),    # bit 1 = SPC, bit 0 = OBERR (UM p. 61)
    ("FMC_WP", 0x40022020, 1),
    ("FMC_CTL0", 0x40022010, 1),
    ("RCU_RSTSCK", 0x40021024, 1),
]

# Stage registers: (name, address, value with the factory firmware running or None, compare mask). The values were
# read on one board EX-YW-V01S02 with the factory firmware EXYW-A V2.7.4. Left out: DATA and STAT of USART and SPI
# (reading them changes flags).
REGISTERS = [
    ("RCU_CTL", 0x40021000, 0x0F030083, 0xFFFF00FF),
    ("RCU_CFG0", 0x40021004, 0x001D040A, ~0),
    ("RCU_CFG1", 0x4002102C, 0x00010814, ~0),
    ("RCU_AHBEN", 0x40021014, 0x00000015, ~0),
    ("RCU_APB2EN", 0x40021018, 0x0000181D, ~0),
    ("RCU_APB1EN", 0x4002101C, 0x18060001, ~0),
    ("RCU_BDCTL", 0x40021020, 0x00000001, ~0),    # LXTAL switched on, never stable: no 32 kHz crystal
    ("FMC_WS", 0x40022000, 0x00000002, 0x7),
    ("PMU_CTL", 0x40007000, 0x00000170, ~0),
    ("AFIO_PCF0", 0x40010004, 0x02000000, ~0),    # JTAG off, SWD on
    ("GPIOA_CTL0", 0x40010800, 0xB8B34B48, ~0),
    ("GPIOA_CTL1", 0x40010804, 0x88844443, ~0),
    ("GPIOB_CTL0", 0x40010C00, 0x33333444, ~0),
    ("GPIOB_CTL1", 0x40010C04, 0x44444B33, ~0),
    ("GPIOC_CTL0", 0x40011000, 0x33333333, ~0),
    ("GPIOC_CTL1", 0x40011004, 0x44443333, ~0),
    ("GPIOD_CTL0", 0x40011400, None, 0),
    ("GPIOA_ISTAT", 0x40010808, None, 0),
    ("GPIOA_OCTL", 0x4001080C, None, 0),
    ("GPIOB_ISTAT", 0x40010C08, None, 0),
    ("GPIOB_OCTL", 0x40010C0C, None, 0),
    ("GPIOC_ISTAT", 0x40011008, None, 0),
    ("GPIOC_OCTL", 0x4001100C, 0x00000000, 0x0E30),
    ("TIMER0_CTL0", 0x40012C00, 0x00000001, ~0),
    ("TIMER0_DMAINTEN", 0x40012C0C, 0x00000001, ~0),
    ("TIMER0_PSC", 0x40012C28, 0x0000006B, ~0),
    ("TIMER0_CAR", 0x40012C2C, 0x0000003E, ~0),   # row slot of 63 us
    ("TIMER1_CTL0", 0x40000000, None, 0),
    ("TIMER1_DMAINTEN", 0x4000000C, 0x00000001, ~0),
    ("TIMER1_PSC", 0x40000028, 0x0000006B, ~0),
    ("TIMER1_CAR", 0x4000002C, 0x000003E8, ~0),
    ("SYST_CSR", 0xE000E010, None, 0),
    ("SYST_RVR", 0xE000E014, None, 0),
    ("SCB_VTOR", 0xE000ED08, 0x08002000, ~0),
    ("SCB_AIRCR", 0xE000ED0C, 0xFA050300, ~0),
    ("SCB_SHPR3", 0xE000ED20, 0x00000000, 0xFF000000),
    ("SCB_CFSR", 0xE000ED28, None, 0),
    ("SCB_HFSR", 0xE000ED2C, None, 0),
    ("NVIC_ISER0", 0xE000E100, 0x12000002, ~0),
    ("NVIC_ISER1", 0xE000E104, 0x000000C0, ~0),
    ("NVIC_ISER2", 0xE000E108, None, 0),
    ("NVIC_IPR0", 0xE000E400, 0x00000000, ~0),
    ("NVIC_IPR6", 0xE000E418, 0x0000F000, ~0),
    ("NVIC_IPR7", 0xE000E41C, 0x000000E0, ~0),
    ("NVIC_IPR9", 0xE000E424, 0x10100000, ~0),
    ("EXTI_INTEN", 0x40010400, 0x00010000, ~0),
    ("EXTI_RTEN", 0x40010408, 0x00010000, ~0),
    ("USART0_BAUD", 0x40013808, None, 0),
    ("USART0_CTL0", 0x4001380C, None, 0),
    ("USART1_BAUD", 0x40004408, 0x000000EA, ~0),  # 230400; 0x1D5 (115200) during the Wi-Fi start
    ("USART1_CTL0", 0x4000440C, 0x0000202C, ~0x80),
    ("USART2_BAUD", 0x40004808, 0x000001D5, ~0),
    ("USART2_CTL0", 0x4000480C, 0x0000202C, ~0x80),
    ("SPI0_CTL0", 0x40013000, 0x00000357, ~0),
    ("SPI0_CTL1", 0x40013004, 0x00000003, ~0),
    ("SPI0_CRCPOLY", 0x40013010, 0x00000007, ~0),
    ("DMA0_CH1CTL", 0x4002001C, None, 0),
    ("DMA0_CH1PADDR", 0x40020024, 0x4001300C, ~0),
    ("DMA0_CH2CTL", 0x40020030, None, 0),
    ("DMA0_CH2PADDR", 0x40020038, 0x4001300C, ~0),
    ("FWDGT_PSC", 0x40003004, 0x00000006, ~0),
    ("FWDGT_RLD", 0x40003008, 0x0000061A, ~0),
    ("RTC_CTL", 0x40002804, None, 0),
    ("RTC_DIVL", 0x40002814, None, 0),
    ("RTC_CNTH", 0x40002818, None, 0),
    ("RTC_CNTL", 0x4000281C, None, 0),
]
BKP = [("BKP_DATA0_9", 0x40006C04, 10), ("BKP_DATA10_41", 0x40006C40, 32)]

RESET_FLAGS = {26: "NRST pin", 27: "power-on", 28: "software", 29: "watchdog FWDGT", 30: "watchdog WWDGT",
               31: "low-power mode"}
RTC_SOURCE = {0: "none", 1: "LXTAL 32.768 kHz", 2: "IRC40K (RC)", 3: "HXTAL/128"}


def openocd(a, folder, stage, commands, timeout=120):
    """Runs OpenOCD in the results folder; returns everything it printed."""
    for k in commands:
        if k.split()[0] not in ALLOWED:
            raise SystemExit(f"STOP: not on the list of allowed commands: {k!r}")
    if FORBIDDEN_IN_CFG.search(CFG.read_text(encoding="utf-8")):
        raise SystemExit("STOP: the configuration contains a write or reset command")
    program = find_openocd(a.openocd)
    shutil.copyfile(CFG, folder / CFG.name)
    args = [program, "-c", f"set KHZ {a.khz}"]
    if a.hla:
        args += ["-c", "set HLA 1"]
    args += ["-f", CFG.name]
    for k in commands:
        args += ["-c", k]
    out = folder / f"openocd_{stage}.log"
    with open(out, "wb") as f:
        try:
            subprocess.run(args, cwd=folder, stdout=f, stderr=subprocess.STDOUT, timeout=timeout)
        except subprocess.TimeoutExpired:
            f.write(f"\nTIMEOUT after {timeout} s\n".encode())
    return out.read_text(encoding="utf-8", errors="replace")


def parse(text):
    w = {"mem": {}, "err": {}, "dump": {}, "errors": []}
    for pattern, key in ((r"STLINK (V\d+J\d+\S*)", "stlink"), (r"Target voltage: ([\d.]+)", "voltage"),
                         (r"DPIDR (0x[0-9a-fA-F]+)", "dpidr"), (r"(Cortex-M\d+\S* r\dp\d)", "core")):
        m = re.search(pattern, text)
        w[key] = m.group(1) if m else None
    for line in text.splitlines():
        t = line.split()
        if len(t) >= 3 and t[0] == "MEM":
            w["mem"][int(t[1], 16)] = [int(x, 0) for x in t[2:]]
        elif len(t) >= 2 and t[0] == "ERR":
            w["err"][int(t[1], 16)] = " ".join(t[2:])
        elif len(t) == 4 and t[0] == "DUMP":
            w["dump"][int(t[1], 16)] = t[3]
        elif line.startswith("Error") or "TIMEOUT" in line:
            w["errors"].append(line.strip())
    return w


def read_commands(regs):
    return ["init"] + [f"rd 0x{a:08x} {n}" for _, a, n in regs] + ["shutdown"]


def protection(mem):
    """True = read protection on, False = off, None = unknown (not read, or the two sources disagree)."""
    obstat, ob = mem.get(0x4002201C), mem.get(0x1FFFF800)
    if obstat is None:
        return None
    spc = bool(obstat[0] & 2)
    if ob is not None and ((ob[0] & 0xFF) != 0xA5) != spc:
        return None
    return spc


def connected(w):
    if not w["stlink"]:
        print("No ST-Link found on USB (or another program holds it; on Linux: no permission, see the udev rules of "
              "OpenOCD).")
        return False
    print(f"ST-Link {w['stlink']}, target voltage input: {w['voltage']} V")
    if not w["core"] and not w["mem"]:
        print("No connection to the MCU. Check the wires GND, SWCLK, and SWDIO, and that the backpack is on.")
        for b in w["errors"][:4]:
            print("  ", b)
        return False
    print(f"MCU core: {w['core']}, DPIDR {w['dpidr']}")
    return True


def stage_probe(folder, a):
    w = parse(openocd(a, folder, "probe", ["init", "shutdown"]))
    if not w["stlink"]:
        print("No ST-Link found. Check the USB adapter and that the LED of the ST-Link is on. On Linux, also check the "
              "udev rules of OpenOCD.")
        for b in w["errors"][:4]:
            print("  ", b)
        return w, False
    j = re.search(r"J(\d+)", w["stlink"])
    print(f"ST-Link OK: firmware {w['stlink']}, target voltage input {w['voltage']} V "
          "(a clone may measure its own 3.3 V here: this says nothing about the backpack).")
    if j and int(j.group(1)) < 24 and not a.hla:
        print("This ST-Link firmware is older than V2J24: add the option --hla to the next commands.")
    print("Without a connected board, errors about the target are normal.")
    return w, True


def stage_id(folder, a):
    w = parse(openocd(a, folder, "id", read_commands(ID)))
    if not connected(w):
        return w, None
    m = w["mem"]
    for name, addr, _ in ID:
        if name == "UID":
            print(f"{name:13s} 0x{addr:08x}  (unique to your chip: only in result.json)")
            continue
        v = m.get(addr)
        print(f"{name:13s} 0x{addr:08x}  "
              + (" ".join(f"0x{x:08x}" for x in v) if v else f"ERROR {w['err'].get(addr, '')}"))
    if m.get(0x1FFFF7E0):
        d = m[0x1FFFF7E0][0]
        print(f"Memory: flash {d & 0xFFFF} KB, SRAM {d >> 16} KB")
    if m.get(0x40021024):
        r = m[0x40021024][0]
        print("Reset causes since power-on:", ", ".join(o for b, o in RESET_FLAGS.items() if r >> b & 1) or "none")
    spc = protection(m)
    print({False: "RESULT: read protection is off (SPC = 0xA5). A dump is possible.",
           True: "RESULT: READ PROTECTION IS ON. Switch the backpack off; no dump is made.",
           None: "RESULT: the state of the read protection is unknown. No dump is made."}[spc])
    return w, spc


def stage_registers(folder, a):
    regs = [(n, addr, 1) for n, addr, _, _ in REGISTERS] + BKP
    w = parse(openocd(a, folder, "registers", read_commands(regs)))
    if not connected(w):
        return w, False
    print("Compared with the FACTORY firmware EXYW-A V2.7.4, read on one board with the Wi-Fi ready.\n"
          "With another program running (the custom firmware), many values differ: that is not a fault.")
    m, same, different = w["mem"], 0, []
    for name, addr, want, mask in REGISTERS:
        v = m.get(addr, [None])[0]
        if v is None:
            print(f"{name:16s} 0x{addr:08x}  ERROR {w['err'].get(addr, '')}")
            continue
        if want is None:
            note = ""
        elif (v & mask) == (want & mask):
            note, same = "= factory", same + 1
        else:
            note = f"differs, factory 0x{want:08x}"
            different.append(name)
        print(f"{name:16s} 0x{addr:08x}  0x{v:08x}  {note}")
    for name, addr, _ in BKP:
        v = m.get(addr)
        print(f"{name:16s} 0x{addr:08x}  " + (" ".join(f"{x & 0xFFFF:04x}" for x in v) if v else "ERROR"))
    bd = m.get(0x40021020, [None])[0]
    if bd is not None:
        print(f"RTC clock: {RTC_SOURCE[bd >> 8 & 3]}, RTC {'on' if bd >> 15 & 1 else 'off'}, "
              f"32 kHz crystal {'running' if bd & 2 else 'not running'}")
    car = m.get(0x40012C2C, [None])[0]
    if car is not None and m.get(0x40012C28, [None])[0] == 0x6B:
        print(f"Row slot {car + 1} us; with the factory display method (32 rows x 6 slots) the refresh rate is about "
              f"{1e6 / (192 * (car + 1)):.0f} Hz")
    if m.get(0x40021004, [None])[0] == 0x001D040A:  # APB1 = 54 MHz, APB2 = 108 MHz
        for name, addr, clock in (("USART0", 0x40013808, 108e6), ("USART1", 0x40004408, 54e6),
                                  ("USART2", 0x40004808, 54e6)):
            v = m.get(addr, [0])[0]
            if v:
                print(f"{name}: {clock / v:.0f} baud")
    print(f"Same as the factory firmware: {same}, different: {len(different)} {different or ''}")
    return w, True


def stage_dump(folder, a):
    wid, spc = stage_id(folder, a)
    if spc is not False:
        print("No dump: read protection is on or unknown.")
        return {"id": wid}, False
    d = wid["mem"].get(0x1FFFF7E0, [0x00400080])[0]  # not read: 64 KB SRAM, 128 KB flash
    flash = (d & 0xFFFF if 16 <= (d & 0xFFFF) <= 1024 else 128) * 1024
    sram = (d >> 16 if 16 <= (d >> 16) <= 96 else 64) * 1024
    regions = [("flash-read1.bin", 0x08000000, flash), ("flash-read2.bin", 0x08000000, flash),
               ("bootrom.bin", 0x1FFFB000, 0x4800), ("sram.bin", 0x20000000, sram)]
    print("Reading the flash twice, the boot ROM, and SRAM ...", flush=True)
    t0 = time.time()
    w = parse(openocd(a, folder, "dump", ["init"] + [f"dump_region {p} 0x{addr:08x} {n}" for p, addr, n in regions]
                      + ["shutdown"], timeout=600))
    print(f"Time: {time.time() - t0:.1f} s")
    good = True
    for p, addr, n in regions:
        f = folder / p
        ok = f.exists() and f.stat().st_size == n
        good = good and ok
        print(f"{p:16s} 0x{addr:08x} {n:7d} B  {'OK' if ok else 'ERROR ' + w['err'].get(addr, '')}")
    f1, f2 = folder / "flash-read1.bin", folder / "flash-read2.bin"
    if good and f1.read_bytes() == f2.read_bytes():  # flash.bin exists only when both reads agree
        f1.rename(folder / "flash.bin")
        f2.unlink()
        print("The two reads of the flash are identical: saved as flash.bin")
        b = (folder / "flash.bin").read_bytes()
        for off in (0, 0x2000):
            sp, pc = int.from_bytes(b[off:off + 4], "little"), int.from_bytes(b[off + 4:off + 8], "little")
            print(f"Vectors at 0x{0x08000000 + off:08x}: SP 0x{sp:08x}, reset 0x{pc:08x}")
        names = sorted({m.decode() for m in re.findall(rb"EXYW[-\w#]{0,24}|V\d\.\d\.\d{1,2}[#\w]{0,8}", b)})
        print("Version strings:", names[:12])
        if is_custom(b[0x2000:]):
            print("NOTE: the custom firmware is installed: this is NOT a backup of the factory firmware (its version "
                  "strings remain in the flash behind the custom image).")
    else:
        good = False
        print("NO VALID BACKUP: the reads are incomplete or differ. Check the wires and repeat with a lower --khz.")
    files = [p for p in ("flash.bin", "bootrom.bin", "sram.bin") if (folder / p).exists()]
    (folder / "SHA256SUMS").write_text(
        "".join(f"{hashlib.sha256((folder / p).read_bytes()).hexdigest()}  {p}\n" for p in files))
    return {"id": wid, "dump": w}, good


def to_json(o):
    if isinstance(o, dict):
        return {(f"0x{k:08x}" if isinstance(k, int) else k): to_json(v) for k, v in o.items()}
    if isinstance(o, list):
        return [f"0x{x:08x}" if isinstance(x, int) else to_json(x) for x in o]
    return o


def selftest():
    sample = ("Info : STLINK V2J37S7 (API v2) VID:PID 0483:3748\nInfo : Target voltage: 3.241\n"
              "Info : SWD DPIDR 0x1ba01477\nInfo : [gd32.cpu] Cortex-M3 r2p1 processor detected\n"
              "MEM 0x1ffff800 0xff5aa5 0xff00ff 0xff00ff 0xff00ff\nMEM 0x4002201c 0x3fffffc\n"
              "ERR 0x08000000 Failed to read memory at 0x08000000\nDUMP 0x20000000 65536 sram.bin\n"
              "Error: init mode failed (unable to connect to the target)\n")
    w = parse(sample)
    assert w["stlink"] == "V2J37S7" and w["voltage"] == "3.241" and w["core"] == "Cortex-M3 r2p1", w
    assert w["mem"][0x1FFFF800] == [0xFF5AA5, 0xFF00FF, 0xFF00FF, 0xFF00FF]
    assert w["err"][0x08000000].startswith("Failed") and w["dump"][0x20000000] == "sram.bin"
    assert len(w["errors"]) == 1
    assert protection(w["mem"]) is False
    assert protection({0x4002201C: [0x2], 0x1FFFF800: [0xFF00CC33]}) is True
    assert protection({0x4002201C: [0x2], 0x1FFFF800: [0xFF5AA5]}) is None  # contradiction = unknown
    assert protection({}) is None
    assert not FORBIDDEN_IN_CFG.search(CFG.read_text(encoding="utf-8"))
    assert FORBIDDEN_IN_CFG.search("flash bank x stm32f1x 0x08000000 0 0 0 t\n")
    try:
        openocd(None, Path("."), "x", ["mww 0x40022010 0"])
    except SystemExit as e:
        assert "not on the list" in str(e)
    else:
        raise AssertionError("the guard did not stop a write")
    print("selftest OK")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], epilog=__doc__.split("\n\n", 1)[1],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("stage", nargs="?", choices=["probe", "id", "registers", "dump"])
    ap.add_argument("--hla", action="store_true", help="for ST-Link firmware older than V2J24")
    ap.add_argument("--khz", type=int, default=100, choices=[5, 15, 25, 50, 100, 125, 240, 480, 950, 1800, 4000],
                    help="SWD clock (default 100)")
    ap.add_argument("--openocd", metavar="PATH", help="the OpenOCD program (default: $OPENOCD, then PATH)")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    if not a.stage:
        ap.error("give a stage")
    find_openocd(a.openocd)  # before a folder is made
    folder = new_folder("mcu" if a.stage == "dump" else a.stage)
    result, ok = {"probe": stage_probe, "id": stage_id, "registers": stage_registers,
                  "dump": stage_dump}[a.stage](folder, a)
    (folder / "result.json").write_text(json.dumps(
        to_json({"stage": a.stage, "time": time.strftime("%Y-%m-%d %H:%M:%S"), a.stage: result}), indent=1) + "\n")
    print(f"Results: {folder}")
    if a.stage == "dump":
        print("PRIVATE: sram.bin holds the Wi-Fi password and the device ID, flash.bin can hold settings, and "
              "result.json holds the ID of your chip. Do not publish these files.")
    elif a.stage == "id":
        print("PRIVATE: result.json and the log hold the unique ID of your chip. Do not publish them.")
    if (a.stage == "id" and ok is None) or (a.stage != "id" and not ok):
        sys.exit(1)


if __name__ == "__main__":
    main()

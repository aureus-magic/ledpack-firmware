#!/usr/bin/env python3
"""Runs the custom firmware from the SRAM of the GD32F105 over SWD. The MCU flash is not touched.

  python3 tools/fw_ram.py start            # firmware/prebuilt/fw_test.bin: takes over the Wi-Fi of the factory
                                           # firmware (name and password stay), SPI flash read-only
  python3 tools/fw_ram.py start IMAGE      # another SRAM image: fw_ram.bin (own Wi-Fi LEDPACK-xxxx; it can WRITE
                                           # to the SPI flash), fw_probe.bin (for tools/panel_probe.py)
  python3 tools/fw_ram.py status           # refresh rate, Wi-Fi state, and counters of the running custom firmware
  python3 tools/fw_ram.py reset            # system reset: the installed firmware starts again

start: reset and halt, image to 0x20000000, read back and compare, run. The program lives until a reset or until
the power goes off; then the installed firmware starts. "status" also works with the installed custom firmware.
Every command for OpenOCD passes the guard in swd_common.py: writes go only to SRAM, GPIOB_BOP, and DBG_CTL, plus a
few fixed values that silence interrupts.
Log: backup/logs/openocd_ram.log.
"""
import argparse
import struct
import sys
import time

from swd_common import DHCSR, ROOT, S_HALT, Session, after_reset, load, options

# The debug mailbox of the custom firmware: dbg_t in firmware/regs.h
DBG, DBG_MAGIC = 0x20000200, 0x31574644
FIELDS = ("magic version status net_state frames hz_x10 late loops rx_bytes rx_drop rx_pkts tx_bytes uart_err "
          "net_restarts at_fail flash_err fault_pc fault_ipsr fault_cfsr reset_cause ping_miss").split()
STATUS = {1: "running", 2: "factory clock kept", 4: "clock set to 108 MHz", 8: "CLOCK ERROR (8 MHz)",
          16: "FAULT", 32: "SPI flash read-only"}
NET = {0: "module reset", 1: "module start", 2: "baud change", 3: "AT", 4: "WLMODE", 5: "WLAPPARAM", 6: "NWKCUDP",
       7: "taking over (230400)", 8: "taking over: baud change", 9: "ready"}
DEFAULT = ROOT / "firmware" / "prebuilt" / "fw_test.bin"


def read_dbg(o):
    w = o.rd(DBG, len(FIELDS) + 8)
    d = dict(zip(FIELDS, w))
    d["last_line"] = struct.pack("<8I", *w[len(FIELDS):]).split(b"\0")[0].decode("ascii", "replace")
    return d


def show(d):
    if d["magic"] != DBG_MAGIC:
        print(f"the custom firmware is not running (magic {d['magic']:#010x})")
        return
    st = ", ".join(v for k, v in STATUS.items() if d["status"] & k)
    print(f"firmware {d['version'] >> 8}.{d['version'] & 255}: {st}; reset cause {d['reset_cause']:#010x}")
    print(f"panel: {d['hz_x10'] / 10:.1f} Hz, frames {d['frames']}, late shifts {d['late']}, loops {d['loops']}")
    print(f"Wi-Fi: {NET.get(d['net_state'], d['net_state'])}; received {d['rx_bytes']} B, {d['rx_pkts']} packets, "
          f"{d['rx_drop']} dropped; sent {d['tx_bytes']} B; UART errors {d['uart_err']}; restarts {d['net_restarts']} "
          f"(failed starts {d['at_fail']}, checks without an answer {d['ping_miss']}); last line {d['last_line']!r}")
    print(f"SPI flash: errors {d['flash_err']}"
          + (f"; FAULT pc {d['fault_pc']:#010x} ipsr {d['fault_ipsr']} cfsr {d['fault_cfsr']:#x}"
             if d["status"] & 16 else ""))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], epilog=__doc__.split("\n\n", 1)[1],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=["start", "status", "reset"])
    ap.add_argument("image", nargs="?", default=str(DEFAULT))
    options(ap)
    a = ap.parse_intermixed_args()  # IMAGE may follow the options
    try:
        with Session(a.openocd, a.khz) as o:
            if a.action == "start":
                load(o, a.image)
                for _ in range(100):
                    if o.rd(DBG)[0] == DBG_MAGIC:
                        break
                    time.sleep(0.03)
                else:
                    sys.exit('the program did not answer (no magic word); "python3 tools/fw_ram.py reset" starts the '
                             "installed firmware again")
                time.sleep(2.5)  # the refresh rate is measured once a second; Wi-Fi start
                show(read_dbg(o))
            elif a.action == "status":
                if o.rd(DHCSR)[0] & S_HALT:  # the mailbox would still hold the values of the stopped program
                    sys.exit('the core is halted, no program runs; "python3 tools/fw_ram.py reset" starts the '
                             "installed firmware")
                show(read_dbg(o))
            else:
                o("reset run")
                r = after_reset(o)
                print(f"after the reset: {r}" if r else "the installed firmware did not start within 6 s")
                sys.exit(not r)
    except (RuntimeError, OSError, KeyboardInterrupt) as e:
        sys.exit(f"fw_ram: {str(e) or 'interrupted'}")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Landing probe for the panel shift (disp.c built with -DPROBE: firmware/prebuilt/fw_probe.bin, run from SRAM).

  python3 tools/fw_ram.py start firmware/prebuilt/fw_probe.bin
  python3 tools/panel_probe.py [P:PH ...] [--quiet 5] [--flood 10]
  python3 tools/fw_ram.py reset               # back to the installed firmware
  python3 tools/panel_probe.py --selftest     # no hardware

Needs both connections: the ST-Link, and this computer on the Wi-Fi of the backpack (LEDPACK-xxxx). For each CLK
period P and DMA phase PH (PH 255 = the firmware's automatic choice) it records the landing of one data word per
slot, first with no traffic, then while this computer floods the backpack (as in round 4 of tools/panel_test.py),
and prints rel = landing - edge in ticks of 108 MHz with counts. The panel takes words with 4 <= rel <= P + 2 (the
upper limit is an estimate: docs/reference/measurements.md); words outside are counted as errors.
The probe build shows its own test pattern (blue steps) and ignores drawing. The probe is read and switched over
SWD through the guard in swd_common.py (this tool writes only to SRAM); nothing is saved.
"""
import argparse
import os
import socket
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "driver"))
import ledfw  # noqa: E402
from fw_ram import DBG_MAGIC, read_dbg  # noqa: E402
from swd_common import Session, find_openocd  # noqa: E402

# Addresses in firmware/prebuilt/fw_probe.bin. For your own build: --sym firmware/build/fw_probe.sym
SYMBOLS = {"disp_phase": 0x20004618, "probe_code": 0x2000475C, "probe_over": 0x20004760, "probe_miss": 0x20004764,
           "probe_hist": 0x20004768, "probe_on": 0x20004868, "d": 0x2000486C}
D_P = 8  # offset of d.p in disp.c's d (a, b, p, h, stop, ph)


def symbols(file):
    """build/fw_probe.sym (nm output) -> the addresses above."""
    with open(file) as fh:
        sym = {ln.split()[2]: int(ln.split()[0], 16) for ln in fh if len(ln.split()) == 3}
    return {k: sym[k] for k in SYMBOLS}


def flood(host, secs):
    """Junk 1 KB datagrams (~25/s, dropped by the backpack) and INFO requests (~20/s); returns (sent, answered)."""
    s, k, sent, got = socket.socket(socket.AF_INET, socket.SOCK_DGRAM), 0, 0, 0
    s.setblocking(False)
    end = time.monotonic() + secs
    while time.monotonic() < end + 0.5:
        if time.monotonic() < end:
            s.sendto(b"LP" + bytes(1022), (host, ledfw.PORT))
            if k % 5:
                s.sendto(ledfw.frame(ledfw.CMD["info"], b"", k & 0xFFFF), (host, ledfw.PORT))
                sent += 1
            k += 1
        try:
            while s.recv(2048):
                got += 1
        except BlockingIOError:
            pass
        time.sleep(0.04)
    return sent, got


def window(p):
    return 4, p + 2


def summary(h, p):
    """h: 64 counts for rel = -16..47 -> (samples, outside the window, 'rel:count ...')."""
    lo, hi = window(p)
    rels = [(i - 16, c) for i, c in enumerate(h) if c]
    bad = sum(c for r, c in rels if not lo <= r <= hi)
    return sum(h), bad, " ".join(f"{r}:{c}" for r, c in rels)


def record(o, addr, secs, host):
    o(f"mww {addr['probe_on']:#x} 0")
    h0, m0, v0, d0 = o.rd(addr["probe_hist"], 64), o.rd(addr["probe_miss"])[0], o.rd(addr["probe_over"])[0], read_dbg(o)
    o(f"mww {addr['probe_on']:#x} 1")
    info = flood(host, secs) if host else time.sleep(secs)
    o(f"mww {addr['probe_on']:#x} 0")
    h1, m1, v1, d1 = o.rd(addr["probe_hist"], 64), o.rd(addr["probe_miss"])[0], o.rd(addr["probe_over"])[0], read_dbg(o)
    return ([b - a for a, b in zip(h0, h1)], m1 - m0, v1 - v0, {k: d1[k] - d0[k] for k in d0 if isinstance(d0[k], int)},
            info)


def selftest():
    assert window(18) == (4, 20)
    h = [0] * 64
    h[16 + 3], h[16 + 7], h[16 + 21] = 1, 5, 2
    assert summary(h, 18) == (8, 3, "3:1 7:5 21:2")
    assert summary(h, 19)[1] == 1
    print("selftest OK")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], epilog=__doc__.split("\n\n", 1)[1],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("conf", nargs="*", default=["18:255"], help="P:PH pairs (default 18:255)")
    ap.add_argument("--quiet", type=float, default=5, help="seconds without traffic (default 5)")
    ap.add_argument("--flood", type=float, default=10, help="seconds of flood (default 10)")
    ap.add_argument("--host", default="192.168.43.1")
    ap.add_argument("--sym", metavar="FILE", help="symbol file of your own fw_probe build (default: prebuilt)")
    ap.add_argument("--openocd", metavar="PATH", help="the OpenOCD program (default: $OPENOCD, then PATH)")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    try:
        conf = [tuple(int(v) for v in c.split(":")) for c in a.conf]
        if not all(6 <= p <= 64 and 0 <= ph <= 255 for p, ph in conf):
            raise ValueError
    except ValueError:
        ap.error("P:PH = period 6..64 and phase 0..255, for example 18:255")
    find_openocd(a.openocd)
    addr = symbols(a.sym) if a.sym else SYMBOLS
    for _ in range(60):  # the computer rejoins the backpack's network after a module restart
        try:
            dev = ledfw.Dev(a.host)
            r = ledfw.cfg(dev)
            break
        except (ledfw.DevError, OSError):
            time.sleep(1)
    else:
        sys.exit("panel_probe: no answer from the backpack")
    rest = [r[k] for k in ("unit", "gamma", "pcap")]
    with Session(a.openocd) as o:
        d = read_dbg(o)
        if d["magic"] != DBG_MAGIC or o.rd(addr["probe_on"])[0] != 0 or o.rd(addr["disp_phase"])[0] != 0xFF:
            sys.exit("panel_probe: fw_probe.bin is not the program running (see --help)")
        try:
            for p, ph in conf:
                o(f"mww {addr['disp_phase']:#x} {ph:#x}")
                dev.call(ledfw.CMD["disp"], bytes([p, r["extra"]] + rest + [0]))
                time.sleep(2.5)  # one fresh refresh figure
                pp, _, _, dph = o.rd(addr["d"] + D_P, 4)
                print(f"period {pp}, phase {dph}: {read_dbg(o)['hz_x10'] / 10:.0f} Hz", flush=True)
                for secs, host in ((a.quiet, None), (a.flood, a.host)):
                    if not secs:
                        continue
                    h, miss, over, dd, info = record(o, addr, secs, host)
                    n, bad, txt = summary(h, pp)
                    print(f"  {'flood' if host else 'quiet'} {secs:g} s: {n} slots, outside 4..{pp + 2}: {bad}; "
                          f"miss {miss}, over {over}, late {dd['late']}; rx {dd['rx_bytes']} B, "
                          f"uart_err {dd['uart_err']}" + (f", INFO answered {info[1]}/{info[0]}" if host else ""))
                    print(f"    rel:count {txt}", flush=True)
            print(f"longest shift() set-up: {o.rd(addr['probe_code'])[0]} ticks")
        finally:
            o(f"mww {addr['disp_phase']:#x} 0xff")
            dev.call(ledfw.CMD["disp"], bytes([r["period"], r["extra"]] + rest + [0]))


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, OSError, ledfw.DevError) as e:
        sys.exit(f"panel_probe: {e}")
    except KeyboardInterrupt:
        sys.exit(130)

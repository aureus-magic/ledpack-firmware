#!/usr/bin/env python3
"""Visual test of the 64x64 panel (custom firmware) in four rounds; a big number comes before every screen.

  python3 tools/panel_test.py 1      screens 1-4: black; white, red, green, blue; grid and frame; checkerboard
  python3 tools/panel_test.py 2      screens 5-8: row sweep, column sweep, fast bars, ghosting
  python3 tools/panel_test.py 3      screens 9-11: bit-plane bars, brightness steps, dim grays; streamed from this
                                     computer until Ctrl-C or --minutes; then the base item plays again
  python3 tools/panel_test.py 4      screens 12-13: white lines on black, 20 s with no Wi-Fi traffic (12), then
                                     20 s while this computer floods the backpack with packets (13); until --minutes
  python3 tools/panel_test.py end    stop, delete the test clips

The computer must be on the Wi-Fi of the backpack, with the custom firmware running. Rounds 1, 2, and 4 are
library clips ("panel test N") played by the backpack itself: they need a formatted library and a writable SPI
flash (not fw_test.bin). Round 3 writes nothing. No round changes a saved setting."""
import argparse
import os
import signal
import socket
import struct
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "driver"))
import ledfw  # noqa: E402

W = H = 64
BLACK, WHITE, RED, GREEN, BLUE = 0, 0xFFFFFF, 0xFF0000, 0x00FF00, 0x0000FF
DIGITS = ("01110 10001 10011 10101 11001 10001 01110", "00100 01100 00100 00100 00100 00100 01110",
          "01110 10001 00001 00010 00100 01000 11111", "11110 00001 00001 01110 00001 00001 11110",
          "00010 00110 01010 10010 11111 00010 00010", "11111 10000 11110 00001 00001 10001 01110",
          "00110 01000 10000 11110 10001 10001 01110", "11111 00001 00010 00100 01000 01000 01000",
          "01110 10001 10001 01110 10001 10001 01110", "01110 10001 10001 01111 00001 00010 01100")


def img(px):
    return [px(x, y) for y in range(H) for x in range(W)]


def card(n):
    """The screen number in big digits (5x7 font, 3x), white on black."""
    s = str(n)
    x0, y0 = (W - 18 * len(s) + 3) // 2, (H - 21) // 2

    def px(x, y):
        k, dx = divmod(x - x0, 18)
        on = 0 <= k < len(s) and dx < 15 and 0 <= y - y0 < 21
        return WHITE if on and DIGITS[int(s[k])].split()[(y - y0) // 3][dx // 3] == "1" else BLACK
    return img(px)


def gamma_inverse(gamma):
    """Level -> the colour value the firmware's gamma table (disp.c) turns into that level: 2^k lights plane k alone."""
    if not gamma:
        return lambda lv: lv
    return lambda lv: next(v for v in range(256) if (v * v * (1020 + v) + 162562) // 325125 == lv)


def ppm(path):
    with open(path, "rb") as fh:
        d = fh.read()
    assert d[:-3 * W * H].split() == [b"P6", b"64", b"64", b"255"], path
    raw = d[-3 * W * H:]
    return [int.from_bytes(raw[i:i + 3], "big") for i in range(0, len(raw), 3)]


def rounds(gamma):
    """Round -> [(frame, ms, brightness override, 0 = the saved one)]."""
    inv = gamma_inverse(gamma)

    def bars(x, y):  # top: white; bottom: red, green, blue; bar k (from the left) = level 2^k
        k, dx = divmod(x, 8)
        mask = 0xFFFFFF if 2 <= y <= 29 else RED if 33 <= y <= 41 else GREEN if 43 <= y <= 51 else \
            BLUE if 54 <= y <= 62 else 0
        return BLACK if dx == 7 else inv(1 << k) * 0x010101 & mask

    def ghost(x, y):
        return WHITE if (y == 20 and 8 <= x < 56) or (x == 44 and 28 <= y < 60) or \
            (8 <= x < 16 and 40 <= y < 48) or (x, y) in ((26, 40), (30, 52)) else BLACK
    grid = img(lambda x, y: WHITE if x in (0, W - 1) or y in (0, H - 1) or x % 8 == 0 or y % 8 == 0 else BLACK)
    check = [img(lambda x, y, p=p: WHITE if (x + y + p) % 2 == 0 else BLACK) for p in (0, 1)]
    swing = list(range(0, 62, 2)) + list(range(58, 0, -2))  # bar position, there and back
    cal = ppm(os.path.join(HERE, "calibration.ppm"))
    lines = img(lambda x, y: WHITE if x % 4 == 1 else BLACK)  # a pixel slipping to a neighbour lights a gap
    return {
        1: [(card(1), 1200, 0), (img(lambda x, y: BLACK), 5000, 0), (card(2), 1200, 0)] +
           [(img(lambda x, y, c=c: c), 3000, 0) for c in (WHITE, RED, GREEN, BLUE)] +
           [(card(3), 1200, 0), (grid, 6000, 0), (card(4), 1200, 0)] + [(check[k % 2], 800, 0) for k in range(6)],
        2: [(card(5), 1200, 0)] + [(img(lambda x, y, r=r: WHITE if y == r else BLACK), 80, 0) for r in range(H)] +
           [(card(6), 1200, 0)] + [(img(lambda x, y, c=c: WHITE if x == c else BLACK), 80, 0) for c in range(W)] +
           [(card(7), 1200, 0)] +
           [(img(lambda x, y, b=b: WHITE if b <= x < b + 3 else BLACK), 30, 0) for b in swing * 2] +
           [(img(lambda x, y, b=b: WHITE if b <= y < b + 3 else BLACK), 30, 0) for b in swing * 2] +
           [(card(8), 1200, 0), (img(ghost), 6000, 0)],
        3: [(card(9), 1200, 0), (img(bars), 10000, 0), (card(10), 1200, 0)] +
           [(cal, 2500, b) for b in (128, 64, 32, 16, 8, 4, 255)] +
           [(card(11), 1200, 0)] + [(img(lambda x, y, g=g: inv(g) * 0x010101), 4000, 0) for g in (4, 16)],
        4: [(card(12), 1200, 0), (lines, 20000, 0), (card(13), 1200, 0), (lines, 20000, 0)],
    }


def stream(dev, steps, minutes):
    """Round 3 as LIVE frames, renewed every second (ttl 3 s), so that per-screen brightness works."""
    lv, stop = ledfw.Live(dev, ttl=3000), time.monotonic() + 60 * minutes
    while time.monotonic() < stop:
        for f, ms, bright in steps:
            lv.bright, end = bright, time.monotonic() + ms / 1000
            while True:
                lv.show(f)
                left = end - time.monotonic()
                if left <= 0:
                    break
                time.sleep(min(1.0, left))


def flood(addr, secs):
    """Screen 13: ~25 junk 1 KB datagrams a second (bad length, dropped by the backpack) and ~20 INFO requests
    (answered): busy UART in both directions, as during streaming."""
    s, k, end = socket.socket(socket.AF_INET, socket.SOCK_DGRAM), 0, time.monotonic() + secs
    s.setblocking(False)
    while time.monotonic() < end:
        s.sendto(b"LP" + bytes(1022), addr)
        if k % 5:
            s.sendto(ledfw.frame(ledfw.CMD["info"], b"", k & 0xFFFF), addr)
        try:
            while s.recv(2048):
                pass
        except BlockingIOError:
            pass
        k += 1
        time.sleep(0.04)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], epilog=__doc__.split("\n\n", 1)[1],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("round", choices=("1", "2", "3", "4", "end"))
    ap.add_argument("--minutes", type=float, default=15, help="rounds 3 and 4: how long to run (default 15)")
    ap.add_argument("--host", default="192.168.43.1")
    ap.add_argument("--port", type=int, default=ledfw.PORT)
    a = ap.parse_args()
    dev = ledfw.Dev(a.host, a.port)
    try:
        if a.round == "end":
            dev.call(ledfw.CMD["stop"])
            for it in ledfw.items(dev):
                if it["name"].startswith("panel test "):
                    dev.call(ledfw.CMD["del"], struct.pack("<H", it["id"]))
            print("test clips deleted; the base item plays")
            return
        steps = rounds(ledfw.cfg(dev)["gamma"])[int(a.round)]
        if a.round == "3":
            signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
            print(f"round 3 streams for {a.minutes:g} min (Ctrl-C ends it)", flush=True)
            try:
                stream(dev, steps, a.minutes)
            finally:
                try:
                    dev.call(ledfw.CMD["stop"])
                except ledfw.DevError:
                    pass  # the ttl brings the base back anyway
            return
        name = f"panel test {a.round}"
        old = next((it["id"] for it in ledfw.items(dev) if it["name"] == name), 0)
        data = ledfw.clip([f for f, _, _ in steps], [ms for _, ms, _ in steps])
        i = ledfw.put(dev, data, ledfw.T_CLIP, name, old)
        dev.play(i, loop=True)
        print(f"round {a.round}: item {i} ({len(data)} B) loops on the panel; "
              f"one pass {sum(ms for _, ms, _ in steps) / 1000:.0f} s", flush=True)
        if a.round == "4":  # restart the clip each pass so that the flood stays on screen 13
            signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
            stop = time.monotonic() + 60 * a.minutes
            while time.monotonic() < stop:
                dev.play(i, loop=True)
                time.sleep(21.2)
                flood(dev.addr, 21.2)
    except (ledfw.DevError, OSError) as e:
        sys.exit(f"panel_test: {e}")
    except KeyboardInterrupt:
        sys.exit(130)


if __name__ == "__main__":
    main()

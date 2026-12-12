#!/usr/bin/env python3
"""ledfw.py - driver for the custom firmware of the 64 x 64 Wi-Fi LED backpack (GD32F105, EX-YW-V01S02).
Python 3.9 or later, standard library only. Images: PPM/BMP of exactly 64 x 64 always; any format, any size and
GIF frames with Pillow; without Pillow, sips on macOS (first frame only). Protocol: fw.h in the firmware sources.

The computer must be on the backpack's Wi-Fi: LEDPACK-xxxx until renamed with "wifi"; the backpack is 192.168.43.1.

  selftest                         encoder, decoder and packet checks, no device needed
  info                             state, refresh rate, brightness, library space
  bright 96 [--save]               global brightness 0..255; --save keeps it after power-off
  fill ff0000 [--ttl 300] [--bright 255]   the whole panel in one colour
  live photo.png [--ttl 0]         show an image now, not saved
  live cat.gif [--loop]            stream an animation with its own frame times; Ctrl+C stops
  put cat.gif [--name cat]         save an image or animation in the library, prints its id
  put cat.gif --replace 3          new content for item 3: same id, the old content stays until the new is complete
  put item-3.bin                   upload a file saved with "get" as it is (CLP1 / PLS1 items)
  playlist ride 3 5:2 7            save a playlist: item 3, item 5 twice, item 7, in a loop; prints its id
  ls                               list the library
  get 3 item-3.bin                 read item 3 back (CRC checked)
  play 3 [--ttl ms] [--bright N] [--loop]   play item 3 over the base
  stop                             end fill / live / play: back to the base item
  base 3 | base 0                  item shown after power-on (0 = dark panel)
  rm 3 5                           delete items 3 and 5; the others stay
  rename 3 brake                   new name, up to 16 bytes
  order 5 3                        items 5 and 3 first, the others keep their order
  format --yes                     empty library; on a new device this gives up the factory fonts: back them up first
  wifi MyBackpack                  new network name; asks for the new password (8..63 characters)
  cfg                              settings (the backpack never sends the password back, only its length)
  disp [--period 18] [--extra 1] [--unit 48] [--gamma 1] [--pcap 128] [--save]   display timing, power cap
  reboot

--ttl: the panel goes back to the base item when nothing renews the command within this many ms (0 = stays).
--bright: brightness for this command only (0 = the global one). The power cap lowers it for bright images.
SW1 on the board held for 3 s brings back the default Wi-Fi name and password; the library stays.
"""
import argparse
import binascii
import getpass
import os
import random
import re
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time
import zlib

W = H = 64
N = W * H
PORT = 9090
CMD = {"info": 0x01, "bright": 0x02, "fill": 0x03, "live": 0x04, "play": 0x05, "stop": 0x06, "base": 0x07,
       "list": 0x10, "put_begin": 0x11, "put_data": 0x12, "put_end": 0x13, "get": 0x14, "del": 0x15,
       "rename": 0x16, "order": 0x17, "format": 0x18, "cfg": 0x20, "wifi": 0x21, "disp": 0x22, "reboot": 0x2F}
STATUS = ("ok", "unknown command", "bad argument", "wrong state (upload interrupted?)", "no space left", "not found",
          "flash error", "CRC mismatch", "busy", "the library is not formatted (run: ledfw.py format --yes)")
S_OK, S_BAD_STATE = 0, 3
MODE = ("base", "fill", "play", "live", "status screen")
TYPE = {1: "clip", 2: "playlist"}
T_CLIP, T_PLAYLIST = 1, 2
FORMAT_MAGIC, REBOOT_MAGIC = 0x544D5246, 0x544F4F42
MAX_DATA = 1024  # data per PUT_DATA / GET request
BUDGET = 1100  # largest LIVE datagram; the Wi-Fi module passed the factory app's frames of up to ~1160 B


class DevError(Exception):
    pass


# ---------------------------------------------------------------- packets

def crc16(b):
    return binascii.crc_hqx(b, 0xFFFF)  # CRC-16/CCITT-FALSE, as crc16() in proto.c


def frame(cmd, payload, seq, flags=0):
    b = b"LP" + struct.pack("<BBHH", cmd, flags, seq, len(payload)) + payload
    return b + struct.pack("<H", crc16(b))


def unframe(d):
    """Datagram -> (cmd, status or flags, seq, payload); None when damaged."""
    if len(d) < 10 or d[:2] != b"LP":
        return None
    cmd, st, seq, n = struct.unpack_from("<BBHH", d, 2)
    if n + 10 != len(d) or crc16(d[:-2]) != struct.unpack_from("<H", d, n + 8)[0]:
        return None
    return cmd, st, seq, d[8:-2]


class Dev:
    """One backpack. A request is sent again until its reply comes: after 0.3 s, then twice as long each time up to
    2 s (~10 s in all), because a 64 KB flash erase keeps the backpack busy for up to ~1.2 s."""

    def __init__(self, host="192.168.43.1", port=PORT, tries=7, first=0.3):
        self.addr, self.tries, self.first = (host, port), tries, first
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.seq = random.randrange(0x10000)

    def _send(self, d):
        try:
            self.sock.sendto(d, self.addr)
        except OSError as e:  # no route: not on the backpack's network
            raise DevError(f"cannot reach {self.addr[0]}: {e.strerror}; is this computer on the backpack's Wi-Fi?")

    def calls(self, cmd, payloads, window=1, raw=False):
        """Requests with up to `window` of them in flight -> [reply payload] in request order; raw: [(status,
        payload)], the first error stops sending (the rest stay None) instead of raising. Requests in one window
        must not depend on their order (LIVE packets cover different rows; PUT_DATA answers a gap with where to go
        on). Only the oldest request is sent again: the backpack answers in order, so the others probably wait
        behind it (a 64 KB flash erase), and repeating them all would overflow its 4 KB receive ring."""
        todo, res, pend = list(enumerate(payloads)), [None] * len(payloads), {}
        while todo or pend:
            while todo and len(pend) < window:
                i, p = todo.pop(0)
                self.seq = (self.seq + 1) & 0xFFFF
                pend[self.seq] = [i, frame(cmd, p, self.seq), 0.0, self.first / 2, 0]  # i, datagram, due, wait, tries
            now = time.monotonic()
            for k, e in enumerate(pend.values()):
                if e[2] <= now and (k == 0 or e[4] == 0):
                    if e[4] == self.tries:
                        raise DevError(f"no answer from {self.addr[0]}; is this computer on the backpack's Wi-Fi?")
                    e[3] = min(e[3] * 2, 2.0)
                    e[2], e[4] = now + e[3], e[4] + 1
                    self._send(e[1])
            self.sock.settimeout(max(0.001, next(iter(pend.values()))[2] - time.monotonic()))
            try:
                r = unframe(self.sock.recv(2048))
            except socket.timeout:
                continue
            if r and r[2] in pend and r[0] == cmd | 0x80:  # other replies: late answers to earlier tries
                i = pend.pop(r[2])[0]
                if r[1] and not raw:
                    raise DevError(STATUS[r[1]] if r[1] < len(STATUS) else f"error {r[1]}")
                todo = [] if r[1] else todo
                res[i] = (r[1], r[3]) if raw else r[3]
        return res

    def call(self, cmd, payload=b""):
        return self.calls(cmd, [payload])[0]

    def fill(self, rgb, ttl=0, bright=0):
        self.call(CMD["fill"], rgb.to_bytes(3, "big") + struct.pack("<BH", bright, ttl))

    def play(self, item, ttl=0, bright=0, loop=False):
        self.call(CMD["play"], struct.pack("<HHBB", item, ttl, bright, int(loop)))


# ---------------------------------------------------------------- image data ("ops", fw.h)

def plan(cur, prev, lo, hi, cs):
    """Pixels lo..hi-1 of cur (list of N colours 0xRRGGBB) -> [(kind, count, colours)]: kind 0 skip, 1 run,
    2 literal. prev = what the panel shows (None: unknown, every pixel is sent); cs = bytes per colour (1 or 3)."""
    ops, lit, p = [], [], lo
    while p < hi:
        s = 0
        if prev is not None:
            while p + s < hi and cur[p + s] == prev[p + s]:
                s += 1
        r = 1
        while p + r < hi and cur[p + r] == cur[p]:
            r += 1
        if s and s >= r and (not lit or s * cs > 2):  # breaking a literal costs 2 B (skip op + new literal op)
            kind, n = 0, s
        elif r >= (2 if not lit or cs == 3 else 4):
            kind, n = 1, r
        else:
            lit.append(cur[p])
            p += 1
            continue
        if lit:
            ops.append((2, len(lit), tuple(lit)))
            lit = []
        ops.append((kind, n, (cur[p],) if kind == 1 else ()))
        p += n
    if lit:
        ops.append((2, len(lit), tuple(lit)))
    return ops


def hdr(n):
    return 1 if n < 64 else 3


def tidy(ops):
    """Merge neighbouring skips, and runs of one colour, where that is not longer; drop trailing skips (the pixels
    after the last op stay as they are)."""
    out = []
    for o in ops:
        q = out[-1] if out else None
        if q and o[0] == q[0] == 0 and hdr(q[1] + o[1]) <= hdr(q[1]) + hdr(o[1]):
            out[-1] = (0, q[1] + o[1], ())
        elif q and o[0] == q[0] == 1 and o[2] == q[2]:
            out[-1] = (1, q[1] + o[1], o[2])
        else:
            out.append(o)
    while out and out[-1][0] == 0:
        out.pop()
    return out


def ops_bytes(ops, idx=None):
    """Ops -> bytes; idx = palette index of each colour (1 B colours), None: R G B."""
    out = bytearray()
    for kind, n, cols in ops:
        out.append(kind << 6 | (n - 1 if n < 64 else 63))
        if n >= 64:
            out += struct.pack("<H", n - 64)
        for c in cols:
            if idx is None:
                out += c.to_bytes(3, "big")
            else:
                out.append(idx[c])
    return bytes(out)


def apply(fb, body, pal):
    """The decoder of play.c in Python (for the tests): ops -> fb (list of N colours). Bad data -> ValueError."""
    i = p = 0

    def colour():
        nonlocal i
        if pal:
            if i >= len(body) or body[i] >= len(pal):
                raise ValueError("bad colour")
            i += 1
            return pal[body[i - 1]]
        if i + 3 > len(body):
            raise ValueError("bad colour")
        i += 3
        return int.from_bytes(body[i - 3:i], "big")
    while i < len(body):
        op = body[i]
        n, kind = (op & 63) + 1, op >> 6
        i += 1
        if n == 64:
            if i + 2 > len(body):
                raise ValueError("bad count")
            n, i = 64 + body[i] + 256 * body[i + 1], i + 2
        if kind == 3 or n > N - p:
            raise ValueError("bad op")
        if kind == 0:
            p += n
            continue
        c = colour()
        for k in range(n):
            if kind == 2 and k:
                c = colour()
            fb[p] = c
            p += 1


def live_packets(cur, prev, ttl=0, bright=0, budget=BUDGET):
    """One frame -> LIVE payloads (datagrams of at most `budget` B), each covering whole rows, so they may arrive in
    any order. Only pixels that differ from prev are sent (prev None: all). Each packet has its own palette when
    that is shorter than R G B colours."""
    head = struct.pack("<HB", ttl, bright)
    rows = []
    for y in range(H):
        ops = plan(cur, prev, y * W, y * W + W, 3)
        rows.append((ops, {c for o in ops for c in o[2]}, sum(hdr(o[1]) for o in ops), sum(len(o[2]) for o in ops)))
    out, y = [], 0
    while y < H:
        cols, rgb, ix, y1 = set(), 0, 0, y
        while y1 < H:  # 17 = frame 10 + ttl/bright 3 + pal_n 1 + leading skip 3; tidy() only makes it shorter
            ops, c, h, nc = rows[y1]
            c2, r2, i2 = cols | c, rgb + h + 3 * nc, ix + h + nc
            if 17 + min(r2, i2 + 3 * len(c2) if len(c2) <= 255 else r2) > budget and y1 > y:
                break
            cols, rgb, ix, y1 = c2, r2, i2, y1 + 1
        ops = tidy([(0, y * W, ())] * (y > 0) + [o for k in range(y, y1) for o in rows[k][0]])
        if ops:
            pal = sorted(cols) if len(cols) <= 255 and ix + 3 * len(cols) < rgb else []
            out.append(head + bytes([len(pal)]) + b"".join(c.to_bytes(3, "big") for c in pal) +
                       ops_bytes(ops, {c: i for i, c in enumerate(pal)} if pal else None))
        y = y1
    return out or [head + b"\0"]  # nothing changed: renew the ttl only


class Live:
    """Streams frames (lists of N colours 0xRRGGBB) to the panel, sending only what changed."""

    def __init__(self, dev, ttl=1000, bright=0):
        self.dev, self.ttl, self.bright, self.prev, self.t = dev, ttl, bright, None, 0.0

    def show(self, f):
        if self.ttl and time.monotonic() - self.t > self.ttl / 2000:
            self.prev = None  # the ttl may have run out meanwhile: the panel shows the base again
        # shortcut: another client or SW1 changing the panel is not noticed; the next full frame fixes it
        self.dev.calls(CMD["live"], live_packets(f, self.prev, self.ttl, self.bright), window=2)
        self.prev, self.t = f, time.monotonic()


def clip(frames, delays):
    """Frames (lists of N colours) and their times in ms -> a CLP1 item. A palette when the whole clip has at most
    256 colours, else R G B. Frame 0 sets every pixel (it also follows the last frame on a loop), the others only
    what changed. One frame with time 0 = a still image."""
    cols = set().union(*map(set, frames))
    pal = sorted(cols) if len(cols) <= 256 else []
    idx = {c: i for i, c in enumerate(pal)} if pal else None
    out = bytearray(b"CLP1" + struct.pack("<HHHHI", len(frames), 0, len(pal), 0, 0))
    for c in pal:
        out += c.to_bytes(3, "big")
    prev = None
    for f, d in zip(frames, delays):
        body = ops_bytes(tidy(plan(f, prev, 0, N, 1 if pal else 3)), idx)
        out += struct.pack("<HH", d, len(body)) + body
        prev = f
    return bytes(out)


# ---------------------------------------------------------------- images

def raw_rgb(d, w, h):
    """PPM P6 (8-bit) or uncompressed 24/32-bit BMP of exactly w x h -> w*h*3 B (R, G, B, rows from the top).
    Anything else -> None."""
    if d[:2] == b"P6":
        m = re.match(rb"P6\s+(\d+)\s+(\d+)\s+255\s", d)
        if m and (int(m[1]), int(m[2])) == (w, h) and len(d) >= m.end() + w * h * 3:
            return d[m.end():m.end() + w * h * 3]
    elif d[:2] == b"BM" and len(d) >= 34:
        off = struct.unpack_from("<I", d, 10)[0]
        bw, bh, _, bpp, comp = struct.unpack_from("<iiHHI", d, 18)
        stride, n = (bw * bpp + 31) // 32 * 4, bpp // 8
        if (bw, abs(bh)) == (w, h) and bpp in (24, 32) and comp == 0 and len(d) >= off + stride * h:
            rows = range(h) if bh < 0 else range(h - 1, -1, -1)  # bh < 0: rows stored from the top
            return b"".join(bytes(d[off + y * stride + x * n + c] for c in (2, 1, 0)) for y in rows for x in range(w))
    return None


def pil_frames(path, w, h):
    """Pillow: every animation frame scaled to fit inside w x h (aspect kept, black bars, transparency -> black)."""
    from PIL import Image, ImageOps, ImageSequence
    out = []
    with Image.open(path) as im:
        anim = getattr(im, "n_frames", 1) > 1
        for fr in ImageSequence.Iterator(im):
            delay = fr.info.get("duration") if anim else None  # read before the next seek
            fr = (fr if anim else ImageOps.exif_transpose(fr)).convert("RGBA")  # phone photos: EXIF rotation
            s = min(w / fr.width, h / fr.height)
            size = (max(1, round(fr.width * s)), max(1, round(fr.height * s)))
            canvas = Image.new("RGBA", (w, h), (0, 0, 0, 255))
            # upscaling with NEAREST keeps pixel art sharp; LANCZOS for photos
            canvas.alpha_composite(fr.resize(size, Image.NEAREST if s >= 1 else Image.LANCZOS),
                                   ((w - size[0]) // 2, (h - size[1]) // 2))
            out.append((canvas.convert("RGB").tobytes(), delay))
    return out


def sips_rgb(path, w, h):
    """macOS without Pillow: sips scales the image to fit inside w x h and pads it with black (first frame only)."""
    info = subprocess.run(["sips", "-g", "pixelWidth", "-g", "pixelHeight", path],
                          check=True, capture_output=True, text=True).stdout
    dims = [re.search(k + r": (\d+)", info) for k in ("pixelWidth", "pixelHeight")]
    if not all(dims):
        raise ValueError(f"{path}: not an image that sips can read")
    iw, ih = (int(m[1]) for m in dims)
    s = min(w / iw, h / ih)
    with tempfile.TemporaryDirectory() as tmp:
        out = os.path.join(tmp, "frame.bmp")
        subprocess.run(["sips", "-s", "format", "bmp", "-z", str(max(1, round(ih * s))), str(max(1, round(iw * s))),
                        path, "--out", out], check=True, capture_output=True)
        subprocess.run(["sips", "-p", str(h), str(w), "--padColor", "000000", out], check=True, capture_output=True)
        with open(out, "rb") as fh:
            return raw_rgb(fh.read(), w, h)


def load_frames(path, w=W, h=H):
    """Image file -> [(w*h*3 B of RGB, delay in ms or None)], one entry per animation frame.
    Exact-size PPM/BMP: read directly. Otherwise Pillow if installed (any format and size, all animation frames
    with their delays), else sips on macOS (first frame only)."""
    with open(path, "rb") as fh:
        rgb = raw_rgb(fh.read(), w, h)
    if rgb is not None:
        return [(rgb, None)]
    try:
        return pil_frames(path, w, h)
    except ImportError:
        pass
    if shutil.which("sips"):
        rgb = sips_rgb(path, w, h)
        if rgb is not None:
            return [(rgb, None)]
    raise ValueError(f"{path}: without Pillow only PPM (P6) or 24/32-bit BMP of exactly {w}x{h} is supported "
                     "(install Pillow: python3 -m pip install pillow)")


def load(paths, delay=None):
    """Image files -> (frames, times in ms). Animated files keep their own frame times unless delay is given."""
    frames, delays = [], []
    for path in paths:
        for rgb, d in load_frames(path, W, H):
            frames.append([int.from_bytes(rgb[i:i + 3], "big") for i in range(0, 3 * N, 3)])
            delays.append(min(max(delay or d or 100, 10), 65535))
    return frames, [0] if len(frames) == 1 else delays


# ---------------------------------------------------------------- library

def info(dev):
    d = dev.call(CMD["info"])
    keys = ("version", "net", "mode", "uptime_ms", "hz_x10", "bright", "eff_bright", "items", "free", "largest",
            "base", "playing", "rx", "bad")
    r = dict(zip(keys, struct.unpack_from("<HBBIHBBHIIHHII", d)))
    r["ssid"] = d[35:35 + d[34]].decode("ascii", "replace")
    return r


def items(dev):
    out = []
    while True:
        d = dev.call(CMD["list"], struct.pack("<H", len(out)))
        total, n = struct.unpack_from("<HB", d)
        for k in range(n):
            addr, ln, crc, id_, typ, flags, name = struct.unpack_from("<IIIHBB16s", d, 3 + 32 * k)
            out.append({"id": id_, "type": typ, "flags": flags, "len": ln, "crc": crc, "addr": addr,
                        "name": name.rstrip(b"\0").decode("utf-8", "replace")})
        if len(out) >= total or not n:
            return out


def name16(s):
    b = s.encode()[:16]
    return b.decode("utf-8", "ignore").encode()  # never cut a character in half


def put(dev, data, typ, name, replace=0, progress=None):
    """Upload one item -> its id. The backpack checks the CRC-32 of what its flash holds before it lists it."""
    r = dev.call(CMD["put_begin"], struct.pack("<IIBBH16s", len(data), zlib.crc32(data), typ, 0, replace,
                                               name16(name)))
    id_ = struct.unpack_from("<H", r)[0]
    off, stuck = 0, 0
    while off < len(data):  # 2 blocks in flight, 32 KB per round; a lost block ends the round early
        offs = range(off, min(len(data), off + 32 * MAX_DATA), MAX_DATA)
        res = dev.calls(CMD["put_data"], [struct.pack("<HI", id_, o) + data[o:o + MAX_DATA] for o in offs], 2, True)
        nxt = []
        for o, (st, r) in ((o, x) for o, x in zip(offs, res) if x):
            n = struct.unpack("<I", r)[0] if len(r) == 4 else -1
            if st not in (S_OK, S_BAD_STATE) or not 0 <= n <= len(data) or (st == S_BAD_STATE and n >= o):
                raise DevError(STATUS[st] if 0 < st < len(STATUS) else "upload out of step (another upload?)")
            nxt.append(n)
        # the backpack writes in order and answers a block after a gap with the offset it waits for: the largest
        # offset it reported is where it stands
        stuck = 0 if max(nxt) > off else stuck + 1
        if stuck == 3:
            raise DevError("upload out of step (another upload at the same time?)")
        off = max(nxt)
        if progress:
            progress(off, len(data))
    tries, dev.tries = dev.tries, dev.tries + len(data) // 2**20  # it reads the whole item back first: ~1 s per MB
    dev.call(CMD["put_end"], struct.pack("<H", id_))
    dev.tries = tries
    return id_


def get(dev, it, progress=None):
    out = bytearray()
    while len(out) < it["len"]:  # 2 requests in flight, 32 KB per round
        offs = range(len(out), min(it["len"], len(out) + 32 * MAX_DATA), MAX_DATA)
        for o, d in zip(offs, dev.calls(CMD["get"], [struct.pack("<HIH", it["id"], o, MAX_DATA) for o in offs], 2)):
            if len(d) != min(MAX_DATA, it["len"] - o):
                raise DevError("the item ended early")
            out += d
        if progress:
            progress(len(out), it["len"])
    if zlib.crc32(out) != it["crc"]:
        raise DevError(f"item {it['id']}: the data read back does not match its CRC")
    return bytes(out)


def playlist(entries):
    """[(item id, repeat)] -> a PLS1 item (loops)."""
    return b"PLS1" + struct.pack("<HH", len(entries), 0) + b"".join(struct.pack("<HH", i, r) for i, r in entries)


def cfg(dev):
    d = dev.call(CMD["cfg"])
    r = dict(zip(("psk_len", "bright", "gamma", "pcap", "period", "extra", "unit", "base"),
                 struct.unpack_from("<7BH", d, 1 + d[0])))
    r["ssid"] = d[1:1 + d[0]].decode("ascii", "replace")
    return r


def wifi_ok(s, lo, hi):
    """The backpack's rule: printable ASCII without space , \" \\ (they would break its AT command)."""
    return lo <= len(s) <= hi and all(0x21 <= ord(ch) <= 0x7E and ch not in ',"\\' for ch in s)


# ---------------------------------------------------------------- tests

def selftest():
    assert crc16(b"123456789") == 0x29B1 and zlib.crc32(b"123456789") == 0xCBF43926
    f = frame(1, b"ab", 7)
    assert unframe(f) == (1, 0, 7, b"ab") and unframe(f[:-1] + bytes([f[-1] ^ 1])) is None
    assert unframe(f[:4] + b"\x08" + f[5:]) is None  # wrong seq byte -> crc fails
    rnd = random.Random(5)

    def rand(k):
        cols = [rnd.randrange(1 << 24) for _ in range(k)]
        return [rnd.choice(cols) for _ in range(N)]

    def blocks(k):
        cols = [rnd.randrange(1 << 24) for _ in range(k)]
        return [cols[(p // 7 + p // W // 5) % k] for p in range(N)]

    def changed(f, n):
        f = list(f)
        for _ in range(n):
            f[rnd.randrange(N)] = rnd.randrange(1 << 24)
        return f
    cases = [[0] * N, [0xFF0000] * N, list(range(N)), rand(3), rand(300), blocks(5), blocks(400)]
    for cur in cases:
        for prev in (None, cases[0], changed(cur, 40), cur):
            pal = sorted(set(cur)) if len(set(cur)) <= 256 else []
            for p in ([], pal) if pal else ([],):
                idx = {c: i for i, c in enumerate(p)} if p else None
                body = ops_bytes(tidy(plan(cur, prev, 0, N, 1 if p else 3)), idx)
                fb = list(prev) if prev else rand(2)
                apply(fb, body, p)
                assert fb == cur
                if prev is cur:
                    assert body == b""
            fb = list(prev) if prev else rand(2)
            pk = live_packets(cur, prev, 300, 9)
            rnd.shuffle(pk)
            for b in pk:
                assert len(b) + 10 <= BUDGET and b[:3] == struct.pack("<HB", 300, 9)
                pn = b[3]
                apply(fb, b[4 + 3 * pn:], [int.from_bytes(b[4 + 3 * i:7 + 3 * i], "big") for i in range(pn)])
            assert fb == cur
    assert len(ops_bytes(tidy(plan([0xFF0000] * N, None, 0, N, 3)))) == 6  # one run of 4096
    assert live_packets(cases[3], cases[3]) == [b"\0\0\0\0"]
    for bad in (b"\xc0", b"\x7f\x00", b"\x3f\xff\xff", b"\x40\x01\x02"):  # kind 3, short count, too long, short rgb
        try:
            apply([0] * N, bad, [])
            raise AssertionError(bad)
        except ValueError:
            pass
    for fr, pal_n in (([cases[5], changed(cases[5], 100), cases[2]], 0), ([cases[5], cases[3], cases[5]], 8)):
        c = clip(fr, [100, 50, 70])
        nf, _, pn = struct.unpack_from("<HHH", c, 4)
        pal = [int.from_bytes(c[16 + 3 * i:19 + 3 * i], "big") for i in range(pn)]
        o, fb = 16 + 3 * pn, rand(2)
        for k in range(nf):
            d, n = struct.unpack_from("<HH", c, o)
            apply(fb, c[o + 4:o + 4 + n], pal)
            assert fb == fr[k] and d == (100, 50, 70)[k]
            o += 4 + n
        assert o == len(c) and c[:4] == b"CLP1" and nf == 3 and pn == pal_n
    assert playlist([(3, 1), (5, 2)]) == b"PLS1\x02\x00\x00\x00\x03\x00\x01\x00\x05\x00\x02\x00"
    assert wifi_ok("LEDPACK-1A2B", 1, 32) and not wifi_ok("a b", 1, 32) and not wifi_ok("x,y", 1, 32)
    assert name16("abcdefghijklmnoż") == b"abcdefghijklmno" and name16("żółw") == "żółw".encode()
    assert args(["play", "3"]).ttl == args(["fill", "ff0000"]).ttl == 0 and args(["live", "a.png"]).ttl is None

    class Fake:  # the upload rules of store.c lib_put_data; 1 in 5 blocks is lost once (its repeat comes after the
        tries = 0

        def __init__(self):  # next block, which then gets "wrong state" + the offset to go on from, as calls() does)
            self.done, self.flash, self.seen = 0, bytearray(), 0

        def call(self, cmd, p=b""):
            return struct.pack("<HI", 7, 0) if cmd == CMD["put_begin"] else b""

        def data(self, p):
            o, d = struct.unpack_from("<I", p, 2)[0], p[6:]
            if o == self.done:
                self.flash += d
                self.done += len(d)
            self.seen += 1
            return S_BAD_STATE if o > self.done else S_OK, struct.pack("<I", self.done)

        def calls(self, cmd, ps, window=1, raw=False):
            if cmd == CMD["get"]:
                return [bytes(self.flash[o:o + m]) for _, o, m in (struct.unpack("<HIH", p) for p in ps)]
            res, i = [None] * len(ps), 0
            while i < len(ps) and not any(x[0] for x in res if x):
                for k in (i + 1, i) if i + 1 < len(ps) and rnd.random() < 0.2 else (i,):
                    res[k] = self.data(ps[k])
                i += 1  # after a lost block the loop ends: its successor got an error
            return res
    for size in (1, MAX_DATA, 40 * MAX_DATA + 5):
        dv, data = Fake(), rnd.randbytes(size)
        assert put(dv, data, T_CLIP, "x") == 7 and dv.flash == data and dv.seen < 1.6 * len(data) / MAX_DATA + 4
        assert get(dv, {"id": 7, "len": size, "crc": zlib.crc32(data)}) == data
    print("selftest ok")


# ---------------------------------------------------------------- command line

def progress(done, total):
    print(f"\r{done * 100 // total:3d} % of {total} B", end="" if done < total else "\n", file=sys.stderr)


def color(s):
    try:
        if len(s) == 6:
            return int(s, 16)
    except ValueError:
        pass
    raise argparse.ArgumentTypeError("colour as RRGGBB, e.g. ff0000")


def number(lo, hi):
    def conv(s):
        try:
            if lo <= int(s) <= hi:
                return int(s)
        except ValueError:
            pass
        raise argparse.ArgumentTypeError(f"a number {lo}..{hi}")
    return conv


def entry(s):
    i, _, r = s.partition(":")
    return number(1, 65535)(i), number(1, 65535)(r or 1)


def run(a):
    dev = Dev(a.host, a.port)
    if a.cmd == "info":
        r = info(dev)
        up = r["uptime_ms"] // 1000
        print(f"firmware {r['version'] >> 8}.{r['version'] & 255}, Wi-Fi {'ready' if r['net'] == 9 else 'starting'}"
              f" ({r['ssid']}), up {up // 3600}:{up // 60 % 60:02d}:{up % 60:02d}")
        mode = MODE[r["mode"]] if r["mode"] < len(MODE) else r["mode"]
        print(f"showing: {mode}" + (f" (item {r['playing']})" if r["playing"] else "") +
              f"; refresh {r['hz_x10'] / 10:.0f} Hz; brightness {r['bright']} (now {r['eff_bright']})")
        if r["items"] == 0xFFFF:
            print("library: not formatted (ledfw.py format --yes)")
        else:
            print(f"library: {r['items']} items, free {r['free'] / 2**20:.2f} MB "
                  f"(largest block {r['largest'] / 2**20:.2f} MB), base item {r['base'] or 'none'}")
        print(f"packets: {r['rx']} handled, {r['bad']} rejected")
    elif a.cmd == "bright":
        dev.call(CMD["bright"], bytes([a.value, int(a.save)]))
    elif a.cmd == "fill":
        dev.fill(a.rgb, a.ttl, a.bright)
    elif a.cmd == "live":
        frames, delays = load(a.files, a.delay)
        ttl = a.ttl if a.ttl is not None else 0 if len(frames) == 1 else min(max(1000, 2 * max(delays)), 65535)
        lv, t = Live(dev, ttl, a.bright), time.monotonic()
        while True:
            for f, d in zip(frames, delays):
                lv.show(f)
                t = max(t + d / 1000, time.monotonic() - 0.1)  # late: go on from now instead of rushing
                time.sleep(max(0.0, t - time.monotonic()))
            if not a.loop or len(frames) == 1:
                break
    elif a.cmd == "put":
        raw = open(a.files[0], "rb").read() if len(a.files) == 1 else b""
        if raw[:4] in (b"CLP1", b"PLS1"):
            data, typ = raw, T_CLIP if raw[:4] == b"CLP1" else T_PLAYLIST
        else:
            data, typ = clip(*load(a.files, a.delay)), T_CLIP
        name = a.name or os.path.splitext(os.path.basename(a.files[0]))[0]
        print(f"item {put(dev, data, typ, name, a.replace, progress)}: {len(data)} B")
    elif a.cmd == "playlist":
        print(f"item {put(dev, playlist(a.entries), T_PLAYLIST, a.name)}")
    elif a.cmd == "ls":
        base, its = cfg(dev)["base"], items(dev)
        print(" id  type         bytes  name")
        for it in its:
            print(f"{it['id']:3d}  {TYPE.get(it['type'], it['type']):8} {it['len']:9d}  {it['name']}"
                  + ("  (base)" if it["id"] == base else ""))
        r = info(dev)
        print(f"{len(its)} items, free {r['free'] / 2**20:.2f} MB (largest block {r['largest'] / 2**20:.2f} MB)")
    elif a.cmd == "get":
        it = next((i for i in items(dev) if i["id"] == a.id), None)
        if not it:
            raise DevError(f"no item {a.id}")
        data = get(dev, it, progress)
        with open(a.file, "wb") as fh:
            fh.write(data)
    elif a.cmd == "play":
        dev.play(a.id, a.ttl, a.bright, a.loop)
    elif a.cmd == "stop":
        dev.call(CMD["stop"])
    elif a.cmd == "base":
        dev.call(CMD["base"], struct.pack("<H", a.id))
    elif a.cmd == "rm":
        for i in a.ids:
            dev.call(CMD["del"], struct.pack("<H", i))
    elif a.cmd == "rename":
        dev.call(CMD["rename"], struct.pack("<H16s", a.id, name16(a.name)))
    elif a.cmd == "order":
        ids = [i["id"] for i in items(dev)]
        if set(a.ids) - set(ids):
            raise DevError(f"not in the library: {sorted(set(a.ids) - set(ids))}")
        new = list(dict.fromkeys(a.ids)) + [i for i in ids if i not in a.ids]
        dev.call(CMD["order"], struct.pack(f"<{len(new)}H", *new))
    elif a.cmd == "format":
        if not a.yes:
            raise DevError("this erases every item in the library: add --yes")
        dev.call(CMD["format"], struct.pack("<I", FORMAT_MAGIC))
    elif a.cmd == "wifi":
        if not wifi_ok(a.ssid, 1, 32):
            raise DevError("network name: 1..32 printable ASCII characters without space , \" \\")
        psk = getpass.getpass("new Wi-Fi password (8..63 characters, not shown): ")
        if not wifi_ok(psk, 8, 63):
            raise DevError("password: 8..63 printable ASCII characters without space , \" \\")
        if getpass.getpass("the same password again: ") != psk:
            raise DevError("the passwords differ; nothing changed")
        s, p = a.ssid.encode(), psk.encode()
        dev.call(CMD["wifi"], bytes([len(s)]) + s + bytes([len(p)]) + p)
        print(f"saved; the backpack now restarts its Wi-Fi as {a.ssid}: join that network with the new password "
              "(SW1 held 3 s brings back the default name and password)")
    elif a.cmd == "cfg":
        r = cfg(dev)
        print(f"Wi-Fi {r['ssid']} (password: {r['psk_len']} characters)\nbrightness {r['bright']}, gamma "
              f"{'2.2' if r['gamma'] else 'off'}, power cap {r['pcap']}/255, base item {r['base'] or 'none'}\n"
              f"display: CLK period {r['period']}, extra {r['extra']}, LSB time {r['unit']} (108 MHz ticks)")
    elif a.cmd == "disp":
        r = cfg(dev)
        v = [r[k] if getattr(a, k) is None else getattr(a, k) for k in ("period", "extra", "unit", "gamma", "pcap")]
        dev.call(CMD["disp"], bytes(v + [int(a.save)]))
    elif a.cmd == "reboot":
        dev.call(CMD["reboot"], struct.pack("<I", REBOOT_MAGIC))


def args(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], epilog=__doc__.split("\n\n", 1)[1],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default="192.168.43.1")
    ap.add_argument("--port", type=int, default=PORT)
    sub = ap.add_subparsers(dest="cmd", required=True)
    byte, ms, ident = number(0, 255), number(0, 65535), number(1, 65535)
    over = argparse.ArgumentParser(add_help=False)
    over.add_argument("--ttl", type=ms, default=0, help="ms; 0 = stays")
    over.add_argument("--bright", type=byte, default=0, help="0..255; 0 = the global brightness")
    for name in ("selftest", "info", "ls", "stop", "cfg", "reboot"):
        sub.add_parser(name)
    p = sub.add_parser("bright")
    p.add_argument("value", type=byte)
    p.add_argument("--save", action="store_true")
    p = sub.add_parser("fill", parents=[over])
    p.add_argument("rgb", type=color)
    p = sub.add_parser("live")  # its own --ttl: set_defaults on a shared parent option would change fill/play too
    p.add_argument("files", nargs="+")
    p.add_argument("--ttl", type=ms, help="ms; 0 = stays (default: 0 for one image, else 2 frame times, >= 1000)")
    p.add_argument("--bright", type=byte, default=0, help="0..255; 0 = the global brightness")
    p.add_argument("--delay", type=ms, help="ms of every frame (default: the file's own, else 100)")
    p.add_argument("--loop", action="store_true")
    p = sub.add_parser("put")
    p.add_argument("files", nargs="+")
    p.add_argument("--name")
    p.add_argument("--replace", type=ident, default=0, metavar="ID")
    p.add_argument("--delay", type=ms, help="ms of every frame (default: the file's own, else 100)")
    p = sub.add_parser("playlist")
    p.add_argument("name")
    p.add_argument("entries", nargs="+", type=entry, metavar="ID[:REPEAT]")
    p = sub.add_parser("get")
    p.add_argument("id", type=ident)
    p.add_argument("file")
    p = sub.add_parser("play", parents=[over])
    p.add_argument("id", type=ident)
    p.add_argument("--loop", action="store_true")
    sub.add_parser("base").add_argument("id", type=number(0, 65535), help="0 = none (dark panel)")
    p = sub.add_parser("rename")
    p.add_argument("id", type=ident)
    p.add_argument("name")
    for name in ("rm", "order"):
        sub.add_parser(name).add_argument("ids", nargs="+", type=ident)
    sub.add_parser("format").add_argument("--yes", action="store_true")
    sub.add_parser("wifi").add_argument("ssid")
    p = sub.add_parser("disp")
    for k in ("period", "extra", "unit", "gamma", "pcap"):
        p.add_argument("--" + k, type=byte)
    p.add_argument("--save", action="store_true")
    return ap.parse_args(argv)


def main(argv=None):
    a = args(argv)
    if a.cmd == "selftest":
        return selftest()
    try:
        run(a)
    except (DevError, OSError, ValueError, subprocess.CalledProcessError) as e:
        sys.exit(f"ledfw: {e}")
    except KeyboardInterrupt:
        sys.exit(130)


if __name__ == "__main__":
    main()

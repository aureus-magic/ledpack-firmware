#!/usr/bin/env python3
"""test_sim.py: the portable firmware (sim.c + store.c + play.c + proto.c) against the driver ledfw.py.

Builds the simulator in a temporary folder, starts it on 127.0.0.1 with an empty 16 MB flash file, and drives
it through a proxy that drops and duplicates datagrams. Checks the library (upload, read back, replace, delete,
rename, order, ids never reused, interrupted upload, catalog copy fallback after damage), the panel (PPM file),
ttl expiry, the power cap, Wi-Fi settings, reboot and persistence across a restart.

  python3 tests/test_sim.py [seed]
"""
import os
import random
import select
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
FW = os.path.join(HERE, "..", "firmware")
sys.path.insert(0, os.path.join(HERE, "..", "driver"))
import ledfw  # noqa: E402

N = ledfw.N
rnd = random.Random(int(sys.argv[1]) if len(sys.argv) > 1 else 7)


class Lossy(threading.Thread):
    """UDP proxy: drops `loss` of the datagrams each way and sends `dup` of them twice."""

    def __init__(self, target, loss, dup):
        super().__init__(daemon=True)
        self.target, self.loss, self.dup, self.client = target, loss, dup, None
        self.front = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.front.bind(("127.0.0.1", 0))
        self.back = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.back.bind(("127.0.0.1", 0))
        self.port, self.dropped = self.front.getsockname()[1], 0

    def run(self):
        while True:
            for s in select.select([self.front, self.back], [], [])[0]:
                d, addr = s.recvfrom(4096)
                if s is self.front:
                    self.client, out, to = addr, self.back, self.target
                else:
                    out, to = self.front, self.client
                if rnd.random() < self.loss:
                    self.dropped += 1
                    continue
                for _ in range(2 if rnd.random() < self.dup else 1):
                    out.sendto(d, to)


class Sim:
    def __init__(self, exe, tmp):
        self.exe, self.flash, self.ppm = exe, os.path.join(tmp, "flash.bin"), os.path.join(tmp, "frame.ppm")
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.bind(("127.0.0.1", 0))
        self.port = s.getsockname()[1]
        s.close()
        self.p = None

    def start(self):
        self.p = subprocess.Popen([self.exe, str(self.port), self.flash, self.ppm], stdout=subprocess.PIPE, text=True)
        assert self.p.stdout.readline().startswith("sim: 127.0.0.1")

    def stop(self):
        self.p.kill()
        self.p.wait()

    def frame(self):
        with open(self.ppm, "rb") as fh:
            d = fh.read()
        head = b"P6\n64 64\n255\n"
        assert d[:len(head)] == head and len(d) == len(head) + 3 * N
        return [int.from_bytes(d[len(head) + 3 * i:len(head) + 3 * i + 3], "big") for i in range(N)]

    def shows(self, want, what):
        end = time.monotonic() + 2
        while time.monotonic() < end:
            if self.frame() == want:
                return
            time.sleep(0.01)
        raise AssertionError(f"panel does not show {what}")


def frames(k, n_cols):
    cols = [rnd.randrange(1 << 24) for _ in range(n_cols)]
    f = [cols[(p // 5 + p // 64 // 3) % n_cols] for p in range(N)]
    out = [f]
    for _ in range(k - 1):
        f = list(f)
        for _ in range(200):
            f[rnd.randrange(N)] = rnd.choice(cols)
        out.append(f)
    return out


def expect_error(fn, text):
    try:
        fn()
    except ledfw.DevError as e:
        assert text in str(e), (text, str(e))
        return
    raise AssertionError(f"no error ({text})")


def main():
    tmp = tempfile.mkdtemp(prefix="ledfw-sim-")
    exe = os.path.join(tmp, "sim")
    subprocess.run(["cc", "-O1", "-g", "-Wall", "-Wextra", "-Werror", "-std=c11", "-D_DEFAULT_SOURCE",
                    "-fsanitize=address,undefined", "-o", exe] +
                   [os.path.join(FW, f) for f in ("sim.c", "store.c", "play.c", "proto.c")], check=True)
    sim = Sim(exe, tmp)
    sim.start()
    proxy = Lossy(("127.0.0.1", sim.port), 0.12, 0.05)
    proxy.start()
    lossy = dev = ledfw.Dev("127.0.0.1", proxy.port, tries=12, first=0.05)  # every request may need retries
    try:
        r = ledfw.info(dev)
        assert r["items"] == 0xFFFF and r["ssid"] == "LEDPACK-BEEF" and r["version"] == 0x0100, r
        c = ledfw.cfg(dev)  # blank flash: every display default (extra 0 is valid, so it must be set, not clamped)
        assert (c["period"], c["extra"], c["unit"], c["gamma"], c["pcap"], c["bright"]) == \
            (18, 1, 48, 1, 128, 128), c  # config.h
        expect_error(lambda: ledfw.put(dev, b"x", 9, "x"), "not formatted")
        expect_error(lambda: dev.call(ledfw.CMD["format"], struct.pack("<I", 1)), "bad argument")
        ledfw.main(["--port", str(sim.port), "--host", "127.0.0.1", "format", "--yes"])
        r = ledfw.info(dev)
        assert r["items"] == 0 and r["free"] == r["largest"] == 0xFD0000, r

        # uploads through the lossy proxy, read back
        fa = frames(3, 300)
        a = ledfw.clip(fa, [100, 120, 140])
        ida = ledfw.put(lossy, a, ledfw.T_CLIP, "anim")
        big = rnd.randbytes(300_000)
        idb = ledfw.put(dev, big, 9, "raw")
        still = frames(1, 6)[0]
        s = ledfw.clip([still], [0])
        ids = ledfw.put(lossy, s, ledfw.T_CLIP, "still")
        assert (ida, idb, ids) == (1, 2, 3)
        its = ledfw.items(dev)
        assert [(i["id"], i["len"], i["crc"], i["name"]) for i in its] == \
            [(1, len(a), zlib.crc32(a), "anim"), (2, len(big), zlib.crc32(big), "raw"),
             (3, len(s), zlib.crc32(s), "still")]
        assert ledfw.get(lossy, its[0]) == a and ledfw.get(dev, its[1]) == big
        assert its[1]["addr"] % 4096 == 0 and its[1]["addr"] >= its[0]["addr"] + len(a)

        # panel: play, fill with ttl, base, live
        sim.shows([0] * N, "dark (no base)")
        lossy.play(ids)
        sim.shows(still, "the still clip")
        ledfw.Dev("127.0.0.1", sim.port).fill(0x00FF00, ttl=1000)  # no proxy: lost replies could outlast the ttl
        sim.shows([0x00FF00] * N, "green")
        sim.shows([0] * N, "dark after the ttl")
        dev.call(ledfw.CMD["base"], struct.pack("<H", ids))
        sim.shows(still, "the base item")
        lv = ledfw.Live(lossy, ttl=0)
        f1 = frames(1, 300)[0]
        lv.show(f1)
        sim.shows(f1, "live frame 1")
        f2 = list(f1)
        for k in range(0, N, 3):
            f2[k] = rnd.randrange(1 << 24)
        lv.show(f2)
        sim.shows(f2, "live frame 2 (delta)")
        lv.show(f2)
        lossy.play(ida, loop=True)
        time.sleep(0.5)
        assert ledfw.info(dev)["mode"] == 2 and ledfw.info(dev)["playing"] == ida
        dev.call(ledfw.CMD["stop"])
        sim.shows(still, "the base after stop")

        # library edits
        old = ledfw.items(dev)
        ledfw.main(["--port", str(sim.port), "--host", "127.0.0.1", "rename", "1", "first"])
        ledfw.main(["--port", str(sim.port), "--host", "127.0.0.1", "order", "3", "1"])
        assert [(i["id"], i["name"]) for i in ledfw.items(dev)] == [(3, "still"), (1, "first"), (2, "raw")]
        dev.call(ledfw.CMD["del"], struct.pack("<H", 2))
        assert [i["id"] for i in ledfw.items(dev)] == [3, 1]
        id4 = ledfw.put(dev, b"four", 9, "four")
        dev.call(ledfw.CMD["del"], struct.pack("<H", id4))
        id5 = ledfw.put(dev, b"five", 9, "five")
        assert (id4, id5) == (4, 5), (id4, id5)  # deleted ids are not handed out again
        a2 = ledfw.clip(frames(2, 40), [50, 50])
        assert ledfw.put(lossy, a2, ledfw.T_CLIP, "anim2", replace=1) == 1
        it1 = [i for i in ledfw.items(dev) if i["id"] == 1][0]
        assert it1["name"] == "anim2" and ledfw.get(dev, it1) == a2
        expect_error(lambda: dev.call(ledfw.CMD["order"], struct.pack("<2H", 3, 3)), "bad argument")
        expect_error(lambda: dev.call(ledfw.CMD["del"], struct.pack("<H", 99)), "not found")
        expect_error(lambda: dev.play(99), "not found")
        pl = ledfw.put(dev, ledfw.playlist([(3, 1), (1, 2)]), ledfw.T_PLAYLIST, "list")
        dev.play(pl, loop=True)
        time.sleep(0.3)
        assert ledfw.info(dev)["playing"] == pl

        # an interrupted upload leaves nothing behind
        free = ledfw.info(dev)["free"]
        r = dev.call(ledfw.CMD["put_begin"], struct.pack("<IIBBH16s", 9000, 1, 9, 0, 0, b"lost"))
        dev.call(ledfw.CMD["put_data"], struct.pack("<HI", struct.unpack_from("<H", r)[0], 0) + bytes(1000))
        id8 = ledfw.put(dev, b"six" * 100, 9, "six")
        assert ledfw.info(dev)["free"] == free - 4096 and id8 == 8, (ledfw.info(dev)["free"], free, id8)

        def wrong_crc():
            r = dev.call(ledfw.CMD["put_begin"], struct.pack("<IIBBH16s", 3, 5, 9, 0, 0, b"bad"))
            i = struct.unpack_from("<H", r)[0]
            dev.call(ledfw.CMD["put_data"], struct.pack("<HI", i, 0) + b"abc")
            dev.call(ledfw.CMD["put_end"], struct.pack("<H", i))
        expect_error(wrong_crc, "CRC mismatch")
        assert ledfw.info(dev)["free"] == free - 4096

        # settings: power cap, display, Wi-Fi; reboot keeps them
        dev.call(ledfw.CMD["disp"], bytes([8, 1, 60, 1, 200, 1]))
        lossy.fill(0xFFFFFF, bright=255)
        time.sleep(0.15)
        assert ledfw.info(dev)["eff_bright"] == 200
        lossy.fill(0xFF0000, bright=255)
        time.sleep(0.15)
        assert ledfw.info(dev)["eff_bright"] == 255  # one colour channel = 1/3 of all-white: under the cap
        dev.call(ledfw.CMD["wifi"], b"\x09TestNet-1\x08abcdefgh")
        expect_error(lambda: dev.call(ledfw.CMD["wifi"], b"\x03a b\x08abcdefgh"), "bad argument")
        expect_error(lambda: dev.call(ledfw.CMD["wifi"], b"\x03abc\x07abcdefg"), "bad argument")
        c = ledfw.cfg(dev)
        assert (c["ssid"], c["psk_len"], c["unit"], c["pcap"]) == ("TestNet-1", 8, 60, 200), c
        dev.call(ledfw.CMD["reboot"], struct.pack("<I", ledfw.REBOOT_MAGIC))
        sim.shows(still, "the base after reboot")
        assert ledfw.cfg(dev) == c
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        bad = ledfw.info(dev)["bad"]
        sock.sendto(b"LP\x01\x00\x00\x00\x00\x00\x00\x00", ("127.0.0.1", sim.port))
        time.sleep(0.05)
        assert ledfw.info(dev)["bad"] == bad + 1

        # restart the process: everything is in the flash file; then damage the newest catalog copy
        before = ledfw.items(dev)
        sim.stop()
        sim.start()
        assert ledfw.items(dev) == before and ledfw.cfg(dev) == c
        sim.shows(still, "the base after a restart")
        dev.call(ledfw.CMD["rename"], struct.pack("<H16s", 3, b"renamed"))
        sim.stop()
        with open(sim.flash, "r+b") as fh:
            seqs = []
            for at in (0xFF2000, 0xFF4000):
                fh.seek(at)
                seqs.append(struct.unpack("<II", fh.read(8))[1])
            fh.seek((0xFF2000, 0xFF4000)[seqs.index(max(seqs))] + 32 + 20)
            fh.write(b"X")  # one byte of the first entry's name
        sim.start()
        assert ledfw.items(dev) == before, "the older catalog copy was not used"
        print(f"test_sim ok ({proxy.dropped} datagrams dropped by the proxy; old catalog: {len(old)} items)")
    finally:
        sim.stop()
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()

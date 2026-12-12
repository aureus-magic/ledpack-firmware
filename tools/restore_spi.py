#!/usr/bin/env python3
"""Writes a factory image back to the start of the SPI flash over Wi-Fi, with the custom firmware running.

  python3 tools/restore_spi.py FILE --yes [--host 192.168.43.1]

FILE is one of these two:
  - the factory fonts file exyw-a_v2.7.4_spi-fonts-0x000000.bin (1,961,984 bytes). If the library has overwritten
    the factory settings, which start right behind the fonts at 0x1DF000, the factory firmware starts with default
    settings: network YSTLVDEFIDV5, the factory default password, and no programs.
  - your own 16 MB dump (spi.bin of tools/spi_dump.py). Its first 0xFD0000 bytes are written, without the 0xFF
    bytes at the end: fonts, your settings, and your programs.

THIS DELETES THE LIBRARY of the custom firmware: the tool formats it, uploads FILE as one raw item, which then
lies at address 0 of the SPI flash, reads it back, and compares. Every other area keeps what it holds: the flash
behind FILE, and 0xFD0000-0xFFFFFF with the settings and the catalog of the custom firmware.

This is step 1 of the way back to the factory firmware. Step 2 is "tools/fw_flash.py restore", with no upload in
between. THE WHOLE WAY BACK HAS NOT BEEN TESTED ON HARDWARE: this tool ran against the simulator
(firmware/sim.c), and the start of the factory firmware with the fonts file alone was checked in a CPU emulator.

The custom firmware must be able to write: use the installed firmware or fw_ram.bin. The test image fw_test.bin
keeps the SPI flash read-only.
"""
import argparse
import hashlib
import os
import struct
import sys
import zlib

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "driver"))
import ledfw  # noqa: E402

FONTS, DUMP, LIMIT = 1961984, 0x1000000, 0xFD0000  # LIMIT: end of the library area (LIB_END in store.c)
FONTS_SHA256 = "037cff911219852eba61b337e7845c20d38140e18d93e2fafceaab193e711586"  # EXYW-A V2.7.4
CATALOG = ((0xFF2000, 0xFF4000), b"CAT1")  # the catalog of the custom firmware, two copies (store.c)
AGAIN = "Do not restore the MCU flash before this command has ended without an error: the SPI flash may be incomplete."
T_RAW, NAME, RATE = 255, "factory spi", 21000  # RATE: measured upload speed, bytes per second


def select(data):
    """File content -> the bytes to write."""
    custom = any(data[a:a + 4] == CATALOG[1] for a in CATALOG[0])
    if len(data) == DUMP:
        if data[LIMIT:].count(0xFF) != DUMP - LIMIT:
            print(f"WARNING: the dump has data at or above {LIMIT:#x}. This way cannot write that part; it stays as "
                  "the custom firmware left it.")
        data = data[:LIMIT].rstrip(b"\xff")
    elif len(data) != FONTS:
        raise ledfw.DevError(f"the file has {len(data)} bytes: expected the factory fonts file ({FONTS}) or a dump of "
                             f"the whole SPI flash ({DUMP})")
    if len(data) < FONTS:
        raise ledfw.DevError("the dump is blank where the fonts must be: this is not a dump of the factory state")
    same = hashlib.sha256(data[:FONTS]).hexdigest() == FONTS_SHA256
    if custom and not same:
        raise ledfw.DevError("the dump holds the library of the custom firmware where the factory fonts must be: use a "
                             "dump made before the installation, or the factory fonts file")
    print("fonts area: " + ("same as in EXYW-A V2.7.4" if same else "NOT the one of EXYW-A V2.7.4. Was this dump made "
                            "while the factory firmware was installed?"))
    return data


def restore(dev, data):
    ledfw.info(dev)  # quick error when the backpack cannot be reached
    print("formatting the library ...", flush=True)
    dev.call(ledfw.CMD["format"], struct.pack("<I", ledfw.FORMAT_MAGIC))
    # The answer names the address before anything is written; put() then repeats the same request and gets the
    # same answer.
    r = dev.call(ledfw.CMD["put_begin"], struct.pack("<IIBBH16s", len(data), zlib.crc32(data), T_RAW, 0, 0,
                                                     ledfw.name16(NAME)))
    addr = struct.unpack("<HI", r)[1]
    if addr != 0:
        raise ledfw.DevError(f"the upload would start at {addr:#x}, not at 0: stopped, no data written")
    print("uploading ...", flush=True)
    id_ = ledfw.put(dev, data, T_RAW, NAME, progress=ledfw.progress)
    its = ledfw.items(dev)
    if [(i["id"], i["addr"], i["len"]) for i in its] != [(id_, 0, len(data))]:
        raise ledfw.DevError(f"the library does not hold this one item at address 0: {its}")
    print("reading back ...", flush=True)
    if ledfw.get(dev, its[0], ledfw.progress) != data:
        raise ledfw.DevError("the data read back differ from the file")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], epilog=__doc__.split("\n\n", 1)[1],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file", metavar="FILE")
    ap.add_argument("--yes", action="store_true", help="delete the library of the custom firmware and write FILE")
    ap.add_argument("--host", default="192.168.43.1")
    ap.add_argument("--port", type=int, default=ledfw.PORT)
    a = ap.parse_args()
    try:
        with open(a.file, "rb") as fh:
            data = select(fh.read())
        print(f"{len(data)} B for SPI flash 0x000000-{len(data) - 1:#08x}: about {len(data) / RATE / 60:.1f} min at "
              f"{RATE // 1000} kB/s, then the read-back")
        if not a.yes:
            sys.exit("This deletes every item in the library of the custom firmware. To go on, add --yes")
        restore(ledfw.Dev(a.host, a.port), data)
    except KeyboardInterrupt:
        sys.exit(f"\nrestore_spi: interrupted. {AGAIN}")
    except (ledfw.DevError, OSError) as e:
        hint = ""
        if str(e) == ledfw.STATUS[6]:  # "flash error"
            hint = ("\nThe running firmware could not write the SPI flash. The test image fw_test.bin keeps it "
                    "read-only on purpose: use the installed custom firmware, or\n"
                    "  python3 tools/fw_ram.py start firmware/prebuilt/fw_ram.bin")
        sys.exit(f"\nrestore_spi: {e}{hint}\n{AGAIN}")
    print("\nThe SPI flash holds the file. Next step, with no upload, format, or delete in between:\n"
          "  python3 tools/fw_flash.py restore --backup backup/<...>-mcu/flash.bin")


if __name__ == "__main__":
    main()

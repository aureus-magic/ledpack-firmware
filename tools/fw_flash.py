#!/usr/bin/env python3
"""Installs the custom firmware in the MCU flash over SWD, or puts the factory firmware back.

  python3 tools/fw_flash.py install --backup backup/<...>-mcu/flash.bin [IMAGE]
  python3 tools/fw_flash.py restore --backup backup/<...>-mcu/flash.bin

IMAGE: default firmware/prebuilt/fw_flash.bin. "restore" writes the whole application area of the backup.
--backup: your own 128 KB dump made with "tools/swd_read.py dump" while the factory firmware was installed.

Erases and writes only 2 KB pages of the application area (0x08002000-0x0801FFFF), and only those that the image
covers. The factory bootloader (0x08000000-0x080017FF), the parameter page (0x08001800-0x08001FFF), and the option
bytes are not touched. Order of the steps:
  1. check the image and the backup (it must hold a program, and not the custom firmware); reset and halt the core
  2. stop if the bootloader in the chip is not CL_IAP V0.3 (SHA-256) or differs from the backup, or if the chip
     holds a factory program that is not the one in the backup
  3. erase, write, verify
  4. read everything back: bootloader and parameter page unchanged, image correct, the area behind it unchanged
  5. only if all of that is true: reset and run. Otherwise the core stays halted.
While the core is halted after a reset, no program drives the panel: its lines float.

Every command for OpenOCD passes guard_flash(); the flash bank exists only in the session of this tool. "restore"
writes the MCU flash only: if the custom firmware has changed the SPI flash, run tools/restore_spi.py first.
Scratch files and log: backup/logs/.
"""
import argparse
import hashlib
import re
import struct
import sys
from pathlib import Path

from swd_common import ROOT, SRAM, TCL_SPECIAL, WORK, Session, is_custom, options, plain_name

IMAGE = ROOT / "firmware" / "prebuilt" / "fw_flash.bin"
FLASH, PARAM, APP, END, PAGE = 0x08000000, 0x08001800, 0x08002000, 0x08020000, 2048
BOOT_SHA256 = "ffc6a2e004f6c75540bf6cc102297c7bf076368f125f13cfbb44d9f1954f1dea"  # CL_IAP V0.3, 0x0000-0x17FF
UPDATE_MAGIC = 0x5A3CA5C3  # first word of the parameter page: the bootloader installs an update at the next start


def guard_flash(cmd, folder):
    """PermissionError for everything except reads, reset and halt, and erasing or writing whole pages of the
    application area."""
    t = cmd.split() if not TCL_SPECIAL & set(cmd) else []
    local = lambda s: plain_name(s) and (folder / s).is_file()  # noqa: E731
    num = lambda s: int(s, 0)  # noqa: E731
    if t[:1] == ["read_memory"] or t in (["reset", "halt"], ["reset", "run"], ["flash", "probe", "0"],
                                         ["flash", "info", "0"], ["shutdown"]):
        return
    if t[:1] == ["dump_image"] and len(t) == 4 and plain_name(t[1]):
        return
    if t[:1] == ["verify_image"] and len(t) == 4 and local(t[1]) and t[3] == "bin":
        return
    if t[:2] == ["flash", "erase_address"] and len(t) == 4:
        a, n = num(t[2]), num(t[3])
        if APP <= a and a % PAGE == 0 and 0 < n and n % PAGE == 0 and a + n <= END:
            return
    if t[:2] == ["flash", "write_image"] and len(t) == 5 and local(t[2]) and t[4] == "bin":
        a = num(t[3])
        if APP <= a and a % PAGE == 0 and a + (folder / t[2]).stat().st_size <= END:
            return
    raise PermissionError(f"the guard refused: {cmd}")


def need(ok, text):
    if not ok:
        raise RuntimeError(text)


def check_image(image, what):
    """The bootloader jumps to the image without any check, so this is the place for it."""
    need(8 <= len(image) <= END - APP, f"{what}: {len(image)} B, must be 8 to {END - APP} B")
    sp, entry = struct.unpack_from("<II", image)
    need(SRAM[0] < sp <= SRAM[1] and entry & 1 and APP <= entry - 1 < APP + len(image),
         f"{what} is not a program for {APP:#010x} (initial SP {sp:#010x}, reset vector {entry:#010x})")


def read(o, name, a, n):
    o(f"dump_image {name} {a:#x} {n:#x}")
    d = (o.folder / name).read_bytes()
    need(len(d) == n, f"{name}: short read")
    return d


def flash(o, image, backup, step):
    """Steps 1 (halt) to 5 of the docstring. step tells the caller how far it came."""
    n = -(-len(image) // PAGE) * PAGE
    boot_n, code_n = APP - FLASH, PARAM - FLASH
    (o.folder / "image.bin").write_bytes(image)
    o("reset halt")
    o("flash probe 0")
    info = o("flash info 0")
    # "flash info" lists the 4 KB write-protection blocks; erase pages are 2 KB (OpenOCD refuses an erase range that
    # is not page-aligned), and the read-back below compares the whole application area
    need("stm32f1x at 0x08000000, size 0x00020000" in info and " protected" not in info.replace("not protected", ""),
         f"the flash is not 128 KB or is write-protected:\n{info}")
    boot = read(o, "boot_before.bin", FLASH, boot_n)
    need(hashlib.sha256(boot[:code_n]).hexdigest() == BOOT_SHA256,
         "the bootloader in this chip is not CL_IAP V0.3 (SHA-256 of 0x08000000-0x080017FF differs). The custom "
         "firmware was only tested behind that bootloader, so this tool does not write to this chip.")
    need(boot[:code_n] == backup[:code_n], "the bootloader in the chip differs from the one in the backup")
    need(struct.unpack_from("<I", boot, code_n)[0] != UPDATE_MAGIC,
         "the factory bootloader has an update to install: it would overwrite the new program at the next start. "
         "Start the installed firmware once, then try again.")
    before = read(o, "app_before.bin", APP, END - APP)
    # the pages behind the image stay as they are in every install, so they also show the right backup when this is
    # the second try after an interrupted one ("restore" covers the whole area: nothing to compare)
    need(is_custom(before) or before[n:] == backup[APP - FLASH + n:],
         "the program in this chip is not the one in the backup, so the backup is no way back. Make a new dump with "
         "\"python3 tools/swd_read.py dump\". If an earlier \"restore\" was interrupted, repeat that first.")
    print(f"bootloader: CL_IAP V0.3, same as in the backup; erasing {n // PAGE} pages from {APP:#010x} and writing "
          f"{len(image)} B", flush=True)
    step["written"] = True
    o(f"flash erase_address {APP:#x} {n:#x}")
    o(f"flash write_image image.bin {APP:#x} bin")
    o(f"verify_image image.bin {APP:#x} bin")
    app = read(o, "app_after.bin", APP, END - APP)
    boot2 = read(o, "boot_after.bin", FLASH, boot_n)
    checks = {"bootloader unchanged": boot2[:code_n] == boot[:code_n],
              "parameter page unchanged": boot2[code_n:] == boot[code_n:],
              "image correct": app[:len(image)] == image,
              "rest of its last page blank": app[len(image):n] == b"\xff" * (n - len(image)),
              "area behind it unchanged": app[n:] == before[n:]}
    for text, ok in checks.items():
        print(f"  {text}: {'yes' if ok else 'NO'}", flush=True)
    need(all(checks.values()), "the check after writing failed")
    step["checked"] = True
    o("reset run")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], epilog=__doc__.split("\n\n", 1)[1],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=("install", "restore"))
    ap.add_argument("image", nargs="?", metavar="IMAGE", help=f"install: default {IMAGE.relative_to(ROOT)}")
    ap.add_argument("--backup", required=True, metavar="FILE", help="your dump of the MCU flash (131,072 bytes)")
    options(ap)
    a = ap.parse_intermixed_args()  # IMAGE may follow the options
    if a.action == "restore" and a.image:
        ap.error("restore writes the application area of the backup and takes no IMAGE")
    step = {"written": False, "checked": False}
    try:
        backup = Path(a.backup).read_bytes()
        need(len(backup) == END - FLASH, f"{a.backup}: {len(backup)} B, a dump of the MCU flash has {END - FLASH} B")
        app = backup[APP - FLASH:]
        check_image(app, "the application area of the backup")
        need(not is_custom(app), "the backup holds the custom firmware, not the factory firmware. Use a dump made "
             "before the installation, or exyw-a_v2.7.4_mcu-flash-128k.bin of the repository ledpack-factory-firmware.")
        factory = sorted({m.decode() for m in re.findall(rb"EXYW-[\w#]{1,24}|V\d\.\d\.\d{1,2}", app)})
        print("backup:", " ".join(factory) or "no EXYW version string found, so the firmware in it is unknown",
              flush=True)
        image = Path(a.image or IMAGE).read_bytes() if a.action == "install" else app
        if a.action == "install":
            check_image(image, a.image or IMAGE.name)
        with Session(a.openocd, a.khz, WORK, "openocd_flash.log", guard_flash, (
                "gd32.cpu configure -work-area-phys 0x20000000 -work-area-size 0x2000 -work-area-backup 0",
                "flash bank gd32.flash stm32f1x 0x08000000 0 0 0 gd32.cpu")) as o:
            flash(o, image, backup, step)
        print("written and checked; the MCU has restarted (bootloader, then 0x08002000)")
    except (RuntimeError, OSError, KeyboardInterrupt) as e:
        print(f"\nfw_flash: {str(e) or 'interrupted'}", file=sys.stderr)
        if not step["written"]:
            sys.exit('Nothing was written. If the panel stays dark or shows a still line, "python3 tools/fw_ram.py '
                     'reset" or switching the backpack off and on starts the installed firmware.')
        if step["checked"]:
            sys.exit("The flash is written and checked; only the restart failed. Switch the backpack off and on.")
        sys.exit("The application area may be incomplete, so the core was left halted. Keep the backpack powered, "
                 "check the wires, and run the same command again, or go back with:\n"
                 f"  python3 tools/fw_flash.py restore --backup \"{a.backup}\"\n"
                 "A power cut does not change this: both commands need only SWD, and the bootloader is not written.")


if __name__ == "__main__":
    main()

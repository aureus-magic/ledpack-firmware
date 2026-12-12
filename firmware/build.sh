#!/bin/sh
# build.sh: firmware images (arm-none-eabi-gcc), then checks.
#   build/fw_test.bin   RAM run; takes over the factory Wi-Fi (no password needed); SPI flash read-only
#   build/fw_ram.bin    RAM run; own Wi-Fi start-up (LEDPACK-xxxx); SPI flash writes allowed
#   build/fw_flash.bin  for the MCU flash at 0x08002000, behind the CL_IAP bootloader
#   build/fw_probe.bin  RAM run like fw_ram, plus the landing probe (disp.c); its own test pattern
# The compiler comes from PATH, or from the folder in TOOLCHAIN, for example
#   TOOLCHAIN=$HOME/xpack-arm-none-eabi-gcc-15.2.1-1.1/bin ./build.sh
# Checks: sizes, start vectors, and no word in any image pointing at the flash controller
# (FMC 0x40022000-0x400223FF) or the option bytes (0x1FFFF800-0x1FFFF80F). Then the images
# are compared with prebuilt/SHA256SUMS: xPack GNU Arm Embedded GCC 15.2.1-1.1 reproduces
# them byte for byte, another version may not (that is a note, not an error).
set -eu
cd "$(dirname "$0")"
T=${TOOLCHAIN:+$TOOLCHAIN/}arm-none-eabi-
command -v "${T}gcc" > /dev/null || { echo "${T}gcc not found: set TOOLCHAIN (see build.sh)" >&2; exit 1; }
CFLAGS="-mcpu=cortex-m3 -mthumb -O2 -g -ffreestanding -nostdlib -fno-tree-loop-distribute-patterns
 -ffunction-sections -fdata-sections -fstack-usage -Wall -Wextra -Werror -std=c11"
SRC="startup.c hw.c disp.c wifi.c main.c store.c play.c proto.c"
mkdir -p build
one() {
    name=$1 ld=$2
    shift 2
    # shellcheck disable=SC2086
    "${T}gcc" $CFLAGS "$@" -T "$ld" -Wl,--gc-sections -Wl,-Map="build/$name.map" -Wl,--no-warn-rwx-segments \
        -o "build/$name.elf" $SRC -lgcc
    "${T}objcopy" -O binary "build/$name.elf" "build/$name.bin"
    "${T}objdump" -d "build/$name.elf" > "build/$name.lst"
    "${T}nm" -n "build/$name.elf" > "build/$name.sym"
}
one fw_test link_ram.ld -DDEV_TAKEOVER -DSPI_READONLY
one fw_ram link_ram.ld
one fw_flash link_flash.ld
one fw_probe link_ram.ld -DPROBE
python3 - <<'EOF'
import hashlib, struct, sys
bad = []
ref = dict(reversed(l.split()) for l in open("prebuilt/SHA256SUMS") if l.strip())
for name, lo, hi in (("fw_test", 0x20000000, 0x20007800), ("fw_ram", 0x20000000, 0x20007800),
                     ("fw_flash", 0x08002000, 0x08020000), ("fw_probe", 0x20000000, 0x20007800)):
    b = open(f"build/{name}.bin", "rb").read()
    sym = {l.split()[2]: int(l.split()[0], 16) for l in open(f"build/{name}.sym") if len(l.split()) == 3}
    w = [struct.unpack_from("<I", b, i)[0] for i in range(0, len(b) - 3, 2)]
    bad += [f"{name}: {x:#x}" for x in w if 0x40022000 <= x < 0x40022400 or 0x1FFFF800 <= x < 0x1FFFF810]
    sp, reset = struct.unpack_from("<II", b, 0)
    if sp != 0x20010000 or not lo <= reset < lo + len(b) or lo + len(b) > hi:
        bad.append(f"{name}: sp {sp:#x} reset {reset:#x} size {len(b)}")
    if sym["dbg"] != 0x20000200:
        bad.append(f"{name}: dbg not at 0x20000200")
    same = hashlib.sha256(b).hexdigest() == ref.get(f"{name}.bin")
    print(f"{name}.bin: {len(b)} B, reset {reset:#x}, RAM used {sym['_eplanes'] - 0x20000000} B (+2 KB stack of 65536), "
          f"{'identical to' if same else 'DIFFERS from'} prebuilt/{name}.bin")
print("checks:", bad or "OK")
sys.exit(1 if bad else 0)
EOF

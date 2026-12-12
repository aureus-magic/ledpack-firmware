#!/bin/sh
# build.sh: the SPI helper program (runs in the SRAM of the GD32F105) -> build/spi_helper.bin, then checks.
# The compiler comes from PATH, or from the folder in TOOLCHAIN, for example
#   TOOLCHAIN=$HOME/xpack-arm-none-eabi-gcc-15.2.1-1.1/bin ./build.sh
# Checks: no word in the image points at the flash controller (FMC 0x40022000-0x400223FF) or the option bytes
# (0x1FFFF800-0x1FFFF80F). Then the image is compared with spi_helper.bin, the file that tools/spi_dump.py uses:
# xPack GNU Arm Embedded GCC 15.2.1-1.1 reproduces it byte for byte, another version may not (that is a note,
# not an error). To use your own build, copy it over spi_helper.bin.
set -eu
cd "$(dirname "$0")"
T=${TOOLCHAIN:+$TOOLCHAIN/}arm-none-eabi-
command -v "${T}gcc" > /dev/null || { echo "${T}gcc not found: set TOOLCHAIN (see build.sh)" >&2; exit 1; }
mkdir -p build
"${T}gcc" -mcpu=cortex-m3 -mthumb -Os -ffreestanding -fno-builtin -fno-tree-loop-distribute-patterns \
    -nostdlib -nostartfiles -Wall -Wextra -Werror -ffunction-sections -Wl,--gc-sections -Wl,--no-warn-rwx-segments \
    -T spi_helper.ld -Wl,-Map=build/spi_helper.map -o build/spi_helper.elf spi_helper.c
"${T}objcopy" -O binary build/spi_helper.elf build/spi_helper.bin
"${T}objdump" -d build/spi_helper.elf > build/spi_helper.lst
"${T}size" -A build/spi_helper.elf | grep -E '^\.(text|mbox|buffer|bss) '
python3 - <<'EOF'
import struct, sys
b = open("build/spi_helper.bin", "rb").read()
w = [struct.unpack_from("<I", b, i)[0] for i in range(0, len(b) - 3, 2)]
bad = [hex(x) for x in w if 0x40022000 <= x < 0x40022400 or 0x1FFFF800 <= x < 0x1FFFF810]
same = b == open("spi_helper.bin", "rb").read()
print(f"build/spi_helper.bin: {len(b)} B, {'identical to' if same else 'DIFFERS from'} spi_helper.bin; "
      f"words pointing at the FMC or the option bytes: {bad or 'none'}")
sys.exit(1 if bad else 0)
EOF

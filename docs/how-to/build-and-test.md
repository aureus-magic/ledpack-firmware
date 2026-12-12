# Build and test

This guide shows how to build the firmware images, check them against the prebuilt ones, and test the
firmware without and with a backpack.

You do not need to build anything to use the firmware: `firmware/prebuilt/` contains the images.

## Before you begin

| For | You need |
|---|---|
| The images | xPack GNU Arm Embedded GCC [15.2.1-1.1](https://github.com/xpack-dev-tools/arm-none-eabi-gcc-xpack/releases/tag/v15.2.1-1.1), a POSIX shell, Python 3 |
| The simulator and the tests | A C compiler named `cc`, Python 3.9 or later |
| A test on the device | An ST-Link V2 connected to J4 and OpenOCD: see [Get started](../getting-started.md) |

Run all commands from the repository root. The build and the automatic tests ran on macOS and on
Ubuntu 24.04, the test on the device on macOS only (Verified).

## Build the images

1. Unpack the compiler, and tell the build script where its `bin` folder is. You can skip this if
   `arm-none-eabi-gcc` is in your `PATH`:

   ```bash
   export TOOLCHAIN="$HOME/xpack-arm-none-eabi-gcc-15.2.1-1.1/bin"
   ```

2. Build:

   ```bash
   sh firmware/build.sh
   ```

   ```text
   fw_test.bin: 17376 B, reset 0x20000275, RAM used 63488 B (+2 KB stack of 65536), identical to prebuilt/fw_test.bin
   fw_ram.bin: 17816 B, reset 0x20000275, RAM used 63488 B (+2 KB stack of 65536), identical to prebuilt/fw_ram.bin
   fw_flash.bin: 17524 B, reset 0x8002151, RAM used 45908 B (+2 KB stack of 65536), identical to prebuilt/fw_flash.bin
   fw_probe.bin: 17972 B, reset 0x20000275, RAM used 63488 B (+2 KB stack of 65536), identical to prebuilt/fw_probe.bin
   checks: OK
   ```

The images are in `firmware/build/`, with a symbol table (`.sym`), a linker map (`.map`), a
disassembly (`.lst`), and the stack use of each function (`.su`).

**What the script checks.** It ends with an error if one of these conditions is not met:

- The stack pointer is 0x20010000, and the reset address is inside the image.
- The image fits: at most 30 KB for the SRAM images, 120 KB for the MCU flash.
- The debug mailbox is at 0x20000200.
- No word in the image points at the flash controller (0x40022000-0x400223FF) or the option bytes
  (0x1FFFF800-0x1FFFF80F).

The linker scripts also stop the build if code, data, and bit planes overlap or reach the stack.

**`DIFFERS from`** is a note, not an error. With unchanged sources, compiler version 15.2.1-1.1 gives
exactly the published images on macOS and on Linux (Verified); another version can give different bytes.
After a change of the sources, the images differ in any case.

To check the prebuilt images themselves:

```bash
cd firmware/prebuilt && shasum -a 256 -c SHA256SUMS && cd ../..
```

On Linux, use `sha256sum -c SHA256SUMS`.

## Run the automatic tests

These tests need no backpack:

```bash
python3 driver/ledfw.py selftest
python3 tests/test_sim.py
python3 tests/test_tools.py
```

| Test | Duration | What it checks |
|---|---|---|
| `ledfw.py selftest` | Seconds | Checksums, frames, picture encoder and decoder, clips, playlists, and uploads with lost blocks |
| `test_sim.py [SEED]` | About 15 s | The real driver against the firmware simulator, built with the address and undefined-behavior sanitizers. A proxy drops 12 % of the datagrams and duplicates 5 %. Covers uploads, playback, TTL, live pictures, power cap, settings, restart, and a damaged catalog |
| `test_tools.py [-v]` | Less than 1 minute | The programs in `tools/` against a simulated OpenOCD and the firmware simulator: command filters, dumps, installation and restore with errors, and refusal of wrong files |

The first two end with `selftest ok` and `test_sim ok (...)`, the third with `OK`. `test_tools.py`
works in a temporary copy of the repository and chooses a free TCP port, so it does not disturb a tool
that talks to the ST-Link. It skips two tests if their files are missing: one needs the repository
`ledpack-factory-firmware` next to this one, the other your own build in `firmware/build/`.

**What these tests do not cover:** `hw.c`, `disp.c`, and `wifi.c`, which exist only on the device. A
change to the display, the clock, the SPI driver, or the Wi-Fi module code needs a test on the
hardware.

## Run the simulator

The simulator is the portable part of the firmware (`store.c`, `play.c`, and `proto.c`) as a program
for your computer. Use it to try the driver or to develop your own sender.

1. Build and start it:

   ```bash
   cc -O1 -Wall -Wextra -o /tmp/ledsim firmware/sim.c firmware/store.c firmware/play.c firmware/proto.c
   /tmp/ledsim 9090 /tmp/ledsim_flash.bin /tmp/ledsim_frame.ppm
   ```

   The arguments are the UDP port, the file for the SPI flash, and the file for the picture. The flash
   file has 16 MB and keeps its content between runs. Delete it to start with an empty chip.

2. In a second terminal, use the driver with `--host 127.0.0.1`:

   ```bash
   python3 driver/ledfw.py --host 127.0.0.1 format --yes
   python3 driver/ledfw.py --host 127.0.0.1 put tools/calibration.ppm
   python3 driver/ledfw.py --host 127.0.0.1 play 1
   ```

3. Open `/tmp/ledsim_frame.ppm`. The simulator writes this file after each change of the picture.

4. End the simulator with Ctrl+C.

Differences from the device:

| Topic | Simulator |
|---|---|
| Network | Local only, without loss, delay, or rate limit |
| SPI flash | Follows the rules of the chip: a write that needs an erase first, or that crosses a page, ends the program. Erasing takes no time |
| Picture file | Colors as sent, before gamma and brightness |
| Refresh rate, Wi-Fi state | Fixed values: 240 Hz, ready |
| `wifi` | Changes the settings only |

## Test on the device

Test your own build from SRAM first. The MCU flash stays as it is, and a power cut brings the
installed firmware back.

1. Start the image:

   ```bash
   python3 tools/fw_ram.py start firmware/build/fw_test.bin
   ```

   | Image | Use it when |
   |---|---|
   | `fw_test.bin` | The factory firmware is installed, or you do not want any write to the SPI flash |
   | `fw_ram.bin` | You test the library or the settings. **It can write to the SPI flash:** make a [backup](back-up-your-backpack.md) first |

   Without the factory firmware in its normal state, `fw_test.bin` opens the network of the custom
   firmware instead of taking over the one of the factory firmware.

2. Read the counters while you use the backpack:

   ```bash
   python3 tools/fw_ram.py status
   ```

   `late shifts` must stay the same from one call to the next. `UART errors`, `restarts`, and SPI flash
   `errors` must not grow during normal use. The fields are described in
   [Debug mailbox](../reference/custom-firmware.md#debug-mailbox).

3. Look at the panel. The rounds and screens are listed in the
   [command-line reference](../reference/command-line.md#tools-panel_testpy).

   ```bash
   python3 tools/panel_test.py 3
   ```

   With `fw_ram.bin` and a formatted library, also run rounds 1, 2, and 4, and then
   `python3 tools/panel_test.py end`. Round 4 shows whether Wi-Fi traffic disturbs the picture.

4. If you changed `disp.c` or the display timing, measure when the data reach the panel:

   ```bash
   python3 tools/fw_ram.py start firmware/build/fw_probe.bin
   python3 tools/panel_probe.py --sym firmware/build/fw_probe.sym 18:255
   ```

   Join the network `LEDPACK-xxxx` before the second command. `--sym` is necessary because the
   addresses change with each build. The count after `outside` must be 0. The method is described in
   [Measurements](../reference/measurements.md#landing-probe).

   `fw_probe.bin` has only 12 bytes of SRAM left. If its link step fails after you add code, the other
   images can still fit.

5. Go back to the installed firmware:

   ```bash
   python3 tools/fw_ram.py reset
   ```

The SRAM images run slower than the installed firmware: 235 Hz instead of 245 Hz for the probe build
(Verified). A late shift in SRAM does not prove one in the MCU flash, and the other way round, so
repeat steps 2 and 3 after the installation.

## Install your build

When all tests pass:

```bash
python3 tools/fw_flash.py install --backup backup/<...>-mcu/flash.bin firmware/build/fw_flash.bin
```

Replace `<...>` with the name of your backup folder. The steps and the warnings are in
[Install the firmware](install-the-firmware.md).

## Where to change what

| Goal | Place |
|---|---|
| Default network name, password, brightness, timing | `firmware/config.h`. The defaults apply only where no settings are saved |
| A new command | `firmware/fw.h` (number), `handle()` in `firmware/proto.c`, `CMD` in `driver/ledfw.py` |
| Playback and status screen | `firmware/play.c` |
| Settings | `cfg_t` in `firmware/fw.h`, `cfg_load()` in `firmware/store.c`. A different size of `cfg_t` makes saved settings invalid, including the Wi-Fi password |
| Display | `firmware/disp.c`; read [Display engine](../explanation/display-engine.md) first |

`tests/test_sim.py` checks the default name prefix, brightness, and display settings and the version
number, so update it when you change them.

## See also

- [Custom firmware reference](../reference/custom-firmware.md)
- [Command-line reference](../reference/command-line.md)
- [Protocol](../reference/protocol.md)
- [Limitations](../explanation/limitations.md#ideas-and-what-stands-in-their-way): constraints for
  extensions

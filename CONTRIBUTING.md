# Contributing

Bug reports, results from other backpacks, and pull requests are welcome.

## Report a bug or a result

Use the issue templates:

- **Bug report** for a problem with the firmware, the driver, the tools, or the documentation.
- **Device report** for results from your backpack. All measurements in this repository come from one
  unit, so a second one is valuable even if everything works. The most useful result is the way back
  to the factory firmware, which nobody has tested on hardware.

Remove private data first; see [Private data](#private-data).

## Build

You need xPack GNU Arm Embedded GCC 15.2.1-1.1
([release page](https://github.com/xpack-dev-tools/arm-none-eabi-gcc-xpack/releases/tag/v15.2.1-1.1)).
With this version, the build on macOS and on Linux reproduces the images in `firmware/prebuilt/` byte
for byte (Verified). CI builds them on Linux and fails if an image differs.

```bash
TOOLCHAIN="$HOME/xpack-arm-none-eabi-gcc-15.2.1-1.1/bin" sh firmware/build.sh
```

The script writes to `firmware/build/`. It checks the sizes and the start vectors, and it stops with an
error if an image contains an address of the flash controller or of the option bytes. The last line is
`checks: OK`.

If you change the firmware, update the prebuilt images in the same pull request:

```bash
cp firmware/build/fw_*.bin firmware/prebuilt/
(cd firmware/prebuilt && shasum -a 256 *.bin > SHA256SUMS)
```

The details are in [Build and test](docs/how-to/build-and-test.md).

## Test

The tests need Python 3.9 or later and a C compiler (`cc`), but no backpack, no programmer, and no
network connection:

```bash
python3 driver/ledfw.py selftest
python3 tests/test_sim.py
python3 tests/test_tools.py
```

| Test | What it checks |
|---|---|
| `ledfw.py selftest` | Encoder, decoder, and packets of the driver |
| `test_sim.py [seed]` | The portable part of the firmware (`store.c`, `play.c`, `proto.c`), compiled for the computer, against the real driver. A proxy drops and duplicates datagrams; the seed selects which ones |
| `test_tools.py` | The programs in `tools/` against a simulated OpenOCD and the firmware simulator |

CI runs the same tests on Linux and macOS and builds the firmware.

On a backpack, run a new version from SRAM before you install it. The MCU flash stays unchanged, and a
power cycle starts the installed firmware:

```bash
python3 tools/fw_ram.py start firmware/build/fw_test.bin
python3 tools/fw_ram.py status
```

`fw_test.bin` keeps the SPI flash read-only. `fw_ram.bin` can write to it, so make a backup of the SPI
flash before you start that image.

## Measure

A change of the display timing, of an interrupt, or of a DMA channel can cause errors that appear only
with Wi-Fi traffic. Check such a change with the landing probe, with and without traffic:

```bash
python3 tools/fw_ram.py start firmware/build/fw_probe.bin
python3 tools/panel_probe.py 18:13 --quiet 10 --flood 30 --sym firmware/build/fw_probe.sym
```

The probe does not see the panel itself. So start `firmware/build/fw_ram.bin` and look at the pictures
of `python3 tools/panel_test.py 1`, `2`, `3`, and `4`. Rounds 1, 2, and 4 store clips in the library, so
they need an image that can write to the SPI flash, and a formatted library. At the end,
`python3 tools/fw_ram.py reset` starts the installed firmware.

State with every measurement: the image, the settings (CLK period, brightness), the traffic, the number
of samples, and the method. [Measurements](docs/reference/measurements.md) shows the form.

## Rules

### No vendor code

This repository is under the MIT License and holds only our own work. Do not add:

- images, fonts, or parts of the factory firmware;
- disassembled or decompiled code of the factory firmware, the bootloader, or the Wi-Fi module;
- confidential vendor documents, or links to them.

You can describe behavior in your own words and name addresses. The factory images are in
[a separate repository](https://github.com/aureus-magic/ledpack-factory-firmware).

### Private data

Never post or commit:

- dumps of your backpack. The SPI flash holds the device ID and the Wi-Fi password in plain text, and
  the SRAM can hold them too. The folder `backup/` is excluded from Git;
- the device ID, the network name `YS…`, Wi-Fi passwords, MAC addresses, and the unique ID of the MCU;
- photos that show the sticker with the device ID.

Use the placeholders `YS0123456789` and `LEDPACK-1A2B`.

### Safety

- No tool writes to the bootloader (0x08000000-0x080017FF), the parameter page, or the option bytes.
- The firmware has no code that writes the MCU flash.
- Every command for OpenOCD passes the guard function of its tool. Extend the guard and its tests
  together with a new command.
- Do not send unknown commands to the Wi-Fi module. A setting that the module stores could make it
  unreachable.

### Status labels

Mark each technical claim in the documentation with its status: **Verified**, **From the code**,
**Datasheet**, **Computed**, **Inferred**, or **Not tested**. The definitions are in
[Measurements](docs/reference/measurements.md#status-labels). Use Verified only for something that was
measured, read back from a chip, or reproduced by a test that ran.

## Code style

- Firmware: C11 without a vendor library, heap, or operating system. It must compile without warnings
  (`-Wall -Wextra -Werror`).
- Keep `store.c`, `play.c`, and `proto.c` free of hardware access, so that the simulator can run them.
- Python: compatible with 3.9, standard library only. Pillow stays optional.
- Keep the code short and direct. Comments say why, not what.

## Documentation style

The documentation follows the
[Google developer documentation style guide](https://developers.google.com/style) and the
[Diátaxis](https://diataxis.fr/) structure: tutorial, how-to guides, reference, and explanation. State
facts and their reasons, in the present tense.

## Submit a pull request

1. Create a branch from `main`.
2. Keep each pull request to one change, and add or update the tests for it.
3. Run the tests and the build.
4. Update `docs/` if the behavior, an option, or a default value changes.
5. Add an entry under "Unreleased" in [CHANGELOG.md](CHANGELOG.md).

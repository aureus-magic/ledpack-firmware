# Back up your backpack

This guide shows how to copy the MCU flash and the SPI flash of the backpack to your computer. You
need both copies to restore the original state later. Make them **before** you install the custom
firmware.

| Memory | Size | Contains | Can you replace it without a backup? |
|---|---|---|---|
| MCU flash | 128 KB | bootloader, parameter page, factory firmware | Yes, if your unit has the same version: the factory repository holds an image |
| SPI flash | 16 MB | fonts, device ID, network name and password, stored programs | Only the fonts. Your settings and programs exist nowhere else |

The status labels in this guide are explained in
[Measurements](../reference/measurements.md#status-labels).

**Risk:** the tools do not write to any flash. The OpenOCD configuration that they use has no
`flash bank`, so OpenOCD itself has no means to erase or program the MCU flash in these sessions.

| Step | Writes | Effect on the running backpack | Undo |
|---|---|---|---|
| `swd_read.py id`, `dump` | nothing | none: the MCU keeps running | not needed |
| `spi_dump.py` | a small program into SRAM | the factory firmware stops and the panel is dark for about 6 minutes | the tool resets the MCU at the end; a power cut does the same |

## Before you begin

- Connect the ST-Link as described in [Get started](../getting-started.md#connect-the-st-link), and
  make sure that `python3 tools/swd_read.py id` works.
- Use a charged power bank. Do not move the panel while a dump runs.

> **Warning:** If a row of LEDs stays brightly lit while the rest of the panel is dark, unplug the
> power bank at once. The panel is made to light each row for a short time only. `spi_dump.py` switches
> the panel off when it stops the MCU, so a lit row indicates a fault. Unplugging harms nothing: the
> dump only reads, and you can repeat it.

## Check the wiring with a multimeter (optional)

Expected values, measured on one unit with a power bank (Verified):

| Measure | Between | Expected |
|---|---|---|
| Continuity, backpack **not** powered | J4 `G` and the `GND` pad next to `LOG_RXD` | continuous beep |
| DC voltage, backpack powered | J4 `G` and J4 `3.3V` | 3.29 V |
| DC voltage, backpack powered | J4 `G` and J4 `JTCK` | about 0 V |
| DC voltage, backpack powered | J4 `G` and J4 `JTMS` | about 2.6 V, steady |
| DC voltage, ST-Link in USB and not connected to the board | ST-Link GND and its 3.3V pin | about 3.3 V |
| DC voltage, ST-Link in USB and not connected to the board | ST-Link GND and its 5V pin | about 5 V |

The last two rows confirm that the print on the case of your ST-Link is right. Why `JTMS` is below
3.3 V is unknown. SWD works with it.

## Back up the MCU flash

1. Run the dump:

   ```bash
   python3 tools/swd_read.py dump
   ```

   The tool first reads the identification and the read protection. Then it reads the 128 KB flash
   twice and compares the two copies, and it saves the boot ROM and a snapshot of the SRAM. At the
   default SWD speed of 100 kHz this takes about 2 minutes (Verified). The results are in
   `backup/<date-time>-mcu/`, and the copy of the flash is `flash.bin`.

2. Check the result:

   - The tool prints `The two reads of the flash are identical: saved as flash.bin`. If it prints
     `NO VALID BACKUP`, check the wires and repeat. Add `--khz 50` if necessary.
   - `Version strings` contains `V2.7.4`, or the version of your unit.
   - No line starts with `NOTE: the custom firmware is installed`. The version string alone proves
     nothing: it stays in the flash after the installation of the custom firmware.

3. Compare your copy with the published factory image:

   ```bash
   shasum -a 256 backup/*-mcu/flash.bin
   ```

   On Linux, `sha256sum` works the same way as `shasum -a 256`. For firmware V2.7.4 on the tested
   unit, the result is:

   ```text
   106b1b42cdb80f3b5c909ac0f0d730af0fef19fe9845689315ffd5ab22a0f6b0
   ```

   A different value means a different firmware version or a different parameter page. The public image
   can then be wrong for your unit, so your own copy is the only safe way back. Such a unit is not
   tested. The install tool compares the bootloader and refuses one that it does not know.

> **Read protection.** If `id` or `dump` reports that read protection is on, the tool does not read
> the flash. Do not remove the protection with other software: that erases the whole MCU flash,
> including the bootloader (Datasheet: GD32F10x User Manual, Rev. 3.0). On the tested unit, the
> protection is off.

## Back up the SPI flash

1. Run the dump:

   ```bash
   python3 tools/spi_dump.py
   ```

   The MCU stops, the panel goes dark, and a helper program in SRAM reads the SPI flash. It sends
   only read commands to the chip. At 950 kHz the whole 16 MB take about 6 minutes (Verified). The
   results are in `backup/<date-time>-spi/`, and the copy of the chip is `spi.bin`.

2. Wait for the final check. The tool reads every block of 32 KB twice, checks a CRC-32 after the
   transfer, and at the end has the MCU read the whole chip again and compares a CRC-32 for each
   1 MB. All 16 must match: the tool prints `Check (third read, CRC of 16 x 1 MB): 16/16 MB match`.
   Then it resets the MCU, and the factory firmware starts. If the tool printed
   `NOTE: the custom firmware is running`, the copy is not the original content.

3. If the dump stops, for example because a wire moved, fix the wires and continue in the same
   folder. The tool prints this command with the name of your folder. Until the copy is complete, the
   file is called `spi.part`:

   ```bash
   python3 tools/spi_dump.py --resume backup/<date-time>-spi
   ```

   The helper program resets the MCU by itself after about 30 seconds without a request. If the
   panel still stays dark, unplug the power bank for 5 seconds.

## Keep the copies safe

- Copy both folders to a second disk.
- **Do not publish them.** The SPI image contains the device ID, the network name, and the Wi-Fi
  password of your backpack. `sram.bin` can contain them, too. `result.json` and `openocd_id.log`
  contain the unique ID of your MCU. The images also contain code and fonts of other vendors. The
  folder `backup/` is excluded from Git.

## Next steps

- [Try the firmware from SRAM](../getting-started.md#run-the-firmware-from-sram)
- [Install the firmware](install-the-firmware.md)
- [Restore the factory firmware](restore-the-factory-firmware.md)
- [Factory firmware](../reference/factory-firmware.md): what is stored at which address

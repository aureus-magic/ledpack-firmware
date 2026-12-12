# Restore the factory firmware

> **The complete way back was not tested on hardware.** Some of its parts were tested on a backpack,
> and the whole sequence ran in software, as listed in [What was tested](#what-was-tested). Nobody has
> yet run both steps on a backpack and then started the factory firmware.

This guide shows how to replace the custom firmware with the factory firmware. Two memories are
involved: the SPI flash, which holds fonts, settings, and programs, and the MCU flash, which holds
the program itself.

If you never uploaded an item with the custom firmware, you need the MCU flash only, and your device
ID, network, and programs are still in place. Otherwise, the result depends on the files that you use:

| | With your own backups | With the public factory files only |
|---|---|---|
| Device ID | yours | `TLVDEFIDV5`, the built-in default |
| Network | your `YS...` name and password | `YSTLVDEFIDV5`, password `12345678` |
| Stored programs | back, except data from 0xFD0000 on | gone |
| Fonts | back | back |
| Status | Verified in software, Not tested on hardware | Verified in software, Not tested on hardware |

The right column describes a chip whose settings were overwritten. The factory settings start at
0x1DF000, directly behind the fonts. If your custom library never grew that far, the old settings and
programs are still there and come back (Verified in software with a library of 1 MB).

## What was tested

| Part | Evidence | Status |
|---|---|---|
| Writing the application area of the MCU flash | `install` and `restore` share one write and compare path. The installation of the custom image used it on the tested unit, and the read-back matched | Verified for the custom image, Not tested for the factory image |
| First start of the factory firmware with only the fonts in the SPI flash | The original factory functions ran in a CPU emulator with the rest of the chip blank, random, or zero. Each time they created default settings, the scan map, the gamma tables, and an empty program directory, and left the fonts unchanged | Verified in the emulator, Not tested on hardware |
| Writing the SPI flash over Wi-Fi | Uploads and read-backs of up to 656,688 bytes on the tested unit, and tests against the firmware simulator. A file of this size was not written to the backpack | Verified for library items, Not tested for a whole image |
| The whole sequence in software | SPI flash: the firmware simulator held a library of 1 MB or 4 MB over a factory state. `restore_spi.py` wrote the file back, and the original factory functions then started twice in the emulator. With a 16 MB dump, 0x000000 to 0xFCFFFF came back byte for byte. With the public file after 4 MB, the default settings were created. MCU flash: `install` and then `restore` against a simulated programmer brought all 128 KB back byte for byte. To repeat the first part, run [`way_back.py`](https://github.com/aureus-magic/ledpack-factory-firmware/blob/main/verify/way_back.py); the second part is a test in `tests/test_tools.py` | Verified in software, Not tested on hardware |
| Both steps in a row on a backpack, then a start of the factory firmware | none | Not tested |

The labels are explained in [Measurements](../reference/measurements.md#status-labels).

**If the factory firmware does not start:** both tools leave the bootloader alone, so SWD and the tools
keep working. You can repeat both steps or install the custom firmware again.

## Choose the steps

```mermaid
flowchart TD
    A{{"Did you ever upload an item<br/>with the custom firmware?"}}
    A -->|"yes, or not sure"| B["Step 1: SPI flash<br/>over Wi-Fi"]
    B --> C["Step 2: MCU flash<br/>over SWD"]
    A -->|"no"| C
    C --> D["Step 3: check"]
```

Without an upload, the fonts and factory settings are still in place. The custom firmware then wrote
at most its own settings and catalog at 0xFF0000 to 0xFF5FFF.

**The order matters.** Step 1 works over Wi-Fi and needs the running custom firmware. If you have
already done step 2, or if you only ran `fw_ram.bin` from SRAM and uploaded items with it, see
[If the factory firmware is already in the MCU](#if-the-factory-firmware-is-already-in-the-mcu).

## Before you begin

- Use a charged power bank.
- Connect the ST-Link as described in [Get started](../getting-started.md#connect-the-st-link).
- Get the files:

  | Memory | Best | If you have no backup |
  |---|---|---|
  | SPI flash | `backup/<date-time>-spi/spi.bin` (16 MB) | `images/exyw-a_v2.7.4_spi-fonts-0x000000.bin` (1,961,984 bytes) |
  | MCU flash | `backup/<date-time>-mcu/flash.bin` | `images/exyw-a_v2.7.4_mcu-flash-128k.bin` (131,072 bytes) |

  Each step takes its own file, so you can use your backup for one memory and the public file for the
  other. The public files belong to firmware V2.7.4.

- If you need a public file, get the repository
  [ledpack-factory-firmware](https://github.com/aureus-magic/ledpack-factory-firmware) while the
  computer still has internet access. The examples expect it next to this repository:

  ```bash
  git clone https://github.com/aureus-magic/ledpack-factory-firmware.git ../ledpack-factory-firmware
  (cd ../ledpack-factory-firmware && shasum -a 256 -c SHA256SUMS)
  ```

  The second command prints `OK` for each of the three files. On Linux, `sha256sum` works the same way
  as `shasum -a 256`.

- Use backups from **before** the installation. The tools refuse an MCU backup that holds the custom
  firmware, and an SPI backup in which its library has replaced the fonts. If you have no earlier
  backups, use the public files.

## Step 1: Restore the SPI flash

**Writes:** the SPI flash from address 0 to the end of the file. **This deletes the library of the
custom firmware**, and there is no undo. To keep an item, first save it: `python3 driver/ledfw.py ls`
lists the numbers, and `python3 driver/ledfw.py get 3 item-3.bin` saves item 3.

1. Join the network of the backpack, and check that the custom firmware answers:

   ```bash
   python3 driver/ledfw.py info
   ```

2. Write the file. With your own backup:

   ```bash
   python3 tools/restore_spi.py backup/<date-time>-spi/spi.bin --yes
   ```

   With the public fonts file:

   ```bash
   python3 tools/restore_spi.py ../ledpack-factory-firmware/images/exyw-a_v2.7.4_spi-fonts-0x000000.bin --yes
   ```

   The tool first reports whether the fonts in the file are those of V2.7.4. Without `--yes`, it ends
   here and writes nothing. With `--yes`, it formats the library, uploads the file as one raw item,
   checks that the item starts at address 0, reads it back, and compares. At the end it prints
   `The SPI flash holds the file`. Go on to step 2 only after this message.

   | File | Time, upload and read-back (Computed from 21.5 and 32.5 kB/s) |
   |---|---|
   | Fonts, 1,961,984 bytes | 91 s + 60 s, about 2.5 minutes |
   | Own backup, data up to 6.5 MB | 317 s + 210 s, about 9 minutes |
   | Own backup, completely full | 771 s + 510 s, about 21 minutes |

3. If the transfer stops, run the same command again. The custom firmware runs from the MCU flash
   and does not need the data that is being replaced.

4. Do not upload anything else before step 2. A new item could overwrite restored data.

Two limits apply to your own 16 MB backup:

- The tool writes only the first 0xFD0000 bytes. The last 192 KB of the chip hold the settings and
  the catalog of the custom firmware. Factory program data in this area is not restored.
- The tool leaves out the blank end of the image. Old library data can remain in the chip behind
  the end of the written part. How the factory firmware handles such data when it stores new
  programs is not tested.

## Step 2: Restore the MCU flash

**Writes:** the application area, 0x08002000 to 0x0801FFFF. **Undo:** install the custom firmware
again.

1. Write the factory firmware. With your own backup:

   ```bash
   python3 tools/fw_flash.py restore --backup backup/<date-time>-mcu/flash.bin
   ```

   With the public image:

   ```bash
   python3 tools/fw_flash.py restore --backup ../ledpack-factory-firmware/images/exyw-a_v2.7.4_mcu-flash-128k.bin
   ```

   The tool takes only the application area from the file. It compares the bootloader before and
   after, reads the whole area back, and restarts the MCU only if everything matches. The last line
   then starts with `written and checked`. If the command fails, or if a row of LEDs stays brightly
   lit, follow the [install guide](install-the-firmware.md#install): the tool, the messages, and the
   remedies are the same.

2. Do not switch the power off for at least a minute. With the fonts file, the first start erases 37
   sectors and writes the default settings. The emulator counted the operations; the several seconds
   that they take are an estimate.

## Step 3: Check the result

1. Look at the panel. It shows your stored programs or, with an empty program directory, the text
   "Amusing LED".
2. Look for the network `YS...`, join it, and use the phone app or the
   [driver for the factory firmware](https://github.com/aureus-magic/led-space-wifi-backpack).
3. If the network is `YSTLVDEFIDV5`, change the default password `12345678` in the app.

If the panel stays dark and no network appears, read the MCU flash again and compare it with the file
from step 2. `cmp -l` lists every byte that differs, and prints nothing if the files are identical:

```bash
python3 tools/swd_read.py dump
cmp -l backup/<new-date-time>-mcu/flash.bin backup/<date-time>-mcu/flash.bin | head
```

With the public image, differences in the parameter page (bytes 6145 to 8192 in this list) do not
matter. If the MCU flash is right, the SPI flash is the next suspect: repeat step 1 as described in
the next section.

If you complete this guide on a backpack, open an issue and describe the result. It closes the
largest gap in the tests.

## If the factory firmware is already in the MCU

`restore_spi.py` needs the custom firmware, but it does not need to be installed. `fw_ram.bin` runs
from SRAM and can write to the SPI flash. Uploads to the library work this way (Verified); restoring
the factory data this way is Not tested. Keep the power on until the last step: a power cut ends the
firmware in SRAM, and you have to start again.

1. Start the image:

   ```bash
   python3 tools/fw_ram.py start firmware/prebuilt/fw_ram.bin
   ```

2. Join the network `LEDPACK-xxxx`, or the name that you gave it. The password is `12345678` or your
   own.
3. Do [step 1](#step-1-restore-the-spi-flash). Skip step 2.
4. Start the factory firmware:

   ```bash
   python3 tools/fw_ram.py reset
   ```

   Keep the power on for at least a minute, and then go on with
   [step 3](#step-3-check-the-result).

## See also

- [Factory firmware](../reference/factory-firmware.md): memory maps and first start
- [Boot and safety](../explanation/boot-and-safety.md)
- [Back up your backpack](back-up-your-backpack.md)
- [Troubleshooting](troubleshooting.md)

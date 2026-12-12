# Boot and safety

This page explains how the backpack starts, what can go wrong when you replace its firmware, and how
to come back from each state. It also explains why the firmware and the tools are built the way they
are, and the rules for connecting a programmer.

The short version: the custom firmware replaces only the application. The factory bootloader stays,
and the SWD port on J4 stays open. As long as the MCU works and you have a backup, you can write the
MCU flash again.

Status labels are explained in [Measurements](../reference/measurements.md#status-labels).

## Boot chain

```mermaid
flowchart TD
    A["Bootloader"] --> B{{"SPI flash right?"}}
    B -->|"no: reset"| A
    B -->|yes| C{{"Update waiting?"}}
    C -->|yes| D{{"Checksum right?"}}
    D -->|yes| E["Copy the image"]
    C -->|no| F["Jump to the<br/>application"]
    D -->|no| F
    E --> F
```

1. After power-on or a reset, the bootloader `CL_IAP` V0.3 sets the clock to 108 MHz and waits 70 to
   150 ms.
2. It reads the JEDEC ID of the SPI flash 1001 times. If the answers differ, or if the ID stands for
   an unsuitable size, it resets the MCU, and the start begins again.
3. It starts the watchdog with a time of about 10 s.
4. It looks for an update order at 0x08001800. If there is one and the checksum of the image is
   right, it copies the image from the SPI flash to 0x08002000.
5. It jumps to the application at 0x08002000 without any check. This is the factory or the custom
   firmware.

The bootloader behavior is From the code; the sizes and contents of its memory areas are Verified.

| Step | Consequence for a firmware |
|---|---|
| SPI flash test before anything else | A firmware must never leave the SPI flash in a state in which it doesn't answer, for example deep power-down. The custom firmware never sends that command |
| Watchdog already running at the jump | The application must feed it or set it up again. It can't be stopped |
| Jump without a check | No stack pointer test, no checksum, and no test for an empty flash. A wrong image starts and crashes |
| Vector table still at the bootloader | The application sets its own (`VTOR` = 0x08002000) before it enables interrupts |
| SRAM 0x20000000-0x200011FF cleared | No message in this area survives a reset |
| No UART, button, or other entry | The bootloader has no rescue mode. The way in is SWD |

The reset vectors and the jump explain the layout of `fw_flash.bin`: the first word is the stack
pointer 0x20010000, the second word is the reset address, and the image begins at 0x08002000.

### What the custom firmware does next

1. It sets the clock to 108 MHz or keeps the one that the bootloader left, and switches OE off.
2. It starts the watchdog again with its own time, about 2 s.
3. It starts the display with a dark picture.
4. It reads the settings and the library catalog, and shows the base item.
5. It starts the Wi-Fi module. The display runs during this time.

There is no fixed wait in this sequence. The factory firmware waits 2 s at each start for a crystal
that the board doesn't have; see [Factory
firmware](../reference/factory-firmware.md#start-sequence).

## Why the bootloader stays

| Reason | Detail |
|---|---|
| The way back stays short | Only the application area changes, so restoring it brings back the factory state of the MCU |
| A failed write can't hide the MCU | SWD is a function of the chip. It doesn't depend on the bootloader or on the application |
| Nothing to gain | The bootloader costs 8 KB of 128 KB, and the custom firmware needs 17,524 bytes of the remaining 120 KB |

The cost: the start depends on a working SPI flash and takes at least the 70-150 ms of the
bootloader.

## Failures and recovery

"SWD" in the last column means: connect an ST-Link to J4 and run the command from the repository
root. Replace `backup/<...>-mcu/flash.bin` with the path of your own backup.

### While you try or install the firmware

| What happens | Effect | Way back |
|---|---|---|
| The firmware runs from SRAM and crashes, or the power goes off | The MCU flash didn't change | Nothing to do: the installed firmware starts again |
| SWD doesn't connect | Nothing was written. Usually a wire moved in its J4 hole | Switch the power off, press the wires in again, try again |
| Power cut or lost SWD contact during the installation | The application is incomplete. The bootloader jumps into it, so the panel stays dark or the MCU restarts again and again | SWD: run the same `install` or `restore` command again |
| A wrong image is in the application area | As above | SWD: `python3 tools/fw_flash.py install --backup backup/<...>-mcu/flash.bin` |
| `fw_flash.py` finds a difference after writing | The MCU stays stopped on purpose | Keep the power on, check the wires, and run the command again |
| Bootloader erased or changed (no tool here does this) | Nothing starts. `fw_flash.py` refuses to work, because it doesn't know the bootloader | SWD with another programming tool and your full 128 KB backup, written to 0x08000000 |
| Read protection switched on (no tool here does this) | The flash can't be read over SWD any more. Switching the protection off erases the whole MCU flash, including the bootloader (Datasheet) | As for an erased bootloader |

### While the custom firmware runs

| What happens | Effect | Way back |
|---|---|---|
| Crash or endless loop | A fault switches the panel off; an endless loop can leave the last picture on. The watchdog resets the MCU after about 2 s, and it starts again | None needed. If it repeats: SWD, reinstall or restore |
| Power cut during an upload | The item isn't in the catalog, so it doesn't exist. All other items stay | Upload it again |
| Power cut while settings or the catalog are saved | The previous copy is still valid and is used | Repeat the last change |
| Both copies of the catalog are damaged | The panel stays dark, and the status screen (press SW1) shows `NO LIBRARY` | `python3 driver/ledfw.py format --yes`, then upload the items again |
| Both copies of the settings are damaged | Default values apply, including the Wi-Fi name and password | Set them again |
| Wi-Fi password forgotten | You can't connect | Hold SW1 for 3 s: default name and password. The library and the other settings stay |
| The Wi-Fi module stops answering | The firmware notices it after about 25 s of silence and restarts the module. The panel keeps running | None needed; otherwise switch the power off and on |
| A controller sends a picture and then disappears | With a TTL, the base item comes back when the time is over. Without a TTL, the picture stays | Use a TTL for signals such as a brake light |

### SPI flash and the factory firmware

| What happens | Effect | Way back |
|---|---|---|
| SPI flash in deep power-down | Reset loop in the bootloader, no picture, no Wi-Fi | Switch the power off and on: the mode ends with the supply voltage (Datasheet) |
| SPI flash defective or a broken connection to it | The same reset loop. It doesn't end | Repair the hardware |
| Factory application restored, but the SPI flash still holds the library of the custom firmware | The device starts, but characters from its own fonts are wrong. Its settings, device ID, and programs remain only if the library didn't reach their addresses (from 0x1DF000); otherwise it starts with default settings (Inferred) | Run the custom firmware from SRAM and write the SPI flash: [steps](../how-to/restore-the-factory-firmware.md#if-the-factory-firmware-is-already-in-the-mcu) (Not tested on hardware). With the fonts back, both cases are Verified in software: old settings kept after a library of 1 MB, default settings after 4 MB |
| SW1 held for 3 s at power-on with the factory firmware | All settings except the device ID return to their defaults, and the stored programs are gone | Load the programs again. The network password is `12345678` |
| Wrong checksum in an update of the factory firmware | Nothing changes; the old application starts. The bootloader tries again at every start | Run the update again |
| Three failed writes of one page in an update of the factory firmware | A partly written application, and the order is deleted | SWD: restore the application from your backup |

The return to the factory firmware has an order: first the SPI flash, while the custom firmware
still runs, then the MCU flash. [Restore the factory
firmware](../how-to/restore-the-factory-firmware.md) has the steps and lists which parts were
tested. **The whole way back is Not tested on hardware.**

### What you can't recover from without a backup

Make both backups before the first change: [Back up your
backpack](../how-to/back-up-your-backpack.md).

| Data | Lost when | Public replacement |
|---|---|---|
| Factory application | You install the custom firmware | Yes, in [ledpack-factory-firmware](https://github.com/aureus-magic/ledpack-factory-firmware) |
| Fonts in the SPI flash | The first uploads to the library. They start at address 0, where the fonts are | Yes, in the same repository |
| Settings, device ID, and stored programs | Uploads that reach these addresses (from 0x1DF000) | No. They exist only on your unit |

Installing the custom firmware by itself doesn't write to the SPI flash. The command `format` writes
only an empty catalog at the end of the chip. The old data stay until an upload reaches them.

## Guarantees by design

### Firmware

| Property | How it is ensured | Status |
|---|---|---|
| It can't change the MCU flash | The code contains no address of the flash controller or of the option bytes. `build.sh` searches each image for them and fails if it finds one | Verified for the prebuilt images |
| A faulty program doesn't leave the LEDs on | Every fault and every unexpected interrupt switches OE off first, then waits for the watchdog | From the code; Not tested on hardware |
| A hang ends | Only the running program feeds the watchdog, never an interrupt. Its time is 1250 × 64 / 40 kHz = 2 s, or 1.3 to 2.7 s over the tolerance of its oscillator (30 to 60 kHz) | Computed |
| A power cut doesn't damage the library | Catalog and settings exist twice. Only the older copy is overwritten, and a copy counts only if its CRC-32 matches | Verified in the simulator (damaged catalog copy); a power cut during a save is Not tested on hardware |
| Incomplete uploads don't appear | An item enters the catalog only after it was read back from the flash and its CRC-32 matched | Verified in the simulator (interrupted upload, wrong checksum) |
| The current stays limited | The power cap lowers the brightness of bright pictures. The limit is a calculation, not a measurement of the current | Verified (function), Not tested (current) |

Two weak points remain:

- If an installed image crashes at every start, the panel stays dark, and you can read the cause only
  over SWD (`python3 tools/fw_ram.py status`). The fault record is in SRAM and exists only until the
  watchdog resets the MCU about 2 s after the crash. Repeat the command until it shows `FAULT`.
- The custom firmware doesn't use the voltage detector of the MCU. The factory firmware resets at once
  when the supply drops; the custom firmware relies on its two copies.

### Tools

| Tool | What it can change | What it checks |
|---|---|---|
| `tools/swd_read.py` | Nothing | Reads the read protection first and doesn't read the flash if it is on |
| `tools/spi_dump.py` | Nothing in the flash; it runs a small program in SRAM | Reads each block twice and compares the results, then compares checksums of the chip and the file |
| `tools/fw_ram.py` | SRAM only. The firmware that it starts can write to the SPI flash, except `fw_test.bin`, which only reads it | Compares the loaded image before it starts |
| `tools/fw_flash.py` | Pages of 2 KB in 0x08002000-0x0801FFFF | The backup holds a program that is not the custom firmware. `install` also compares a factory program in the chip with the backup. Known bootloader, the same one as in the backup, no factory update waiting, the bootloader and the parameter page before and after, the whole application area afterwards. It starts the MCU only if everything matches |
| `tools/restore_spi.py` | The library area, over Wi-Fi | Refuses a dump in which the library of the custom firmware has replaced the fonts. Then the address where the file landed, and the content after reading it back |

`fw_flash.py` needs your backup for a reason: without a file to go back to, the installation would
be one-way. For options, see [Command line](../reference/command-line.md).

### Why the tools stop the MCU with a reset

Before `fw_ram.py` loads a program and before `fw_flash.py` writes, they use `reset halt`: the MCU
stops at the first instruction of the bootloader.

- Alternative: halt the running firmware and replace its memory. Result: an interrupt that the core
  has already accepted still runs when the core continues, and it writes to its old variables, which
  are now part of the new program (Verified). Not used because the new program crashes.
- After `reset halt` no old code runs, the interrupt controller is clean, and the watchdog isn't
  running yet.
- Cost: the HUB75 lines float until a program sets them, about 0.6 s with `fw_ram.py` and about 6 s
  with `fw_flash.py` (Computed from the measured transfer rates). The panel can flash during this time
  (Inferred).

**Don't halt the MCU with a general debugger while a picture is shown.** The scan stops, and the two
rows that are lit at that moment can stay on. For white rows this is 64 × 24.5 mA = 1.57 A per row,
without the pauses of the scan (Computed). The row driver is specified for 2.5 A (Datasheet), but
the effect on the LEDs is unknown. The watchdog ends the state: after about 2 s with the custom
firmware, and after up to about 13 s with the factory firmware, unless the debugger stops the
watchdog, too.

## Factory update path

The bootloader can install an image from the SPI flash. The custom firmware doesn't use this path,
but it is the base for a possible update over Wi-Fi, so its limits matter.

| Property | Detail (From the code) |
|---|---|
| Order | Word 0x08001800 = 0x5A3CA5C3, then address, size, and a 16-bit sum of all bytes |
| First pass | Reads the whole image and compares the sum. If it is wrong, nothing changes |
| Second pass | For each 2 KB page from 0x08002000: erase, write, compare, at most 3 tries |
| Power cut in the second pass | The order and the image are still there, so the copy starts again at the next start |
| End | The magic word is set to 0, and the new application starts without a reset |
| Size | The bootloader doesn't check it. The image must be at most 120 KB (0x1E000) |
| Origin of the image | Not checked: a sum isn't a signature |
| Faulty image with a correct sum | It is installed and started. The bootloader has no second copy to return to, so only SWD helps |

The last point is the reason why version 1.0 has no update over Wi-Fi: a wrong image could only be
repaired with a programmer. See [Design
decisions](design-decisions.md#2-never-write-to-the-mcu-flash) and [Limitations](limitations.md).

## Electrical safety

| Rule | Reason |
|---|---|
| Power the backpack from its own 5 V supply, such as a power bank, also while the programmer is connected | The LEDs alone can take up to about 3.1 A (Computed). A programmer or a computer port isn't made for this |
| Connect only `G`, `JTCK`, and `JTMS` to the programmer. Leave the `3.3V` hole of J4 empty | It is an output of the board (3.29 V, Verified). Two supplies would work against each other |
| Never connect the 5 V pin of the programmer to J4 or J5 | J4 and J5 carry 3.3 V signals. 5 V on the 3.3 V rail exceeds the limits of the MCU and the Wi-Fi module, which allow at most 3.6 V in operation (Datasheet) |
| Use 3.3 V logic on J5 | The MCU works at 3.3 V |
| Check the pin order on the case of your ST-Link | Clones differ. A multimeter shows where 3.3 V and 5 V are |
| Check `G` with the backpack switched off: it has continuity to the `GND` pad next to `LOG_RXD` | The two signal wires need a common ground. On another pad, the programmer ground could short a supply or a signal |
| Plug in and remove wires only while the backpack has no power | The holes of J4 are close together, and a slipping wire can short two of them |
| Keep metal away from the back of the panel | The 5 V pads are open, and a power bank can deliver several amperes |

Order for connecting: switch the backpack off, press the three wires into J4, switch the backpack
on, and plug the ST-Link into the computer last. To disconnect, go the other way:
unplug the ST-Link from the computer, switch the backpack off, and pull the wires out.

The voltage that a cheap ST-Link clone reports for the target can be its own 3.3 V (Verified with
one clone). It doesn't prove that the backpack is connected or powered.

## See also

- [Get started](../getting-started.md): try the firmware from SRAM without changing the flash
- [Back up your backpack](../how-to/back-up-your-backpack.md)
- [Install the firmware](../how-to/install-the-firmware.md)
- [Restore the factory firmware](../how-to/restore-the-factory-firmware.md)
- [Troubleshooting](../how-to/troubleshooting.md)
- [Factory firmware reference](../reference/factory-firmware.md)
- [Hardware reference](../reference/hardware.md)

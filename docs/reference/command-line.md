# Command-line reference

This page lists every command and option of the driver `driver/ledfw.py` and of the programs in
`tools/`. For step-by-step guides, see [Use the driver](../how-to/use-the-driver.md) and
[Install the firmware](../how-to/install-the-firmware.md).

Run all commands from the repository root. You need Python 3.9 or later; no packages are required.

| Program | Connection | Purpose |
|---|---|---|
| [`driver/ledfw.py`](#driver-ledfwpy) | Wi-Fi | Pictures, library, settings |
| [`tools/swd_read.py`](#tools-swd_readpy) | ST-Link | Identify the MCU, back up the MCU flash. Read only |
| [`tools/spi_dump.py`](#tools-spi_dumppy) | ST-Link | Back up the SPI flash |
| [`tools/fw_ram.py`](#tools-fw_rampy) | ST-Link | Run a firmware from SRAM, read counters, reset |
| [`tools/fw_flash.py`](#tools-fw_flashpy) | ST-Link | Install the custom firmware, restore the factory firmware |
| [`tools/restore_spi.py`](#tools-restore_spipy) | Wi-Fi | Write factory data back to the SPI flash |
| [`tools/panel_test.py`](#tools-panel_testpy) | Wi-Fi | Visual test of the panel |
| [`tools/panel_probe.py`](#tools-panel_probepy) | ST-Link and Wi-Fi | Measure the timing of the display data |

## Driver: `ledfw.py`

```text
python3 driver/ledfw.py [--host HOST] [--port PORT] COMMAND [options]
```

The computer must be on the Wi-Fi network of the backpack. The driver works only with the custom
firmware. For the factory firmware, use
[ledpack](https://github.com/aureus-magic/led-space-wifi-backpack).

### Global options

Put these options before the command.

| Option | Default | Description |
|---|---|---|
| `--host HOST` | `192.168.43.1` | Address of the backpack, or `127.0.0.1` for the simulator |
| `--port PORT` | 9090 | UDP port |
| `-h`, `--help` | | Help. After a command, its options: `python3 driver/ledfw.py live -h` |

### Commands

| Command | Description | Saved in the SPI flash |
|---|---|---|
| [`info`](#info) | State of the backpack | |
| [`cfg`](#cfg) | Stored settings | |
| [`fill RRGGBB`](#fill) | One color on the whole panel | no |
| [`live FILE...`](#live) | Shows pictures or an animation without storing them | no |
| [`play ID`](#play) | Plays an item over the base item | no |
| [`stop`](#stop) | Back to the base item | no |
| [`base ID`](#base) | Sets the item that plays after power-on | yes |
| [`put FILE...`](#put) | Stores a picture or animation, or replaces an item | yes |
| [`playlist NAME ID[:REPEAT]...`](#playlist) | Stores a playlist | yes |
| [`ls`](#ls) | Lists the library | |
| [`get ID FILE`](#get) | Reads an item into a file | |
| [`rm ID...`](#rm) | Deletes items | yes |
| [`rename ID NAME`](#rename) | Changes a name | yes |
| [`order ID...`](#order) | Changes the order of the list | yes |
| [`format --yes`](#format) | Empties the library | yes |
| [`bright VALUE`](#bright) | Global brightness | with `--save` |
| [`disp`](#disp) | Display timing, gamma, power cap | with `--save` |
| [`wifi SSID`](#wifi) | Network name and password | yes |
| [`reboot`](#reboot) | Restarts the MCU (tested in the simulator only) | |
| [`selftest`](#selftest) | Checks the driver without a backpack | |

> **Note:** Every save writes all settings together. If you change the brightness or the display
> settings without `--save` and then run `base`, `wifi`, or another command that saves, the unsaved
> values are stored too.

Commands without output print nothing when they succeed.

### Options for overrides

`fill`, `live`, and `play` cover the base item until they end.

| Option | Values | Description |
|---|---|---|
| `--ttl MS` | 0 to 65535 | Time to live in ms. The base item returns when nothing renews the command in this time. 0 = stays. Default: 0; for `live` see below |
| `--bright N` | 0 to 255 | Brightness for this override only. 0 = the global brightness (default). The power cap still applies |

### `info`

Prints the state. Example:

```text
firmware 1.0, Wi-Fi ready (LEDPACK-1A2B), up 0:12:07
showing: play (item 2); refresh 245 Hz; brightness 128 (now 128)
library: 3 items, free 15.78 MB (largest block 15.78 MB), base item 3
packets: 48 handled, 0 rejected
```

| Part | Meaning |
|---|---|
| `showing` | `base`, `fill`, `play`, `live`, or `status screen`, and the item that plays |
| `brightness A (now B)` | A = global setting, B = value in use after `--bright` and the power cap |
| `largest block` | Largest free area without a gap. A new item must fit into it |
| `rejected` | Datagrams with a wrong length or checksum |

### `cfg`

Prints the network name, the length of the password, brightness, gamma, power cap, base item, and
display timing. The firmware never sends the password itself.

### `fill`

```text
fill RRGGBB [--ttl MS] [--bright N]
```

`RRGGBB` is a color with six hexadecimal digits, for example `ff0000` for red.

### `live`

```text
live FILE... [--ttl MS] [--bright N] [--delay MS] [--loop]
```

| Option | Default | Description |
|---|---|---|
| `--ttl MS` | 0 for one picture; for an animation twice its longest frame time, at least 1000 and at most 65535 | See [Options for overrides](#options-for-overrides) |
| `--delay MS` | The times in the file, else 100 | Time of every frame, up to 65535. Times below 10 ms become 10 ms; 0 is the same as no option |
| `--loop` | off | Repeats an animation until Ctrl+C. No effect on one picture |

Several files become one animation. The driver sends only the pixels that changed. If the link is
slower than the animation, the animation runs slower. After it ends or after Ctrl+C, the last picture
stays until the TTL is over.

### `play`

```text
play ID [--ttl MS] [--bright N] [--loop]
```

Without `--loop`, a clip plays once, and then the base item returns. A still image stays. A playlist
always repeats, with or without `--loop`.

### `stop`

Ends an override. The base item starts from its beginning.

### `base`

```text
base ID
```

Sets and saves the base item. `base 0` selects none: the panel is dark when no override is active.
The command accepts a number that does not exist. The panel is then dark too.

### `put`

```text
put FILE... [--name NAME] [--replace ID] [--delay MS]
```

| Option | Default | Description |
|---|---|---|
| `--name NAME` | Name of the first file without its extension | Up to 16 bytes in UTF-8; the rest is cut |
| `--replace ID` | | New content for an existing item. It keeps its number and its place, and gets the new name. The old content stays until the new one is complete |
| `--delay MS` | The times in the file, else 100 | Time of every frame of an animation. No effect on one picture |

The command prints the progress and the result, for example `item 1: 12311 B`. A file saved with
`get` (it begins with `CLP1` or `PLS1`) is uploaded as it is.

After the last block, the backpack reads the whole item back and checks its CRC-32. The driver waits
about 10 s for this answer, and about 2 s longer for each full MB of the item.

### `playlist`

```text
playlist NAME ID[:REPEAT]...
```

Stores a playlist. `5:2` plays item 5 twice. Item numbers and repeat counts go from 1 to 65535;
without a count, an item plays once. A still image in a playlist lasts 1 s per repeat. Entries that
are missing or that are not clips are skipped; playlists inside playlists are not possible. The list
has no `--replace` option; see [Use the driver](../how-to/use-the-driver.md#change-a-playlist).

### `ls`

Prints number, type, size, and name of each item. `(base)` marks the base item. The last line shows
the free space.

### `get`

```text
get ID FILE
```

Reads an item, checks its CRC-32, and writes it to `FILE`. The file is in the format of the library,
not a picture format; see [Data formats](data-formats.md).

### `rm`

```text
rm ID...
```

Deletes one item after the other and stops at the first number that does not exist. Earlier ones are
deleted by then. Numbers are not used again.

### `rename`

```text
rename ID NAME
```

Up to 16 bytes in UTF-8; the rest is cut.

### `order`

```text
order ID...
```

Puts these items first in the list, in this order. The others follow in their old order. The order
matters for `ls` only. The order of playback is a property of a playlist.

### `format`

`format --yes` writes an empty catalog. All items are gone. Settings stay, including the base item
number. The first upload after the first `format` starts to overwrite the factory fonts: make a
[backup](../how-to/back-up-your-backpack.md) first.

### `bright`

```text
bright VALUE [--save]
```

Global brightness from 0 (dark) to 255. Without `--save`, the old value returns after a restart.

### `disp`

```text
disp [--period N] [--extra N] [--unit N] [--gamma N] [--pcap N] [--save]
```

| Option | Values | Default of the firmware | Description |
|---|---|---|---|
| `--period` | 6 to 64 | 18 | CLK period in ticks of 9.26 ns. Below 18, Wi-Fi traffic can disturb the picture |
| `--extra` | 0 to 3 | 1 | Extra CLK edges per shift. Values other than 1 shift the picture sideways by one or two columns |
| `--unit` | 8 to 250 | 48 | On-time of the lowest bit plane at brightness 255, in ticks |
| `--gamma` | 0, 1 | 1 | Gamma 2.2 off or on |
| `--pcap` | 1 to 255 | 128 | Power cap; 255 = off |

Options that you leave out keep their value. The backpack answers values outside the range with
`bad argument`; the driver itself refuses values above 255. See
[Display engine](../explanation/display-engine.md#change-the-timing).

### `wifi`

```text
wifi SSID
```

Asks for the new password twice without showing it, saves name and password, and restarts the
network. Join the new network afterward.

| Value | Length | Characters |
|---|---|---|
| Name | 1 to 32 | Printable ASCII without the space, `,`, `"`, and `\` |
| Password | 8 to 63 | The same |

### `reboot`

Restarts the MCU. The installed firmware starts. If the custom firmware ran from SRAM, it is gone.
The command is tested in the simulator; there is no recorded test on the device (Not tested).

### `selftest`

Checks checksums, the picture encoder and decoder, clips, playlists, and the upload logic. Prints
`selftest ok`.

### Picture files

| Situation | What works |
|---|---|
| Always | PPM (`P6`, 8 bits, no comment lines) and uncompressed BMP with 24 or 32 bits, both exactly 64 x 64 |
| [Pillow](https://pypi.org/project/pillow/) installed | All formats and sizes that Pillow reads, and all frames of animated files with their times |
| macOS without Pillow | All formats that `sips` reads, at any size, first frame only |

Pictures of another size are scaled to fit, with black bars. Transparent areas become black. With
Pillow, small pictures are enlarged with sharp edges, and photos are turned as their EXIF data say.
The driver sends the colors as they are; gamma is applied in the backpack.

### Messages and exit status

| Exit status | Meaning |
|---|---|
| 0 | Success |
| 1 | Error, in one line as `ledfw: MESSAGE`: from the backpack, from the connection, or a file that is missing or unreadable |
| 2 | The command line is wrong |
| 130 | Ended with Ctrl+C |

| Message | Meaning |
|---|---|
| `cannot reach ...` | The computer has no route to the address |
| `no answer from ...` | No reply after 7 tries in about 10 s; at the end of `put`, about 2 s more per MB |
| `unknown command` | The firmware does not know the request |
| `bad argument` | A value is outside its range |
| `wrong state (upload interrupted?)`, `upload out of step` | Another program uploads at the same time |
| `no space left` | No free block is large enough, or the library has 255 items |
| `not found`; `no item N` (`get`); `not in the library` (`order`) | No item with this number, or it cannot be played |
| `flash error` | The SPI flash refused a write; normal with `fw_test.bin` |
| `CRC mismatch` | The uploaded data differ from the file. The item is not stored |
| `the library is not formatted` | Run `python3 driver/ledfw.py format --yes` |

Solutions are in [Troubleshooting](../how-to/troubleshooting.md).

## Options of the SWD tools

`swd_read.py`, `spi_dump.py`, `fw_ram.py`, `fw_flash.py`, and `panel_probe.py` start OpenOCD
themselves. The tools were tested with xPack OpenOCD 0.12.0-7.

| Option | Tools | Description |
|---|---|---|
| `--openocd PATH` | All five | The OpenOCD program. Without it: the environment variable `OPENOCD`, then `PATH` |
| `--khz N` | `spi_dump`, `fw_ram`, `fw_flash` | SWD clock in kHz: 240, 480, 950 (default), or 1800. These tools use the older ST-Link driver of OpenOCD |
| `--khz N` | `swd_read` | 5, 15, 25, 50, 100 (default), 125, 240, 480, 950, 1800, or 4000 |
| `--hla` | `swd_read` | Older ST-Link driver, necessary for ST-Link firmware before V2J24 |

With wires pressed into the holes of J4, the default speeds work, and 480 kHz with the newer driver
does not (Verified on one unit).

`spi_dump.py`, `fw_ram.py`, `fw_flash.py`, and `panel_probe.py` talk to OpenOCD through TCP port 50666
on this computer, so only one of them can run at a time. The environment variable `OPENOCD_PORT`
selects another port.

A command filter checks every OpenOCD command before it is sent:

| Tool | What it can change in the MCU |
|---|---|
| `swd_read.py` | No memory and no peripheral register; it neither halts nor resets the core. OpenOCD itself switches on the debug unit of the core |
| `spi_dump.py`, `fw_ram.py`, `panel_probe.py` | SRAM, the OE pin, the debug control register, and a few exact values that silence interrupts; reset. The configuration has no flash driver |
| `fw_flash.py` | Whole 2 KB pages from 0x08002000 to 0x0801FFFF; reset |

Every tool exits with 0 on success, 1 on an error, and 2 for a wrong command line. After Ctrl+C,
`panel_test.py` and `panel_probe.py` exit with 130, and `spi_dump.py`, `fw_ram.py`, `fw_flash.py`, and
`restore_spi.py` with 1. `fw_ram.py status` also exits with 0 when it finds no custom firmware, so
read its output. It exits with 1 and says so when the core is halted.

Output goes to `backup/`, which Git ignores. Backups contain private data, such as the Wi-Fi password
and the device ID. Do not publish them.

## Tools: `swd_read.py`

```text
python3 tools/swd_read.py probe|id|registers|dump [--hla] [--khz N] [--openocd PATH]
python3 tools/swd_read.py --selftest
```

| Command | Description |
|---|---|
| `probe` | Finds the ST-Link and prints its firmware version and target voltage. The board need not be connected |
| `id` | Reads chip ID, memory sizes, option bytes, and read protection; no program flash |
| `registers` | Compares registers of the running program with the values of the factory firmware. With the custom firmware, many values differ; that is correct |
| `dump` | Runs `id` first. If read protection is off, it reads the MCU flash twice, the boot ROM, and the SRAM. Prints a `NOTE` if the custom firmware is installed: the dump is then no backup of the factory firmware |
| `--selftest` | Checks the tool without hardware |

Each run makes the folder `backup/<date-time>-<command>/`; for `dump`, the name ends with `-mcu`.

| File of `dump` | Content |
|---|---|
| `flash.bin` | 131,072 bytes. Exists only if both reads are identical |
| `bootrom.bin` | 18,432 bytes from 0x1FFFB000 |
| `sram.bin` | 65,536 bytes |
| `result.json`, `SHA256SUMS` | Register values with the unique ID of the chip; checksums |

## Tools: `spi_dump.py`

```text
python3 tools/spi_dump.py [--resume DIR] [--khz N] [--openocd PATH]
python3 tools/spi_dump.py --selftest
```

Reads the whole SPI flash in about 6 minutes. The tool halts the core, switches the panel off, and
runs a small program from SRAM that only knows read commands. Every 32 KB block is read twice and
checked after the transfer; at the end, the MCU computes checksums of every 1 MB from a third read.
Then the MCU restarts. If the connection breaks, the program resets the MCU by itself after about
30 s. If the custom firmware is running, the tool prints a `NOTE`: the dump then holds its library.

| Option | Description |
|---|---|
| `--resume DIR` | Continues an interrupted dump in this folder |
| `--selftest` | Checks the command filter without hardware |

The folder `backup/<date-time>-spi/` then holds `spi.bin` (16,777,216 bytes), `sfdp.bin` (the
parameter table of the chip), `result.json`, and `SHA256SUMS`. An unfinished dump is named `spi.part`.

## Tools: `fw_ram.py`

```text
python3 tools/fw_ram.py start [IMAGE] [--khz N] [--openocd PATH]
python3 tools/fw_ram.py status
python3 tools/fw_ram.py reset
```

| Command | Description |
|---|---|
| `start [IMAGE]` | Resets and halts the core, loads the image into SRAM, compares it, and starts it. Default: `firmware/prebuilt/fw_test.bin`. Prints the status after 2.5 s. The MCU flash is not changed |
| `status` | Prints the [debug mailbox](custom-firmware.md#debug-mailbox) of the running custom firmware, from SRAM or installed |
| `reset` | Resets the MCU. The installed firmware starts |

`start` refuses images that are made for the MCU flash. The choice of images is described in
[Custom firmware](custom-firmware.md#images). Log: `backup/logs/openocd_ram.log`.

## Tools: `fw_flash.py`

```text
python3 tools/fw_flash.py install --backup FILE [IMAGE] [--khz N] [--openocd PATH]
python3 tools/fw_flash.py restore --backup FILE
```

| Command | Description |
|---|---|
| `install` | Writes `IMAGE` to the application area. Default: `firmware/prebuilt/fw_flash.bin` |
| `restore` | Writes the whole application area (120 KB) of the backup: the factory firmware. Not tested on hardware |

`--backup FILE` is required. It is the `flash.bin` that `swd_read.py dump` made while the factory
firmware was installed.

Order of the steps:

1. Check the image (size, stack pointer, start address) and the backup: it must have 131,072 bytes and
   hold a program that is not the custom firmware. Reset and halt.
2. Stop if the MCU flash is not 128 KB or is write-protected, or if the bootloader is not CL_IAP V0.3
   (SHA-256), differs from the one in the backup, or has an update waiting. `install` also stops if
   the MCU holds a factory program that is not the one in the backup.
3. Erase the 2 KB pages that the image covers, write, and verify.
4. Read everything back: bootloader and parameter page unchanged, image correct, the area behind it
   unchanged.
5. Start the MCU only if all checks pass. Otherwise it stays halted.

While the core is halted, no program drives the panel: its lines float, for about 6 s in a run without
errors (Computed from the measured transfer rates).

After an error, the message says whether something was written. Log: `backup/logs/openocd_flash.log`.

`restore` writes only the MCU flash. If the custom firmware has changed the SPI flash, run
`restore_spi.py` first; see
[Restore the factory firmware](../how-to/restore-the-factory-firmware.md).

## Tools: `restore_spi.py`

```text
python3 tools/restore_spi.py FILE --yes [--host HOST] [--port PORT]
```

Writes `FILE` to the SPI flash from address 0, over Wi-Fi. The custom firmware must be running and
must be able to write, so `fw_test.bin` is not enough.

| `FILE` | What is written |
|---|---|
| Factory fonts, 1,961,984 bytes, from [ledpack-factory-firmware](https://github.com/aureus-magic/ledpack-factory-firmware) | The whole file |
| Your own dump `spi.bin`, 16,777,216 bytes | The first 0xFD0000 bytes, without the 0xFF bytes at their end. The tool refuses a dump that contains the library of the custom firmware instead of the factory fonts |

The tool **deletes the library**: it formats it, uploads the file as one item, checks that the item
starts at address 0, reads it back, and compares. Without `--yes`, it prints the planned size and
duration and stops. Status: tested with the simulator; Not tested on hardware.

## Tools: `panel_test.py`

```text
python3 tools/panel_test.py 1|2|3|4|end [--minutes N] [--host HOST] [--port PORT]
```

| Round | Screens | Source |
|---|---|---|
| `1` | 1 black; 2 white, red, green, blue; 3 grid and frame; 4 checkerboard | Library clip |
| `2` | 5 row sweep; 6 column sweep; 7 fast bars; 8 ghosting | Library clip |
| `3` | 9 bit-plane bars; 10 brightness steps; 11 dark grays | Streamed, `--minutes` long or until Ctrl+C |
| `4` | 12 white lines without Wi-Fi traffic; 13 the same during a flood of datagrams | Library clip, `--minutes` long |
| `end` | Stops and deletes the test clips | |

A large number announces each screen. `--minutes` applies to rounds 3 and 4; the default is 15.
Rounds 1, 2, and 4 need a formatted library and a firmware that can write the SPI flash. Their clips
keep playing in a loop until you run `end`.

## Tools: `panel_probe.py`

```text
python3 tools/panel_probe.py [P:PH ...] [--quiet S] [--flood S] [--host HOST] [--sym FILE] [--openocd PATH]
python3 tools/panel_probe.py --selftest
```

Measures when display data reach the panel, relative to the clock edge. First start the probe
firmware with `python3 tools/fw_ram.py start firmware/prebuilt/fw_probe.bin`, and join its network.

| Option | Default | Description |
|---|---|---|
| `P:PH` | `18:255` | CLK period (6 to 64) and DMA phase (0 to 255; 255 = automatic). Several pairs are possible |
| `--quiet S` | 5 | Seconds of measurement without traffic; 0 = skip |
| `--flood S` | 10 | Seconds of measurement with a flood of datagrams; 0 = skip |
| `--host HOST` | `192.168.43.1` | Address of the backpack |
| `--sym FILE` | Addresses of the prebuilt image | Symbol file of your own build, `firmware/build/fw_probe.sym` |
| `--selftest` | | Checks the evaluation without hardware |

For the method and the results, see [Landing probe](measurements.md#landing-probe).

## See also

- [Use the driver](../how-to/use-the-driver.md)
- [Protocol](protocol.md): the same functions from your own program
- [Build and test](../how-to/build-and-test.md): `build.sh` and the test programs
- [Troubleshooting](../how-to/troubleshooting.md)

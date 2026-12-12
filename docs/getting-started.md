# Get started

In this tutorial, you run the custom firmware on your backpack without installing it. The program
goes into the SRAM of the MCU through a debug connector, shows a picture that you send over Wi-Fi,
and disappears at the next power cut. Both flash memories stay as they are, so the factory firmware
comes back. Plan about an hour, most of it for the wiring and the backup.

The path from here to an installed firmware:

```mermaid
flowchart LR
    A["Identify<br/>the board"] --> B["Connect<br/>the ST-Link"]
    B --> C["Back up<br/>both flash chips"]
    C --> D["Run from SRAM"]
    D -->|"power cut"| E["Factory firmware<br/>again"]
    D --> F["Install"]
    F --> G["First start"]
```

This page covers everything up to "Run from SRAM". The install guide covers the rest.

## Before you begin

You need:

- The backpack, opened so that you can reach the controller board on the back of the panel.
- A USB power bank for the backpack.
- An ST-Link V2 debug adapter. A low-cost clone is enough.
- Three jumper wires with a male pin at the board end. Soldering is not necessary.
- A computer with a USB port, 2.4 GHz Wi-Fi, and Python 3.9 or later. The tools were run on macOS.
  Linux was not tested with the hardware.
- A multimeter, if you can get one, to check the wiring.

## Identify your board

This firmware fits one controller board only. Compare yours with the picture.

![Controller board EX-YW-V01S02 with numbered parts. Number 5 marks the connectors: J5 is the top row and J4 the bottom row of four holes](images/controller-board.jpg)

| Check | Must be |
|---|---|
| Board marking (lower left, next to the button) | `EX-YW-V01S02` and `2018.07.25` |
| Large square chip U5 (number 2) | `GD32F105 RBT6` |
| Wi-Fi module U4 (number 1) | `AFW121T` |
| Holes J4 (number 5, **bottom** row) | `G`, `JTCK`, `JTMS`, `3.3V` |

If a marking differs, stop here: the pins and memories of other boards are unknown to this project.
Bluetooth backpacks are different hardware. For more details, see
[Hardware](reference/hardware.md).

## Get the software

Finish this section while the computer has internet access. It usually has none while it is on the
Wi-Fi network of the backpack.

1. Download this repository:

   ```bash
   git clone https://github.com/aureus-magic/ledpack-firmware.git
   cd ledpack-firmware
   ```

   Run every command in this documentation from this folder.

2. Download OpenOCD, the program that talks to the ST-Link. The tools were tested with
   [xPack OpenOCD 0.12.0-7](https://github.com/xpack-dev-tools/openocd-xpack/releases/tag/v0.12.0-7).
   Unpack it into your home folder, and tell the tools where it is:

   ```bash
   export OPENOCD="$HOME/xpack-openocd-0.12.0-7/bin/openocd"
   ```

   The variable lasts until you close the terminal. Other OpenOCD builds are not tested. The
   configuration files use names from this build, such as `interface/stlink-hla.cfg`, that older
   builds may not have.

   If macOS refuses to run the program because you downloaded it with a browser, remove the quarantine
   mark: `xattr -dr com.apple.quarantine "$HOME/xpack-openocd-0.12.0-7"`.

3. On Linux, allow your user to access the ST-Link: see step 5 of
   [ST-Link not found](how-to/troubleshooting.md#st-link-not-found).

4. Install Pillow if you use Linux or want to show animated GIFs. Without it, the driver reads photos
   on macOS only:

   ```bash
   python3 -m pip install pillow
   ```

   If your Linux distribution refuses this command, install its own package, for example
   `python3-pil` on Debian and Ubuntu.

5. Check the driver and the tools without any hardware:

   ```bash
   python3 driver/ledfw.py selftest
   python3 tools/swd_read.py --selftest
   ```

   The commands print `selftest ok` and `selftest OK`.

## Connect the ST-Link

SWD (Serial Wire Debug) is the two-wire debug interface of the MCU. It needs a clock wire, a data
wire, and ground:

| ST-Link signal | Pin on the tested clone (2 x 5-pin connector) | Hole in J4 |
|---|---|---|
| GND | 6 | `G` |
| SWCLK | 2 | `JTCK` |
| SWDIO | 4 | `JTMS` |
| 3.3V, 5V, RST, SWIM | 1, 3, 7 to 10 | **do not connect** |

> **Warning:** Clones have different pin orders. Go by the signal names printed on the case of your
> adapter, not by the pin numbers in this table. Never connect a supply pin of the ST-Link to the
> board: the power bank supplies it, and two supplies on one rail can damage both.

1. Unplug the power bank and the ST-Link.
2. Hold the board so that the button is at the lower left, as in the picture. J4 is the **bottom** row
   of holes; the row above it is J5, a serial port. Push the three wires into the holes `G`, `JTCK`,
   and `JTMS` of J4. The holes are open. Tilt each pin slightly so that it presses against the wall of
   its hole, and fix the wires with tape.
3. Put the panel where it does not move. A wire that shifts in its hole is the most common reason
   for a failed connection.
4. Plug in the power bank, and wait until the panel shows a picture.
5. Plug the ST-Link into the computer.
6. Check the ST-Link, and then the MCU:

   ```bash
   python3 tools/swd_read.py probe
   python3 tools/swd_read.py id
   ```

   `probe` talks to the ST-Link only. `id` reads identification registers while the backpack keeps
   running. It must report:

   | Line | Expected |
   |---|---|
   | `DBG_ID` | `0x13090418` |
   | `Memory:` | `flash 128 KB, SRAM 64 KB` |
   | `RESULT:` | `read protection is off (SPC = 0xA5). A dump is possible.` |

   If `DBG_ID` or `Memory:` differs, stop: the board has another MCU. If `RESULT:` reports read
   protection, stop, too, and read the note in
   [Back up the MCU flash](how-to/back-up-your-backpack.md#back-up-the-mcu-flash).

If `id` cannot connect, see [SWD does not connect](how-to/troubleshooting.md#swd-does-not-connect).

> **Warning:** The panel is made to light each row for a short time only. If a row of LEDs stays
> brightly lit while the rest of the panel is dark, unplug the power bank at once.

## Back up both flash memories

The next section does not write to any flash. Make the backup now anyway: the wires are in place,
and a copy taken after the installation no longer contains the factory firmware.

```bash
python3 tools/swd_read.py dump
python3 tools/spi_dump.py
```

The first command takes about 2 minutes, the second about 6 minutes. The panel is dark while the
second one runs. Go on only if the first command prints `The two reads of the flash are identical`
and the second one prints `16/16 MB match`. For what they save, and for what to do if one fails, see
[Back up your backpack](how-to/back-up-your-backpack.md).

## Run the firmware from SRAM

The image `fw_test.bin` is made for this test. It takes over the Wi-Fi network that the factory
firmware has opened, so the network name and password stay the same. Its functions that write to the
SPI flash are disabled.

1. On the computer, join the network of the backpack. Its name starts with `YS`, for example
   `YS0123456789`. The factory default password is `12345678`.

2. Start the firmware:

   ```bash
   python3 tools/fw_ram.py start
   ```

   The panel goes dark and stays dark. That is correct: the custom firmware shows nothing until you
   send something or store an item. The command prints the state of the firmware, including a refresh
   rate of about 240 Hz. Measured values are 245 Hz from the MCU flash and 235 Hz from SRAM, the
   latter with another build of the firmware (Verified).

3. Ask the firmware for its state, this time over Wi-Fi:

   ```bash
   python3 driver/ledfw.py info
   ```

   The output looks like this:

   ```text
   firmware 1.0, Wi-Fi ready (LEDPACK-1A2B), up 0:00:42
   showing: base; refresh 240 Hz; brightness 128 (now 128)
   library: not formatted (ledfw.py format --yes)
   packets: 1 handled, 0 rejected
   ```

   The name `LEDPACK-1A2B` is the one that an installed firmware would use. During this test, the
   network keeps its `YS` name. Ignore the hint about `format`: this image refuses it.

If there is no answer, see [No answer](how-to/troubleshooting.md#no-answer).

## Show a picture

1. Fill the panel with red:

   ```bash
   python3 driver/ledfw.py fill ff0000
   ```

2. Send the test picture:

   ```bash
   python3 driver/ledfw.py live tools/calibration.ppm
   ```

   The panel shows a white frame on all four edges, a red and a green field at the top, a gray ramp
   across the middle, and a blue and a white field at the bottom. If colors or edges are wrong, do
   not install the firmware: your panel differs from the tested one.

3. Send a photo of your own. On Linux, this needs Pillow from
   [Get the software](#get-the-software).

   ```bash
   python3 driver/ledfw.py live photo.jpg
   ```

## Go back to the factory firmware

Unplug the power bank, wait 5 seconds, and plug it in again. The SRAM is empty now, and the backpack
starts the factory firmware with all your programs. Without unplugging, this command does the same:

```bash
python3 tools/fw_ram.py reset
```

Before you run `fw_ram.py start` again, go back to the factory firmware this way and wait for its
network. `fw_test.bin` can take over the network only in the state that the factory firmware leaves.
Otherwise it opens its own network, `LEDPACK-xxxx` with the password `12345678`.

To disconnect, unplug the ST-Link from the computer first, then the power bank. Then pull out the
wires.

## Next steps

- [Back up your backpack](how-to/back-up-your-backpack.md): check the copies before you go on.
- [Install the firmware](how-to/install-the-firmware.md)
- [Factory and custom firmware compared](explanation/factory-vs-custom.md): what you gain and what
  you lose.
- [Limitations](explanation/limitations.md)
- [Use the driver](how-to/use-the-driver.md)

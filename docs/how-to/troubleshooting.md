# Troubleshooting

Find the symptom in the table, and follow the link. All commands run from the repository root.

| Symptom | Usual cause | Fix |
|---|---|---|
| `No ST-Link found`, `OpenOCD not found` | not plugged in, or another program uses it | [ST-Link not found](#st-link-not-found) |
| `No connection to the MCU`, `OpenOCD ended`, `init mode failed (unable to connect to the target)` | loose wires in the J4 holes | [SWD does not connect](#swd-does-not-connect) |
| `port 50666 is in use` | another tool or a leftover OpenOCD runs | [Port 50666 in use](#port-50666-in-use) |
| Panel dark, backpack answers | no base item | [Panel dark](#panel-dark) |
| Panel dark, no network | no power, or a failed installation | [Panel dark](#panel-dark) |
| Network not visible | module still starting, other name | [Network missing](#network-missing) |
| `no answer from 192.168.43.1` or `cannot reach` | computer on another network | [No answer](#no-answer) |
| `the library is not formatted` | new installation | [Not formatted](#not-formatted) |
| `flash error` | image that cannot write, or a fault | [Flash error](#flash-error) |
| `wrong state (upload interrupted?)`, missing item | upload interrupted | [Upload interrupted](#upload-interrupted) |
| Faint flashes in dark areas | CLK period below 18 | [Faint flashes](#faint-flashes) |
| Picture darker than expected, dark details missing | power cap, gamma, low brightness | [Dim colors](#dim-colors) |
| Password unknown | | [Forgotten password](#forgotten-password) |

Two commands show the state of the custom firmware:

```bash
python3 driver/ledfw.py info        # over Wi-Fi
python3 tools/fw_ram.py status      # over SWD, works without a network
```

## ST-Link not found

1. Unplug the ST-Link and plug it in again, without a USB hub.
2. Close other programs that use it, such as an IDE or another OpenOCD.
3. Run `python3 tools/swd_read.py probe`. It needs no backpack.
4. If OpenOCD itself is not found, set its path with `--openocd PATH` or the variable `OPENOCD`. See
   [Get the software](../getting-started.md#get-the-software).
5. On Linux, your user needs permission for the USB device. The xPack package contains udev rules for
   it. Install them, and then plug the ST-Link in again (Not tested with these tools):

   ```bash
   sudo cp "$HOME/xpack-openocd-0.12.0-7/openocd/contrib/60-openocd.rules" /etc/udev/rules.d/
   sudo udevadm control --reload-rules
   ```

## SWD does not connect

OpenOCD finds the ST-Link but not the MCU. In almost every case, a wire in J4 has lost contact, for
example after the panel was lifted.

| Step | Do this | Why |
|---|---|---|
| 1 | Unplug the power bank. Push the three wires in again, tilt them, and fix them with tape. Power on, wait a few seconds, and retry | the holes hold a pin only by its tilt |
| 2 | Compare the wires: GND to `G`, SWCLK to `JTCK`, SWDIO to `JTMS`. Go by the names on your ST-Link | clones differ in pin order |
| 3 | Check that you use J4, the **bottom** row. The top row is J5, a serial port | the rows look the same |
| 4 | Check that the backpack has power. Some power banks switch off at a low load | the ST-Link does not supply the board |
| 5 | Use a lower speed: `python3 tools/swd_read.py id --khz 50` | pushed-in wires are poor signal lines |
| 6 | Use the older driver: `python3 tools/swd_read.py id --hla` | ST-Link firmware older than V2J24 needs it |
| 7 | If `id` works but another tool fails, add `--khz 240` to that tool | `spi_dump.py`, `fw_ram.py`, and `fw_flash.py` use 950 kHz by default |

OpenOCD has two drivers for the ST-Link. On the tested unit (Verified), the current one connected at
100 kHz and failed at 480 kHz. The older HLA (high-level adapter) driver worked at 950 kHz.
`swd_read.py` uses the current driver unless you add `--hla`. The other tools always use HLA.

The full message of OpenOCD is in its log: `openocd_*.log` in the results folder, or in
`backup/logs/`.

The "target voltage" that `probe` prints does not prove a connection to the board. The tested clone
measures its own 3.3 V supply and shows about 3.26 V with nothing connected (Verified).

If two reads of the flash differ, the cause is the same: fix the wires, or use a lower speed.

## Port 50666 in use

`spi_dump.py`, `fw_ram.py`, `fw_flash.py`, and `panel_probe.py` talk to OpenOCD through TCP port
50666 on your own computer. Only one of them can run at a time.

1. Wait for the other tool to end, or stop it with Ctrl+C.
2. If no tool is running, find the program that has the port:

   ```bash
   lsof -nP -iTCP:50666 -sTCP:LISTEN
   ```

3. If it is a leftover `openocd`, end it with `kill` and the number in the PID column. If it is
   another program, choose another port for the tools, for example `export OPENOCD_PORT=50667`.

Do not end OpenOCD while `fw_flash.py` is writing.

## Panel dark

A dark panel is the normal state of the custom firmware when nothing is playing and no base item is
set.

1. Press SW1 on the controller board briefly. The custom firmware shows its status screen for 5 s.
2. If the status screen appears, the firmware works. If it shows `NO LIBRARY`, first
   [format the library](#not-formatted). Upload an item and make it the base item:

   ```bash
   python3 driver/ledfw.py put picture.png
   python3 driver/ledfw.py base 1
   ```

   Use the number that `put` prints. If an item is set and the panel is still dark, end a running
   override with `python3 driver/ledfw.py stop`, and check the brightness with
   `python3 driver/ledfw.py info`.

3. If there is no status screen, check the power bank and its cable.
4. If the power is on, connect the ST-Link and run `python3 tools/fw_ram.py status`. If it finds no
   custom firmware, or if an installation was interrupted, run the
   [installation](install-the-firmware.md#install) again. The bootloader is still there.

The bootloader resets the MCU in a loop when the SPI flash does not answer (From the code). A panel
that stays dark after a correct installation can have this cause. See
[Boot and safety](../explanation/boot-and-safety.md).

## Network missing

1. Wait 20 seconds after power-on. The network was ready about 4 seconds after a start from SRAM, and
   about 16 seconds after the first start of the installed firmware (Verified).
2. Press SW1 briefly. The status screen shows the network name. It is `LEDPACK-xxxx`, or the name
   that you set. An installed custom firmware never uses the `YS` name.
3. Make sure that the Wi-Fi of the computer can use 2.4 GHz. The module has no 5 GHz.
4. Unplug the power bank for 5 seconds to restart the Wi-Fi module.
5. If the status screen works but you still cannot find the network, hold SW1 for 3 seconds while the
   custom firmware runs. This brings back the default name and password. Do not do this with the
   factory firmware: see the warning in [Forgotten password](#forgotten-password).

With `fw_test.bin` from SRAM, the network normally keeps its `YS` name. If the firmware could not take
it over, for example because you started it twice, look for `LEDPACK-xxxx`.

## No answer

The driver repeats a request for about 10 seconds before it reports `no answer`. At the end of `put`,
it waits about 2 seconds longer for each full MB, because the backpack checks the whole item first.

1. Check the Wi-Fi menu. A computer often leaves a network without internet access and joins another
   known one.
2. Wait if you changed the name or password. The network restarts.
3. Switch off a VPN, and check that a firewall does not block UDP port 9090.
4. Check that no other network interface uses addresses that start with `192.168.43`. On macOS 15 or
   later, also check under **Privacy & Security > Local Network** that your terminal program is allowed
   to use the local network (Not tested).
5. Restart the backpack.
6. Check which firmware is running. The factory firmware has a different protocol and does not
   answer `ledfw.py`. After a power cut, a firmware that was started from SRAM is gone.

## Not formatted

`info` prints `library: not formatted`, and `put` refuses. The library has no catalog yet.

```bash
python3 driver/ledfw.py format --yes
```

This empties the library of the custom firmware. The first **upload** after it overwrites the factory
fonts, so make a [backup](back-up-your-backpack.md) first.

If the message appears although you had items in the library, both copies of the catalog are damaged.
Formatting makes the library usable again, but the items are lost.

## Flash error

- With `fw_test.bin` from SRAM, this is correct: the image refuses every write to the SPI flash. Use
  the installed firmware.
- With other images, the SPI flash did not accept a command. Run `python3 tools/fw_ram.py status` and
  look at the count of flash errors. Restart the backpack and retry. If the error stays, suspect the
  SPI flash chip.

A command that changes the network name or password changes nothing when it ends with this error.

## Upload interrupted

An item appears in the list only after the backpack has received all of it and checked its CRC-32.
An interrupted upload therefore never leaves a broken item, and other items stay. With
`put --replace`, the old content remains until the new one is complete.

1. Run the same `put` command again. The upload starts from the beginning. Short losses of the
   connection, up to about 10 seconds, need no action: the driver repeats what got lost.
2. If the driver reports `upload out of step`, make sure that only one program uploads at a time.
3. If it reports `no space left`, remove items with `python3 driver/ledfw.py rm ID`. An item needs
   one free block without gaps, also with `--replace`. `info` shows the size of the largest one. The
   library holds at most 255 items.

## Faint flashes

Single pixels light up for a moment in dark areas, mostly while data arrives over Wi-Fi. The cause is
display data that reaches the panel too late for its clock edge, because the serial receiver delays
the memory transfers. At the default CLK period of 18 ticks (6 MHz), this does not happen: the flashes
were gone by eye, and no late word was measured under heavy traffic (Verified on one unit).

1. Look at the display settings:

   ```bash
   python3 driver/ledfw.py cfg
   ```

2. If the CLK period is below 18, set it back:

   ```bash
   python3 driver/ledfw.py disp --period 18 --extra 1 --save
   ```

3. If the flashes stay at period 18, run `python3 tools/fw_ram.py status` while they appear, and open
   an issue with the output. Then try `--period 20`.

For the background, see [Display engine](../explanation/display-engine.md).

## Dim colors

| What you see | Cause | What to do |
|---|---|---|
| Everything is darker than with the factory firmware | the default brightness is 128 of 255 | `python3 driver/ledfw.py bright 255 --save` |
| With a brightness above 128, pictures with large bright areas stay darker than others | the power cap. At its default of 128, an all-white picture is limited to brightness 128, which gives about 67 % of the light of brightness 255 (Computed) | `info` shows the limited value after `now`. See the warning below |
| Dark details are black | gamma 2.2: input values 0 to 12 give 0 | brighten the dark parts of the picture, or switch gamma off with `python3 driver/ledfw.py disp --gamma 0`. Other colors then look pale |
| At low brightness, dark colors vanish or change their tint | the shortest light pulses become too short for the LEDs, blue first, below brightness 49 (Computed) | use a higher brightness |
| One command is darker than the others | it has its own `--bright` value | leave `--bright` out |

> **Warning:** `python3 driver/ledfw.py disp --pcap 255 --save` switches the power cap off. The
> current of the panel at full white was not measured, and a power bank or cable that is too weak can
> drop out. The cap of 128 is a chosen value, not a measured limit.

## Forgotten password

Hold SW1 for 3 seconds while the **custom firmware** runs. The panel shows `WIFI RESET`, and the
network restarts with the default name `LEDPACK-xxxx` and the password `12345678`. The library and the
other settings stay (Verified). Then [set a new password](install-the-firmware.md#change-the-password).

> **Warning:** Do not hold SW1 while you switch on a backpack with the **factory firmware**. Held for
> 3 seconds at power-on, it deletes the stored programs and sets the Wi-Fi password and all other
> settings to their defaults. Only the device ID stays, if its record is valid (Verified in an
> emulator, Not tested on hardware).

## Related pages

- [Command line](../reference/command-line.md)
- [Limitations](../explanation/limitations.md)
- [Wi-Fi link](../explanation/wifi-link.md)
- [Restore the factory firmware](restore-the-factory-firmware.md)

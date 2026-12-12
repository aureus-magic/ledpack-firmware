# Limitations

This page lists what the custom firmware cannot do, its weak points, what was never tested, and what
each idea for an extension would need. Read it before you install the firmware.

Status labels are explained in [Measurements](../reference/measurements.md#status-labels). Statements
without a label have the status From the code.

## The most important points

- Everything was measured on **one** backpack.
- The way back to the factory firmware is prepared, but **not tested on hardware**.
- The phone apps for the factory firmware do **not** work with the custom firmware.
- You need an ST-Link and the opened backpack for the installation **and for every update**.
- Everybody who knows the Wi-Fi password controls the panel completely.

## What is missing

The factory firmware has these functions, and the custom firmware does not:

| Function | What you can do instead |
|---|---|
| Control with a phone app | None. The driver needs Python; other devices can send the [protocol](../reference/protocol.md) |
| Text with built-in fonts (ASCII and Chinese) | Make a picture or an animated GIF with the text and upload it |
| Clock and date | None. The firmware does not know the time of day |
| Effects and borders | Render them on the computer as an animation |
| Schedules | None in the backpack. A playlist repeats in a fixed order |
| Several areas with different content | Compose the picture on the computer |
| Firmware update over Wi-Fi | ST-Link |
| Cloud connection, joining a home network | None. The firmware only opens its own network |
| Picture changes without tearing | None; see [One picture buffer](#one-picture-buffer) |

For a comparison of both firmwares, including the points where the factory firmware is better, see
[Factory and custom firmware compared](factory-vs-custom.md).

## Weak points

### One picture buffer

The display reads the same 32 KB that the firmware draws into. While a new picture is drawn, the panel
can show parts of the old and the new one (*tearing*). A live picture that changes completely arrives
in 5 to 13 datagrams. With 5, it takes 0.23 to 0.24 s (Verified: 4.1 to 4.4 frames/s), so the change
runs down the panel. Small changes fit into one datagram.

### No authentication

The password of the Wi-Fi network is the only protection. The protocol has no login, no encryption of
its own, and no roles.

- Everybody on the network can show pictures, delete the library, and set a new network password. The
  backpack does not ask for the old one.
- The default password `12345678` is public, and the name `LEDPACK-` identifies the firmware. Change
  both after the installation.
- A person who can press SW1 for 3 s gets the default password back, and with it access.
- The password is stored as plain text in the SPI flash.

Details are in [Wi-Fi link](wifi-link.md#security).

### No update over Wi-Fi

The firmware has no code that writes the MCU flash, and the build refuses such code. This is why a
software error or an attacker on the network cannot replace the firmware or damage the bootloader. It
is also why every new version needs the ST-Link and three wires in J4.

### Dim pictures lose dark tones

Brightness is the length of light pulses. Two effects remove dark tones (all values Computed, based on
pulses observed on one panel):

| Cause | Effect |
|---|---|
| Gamma 2.2 | Input values 0 to 12 of 255 become black. 256 input values give 186 different levels |
| The shortest pulse at brightness 128 lasts 222 ns and shrinks with the brightness | Below about 49, the lowest bit plane is too short for clearly visible blue light, which is faint down to about 32. Below about 32 it is too short for green, and below about 16 for red. The darkest grays change their tint and then disappear |

Below brightness 6, the lowest plane is off. For pictures with many dark tones, use brightness 64 or
more. See [Display engine](display-engine.md#brightness).

### The power cap is not a current limit

The default limits an all-white picture to brightness 128. That is still about 67 % of the light of
brightness 255, not 50 %: the LEDs are lit 44.6 % instead of 66.1 % of the time (Computed), because
the short display slots keep the length of one shift. The value is a choice: the current of the
backpack was not measured. The cap treats the three colors alike, and it reacts after the picture
has changed, up to about 40 ms later. It does not know what your power bank can supply.

### Slow link

| What | Limit | Status |
|---|---|---|
| Upload | About 21 kB/s: 49 s per MB | Verified, Computed |
| Live, every pixel changes | 4.1 to 4.4 frames/s | Verified |
| Live, small changes | 28 to 32 frames/s | Verified |
| Reply to a request | Median 28.9 ms, up to 110.6 ms in 24 tries | Verified |

These rates were measured with the firmware running from SRAM at CLK period 8, not again with the
installed firmware at period 18.

The Wi-Fi module sets these limits, not the MCU. It refuses 576000 and 691200 baud, and 921600 baud
gives errors (Verified). Video is therefore not possible as a live stream. Store animations in the
library instead.

UDP does not guarantee delivery. A request that asks for no reply can get lost without a trace. Repeat
such requests; see
[Control from your own hardware](../how-to/control-from-your-own-hardware.md).

### One thing at a time

The main loop does one task after the other. While it erases a 64 KB block (up to 1.2 s, Datasheet) or
checks a large upload, clips stand still, and replies and the end of a TTL come late. Do not upload
while the panel has a job that matters, such as a brake light.

### Library limits

| Limit | Value |
|---|---|
| Items | 255 |
| Space | 15.81 MB, shared by all items |
| Free block | An item must fit into one piece. Nothing moves items together |
| Replacing an item | Needs space for the old and the new version at the same time |
| Upload | One at a time, from the beginning after an interruption |
| Frame | At least 10 ms, at most 65,535 bytes of data |

### Small surprises

- A new installation shows nothing. The panel is dark until you set a base item.
- The end of an override always leads to the base item, never to an earlier override. This includes
  the status screen of SW1.
- `base` accepts numbers that do not exist, and deleting the base item leaves the setting unchanged.
  In both cases the panel is dark.
- Saving one setting also saves brightness and display settings that you changed without `--save`.
- `--extra` values other than 1 shift the picture, and a CLK period below 18 can give faint flashes
  during Wi-Fi traffic. The firmware accepts both, because they are useful for tests.
- A damaged clip stops without a message.
- The record of a fault is lost after about 2 s, when the watchdog restarts the MCU. See
  [Debug mailbox](../reference/custom-firmware.md#debug-mailbox).

## What was not tested

| Topic | State |
|---|---|
| A second backpack | Not tested. The limits of the panel timing and the shortest visible pulses can differ |
| Other controller boards, panel versions, or bootloader versions | Not supported. `fw_flash.py` refuses an unknown bootloader |
| Return to the factory firmware | The steps ran in the simulator and in an emulator; Not tested on hardware |
| Power cut during an upload, a catalog write, or the installation | Not tested on the device |
| Long operation, heat, cold, rain, vibration | No test was recorded |
| Current and power | Not measured, with either firmware |
| Transfer and live rates of the installed firmware at CLK period 18 | Measured only with the program in SRAM at period 8 |
| `reboot` command | Tested in the simulator only |
| Full library, 255 items, items above 1 MB | Not tested on the device |
| Frame rate of complex clips from the library | Not measured |
| Several computers at the same time; range; places with many networks | Not tested |
| Fault handler, start at 8 MHz after a crystal failure | Not tested |
| Driver on Linux with the device | Not tested. Windows: not tested at all |
| Time from power-on to the first picture | Not measured |

## Ideas and what stands in their way

None of these is planned. The table describes the constraints, so that you can judge the work.

| Idea | What is available | What stands in the way |
|---|---|---|
| Update over Wi-Fi | [Details below](#update-over-wi-fi) | The firmware would need code that writes the MCU flash |
| Tear-free display | [Details below](#two-picture-buffers) | SRAM |
| Text from the backpack | [Details below](#text) | Fonts, code |
| Faster SPI clock, 27 MHz | Allowed for the MCU ([GD32F105xx datasheet Rev 2.4][ds], table 4-30) and slower than the 80 MHz that the flash chip allows for this read command ([GD25Q127C datasheet Rev 2.3][gd25], page 54) | Not tested. It shortens the final check of an upload and the reading of clips. Uploads stay as slow as the Wi-Fi module |
| Buttons or sensors on J5 | `TX3` (PB10) and `RX3` (PB11) are free in this firmware. Both pins tolerate 5 V (Datasheet, pages 37 to 40) | Needs new code. Use an interrupt with a lower priority than the display, and no DMA: another DMA0 user would delay the display data as the Wi-Fi receiver does |
| Higher refresh rate | CLK periods down to 8 work without Wi-Fi traffic: 339 Hz instead of 245 Hz at brightness 128 (Verified) | During traffic, 4.94 % of the slots had data outside the landing window at period 8 (Verified). See [Display engine](display-engine.md#the-landing-window) |
| Joining a home network | The module has a station mode | The protocol has no authentication, so every device in the home network could control the backpack |

### Update over Wi-Fi

The factory bootloader can install an image from the SPI flash, and the area 0xFD0000-0xFEFFFF is
reserved for one. An update function would need:

1. An upload to that area. The existing upload code could do this with small changes.
2. Code that erases and writes the parameter page at 0x08001800 in the MCU flash, with the magic word,
   the address, the size, and the checksum. The firmware and its build check exclude such code today.
3. A dark panel during that step. The [GD32F10x user manual Rev 3.0][um] says on page 50 that flash of
   the same bank should not be read during an erase or a write. The erase of a page takes 50 ms typical
   (Datasheet), and the display interrupt runs from that flash.
4. A check of who sends the image. The protocol cannot tell the owner from another person on the
   network.
5. A plan for failures. The bootloader checks a 16-bit sum only, keeps no old version, and starts
   any image without a test (From the code). A faulty image would need the ST-Link again.

The benefit, fewer uses of the ST-Link, is paid for with the property that nobody can replace the
firmware over Wi-Fi.

### Two picture buffers

With the program in the MCU flash, 32,768 bytes of the buffer and 17,580 free bytes are available,
50,348 bytes together (Computed).

| Two buffers with | Size | Fits | Cost |
|---|---|---|---|
| 8 bit planes | 2 x 32,768 = 65,536 B | No, this is the whole SRAM | |
| 6 bit planes | 2 x 24,576 = 49,152 B | Yes, with 1,196 B left | 64 instead of 256 levels per color; after gamma, dark pictures lose most |
| 5 bit planes | 2 x 20,480 = 40,960 B | Yes | 32 levels |

Clips and live pictures contain only changes, so the second buffer would also have to be brought up to
date after each swap. The SRAM images would no longer fit, because their code is in the same memory.

### Text

The firmware has only a 3 x 5 pixel font with 64 characters for its status screen. The factory fonts in
the SPI flash are part of the vendor's data, and the library overwrites them. Text in the backpack would
need a free font as a library item, code to draw it, and commands. The MCU flash has room: 105,356 of
122,880 bytes are unused (Computed). Text rendered on the computer needs none of this.

## See also

- [Factory and custom firmware compared](factory-vs-custom.md)
- [Boot and safety](boot-and-safety.md): what can go wrong and how to recover
- [What was not measured](../reference/measurements.md#what-was-not-measured)
- [Design decisions](design-decisions.md): why these trade-offs were made
- [Troubleshooting](../how-to/troubleshooting.md)

[ds]: https://www.gd32mcu.com/data/documents/datasheet/GD32F105xx%20Datasheet_Rev2.4.pdf
[gd25]: https://cdn.components.ru/media/PDF/8036804.pdf
[um]: https://www.gd32mcu.com/data/documents/userManual/GD32F10x_User_Manual_Rev3.0.pdf

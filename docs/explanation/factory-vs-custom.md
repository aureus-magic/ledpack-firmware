# Factory firmware and custom firmware compared

This page compares the factory firmware `EXYW-A#GGMJXZ#V08 V2.7.4` with the custom firmware 1.0 of
this repository, on the same hardware: controller board `EX-YW-V01S02`, GD32F105 MCU, 16 MB SPI
flash, AFW121T Wi-Fi module and a 64 × 64 HUB75E panel. It starts with one table, then explains
each topic: what differs, the technical reason, and the effect in use.

In short:

- The **custom firmware** shows more color levels at a higher refresh rate, transfers data faster,
  reads the library back, and keeps the old content of an item until the new content is verified.
  Its source code is open.
- The **factory firmware** draws text and a clock by itself, has effects, schedules and phone
  apps, changes pictures without tearing, and can be updated over Wi-Fi. The custom firmware has
  none of these.

If you need the functions in the second point, keep the factory firmware. See
[Which one to use](#which-one-to-use).

## The table

How to read it:

- The **Status** column says how each value is known: first the factory value, then the custom
  value. One label means that it applies to both. The labels are defined in
  [Measurements](../reference/measurements.md#status-labels).
- All measurements come from one backpack. The transfer and live rates of the custom firmware were
  measured with a build in SRAM and a faster pixel clock (period 8). They were not repeated with
  the installed firmware at period 18.
- "Factory driver" is the open-source driver of the
  [led-space-wifi-backpack](https://github.com/aureus-magic/led-space-wifi-backpack) repository,
  which talks to the unchanged factory firmware.
- KB and MB are 1024-based memory sizes. kB/s is 1000 bytes per second.

| Property | Factory firmware V2.7.4 | Custom firmware 1.0 | Status |
|---|---|---|---|
| **Identity and size** | | | |
| Name in the image | `EXYW-A#GGMJXZ#V08`, `V2.7.4` | version 1.0 (`FW_VERSION` 0x0100) | Verified |
| Size in the MCU flash (120 KB available) | 93,636 bytes | 17,524 bytes | Verified |
| Data that must be in the SPI flash | fonts, 1,961,984 bytes; it writes default settings, a scan map and gamma tables by itself | none; without saved settings it uses built-in defaults | Verified (in an emulator) / From the code |
| SRAM (64 KB) | stack starts at 0x2000FDB8, so nearly all of it is assigned | 45,908 bytes + 2 KB stack | From the code |
| Bootloader | CL_IAP V0.3 | the same one, unchanged | Verified |
| Installation | on the device when you buy it | SWD programmer and three wires | Verified |
| **Start** | | | |
| Fixed waits before the first picture | 2,000 ms for a 32 kHz crystal that this board does not have | none | From the code |
| First picture | about 0.6 s after the device clock starts, so at least about 2.6 s after the application starts | not measured | Verified and Computed / Not tested |
| Wi-Fi ready after the application starts | at least 6.7 s: the 2.0 s crystal wait plus 4.7 s of fixed waits; total not measured | about 4 s when started from SRAM; about 16 s in the first start after the installation (cause unknown) | Computed / Verified |
| Shown after power-on | all stored programs in turn, each for its own time, or the schedule | the base item: one clip or one playlist | Verified |
| Shown when nothing is stored | the text "Amusing LED" | dark panel | Verified / From the code |
| **Display** | | | |
| Bit planes per color channel | 5 (32 levels, 32,768 colors) | 8 | Verified |
| Distinct light levels per channel | 32 | 186 with gamma on, 256 with gamma off | Verified / Computed |
| Refresh rate | about 83 Hz | 245 Hz at brightness 128; about 182 Hz at 255 | Computed / Verified and Computed |
| Who shifts the pixel data | the CPU, in the TIMER0 interrupt | DMA, with the clock made by a timer | From the code / Verified |
| Pixel clock | made by software, about 3 MHz | 6 MHz (108 MHz / 18) | Computed / From the code |
| Longest share of time lit | 64 % at brightness 15 | about 66 % at brightness 255 | Computed |
| Share of time lit, white, default power cap | no cap | about 45 % | Computed |
| Shortest light pulse at full brightness | 7.75 µs | 0.44 µs | Computed |
| Brightness | 15 steps, geometric, ratio 20.9 | 256 values, 0 = dark; they scale the light pulses | From the code |
| Brightness change | kept after power-off, so probably written to flash each time | kept only if you ask for it (`--save`) | Inferred / From the code |
| Gamma correction | none for transferred pictures: the sender must apply it | in the backpack, about 2.2; can be switched off | Verified / From the code |
| Picture buffers | 4 of 7,680 bytes, two of them shown in turn | 1 of 32 KB | From the code |
| Tearing | none: buffers swap between two frames | possible: the visible buffer is changed | From the code |
| Change of the whole picture over Wi-Fi | live window: the old picture stays until the new one is complete | appears part by part, one datagram at a time | Verified / From the code |
| Power cap | none found | brightness is lowered for bright pictures; by default all-white is limited to 128 of 255 | From the code / Verified |
| Pixel order of the panel | table in the SPI flash (other panels possible) | fixed in the code (this panel only) | From the code |
| **Storage** | | | |
| Area for content | at most 14,602,240 bytes (13.93 MB), including its file tables | 16,580,608 bytes (15.81 MB) | Computed / From the code |
| Number of items | 128 programs reported, 125 usable; up to 8 regions with 8 items each | 255 items (clips and playlists) | Verified / From the code |
| Full-screen picture | always 7,680 bytes at 5 planes | from 27 bytes (one color) to 12,311 bytes (24-bit, every pixel different) | Verified / Computed |
| Placement | chains of 4 KB clusters | one contiguous block per item | From the code |
| Check of stored content | programs: not examined; settings have a sum and a CRC-16 | CRC-32 of the data read back from the flash, before the item is listed | From the code |
| Second copy | settings | settings and catalog | From the code |
| Power cut while idle | programs, brightness and schedule stay | items, base item and settings stay | Verified |
| Power cut during a write | not tested | by design the previous catalog stays valid; a damaged copy and an interrupted upload were tested in the simulator only | Not tested |
| Replace an item | the program slot is erased first and the screen goes dark | the old content stays until the new content is verified | Verified / From the code |
| Delete one item | yes | yes | Verified |
| Names and order | numbers 1 to 125, played in number order; a daily schedule can set another order | names of up to 16 bytes, free order, playlists | Verified |
| Read content back | no | yes, every item and the list | Verified |
| **Wi-Fi** | | | |
| Mode | access point and station (`AT+WLMODE=3`) | access point only (`AT+WLMODE=2`) | From the code |
| Network name | `YS` + 10-character device ID | `LEDPACK-xxxx`, can be changed over Wi-Fi | Verified |
| Default password | `12345678` | `12345678` | Verified |
| Address and port | 192.168.43.1, UDP 9090 | the same | Verified |
| Source port of the client | must be 9001 | any | Verified / From the code |
| Serial link between module and MCU | 230,400 baud | 460,800 baud; 230,400, then 115,200 after failed starts | Verified / From the code |
| Start of the module | fixed waits of 3,000 ms and 1,200 ms | waits for the ready message of the module | From the code |
| Receive buffer | 2,500 bytes, linear, one interrupt per byte | 4,096-byte ring, filled by DMA | From the code |
| Check that the module still answers | only while it uses the cloud | every 15 s without sending; 10 misses restart the module | From the code |
| Cloud connection | when station settings are saved | none | From the code |
| Wi-Fi password readable | the protocol returns it in plain text | only its length | Verified / From the code |
| Second input (serial port J5) | same protocol at 115,200 baud | not used | From the code |
| **Protocol** | | | |
| Frame | `AA 55`, TLV fields | `LP`, command, fixed fields | Verified |
| Checksum | 16-bit sum; a wrong sum gets error code 2 | CRC-16/CCITT-FALSE; a damaged datagram is dropped | From the code |
| Acknowledgement | one reply per frame; a bit in the type byte asks for it | one reply per request; a flag switches it off | Verified (the reply), From the code (the bit and the flag) |
| A request that arrives twice | is carried out twice | is answered twice, carried out once | From the code |
| Requests in flight | 2; with 3 or more, frames are lost | 2; with 4 or more, live streaming gets slower | Verified |
| Largest data block | 1,024 bytes | 1,024 bytes | Verified |
| Compression | none | runs, unchanged pixels, palette | Verified |
| Change of part of the screen | one rectangle, in a live window | any set of pixels | Verified |
| Access control beyond the Wi-Fi password | none | none | Inferred / From the code |
| **Speed** | | | |
| Store one picture | about 1.3 s (7,680 bytes, factory driver) | 0.3-0.4 s (items of 3,524 and 2,260 bytes) | Verified |
| Store a large item | not measured | 21.4-21.6 kB/s (items of 131,504 and 656,688 bytes) | Not tested / Verified |
| Rate while sending live pictures | about 16 kB/s | about 22-23 kB/s | Verified |
| Full live picture | 0.52-0.63 s at 5 bits; 0.11-0.22 s at 1 bit | 0.23-0.24 s at 8 bits when every pixel changes and the colors fit into small palettes (5,280 bytes); about 0.55-0.58 s for 24-bit noise (12,698 bytes) | Verified / Verified and Computed |
| Live change in one datagram | 53-147 ms (16 × 16 window, 480 bytes); 62 ms for a chunk of 128 bytes, about an 8 × 8 window | 31-36 ms (8 × 8 box, 62 bytes) | Verified |
| Read content back | not possible | 31.6-33.5 kB/s | Verified |
| Switch to a stored item | 28-88 ms until visible | not measured with a camera | Verified / Not tested |
| Time of one small request | 30-80 ms | median 28.9 ms, 20.5-110.6 ms | Verified |
| **Functions** | | | |
| Pictures and animations | yes | yes | Verified |
| Text drawn by the backpack | ASCII and GB2312, 16, 24 and 32 px | none (a 3 × 5 font exists for the status screen only) | Verified / From the code |
| Clock and date | yes; starts at 2000-01-01, 0.1 % slow | none | Verified / From the code |
| Entry effects and borders | 28 effects and 16 borders | none | Verified / From the code |
| Daily schedule, screen timer, brightness by hour | yes | none | Verified / From the code |
| Several regions per program | yes, up to 8 | none | Verified / From the code |
| Playlist with repeat counts | one rotation of all programs, each with its own time or number of loops; a schedule by time of day | any number of playlists, stored as items | Verified |
| Content that ends by itself when the sender is silent | a stored program: after a number of seconds or loops; live content: no | color, live picture, or item: after a time to live (TTL) of 1-65,535 ms | Verified |
| Phone app | LED Space for iOS and Android | none | Verified |
| Computer driver | `ledpack` (first repository) | `ledfw.py` | Verified |
| State report | settings, version, clock | refresh rate, brightness in use, item shown, free space, counters | Verified |
| Firmware update over Wi-Fi | yes, through the phone app | no, SWD only | From the code |
| **Safety and recovery** | | | |
| Watchdog | about 10 s | about 2 s (1.3-2.7 s) | From the code |
| Program fault | not examined | panel dark, restart by the watchdog; the fault record can be read over SWD until that restart | From the code |
| Low supply voltage | voltage detector resets the MCU | not used | From the code |
| SW1 held for 3 s | at power-on: all settings except the device ID return to their defaults, and the programs are lost | at any time: default Wi-Fi name and password; everything else stays | Verified (in an emulator) / Verified |
| SW1 during operation | held for 3 to 10 s, then released: information pages and test pictures | short press: status screen for 5 s | From the code / Verified |
| Can write to the MCU flash | yes (update request) | no: the code does not address the flash controller | From the code |
| Failed or missing SPI flash chip | endless reset in the bootloader | the same | From the code |
| **Openness** | | | |
| Source code | not public | in this repository, MIT license | Verified |
| Reproducible build | not possible | yes, byte for byte with the named compiler on macOS; the Linux build was not compared | Verified |
| Protocol description | [unofficial, first repository](https://github.com/aureus-magic/led-space-wifi-backpack) | [Protocol](../reference/protocol.md), [Data formats](../reference/data-formats.md) | Verified |

## Size and purpose

The factory firmware is made for many kinds of LED signs (Inferred from its code). It carries a
scan map for different panels, color modes with 3, 5 or 6 planes, a cloud client, a file system, a
text engine for three font sizes and an update writer. The custom firmware does one job on one
panel: it shows items from a library and obeys a computer or a controller over Wi-Fi. That is why
it is 5.3 times smaller (93,636 / 17,524, Computed).

The smaller size has no direct effect on speed, because both programs run at 108 MHz from the same
flash. It matters for review and for installation: about 2,400 lines of C plus headers can be read
completely, and the image uses 9 of the 60 flash pages of the application area.

Both programs start from the same factory bootloader, which jumps to 0x08002000 without checking
anything. See [Boot and safety](boot-and-safety.md).

## Start

The factory application waits up to 2,000 ms for a 32 kHz crystal. This board has no such crystal,
so the wait always runs to its limit. The device clock starts after this wait and after the rest of
the initialization (From the code), and the first picture follows about 0.6 s later (Verified with a
camera; the clock reports whole seconds, so the value can be off by about 0.5 s). Together that is
at least about 2.6 s after the application starts, plus about 0.1 s in the bootloader (Computed; the
time from switching on the power was not measured).

The Wi-Fi start of the factory firmware uses fixed times: 500 ms reset, 3,000 ms wait, 1,200 ms
after the change of the baud rate. The sum is 4.7 s before the first configuration command. This
sequence begins after the wait for the crystal, so the first command goes out at least 6.7 s after
the application starts (Computed). The module reports "AT COMMAND READY" about 0.5 s after its
reset (Datasheet), so most of that time is unused. The custom firmware waits for the message and
then for 250 ms. Its network was ready about 4 s after the start when it ran from SRAM (Verified).

In use: the custom firmware reads the settings and the catalog, then shows the base item while the
Wi-Fi module still starts. There is no fixed wait before the picture, but nobody has measured the
real time, so this page gives no number.

## Display

The column drivers (ICN2037BP) can only switch an LED on or off. Both programs therefore create
shades with *binary code modulation*: they show one bit plane after the other, each for a time
proportional to the weight of its bit. They differ in who moves the data and how long that takes.
The registers and the timing are in [Display engine](display-engine.md).

### Why the custom firmware has more levels and a higher refresh rate

```mermaid
flowchart LR
  subgraph F["Factory: CPU moves the data"]
    F1["5-plane buffer"] --> F2["CPU: 6 reads and 3 writes per column"] --> F3["192 slots of 63 µs"] --> F4["12.1 ms per frame, 83 Hz"]
  end
  subgraph C["Custom: DMA moves the data"]
    C1["8-plane buffer of port words"] --> C2["DMA: 1 transfer per column"] --> C3["256 slots, length follows the bit weight"] --> C4["4.1 ms per frame, 245 Hz"]
  end
```

The factory buffer stores one bit per pixel and color in separate blocks. For each column the CPU
collects six bits from six places, writes the port, and toggles the clock pin. All slots have the
same length of 63 µs, also those that light the LEDs for a few microseconds only:

```text
6 slots × 32 rows = 192 slots;  192 × 63 µs = 12.1 ms;  1 / 12.1 ms = 83 Hz
192 slots × 64 columns × 83 Hz = 1.0 million columns per second
```

The custom buffer stores each column as a finished 16-bit word for the output port, so the DMA
controller can move it without the CPU. The length of a slot follows the weight of its bit:

```text
8 planes × 32 rows = 256 slots
256 slots × 64 columns × 245 Hz = 4.0 million columns per second
```

Four times the columns per second pay for both 8 planes and three times the refresh rate. The
price is memory: a 16-bit word carries 6 data bits, so the picture needs 32 KB where 12 KB would
hold the bare bits.

The factory method has a detail that reduces flicker. It spreads the planes of each row over the
whole frame and shows the top plane twice, half a frame apart. Bright content therefore flashes at
about 165 Hz, not at 83 Hz (Computed). The custom firmware shows all planes of a row in one block
and repeats it 245 times per second.

In use: smoother gradients and dark tones, and fewer dark bands in phone videos (Inferred, not
compared with a camera).

### Brightness and dark tones

| Case | Share of time lit | Light relative to factory step 15 | Status |
|---|---|---|---|
| Factory, step 15 | 240 of 378 µs = 64 % | 1.00 | Computed |
| Custom, white, brightness 255, power cap off | 66 % | about 1.0 | Computed |
| Custom, white, default settings (limited to 128) | 6,142 ticks × 32 rows × 245 Hz / 108 MHz = 45 % | about 0.7 | Computed |
| Custom, one full color, brightness 255, default cap | 66 % | about 1.0 | Computed |

With default settings an all-white picture is therefore about 30 % darker than with the factory
firmware at step 15. Pictures with less light are not limited. To remove the limit, run
`python3 driver/ledfw.py disp --pcap 255` (add `--save` to keep it after power-off), but read
[Power](#power) first.

Both programs lower the brightness by shortening the light pulses. The shortest factory pulse at
step 1 is 40 ticks of 9.26 ns = 370 ns, which every LED color still shows. The custom firmware has
three more planes below that, so its shortest pulse reaches the limit of the LEDs sooner: it is
222 ns at brightness 128 and 85 ns at about brightness 49. Below that, blue light gets faint. The
shortest visible on-time is about 28 ns for red and 56 ns for green; blue is faint from 56 ns and
clear from 85 ns (seen by eye). At brightness 8, which gives about the light of factory step 1, the
pulses of the lowest one to three planes are too short to see clearly. Blue then keeps 5 planes, as
many as the factory firmware has, green 6 and red 7 (Computed).
So the advantage of the custom firmware is small at the lowest brightness.

### Gamma

The eye is more sensitive to dark tones, so image files are not proportional to light. The factory
firmware shows the bit planes it receives in proportion to their code (measured exponent 1.01), so
the sender must correct the picture first. Its apps use gamma 1.6. At 5 bits this sends the input
values 0-29 to black (Computed).

The custom firmware receives plain RGB values and corrects them itself with a curve close to gamma
2.2. Only the inputs 0-12 become black, and 186 distinct levels remain (Computed). A sender, for
example a small controller, needs no table.

### Tearing

This is the point where the factory display is better. It prepares a picture in one buffer and
swaps buffers between two frames. The custom firmware has one buffer, because a second one of 32
KB plus the first would fill the whole SRAM. New pixels become visible while they are written. A
fast-moving vertical edge can be broken for one frame of about 4 ms.

With live pictures the effect is larger: a picture that needs five datagrams appears in five
steps, within about a quarter of a second. The factory live window shows the old picture until the
last chunk has arrived. For clean cuts with the custom firmware, store the item first and then
play it: the backpack then reads the data from its own flash.

### Power

The resistors on the panel set 11.4 mA (red), 8.2 mA (green) and 4.9 mA (blue) per LED, 24.5 mA
for a white pixel while it is lit (Computed from the resistor codes, see
[Hardware](../reference/hardware.md)). Two rows of 64 pixels are lit at a time:

```text
24.5 mA × 128 pixels = 3.1 A while lit
× 64 % = 2.0 A   factory, all white, step 15
× 45 % = 1.4 A   custom, all white, default power cap
× 66 % = 2.1 A   custom, all white, brightness 255, cap off
```

These are calculated averages for the LEDs only. The current was not measured with either program.
No limit based on picture content was found in the factory firmware. The default cap of the custom
firmware is a choice, not a value calibrated with a meter. It limits all-white to brightness 128,
which is about 67 % of the light of brightness 255, not 50 %: the short slots keep the length of
one shift, so the share of time lit falls more slowly than the setting (45 % against 66 %,
Computed).

## Storage

The factory flash layout keeps 1,961,984 bytes of fonts, then settings, tables and a 120 KB area
for an update image. Programs start at 0x213000. The custom firmware has no fonts, so its library
starts at address 0. This gives 13.5 % more room (16,580,608 / 14,602,240). It also means that the
**first upload overwrites the factory fonts**. Back up the SPI flash before you use the library:
see [Back up your backpack](../how-to/back-up-your-backpack.md).

How much content fits depends on the pictures:

| Content | Factory | Custom | Status |
|---|---|---|---|
| Full picture in one color, stored alone | 7,680 bytes, two 4 KB clusters | 27 bytes, one 4 KB sector | Computed |
| Animation frame with small changes | 7,680 bytes | only the changed pixels, often below 100 bytes | Computed |
| Animation frame where every pixel is new, 24-bit | 7,680 bytes (reduced to 15-bit) | 12,295 bytes | Computed |
| Number of such worst-case frames | about 1,900 | about 1,350 | Computed |

The custom format is smaller for graphics, text and most animations, because it stores runs of one
color and skips unchanged pixels. For film-like content with noise in every pixel it is larger: it
keeps 24 bits per pixel where the factory format keeps 15.

The second difference is safety of changes. The custom firmware writes an item into free space,
reads it back from the flash, compares the CRC-32, and then writes a new catalog into the older of
two copies. Until that moment the old item is valid. The factory firmware erases the program slot
when the upload starts, and an interrupted upload leaves no old picture to return to (Inferred).
The cost of the safe method is space: you can replace an item only if the new version fits next to
the old one.

The factory file system has one advantage: it links 4 KB clusters, so free space can be scattered.
The custom library needs one contiguous block per item. After many deletions the largest block can
be much smaller than the free space; `python3 driver/ledfw.py info` shows both numbers. There is
no automatic clean-up. Details: [Storage](storage.md).

While the custom firmware erases flash for an upload, its main loop waits: the panel keeps its
picture and its refresh, but animations and replies pause. The datasheet gives 0.3 s typical and
1.2 s maximum for a 64 KB block (GD25Q127C Rev 2.3, page 55).

## Wi-Fi and serial link

Every byte passes a serial link between the Wi-Fi module and the MCU. This link and the module set
the limits, not the radio. The factory firmware runs it at 230,400 baud, about 23 kB/s before any
overhead. The custom firmware uses 460,800 baud, about 46 kB/s, of which the module delivers about
22 kB/s without loss and at most about 32 kB/s (Verified). Higher rates do not work: the module
refuses 576,000 and 691,200 baud, and 921,600 gives UART errors.

The receive buffers explain why the factory firmware loses frames when a sender is too fast. A
frame with 1,024 data bytes arrives as about 1,100 bytes of serial text. Two of them fit into the
2,500-byte buffer, three do not, and excess bytes are discarded (From the code). The measurements
agree: two frames in flight were reliable, three were not. The custom firmware uses a 4 KB ring
that DMA fills while the CPU does something else. There the module is the weak point: live pictures
got slower with four or more requests in flight, because the module drops datagrams.

The access point and station mode of the factory firmware makes the cloud possible, and it makes
the module look for a network every 20 s when it cannot connect (From the code). The custom
firmware opens its own network only. In use: the backpack never connects to your home network or
to a server, but it also cannot join them. More: [Wi-Fi link](wifi-link.md).

Security is equally basic in both. Anyone who knows the Wi-Fi password controls the panel, and the
default password is public. Change it.

## Protocol

The factory protocol describes programs, regions, items and effects in nested TLV fields, and the
pictures travel as raw bit planes. It suits an app that builds signs. The custom protocol has 20
commands with fixed fields. A command that fills the panel with red is one datagram of 16 bytes. A
microcontroller can keep it as a constant if the no-reply flag is set. Without that flag, the
firmware takes an identical datagram for a repeated request and does not renew the TTL.

Three differences matter in use:

- **Repetition.** On a lossy radio link the sender cannot know whether the request or the reply
  was lost, so it sends again. The custom firmware recognizes the repeated sequence number of the
  last request and sends the stored reply. Without this, a repeated "delete" would report that the
  item does not exist.
- **Silence.** An override (`fill`, `live`, `play`) can carry a TTL. If no renewal arrives in
  time, the backpack returns to its base item. A controller that loses power or range cannot leave
  a wrong signal on the panel. The factory firmware can play a stored program for a number of
  seconds and then go on with the rotation. Its live window has no time limit: it stays until it is
  replaced or removed, or until the next power cut.
- **Damage.** The 16-bit sum of the factory protocol does not notice swapped bytes; a CRC does
  (Computed property of the two methods). The check is needed because the serial link inside the
  backpack has no checksum of its own.

All commands: [Protocol](../reference/protocol.md).

## Speed in practice

| Task | Factory | Custom | Why | Status |
|---|---|---|---|---|
| Store one picture | about 1.3 s with the factory driver | 0.3-0.4 s for items of 2-4 KB, with one request in flight | faster link, smaller data; a noisy 24-bit picture (12,311 bytes) takes longer | Verified |
| Store 656,688 bytes | not measured; 41 s at the live rate of 16 kB/s, 111 s at the rate of one stored picture (5.9 kB/s) | 30 s at 21.6 kB/s | the factory values are limits calculated from small transfers | Computed / Verified |
| Stream an animation with small changes | 16 × 16 window: about 7-19 updates per second | 8 × 8 box: 28-32 frames/s | less data and a shorter reply time; the two areas differ in size | Computed / Verified |
| Stream full-color video | below 2 frames/s | 4.1-4.4 frames/s with small palettes; about 1.8 with 24-bit noise in every pixel | both are limited by the serial link and the module | Computed / Verified and Computed |
| Show a stored item | 28-88 ms until visible | not measured; a small request with its reply takes 28.9 ms (median) | the custom value is the network time only, so the two do not compare | Verified / Not tested |

Neither program can stream video. For smooth motion store the animation in the backpack.

In the custom firmware about 24 of the 28.9 ms of a small request pass on the radio, inside the
Wi-Fi module, and on the serial link; the MCU needs about 1 ms. The breakdown is in
[Wi-Fi link](wifi-link.md), the conditions of each measurement in
[Measurements](../reference/measurements.md).

## Functions

The factory firmware is a sign controller that works without a computer: it draws text with
built-in fonts, scrolls it, runs a clock, frames it with a border, and follows a daily schedule.
The custom firmware leaves all drawing to the sender. Text, for example, is a picture that your
computer renders, in any font and any language, and stores as a clip. This costs you the clock: an
accurate time display would need a device that sends it.

What the custom firmware adds is control: live content that ends by itself, a brightness per
command, named items, a chosen base item, several playlists, and a full read-back of the library.

## Safety and recovery

The custom firmware cannot damage its own program. It contains no access to the flash controller,
and the build fails if an address of it appears in the image. The cost is that updates need an SWD
programmer. The factory firmware can receive an update over Wi-Fi; the bootloader writes it and
continues after an interruption, but it cannot detect an image that is complete and wrong.

A hanging program restarts after about 2 s instead of 10 s. A fault switches the panel off first,
because a stopped scan would light one row pair continuously.

Button SW1 resets different things. In the factory firmware a press of 3 s at power-on restores
the default of every setting except the device ID and removes all programs (Verified in an
emulator, not tried on the device). In the custom firmware a press of 3 s at any time restores the
default network name and password and leaves the library alone (Verified).

The factory firmware has one protection that the custom firmware lacks: a supply voltage detector
that resets the MCU when the voltage drops. The custom firmware relies on its two-copy storage.

You can return to the factory firmware from a backup. The whole sequence ran in software, with a
firmware simulator and a CPU emulator (Verified), but **nobody has done the full return on a real
backpack** (Not tested on hardware). Read
[Restore the factory firmware](../how-to/restore-the-factory-firmware.md) before you decide.

## Where the factory firmware is better

- Text, clock, date, effects, borders, schedules, screen timers, several regions.
- Phone apps. No computer is needed.
- Picture changes without tearing or partial pictures.
- Updates without opening the backpack.
- Less space for noisy full-color animations (at 15 instead of 24 bits per pixel), and no problem
  with scattered free space.
- A second input on J5 with the same protocol.
- A low-voltage reset.
- It is on the device already. The custom firmware needs a programmer, contact to three pads on
  the controller board, and a backup. It has been tested on one unit.

## Which one to use

| You want to | Use | Reason |
|---|---|---|
| Control the backpack from a phone | Factory | no app exists for the custom firmware |
| Show text or a clock without a computer nearby | Factory | drawn by the backpack |
| Run different content by time of day | Factory | schedules and timers |
| Avoid opening the backpack | Factory | with the [ledpack driver](https://github.com/aureus-magic/led-space-wifi-backpack) if you want a computer |
| Show photos and gradients in the best quality | Custom | 8 planes, gamma, 245 Hz |
| React to signals from your own hardware, for example a brake light | Custom | 16-byte commands, TTL for live content, any source port |
| Manage, read back and verify a library of animations | Custom | list, read, replace, CRC-32 |
| Keep the device away from any cloud service | Custom | it opens an access point only |
| Change or study the firmware | Custom | source, build and simulator are included |

For a signal that matters to your safety, treat either program as an addition to approved lights,
never as a replacement: Wi-Fi delays vary, and packets get lost.

You can also try the custom firmware without a decision: it can run from SRAM and is gone after a
power cycle. See [Get started](../getting-started.md).

## See also

- [Design decisions](design-decisions.md): why the custom firmware is built this way
- [Limitations](limitations.md): what is missing or not tested
- [Factory firmware](../reference/factory-firmware.md) and
  [Custom firmware](../reference/custom-firmware.md): memory maps, peripherals and timings
- [Factory images](https://github.com/aureus-magic/ledpack-factory-firmware): for repair and for
  restoring the original state

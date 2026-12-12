# Factory firmware reference

This page describes the original firmware of the controller board `EX-YW-V01S02`: bootloader
`CL_IAP` V0.3 and application `EXYW-A#GGMJXZ#V08` V2.7.4. It covers the memory maps, the start
sequence, the display method, the Wi-Fi state machine, the storage layout, the fonts, the update
mechanism, and the timings.

Use it to understand what the custom firmware replaces, to repair a unit, or to write your own
firmware for this board. The network protocol of the factory firmware isn't repeated here. It is
documented in the first repository:
[Protocol](https://github.com/aureus-magic/led-space-wifi-backpack/blob/main/docs/reference/protocol.md)
and [Program
format](https://github.com/aureus-magic/led-space-wifi-backpack/blob/main/docs/reference/program-format.md).

**How to read the sources.** Most statements come from a static analysis of the images that were
read from one unit (label: From the code). The labels are explained in
[Measurements](measurements.md#status-labels). "Verified in the emulator" means that the original
machine code ran in a CPU emulator (Unicorn) with a simulated SPI flash. It proves what the code
does, not how the hardware behaves. Addresses without another note are addresses in the application
image.

## Identity

| Property | Value | Status |
|---|---|---|
| Vendor | Shenzhen Yanse Technology Co., Ltd. (深圳市研色科技有限公司, brand BiosLed) | Verified |
| Bootloader strings | `DevName=CL_IAP`, `DevVersion=V0.3` at 0x08000B28 | Verified |
| Application strings | `DevName=EXYW-A#GGMJXZ#V08`, `DevVersion=V2.7.4` at 0x08017FF4 | Verified |
| Application size | 93,636 bytes | Verified |
| SHA-256, 128 KB MCU flash | `106b1b42cdb80f3b5c909ac0f0d730af0fef19fe9845689315ffd5ab22a0f6b0` | Verified |
| SHA-256, application | `e55c08fa20886108cf7332aecc47d882ac8a88c91f34c00bef0af9a120495737` | Verified |
| SHA-256, bootloader code 0x08000000-0x080017FF | `ffc6a2e004f6c75540bf6cc102297c7bf076368f125f13cfbb44d9f1954f1dea` | Verified |

The images are in a separate repository, because they are the property of the vendor:
[ledpack-factory-firmware](https://github.com/aureus-magic/ledpack-factory-firmware).

## Memory maps

### MCU flash (128 KB)

| Address | Size | Content | Status |
|---|---|---|---|
| 0x08000000-0x080017FF | 6 KB | Bootloader. Code and data end at 0x08000B57, the rest is zero | Verified |
| 0x08001800-0x08001FFF | 2 KB | Parameter page. All zero except the word 3 at 0x08001810 | Verified |
| 0x08002000-0x08018DC3 | 93,636 B | Application. Initial stack pointer 0x2000FDB8, reset vector 0x08002AED | Verified |
| 0x08018DC4-0x0801FFFF | 29,244 B | Erased (0xFF) | Verified |

### SRAM (64 KB), application

| Address | Size | Content | Status |
|---|---|---|---|
| 0x200000A4 | 20 B | State of the Wi-Fi driver; the state number is the byte at 0x200000A5 | From the code |
| 0x20000730 | 7,680 B | Picture buffer: working copy | From the code |
| 0x20002530 | 7,680 B | Picture buffer: second working copy | From the code |
| 0x20004330, 0x20006130 | 2 × 7,680 B | Picture buffers: shown in turn (double buffer) | From the code |
| 0x2000D6D8 | 2 × 1,206 B | Transmit buffers | From the code |
| 0x2000E044 | 1,200 B | Receive buffer of the server connection | From the code |
| 0x2000E4F4 | 2,500 B | Receive buffer of the Wi-Fi module | From the code |
| 0x2000F368 | 60 B | Brightness table, 15 words, calculated at start | Verified (read from the running chip) |
| up to 0x2000FDB7 | | Stack, growing down | From the code |

### SPI flash (16 MB)

| Address | Content | Status |
|---|---|---|
| 0x000000-0x003B7B | Table GB2312 to Unicode | Verified |
| 0x004000-0x008FFF | ASCII fonts in three sizes | Verified |
| 0x009000-0x1DEE69 | GB2312 fonts in three sizes | Verified |
| 0x1DF000-0x1E1FFF | Settings, main copy (3 sectors of 4 KB) | Verified |
| 0x1E2000-0x1E4FFF | Settings, backup copy | Verified |
| 0x1E5000-0x1EBFFF | Display tables: scan map at 0x1E6000 (32 bytes), gamma tables at 0x1E8000 (768 bytes), and the buffers for uploading them | Verified (tables), From the code (rest) |
| 0x1EC000-0x209FFF | Firmware update image, at most 120 KB | From the code |
| 0x20A000-0x212FFF | 9 sectors, erased together with the programs. Probably the daily play schedule: 18,000 entries of 2 bytes need this size | From the code; use Inferred |
| 0x213000 onwards | Program file system: 23 directory sectors, then data in chains of 4 KB sectors | From the code |

All positions after the fonts are relative to the end of the font area. A header `YSZK01` at address
0 would describe another set of fonts and move everything behind it. The tested unit has no such
header, so the built-in default layout applies, which is the one in this table.

## Start sequence

```mermaid
flowchart TD
    A["Power on or reset"] --> B["Bootloader CL_IAP<br/>see Boot and safety"]
    B --> C["Vector table, watchdog 10 s,<br/>1 ms tick"]
    C --> D["Wait for the 32 kHz crystal:<br/>2000 ms time-out"]
    D --> E["SPI flash: read the JEDEC ID<br/>about 10,000 times"]
    E --> F{"SW1 held<br/>for 3 s?"}
    F -->|yes| G["Reset settings and programs<br/>after the release"]
    F -->|no| H["Load fonts, settings, programs"]
    G --> H
    H --> I["Start J5 and the Wi-Fi module"]
    I --> J["Start the panel"]
    J --> K["Main loop"]
```

| Step | Detail | Status |
|---|---|---|
| Crystal time-out | The code (0x0800FF40) starts the LXTAL oscillator and waits at most 2000 ms. This board has no such crystal, so the full time passes at every start | From the code; the missing crystal is Verified |
| Clock | Without the crystal, the 1 ms tick of TIMER1 counts the time. It starts at 2000-01-01 00:00 after every power-on and runs 1004 ppm slow | Verified |
| SPI flash check | If the JEDEC ID changes between the reads or the capacity is unknown, the MCU resets | From the code |
| SW1 check | Sampled with 40 ms debouncing. It adds about 0.1 s when the button isn't pressed | From the code |
| Supply voltage | A voltage drop below the LVD threshold resets the MCU at once | From the code |

In a camera test the picture appeared about 0.6 s after the device clock had started (Verified; the
clock reports whole seconds, so the value is uncertain by about 0.5 s). The clock starts with
the main loop, after the crystal time-out of 2 s and the rest of the initialization, and the
bootloader needs about 0.1 s. Together this puts the first picture at least about 2.7 s after
power-on (Computed). The time from switching the power on wasn't measured.

### Button SW1

| Action | Effect | Status |
|---|---|---|
| Held for 3 s or longer at power-on, then released | Writes default values to all settings except the device ID, including the Wi-Fi password `12345678`. Rebuilds the scan map and the gamma tables. Erases the program directory and the 9 sectors before it | Verified in the emulator (the 9 sectors: From the code); Not tested on hardware |
| Pressed for 3 to 10 s during operation, then released | Opens information pages, then test pictures; later presses go to the next one | From the code |

The program data themselves stay in the flash after the reset, but nothing points to them any more.
The device ID is replaced by the default `TLVDEFIDV5` only when neither copy of it can be read.

## Display

The CPU creates the picture itself, without DMA. The method is binary code modulation (BCM): each
bit of a color value is shown for a time that is proportional to its weight.

| Property | Value | Status |
|---|---|---|
| Color depth | 5 bits per channel, 32 levels | Verified |
| Timer | TIMER0 at 1 MHz, reload value 62: one interrupt every 63 µs | Verified (register) |
| Slot | One interrupt = one row address with one bit plane | From the code |
| Frame | 6 slots × 32 row addresses = 192 slots = 12.1 ms | Computed |
| Refresh rate | 1 / 12.1 ms = about 83 Hz | Computed |
| Order of the bit planes | 4, 0, 1, 4, 2, 3 (table at 0x08018945) | Verified (in the image) |
| Weights of planes 0 to 4 | 40, 80, 160, 320, 320 (table at 0x0801894E) | Verified (in the image) |
| End of the lit time | SysTick interrupt, highest priority | From the code |
| Brightness | 15 steps | Verified |

### What happens in one slot

The interrupt handler is at 0x08003E38, the shift routine at 0x0800216C.

1. The CPU shifts 64 columns into the panel while the previous row is still lit. For each column it
   reads six bits through the bit-band alias of the SRAM, writes them with one `GPIOC_BOP` access,
   and makes the clock pulse with two accesses to GPIOB.
2. It switches OE off, sets LAT high, writes the row address, and sets LAT low.
3. It loads SysTick with the lit time of this bit plane, starts it, and switches OE on.
4. The SysTick interrupt (0x08003DC8) switches OE off again.

### Weights, brightness, and duty

Plane 4 is shown twice per frame, so the effective weights are 40 : 80 : 160 : 320 : 640 = 1 : 2 : 4
: 8 : 16. The lit time of a slot is:

```text
on-time [ticks of 9.26 ns] = factor[brightness] x weight / 1000
factor[k] = 1000 x 20.925^((k - 1) / 14),  k = 1..15   ->  1000, 1242, 1544, ... 16839, 20925
```

| Plane | Weight | On-time at brightness 1 | On-time at brightness 15 |
|---|---|---|---|
| 0 | 40 | 0.37 µs | 7.75 µs |
| 1 | 80 | 0.74 µs | 15.5 µs |
| 2 | 160 | 1.48 µs | 31.0 µs |
| 3 | 320 | 2.96 µs | 62.0 µs |
| 4 (shown twice) | 320 | 2 × 2.96 µs | 2 × 62.0 µs |
| Sum per row | | 11.5 µs of 378 µs = 3 % | 240 µs of 378 µs = 64 % |

These times are Computed from the tables. The running chip confirms the method: the SysTick reload
register read 0x345 = 837 ticks, the value for plane 0 at brightness 15 (Verified).

The longest lit time (62 µs) nearly fills the slot (63 µs), and the refresh rate is the same at
every brightness. The firmware derives the slot length at start: the first interrupt measures the
shift of one row and adds 40 µs. From the result of 62 µs, the shift of 64 columns takes about 22
µs, which is a CLK of about 3 MHz (Computed).

### Buffers and tables

- A frame buffer has 5 planes × 3 channels × 64 rows × 8 bytes = 7,680 bytes.
- Two buffers are shown in turn. The change happens only at the end of a frame, so a picture never
  shows parts of two versions (From the code).
- The scan map in the SPI flash describes how the rows of a panel module are wired: 16 entries of
  2 bytes, a column offset and a row offset (From the code). With the configuration of this panel,
  every offset is 0, so the map changes nothing (Computed from the code).
- The three gamma tables in the SPI flash hold 256 bytes each, calculated as x^2.2 at the first
  start (Verified in the emulator). Pictures that arrive as ready bit planes aren't corrected: the
  measured response to them is linear. The sender applies gamma itself.

## Wi-Fi module and serial link

The MCU controls the module with AT commands over USART1. The state machine is at 0x080170B0, and
the parser of the replies is at 0x08017284. Both run in the main loop.

```mermaid
stateDiagram-v2
    [*] --> Reset
    Reset --> Boot: 500 ms with PA8 low
    Boot --> Baud: 3000 ms
    Baud --> Mode: 1200 ms, then 230400 baud
    Mode --> AccessPoint: OK
    AccessPoint --> Info: OK
    Info --> Socket: OK
    Socket --> Server: ID, if enabled
    Socket --> Standalone: ID, if disabled
    Mode --> Reset: no OK in 8 s
    AccessPoint --> Reset: no OK in 8 s
    Info --> Reset: no OK in 8 s
    Socket --> Reset: no ID in 3 s
    Standalone --> Server: every 20 s if enabled
    Server --> Standalone: failed
    Server --> Reset: heartbeat lost
```

| State numbers | Action | Condition to go on |
|---|---|---|
| 0, 1 | USART1 at 115200 baud, PA8 low (module in reset) | 500 ms, then PA8 high |
| 2 | Wait, then send `AT+UARTBAUD=230400,8,1,0,0,0` | 3000 ms after the release. The ready message of the module isn't used |
| 3 | Wait, then set USART1 to 230400 baud | 1200 ms. The answer isn't checked |
| 4, 5 | `AT+WLMODE=3`: station and access point | `OK` within 8 s |
| 6, 7 | `AT+WLAPPARAM=YS<10-character device ID>,AES,<password>`. `AES` is taken to be WPA2-PSK (Inferred) | `OK` within 8 s |
| 8, 9 | `AT+WLGETINFO`; only the `OK` is used | `OK` within 8 s |
| 10, 11 | `AT+NWKCUDP=9090`: open the UDP port | A line with `ID` within 3 s |
| 12 to 17 | If the server connection is enabled: join the saved Wi-Fi network as a station, then connect to the server of the manufacturer (TCP port 9091) | Each step has its own time-out of 6 s or 20 s |
| 18 | Connected: ask for the signal strength every 10 s and check the heartbeat | A lost heartbeat starts again at state 0 |
| 19 | Standalone: access point and UDP work | After 20 s, back to state 12 if the server connection is enabled |

All of this is From the code. Three points were also seen on the device: the baud rate register of
USART1 holds 230400 baud, a snapshot of the SRAM showed state 19 with the server connection enabled,
and the access point with UDP port 9090 is the one that the phone app uses (Verified).

Consequences:

- The fixed waits alone add up to 500 + 3000 + 1200 ms = 4.7 s before the first configuration
  command (Computed).
- Any time-out in states 5 to 11 resets the module, and the network disappears for at least these
  4.7 s.
- The station name and password are saved in the settings. If nobody has set them, the module still
  tries a built-in default network.

### Receiving and sending

| Direction | Method | Status |
|---|---|---|
| Module to MCU | One interrupt per byte into a linear buffer of 2,500 bytes. If it is full, further bytes are lost | From the code |
| Parser | Looks for a line end, then for one of the words `RSP`, `OK`, `RSSI`, `ERROR`, `ID`, `DISCONNECT` | From the code |
| Network data | `RSP:<id>,UDP,<ip>,<port>,<len>,<data>`. The length field decides, so the data can contain any byte | From the code |
| Reply | `AT+NWKUDPSEND=<id>,<ip>,<port>,<len>,<data>` to the sender of the request, sent by interrupt | From the code |
| J5 | The same protocol on USART2, 115200 baud by default. 20 ms of silence end a frame | From the code; baud rate Verified |

## Storage

### Settings

Settings are 14 blocks in records of 64 bytes:

| Offset | Size | Content |
|---|---|---|
| 0 | 2 | CRC-16 of the data (reflected polynomial 0xA001, start value 0xFFFF), little-endian |
| 2 | 2 | Sum of the data bytes modulo 65536, little-endian |
| 4 | 60 | Data |

The record format was checked against settings that the factory code wrote in the emulator
(Verified).

| Block | Records | Content (From the code) |
|---|---|---|
| 0 | 1 | Two marks 0x19051809, then the 10-character device ID |
| 1 | 1 | Panel configuration: size, scan type, color depth |
| 2, 3, 4 | 2, 1, 2 | Not analyzed |
| 5 | 4 | Wi-Fi: password of the access point, name and password of the station network |
| 6 | 2 | Server: enabled or not, address, port, heartbeat time |
| 7 | 1 | Network: UDP port 9090 |
| 8 | 1 | Various |
| 9 | 1 | Baud rate of J5 |
| 10, 11 | 1, 1 | Block 11 holds the mark 0x18121509 |
| 12, 13 | 64, 64 | One sector each; not analyzed |

- A write goes to the backup copy first, is checked, and then goes to the main copy. A write that
  can't be verified resets the MCU.
- At start, the code compares the two copies. If one copy is damaged, the other one replaces it.
- A record is read up to 10,000 times until its checksums match.

**The settings contain the Wi-Fi password and the device ID in clear text.** Treat a dump of the
whole SPI flash as private.

### Fonts

| Address | Font | Bytes per glyph | Glyphs and index |
|---|---|---|---|
| 0x004000 | ASCII 8 × 16 | 16 | 160, index = character code |
| 0x004A00 | ASCII 12 × 24 | 48 | 160, index = character code |
| 0x006800 | ASCII 16 × 32 | 64 | 160, index = character code |
| 0x009000 | GB2312 16 × 16 | 32 | 87 rows of 94 |
| 0x04B000 | GB2312 24 × 24 | 72 | 87 rows of 94 |
| 0x0DB000 | GB2312 32 × 32 | 128 | 87 rows of 94; row 87 ends at 0x1DA8FF |

- GB2312 index = (high byte − 0xA1) × 94 + (low byte − 0xA1).
- A glyph has 1 bit per pixel. Rows run from top to bottom, and the most significant bit is on the
  left. Verified by drawing glyphs from the image.
- More glyph-like data follow the last indexed glyph of the 16 × 16 font and of the 32 × 32 font.
  Their purpose isn't known.

Example: the 16 × 16 glyph of 啊 (bytes B0 A1) is at 0x009000 + ((0xB0 − 0xA1) × 94 + 0) × 32 =
0x014040.

The table at address 0 translates GB2312 to Unicode. It holds 7,614 big-endian 16-bit values for the
rows A1 to A9 and B0 to F7; the empty rows AA to AF are left out. 7,436 of the 7,445 GB2312
characters match the `gb2312` codec of Python. The other 9 are punctuation marks with known
alternative mappings (Verified).

### Behavior with an empty settings area

The original functions were run in the emulator with an SPI flash that holds only the area
0x000000-0x1DEFFF. The rest was blank, random, or zero. The result was the same in all three cases:

| Start | Result |
|---|---|
| First | Writes default settings, the scan map, the gamma tables, and an empty program directory: 111,105 reads (5.63 MB), 520 page programs, 37 erased sectors |
| Second | Changes nothing |

The fonts stay untouched, and the scan map and gamma tables are identical to those of the tested
unit. The device then has the ID `TLVDEFIDV5`, the network `YSTLVDEFIDV5`, and the password
`12345678`. The first start takes several seconds (estimate). Status: Verified in the emulator, Not
tested on hardware.

The fonts are therefore the only part of the SPI flash that the factory firmware can't create again.

## Firmware update mechanism

The application receives the image, and the bootloader installs it. This is From the code; no update
was run.

1. The application writes the image to the SPI flash at 0x1EC000. It refuses more than 120 KB.
2. It erases the parameter page and writes the order for the bootloader, with the magic word last.
3. It resets the MCU, and the bootloader copies the image.

| Address | Content of the parameter page |
|---|---|
| 0x08001800 | 0x5A3CA5C3 = an update is waiting |
| 0x08001804 | Address of the image in the SPI flash |
| 0x08001808 | Size in bytes |
| 0x0800180C | Sum of all bytes of the image modulo 65536 (low 16 bits) |
| 0x08001810 | 3 on the tested unit. The application keeps it; its meaning isn't known |
| 0x08001814 | Length of a copy of settings that the new application reads at its first start |
| 0x08001818 | The copy itself, at most 1,000 bytes |

The checksum is a 16-bit sum, not a signature. What the bootloader does with the order, and what
happens if something goes wrong, is described in [Boot and
safety](../explanation/boot-and-safety.md#factory-update-path).

## Timings

| Event | Time | Status |
|---|---|---|
| Refresh | 12.1 ms per frame, about 83 Hz | Computed from registers |
| First picture after the start of the device clock | about 0.6 s | Verified |
| Switching to a stored program | 28-88 ms | Verified |
| Throughput of live pictures, two frames in flight | about 16 kB/s | Verified |
| Store one full picture (7,680 bytes) as a program | about 1.3 s, which is about 6 kB/s | Verified; rate Computed |
| Live full picture, 5 bits | 0.52-0.63 s | Verified |
| Live full picture, 1 bit | 0.11-0.22 s | Verified |
| Acknowledgement of one protocol frame | about 55 ms + 59 µs per byte | Verified (fit) |
| Watchdog | about 10 s (prescaler 256, reload 1562) | Verified (register) |

With an empty program memory, the screen shows the built-in text "Amusing LED" in red and turquoise
(Verified).

## See also

- [Factory and custom firmware compared](../explanation/factory-vs-custom.md)
- [Custom firmware](custom-firmware.md): the same topics for the firmware in this repository
- [Restore the factory firmware](../how-to/restore-the-factory-firmware.md)
- [Boot and safety](../explanation/boot-and-safety.md)

# Design decisions

This page lists the decisions that shape the custom firmware. Each record gives the decision, the
reason, the evidence, the alternatives, and the cost. Use it before you change the code: many
choices that look arbitrary are tied to one limit of the hardware.

The labels in parentheses are defined in
[Measurements](../reference/measurements.md#status-labels). A *tick* is one period of the 108 MHz
core clock, 9.26 ns. Registers and timing details are in [Display engine](display-engine.md),
[Wi-Fi link](wifi-link.md), and [Storage](storage.md).

## How the decisions depend on each other

Two limits cause most of the others: 64 KB of SRAM, and one DMA controller that serves both the
panel and the Wi-Fi module.

```mermaid
flowchart TD
  RAM["64 KB SRAM"] --> W["16-bit port words, 32 KB"]
  W --> B["One buffer, tearing possible"]
  W --> D["DMA moves the pixels"]
  D --> S["Shared DMA controller"]
  U["Wi-Fi bytes arrive by DMA"] --> S
  S --> C["6 MHz pixel clock"]
  C --> R["245 Hz refresh"]
  P["Drivers without PWM"] --> M["8 bit planes"]
  M --> W
  M --> R
```

## Overview

| No. | Decision | Main cost |
|---|---|---|
| [1](#1-replace-the-application-and-keep-the-bootloader) | Replace the application and keep the bootloader | no recovery over Wi-Fi |
| [2](#2-never-write-to-the-mcu-flash) | Never write to the MCU flash | updates need a programmer |
| [3](#3-direct-register-access-one-loop-two-interrupts) | Direct register access, one loop, two interrupts | long flash operations block the loop |
| [4](#4-one-source-for-sram-and-flash-images) | One source for SRAM and flash images | SRAM limits the code size |
| [5](#5-portable-core-with-a-simulator) | Portable core with a simulator | hardware parts stay untested by it |
| [6](#6-eight-bit-planes) | Eight bit planes | 32 KB of SRAM |
| [7](#7-pixel-data-moved-by-dma) | Pixel data moved by DMA | three timers and a DMA channel |
| [8](#8-complete-port-words-with-address-bit-e-inside) | Complete port words with address bit E inside | port C belongs to the panel |
| [9](#9-one-picture-buffer) | One picture buffer | tearing |
| [10](#10-a-pixel-clock-of-6-mhz) | A pixel clock of 6 MHz | 28 % less refresh |
| [11](#11-shift-the-next-slot-while-the-current-one-is-lit) | Shift the next slot while the current one is lit | a time-critical interrupt |
| [12](#12-gamma-in-the-backpack) | Gamma in the backpack | 70 of 256 levels merge |
| [13](#13-a-power-cap-based-on-the-picture) | A power cap based on the picture | white is darker |
| [14](#14-access-point-only) | Access point only | no home network |
| [15](#15-udp-with-one-reply-per-request) | UDP with one reply per request | each request waits for the module |
| [16](#16-a-separate-protocol) | A separate protocol | phone apps stop working |
| [17](#17-460800-baud) | 460,800 baud | a fallback is needed |
| [18](#18-receive-by-dma-ring-and-send-by-interrupt) | Receive by DMA ring and send by interrupt | causes decision 10 |
| [19](#19-wait-for-events-and-watch-the-module) | Wait for events and watch the module | restart takes seconds |
| [20](#20-overrides-with-a-time-to-live) | Overrides with a time to live | senders must repeat |
| [21](#21-pictures-as-runs-skips-and-literals) | Pictures as runs, skips, and literals | noise does not shrink |
| [22](#22-contiguous-items-and-a-catalog-in-two-copies) | Contiguous items and a catalog in two copies | fragmentation |
| [23](#23-erase-late-and-use-the-whole-flash) | Erase late and use the whole flash | the factory fonts are overwritten |
| [24](#24-spi-flash-at-135-mhz) | SPI flash at 13.5 MHz | half of the allowed speed |
| [25](#25-short-watchdog-and-dark-panel-on-a-fault) | Short watchdog and dark panel on a fault | no error report over Wi-Fi |
| [26](#26-sw1-resets-the-network-only) | SW1 resets the network only | physical access gives control |

## Structure

### 1. Replace the application and keep the bootloader

- **Decision.** The firmware is a new program at 0x08002000. The factory bootloader at 0x08000000
  and its parameter page stay as they are.
- **Reason.** The bootloader needs only a stack pointer and a start address from the application.
  Two conditions remain: the image must fit into the 120 KB behind the parameter page, and it must
  feed the watchdog that the bootloader has started. Nothing in the bootloader stands in the way of
  the custom firmware, so there is no reason to risk a write to it.
- **Evidence.** The jump has no check (From the code). The firmware starts through the bootloader
  after a power cut (Verified).
- **Alternatives.** *Patch the factory program:* the 5-bit buffers, the CPU shift, and the file
  system are its core, so a patch would replace most of it, and vendor code cannot be published
  under an open license. *Replace the bootloader:* saves about 0.1 s at the start, but an error
  there leaves only SWD, and the gain is small.
- **Cost.** The bootloader restarts the MCU forever if the SPI flash chip fails, and it accepts a
  bad image. The firmware inherits both. See [Boot and safety](boot-and-safety.md).

### 2. Never write to the MCU flash

- **Decision.** The firmware has no code that addresses the flash controller (FMC) or the option
  bytes.
- **Reason.** Without such code, no command and no error in the storage code can overwrite the
  program or the bootloader. Pictures and settings live in the SPI flash and do not need it.
- **Evidence.** `build.sh` searches every image for addresses of the FMC and the option bytes and
  stops if it finds one (Verified: all four images pass).
- **Alternatives.** *Update over Wi-Fi with the bootloader:* the mechanism exists. It needs an
  image in the SPI flash, a 16-bit sum, and an erased and rewritten parameter page. The bootloader
  then installs any image with a matching sum, also one that does not start, and only SWD repairs
  that. Not implemented. 128 KB at 0xFD0000 are reserved for it.
- **Cost.** Every update needs a programmer and access to the controller board.

### 3. Direct register access, one loop, two interrupts

- **Decision.** No vendor library, no operating system, no heap. One main loop polls Wi-Fi,
  player, statistics, and button. TIMER5 (panel, highest priority) and USART1 (transmit) are the
  only interrupts.
- **Reason.** The panel interrupt must start with a short and constant delay. With two interrupts
  and no scheduler, the reasons for a delay can be listed completely. The small code also leaves
  room to run from SRAM (decision 4).
- **Evidence.** 17,524 bytes of flash, 45,908 bytes of static SRAM (Verified: build output). No late
  slot in the installed firmware, with and without Wi-Fi traffic (Verified).
- **Alternatives.** *An RTOS:* tasks would allow uploads and animations at the same time, but each
  task needs its own stack, and about 17 KB of SRAM are free after the static data and the stack.
  *Vendor library:* more code to review for the few registers in use.
- **Cost.** A flash erase blocks the main loop, for up to 1.2 s with a 64 KB block (Datasheet:
  GD25Q127C Rev 2.3, page 55). The panel stays lit, but animations and replies wait.

### 4. One source for SRAM and flash images

- **Decision.** The same source is linked for 0x08002000 and for SRAM at 0x20000000. The start
  code assumes nothing about the state of the hardware.
- **Reason.** An image in SRAM can be tried without writing any flash. A power cycle brings back
  the installed program.
- **Evidence.** `fw_ram.bin` and `fw_flash.bin` differ in the linker file only. `fw_test.bin` also
  blocks SPI flash writes and takes over the running factory network (From the code).
- **Alternatives.** *Test builds in flash only:* each test would write the flash, and an image
  that does not start would need SWD to replace it anyway.
- **Cost.** Code, data, 32 KB of bit planes, and the stack must fit into 64 KB. The SRAM images
  reserve 63,488 bytes plus a 2 KB stack, and less than 1 KB of that is unused (From the code).
  A feature that needs a large buffer could exist in the flash image only.

### 5. Portable core with a simulator

- **Decision.** Storage, player, and protocol (`store.c`, `play.c`, `proto.c`) reach the hardware
  through a few functions in `fw.h`. `sim.c` provides the same functions on a computer.
- **Reason.** Errors in storage code show up after rare events: a lost packet, a repeated request,
  a damaged catalog. A computer can create these events on purpose and repeat them.
- **Evidence.** `python3 tests/test_sim.py` sends most of its traffic through a proxy that drops
  12 % and repeats 5 % of the datagrams, interrupts an upload, and damages the newest catalog copy.
  It passes (Verified). The simulated flash stops the test if the code breaks a rule of NOR flash,
  such as setting a bit to 1 without an erase.
- **Alternatives.** *Tests on the device only:* slow, wear the flash, and cannot damage a chosen
  byte of the catalog.
- **Cost.** Display timing, the serial link, and the module are not simulated. They need
  hardware tests. The simulator does not cut the power in the middle of a write either.

## Display

### 6. Eight bit planes

- **Decision.** Each color channel has 8 bit planes.
- **Reason.** The column drivers only switch on and off, so every shade costs a plane. Picture
  files have 8 bits per channel, and gamma correction needs more levels in the dark range than 5
  bits offer.
- **Evidence.** The factory firmware shows 32 levels (Verified). With 8 planes and gamma, 186
  levels remain (Computed).
- **Alternatives.** *Ten planes:* 40 KB of buffer. For the same refresh rate the shortest pulse
  must be a quarter as long, 111 ns instead of 444 ns at full brightness and 56 ns at brightness
  128, where blue is only faint (clear from about 85 ns, Verified by eye). *Five planes with a
  double buffer:* 40 KB, which fits into the flash image, but with the same 32 levels as the
  factory firmware.
- **Cost.** Half of the SRAM, and dark gradients still show steps: inputs 0 to 12 are black.

### 7. Pixel data moved by DMA

- **Decision.** A timer makes the pixel clock and a DMA channel writes one word per column. The
  CPU only starts each shift.
- **Reason.** 8 planes at 245 Hz need 256 × 64 × 245 = 4.0 million columns per second. The CPU
  also has to read Wi-Fi data and decode pictures.
- **Evidence.** A shift by the CPU reached 2.7 to 3.7 MHz and 132 to 172 Hz at 8 bits (Verified
  with a test program). The DMA method gives 245 Hz at 6 MHz (Verified).
- **Alternatives.** *CPU shift:* lower refresh rate, and 76 to 81 % of the CPU time goes into the
  shifts (Computed: 1,859 ticks × 256 slots × 172 Hz, and 2,597 × 256 × 132 Hz).
- **Cost.** The DMA answers with a delay that is longer than one fast clock period. The firmware
  corrects it with one extra clock edge and an adjustable request time. It also competes with the
  Wi-Fi data (decision 10).

### 8. Complete port words with address bit E inside

- **Decision.** Each column is a 16-bit value for the whole output register of port C
  (`GPIOC_OCTL`). It holds six data bits and the row address bit E.
- **Reason.** Size. 32 rows × 8 planes × 64 columns × 2 bytes = 32,768 bytes.
- **Evidence.** PC0 to PC3 and PC6 to PC8 belong to the panel, and PC4, PC5, and PC9 to PC11 have
  no function on this board (Verified with the register values and by eye).
- **Alternatives.** *Set/reset words (`GPIOC_BOP`):* change selected pins only, so E could stay
  out of the data, but they need 4 bytes per column: 65,536 bytes, the whole SRAM.
- **Cost.** 10 of 16 bits carry no picture data. While plane 0 of a new row is shifted, the words
  must still hold E of the row before. Every function that writes pixels must keep this bit.

### 9. One picture buffer

- **Decision.** The decoder writes into the buffer that the panel shows.
- **Reason.** A second buffer of 32 KB plus the first is 64 KB, the whole SRAM.
- **Evidence.** The linker file reserves 32 KB for the planes; about 17 KB are free in the flash
  image (From the code).
- **Alternatives.** *An RGB copy of 12 KB* that is converted in one pass: it fits into the flash
  image and would hide the arrival of single datagrams, but not the conversion itself. The
  protocol would also need an end-of-picture mark. Not implemented. *Two buffers with 5 or 6
  planes:* 40 or 48 KB, which fits into the flash image only, with 32 or 64 levels instead of 256.
  Clips and live pictures contain only changes, so both buffers would have to be kept up to date.
- **Cost.** Tearing, and live pictures of several datagrams appear in steps. The factory firmware
  is better here.

### 10. A pixel clock of 6 MHz

- **Decision.** One clock period is 18 ticks (6 MHz), although the DMA can run the panel at 13.5
  MHz.
- **Reason.** Each received Wi-Fi byte is also a DMA transfer and can delay a pixel word by about
  8 ticks. At 6 MHz the accepted time window is long enough for the delayed word. At 13.5 MHz it
  is not, and wrong pixels flash for one slot.
- **Evidence.** Words outside the window under a Wi-Fi flood: 4.94 % at period 8, 0.018 % at 12,
  0.0005 % at 14, none at 16, 18, and 20 (Verified). At period 18, in two recordings with phases
  that give the same landing, all words landed at 6 to 19 ticks in a window of 4 to 20. That leaves
  2 ticks at the early end and 1 at the late end, where the limit is an estimate. At period 16, and
  at 20 with phase 13, the earliest words were on the limit. The automatic phase at 20 is now 15,
  which moves them 2 ticks away from it (Computed).
- **Alternatives.** *Period 8:* 339 Hz, but flashes under traffic. *Stop the receive DMA during a
  shift:* 43 UART errors in one start of the module, because a byte that arrives in the pause
  raises no new request. *Display on the second DMA controller:* it cannot keep up at period 8,
  and at best gains about 3 % refresh. *Clock written by the DMA after the data:* two transfers
  per column need a period of 16 or more, with more complexity.
- **Cost.** 245 instead of 339 Hz at brightness 128, which is 28 % less. The panel is still
  refreshed three times as often as by the factory firmware. If you never send data while the
  panel is lit, you can set a shorter period with `python3 driver/ledfw.py disp --period 8`.

### 11. Shift the next slot while the current one is lit

- **Decision.** The drivers hold the visible data in a latch, so the firmware shifts the next
  plane behind it. The same interrupt ends short light pulses by waiting; a timer ends long ones.
- **Reason.** A slot then lasts as long as its light or its shift, whichever is longer. Only the
  pulses below 160 ticks (1.5 µs) are timed before the shift, because starting the shift takes about
  that long. Pulses timed by hardware alone would need a timer channel on the OE pin; OE is on PB7,
  and its timer (TIMER3) already makes the clock.
- **Evidence.** Overlap in the slots of medium length raises the refresh rate from 319 to 339 Hz
  at period 8 (Verified).
- **Alternatives.** *Shift first, then light:* simple, but the light is off during each shift.
  *Equal slots of 63 µs, as in the factory firmware:* 256 slots would take 16.1 ms, only 62 Hz
  (Computed).
- **Cost.** The interrupt waits actively for about 11 % of the CPU time at the default settings
  (Computed). Its timing depends on estimates of a few ticks in the code.

### 12. Gamma in the backpack

- **Decision.** Senders transmit normal RGB values. The firmware converts them through a 256-byte
  table close to gamma 2.2.
- **Reason.** A small controller can send a color without tables, all senders look the same, and
  no precision is lost on the way.
- **Evidence.** The integer formula `(v*v*(1020+v)+162562)/325125` stays within 2 levels of the
  rounded curve (Computed).
- **Alternatives.** *Sender applies gamma, as with the factory firmware:* every program must know
  the curve. *Floating-point calculation:* more code for a difference of 2 levels.
- **Cost.** 256 inputs become 186 levels. To send exact levels, switch gamma off with
  `python3 driver/ledfw.py disp --gamma 0`.

### 13. A power cap based on the picture

- **Decision.** The firmware sums the light levels of the picture. If the sum is too high, it
  lowers the brightness. Default: all-white is limited to brightness 128 of 255.
- **Reason.** The current depends on the content. A fixed low brightness would also dim a red
  brake signal, which lights only one of three color channels.
- **Evidence.** White at 255 is reduced to 128; red at 255 stays at 255 (Verified). From the
  resistor values, all-white is about 1.4 A with the cap and 2.1 A without it (Computed, not
  measured). That is 67 % and not 50 %, because short slots keep the length of one shift: the LEDs
  are lit 44.6 % of the time at brightness 128 and 66.1 % at 255 (Computed).
- **Alternatives.** *No limit:* a weak power bank could switch off (Inferred). *Measure the
  current:* the board has no known sensor.
- **Cost.** White pictures are about 30 % darker than the factory maximum. The limit is a choice,
  not a calibrated value. It is checked every 40 ms, so a single bright frame can pass.

## Wi-Fi and protocol

### 14. Access point only

- **Decision.** The module runs as an access point (`AT+WLMODE=2`). It never joins another
  network.
- **Reason.** The backpack moves with its owner. Its controller must reach it at the same address
  anywhere. Fewer modes also mean fewer states in which it cannot be reached.
- **Evidence.** The module stores station data of its own: after a reset without further commands
  it started as a station (Verified). `AT+WLMODE=2` ends that at every start of the custom firmware
  (From the code).
- **Alternatives.** *Mode 3, as in the factory firmware:* adds a home network and a cloud
  connection. The search for a missing network could disturb the access point (Inferred).
- **Cost.** A computer on the backpack's network has no internet through it. Home automation needs
  a device that joins the backpack.

### 15. UDP with one reply per request

- **Decision.** One datagram is one request and gets one reply. The sender repeats a request if no
  reply arrives. The firmware remembers the last request and its reply.
- **Reason.** The module drops datagrams without a message, so only a reply shows that a request
  arrived, and waiting for it keeps the sender from being too fast. Sender, sequence number, and
  command identify a repeated request. It is answered from memory and not carried out again.
- **Evidence.** The simulator test passes with dropped and repeated datagrams (Verified). Two
  requests in flight raised the upload from 15.3-16.2 to 21.4-21.6 kB/s (Verified).
- **Alternatives.** *TCP:* the module offers it only as a socket through the same AT commands; a
  lost packet would hold back newer ones, which is wrong for a live signal. *Web server:* HTTP
  parsing in the MCU for no gain in speed. *A reply only for the last datagram of a picture:* 5 to
  15 % faster by estimate, but the module drops datagrams at that rate, and one loss costs the
  whole picture.
- **Cost.** A median of 28.9 ms per request, most of it inside the module. Only the last request
  is remembered, so two senders at the same time weaken the protection. Upload blocks carry their
  offset and do not depend on it.

### 16. A separate protocol

- **Decision.** The commands are new. They are not compatible with the LED Space app.
- **Reason.** The factory protocol sends bit planes without compression, 7,680 bytes for each full
  5-bit picture, and has no commands to read content back. Compatibility would also require its
  fonts, effects, and regions.
- **Evidence.** The same picture as runs can be far smaller: 27 bytes for a panel in one color
  (Computed).
- **Alternatives.** *Extend the factory protocol:* the app would still expect all the old
  functions.
- **Cost.** No phone app. You need `ledfw.py` or your own sender. CRC-16 replaces the simple sum,
  because the serial link inside the backpack has no check of its own.

### 17. 460,800 baud

- **Decision.** The serial link runs at 460,800 baud. After 3 failed starts the firmware uses
  230,400, after 6 the module's own 115,200.
- **Reason.** It is the highest of the tested rates that works.
- **Evidence.** 230,400: about 18.8 kB/s without loss, limited by the UART. 460,800: about 22 kB/s
  without loss, limited by the module. 576,000 and 691,200 are refused; 921,600 gives UART errors
  (Verified).
- **Alternatives.** *230,400, as in the factory firmware:* about 15 % less data without loss and
  half the peak rate on the wire. *Store the rate in the module:* both firmwares expect the module
  at 115,200 baud after a reset, so a stored rate could lock both out (Inferred). The command form
  in use is not stored (Verified).
- **Cost.** The rate must be set at each start, at 115,200 baud.

### 18. Receive by DMA ring and send by interrupt

- **Decision.** DMA writes received bytes into a 4 KB ring. Replies leave through a 2 KB ring and
  an interrupt per byte.
- **Reason.** At 460,800 baud a byte arrives every 21.7 µs. The ring holds 89 ms of data at full
  rate (Computed), so the main loop can do other work. Replies are short, and a transmit DMA would
  add a second source of delay for the panel.
- **Evidence.** No UART errors and no lost ring data in the transfer tests (Verified).
- **Alternatives.** *Receive by interrupt, as in the factory firmware:* up to 46,000 interrupts per
  second, which would wait behind the panel interrupt and could lose bytes (Inferred). *Transmit by
  DMA:* possible on DMA0 channel 6; not tested.
- **Cost.** The receive DMA delays pixel data. This is the reason for decision 10. A 64 KB erase
  is longer than the ring lasts, so the sender must limit its requests: the driver keeps two in
  flight and repeats only the oldest one.

### 19. Wait for events and watch the module

- **Decision.** The start waits for "AT COMMAND READY" plus 250 ms. Later the firmware sends `AT`
  after 15 s without sending, repeats it every second, and restarts the module after 10 misses.
- **Reason.** Fixed waits must fit the slowest case. The check finds a module that has restarted
  by itself: it then talks at 115,200 baud and has lost the network settings (Inferred).
- **Evidence.** Ready after about 4 s when started from SRAM (Verified). The factory firmware uses
  at least 4.7 s of fixed waits (Computed).
- **Alternatives.** *Restart after the first miss:* one lost answer would cut all connections for
  seconds.
- **Cost.** A silent failure is noticed after up to about 25 s (Computed: 15 + 10). UART errors
  start the check at once.

### 20. Overrides with a time to live

- **Decision.** `FILL`, `LIVE`, and `PLAY` show content over the base item and can end by
  themselves after 1 to 65,535 ms without renewal. The firmware has no built-in signals for brake,
  left, or right.
- **Reason.** A controller can lose power or range. Content with a TTL disappears without a
  command that might not arrive. Signals as items in the library can be changed without a new
  firmware.
- **Evidence.** After the TTL the base item returns (Verified).
- **Alternatives.** *An explicit "off" command only:* a lost packet or a dead controller leaves
  the signal on. *Built-in states with priorities:* would fix one use in the firmware.
- **Cost.** The sender must repeat, for example every 100 ms with a TTL of 400 ms. There is no
  priority: the newest command wins. See
  [Control the backpack from your own hardware](../how-to/control-from-your-own-hardware.md).

## Storage

### 21. Pictures as runs, skips, and literals

- **Decision.** A picture is a list of three operations: skip pixels, repeat one color, or list
  colors. A color is a palette index or RGB. Clips and live pictures use the same format.
- **Reason.** The slowest part of the system is the serial link, so fewer bytes are faster
  pictures. The decoder writes straight to the panel buffer. It needs only a 128-byte read buffer
  and the palette.
- **Evidence.** An 8 × 8 box that moves runs at 28-32 frames/s with one datagram per frame; a
  picture with every pixel changed needs 5,280 bytes and reaches 4.1-4.4 frames/s (Verified).
- **Alternatives.** *Raw RGB:* 12,288 bytes per picture, below 2 frames/s at 22 kB/s (Computed).
  *LZ-type compression:* smaller for some pictures, but it needs a history buffer and one
  continuous stream; here each live datagram must be usable alone, in any order. *JPEG:* too much
  memory and CPU time next to the display (Inferred).
- **Cost.** Photos with noise do not shrink: 12,295 bytes for a frame with a new 24-bit color in
  every pixel. Clips cannot jump to a frame in the middle, because each frame depends on the one
  before.

### 22. Contiguous items and a catalog in two copies

- **Decision.** Each item is one block of 4 KB sectors. The catalog (up to 255 entries) and the
  settings have two copies. A change is written to the older copy. The catalog header comes last.
- **Reason.** Playback reads one address after the other, without a table in SRAM. By design, a
  power cut at any moment leaves one complete older version (From the code). A new item enters the
  catalog only after the CRC-32 of the flash content matches.
- **Evidence.** The simulator test damages the newest catalog, and the older one is used
  (Verified). Items, base item, and settings survive a power cut while idle (Verified). A power
  cut during a write was not tested on the device (Not tested).
- **Alternatives.** *Linked clusters, as in the factory firmware:* use scattered space, but need a
  chain for each item. *A general file system:* more code, and features that a list of 255 items
  does not need.
- **Cost.** Free space can split into parts that are too small for a large item, and nothing moves
  items together. To replace an item, the new version must fit next to the old one. Each change
  erases one 8 KB catalog copy and writes all entries again.

### 23. Erase late and use the whole flash

- **Decision.** The library starts at address 0 of the SPI flash. `format` writes an empty catalog
  only. Sectors are erased when an upload reaches them, in 64 KB blocks where possible.
- **Reason.** The firmware has no use for the factory fonts, settings, and programs in this area.
  Erasing all 16 MB at once takes 50 s typical and up to 120 s (Datasheet: GD25Q127C Rev 2.3, page
  55).
- **Evidence.** Upload speed of 21.4-21.6 kB/s includes the erase time (Verified). Per KB, a 64 KB
  block erases about three times as fast as 4 KB sectors (0.3 s against 16 × 50 ms, Datasheet).
- **Alternatives.** *Leave the first 1.9 MB alone:* the fonts would survive, but the library would
  be about 12 % smaller (1,961,984 / 16,580,608), and a backup protects them better.
- **Cost.** The first upload destroys the beginning of the factory fonts. Old data stay readable
  in the chip until they are overwritten. Make a backup first:
  [Back up your backpack](../how-to/back-up-your-backpack.md).

### 24. SPI flash at 13.5 MHz

- **Decision.** The SPI clock is 108 MHz / 8, the same as in the factory bootloader.
- **Reason.** It is fast enough: 13.5 MHz / 8 bits = 1.7 MB/s, about 50 times the highest rate of
  the Wi-Fi link (Computed).
- **Evidence.** The whole 16 MB chip was read at this rate with matching checksums (Verified).
- **Alternatives.** *27 MHz:* allowed by the GD32F105 datasheet Rev 2.4, table 4-30; not tested.
  *DMA for flash reads:* adds a third user of the DMA controller next to the panel.
- **Cost.** The CPU moves every byte and waits. Full 24-bit frames from the flash cost the CPU
  at least 7 ms each for the transfer (Computed: 12,295 bytes / 1.7 MB/s).

## Safety

### 25. Short watchdog and dark panel on a fault

- **Decision.** The watchdog resets the MCU after about 2 s. A fault or an unexpected interrupt
  first switches the panel off, saves the cause in SRAM, and waits for the reset.
- **Reason.** The panel depends on a scan that never stops. If the program hangs, one pair of rows
  could stay lit all the time with many times its normal average current.
- **Evidence.** Time from the register values: 1.3 to 2.7 s over the tolerance of the oscillator
  (From the code, Datasheet).
- **Alternatives.** *10 s, as in the factory firmware:* a longer dark or frozen panel. *Below
  1 s:* the wide tolerance of the oscillator would leave less room for long flash checks, and no
  need for it is known.
- **Cost.** A fault that returns at every start gives an endless restart. The cause can be read over
  SWD only, and only in the 2 s before the reset: the bootloader and the start code clear it (From
  the code). There is no recorded test of the fault path on the device (Not tested).

### 26. SW1 resets the network only

- **Decision.** Hold SW1 for 3 s at any time to restore the default network name and password. A
  short press shows the network name, address, version, and free space.
- **Reason.** Without SWD, the button is the only way back in after a forgotten password, and that
  should not cost the library.
- **Evidence.** Both functions work, and the library stays (Verified). The factory firmware resets
  all settings except the device ID and removes the programs (Verified in an emulator, not tested on
  the device).
- **Alternatives.** *Reset everything:* the `format` command does that for the library on purpose.
- **Cost.** Anyone who can reach the button gets in with the public default password `12345678`.
  The protocol has no further access control. Change the password after the reset.

## See also

- [Factory firmware and custom firmware compared](factory-vs-custom.md)
- [Limitations](limitations.md)
- [Measurements](../reference/measurements.md)
- [Build and test](../how-to/build-and-test.md)

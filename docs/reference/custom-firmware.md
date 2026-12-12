# Custom firmware reference

This page describes how the custom firmware is put together: source files, memory maps,
peripherals, interrupts, the main loop, the display modes, the constants, and the debug mailbox.
It applies to version 1.0 (`FW_VERSION` 0x0100).

Everything here has the status From the code unless a line says otherwise. The labels are explained
in [Measurements](measurements.md#status-labels). A *tick* is one period of the 108 MHz core clock,
9.26 ns.

## At a glance

| Property | Value |
|---|---|
| Target | GD32F105RBT6 on the controller board `EX-YW-V01S02`, behind the factory bootloader CL_IAP V0.3 |
| Language | C11, about 2,800 lines with headers; no vendor library, no operating system, no heap |
| Structure | One main loop and two interrupts |
| Size in the MCU flash | 17,524 bytes at 0x08002000, 9 pages of 2 KB |
| SRAM | 45,908 bytes of static data and a stack of 2,048 bytes; 17,580 bytes are free |
| Display | 64 x 64 pixels, 8 bit planes per color, one 32 KB buffer |
| Control | UDP port 9090 on the firmware's own Wi-Fi network; see [Protocol](protocol.md) |

## Images

`firmware/build.sh` makes four images from the same sources. The prebuilt copies are in
`firmware/prebuilt/`.

| Image | Size | Runs from | Build flags | Wi-Fi start | SPI flash |
|---|---|---|---|---|---|
| `fw_flash.bin` | 17,524 B | MCU flash, 0x08002000 | none | Full start of the module | Read and write |
| `fw_ram.bin` | 17,816 B | SRAM | none | Full start | Read and write |
| `fw_test.bin` | 17,376 B | SRAM | `DEV_TAKEOVER`, `SPI_READONLY` | Takes over the network that the factory firmware has opened; full start if that fails | Read only |
| `fw_probe.bin` | 17,972 B | SRAM | `PROBE` | Full start | Read and write |

With `SPI_READONLY`, every erase and program function returns an error before it touches the bus.
With `PROBE`, the firmware draws a fixed test pattern, ignores pictures, and records when data reach
the panel; see [Landing probe](measurements.md#landing-probe).

## Source map

```mermaid
flowchart TD
    M["main.c<br/>start, main loop, SW1"]
    M --> W["wifi.c<br/>module, UART, parser"]
    M --> P["play.c<br/>modes, clips, decoder"]
    M --> D["disp.c<br/>bit planes, scan"]
    W -->|"datagram"| R["proto.c<br/>commands"]
    R --> P
    R --> S["store.c<br/>settings, library"]
    P --> S
    P --> D
    S --> H["hw.c<br/>clock, pins, watchdog, SPI flash"]
    P --> H
```

| File | Lines | Content |
|---|---|---|
| `fw.h` | 150 | Shared interface. Its header comment describes the protocol and the data formats |
| `config.h` | 18 | Default values: network, brightness, gamma, power cap, display timing |
| `regs.h` | 184 | Register addresses and bits of the MCU, pin masks, layout of the debug mailbox |
| `startup.c` | 98 | Vector table, reset entry, copy of `.data`, fault handler |
| `main.c` | 56 | Start order, main loop, SW1 |
| `hw.c` | 296 | Clock, pins, time, watchdog, SPI flash driver, reboot, `memcpy` and similar functions |
| `disp.c` | 344 | Display interrupt, timing, gamma table, pixel functions, landing probe |
| `wifi.c` | 478 | UART, receive and transmit rings, AT command states, datagram parser |
| `proto.c` | 261 | Frame check, commands, reply of a repeated request |
| `play.c` | 398 | Base item and overrides, clip and playlist playback, picture decoder, power cap, status screen |
| `store.c` | 511 | Settings, catalog, uploads, CRC-32 |
| `sim.c` | 202 | Replaces `hw.c`, `disp.c`, and `wifi.c` on a computer; not part of any image |
| `link_flash.ld`, `link_ram.ld` | 29, 31 | Linker scripts for the MCU flash and for SRAM |
| `build.sh` | 55 | Builds and checks the images |

`store.c`, `play.c`, and `proto.c` are *portable*: they reach the hardware only through the functions
that `fw.h` lists under "platform". The simulator uses them without a change; see
[Build and test](../how-to/build-and-test.md#run-the-simulator).

## Memory maps

### MCU flash

| Address | Size | Content |
|---|---|---|
| 0x08000000-0x080017FF | 6 KB | Factory bootloader, unchanged |
| 0x08001800-0x08001FFF | 2 KB | Parameter page of the bootloader, unchanged |
| 0x08002000-0x0800214F | 336 B | Vector table, 84 entries |
| 0x08002150-0x08006443 | 17,140 B | Code and constants |
| 0x08006444-0x08006473 | 48 B | Start values of `.data` |
| 0x08006474-0x080067FF | 908 B | Rest of the last page, 0xFF |
| 0x08006800-0x0801FFFF | 102 KB | Not used and not erased by the installation; still holds the factory bytes: the rest of the old application up to 0x08018DC3, then 0xFF |

The firmware contains no reference to the flash controller (0x40022000-0x400223FF) or to the option
bytes (0x1FFFF800-0x1FFFF80F). `build.sh` stops with an error if a word in an image points there. The
firmware therefore cannot change the MCU flash.

### SRAM, firmware in the MCU flash

| Address | Size | Content |
|---|---|---|
| 0x20000000-0x200001FF | 512 B | Not used (the vector table in the SRAM images) |
| 0x20000200-0x20000273 | 116 B | Debug mailbox `dbg` |
| 0x20000274-0x200002A3 | 48 B | `.data` |
| 0x200002A8-0x20003353 | 12,460 B | `.bss`, zeroed at the start |
| 0x20003354-0x2000B353 | 32,768 B | Bit planes `planes[32][8][64]`, 16 bits each |
| 0x2000B354-0x2000F7FF | 17,580 B | Free |
| 0x2000F800-0x2000FFFF | 2,048 B | Stack, grows down from 0x20010000 |

The largest objects in `.bss`:

| Object | Size | Purpose |
|---|---|---|
| `ring` (`wifi.c`) | 4,096 B | UART receive ring, filled by DMA |
| `tx` (`wifi.c`) | 2,048 B | UART transmit ring |
| `out` (`proto.c`) | 1,997 B | The last reply, kept for a repeated request |
| `ps` (`wifi.c`) | 1,620 B | Parser state with one datagram of up to 1,460 bytes |
| `pl` (`play.c`) | 844 B | Playback state with a palette of 256 colors |
| `ids` (`store.c`) | 510 B | Item number of each catalog entry |
| `used` (`store.c`) | 506 B | One bit for each 4 KB sector of the library |
| `lut` (`disp.c`) | 256 B | Gamma table |

The deepest call path (the end of an upload, with both interrupts on top) needs about 1.4 KB of stack
(Computed from the stack sizes that the compiler writes to `firmware/build/*.su`). There is no stack
guard. In this build, an overflow would run into the free area first.

### SRAM images

| Address | Size | Content |
|---|---|---|
| 0x20000000-0x2000014F | 336 B | Vector table |
| 0x20000200-0x20000273 | 116 B | Debug mailbox |
| 0x20000274-0x200077FF | 30,092 B | Code, constants, `.data`, `.bss` |
| 0x20007800-0x2000F7FF | 32,768 B | Bit planes |
| 0x2000F800-0x2000FFFF | 2,048 B | Stack |

Of the third row, 884 bytes are free in `fw_test`, 444 in `fw_ram`, and 12 in `fw_probe`.

### SPI flash

| Address | Content |
|---|---|
| 0x000000-0xFCFFFF | Library, 4,048 sectors of 4 KB |
| 0xFD0000-0xFEFFFF | Reserved for a firmware image, not used |
| 0xFF0000, 0xFF1000 | Settings, two copies |
| 0xFF2000, 0xFF4000 | Catalog, two copies of 8 KB |
| 0xFF6000-0xFFFFFF | Not used |

The byte layout is in [Data formats](data-formats.md#spi-flash-layout), the reasons are in
[Storage](../explanation/storage.md).

## Clock

| Clock | Frequency | Source |
|---|---|---|
| HXTAL | 12 MHz | Crystal |
| Core, AHB, APB2 | 108 MHz | HXTAL / 2 x 10 (PLL1) / 5 x 9 (PLL) |
| APB1 | 54 MHz | Core / 2 |
| Timers on APB1 | 108 MHz | APB1 x 2 |
| IRC40K | 40 kHz nominal | Internal RC oscillator, watchdog only |

`clock_init()` keeps the clock tree if it already has these settings, and sets it otherwise. If the
crystal or a PLL does not start, the MCU stays at 8 MHz with the status flag `ST_CLK_FAIL`. The
watchdog and the start of the Wi-Fi module are written to work at that clock too (Not tested).

## Peripherals

| Peripheral | Use | Setting |
|---|---|---|
| TIMER1 | Gate for one shift | One pulse; its enable signal is the trigger output; stops after 64 + `extra` CLK edges |
| TIMER3 | CLK and data requests | Counts only while TIMER1 runs (pause mode, trigger ITI1). Channel 3 is the PWM for CLK on PB9; channel 0 requests the DMA |
| TIMER5 | Slot length | One pulse; its update interrupt ends the slot |
| TIMER2 | Landing probe, only in `fw_probe` | Captures the rising edge of B1 on PC8 |
| DMA0 channel 0 | Bit planes to `GPIOC_OCTL` | Request TIMER3_CH0, 63 transfers per shift, 16-bit read and 32-bit write, highest priority (3) |
| DMA0 channel 5 | USART1 to the receive ring | 4,096 bytes, circular, priority 2 |
| USART1 | Wi-Fi module | PA2, PA3; 115200 baud after a module reset, then 460800 (divider 117 = 461,538 baud, +0.16 %) |
| SPI0 | SPI flash | Master, mode 3, 108 MHz / 8 = 13.5 MHz, polled by the CPU; chip select PA4 by software |
| DWT cycle counter | Time base | Milliseconds and short waits; the counter overflows every 39.8 s, which `now_ms()` handles |
| FWDGT | Watchdog | IRC40K / 64, reload 1,250: 2.0 s at 40 kHz, 1.3 to 2.7 s over the oscillator tolerance (Computed) |
| GPIOB, GPIOC | Panel | See [Pin map](hardware.md#pin-map) |
| PA0 | SW1 | Input with pull-up |
| PA8 | Enable of the Wi-Fi module | Output; low = reset |
| AFIO | Debug port | JTAG off, SWD on: PB3 and PB4 are address lines |

SysTick, USART0, USART2 (connector J5), the RTC, the ADCs, and USB are not used.

## Interrupts

| Interrupt | IRQ | Priority | Work |
|---|---|---|---|
| TIMER5 | 54 | 0x00, highest | Ends a display slot: OE off, latch, row address, OE on, start of the next shift. 256 times per frame, so about 63,000 times per second at 245 Hz (Computed) |
| USART1 | 38 | 0x40 | Sends the next byte of the transmit ring, or switches itself off when the ring is empty |
| All other vectors | Exceptions 2 to 15 and all other IRQs | 0xF0; NMI and HardFault have a fixed higher one | `Fault_Handler` |

All four priority bits are preemption bits, so the display interrupt also interrupts the USART1
interrupt. The main loop disables interrupts only for two short sequences: while it copies new timing
values and while it switches the transmit interrupt on.

**Faults.** A CPU fault or an unexpected interrupt switches the panel off, writes the address, the
exception number, and the fault status register to the debug mailbox, and stops. The watchdog then
resets the MCU. There is no recorded test of this path on the device (Not tested).

**Watchdog scope.** Only the main loop and its waiting loops feed the watchdog, at most once per
millisecond. It detects a main loop that hangs. It does not check that the display interrupt is
still running.

## Start sequence

1. `Reset_Handler`: interrupts off, stack pointer set, priority masks cleared.
2. `start()`: clears pending interrupts, sets `VTOR` to its own vector table, copies `.data`, zeroes
   `.bss` and the debug mailbox.
3. `hw_init()`: clock, reset of the peripherals that an earlier program may have used, OE off, pins,
   SPI0.
4. `wdt_start()`: watchdog of about 2 s.
5. `disp_init()`: black picture, timers, DMA. The scan begins.
6. Interrupts on. `cfg_load()` and `lib_load()` read settings and catalog.
7. `play_init()`: brightness and timing from the settings, then the base item. Without one, the panel
   stays dark.
8. `net_init()`: the Wi-Fi start continues in the main loop while the panel already shows the base
   item.

The firmware writes nothing to the SPI flash during the start. The time from power-on to the first
picture was not measured. What happens before step 1 is in
[Boot and safety](../explanation/boot-and-safety.md).

## Main loop

```mermaid
flowchart LR
    A["Feed<br/>watchdog"] --> B["net_poll()<br/>receive, commands,<br/>module states"]
    B --> C["play_poll()<br/>TTL, next frame,<br/>power cap"]
    C --> D["disp_poll()<br/>refresh rate<br/>once a second"]
    D --> E["button()<br/>SW1"]
    E --> A
```

| Function | What it does |
|---|---|
| `net_poll()` | Parses all received bytes. A complete datagram runs its command at once, inside this call. Then the state machine of the Wi-Fi module moves on |
| `play_poll()` | Ends an override whose time is over, draws the next clip frame when it is due, and applies brightness and power cap at most every 40 ms |
| `disp_poll()` | Once a second: refresh rate and counters to the debug mailbox |
| `button()` | Debounces SW1 for 30 ms. A press shorter than 3 s shows the status screen on release; at 3 s the default network settings come back |

Commands are parsed before the TTL is checked. If the loop was busy and a renewal waits in the
receive ring, the renewal counts, and the override does not drop out in between.

**What blocks the loop.** The scan continues during all of these waits, because it needs only the
timers, the DMA, and the interrupt. Clips, TTLs, SW1, and replies wait. Received data collect in the
4 KB ring; if more arrive, the ring content is dropped.

| Operation | Typical | Maximum | Status |
|---|---|---|---|
| Program one page of 256 bytes | 0.5 ms | 2.4 ms | Datasheet |
| Erase a 4 KB sector (uploads, saving a setting) | 50 ms | 0.4 s | Datasheet |
| Erase a 64 KB block (during uploads of large items) | 0.3 s | 1.2 s | Datasheet |
| Write the catalog: two sector erases and up to 32 pages | 0.1 s | 0.9 s | Computed |
| Check a finished upload: read all of it and compute the CRC-32 | at least 0.6 s per MB from the SPI clock, about 1 s per MB with the CRC (estimate) | not measured | Computed |

The datasheet values are from the [GD25Q127C datasheet, Rev 2.3][gd25], page 55. After 10 ms (before
a command), 20 ms (page), 1 s (sector), or 3 s (block), the firmware gives up, counts a flash error,
and answers `flash error`.

## Modes

The panel shows the *base item* or one *override* at a time.

```mermaid
stateDiagram-v2
    state "Base item, or dark" as Base
    state "Override: FILL, PLAY, or LIVE" as Over
    state "Status screen" as Status
    [*] --> Base
    Base --> Over: FILL, PLAY, LIVE
    Over --> Over: new override
    Over --> Base: TTL over, STOP, FORMAT, end of a clip
    Base --> Status: SW1
    Over --> Status: SW1
    Status --> Base: after 5 s, STOP, FORMAT
    Status --> Over: FILL, PLAY, LIVE
```

| Mode | Number in INFO | Content | Ends |
|---|---|---|---|
| Base | 0 | The item in the setting `base`, in a loop. Dark if the number is 0, or if the item does not exist or cannot be played | When an override starts |
| Fill | 1 | One color | TTL or STOP |
| Play | 2 | A clip or a playlist from the library | TTL or STOP. A clip without the loop flag also ends after its last frame. A still image and a playlist do not end by themselves |
| Live | 3 | Pictures from LIVE requests | TTL or STOP |
| Status screen | 4 | Network name, address, version, free space, number of items | After 5 s |

Rules:

- There are no priorities and no stack. A new override replaces the old one, and the end of an
  override always leads to the base item, which starts from its beginning.
- SW1 ends an override. After the status screen, the base item plays, not the earlier override.
- A change of the base item during an override is saved and becomes visible when the override ends.
- LIVE changes only the pixels that the request contains. The rest of the previous picture stays.
- If damaged data appear in a clip, playback stops and the last picture stays. No error is reported.
- PLAY with an unknown item number answers `not found`. If a clip was playing as an override, it
  stops at its current picture until its TTL ends, or until STOP or another override.
- When an item that is playing is replaced, playback starts again with the new content. When it is
  deleted, the base item starts. A playlist starts again only if it is showing the changed item at that
  moment. Otherwise it continues, and later skips a deleted item or shows the new content.

**Clip timing.** Frames last at least 10 ms. A frame that is less than 100 ms late does not shift the
rhythm of the clip; after a longer delay the clip continues from the current time. A clip with one
frame of 0 ms is a still image. In a playlist, such a still image lasts 1 s per repeat.

**Status screen.** It uses brightness 64 if the brightness in use is lower than that, and the global
brightness otherwise. The address 192.168.43.1 on it is a fixed text. `NO LIBRARY` means that no
valid catalog exists.

## Wi-Fi states

The debug mailbox and the INFO reply show the state of the module driver as a number:

| Number | State | Next step |
|---|---|---|
| 0 | Module held in reset for 500 ms | 1 |
| 1 | Waits for `AT COMMAND READY`, at most 3 s | 2 |
| 2 | Changes the baud rate | 3 |
| 3 | `AT` until the module answers, at most 4 tries, 300 ms apart | 4 |
| 4 | `AT+WLMODE=2`, access point only | 5 |
| 5 | `AT+WLAPPARAM`, network name and password | 6 |
| 6 | `AT+NWKCUDP=9090`, opens the UDP port | 9 |
| 7, 8 | Only `fw_test`: takes over the module at 230400 baud | 3, then 9 |
| 9 | Ready | 0 after 10 missed alive checks or a new network setting |

A step that fails starts again at 0. The reasons, the baud rate steps, and the time-outs are in
[Wi-Fi link](../explanation/wifi-link.md).

## Constants

Values in `config.h` are defaults for settings that a command can change. The others need a new
build.

| Name | File | Value | Meaning |
|---|---|---|---|
| `WIFI_SSID_PREFIX` | `config.h` | `LEDPACK-` | Default name, followed by 4 hex digits derived from the MCU unique ID |
| `WIFI_DEFAULT_PSK` | `config.h` | `12345678` | Default password |
| `DEF_BRIGHT` | `config.h` | 128 | Global brightness, 0 to 255 |
| `DEF_GAMMA` | `config.h` | 1 | Gamma 2.2 on |
| `DEF_PCAP` | `config.h` | 128 | Power cap; 255 = off |
| `DEF_PERIOD` | `config.h` | 18 | CLK period in ticks: 6 MHz |
| `DEF_EXTRA` | `config.h` | 1 | Extra CLK edges per shift |
| `DEF_UNIT` | `config.h` | 48 | On-time of plane 0 at brightness 255, in ticks: 444 ns |
| `DEAD` | `disp.c` | 108 | Dark time when the row changes: 1 µs |
| `LAT_ISR` | `disp.c` | 27 | Assumed delay from the TIMER5 update to OE off, in ticks (estimate) |
| `SHIFT_X` | `disp.c` | 170 | Ticks added to each shift for its set-up and the last transfer |
| `SOLO` | `disp.c` | 160 | Shorter on-times are finished before the next shift is set up |
| `RING`, `TXN` | `wifi.c` | 4,096, 2,048 | Receive and transmit ring, bytes |
| `net_baud` | `wifi.c` | 460,800 | Highest baud rate |
| `UDP_PORT` | `fw.h` | 9090 | UDP port |
| `MAX_PKT` | `fw.h` | 1,460 | Largest datagram |
| `MAX_DATA` | `fw.h` | 1,024 | Largest data block of an upload or a read request |
| `CAT_MAX` | `store.c` | 255 | Items in the library |
| `LIB_END` | `store.c` | 0xFD0000 | End of the library area |
| `CFG_AT`, `CAT_AT` | `store.c` | 0xFF0000, 0xFF2000 | Settings and catalog |

How the display values work together is explained in
[Display engine](../explanation/display-engine.md#slot-timing).

## Debug mailbox

The firmware keeps its counters in the structure `dbg` at the fixed address 0x20000200. A debug probe
can read it while the firmware runs. `python3 tools/fw_ram.py status` prints it as text.

All fields except the last one are 32-bit little-endian words:

| Address | Field | Meaning |
|---|---|---|
| 0x20000200 | `magic` | 0x31574644, the characters `DFW1` |
| 0x20000204 | `version` | 0x0100 = 1.0 |
| 0x20000208 | `status` | Flags, see below |
| 0x2000020C | `net_state` | State of the Wi-Fi module driver, 0 to 9 |
| 0x20000210 | `frames` | Frames shown, updated once a second |
| 0x20000214 | `hz_x10` | Refresh rate in 0.1 Hz |
| 0x20000218 | `late` | Slots that began before their shift was complete |
| 0x2000021C | `loops` | Passes of the main loop |
| 0x20000220 | `rx_bytes` | Bytes received from the module |
| 0x20000224 | `rx_drop` | Datagrams or ring contents dropped |
| 0x20000228 | `rx_pkts` | Datagrams passed to the command code |
| 0x2000022C | `tx_bytes` | Reply bytes sent, without the AT command text |
| 0x20000230 | `uart_err` | Times that an overrun, framing, or noise error was seen |
| 0x20000234 | `net_restarts` | Restarts of the module, without the first start |
| 0x20000238 | `at_fail` | Failed steps of the module start |
| 0x2000023C | `flash_err` | Time-outs of the SPI flash |
| 0x20000240 | `fault_pc` | Address of the instruction that failed |
| 0x20000244 | `fault_ipsr` | Exception number; 16 + IRQ number for an interrupt |
| 0x20000248 | `fault_cfsr` | `SCB_CFSR` at the fault |
| 0x2000024C | `reset_cause` | `RCU_RSTSCK` at the start |
| 0x20000250 | `ping_miss` | Alive checks without an answer |
| 0x20000254-0x20000273 | `last_line` | Last text line from the module, 31 characters and a zero byte. Lines that contain `WLAPPARAM`, the command with the password, are never stored |

Flags in `status`:

| Bit | Value | Name | Meaning |
|---|---|---|---|
| 0 | 1 | `ST_RUNNING` | The main loop has been reached |
| 1 | 2 | `ST_CLK_KEPT` | 108 MHz was already set |
| 2 | 4 | `ST_CLK_SET` | The firmware has set 108 MHz |
| 3 | 8 | `ST_CLK_FAIL` | The clock did not start; 8 MHz |
| 4 | 16 | `ST_FAULT` | A fault stopped the firmware; see the `fault_` fields |
| 5 | 32 | `ST_SPI_RO` | Image with a read-only SPI flash |

Reset flags in `reset_cause`: bit 26 NRST pin, 27 power-on, 28 software, 29 watchdog FWDGT, 30
watchdog WWDGT, 31 low-power mode.

The start code clears the mailbox, and the bootloader clears this part of the SRAM before it. The
record of a fault therefore exists only until the watchdog resets the MCU, about 2 s later. After
that, only the watchdog flag in `reset_cause` shows that something went wrong.

> **Note:** If you halt the core with a debugger, the scan stops, and one pair of rows can stay lit at
> full current. Write 0x80 to `GPIOB_BOP` (0x40010C10) first or right after the halt to switch the
> panel off. `spi_dump.py` does this. Right after a reset, the write has no effect, because GPIOB has
> no clock yet.

## See also

- [Display engine](../explanation/display-engine.md) and [Wi-Fi link](../explanation/wifi-link.md):
  how the two hardware parts work
- [Storage](../explanation/storage.md): why settings and library survive a power cut
- [Protocol](protocol.md) and [Data formats](data-formats.md)
- [Build and test](../how-to/build-and-test.md)
- [Design decisions](../explanation/design-decisions.md)

[gd25]: https://cdn.components.ru/media/PDF/8036804.pdf

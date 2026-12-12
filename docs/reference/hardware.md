# Hardware reference

This page describes the electronics that the custom firmware runs on: the controller board
`EX-YW-V01S02`, the 64 × 64 panel behind it, every signal between them, and the electrical and
optical limits that the firmware respects.

Everything here applies to this controller board only. Backpacks with Bluetooth, or with another
board marking, are different hardware and can't run this firmware. One unit was measured; other
units can differ. The status labels are explained in [Measurements](measurements.md#status-labels).

## Identification

| Item | Value | Status |
|---|---|---|
| Controller board marking | `EX-YW-V01S02`, `2018.07.25` | Verified |
| Panel marking | `P3.75-2121-32S-64X64-V1.2`, `2018.10.14` | Verified |
| MCU | GigaDevice GD32F105RBT6 | Verified |
| Factory firmware | `EXYW-A#GGMJXZ#V08`, version `V2.7.4` | Verified |
| Bootloader | `CL_IAP`, version `V0.3` | Verified |

The first repository shows how to identify the product from the outside, without opening it:
[led-space-wifi-backpack,
Hardware](https://github.com/aureus-magic/led-space-wifi-backpack/blob/main/docs/reference/hardware.md).

## Block diagram

```mermaid
flowchart LR
    PB["5 V power bank"] --> PAN["Panel 5 V rail"]
    PAN --> REG["U8 regulator"]
    REG --> V33["3.3 V rail"]
    V33 --> MCU
    V33 --> WIFI
    V33 --> NOR
    WIFI["U4 Wi-Fi module<br/>AFW121T"] <-->|"USART1 + reset"| MCU["U5 MCU<br/>GD32F105RBT6"]
    NOR["U7 SPI flash<br/>16 MB"] <-->|SPI0| MCU
    SW["SW1 button"] --> MCU
    J4["J4 SWD"] <--> MCU
    J5["J5 UART"] <--> MCU
    MCU -->|"14 HUB75E signals, 3.3 V"| BUF["U1, U2 buffers<br/>5 V"]
    BUF --> COL["24 column drivers<br/>ICN2037BP"]
    BUF --> ROW["8 row drivers<br/>TC7258GN"]
    COL --> LED["64 x 64 RGB LEDs"]
    ROW --> LED
```

That U8 is the 3.3 V regulator is Inferred: its marking isn't readable.

## Controller board parts

![Controller board EX-YW-V01S02 with numbered parts: Wi-Fi module, MCU, SPI flash, crystal, connectors J5 and J4, status LEDs, log pads, and button SW1](../images/controller-board.jpg)

| No. in the photo | Ref. | Part | Function | Status |
|---|---|---|---|---|
| 1 | U4 | 99IOT AFW121T (Realtek RTL8710BX) | Wi-Fi module, 2.4 GHz, controlled with AT commands | Verified |
| 2 | U5 | GigaDevice GD32F105RBT6, LQFP-64 | MCU: runs the firmware, refreshes the panel | Verified |
| 3 | U7 | GigaDevice GD25Q127CSIG, SOIC-8 | SPI flash, 128 Mbit = 16 MB | Verified |
| 4 | Y1 | 12.000 MHz crystal | MCU clock | Verified |
| 5 | J5, J4 | Two rows of four holes | J5 = UART of the MCU, J4 = SWD of the MCU | Verified |
| 6 | - | Three blue LEDs: SMART, SOCKET, LINK | Wi-Fi status. The MCU has no pin for them, so the module drives them | Verified (labels), Inferred (driver) |
| 7 | LOG_TXD, LOG_RXD, GND | Three pads | Log UART of the Wi-Fi module, not used by any firmware here | Datasheet |
| 8 | SW1 | Push button | Connects MCU pin PA0 to GND | Verified |
| - | LED2 | Red LED with a 510 Ω resistor | Power | Verified |
| - | J3 | Two holes | Function unknown | - |
| - | U8 | SOT-23-5 part next to the "5V" print | Probably the 5 V to 3.3 V regulator | Inferred |

There is no 32.768 kHz crystal, and there are no pads for one. The MCU confirms it: the factory
firmware switches the LXTAL oscillator on, and its ready flag never appears (`RCU_BDCTL` reads
0x00000001, Verified). The board therefore has no real-time clock.

## MCU

| Property | Value | Status |
|---|---|---|
| Core | Arm Cortex-M3 r2p1, CPUID 0x412FC231 | Verified |
| Debug IDs | `DBG_ID` 0x13090418, SW-DP DPIDR 0x1BA01477 | Verified |
| Flash | 128 KB at 0x08000000, 64 pages of 2 KB | Verified |
| SRAM | 64 KB at 0x20000000 | Verified |
| Core clock | 108 MHz, the maximum of this MCU | Verified |
| Bus clocks | AHB and APB2 108 MHz, APB1 54 MHz | Verified |
| Option bytes | First word 0xFFFF5AA5: read protection off, software watchdog | Verified (one unit) |
| Write protection | `FMC_WP` 0xFFFFFFFF: none | Verified (one unit) |
| Flash wait states | None in the first 256 KB | Datasheet (user manual) |
| Boot ROM | 0x1FFFB000-0x1FFFF7FF, 18 KB. It starts only when the BOOT0 pin is high. The wiring of BOOT0 on this board isn't known | Datasheet |

### Clock tree

Both the bootloader and the custom firmware use this path (register values Verified on the running
chip):

```text
HXTAL 12 MHz / PREDV1 2 = 6 MHz
            x PLL1 10   = 60 MHz
            / PREDV0 5  = 12 MHz
            x PLL 9     = 108 MHz
```

One tick of the core clock is 1 / 108 MHz = 9.26 ns. All display timing in this repository is given
in these ticks.

## Pin map

The pin functions were read from the factory code, confirmed in the registers of the running chip,
and confirmed by eye with test pictures. The pin numbers are from the MCU datasheet (LQFP-64).

| MCU pin | No. | Signal | Direction | Detail | Status |
|---|---|---|---|---|---|
| PA0 | 14 | SW1 | in | Pull-up inside the MCU; pressed = low | Verified |
| PA2 | 16 | USART1 TX | out | To the Wi-Fi module | Verified |
| PA3 | 17 | USART1 RX | in | From the Wi-Fi module | Verified |
| PA4 | 20 | SPI flash CS | out | Active low, switched by software | Verified |
| PA5 | 21 | SPI0 SCK | out | 13.5 MHz, SPI mode 3 | Verified |
| PA6 | 22 | SPI0 MISO | in | | Verified |
| PA7 | 23 | SPI0 MOSI | out | | Verified |
| PA8 | 41 | Wi-Fi module enable | out | Low = module in reset | Verified |
| PA13 | 46 | SWDIO | in/out | J4 `JTMS` | Verified |
| PA14 | 49 | SWCLK | in | J4 `JTCK` | Verified |
| PB3 | 55 | Row address A | out | | Verified |
| PB4 | 56 | Row address B | out | | Verified |
| PB5 | 57 | Row address C | out | | Verified |
| PB6 | 58 | Row address D | out | | Verified |
| PB7 | 59 | OE | out | Active low: low = LEDs on | Verified |
| PB8 | 61 | LAT | out | High pulse copies the shift registers to the outputs | Verified |
| PB9 | 62 | CLK | out | Also TIMER3_CH3; data is taken on the rising edge | Verified |
| PB10 | 29 | USART2 TX | out | J5 `TX3` | Verified |
| PB11 | 30 | USART2 RX | in | J5 `RX3` | Verified |
| PC0 | 8 | R2 | out | Red, lower half | Verified |
| PC1 | 9 | B2 | out | Blue, lower half | Verified |
| PC2 | 10 | G1 | out | Green, upper half | Verified |
| PC3 | 11 | Row address E | out | On the same port as the pixel data | Verified |
| PC6 | 37 | G2 | out | Green, lower half | Verified |
| PC7 | 38 | R1 | out | Red, upper half | Verified |
| PC8 | 39 | B1 | out | Blue, upper half; also TIMER2_CH2 in full remap | Verified |

PC4, PC5, and PC9 to PC11 have no known function. Both firmwares drive them low. PB3 and PB4 belong
to JTAG after a reset, so a firmware must switch JTAG off and keep SWD on (`SWJ_CFG` = 010) before
it uses them as address lines.

## Connectors and pads

J4 and J5 sit next to each other. The board prints `G JTCK JTMS 3.3V` next to J4 and
`G RX3 TX3 3.3V` next to J5. The square pad is `G`. The holes of J4 are open, not filled with solder:
wires or pins pressed into them make contact (Verified). J5 looks the same (Inferred). The `G` and
`3.3V` pads of J5 weren't measured.

| Pad | Signal | Voltage against G, factory firmware running | Status |
|---|---|---|---|
| J4 `G` | GND | 0 V (continuity to board ground) | Verified |
| J4 `JTCK` | SWCLK, PA14 | 0.002 V (pull-down in the MCU) | Verified |
| J4 `JTMS` | SWDIO, PA13 | 2.61 V, static | Verified |
| J4 `3.3V` | 3.3 V rail, an output of the board | 3.291 V | Verified |
| J5 `TX3` | USART2 TX, PB10 | 3.291 V (idle UART level) | Verified |
| J5 `RX3` | USART2 RX, PB11 | 0.002-0.005 V (floating input) | Verified |

The 2.61 V on `JTMS` is lower than the 3.29 V that a pull-up to the rail would give. The cause is
unknown. SWD works in spite of it.

The factory firmware uses J5 as a second control port at 115200 baud. The custom firmware doesn't
use J5: both pins stay inputs.

### Edge pads to the panel

The controller board is soldered flat onto the panel. There is no HUB75 connector. The panel prints
the signal names next to the pads (Verified):

| Edge | Printed order on the panel |
|---|---|
| Color side (next to U8 and SW1) | `VCC VCC NC NC GND B2 G2 R2 GND B1 G1 R1 GND` |
| Address side (next to the Wi-Fi module), read from the LOG pads | `GND A B C D E GND CLK LAT OE GND`, two pads without a name, `GND` |

The controller board prints `CK` next to the panel's `CLK` and `ST` next to the panel's `LAT`.

### SWD access

| Property | Value | Status |
|---|---|---|
| Wires | `G`, `JTCK`, `JTMS`. Never connect `3.3V` to the programmer | - |
| Adapter | ST-Link V2 clone, firmware V2J29S7 | Verified |
| Speed, OpenOCD `st-link` driver | 100 kHz works, 480 kHz failed | Verified |
| Speed, older HLA driver (`--hla`) | 950 kHz works | Verified |
| Reset line | None: NRST isn't on J4 or J5. The tools reset the MCU through the debug port | Verified |
| SWD while a firmware runs | Available in the factory firmware and in the custom firmware | Verified |

The most common fault is a wire that has moved in its hole: OpenOCD then reports that it can't
connect to the target. For the wiring steps, see [Get started](../getting-started.md).

## SPI flash

| Property | Value | Status |
|---|---|---|
| Part | GD25Q127C, 16,777,216 bytes | Verified |
| JEDEC ID | C8 40 18 | Verified |
| Interface | SPI0, mode 3, 13.5 MHz (core clock / 8) | Verified |
| Page, sector, block | 256 B, 4 KB, 32 KB and 64 KB | Datasheet |
| Read command in use | 03h, at most 80 MHz | Datasheet |
| Page program | 0.5 ms typical, 2.4 ms maximum | Datasheet |
| Erase 4 KB | 50 ms typical, 400 ms maximum | Datasheet |
| Erase 64 KB | 0.3 s typical, 1.2 s maximum | Datasheet |
| Endurance | At least 100,000 program/erase cycles | Datasheet |
| SPI clock limit of the MCU | 27 MHz (core clock / 4) | Datasheet; Not tested here |

13.5 MHz is the speed at which the whole chip was read three times without a difference (Verified).

## Wi-Fi module

| Property | Value | Status |
|---|---|---|
| Module | 99IOT AFW121T with RTL8710BX, 802.11 b/g/n, 2.4 GHz only | Datasheet |
| AT firmware | `v99AF121.20190423.A` | Verified |
| AT port | UART0 of the module (module pins 15 and 18), 115200 baud after every reset | Verified |
| Baud rates | 230400 and 460800 work; 576000 and 691200 are refused; 921600 is unusable | Verified |
| Flow control | CTS and RTS exist on module pins 16 and 17. No firmware here uses them; whether they reach the MCU isn't known | Datasheet |
| Reset | PA8 drives CHIP_EN (module pin 5) | Verified (PA8 resets the module), Inferred (pin name) |
| Supply | 3.0-3.6 V, up to 300 mA while it sends | Datasheet |
| I/O level | 3.3 V, not 5 V tolerant | Datasheet |
| Antenna | Molex 479500001 on the back of the panel, joined by a thin coaxial cable | Verified |

The module limits the throughput at 460800 baud, not the UART. See [Wi-Fi
link](../explanation/wifi-link.md).

## Panel

![Back of the panel with labels: 24 ICN2037BP column drivers, 8 TC7258GN row drivers, buffers U1 and U2, inverter U3, the controller board, the 5 V input, and the antenna](../images/panel-back.jpg)

| Property | Value | Status |
|---|---|---|
| Resolution | 64 × 64 RGB pixels, 12,288 LEDs. All of them work on the tested unit | Verified |
| Pitch and package | 3.75 mm, 2121 (2.1 × 2.1 mm) | Verified (printed) |
| Outer size | 249 mm ± 1 mm square | Verified |
| Interface | HUB75E: 6 data lines, 5 address lines, CLK, LAT, OE | Verified |
| Scan | 1/32: each address lights one row in the upper half and one in the lower half | Verified |
| Column drivers | 24 × Chipone ICN2037BP, 16 constant-current outputs each, no built-in PWM | Verified (marking) |
| Row drivers | 8 × Fine Made TC7258GN, 3-to-8 decoder with 8 power switches each | Verified (marking on Q2-Q8) |
| Buffers | U1, U2: Sunmoon SM245 family, TSSOP-20, supplied with 5.07 V | Verified (U2 marking and supply) |
| Inverter | U3: Sunmoon SM74HC04 | Verified (marking) |

### Orientation

- Row address `a` (0 to 31) lights image rows 31 − `a` and 63 − `a` (Verified).
- The first column that is shifted in ends at x = 63, the last one at x = 0 (Verified).

### Row decoding

This follows from the parts and their datasheets; the traces weren't followed (Inferred). Lines A,
B, and C select one of eight outputs in every row driver. Lines D and E, with their inversions from
U3, enable one of the four row drivers in each half.

### Timing limits

| Limit | Value | Custom firmware at its default | Source of the limit |
|---|---|---|---|
| CLK frequency, ICN2037 | 30 MHz (the sheet also names 35 MHz in one table) | 6 MHz | Datasheet |
| CLK high and low width | at least 20 ns | 55.6 ns high, 111 ns low (6 and 12 ticks) | Datasheet |
| Data setup and hold | at least 5 ns each | See [landing window](../explanation/display-engine.md) | Datasheet |
| LAT width | at least 20 ns | Two bus writes; works without visible errors | Datasheet |
| OE width | at least 40 ns | 222 ns for the lowest bit plane at brightness 128 | Datasheet |
| Row driver switching | about 70-80 ns delay | 1 µs dark at each change of the row address | Datasheet |
| Highest CLK that showed a correct picture | 18 MHz, without Wi-Fi traffic | - | Verified by eye |

The ICN2037 datasheet describes the polarity of OE in two contradictory ways. On this panel, low
switches the LEDs on (Verified).

### Signal levels

The MCU drives 3.3 V signals into buffers that run from 5 V. The two public datasheets of the SM245
family differ:

| Buffer type | Input high level at 5 V | Margin with 3.3 V signals |
|---|---|---|
| SM245TC | at least 2.6 V | 0.7 V |
| SM245TS | at least 3.3 V | none |

The exact type isn't known, because the last letter of the marking can't be read. In practice the
tested panel takes the signals without visible errors. Two rules follow: drive the HUB75 pins as
push-pull outputs in the 50 MHz mode, and don't lengthen the connection between the boards. Direct
3.3 V signals into an ICN2037 at 5 V would be out of specification: it needs at least 3.5 V
(Datasheet).

### Shortest visible pulse

The light of a pixel is the sum of its OE pulses. Very short pulses give no light, and the limit
depends on the color. Seen by eye in a dark room on one panel (Verified):

| Color | Shortest on-time with visible light |
|---|---|
| Red | about 28 ns |
| Green | about 56 ns |
| Blue | faint from about 56 ns; clear from about 85 ns, as two pulses of 28 and 56 ns |

A probable cause is the switching time of the drivers and the different forward voltage of the LEDs
(Inferred). The effect on dark pictures is described in [Display
engine](../explanation/display-engine.md).

## Power

### Rails

| Rail | Measured with a power bank | Feeds | Status |
|---|---|---|---|
| 5 V | 5.066 V at the panel buffers | LEDs, panel drivers, buffers, regulator | Verified (voltage) |
| 3.3 V | 3.291 V at J4 | MCU, SPI flash, Wi-Fi module | Verified (voltage) |

The USB-A cable has two wires, so it carries power only. No firmware can use USB on this unit
(Verified).

### LED current

One resistor per driver sets the current. The resistor codes were read from groups 2, 3, and 5 of
the panel; the formula is from the ICN2037 datasheet: I = 1.232 V / R × 15.

| Color | Code | R | Current while the row is lit (Computed) |
|---|---|---|---|
| Red | `21B` | 1.62 kΩ | 11.4 mA |
| Green | `35B` | 2.26 kΩ | 8.2 mA |
| Blue | `56B` | 3.74 kΩ | 4.9 mA |
| White pixel | | | 24.5 mA |

Two rows are lit at a time, so a white picture draws 2 × 64 × 24.5 mA = 3.14 A while OE is on.
Multiplied by the share of the time in which OE is on, the average current of the LEDs is:

| State, all pixels white | OE on | Average LED current (Computed) |
|---|---|---|
| OE on all the time (upper bound) | 100 % | 3.1 A |
| Factory firmware, brightness 15 | 64 % | 2.0 A |
| Custom firmware, brightness 128 (the default power cap) | 45 % | 1.4 A |
| Custom firmware, brightness 255, power cap off | 66 % | 2.1 A |

The 45 % comes from the measured refresh rate: 245 Hz × 32 rows gives 127.6 µs per row, and the
eight bit planes are lit for 6,142 ticks = 56.9 µs of it. The controller board and the driver logic
add to these values. No current was measured on this unit. A forum measurement of a similar panel
gives 1.58 A for a white picture.

## Corrections to the first repository

The hardware page of the first repository was written without access to the MCU. These points are
now known:

| Topic | Statement there | Fact |
|---|---|---|
| J4 | Holes filled with solder | Open holes; SWD confirmed |
| J5 | Function inferred | USART2 of the MCU, 115200 baud in the factory firmware (register read) |
| SW1 | Function not tested | Connects PA0 to GND; works as an input |
| MCU to Wi-Fi module | UART inferred | USART1 at 230400 baud (register read) |
| R1 G1 B1 and R2 G2 B2 | Halves inferred | Upper and lower half confirmed |
| Buffers U1, U2 | Supply not given | 5 V measured |
| Antenna | Molex 47950001 | The marking is 479500001 |
| Refresh rate of the factory firmware | Not given | About 83 Hz, computed from the timer registers; see [Factory firmware](factory-firmware.md#display) |

## What isn't known

- The level of BOOT0 and whether a pad reaches it.
- The function of J3.
- The exact type of U1 and U2, and the marking of U8.
- The current draw of this unit, measured with an instrument.
- Whether CTS, RTS, or other module pins are connected to the MCU.

## Documents

| Part | Document |
|---|---|
| GD32F105RBT6 | [GD32F105xx datasheet, Rev 2.4](https://www.gd32mcu.com/data/documents/datasheet/GD32F105xx%20Datasheet_Rev2.4.pdf) |
| GD32F105RBT6 | [GD32F10x user manual, Rev 3.0](https://www.gd32mcu.com/data/documents/userManual/GD32F10x_User_Manual_Rev3.0.pdf) |
| GD25Q127C | [GD25Q127C datasheet, Rev 2.3 (copy)](https://cdn.components.ru/media/PDF/8036804.pdf) |
| AFW121T | [AFW121T datasheet, V3.0 (99IOT, Chinese)](https://raw.githubusercontent.com/99iot/Data-book/HEAD/AFW121T%20CN%20V3.0.pdf) |
| ICN2037BP | [ICN2037 datasheet, V2.0 (copy)](https://www.eagerled.com/wp-content/uploads/2024/04/ICN2037_datasheet_EN_2017_V2.0.pdf) |
| TC7258GN | [TC7258GN datasheet (Fine Made, Chinese)](https://www.alldatasheet.com/datasheet-pdf/download/1147194/FUMAN/TC7258GN.html) |
| SM245 family | [SM245TC datasheet (Sunmoon, copy)](https://atta.szlcsc.com/upload/public/pdf/source/20251202/57E04FECDA5D4E8390FEAACD08C2DD0C.pdf) |

## See also

- [Factory firmware](factory-firmware.md): how the original program uses this hardware
- [Custom firmware](custom-firmware.md): peripherals, memory maps, and interrupts
- [Boot and safety](../explanation/boot-and-safety.md): start sequence, recovery, and electrical
  safety
- [Measurements](measurements.md): methods and conditions

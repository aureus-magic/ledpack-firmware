# Measurements

This page collects the measured numbers for the backpack and both firmware versions, with the
method, the conditions, and the limits of each one. Other pages link here instead of repeating the
details.

**Everything was measured on one unit**, in December 2026: controller board `EX-YW-V01S02`, panel
`P3.75-2121-32S-64X64-V1.2`, powered by a USB power bank. Another unit can differ, above all in
the timing limits of the panel and in radio conditions.

## Status labels

All documents in this repository use these labels:

| Label | Meaning |
|---|---|
| **Verified** | Measured on the device, read back from the chip, or reproduced by a test that ran |
| **From the code** | Read in the factory image (disassembly) or in the source of the custom firmware; not measured on the device |
| **Datasheet** | Stated in a vendor document |
| **Computed** | Calculated from verified values or from the code; the calculation is shown or described |
| **Inferred** | Fits everything that is known, but is not proven |
| **Not tested** | Nobody has done it on the device |

"By eye" means that a person watched the panel. Such results are Verified for what was visible,
but they have no number for the error.

**Units.** KB and MB are 1024-based and used for memory sizes. kB/s is 1000 bytes per second. A
*tick* is one period of the 108 MHz core clock, 9.26 ns.

## Methods

| Method | Used for | Resolution and limits |
|---|---|---|
| Counters in the firmware | Refresh rate, late shifts, UART errors, restarts | The refresh rate counts frames over about 1 s of the MCU clock |
| Landing probe (timer capture in the MCU) | Time from a CLK edge to the data change | 1 tick; on the MCU clock, not at the panel connector |
| SWD reads while the firmware runs | Registers, counters, latency breakdown | One read about every 1.1 ms |
| Computer clock around network requests | Latency, throughput | Includes the Wi-Fi of the computer (macOS driver) |
| Phone camera, about 30 frames/s | Picture timing and light levels of the factory firmware | About 33 ms; no absolute luminance |
| Multimeter (ANENG AN870) | Voltages, continuity | Static values only |
| By eye, also in a dark room | Picture errors, shortest visible pulse | One observer, one panel |

## Display

### Refresh rate, custom firmware

| CLK period | Brightness | Refresh rate | Conditions | Status |
|---|---|---|---|---|
| 18 (6 MHz, default) | 128 | 245 Hz | Firmware 1.0 in the MCU flash | Verified |
| 8 (13.5 MHz) | 128 | 339 Hz | Firmware 1.0 in the MCU flash | Verified |
| 18 | 128 | 235 Hz | Probe build, running from SRAM | Verified |
| 8 | 128 | 320 Hz | Probe build, running from SRAM | Verified |
| 18 | 255 | about 182 Hz, OE on for 66 % of the time | [Timing formula](../explanation/display-engine.md#refresh-rate-and-lit-time) | Computed |

The refresh rate depends on the brightness after the power cap. Code in SRAM runs slower, because
the instruction fetches and the DMA share the SRAM (Inferred).

Late shifts (a slot that begins before its data are complete): 0 in the installed firmware, also
during start-up, with and without Wi-Fi traffic (Verified). The probe build counted 536 in the
first 2 s after its start and none in the recorded runs.

### Shift clock

| Method | CLK | Result | Status |
|---|---|---|---|
| CPU writes the pins, test program | 2.7 and 3.7 MHz (2,597 and 1,859 ticks for 64 columns) | Clean picture; 132 to 172 Hz at 8 bits, depending on brightness | Verified |
| Timer and DMA, no extra edge | 10.8 MHz (period 10) | Some columns in the wrong place | Verified by eye |
| Timer and DMA, no extra edge | 13.5 MHz (period 8) | Picture shifted by one column, no bit errors | Verified by eye |
| Timer and DMA, 1 extra edge | 13.5 and 18 MHz (periods 8 and 6) | Clean, without Wi-Fi traffic | Verified by eye |
| Firmware from SRAM, period 6 | 18 MHz | About 91,000 late shifts per second, so every slot is late | Verified |
| Firmware from SRAM, period 7 | 15.4 MHz | 0 late shifts, without Wi-Fi traffic | Verified |

The first four rows come from a test program, which showed 8 bits per color with the CPU method
and 1 bit per color with the DMA method. The last two rows come from a firmware build with an
earlier order of steps in the display interrupt, at brightness 96. 18 MHz was the fastest clock
tried.

The reserve `SHIFT_X` after each shift was set with a sweep in a SRAM run: at 120 ticks about
44,000 shifts per second were late, from 130 ticks on none (Verified). The firmware uses 170.

### Visual checks

Results of `tools/panel_test.py` with firmware 1.0 in the MCU flash, at the default settings
(Verified by eye):

| Picture | Result |
|---|---|
| Black, white, red, green, and blue screens; 1-pixel grid and frame; checkerboard | Correct |
| Bit-plane bars, brightness steps from 4 to 255, dark grays | Correct |
| Row sweep, column sweep, fast bars, ghosting test | Correct; checked only with an earlier build at CLK period 8 |
| White lines on black, no Wi-Fi traffic | No flashes |
| White lines on black, with Wi-Fi flood | No flashes |

Further results:

- **All 12,288 LEDs work** (4096 × red, green, and blue). Full screens of each color were checked.
  With black data, the panel is completely dark.
- **Orientation and pins:** row address a lights image rows 31 - a and 63 - a. The first column
  that is shifted in ends at x = 63.

### Shortest visible pulse

The panel was watched in a dark room while the test program showed gray and color ramps with very
short OE pulses. The three lowest bit planes were lit for 1, 3, and 6 ticks (9, 28, and 56 ns), and
the levels of a ramp combine them.

| Color | Shortest on-time that gives visible light | Status |
|---|---|---|
| Red | about 28 ns, one pulse | Verified by eye |
| Green | about 56 ns, one pulse | Verified by eye |
| Blue | faint from about 56 ns; clear from about 85 ns, as two pulses of 28 and 56 ns | Verified by eye |

The pulse lengths are nominal timer values, not oscilloscope readings. For comparison, the
[ICN2037 datasheet V2.0][icn] gives a minimum OE pulse width of 40 ns and a minimum CLK pulse
width of 20 ns (Datasheet).

## Landing probe

The probe measures when each data word reaches the output pins, compared with the pixel clock.
What the numbers mean for the picture is explained in [Display
engine](../explanation/display-engine.md#the-landing-window).

### Method

1. The probe build (`firmware/prebuilt/fw_probe.bin`, compiled with `-DPROBE`) runs from SRAM. It
   shows its own test pattern: in every slot the data line B1 goes from low to high once, at a
   known word. The position of that word runs over shift positions 1 to 62 from slot to slot.
2. TIMER2 runs in step with TIMER3, which makes CLK. Its channel 2 captures the rising edge of B1
   on PC8.
3. The interrupt subtracts the time of the CLK edge after the request and adds one count to a
   histogram. So every slot gives one landing, in ticks.
4. Each setting is recorded without Wi-Fi traffic ("quiet") and then with a flood: about 25
   datagrams of 1 KB and about 20 requests per second, which brings 21 to 24 kB/s into the UART.

The panel takes words with a landing of 4 to p + 2 ticks, where p is the CLK period. The lower
limit was found by eye: with most landings at 3 and the rest at 4, the picture had many flashes
and an incomplete frame line. The upper limit is an estimate from the lower one. Both limits
include the constant delays of the output pins and of the timer capture.

### Results with traffic

| Run | Period / phase | CLK | Slots | Landings | Window | Outside |
|---|---|---|---|---|---|---|
| A | 8 / 0 | 13.5 MHz | 782,480 | 5 to 18 | 4 to 10 | 40,314 = 5.15 % |
| D | 8 / 0 | 13.5 MHz | 2,367,445 | 5 to 18 | 4 to 10 | 117,024 = 4.94 % |
| A | 12 / 4 | 9 MHz | 654,720 | 5 to 19 | 4 to 14 | 121 = 0.018 % |
| A | 14 / 6 | 7.7 MHz | 620,614 | 4 to 19 | 4 to 16 | 3 = 0.0005 % |
| C | 16 / 9 | 6.75 MHz | 1,709,648 | 4 to 17 | 4 to 18 | 0 |
| E | 17 / 10 | 6.35 MHz | 921,053 | 4 to 17 | 4 to 19 | 0 |
| C | 18 / 11 | 6 MHz | 1,628,237 | 4 to 17 | 4 to 20 | 0 |
| D | 18 / 12 | 6 MHz | 1,761,821 | 6 to 19 | 4 to 20 | 0 |
| **E** | **18 / 13 (default)** | **6 MHz** | **897,137** | **6 to 17** | **4 to 20** | **0** |
| C | 20 / 13 | 5.4 MHz | 1,553,851 | 4 to 16 | 4 to 22 | 0 |

Without traffic, no word was outside the window at any setting. The landings were between 5 and 11
ticks in runs A, C, D, and E.

![Two histograms of the landing time with Wi-Fi traffic. At CLK period 8, 117,024 of 2,367,445 words, 4.94 percent, land outside the accepted window of 4 to 10 ticks. At period 18, all 897,137 words land inside the window of 4 to 20 ticks.](../images/landing-histogram.svg)

The runs use different builds:

| Run | Build |
|---|---|
| A, C | Earlier order of steps in the interrupt: short on-times were timed before the next shift started |
| B | Rejected variant: display on DMA1 channel 4, clocked by TIMER4. Not in the published code |
| D, E | The published code |

Run B with traffic had 2 of 651,738 words outside at 12 / 4 and none at 14 / 6 and 16 / 8, but 71
to 78 % of its shifts were late (Computed from the CSV file).

### What the results do not prove

- **Zero is not "never".** At period 18, phases 12 and 13 place the words at the same time.
  Together they gave 0 errors in 2,658,958 samples. With 95 % confidence the error rate is below
  about 3 / 2,658,958 = 1.1 in a million words (Computed, if the samples are independent). At 245
  Hz the panel receives 3.95 million words per second, so a few single errors per second under
  flood cannot be excluded by the probe alone. By eye, none were visible.
- **The margin at the late end is small.** The latest landing at period 18 was 19, and the limit
  of 20 is an estimate.
- **The probe code changes the timing a little.** The interrupt does extra work, and the code runs
  from SRAM.
- **One panel.** The limits of other panels and the influence of temperature were not measured.

### Period and phase by eye

White lines on black, with the Wi-Fi flood, firmware in the MCU flash with adjustable phase
(Verified by eye):

| Period / phase | Usual landing (Computed) | Result |
|---|---|---|
| 8 / 0 | 5 | Most flashes |
| 10 / 2 | 5 | Flashes |
| 12 / 4 | 5 | A few pixels |
| 12 / 3 | 3 | Many flashes, frame line incomplete |
| 12 / 6 | 7 | Some |
| 14 / 6 | 5 | Fewer than 12 / 4 |
| 18 / 13 | 7 | None (test of the final firmware) |

### Raw data

[`landing-probe-summary.csv`](data/landing-probe-summary.csv), one row per recording:

| Column | Meaning |
|---|---|
| `run` | Build, see the table of runs |
| `clk_period_ticks`, `dma_phase_ticks` | CLK period; time of the DMA request after the CLK edge |
| `load` | `quiet` or `flood` |
| `seconds` | Planned length. Flood recordings run about 0.5 s longer |
| `slots` | Recorded slots = samples |
| `missed_or_double_captures` | Slots without exactly one captured edge |
| `late_shifts` | Slots that began before their shift was complete |
| `uart_rx_bytes` | Bytes received from the Wi-Fi module |
| `landing_min`, `landing_max` | Earliest and latest landing in ticks |
| `outside_4_to_period_plus_2` | Samples outside the window |

[`landing-probe-histogram.csv`](data/landing-probe-histogram.csv) has one row per landing value:
`run`, `clk_period_ticks`, `dma_phase_ticks`, `load`, `landing_after_edge_ticks`, and `slots`.
Values that did not occur are left out.

`slots / (256 × seconds)` gives the approximate refresh rate during a recording (add 0.5 s for
`flood`). It is a few percent lower than without a recording, because the interrupt also files the
samples.

### Repeat the measurement

You need the SWD connection from [Get started](../getting-started.md). The probe build uses
the custom firmware's own Wi-Fi network; join it before the second command. The MCU flash is not
changed.

```sh
python3 tools/fw_ram.py start firmware/prebuilt/fw_probe.bin
python3 tools/panel_probe.py 8:0 18:13 --quiet 10 --flood 30
python3 tools/fw_ram.py reset
```

## Wi-Fi link

The measurements with the custom firmware in this section and in [Storage](#storage) were made
with a build that ran from SRAM with the display at CLK period 8, unless a row says otherwise.
They were not repeated with the final display timing (period 18) in the MCU flash.

### Serial link between MCU and Wi-Fi module

A test program on the MCU counted datagrams of 1 KB that a computer sent at increasing rates.

| Baud rate | Best without loss | With loss | Limit | Status |
|---|---|---|---|---|
| 230400 | about 18.8 kB/s | 20.1 kB/s at 5.6 % loss | UART (23 kB/s raw) | Verified |
| 460800 | about 22 kB/s | 30.3 kB/s at 2.7 %; 32.6 kB/s at 12 % | Wi-Fi module | Verified |
| 576000, 691200 | - | - | Refused by the module | Verified |
| 921600 | - | - | UART errors, not usable | Verified |

- There were no UART errors at 230400 and 460800. The module loses the datagrams.
- Datagrams of 256 B are already lost at about 10 kB/s. The module has a limit per datagram.
- Fit for 460800 baud: one datagram costs about 8.5 ms + 22.4 µs per byte (Computed from the
  maximum rates at 256 and 1024 B). 22.4 µs is close to the time of one byte on the UART, 21.7 µs.
- The module does not store the baud rate in the form the firmware uses. After a reset it answers
  at 115200 (Verified).
- Round trip for 32 B with the test program, median / 95th percentile / maximum: 26.8 / 114 / 239
  ms at 230400 and 18.4 / 61 / 107 ms at 460800 (Verified).

### Request and reply, custom firmware

24 `INFO` requests, one every 250 ms, 460800 baud. The steps inside the MCU were read over SWD at
the same time (Verified).

| Step | Median | Range |
|---|---|---|
| Whole request and reply | 28.9 ms | 20.5 to 110.6 ms |
| Computer sends, first byte arrives on the UART | 8.9 ms | from 4.8 ms |
| MCU receives, checks, and queues the reply | 1.0 ms | |
| Reply queued, computer has it | 15.0 ms | from 13.1 ms |
| For comparison: ICMP ping to the module | about 6 ms | from 3.4 ms |

The medians of the steps do not add up to the median of the total.

### One-way flood

Datagrams of about 1 KB without replies, 460800 baud (Verified):

| Sent per second | 25 | 35 | 45 | 60 |
|---|---|---|---|---|
| Delivered to the MCU | 98 % | 91 % | 74 % | 54 % |

The ceiling is about 32 kB/s. There were no UART errors; the module drops the rest.

### Live pictures

| Content | Datagrams per frame | Requests in flight | Frames/s | Status |
|---|---|---|---|---|
| Moving 8 × 8 box | 1 | - | 28 to 32 | Verified |
| Every pixel changes (5,280 B per frame) | 5 | 2 (driver default) | 4.1 to 4.4 | Verified |
| Every pixel changes | 5 | 1 | 2.9 | Verified |
| Every pixel changes | 5 | 4 | 2.5 | Verified |
| Every pixel changes | 5 | 8 | 1.6 | Verified |

With more than 2 requests in flight the module drops datagrams, and the repetitions cost more than
the larger window gains.

### Start and stability

| What | Result | Status |
|---|---|---|
| Wi-Fi ready after the start, SRAM run | about 4 s | Verified |
| Wi-Fi ready after the first start from the MCU flash | about 16 s; cause not examined | Verified, one start |
| 100 s without traffic | 0 module restarts, 0 missed alive checks | Verified |
| UART errors, module restarts, and late shifts during the live tests | 0 | Verified |
| UART errors, lost receive data, and module restarts during the library transfers | 0 | Verified |

## Storage

Custom firmware, macOS driver, 460800 baud, items of 131,504 and 656,688 B (Verified):

| Operation | 2 requests in flight (driver default) | 1 request in flight |
|---|---|---|
| Upload to the library, with erase | 21.4 and 21.6 kB/s | 15.3 and 16.2 kB/s |
| Read back | 31.6 and 33.5 kB/s | 17.9 and 18.3 kB/s |

Single uploads in another run, with 1 request in flight (Verified):

| Item | Time |
|---|---|
| 2,260 B | 0.4 s |
| 3,524 B | 0.3 s |
| 131,504 B | 8.7 s (15.1 kB/s) |

Functional tests on the device (Verified):

- `STOP` returns to the base item. A `FILL` with a TTL of 1.5 s ends in the base item.
- With the default power cap, white at brightness 255 is shown at 128, and red stays at 255.
- Uploaded items read back byte for byte. Delete, rename, order, and replace leave the other items
  as they were.
- Base item, order, names, brightness, and CRCs are unchanged after the firmware is loaded again
  with cleared SRAM.
- With the firmware in the MCU flash: after about 5 s without power, the base item plays again,
  and the display settings and the library are still there. The reset flags of the MCU confirm the
  power-on reset.
- A new network name and password work after a restart. Holding SW1 for 3 s brings back the
  default name and password and keeps the library.

The SPI clock is 13.5 MHz. A complete read of the 16 MB SPI flash over SWD, with every block read
twice and compared, took 355 s without an error (Verified).

## Driver and software tests

These tests run on a computer without a backpack. They check the logic, not the hardware.

| Command | What it checks | Status |
|---|---|---|
| `python3 driver/ledfw.py selftest` | CRCs, frames, picture encoder and decoder, clips, playlists, upload with lost blocks | Verified |
| `python3 tests/test_sim.py` | The portable firmware code in a simulator with the real driver, through a proxy that drops 12 % and duplicates 5 % of the datagrams: library, playback, TTL, power cap, Wi-Fi settings, restart, damaged catalog | Verified |
| `python3 tests/test_tools.py` | The programs in `tools/` against a simulated OpenOCD and the firmware simulator; 33 tests | Verified |

`test_sim.py` takes an optional number as the seed for the losses (default 7). The proxy drops about
200 datagrams in a run. The exact count depends on the timing of the run, also with the same seed.

The tests pass on macOS with Python 3.9 and 3.13 and on Ubuntu 24.04 with Python 3.9 and 3.13 (Verified).

| Build | Result | Status |
|---|---|---|
| xPack GNU Arm Embedded GCC 15.2.1-1.1 | Reproduces all four prebuilt images byte for byte on macOS and on Linux (Ubuntu 24.04, x86-64) | Verified |
| `fw_flash.bin`, 17,524 B, read back from the MCU flash | Identical to the published image | Verified |

## Factory firmware

Firmware `EXYW-A#GGMJXZ#V08`, V2.7.4.

### Display figures

| What | Result | Method | Status |
|---|---|---|---|
| Color depth | 5 bits per channel | Camera: values below 8 look like 0 | Verified |
| Slot time | 63 µs (`TIMER0_CAR` = 62 at 1 MHz) | Register read over SWD | Verified |
| Refresh rate | 192 slots × 63 µs = 12.1 ms, about 83 Hz | | Computed |
| Longest lit time, step 15 | 240 of 378 µs per row = 64 % | | Computed |
| Response | Light is proportional to the 5-bit code (exponent 1.01) | Camera with a paper diffuser, checkerboard against solid fields | Verified |
| Darkest brightness step | 6.6 % of step 15 by camera; 4.8 % from the code | Camera with a paper diffuser; brightness table | Verified; Computed |

### Transfer speed and response

| What | Result | Status |
|---|---|---|
| Serial link to the module | 230400 baud (`USART1_BAUD` = 0xEA) | Verified |
| Throughput of the live window, 2 frames in flight | about 16 kB/s | Verified |
| Store one full picture as a program (7,680 B) | about 1.3 s, which is about 6 kB/s | Verified; rate Computed |
| Acknowledgement of one frame | about 55 ms + 59 µs per byte | Verified (fit) |
| Frames in flight | 2 work; 3 and more lose frames | Verified |
| Full live picture, 5 bits (7,680 B) | 0.52 to 0.63 s | Verified |
| Full live picture, 1 bit (1,536 B) | 0.11 to 0.22 s | Verified |
| Switch to a stored program | 28 to 88 ms until the picture changes | Verified |

### Start and clock

| What | Result | Status |
|---|---|---|
| First picture after the device clock has started | about 0.6 s, by camera; one power cut | Verified |
| Clock error | 1004 ppm slow (± 2 ppm), 19 readings over 1.8 h | Verified |
| Clock after power-on | Starts at 2000-01-01 00:00 | Verified |
| SW1 held for 3 s at power-on | Settings, Wi-Fi password, and program directory return to the defaults; the device ID stays if a valid record exists | Verified in the emulator, Not tested on the device |

The time from switching the power on to the first picture was not measured.

### Restoring the SPI flash

The original factory functions ran in a CPU emulator with an SPI flash that held only the fonts.
In all three cases (the rest blank, random, or zero), the first start wrote default settings, the
scan map, and the gamma tables, and the second start changed nothing. The first start made 111,105
reads (5.63 MB), 520 page programs, and 37 sector erases. Status: Verified in the emulator, Not
tested on the device.

The way back also ran in software. For the SPI flash, the firmware simulator stored a library of 1 MB or 4 MB over
a factory state, `restore_spi.py` wrote the fonts file, and the factory start code ran in the emulator
([`way_back.py`](https://github.com/aureus-magic/ledpack-factory-firmware/blob/main/verify/way_back.py)).
After 1 MB, the old settings were kept; after 4 MB, the default settings were created. For the MCU
flash, `fw_flash.py install` and `restore` ran against a simulated programmer (`tests/test_tools.py`).
Status: Verified in software, Not tested on the device.

## Electrical values

Multimeter, backpack powered by a power bank, factory firmware running (Verified):

| Point | Voltage | Note |
|---|---|---|
| J4, `3.3V` to `G` | 3.291 V | Supply of the logic |
| Panel buffer U2 (SM245), supply pin | 5.066 V | The buffers run at 5 V and receive 3.3 V signals |
| J4, JTMS (SWDIO) | 2.607 V | Static, not a switching output; cause unknown |
| J4, JTCK (SWCLK) | 0.002 V | Pulled down |
| J5, TX3 | 3.291 V | Idle level of a UART output |
| J5, RX3 | about 0 V | Floating input |

SWD with wires pressed into the holes of J4 and an ST-Link V2 clone (Verified):

| OpenOCD driver | Clock | Result |
|---|---|---|
| st-link | 480 kHz | Failed |
| st-link | 100 kHz | Works |
| Older HLA driver | 950 kHz | Works |

A wire that has moved in its hole also makes the connection fail, then at every speed.

## What was not measured

| Topic | What is missing |
|---|---|
| Current and power | No current reading with either firmware. The power cap is therefore not calibrated |
| Luminance | No reliable absolute value in cd/m². The light shares of the brightness settings are Computed |
| Signals at the panel | No oscilloscope: edges, real OE pulse width, and the set-up and hold times at the drivers are unknown |
| Upper limit of the landing window | Estimated, not found by a test |
| Refresh rate at brightness 255, duty cycle | Computed only |
| Fixed cost of a display slot (116 ticks), `LAT_ISR` (27 ticks) | Fitted and estimated |
| Power-on to first picture | Not measured with either firmware |
| Temperature, supply voltage limits, long operation | No test. This includes use outdoors and while moving |
| Wi-Fi range and behavior next to many other networks | No test |
| SPI clock of 27 MHz | Not tested |
| CLK above 18 MHz | Not tested |
| Link and storage speed at CLK period 18 | Measured at period 8 only |
| Encryption of the access point | The module is set to `AES`, taken to be WPA2-PSK (Inferred); not checked with an analyzer |
| `REBOOT` command | Tested in the simulator only |
| Second unit | All results come from one backpack |
| Return to the factory firmware | Ran in software only; see [Restoring the SPI flash](#restoring-the-spi-flash) |

## See also

- [Display engine](../explanation/display-engine.md): what the display numbers mean
- [Wi-Fi link](../explanation/wifi-link.md): where the limits of the link come from
- [Factory or custom firmware](../explanation/factory-vs-custom.md): comparison of both
- [Hardware](hardware.md)
- [Limitations](../explanation/limitations.md)

[icn]: https://www.eagerled.com/wp-content/uploads/2024/04/ICN2037_datasheet_EN_2017_V2.0.pdf

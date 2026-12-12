# Display engine

This page explains how the custom firmware turns a 64 × 64 picture into light: how the bit planes
are stored, how timers and DMA shift them out without the CPU, why the pixel clock is 6 MHz, and
how gamma, brightness, and the power cap work. The code is in
[`firmware/disp.c`](../../firmware/disp.c); the power cap is in
[`firmware/play.c`](../../firmware/play.c).

Labels such as (Verified) and (Computed) are defined in
[Measurements](../reference/measurements.md#status-labels). Statements about what the code does
have the status From the code unless marked otherwise. A *tick* is one period of the 108 MHz core
clock, 9.26 ns.

## At a glance

| Property | Value at the default settings | Status |
|---|---|---|
| Color depth | 8 bits per channel, binary code modulation | From the code |
| Pixel clock (CLK) | 6 MHz (period 18 ticks) | From the code |
| Refresh rate, brightness 128 | 245 Hz | Verified |
| Refresh rate, brightness 255 | about 182 Hz | Computed |
| Shortest on-time, brightness 255 / 128 | 48 / 24 ticks = 444 / 222 ns | From the code |
| Picture memory | 32 KB, one buffer | From the code |
| Data words outside the accepted time window, with Wi-Fi traffic | 0 of 2,658,958 | Verified |

## What the panel needs

The panel has a HUB75E interface and a 1/32 scan. At any moment only two of its 64 rows can be
lit, one in each half. The controller board repeats the same steps for each of 32 row addresses:

1. Shift 64 columns into the column drivers: six data bits per CLK pulse (R, G, and B for the
   upper row; R, G, and B for the lower row).
2. Switch the LEDs off (OE high) and copy the shifted data to the outputs (LAT pulse).
3. Set the row address on lines A to E.
4. Switch the LEDs on (OE low) for a set time.

The ICN2037BP column drivers switch each LED fully on or off. They have no brightness control per
LED ([ICN2037 datasheet V2.0][icn], Datasheet). Shades have to come from time.

### Binary code modulation

In *binary code modulation* (BCM) each of the 8 bits of a color value is one *bit plane*. Plane 0
is lit for one time unit, plane 1 for two units, and plane 7 for 128 units. The eye adds them up.
Eight planes give 256 levels from 8 on-times instead of 255 separate steps.

The drivers hold the visible data in an output latch while new data moves through the shift
register (Datasheet). So the next plane can be shifted in while the current one is lit. The
firmware depends on this overlap.

A *slot* is the time in which one plane of one row address is shown. One picture is 32 rows × 8
planes = 256 slots.

## The bit-plane buffer

```c
static uint16_t planes[32][8][64];   /* row address, bit plane, shift position: 32 KB */
```

Each 16-bit word is the complete value of the port C output register, `GPIOC_OCTL`, for one CLK
pulse:

| Bit | 0 | 1 | 2 | 3 | 6 | 7 | 8 | 4, 5, 9 to 15 |
|---|---|---|---|---|---|---|---|---|
| Signal | R2 | B2 | G1 | E | G2 | R1 | B1 | 0 |

The panel is mounted rotated, so row address `a` lights image rows 31 - a and 63 - a, and shift
position `i` is image column 63 - i (Verified).

**Why complete port words.** The alternative is a word for the set/reset register `GPIOC_BOP`,
which leaves the other pins alone but needs 32 bits. Eight planes would then take 64 KB, which is
the whole SRAM of the MCU (Computed). Writing the complete port halves the size. It works because
no pin of port C has another task: PC4, PC5, and PC9 to PC11 have no function and stay low.

**The cost: address bit E is part of the data.** Address lines A to D are on port B, but E is PC3.
Every DMA write sets it again, so each word must carry the E value of the row that is *lit while
the word is shifted*:

| Words of | Shifted while this is lit | E value |
|---|---|---|
| Row a, plane 0 | Row a - 1, plane 7 | E of row a - 1 |
| Row a, planes 1 to 7 | Row a, the plane before | E of row a |

When plane 0 of a new row is latched, the interrupt sets E itself, while the panel is dark.

## How a row is shifted

The CPU starts a shift and is then free. Three timers and one DMA channel do the rest.

```mermaid
flowchart LR
  T5["TIMER5<br/>one pulse = slot length"] -->|interrupt| ISR["Slot interrupt"]
  ISR -->|GPIO writes| PB["OE, LAT, A to D"]
  ISR -->|starts| T1["TIMER1<br/>one pulse = 65 CLK edges"]
  T1 -->|"TRGO (ITI1): gate"| T3["TIMER3<br/>period p"]
  T3 -->|"CH3, PWM mode 0"| CLK["PB9 = CLK"]
  T3 -->|"CH0 compare = request"| DMA["DMA0 channel 0"]
  MEM["planes in SRAM"] --> DMA
  DMA --> PC["GPIOC_OCTL<br/>6 data bits + E"]
```

| Block | Set-up | Task |
|---|---|---|
| TIMER3 channel 3 | PWM mode 0, period `p`, high for `h` ticks | Makes CLK on PB9. Each timer update is a rising edge |
| TIMER3 channel 0 | Compare at `ph` ticks, DMA request on | Asks for the next data word once per CLK period |
| DMA0 channel 0 | 63 transfers, 16-bit read, 32-bit write, highest priority | Copies a word to `GPIOC_OCTL` |
| TIMER1 | One pulse, trigger output = counter enabled | Gates TIMER3 (pause mode), so that it makes an exact number of edges |
| TIMER5 | One pulse, interrupt on update | Ends the slot |

TIMER3 starts one tick before its update, so the first tick of the gate is the first rising edge.
TIMER1 then closes the gate in the middle of the low phase after the last edge. The code
calculates (in ticks, integer division):

```text
h    = max(3, p / 3)                          CLK high time
stop = (63 + extra) * p + (h + p) / 2         TIMER1_CAR, end of the gate
```

At the default `p` = 18 and `extra` = 1, CLK is high for 6 ticks (56 ns) and the gate is 1,164
ticks (10.8 µs). The minimum of 3 ticks is 27.8 ns; the ICN2037 needs at least 20 ns (Datasheet).

### Why 65 edges for 64 columns

A word reaches the pins 12 or 13 ticks after its DMA request (Verified). For a short CLK period
that is later than the next edge. Instead of making the transfer faster, the firmware counts on
the delay. At longer periods, a later request keeps the same order:

1. The CPU writes word 0 to the port before the first edge.
2. The request after edge *k* asks for word *k*. It lands after edge *k* + 1.
3. Edge *k* + 2 takes word *k*.

Edges 1 and 2 therefore both take word 0, and one `extra` edge is needed. The surplus copy of
column 0 moves out of the far end of the shift register. Without the extra edge, the picture at
period 8 is shifted by one column (Verified).

## The landing window

The *landing* is the time from a CLK edge to the moment the next data word changes at the pins. It
decides whether a column is right. If a word lands too early, the edge it follows already takes
it. If it lands too late, the edge that should take it still sees the previous word. Either way a
pixel shows the data of its neighbor for one slot. Because a slot of plane 7 is long, such an
error can be a visible flash on a black background.

The panel takes a word that lands **4 to p + 2 ticks** after the edge. The lower limit was found
by eye, between 3 (wrong) and 4 (right). The upper limit is an estimate: a word that lands at 3 is
still taken by that edge, so a word at p + 3 is still taken by the next one. One tick is
subtracted for the set-up and hold time of the driver. Both limits are on the clock of the
measurement, so they include the constant delays of the output pins and of the timer capture.

![Timing diagram of one data word at CLK periods 8 and 18. The DMA request follows the first CLK edge and the word lands after the second edge. At period 8 the accepted window is 6 ticks wide and a word that is delayed by 8 ticks misses it. At period 18 the window is 16 ticks wide and the delayed word still fits.](../images/shift-timing.svg)

The request phase `ph` places the landing inside this window:

```text
landing = ph + 13 - p    for an even p and an even ph
landing = ph + 12 - p    for an even p and an odd ph
```

The landing moves in steps of 2 ticks (Verified), probably because the DMA accepts requests only
on every second tick (Inferred). With an odd period, the landing alternates between two values.
When `ph` is automatic, the firmware chooses:

| CLK period | Automatic `ph` | Usual landing |
|---|---|---|
| 18 to 64 | p - 5 | 7 to 8 ticks at an even period |
| 8 to 17 | p - 7 | 5 to 6 ticks at an even period |
| 6, 7 | 0 | 7, 6 ticks (Computed) |

### What Wi-Fi traffic does

The serial link of the Wi-Fi module is received by DMA0 channel 5, one transfer per byte. Both
channels share one DMA controller. The display channel has the higher priority, but priority
decides only which *waiting* request goes next. A transfer that has started is finished first, and
the display word waits for up to about 8 ticks.

The effect depends on the CLK period, because a display transfer also keeps the DMA busy for about
8 ticks (Inferred from the second group of landings, 8 ticks after the first):

- **Period 8:** the display uses all of the DMA time. A delay cannot be made up, so it stays until
  the end of the row. Most words after the collision land 13 to 14 ticks after their edge, outside
  the window of 4 to 10.
- **Period 18:** about 10 of 18 ticks are free. The delay is gone after a word or two, and a word
  that is 8 ticks late lands at 15 to 16, inside the window of 4 to 20. The latest landing
  recorded was 19.

A calculation confirms the first case. During the measurement 22.3 kB/s arrived. The probed words
sit on average at shift position 30.7, which is 245 ticks or 2.27 µs after the start. The chance
that a byte arrives in that time is 22,300 × 2.27 µs = 5.1 % (Computed). Measured: 4.94 %
(Verified).

![Two histograms of the landing time with Wi-Fi traffic. At CLK period 8, 117,024 of 2,367,445 words, 4.94 percent, land outside the accepted window of 4 to 10 ticks. At period 18, all 897,137 words land inside the window of 4 to 20 ticks.](../images/landing-histogram.svg)

### Why 6 MHz

| CLK period | CLK | Words outside the window under traffic | Refresh at brightness 128 | Status |
|---|---|---|---|---|
| 8 | 13.5 MHz | 4.94 % | 339 Hz | Verified |
| 12 | 9 MHz | 0.018 % | 295 Hz | Verified; refresh Computed |
| 14 | 7.7 MHz | 0.0005 % | 276 Hz | Verified; refresh Computed |
| 16 | 6.75 MHz | 0, but the earliest words land on the limit of 4 | 260 Hz | Verified; refresh Computed |
| **18** | **6 MHz** | **0, landings 6 to 19 in a window of 4 to 20** | **245 Hz** | Verified |
| 20 | 5.4 MHz | 0, but the earliest words land on the limit of 4 | 232 Hz | Verified; refresh Computed |

Period 18 is the shortest period in this table that leaves room on both sides of all measured
landings: 2 ticks at the early end and 1 at the late end. At period 16 the landings were 4 to 17
in a window of 4 to 18. One phase step later they would reach 19, outside the window (Computed).

Period 18 costs 28 % of the refresh rate compared with period 8. At 245 Hz the panel is still
refreshed about three times as often as with the factory firmware (about 83 Hz, Computed). By eye,
the same test picture shows many faint flashes at period 8 under traffic and none at period 18
(Verified). The rows for 12, 14, 16, and 20 come from builds with an earlier order of steps in the
interrupt. The landings at period 20 were recorded with `ph` = 13. The automatic value is now 15,
which moves them 2 ticks away from the early limit (Computed). All data, including the limits of
this evidence, are in [Measurements](../reference/measurements.md#landing-probe).

### Alternatives

| Alternative | Result | Not used because |
|---|---|---|
| Period 8 (13.5 MHz) or 6 (18 MHz) | Clean without Wi-Fi traffic (Verified) | Period 8 flashes under traffic. Period 6 leaves even less time, and it makes every slot late when the code runs from SRAM (Verified) |
| Pause the receive DMA during a shift | 43 UART errors during one module start (Verified) | A byte that arrives in the pause raises no new DMA request, and the next byte overwrites it |
| Display on DMA1 channel 4, clocked by TIMER4 | 2 instead of 121 words outside the window at period 12 (Verified) | DMA1 cannot keep up at period 8, the longer set-up makes slots late, and the gain over period 18 is about 3 % refresh |
| CLK written by DMA after the data | Order is guaranteed | Two transfers per column need a period of 16 or more (Computed), which is no better than period 18 |
| CPU writes the pins | 2.7 to 3.7 MHz (Verified) | 132 to 172 Hz at 8 bits, and the CPU is busy during each shift |

## Slot timing

TIMER5 ends each slot. Its interrupt has the highest priority and does the following:

```mermaid
flowchart TD
  A["OE off"] --> B["LAT pulse, address A to D"]
  B --> C{"new row?"}
  C -->|yes| D["set E, wait 1 us dark"]
  C -->|no| E["OE on, start TIMER5"]
  D --> E
  E --> F{"on-time"}
  F -->|"below 160 ticks"| G["wait, OE off, start next shift"]
  F -->|"160 ticks to about one shift"| H["start next shift, wait, OE off"]
  F -->|longer| I["start next shift, return with OE on"]
```

The 1 µs of darkness (`DEAD`, 108 ticks) gives the row drivers time to change rows.

### The three kinds of slots

The on-time of plane *b* is

```text
on[b] = (unit << b) * brightness / 255        unit = 48 ticks by default
```

The next shift needs `sh = stop + SHIFT_X` ticks. `SHIFT_X` = 170 covers the code that starts the
shift and the end of the DMA transfer. The firmware compares the two:

| Case | Condition | Who ends the on-time | TIMER5 value `len[b]` |
|---|---|---|---|
| Short | on < 160 (`SOLO`) | The interrupt, *before* it starts the shift | on + sh |
| Medium | 160 ≤ on ≤ sh + 27 | The interrupt, while the next plane shifts | max(on + 32, sh) |
| Long | on > sh + 27 | The next interrupt | on - 27 |

- **Why short pulses come first.** Starting a shift takes up to 172 ticks of code in the probe
  build (Verified) and less in the normal build, which skips the work for the probe (Inferred). An
  on-time below about 160 ticks would be over before the code could switch OE off.
- **Why medium pulses overlap the shift.** The alternative is to time them first, like the short
  ones. That gives 319 instead of 339 Hz at period 8 (Verified), and 223 instead of 245 Hz at
  period 18 (Computed). In the probe build, which is slower, it was 217 instead of 235 Hz at
  period 18 (Verified).
- **Why long pulses lose 27 ticks.** `LAT_ISR` = 27 is the estimated time from the timer event to
  the OE write in the next interrupt. It was not measured, so the weight of the long planes can be
  off by a few ticks.

If a shift is not finished when its slot begins, the firmware adds one to the counter `late`. In
the measurements of the installed firmware it stayed at 0 (Verified).

### Refresh rate and lit time

The frame time follows from the slot lengths:

```text
row     = 108 + sum over b of (len[b] + c)    ticks
refresh = 108,000,000 / (32 * row)            Hz
```

`c` is the fixed cost of one slot: interrupt entry, latch, address, and timer restart. It is
fitted, not measured directly. The two measured refresh rates, at periods 18 and 8, give 115 and
116 ticks, so one value explains both. With `c` = 116, the default settings give:

| Plane | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | Sum |
|---|---|---|---|---|---|---|---|---|---|
| On-time at brightness 128 | 24 | 48 | 96 | 192 | 385 | 771 | 1,542 | 3,084 | 6,142 |
| Kind | short | short | short | medium | medium | medium | long | long | |
| `len` | 1,358 | 1,382 | 1,430 | 1,334 | 1,334 | 1,334 | 1,515 | 3,057 | 12,744 |

One row takes 108 + 12,744 + 8 × 116 = 13,780 ticks = 127.6 µs, so the refresh rate is 244.9 Hz
(Computed). The *lit time* is the share of the time in which OE is on: 6,142 / 13,780 = 44.6 %
(Computed). Because of the 1/32 scan, each single LED gets 1/32 of that, 1.4 %.

The first six planes all take about one shift time, although together they carry only a quarter of
the light. This is why the CLK period matters for the refresh rate, and why more planes or a
faster refresh would have to come out of the lit time.

In the same calculation, the interrupt waits 1,516 ticks per row for the short and medium pulses.
That is 11 % of the CPU time, in addition to the fixed cost.

## Gamma

The eye is more sensitive to differences in dark tones than in bright ones, and image files are
encoded for that. A panel that shows the values linearly looks washed out. With gamma on (the
default), the firmware converts each channel through a 256-entry table:

```text
lut[v] = (v * v * (1020 + v) + 162562) / 325125
```

This is 0.8 x² + 0.2 x³ in integer arithmetic. It stays within 2 levels of the rounded curve 255 ×
(v / 255)^2.2 and needs no floating-point code (Computed).

| Input | 0 to 12 | 13 to 21 | 32 | 64 | 96 | 128 | 160 | 192 | 224 | 255 |
|---|---|---|---|---|---|---|---|---|---|---|
| Shown level | 0 | 1 | 3 | 14 | 32 | 58 | 93 | 137 | 192 | 255 |

The cost: 256 input values become 186 different levels, and inputs 0 to 12 are black (Computed).
Dark gradients show steps. Ten bit planes would reduce that. They need 40 KB of buffer, and at the
same refresh rate plane 0 would be a quarter as long: 56 ns at brightness 128 (Computed), where
blue light is only faint.

A change of the gamma setting applies to pixels drawn afterwards. If the base item is showing, the
`disp` command therefore starts it again.

## Brightness

Brightness (0 to 255) scales the on-time of every plane. The picture data do not change, so no
color levels are lost in the calculation, but there are two side effects.

**Very short pulses stay dark.** Visible light needs an on-time of about 28 ns for red, 56 ns for
green, and 85 ns for blue, which is faint from 56 ns (Verified by eye on one panel, see
[Shortest visible pulse](../reference/measurements.md#shortest-visible-pulse)). Plane 0 falls below
these values at a brightness of about 16, 32, and 49 (Computed). Below that the darkest tones
disappear, blue first, and grays get a color tint. Below brightness 6, plane 0 has an on-time of 0.

**Light is not proportional to the setting.** A lower brightness shortens the lit time, but the
short slots keep their length of one shift. The frame gets shorter, the refresh rate rises, and
the share of lit time falls more slowly than the setting (all values Computed, period 18, white
picture):

| Brightness | 255 | 192 | 128 | 96 | 64 | 32 | 16 |
|---|---|---|---|---|---|---|---|
| Refresh rate (Hz) | 182 | 209 | 245 | 261 | 280 | 284 | 284 |
| Lit time | 66.1 % | 57.0 % | 44.6 % | 35.6 % | 25.4 % | 12.9 % | 6.4 % |
| Light relative to 255 | 100 % | 86 % | 67 % | 54 % | 38 % | 20 % | 10 % |

## Power cap

A white picture at full brightness draws the most current. The *power cap* lowers the brightness
of bright pictures and leaves dark ones alone.

`disp.c` keeps a running sum of all shown levels (after gamma). `disp_load()` scales it to 0 to
65,535, where 65,535 means all LEDs at level 255. After a change of the picture, `play.c` limits
the brightness:

```text
brightness <= cap * 65535 / load              cap = 128 by default, 255 = off
```

| Picture at brightness 255, cap 128 | Load | Limit | Brightness used |
|---|---|---|---|
| All white | 65,535 | 128 | 128 (Verified) |
| All yellow (two channels) | 43,690 | 192 | 192 (Computed) |
| All red (one channel) | 21,845 | 384 | 255 (Verified) |

The cap also applies to brightness values sent with a single command. Know its limits:

- **The default is a choice.** It is not calibrated with a current measurement. The current of the
  backpack with this firmware was not measured.
- **It limits share × brightness, not current.** Because light is not proportional to brightness
  (see the table above), an all-white picture at brightness 128 still has 67 % of the average
  light of brightness 255, not 50 % (Computed). A lower `pcap` value gives more safety for a weak
  power bank.
- **It reacts after the change.** The firmware checks the load at most once every 40 ms. With fast
  live pictures, a bright frame can be shown for up to about 40 ms with the limit of the frame
  before.

## Drawing and tearing

`disp_pixel()` writes the eight bits of each channel directly into the planes that the DMA reads.
There is no second buffer: two 32 KB buffers would take the whole SRAM. While a new picture is
drawn, the panel can show parts of the old and the new one. This is called *tearing*. The factory
firmware avoids it with a double buffer, which fits because its frames have 5 bit planes and take
only 7,680 bytes.

## Comparison with the factory method

| Aspect | Factory firmware | Custom firmware | Consequence |
|---|---|---|---|
| Shifting | CPU in the TIMER0 interrupt, CLK by GPIO | TIMER3 and DMA | The CPU is free during long slots; in return, DMA collisions must be controlled |
| Bits per channel | 5 (32 levels) | 8 (256 levels, 186 after gamma) | Finer steps |
| Slots | 6 per row (the top plane is shown twice), all 63 µs | 8 per row, length depends on the on-time | A short plane takes 13 to 14 µs instead of 63 µs (Computed) |
| Refresh rate | about 83 Hz (Computed) | 245 Hz at brightness 128 (Verified) | Less flicker, also for cameras (Inferred) |
| Lit time at the highest brightness | 64 % (Computed) | 66 % (Computed), 45 % for all white with the default power cap | Similar maximum light without the cap |
| OE off | SysTick interrupt | Slot interrupt | |
| Buffers | Double, swapped between frames | One | The factory firmware does not tear |

Unless marked otherwise, the factory column has the status From the code. Details are in [Factory
firmware](../reference/factory-firmware.md).

## Change the timing

You can change the settings over Wi-Fi without building the firmware:

```sh
python3 driver/ledfw.py cfg
python3 driver/ledfw.py disp --period 20
python3 driver/ledfw.py disp --period 18 --save
```

| Option | Range | Default | Effect |
|---|---|---|---|
| `--period` | 6 to 64 | 18 | CLK period in ticks |
| `--extra` | 0 to 3 | 1 | Extra CLK edges per shift. Other values than 1 shift the picture |
| `--unit` | 8 to 250 | 48 | On-time of plane 0 at brightness 255, in ticks |
| `--gamma` | 0, 1 | 1 | Gamma curve off or on |
| `--pcap` | 1 to 255 | 128 | Power cap, 255 = off |

Without `--save`, the change is lost at the next start. Periods below 18 can flash while Wi-Fi
data arrive. Only `unit` = 48 and `extra` = 1 were used in the measurements of the final firmware.

## See also

- [Measurements](../reference/measurements.md): all numbers with methods and limits
- [Wi-Fi link](wifi-link.md): where the DMA traffic comes from
- [Design decisions](design-decisions.md): the choices across the whole firmware
- [Custom firmware reference](../reference/custom-firmware.md): memory maps, interrupts, constants
- [Limitations](limitations.md)

[icn]: https://www.eagerled.com/wp-content/uploads/2024/04/ICN2037_datasheet_EN_2017_V2.0.pdf

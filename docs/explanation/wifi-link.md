# The Wi-Fi link

This page explains how a command gets from your computer or controller to the panel, why the
custom firmware uses the Wi-Fi module the way it does, and what limits the speed. The commands are
in the [protocol reference](../reference/protocol.md). The methods and conditions of the
measurements are in [Measurements](../reference/measurements.md), and the meaning of Verified,
From the code, Datasheet, Computed, and Inferred is in
[Status labels](../reference/measurements.md#status-labels).

In short:

- The Wi-Fi module is a separate computer with its own firmware. The MCU controls it with text
  commands ("AT commands") over a serial line.
- The module, not the MCU, sets the speed limit: about 22 kB/s without loss, and about 32 kB/s at
  most.
- The module drops datagrams silently when it gets too many. The protocol therefore answers every
  request, and the driver keeps at most two requests in flight.

The speeds and round-trip times on this page come from test programs and from a build that ran from
SRAM with the display at CLK period 8. They were not repeated with the installed firmware at
period 18.

## The path of a packet

```mermaid
flowchart LR
  PC["Computer or controller"] -- "Wi-Fi, UDP 9090" --> MOD["Wi-Fi module AFW121T"]
  MOD -- "UART 460800 baud" --> DMA["DMA0 channel 5"]
  DMA --> RING["Receive ring 4 KB"]
  RING --> PARSE["Parser, main loop"]
  PARSE --> PROTO["Protocol handler"]
  PROTO --> PANEL["Display buffer"]
  PROTO --> FLASH["SPI flash"]
  PROTO --> TXR["Transmit ring 2 KB"]
  TXR -- "UART interrupt" --> MOD
```

The module is an AFW121T from 99IOT with a Realtek RTL8710BX chip and the AT firmware
`v99AF121.20190423.A` (Verified). It handles the radio, the encryption, DHCP, IP, and UDP. The MCU
sees only the content of each datagram, wrapped in a line of text:

```text
RSP:0,UDP,192.168.43.100,54321,16,<16 bytes>\r\n
```

The fields are the socket number, the type, the address and port of the sender, and the length.
The MCU answers to the same address and port:

```text
AT+NWKUDPSEND=0,192.168.43.100,54321,10,<10 bytes>\r\n
```

The wrapper costs about 38 bytes for each request and about 42 bytes for each reply (Computed from
the two lines). Both directions carry binary data: the length decides where the data ends, so the
data can hold any byte value, line ends included.

The commands are described in the module maker's documents "AT+ Command, LED control card, V1.6"
([99iot/formal-specification](https://github.com/99iot/formal-specification)) and "AFW12xT(P) AT+
Command V2.0" ([99iot/Data-book](https://github.com/99iot/Data-book)), both in Chinese. The form
`AT+NWKCUDP=<port>` is the one of the LED control card document.

### Receiving

The UART receiver does not interrupt the processor. DMA0 channel 5 writes each byte into a ring of
4,096 bytes, and the main loop reads the ring when it has time.

| Reason | Detail |
|---|---|
| The display has the highest interrupt priority | A byte arrives every 21.7 µs at 460800 baud (Computed: 10 bits / 461,538 baud). With DMA no byte depends on how fast an interrupt is served |
| The main loop can be away for a long time | Erasing 64 KB of SPI flash takes 0.3 s typical and 1.2 s at most (Datasheet, GD25Q127C) |

The ring fills in 89 ms when the line is busy without a pause (Computed: 4,096 bytes × 21.7 µs).
That is shorter than an erase, so the ring alone cannot protect an upload. The limit on requests
in flight does: two requests with 1,024 bytes of data take 2 × 1,078 = 2,156 bytes in the ring,
wrappers included (Computed).

If the DMA overtakes the parser, the firmware notices it by a byte counter, skips to fresh data,
and searches for the next `RSP:`. The CRC of the protocol rejects everything that was cut. The
firmware counts such events; the counter stayed at 0 in the upload tests (Verified).

The price of the DMA is paid by the display: the two share one DMA controller, and a receiving
UART delays the pixel data. This is the reason for the 6 MHz panel clock. See
[The display engine](display-engine.md).

### Sending

Replies go into a ring of 2,048 bytes, and the transmit interrupt of USART1 moves one byte at a
time to the UART. The interrupt has a lower priority than the display. The ring copies the data,
so the next request can be handled while the reply is still leaving. When the ring is full, the
main loop waits up to 200 ms for space and then drops the rest (From the code).

## Starting the module

The module forgets the baud rate at every reset, so each start runs the whole sequence (From the
code):

| `net` state | Step | Continues when | Gives up after |
|---|---|---|---|
| 0 reset | PA8 low: the module is in reset | 500 ms have passed. Then PA8 goes high and the UART is at 115200 baud | |
| 1 boot | Wait for the text `AT COMMAND READY` | 250 ms after the text, or 3,000 ms without it. Then `AT+UARTBAUD=460800,8,1,0,0,0` | |
| 2 baud | Wait until the last byte has left, then switch the MCU to the new rate | The transmitter is empty | 500 ms |
| 3 check | Wait for `OK` at the new rate; `AT` every 300 ms | `OK`. Then `AT+WLMODE=2` (access point only) | 4 times `AT`, 1.5 s |
| 4 mode | Wait for `OK` | `OK`. Then `AT+WLAPPARAM=<name>,AES,<password>` | 3 s or `ERROR` |
| 5 access point | Wait for `OK` | `OK`. Then `AT+NWKCUDP=9090` | 8 s or `ERROR` |
| 6 socket | Wait for a line with `ID` | The socket exists | 3 s or `ERROR` |
| 9 ready | Datagrams are handled | | See [Is the module alive](#is-the-module-alive) |

```mermaid
stateDiagram-v2
  [*] --> Reset
  Reset --> Boot: 500 ms
  Boot --> Baud: module ready
  Baud --> Check: rate switched
  Check --> Mode: OK
  Mode --> AccessPoint: OK
  AccessPoint --> Socket: OK
  Socket --> Ready: socket number
  Baud --> Reset: time out
  Check --> Reset: time out
  Mode --> Reset: error or time out
  AccessPoint --> Reset: error or time out
  Socket --> Reset: error or time out
  Ready --> Reset: 10 checks missed or new name
```

Three decisions behind this sequence:

- **Wait for the text, not for a fixed time.** The module reports `AT COMMAND READY` about 460 ms
  after a reset (Datasheet, AFW12xT AT+ Command V2.0). The factory firmware waits a fixed 3,000 ms
  and then another 1,200 ms after the baud command (From the code). Together with the reset, that
  is 4.7 s before its first Wi-Fi command. The custom firmware gets there after about 1.2 s
  (Computed: 500 + 460 + 250 ms).
- **Access point only.** The factory firmware uses mode 3, access point and station together, to
  reach a cloud server. The custom firmware uses mode 2. From then on the backpack joins no other
  network and has no connection to the Internet.
- **Fall back to slower rates.** After 3 failed starts in a row the firmware uses 230400 baud, and
  after 6 it keeps the module's own 115200 baud. A module that does not accept 460800 baud
  therefore still works, only slower.

The Wi-Fi is ready about 4 s after the start (Verified, with the firmware running from SRAM). In
the first start after installing it into the MCU flash it took about 16 s; the cause is not known.
The panel does not wait: the base item shows while the module is still in reset (From the code).

The module keeps station data of its own. After a reset it can start as a station and try to join
the network that the factory firmware saved, until `AT+WLMODE=2` arrives a few hundred
milliseconds after the module is ready (the start as a station is Verified with a test program,
the duration is Computed from the code).

The test image `fw_test.bin` uses a shorter way: the factory firmware has already started the
access point, so the custom firmware takes the running module over and changes only the baud rate.
The network name and password stay those of the factory firmware. If the custom firmware has to
restart the module later, it uses its own settings, and the network comes back as `LEDPACK-xxxx`
(Verified). INFO always reports the name in the settings of the custom firmware.

## Why 460800 baud

| Baud | Raw rate | Best rate without loss, 1 KB datagrams | What limits it |
|---|---|---|---|
| 230400 (factory firmware) | 23 kB/s | About 18.8 kB/s | The serial line |
| **460800** | 46 kB/s | About 22 kB/s | The module |
| 576000, 691200 | 58 and 69 kB/s | | The module refuses them |
| 921600 | 92 kB/s | | Many UART errors, unusable |

The raw rates are Computed (10 bits for each byte), the rest is Verified. The module's documents
allow 921600 baud, but on the tested unit it did not work.

The higher rate also shortens the round trip. A test program that echoes 32-byte datagrams gave
(Verified):

| Baud | Median | 95 % of the replies within | Maximum |
|---|---|---|---|
| 230400 | 26.8 ms | 114 ms | 239 ms |
| 460800 | 18.4 ms | 61 ms | 107 ms |

The MCU runs the UART at 54 MHz / 117 = 461,538 baud, 0.16 % above the nominal rate (Computed).

The setting is not stored in the module: a reset returns it to 115200 baud (Verified). If you
restore the factory firmware, it therefore finds the module at the rate that it expects.

## Why UDP with one reply for each request

- **UDP fits the tasks.** A live picture or a brake light needs the newest state, not a stream
  that stops for a lost packet. The packet borders of UDP are also the borders of the commands, so
  the firmware needs no reassembly.
- **The module offers only AT sockets.** A web server or another protocol would have to run on the
  MCU, through the same serial line.
- **The reply shows that the request arrived.** The module drops datagrams without any message to
  the MCU or to the sender. Without a reply, nobody would notice.
- **The reply sets the pace.** A client that waits for replies cannot overrun the module or the
  ring.

### Loss and repetition

The client sends a request again when no reply comes. Either the request or the reply can be lost,
and the client cannot tell which. The firmware therefore remembers its last reply: a repetition
with the same sender, sequence number, and command gets the stored reply, and the action is not
done twice. Without this rule a repeated DEL would report "not found" although the first one
worked.

One remembered request is enough for commands that are sent one at a time. Uploads use two in
flight, so their commands carry their own protection: each block has its offset, a repeated block
is answered without being written, and a block after a gap is answered with the offset where the
client must continue.

The driver waits 0.3 s before the first repetition and then twice as long each time, up to 2 s,
about 10 s in all. The long end is there for the flash: an erase of 64 KB can keep the backpack
silent for up to 1.2 s.

A command that is repeated anyway, such as a brake light, does not need replies. A flag switches
them off.

### Two requests in flight

| Requests in flight | 1 | 2 | 4 | 8 |
|---|---|---|---|---|
| Live pictures, every pixel changes (frames/s) | 2.9 | 4.4 | 2.5 | 1.6 |
| Upload (kB/s) | 15.3 to 16.2 | 21.4 to 21.6 | | |
| Read back (kB/s) | 17.9 to 18.3 | 31.6 to 33.5 | | |

All values are Verified; empty cells were not measured.

With one request in flight the line is idle while the reply travels. With two, the next request is
already in the ring when the first one is done. With more, the module drops datagrams, and every
loss costs a wait of at least 0.3 s.

Only the oldest request is repeated. The backpack works in the order of arrival, so the others are
probably waiting behind it, for example behind an erase. Repeating all of them could overflow the
4 KB ring.

## Where the time goes

An INFO request and its reply, 24 tries (Verified):

| Part | Median |
|---|---|
| Computer sends, the MCU sees the first byte | 8.9 ms |
| The MCU receives the rest, handles the request, and queues the reply | 1.0 ms |
| Reply queued, the computer has it | 15.0 ms |
| **Whole round trip** | **28.9 ms** (minimum 20.5, maximum 110.6) |

The medians of the parts do not add up to the median of the whole, because each one is taken from
its own 24 values.

The serial line needs about 1.0 ms for this request and 2.1 ms for the reply (Computed: 46 and 99
bytes). An ICMP ping to the module takes about 6 ms, 3.4 ms at best (Verified). Most of the time
is therefore spent in the AT firmware of the module, above all when it sends (Inferred). The
module's documents name no command for a shorter delay. They describe a sleep mode
(`AT+WLTICKPS`), which the firmware never switches; whether it affects the delay is Not tested.

For a controller that sends FILL without waiting for a reply, the first line of the table matters
most: the command reaches the MCU about 9 ms after it was sent. The time until the light of the
panel changes was not measured.

## Throughput ceiling

Datagrams sent in one direction, without replies, at 460800 baud fit this formula (Computed, a fit
to the measured rates for 256-byte and 1,024-byte datagrams):

```text
time for each datagram = 8.5 ms + 22.4 µs × bytes
```

`bytes` is the length of the datagram without the wrapper. The second part is almost exactly the
time of a byte on the serial line, 21.7 µs. The first part contains the wrapper, about 0.8 ms
(Computed), and the work of the module for each datagram (Inferred).

| Datagram | Time | Datagrams per second | Data rate |
|---|---|---|---|
| 16 B (a FILL) | 8.9 ms | 113 | 1.8 kB/s |
| 256 B | 14.2 ms | 70 | 18 kB/s |
| 1,024 B | 31.4 ms | 32 | 32.6 kB/s |

These are ceilings at which datagrams already get lost. The line for 16 B is an extrapolation. The
loss begins earlier; 256-byte datagrams were already lost at about 10 kB/s, which is 40 per second
(Verified):

| Sent, 1 KB datagrams | Delivered |
|---|---|
| 25 per second | 98 % |
| 35 per second | 91 % |
| 45 per second | 74 % |
| 60 per second | 54 % |

The MCU reported no UART errors during these tests, so the datagrams were lost before the serial
line.

Consequences for the design:

- **Large datagrams.** The fixed 8.5 ms make small blocks expensive. Uploads use 1,024 bytes of
  data, and LIVE datagrams hold up to 1,100 bytes. That is below the largest frames of the factory
  app (about 1,160 bytes), which the module is known to carry.
- **Send less.** A changed 8 × 8 box fits into one datagram of 62 bytes: 28 to 32 frames/s. A
  picture in which every pixel changes takes 5 datagrams and 5,280 bytes: 4.1 to 4.4 frames/s
  (Verified). See [Data formats](../reference/data-formats.md).
- **Store and play.** An animation in the library plays from the SPI flash and does not use the
  link.

An upload reaches 21.4 to 21.6 kB/s, which is close to the loss-free limit of the module, although
it includes the replies, the erasing, and the writing.

Alternative: LIVE with a reply only for the last datagram of a frame. Estimated gain: 5 to 15 %.
Not used, because the module loses datagrams at the rates that would bring the gain, and one loss
costs the whole frame.

## Is the module alive

The factory firmware resets the module when a start step or its cloud connection fails. The custom
firmware has no cloud connection, so it checks the module itself (From the code):

- After 15 s without sending anything, it sends `AT`.
- Without an `OK` it repeats the `AT` every second. After 10 misses it restarts the module. A dead
  module is therefore noticed about 25 s after the last reply (Computed).
- UART errors start the same check at once. A module that has restarted by itself talks at 115200
  baud, and that shows up as UART errors at 460800 baud.

Ten misses are a wide margin: a healthy module answered within 0.3 s, also after a long idle time
(Verified). A restart of the module disconnects every client, so a false alarm costs more than a
few seconds of delay. In 100 s without traffic there were no misses and no restarts (Verified).

A restart of the module does not touch the picture. The panel keeps playing.

## Security

The Wi-Fi password is the only protection. Everybody who has joined the network can send every
command.

| Point | Detail | Status |
|---|---|---|
| Encryption | The firmware asks the module for the type `AES` with a password of 8 to 63 characters. This is taken to be WPA2-PSK; it was not checked with a Wi-Fi analyzer. The module's documents do not name a WPA version, and they describe this type as WEP | Inferred |
| Default password | `12345678`, the same as in the factory firmware and publicly known. Change it with `python3 driver/ledfw.py wifi NAME` | Verified |
| No login in the protocol | A member of the network can change the picture, delete the library, or change the Wi-Fi name and password | From the code |
| The CRC | Protects against damaged data, not against a sender with bad intentions. The same is true for the magic words of FORMAT and REBOOT | From the code |
| Reading the password | No command returns it, only its length. It never appears in the debug data of the firmware | From the code |
| Storage | The password is in plain text in the SPI flash, and it crosses the board in plain text on the serial line | From the code |
| Changing the password | The new password travels in plain text inside the encrypted network. Everybody who has joined that network could record it | Inferred |
| Button SW1 | Holding it for 3 s brings back the default name and password. Somebody who can reach the board can get in | Verified |
| Firmware | No command can write to the MCU flash. A member of the network cannot replace the firmware | From the code |
| Internet | The backpack is an access point only, without a route to another network. After a reset, the module can act as a station until it gets the mode command, see [Starting the module](#starting-the-module) | From the code |

The worst that a member of the network can do is change the picture and the settings, empty the
library, and lock you out with a new password, which SW1 reverses. If that is not acceptable for
your use, do not rely on this firmware. Choose a long password in every case.

## What is not known

- The cause of the 16 s start after installing.
- How many stations the access point accepts at the same time.
- The range of the radio, and the behavior in places with many other networks.
- Whether other versions of the module's AT firmware behave the same. Everything was measured on
  one unit.

## See also

- [Protocol reference](../reference/protocol.md)
- [The display engine](display-engine.md)
- [Design decisions](design-decisions.md)
- [Factory firmware and custom firmware compared](factory-vs-custom.md)
- [Control the panel from your own hardware](../how-to/control-from-your-own-hardware.md)

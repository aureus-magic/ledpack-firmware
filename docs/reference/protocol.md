# Protocol reference

This page describes the UDP protocol of the custom firmware (version 1.0): packets, status codes,
limits, and every command. The formats of pictures, clips, and playlists are in
[Data formats](data-formats.md). The protocol of the factory firmware is different and is
described in the
[first repository](https://github.com/aureus-magic/led-space-wifi-backpack/blob/main/docs/reference/protocol.md).

Unless a table says otherwise, the facts are **From the code** (`proto.c`, `store.c`, `play.c`,
`wifi.c`) and **Verified** with the simulator. The column "Device test" shows what also ran on a
backpack. The meaning of the labels is in [Status labels](measurements.md#status-labels).

## Network

| Item | Value | Status |
|---|---|---|
| Network | Access point of the backpack, 2.4 GHz. Default name `LEDPACK-xxxx`, default password `12345678` | Verified |
| Address | `192.168.43.1`, UDP port 9090 | Verified |
| Client address | From the DHCP server of the Wi-Fi module | Verified |
| Client port | Any. The reply goes to the address and port that the request came from | Verified |
| Broadcast | Whether the backpack accepts datagrams sent to a broadcast address is not known | Not tested |
| Direction | The backpack sends only replies, never a datagram of its own | From the code |
| Access control | The Wi-Fi password. The protocol has no login. See [Security](../explanation/wifi-link.md#security) | From the code |

The test image `fw_test.bin` keeps the network name and password of the factory firmware, and it
cannot write to the SPI flash. FORMAT, BASE, WIFI, and the `save` options return status 6. The
library commands return status 9 as long as the SPI flash holds no library of the custom firmware.

## Packet layout

One datagram carries one request or one reply. All numbers are little-endian.

| Offset | Size | Request | Reply |
|---|---|---|---|
| 0 | 2 | `4c 50` (`LP`) | `4c 50` |
| 2 | 1 | Command | Command + 0x80 |
| 3 | 1 | Flags. Bit 0: no reply. Other bits: write 0, the firmware ignores them | [Status](#status-codes), 0 = OK |
| 4 | 2 | Sequence number, chosen by the client | The sequence number of the request |
| 6 | 2 | Length *n* of the payload | Length *n* of the payload |
| 8 | *n* | Payload | Payload |
| 8 + *n* | 2 | CRC-16 of the bytes 0 to 7 + *n* | CRC-16 of the bytes 0 to 7 + *n* |

The CRC is CRC-16/CCITT-FALSE: polynomial 0x1021, start value 0xFFFF, no reflection, no final XOR.
The CRC of the ASCII text `123456789` is 0x29B1. In Python: `binascii.crc_hqx(data, 0xFFFF)`.

The backpack drops a datagram without a reply when:

- it is shorter than 10 bytes or longer than 1,460 bytes;
- it does not begin with `LP`;
- its length is not exactly 10 + *n*;
- the CRC is wrong.

Dropped datagrams that reach the protocol code are counted in the field `bad` of
[INFO](#info-0x01). A datagram longer than 1,460 bytes is discarded before that and is not counted
there.

### Example

FILL: red, brightness 255, TTL 300 ms, sequence number 3. Lines with `>` are requests, lines with
`<` are replies.

```text
> 4c 50 03 00 03 00 06 00 ff 00 00 ff 2c 01 92 24
< 4c 50 83 00 03 00 00 00 d2 bd
```

| Bytes | Field |
|---|---|
| `4c 50` | Magic |
| `03` | Command FILL |
| `00` | Flags: reply wanted |
| `03 00` | Sequence number 3 |
| `06 00` | Payload length 6 |
| `ff 00 00` | Red 255, green 0, blue 0 |
| `ff` | Brightness 255 |
| `2c 01` | TTL 0x012C = 300 ms |
| `92 24` | CRC-16 = 0x2492 |

The reply `83` (0x03 + 0x80) has status `00`, the same sequence number, and no payload.

All examples on this page come from the simulator. Values such as the uptime and the counters
differ on your device, and the simulator always reports a refresh rate of 240.0 Hz.

## Repeat rule

A reply can get lost. The client then sends the same datagram again. The backpack remembers the
last request that it answered:

- If a new request has the **same sender, sequence number, and command** as that request, the
  backpack sends the stored reply again and does **not** carry the request out again.
- The backpack compares neither the payload nor the flags.
- The sender is the IP address and the port.

Consequences:

| Situation | Result |
|---|---|
| The same datagram again after a lost reply | Answered, carried out once |
| A new request with an old sequence number and the same command | Answered, but **not** carried out. Use a new number for every request that wants a reply |
| FILL repeated as an identical datagram that asks for a reply | The TTL is **not** renewed |
| A request with the no-reply flag | Carried out each time, and the stored reply is forgotten. The sequence number can stay the same |
| A no-reply request right after an answered request with the same sender, sequence number, and command | Counts as a repetition: answered and not carried out |
| A repetition that arrives after another request was handled | Carried out again. Only one request is remembered |

The upload commands stay correct in the last case: see [PUT_BEGIN](#put_begin-0x11),
[PUT_DATA](#put_data-0x12), and [PUT_END](#put_end-0x13).

## Status codes

| Code | Name in `fw.h` | Meaning |
|---|---|---|
| 0 | `S_OK` | Done |
| 1 | `S_BAD_CMD` | Unknown command |
| 2 | `S_BAD_ARG` | Payload too short, value out of range, or invalid image data |
| 3 | `S_BAD_STATE` | Upload commands: no such upload, data missing, or block out of order |
| 4 | `S_NO_SPACE` | No free block of that size, or 255 items already |
| 5 | `S_NOT_FOUND` | No item with that number, or the item is not playable |
| 6 | `S_IO` | The SPI flash did not take the data, or the image has SPI writes disabled (`fw_test.bin`) |
| 7 | `S_CRC` | The uploaded data does not match its CRC-32 |
| 8 | `S_BUSY` | Reserved. Version 1.0 never sends it |
| 9 | `S_NO_LIBRARY` | The SPI flash has no library. Send [FORMAT](#format-0x18) first |

A reply with an error has no payload, except PUT_BEGIN and PUT_DATA. Payloads that are longer than
a command needs are accepted, except for LIVE, PUT_DATA, ORDER, and WIFI, which use the length.

## Sizes and limits

| Limit | Value | Status |
|---|---|---|
| Largest datagram that the firmware accepts | 1,460 B (payload 1,450 B) | Verified (simulator) |
| Largest PUT_DATA datagram, used on the device | 1,040 B | Verified (device) |
| Largest LIVE datagram that the driver builds | 1,100 B | From the code |
| Data in one PUT_DATA or GET | 1,024 B | Verified (simulator) |
| Largest reply | 1,034 B (GET) | From the code |
| Item size | 1 to 16,580,608 B | From the code |
| Number of items | 255 | From the code |
| Requests in flight that work well | 2. With more, the Wi-Fi module drops datagrams | Verified (device) |

Datagrams above 1,100 B are Not tested on the device with this firmware.

## Overrides and TTL

The panel shows the **base item** or an **override**. FILL, LIVE, and PLAY start an override. The
status screen of button SW1 is also an override (5 seconds).

- There is one override at a time. A new one replaces the old one, whoever sent it.
- `ttl` is a `u16` in ms, 1 to 65,535. When it runs out, the override ends and the base item
  starts from its beginning. Every new FILL, LIVE, or PLAY sets the TTL again.
- `ttl` 0 means no limit: the override stays until STOP, another override, or the end of a clip
  that was started with PLAY without the loop flag.
- `bright` is the brightness of this override, 1 to 255. 0 means the global brightness.
- The power cap applies to everything: the firmware lowers the brightness when a picture lights
  too large a share of the panel. See [The display engine](../explanation/display-engine.md).
- No override is stored. After a restart the base item plays.
- During a sector erase the backpack handles no requests and no animation; only the display
  refresh continues. A TTL that runs out meanwhile takes effect after the erase (up to 1.2 s for
  64 KB, Datasheet).

## Commands

| Code | Command | Purpose | Writes the SPI flash | Device test |
|---|---|---|---|---|
| 0x01 | [INFO](#info-0x01) | State and counters | No | Verified |
| 0x02 | [BRIGHT](#bright-0x02) | Global brightness | Settings, if `save` is not 0 | Verified |
| 0x03 | [FILL](#fill-0x03) | One color | No | Verified |
| 0x04 | [LIVE](#live-0x04) | Image data | No | Verified |
| 0x05 | [PLAY](#play-0x05) | Show an item | No | Verified |
| 0x06 | [STOP](#stop-0x06) | End the override | No | Verified |
| 0x07 | [BASE](#base-0x07) | Choose the base item | Settings | Verified |
| 0x10 | [LIST](#list-0x10) | List the library | No | Verified |
| 0x11 | [PUT_BEGIN](#put_begin-0x11) | Start an upload | No | Verified |
| 0x12 | [PUT_DATA](#put_data-0x12) | Upload a block | Library area | Verified |
| 0x13 | [PUT_END](#put_end-0x13) | Finish an upload | Catalog | Verified |
| 0x14 | [GET](#get-0x14) | Read item data | No | Verified |
| 0x15 | [DEL](#del-0x15) | Delete an item | Catalog | Verified |
| 0x16 | [RENAME](#rename-0x16) | Rename an item | Catalog | Verified |
| 0x17 | [ORDER](#order-0x17) | Order the library | Catalog | Verified |
| 0x18 | [FORMAT](#format-0x18) | Create an empty library | Catalog | Verified |
| 0x20 | [CFG](#cfg-0x20) | Read the settings | No | Verified |
| 0x21 | [WIFI](#wifi-0x21) | Network name and password | Settings | Verified |
| 0x22 | [DISP](#disp-0x22) | Display timing, gamma, power cap | Settings, if `save` is not 0 | Verified |
| 0x2F | [REBOOT](#reboot-0x2f) | Restart the MCU | No | Not tested, simulator only |

One write of the settings erases one 4 KB sector, and the writes alternate between two sectors.
One write of the catalog erases two sectors, and the writes alternate between two copies. The
flash chip is specified for at least 100,000 erase cycles (Datasheet, GD25Q127C). Do not save
settings in a loop.

Every write of the settings stores **all** current settings. For example, BASE also stores a
brightness that was set with BRIGHT without `save`.

In the layouts below, `u8`, `u16`, and `u32` are little-endian unsigned integers.

### INFO (0x01)

Request: no payload.

Reply, 34 bytes plus the network name:

| Offset | Type | Field | Meaning |
|---|---|---|---|
| 0 | `u16` | `version` | Firmware version: high byte major, low byte minor. 0x0100 = 1.0 |
| 2 | `u8` | `net` | State of the Wi-Fi start. Always 9 (ready) in a reply, because the firmware answers only in that state |
| 3 | `u8` | `mode` | 0 base, 1 FILL, 2 PLAY, 3 LIVE, 4 status screen |
| 4 | `u32` | `uptime` | Milliseconds since the start. Wraps after 49.7 days |
| 8 | `u16` | `hz_x10` | Measured refresh rate × 10 |
| 10 | `u8` | `bright` | Global brightness |
| 11 | `u8` | `eff_bright` | Brightness in use, after the override and the power cap |
| 12 | `u16` | `items` | Number of items. 0xFFFF = no library |
| 14 | `u32` | `free` | Free bytes in the library. 0 without a library |
| 18 | `u32` | `largest` | Largest free block = largest item that fits |
| 22 | `u16` | `base` | Base item, 0 = none |
| 24 | `u16` | `playing` | Item that is playing (the playlist for a playlist), 0 = none |
| 26 | `u32` | `rx` | Accepted requests since the start, this one and repetitions included |
| 30 | `u32` | `bad` | Dropped datagrams since the start |
| 34 | `u8` | `ssid_len` | Length of the name |
| 35 | `ssid_len` | `ssid` | Network name in the settings, ASCII, without a zero byte |

```text
> 4c 50 01 00 01 00 00 00 da 0f
< 4c 50 81 00 01 00 2f 00 00 01 09 00 9f ea 00 00 60 09 60 60 01 00 00 f0 fc 00 00 f0 fc 00 01 00 01 00 0e 00 00 00 00 00 00 00 0c 4c 45 44 50 41 43 4b 2d 31 41 32 42 35 cf
```

### BRIGHT (0x02)

| Offset | Type | Field | Meaning |
|---|---|---|---|
| 0 | `u8` | `bright` | Global brightness, 0 to 255. 0 = dark |
| 1 | `u8` | `save` | Optional. Not 0: keep it after power-off |

Reply: no payload. Errors: 2 (empty payload), 6. After status 6 the new brightness is active but
not stored.

Brightness 96, not saved:

```text
> 4c 50 02 00 02 00 02 00 60 00 de 9a
< 4c 50 82 00 02 00 00 00 c6 8e
```

### FILL (0x03)

| Offset | Type | Field | Meaning |
|---|---|---|---|
| 0 | 3 × `u8` | R, G, B | Color before gamma |
| 3 | `u8` | `bright` | 0 = global brightness |
| 4 | `u16` | `ttl` | ms, 0 = no limit |

Reply: no payload. Error: 2 (fewer than 6 bytes). [Example](#example).

### LIVE (0x04)

| Offset | Type | Field | Meaning |
|---|---|---|---|
| 0 | `u16` | `ttl` | ms, 0 = no limit |
| 2 | `u8` | `bright` | 0 = global brightness |
| 3 | `u8` | `pal_n` | Number of palette colors, 0 to 255. 0 = colors are R, G, B |
| 4 | `pal_n` × 3 | Palette | R, G, B for each color |
| 4 + 3 × `pal_n` | Rest | `ops` | [Image data](data-formats.md#image-data-ops) |

Reply: no payload. Error: 2, when the payload is shorter than 4 bytes or than its palette (nothing
changes), or when the image data is invalid (the pixels before the error are shown and the
override is active).

- The image data changes the picture that is on the panel. An animation that was playing stops at
  its current frame and stays as the background.
- Each datagram starts at pixel 0. To update a lower part, begin with a SKIP.
- A picture that needs several datagrams becomes visible datagram by datagram.
- A payload of 4 bytes with `pal_n` 0 and no image data renews the TTL and changes no pixel.

One green pixel at (10, 2), TTL 1,000 ms:

```text
> 4c 50 04 00 04 00 0b 00 e8 03 00 00 3f 4a 00 80 00 ff 00 64 2a
< 4c 50 84 00 04 00 00 00 be 24
```

### PLAY (0x05)

| Offset | Type | Field | Meaning |
|---|---|---|---|
| 0 | `u16` | `id` | Item number |
| 2 | `u16` | `ttl` | ms, 0 = no limit |
| 4 | `u8` | `bright` | 0 = global brightness |
| 5 | `u8` | `flags` | Bit 0: loop |

Reply: no payload. Errors: 2 (fewer than 6 bytes), 5 (no such item, or not playable), 9.

- Without the loop flag, an animation plays once and the base item comes back. A still picture
  stays until the TTL or STOP. A playlist always loops.
- Every PLAY starts the item from its first frame, also when it is already playing.
- After status 5 during another PLAY, that animation stops and its current frame stays until the
  TTL or STOP. After status 5 without an override, the base item starts again.

Item 1 for 5 seconds:

```text
> 4c 50 05 00 05 00 06 00 01 00 88 13 00 00 0d 93
< 4c 50 85 00 05 00 00 00 aa 17
```

### STOP (0x06)

Request: no payload. Ends the override. The base item starts from its beginning; without one the
panel is dark.

Reply: no payload. No errors.

```text
> 4c 50 06 00 06 00 00 00 b6 96
< 4c 50 86 00 06 00 00 00 96 42
```

### BASE (0x07)

| Offset | Type | Field | Meaning |
|---|---|---|---|
| 0 | `u16` | `id` | Item to show when there is no override, also after power-on. 0 = none (dark) |

Reply: no payload. Errors: 2, 6. The command does not check that the item exists: with a missing
or unplayable item the panel is dark. An active override continues. After status 6 the new base item
is active but not stored.

```text
> 4c 50 07 00 07 00 02 00 01 00 7a a9
< 4c 50 87 00 07 00 00 00 82 71
```

### LIST (0x10)

| Offset | Type | Field | Meaning |
|---|---|---|---|
| 0 | `u16` | `start` | Index of the first entry, 0 for the beginning |

Reply, 3 + 32 × `n` bytes:

| Offset | Type | Field | Meaning |
|---|---|---|---|
| 0 | `u16` | `total` | Number of items in the library |
| 2 | `u8` | `n` | Entries in this reply, 0 to 30 |
| 3 + 32 × i | `u32` | `addr` | Address in the SPI flash |
| 7 + 32 × i | `u32` | `len` | Length in bytes |
| 11 + 32 × i | `u32` | `crc` | CRC-32 (zlib) of the data |
| 15 + 32 × i | `u16` | `id` | Item number |
| 17 + 32 × i | `u8` | `type` | 1 clip, 2 playlist, others: raw data |
| 18 + 32 × i | `u8` | `flags` | As given to PUT_BEGIN |
| 19 + 32 × i | 16 bytes | `name` | Padded with zero bytes |

Repeat the command with `start` + `n` until you have `total` entries. Errors: 2, 6, 9.

```text
> 4c 50 10 00 08 00 02 00 00 00 e4 a5
< 4c 50 90 00 08 00 23 00 01 00 01 00 00 00 00 1b 00 00 00 a6 d1 d8 bb 01 00 01 00 72 65 64 00 00 00 00 00 00 00 00 00 00 00 00 00 e8 f9
```

### PUT_BEGIN (0x11)

Starts an upload. It reserves a place and writes nothing.

| Offset | Type | Field | Meaning |
|---|---|---|---|
| 0 | `u32` | `len` | Length of the item in bytes |
| 4 | `u32` | `crc` | CRC-32 (zlib) of the item |
| 8 | `u8` | `type` | 1 clip, 2 playlist, others: stored as raw data |
| 9 | `u8` | `flags` | Stored with the item, not used by the firmware |
| 10 | `u16` | `replace` | 0: new item. Otherwise the number of the item to replace |
| 12 | 16 bytes | `name` | Padded with zero bytes |

Reply, 6 bytes:

| Offset | Type | Field | Meaning |
|---|---|---|---|
| 0 | `u16` | `id` | Item number for PUT_DATA and PUT_END |
| 2 | `u32` | `addr` | Address in the SPI flash |

Errors: 2 (payload under 28 bytes, `len` 0 or too large), 4, 5 (`replace` does not exist), 9. With
an error the reply holds 6 zero bytes, or none when the payload was too short.

- The item gets the first free block that is large enough.
- With `replace`, the old content stays in place and playable until PUT_END. The library therefore
  needs room for both.
- There is one upload at a time. A new PUT_BEGIN abandons an unfinished upload.
- The same PUT_BEGIN again (same length, CRC, type, `replace`, and name) returns the same `id` and
  `addr`, as long as no data has arrived. Later it starts a new upload from the beginning.
- Item numbers count up and are not reused until the counter has passed 65,535, also not after DEL
  or FORMAT. Numbers of abandoned uploads can be given out again after a restart.

A clip of 27 bytes named `red`:

```text
> 4c 50 11 00 09 00 1c 00 1b 00 00 00 a6 d1 d8 bb 01 00 00 00 72 65 64 00 00 00 00 00 00 00 00 00 00 00 00 00 2a b9
< 4c 50 91 00 09 00 06 00 01 00 00 00 00 00 9e a6
```

### PUT_DATA (0x12)

| Offset | Type | Field | Meaning |
|---|---|---|---|
| 0 | `u16` | `id` | From PUT_BEGIN |
| 2 | `u32` | `offset` | Position of this block in the item |
| 6 | Rest | Data | 0 to 1,024 bytes |

Reply, 4 bytes:

| Offset | Type | Field | Meaning |
|---|---|---|---|
| 0 | `u32` | `next` | Number of bytes that the backpack has stored without a gap = the offset it expects next |

| Case | Status | `next` |
|---|---|---|
| `offset` is the expected one | 0 | The new position |
| `offset` is lower: a repeated block | 0 | Unchanged. Nothing is written |
| `offset` is higher: a block is missing | 3 | Where to continue |
| The block goes past the end of the item | 2 | Unchanged |
| No upload with this `id` | 3 | No meaning |
| The flash refused | 6 | Unchanged |
| Payload under 6 bytes, or more than 1,024 bytes of data | 2 | No payload in the reply |

The backpack erases a sector when the upload reaches it: 64 KB at once when the whole aligned
64 KB block belongs to the item, else 4 KB. A block that starts an erase is answered after the
erase: 50 ms typical and 400 ms at most for 4 KB, 0.3 s typical and 1.2 s at most for 64 KB
(Datasheet, GD25Q127C).

```text
> 4c 50 12 00 0a 00 21 00 01 00 00 00 00 00 43 4c 50 31 01 00 00 00 01 00 00 00 00 00 00 00 ff 00 00 00 00 04 00 7f c0 0f 00 48 4a
< 4c 50 92 00 0a 00 04 00 1b 00 00 00 60 62
```

### PUT_END (0x13)

| Offset | Type | Field | Meaning |
|---|---|---|---|
| 0 | `u16` | `id` | From PUT_BEGIN |

The backpack reads the data back from the flash, compares the CRC-32, and then writes the catalog.
The item exists only after that. The reply comes after the check, which takes about 1 s per MB (an
estimate).

Reply: no payload.

| Status | Meaning |
|---|---|
| 0 | The item is in the library. Also for a repeated PUT_END of the last finished upload |
| 2 | Payload too short |
| 3 | No such upload, or data is missing. The upload stays open |
| 4 | The library already has 255 items |
| 6 | The flash could not be read or written. The upload stays open |
| 7 | The CRC-32 does not match. The upload is abandoned |

If the replaced item is playing, it starts again with the new content. A playlist that is showing it
starts again from its first entry.

```text
> 4c 50 13 00 0b 00 02 00 01 00 40 90
< 4c 50 93 00 0b 00 00 00 95 22
```

### GET (0x14)

| Offset | Type | Field | Meaning |
|---|---|---|---|
| 0 | `u16` | `id` | Item number |
| 2 | `u32` | `offset` | First byte |
| 6 | `u16` | `max` | Bytes to read, 0 to 1,024 |

Reply: the data, fewer than `max` bytes at the end of the item and none past the end. The total
length is in LIST. Errors: 2, 5, 6, 9.

The first 16 bytes of item 1:

```text
> 4c 50 14 00 0c 00 08 00 01 00 00 00 00 00 10 00 33 30
< 4c 50 94 00 0c 00 10 00 43 4c 50 31 01 00 00 00 01 00 00 00 00 00 00 00 ae 67
```

### DEL (0x15)

| Offset | Type | Field | Meaning |
|---|---|---|---|
| 0 | `u16` | `id` | Item number |

Reply: no payload. Errors: 2, 5, 6, 9. The data stays in the flash until another item overwrites
it. If the item is playing, the base item starts. A playlist that is showing it starts again
without it; otherwise the playlist continues and skips it from then on. If it was the base item,
the panel is dark; the number in the settings does not change.

```text
> 4c 50 15 00 0d 00 02 00 01 00 6a 9d
< 4c 50 95 00 0d 00 00 00 ed 88
```

Deleting it again with a new sequence number gives status 5:

```text
> 4c 50 15 00 15 00 02 00 01 00 ac 8a
< 4c 50 95 05 15 00 00 00 de 35
```

### RENAME (0x16)

| Offset | Type | Field | Meaning |
|---|---|---|---|
| 0 | `u16` | `id` | Item number |
| 2 | 16 bytes | `name` | Padded with zero bytes |

Reply: no payload. Errors: 2, 5, 6, 9.

```text
> 4c 50 16 00 0e 00 12 00 01 00 62 72 61 6b 65 00 00 00 00 00 00 00 00 00 00 00 bb b6
< 4c 50 96 00 0e 00 00 00 d1 dd
```

### ORDER (0x17)

Payload: every item number in the library exactly once, as `u16`, in the new order.

Reply: no payload. Errors: 2 (a number is missing, repeated, or unknown), 6, 9. The order affects
only LIST.

```text
> 4c 50 17 00 0f 00 02 00 01 00 8c 99
< 4c 50 97 00 0f 00 00 00 c5 ee
```

### FORMAT (0x18)

| Offset | Type | Field | Meaning |
|---|---|---|---|
| 0 | `u32` | Magic | 0x544D5246, the bytes `FRMT` |

Creates an empty library and ends the override. All items are gone from the list. The command
writes only a new, empty catalog and does not erase the item data.

Reply: no payload. Errors: 2 (wrong magic), 6.

> **Caution:** On a backpack that had the factory firmware, the new catalog and the uploads that
> follow overwrite data of the factory firmware in the SPI flash, the fonts included.
> [Back up your backpack](../how-to/back-up-your-backpack.md) first.

```text
> 4c 50 18 00 10 00 04 00 46 52 4d 54 af a3
< 4c 50 98 00 10 00 00 00 8f e4
```

### CFG (0x20)

Request: no payload.

Reply, `ssid_len` + 10 bytes:

| Offset | Type | Field | Meaning |
|---|---|---|---|
| 0 | `u8` | `ssid_len` | Length of the name |
| 1 | `ssid_len` | `ssid` | Network name |
| 1 + `ssid_len` | `u8` | `psk_len` | Length of the password. No command returns the password |
| 2 + `ssid_len` | `u8` | `bright` | Global brightness |
| 3 + `ssid_len` | `u8` | `gamma` | 0 or 1 |
| 4 + `ssid_len` | `u8` | `pcap` | Power cap, 255 = off |
| 5 + `ssid_len` | `u8` | `period` | CLK period in ticks |
| 6 + `ssid_len` | `u8` | `extra` | Extra CLK edges |
| 7 + `ssid_len` | `u8` | `unit` | On-time of the lowest bit plane in ticks |
| 8 + `ssid_len` | `u16` | `base` | Base item |

```text
> 4c 50 20 00 11 00 00 00 d5 64
< 4c 50 a0 00 11 00 16 00 0c 4c 45 44 50 41 43 4b 2d 31 41 32 42 08 60 01 80 12 01 30 01 00 5d 5e
```

### WIFI (0x21)

| Offset | Type | Field | Meaning |
|---|---|---|---|
| 0 | `u8` | `ssid_len` | 1 to 32 |
| 1 | `ssid_len` | `ssid` | New network name |
| 1 + `ssid_len` | `u8` | `psk_len` | 8 to 63 |
| 2 + `ssid_len` | `psk_len` | `psk` | New password |

Both accept the characters 0x21 to 0x7E without comma, double quote, and backslash, and no space.
These characters would break the command that the MCU sends to the Wi-Fi module.

Reply: no payload. Errors: 2 (length or character not allowed), 6 (not stored, the network stays
as it is).

After status 0 the reply goes out, and about 0.3 s later the Wi-Fi module restarts with the new
name. The client loses the connection and must join the new network. The request contains the
password in plain text inside the encrypted Wi-Fi network.

Name `MyBackpack`, password `example-1234`:

```text
> 4c 50 21 00 12 00 18 00 0a 4d 79 42 61 63 6b 70 61 63 6b 0c 65 78 61 6d 70 6c 65 2d 31 32 33 34 b8 c4
< 4c 50 a1 00 12 00 00 00 89 6e
```

### DISP (0x22)

| Offset | Type | Field | Range | Default |
|---|---|---|---|---|
| 0 | `u8` | `period` | CLK period, 6 to 64 ticks of 108 MHz | 18 |
| 1 | `u8` | `extra` | Extra CLK edges for each shift, 0 to 3 | 1 |
| 2 | `u8` | `unit` | On-time of the lowest bit plane at brightness 255, 8 to 250 ticks | 48 |
| 3 | `u8` | `gamma` | 0 off, 1 on | 1 |
| 4 | `u8` | `pcap` | Power cap, 1 to 254; 255 = off | 128 |
| 5 | `u8` | `save` | Not 0: keep it after power-off | |

The values apply at once. Reply: no payload. Errors: 2, 6 (active but not stored). A change of
`gamma` affects new pixels; the base item starts again, an override keeps its old pixels.

Not every combination gives a clean picture. With Wi-Fi traffic, the timing measurement found words
outside the estimated window of the panel at periods 8, 12, and 14, and none at 16 to 20. See
[Measurements](measurements.md#results-with-traffic).

```text
> 4c 50 22 00 13 00 06 00 12 01 30 01 80 00 73 2e
< 4c 50 a2 00 13 00 00 00 dd d6
```

### REBOOT (0x2F)

| Offset | Type | Field | Meaning |
|---|---|---|---|
| 0 | `u32` | Magic | 0x544F4F42, the bytes `BOOT` |

Reply: no payload. Error: 2 (wrong magic). The reply goes out first, then the MCU resets. An image
that runs from SRAM is gone after the reset, and the installed firmware starts.

```text
> 4c 50 2f 00 14 00 04 00 42 4f 4f 54 02 b0
< 4c 50 af 00 14 00 00 00 b3 c9
```

## Timing of a client

The values of the driver `ledfw.py`:

| Item | Value |
|---|---|
| Wait for a reply before the first repetition | 0.3 s |
| Following waits | 0.6, 1.2, 2, 2, 2, 2 s. After 7 tries in about 10 s the driver gives up |
| PUT_END of a large item | One more try of 2 s for each full MB |
| Requests in flight | 2 for LIVE, PUT_DATA, and GET, else 1 |
| Repetition with 2 in flight | Only the oldest request |
| Upload and read-back | Rounds of 32 blocks of 1,024 B |
| After status 3 in an upload | Continue at the largest `next` that the backpack reported |

The backpack handles requests one after the other in the order of arrival. The reasons for these
values are in [The Wi-Fi link](../explanation/wifi-link.md).

## See also

- [Data formats](data-formats.md)
- [The Wi-Fi link](../explanation/wifi-link.md)
- [Control the panel from your own hardware](../how-to/control-from-your-own-hardware.md)
- [Command line reference](command-line.md)
- [Storage](../explanation/storage.md)

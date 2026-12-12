# Data formats reference

This page describes the byte formats of the custom firmware: the image data codec ("ops"), the
clip and playlist items, and the settings and catalog records in the SPI flash. The packets that
carry them are in the [protocol reference](protocol.md).

Unless a table says otherwise, the facts are **From the code** (`play.c`, `store.c`) and
**Verified** with the simulator and the driver's self-test. The meaning of the labels is in
[Status labels](measurements.md#status-labels).

Conventions:

- All numbers are little-endian. `u8`, `u16`, and `u32` are unsigned integers of 1, 2, and 4
  bytes.
- Offsets in hexadecimal start with `0x`.
- A color is three bytes R, G, B, 0 to 255 each, before gamma correction.

| Format | Where it is used |
|---|---|
| [Image data ("ops")](#image-data-ops) | LIVE command, frames of a clip |
| [Clip `CLP1`](#clip-clp1) | Library item type 1: still picture or animation |
| [Playlist `PLS1`](#playlist-pls1) | Library item type 2 |
| [Settings record `SET1`](#settings-record-set1) | SPI flash, 0xFF0000 and 0xFF1000 |
| [Catalog `CAT1`](#catalog-cat1) | SPI flash, 0xFF2000 and 0xFF4000 |

## Image data ("ops")

Image data is a sequence of operations that walk over the panel in raster order. Pixel number
`p = y × 64 + x`, with `x = 0` on the left and `y = 0` at the top. Decoding starts at `p = 0`.

Each operation begins with one byte:

| Bits | Field | Meaning |
|---|---|---|
| 7-6 | `kind` | 0 SKIP, 1 RUN, 2 LITERAL, 3 not valid |
| 5-0 | `n` | 0 to 62: the count is `n + 1` (1 to 63). 63: a `u16` follows and the count is `64 + u16` |

| Kind | Bytes after the count | Effect |
|---|---|---|
| 0 SKIP | None | `count` pixels stay as they are |
| 1 RUN | One color | `count` pixels get that color |
| 2 LITERAL | `count` colors | Each pixel gets its own color |

A color takes 1 byte, an index into the palette, when the palette is not empty. It takes 3 bytes
(R, G, B) when the palette is empty.

Rules:

- A run or a literal can cross the end of a row.
- Pixels after the last operation stay as they are. Image data of 0 bytes changes nothing.
- The decoder writes directly to the display buffer, so there is no second buffer and a change
  during a refresh can show parts of both pictures. See
  [The display engine](../explanation/display-engine.md).

### Invalid image data

Decoding stops at the first of these errors:

- `kind` is 3.
- The count is larger than the number of pixels left.
- The data ends inside a count or a color.
- A palette index is outside the palette.

The pixels decoded before the error stay on the panel. A LIVE request then returns status 2 and
the override is active. A clip stops and its last content stays on the panel.

### Examples

Row 1 of a black panel gets 8 red pixels at x = 8 to 15, one blue pixel at x = 16, and one green
pixel at x = 17. Pixel (8, 1) is number 72.

| Bytes | Operation |
|---|---|
| `3f 08 00` | SKIP 64 + 8 = 72 pixels |
| `47 ff 00 00` | RUN 8 × red |
| `81 00 00 ff 00 ff 00` | LITERAL 2: blue, green |

The same picture with the palette blue, green, red (9 bytes of palette, sent once):

| Bytes | Operation |
|---|---|
| `3f 08 00` | SKIP 72 |
| `47 02` | RUN 8 × color 2 (red) |
| `81 00 01` | LITERAL 2: color 0 (blue), color 1 (green) |

More examples:

| Bytes | Palette | Meaning |
|---|---|---|
| `7f c0 0f 00` | 1 color | RUN 64 + 0x0FC0 = 4,096 pixels: the whole panel in color 0 |
| `7f c0 0f ff 00 00` | Empty | The whole panel red |
| `3f 4a 00 80 00 ff 00` | Empty | SKIP 138, LITERAL 1: pixel (10, 2) green |

## Clip `CLP1`

A clip is one still picture or an animation. Library item type 1.

| Offset | Type | Field | Meaning |
|---|---|---|---|
| 0 | 4 bytes | Magic | `CLP1` |
| 4 | `u16` | `frames` | Number of frames, 1 to 65,535 |
| 6 | `u16` | `flags` | Write 0. The firmware does not read it |
| 8 | `u16` | `pal_n` | Number of palette colors, 0 to 256. 0 = no palette, colors are R, G, B |
| 10 | `u16` | Reserved | Write 0. The firmware does not read it |
| 12 | `u32` | Reserved | Write 0. The firmware does not read it |
| 16 | `pal_n` × 3 bytes | Palette | R, G, B for each color |
| 16 + 3 × `pal_n` | | Frames | One after the other, without padding |

Each frame:

| Offset | Type | Field | Meaning |
|---|---|---|---|
| 0 | `u16` | `dur_ms` | How long the frame stays, in ms |
| 2 | `u16` | `size` | Number of bytes of image data, 0 to 65,535 |
| 4 | `size` bytes | `ops` | [Image data](#image-data-ops) |

Rules:

- Frame 0 must set every pixel, because it also follows the last frame in a loop. The firmware
  does not check this. Pixels that frame 0 skips keep what was on the panel before.
- The other frames need only the pixels that change. A frame with `size` 0 is a pause.
- One frame with `dur_ms` 0 is a still picture: it stays until another command or the TTL ends it.
- Times under 10 ms count as 10 ms. In a clip with a single frame that is not treated as a still
  picture, times under 10 ms count as 1,000 ms. A still picture in a playlist therefore stays for
  1 s for each repetition.
- A frame that starts less than 100 ms late does not move the following ones: the time base stays.
  When the delay reaches 100 ms, the time base starts again.
- The firmware checks the header when the item starts and each frame when it decodes it. An item
  with an invalid header is not playable. `PUT_END` checks only the CRC-32, not the content.

The clip palette can hold 256 colors. The palette of a LIVE request can hold 255.

### Example: a still red panel, 27 bytes

| Bytes | Field |
|---|---|
| `43 4c 50 31` | `CLP1` |
| `01 00` | 1 frame |
| `00 00` | Flags |
| `01 00` | 1 palette color |
| `00 00 00 00 00 00` | Reserved |
| `ff 00 00` | Color 0: red |
| `00 00` | Duration 0: still picture |
| `04 00` | 4 bytes of image data |
| `7f c0 0f 00` | RUN 4,096 × color 0 |

### Example: red and black, 300 ms each, 38 bytes

| Bytes | Field |
|---|---|
| `43 4c 50 31 02 00 00 00 02 00 00 00 00 00 00 00` | Header: 2 frames, 2 palette colors |
| `00 00 00 ff 00 00` | Palette: 0 black, 1 red |
| `2c 01 04 00 7f c0 0f 01` | Frame 0: 300 ms, 4 bytes, the whole panel red |
| `2c 01 04 00 7f c0 0f 00` | Frame 1: 300 ms, 4 bytes, the whole panel black |

## Playlist `PLS1`

A playlist plays clips one after the other, in an endless loop. Library item type 2.

| Offset | Type | Field | Meaning |
|---|---|---|---|
| 0 | 4 bytes | Magic | `PLS1` |
| 4 | `u16` | `count` | Number of entries, at least 1 |
| 6 | `u16` | Reserved | Write 0. The firmware does not read it |
| 8 + 4 × i | `u16` | `id` | Item number of a clip |
| 10 + 4 × i | `u16` | `repeat` | How many times the clip plays. 0 counts as 1 |

Rules:

- Entries that do not point to a playable clip are skipped: deleted items, playlists, and other
  types. A playlist cannot contain a playlist.
- If no entry is playable, or the item is shorter than `count` requires, the playlist does not
  start.
- A playlist always loops. The loop flag of PLAY has no effect on it.
- Entries refer to item numbers. Replacing item 3 (same number, new content) also changes what the
  playlist shows.

Example, item 3 once, item 5 twice, item 7 once, 20 bytes:

```text
50 4c 53 31  03 00  00 00  03 00 01 00  05 00 02 00  07 00 01 00
```

## Sizes of typical pictures

Computed with the encoder in `driver/ledfw.py`. Raw R, G, B data of one picture is 12,288 bytes.
The LIVE column counts complete datagrams that set every pixel, at most 1,100 bytes each. The sizes
of the random pictures change slightly with the random numbers.

| Picture (64 × 64) | Colors | Clip | LIVE |
|---|---|---|---|
| One color | 1 | 27 B | 1 datagram, 21 B |
| Filled disc, 48 pixels wide | 2 | 224 B | 1 datagram, 218 B |
| Gray gradient from top to bottom | 64 | 468 B | 1 datagram, 398 B |
| Checkerboard of 8 × 8 squares | 2 | 1,036 B | 1 datagram, 1,030 B |
| Random pixels in 16 colors | 16 | about 4,170 B | 5 datagrams, about 4,700 B |
| Gray gradient from left to right | 64 | 4,311 B | 5 datagrams, 5,330 B |
| Diagonal rainbow | 127 | 4,500 B | 6 datagrams, 5,713 B |
| Random pixels in 256 colors | 256 | about 4,890 B | 11 datagrams, about 10,900 B |
| Every pixel a different color | 4,096 | 12,311 B | 13 datagrams, 12,698 B |

| Animation | Clip | Per frame |
|---|---|---|
| 8 × 8 box that moves across a black panel, 56 frames | 2,154 B | 38 B |
| Diagonal rainbow that moves, 32 frames | 131,696 B | 4,116 B |

What decides the size:

- Runs are horizontal. A gradient from top to bottom is about nine times smaller than the same
  gradient from left to right.
- With a palette, a pixel costs at most 1 byte plus a few bytes of operations. The driver uses a
  palette for a clip when the whole clip has at most 256 colors.
- The driver chooses the palette of each LIVE datagram separately and uses it only when that is
  shorter.

Print the clip size of your own picture, from the repository root:

```bash
python3 -c "import sys; sys.path.insert(0, 'driver'); import ledfw; print(len(ledfw.clip(*ledfw.load([sys.argv[1]]))), 'bytes')" photo.png
```

An item takes whole 4 KB sectors in the library, so the 27-byte clip occupies 4,096 bytes.

## SPI flash layout

| Address | Size | Content |
|---|---|---|
| 0x000000-0xFCFFFF | 16,580,608 B, 4,048 sectors of 4 KB | Library: item data, each item contiguous and starting on a sector |
| 0xFD0000-0xFEFFFF | 128 KB | Reserved for a firmware image. Not used |
| 0xFF0000 | 4 KB | Settings, copy A |
| 0xFF1000 | 4 KB | Settings, copy B |
| 0xFF2000-0xFF3FFF | 8 KB | Catalog, copy A |
| 0xFF4000-0xFF5FFF | 8 KB | Catalog, copy B |
| 0xFF6000-0xFFFFFF | 40 KB | Not used |

The library area overlaps the fonts, the settings, and the program storage of the factory firmware.
Uploads overwrite them: [back up your backpack](../how-to/back-up-your-backpack.md) first.

Settings and catalog use the same scheme. A change is written into the copy that is not in use,
and the sequence number increases by 1. At the start, the valid copy with the highest sequence
number wins. The reasons are in [Storage](../explanation/storage.md).

CRC-32 in this section is the zlib CRC-32 (reflected polynomial 0xEDB88320, start and final XOR
0xFFFFFFFF). The CRC-32 of the ASCII text `123456789` is 0xCBF43926.

### Settings record `SET1`

120 bytes at the start of the sector. The rest of the sector stays 0xFF.

| Offset | Type | Field | Values | Default |
|---|---|---|---|---|
| 0 | 4 bytes | Magic | `SET1` | |
| 4 | `u32` | `seq` | Sequence number | |
| 8 | `u32` | `crc` | CRC-32 of the 106 bytes at offsets 12 to 117 | |
| 12 | 33 bytes | `ssid` | Network name, 1 to 32 characters and a zero byte | `LEDPACK-xxxx` |
| 45 | 65 bytes | `psk` | Wi-Fi password, 8 to 63 characters and a zero byte, plain text | `12345678` |
| 110 | `u8` | `bright` | Global brightness, 0 to 255 | 128 |
| 111 | `u8` | `gamma` | 0 off, 1 on (2.2) | 1 |
| 112 | `u8` | `pcap` | Power cap, 1 to 255; 255 = off | 128 |
| 113 | `u8` | `period` | CLK period in ticks of 108 MHz, 6 to 64 | 18 |
| 114 | `u8` | `extra` | Extra CLK edges for each shift, 0 to 3 | 1 |
| 115 | `u8` | `unit` | On-time of the lowest bit plane at brightness 255, in ticks, 8 to 250 | 48 |
| 116 | `u16` | `base` | Base item number, 0 = none | 0 |
| 118 | 2 bytes | Padding | 0 | |

Notes:

- `xxxx` are four hexadecimal digits derived from the MCU unique ID.
- Bytes after the zero byte of `ssid` and `psk` have no meaning. They can hold characters of an
  earlier, longer name or password.
- A value outside its range is replaced by its default when the record is loaded. If the name or
  the password is not valid, both get their defaults.
- Without a valid record the firmware uses the defaults and writes nothing.
- A backup of the SPI flash contains the Wi-Fi password in plain text.

### Catalog `CAT1`

Each copy has a header of 32 bytes and up to 255 entries of 32 bytes: 32 + 255 × 32 = 8,192 bytes.

Header:

| Offset | Type | Field | Meaning |
|---|---|---|---|
| 0 | 4 bytes | Magic | `CAT1` |
| 4 | `u32` | `seq` | Sequence number |
| 8 | `u32` | `count` | Number of entries, 0 to 255 |
| 12 | `u32` | `crc` | CRC-32 of the `count` × 32 bytes of entries; 0 for an empty catalog |
| 16 | `u32` | `next` | The next item number to give out |
| 20 | 12 bytes | Reserved | 0 |

Entry *i*, at offset 32 + 32 × i. The LIST command returns the same 32 bytes:

| Offset | Type | Field | Meaning |
|---|---|---|---|
| 0 | `u32` | `addr` | Address of the data in the SPI flash, a multiple of 4,096 |
| 4 | `u32` | `len` | Length in bytes, 1 to 16,580,608 |
| 8 | `u32` | `crc` | CRC-32 of the data |
| 12 | `u16` | `id` | Item number |
| 14 | `u8` | `type` | 1 clip, 2 playlist, other values: stored as they are and not playable |
| 15 | `u8` | `flags` | Stored, not used by the firmware |
| 16 | 16 bytes | `name` | Padded with zero bytes; no zero byte when it is 16 bytes long |

Notes:

- The order of the entries is the order that LIST shows.
- The header is written last, so an interrupted write leaves no valid header in that copy.
- The driver writes names in UTF-8 and never cuts a character. The firmware does not interpret
  them.
- Sectors are not marked as used anywhere else: a sector is free when no entry covers it.

## See also

- [Protocol reference](protocol.md)
- [Storage](../explanation/storage.md)
- [Custom firmware reference](custom-firmware.md)
- [Control the panel from your own hardware](../how-to/control-from-your-own-hardware.md)

# Storage

The custom firmware keeps pictures, animations, playlists, and settings in the 16 MB SPI flash. This
page explains how the storage is organized, why a power cut does not damage it, how free space works,
and what the design does not protect against. The exact byte layout is in
[Data formats](../reference/data-formats.md#spi-flash-layout).

Unless marked otherwise, statements have the status From the code. The labels are explained in
[Measurements](../reference/measurements.md#status-labels).

## Three properties of the flash chip

The design follows from how a NOR flash works. The values are from the
[GD25Q127C datasheet, Rev 2.3][gd25], pages 4 and 55 (Datasheet).

| Property | Value | Consequence |
|---|---|---|
| Writing only changes bits from 1 to 0. Only an erase sets them back to 1 | Smallest erase: a 4 KB *sector* | Nothing can be changed in place. Space is managed in sectors |
| Erasing is slow | 4 KB: 50 ms typical, 400 ms maximum. 64 KB: 0.3 s typical, 1.2 s maximum | Erase as late as possible and in large blocks |
| Erase cycles are limited | At least 100,000 per sector | Do not rewrite the same sector all the time |

Writing works in *pages* of 256 bytes, with 0.5 ms typical and 2.4 ms maximum for each page.

## Layout

| Area | Size | Content |
|---|---|---|
| Library, 0x000000-0xFCFFFF | 15.81 MB | Item data |
| Reserved, 0xFD0000-0xFEFFFF | 128 KB | Room for a firmware image; not used |
| Settings, 0xFF0000 and 0xFF1000 | 2 x 4 KB | Network, brightness, display timing, base item |
| Catalog, 0xFF2000 and 0xFF4000 | 2 x 8 KB | List of the items |
| 0xFF6000-0xFFFFFF | 40 KB | Not used |

The *catalog* is the only place that says what the library contains. Each entry holds the address,
length, CRC-32, number, type, and name of one item. A sector belongs to an item if a catalog entry
covers it. Every other sector is free, whatever bytes it holds. At the start, the firmware reads the
catalog and builds a map in SRAM with one bit for each of the 4,048 sectors (506 bytes).

Each item is *contiguous*: it lies in one piece, starting at a sector boundary. The player therefore
needs only an address that moves forward, and no table of blocks. The cost is
[fragmentation](#free-space-and-fragmentation).

## The life of an upload

```mermaid
sequenceDiagram
    participant C as Computer
    participant F as Firmware
    participant S as SPI flash
    C->>F: PUT_BEGIN (length, CRC-32, name)
    F->>F: Find the first free block that is large enough
    F-->>C: Item number, address
    loop Blocks of up to 1 KB
        C->>F: PUT_DATA (offset, data)
        F->>S: Erase the sectors ahead, if not done yet
        F->>S: Write pages
        F-->>C: Next offset
    end
    C->>F: PUT_END
    F->>S: Read the whole item back
    F->>F: Compare the CRC-32
    F->>S: Write a new catalog
    F-->>C: OK
```

Four decisions are visible here:

- **The item does not exist until the end.** PUT_BEGIN reserves the place in SRAM only. An upload that
  stops halfway leaves sectors that no catalog entry covers, so they are still free. Nothing has to be
  cleaned up.
- **The CRC-32 is computed from the flash, not from the received data.** It covers the radio link, the
  UART, and the write.
- **Sectors are erased when the upload reaches them.** A block of 64 KB is erased in one step if all of
  it belongs to the new item. That is about 2.7 times as fast as 16 single sectors (0.3 s against
  16 x 50 ms, Computed from the typical datasheet values).
- **A replacement is a new item.** `put --replace` writes the new content to free space and then
  changes the catalog entry. The old content stays playable until that moment. The price: both
  versions must fit into the flash at the same time.

Only one upload can run at a time. A second PUT_BEGIN gives up the first upload. An interrupted upload
starts again from the beginning.

## Why a power cut does no harm

Settings and catalog each have two copies, A and B. One is in use. A change is written to the other
one and becomes valid with its last step:

```mermaid
flowchart LR
    A["Erase the copy<br/>not in use"] --> B["Write the<br/>entries"]
    B --> C["Write the header:<br/>magic, sequence number + 1,<br/>CRC-32"]
    C --> D["Read back<br/>and check"]
    D --> E["Use the<br/>new copy"]
```

At the start, the firmware checks both copies and takes the valid one with the higher sequence number.

| Power cut | State of the copy being written | After the start |
|---|---|---|
| During an upload | Not touched | The library is as before, without the new item |
| During the erase | No valid header, or damaged entries | The other copy is used: state before the change |
| While the entries are written | No header | The same |
| While the header is written | Header incomplete, so the check fails | The same |
| After the header | Valid | State after the change |

The settings record works the same way. It fits into one page, so its data and its header are written
together, and its CRC-32 covers the settings.

What was tested:

| Test | Result | Status |
|---|---|---|
| Newest catalog copy damaged by one byte | The older copy is used | Verified in the simulator |
| Upload stopped in the middle, upload with a wrong CRC-32 | No new item, free space unchanged | Verified in the simulator |
| Uploads read back, replace, delete, rename, order, and a reload of the firmware with cleared SRAM | Data identical byte for byte, library and settings unchanged | Verified on the device |
| Power off for about 5 s while nothing is written | Base item, library, and settings are back | Verified on the device |
| Power cut during an upload or during a catalog write | | Not tested on the device |

Two details limit the protection. The CRC-32 of the catalog covers the entries, but not the sequence
number and the other header fields. A header that was written only in part is recognized by a
wrong magic word, entry count, or CRC-32; a wrong sequence number alone would go unnoticed. And if
both copies are damaged, for example by a chip defect, the library counts as not formatted, and the
settings return to their defaults.

## Free space and fragmentation

For a new item, the firmware takes the first gap that is large enough, searching from address 0. It
never moves items. After several deletions, the free space can consist of many gaps.

Example with three items and a deletion:

| Step | Sectors 0-3 | Sector 4 | Sectors 5-8 | Sector 9 and up |
|---|---|---|---|---|
| Three items stored | 1: photo, 12,311 B | 2: calibration, 1,009 B | 3: cat, 14,335 B | free |
| Item 2 deleted | 1: photo | free | 3: cat | free |
| 12,311 B more stored | 1: photo | free, too small | 3: cat | 4: fits, 4 sectors |

`info` and `ls` therefore print two numbers: all free space and the largest block. A new item must fit
into the largest block. If the free space is enough but the largest block is not, read the items with
`get`, format the library, and upload them again.

Sizes to expect (Computed):

| Content | Space |
|---|---|
| Smallest item | 1 sector, 4 KB |
| Picture with a different 24-bit color in every pixel, the worst case | 12,311 B = 4 sectors |
| 255 pictures of the worst case, the maximum number of items | 4 MB of 15.81 MB |
| One animation that fills the library with worst-case frames of 12,295 B | 1,348 frames: 67 s at 20 frames/s |

## Item numbers

An item keeps its number when it is renamed, moved in the list, or replaced. After a deletion, the
number is not given out again, because the catalog header stores the next number. This matters because
the base item, playlists, and your own controllers refer to items by number: a deleted number gives
`not found` instead of showing something else. The counter also survives `format`. It starts again
after 65,535 numbers and then skips those in use.

The firmware does not check these references. If you delete the base item, the panel is dark until you
set another one. A playlist skips entries that no longer exist.

## What `format` does

`format` writes an empty catalog. It takes about as long as any other catalog change and does not erase
item data. Two consequences:

- **Deleted is not erased.** Old pictures stay in the chip until an upload overwrites them. Somebody
  with the chip or with an SWD connection can read them.
- **A backpack with a fresh custom firmware still holds the factory data.** Formatting overwrites
  only one copy of the catalog, the first time 0xFF2000-0xFF3FFF. The first upload then starts at
  address 0 and overwrites the beginning of the factory tables and fonts.

The installation itself writes nothing to the SPI flash. The first write happens when you format the
library, save a setting, or hold SW1 for 3 s. The factory firmware keeps its fonts, its settings, and
its programs in the library area, so it needs them back before it can work as before; see
[Restore the factory firmware](../how-to/restore-the-factory-firmware.md). The library uses the whole
area because the custom firmware has no use for the factory data, and a backup protects them better
than a reserved area.

## Speed

| Operation | Result | Limited by | Status |
|---|---|---|---|
| Upload, with erase | 21.4 and 21.6 kB/s | Wi-Fi module and serial link | Verified |
| Read back | 31.6 and 33.5 kB/s | The same | Verified |
| SPI bus, raw | 1,690 kB/s (13.5 MHz / 8) | SPI clock | Computed |

The transfer rates were measured with the firmware running from SRAM at CLK period 8, not again with
the installed firmware at period 18; see [Measurements](../reference/measurements.md#storage). At
21.5 kB/s, 1 MB takes 49 s, and a full library about 13 minutes (Computed). `LIVE`, `FILL`, and
`PLAY` write nothing to the flash.

Reading the item back at the end takes at least 0.6 s per MB (Computed from the SPI clock), and about
1 s per MB with the CRC-32 (an estimate). During this time the backpack does not answer. The driver
therefore waits longer for the last reply: about 10 s, plus 2 s for each full MB. If you write your own
sender, allow for this time. Items above 1 MB were not tested on the device.

## Wear

| Area | Erase per change | Changes until 100,000 cycles |
|---|---|---|
| Catalog | One of two copies | 200,000 uploads, deletions, or renames |
| Settings | One of two copies | 200,000 saves |
| Library | Each sector of the new item once | Depends on the place. Low addresses are reused first |

200,000 changes are about 55 a day for ten years (Computed from the datasheet minimum). There is no wear
leveling for the library. A controller that shows changing content should use `LIVE` or `FILL`, not
uploads, and should not save the brightness at each change.

## What is not protected

- **No check during playback.** The CRC-32 of an item is checked after the upload and by `get`. If a
  flash cell changes later, the player shows wrong pixels or stops.
- **No encryption.** The Wi-Fi password is stored as plain text, as in the factory firmware. A backup of
  the SPI flash contains it.
- **No undo.** `rm` and `format` ask for nothing on the device side; only the driver asks for `--yes`
  before it formats. Everybody on the network can send these commands.

## See also

- [Data formats](../reference/data-formats.md): clips, playlists, catalog, and settings byte by byte
- [Protocol](../reference/protocol.md): the upload commands
- [Design decisions](design-decisions.md#storage): alternatives that were not used
- [Use the driver](../how-to/use-the-driver.md)

[gd25]: https://cdn.components.ru/media/PDF/8036804.pdf

# Use the driver

This guide shows how to control a backpack with the custom firmware from your computer: show pictures,
fill the library, choose what plays after power-on, and change the settings. All options are listed in
the [command-line reference](../reference/command-line.md).

## Before you begin

- Install the custom firmware or run it from SRAM: see [Install the firmware](install-the-firmware.md)
  or [Get started](../getting-started.md). The image `fw_test.bin` shows live pictures but cannot
  store anything.
- Use Python 3.9 or later, and run the commands from the repository root.
- Optional, for all picture formats and for animated GIFs, install Pillow while the computer still has
  internet access:

  ```bash
  python3 -m pip install pillow
  ```

  Without Pillow, the driver reads PPM and BMP files of exactly 64 x 64 pixels, and on macOS the first
  frame of any common format.

- Join the Wi-Fi network of the backpack, `LEDPACK-` and four characters by default.

Check the connection:

```bash
python3 driver/ledfw.py info
```

```text
firmware 1.0, Wi-Fi ready (LEDPACK-1A2B), up 0:12:07
showing: base; refresh 245 Hz; brightness 128 (now 128)
library: 0 items, free 15.81 MB (largest block 15.81 MB), base item none
packets: 4 handled, 0 rejected
```

If you get `no answer`, see [Troubleshooting](troubleshooting.md#no-answer). If the library is not
formatted, see [Format the library](install-the-firmware.md#format-the-library).

## Show something now

These commands do not write to the library. They are *overrides*: they cover the base item until you
stop them.

1. Show a color, a picture, or an animation:

   ```bash
   python3 driver/ledfw.py fill ff0000
   python3 driver/ledfw.py live photo.jpg
   python3 driver/ledfw.py live cat.gif --loop
   ```

   An animation is sent from the computer frame by frame. Press Ctrl+C to end it. Animations in which
   every pixel changes reach about 4 frames/s over Wi-Fi (Verified); store those in the library
   instead.

2. Go back to the base item:

   ```bash
   python3 driver/ledfw.py stop
   ```

3. To let the base item come back by itself, give a time to live (TTL) in milliseconds:

   ```bash
   python3 driver/ledfw.py fill ff0000 --ttl 2000 --bright 255
   ```

   `--bright` applies to this command only. The power cap can reduce it.

## Store pictures and animations

1. Upload a file:

   ```bash
   python3 driver/ledfw.py put photo.jpg
   python3 driver/ledfw.py put cat.gif --name cat
   ```

   Each command prints the number of the item, for example `item 1: 12311 B`. You need the numbers for
   all other commands. Uploads run at about 21 kB/s (Verified).

2. To make an animation from single pictures, list them in order and set the time of each frame in
   milliseconds:

   ```bash
   python3 driver/ledfw.py put frame1.png frame2.png frame3.png --delay 200 --name blink
   ```

3. List the library:

   ```bash
   python3 driver/ledfw.py ls
   ```

   ```text
    id  type         bytes  name
     1  clip         12311  photo
     2  clip         14335  cat
     3  clip          1597  blink
   3 items, free 15.78 MB (largest block 15.78 MB)
   ```

4. Play an item over the base item:

   ```bash
   python3 driver/ledfw.py play 2
   python3 driver/ledfw.py play 2 --loop
   ```

   Without `--loop`, an animation plays once, and then the base item returns. A still picture stays
   until `stop`.

## Choose what plays after power-on

The *base item* plays after power-on and whenever no override is active.

1. Set it:

   ```bash
   python3 driver/ledfw.py base 2
   ```

   The setting is saved at once. `base 0` removes it, and the panel stays dark.

2. To show several items in turn, store a playlist and make it the base item:

   ```bash
   python3 driver/ledfw.py playlist show 1:5 2:3
   python3 driver/ledfw.py base 4
   ```

   `playlist` prints the number of the new item, here 4. `1:5` plays item 1 five times. A still
   picture lasts one second each time, so this list shows the photo for 5 seconds and then the
   animation three times.

### Change a playlist

The driver has no command to edit a playlist. Make a new one, set it as the base item, and delete the
old one:

```bash
python3 driver/ledfw.py playlist show2 1:10 2 3:4
python3 driver/ledfw.py base 5
python3 driver/ledfw.py rm 4
```

## Change the library

- Replace the content of an item. It keeps its number, so the base item and the playlists that use it
  stay correct. Give the name again, or the item gets the name of the file:

  ```bash
  python3 driver/ledfw.py put cat-new.gif --replace 2 --name cat
  ```

- Rename an item, or move items to the top of the list:

  ```bash
  python3 driver/ledfw.py rename 2 black-cat
  python3 driver/ledfw.py order 3 2
  ```

- Delete items. The others keep their numbers:

  ```bash
  python3 driver/ledfw.py rm 1 3
  ```

  If you delete the base item, the panel is dark until you set another one.

- Save an item to a file, and upload it again later or to another backpack:

  ```bash
  python3 driver/ledfw.py get 2 item-2.bin
  python3 driver/ledfw.py put item-2.bin --name cat
  ```

### Make room

An item needs one free block without a gap. If `put` reports `no space left`, compare the two numbers
in the last line of `ls`:

1. If the free space is too small, delete items.
2. If only the largest block is too small, the free space is in pieces. Save the items with `get`,
   empty the library with `python3 driver/ledfw.py format --yes`, and upload them again. The items get
   new numbers, so set the base item and the playlists again.

## Set the brightness

1. Try a value from 0 to 255:

   ```bash
   python3 driver/ledfw.py bright 96
   ```

2. Keep it after a restart:

   ```bash
   python3 driver/ledfw.py bright 96 --save
   ```

Notes:

- Bright pictures can stay darker than the value you set. The power cap limits them: an all-white
  picture gets at most brightness 128 by default. `info` prints the value in use after `now`.
- Below a brightness of about 49, the darkest colors lose their blue part first (Computed). See
  [Limitations](../explanation/limitations.md#dim-pictures-lose-dark-tones).

> **Warning:** `disp --pcap 255` switches the power cap off. The current of the panel was not measured.
> A power bank or cable that is too weak can fail at full white.

## Change the network name and password

1. Choose a name, and run:

   ```bash
   python3 driver/ledfw.py wifi MY-BACKPACK
   ```

2. Type the new password twice. It needs 8 to 63 characters and does not appear on the screen. Name
   and password can contain printable ASCII characters except the space, `,`, `"`, and `\`.

3. Join the new network. The old one disappears.

If you forget the password, hold SW1 on the controller board for 3 seconds. The default name and the
password `12345678` come back, and the library stays (Verified).

## Use the driver from Python

`ledfw.py` is also a module. This program moves a green square across the panel and sends only the
pixels that changed. Save it in the repository root:

```python
import sys
import time

sys.path.insert(0, "driver")
import ledfw

dev = ledfw.Dev()                      # for the simulator: ledfw.Dev("127.0.0.1")
live = ledfw.Live(dev, ttl=1000)       # 1 s after the last frame, the base item returns
for x in range(57):
    frame = [0] * ledfw.N              # 4,096 colors 0xRRGGBB, row by row from the top left
    for y in range(28, 36):
        for k in range(8):
            frame[y * 64 + x + k] = 0x00FF00
    live.show(frame)
    time.sleep(0.04)
```

For single signals, such as a brake light, see
[Control from your own hardware](control-from-your-own-hardware.md).

## Next steps

- [Command-line reference](../reference/command-line.md)
- [Control from your own hardware](control-from-your-own-hardware.md)
- [Storage](../explanation/storage.md): what happens in the SPI flash
- [Limitations](../explanation/limitations.md)
- [Troubleshooting](troubleshooting.md)

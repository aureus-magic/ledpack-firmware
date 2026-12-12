# Install the firmware

This guide shows how to write the custom firmware into the MCU flash, and how to set it up at the
first start: join its network, change the password, format the library, and upload a picture.

## What each step writes

| Step | MCU flash | SPI flash | How to undo it |
|---|---|---|---|
| Install | 9 pages of 2 KB, 0x08002000 to 0x080067FF | nothing | `tools/fw_flash.py restore` with your MCU backup |
| Save a setting: network, password, brightness, base item | nothing | one 4 KB sector at 0xFF0000 or 0xFF1000 | set the old value again; SW1 held for 3 s brings back the default name and password |
| `format` | nothing | an empty catalog, 8 KB at 0xFF2000 or 0xFF4000 | no undo; the custom library is empty, other data stay |
| Upload | nothing | 4 KB sectors from address 0: **the factory fonts are overwritten first** | `tools/restore_spi.py` with your SPI backup |

Until the first upload, the factory fonts and settings are still in the SPI flash. From the first
upload on, going back needs the SPI flash restored as well.

> **Important:** The complete way back to the factory firmware is not tested on hardware. Read the
> top of [Restore the factory firmware](restore-the-factory-firmware.md) before you decide.

The custom firmware has no phone app, text, clock, or update over Wi-Fi. Compare the two in
[Factory and custom firmware](../explanation/factory-vs-custom.md).

## Before you begin

- [Back up both flash memories](back-up-your-backpack.md), and keep a second copy of the folders.
- [Run the firmware from SRAM](../getting-started.md#run-the-firmware-from-sram) once. If the
  picture is wrong there, it will be wrong after the installation, too.
- Leave the ST-Link connected, and use a charged power bank.
- For animated GIFs, and on Linux for photos, install Pillow now, while the computer has internet
  access: `python3 -m pip install pillow`.

## Install

1. Check that the prebuilt image is complete:

   ```bash
   (cd firmware/prebuilt && shasum -a 256 -c SHA256SUMS)
   ```

   On Linux, `sha256sum` works the same way as `shasum -a 256`. To use an image that you compiled, see
   [Build and test](build-and-test.md).

2. Write the image. Replace the folder name with the one of your MCU backup:

   ```bash
   python3 tools/fw_flash.py install --backup backup/<date-time>-mcu/flash.bin
   ```

   Do not unplug anything until the command ends, with one exception: if a row of LEDs stays brightly
   lit, unplug the power bank at once. While the MCU is stopped, no program drives the panel, so do not
   rely on what it shows. A half-written image is repaired as described below.

   The tool does this:

   1. It refuses a backup that holds the custom firmware. Then it resets and stops the MCU, and
      compares the bootloader with the known version (CL_IAP V0.3) and with your backup. If they
      differ, or if the chip holds a factory program that is not the one in your backup, it ends
      before it erases anything.
   2. It erases and writes only the pages that the image needs. Its command filter refuses every
      address outside 0x08002000 to 0x0801FFFF, so the bootloader is not touched.
   3. It reads the bootloader, the parameter page, and the whole application area back and compares
      them.
   4. Only if everything matches, it restarts the MCU. The last line starts with
      `written and checked`.

3. Wait about 20 seconds. The panel stays dark, because the library is empty.

**If the command fails,** read its last lines:

| Message | State | What to do |
|---|---|---|
| `Nothing was written` | The old firmware is intact, but the MCU can still be stopped | Unplug the power bank for 5 seconds. Correct what the message names, and repeat |
| `The application area may be incomplete`, or a power cut in the middle | The MCU flash can hold half an image. The backpack does not start, but the bootloader and SWD still work | Check the wires, and run the same command again |
| `only the restart failed` | The new firmware is written and checked | Unplug the power bank for 5 seconds |

With bad contacts, add `--khz 240`; the default is 950 kHz.

## First start

Driver commands that only change something print nothing when they succeed.

### Join the network

1. On the computer, join the network `LEDPACK-xxxx`. The four characters come from the unique ID of
   the MCU. The password is `12345678`.

   In the first start after the installation, the network appeared after about 16 seconds (Verified;
   the cause was not examined). If you do not see it, press SW1 briefly: the panel shows the network
   name and the address for 5 seconds.

2. Check the connection:

   ```bash
   python3 driver/ledfw.py info
   ```

   The output looks like this:

   ```text
   firmware 1.0, Wi-Fi ready (LEDPACK-1A2B), up 0:01:05
   showing: base; refresh 245 Hz; brightness 128 (now 128)
   library: not formatted (ledfw.py format --yes)
   packets: 1 handled, 0 rejected
   ```

### Change the password

The default password is public, and the protocol has no authentication of its own: everybody who can
join the network controls the panel. Do this step at home, not in a crowd, because the new password
travels over a connection that is protected only by the default one.

1. Choose a name, and run:

   ```bash
   python3 driver/ledfw.py wifi MY-BACKPACK
   ```

   The driver asks for the new password twice and does not show it. Name: 1 to 32 characters.
   Password: 8 to 63 characters. Both accept printable ASCII characters except the space, `,`, `"`,
   and `\`.

2. The backpack stores the settings and restarts its network. Join the network again with the new
   name and password.

If you forget the password, see
[Forgotten password](troubleshooting.md#forgotten-password).

### Format the library

The library is the list of pictures and animations in the SPI flash. Formatting writes an empty
catalog. It does not erase the rest of the chip.

```bash
python3 driver/ledfw.py format --yes
```

### Upload a picture

> **Warning:** The first upload overwrites the start of the SPI flash, where the factory fonts are.
> Make sure that you have your SPI backup.

1. Upload a picture or an animated GIF:

   ```bash
   python3 driver/ledfw.py put picture.png --name picture
   ```

   The command prints the number of the new item, for example `item 1: 12311 B`. Uploads run at
   about 21 kB/s (Verified with a build that ran from SRAM).

2. Make it the base item, which is what the panel shows after power-on and whenever nothing else
   plays. Use the number from step 1:

   ```bash
   python3 driver/ledfw.py base 1
   ```

3. Unplug the power bank for 5 seconds, and plug it in again. The picture comes back without the
   computer.

### Disconnect the ST-Link

Unplug the ST-Link from the computer, then the power bank, and then pull the wires out of J4.
Everything else works over Wi-Fi. You need the ST-Link again to install another version or to restore
the factory firmware.

## Next steps

- [Use the driver](use-the-driver.md): live pictures, playlists, brightness.
- [Control the backpack from your own hardware](control-from-your-own-hardware.md)
- [Troubleshooting](troubleshooting.md)
- [Boot and safety](../explanation/boot-and-safety.md): why the bootloader stays and what can go wrong
- [Storage](../explanation/storage.md): how the library uses the SPI flash

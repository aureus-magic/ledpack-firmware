# Security policy

## Supported versions

Only the latest release receives security fixes.

## Report a vulnerability

Do not open a public issue for a security problem. Use GitHub private vulnerability reporting instead:

1. Open the **Security** tab of the repository.
2. Click **Report a vulnerability**.
3. Describe the problem, the affected version, and the steps to reproduce it.

You get an answer within 14 days.

## What protects the backpack

With the custom firmware, the password of its Wi-Fi network is the **only** access control.

| Property | State |
|---|---|
| Network | Access point only. The custom firmware joins no other network and has no connection to the internet. After a reset, the Wi-Fi module can act as a station until it gets the mode command; see [Starting the module](docs/explanation/wifi-link.md#starting-the-module) |
| Encryption | The firmware asks the Wi-Fi module for its `AES` mode, with a password of 8 to 63 characters. This is taken to be WPA2-PSK (Inferred); it was not checked with a Wi-Fi analyzer |
| Default password | `12345678`, the same as in the factory firmware and publicly known |
| Protocol | No login and no encryption of its own. The CRC detects damaged data, not forged data |
| Password on the network | No command returns it, only its length |
| MCU flash | No command can write to it, and the firmware contains no code for that. A member of the network cannot replace the firmware |

## What is not protected

- **Everybody on the network has full control.** They can show pictures, delete the library, and change
  the Wi-Fi name and password.
- **The button SW1** on the controller board restores the default name and password when somebody holds
  it for 3 s. Whoever can open the backpack can get in.
- **The SWD pads** on the controller board give full access to both flash memories. The read protection
  of the MCU is off on the tested unit, and the tools do not change it.
- **The password is stored in plain text** in the SPI flash.
- **Images have no signature.** The install tool compares and reads back what it writes, but it does
  not check who made an image. Compare prebuilt images with `firmware/prebuilt/SHA256SUMS`.

## What to do

1. Change the default name and password after the installation. The command asks for the new password:

   ```bash
   python3 driver/ledfw.py wifi MyBackpack
   ```

2. Choose a password that you use nowhere else. It can be read from the board.

3. Keep your dumps private. A dump of the SPI flash holds the Wi-Fi password and, if the factory
   firmware wrote it, the device ID. A dump of the SRAM can hold them too. Do not attach files from
   `backup/` to an issue.

## Scope

In scope:

- The firmware's handling of data from the network: the parser of the Wi-Fi module's output (`wifi.c`),
  the commands (`proto.c`), the storage (`store.c`), and the picture decoder (`play.c`). Examples are a
  memory access out of bounds, or a way to write outside the intended areas of the SPI flash.
- The driver's handling of image files and of replies from the network (`driver/ledfw.py`).
- The tools in `tools/`, especially any way to make them write to the bootloader or the option bytes.

Out of scope, because they are known properties described on this page: control by members of the Wi-Fi
network, and access by somebody who holds the board. The factory firmware, the AT firmware of the Wi-Fi
module, and the vendor's apps are not part of this project.

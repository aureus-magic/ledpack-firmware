# Changelog

All notable changes to this project are documented in this file.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/).

## [Unreleased]

## [1.0.0] - 2026-12-12

First public release, for the controller board EX-YW-V01S02 (GD32F105RBT6) with a 64 × 64 panel.

### Added

- **Firmware 1.0** (`FW_VERSION` 0x0100), installed behind the factory bootloader at 0x08002000:
  - Display with 8 bits per color, driven by timers and DMA: 245 Hz at the default brightness of 128
    and a CLK of 6 MHz, gamma correction, brightness 0 to 255, and a power cap.
  - Library in the SPI flash with up to 255 items (clips and playlists), a base item for the start, and
    two copies of the settings and of the catalog.
  - Overrides with their own brightness and a time limit (TTL): a color, a live picture, or an item.
  - Own Wi-Fi network `LEDPACK-xxxx`; the name and the password can be changed over Wi-Fi.
  - UDP protocol `LP` on port 9090 with a CRC and one reply per request. A repeated request is not
    carried out twice.
  - Button SW1: status screen, and reset of the Wi-Fi name and password.
  - Watchdog, and a fault handler that switches the panel off.
- **Prebuilt images**: `fw_flash.bin` for the MCU flash, and `fw_test.bin`, `fw_ram.bin`, and
  `fw_probe.bin`, which run from SRAM. The build with xPack GNU Arm Embedded GCC 15.2.1-1.1 reproduces
  them byte for byte on macOS and on Linux.
- **Driver** `driver/ledfw.py`: command line and Python API in one file, standard library only. It
  shows and stores pictures and animations, manages the library, and changes the settings.
- **Tools** for an ST-Link and OpenOCD: backup of the MCU flash and of the SPI flash, start of an image
  from SRAM, installation with a comparison after writing, and restoring the factory firmware from a
  backup. Tools over Wi-Fi: writing the SPI flash back, and test pictures. A landing probe measures the
  timing of the display DMA.
- **Tests without hardware**: a simulator of the firmware, and a simulated OpenOCD for the tools.
- **Documentation**: tutorial, how-to guides, reference, and explanation pages, with a status for each
  technical claim, and the raw data of the landing probe.

### Known limitations

- The complete way back to the factory firmware was not tested on hardware.
- All measurements come from one backpack. The driver was tested with a backpack on macOS only.
- No update over Wi-Fi, no text, clock, effects, or schedules, and no phone app. See
  [Limitations](docs/explanation/limitations.md).

[Unreleased]: https://github.com/aureus-magic/ledpack-firmware/compare/v1.0.0...HEAD
[1.0.0]: https://github.com/aureus-magic/ledpack-firmware/releases/tag/v1.0.0

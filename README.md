# Open firmware for the 64 × 64 Wi-Fi LED backpack (GD32F105, controller EX-YW-V01S02)

[![CI](https://github.com/aureus-magic/ledpack-firmware/actions/workflows/ci.yml/badge.svg)](https://github.com/aureus-magic/ledpack-firmware/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![MCU: GD32F105RBT6](https://img.shields.io/badge/MCU-GD32F105RBT6-blue.svg)
![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue.svg)
![Platforms: macOS | Linux](https://img.shields.io/badge/platform-macOS%20%7C%20Linux-lightgrey.svg)

**ledpack-firmware** replaces the factory firmware of Wi-Fi LED backpacks with a square
**64 × 64 RGB screen** that work with the **LED Space** app. The repository contains:

- the **firmware**: C source, build script and prebuilt images for the controller board
  `EX-YW-V01S02`;
- the **driver** `ledfw.py`, a command line and Python API for pictures, animations, live
  updates and the picture library;
- **SWD tools** that back up the board, run the firmware from SRAM without touching the flash,
  install it and restore the factory program;
- a **technical analysis** of the hardware, the factory firmware and this firmware: what
  differs, why it is built this way, and the measurement or document behind each statement.

> [!WARNING]
> You need an SWD programmer (an ST-Link V2 or a clone) wired to the controller board. All
> results come from one backpack. The way back to the factory firmware is documented, and it ran in
> software with a firmware simulator and a CPU emulator, but it is **not tested on hardware**.
> Make a full backup first; the install tool does not write without a backup of the MCU flash.

## Factory firmware and this firmware at a glance

| | Factory firmware `V2.7.4` | This firmware 1.0 |
|---|---|---|
| Color depth | 5 bits per color, 32 levels | 8 bits per color, 186 levels after the built-in gamma curve |
| Refresh rate | about 83 Hz (computed) | 245 Hz at the default brightness (measured), about 182 Hz at full brightness (computed) |
| Pixel data to the panel | CPU, in a timer interrupt | DMA, clocked by timers |
| Brightness | 15 steps | 0 to 255, with a power cap for bright pictures |
| Picture change | no tearing (double buffer) | tearing possible (one buffer) |
| Full-screen live picture | 0.52 to 0.63 s at 5 bits | 0.23 to 0.24 s at 8 bits with few colors, 0.55 to 0.58 s with 24-bit noise (computed) |
| Live change in one datagram | 53 to 147 ms (16 × 16 pixels, 5 bits) | 31 to 36 ms (8 × 8 pixels, 8 bits) |
| Store one picture | about 1.3 s | 0.3 to 0.4 s (items of 2 to 4 KB) |
| Wi-Fi | access point and station, vendor cloud | access point only, no internet connection |
| Wi-Fi name and password | name `YS` + device ID, password through the app | both set over Wi-Fi, reset with the button SW1 |
| Phone app, text, clock, effects, schedules | yes | no: the computer draws every picture |
| Firmware update without a programmer | yes, through the app | no |
| Program size | 93,636 bytes | 17,524 bytes |
| Source code | closed | MIT |

The factory firmware is the better choice if you use the phone app, the built-in text or the
clock. The full table, with a status for every value and the reasons for the differences, is in
[Factory and custom firmware compared](docs/explanation/factory-vs-custom.md).

## Is this your board?

The firmware runs only on this hardware. Compare the markings before you connect anything.

| Part | Marking |
|---|---|
| Controller board | `EX-YW-V01S02`, `2018.07.25` |
| MCU | GigaDevice `GD32F105RBT6` (128 KB flash, 64 KB SRAM) |
| SPI flash | GigaDevice `GD25Q127` (16 MB) |
| Wi-Fi module | 99IOT `AFW121T` (Realtek RTL8710BX) |
| Panel | `P3.75-2121-32S-64X64-V1.2`, HUB75E, 1/32 scan |
| Factory Wi-Fi network | `YS` followed by the device ID |

<p>
  <img src="docs/images/controller-board.jpg" alt="Controller board EX-YW-V01S02 with numbered parts: MCU, SPI flash, Wi-Fi module, SWD pads J4 and button SW1" width="490">
  <img src="docs/images/panel-back.jpg" alt="Back of the 64 × 64 LED panel with labeled parts and the controller board" width="300">
</p>

Backpacks with Bluetooth, and controller boards with other markings, are different hardware.
Details: [Hardware](docs/reference/hardware.md).

## How it works

```mermaid
flowchart LR
  C["Computer or<br/>microcontroller"] -- "Wi-Fi, UDP 9090" --> W["Wi-Fi module<br/>AFW121T"]
  W -- "UART 460800 baud<br/>DMA" --> M["MCU GD32F105<br/>108 MHz"]
  M <-- "SPI" --> F["SPI flash 16 MB<br/>library, settings"]
  M -- "HUB75E<br/>timers and DMA" --> P["LED panel<br/>64 × 64, 1/32 scan"]
```

The firmware has one main loop, two interrupts, no operating system and no vendor library.
Timers and DMA move the pixel data, so the main loop is free for the Wi-Fi link, the SPI flash
and the decoder for animations.

Some decisions and the facts behind them:

| Decision | Reason | Evidence |
|---|---|---|
| Pixel clock 6 MHz, although the panel also works at 13.5 MHz | The receive DMA of the Wi-Fi link delays the display DMA by about 8 clock ticks (74 ns). At 13.5 MHz the delayed data arrives after the panel has read it. | 4.94 % of the sampled words missed the time window at 13.5 MHz, 0 of 897,137 at 6 MHz |
| One picture buffer | Two buffers at 8 bits need 64 KB, which is the whole SRAM | computed |
| UART at 460,800 baud | 230,400 baud limits the link, 576,000 and 691,200 are refused by the module, 921,600 produces errors | measured |
| UDP with a reply for every request | The module drops packets without notice. The sender repeats a request, and the firmware recognizes the repetition | 54 to 98 % delivered in a one-way flood |
| The factory bootloader stays | The application does not need to replace it, and no tool here writes to it | the install tool checks its hash and compares it before and after |
| No code that writes the MCU flash | No command and no error in the storage code can overwrite the program or the bootloader | the build fails if an address of the flash controller appears |

<p>
  <img src="docs/images/landing-histogram.svg" alt="Two histograms of the time at which the data word reaches the panel pins. At a clock of 13.5 MHz, 4.94 percent of the words arrive outside the accepted window. At 6 MHz none do." width="760">
</p>

All decisions with their alternatives are in [Design decisions](docs/explanation/design-decisions.md).
The display timing is explained in [Display engine](docs/explanation/display-engine.md).

## Quick start

You need the backpack with its USB power bank, an ST-Link V2, three wires,
[OpenOCD](https://openocd.org/), Python 3.9 or later, and a computer with 2.4 GHz Wi-Fi.

1. Get the code:

   ```bash
   git clone https://github.com/aureus-magic/ledpack-firmware.git
   cd ledpack-firmware
   ```

   On Linux, PNG and JPEG files need Pillow. Install it now, because the computer usually has no
   internet access on the network of the backpack: `python3 -m pip install pillow`.

2. Connect the ST-Link to the pads `G`, `JTCK` and `JTMS` of J4, then read the chip ID. This
   writes nothing:

   ```bash
   python3 tools/swd_read.py id
   ```

3. Back up the MCU flash and the SPI flash:

   ```bash
   python3 tools/swd_read.py dump
   python3 tools/spi_dump.py
   ```

4. Try the firmware from SRAM. The flash stays as it is, and switching the backpack off and on
   brings the factory firmware back:

   ```bash
   python3 tools/fw_ram.py start
   ```

5. Join the Wi-Fi network of the backpack and show a color, then a picture:

   ```bash
   python3 driver/ledfw.py info
   python3 driver/ledfw.py fill 0040ff
   python3 driver/ledfw.py live photo.png
   ```

To keep the firmware, follow [Install the firmware](docs/how-to/install-the-firmware.md). The
first test is described step by step in [Get started](docs/getting-started.md).

## Documentation

| Type | Pages |
|---|---|
| Tutorial | [Get started](docs/getting-started.md) |
| How-to guides | [Back up your backpack](docs/how-to/back-up-your-backpack.md) · [Install the firmware](docs/how-to/install-the-firmware.md) · [Use the driver](docs/how-to/use-the-driver.md) · [Control from your own hardware](docs/how-to/control-from-your-own-hardware.md) · [Build and test](docs/how-to/build-and-test.md) · [Restore the factory firmware](docs/how-to/restore-the-factory-firmware.md) · [Troubleshooting](docs/how-to/troubleshooting.md) |
| Reference | [Hardware](docs/reference/hardware.md) · [Factory firmware](docs/reference/factory-firmware.md) · [Custom firmware](docs/reference/custom-firmware.md) · [Command line](docs/reference/command-line.md) · [Network protocol](docs/reference/protocol.md) · [Data formats](docs/reference/data-formats.md) · [Measurements](docs/reference/measurements.md) |
| Explanation | [Factory and custom firmware compared](docs/explanation/factory-vs-custom.md) · [Design decisions](docs/explanation/design-decisions.md) · [Display engine](docs/explanation/display-engine.md) · [Wi-Fi link](docs/explanation/wifi-link.md) · [Storage](docs/explanation/storage.md) · [Boot and safety](docs/explanation/boot-and-safety.md) · [Limitations and test status](docs/explanation/limitations.md) |

The pages mark facts with a status: Verified, From the code, Datasheet, Computed, Inferred or
Not tested. [Measurements](docs/reference/measurements.md#status-labels) defines the labels and
describes how each value was measured.

## Repository layout

| Path | Content |
|---|---|
| [`firmware/`](firmware/) | Source of the firmware, `build.sh`, and `prebuilt/` with images and checksums |
| [`driver/ledfw.py`](driver/ledfw.py) | Driver: command line and Python API in one file, standard library only |
| [`tools/`](tools/) | Backup, test from SRAM, install, restore, and measurement tools |
| [`tests/`](tests/) | Offline tests with a firmware simulator and a simulated programmer |
| [`docs/`](docs/) | Documentation and [raw measurement data](docs/reference/data/) |

On macOS and on Linux, a build with the xPack GNU Arm Embedded GCC 15.2.1-1.1 reproduces the prebuilt
images byte for byte. See [Build and test](docs/how-to/build-and-test.md).

## Project status

Version 1.0.0. The firmware runs from the flash of one backpack. The driver was tested on
macOS. Linux was not tested with a backpack, and Windows is not tested. Known gaps, weak points
and untested parts are listed in [Limitations and test status](docs/explanation/limitations.md).

Reports from other units are welcome. See [Contributing](CONTRIBUTING.md).

## Related repositories

| Repository | Use it for |
|---|---|
| [led-space-wifi-backpack](https://github.com/aureus-magic/led-space-wifi-backpack) | The same backpack with its **factory** firmware: driver and protocol documentation, no programmer needed |
| [ledpack-factory-firmware](https://github.com/aureus-magic/ledpack-factory-firmware) | Images of the factory firmware for repair and for the way back |

## Other languages

### Po polsku

Otwarte oprogramowanie (firmware) dla **plecaka LED z Wi-Fi** z kwadratowym ekranem
**64 × 64 RGB**, sprzedawanego z aplikacją **LED Space**. Działa na płytce sterownika
`EX-YW-V01S02` z mikrokontrolerem GD32F105RBT6. W repozytorium są:

- kod źródłowy w C, gotowe obrazy i skrypt budowania,
- sterownik `ledfw.py` na komputer (macOS, Linux): obrazy, animacje, podgląd na żywo
  i biblioteka w pamięci 16 MB,
- narzędzia do kopii zapasowej, próby z pamięci RAM, instalacji i powrotu do programu
  fabrycznego przez złącze SWD,
- analiza techniczna: sprzęt, porównanie z firmware fabrycznym oraz powody decyzji
  projektowych z wynikami pomiarów.

Najważniejsze różnice względem programu fabrycznego: 8 zamiast 5 bitów na kolor, odświeżanie
245 Hz zamiast około 83 Hz, szybsze wysyłanie obrazów, własna nazwa i hasło sieci Wi-Fi, brak
połączeń z chmurą producenta. Nie ma aplikacji na telefon, wbudowanych napisów, zegara ani
aktualizacji przez Wi-Fi.

Do instalacji potrzebny jest programator ST-Link V2. Wszystkie pomiary pochodzą z jednego
egzemplarza, a powrót do programu fabrycznego sprawdzono tylko w symulatorze i emulatorze, nie na
urządzeniu. Przed instalacją wykonaj kopię całej pamięci. Zacznij od [Quick start](#quick-start).
Pozostała dokumentacja jest po angielsku.

- **Deutsch:** Offene Firmware für WLAN-LED-Rucksäcke mit 64 × 64-RGB-Display und der App
  „LED Space“ (Controller `EX-YW-V01S02`, GD32F105): 8 Bit pro Farbe, 245 Hz, Bilder und
  Animationen vom Computer aus. Zum Installieren ist ein ST-Link V2 nötig.
- **Español:** firmware abierto para mochilas LED Wi-Fi con pantalla RGB de 64 × 64 y la app
  «LED Space» (controlador `EX-YW-V01S02`, GD32F105): 8 bits por color, 245 Hz, imágenes y
  animaciones desde el ordenador. Para instalarlo se necesita un ST-Link V2.
- **Français :** firmware libre pour les sacs à dos LED Wi-Fi avec écran RVB 64 × 64 et
  l'application « LED Space » (contrôleur `EX-YW-V01S02`, GD32F105) : 8 bits par couleur,
  245 Hz, images et animations depuis l'ordinateur. L'installation demande un ST-Link V2.
- **中文：** WiFi LED 背包屏（64 × 64 全彩，App「LED Space」，控制板 `EX-YW-V01S02`，GD32F105）的开源固件：
  每色 8 位、245 Hz 刷新率，可从电脑发送图片和动画。安装需要 ST-Link V2。

## Contributing

Measurements from other units, bug reports and pull requests are welcome. Read
[CONTRIBUTING.md](CONTRIBUTING.md) first. To report a security problem, follow
[SECURITY.md](SECURITY.md).

## License

[MIT](LICENSE) for everything in this repository. The factory firmware is not part of it.

## Disclaimer

This is an independent project. It is not affiliated with, endorsed by or supported by Shenzhen
Yanse Technology Co., Ltd., the app publishers or any seller of these backpacks. Product names
and trademarks belong to their owners and are used only to identify compatible hardware.

Installing this firmware replaces the program of your device and can make it unusable. Very
bright flashing pictures can trigger seizures in people with photosensitive epilepsy. The
software is provided "as is", without warranty of any kind. Use it at your own risk.

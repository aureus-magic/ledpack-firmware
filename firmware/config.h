/* config.h: defaults of the LED backpack firmware. */
#ifndef CONFIG_H
#define CONFIG_H

/* Wi-Fi access point. SW1 held for 3 s brings these back (the library stays). */
#define WIFI_SSID_PREFIX "LEDPACK-"     /* + 4 hex digits from the MCU unique ID */
#define WIFI_DEFAULT_PSK "12345678"     /* same as the factory default: change it after the first start */

/* Display. Timing in 108 MHz ticks: CLK period 18 = 6 MHz with 1 extra edge per shift,
 * LSB time 48 = 0.44 us: 245 Hz at brightness 128 (docs/explanation/display-engine.md). */
#define DEF_BRIGHT  128
#define DEF_GAMMA   1
#define DEF_PCAP    128     /* power cap: all-white gets at most this brightness; a choice, not calibrated by current */
#define DEF_PERIOD  18      /* CLK 6 MHz: Wi-Fi traffic cannot push a word past its edge (disp.c) */
#define DEF_EXTRA   1
#define DEF_UNIT    48

#endif

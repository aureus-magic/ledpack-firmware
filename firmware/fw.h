/* fw.h: LED backpack firmware (GD32F105RBT6, 64x64 HUB75, AFW121T Wi-Fi), shared API.
 *
 * Portable parts (store.c, play.c, proto.c) talk to the hardware only through the
 * platform functions below. They come from hw.c + disp.c + wifi.c on the backpack
 * and from sim.c on a computer (UDP on localhost, flash in a file, frame dumped as PPM).
 *
 * ---------------------------------------------------------------- UDP protocol
 * Port 9090 (backpack AP: 192.168.43.1). One datagram = one request, one reply.
 * All numbers little-endian.
 *
 *   request: 'L' 'P' cmd flags  seq:u16  len:u16  payload[len]  crc:u16
 *   reply:   'L' 'P' cmd|0x80 status  seq:u16  len:u16  payload[len]  crc:u16
 *
 * crc = CRC-16/CCITT-FALSE (poly 0x1021, init 0xFFFF) over everything before it.
 * flags bit 0 = no reply (fire-and-forget, e.g. a bike controller repeating FILL).
 * Bad magic / crc / length: dropped without a reply.
 *
 * Overrides (FILL, PLAY, LIVE) replace what is shown. ttl_ms > 0: the override ends
 * when no new override arrives within ttl_ms, and the base item comes back. A bike
 * controller repeats e.g. FILL red every 100 ms with ttl 300 ms while braking.
 * bright 0 = use the global brightness. All overrides are cut by the power cap.
 *
 * Image data ("ops"), used by LIVE and by clip frames; pixels p = y*64 + x,
 * x = 0 left, y = 0 top, raster order, starting at p = 0:
 *   op byte: kind = op >> 6, count = (op & 63) + 1; count 64 = 64 + next u16
 *     kind 0  SKIP count     pixels stay as they are
 *     kind 1  RUN count      one colour follows, count pixels get it
 *     kind 2  LITERAL count  count colours follow
 *   colour = 1 palette index byte when the palette is not empty, else R G B.
 *   Pixels after the last op stay as they are.
 *
 * Items in the library (type 1 clip, 2 playlist, others stored as they are):
 *   clip:     "CLP1" frames:u16 flags:u16 pal_n:u16 rsv:u16 rsv:u32, pal_n x RGB,
 *             then per frame: dur_ms:u16 size:u16 ops[size].
 *             Frame 0 must set every pixel (it also follows the last frame on a loop).
 *             One frame with dur_ms 0 = a still image.
 *   playlist: "PLS1" count:u16 rsv:u16, then count x (id:u16 repeat:u16); loops.
 */
#ifndef FW_H
#define FW_H
#include <stdint.h>

#define FW_VERSION 0x0100u          /* 1.0 */
#define UDP_PORT   9090u
#define W 64u
#define H 64u

enum {                              /* commands */
    C_INFO = 0x01, C_BRIGHT = 0x02, C_FILL = 0x03, C_LIVE = 0x04, C_PLAY = 0x05, C_STOP = 0x06,
    C_BASE = 0x07,
    C_LIST = 0x10, C_PUT_BEGIN = 0x11, C_PUT_DATA = 0x12, C_PUT_END = 0x13, C_GET = 0x14,
    C_DEL = 0x15, C_RENAME = 0x16, C_ORDER = 0x17, C_FORMAT = 0x18,
    C_CFG = 0x20, C_WIFI = 0x21, C_DISP = 0x22, C_REBOOT = 0x2F,
};
enum {                              /* reply status */
    S_OK, S_BAD_CMD, S_BAD_ARG, S_BAD_STATE, S_NO_SPACE, S_NOT_FOUND, S_IO, S_CRC, S_BUSY,
    S_NO_LIBRARY,
};
enum { T_CLIP = 1, T_PLAYLIST = 2 };
enum { M_BASE, M_FILL, M_PLAY, M_LIVE, M_STATUS };   /* what is on the panel */

#define FORMAT_MAGIC 0x544D5246u    /* "FRMT" */
#define REBOOT_MAGIC 0x544F4F42u    /* "BOOT" */
#define MAX_DATA 1024u              /* largest data block in PUT_DATA / GET */
#define MAX_PKT  1460u              /* largest datagram accepted */

/* ------------------------------------------------------------ platform */
uint32_t now_ms(void);
void wdt_feed(void);
void sys_reboot(void);
uint32_t dev_uid16(void);           /* 16 bits from the MCU unique ID */

/* display */
void disp_pixel(uint32_t x, uint32_t y, uint32_t rgb);   /* 0xRRGGBB, before gamma */
void disp_fill(uint32_t rgb);
void disp_set(uint32_t bright, uint32_t gamma);           /* 0..255; gamma takes effect on new pixels */
void disp_timing(uint32_t period, uint32_t extra, uint32_t unit);
uint32_t disp_load(void);           /* lit share of all-white at full brightness, 0..65535 */
uint32_t disp_hz_x10(void);

/* SPI NOR flash, 16 MB */
#define FLASH_SIZE 0x1000000u
int flash_read(uint32_t a, void *buf, uint32_t n);
int flash_erase(uint32_t a, uint32_t size);              /* 4096 or 65536, aligned */
int flash_prog(uint32_t a, const void *buf, uint32_t n); /* inside one 256 B page */

/* network: wifi.c (or sim.c) calls proto_rx() per datagram, replies go to the sender */
typedef struct { uint8_t n, b[39]; } peer_t;
int net_send(const peer_t *p, const uint8_t *d, uint32_t n);
void net_reconfig(void);            /* restart the access point with cfg.ssid / cfg.psk */
uint32_t net_state(void);           /* 0..9, 9 = ready */

/* ------------------------------------------------------------ portable */
void proto_rx(const peer_t *p, const uint8_t *d, uint32_t n);
extern uint32_t st_rx, st_bad;      /* datagrams handled / rejected */

uint32_t crc32_upd(uint32_t c, const void *p, uint32_t n);

/* settings (store.c) */
typedef struct {
    char ssid[33], psk[65];         /* NUL-terminated */
    uint8_t bright, gamma, pcap;    /* global brightness, gamma 2.2 on/off, power cap (255 = off) */
    uint8_t period, extra, unit;    /* display: CLK period, extra CLK edges, LSB time (108 MHz ticks) */
    uint16_t base;                  /* base item id, 0 = none (dark) */
} cfg_t;
extern cfg_t cfg;
void cfg_load(void);
int cfg_save(void);
void cfg_wifi_defaults(void);
int cfg_wifi_ok(const char *s, uint32_t n, uint32_t min, uint32_t max);

/* library (store.c) */
typedef struct {                    /* 32 B, as stored in the catalog */
    uint32_t addr, len, crc;
    uint16_t id;
    uint8_t type, flags;
    char name[16];                  /* not NUL-terminated when 16 long */
} item_t;
void lib_load(void);
int lib_ok(void);                   /* catalog present (formatted) */
uint32_t lib_count(void);
int lib_at(uint32_t i, item_t *e);
int lib_find(uint16_t id, item_t *e);
void lib_space(uint32_t *free_b, uint32_t *largest_b);
int lib_format(void);
int lib_put_begin(uint32_t len, uint32_t crc, uint8_t type, uint8_t flags, uint16_t repl,
                  const char *name, uint16_t *id, uint32_t *addr);
int lib_put_data(uint16_t id, uint32_t off, const uint8_t *d, uint32_t n, uint32_t *next);
int lib_put_end(uint16_t id);
int lib_get(uint16_t id, uint32_t off, uint8_t *d, uint32_t max, uint32_t *n);
int lib_del(uint16_t id);
int lib_rename(uint16_t id, const char *name);
int lib_order(const uint8_t *ids, uint32_t n);

/* player (play.c) */
void play_init(void);
void play_poll(void);
void play_fill(uint32_t rgb, uint32_t ttl, uint32_t bright);
int play_live(const uint8_t *d, uint32_t n, uint32_t ttl, uint32_t bright);
int play_item(uint16_t id, uint32_t ttl, uint32_t bright, uint32_t loop);
void play_stop(void);
void play_restart(void);            /* base or settings changed: start over */
void play_forget(uint16_t id);      /* item deleted / replaced: stop reading it */
void play_status(uint32_t what);    /* SW1: 0 = status screen, 1 = "WIFI RESET" */
void play_bright(void);             /* global brightness / power cap changed */
uint32_t play_mode(void);
uint16_t play_id(void);
uint32_t play_eff_bright(void);

#endif

/* proto.c: UDP commands (portable). Packet format and commands: fw.h. */
#include "fw.h"
#include <string.h>

uint32_t st_rx, st_bad;
static uint8_t out[10u + 3u + 30u * 32u + MAX_DATA];   /* LIST (963 B) or GET (MAX_DATA) */
static uint32_t pend;               /* after the reply: 1 = restart Wi-Fi, 2 = reboot */
static peer_t last_peer;            /* the request answered last (its reply is still in out[]) */
static uint32_t last_key, last_len;

static uint16_t crc16(const uint8_t *p, uint32_t n)
{
    uint32_t c = 0xFFFFu;
    while (n--) {
        c ^= (uint32_t)*p++ << 8;
        for (uint32_t k = 0; k < 8u; k++)
            c = c & 0x8000u ? (c << 1) ^ 0x1021u : c << 1;
    }
    return (uint16_t)c;
}

static uint32_t g16(const uint8_t *p) { return (uint32_t)p[0] | (uint32_t)p[1] << 8; }
static uint32_t g32(const uint8_t *p) { return g16(p) | g16(p + 2) << 16; }

static uint8_t *p16(uint8_t *o, uint32_t v)
{
    o[0] = (uint8_t)v;
    o[1] = (uint8_t)(v >> 8);
    return o + 2;
}

static uint8_t *p32(uint8_t *o, uint32_t v) { return p16(p16(o, v), v >> 16); }

static uint8_t *pstr(uint8_t *o, const char *s)
{
    uint32_t n = (uint32_t)strlen(s);
    *o++ = (uint8_t)n;
    memcpy(o, s, n);
    return o + n;
}

static uint32_t handle(uint32_t cmd, const uint8_t *a, uint32_t n, uint8_t **op)
{
    uint8_t *o = *op;
    uint32_t r = S_OK, v, w;
    switch (cmd) {
    case C_INFO:
        lib_space(&v, &w);
        o = p16(o, FW_VERSION);
        *o++ = (uint8_t)net_state();
        *o++ = (uint8_t)play_mode();
        o = p32(o, now_ms());
        o = p16(o, disp_hz_x10());
        *o++ = cfg.bright;
        *o++ = (uint8_t)play_eff_bright();
        o = p16(o, lib_ok() ? lib_count() : 0xFFFFu);
        o = p32(o, v);
        o = p32(o, w);
        o = p16(o, cfg.base);
        o = p16(o, play_id());
        o = p32(o, st_rx);
        o = p32(o, st_bad);
        o = pstr(o, cfg.ssid);
        break;
    case C_BRIGHT:
        if (n < 1u)
            return S_BAD_ARG;
        cfg.bright = a[0];
        play_bright();
        if (n > 1u && a[1])
            r = (uint32_t)cfg_save();
        break;
    case C_FILL:                    /* r g b bright ttl:u16 */
        if (n < 6u)
            return S_BAD_ARG;
        play_fill((uint32_t)a[0] << 16 | (uint32_t)a[1] << 8 | a[2], g16(a + 4), a[3]);
        break;
    case C_LIVE:                    /* ttl:u16 bright pal_n pal ops */
        if (n < 4u)
            return S_BAD_ARG;
        r = (uint32_t)play_live(a + 3, n - 3u, g16(a), a[2]);
        break;
    case C_PLAY:                    /* id:u16 ttl:u16 bright flags */
        if (n < 6u)
            return S_BAD_ARG;
        r = (uint32_t)play_item((uint16_t)g16(a), g16(a + 2), a[4], a[5] & 1u);
        break;
    case C_STOP:
        play_stop();
        break;
    case C_BASE:
        if (n < 2u)
            return S_BAD_ARG;
        cfg.base = (uint16_t)g16(a);
        r = (uint32_t)cfg_save();
        play_restart();
        break;
    case C_LIST: {                  /* start:u16 -> total:u16 n:u8 entries */
        item_t e;
        if (n < 2u)
            return S_BAD_ARG;
        if (!lib_ok())
            return S_NO_LIBRARY;
        uint32_t s = g16(a), t = lib_count(), k = 0;
        o = p16(o, t);
        uint8_t *cnt = o++;
        for (; k < 30u && s + k < t; k++) {
            if (lib_at(s + k, &e))
                return S_IO;
            memcpy(o, &e, 32);
            o += 32;
        }
        *cnt = (uint8_t)k;
        break;
    }
    case C_PUT_BEGIN: {             /* len:u32 crc:u32 type flags repl:u16 name[16] -> id:u16 addr:u32 */
        uint16_t id = 0;
        uint32_t addr = 0;
        if (n < 28u)
            return S_BAD_ARG;
        r = (uint32_t)lib_put_begin(g32(a), g32(a + 4), a[8], a[9], (uint16_t)g16(a + 10),
                                    (const char *)a + 12, &id, &addr);
        o = p32(p16(o, id), addr);
        break;
    }
    case C_PUT_DATA:                /* id:u16 off:u32 data -> next:u32 */
        if (n < 6u || n - 6u > MAX_DATA)
            return S_BAD_ARG;
        r = (uint32_t)lib_put_data((uint16_t)g16(a), g32(a + 2), a + 6, n - 6u, &v);
        o = p32(o, v);
        break;
    case C_PUT_END:
        if (n < 2u)
            return S_BAD_ARG;
        r = (uint32_t)lib_put_end((uint16_t)g16(a));
        break;
    case C_GET:                     /* id:u16 off:u32 max:u16 -> data */
        if (n < 8u || g16(a + 6) > MAX_DATA)
            return S_BAD_ARG;
        r = (uint32_t)lib_get((uint16_t)g16(a), g32(a + 2), o, g16(a + 6), &v);
        o += v;
        break;
    case C_DEL:
        if (n < 2u)
            return S_BAD_ARG;
        r = (uint32_t)lib_del((uint16_t)g16(a));
        break;
    case C_RENAME:                  /* id:u16 name[16] */
        if (n < 18u)
            return S_BAD_ARG;
        r = (uint32_t)lib_rename((uint16_t)g16(a), (const char *)a + 2);
        break;
    case C_ORDER:                   /* id:u16 x count */
        if (n & 1u)
            return S_BAD_ARG;
        r = (uint32_t)lib_order(a, n / 2u);
        break;
    case C_FORMAT:
        if (n < 4u || g32(a) != FORMAT_MAGIC)
            return S_BAD_ARG;
        play_stop();
        r = (uint32_t)lib_format();
        play_restart();
        break;
    case C_CFG:                     /* ssid, psk length (never the psk), display settings */
        o = pstr(o, cfg.ssid);
        *o++ = (uint8_t)strlen(cfg.psk);
        *o++ = cfg.bright;
        *o++ = cfg.gamma;
        *o++ = cfg.pcap;
        *o++ = cfg.period;
        *o++ = cfg.extra;
        *o++ = cfg.unit;
        o = p16(o, cfg.base);
        break;
    case C_WIFI: {                  /* ssid_len ssid psk_len psk */
        cfg_t old = cfg;
        uint32_t sl = n ? a[0] : 0u, pk = n > 1u + sl ? a[1u + sl] : 0u;
        if (n != 2u + sl + pk || !cfg_wifi_ok((const char *)a + 1, sl, 1, 32) ||
            !cfg_wifi_ok((const char *)a + 2 + sl, pk, 8, 63))
            return S_BAD_ARG;
        memcpy(cfg.ssid, a + 1, sl);
        cfg.ssid[sl] = 0;
        memcpy(cfg.psk, a + 2 + sl, pk);
        cfg.psk[pk] = 0;
        r = (uint32_t)cfg_save();
        if (r != S_OK)
            cfg = old;              /* not stored: keep the network as it is */
        else
            pend = 1;
        break;
    }
    case C_DISP: {                  /* period extra unit gamma pcap save */
        uint32_t gam = cfg.gamma;
        if (n < 6u || a[0] < 6u || a[0] > 64u || a[1] > 3u || a[2] < 8u || a[2] > 250u || a[3] > 1u || !a[4])
            return S_BAD_ARG;
        cfg.period = a[0];
        cfg.extra = a[1];
        cfg.unit = a[2];
        cfg.gamma = a[3];
        cfg.pcap = a[4];
        disp_timing(cfg.period, cfg.extra, cfg.unit);
        play_bright();
        if (gam != cfg.gamma) {
            disp_set(play_eff_bright(), cfg.gamma);
            play_restart();
        }
        if (a[5])
            r = (uint32_t)cfg_save();
        break;
    }
    case C_REBOOT:
        if (n < 4u || g32(a) != REBOOT_MAGIC)
            return S_BAD_ARG;
        pend = 2;
        break;
    default:
        return S_BAD_CMD;
    }
    *op = o;
    return r;
}

void proto_rx(const peer_t *peer, const uint8_t *d, uint32_t n)
{
    if (n < 10u || n > MAX_PKT || d[0] != 'L' || d[1] != 'P' || g16(d + 6) + 10u != n ||
        crc16(d, n - 2u) != g16(d + n - 2u)) {
        st_bad++;
        return;
    }
    st_rx++;
    uint32_t key = 1u << 24 | g16(d + 4) << 8 | d[2];
    if (key == last_key && !memcmp(peer, &last_peer, sizeof *peer)) {
        net_send(peer, out, last_len);  /* the same request again (its reply got lost): answer, do not redo */
        return;
    }
    last_key = 0;
    uint8_t *o = out + 8;
    uint32_t st = handle(d[2], d + 8, n - 10u, &o), len = (uint32_t)(o - (out + 8));
    if (st != S_OK && d[2] != C_PUT_DATA && d[2] != C_PUT_BEGIN)
        len = 0;                    /* errors carry no data, except where it says what to do next */
    if (!(d[3] & 1u)) {
        out[0] = 'L';
        out[1] = 'P';
        out[2] = (uint8_t)(d[2] | 0x80u);
        out[3] = (uint8_t)st;
        out[4] = d[4];
        out[5] = d[5];
        p16(out + 6, len);
        p16(out + 8 + len, crc16(out, 8u + len));
        net_send(peer, out, 10u + len);
        last_peer = *peer;
        last_key = key;
        last_len = 10u + len;
    }
    if (pend == 1)
        net_reconfig();             /* waits for the reply to leave, then restarts the AP */
    else if (pend == 2)
        sys_reboot();
    pend = 0;
}

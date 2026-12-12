/* play.c: what the panel shows (portable).
 *
 * Base: the item cfg.base (clip or playlist) loops; without one the panel is dark.
 * Overrides: FILL, PLAY, LIVE and the SW1 status screen. With a ttl they end when
 * nothing renews them, then the base starts over. The image decoder (ops, fw.h)
 * writes straight into the display; clips stream from the flash 128 B at a time.
 * Power cap: after a change the lit share of the panel is measured and the
 * brightness lowered so that share x brightness stays under cfg.pcap. */
#include "fw.h"
#include "config.h"
#include <string.h>

static struct {
    uint32_t mode, until, bright, loop;
} ov;                               /* mode M_*; until = end time, 0 = none */

static struct {
    uint16_t id;                    /* item being played (clip or playlist), 0 = none */
    uint8_t is_pl, still;
    uint32_t pl_addr, pl_n, pl_i, rep;
    item_t clip;
    uint32_t pos, first, frame, frames, due;
    uint32_t pal_n;
    uint8_t pal[256 * 3];
} pl;

static uint32_t eff = DEF_BRIGHT, dirty = 1, t_load;

/* ------------------------------------------------------------------ decoder */

typedef struct {
    const uint8_t *p;               /* RAM source, or NULL: flash from a */
    uint32_t a, left, bi, bn;
    uint8_t b[128];
} rd_t;

static int rbyte(rd_t *r)
{
    if (!r->left)
        return -1;
    if (r->p) {
        r->left--;
        return *r->p++;
    }
    if (r->bi == r->bn) {
        uint32_t k = r->left < sizeof r->b ? r->left : sizeof r->b;
        if (flash_read(r->a, r->b, k)) {
            r->left = 0;
            return -1;
        }
        r->a += k;
        r->bi = 0;
        r->bn = k;
    }
    r->left--;
    return r->b[r->bi++];
}

static uint32_t colour(rd_t *r, const uint8_t *pal, uint32_t pn)
{
    if (pn) {
        int i = rbyte(r);
        if (i < 0 || (uint32_t)i >= pn)
            return ~0u;
        pal += 3u * (uint32_t)i;
        return (uint32_t)pal[0] << 16 | (uint32_t)pal[1] << 8 | pal[2];
    }
    int a = rbyte(r), b = rbyte(r), c = rbyte(r);
    if (c < 0)
        return ~0u;
    return (uint32_t)a << 16 | (uint32_t)b << 8 | (uint32_t)c;
}

/* 0 = done, -1 = bad data (what was decoded so far stays on the panel). */
static int decode(rd_t *r, const uint8_t *pal, uint32_t pn)
{
    uint32_t p = 0;
    for (;;) {
        int op = rbyte(r);
        if (op < 0)
            return 0;
        uint32_t n = ((uint32_t)op & 63u) + 1u, k = (uint32_t)op >> 6, c = 0;
        if (n == 64u) {
            int lo = rbyte(r), hi = rbyte(r);
            if (hi < 0)
                return -1;
            n = 64u + ((uint32_t)lo | (uint32_t)hi << 8);
        }
        if (k == 3u || n > W * H - p)
            return -1;
        if (k == 0u) {
            p += n;
            continue;
        }
        for (uint32_t i = 0; i < n; i++, p++) {
            if (k == 2u || i == 0) {
                c = colour(r, pal, pn);
                if (c > 0xFFFFFFu)
                    return -1;
            }
            disp_pixel(p & 63u, p >> 6, c);
        }
        dirty = 1;
    }
}

/* ------------------------------------------------------------------ items */

static uint32_t u16le(const uint8_t *b) { return (uint32_t)b[0] | (uint32_t)b[1] << 8; }

static int clip_open(const item_t *e)
{
    uint8_t h[16];
    if (e->type != T_CLIP || e->len < 16u || flash_read(e->addr, h, 16) || memcmp(h, "CLP1", 4))
        return 0;
    uint32_t frames = u16le(h + 4), pn = u16le(h + 8);
    if (!frames || pn > 256u || 16u + 3u * pn > e->len)
        return 0;
    if (pn && flash_read(e->addr + 16u, pl.pal, 3u * pn))
        return 0;
    pl.clip = *e;
    pl.pal_n = pn;
    pl.frames = frames;
    pl.frame = 0;
    pl.first = pl.pos = e->addr + 16u + 3u * pn;
    return 1;
}

static int pl_entry(void)          /* open playlist entry pl_i */
{
    uint8_t b[4];
    item_t e;
    if (flash_read(pl.pl_addr + 8u + 4u * pl.pl_i, b, 4) || lib_find((uint16_t)u16le(b), &e) || !clip_open(&e))
        return 0;
    pl.rep = u16le(b + 2) ? u16le(b + 2) : 1u;
    return 1;
}

static int pl_next(void)           /* next playable playlist entry */
{
    for (uint32_t k = 0; k < pl.pl_n; k++) {
        pl.pl_i = (pl.pl_i + 1u) % pl.pl_n;
        if (pl_entry())
            return 1;
    }
    return 0;
}

static int start_item(uint16_t id)
{
    item_t e;
    pl.id = 0;
    pl.still = 0;
    if (!id || lib_find(id, &e))
        return 0;
    if (e.type == T_PLAYLIST) {
        uint8_t h[8];
        if (e.len < 8u || flash_read(e.addr, h, 8) || memcmp(h, "PLS1", 4))
            return 0;
        pl.is_pl = 1;
        pl.pl_addr = e.addr;
        pl.pl_n = u16le(h + 4);
        pl.pl_i = pl.pl_n - 1u;     /* pl_next() starts at entry 0 */
        if (!pl.pl_n || 8u + 4u * pl.pl_n > e.len || !pl_next())
            return 0;
    } else {
        pl.is_pl = 0;
        if (!clip_open(&e))
            return 0;
    }
    pl.id = id;
    pl.due = now_ms();
    return 1;
}

static void start_base(void)
{
    ov.mode = M_BASE;
    if (!start_item(cfg.base))
        disp_fill(0);
    dirty = 1;
}

/* End of the clip: repeat, next playlist entry, loop, or the end of a PLAY override. */
static int clip_end(void)
{
    if (pl.is_pl && pl.rep > 1u) {
        pl.rep--;
    } else if (pl.is_pl) {
        if (!pl_next()) {
            pl.id = 0;
            return 0;
        }
        return 1;
    } else if (ov.mode == M_PLAY && !ov.loop) {
        start_base();
        return 0;
    }
    pl.pos = pl.first;
    pl.frame = 0;
    return 1;
}

static void next_frame(uint32_t now)
{
    uint8_t h[4];
    if (pl.frame == pl.frames && !clip_end())
        return;
    uint32_t end = pl.clip.addr + pl.clip.len;
    if (pl.pos + 4u > end || flash_read(pl.pos, h, 4)) {
        pl.id = 0;
        return;
    }
    uint32_t dur = u16le(h), size = u16le(h + 2);
    rd_t r = {0};
    r.a = pl.pos + 4u;
    r.left = size;
    if (pl.pos + 4u + size > end || decode(&r, pl.pal, pl.pal_n) < 0) {
        pl.id = 0;                  /* broken item: stop, keep what is shown */
        return;
    }
    pl.pos += 4u + size;
    pl.frame++;
    if (pl.frames == 1u && dur == 0 && !pl.is_pl) {
        pl.still = 1;
        return;
    }
    if (dur < 10u)
        dur = pl.frames == 1u ? 1000u : 10u;
    pl.due = now - pl.due < 100u ? pl.due + dur : now + dur;   /* keep the rhythm unless late */
}

/* ------------------------------------------------------------------ text */

#define G(a, b, c, d, e) (uint16_t)((a) << 12 | (b) << 9 | (c) << 6 | (d) << 3 | (e))
static const uint16_t font[64] = {      /* 3x5, ASCII 32..95; bit 2 of a row = left column */
    G(0,0,0,0,0), G(2,2,2,0,2), G(5,5,0,0,0), G(5,7,5,7,5), G(3,6,2,3,6), G(5,1,2,4,5), G(2,5,2,5,3), G(2,2,0,0,0),
    G(1,2,2,2,1), G(4,2,2,2,4), G(0,5,2,5,0), G(0,2,7,2,0), G(0,0,0,2,4), G(0,0,7,0,0), G(0,0,0,0,2), G(1,1,2,4,4),
    G(7,5,5,5,7), G(2,6,2,2,7), G(7,1,7,4,7), G(7,1,7,1,7), G(5,5,7,1,1), G(7,4,7,1,7), G(7,4,7,5,7), G(7,1,1,2,2),
    G(7,5,7,5,7), G(7,5,7,1,7), G(0,2,0,2,0), G(0,2,0,2,4), G(1,2,4,2,1), G(0,7,0,7,0), G(4,2,1,2,4), G(7,1,2,0,2),
    G(7,5,7,4,7), G(2,5,7,5,5), G(6,5,6,5,6), G(3,4,4,4,3), G(6,5,5,5,6), G(7,4,6,4,7), G(7,4,6,4,4), G(3,4,5,5,3),
    G(5,5,7,5,5), G(7,2,2,2,7), G(1,1,1,5,2), G(5,5,6,5,5), G(4,4,4,4,7), G(5,7,7,5,5), G(6,5,5,5,5), G(2,5,5,5,2),
    G(6,5,6,4,4), G(2,5,5,6,3), G(6,5,6,5,5), G(3,4,2,1,6), G(7,2,2,2,2), G(5,5,5,5,7), G(5,5,5,5,2), G(5,5,7,7,5),
    G(5,5,2,5,5), G(5,5,2,2,2), G(7,1,2,4,7), G(3,2,2,2,3), G(4,4,2,1,1), G(6,2,2,2,6), G(2,5,0,0,0), G(0,0,0,0,7),
};

static uint32_t text(uint32_t x, uint32_t y, const char *s, uint32_t rgb)
{
    for (; *s && x + 3u <= W; s++, x += 4u) {
        uint32_t c = (uint8_t)*s;
        if (c >= 'a' && c <= 'z')
            c -= 32u;
        uint32_t g = c >= 32u && c < 96u ? font[c - 32u] : font['?' - 32];
        for (uint32_t row = 0; row < 5u; row++)
            for (uint32_t col = 0; col < 3u; col++)
                if (g >> (14u - 3u * row - col) & 1u)
                    disp_pixel(x + col, y + row, rgb);
    }
    return x;
}

static char *utoa10(char *o, uint32_t v)
{
    char t[10];
    uint32_t n = 0;
    do
        t[n++] = (char)('0' + v % 10u);
    while (v /= 10u);
    while (n)
        *o++ = t[--n];
    *o = 0;
    return o;
}

void play_status(uint32_t what)
{
    char b[24], *o;
    uint32_t fr, lg;
    pl.id = 0;
    disp_fill(0);
    text(2, 2, what ? "WIFI RESET" : "WIFI", what ? 0xFFFF00u : 0x00FFFFu);
    text(2, 10, cfg.ssid, 0xFFFFFFu);
    text(2, 17, "192.168.43.1", 0xFFFFFFu);
    o = utoa10(b, FW_VERSION >> 8);
    *o++ = '.';
    utoa10(o, FW_VERSION & 255u);
    text(text(2, 27, "FW ", 0x808080u), 27, b, 0x808080u);
    if (lib_ok()) {
        lib_space(&fr, &lg);
        o = utoa10(b, fr >> 20);
        *o++ = '.';
        utoa10(o, (fr & 0xFFFFFu) * 10u >> 20);
        text(text(text(2, 34, "FREE ", 0x808080u), 34, b, 0x808080u), 34, "MB", 0x808080u);
        utoa10(b, lib_count());
        text(text(2, 41, "ITEMS ", 0x808080u), 41, b, 0x808080u);
    } else {
        text(2, 34, "NO LIBRARY", 0x808080u);
    }
    ov.mode = M_STATUS;
    ov.until = now_ms() + 5000u;
    ov.bright = eff < 64u ? 64u : 0u;
    if (!ov.until)
        ov.until = 1;
    dirty = 1;
}

/* ------------------------------------------------------------------ control */

static void set_ov(uint32_t mode, uint32_t ttl, uint32_t bright)
{
    ov.mode = mode;
    ov.until = ttl ? now_ms() + ttl : 0;
    if (ttl && !ov.until)
        ov.until = 1;
    ov.bright = bright;
    dirty = 1;
}

void play_fill(uint32_t rgb, uint32_t ttl, uint32_t bright)
{
    pl.id = 0;
    disp_fill(rgb);
    set_ov(M_FILL, ttl, bright);
}

int play_live(const uint8_t *d, uint32_t n, uint32_t ttl, uint32_t bright)
{
    if (n < 1u || 1u + 3u * d[0] > n)
        return S_BAD_ARG;
    rd_t r = {0};
    r.p = d + 1u + 3u * d[0];
    r.left = n - 1u - 3u * d[0];
    pl.id = 0;
    int bad = decode(&r, d + 1, d[0]);
    set_ov(M_LIVE, ttl, bright);
    return bad ? S_BAD_ARG : S_OK;
}

int play_item(uint16_t id, uint32_t ttl, uint32_t bright, uint32_t loop)
{
    if (!lib_ok())
        return S_NO_LIBRARY;
    if (!start_item(id)) {
        if (ov.mode == M_BASE)
            start_base();
        return S_NOT_FOUND;
    }
    set_ov(M_PLAY, ttl, bright);
    ov.loop = loop;
    return S_OK;
}

void play_stop(void) { start_base(); }

void play_restart(void)
{
    if (ov.mode == M_BASE)
        start_base();
}

void play_forget(uint16_t id)
{
    if (!pl.id || (pl.id != id && pl.clip.id != id))
        return;
    if (ov.mode == M_PLAY && start_item(pl.id))
        return;
    start_base();
}

void play_bright(void) { dirty = 1; }
uint32_t play_mode(void) { return ov.mode; }
uint16_t play_id(void) { return pl.id; }
uint32_t play_eff_bright(void) { return eff; }

void play_init(void)
{
    disp_set(0, cfg.gamma);
    disp_timing(cfg.period, cfg.extra, cfg.unit);
    start_base();
}

void play_poll(void)
{
    uint32_t now = now_ms();
    if (ov.mode != M_BASE && ov.until && (int32_t)(now - ov.until) >= 0)
        start_base();
    if (pl.id && !pl.still && (int32_t)(now - pl.due) >= 0)
        next_frame(now);
    if (dirty && now - t_load >= 40u) {
        uint32_t b = ov.mode != M_BASE && ov.bright ? ov.bright : cfg.bright, load = disp_load();
        if (cfg.pcap < 255u && load && (uint32_t)cfg.pcap * 65535u / load < b)
            b = (uint32_t)cfg.pcap * 65535u / load;
        eff = b;
        disp_set(b, cfg.gamma);
        dirty = 0;
        t_load = now;
    }
}

/* store.c: settings and the item library in the 16 MB SPI NOR flash (portable).
 *
 *   0x000000-0xFCFFFF  library data in 4 KB sectors, every item contiguous
 *   0xFD0000-0xFEFFFF  reserved for a firmware update image (128 KB)
 *   0xFF0000/0xFF1000  settings, two copies
 *   0xFF2000/0xFF4000  catalog, two copies of 8 KB: header + up to 255 entries
 *
 * Settings and catalog are rewritten into the older copy; the catalog header (with
 * its CRC) is programmed last, so a power cut leaves the previous version in place.
 * The newest valid copy wins at boot. A sector belongs to an item when a catalog
 * entry covers it; everything else is free and is erased right before an upload
 * writes it. Nothing is erased or written unless a command asks for it. */
#include "fw.h"
#include "config.h"
#include <string.h>

#define SECT    4096u
#define LIB_END 0xFD0000u
#define NSECT   (LIB_END / SECT)
#define CFG_AT  0xFF0000u
#define CAT_AT  0xFF2000u
#define CAT_SZ  8192u
#define CAT_MAX 255u
#define CFG_MAGIC 0x31544553u       /* "SET1" */
#define CAT_MAGIC 0x31544143u       /* "CAT1" */

cfg_t cfg;

/* ------------------------------------------------------------------ CRC-32 */

uint32_t crc32_upd(uint32_t c, const void *p, uint32_t n)
{
    static const uint32_t t[16] = {     /* zlib polynomial, 4 bits at a time */
        0x00000000, 0x1DB71064, 0x3B6E20C8, 0x26D930AC, 0x76DC4190, 0x6B6B51F4, 0x4DB26158, 0x5005713C,
        0xEDB88320, 0xF00F9344, 0xD6D6A3E8, 0xCB61B38C, 0x9B64C2B0, 0x86D3D2D4, 0xA00AE278, 0xBDBDF21C,
    };
    const uint8_t *b = p;
    c = ~c;
    while (n--) {
        c ^= *b++;
        c = (c >> 4) ^ t[c & 15u];
        c = (c >> 4) ^ t[c & 15u];
    }
    return ~c;
}

/* ------------------------------------------------------------------ settings */

typedef struct { uint32_t magic, seq, crc; cfg_t c; } cfg_rec_t;
static uint32_t cfg_seq, cfg_cur;   /* address of the copy in use, 0 = none yet */

/* Printable ASCII without space , " \ : safe inside AT+WLAPPARAM=<ssid>,AES,<psk>. */
int cfg_wifi_ok(const char *s, uint32_t n, uint32_t min, uint32_t max)
{
    if (n < min || n > max)
        return 0;
    for (uint32_t i = 0; i < n; i++)
        if (s[i] < 0x21 || s[i] > 0x7E || s[i] == ',' || s[i] == '"' || s[i] == '\\')
            return 0;
    return 1;
}

void cfg_wifi_defaults(void)
{
    static const char hx[] = "0123456789ABCDEF";
    uint32_t u = dev_uid16(), n = 0;
    for (const char *s = WIFI_SSID_PREFIX; *s; s++)
        cfg.ssid[n++] = *s;
    for (int k = 12; k >= 0; k -= 4)
        cfg.ssid[n++] = hx[(u >> k) & 15u];
    cfg.ssid[n] = 0;
    n = 0;
    for (const char *s = WIFI_DEFAULT_PSK; *s; s++)
        cfg.psk[n++] = *s;
    cfg.psk[n] = 0;
}

static uint32_t clampu(uint32_t v, uint32_t lo, uint32_t hi, uint32_t def)
{
    return v < lo || v > hi ? def : v;
}

void cfg_load(void)
{
    cfg_rec_t r;
    cfg_cur = 0;
    for (uint32_t k = 0; k < 2; k++) {
        uint32_t a = CFG_AT + k * SECT;
        if (flash_read(a, &r, sizeof r) || r.magic != CFG_MAGIC || r.crc != crc32_upd(0, &r.c, sizeof r.c))
            continue;
        if (cfg_cur && r.seq <= cfg_seq)
            continue;
        cfg_cur = a;
        cfg_seq = r.seq;
        cfg = r.c;
    }
    if (!cfg_cur) {
        memset(&cfg, 0, sizeof cfg);
        cfg.bright = DEF_BRIGHT;
        cfg.gamma = DEF_GAMMA;
        cfg.pcap = DEF_PCAP;
        cfg.period = DEF_PERIOD;
        cfg.extra = DEF_EXTRA;      /* 0 is a valid extra: the clamp below would keep it */
        cfg.unit = DEF_UNIT;
        cfg_wifi_defaults();
    }
    cfg.ssid[32] = 0;
    cfg.psk[64] = 0;
    if (!cfg_wifi_ok(cfg.ssid, (uint32_t)strlen(cfg.ssid), 1, 32) ||
        !cfg_wifi_ok(cfg.psk, (uint32_t)strlen(cfg.psk), 8, 63))
        cfg_wifi_defaults();
    cfg.gamma = cfg.gamma ? 1 : 0;
    cfg.pcap = (uint8_t)clampu(cfg.pcap, 1, 255, DEF_PCAP);
    cfg.period = (uint8_t)clampu(cfg.period, 6, 64, DEF_PERIOD);
    cfg.extra = (uint8_t)clampu(cfg.extra, 0, 3, DEF_EXTRA);
    cfg.unit = (uint8_t)clampu(cfg.unit, 8, 250, DEF_UNIT);
}

int cfg_save(void)
{
    cfg_rec_t r, v;
    memset(&r, 0, sizeof r);
    r.magic = CFG_MAGIC;
    r.seq = cfg_seq + 1;
    r.c = cfg;
    r.crc = crc32_upd(0, &r.c, sizeof r.c);
    uint32_t a = cfg_cur == CFG_AT ? CFG_AT + SECT : CFG_AT;
    if (flash_erase(a, SECT) || flash_prog(a, &r, sizeof r) || flash_read(a, &v, sizeof v) ||
        memcmp(&v, &r, sizeof r))
        return S_IO;
    cfg_cur = a;
    cfg_seq = r.seq;
    return S_OK;
}

/* ------------------------------------------------------------------ catalog */

typedef struct { uint32_t magic, seq, count, crc, next, rsv[3]; } cat_hdr_t;  /* 32 B; next: id counter */

static uint32_t cat_cur, cat_seq, cat_n;    /* cat_cur: address of the copy in use, 0 = none */
static uint16_t ids[CAT_MAX];               /* id of catalog entry i */
static uint8_t used[(NSECT + 7u) / 8u];     /* sector belongs to an item */
static uint16_t next_id = 1;

static int ent(uint32_t base, uint32_t i, item_t *e)
{
    return flash_read(base + 32u + 32u * i, e, 32);
}

static int cat_check(uint32_t base, cat_hdr_t *h)
{
    uint8_t b[256];
    uint32_t c = 0;
    if (flash_read(base, h, sizeof *h) || h->magic != CAT_MAGIC || h->count > CAT_MAX)
        return 0;
    for (uint32_t o = 0, n = 32u * h->count; o < n; o += 256u) {
        uint32_t k = n - o < 256u ? n - o : 256u;
        if (flash_read(base + 32u + o, b, k))
            return 0;
        c = crc32_upd(c, b, k);
    }
    return c == h->crc;
}

static int sane(const item_t *e)
{
    return e->addr % SECT == 0 && e->len && e->addr < LIB_END && e->len <= LIB_END - e->addr;
}

static void scan(uint32_t floor)    /* floor: ids below it were handed out already */
{
    memset(used, 0, sizeof used);
    next_id = floor && floor <= 0xFFFFu ? (uint16_t)floor : 1u;
    for (uint32_t i = 0; i < cat_n; i++) {
        item_t e;
        ids[i] = 0;
        if (ent(cat_cur, i, &e))
            continue;
        ids[i] = e.id;
        if (e.id >= next_id && e.id < 0xFFFFu)
            next_id = (uint16_t)(e.id + 1u);
        if (sane(&e))
            for (uint32_t s = e.addr / SECT; s <= (e.addr + e.len - 1u) / SECT; s++)
                used[s >> 3] |= (uint8_t)(1u << (s & 7u));
    }
}

void lib_load(void)
{
    cat_hdr_t h;
    uint32_t floor = 1;
    cat_cur = 0;
    cat_n = 0;
    for (uint32_t k = 0; k < 2; k++) {
        uint32_t a = CAT_AT + k * CAT_SZ;
        if (!cat_check(a, &h) || (cat_cur && h.seq <= cat_seq))
            continue;
        cat_cur = a;
        cat_seq = h.seq;
        cat_n = h.count;
        floor = h.next;
    }
    scan(floor);
}

int lib_ok(void) { return cat_cur != 0; }
uint32_t lib_count(void) { return cat_n; }

static int idx(uint16_t id)
{
    for (uint32_t i = 0; i < cat_n; i++)
        if (ids[i] == id)
            return (int)i;
    return -1;
}

int lib_at(uint32_t i, item_t *e)
{
    return i < cat_n && !ent(cat_cur, i, e) ? S_OK : S_NOT_FOUND;
}

int lib_find(uint16_t id, item_t *e)
{
    int i = id ? idx(id) : -1;
    return i >= 0 && !ent(cat_cur, (uint32_t)i, e) && e->id == id && sane(e) ? S_OK : S_NOT_FOUND;
}

void lib_space(uint32_t *free_b, uint32_t *largest_b)
{
    uint32_t f = 0, run = 0, best = 0;
    for (uint32_t s = 0; s < NSECT; s++) {
        if (used[s >> 3] & (1u << (s & 7u))) {
            run = 0;
            continue;
        }
        f++;
        if (++run > best)
            best = run;
    }
    *free_b = cat_cur ? f * SECT : 0;
    *largest_b = cat_cur ? best * SECT : 0;
}

/* A change = the current catalog with one edit, written to the other copy. */
enum { OP_ADD, OP_REPL, OP_DEL, OP_REN, OP_ORDER, OP_FMT };
static struct {
    uint32_t op, skip;
    uint16_t id;
    item_t e;
    const uint8_t *ord;
} cm;

static int out_ent(uint32_t i, item_t *e)
{
    switch (cm.op) {
    case OP_ADD:
        if (i == cat_n) {
            *e = cm.e;
            return 0;
        }
        return ent(cat_cur, i, e);
    case OP_REPL:
        if (ids[i] == cm.id) {
            *e = cm.e;
            return 0;
        }
        return ent(cat_cur, i, e);
    case OP_DEL:
        return ent(cat_cur, i < cm.skip ? i : i + 1u, e);
    case OP_REN: {
        int r = ent(cat_cur, i, e);
        if (!r && e->id == cm.id)
            memcpy(e->name, cm.e.name, sizeof e->name);
        return r;
    }
    case OP_ORDER: {
        int k = idx((uint16_t)(cm.ord[2u * i] | cm.ord[2u * i + 1u] << 8));
        return k < 0 ? -1 : ent(cat_cur, (uint32_t)k, e);
    }
    }
    return -1;
}

static int commit(uint32_t op, uint32_t n_out)
{
    uint32_t dst = cat_cur == CAT_AT ? CAT_AT + CAT_SZ : CAT_AT, crc = 0;
    uint8_t page[256];
    cat_hdr_t h, v;
    cm.op = op;
    if (flash_erase(dst, SECT) || flash_erase(dst + SECT, SECT))
        return S_IO;
    /* entry i lives at byte 32 + 32 i; page 0 keeps the header bytes erased */
    for (uint32_t pg = 0; pg * 256u < 32u + 32u * n_out; pg++) {
        memset(page, 0xFF, sizeof page);
        for (uint32_t s = pg ? 0u : 1u; s < 8u; s++) {
            uint32_t i = pg * 8u + s - 1u;
            item_t e;
            if (i >= n_out)
                break;
            if (out_ent(i, &e))
                return S_IO;
            memcpy(page + 32u * s, &e, 32);
            crc = crc32_upd(crc, &e, 32);
        }
        if (flash_prog(dst + pg * 256u, page, sizeof page))
            return S_IO;
        wdt_feed();
    }
    memset(&h, 0, sizeof h);
    h.magic = CAT_MAGIC;
    h.seq = cat_seq + 1u;
    h.count = n_out;
    h.crc = crc;
    h.next = next_id;
    if (flash_prog(dst, &h, sizeof h) || !cat_check(dst, &v) || v.seq != h.seq)
        return S_IO;
    cat_cur = dst;
    cat_seq = h.seq;
    cat_n = n_out;
    scan(h.next);
    return S_OK;
}

int lib_format(void)
{
    return commit(OP_FMT, 0);
}

int lib_del(uint16_t id)
{
    int i = idx(id), r;
    if (!cat_cur)
        return S_NO_LIBRARY;
    if (i < 0)
        return S_NOT_FOUND;
    cm.skip = (uint32_t)i;
    r = commit(OP_DEL, cat_n - 1u);
    if (r == S_OK)
        play_forget(id);
    return r;
}

int lib_rename(uint16_t id, const char *name)
{
    if (!cat_cur)
        return S_NO_LIBRARY;
    if (idx(id) < 0)
        return S_NOT_FOUND;
    cm.id = id;
    memcpy(cm.e.name, name, sizeof cm.e.name);
    return commit(OP_REN, cat_n);
}

int lib_order(const uint8_t *ord, uint32_t n)
{
    if (!cat_cur)
        return S_NO_LIBRARY;
    if (n != cat_n)
        return S_BAD_ARG;
    for (uint32_t i = 0; i < n; i++) {      /* a permutation of the current ids */
        uint16_t id = (uint16_t)(ord[2u * i] | ord[2u * i + 1u] << 8);
        if (idx(id) < 0)
            return S_BAD_ARG;
        for (uint32_t k = 0; k < i; k++)
            if ((uint16_t)(ord[2u * k] | ord[2u * k + 1u] << 8) == id)
                return S_BAD_ARG;
    }
    cm.ord = ord;
    return commit(OP_ORDER, n);
}

/* ------------------------------------------------------------------ uploads */

static struct {
    uint16_t id, repl;
    uint8_t type, flags;
    uint32_t addr, len, crc, done, erased, end;
    char name[16];
} up;
static uint16_t last_id;            /* last committed upload: a repeated END answers OK */

int lib_put_begin(uint32_t len, uint32_t crc, uint8_t type, uint8_t flags, uint16_t repl,
                  const char *name, uint16_t *id, uint32_t *addr)
{
    uint32_t need = (len + SECT - 1u) / SECT, run = 0, s;
    if (!cat_cur)
        return S_NO_LIBRARY;
    if (!len || len > LIB_END)
        return S_BAD_ARG;
    if (up.id && !up.done && up.len == len && up.crc == crc && up.repl == repl && up.type == type &&
        !memcmp(up.name, name, sizeof up.name)) {
        *id = up.id;                /* the same request again (lost reply) */
        *addr = up.addr;
        return S_OK;
    }
    if (repl ? idx(repl) < 0 : cat_n >= CAT_MAX)
        return repl ? S_NOT_FOUND : S_NO_SPACE;
    for (s = 0; s < NSECT; s++) {   /* first fit */
        if (used[s >> 3] & (1u << (s & 7u)))
            run = 0;
        else if (++run == need)
            break;
    }
    if (s == NSECT)
        return S_NO_SPACE;
    while (!repl && (!next_id || idx(next_id) >= 0))
        next_id++;                  /* after 65535 uploads the counter wraps: skip ids in use */
    memset(&up, 0, sizeof up);
    up.id = repl ? repl : next_id++;
    up.repl = repl;
    up.type = type;
    up.flags = flags;
    up.addr = up.erased = (s + 1u - need) * SECT;
    up.end = up.addr + need * SECT;
    up.len = len;
    up.crc = crc;
    memcpy(up.name, name, sizeof up.name);
    *id = up.id;
    *addr = up.addr;
    return S_OK;
}

int lib_put_data(uint16_t id, uint32_t off, const uint8_t *d, uint32_t n, uint32_t *next)
{
    *next = up.done;
    if (!up.id || id != up.id)
        return S_BAD_STATE;
    if (off < up.done)
        return S_OK;                /* repeated block */
    if (off > up.done)
        return S_BAD_STATE;         /* a block went missing: *next says where to go on */
    if (n > up.len - off)
        return S_BAD_ARG;
    uint32_t a = up.addr + off, end = a + n;
    while (up.erased < end) {       /* 64 KB at once where the whole block is ours */
        uint32_t sz = up.erased % 65536u == 0 && up.erased + 65536u <= up.end ? 65536u : SECT;
        if (flash_erase(up.erased, sz))
            return S_IO;
        up.erased += sz;
    }
    while (n) {
        uint32_t k = 256u - (a & 255u);
        if (k > n)
            k = n;
        if (flash_prog(a, d, k))
            return S_IO;
        a += k;
        d += k;
        n -= k;
    }
    up.done = a - up.addr;
    *next = up.done;
    return S_OK;
}

int lib_put_end(uint16_t id)
{
    uint8_t b[256];
    uint32_t c = 0;
    int r;
    if (!up.id || id != up.id)
        return id && id == last_id ? S_OK : S_BAD_STATE;
    if (up.done != up.len)
        return S_BAD_STATE;
    for (uint32_t o = 0; o < up.len; o += 256u) {      /* read back what the flash holds */
        uint32_t k = up.len - o < 256u ? up.len - o : 256u;
        if (flash_read(up.addr + o, b, k))
            return S_IO;
        c = crc32_upd(c, b, k);
        if ((o & 0xFFFFu) == 0)
            wdt_feed();
    }
    if (c != up.crc) {
        up.id = 0;
        return S_CRC;
    }
    memset(&cm.e, 0, sizeof cm.e);
    cm.e.addr = up.addr;
    cm.e.len = up.len;
    cm.e.crc = up.crc;
    cm.e.id = up.id;
    cm.e.type = up.type;
    cm.e.flags = up.flags;
    memcpy(cm.e.name, up.name, sizeof cm.e.name);
    if (up.repl) {
        cm.id = up.repl;
        r = commit(OP_REPL, cat_n);
    } else {
        r = cat_n < CAT_MAX ? commit(OP_ADD, cat_n + 1u) : S_NO_SPACE;
    }
    if (r == S_OK) {
        last_id = up.id;
        up.id = 0;
        play_forget(last_id);
    }
    return r;
}

int lib_get(uint16_t id, uint32_t off, uint8_t *d, uint32_t max, uint32_t *n)
{
    item_t e;
    *n = 0;
    if (!cat_cur)
        return S_NO_LIBRARY;
    if (lib_find(id, &e))
        return S_NOT_FOUND;
    if (off >= e.len)
        return S_OK;
    *n = e.len - off < max ? e.len - off : max;
    return flash_read(e.addr + off, d, *n) ? S_IO : S_OK;
}

/* wifi.c: the AFW121T Wi-Fi module (RTL8710BX, AT firmware v99AF121.20190423.A) on USART1.
 *
 * RX: DMA0 ch5 fills a circular ring; the main loop parses it into text lines (AT
 * replies) and `RSP:<id>,UDP,<ip>,<port>,<len>,<len bytes>` datagrams for proto_rx().
 * TX: a ring emptied by the USART1 interrupt. A reply
 * is `AT+NWKUDPSEND=<id>,<ip>,<port>,<len>,<bytes>\r\n` to the sender of the request.
 *
 * Start, as the factory firmware but without its fixed 3 s wait: module reset (PA8 low
 * 500 ms), "AT COMMAND READY" at 115200, AT+UARTBAUD=460800,8,1,0,0,0 (the module does
 * not store it), AT, AT+WLMODE=2 (access point only: the factory's 3 also joins the saved
 * home network as a station), AT+WLAPPARAM=<ssid>,AES,<psk>, AT+NWKCUDP=9090.
 * After 3 failed starts in a row 230400 is used, after 6 the module's own 115200 (no change).
 * DEV_TAKEOVER (RAM-run over a running factory firmware): the module already serves
 * the factory access point and UDP 9090 at 230400: only switch it to 460800.
 * Liveness: after 15 s without sending, an AT; unanswered, it is repeated every second and
 * 10 misses restart the module (a healthy one answers within 0.3 s even after long idle).
 * A module that restarted by itself talks at 115200: its UART errors start the same
 * check at once.
 */
#include "fw.h"
#include "regs.h"
#include <string.h>

#define RING 4096u
#define TXN  2048u

static uint8_t ring[RING] __attribute__((aligned(4)));
static uint8_t tx[TXN];
static volatile uint32_t tx_head, tx_tail;
static uint32_t rx_total, rx_last, parsed, pclk1 = 54000000u;

enum { N_RESET, N_BOOT, N_BAUD, N_AT, N_MODE, N_AP, N_UDP, N_TAKE, N_TAKE_BAUD, N_READY = 9 };
static uint32_t state, t_state, fails, tries, ready_seen, got, reconf, t_tx, pinged, take, errs, misses;
uint32_t net_baud = 460800u;        /* top speed; on a RAM run SWD can change it (then a restart applies it) */
enum { G_OK = 1, G_ERR = 2, G_ID = 4 };

static struct {
    uint32_t mode, last4, n, commas, left, len;
    uint8_t h[96];                  /* text line, or the RSP header */
    peer_t peer;
    uint8_t pkt[MAX_PKT];
} ps;
enum { P_TEXT, P_HDR, P_DATA, P_SKIP };

/* ------------------------------------------------------------------ TX */

static uint32_t irq_off(void)
{
    uint32_t pm;
    __asm__ volatile("mrs %0, primask\n cpsid i" : "=r"(pm)::"memory");
    return pm;
}

static void irq_restore(uint32_t pm) { __asm__ volatile("msr primask, %0" ::"r"(pm) : "memory"); }

void USART1_IRQHandler(void)
{
    if (tx_tail != tx_head) {
        USART1->DATA = tx[tx_tail & (TXN - 1u)];
        tx_tail++;
    } else {
        USART1->CTL0 &= ~USART_TBEIE;
    }
}

static void tx_put(const void *p, uint32_t n)
{
    const uint8_t *s = p;
    while (n) {
        uint32_t t0 = now_ms();
        while (tx_head - tx_tail == TXN) {      /* full: the interrupt empties it (~22 us a byte) */
            wdt_feed();
            net_track();
            if (now_ms() - t0 > 200u)
                return;                         /* the UART is stuck: the start-up retries */
        }
        uint32_t h = tx_head;
        tx[h & (TXN - 1u)] = *s++;
        __asm__ volatile("" ::: "memory");      /* the byte is stored before the interrupt can see it */
        tx_head = ++h;
        n--;
        if ((h & 63u) == 0 || !n) {
            uint32_t pm = irq_off();
            USART1->CTL0 |= USART_TBEIE;
            irq_restore(pm);
        }
    }
}

static void tx_str(const char *s) { tx_put(s, (uint32_t)strlen(s)); }

static void at(const char *s)
{
    t_tx = now_ms();
    tx_str(s);
    tx_put("\r\n", 2);
}

int net_tx_idle(void) { return tx_head == tx_tail && (USART1->STAT & USART_TC); }

int net_send(const peer_t *p, const uint8_t *d, uint32_t n)
{
    char num[6];
    uint32_t k = 0;
    if (state != N_READY)
        return -1;
    for (uint32_t v = n, div = 10000u; div; div /= 10u)
        if (v / div || k || div == 1u)
            num[k++] = (char)('0' + v / div % 10u);
    t_tx = now_ms();
    tx_str("AT+NWKUDPSEND=");
    tx_put(p->b, p->n);
    tx_put(",", 1);
    tx_put(num, k);
    tx_put(",", 1);
    tx_put(d, n);
    tx_put("\r\n", 2);
    dbg.tx_bytes += n;
    return 0;
}

/* ------------------------------------------------------------------ RX */

void net_track(void)
{
    uint32_t w = (RING - DMA0_CH(5)->CNT) & (RING - 1u);
    rx_total += (w - rx_last) & (RING - 1u);
    rx_last = w;
}

static void reset_parser(void)
{
    ps.mode = P_TEXT;
    ps.n = 0;
    ps.last4 = 0;
}

static int has(const uint8_t *s, uint32_t n, const char *w)
{
    uint32_t k = (uint32_t)strlen(w);
    for (uint32_t i = 0; i + k <= n; i++)
        if (!memcmp(s + i, w, k))
            return 1;
    return 0;
}

static void line(const uint8_t *s, uint32_t n)
{
    if (has(s, n, "AT COMMAND READY"))
        ready_seen = now_ms() | 1u;
    if (has(s, n, "OK"))
        got |= G_OK;
    if (has(s, n, "ERROR"))
        got |= G_ERR;
    if (has(s, n, "ID"))
        got |= G_ID;
    if (n > 2u && !has(s, n, "WLAPPARAM")) {   /* never keep a line that may carry the password */
        uint32_t k = n < sizeof dbg.last_line - 1u ? n : sizeof dbg.last_line - 1u;
        for (uint32_t i = 0; i < sizeof dbg.last_line; i++)
            dbg.last_line[i] = i < k ? (char)s[i] : 0;
    }
}

static uint32_t num(const uint8_t *p, uint32_t n, uint32_t max_digits, uint32_t *v)
{
    uint32_t x = 0;
    if (!n || n > max_digits)
        return 0;
    for (uint32_t i = 0; i < n; i++) {
        if (p[i] < '0' || p[i] > '9')
            return 0;
        x = x * 10u + (p[i] - '0');
    }
    *v = x;
    return 1;
}

/* h = "<id>,UDP,<ip>,<port>,<len>," -> ps.len and ps.peer = "<id>,<ip>,<port>" */
static int header_ok(void)
{
    uint32_t f[6], k = 0, v;
    f[0] = 0;
    for (uint32_t i = 0; i < ps.n && k < 5u; i++)
        if (ps.h[i] == ',')
            f[++k] = i + 1u;
#define FLEN(j) (f[(j) + 1] - f[j] - 1u)
    if (k != 5u || !num(ps.h, FLEN(0), 3, &v) || FLEN(1) != 3u || memcmp(ps.h + f[1], "UDP", 3) ||
        !num(ps.h + f[3], FLEN(3), 5, &v) || !num(ps.h + f[4], FLEN(4), 5, &ps.len) || FLEN(2) < 7u ||
        FLEN(2) > 15u)
        return 0;
    for (uint32_t i = f[2]; i < f[3] - 1u; i++)
        if (ps.h[i] != '.' && (ps.h[i] < '0' || ps.h[i] > '9'))
            return 0;
    memset(&ps.peer, 0, sizeof ps.peer);
    for (uint32_t i = 0; i < f[1]; i++)
        ps.peer.b[ps.peer.n++] = ps.h[i];
    for (uint32_t i = f[2]; i < f[4] - 1u; i++)
        ps.peer.b[ps.peer.n++] = ps.h[i];
#undef FLEN
    return 1;
}

static void byte(uint8_t b)
{
    switch (ps.mode) {
    case P_TEXT:
        ps.last4 = ps.last4 << 8 | b;
        if (ps.last4 == ('R' << 24 | 'S' << 16 | 'P' << 8 | ':')) {
            ps.mode = P_HDR;
            ps.n = 0;
            ps.commas = 0;
            return;
        }
        if (b == '\n' || ps.n == sizeof ps.h) {
            line(ps.h, ps.n);
            ps.n = 0;
            return;
        }
        if (b != '\r')
            ps.h[ps.n++] = b;
        return;
    case P_HDR:
        if (b == '\n' || ps.n == sizeof ps.h) {     /* e.g. "RSP:CLOSED,..." */
            reset_parser();
            return;
        }
        ps.h[ps.n++] = b;
        if (b == ',' && ++ps.commas == 5u) {
            if (!header_ok()) {
                dbg.rx_drop++;
                reset_parser();
                return;
            }
            ps.left = ps.len;
            ps.n = 0;
            ps.mode = ps.len <= MAX_PKT ? P_DATA : P_SKIP;
            if (!ps.left)
                reset_parser();
        }
        return;
    default:                        /* P_DATA, P_SKIP */
        if (ps.mode == P_DATA)
            ps.pkt[ps.n++] = b;
        if (--ps.left)
            return;
        if (ps.mode == P_DATA && state == N_READY) {
            dbg.rx_pkts++;
            proto_rx(&ps.peer, ps.pkt, ps.len);
        } else {
            dbg.rx_drop++;
        }
        reset_parser();
    }
}

static void parse(void)
{
    net_track();
    while (parsed != rx_total) {
        if (rx_total - parsed > RING) {             /* the DMA lapped us: start again in fresh data */
            dbg.rx_drop++;
            parsed = rx_total - RING / 2u;
            reset_parser();
        }
        byte(ring[parsed & (RING - 1u)]);
        parsed++;
        dbg.rx_bytes++;
        if ((parsed & 255u) == 0)
            net_track();
    }
    uint32_t st = USART1->STAT;     /* errors clear on STAT then DATA read (the DMA's) */
    if (st & (USART_ORERR | USART_FERR | USART_NERR))
        dbg.uart_err++;
}

/* ------------------------------------------------------------------ start-up */

static void set_baud(uint32_t baud)
{
    USART1->CTL0 = 0;               /* BAUD may change only with UEN = 0 */
    USART1->BAUD = (pclk1 + baud / 2u) / baud;
    USART1->CTL2 = USART_DENR;
    USART1->CTL0 = USART_UEN | USART_TEN | USART_REN | (tx_head != tx_tail ? USART_TBEIE : 0u);
    reset_parser();
}

static void go(uint32_t s)
{
    state = s;
    t_state = now_ms();
    got = 0;
    errs = dbg.uart_err;
    dbg.net_state = s;
}

static uint32_t baud(void) { return fails < 3u ? net_baud : fails < 6u ? 230400u : 115200u; }

static void baud_at(void)           /* the factory form: the module does not store it */
{
    char num[8];
    uint32_t b = baud(), k = 0;
    if (b == 115200u) {             /* the module's own speed after a reset: nothing to change */
        at("AT");
        return;
    }
    for (uint32_t div = 1000000u; div; div /= 10u)
        if (b / div || k)
            num[k++] = (char)('0' + b / div % 10u);
    t_tx = now_ms();
    tx_str("AT+UARTBAUD=");
    tx_put(num, k);
    tx_put(",8,1,0,0,0\r\n", 12);
}

static void restart(void)           /* full start: module reset */
{
    take = 0;
    pinged = 0;
    misses = 0;
    dbg.net_restarts++;
    GPIOA->BC = PA8;
    tx_tail = tx_head;              /* drop what was queued for the old session */
    go(N_RESET);
}

static void fail(void)              /* a start step failed */
{
    fails++;
    dbg.at_fail++;
    restart();
}

void net_reconfig(void) { reconf = now_ms() | 1u; }

uint32_t net_state(void) { return state; }

void net_init(void)
{
    pclk1 = dbg.status & ST_CLK_FAIL ? 8000000u : 54000000u;
    dmach_t *rx = DMA0_CH(5);
    rx->CTL = 0;
    DMA0_INTC = 0xFu << 20;
    rx->PADDR = (uint32_t)&USART1->DATA;
    rx->MADDR = (uint32_t)ring;
    rx->CNT = RING;
    rx->CTL = DMA_MNAGA | DMA_CMEN | DMA_PRIO(2) | DMA_CHEN;
    NVIC_IPRB(USART1_IRQN) = 0x40u;  /* below the panel */
    NVIC_ISER(USART1_IRQN >> 5) = 1u << (USART1_IRQN & 31u);
    reset_parser();
#ifdef DEV_TAKEOVER
    set_baud(230400u);
    tries = 0;
    tx_put("\r\n", 2);             /* ends whatever line the halted factory firmware left open */
    at("AT");
    go(N_TAKE);
#else
    set_baud(115200u);
    GPIOA->BC = PA8;
    go(N_RESET);
#endif
}

void net_poll(void)
{
    parse();
    uint32_t now = now_ms(), dt = now - t_state;
    if (reconf && net_tx_idle() && (int32_t)(now - reconf) > 300) {     /* new SSID / password: restart */
        reconf = 0;
        fails = 0;
        restart();
        return;
    }
    switch (state) {
    case N_RESET:
        if (dt >= 500u) {
            ready_seen = 0;
            set_baud(115200u);
            GPIOA->BOP = PA8;
            go(N_BOOT);
        }
        return;
    case N_BOOT:    /* "AT COMMAND READY" ~0.5 s after the reset; the factory waited a fixed 3 s */
        if ((ready_seen && (int32_t)(now - ready_seen) >= 250) || dt >= 3000u) {
            ready_seen = 0;
            baud_at();
            go(N_BAUD);
        }
        return;
    case N_BAUD:                    /* the module answers at the new speed at once */
    case N_TAKE_BAUD:
        if (net_tx_idle()) {
            take = state == N_TAKE_BAUD;
            set_baud(baud());
            tries = 0;
            go(N_AT);
        } else if (dt > 500u) {
            fail();
        }
        return;
    case N_AT:
        if ((got & G_OK) && take) {     /* taken over: access point and UDP 9090 stay as they are */
            go(N_READY);
        } else if (got & G_OK) {
            at("AT+WLMODE=2");
            go(N_MODE);
        } else if (dt >= 300u) {
            if (++tries > 4u) {
                fail();
                return;
            }
            at("AT");
            t_state = now;
        }
        return;
    case N_MODE:
        if (got & G_OK) {
            tx_str("AT+WLAPPARAM=");
            tx_str(cfg.ssid);
            tx_str(",AES,");
            tx_str(cfg.psk);
            tx_put("\r\n", 2);
            go(N_AP);
        } else if ((got & G_ERR) || dt > 3000u) {
            fail();
        }
        return;
    case N_AP:
        if (got & G_OK) {
            at("AT+NWKCUDP=9090");
            go(N_UDP);
        } else if ((got & G_ERR) || dt > 8000u) {
            fail();
        }
        return;
    case N_UDP:
        if (got & G_ID) {
            fails = 0;
            go(N_READY);
        } else if ((got & G_ERR) || dt > 3000u) {
            fail();
        }
        return;
    case N_TAKE:                    /* factory state: 230400, access point and UDP 9090 up */
        if (got & G_OK) {
            baud_at();
            go(N_TAKE_BAUD);
        } else if (dt >= 300u) {
            if (++tries > 4u) {
                restart();          /* not in the factory state: full start */
                return;
            }
            at("AT");
            t_state = now;
        }
        return;
    case N_READY:
        if (!pinged && (dbg.uart_err != errs || now - t_tx > 15000u)) {
            errs = dbg.uart_err;
            got = 0;
            misses = 0;
            at("AT");
            pinged = now | 1u;
        } else if (pinged && (got & G_OK)) {
            pinged = 0;
        } else if (pinged && (int32_t)(now - pinged) > 1000) {  /* signed: pinged = now | 1 may be 1 ms ahead */
            dbg.ping_miss++;
            if (++misses >= 10u) {
                restart();
                return;
            }
            at("AT");
            pinged = now | 1u;
        }
        return;
    default:
        restart();
    }
}

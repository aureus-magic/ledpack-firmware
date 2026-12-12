/* disp.c: 64x64 HUB75 panel, 1/32 scan, 8-bit binary code modulation (BCM).
 *
 * planes[a][b][i] = the GPIOC_OCTL value for row address a, bit plane b, shift position i
 * (image column 63 - i, image rows 31 - a and 63 - a: the panel is mounted rotated).
 * Data bits: R1 PC7, G1 PC2, B1 PC8 (top half), R2 PC0, G2 PC6, B2 PC1 (bottom half).
 * E (PC3, address bit 4) rides along in every word, because the DMA writes the whole
 * port: a word carries E of the row lit WHILE it is shifted, i.e. plane 0 of row a
 * carries E(a - 1), planes 1..7 carry E(a). PC4/5/9-11 have no role and stay low.
 *
 * Shift (docs/explanation/display-engine.md): TIMER3_CH3 on PB9 makes CLK (PWM mode 0); each TIMER3
 * update is a rising edge. The CH0 compare, `ph` ticks after each rising edge, asks DMA0
 * ch0 to write the next word to GPIOC_OCTL. TIMER3 counts only while TIMER1 runs (pause
 * mode, ITI1 = TIMER1 enable); TIMER1 is one-pulse and stops it after 64 + extra edges.
 * A write lands after the next edge (so the first `extra` edges shift column 0 in again;
 * it falls off the chain's end) and must land before the edge after that one. Measured
 * with the probe below (-DPROBE), on its clock: the panel takes words
 * that land 4 (seen) to p+2 (estimated) ticks after an edge; `ph` moves the landing in
 * steps of 2 (13 ticks after an even `ph`, 12 after an odd one); one of our transfers
 * keeps the DMA busy ~8 ticks, so at period 8 any wait lasts to the end of the row.
 * While the Wi-Fi UART receives, its DMA0 ch5 transfers make ours wait: the landings
 * spread from -1 to +12 ticks (a pixel then shows its neighbour for one slot). Period 18
 * holds the spread, with the landing 7..8 ticks after the edge (`ph` = p - 5): 2 ticks to
 * spare at the early end, 1 at the late end.
 *
 * Slots: one per (a, b), b = 0..7 within a row. TIMER5 (one-pulse) ends a slot; its
 * interrupt (top priority) turns OE off, latches what was shifted meanwhile, sets the
 * address (+1 us dark when the row changes), lights OE for unit * 2^b * bright / 255
 * ticks and shifts the next slot while this one is lit, so a slot lasts its on-time or
 * its shift, whichever is longer. On-times shorter than the shift are timed inside the
 * interrupt (those under SOLO before shift(), which takes about that long to set up);
 * longer ones end at the next interrupt.
 */
#include "fw.h"
#include "regs.h"

#define ROWS    32u
#define DEAD    108u                /* 1 us dark when the row address changes */
#define LAT_ISR 27u                 /* TIMER5 update -> OE off in the next interrupt (estimate) */
#define SHIFT_X 170u                /* ticks beyond TIMER1's stop: start code, DMA tail; RAM run: late at 120, none from 130 */
#define SOLO    160u                /* on-times below this are timed before shift() starts */
uint32_t disp_shift_x = SHIFT_X;    /* globals: SWD can tune them, C_DISP applies them */
uint32_t disp_phase = 0xFFu;        /* CH0 compare after the edge; 0xFF = auto (timing()) */

static uint16_t planes[ROWS][8][64] __attribute__((section(".planes"), aligned(4)));

static volatile struct {
    uint32_t a, b;                  /* slot being shifted now (shown from the next interrupt on) */
    uint32_t p, h, stop, ph;        /* CLK period, CLK high ticks, TIMER1 stop, DMA request phase (108 MHz ticks) */
    uint32_t on[8], wait[8], len[8];    /* OE on; on-time timed in the interrupt (0 = by TIMER5); slot */
    uint32_t frames, late;          /* late: a slot began before its shift had finished */
} d;

#ifdef PROBE
/* Landing probe, test builds only (build/fw_probe.bin, RAM run; tools/panel_probe.py reads it).
 * TIMER2 counts in step with TIMER3 (same gate) and captures the rising edge of B1 (PC8 =
 * TIMER2_CH2 in full remap). The planes switch B1 on at word K(a, b) and nothing else, so the
 * capture is the moment that word reached the pin; while probe_on, the interrupt files
 * capture - (count of edge K + 1) into probe_hist[16 + rel] (the end bins take the rest).
 * probe_code: the longest shift() set-up, in ticks. */
#define TIMER2 ((timer_t *)0x40000400u)
volatile uint32_t probe_on, probe_hist[64], probe_miss, probe_over, probe_code;
static uint32_t probe_k(uint32_t a, uint32_t b) { return 1u + (a * 8u + b) % 62u; }
#endif

static const uint16_t pin[2][3] = {{1u << 7, 1u << 2, 1u << 8}, {1u << 0, 1u << 6, 1u << 1}};
static uint8_t lut[256];            /* colour value -> shown level (gamma) */
static uint32_t gam = 2, bright, period = 8, extra = 1, unit = 48, sum, hz;

/* ------------------------------------------------------------------ interrupt */

static void shift(const uint16_t *w)
{
#ifdef PROBE
    uint32_t c0 = DWT_CYCCNT;
#endif
    dmach_t *c = DMA0_CH(0);
    TIMER3->CTL0 = 0;
    TIMER3->DMAINTEN = 0;           /* drop a stale request */
    TIMER3->CAR = d.p - 1u;
    TIMER3->CNT = d.p - 1u;         /* CLK low; the first tick is a rising edge */
    TIMER3->CH3CV = d.h;
    TIMER3->CH0CV = d.ph;
    TIMER3->INTF = 0;
    c->CTL = 0;
    DMA0_INTC = 0xFu;
    c->MADDR = (uint32_t)(w + 1);
    c->CNT = 63u;
    c->CTL = DMA_PRIO(3) | DMA_MW16 | DMA_PW32 | DMA_MNAGA | DMA_DIR_M2P | DMA_CHEN;
    GPIOC->OCTL = w[0];             /* column 0 before the first edge */
    TIMER3->DMAINTEN = TIMER_CH0DEN;
    TIMER3->CTL0 = TIMER_CEN;       /* counts only while TIMER1 runs */
#ifdef PROBE
    TIMER2->CNT = 0;
    TIMER2->INTF = 0;
#endif
    TIMER1->CNT = 0;
    TIMER1->CAR = d.stop;
    TIMER1->CTL0 = TIMER_SPM | TIMER_CEN;
#ifdef PROBE
    c0 = DWT_CYCCNT - c0;
    if (c0 > probe_code)
        probe_code = c0;
#endif
}

void TIMER5_IRQHandler(void)
{
    uint32_t a = d.a, b = d.b, t;
    GPIOB->BOP = PIN_OE;
    TIMER5->INTF = 0;
    if ((TIMER1->CTL0 & TIMER_CEN) || DMA0_CH(0)->CNT)
        d.late++;
#ifdef PROBE
    uint32_t pf = TIMER2->INTF;
    if (!probe_on) {
    } else if (pf & (1u << 3)) {
        int32_t rel = (int32_t)(TIMER2->CH2CV & 0xFFFFu) - (int32_t)(1u + probe_k(a, b) * d.p);
        probe_hist[rel < -16 ? 0 : rel > 47 ? 63 : rel + 16]++;
        if (pf & (1u << 11))
            probe_over++;
    } else
        probe_miss++;
#endif
    uint32_t bop = PIN_LAT | (a & 15u) << 3 | (~a & 15u) << 19;
    GPIOB->BOP = bop;               /* latch + address A-D (PB3-6) while dark */
    GPIOB->BOP = bop;               /* LAT high for ~2 bus writes */
    GPIOB->BC = PIN_LAT;
    if (b == 0) {
        GPIOC->BOP = a & 16u ? PIN_E : PIN_E << 16;
        for (t = DWT_CYCCNT; DWT_CYCCNT - t < DEAD;) {
        }
    }
    uint32_t on = d.on[b], wait = d.wait[b];
    if (on)
        GPIOB->BC = PIN_OE;
    t = DWT_CYCCNT;
    TIMER5->CNT = 0;
    TIMER5->CAR = d.len[b];
    TIMER5->CTL0 = TIMER_SPM | TIMER_UPS | TIMER_CEN;
    if (++b == 8u) {
        b = 0;
        a = (a + 1u) & (ROWS - 1u);
        if (!a)
            d.frames++;
    }
    d.a = a;
    d.b = b;
    if (wait && wait < SOLO) {      /* shorter than shift()'s set-up: time it first */
        while (DWT_CYCCNT - t < wait) {
        }
        GPIOB->BOP = PIN_OE;
        shift(planes[a][b]);
    } else {
        shift(planes[a][b]);        /* the next slot shifts while this one is lit */
        if (wait) {
            while (DWT_CYCCNT - t < wait) {
            }
            GPIOB->BOP = PIN_OE;
        }
    }
}

/* ------------------------------------------------------------------ timing */

static void timing(void)
{
    uint32_t p = period, h = p / 3u < 3u ? 3u : p / 3u, stop = (63u + extra) * p + (h + p) / 2u;
    uint32_t sh = stop + disp_shift_x, on[8], wait[8], len[8];
    /* auto (header): the landing 7..8 ticks after the edge from period 18, where the load spread fits, else
     * 5..6; odd and even `ph` give the same with even p, an odd p alternates between the two */
    uint32_t ph = disp_phase <= p - 2u ? disp_phase : p >= 18u ? p - 5u : p > 7u ? p - 7u : 0u;
    if (ph > p - 2u)
        ph = p - 2u;                /* p - 1 would match when shift() loads CNT */
    for (uint32_t b = 0; b < 8u; b++) {
        on[b] = (unit << b) * bright / 255u;
        wait[b] = on[b];
        if (on[b] > sh + LAT_ISR) {         /* long: OE stays on, TIMER5 ends the slot */
            wait[b] = 0;
            len[b] = on[b] - LAT_ISR;
        } else if (on[b] < SOLO) {          /* timed first, then the shift */
            len[b] = on[b] + sh;
        } else {                            /* timed while the next slot shifts */
            len[b] = on[b] + 32u > sh ? on[b] + 32u : sh;
        }
    }
    uint32_t pm;
    __asm__ volatile("mrs %0, primask\n cpsid i" : "=r"(pm)::"memory");
    d.p = p;
    d.h = h;
    d.stop = stop;
    d.ph = ph;
    for (uint32_t b = 0; b < 8u; b++) {
        d.on[b] = on[b];
        d.wait[b] = wait[b];
        d.len[b] = len[b];
    }
    __asm__ volatile("msr primask, %0" ::"r"(pm) : "memory");
}

void disp_timing(uint32_t p, uint32_t e, uint32_t u)
{
    period = p;
    extra = e;
    unit = u;
    timing();
}

void disp_set(uint32_t br, uint32_t g)
{
    if (g != gam) {
        gam = g;
        for (uint32_t v = 0; v < 256u; v++)  /* ~x^2.2: 0.8x^2 + 0.2x^3, at most 2 off */
            lut[v] = (uint8_t)(g ? (v * v * (1020u + v) + 162562u) / 325125u : v);
    }
    bright = br > 255u ? 255u : br;
    timing();
}

/* ------------------------------------------------------------------ pixels */

static uint32_t ebit(uint32_t a, uint32_t b)
{
    return ((b ? a : a - 1u) & 16u) ? PIN_E : 0u;
}

#ifdef PROBE
static void probe_fill(void)
{
    for (uint32_t a = 0; a < ROWS; a++)
        for (uint32_t b = 0; b < 8u; b++)
            for (uint32_t i = 0; i < 64u; i++)
                planes[a][b][i] = (uint16_t)(ebit(a, b) | (i >= probe_k(a, b) ? 1u << 8 : 0u));
}
#endif

void disp_pixel(uint32_t x, uint32_t y, uint32_t rgb)
{
#ifdef PROBE
    return;
#endif
    if (x >= W || y >= H)
        return;
    const uint16_t *pn = pin[y >> 5];
    uint32_t c0 = lut[rgb >> 16 & 255u], c1 = lut[rgb >> 8 & 255u], c2 = lut[rgb & 255u], old = 0;
    uint32_t keep = ~(uint32_t)(pn[0] | pn[1] | pn[2]);
    uint16_t *w = &planes[31u - (y & 31u)][0][63u - x];
    for (uint32_t b = 0; b < 8u; b++, w += 64) {
        uint32_t v = *w;
        old += ((v & pn[0] ? 1u : 0u) + (v & pn[1] ? 1u : 0u) + (v & pn[2] ? 1u : 0u)) << b;
        *w = (uint16_t)((v & keep) | (c0 >> b & 1u ? pn[0] : 0u) | (c1 >> b & 1u ? pn[1] : 0u) |
                        (c2 >> b & 1u ? pn[2] : 0u));
    }
    sum += c0 + c1 + c2 - old;
}

void disp_fill(uint32_t rgb)
{
    uint32_t c[3] = {lut[rgb >> 16 & 255u], lut[rgb >> 8 & 255u], lut[rgb & 255u]};
    for (uint32_t b = 0; b < 8u; b++) {
        uint32_t v = 0;
        for (uint32_t k = 0; k < 3u; k++)
            if (c[k] >> b & 1u)
                v |= pin[0][k] | pin[1][k];
        for (uint32_t a = 0; a < ROWS; a++) {
            uint16_t word = (uint16_t)(v | ebit(a, b)), *w = planes[a][b];
            for (uint32_t i = 0; i < 64u; i++)
                w[i] = word;
        }
    }
    sum = (c[0] + c[1] + c[2]) * W * H;
#ifdef PROBE
    probe_fill();
#endif
}

uint32_t disp_load(void)
{
    return sum / 48u * 65535u / 65280u;     /* sum <= 4096 * 765; / 48 keeps it in 32 bits */
}

uint32_t disp_hz_x10(void) { return hz; }

/* ------------------------------------------------------------------ start, statistics */

void disp_init(void)
{
    GPIOB->BOP = PIN_OE;
    GPIOB->BC = PIN_LAT | PIN_CLK | 0xFu << 3;
    GPIOC->BC = 0x0FFFu;
    GPIOB->CTL0 = (GPIOB->CTL0 & 0x00000FFFu) | 0x33333000u;    /* PB3-6 address, PB7 OE */
    GPIOB->CTL1 = (GPIOB->CTL1 & ~0xFFu) | 0x33u;               /* PB8 LAT, PB9 CLK */
    GPIOC->CTL0 = 0x33333333u;                                   /* PC0-PC7 */
    GPIOC->CTL1 = (GPIOC->CTL1 & ~0xFFFFu) | 0x3333u;           /* PC8-PC11 */
    disp_set(0, 1);
    disp_fill(0);

    TIMER1->CTL1 = 1u << 4;         /* TRGO = counter enable */
    TIMER3->SMCFG = 1u << 4 | 5u;   /* trigger ITI1 (TIMER1), pause mode */
    TIMER3->CAR = 63u;
    TIMER3->CNT = 63u;
    TIMER3->CH3CV = 2u;
    TIMER3->CHCTL1 = 6u << 12;      /* CH3 PWM mode 0, active high */
    TIMER3->CHCTL0 = 0;             /* CH0: compare only (no output), its match asks the DMA */
    TIMER3->CHCTL2 = TIMER_CH3EN;
    GPIOB->CTL1 = (GPIOB->CTL1 & ~0xF0u) | 0xB0u;               /* PB9 = TIMER3_CH3 */
    DMA0_CH(0)->PADDR = (uint32_t)&GPIOC->OCTL;
#ifdef PROBE
    RCU_APB1EN |= 1u << 1;          /* TIMER2 */
    AFIO_PCF0 = (AFIO_PCF0 & ~(7u << 24 | 3u << 10)) | 2u << 24 | 3u << 10;   /* full remap; SWD only */
    TIMER2->SMCFG = 1u << 4 | 5u;   /* like TIMER3: counts while TIMER1 runs */
    TIMER2->CAR = 0xFFFFu;
    TIMER2->CHCTL1 = 1u;            /* CH2 input from its own pin */
    TIMER2->CHCTL2 = 1u << 8;       /* capture on rising edges */
    TIMER2->CTL0 = TIMER_CEN;
#endif

    TIMER5->PSC = 0;
    TIMER5->CTL0 = TIMER_SPM | TIMER_UPS;
    TIMER5->INTF = 0;
    TIMER5->DMAINTEN = TIMER_UPIE;
    d.a = 0;
    d.b = 0;
    shift(planes[0][0]);
    TIMER5->CNT = 0;
    TIMER5->CAR = 2000u;
    TIMER5->CTL0 = TIMER_SPM | TIMER_UPS | TIMER_CEN;
    NVIC_IPRB(TIMER5_IRQN) = 0x00u;
    NVIC_ISER(TIMER5_IRQN >> 5) = 1u << (TIMER5_IRQN & 31u);
}

void disp_poll(void)
{
    static uint32_t t0, f0;
    uint32_t now = now_ms();
    if (now - t0 >= 1000u) {
        uint32_t f = d.frames;
        hz = (f - f0) * 10000u / (now - t0);
        f0 = f;
        t0 = now;
        dbg.frames = f;
        dbg.hz_x10 = hz;
        dbg.late = d.late;
    }
}

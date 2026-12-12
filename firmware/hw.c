/* hw.c: clocks, pins, watchdog, time, SPI NOR flash (GD25Q127C), libc pieces, reboot.
 * Build flag SPI_READONLY: erase and program refuse (first hardware tests). */
#include "fw.h"
#include "regs.h"
#include <stddef.h>

volatile dbg_t dbg __attribute__((section(".dbg")));
static uint32_t cpm = 8000u;        /* CPU cycles per ms */

/* ------------------------------------------------------------------ libc (-nostdlib) */

void *memcpy(void *d, const void *s, size_t n)
{
    uint8_t *o = d;
    const uint8_t *i = s;
    while (n--)
        *o++ = *i++;
    return d;
}

void *memset(void *d, int c, size_t n)
{
    uint8_t *o = d;
    while (n--)
        *o++ = (uint8_t)c;
    return d;
}

int memcmp(const void *a, const void *b, size_t n)
{
    const uint8_t *x = a, *y = b;
    for (; n; n--, x++, y++)
        if (*x != *y)
            return *x < *y ? -1 : 1;
    return 0;
}

size_t strlen(const char *s)
{
    size_t n = 0;
    while (s[n])
        n++;
    return n;
}

/* ------------------------------------------------------------------ clocks, pins */

static __attribute__((noinline, cold)) int wait_bits(volatile uint32_t *reg, uint32_t mask, uint32_t val)
{
    for (uint32_t n = 2000000u; (*reg & mask) != val;) {
        wdt_feed();                 /* in case the bootloader started the watchdog */
        if (!--n)
            return 1;
    }
    return 0;
}

/* HXTAL 12 -> PREDV1 /2 -> PLL1 x10 -> PREDV0 /5 -> PLL x9 = 108 MHz; APB1 /2, APB2 /1.
 * Kept as it is when the factory tree is already running. FMC is never touched: the
 * first 256 KB of flash run without wait states (UM 2.1). */
static __attribute__((noinline, cold)) uint32_t clock_init(void)
{
    const uint32_t stb = RCU_CTL_HXTALSTB | RCU_CTL_PLLSTB | RCU_CTL_PLL1STB;
    if ((RCU_CFG0 & 0x203F3FFCu) == 0x001D0408u && (RCU_CFG1 & 0x00010FFFu) == 0x00010814u &&
        (RCU_CTL & stb) == stb) {
        dbg.status |= ST_CLK_KEPT;
        return SYSCLK;
    }
    RCU_CTL |= RCU_CTL_IRC8MEN | RCU_CTL_HXTALEN;
    RCU_CFG0 = 0;
    if (wait_bits(&RCU_CFG0, 0xCu, 0))
        goto fail;
    RCU_CTL &= ~(RCU_CTL_PLLEN | RCU_CTL_PLL1EN);
    if (wait_bits(&RCU_CTL, RCU_CTL_HXTALSTB, RCU_CTL_HXTALSTB))
        goto fail;
    RCU_CFG1 = 0x00010814u;
    RCU_CFG0 = 0x001D0400u;
    RCU_CTL |= RCU_CTL_PLL1EN;
    if (wait_bits(&RCU_CTL, RCU_CTL_PLL1STB, RCU_CTL_PLL1STB))
        goto fail;
    RCU_CTL |= RCU_CTL_PLLEN;
    if (wait_bits(&RCU_CTL, RCU_CTL_PLLSTB, RCU_CTL_PLLSTB))
        goto fail;
    RCU_CFG0 = 0x001D0402u;
    if (wait_bits(&RCU_CFG0, 0xCu, 0x8u))
        goto fail;
    dbg.status |= ST_CLK_SET;
    return SYSCLK;
fail:
    RCU_CFG0 = 0;                   /* 8 MHz: slow, but the watchdog and the Wi-Fi reset still work */
    dbg.status |= ST_CLK_FAIL;
    return 8000000u;
}

void hw_init(void)
{
    DEMCR |= 1u << 24;              /* DWT cycle counter for time */
    DWT_CYCCNT = 0;                 /* a system reset leaves it running: uptime from here */
    DWT_CTRL |= 1u;
    cpm = clock_init() / 1000u;
    dbg.magic = DBG_MAGIC;
    dbg.version = FW_VERSION;
    dbg.reset_cause = RCU_RSTSCK;
    RCU_RSTSCK |= 1u << 24;         /* clear the reset flags */

    RCU_APB2RST = RCU_APB2_TIMER0 | RCU_APB2_SPI0;  /* what the factory firmware may have left running */
    RCU_APB2RST = 0;
    RCU_APB1RST = RCU_APB1_TIMER1 | RCU_APB1_TIMER3 | RCU_APB1_TIMER5 | RCU_APB1_USART1 | RCU_APB1_USART2;
    RCU_APB1RST = 0;
    for (uint32_t ch = 0; ch < 7; ch++)
        DMA0_CH(ch)->CTL = 0;
    DMA0_INTC = 0x0FFFFFFFu;
    EXTI_INTEN = 0;
    EXTI_EVEN = 0;
    EXTI_PD = 0x000FFFFFu;

    RCU_AHBEN |= RCU_AHB_DMA0;
    RCU_APB2EN |= RCU_APB2_AF | RCU_APB2_PA | RCU_APB2_PB | RCU_APB2_PC | RCU_APB2_SPI0;
    RCU_APB1EN |= RCU_APB1_TIMER1 | RCU_APB1_TIMER3 | RCU_APB1_TIMER5 | RCU_APB1_USART1;
    AFIO_PCF0 = (AFIO_PCF0 & ~(7u << 24)) | (2u << 24);    /* SWD only: PB3/PB4 are address lines */

    GPIOB->BOP = PIN_OE;            /* panel dark before anything else */
    GPIOB->CTL0 = (GPIOB->CTL0 & ~(0xFu << 28)) | (0x3u << 28);

    /* PA0 SW1 (pull-up), PA2 USART1 TX, PA3 RX (pull-up), PA4 flash CS, PA5-7 SPI0,
     * PA8 module CHIP_EN: high before it becomes an output (no reset pulse here). */
    GPIOA->BOP = 1u << 0 | 1u << 3 | 1u << 4 | PA8;
    GPIOA->CTL0 = 0xB4B38B48u;
    GPIOA->CTL1 = (GPIOA->CTL1 & ~0xFu) | 0x3u;
    SPI0->CTL0 = 0x0357u;           /* master, mode 3, /8 = 13.5 MHz (as the SPI dump), NSS by software */
#ifdef SPI_READONLY
    dbg.status |= ST_SPI_RO;
#endif
}

/* ------------------------------------------------------------------ time, watchdog */

uint32_t now_ms(void)               /* main loop only; called far more often than every 39 s */
{
    static uint32_t ms, last, rem;
    uint32_t c = DWT_CYCCNT;
    rem += c - last;
    last = c;
    if (rem >= cpm) {
        uint32_t k = rem / cpm;
        ms += k;
        rem -= k * cpm;
    }
    return ms;
}

static uint32_t wdt_last;

void wdt_start(void)                /* start first: that turns IRC40K on, which PUD/RUD need */
{
    FWDGT_CTL = 0xCCCCu;
    FWDGT_CTL = 0x5555u;
    FWDGT_PSC = 4u;                 /* IRC40K / 64 */
    FWDGT_RLD = 1250u;              /* ~2 s (1.3..2.7 s over the IRC40K spread) */
    for (uint32_t n = 0; (FWDGT_STAT & 3u) && n < 1000000u; n++) {
    }
    FWDGT_CTL = 0xAAAAu;
    wdt_last = DWT_CYCCNT;
}

void wdt_feed(void)                 /* UM 13.1.3: >= 7 IRC40K cycles (~175 us) between two reloads */
{
    uint32_t t = DWT_CYCCNT;
    if (t - wdt_last >= 108000u) {
        wdt_last = t;
        FWDGT_CTL = 0xAAAAu;
    }
}

uint32_t dev_uid16(void)
{
    uint32_t u = UID(0) ^ UID(1) * 31u ^ UID(2) * 961u;
    return (u ^ u >> 16) & 0xFFFFu;
}

void sys_reboot(void)
{
    for (uint32_t t0 = now_ms(); now_ms() - t0 < 300u;) {   /* the reply leaves the module first */
        wdt_feed();
        if (net_tx_idle() && now_ms() - t0 > 100u)
            break;
    }
    __asm__ volatile("cpsid i");
    GPIOB->BOP = PIN_OE;
    SCB_AIRCR = AIRCR_KEY | (3u << 8) | AIRCR_SYSRESETREQ;
    for (;;) {
    }
}

/* ------------------------------------------------------------------ SPI NOR flash */

#define CS_LO() (GPIOA->BC = 1u << 4)
#define CS_HI() (GPIOA->BOP = 1u << 4)

static uint32_t spi(uint32_t b)
{
    SPI0->DATA = b;
    while (!(SPI0->STAT & SPI_RBNE)) {
    }
    return SPI0->DATA;
}

static void cmd_addr(uint32_t cmd, uint32_t a)
{
    CS_LO();
    spi(cmd);
    spi(a >> 16 & 255u);
    spi(a >> 8 & 255u);
    spi(a & 255u);
}

int flash_read(uint32_t a, void *buf, uint32_t n)
{
    uint8_t *p = buf;
    if (a > FLASH_SIZE || n > FLASH_SIZE - a)
        return -1;
    cmd_addr(0x03u, a);
    while (n--) {
        *p++ = (uint8_t)spi(0);
        if (!(n & 255u))
            net_track();            /* long reads: the UART ring (4 KB) fills in ~89 ms at 460800 */
    }
    CS_HI();
    return 0;
}

#ifndef SPI_READONLY
static int ready(uint32_t ms)       /* wait for WIP = 0; the panel and the UART DMA keep running */
{
    uint32_t t0 = now_ms(), r = 0;
    CS_LO();
    spi(0x05u);
    while (spi(0) & 1u) {
        wdt_feed();
        net_track();
        if (now_ms() - t0 > ms) {
            dbg.flash_err++;
            r = 1;
            break;
        }
    }
    CS_HI();
    return (int)r;
}

static int wren(void)
{
    CS_LO();
    spi(0x06u);
    CS_HI();
    CS_LO();
    spi(0x05u);
    uint32_t sr = spi(0);
    CS_HI();
    return sr & 2u ? 0 : -1;        /* WEL */
}
#endif

int flash_erase(uint32_t a, uint32_t size)
{
    if ((size != 4096u && size != 65536u) || a % size || a > FLASH_SIZE - size)
        return -1;
#ifdef SPI_READONLY
    return -1;
#else
    if (ready(10) || wren())        /* datasheet max: 4 KB 0.4 s, 64 KB 1.2 s */
        return -1;
    cmd_addr(size == 4096u ? 0x20u : 0xD8u, a);
    CS_HI();
    return ready(size == 4096u ? 1000u : 3000u);
#endif
}

int flash_prog(uint32_t a, const void *buf, uint32_t n)
{
    if (!n || n > 256u || (a & 255u) + n > 256u || a > FLASH_SIZE - n)
        return -1;
#ifdef SPI_READONLY
    (void)buf;
    return -1;
#else
    const uint8_t *p = buf;
    if (ready(10) || wren())        /* page program max 2.4 ms */
        return -1;
    cmd_addr(0x02u, a);
    while (n--)
        spi(*p++);
    CS_HI();
    return ready(20);
#endif
}

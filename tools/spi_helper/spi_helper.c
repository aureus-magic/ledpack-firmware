/* spi_helper.c: helper program in the SRAM of the GD32F105: backup of the SPI flash GD25Q127C over SWD.
 *
 * tools/spi_dump.py loads and starts it (core halted, PC = _start). Only read commands go to the SPI flash
 * (list in begin()): 03h 05h 35h 15h 9Fh 5Ah. The code has no address of the flash controller (FMC,
 * 0x40022000) or of the option bytes: it cannot change the MCU flash.
 * Host <-> program: mailbox mb at 0x20000F00, data in the buffer at 0x20001000 (32 KB).
 * System reset (the installed firmware starts again): order 9, or about 30 s without an order.
 */
#include <stdint.h>

#define REG(a) (*(volatile uint32_t *)(a))
#define RCU_APB2RST REG(0x4002100C)
#define GPIOA_BOP   REG(0x40010810)
#define GPIOA_BC    REG(0x40010814)
#define GPIOB_BOP   REG(0x40010C10)
#define SPI0_CTL0   REG(0x40013000)
#define SPI0_CTL1   REG(0x40013004)
#define SPI0_STAT   REG(0x40013008)
#define SPI0_DATA   REG(0x4001300C)
#define DMA0_CH1CTL REG(0x4002001C)
#define DMA0_CH2CTL REG(0x40020030)
#define FWDGT_CTL   REG(0x40003000)
#define SYST_CSR    REG(0xE000E010)
#define SYST_RVR    REG(0xE000E014)
#define SYST_CVR    REG(0xE000E018)
#define SCB_VTOR    REG(0xE000ED08)
#define SCB_AIRCR   REG(0xE000ED0C)
#define NVIC_ICER(n) REG(0xE000E180u + 4u * (n))
#define NVIC_ICPR(n) REG(0xE000E280u + 4u * (n))

#define MAGIC  0x53504948u  /* "SPIH" */
#define VERSION 1u
#define BUF    0x8000u
#define FLASH  0x1000000u   /* 16 MB */
#define FEED() (FWDGT_CTL = 0xAAAAu)  /* started by the bootloader or the firmware; it cannot be stopped */

enum { OK, BAD_ORDER, BAD_ARGS, SPI_TIMEOUT, BUSY, FORBIDDEN, EXCEPTION = 0xF0 };

typedef struct {
    uint32_t magic, version;       /* 00 04 program */
    uint32_t seq, cmd, addr, len;  /* 08 0C 10 14 host; seq is written last */
    uint32_t done, status;         /* 18 1C program: done = seq of the order carried out */
    uint32_t crc, crc2, differ;    /* 20 24 28 CRC-32 (as zlib) of reads 1 and 2, bytes that differ */
    uint32_t jedec, sr;            /* 2C 30 JEDEC ID, SR1 | SR2 << 8 | SR3 << 16 */
    uint32_t loops;                /* 34 rounds of the main loop (is it alive) */
    uint32_t e_addr, e_len;        /* 38 3C echo of the arguments the program used */
} mbox_t;

__attribute__((section(".mbox"))) volatile mbox_t mb;
__attribute__((section(".buffer"))) uint8_t buffer[BUF];
static uint32_t tab[256];
static uint32_t error;
extern uint32_t _sbss, _ebss;

void start_c(void);
void exception(void);

__attribute__((naked, noreturn)) void _start(void)
{
    /* The core may have been in an interrupt or on PSP: own stack for MSP and PSP, CONTROL = 0. */
    __asm volatile(
        "cpsid i\n"
        "movw r0, #:lower16:_estack\n"
        "movt r0, #:upper16:_estack\n"
        "msr msp, r0\n"
        "msr psp, r0\n"
        "movs r1, #0\n"
        "msr control, r1\n"
        "isb\n"
        "mov sp, r0\n"
        "b start_c\n");
}

__attribute__((section(".vectors"), used))
void (*const vectors[16 + 68])(void) = {
    [0] = (void (*)(void))0x20010000u,
    [1] = _start,
    [2 ... 16 + 67] = exception,
};

static void reset(void)
{
    __asm volatile("dsb");
    SCB_AIRCR = 0x05FA0000u | (SCB_AIRCR & 0x700u) | 4u;  /* SYSRESETREQ */
    __asm volatile("dsb");
    for (;;) {}
}

static uint8_t spi(uint8_t b)
{
    uint32_t t = 0;
    while (!(SPI0_STAT & 2u))           /* TBE */
        if (++t > 100000u) { error = SPI_TIMEOUT; return 0xFF; }
    SPI0_DATA = b;
    t = 0;
    while (!(SPI0_STAT & 1u))           /* RBNE */
        if (++t > 100000u) { error = SPI_TIMEOUT; return 0xFF; }
    return (uint8_t)SPI0_DATA;
}

/* CS = 0 and the command; reads only. Write and erase commands (06h 02h 20h D8h C7h ...) do not pass. */
static void begin(uint8_t op, int with_addr, uint32_t a)
{
    switch (op) {
    case 0x03: case 0x05: case 0x15: case 0x35: case 0x5A: case 0x9F: break;
    default: error = FORBIDDEN; return;
    }
    GPIOA_BC = 1u << 4;
    spi(op);
    if (with_addr) { spi((uint8_t)(a >> 16)); spi((uint8_t)(a >> 8)); spi((uint8_t)a); }
}

static void end(void)
{
    for (uint32_t t = 0; (SPI0_STAT & 0x80u) && t < 100000u; t++) {}  /* TRANS */
    GPIOA_BOP = 1u << 4;
    for (volatile int i = 0; i < 8; i++) {}  /* tSHSL */
}

static uint8_t status_reg(uint8_t op)
{
    begin(op, 0, 0);
    uint8_t v = spi(0xFF);
    end();
    return v;
}

static void wait_idle(void)  /* WIP = 0: no write or erase in progress */
{
    for (uint32_t i = 0; i < 1000000u && !error; i++) {
        if (!(status_reg(0x05) & 1u)) return;
        if (!(i & 0xFFu)) FEED();
    }
    if (!error) error = BUSY;
}

static uint32_t crc_byte(uint32_t c, uint8_t b) { return tab[(c ^ b) & 0xFFu] ^ (c >> 8); }

static int range_ok(uint32_t a, uint32_t n, uint32_t max)
{
    return n && n <= max && a < FLASH && n <= FLASH - a;
}

static void order(uint32_t seq)
{
    uint32_t cmd = mb.cmd, a = mb.addr, n = mb.len, c = ~0u, c2 = ~0u, r = 0;
    error = OK;
    mb.e_addr = a; mb.e_len = n; mb.crc = mb.crc2 = mb.differ = 0;
    if (cmd == 9) reset();
    wait_idle();
    if (error) goto done;
    if (cmd == 1) {                     /* identification + SFDP (256 B to the buffer) */
        begin(0x9F, 0, 0);
        uint32_t j = spi(0xFF); j = j << 8 | spi(0xFF); j = j << 8 | spi(0xFF);
        end();
        mb.jedec = j;
        mb.sr = status_reg(0x05) | (uint32_t)status_reg(0x35) << 8 | (uint32_t)status_reg(0x15) << 16;
        begin(0x5A, 1, 0);
        spi(0xFF);                      /* dummy byte */
        for (uint32_t i = 0; i < 256u && !error; i++) c = crc_byte(c, buffer[i] = spi(0xFF));
        end();
    } else if (cmd == 2) {              /* block to the buffer, second read compared byte by byte */
        if (!range_ok(a, n, BUF)) { error = BAD_ARGS; goto done; }
        begin(0x03, 1, a);
        for (uint32_t i = 0; i < n && !error; i++) {
            c = crc_byte(c, buffer[i] = spi(0xFF));
            if (!(i & 0xFFFu)) FEED();
        }
        end();
        begin(0x03, 1, a);
        for (uint32_t i = 0; i < n && !error; i++) {
            uint8_t b = spi(0xFF);
            r += b != buffer[i];
            c2 = crc_byte(c2, b);
            if (!(i & 0xFFFu)) FEED();
        }
        end();
        mb.crc2 = ~c2; mb.differ = r;
    } else if (cmd == 3) {              /* CRC of a range without a transfer (independent check) */
        if (!range_ok(a, n, FLASH)) { error = BAD_ARGS; goto done; }
        begin(0x03, 1, a);
        for (uint32_t i = 0; i < n && !error; i++) {
            c = crc_byte(c, spi(0xFF));
            if (!(i & 0xFFFu)) FEED();
        }
        end();
    } else {
        error = BAD_ORDER;
    }
    mb.crc = ~c;
done:
    mb.status = error;
    mb.done = seq;
}

void start_c(void)
{
    for (uint32_t *p = &_sbss; p < &_ebss; p++) *p = 0;
    GPIOB_BOP = 1u << 7;                /* OE = 1: panel dark */
    SYST_CSR = 0;
    for (uint32_t i = 0; i < 3u; i++) { NVIC_ICER(i) = ~0u; NVIC_ICPR(i) = ~0u; }
    SCB_VTOR = (uint32_t)vectors;
    DMA0_CH1CTL &= ~1u;                 /* SPI0 RX/TX DMA of the factory firmware */
    DMA0_CH2CTL &= ~1u;
    GPIOA_BOP = 1u << 4;                /* CS = 1 ends a read that may be in progress */
    RCU_APB2RST |= 1u << 12;            /* reset SPI0 */
    RCU_APB2RST &= ~(1u << 12);
    SPI0_CTL1 = 0;
    SPI0_CTL0 = 0x0317u;                /* factory value 0x0357 without SPIEN: mode 3, master, /8 = 13.5 MHz */
    SPI0_CTL0 = 0x0357u;
    SYST_RVR = 0xFFFFFFu;               /* timer without interrupt: one round = 155 ms at 108 MHz */
    SYST_CVR = 0;
    SYST_CSR = 5u;
    for (uint32_t i = 0; i < 256u; i++) {
        uint32_t c = i;
        for (int k = 0; k < 8; k++) c = (c & 1u) ? (c >> 1) ^ 0xEDB88320u : c >> 1;
        tab[i] = c;
    }
    mb.version = VERSION;
    mb.done = mb.seq;
    mb.magic = MAGIC;
    for (uint32_t quiet = 0;;) {
        FEED();
        mb.loops++;
        uint32_t seq = mb.seq;
        if (seq != mb.done) { order(seq); quiet = 0; }
        if ((SYST_CSR & (1u << 16)) && ++quiet > 200u) reset();  /* about 30 s without the host */
    }
}

void exception(void)  /* status for the host, reset after about 3 s */
{
    mb.status = EXCEPTION;
    mb.done = mb.seq;
    for (uint32_t n = 0;;) {
        FEED();
        if ((SYST_CSR & (1u << 16)) && ++n > 20u) reset();
    }
}

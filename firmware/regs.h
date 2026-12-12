/* regs.h: the GD32F105 (connectivity line) and Cortex-M3 registers the firmware uses.
 * Names follow the GD32F10x User Manual Rev 3.0. Deliberately no FMC (0x40022000) and
 * no option-byte (0x1FFFF800) symbols: build.sh fails if the image points there. */
#ifndef REGS_H
#define REGS_H
#include <stdint.h>

#define REG(a) (*(volatile uint32_t *)(a))

/* ---- RCU ---- */
#define RCU_CTL      REG(0x40021000u)
#define RCU_CFG0     REG(0x40021004u)
#define RCU_APB2RST  REG(0x4002100Cu)
#define RCU_APB1RST  REG(0x40021010u)
#define RCU_AHBEN    REG(0x40021014u)
#define RCU_APB2EN   REG(0x40021018u)
#define RCU_APB1EN   REG(0x4002101Cu)
#define RCU_RSTSCK   REG(0x40021024u)
#define RCU_CFG1     REG(0x4002102Cu)

#define RCU_CTL_IRC8MEN   (1u << 0)
#define RCU_CTL_HXTALEN   (1u << 16)
#define RCU_CTL_HXTALSTB  (1u << 17)
#define RCU_CTL_PLLEN     (1u << 24)
#define RCU_CTL_PLLSTB    (1u << 25)
#define RCU_CTL_PLL1EN    (1u << 26)
#define RCU_CTL_PLL1STB   (1u << 27)

#define RCU_AHB_DMA0     (1u << 0)
#define RCU_APB2_AF      (1u << 0)
#define RCU_APB2_PA      (1u << 2)
#define RCU_APB2_PB      (1u << 3)
#define RCU_APB2_PC      (1u << 4)
#define RCU_APB2_TIMER0  (1u << 11)
#define RCU_APB2_SPI0    (1u << 12)
#define RCU_APB1_TIMER1  (1u << 0)
#define RCU_APB1_TIMER3  (1u << 2)
#define RCU_APB1_TIMER5  (1u << 4)
#define RCU_APB1_USART1  (1u << 17)
#define RCU_APB1_USART2  (1u << 18)

/* ---- GPIO, AFIO, EXTI ---- */
typedef struct {
    volatile uint32_t CTL0, CTL1, ISTAT, OCTL, BOP, BC, LOCK;
} gpio_t;
#define GPIOA ((gpio_t *)0x40010800u)
#define GPIOB ((gpio_t *)0x40010C00u)
#define GPIOC ((gpio_t *)0x40011000u)

#define AFIO_PCF0    REG(0x40010004u)
#define EXTI_INTEN   REG(0x40010400u)
#define EXTI_EVEN    REG(0x40010404u)
#define EXTI_PD      REG(0x40010414u)

/* ---- DMA0 (UM 9; request map table 9-3: ch0 = TIMER3_CH0, ch5 = USART1_RX, ch6 = TIMER3_UP) ---- */
typedef struct {
    volatile uint32_t CTL, CNT, PADDR, MADDR, rsv;
} dmach_t;
#define DMA0_INTF    REG(0x40020000u)
#define DMA0_INTC    REG(0x40020004u)
#define DMA0_CH(n)   ((dmach_t *)(0x40020008u + 0x14u * (n)))

#define DMA_CHEN     (1u << 0)
#define DMA_DIR_M2P  (1u << 4)
#define DMA_CMEN     (1u << 5)
#define DMA_MNAGA    (1u << 7)
#define DMA_PW32     (2u << 8)
#define DMA_MW16     (1u << 10)
#define DMA_PRIO(p)  ((uint32_t)(p) << 12)

/* ---- TIMER1, TIMER3 (general), TIMER5 (basic, same offsets); APB1 timers run at 108 MHz ---- */
typedef struct {
    volatile uint32_t CTL0, CTL1, SMCFG, DMAINTEN, INTF, SWEVG, CHCTL0, CHCTL1,
                      CHCTL2, CNT, PSC, CAR, CREP, CH0CV, CH1CV, CH2CV, CH3CV;
} timer_t;
#define TIMER1 ((timer_t *)0x40000000u)
#define TIMER3 ((timer_t *)0x40000800u)
#define TIMER5 ((timer_t *)0x40001000u)

#define TIMER_CEN    (1u << 0)
#define TIMER_UPS    (1u << 2)
#define TIMER_SPM    (1u << 3)
#define TIMER_UPIE   (1u << 0)
#define TIMER_UPDEN  (1u << 8)
#define TIMER_CH0DEN (1u << 9)
#define TIMER_CH3EN  (1u << 12)

/* ---- USART1 (base 0x40004400, APB1 54 MHz) ---- */
typedef struct {
    volatile uint32_t STAT, DATA, BAUD, CTL0, CTL1, CTL2, GP;
} usart_t;
#define USART1 ((usart_t *)0x40004400u)

#define USART_FERR   (1u << 1)
#define USART_NERR   (1u << 2)
#define USART_ORERR  (1u << 3)
#define USART_TC     (1u << 6)
#define USART_TBE    (1u << 7)
#define USART_REN    (1u << 2)
#define USART_TEN    (1u << 3)
#define USART_TBEIE  (1u << 7)
#define USART_UEN    (1u << 13)
#define USART_DENR   (1u << 6)

/* ---- SPI0 (APB2 108 MHz) ---- */
typedef struct {
    volatile uint32_t CTL0, CTL1, STAT, DATA;
} spi_t;
#define SPI0 ((spi_t *)0x40013000u)
#define SPI_RBNE     (1u << 0)
#define SPI_TBE      (1u << 1)
#define SPI_TRANS    (1u << 7)

/* ---- FWDGT (IRC40K) ---- */
#define FWDGT_CTL    REG(0x40003000u)
#define FWDGT_PSC    REG(0x40003004u)
#define FWDGT_RLD    REG(0x40003008u)
#define FWDGT_STAT   REG(0x4000300Cu)

/* ---- unique device ID (96 bits) ---- */
#define UID(n)       REG(0x1FFFF7E8u + 4u * (n))

/* ---- Cortex-M3 core ---- */
#define SYST_CSR     REG(0xE000E010u)
#define NVIC_ISER(n) REG(0xE000E100u + 4u * (n))
#define NVIC_ICER(n) REG(0xE000E180u + 4u * (n))
#define NVIC_ICPR(n) REG(0xE000E280u + 4u * (n))
#define NVIC_IABR(n) REG(0xE000E300u + 4u * (n))
#define NVIC_IPR(n)  REG(0xE000E400u + 4u * (n))
#define NVIC_IPRB(n) (*(volatile uint8_t *)(0xE000E400u + (n)))
#define SCB_ICSR     REG(0xE000ED04u)
#define SCB_VTOR     REG(0xE000ED08u)
#define SCB_AIRCR    REG(0xE000ED0Cu)
#define SCB_CCR      REG(0xE000ED14u)
#define SCB_SHPR(n)  REG(0xE000ED18u + 4u * (n))
#define SCB_SHCSR    REG(0xE000ED24u)
#define SCB_CFSR     REG(0xE000ED28u)
#define DEMCR        REG(0xE000EDFCu)
#define DWT_CTRL     REG(0xE0001000u)
#define DWT_CYCCNT   REG(0xE0001004u)

#define ICSR_PENDSTCLR  (1u << 25)
#define ICSR_PENDSVCLR  (1u << 27)
#define AIRCR_KEY       0x05FA0000u
#define AIRCR_SYSRESETREQ (1u << 2)
#define CCR_NONBASETHRDENA (1u << 0)

/* IRQ numbers (GD32F10x firmware library, connectivity line) */
#define USART1_IRQN 38u
#define TIMER5_IRQN 54u
#define IRQ_COUNT   68u

#define SYSCLK 108000000u

/* ---- shared by the hardware files ---- */
#define PIN_OE  (1u << 7)           /* PB7, panel output enable, active low */
#define PIN_LAT (1u << 8)           /* PB8 */
#define PIN_CLK (1u << 9)           /* PB9 = TIMER3_CH3 */
#define PIN_E   (1u << 3)           /* PC3, row address bit 4 */
#define PA8     (1u << 8)           /* Wi-Fi module CHIP_EN, low = reset */

/* debug mailbox at 0x20000200, read over SWD (tools/fw_ram.py) */
#define DBG_MAGIC 0x31574644u       /* "DFW1" */
typedef struct {
    uint32_t magic, version, status, net_state;
    uint32_t frames, hz_x10, late, loops;
    uint32_t rx_bytes, rx_drop, rx_pkts, tx_bytes;
    uint32_t uart_err, net_restarts, at_fail, flash_err;
    uint32_t fault_pc, fault_ipsr, fault_cfsr, reset_cause;
    uint32_t ping_miss;             /* AT checks without an answer (10 in a row restart the module) */
    char last_line[32];             /* last text line from the module (never the AP password line) */
} dbg_t;
extern volatile dbg_t dbg;
enum { ST_RUNNING = 1, ST_CLK_KEPT = 2, ST_CLK_SET = 4, ST_CLK_FAIL = 8, ST_FAULT = 16, ST_SPI_RO = 32 };

void hw_init(void);
void disp_init(void);
void disp_poll(void);
void net_init(void);
void net_poll(void);
void net_track(void);               /* count UART bytes during long waits (no parsing) */
int net_tx_idle(void);
void wdt_start(void);
#endif

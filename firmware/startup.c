/* startup.c: vector table, entry and fault capture, for both builds:
 *   RAM-run (link_ram.ld): loaded over SWD into a halted factory firmware, entered by
 *     `reset halt` + PC; nothing about NVIC, SysTick or priorities can be assumed.
 *   flash (link_flash.ld): at 0x08002000, entered from the CL_IAP bootloader.
 * Either way: silence what may be running, set VTOR, copy .data, zero .bss, main(). */
#include "regs.h"

extern uint32_t _estack, _sidata, _sdata, _edata, _sbss, _ebss, _sdbg, _edbg;
int main(void);
void Reset_Handler(void);
void Fault_Handler(void);
void TIMER5_IRQHandler(void);
void USART1_IRQHandler(void);
void start(void);

__attribute__((section(".vectors"), used))
void (*const vectors[16 + IRQ_COUNT])(void) = {
    [0] = (void (*)(void))&_estack,
    [1] = Reset_Handler,
    [2 ... 16 + USART1_IRQN - 1] = Fault_Handler,
    [16 + USART1_IRQN] = USART1_IRQHandler,
    [16 + USART1_IRQN + 1 ... 16 + TIMER5_IRQN - 1] = Fault_Handler,
    [16 + TIMER5_IRQN] = TIMER5_IRQHandler,
    [16 + TIMER5_IRQN + 1 ... 16 + IRQ_COUNT - 1] = Fault_Handler,
};

__attribute__((naked, noreturn)) void Reset_Handler(void)
{
    __asm__ volatile(
        "cpsid i\n"
        "movs  r0, #0\n"
        "msr   control, r0\n"           /* privileged, MSP */
        "isb\n"
        "movw  r0, #:lower16:_estack\n"
        "movt  r0, #:upper16:_estack\n"
        "msr   msp, r0\n"
        "movs  r0, #0\n"
        "msr   basepri, r0\n"
        "cpsie f\n"                     /* FAULTMASK = 0, PRIMASK stays 1 until main enables IRQs */
        "b     start\n");
}

__attribute__((cold, used)) void start(void)
{
    FWDGT_CTL = 0xAAAAu;
    SYST_CSR = 0;
    for (uint32_t i = 0; i < 3; i++) {
        NVIC_ICER(i) = 0xFFFFFFFFu;
        NVIC_ICPR(i) = 0xFFFFFFFFu;
    }
    SCB_ICSR = ICSR_PENDSTCLR | ICSR_PENDSVCLR;
    SCB_VTOR = (uint32_t)vectors;
    /* An exception the debugger halted inside may still be "active": make every
     * priority lowest so ours preempt, and allow Thread mode with it active. */
    for (uint32_t i = 0; i < 17; i++)
        NVIC_IPR(i) = 0xF0F0F0F0u;
    for (uint32_t i = 0; i < 3; i++)
        SCB_SHPR(i) = 0xF0F0F0F0u;
    SCB_AIRCR = AIRCR_KEY | (3u << 8);      /* PRIGROUP 3: 4 preemption bits */
    SCB_CCR |= CCR_NONBASETHRDENA;

    for (uint32_t *s = &_sidata, *d = &_sdata; d < &_edata;)
        *d++ = *s++;
    for (uint32_t *p = &_sbss; p < &_ebss;)
        *p++ = 0;
    for (uint32_t *p = &_sdbg; p < &_edbg;)
        *p++ = 0;
    main();
    for (;;) {
    }
}

/* Faults and unexpected IRQs: panel dark, record, stop. The watchdog (~2 s) then
 * resets the MCU: the flash build starts again, the RAM-run build gives way to
 * the factory firmware. */
__attribute__((used, cold)) void fault_c(const uint32_t *frame, uint32_t ipsr)
{
    GPIOB->BOP = PIN_OE;
    GPIOB->CTL0 = (GPIOB->CTL0 & ~(0xFu << 28)) | (0x3u << 28);
    dbg.fault_pc = frame[6];
    dbg.fault_ipsr = ipsr;
    dbg.fault_cfsr = SCB_CFSR;
    dbg.status |= ST_FAULT;
    for (;;) {
    }
}

__attribute__((naked)) void Fault_Handler(void)
{
    __asm__ volatile(
        "cpsid i\n"
        "tst   lr, #4\n"
        "ite   eq\n"
        "mrseq r0, msp\n"
        "mrsne r0, psp\n"
        "mrs   r1, ipsr\n"
        "b     fault_c\n");
}

/* main.c: start-up order and the main loop of the LED backpack firmware.
 * hw_init() turns the panel off right after the clock is set; the base item shows as soon
 * as the flash is read, and the Wi-Fi follows a few seconds later. No splash screen. */
#include "fw.h"
#include "regs.h"

/* SW1 (PA0 to GND): a press shows the status screen for 5 s; held 3 s it brings back
 * the default Wi-Fi name and password (the library and other settings stay). */
static void button(void)
{
    static uint32_t last, stable, t_change, t_down, held;
    uint32_t now = now_ms(), p = !(GPIOA->ISTAT & 1u);
    if (p != last) {
        last = p;
        t_change = now;
        return;
    }
    if (now - t_change < 30u)
        return;
    if (p != stable) {
        stable = p;
        if (p) {
            t_down = now;
            held = 0;
        } else if (!held) {
            play_status(0);
        }
    } else if (p && !held && now - t_down >= 3000u) {
        held = 1;
        cfg_wifi_defaults();
        cfg_save();                 /* if the flash refuses, the defaults still hold until power-off */
        net_reconfig();
        play_status(1);
    }
}

int main(void)
{
    hw_init();
    wdt_start();
    disp_init();
    __asm__ volatile("cpsie i" ::: "memory");
    cfg_load();
    lib_load();
    play_init();
    net_init();
    dbg.status |= ST_RUNNING;
    for (;;) {
        wdt_feed();
        dbg.loops++;
        net_poll();
        play_poll();
        disp_poll();
        button();
    }
}

/* sim.c: the portable firmware (store.c, play.c, proto.c) on a computer, for testing the
 * driver, the library and the decoder without the backpack.
 *   UDP on 127.0.0.1:<port>; the 16 MB flash is a file (NOR rules: erase to 0xFF,
 *   programming only clears bits, never across a 256 B page: breaking a rule aborts);
 *   the panel goes to a PPM file (colours as written, before gamma) after each change.
 *
 *   cc -O1 -Wall -Wextra -o sim sim.c store.c play.c proto.c
 *   ./sim [port 9090] [flash file sim_flash.bin] [frame file sim_frame.ppm]
 */
#include "fw.h"
#include <arpa/inet.h>
#include <fcntl.h>
#include <netinet/in.h>
#include <poll.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

static uint8_t *fl;
static uint32_t fb[H][W], bright, gam, changed = 1;
static int sock;
static const char *ppm;

uint32_t now_ms(void)
{
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (uint32_t)((uint64_t)t.tv_sec * 1000u + (uint64_t)t.tv_nsec / 1000000u);
}

void wdt_feed(void) {}
uint32_t dev_uid16(void) { return 0xBEEFu; }
uint32_t net_state(void) { return 9; }
uint32_t disp_hz_x10(void) { return 2400; }
void disp_timing(uint32_t period, uint32_t extra, uint32_t unit) { (void)period, (void)extra, (void)unit; }

static void die(const char *what)
{
    fprintf(stderr, "sim: %s\n", what);
    abort();
}

void disp_pixel(uint32_t x, uint32_t y, uint32_t rgb)
{
    if (x >= W || y >= H || rgb > 0xFFFFFFu)
        die("disp_pixel out of range");
    fb[y][x] = rgb;
    changed = 1;
}

void disp_fill(uint32_t rgb)
{
    for (uint32_t i = 0; i < W * H; i++)
        fb[i / W][i % W] = rgb;
    changed = 1;
}

void disp_set(uint32_t b, uint32_t g)
{
    bright = b;
    gam = g;
}

static uint32_t g22(uint32_t v) { return (v * v * (1020u + v) + 162562u) / 325125u; }

uint32_t disp_load(void)
{
    uint64_t s = 0;
    for (uint32_t i = 0; i < W * H; i++)
        for (uint32_t k = 0; k < 24; k += 8) {
            uint32_t v = fb[i / W][i % W] >> k & 255u;
            s += gam ? g22(v) : v;
        }
    return (uint32_t)(s * 65535u / (W * H * 3u * 255u));
}

int flash_read(uint32_t a, void *b, uint32_t n)
{
    if (a > FLASH_SIZE || n > FLASH_SIZE - a)
        die("flash_read out of range");
    memcpy(b, fl + a, n);
    return 0;
}

int flash_erase(uint32_t a, uint32_t size)
{
    if ((size != 4096u && size != 65536u) || a % size || a > FLASH_SIZE - size)
        die("flash_erase: bad size or alignment");
    memset(fl + a, 0xFF, size);
    return 0;
}

int flash_prog(uint32_t a, const void *b, uint32_t n)
{
    const uint8_t *p = b;
    if (!n || n > 256u || (a & 255u) + n > 256u || a > FLASH_SIZE - n)
        die("flash_prog: crosses a page or out of range");
    for (uint32_t i = 0; i < n; i++) {
        if ((fl[a + i] & p[i]) != p[i])
            die("flash_prog: writing 1 over 0 (not erased)");
        fl[a + i] &= p[i];
    }
    return 0;
}

int net_send(const peer_t *p, const uint8_t *d, uint32_t n)
{
    struct sockaddr_in to;
    memcpy(&to, p->b, sizeof to);
    return sendto(sock, d, n, 0, (struct sockaddr *)&to, sizeof to) == (ssize_t)n ? 0 : -1;
}

void net_reconfig(void)
{
    printf("sim: access point restarts as \"%s\" (password not shown)\n", cfg.ssid);
    fflush(stdout);
}

void sys_reboot(void)
{
    printf("sim: reboot\n");
    fflush(stdout);
    cfg_load();
    lib_load();
    play_init();
}

static void write_ppm(void)
{
    char tmp[512];
    snprintf(tmp, sizeof tmp, "%s.tmp", ppm);
    FILE *f = fopen(tmp, "wb");
    if (!f)
        return;
    fprintf(f, "P6\n%u %u\n255\n", W, H);
    for (uint32_t i = 0; i < W * H; i++) {
        uint32_t c = fb[i / W][i % W];
        uint8_t px[3] = {(uint8_t)(c >> 16), (uint8_t)(c >> 8), (uint8_t)c};
        fwrite(px, 1, 3, f);
    }
    fclose(f);
    rename(tmp, ppm);
}

int main(int argc, char **argv)
{
    uint32_t port = argc > 1 ? (uint32_t)atoi(argv[1]) : UDP_PORT;
    const char *path = argc > 2 ? argv[2] : "sim_flash.bin";
    struct stat st;
    ppm = argc > 3 ? argv[3] : "sim_frame.ppm";

    int fd = open(path, O_RDWR | O_CREAT, 0644);
    int fresh = fd >= 0 && fstat(fd, &st) == 0 && st.st_size != FLASH_SIZE;
    if (fd < 0 || (fresh && ftruncate(fd, FLASH_SIZE)))
        die("flash file");
    fl = mmap(NULL, FLASH_SIZE, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    if (fl == MAP_FAILED)
        die("mmap");
    if (fresh)
        memset(fl, 0xFF, FLASH_SIZE);   /* a new chip is erased */

    struct sockaddr_in me = {0};
    me.sin_family = AF_INET;
    me.sin_port = htons((uint16_t)port);
    me.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    sock = socket(AF_INET, SOCK_DGRAM, 0);
    if (sock < 0 || bind(sock, (struct sockaddr *)&me, sizeof me))
        die("udp bind");

    cfg_load();
    lib_load();
    play_init();
    printf("sim: 127.0.0.1:%u, flash %s, frame %s, ssid \"%s\", library %s\n", port, path, ppm, cfg.ssid,
           lib_ok() ? "present" : "not formatted");
    fflush(stdout);

    for (;;) {
        struct pollfd pf = {sock, POLLIN, 0};
        if (poll(&pf, 1, 5) > 0) {
            uint8_t b[2048];
            struct sockaddr_in from;
            socklen_t fl_len = sizeof from;
            ssize_t n = recvfrom(sock, b, sizeof b, 0, (struct sockaddr *)&from, &fl_len);
            if (n > 0) {
                peer_t p = {0};
                p.n = sizeof from;
                memcpy(p.b, &from, sizeof from);
                proto_rx(&p, b, (uint32_t)n);
            }
        }
        play_poll();
        if (changed) {
            changed = 0;
            write_ppm();
        }
    }
}

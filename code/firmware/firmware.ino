/*
 * ResumeCard smoke test — ATtiny2313A + 25x WS2812B-HS01/W
 *
 * Requires:
 *   - Pinout adapter (board U1 pad order is shifted vs datasheet)
 *   - 8 MHz system clock (internal osc, CKDIV8 OFF)
 *   - ATTinyCore / Arduino, board: ATtiny2313(A)
 *
 * DIN is PA0 (datasheet pin 5) after the adapter.
 * Frame order is GRB. Brightness kept low for USB current.
 *
 * WS2812B-HS01/W @ 5 V / 8 MHz (1 cycle = 125 ns):
 *   T0H 220–380 ns | T1H 580 ns–1 µs
 *   T0L/T1L 580 ns–1 µs | RES ≥ 280 µs
 */

#include <Arduino.h>
#include <avr/io.h>

#define NUM_LEDS 25
#define G 0
#define R 1
#define B 2

/* Dim smoke-test level (~10%). Raise carefully — 25 LEDs at full white is ~1.5 A. */
#define SMOKE_LEVEL 28

/* HS01/W reset / latch: ≥280 µs. 2400 cycles @ 8 MHz = 300 µs. */
#define RESET_CYCLES 2400

static uint8_t leds[NUM_LEDS][3];

static void leds_clear(void);
static void leds_set(uint8_t idx, uint8_t r, uint8_t g, uint8_t b);
static void leds_show(void);
static void ws2812_send_byte(uint8_t data);
static void smoke_pattern(uint8_t step);

void setup(void)
{
    /* PA0 = DIN. Use DDR/PORT directly so we match the asm bitbang port. */
    DDRA |= (1 << PA0);
    PORTA &= ~(1 << PA0);

    leds_clear();
    /* Fixed first-pixel check: dim red on LED 0 (chain index 0 = D5 on the PCB). */
    leds_set(0, SMOKE_LEVEL, 0, 0);
    leds_show();
    delay(800);
}

void loop(void)
{
    static uint8_t step = 0;
    smoke_pattern(step++);
    leds_show();
    delay(120);
}

static void leds_clear(void)
{
    for (uint8_t i = 0; i < NUM_LEDS; ++i) {
        leds[i][G] = 0;
        leds[i][R] = 0;
        leds[i][B] = 0;
    }
}

static void leds_set(uint8_t idx, uint8_t r, uint8_t g, uint8_t b)
{
    if (idx >= NUM_LEDS) {
        return;
    }
    leds[idx][G] = g;
    leds[idx][R] = r;
    leds[idx][B] = b;
}

/*
 * Dim chase: one lit LED walks 0..24.
 * Color cycles R -> G -> B so channel order (GRB) is obvious if wired wrong.
 */
static void smoke_pattern(uint8_t step)
{
    const uint8_t idx = step % NUM_LEDS;
    const uint8_t phase = (step / NUM_LEDS) % 3;

    leds_clear();
    if (phase == 0) {
        leds_set(idx, SMOKE_LEVEL, 0, 0); /* red */
    } else if (phase == 1) {
        leds_set(idx, 0, SMOKE_LEVEL, 0); /* green */
    } else {
        leds_set(idx, 0, 0, SMOKE_LEVEL); /* blue */
    }
}

/*
 * WS2812B-HS01/W bitbang @ 8 MHz on PORTA0.
 *
 * Structure (critical):
 *   sbi HIGH
 *   sbrc skips the following rjmp when bit7 is 0 → fall early (T0H)
 *   else take long-high path (T1H)
 *
 * Do NOT express this as C if/else around PORTA |= — GCC will hoist sbi
 * before the branch and stretch T0H until 0-bits look like 1-bits.
 *
 * Tuned for HS01/W @ 8 MHz:
 *   0: sbi(2) + sbrc fall-through(1) + cbi ≈ ≤380 ns T0H target
 *      then short pad + loop ≈ 580 ns–1 µs T0L
 *   1: sbi + sbrc + rjmp + 1 nop + cbi ≈ 0.75–0.9 µs T1H
 *      then loop ≈ ≥580 ns T1L
 */
static void ws2812_send_byte(uint8_t data)
{
    asm volatile(
        "ldi  r25, 8              \n" /* 8 bits MSB first */
        "1:                       \n"
        "sbi  %[port], %[pin]     \n" /* HIGH */
        "sbrc %[data], 7          \n" /* skip next if bit7 == 0 */
        "rjmp 2f                  \n" /* bit == 1 */
        /* ---- bit 0: fall immediately (keep T0H ≤ 380 ns) ---- */
        "cbi  %[port], %[pin]     \n"
        "rjmp 3f                  \n" /* T0L: + loop tail ≈ 0.75 µs */
        /* ---- bit 1: one nop stretch, stay ≤ 1 µs T1H ---- */
        "2:                       \n"
        "nop                      \n"
        "cbi  %[port], %[pin]     \n"
        "nop                      \n" /* T1L pad; loop adds the rest */
        "3:                       \n"
        "lsl  %[data]             \n"
        "dec  r25                 \n"
        "brne 1b                  \n"
        : [data] "+r"(data)
        : [port] "I"(_SFR_IO_ADDR(PORTA)), [pin] "I"(PA0)
        : "r25");
}

static void leds_show(void)
{
    const uint8_t *p = (const uint8_t *)leds;
    uint8_t old_sreg = SREG;

    cli();
    for (uint8_t i = 0; i < (uint8_t)sizeof(leds); ++i) {
        ws2812_send_byte(p[i]);
    }
    PORTA &= ~(1 << PA0);
    SREG = old_sreg;
    __builtin_avr_delay_cycles(RESET_CYCLES);
}

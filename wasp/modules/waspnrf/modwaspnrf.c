// SPDX-License-Identifier: LGPL-3.0-or-later
// Copyright (C) 2020 Daniel Thompson
//
// Small pieces of nRF port glue that wasp-os needs and that used to live in
// the wasp-os fork of MicroPython. Kept here so that an unmodified upstream
// MicroPython can be used.

#include <stdio.h>
#include <string.h>

#include "py/runtime.h"
#include "py/mphal.h"
#include "py/objexcept.h"
#include "nrf.h"

#include "hal/nrf_gpio.h"
#include "hal/nrf_wdt.h"
#include "hal/nrf_clock.h"
#include "soc/nrfx_coredep.h"

#include "pin.h"

#if BLUETOOTH_SD
#include "nrf_sdm.h"
#include "nrf_soc.h"
#endif

#if MICROPY_PY_BLE_NUS
#include "drivers/bluetooth/ble_drv.h"
#include "drivers/bluetooth/ble_uart.h"
#endif

// --- watchdog feeder --------------------------------------------------------
//
// The wasp-bootloader starts a 5 second watchdog before handing over to us
// (see "Watchdog protocol" in docs/wasp.rst). wasp_wdt_feed() is the only
// thing that feeds it: once here at early init, and after that from the
// 8 Hz RTC callback in watch.py via waspnrf.feed(). The RTC callback runs in
// interrupt context, so long-running Python code does not starve it.
//
// It never feeds while the button is held down, so holding the button always
// resets the watch into the bootloader. Once Python has called
// waspnrf.alive() for the first time, it also watches that the system
// manager keeps calling it on every tick:
//
//  - silent for WASP_WDT_GRACE_MS: Python code is stuck, so throw a
//    waspnrf.Hang exception into it, like Ctrl-C over the console, from a
//    low-priority software interrupt: thrown from inside the RTC callback
//    (Python too) it would be caught there and never arrive. The
//    manager's loop catches it and shows the crash screen.
//  - still silent at WASP_WDT_RESET_MS: stuck where no exception reaches
//    (a stuck bus, an interrupt), so restart the watch from that software
//    interrupt, with the hang report below, and stop feeding: if the
//    interrupt cannot run either, the watchdog resets the watch instead.
//
// Until the first alive() the watchdog is fed unconditionally, which covers
// booting and keeps the REPL usable if booting fails.
//
// (This used to be fed from a TIMER4 interrupt as well, but the port's
// timer_init0() uninitialises TIMER4 moments after MICROPY_BOARD_EARLY_INIT,
// so that interrupt never ran.)

// The button, active high, and the pin to drive high to read it, or -1:
// from the board's mpconfigboard.h
#ifndef WASP_WDT_BUTTON
#define WASP_WDT_BUTTON      (13)   // PineTime
#define WASP_WDT_BUTTON_EN   (15)
#endif

#define WASP_WDT_GRACE_MS    (5000)    // throw Hang
#define WASP_WDT_RESET_MS    (10000)   // stop feeding

static bool wasp_wdt_armed;
static bool wasp_wdt_thrown;    // Hang has been thrown for this silence
static bool wasp_wdt_restart;   // the Hang interrupt restarts instead
static uint32_t wasp_wdt_last_alive;

// The Hang exception, allocated in waspnrf.alive() because the interrupt that
// throws it cannot allocate. A root pointer keeps it from being collected.
MP_DEFINE_EXCEPTION(Hang, Exception)
MP_REGISTER_ROOT_POINTER(mp_obj_t wasp_hang_exc);

// Throws Hang into the stuck code, or restarts the watch with a record of
// where it is stuck (see wasp_hang_swi). SWI3 is free (SWI0: the port's
// ticker, SWI1 and SWI2: the SoftDevice).
#define WASP_HANG_IRQn SWI3_EGU3_IRQn

static void wasp_hang_throw(void) {
    mp_obj_t exc = MP_STATE_VM(wasp_hang_exc);
    if (exc != MP_OBJ_NULL) {
        // Fresh traceback, as mp_sched_keyboard_interrupt() does
        ((mp_obj_exception_t *)MP_OBJ_TO_PTR(exc))->traceback_data = NULL;
        mp_sched_exception(exc);
    }
}

static void wasp_wdt_feed(void) {
    if (nrf_gpio_pin_read(WASP_WDT_BUTTON)) {
        return;
    }
    if (wasp_wdt_armed) {
        uint32_t silent = mp_hal_ticks_ms() - wasp_wdt_last_alive;
        if (silent > WASP_WDT_RESET_MS) {
            wasp_wdt_restart = true;
            NVIC_SetPendingIRQ(WASP_HANG_IRQn);
            return;
        }
        if (silent > WASP_WDT_GRACE_MS && !wasp_wdt_thrown) {
            wasp_wdt_thrown = true;
            NVIC_SetPendingIRQ(WASP_HANG_IRQn);
        }
    }
    nrf_wdt_reload_request_set(NRF_WDT, NRF_WDT_RR0);
}

// --- hang report ------------------------------------------------------------
//
// The watchdog's TIMEOUT interrupt fires two 32 kHz cycles before it resets
// the watch. Its handler records the code it interrupted at the bottom of the
// stack area, which neither the bootloader nor wasp-os ever uses, so the
// record survives the reset and the bootloader. The next boot reads it with
// waspnrf.hang_report().
//
// A fault that keeps recurring is recorded at the faulting instruction,
// since the port's HardFault_Handler returns to it. A watchdog reset without
// a record means that the interrupt could not run: the CPU was stuck in an
// interrupt of the same or higher priority.
//
// The watchdog also fires when the button is held down, as nothing feeds it
// then (see above): that is how a long press gets to the bootloader. The
// record says whether the button was down, since the pc looks the same
// either way: an idle watch sleeps inside the SoftDevice.
//
// After a watchdog reset the bootloader waits in recovery mode for an update
// for as long as the battery lasts, with the heart rate sensor still on if
// it was: only wasp-os switches it off. So unless the button is held down,
// which asks for recovery mode, a hang restarts the watch instead, with the
// same record, and the bootloader starts wasp-os again. That must happen
// while the watchdog is still being fed: it keeps running through a system
// reset, so a reset from its timeout interrupt ends in a watchdog reset
// anyway. A fatal error in MicroPython is handled the same way, with an
// xPSR of 0.

#define WASP_HANG_MAGIC      (0x484e4157)   // "WANH"

typedef struct {
    uint32_t magic;
    uint32_t pc;
    uint32_t lr;
    uint32_t xpsr;
    uint32_t since_alive;   // ms since the last waspnrf.alive()
    uint32_t button;        // the button was held down: a long press, not a hang
} wasp_hang_t;

extern uint32_t _heap_end;
#define wasp_hang ((volatile wasp_hang_t *)&_heap_end)

static void wasp_hang_record(uint32_t pc, uint32_t lr, uint32_t xpsr) {
    wasp_hang->pc = pc;
    wasp_hang->lr = lr;
    wasp_hang->xpsr = xpsr;
    wasp_hang->since_alive = wasp_wdt_armed ?
        mp_hal_ticks_ms() - wasp_wdt_last_alive : 0;
    wasp_hang->button = nrf_gpio_pin_read(WASP_WDT_BUTTON);
    wasp_hang->magic = WASP_HANG_MAGIC;
}

static void MP_NORETURN wasp_hang_restart(void) {
    if (!wasp_hang->button) {
        NVIC_SystemReset();
    }
    for (;;) {
        // Nothing feeds the watchdog: the reset into recovery mode follows
    }
}

// Not static, so that the names in the naked handlers survive LTO
__attribute__((used)) void wasp_wdt_timeout(const uint32_t *frame) {
    // The exception frame: r0-r3, r12, lr, pc, xpsr
    wasp_hang_record(frame[6], frame[5], frame[7]);
    for (;;) {
        // The reset follows
    }
}

__attribute__((used)) void wasp_hang_swi(const uint32_t *frame) {
    if (wasp_wdt_restart) {
        wasp_hang_record(frame[6], frame[5], frame[7]);
        wasp_hang_restart();
    }
    wasp_hang_throw();
}

// The port's own version is an endless loop, left to the watchdog
void MP_NORETURN __fatal_error(const char *msg) {
    (void)msg;
    wasp_hang_record((uint32_t)__builtin_return_address(0), 0, 0);
    wasp_hang_restart();
}

__attribute__((naked)) void SWI3_EGU3_IRQHandler(void) {
    __asm volatile (
        "tst lr, #4\n"
        "ite eq\n"
        "mrseq r0, msp\n"
        "mrsne r0, psp\n"
        "b wasp_hang_swi\n"
        );
}

__attribute__((naked)) void WDT_IRQHandler(void) {
    __asm volatile (
        "tst lr, #4\n"
        "ite eq\n"
        "mrseq r0, msp\n"
        "mrsne r0, psp\n"
        "b wasp_wdt_timeout\n"
        );
}

// --- bootloader version -----------------------------------------------------
//
// The bootloader leaves its version in TIMER2's CC[0] as 0xMMmmpp (only the
// release, from the git tag), saved here before anything can reuse the timer.
// The full version is in its flash as text, as the firmware revision of its
// Device Information Service: "<git describe> <SoftDevice> <SD version>".

static uint32_t wasp_bootloader_release;

// The full version string, or just the release if it cannot be found
static mp_obj_t waspnrf_bootloader_version(void) {
    uint32_t release = wasp_bootloader_release;
    if (release == 0 || release > 0xffffff) {
        return mp_const_none;
    }
    char prefix[16];
    size_t n = snprintf(prefix, sizeof(prefix), "%u.%u.%u", (unsigned)(release >> 16),
        (unsigned)(release >> 8 & 0xff), (unsigned)(release & 0xff));

    const char *start = (const char *)NRF_UICR->NRFFW[0];
    const char *end = (const char *)(NRF_FICR->CODEPAGESIZE * NRF_FICR->CODESIZE);
    if (start >= end) {
        start = end;
    }
    for (const char *p = start + 1; p + n < end; p++) {
        if (p[-1] != '\0' || memcmp(p, prefix, n) != 0) {
            continue;
        }
        // Up to the terminating NUL: printable, with exactly two spaces
        size_t len = 0, spaces = 0;
        while (p + len < end && len < 64 && p[len] >= ' ' && p[len] <= '~') {
            spaces += p[len++] == ' ';
        }
        if (p + len < end && p[len] == '\0' && spaces == 2) {
            return mp_obj_new_str(p, len);
        }
    }
    return mp_obj_new_str(prefix, n);
}
static MP_DEFINE_CONST_FUN_OBJ_0(waspnrf_bootloader_version_obj, waspnrf_bootloader_version);

// The bootloader stops the LFCLK right before jumping to us, and MicroPython
// starts it again in rtc1_init_time_ticks(). nRF52832 anomaly 132: a start
// issued 66..138us after a stop can leave the clock dead, which freezes
// time.ticks_ms() and makes every delay loop spin forever. Bring the clock up
// here with safe timing and bounded waits so the port finds it running.
static void wasp_start_lfclk(void) {
    uint32_t guard = 100000;
    while (nrf_clock_lf_is_running(NRF_CLOCK) && guard--) {
    }
    nrfx_coredep_delay_us(250);
    nrf_clock_lf_src_set(NRF_CLOCK, NRF_CLOCK_LFCLK_XTAL);
    nrf_clock_task_trigger(NRF_CLOCK, NRF_CLOCK_TASK_LFCLKSTART);
    guard = 1000000;
    while (!nrf_clock_lf_is_running(NRF_CLOCK) && guard--) {
    }
}

void wasp_early_init(void) {
    wasp_bootloader_release = NRF_TIMER2->CC[0];
    wasp_start_lfclk();

    // Boot probe: backlight dim (BL_LO=P14 active low) as early as possible.
    // watch.py switches it to bright as its first action, and the normal
    // backlight handling takes over after the display is initialised.
    nrf_gpio_cfg_output(22); nrf_gpio_pin_set(22);   // BL_MID off
    nrf_gpio_cfg_output(23); nrf_gpio_pin_set(23);   // BL_HI off
    nrf_gpio_cfg_output(14); nrf_gpio_pin_clear(14); // BL_LO on

#if WASP_WDT_BUTTON_EN >= 0
    nrf_gpio_cfg_output(WASP_WDT_BUTTON_EN);
    nrf_gpio_pin_set(WASP_WDT_BUTTON_EN);
#endif
    nrf_gpio_cfg_input(WASP_WDT_BUTTON, NRF_GPIO_PIN_NOPULL);

    // Feed straight away: the bootloader may have used up most of the 5
    // seconds already (e.g. drawing the splash screen). From here watch.py's
    // RTC callback, set up as the very first thing it does, takes over.
    wasp_wdt_feed();

    // The highest priority the SoftDevice leaves to the application, so the
    // hang report also covers hangs in other interrupts
    nrf_wdt_int_enable(NRF_WDT, NRF_WDT_INT_TIMEOUT_MASK);
    NVIC_SetPriority(WDT_IRQn, 2);
    NVIC_EnableIRQ(WDT_IRQn);
    // The lowest priority, so that it runs after the RTC callback returns
    NVIC_SetPriority(WASP_HANG_IRQn, 7);
    NVIC_EnableIRQ(WASP_HANG_IRQn);
}

// --- machine.bootloader() -------------------------------------------------

void wasp_enter_bootloader(void) {
    const uint32_t DFU_MAGIC_OTA_RESET = 0xa8;
    NRF_POWER->GPREGRET = DFU_MAGIC_OTA_RESET;
    NVIC_SystemReset();
}

// --- power off ------------------------------------------------------------
//
// System OFF, the nRF52's deepest sleep, from which only a pin can wake it:
// waking up is a reset. The section of RAM that holds the bootloader's
// pnvram (the clock and the step count, at 0x200039c0) is kept, so the
// clock goes on from the time it was switched off. All the other RAM is
// lost.

#define WASP_PNVRAM_RAM      (1)    // RAM[1].S1 is 0x20003000..0x20003fff

static void MP_NORETURN wasp_power_off(uint32_t wake_pin) {
    // Wake only on the given pin going low, not on pins that MicroPython
    // set up to sense for interrupts
    for (uint32_t pin = 0; pin < 32; pin++) {
        nrf_gpio_cfg_sense_set(pin, NRF_GPIO_PIN_NOSENSE);
    }
    nrf_gpio_cfg_sense_input(wake_pin, NRF_GPIO_PIN_NOPULL, NRF_GPIO_PIN_SENSE_LOW);

#if BLUETOOTH_SD
    uint8_t sd_enabled = 0;
    sd_softdevice_is_enabled(&sd_enabled);
    if (sd_enabled) {
        sd_power_ram_power_set(WASP_PNVRAM_RAM, POWER_RAM_POWER_S1RETENTION_Msk);
        sd_power_system_off();
    }
#endif
    NRF_POWER->RAM[WASP_PNVRAM_RAM].POWERSET = POWER_RAM_POWER_S1RETENTION_Msk;
    NRF_POWER->SYSTEMOFF = 1;
    for (;;) {
        // In a debug session System OFF is only emulated
    }
}

// --- waspnrf module -------------------------------------------------------

// Without the BLE console these simply report "not connected" so that the
// board glue can be frozen unchanged.
static mp_obj_t waspnrf_uart_connected(void) {
#if MICROPY_PY_BLE_NUS
    return mp_obj_new_bool(ble_uart_connected());
#else
    return mp_const_false;
#endif
}
static MP_DEFINE_CONST_FUN_OBJ_0(waspnrf_uart_connected_obj, waspnrf_uart_connected);

static mp_obj_t waspnrf_uart_enabled(void) {
#if MICROPY_PY_BLE_NUS
    return mp_obj_new_bool(ble_uart_enabled());
#else
    return mp_const_false;
#endif
}
static MP_DEFINE_CONST_FUN_OBJ_0(waspnrf_uart_enabled_obj, waspnrf_uart_enabled);

// uart_advertise([on]): whether hosts can find and connect to the
// console. Switching it off stops advertising and hangs up.
static mp_obj_t waspnrf_uart_advertise(size_t n_args, const mp_obj_t *args) {
#if MICROPY_PY_BLE_NUS
    if (n_args) {
        ble_uart_advertising_set(mp_obj_is_true(args[0]));
    }
    return mp_obj_new_bool(ble_uart_advertising());
#else
    return mp_const_false;
#endif
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(waspnrf_uart_advertise_obj, 0, 1, waspnrf_uart_advertise);

// power_off(pin): switch the watch off until the pin goes low
static mp_obj_t waspnrf_power_off(mp_obj_t pin) {
    wasp_power_off(pin_find(pin)->pin);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(waspnrf_power_off_obj, waspnrf_power_off);

static mp_obj_t waspnrf_alive(void) {
    if (MP_STATE_VM(wasp_hang_exc) == MP_OBJ_NULL) {
        MP_STATE_VM(wasp_hang_exc) = mp_obj_new_exception_msg(&mp_type_Hang,
            MP_ERROR_TEXT("the system manager did not run for 5 s"));
    }
    wasp_wdt_last_alive = mp_hal_ticks_ms();
    wasp_wdt_thrown = false;
    wasp_wdt_armed = true;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(waspnrf_alive_obj, waspnrf_alive);

static mp_obj_t waspnrf_feed(void) {
    wasp_wdt_feed();
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(waspnrf_feed_obj, waspnrf_feed);

static mp_obj_t waspnrf_enter_ota_dfu(void) {
    wasp_enter_bootloader();
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(waspnrf_enter_ota_dfu_obj, waspnrf_enter_ota_dfu);

// (pc, lr, xpsr, ms since alive) of the code that hung before the last
// watchdog reset, or None. Clears the record.
static mp_obj_t waspnrf_hang_report(void) {
    if (wasp_hang->magic != WASP_HANG_MAGIC) {
        return mp_const_none;
    }
    mp_obj_t items[] = {
        mp_obj_new_int_from_uint(wasp_hang->pc),
        mp_obj_new_int_from_uint(wasp_hang->lr),
        mp_obj_new_int_from_uint(wasp_hang->xpsr),
        mp_obj_new_int_from_uint(wasp_hang->since_alive),
        mp_obj_new_bool(wasp_hang->button),
    };
    wasp_hang->magic = 0;
    return mp_obj_new_tuple(5, items);
}
static MP_DEFINE_CONST_FUN_OBJ_0(waspnrf_hang_report_obj, waspnrf_hang_report);

// The watch's own Bluetooth address, such as 'C4:F2:A9:0B:7E:11', or None
// without a Bluetooth stack. Raises OSError if the SoftDevice cannot tell.
static mp_obj_t waspnrf_ble_address(void) {
#if MICROPY_PY_BLE_NUS
    ble_drv_addr_t addr;
    ble_drv_address_get(&addr);
    char text[18];
    snprintf(text, sizeof(text), "%02X:%02X:%02X:%02X:%02X:%02X",
        addr.addr[5], addr.addr[4], addr.addr[3],
        addr.addr[2], addr.addr[1], addr.addr[0]);
    return mp_obj_new_str(text, 17);
#else
    return mp_const_none;
#endif
}
static MP_DEFINE_CONST_FUN_OBJ_0(waspnrf_ble_address_obj, waspnrf_ble_address);

static const mp_rom_map_elem_t waspnrf_module_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_waspnrf) },
    { MP_ROM_QSTR(MP_QSTR_uart_connected), MP_ROM_PTR(&waspnrf_uart_connected_obj) },
    { MP_ROM_QSTR(MP_QSTR_uart_enabled), MP_ROM_PTR(&waspnrf_uart_enabled_obj) },
    { MP_ROM_QSTR(MP_QSTR_uart_advertise), MP_ROM_PTR(&waspnrf_uart_advertise_obj) },
    { MP_ROM_QSTR(MP_QSTR_enter_ota_dfu), MP_ROM_PTR(&waspnrf_enter_ota_dfu_obj) },
    { MP_ROM_QSTR(MP_QSTR_power_off), MP_ROM_PTR(&waspnrf_power_off_obj) },
    { MP_ROM_QSTR(MP_QSTR_alive), MP_ROM_PTR(&waspnrf_alive_obj) },
    { MP_ROM_QSTR(MP_QSTR_Hang), MP_ROM_PTR(&mp_type_Hang) },
    { MP_ROM_QSTR(MP_QSTR_feed), MP_ROM_PTR(&waspnrf_feed_obj) },
    { MP_ROM_QSTR(MP_QSTR_hang_report), MP_ROM_PTR(&waspnrf_hang_report_obj) },
    { MP_ROM_QSTR(MP_QSTR_ble_address), MP_ROM_PTR(&waspnrf_ble_address_obj) },
    { MP_ROM_QSTR(MP_QSTR_bootloader_version), MP_ROM_PTR(&waspnrf_bootloader_version_obj) },
};
static MP_DEFINE_CONST_DICT(waspnrf_module_globals, waspnrf_module_globals_table);

const mp_obj_module_t mp_module_waspnrf = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&waspnrf_module_globals,
};

MP_REGISTER_MODULE(MP_QSTR_waspnrf, mp_module_waspnrf);

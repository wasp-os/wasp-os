// SPDX-License-Identifier: LGPL-3.0-or-later
// Copyright (C) 2020 Daniel Thompson
//
// MicroPython board configuration shared by the nRF52832 watches: each
// board's mpconfigboard.h sets its name and pins, then includes this.

#define MICROPY_HW_MCU_NAME         "NRF52832"
#define MICROPY_HW_UART1_HWFC       (0)

// The console is the Nordic UART Service (BLE); no wired UART REPL.
#define MICROPY_PY_BLE_NUS          (1)
#define MICROPY_PY_MACHINE_UART     (0)
// The watch is never a Bluetooth central: one link is all it needs
#define MICROPY_PY_UBLUEPY_CENTRAL  (0)
// Gadgetbridge writes without flow control; fills the slack below PNVRAM,
// less the room the iPhone client takes
#define MICROPY_HW_NUS_RX_BUFFER_SIZE (896)
// The console takes only links encrypted after pairing with a PIN
#define MICROPY_HW_NUS_SECURE       (1)
// iPhone notifications, time and music (ANCS, CTS and AMS)
#define MICROPY_PY_BLE_ANCS         (1)

#define MICROPY_PY_MACHINE_HW_PWM   (1)
#define MICROPY_PY_MACHINE_TIMER_NRF (1)
#define MICROPY_PY_MACHINE_RTCOUNTER (1)
#define MICROPY_PY_MACHINE_I2C      (1)
#define MICROPY_PY_MACHINE_ADC      (1)
#define MICROPY_PY_MACHINE_TEMP     (1)
#define MICROPY_HW_ENABLE_RNG       (1)

// wasp-os relies on micropython.schedule() to run application code outside
// interrupt context (see wasp.py Manager._schedule/_work). Upstream only
// forces MICROPY_ENABLE_SCHEDULER on for boards with USB device support;
// the PineTime has none, so it must be requested explicitly here, or it
// silently falls back to the ROM-level default (off, for nRF52832 without
// USB) and every call to micropython.schedule() raises AttributeError.
#define MICROPY_ENABLE_SCHEDULER    (1)
#define MICROPY_SCHEDULER_STATIC_NODES (1)

#define MICROPY_HW_HAS_LED          (0)
#define MICROPY_HW_LED_COUNT        (0)
#define MICROPY_HW_LED_PULLUP       (0)

// Features wasp-os relies on that sit above the default nrf52832 level
#define MICROPY_EMIT_THUMB          (1)
#define MICROPY_PY_JSON             (1)
#define MICROPY_PY_SYS_STDFILES     (1)
#define MICROPY_PY_BUILTINS_INPUT   (1)
#define MICROPY_PY_TIME_GMTIME_LOCALTIME_MKTIME (1)
#define MICROPY_PY_TIME_TIME_TIME_NS (1)
#define MICROPY_PY_TIME_INCLUDEFILE "wasp_modtime.c"

// Left out for flash, as wasp-os does not use them: @micropython.asm_thumb
// (viper and native still work) and complex numbers
#define MICROPY_EMIT_INLINE_THUMB   (0)
#define MICROPY_PY_BUILTINS_COMPLEX (0)
#define MICROPY_PY_BUILTINS_FROZENSET (0)
// The short help, without the nRF boards' pins and LEDs
#define MICROPY_PY_BUILTINS_HELP_TEXT mp_help_default_text

// The filesystem lives on the external SPI NOR flash (LittleFS2), mounted
// from watch.py. Do not carve an internal flash filesystem. The ROMFS at the
// top of the application flash holds the wasp.toml apps (see nrf52832.ld).
#define MICROPY_MBFS                (0)
#define MICROPY_VFS                 (1)
#define MICROPY_HW_ENABLE_INTERNAL_FLASH_STORAGE (0)
#define MICROPY_VFS_ROM             (1)

// machine.bootloader() -> reboot into the wasp-bootloader OTA DFU mode
void wasp_enter_bootloader(void);
#define MICROPY_BOARD_ENTER_BOOTLOADER(nargs, args) wasp_enter_bootloader()

// Feed the bootloader's watchdog from a timer interrupt (waspnrf module)
void wasp_early_init(void);
#define MICROPY_BOARD_EARLY_INIT() wasp_early_init()

// Deliver a pending exception (the watchdog's Hang) inside a scheduled
// callback too: there the scheduler is locked and the VM's own check at a
// branch looks only at the scheduler's state.
#define MICROPY_VM_HOOK_LOOP \
    if (MP_STATE_THREAD(mp_pending_exception) != MP_OBJ_NULL) { \
        MARK_EXC_IP_SELECTIVE(); \
        mp_handle_pending(MP_HANDLE_PENDING_CALLBACKS_AND_EXCEPTIONS); \
    }

// SPI0 config
#define MICROPY_HW_SPI0_NAME        "SPI0"
#define MICROPY_HW_SPI0_SCK         (2)
#define MICROPY_HW_SPI0_MOSI        (3)
#define MICROPY_HW_SPI0_MISO        (4)

#define MICROPY_HW_PWM0_NAME        "PWM0"
#define MICROPY_HW_PWM1_NAME        "PWM1"
#define MICROPY_HW_PWM2_NAME        "PWM2"

#define HELP_TEXT_BOARD_LED         ""

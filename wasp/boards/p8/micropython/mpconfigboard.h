// SPDX-License-Identifier: LGPL-3.0-or-later
// Copyright (C) 2020 Daniel Thompson
//
// MicroPython board configuration for the Colmi P8.

#define MICROPY_HW_BOARD_NAME       "COLMI P8"

// The name the console advertises: Gadgetbridge recognises a wasp-os
// watch by it, so it must stay "P8"
#define MICROPY_PY_BLUETOOTH_DEFAULT_GAP_NAME "P8"

// The button, read by the watchdog feeder (waspnrf): active high, with
// no enable pin
#define WASP_WDT_BUTTON             (17)
#define WASP_WDT_BUTTON_EN          (-1)

// UART config (not connected)
#define MICROPY_HW_UART1_RX         (15)
#define MICROPY_HW_UART1_TX         (11)

#include "../../nrf52832/mpconfigboard_common.h"

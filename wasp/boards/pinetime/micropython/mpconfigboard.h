// SPDX-License-Identifier: LGPL-3.0-or-later
// Copyright (C) 2020 Daniel Thompson
//
// MicroPython board configuration for the Pine64 PineTime.

#define MICROPY_HW_BOARD_NAME       "Pine64 PineTime"

// The name the console advertises: Gadgetbridge recognises a wasp-os
// watch by it, so it must stay "PineTime"
#define MICROPY_PY_BLUETOOTH_DEFAULT_GAP_NAME "PineTime"

// The button, read by the watchdog feeder (waspnrf): active high, and
// only readable with the enable pin driven high
#define WASP_WDT_BUTTON             (13)
#define WASP_WDT_BUTTON_EN          (15)

// UART config (not connected on production units)
#define MICROPY_HW_UART1_RX         (17)
#define MICROPY_HW_UART1_TX         (11)

#include "../../nrf52832/mpconfigboard_common.h"

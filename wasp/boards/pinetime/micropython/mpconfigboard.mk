# MicroPython board definition for the Pine64 PineTime: the shared nRF52832 one
BOARD_COMMON = $(BOARD_DIR)/../../nrf52832
include $(BOARD_COMMON)/common.mk

# Pair with LE Secure Connections (P-256 from micro-ecc, about 4 KB)
MICROPY_BLE_LESC = 1

# MicroPython board definition shared by the nRF52832 watches, used
# out-of-tree via BOARD_DIR=... so that no patches to the micropython
# submodule are required. Each board's mpconfigboard.mk includes it.
MCU_SERIES = m4
MCU_VARIANT = nrf52
MCU_SUB_VARIANT = nrf52832
SOFTDEV_VERSION = 6.1.1

# Use the SoftDevice from the bootloader, the one that is flashed, rather
# than a separate download into the micropython tree
SOFTDEV_DIR = $(abspath $(BOARD_COMMON)/../../../bootloader/lib/softdevice/s132_nrf52_$(SOFTDEV_VERSION))
override SOFTDEV_HEX_PATH := $(SOFTDEV_DIR)
INC += -I$(SOFTDEV_DIR)/s132_nrf52_$(SOFTDEV_VERSION)_API/include
INC += -I$(SOFTDEV_DIR)/s132_nrf52_$(SOFTDEV_VERSION)_API/include/nrf52

NRF_DEFINES += -DNRF52832_XXAA

MICROPY_VFS_LFS2 = 1

# Pair with LE Secure Connections (P-256 from micro-ecc, about 4 KB)
MICROPY_BLE_LESC = 1

# wasp-os has its own scheduler: no asyncio (nor the select module it needs)
MICROPY_PY_ASYNCIO = 0

# The full linker script list: sdram.ld runs after the SoftDevice script
# to shrink the RAM reserved for it, and heap.ld after the port's memory.ld
# to start the heap above the PNVRAM (see both files).
LD_FILE = $(BOARD_COMMON)/nrf52832.ld boards/s132_$(SOFTDEV_VERSION).ld $(BOARD_COMMON)/sdram.ld boards/memory.ld $(BOARD_COMMON)/heap.ld boards/common.ld

# wasp-os freezes @micropython.native and @micropython.viper code, so
# mpy-cross must know the target architecture.
MPY_CROSS_FLAGS += -march=armv7m

# Make port/wasp_modtime.c findable for MICROPY_PY_TIME_INCLUDEFILE (kept out of
# the board dir root because the nrf Makefile compiles every *.c found there)
INC += -I$(BOARD_COMMON)/port

# Drop the C functions nothing calls (lib/libm's erf and lgamma, for one):
# LTO alone keeps them
CFLAGS += -ffunction-sections -fdata-sections
LDFLAGS += -Wl,--gc-sections

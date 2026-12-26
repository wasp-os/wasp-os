
PYTHON ?= python3
PYTEST ?= $(PYTHON) -m pytest

# Some toolchains, such as one built with Gentoo's crossdev, enable fortify
# and the stack protector by default. The firmware does not support them, so
# switch them off for every toolchain.
HARDENING_OFF = -U_FORTIFY_SOURCE -D_FORTIFY_SOURCE=0 -fno-stack-protector

# The firmware is built against picolibc.
LIBC_FLAGS = --specs=picolibc.specs

all : bootloader reloader micropython

# If BOARD is undefined then set it up so that expanding it issues an
# error. That ensures that rules that expand BOARD will be automatically
# disabled (and give a useful error message) but it creates an additional
# problem which is that we must never unconditionally expand BOARD.
# We workaround this by using BOARD_SAFE for every unconditional
# expansion.
ifdef BOARD
BOARD_SAFE = $(BOARD)
endif
BOARD ?= $(error Please set BOARD=)
VERSION ?= $(patsubst v%,%,$(shell git describe --tags --always --dirty))
# Package names carry the board and version, e.g. wasp-os-pinetime-0.5.zip
PKG = $(BOARD)-$(VERSION)

clean :
	$(RM) -r \
		bootloader/_build-$(BOARD)_nrf52832 \
		reloader/build-$(BOARD) reloader/src/boards/$(BOARD)/bootloader.h \
		micropython/mpy-cross/build \
		micropython/ports/nrf/build-$(BOARD)-s132 \
		apps/*.mpy \
		build-$(BOARD) build-sim \
		wasp/boards/$(BOARD)/watch.py \
		wasp/apps/user \
		wasp/boards/manifest_user_apps.py \
		wasp/appregistry.py \
		wasp/version.py
	find . -type f -name '*.py[co]' -delete -o -type d -name __pycache__ -delete

# Avoid a recursive update... it grabs far too much
submodules :
	git submodule update --init
	(cd bootloader; git submodule update --init)
	(cd micropython/ports/nrf; $(MAKE) MICROPY_BLE_LESC=1 submodules)
	(cd reloader; git submodule update --init)
	(cd wasp/modules/bma42x-upy; git submodule update --init)

# Fail early if a submodule is missing: a build without bma42x-upy still
# succeeds, it just has no step counter
check-submodules :
	@if git submodule status | grep '^-' || \
	   { git -C bootloader submodule status; \
	     git -C reloader submodule status; \
	     git -C wasp/modules/bma42x-upy submodule status; \
	     git -C micropython submodule status \
	         lib/CMSIS_6 lib/micro-ecc lib/micropython-lib lib/nrfx lib/tinyusb; \
	   } | grep '^-'; then \
		echo 'Submodules are missing, run "make submodules" first'; \
		false; \
	fi

bootloader: check-submodules build-$(BOARD_SAFE)
	$(RM) bootloader/_build-$(BOARD)_nrf52832//$(BOARD)_nrf52832_bootloader-*-nosd.hex \
		build-$(BOARD)/bootloader-daflasher*.zip
	$(MAKE) -C bootloader/ BOARD=$(BOARD)_nrf52832 all genhex
	hexmerge.py \
		bootloader/_build-$(BOARD)_nrf52832/$(BOARD)_nrf52832_bootloader-*-nosd.hex \
		bootloader/lib/softdevice/s132_nrf52_6.1.1/s132_nrf52_6.1.1_softdevice.hex \
		-o build-$(BOARD)/bootloader.hex
	$(PYTHON) tools/hex2c.py build-$(BOARD)/bootloader.hex > \
		reloader/src/boards/$(BOARD)/bootloader.h
	$(PYTHON) -m nordicsemi dfu genpkg \
		--bootloader bootloader/_build-$(BOARD)_nrf52832//$(BOARD)_nrf52832_bootloader-*-nosd.hex \
		--softdevice bootloader/lib/softdevice/s132_nrf52_6.1.1/s132_nrf52_6.1.1_softdevice.hex \
		build-$(BOARD)/bootloader-daflasher-$(PKG).zip
	$(PYTHON) tools/tagpkg.py $(BOARD) $(VERSION) build-$(BOARD)/bootloader-daflasher-$(PKG).zip

reloader: check-submodules bootloader build-$(BOARD_SAFE)
	$(MAKE) -C reloader/ BOARD=$(BOARD)
	$(RM) build-$(BOARD)/reloader*.zip
	for f in reloader/build-$(BOARD)/reloader*.zip; do \
		cp $$f build-$(BOARD)/$$(basename $$f .zip)-$(PKG).zip || exit 1; \
	done
	$(PYTHON) tools/tagpkg.py $(BOARD) $(VERSION) build-$(BOARD)/reloader*.zip

wasp/boards/$(BOARD_SAFE)/watch.py : wasp/boards/$(BOARD_SAFE)/watch.py.in wasp/boards/nrf52832/bluetooth.py wasp/boards/nrf52832/romfs.py
	(cd wasp; ../tools/preprocess.py boards/$(BOARD)/watch.py.in > boards/$(BOARD)/watch.py) \
		|| ($(RM) wasp/boards/$(BOARD)/watch.py; false)

micropython/mpy-cross/build/mpy-cross:
	$(MAKE) -C micropython/mpy-cross

micropython: check-submodules build-$(BOARD_SAFE) wasp/boards/manifest_user_apps.py wasp/version.py wasp/boards/$(BOARD_SAFE)/watch.py micropython/mpy-cross/build/mpy-cross
	$(RM) micropython/ports/nrf/build-$(BOARD)-s132/frozen_content.c
	$(MAKE) -C micropython/ports/nrf \
		BOARD=$(BOARD) SD=s132 \
		BOARD_DIR=$(CURDIR)/wasp/boards/$(BOARD)/micropython \
		FROZEN_MANIFEST=$(CURDIR)/wasp/boards/$(BOARD)/manifest.py \
		USER_C_MODULES=$(CURDIR)/wasp/modules \
		CFLAGS_EXTRA="$(LIBC_FLAGS) $(HARDENING_OFF) $(CFLAGS_EXTRA)"
	$(RM) build-$(BOARD)/wasp-os-*.zip build-$(BOARD)/wasp-os-apps-*.json build-$(BOARD)/micropython.zip
	$(MAKE) romfs
	$(PYTHON) -m nordicsemi dfu genpkg \
		--dev-type 0x0052 \
		--application build-$(BOARD)/firmware-romfs.hex \
		build-$(BOARD)/wasp-os-$(PKG).zip
	$(PYTHON) tools/tagpkg.py $(BOARD) $(VERSION) build-$(BOARD)/wasp-os-$(PKG).zip

# The ROMFS image with the wasp.toml apps, at the address and of the size
# the linker script gives it. wasptool romfs writes it on its own; the
# firmware package carries it too, so that an update installs both. And
# the catalogue of all apps and watch faces, from which wasptool apps and
# the companion site build an image of the apps a user picks.
ROMFS_ELF = micropython/ports/nrf/build-$(BOARD)-s132/firmware.elf
ROMFS_SYM = $$(arm-none-eabi-nm $(ROMFS_ELF) | sed -n 's/ A _micropy_hw_romfs_part0_$(1)$$//p')
romfs: build-$(BOARD_SAFE) wasp/boards/manifest_user_apps.py wasp/version.py micropython/mpy-cross/build/mpy-cross
	$(PYTHON) tools/mkromfs.py image \
		--mpy-cross micropython/mpy-cross/build/mpy-cross \
		--version "$(VERSION)" --builtin clock \
		--start 0x$(call ROMFS_SYM,start) --size 0x$(call ROMFS_SYM,size) \
		--firmware micropython/ports/nrf/build-$(BOARD)-s132/firmware.hex \
		--hex build-$(BOARD)/firmware-romfs.hex -o build-$(BOARD)/romfs.img \
		--registry wasp/apps/user/apps.json \
		$(USER_APP_SOURCES)
	$(PYTHON) tools/mkromfs.py catalog \
		--mpy-cross micropython/mpy-cross/build/mpy-cross \
		--version "$(VERSION)" --builtin clock --size 0x$(call ROMFS_SYM,size) \
		-o build-$(BOARD)/wasp-os-apps-$(VERSION).json \
		$(filter-out apps/template.py,$(wildcard apps/*.py watch_faces/*.py))

# The apps and watch faces wasp.toml selects, for the firmware and its ROMFS
# image. All apps are copied into wasp/apps/user for the simulator, so an
# edited one must be copied again.
USER_APP_SOURCES = $(shell sed -n "s/^file *= *['\"]\([^'\"]*\)['\"].*/\1/p" wasp.toml)

wasp/boards/manifest_user_apps.py: wasp.toml tools/configure_wasp_apps.py $(wildcard apps/*.py watch_faces/*.py)
	$(RM) -r \
		wasp/apps/user \
		wasp/boards/manifest_user_apps.py \
		wasp/appregistry.py \
		wasp/boards/simulator/appregistry.py
	mkdir -p wasp/apps/user
	$(PYTHON) tools/configure_wasp_apps.py wasp.toml

# The version the watch reports (see the About app). Rewritten only when it
# changes, so the simulator and the docs don't see a new file every time.
wasp/version.py: FORCE
	@echo "VERSION = '$(VERSION)'" > $@.tmp
	@if cmp -s $@.tmp $@; then $(RM) $@.tmp; else mv $@.tmp $@; fi

.PHONY: FORCE
FORCE:

build-$(BOARD_SAFE):
	mkdir -p build-$(BOARD)

dfu:
	$(PYTHON) -m nordicsemi dfu serial --package build-$(BOARD)/wasp-os-$(PKG).zip --port /dev/ttyACM0

flash:
	pyocd erase -t nrf52 --mass
	pyocd flash -t nrf52 bootloader.hex

debug:
	arm-none-eabi-gdb \
		bootloader/_build-$(BOARD)_nrf52832/$(BOARD)_nrf52832_bootloader-*-nosd.out \
		-ex "target extended-remote /dev/ttyACM0" \
		-ex "monitor swdp_scan" \
		-ex "attach 1" \
		-ex "load"

apps/%.mpy: apps/%.py micropython/mpy-cross/build/mpy-cross
	./micropython/mpy-cross/build/mpy-cross -march=armv7m $<
APPS_PY=$(wildcard apps/*.py)
APPS_MPY=$(APPS_PY:%.py=%.mpy)
.PHONY: apps
apps: $(APPS_MPY)

docs: wasp/boards/manifest_user_apps.py wasp/version.py
	$(RM) -rf docs/build/html/*
	$(MAKE) -C docs html
	touch docs/build/html/.nojekyll

sim: wasp/boards/manifest_user_apps.py wasp/version.py
	PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=.:wasp/boards/simulator:wasp \
	$(PYTHON) -i wasp/boards/simulator/main.py

# The simulator in a web browser, in build-browser/ or OUT: serve that
# directory and open it. MICROPYTHON is a directory with micropython.mjs and
# micropython.wasm to serve with it; without it the page loads MicroPython
# from the npm CDN.
browser: wasp/boards/manifest_user_apps.py wasp/version.py
	$(PYTHON) tools/browser.py $(if $(OUT),--out $(OUT)) \
		$(if $(MICROPYTHON),--micropython $(MICROPYTHON))

ifeq ("$(origin K)", "command line")
  PYTEST_RESTRICT = -k '$(K)'
endif

check: wasp/boards/manifest_user_apps.py wasp/version.py
	PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=.:wasp/boards/simulator:wasp:wasp/apps/system \
	$(PYTEST) -v -W ignore $(PYTEST_RESTRICT) wasp/boards/simulator


.PHONY: bootloader reloader docs micropython romfs check-submodules browser

dist: DIST=../wasp-os-$(VERSION)
dist: pinetime p8
pinetime : mrproper
mrproper :
	$(RM) -r \
		$(DIST) build-* \
		bootloader/_build-* \
		reloader/build-* \
		reloader/src/boards/*/bootloader.h \
		micropython/mpy-cross/build \
		micropython/ports/nrf/build-*
# Boards share mpy-cross and generated files, so build them one at a time
.NOTPARALLEL:

pinetime p8:
	$(RM) wasp/boards/$@/watch.py
	$(MAKE) BOARD=$@ all
dist: docs
	mkdir -p $(DIST)/docs
	cp COPYING COPYING.LGPL README.rst $(DIST)
	cp -r docs/build/html/* $(DIST)/docs
	cp -r build-*/ $(DIST)
	cp -r tools/ $(DIST)
	(cd $(DIST); ln -s docs/_images/ res)
	find $(DIST) -name __pycache__ | xargs $(RM) -r
	tar -C .. -zcf $(DIST).tar.gz $(notdir $(DIST))
	(cd ..; zip -9r $(DIST).zip $(notdir $(DIST)))

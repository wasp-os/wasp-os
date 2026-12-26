# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2020 Daniel Thompson

import os, sys

sys.path.append(os.path.dirname(os.getcwd()))
import manifest_240x240

freeze('.', 'watch.py', opt=3)
# The watch face for a watch without a ROMFS image, or with one for
# another firmware: as the top-level module 'clock' (see Manager.register)
freeze('../../../watch_faces', 'clock.py', opt=3)
# The wasp.toml apps go in the ROMFS image instead (see tools/mkromfs.py)
freeze('../..', manifest_240x240.manifest +
    (
        'boot.py',
        'draw565.py',
        'drivers/bma421.py',
        'drivers/battery.py',
        'drivers/cst816s.py',
        'drivers/hrs3300.py',
        'drivers/nor_flash.py',
        'drivers/nrf_rtc.py',
        'drivers/signal.py',
        'drivers/st7789.py',
        'drivers/vibrator.py',
        'ancs.py',
        'gadgetbridge.py',
        'pairing.py',
        'ppg.py',
        'shell.py',
        'wasp.py',
    ),
    opt=3
)

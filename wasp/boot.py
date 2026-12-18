# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2020 Daniel Thompson

import micropython
import sys

# Gadgetbridge opens with a Ctrl-C, which must not stop the boot halfway
micropython.kbd_intr(-1)

# Prefer frozen modules, as MicroPython did before 1.20: a /flash/apps
# directory must not hide the frozen apps package. Apps uploaded there
# import as top-level modules instead (see Manager.register).
sys.path.remove('.frozen')
sys.path.insert(0, '.frozen')
sys.path.append('apps')

import watch

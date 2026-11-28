# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Michiel W. Beijen

"""Where the simulator keeps its files.

On the watch the apps run in /flash and open their files, such as
``alarms.txt`` and ``logs/``, by relative name. The simulator stands in
for that with ``build-sim/flash`` and changes into it at start-up, so
the files land there rather than in the source tree.
"""

import os
import sys

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                     '..', '..', '..'))
FLASH = os.path.join(ROOT, 'build-sim', 'flash')

def enter_flash():
    """Change into the simulated /flash, keeping imports where they were."""
    sys.path[:] = [os.path.abspath(p) for p in sys.path]
    os.makedirs(FLASH, exist_ok=True)
    os.chdir(FLASH)

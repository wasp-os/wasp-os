#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Michiel W. Beijen

"""Add ``wasp-os.json`` with the board and version to DFU packages.

    tagpkg.py BOARD VERSION PACKAGE.zip...
"""

import json
import sys
import zipfile

TAG = 'wasp-os.json'


def tag(package, board, version):
    with zipfile.ZipFile(package) as z:
        if TAG in z.namelist():
            raise SystemExit(f'{package} is tagged already')
    with zipfile.ZipFile(package, 'a') as z:
        z.writestr(TAG, json.dumps({'board': board, 'version': version}))


if __name__ == '__main__':
    if len(sys.argv) < 4:
        raise SystemExit(__doc__)
    board, version = sys.argv[1:3]
    for package in sys.argv[3:]:
        tag(package, board, version)

# SPDX-License-Identifier: LGPL-3.0-or-later
"""Talk to a wasp-os smart watch over Bluetooth."""

# The one version is the one in pyproject.toml; this is what is installed.
from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version('wasptool')
except PackageNotFoundError:   # run from a checkout without installing
    __version__ = 'unknown'

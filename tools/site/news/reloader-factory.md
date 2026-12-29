title: Going back to InfiniTime: use wasp-reloader 1.0
date: 2026-12-29

If you want to go back from wasp-os to InfiniTime on a PineTime, use `reloader-factory-pinetime-1.0.zip` from [wasp-reloader 1.0](https://github.com/wasp-os/wasp-reloader/releases/tag/v1.0). The steps are on that page.

**Delete any older `reloader-factory` file you might have.** The one we released with wasp-os 0.5, and the ones in our builds between 0.4 and 0.5, damage InfiniTime while installing it. The watch then no longer starts. We're super sorry about that! We have removed these files from our site and from GitHub.

You don't have to do anything if you stay on wasp-os. Updating wasp-os, or installing it on a watch that runs InfiniTime, doesn't use this file.

If your watch no longer starts after flashing one of these files, it can't be repaired over Bluetooth, as far as we know. You need to open it and flash it with an SWD debugger.

Thanks to u/Disastrous-Till8373 for reporting this via Reddit and again sorry for not catching this before.

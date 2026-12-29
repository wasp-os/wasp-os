title: wasp-os 0.5
date: 2026-12-18

This is the first release since February 2021. It moves wasp-os to current MicroPython, fixes the hangs and restarts that 0.4 users ran into, and collects five years of contributed apps and watch faces.

**Don't flash `reloader-factory-pinetime-0.5.zip`, and delete it if you have it.** It damages InfiniTime while installing it, and the PineTime no longer starts. The `reloader-factory` files of our builds between 0.4 and 0.5 have the same bug. We removed them all on 28 December 2026. To go back to InfiniTime, use [wasp-reloader 1.0](https://github.com/wasp-os/wasp-reloader/releases/tag/v1.0) instead. The other files don't have this problem.

Wasp-os is firmware for hackable nRF52 smart watches, written in MicroPython. Version 0.5 runs on the Pine64 PineTime and the Colmi P8.

## Installing and updating

On a computer with Bluetooth:

    uvx wasptool update

This updates a watch that runs wasp-os. It also moves a PineTime from InfiniTime to wasp-os. Charge the watch fully first. The [installation guide](https://docs.wasp-os.org/install.html) covers Gadgetbridge, the P8 and other routes.

**Updating from 0.4 erases the files and settings on the watch**, because the file system has a new layout. Copy what you want to keep first, with `wasptool pull`. To go back to an older version later, use `wasptool ota --wipe <old package>`.

## PineTimes made since September 2024

These have InfiniTime bootloader 1.0.1 or later and a different flash chip. Going back to InfiniTime with the `reloader-factory.zip` from wasp-os 0.4 can leave them unable to start (#519). Don't use the one from this release either, see the warning at the top.

The newest PineTimes, with bootloader 1.0.2, also have a different display. On InfiniTime it could end up rotated; wasp-os 0.5 sets it up the way InfiniTime's fix does, so it should be fine, but we have not tried it on one yet. If you have one, please tell us how it goes!

## More reliable

- A watch that restarts near a phone with Gadgetbridge no longer gets stuck while starting (#386).
- Apps that hang end on the crash screen. If the whole system hangs, the watch restarts instead of waiting in its bootloader. The new About app shows where the last hang was.
- The clock keeps the right time over a restart.
- Settings, watch face, enabled apps, alarms and today's steps are kept over a restart and over updates.
- The watch switches itself off before the battery is completely flat.
- Apps have more memory, thanks to a new memory layout.
- Fixes for the vibration motor, a blank display, and swiping.

## New on the watch

- Watch faces: week clock (the new default), word clock, PixelClock, dual clock, Papier and a resistor colour clock, with an app to choose between them
- Apps: weather, sports, phone finder, pomodoro, gallery, morse, level, beacon, 15 puzzle and four in a row
- A rewritten alarm app with several alarms, a graph of your step history, and a flashlight with adjustable brightness and a red light
- A Bluetooth switch in Settings, and our new About app with the version and the state of the watch
- Gadgetbridge shows the battery level and the wasp-os version

Not every app is in the standard build because of the size constraints of the watch. You can add the other apps to the watch yourself, or choose your own set in `wasp.toml`.

## New around the watch

- [wasp-os.org](https://wasp-os.org) is our new website! It provides builds, a console and a companion page that talks to the watch from the browser (in Chrome and Edge), and a [simulator](https://wasp-os.org/simulator/) to try wasp-os without a watch. It runs MicroPython compiled to WebAssembly, so it is closer to the real watch than the desktop simulator, which runs on CPython.
- `wasptool` is rewritten and is now on PyPI. It downloads the right build for your watch from wasp-os.org, and of course it also flashes your own builds. The old `wasptool` was hard to install and only worked on Linux; the new one also runs on macOS and Windows.
- The documentation has moved from readthedocs to [docs.wasp-os.org](https://docs.wasp-os.org).

## Known limits

- The heart rate detection still uses the old algorithm. A better one is in progress for a later release.
- The step counter does not work on the P8 with the magnetic charger.
- We no longer build firmware for the Senbono K9. If you have one and want to look after it, please get in touch.

## Thanks

To Daniel Thompson, who created wasp-os and led it until this year, and to everyone who contributed to this release: 6arms1leg, Adam Blair, Andreas Kloeckner, Ayke van Laethem, Benoît Hervier, Brendan M. Sleight, Eloi Torrents, Francesco Gazzetta, Gary Myers, James Le Cuirot, jfekete1, k, Kyle Evans, l33tlinuxh4x0r, Leroy Shirto, Lyz, Nathan McCamish, NginxL, Norulab, olivier-cornelis, Rudy Ges, Tait Berlette, thefenriswolf, thiswillbeyourgithub, Tom Chiverton, Tony Robinson and Xander Sanger.

## Please try it out!

Getting wasp-os on your watch and making changes to it is now easier than ever. Please try it out! We welcome all feedback. You can find us in the Community section of https://wasp-os.org/

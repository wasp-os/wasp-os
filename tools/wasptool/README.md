# wasptool

Talk to a [wasp-os](https://github.com/wasp-os/wasp-os) smart watch over
Bluetooth: update its firmware, set its clock, send it notifications, copy
files to and from it, or open a MicroPython prompt on it.

## Install

wasptool is on [PyPI](https://pypi.org/project/wasptool/). With
[uv](https://docs.astral.sh/uv/) you can run it without installing:

```sh
uvx wasptool update
```

or install it as a command:

```sh
uv tool install wasptool
```

`pipx install wasptool` works too. To convert images for the Gallery app
with `wasptool gallery add`, install `wasptool[images]`, which adds Pillow.

## Use

```sh
wasptool scan                       # the watches in range, and what to do with them
wasptool info                       # version, battery, memory, ...
wasptool update                     # update to the latest build, after asking;
                                    # or install it over InfiniTime or in the bootloader
wasptool update --check             # only show what's new
wasptool rtc set                    # set the watch to this computer's time
wasptool notify "Build" "Passed"    # show a notification
wasptool alarm                      # the alarms
wasptool alarm set 7:30 --days weekdays   # add one, or change the one at 7:30
wasptool alarm unset 7:30           # remove it ("all" removes them all)
wasptool face                       # the watch faces, * marks the one in use
wasptool face PixelClock            # use another one
wasptool ota wasp-os-pinetime-*.zip # update the firmware from a file
wasptool ota reloader-mcuboot-*.zip # install the wasp-os bootloader on a watch running InfiniTime
wasptool gallery add photo.jpg      # put an image in the Gallery app, cropped to fill the screen
wasptool gallery                    # the images ("remove NAME" takes one out)
wasptool push apps/snake.py         # copy a file to the watch
wasptool pull alarms.txt            # and back
wasptool eval "print(wasp.watch.battery.voltage_mv())"
wasptool exec script.py
wasptool console                    # a MicroPython prompt (Ctrl-X exits)
wasptool reset [--bootloader]
```

`wasptool --help` and `wasptool COMMAND --help` list the rest.

With more than one watch around, pick one with `--device NAME` or
`--device ADDRESS`. If connecting fails now and again, which some radios
shared with Wi-Fi do, raise `--retries` (3 by default).

`update` installs the latest build from https://wasp-os.org/builds/ after
checking its sha256. With no watch running wasp-os in range, it installs
wasp-os on one waiting in its bootloader, or on a PineTime running
InfiniTime, which gets wasp-bootloader first. Use `--url` to point it at another `releases.json`.

### Going back to an old build

Builds from before November 2026 hang at "Mount FS" on the filesystem
newer builds use. To go back to one, back up what you want to keep with
`pull`, then use `wasptool ota --wipe old.zip`: it blanks the filesystem
first, and the old build formats it on its first boot.

### Colmi P8 on its stock firmware

A Colmi P8 or P8b on the stock Da Fit firmware takes its first update over Da
Fit's own protocol: `wasptool dafit DaFitBootloader23Hacked.bin` sends
atc1441's bootloader, after which `ota` sends FitBootloaderDFU2.0.1.zip,
then bootloader-daflasher-p8-<version>.zip, then the wasp-os firmware. The two helper
files are in atc1441's DaFlasherFiles repository.

## How it works

The watch's console is the Nordic UART Service; wasptool runs Python on it
through MicroPython's raw REPL. Firmware updates use Nordic's legacy DFU
protocol, which both the wasp-os bootloader and InfiniTime's speak. `ota`
refuses a package meant for the other OS, and one for another board
unless told `--force`.

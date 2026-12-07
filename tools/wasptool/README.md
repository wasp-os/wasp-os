# wasptool

Talk to a [wasp-os](https://github.com/wasp-os/wasp-os) smart watch over
Bluetooth: update its firmware, set its clock, send it notifications, copy
files to and from it, or open a MicroPython prompt on it. It runs on
Linux, macOS and Windows, and needs nothing but Python and
[bleak](https://github.com/hbldh/bleak).

## Install

From a wasp-os checkout:

```sh
uv tool install ./tools/wasptool
```

## Use

```sh
wasptool scan                       # the watches in range, and what to do with them
wasptool info                       # version, battery, memory, ...
wasptool info --json                # the same, for scripts
wasptool rtc                        # how far off is the watch's clock?
wasptool rtc set                    # set it to this computer's time
wasptool notify "Build" "Passed"    # show a notification
wasptool alarm                      # the alarms
wasptool alarm set 7:30 --days weekdays   # add one, or change the one at 7:30
wasptool alarm unset 7:30           # remove it ("all" removes them all)
wasptool face                       # the watch faces, * marks the one in use
wasptool face PixelClock            # use another one
wasptool update                     # update to the latest build, after asking
wasptool update --check             # only show what's new
wasptool ota micropython.zip        # update the firmware from a file
wasptool ota reloader-mcuboot.zip   # install wasp-bootloader on a watch running InfiniTime
wasptool dafit DaFitBootloader23Hacked.bin   # first step from the stock Colmi firmware, see below
wasptool ota --wipe old.zip         # go back to a build from before Nov 2026
wasptool wipe                       # wipe /flash; the watch formats it afresh
wasptool push apps/snake.py         # copy a file to the watch
wasptool pull alarms.txt            # and back
wasptool eval "print(wasp.watch.battery.voltage_mv())"
wasptool exec script.py
wasptool console                    # a MicroPython prompt (Ctrl-X exits)
wasptool reset [--bootloader]
```

With more than one watch around, pick one with `--device NAME` or
`--device ADDRESS`. Connecting is retried (`--retries`, 3 by default):
some radios, especially ones shared with Wi-Fi, fail the first attempt
now and again.

`update` gets the builds published on https://wasp-os.x14.nl/ (see
`tools/publish.py`), checks the firmware's sha256 against `releases.json`
and installs it like `ota`. Use `--url` for another site.

Builds from before November 2026 gave LittleFS 512 byte blocks and hang
at "Mount FS" on the 4 KiB layout newer builds use, so going back to one
needs `ota --wipe`: the filesystem is blanked first and the old build
formats it on its first boot. Back up with `pull` what you want to keep.

Commands exit with status 0 on success and 1 on failure; `eval` and
`exec` also exit with 1 when the code raises, with the traceback on
stderr.

## How it works

The watch's console is the Nordic UART Service. wasptool runs Python on it
through MicroPython's raw REPL, using raw-paste mode for flow control
where the firmware has it (MicroPython 1.14 and later), and paced writes
where it does not. Firmware updates use Nordic's legacy DFU protocol,
which the PineTime bootloader speaks, and so does InfiniTime: `ota` tells
the two apart by name, and refuses an image that is for the other one.
Packages built since December 2026 also say which board they are for,
and `ota` refuses one for another board unless told `--force`.

A Colmi P8 or P8b on its stock Da Fit firmware takes its first update
over Da Fit's own protocol: `wasptool dafit DaFitBootloader23Hacked.bin`
sends atc1441's bootloader, after which the watch speaks Nordic DFU and
`ota` sends FitBootloaderDFU2.0.1.zip, then bootloader-daflasher.zip,
then micropython.zip. The two helper files are in atc1441's
DaFlasherFiles repository.

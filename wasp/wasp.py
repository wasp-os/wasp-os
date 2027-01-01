# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2020 Daniel Thompson
"""Wasp-os system manager
~~~~~~~~~~~~~~~~~~~~~~~~~

.. data:: wasp.system

    wasp.system is the system-wide singleton instance of :py:class:`.Manager`.
    Application must use this instance to access the system services provided
    by the manager.

.. data:: wasp.watch

    wasp.watch is an import of :py:mod:`watch` and is simply provided as a
    shortcut (and to reduce memory by keeping it out of other namespaces).
"""
import micropython

# Gadgetbridge opens with a Ctrl-C, which must not stop main.py halfway
micropython.kbd_intr(-1)

import gc
import json
import machine
import steplogger
import sys
import time
import watch
import widgets
import appregistry

from apps.system.launcher import LauncherApp
from apps.system.pager import PagerApp, CrashApp, NotificationApp
from apps.system.step_counter import StepCounterApp

class EventType():
    """Enumerated interface actions.

    MicroPython does not implement the enum module so EventType
    is simply a regular object which acts as a namespace.
    """
    DOWN = 1
    UP = 2
    LEFT = 3
    RIGHT = 4
    TOUCH = 5

    HOME = 255
    BACK = 254
    NEXT = 253

class EventMask():
    """Enumerated event masks.
    """
    TOUCH = 0x0001
    SWIPE_LEFTRIGHT = 0x0002
    SWIPE_UPDOWN = 0x0004
    BUTTON = 0x0008
    NEXT = 0x0010

class PinHandler():
    """Pin (and Signal) event generator.

    TODO: Currently this driver doesn't actually implement any
    debounce but it will!
    """

    def __init__(self, pin):
        """
        :param Pin pin: The pin to generate events from
        """
        self._pin = pin
        self._value = pin.value()

    def get_event(self):
        """Receive a pin change event.

        Check for a pending pin change event and, if an event is pending,
        return it.

        :return: boolean of the pin state if an event is received, None
                 otherwise.
        """
        new_value = self._pin.value()
        if self._value == new_value:
            return None

        self._value = new_value
        return new_value

# Liveness signal for the watchdog, if the board provides one (see
# boards/pinetime/watch.py.in): calling it on every tick proves that the
# system manager is still running.
_alive = getattr(watch, 'alive', None)

# Switching off before the battery runs flat, if the board can (see
# System._check_battery)
_power_off = getattr(watch, 'power_off', None)
_POWER_OFF_MV = 3400

def _key_app(d):
    """Get a sort key for apps."""
    return d.NAME

def _key_alarm(d):
    """Get a sort key for alarms."""
    return d[0]

class Manager():
    """Wasp-os system manager

    The manager is responsible for handling top-level UI events and
    dispatching them to the foreground application. It also provides
    services to the application.

    The manager is expected to have a single system-wide instance
    which can be accessed via :py:data:`wasp.system` .
    """

    def __init__(self):
        self.app = None

        self.bar = widgets.StatusBar()

        self.quick_ring = []
        self.launcher = LauncherApp()
        self.launcher_ring = []
        self.notifier = NotificationApp()
        self.notifications = {}
        self.musicstate = {}
        self.musicinfo = {}
        self.weatherinfo = {}
        self.units = "Metric"

        self._theme = (
                b'\x7b\xef'     # ble
                b'\x7b\xef'     # scroll-indicator
                b'\x7b\xef'     # battery
                b'\xe7\x3c'     # status-clock
                b'\x7b\xef'     # notify-icon
                b'\xff\xff'     # bright
                b'\xbd\xb6'     # mid
                b'\x39\xff'     # ui
                b'\xff\x00'     # spot1
                b'\xdd\xd0'     # spot2
                b'\x00\x0f'     # contrast
        )

        self.blank_after = 15

        self._alarms = []
        self._settings = {}
        self._brightness = 2
        self._notifylevel = 2
        if 'P8' in watch.os.uname().machine:
            self._nfylevels = [0, 225, 450]
        else:
            self._nfylevels = [0, 40, 80]
        self._nfylev_ms = self._nfylevels[self._notifylevel - 1]
        self._button = PinHandler(watch.button)
        self._charging = True
        self._battery_at = 60
        self._battery_low = False
        self._scheduled = False
        self._scheduling = False

    def secondary_init(self):
        global free

        if not self.app:
            # Register default apps if main hasn't put anything on the quick ring
            if not self.quick_ring:
                self.register_defaults()
            self._load_settings()

            # A long filesystem operation in a tick is not a hang (see
            # drivers/nor_flash.py)
            flash = getattr(watch, 'flash', None)
            if _alive and hasattr(flash, 'alive'):
                flash.alive = _alive

            # Pairing, and iPhone notifications if the firmware has them.
            # We start them here and not in main.py, because an upgrade
            # doesn't replace main.py
            for name in ('ancs', 'pairing'):
                try:
                    __import__(name).start()
                    break
                except ImportError:
                    pass

            # System start up...
            watch.display.poweron()
            watch.display.mute(True)
            watch.backlight.set(self._brightness)
            self.sleep_at = watch.rtc.uptime + 90
            if watch.free:
                gc.collect()
                free = gc.mem_free()

            self.switch(self.quick_ring[0])

    def register_defaults(self):
        """Register the default applications.

        An application that cannot be loaded, usually because the heap has
        no room left for it, is reported on the console and skipped: it must
        not stop the watch from booting. Once the watch is up, the Software
        app can be used to switch applications off.
        """

        for i, app in enumerate(appregistry.autoload_list):
            rings = len(self.quick_ring)
            try:
                self.register(app[0], app[1], app[2], app[3])
            except Exception as e:
                sys.print_exception(e)
            # The first is the watch face: without it the next app would
            # take its place. Clock is frozen into every firmware.
            if i == 0 and len(self.quick_ring) == rings:
                self.register('apps.user.clock.ClockApp', True, no_except=True)

        self.register('apps.system.step_counter.StepCounterApp', True, no_except=True)
        self.register('apps.system.settings.SettingsApp', no_except=True)
        self.register('apps.system.software.SoftwareApp', no_except=True)
        self.register('apps.system.about.AboutApp', no_except=True)

    def register(self, app, quick_ring=False, watch_face=False, no_except=False):
        """Register an application with the system.

        :param object app: The application to register
        :param object quick_ring: Place the application on the quick ring
        :param object watch_face: Make the new application the default watch face
        :param object no_except: Report, rather than raise, an exception
                                 while importing or instantiating the
                                 application
        """
        if isinstance(app, str):
            # Collect first: what the import keeps then packs together
            gc.collect()
            modname = app[:app.rindex('.')]
            # Use an explicit namespace: since Python 3.13 exec() inside a
            # function works on a snapshot of the locals, so the import
            # would not be visible to the eval() (and 'del' would fail).
            ns = {}
            try:
                try:
                    exec('import ' + modname, ns)
                except ImportError:
                    if not modname.startswith('apps.'):
                        raise
                    # Not frozen: in the ROMFS image or uploaded to
                    # /flash/apps, both top level on sys.path (see boot.py)
                    short = modname[modname.rindex('.') + 1:]
                    app = short + app[len(modname):]
                    modname = short
                    exec('import ' + modname, ns)
                app = eval(app + '()', ns)
            except Exception as e:
                # Usually a MemoryError: give back whatever the import
                # managed to allocate, so that the next application has
                # a chance
                app = None
                ns = None
                gc.collect()
                if not no_except:
                    raise
                sys.print_exception(e)
            ns = None
            if modname in sys.modules:
                del sys.modules[modname]
            if not app:
                return

        # "Special case" for watches that have working step counters!
        # More usefully it allows other apps to detect the presence/absence
        # of a working step counter by looking at wasp.system.steps .
        if isinstance(app, StepCounterApp):
            self.steps = steplogger.StepLogger(self)

        if watch_face:
            self.quick_ring[0] = app
        elif quick_ring:
            self.quick_ring.append(app)
        else:
            self.launcher_ring.append(app)
            self.launcher_ring.sort(key = _key_app)

    def save_settings(self, **changes):
        """Keep settings over a restart of the watch, such as an update.

        The brightness, notification level, units and Bluetooth are
        always saved.
        Applications pass any other settings as keywords. The settings
        file is only written when something changed.
        """
        settings = dict(self._settings)
        settings.update(changes)
        settings['brightness'] = self._brightness
        settings['notify_level'] = self._notifylevel
        settings['units'] = self.units
        settings['bluetooth'] = self.bluetooth
        if settings == self._settings:
            return
        try:
            with open('settings.json', 'w') as f:
                json.dump(settings, f)
        except OSError:
            return
        self._settings = settings

    def get_setting(self, name, default=None):
        """Return a setting kept by save_settings(), or default."""
        return self._settings.get(name, default)

    def _load_settings(self):
        """Restore the settings kept by save_settings()."""
        try:
            with open('settings.json') as f:
                settings = json.load(f)
        except Exception:
            return
        self._settings = settings
        self._brightness = settings.get('brightness', self._brightness)
        self.notify_level = settings.get('notify_level', self._notifylevel)
        self.units = settings.get('units', self.units)
        self.bluetooth = settings.get('bluetooth', True)

        face = settings.get('face')
        if face and self.quick_ring:
            self.register(face, watch_face=True, no_except=True)

        # The applications enabled with the Software app
        apps = settings.get('apps')
        if apps is not None:
            # An uploaded app may be built in since: go by the class name
            builtin = {label.replace(' ', '') + 'App': module
                       for module, label in appregistry.software_list}
            names = [type(app).__name__ for app in self.launcher_ring]
            enabled = [app[app.rindex('.') + 1:] for app in apps]
            for app, name in zip(apps, enabled):
                if name not in names:
                    if name in builtin:
                        app = '{}.{}'.format(builtin[name], name)
                    self.register(app, no_except=True)
            for name in builtin:
                if name not in enabled:
                    for app in self.launcher_ring:
                        if type(app).__name__ == name:
                            self.launcher_ring.remove(app)
                            break

    def unregister(self, cls):
        for app in self.launcher_ring:
            if isinstance(app, cls):
                self.launcher_ring.remove(app)
                break

    @property
    def brightness(self):
        """Cached copy of the brightness current written to the hardware."""
        return self._brightness

    @brightness.setter
    def brightness(self, value):
        self._brightness = value
        watch.backlight.set(self._brightness)

    @property
    def bluetooth(self):
        """Whether phones and computers can find and connect to the watch.

        Switching it off stops advertising and hangs up. The radio stays
        on: firmware without it cannot write to flash.
        """
        return watch.bluetooth()

    @bluetooth.setter
    def bluetooth(self, value):
        watch.bluetooth(value)

    @property
    def notify_level(self):
        """Cached copy of the current notify level"""
        return self._notifylevel

    @notify_level.setter
    def notify_level(self, value):
        self._notifylevel = value
        self._nfylev_ms = self._nfylevels[self._notifylevel - 1]

    @property
    def notify_duration(self):
        """Cached copy of the current vibrator pulse duration in milliseconds"""
        return self._nfylev_ms

    def switch(self, app):
        """Switch to the requested application.
        """
        if self.app is app:
            return

        if self.app:
            if 'background' in dir(self.app):
                try:
                    self.app.background()
                except:
                    # Clear out the old app to ensure we don't recurse when
                    # we switch to to the CrashApp. It's a bit freaky but
                    # True has an empty directory and is is better than
                    # None because it won't re-run the system start up
                    # code (else clause).
                    self.app = True
                    raise

        # Clear out any configuration from the old application
        self.event_mask = 0
        self.tick_period_ms = 0
        self.tick_expiry = None

        self.app = app
        watch.display.mute(True)
        watch.drawable.reset()
        app.foreground()
        watch.display.mute(False)

    def navigate(self, direction=None):
        """Navigate to a new application.

        Left/right navigation is used to switch between applications in the
        quick application ring. Applications on the ring are not permitted
        to subscribe to :py:data`EventMask.SWIPE_LEFTRIGHT` events.

        Swipe up is used to bring up the launcher. Clock applications are not
        permitted to subscribe to :py:data`EventMask.SWIPE_UPDOWN` events since
        they should expect to be the default application (and is important that
        we can trigger the launcher from the default application).

        :param int direction: The direction of the navigation
        """
        app_list = self.quick_ring

        if direction == EventType.LEFT:
            if self.app in app_list:
                i = app_list.index(self.app) + 1
                if i >= len(app_list):
                    i = 0
            else:
                i = 0
            self.switch(app_list[i])
        elif direction == EventType.RIGHT:
            if self.app in app_list:
                i = app_list.index(self.app) - 1
                if i < 0:
                    i = len(app_list)-1
            else:
                i = 0
            self.switch(app_list[i])
        elif direction == EventType.UP:
            self.switch(self.launcher)
        elif direction == EventType.DOWN:
            if self.app != app_list[0]:
                self.switch(app_list[0])
            else:
                if len(self.notifications):
                    self.switch(self.notifier)
                else:
                    # Nothing to notify... we must handle that here
                    # otherwise the display will flicker.
                    watch.vibrator.pulse()

        elif direction == EventType.HOME or direction == EventType.BACK:
            if self.app != app_list[0]:
                self.switch(app_list[0])
            else:
                self.sleep()

    def notify(self, id, msg):
        self.notifications[id] = msg

    def unnotify(self, id):
        if id in self.notifications:
            del self.notifications[id]

    def toggle_music(self, state):
        self.musicstate = state

    def set_music_info(self, info):
        self.musicinfo = info

    def set_weather_info(self, info):
        self.weatherinfo = info

    def set_alarm(self, time, action):
        """Queue an alarm.

        :param int time: Time to trigger the alarm (use time.mktime)
        :param function action: Action to perform when the alarm expires.
        """
        self._alarms.append((time, action))
        self._alarms.sort(key=_key_alarm)

    def cancel_alarm(self, time, action):
        """Unqueue an alarm."""
        alarms = self._alarms
        try:
            if not time:
                time_to_remove = [al[0] for al in alarms if al[1] == action]
                [alarms.remove((t, action)) for t in time_to_remove]
            else:
                alarms.remove((time, action))
        except:
            return False
        return True

    def request_event(self, event_mask):
        """Subscribe to events.

        :param int event_mask: The set of events to subscribe to.
        """
        self.event_mask |= event_mask

    def request_tick(self, period_ms=None):
        """Request (and subscribe to) a periodic tick event.

        Note: With the current simplistic timer implementation sub-second
        tick intervals are not possible.
        """
        if period_ms:
            self.tick_period_ms = period_ms
            self.tick_expiry = watch.rtc.get_uptime_ms() + period_ms
        else:
            self.tick_period_ms = 0
            self.tick_expiry = None

    def keep_awake(self):
        """Reset the keep awake timer."""
        self.sleep_at = watch.rtc.uptime + self.blank_after

    def sleep(self):
        """Enter the deepest sleep state possible.
        """
        watch.backlight.set(0)
        if 'sleep' not in dir(self.app) or not self.app.sleep():
            self.switch(self.quick_ring[0])
            self.app.sleep()
        watch.display.poweroff()
        watch.touch.sleep()
        self._charging = watch.battery.charging()
        self.sleep_at = None

    def wake(self):
        """Return to a running state.
        """
        if not self.sleep_at:
            watch.display.poweron()
            if watch.display.lost_setup():
                # Seen on the P8: a blank screen behind a lit backlight
                watch.display.init_display()
                watch.drawable.reset()
                self.app.foreground()
            if 'wake' in dir(self.app):
                self.app.wake()
            watch.backlight.set(self._brightness)
            watch.touch.wake()

        self.keep_awake()

    def _check_battery(self):
        """Switch the watch off before its battery runs flat.

        A sensor that browns out can get stuck in a state that only
        draining the battery completely clears, so below 3.4 V the watch
        switches off, until it is put on its charger. The battery is
        checked once a minute, and must be low twice in a row.
        """
        self._battery_at = watch.rtc.uptime + 60
        battery = watch.battery
        if battery.power() or battery.voltage_mv() >= _POWER_OFF_MV:
            self._battery_low = False
            return
        if not self._battery_low:
            self._battery_low = True
            return

        if self.sleep_at:
            draw = watch.drawable
            draw.fill()
            draw.set_color(self.theme('bright'))
            draw.string('Battery empty', 0, 96, width=240)
            draw.string('Charge to start', 0, 128, width=240)
            time.sleep_ms(3000)
        _power_off()

    def _handle_button(self, state):
        """Process a button-press (or unpress) event.
        """
        self.keep_awake()

        if bool(self.event_mask & EventMask.BUTTON):
            # Currently we only support one button
            if not self.app.press(EventType.HOME, state):
                # If app reported None or False then we are done
                return

        if state:
            self.navigate(EventType.HOME)

    def _handle_touch(self, event):
        """Process a touch event.
        """
        self.keep_awake()
        event_mask = self.event_mask

        # Handle context sensitive events such as NEXT
        if event[0] == EventType.NEXT:
            if bool(event_mask & EventMask.NEXT) and not self.app.swipe(event):
                # The app has already handled this one (mark as no event)
                event[0] = 0
            elif self.app == self.quick_ring[0] and len(self.notifications):
                event[0] = EventType.DOWN
            elif self.app == self.notifier:
                event[0] = EventType.UP
            else:
                event[0] = EventType.RIGHT

        if event[0] < 5:
            updown = event[0] == 1 or event[0] == 2
            if (bool(event_mask & EventMask.SWIPE_UPDOWN) and updown) or \
               (bool(event_mask & EventMask.SWIPE_LEFTRIGHT) and not updown):
                if self.app.swipe(event):
                    self.navigate(event[0])
            else:
                self.navigate(event[0])
        elif event[0] == 5 and self.event_mask & EventMask.TOUCH:
            self.app.touch(event)

        watch.touch.reset_touch_data()

    @micropython.native
    def _tick(self):
        """Handle the system tick.

        This function may be called frequently and includes short
        circuit logic to quickly exit if we haven't reached a tick
        expiry point.
        """
        if _alive:
            _alive()

        rtc = watch.rtc
        update = rtc.update()
        if update and _power_off and rtc.uptime >= self._battery_at:
            self._check_battery()

        alarms = self._alarms
        if update and alarms:
            now = rtc.time()
            head = alarms[0]

            if head[0] <= now:
                alarms.remove(head)
                head[1]()

        if self.sleep_at:
            if update and self.tick_expiry:
                now = rtc.get_uptime_ms()

                if self.tick_expiry <= now:
                    # Not one by one: after hours asleep with an app that
                    # keeps running, such as Stopclock, that took longer
                    # than the watchdog allows
                    period = self.tick_period_ms
                    ticks = (now - self.tick_expiry) // period + 1
                    self.tick_expiry += ticks * period
                    self.app.tick(ticks)

            state = self._button.get_event()
            if None != state:
                self._handle_button(state)

            event = watch.touch.get_event()
            if event:
                self._handle_touch(event)

            if self.sleep_at and watch.rtc.uptime > self.sleep_at:
                self.sleep()

            gc.collect()
        else:
            if 1 == self._button.get_event() or \
                    self._charging != watch.battery.charging():
                self.wake()

    def run(self, no_except=True):
        """Run the system manager synchronously.

        This allows all watch management activities to handle in the
        normal execution context meaning any exceptions and other problems
        can be observed interactively via the console. This is used by the
        simulator or for debugging is not normally called. The watch instead
        calls self.schedule() directly at startup from main.py.
        """
        if self._scheduling:
            print('Watch already running in the background')
            return

        self.secondary_init()
        micropython.kbd_intr(3)

        # Reminder: wasptool uses this string to confirm the device has
        # been set running again.
        print('Watch is running, use Ctrl-C to stop')

        if not no_except:
            # This is a simplified (uncommented) version of the loop
            # below
            while True:
                self._tick()
                machine.lightsleep()

        while True:
            try:
                self._tick()

                # Currently there is no code to control how fast the system
                # ticks. In other words this code will break if we improve the
                # power management... we are currently relying on not being
                # able to stay in the low-power state for very long.
                #
                # lightsleep() is a plain wait-for-event on the nRF port. Do
                # not use deepsleep() here: since upstream MicroPython v1.20
                # that resets the chip on nRF.
                #
                # Inside the try: an exception thrown in from an interrupt,
                # such as the watchdog's Hang, surfaces right after the sleep.
                machine.lightsleep()
            except KeyboardInterrupt:
                raise
            except MemoryError:
                self.switch(PagerApp("Your watch is low on memory.\n\nYou may want to reboot."))
            except Exception as e:
                # Only print the exception if the watch provides a way to do so!
                if 'print_exception' in dir(watch):
                    watch.print_exception(e)
                self.switch(CrashApp(e))

    def _work(self):
        self._scheduled = False
        try:
            self._tick()
        except MemoryError:
            self.switch(PagerApp("Your watch is low on memory.\n\nYou may want to reboot."))
        except Exception as e:
            # Only print the exception if the watch provides a way to do so!
            if 'print_exception' in dir(watch):
                watch.print_exception(e)
            self.switch(CrashApp(e))

    def _schedule(self):
        """Asynchronously schedule a system management cycle."""
        if not self._scheduled:
            self._scheduled = True
            micropython.schedule(Manager._work, self)

    def schedule(self, enable=True):
        """Run the system manager synchronously."""
        self.secondary_init()

        if enable:
            watch.schedule = self._schedule
        else:
            watch.schedule = watch.nop

        self._scheduling = enable

    def set_theme(self, new_theme) -> bool:
        """Sets the system theme.

        Accepts anything that supports indexing,
        and has a len() equivalent to the default theme."""
        if len(self._theme) != len(new_theme):
            return False
        self._theme = new_theme
        return True

    def theme(self, theme_part: str) -> int:
        """Returns the relevant part of theme. For more see ../tools/themer.py"""
        theme_parts = ("ble",
                       "scroll-indicator",
                       "battery",
                       "status-clock",
                       "notify-icon",
                       "bright",
                       "mid",
                       "ui",
                       "spot1",
                       "spot2",
                       "contrast")
        if theme_part not in theme_parts:
            raise IndexError('Theme part {} does not exist'.format(theme_part))
        idx = theme_parts.index(theme_part) * 2
        return (self._theme[idx] << 8) | self._theme[idx+1]

system = Manager()

import os
import pytest
import time
import signal
import wasp
import apps.test
import settings

def step():
    wasp.system._tick()
    wasp.machine.deepsleep()
    time.sleep(0.1)
wasp.system.step = step

wasp.watch.touch.press = wasp.watch.touch.i2c.sim.press
wasp.watch.touch.swipe = wasp.watch.touch.i2c.sim.swipe

wasp.system.secondary_init()
wasp.system.apps = {}
for app in wasp.system.quick_ring + wasp.system.launcher_ring:
    wasp.system.apps[app.NAME] = app

@pytest.fixture
def system():
    system = wasp.system
    if system.app != system.quick_ring[0]:
        system.switch(system.quick_ring[0])
    system.step()

    return system

def test_step(system):
    system.step()

def test_quick_ring(system):
    names = [ x.NAME for x in system.quick_ring ]
    assert('WeekClk' in names)
    assert('Steps' in names)
    assert('Stopclock' in names)
    assert('Heart' in names)

def test_launcher_ring(system):
    names = [ x.NAME for x in system.launcher_ring ]
    assert('Settings' in names)
    assert('Software' in names)

@pytest.mark.parametrize("name",
        ('Steps', 'Stopclock', 'Heart', 'Settings', 'Software'))
def test_app(system, name):
    system.switch(system.apps[name])
    for i in range(4):
        system.step()
    system.switch(system.quick_ring[0])

def test_waking_up_catches_up_on_ticks_at_once(system, monkeypatch):
    # Stopclock keeps running while the watch sleeps, but nothing ticks
    # then: waking up after a long sleep catches up on all those ticks
    system.switch(system.apps['Stopclock'])
    ticks = []
    monkeypatch.setattr(system.app, 'tick', ticks.append)
    now = wasp.watch.rtc.get_uptime_ms()
    start = now - 365 * 24 * 3600 * 1000
    system.tick_expiry = start

    def hung(signum, frame):
        raise TimeoutError('catching up on a year of ticks one by one')
    signal.signal(signal.SIGALRM, hung)
    signal.alarm(2)
    try:
        system._tick()
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, signal.SIG_DFL)
        expiry = system.tick_expiry
        system.switch(system.quick_ring[0])

    period = 97
    assert ticks[0] > (now - start) // period
    assert expiry == start + ticks[0] * period
    assert now < expiry <= wasp.watch.rtc.get_uptime_ms() + period

def test_constructor(system, constructor):
    # Special case for the notification app
    if 'NotificationApp' in str(constructor):
         wasp.system.notify(wasp.watch.rtc.get_uptime_ms(),
             {
                 "src":"testcase",
                 "title":"A test",
                 "body":"This is a long message containingaverylongwordthatdoesnotfit and lots of other contents as well."
             })

    try:
        system.switch(constructor())
        system.step()
        system.step()
        wasp.watch.touch.press(120, 120)
        system.step()
        system.step()
        system.switch(system.quick_ring[0])
    except FileNotFoundError:
        # Some apps intend to generate exceptions during the constructor
        # if they don't have required files available
        if 'HaikuApp' not in str(constructor):
            raise

def test_stopwatch(system):
    system.switch(system.apps['Stopclock'])

    system.step()

    wasp.watch.button.value(0)
    system.step()
    assert(system.app._timer._started_at > 0)
    wasp.watch.button.value(1)

    system.step()
    system.step()
    system.step()

    wasp.watch.button.value(0)
    system.step()
    assert(system.app._timer._started_at == 0)
    wasp.watch.button.value(1)

    system.step()

def test_selftests(system):
    """Walk though each screen in the Self Test.

    This is a simple "does it crash" test and the only thing we do to stimulate
    the app is press in the centre of the screen. For most of the tests that
    will do something useful! For example it will run the benchmark for every
    one of the benchmark tests.
    """
    system.switch(apps.test.TestApp())
    system.step()

    start_point = system.app.test

    for i in range(len(system.app.tests)):
        wasp.watch.touch.press(120, 120)
        system.step()
        wasp.watch.touch.swipe('down')
        system.step()

    assert(start_point == system.app.test)

def test_selftest_crash(system):
    system.switch(apps.test.TestApp())
    system.step()

    def select(name):
        for i in range(len(system.app.tests)):
            if system.app.test == name:
                break
            wasp.watch.touch.swipe('down')
            system.step()
        assert system.app.test == name

    select('Crash')

    wasp.watch.button.value(0)
    with pytest.raises(Exception):
        system.step()

    # Get back to a safe state for the next test!
    try:
        wasp.watch.button.value(1)
        system.step()
    except:
        pass
    system.step()

def test_settings(system):
    """Walk though each screen in the setting application.

    This is a simple "does it crash" test and the only thing we do to stimulate
    the app is press in the centre of the screen.
    """
    system.switch(settings.SettingsApp())
    system.step()

    start_point = system.app._current_setting

    for i in range(len(system.app._settings)):
        wasp.watch.touch.press(120, 120)
        system.step()
        wasp.watch.touch.swipe('down')
        system.step()

    assert(start_point == system.app._current_setting)

def test_bluetooth_setting(system):
    """The Bluetooth page of Settings switches it off and on again."""
    system.bluetooth = True
    system.switch(system.apps['Settings'])
    settings = system.app
    while settings._current_setting != 'Bluetooth':
        system.step()
        settings.swipe((wasp.EventType.UP, 120, 120))
    # The Change button
    settings.touch((wasp.EventType.TOUCH, 120, 114))
    assert(system.bluetooth is False)
    assert(not wasp.watch.connected())
    settings.touch((wasp.EventType.TOUCH, 120, 114))
    assert(system.bluetooth is True)

def test_settings_restored(system):
    """Settings saved before a restart are restored after it."""
    face = wasp.system.quick_ring[0]
    module, label = wasp.appregistry.faces_list[-1]
    system.brightness = 1
    system.units = 'Imperial'
    system.bluetooth = False
    system.save_settings(face='{}.{}App'.format(module, label),
                         apps=['apps.user.calculator.CalculatorApp'])

    system.brightness = 3
    system.units = 'Metric'
    system.bluetooth = True
    system._load_settings()
    assert(system.brightness == 1)
    assert(system.units == 'Imperial')
    assert(system.bluetooth is False)
    assert(type(system.quick_ring[0]).__name__ == label + 'App')
    names = [type(app).__name__ for app in system.launcher_ring]
    assert('CalculatorApp' in names)
    assert('AlarmApp' not in names)
    assert(system.get_setting('units') == 'Imperial')
    assert(system.get_setting('apps') == ['apps.user.calculator.CalculatorApp'])
    assert(system.get_setting('missing', 5) == 5)

    os.remove('settings.json')
    system._settings = {}
    system.brightness = 2
    system.units = 'Metric'
    system.bluetooth = True
    system.quick_ring[0] = face


def test_pomodoro_settings_kept(system):
    """Pomodoro gets back its queue and vibrations after leaving."""
    from apps.pomodoro import PomodoroApp
    saved = system._settings
    app = PomodoroApp()
    system.switch(app)
    app.queue = '5,1'
    app.nb_vibrat_per_alarm = 3
    system.switch(system.quick_ring[0])

    app = PomodoroApp()
    system.switch(app)
    assert app.queue == '5,1'
    assert app.nb_vibrat_per_alarm == 3
    system.switch(system.quick_ring[0])

    os.remove('settings.json')
    system._settings = saved


def test_about_long_values(system, monkeypatch):
    """The About pages fit on the display with the longest values a watch
    reports; the simulated display asserts on a draw past its edge."""
    from apps.system import about
    def facts(self):
        return 'COLMI P8', (
            ('MicroPython', '1.30.0-preview'),
            ('Bootloader', '0.3.0-38-g1d128f1'),
            ('Uptime', '12d 23:59:59'),
            ('Battery', '3.90 V'),
            ('SoftDevice', 's132 6.1.1'),
            ('Bluetooth', 'F2:61:81:68:9B:F2'),
            ('Last hang', 'pc 2a3f4 lr 2b0c1'),
            ('RAM free', '10 KB'),
            ('Flash free', '4068 KB'),
        )
    monkeypatch.setattr(about.AboutApp, '_facts', facts)
    app = about.AboutApp()
    system.switch(app)
    system.step()
    assert(app._pages == 3)
    for _ in range(app._pages):
        app.swipe((wasp.EventType.UP, 120, 120))
        system.step()
    assert(app._page == 0)
    app.swipe((wasp.EventType.DOWN, 120, 120))
    assert(app._page == app._pages - 1)


def test_crash_screen_survives_sleep(system):
    """The bombs stay until the user swipes them away, and then the
    traceback: blanking the display must not replace them with the watch
    face."""
    from apps.system.pager import CrashApp, PagerApp
    face = system.quick_ring[0]
    system.switch(CrashApp(ValueError('boom')))
    system.step()
    system.sleep()
    assert(isinstance(system.app, CrashApp))
    system.wake()
    assert(isinstance(system.app, CrashApp))
    system.app.swipe((wasp.EventType.UP, 120, 120))
    assert(isinstance(system.app, PagerApp))
    # And so does the traceback, long enough to read it
    system.sleep()
    assert(isinstance(system.app, PagerApp))
    system.wake()
    assert(isinstance(system.app, PagerApp))
    system.switch(face)


def test_settings_slider_drag(system):
    """Step the brightness slider with swipes along it.

    A swipe along the slider row moves the slider one step in its
    direction; one elsewhere still navigates away.
    """
    app = settings.SettingsApp()
    system.switch(app)
    system.step()
    assert(app._current_setting == 'Brightness')

    wasp.watch.touch.press(10, 110)
    system.step()
    assert(system.brightness == 1)

    # The simulator's swipe() reports the last touch coordinates. Its
    # directions follow the arrow keys, so 'left' is a swipe to the right.
    wasp.watch.touch.i2c.sim.regs[6] = 110
    for brightness in (2, 3, 3):
        wasp.watch.touch.swipe('left')
        system.step()
        assert(system.app == app)
        assert(system.brightness == brightness)

    wasp.watch.touch.swipe('right')
    system.step()
    assert(system.app == app)
    assert(system.brightness == 2)

    wasp.watch.touch.i2c.sim.regs[6] = 200
    wasp.watch.touch.swipe('left')
    system.step()
    assert(system.app != app)



def test_low_battery(system):
    """The watch switches off when the battery is low twice in a row."""
    battery = wasp.watch.battery
    voltage, powered = battery.voltage, battery.powered
    mv = []
    battery.voltage_mv = lambda: mv.pop(0)
    battery.power = lambda: False
    try:
        mv.extend((3500, 3300, 3500, 3300, 3300))
        for off in (False, False, False, False, True):
            system._check_battery()
            assert(wasp.watch.off is off)
        assert(not mv)
    finally:
        del battery.voltage_mv, battery.power
        battery.voltage, battery.powered = voltage, powered
        wasp.watch.off = False
        system._battery_low = False
    system.wake()

def test_alarm_on_when_set(system):
    """Setting an alarm switches it on; just opening one leaves it be."""
    from apps.alarm import AlarmApp
    app = AlarmApp()
    system.switch(app)
    app.num_alarms = 1
    alarm = app.alarms[0]

    app.page = 0
    app._draw()
    app.min_wid.value = 30
    app.swipe((wasp.EventType.LEFT, 0, 0))
    assert alarm[2] & 0x80

    alarm[2] &= ~0x80
    app.page = 0
    app._draw()
    app.swipe((wasp.EventType.LEFT, 0, 0))
    assert not alarm[2] & 0x80

    system.switch(system.quick_ring[0])
    os.remove('alarms.txt')

def test_alarm_snooze(system):
    """A snooze waits while the app is open, like the other alarms."""
    from apps.alarm import AlarmApp
    app = AlarmApp()

    def armed():
        return [t for t, action in system._alarms if action == app._alert]

    system.switch(app)
    app._alert()
    app.touch((wasp.EventType.TOUCH, 120, 120))
    assert system.app is not app
    assert armed() == [app.snooze_time]

    system.switch(app)
    assert armed() == []
    system.switch(system.quick_ring[0])
    assert armed() == [app.snooze_time]

    # Stopping the ringing snooze with the button leaves nothing behind
    system.cancel_alarm(app.snooze_time, app._alert)
    app.snooze_time -= 600
    app._alert()
    app.press(wasp.EventType.HOME, True)
    assert armed() == []
    assert app.snooze_time == 0.0
    os.remove('alarms.txt')

def test_gadgetbridge_status(system, capsys):
    import json
    from gadgetbridge import GB
    GB({'t': 'is_gps_active'})
    status = json.loads(capsys.readouterr().out.splitlines()[-1])
    assert status['t'] == 'status'
    assert 0 <= status['bat'] <= 100
    assert status['chg'] in (0, 1)

def test_gadgetbridge_version(system, capsys):
    import json
    from gadgetbridge import GB
    from version import VERSION
    GB({'t': 'ver'})
    ver, status = [json.loads(l) for l in capsys.readouterr().out.splitlines()]
    assert ver['t'] == 'ver'
    assert ver['fw'] == VERSION
    assert ver['hw']
    assert status['t'] == 'status'

def test_pairing_shows_the_pin(system):
    import pairing
    system.sleep()
    pairing._pairing('123456')
    assert system.sleep_at
    assert system.app.NAME == 'Pairing'
    assert system.app.pin == '123456'
    pairing._paired(0x85)       # Failed: no bonds to store
    assert system.app is system.quick_ring[0]

@pytest.fixture
def pin(system, monkeypatch):
    import pairing
    hung_up = []
    monkeypatch.setattr(pairing.ble, 'pair_cancel', lambda: hung_up.append(1) or True,
                        raising=False)
    pairing._pairing('123456')
    assert system.app.NAME == 'Pairing'
    return hung_up

def test_pairing_cancel(system, pin):
    system.app.touch((wasp.EventType.TOUCH, 120, 214))
    assert pin and system.app is system.quick_ring[0]

def test_pairing_button_cancels(system, pin):
    system._handle_button(True)
    assert pin and system.app is system.quick_ring[0]

def test_pairing_times_out(system, pin):
    system.app.tick(29)
    assert not pin and system.app.NAME == 'Pairing'
    system.app.tick(1)
    assert pin and system.app is system.quick_ring[0]

def test_pairing_link_drops(system, pin):
    import pairing
    pairing._paired(0xff)       # The host went away
    assert not pin and system.app is system.quick_ring[0]

@pytest.fixture
def iphone(system):
    import ancs
    yield ancs
    system.notifications.clear()
    system.musicinfo = {}
    system.musicstate = {}

def test_iphone_sets_the_time(iphone, monkeypatch):
    times = []
    monkeypatch.setattr(wasp.watch.rtc, 'set_localtime', times.append)
    # 'T' Current Time: 2026-12-20 18:30:15, then weekday, fraction, reason
    iphone._record(84, bytes((0xea, 0x07, 12, 20, 18, 30, 15, 7, 0, 0)))
    assert times == [(2026, 12, 20, 18, 30, 15)]
    # Zero means unknown
    iphone._record(84, bytes(10))
    assert len(times) == 1

def test_iphone_shows_a_notification(iphone, system, monkeypatch):
    written = []
    def write(command):
        written.append(command)
        return True
    monkeypatch.setattr(iphone.ble, 'ancs_write', write, raising=False)
    uid = b'\x07\x00\x00\x00'
    iphone._record(78, b'\x00\x00\x01\x01' + uid)   # 'N' added
    iphone._record(None, None)
    assert written and written[0][1:5] == uid
    app, title, body = b'com.bank.app', b'Bank', 'You got €25…'.encode()
    attrs = b''.join(bytes((i, len(v), 0)) + v
                     for i, v in ((0, app), (1, title), (3, body)))
    iphone._record(68, b'\x00' + uid + attrs)        # 'D' the attributes
    note = system.notifications[7]
    assert note['src'] == 'app' and note['title'] == 'Bank'
    assert note['body'] == 'You got €25...'
    iphone._record(78, b'\x02\x00\x01\x01' + uid)   # 'N' removed
    assert 7 not in system.notifications

def test_iphone_music(iphone, system):
    iphone._record(85, b'\x02\x00\x00Prince')            # artist
    iphone._record(85, b'\x02\x02\x00Purple Rain')       # title
    iphone._record(85, b'\x00\x01\x001,1.0,12.5')        # playing
    assert system.musicinfo == {'artist': 'Prince', 'track': 'Purple Rain'}
    assert system.musicstate['state'] == 'play'

def test_iphone_music_on_a_speaker(iphone, system):
    # Spotify Connect: the speaker as the artist, both in the title
    iphone._record(85, b'\x02\x00\x00Listening on Kitchen - Video available')
    iphone._record(85, b'\x02\x02\x00' + 'Kiss • Prince - Video available'.encode())
    assert system.musicinfo == {'artist': 'Prince', 'track': 'Kiss'}

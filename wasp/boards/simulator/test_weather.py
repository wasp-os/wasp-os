# SPDX-License-Identifier: LGPL-3.0-or-later
"""Weather takes zero as a value and fits long text on the screen."""

import wasp
from apps.weather import WeatherApp


def labels(monkeypatch):
    shown = []
    draw = wasp.watch.drawable
    string = draw.string

    def record(s, x, y, width=None, *args, **kwargs):
        shown.append((s, y, draw.bounding_box(s)[0]))
        string(s, x, y, width, *args, **kwargs)
    monkeypatch.setattr(draw, 'string', record)
    return shown


def test_zero_wind(monkeypatch):
    shown = labels(monkeypatch)
    app = WeatherApp()
    monkeypatch.setattr(wasp.system, 'weatherinfo', {})
    app.foreground()
    assert shown[-1][0] == 'No weather data.'

    wasp.system.weatherinfo = {'temp': 290, 'hum': 50, 'txt': 'Clear',
                               'wind': 0, 'loc': 'Home'}
    app.tick(1)
    assert ('Wind: 0km/h', 120) in [s[:2] for s in shown]

    wasp.system.weatherinfo = {'temp': 290, 'hum': 0, 'wind': 10}
    app.tick(1)
    wasp.system.weatherinfo = {'temp': 290, 'hum': 50, 'wind': 0}
    shown.clear()
    app.tick(1)
    assert [s[0] for s in shown] == ['Humidity: 50%', 'Wind: 0km/h']


def test_long_description(monkeypatch):
    shown = labels(monkeypatch)
    app = WeatherApp()
    monkeypatch.setattr(wasp.system, 'weatherinfo', {
        'temp': 290, 'hum': 50, 'wind': 5, 'loc': 'Llanfairpwllgwyngyllgogerychwyrndrobwll',
        'txt': 'light intensity shower rain'})
    app.foreground()
    assert all(width <= 240 for _, _, width in shown)
    assert ('light intensity shower', 12) in [s[:2] for s in shown]
    assert ('rain', 30) in [s[:2] for s in shown]

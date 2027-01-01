# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Michiel W. Beijen

"""Registering applications must never stop the watch from booting."""

import sys
import types

import pytest

import appregistry
import apps
import wasp

class BrokenApp():
    NAME = 'Broken'

    def __init__(self):
        raise MemoryError('memory allocation failed, allocating 4096 bytes')

@pytest.fixture
def broken_app(monkeypatch):
    """An importable application whose constructor runs out of memory."""
    module = types.ModuleType('apps.broken')
    module.BrokenApp = BrokenApp
    monkeypatch.setitem(sys.modules, 'apps.broken', module)
    monkeypatch.setattr(apps, 'broken', module, raising=False)
    return 'apps.broken.BrokenApp'

@pytest.fixture
def reported(monkeypatch):
    """The exceptions handed to sys.print_exception()."""
    seen = []
    monkeypatch.setattr(sys, 'print_exception', lambda e, *args: seen.append(e))
    return seen

def test_register_raises_without_no_except(reported):
    system = wasp.Manager()
    with pytest.raises(ImportError):
        system.register('apps.does_not_exist.NopeApp')
    assert not system.launcher_ring
    assert not system.quick_ring
    assert not reported

def test_register_reports_a_failed_import(reported):
    system = wasp.Manager()
    system.register('apps.does_not_exist.NopeApp', no_except=True)
    assert not system.launcher_ring
    assert not system.quick_ring
    assert len(reported) == 1
    assert isinstance(reported[0], ImportError)

def test_register_reports_a_failed_constructor(broken_app, reported):
    system = wasp.Manager()
    system.register(broken_app, no_except=True)
    assert not system.launcher_ring
    assert not system.quick_ring
    assert len(reported) == 1
    assert isinstance(reported[0], MemoryError)

def test_register_defaults_skips_what_cannot_load(monkeypatch, broken_app, reported):
    face = appregistry.autoload_list[0]
    monkeypatch.setattr(appregistry, 'autoload_list', (
        ('apps.does_not_exist.NopeApp', True, False, False),
        (broken_app, False, False, False),
        face,
    ))
    system = wasp.Manager()
    system.register_defaults()

    # The watch face and the system apps are there, the broken ones are not
    names = [app.NAME for app in system.quick_ring + system.launcher_ring]
    assert system.quick_ring
    assert 'Broken' not in names
    assert 'Settings' in names
    assert len(reported) == 2
    assert isinstance(reported[0], ImportError)
    assert isinstance(reported[1], MemoryError)

def test_register_defaults_falls_back_to_clock(monkeypatch, reported):
    # A watch face in a ROMFS image that did not mount: the watch must
    # not end up with the next app in its place
    monkeypatch.setattr(appregistry, 'autoload_list', (
        ('apps.user.gone.GoneApp', True, False, True),
        ('apps.user.stopwatch.StopwatchApp', True, False, False),
    ))
    system = wasp.Manager()
    system.register_defaults()
    assert [app.NAME for app in system.quick_ring][:2] == ['Clock', 'Stopclock']
    assert isinstance(reported[0], ImportError)

def test_register_an_app_uploaded_to_flash_apps(tmp_path, monkeypatch):
    # On the watch apps.<name> is the frozen package, so the app in
    # /flash/apps is found as a top-level module
    (tmp_path / 'uploaded_app.py').write_text(
        'class UploadedAppApp():\n    NAME = "Uploaded"\n')
    monkeypatch.syspath_prepend(str(tmp_path))
    system = wasp.Manager()
    system.register('apps.uploaded_app.UploadedAppApp')
    assert [app.NAME for app in system.launcher_ring] == ['Uploaded']

def test_register_collects_before_the_import(tmp_path, monkeypatch):
    # Garbage left before an import splits up the heap it then keeps
    events = []
    (tmp_path / 'collected_app.py').write_text(
        'import events\nevents.append("import")\n'
        'class CollectedAppApp():\n    NAME = "Collected"\n')
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.setitem(sys.modules, 'events', events)
    monkeypatch.setattr(wasp.gc, 'collect', lambda: events.append('collect'))
    wasp.Manager().register('apps.collected_app.CollectedAppApp')
    assert events[:2] == ['collect', 'import']


def test_the_default_watch_face_comes_first():
    # wasptool and the companion take the first as the watch face when
    # they change the apps: in wasp.toml order Clock would replace the
    # default face
    import os
    from paths import ROOT
    sys.path.insert(0, os.path.join(ROOT, 'tools'))
    try:
        import configure_wasp_apps
    finally:
        sys.path.pop(0)
    data = configure_wasp_apps.registry_data({'watchface': [
        {'file': 'watch_faces/clock.py'},
        {'file': 'watch_faces/week_clock.py', 'default': True},
        {'file': 'watch_faces/chrono.py'}]})
    assert data['watchfaces'] == ['week_clock', 'clock', 'chrono']
    assert data['autoload'][0][0] == 'apps.user.week_clock.WeekClockApp'

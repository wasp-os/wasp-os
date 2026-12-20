import glob
import importlib
import inspect
import os
import pytest
import pprint
import json

from paths import ROOT, FLASH

# Start from the default settings, not those an earlier run saved
if os.path.exists(os.path.join(FLASH, 'settings.json')):
    os.remove(os.path.join(FLASH, 'settings.json'))

def _modules(pattern, prefix):
    """The module names of the files matching pattern under ROOT."""
    names = []
    for g in glob.glob(os.path.join(ROOT, pattern)):
        rel = os.path.relpath(g, ROOT)[len(prefix):-3]
        names.append(rel.replace(os.sep, '.'))
    return names

def discover_app_constructors():
    apps = []
    appClasses = []

    names_system = _modules('wasp/apps/system/*.py', 'wasp/')
    names_user = _modules('apps/*.py', '')
    names_watchface = _modules('watch_faces/*.py', '')
    modules = [ importlib.import_module(n) for n in names_system + names_user + names_watchface ]

    for m in modules:
        for sym in m.__dict__.keys():
            if len(sym) > 3 and sym[-3:] == 'App' and not sym in appClasses:
                constructor = m.__dict__[sym]
                sig = inspect.signature(constructor)
                if len(sig.parameters) == 0:
                    apps.append(constructor)
                    appClasses.append(sym)

    return apps

def pytest_generate_tests(metafunc):
    if 'constructor' in metafunc.fixturenames:
         metafunc.parametrize('constructor', discover_app_constructors())

@pytest.fixture(autouse=True)
def fresh_face():
    """Leave the watch face in front afresh, whatever the test touched."""
    yield
    import wasp
    system = wasp.system
    if system.app is system.quick_ring[0]:
        # A test that called foreground() itself left its state under the face
        system.app = None
    system.switch(system.quick_ring[0])

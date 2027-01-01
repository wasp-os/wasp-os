# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Michiel W. Beijen
"""iPhone notifications through the Apple Notification Center Service

Once an iPhone has paired (see pairing), the ble module subscribes to its
notifications; this module asks for the app, title and message of each new
one and shows it. It also sets the clock from the phone's Current Time
Service, at each connection and whenever the phone's time changes, and
passes what the phone plays (Apple Media Service) to the Music app, which
controls it with music().
"""

import ble
import pairing
import wasp

# GetNotificationAttributes: app identifier, title (64 bytes), message (200)
_ATTRS = b'\x00\x01\x40\x00\x03\xc8\x00'
_COUNT = 3

# AMS Remote Commands, by the names the Music app uses for Gadgetbridge
_COMMANDS = {'play': 0, 'pause': 1, 'next': 3, 'previous': 4,
             'volumeup': 5, 'volumedown': 6}

_pending = []   # UIDs (4 bytes each) waiting for their attributes
_busy = False
_data = b''
_commands = []  # Remote Commands waiting to go out
_fetches = []   # (entity, attribute) of values that came cut short
_fetching = None
_value = b''


def _text(b):
    # The phone cuts at a byte count, perhaps inside a character
    for cut in range(4):
        try:
            return str(b[:len(b) - cut], 'utf-8').replace('…', '...')
        except UnicodeError:
            pass
    return ''


def _parse(data):
    """The attributes, once the whole response is in, else None."""
    attrs = {}
    pos = 5
    for _ in range(_COUNT):
        if len(data) < pos + 3:
            return None
        n = data[pos + 1] | data[pos + 2] << 8
        if len(data) < pos + 3 + n:
            return None
        attrs[data[pos]] = data[pos + 3:pos + 3 + n]
        pos += 3 + n
    return attrs


def _show(uid, attrs):
    app = _text(attrs.get(0, b'')).split('.')[-1]
    wasp.system.notify(int.from_bytes(uid, 'little'), {
        'src': app,
        'title': _text(attrs.get(1, b'')),
        'body': _text(attrs.get(3, b'')),
    })
    wasp.watch.vibrator.pulse(ms=wasp.system.notify_duration)


def _next():
    global _busy, _data
    _data = b''
    _busy = False
    if _pending:
        _pending.pop(0)


def _request():
    global _busy, _fetching
    # One at a time goes out: what is refused now goes at the next record
    if _commands:
        r = ble.ams_command(_commands[0])
        if r is not False:
            _commands.pop(0)    # Sent, or the phone has gone
    if _pending and not _busy:
        _busy = ble.ancs_write(b'\x00' + _pending[0] + _ATTRS)
    if _fetches and _fetching is None:
        r = ble.ams_fetch(*_fetches[0])
        if r is not False:
            _fetching = _fetches.pop(0) if r else None


_artist = ''     # The artist as the phone sent it
_connect = False
_BULLET = b' \xe2\x80\xa2 '  # ' • ' in UTF-8


def _clean(artist):
    # Spotify adds ' - Video available', in the phone's language
    i = artist.find(' - Video ')
    return artist[:i] if i > 0 else artist


def _music(entity, attribute, value):
    global _artist, _connect
    info = wasp.system.musicinfo
    if entity == 0 and attribute == 1:   # Playback info: state,rate,time
        playing = value[:1] in (b'1', b'2', b'3')
        wasp.system.musicstate['state'] = 'play' if playing else 'pause'
        if hasattr(wasp.system, 'music_playing'):
            wasp.system.music_playing(playing)
    elif entity == 2 and attribute == 0:
        _artist = _clean(_text(value))
        if not _connect:
            info['artist'] = _artist
    elif entity == 2 and attribute == 2:
        # Spotify playing on a Connect speaker sends "title • artist" as
        # the title, and the speaker ("Listening on ...") as the artist
        _connect = _BULLET in value
        if _connect:
            title, artist = value.split(_BULLET, 1)
            info['track'], info['artist'] = _text(title), _clean(_text(artist))
        else:
            info['track'] = _text(value)
            info['artist'] = _artist


def music(name):
    """Send the Music app's command to the iPhone; False if it has no AMS."""
    if name not in _COMMANDS or not hasattr(ble, 'ams_command'):
        return False
    r = ble.ams_command(_COMMANDS[name])
    if r is None:
        return False
    if r is False:
        _commands.append(_COMMANDS[name])
    return True


def _set_time(d):
    year = d[0] | d[1] << 8
    t = (year, d[2], d[3], d[4], d[5], d[6])
    # 0 means unknown in a Current Time; take only a whole, valid time
    if year >= 2020 and 1 <= d[2] <= 12 and 1 <= d[3] <= 31 and \
            d[4] < 24 and d[5] < 60 and d[6] < 60:
        wasp.watch.rtc.set_localtime(t)


def _record(tag, d):
    global _data, _fetching, _value
    if tag is None:                      # End of a batch
        _request()
    elif tag == 78 and len(d) == 8:      # 'N' Notification Source
        event, flags, uid = d[0], d[1], d[4:8]
        if event == 2:                   # Removed
            wasp.system.unnotify(int.from_bytes(uid, 'little'))
        elif event == 0 and not flags & 4:  # Added, not pre-existing
            _pending.append(uid)
    elif tag == 68:                      # 'D' Data Source
        if not _busy:
            return
        _data += d
        attrs = _parse(_data)
        if attrs is not None:
            if _data[1:5] == _pending[0]:
                _show(_pending[0], attrs)
            _next()
    elif tag == 87:                      # 'W' Control Point written
        if d != b'\x00\x00':
            _next()                      # Gone already, or refused
    elif tag == 85:                      # 'U' AMS Entity Update
        _music(d[0], d[1], d[3:])
        if d[2] & 1 and (d[0], d[1]) not in _fetches:
            _fetches.append((d[0], d[1]))   # Cut short: get it whole
    elif tag == 76:                      # 'L' part of a fetched value
        _value += d
    elif tag == 77:                      # 'M' its last part
        if _fetching:
            _music(_fetching[0], _fetching[1], _value + d)
        _fetching = None
        _value = b''
    elif tag == 84 and len(d) == 10:     # 'T' Current Time
        _set_time(d)
    elif tag == 82:                      # 'R' subscribed
        _pending.clear()
        _next()


def start():
    pairing.start(_record, 512)

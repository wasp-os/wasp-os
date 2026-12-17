# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2020 Daniel Thompson
"""Gadgetbridge/Bangle.js protocol

Currently implemented messages are:

 * t:"notify", id:int, src,title,subject,body,sender,tel:string - new
   notification
 * t:"notify-", id:int - delete notification
 * t:"alarm", d:[{h,m},...] - set alarms
 * t:"find", n:bool - findDevice
 * t:"vibrate", n:int - vibrate
 * t:"weather", temp,hum,txt,wind,loc - weather report
 * t:"musicstate", state:"play/pause",position,shuffle,repeat - music
   play/pause/etc
 * t:"musicinfo", artist,album,track,dur,c(track count),n(track num) -
   currently playing music track
 * t:"call", cmd:"accept/incoming/outgoing/reject/start/end", name: "name", number: "+491234" - call
 * t:"ver" - ask for the version, answered with t:"ver", fw,hw:string

Every message, known or not, is answered with t:"status", bat:int,
chg:0/1, volt:float, which Gadgetbridge shows as the battery level.
"""

import io
import json
import os
import sys
import wasp
import time

try:
    from version import VERSION
except ImportError:
    VERSION = 'unknown'

# JSON compatibility
null = None
true = True
false = False

def _send(msg):
    # One write: scheduled code, such as an app sending a music command,
    # could otherwise print in the middle of the line
    sys.stdout.write(json.dumps(msg) + '\r\n')


def _info(msg):
    _send({'t': 'info', 'msg': msg})


def _error(msg):
    _send({'t': 'error', 'msg': msg})


def _status():
    battery = wasp.watch.battery
    _send({'t': 'status', 'bat': battery.level(),
           'chg': 1 if battery.charging() else 0,
           'volt': battery.voltage_mv() / 1000})


def _version():
    # The machine is such as 'COLMI P8 with NRF52832'
    _send({'t': 'ver', 'fw': VERSION,
           'hw': os.uname().machine.split(' with ')[0]})


def GB(cmd):
    task = cmd['t']
    del cmd['t']

    try:
        if task == 'find':
            wasp.watch.vibrator.pin(not cmd['n'])
        elif task == 'notify':
            id = cmd['id']
            del cmd['id']
            wasp.system.notify(id, cmd)
            wasp.watch.vibrator.pulse(ms=wasp.system.notify_duration)
        elif task == 'notify-':
            wasp.system.unnotify(cmd['id'])
        elif task == 'musicstate':
            wasp.system.toggle_music(cmd)
        elif task == 'musicinfo':
            wasp.system.set_music_info(cmd)
        elif task == 'weather':
            wasp.system.set_weather_info(cmd)
        elif task == 'ver':
            _version()
        else:
            pass
            #_info('Command "{}" is not implemented'.format(cmd))
    except Exception as e:
        msg = io.StringIO()
        sys.print_exception(e, msg)
        _error(msg.getvalue())
        msg.close()

    _status()

def send_cmd(cmd = ''):
    print('\r')
    for i in range(0, len(cmd), 20):
        print(cmd[i: i + 20], end='')
        time.sleep(0.2)
    print(' ')
    print(' ')
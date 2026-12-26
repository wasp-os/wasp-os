// SPDX-License-Identifier: LGPL-3.0-or-later
// What the companion does on the watch: the Python of wasptool's watch.py,
// printing JSON for the browser instead of Python values.

import {sleep} from '../lib/console.js';

// Sent as several small pieces: the heap on a watch that has been running
// for a while is fragmented, and one big piece may not compile
const INFO = [
  'import gc, os, wasp\ngc.collect()',
  "_i = {'board': os.uname().machine, 'micropython': os.uname().release}",
  'try:\n from version import VERSION\n _i[\'version\'] = VERSION\n' +
  "except ImportError:\n _i['version'] = None",
  "try:\n _i['flash_free'] = os.statvfs('/flash')[0] * os.statvfs('/flash')[4]\n" +
  "except OSError:\n _i['flash_free'] = None",
  "_i['battery'] = wasp.watch.battery.level()\n" +
  "_i['charging'] = bool(wasp.watch.battery.charging())\n" +
  "_i['voltage_mv'] = wasp.watch.battery.voltage_mv()",
  "_i['uptime'] = wasp.watch.rtc.uptime\n_i['time'] = wasp.watch.rtc.get_localtime()",
  "_i['bootloader'] = getattr(wasp.watch, 'bootloader', None)\n" +
  "_i['last_hang'] = getattr(wasp.watch, 'last_hang', None)",
];

export async function info(c) {
  for (const piece of INFO) await c.exec(piece);
  return c.json("gc.collect()\n_i['ram_free'] = gc.mem_free()\n" +
                'print(json.dumps(_i))\ndel _i');
}

// The watch's local time, as a Date in the browser's time zone
const toDate = t => new Date(t[0], t[1] - 1, t[2], t[3], t[4], t[5]);

// Seconds the watch is ahead of this computer (negative: behind)
export async function drift(c) {
  const before = Date.now();
  const t = await c.json('import wasp\nprint(json.dumps(wasp.watch.rtc.get_localtime()))');
  const host = (before + Date.now()) / 2;
  // The watch reports whole seconds: on average it is half a second on
  return Math.round((toDate(t).getTime() + 500 - host) / 1000);
}

// Like Python's time.localtime()[:8]: Monday is 0, the year day counts from 1
export function localtime(date) {
  const yday = Math.round((new Date(date.getFullYear(), date.getMonth(), date.getDate()) -
                           new Date(date.getFullYear(), 0, 1)) / 86400000) + 1;
  return [date.getFullYear(), date.getMonth() + 1, date.getDate(), date.getHours(),
          date.getMinutes(), date.getSeconds(), (date.getDay() + 6) % 7, yday];
}

// Set the watch to this computer's time. The watch only takes whole
// seconds: time a round trip, then send the next second so that it
// arrives as that second starts.
export async function setTime(c) {
  const start = Date.now();
  await c.exec('import wasp');
  const delay = (Date.now() - start) / 2;
  const target = Math.floor((Date.now() + delay) / 1000) * 1000 + 1000;
  await sleep(Math.max(0, target - delay - Date.now()));
  await c.exec(`wasp.watch.rtc.set_localtime((${localtime(new Date(target)).join(', ')}))`);
}

// The Alarm app, when it is enabled (in the Software app), and whether it
// is new enough to get and set the alarms
const ALARM_APP = "import wasp\n_a = [a for a in wasp.system.quick_ring + wasp.system.launcher_ring " +
                  "if type(a).__name__ == 'AlarmApp']\n" +
                  "_a = _a[0] if _a else None\n" +
                  "print('none' if _a is None else " +
                  "'ok' if hasattr(_a, 'get_alarms') else 'old')";

export class NotAvailable extends Error {}

async function alarmApp(c) {
  const state = (await c.exec(ALARM_APP)).trim();
  if (state === 'none') {
    throw new NotAvailable('The Alarm app is not enabled: enable it in the ' +
                           'Software app on the watch.');
  }
  if (state !== 'ok') {
    throw new NotAvailable("This firmware's Alarm app cannot get or set " +
                           'alarms yet: that needs a newer build.');
  }
}

// The alarms, as [hour, minute, days]: days is a bit mask with Monday as
// bit 0 and Sunday as bit 6, none for an alarm that goes off once, and
// ALARM_ON set if the alarm is on
export async function alarms(c) {
  await alarmApp(c);
  return c.json('print(json.dumps(_a.get_alarms()))\ndel _a');
}

export async function setAlarms(c, list) {
  if (list.length > MAX_ALARMS) throw new Error(`The watch has room for ${MAX_ALARMS} alarms`);
  await alarmApp(c);
  const tuples = list.map(([h, m, d]) => `(${h | 0}, ${m | 0}, ${d | 0})`).join(', ');
  await c.exec(`_a.set_alarms([${tuples}])\ndel _a`);
}

export const MAX_ALARMS = 4;
export const ALARM_ON = 0x80;
export const DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
export const REPEATS = {once: 0, daily: 0x7f, weekdays: 0x1f, weekends: 0x60};

export function formatDays(mask) {
  const days = mask & 0x7f;
  for (const [name, m] of Object.entries(REPEATS)) if (days === m) return name;
  return DAYS.filter((_, i) => days & (1 << i)).join(', ');
}

// The watch faces to choose from, and the one in use, by label
export async function faces(c) {
  const [labels, current] = await c.json(
      'import wasp, appregistry\nprint(json.dumps(([f[1] for f in appregistry.faces_list], ' +
      'type(wasp.system.quick_ring[0]).__name__[:-3])))');
  return {labels, current};
}

// Use the watch face with this label, and keep it after a restart
export async function setFace(c, label) {
  await c.exec('import wasp, appregistry\n' +
               `_f = [f for f in appregistry.faces_list if f[1] == ${JSON.stringify(label)}][0]\n` +
               "_f = '{}.{}App'.format(*_f)");
  await c.exec('_o = wasp.system.quick_ring[0]\n' +
               'wasp.system.register(_f, watch_face=True)\n' +
               "if hasattr(wasp.system, 'save_settings'):\n" +
               '    wasp.system.save_settings(face=_f)\n' +
               'if wasp.system.app is _o:\n' +
               '    wasp.system.switch(wasp.system.quick_ring[0])\n' +
               'del _f, _o');
}

export function buzz(c) {
  return c.exec('import wasp\nwasp.watch.vibrator.pulse(ms=600)');
}

// Files move in pieces of this many bytes, as in wasptool: each piece is
// one exec, and the watch must hold its code in RAM
const PIECE = 384;
const BINASCII = 'try:\n import binascii\nexcept ImportError:\n import ubinascii as binascii\n';
const GALLERY = 'gallery';
const py = s => JSON.stringify(s);

function base64(bytes) {
  let s = '';
  for (const b of bytes) s += String.fromCharCode(b);
  return btoa(s);
}

// Write bytes to a file on the watch; progress(done, total) after each piece
export async function push(c, bytes, remote, progress) {
  await c.exec(BINASCII + `_f = open(${py(remote)}, 'wb')`);
  try {
    for (let i = 0; i < bytes.length; i += PIECE) {
      await c.exec(`_f.write(binascii.a2b_base64('${base64(bytes.subarray(i, i + PIECE))}'))`);
      progress?.(Math.min(i + PIECE, bytes.length), bytes.length);
    }
  } finally {
    await c.exec('_f.close()\ndel _f');
  }
}

// The images in the gallery app's directory, by name
export async function images(c) {
  const names = await c.json(`import os\ntry:\n print(json.dumps(os.listdir(${py(GALLERY)})))\n` +
                             'except OSError:\n print(\'[]\')');
  return names.sort();
}

// Put an image in the gallery, replacing one with the same name
export async function addImage(c, bytes, name, progress) {
  const free = Number(await c.exec(
      "import os\n_s = os.statvfs('/flash')\nprint(_s[0] * _s[4])\ndel _s"));
  // Leave room for the logs and settings the system writes
  if (bytes.length + 8192 > free) {
    throw new Error(`Not enough room on the watch: the image needs ` +
                    `${Math.ceil(bytes.length / 1024)} KB, ${Math.floor(free / 1024)} KB is free.`);
  }
  // Upload next to gallery/, so the app never lists half an image
  const part = GALLERY + '.part';
  await push(c, bytes, part, progress);
  await c.exec(`import os\ntry:\n os.mkdir(${py(GALLERY)})\nexcept OSError:\n pass\n` +
               `os.rename(${py(part)}, ${py(GALLERY + '/' + name)})`);
}

export function removeImage(c, name) {
  return c.exec(`import os\nos.remove(${py(GALLERY + '/' + name)})`);
}

// The apps.json of the watch's ROMFS (see apps.js), or null if it has
// none, or none for its firmware
export function installedApps(c) {
  return c.json("try:\n with open('/rom/apps.json') as _f:\n  print(_f.read())\n del _f\n" +
                "except OSError:\n print('null')");
}

// While the ROMFS is written the watch shows this app, whose code is in
// RAM: the system keeps feeding the watchdog, and nothing runs from the
// flash being erased. As in wasptool's watch.py.
const ROMFS_START = [
  BINASCII + 'import vfs, wasp',
  'class _Updating:\n' +
  "    NAME = 'Updating'\n" +
  '    def foreground(self):\n' +
  '        d = wasp.watch.drawable\n' +
  '        d.fill()\n' +
  "        d.string('Updating apps', 0, 108, width=240)\n" +
  '        wasp.system.request_tick(1000)\n' +
  '    def tick(self, ticks):\n' +
  '        wasp.system.keep_awake()',
  'wasp.system.switch(_Updating())\nwasp.system.navigate = lambda *a: None\n' +
  "try:\n    vfs.umount('/rom')\nexcept OSError:\n    pass",
];

// Write a ROMFS image, then restart the watch: it disconnects. The first
// piece, with the header, goes last: an image cut short is not mounted,
// so the watch starts without those apps rather than crashing.
export async function writeRomfs(c, bytes, progress) {
  for (const piece of ROMFS_START) await c.exec(piece);
  const size = Number(await c.exec('print(len(vfs.rom_ioctl(2, 0)))'));
  if (bytes.length > size) {
    throw new Error(`The image is ${bytes.length} bytes, the watch has room for ${size}.`);
  }
  const r = Number(await c.exec(`print(vfs.rom_ioctl(3, 0, ${bytes.length}))`, 30000));
  if (r < 0) throw new Error(`Erasing the apps failed (${r}).`);
  const offsets = [];
  for (let i = PIECE; i < bytes.length; i += PIECE) offsets.push(i);
  offsets.push(0);
  let done = 0;
  for (const i of offsets) {
    const out = await c.exec(`_r = vfs.rom_ioctl(4, 0, ${i}, binascii.a2b_base64(` +
                             `'${base64(bytes.subarray(i, i + PIECE))}'))\nif _r:\n    print(_r)`);
    if (out.trim()) throw new Error(`Writing the apps failed at ${i} (${out.trim()}).`);
    done += Math.min(PIECE, bytes.length - i);
    progress?.(done, bytes.length);
  }
  // The watch restarts before it can answer
  await c.send('import machine\nmachine.reset()');
}

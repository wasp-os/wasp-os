// SPDX-License-Identifier: LGPL-3.0-or-later
// Run with: node --test tools/site/tests
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import test from 'node:test';
import {fileURLToPath} from 'node:url';

import * as apps from '../companion/apps.js';
import * as watch from '../companion/companion.js';
import {FakeWatch} from './fake_watch.mjs';

const enc = s => new TextEncoder().encode(s);
const b64 = s => Buffer.from(s).toString('base64');

// The same bytes as wasptool's romfs.py, which its tests hold to
// MicroPython's own writer
test('image matches wasptool', () => {
  const files = {'snake.mpy': 'x'.repeat(300), 'a.mpy': 'y'.repeat(127), VERSION: 'v'.repeat(200)};
  const tool = fileURLToPath(new URL('../../wasptool/src', import.meta.url));
  const py = 'import sys, json, base64\nfrom wasptool import romfs\n' +
             'f = {k: v.encode() for k, v in json.loads(sys.argv[1]).items()}\n' +
             'print(base64.b64encode(romfs.image(f)).decode())';
  let expected;
  try {
    expected = execFileSync('python3', ['-c', py, JSON.stringify(files)],
                            {env: {...process.env, PYTHONPATH: tool}}).toString().trim();
  } catch {
    return;  // No Python here: the byte layout tests below still run
  }
  const files8 = Object.fromEntries(Object.entries(files).map(([k, v]) => [k, enc(v)]));
  assert.equal(Buffer.from(apps.image(files8)).toString('base64'), expected);
});

test('image header and padding', () => {
  const img = apps.image({VERSION: enc('0.5')});
  assert.deepEqual([...img.subarray(0, 3)], [0xd2, 0xcd, 0x31]);
  assert.equal(img.length % 4, 0);
  assert.ok(Buffer.from(img).includes('VERSION\x02\x030.5'));
});

const entry = (module, kind = 'app', requires = [], mpy = 'M') => {
  const label = module.split('_').map(w => w[0].toUpperCase() + w.slice(1)).join('');
  return {module, class: label + 'App', label, kind, requires, size: mpy.length, mpy: b64(mpy)};
};
const CATALOG = {version: '0.5', romfs_size: 24576, apps: [
  entry('snake'), entry('stopwatch'), {...entry('clock', 'face', [], ''), builtin: true},
  entry('week_clock', 'face', ['clock']), entry('big', 'app', [], 'x'.repeat(30000))]};

test('registry like wasp.toml, with one face and the built-in one', () => {
  const r = apps.registry(CATALOG, ['stopwatch', 'snake'], 'week_clock', ['stopwatch']);
  assert.deepEqual(r.software, [['apps.user.snake', 'Snake']]);
  assert.deepEqual(r.faces, [['apps.user.week_clock', 'WeekClock'], ['apps.user.clock', 'Clock']]);
  assert.deepEqual(r.autoload, [['apps.user.week_clock.WeekClockApp', true, false, true],
                                ['apps.user.stopwatch.StopwatchApp', true, false, false],
                                ['apps.user.snake.SnakeApp', false, false, false]]);
  assert.deepEqual(apps.registry(CATALOG, [], 'clock').faces, [['apps.user.clock', 'Clock']]);
});

// A name in the image, after its length: week_clock.mpy holds clock.mpy
const has = (img, name) => img.includes(Buffer.concat([Buffer.from([name.length]), Buffer.from(name)]));

test('build leaves out the built-in face, and checks room', () => {
  assert.deepEqual(apps.closure(CATALOG, ['snake', 'week_clock']), ['snake', 'week_clock']);
  const img = Buffer.from(apps.build(CATALOG, ['snake'], 'week_clock'));
  for (const name of ['snake.mpy', 'week_clock.mpy', 'apps.json', 'VERSION']) assert.ok(has(img, name), name);
  assert.ok(!has(img, 'clock.mpy'));
  assert.throws(() => apps.build(CATALOG, ['snake'], 'snake'), /watch face/);
  assert.throws(() => apps.build(CATALOG, ['big'], 'clock'), /room/);
});

test('writeRomfs writes the header last, then resets', async () => {
  const fake = new FakeWatch(code => code.includes('len(vfs.rom_ioctl(2, 0))') ? '24576' :
                                     code.includes('rom_ioctl(3,') ? '4' : '');
  await fake.console.enter();
  const data = new Uint8Array(1000);
  const seen = [];
  await watch.writeRomfs(fake.console, data, done => seen.push(done));
  const writes = fake.ran.filter(c => c.includes('rom_ioctl(4,')).map(c => Number(c.match(/rom_ioctl\(4, 0, (\d+)/)[1]));
  assert.deepEqual(writes, [384, 768, 0]);
  assert.equal(seen.at(-1), 1000);
  assert.ok(fake.ran.at(-1).includes('machine.reset()'));
  assert.ok(fake.ran.every(c => c.length < 700));
});

test('writeRomfs refuses an image too big', async () => {
  const fake = new FakeWatch(code => code.includes('len(vfs.rom_ioctl(2, 0))') ? '100' : '');
  await fake.console.enter();
  await assert.rejects(watch.writeRomfs(fake.console, new Uint8Array(200)), /room for 100/);
});

test('room tells what still fits', () => {
  const small = apps.build(CATALOG, ['snake'], 'week_clock').length;
  // Room for snake and one more small app, not for big
  const c = {...CATALOG, romfs_size: small + 8};
  const r = apps.room(c, ['snake'], 'week_clock');
  assert.equal(r.used, small);
  assert.equal(r.free, 8);
  assert.equal(r.fits.snake, true);
  assert.equal(r.fits.clock, true);
  assert.equal(r.fits.big, false);
  assert.throws(() => apps.room(c, ['big'], 'clock'), /room/);
});

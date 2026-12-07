// SPDX-License-Identifier: LGPL-3.0-or-later
// Run with: node --test wasp/boards/browser/tests
import assert from 'node:assert/strict';
import test from 'node:test';

import {Display, transform, WIDTH} from '../wasp.mjs';

function display() {
  const d = new Display();
  d.memory = new Uint8Array(64);
  // Each write puts its bytes at the start of the memory
  d.send = (dc, bytes) => {
    d.memory.set(bytes);
    d.write(dc, 0, bytes.length);
  };
  return d;
}

function rgb(d, x, y) {
  const p = (y * WIDTH + x) * 4;
  return Array.from(d.pixels.slice(p, p + 3));
}

test('a window of pixels', () => {
  const d = display();
  d.send(0, [0x2a]); d.send(1, [0, 10, 0, 11]);
  d.send(0, [0x2b]); d.send(1, [0, 20, 0, 21]);
  d.send(0, [0x2c]);
  // Red, green, blue, white
  d.send(1, [0xf8, 0x00, 0x07, 0xe0, 0x00, 0x1f, 0xff, 0xff]);
  assert.deepEqual(rgb(d, 10, 20), [255, 0, 0]);
  assert.deepEqual(rgb(d, 11, 20), [0, 255, 0]);
  assert.deepEqual(rgb(d, 10, 21), [0, 0, 255]);
  assert.deepEqual(rgb(d, 11, 21), [255, 255, 255]);
  assert.deepEqual(rgb(d, 12, 20), [0, 0, 0]);
});

test('a pixel split over two writes', () => {
  const d = display();
  d.send(0, [0x2c]);
  d.send(1, [0xf8]);
  d.send(1, [0x00]);
  assert.deepEqual(rgb(d, 0, 0), [255, 0, 0]);
});

test('display off and on', () => {
  const d = display();
  d.send(0, [0x28]);
  assert.equal(d.on, false);
  d.send(0, [0x29]);
  assert.equal(d.on, true);
});

test('viper and native decorators are dropped', () => {
  const source = '@micropython.viper\ndef f(x: int) -> int:\n    return x\n' +
                 'class A:\n    @micropython.native\n    def g(self):\n        pass\n' +
                 '@micropython.asm_thumb\n';
  const out = transform(source).split('\n');
  assert.equal(out[0], '# @micropython.viper');
  assert.equal(out[4], '    # @micropython.native');
  // Line numbers stay the same, so tracebacks point at the right line
  assert.equal(out.length, source.split('\n').length);
  assert.equal(out[7], '@micropython.asm_thumb');
});

// The whole thing, on MicroPython's WebAssembly port: needs a build
// (uv run make browser MICROPYTHON=...) with a local MicroPython in it.
import {existsSync, readFileSync} from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../../../..');
const built = path.join(root, 'build-browser');
const haveBuild = existsSync(path.join(built, 'micropython', 'micropython.mjs'));

async function boot(hooks) {
  const {loadMicroPython} = await import(path.join(built, 'micropython', 'micropython.mjs'));
  const {start} = await import(path.join(built, 'wasp.mjs'));
  const names = JSON.parse(readFileSync(path.join(built, 'files.json'), 'utf8'));
  const files = Object.fromEntries(
    names.map(name => [name, readFileSync(path.join(built, 'wasp', name), 'utf8')]));
  const lines = [];
  const mp = await loadMicroPython({stdout: line => lines.push(line),
                                    stderr: line => lines.push(line)});
  const watch = start(mp, files, hooks);
  return {watch, lines};
}

const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));

function app(watch, lines) {
  watch.run('import wasp; print(type(wasp.system.app).__name__)');
  return lines.at(-1);
}

test('the watchdog interrupts a manager stuck in Python with the crash screen',
     {skip: !haveBuild}, async () => {
  const resets = [];
  const {watch, lines} = await boot({reset: hang => resets.push(hang)});
  // Generous reset period: the test's own pauses must not trip it
  watch.run('import watch; watch.WDT_GRACE_MS = 50; watch.WDT_RESET_MS = 2000');
  // Running: ticks keep the watchdog fed
  for (let i = 0; i < 5; i++) {
    watch.tick();
    await sleep(20);
  }
  assert.equal(resets.length, 0);
  watch.hang(false);
  await sleep(70);
  watch.tick();
  assert.equal(app(watch, lines), 'CrashApp');
  assert.match(lines.join('\n'), /Hang: the system manager was silent for \d+ ms/);
  // The manager runs on, and the watchdog is content again
  await sleep(70);
  watch.tick();
  assert.equal(resets.length, 0);
});

test('the watchdog resets a manager stuck in C', {skip: !haveBuild}, async () => {
  const resets = [];
  const {watch, lines} = await boot({reset: hang => resets.push(hang),
                                     lastHang: [0, 0, 0x01000000, 7000, 0]});
  watch.run('import watch; print(watch.last_hang); '
            + 'watch.WDT_GRACE_MS = 50; watch.WDT_RESET_MS = 300');
  assert.equal(lines.at(-1), '(0, 0, 16777216, 7000, False)');
  watch.tick();
  watch.hang(true);
  await sleep(70);
  watch.tick();
  assert.equal(resets.length, 0, 'not before the reset period');
  await sleep(300);
  watch.tick();
  assert.equal(resets.length, 1);
  const [pc, lr, xpsr, ms, button] = resets[0];
  assert.deepEqual([pc, lr, xpsr, button], [0, 0, 0x01000000, 0]);
  assert.ok(ms > 300, `silent for ${ms} ms`);
});

test('/flash survives a restart', {skip: !haveBuild}, async () => {
  const first = await boot({});
  first.watch.run("open('/flash/settings.json', 'w').write('{\"brightness\": 2}')\n"
                  + "import os; os.mkdir('/flash/logs/2026'); "
                  + "open('/flash/logs/2026/11-30.steps', 'wb').write(bytes(range(256)))");
  const flash = first.watch.flash();
  // Files only, with their directories in the path; wasp-os makes its
  // (empty) logs directory itself
  assert.deepEqual(Object.keys(flash).sort(), ['logs/2026/11-30.steps', 'settings.json']);
  const second = await boot({flash: JSON.parse(JSON.stringify(flash))});
  // The watch read its settings back at boot, and the nested file is intact
  second.watch.run("import wasp; print(wasp.system._brightness); "
                   + "print(open('/flash/logs/2026/11-30.steps', 'rb').read() == bytes(range(256)))");
  assert.deepEqual(second.lines.slice(-2), ['2', 'True']);
});

test('keeping the display on', {skip: !haveBuild}, async () => {
  const levels = [];
  const {watch} = await boot({backlight: level => levels.push(level)});
  watch.tick();
  // Blanking is due: a tick with the display kept on resets the timer
  watch.run('import wasp; wasp.system.sleep_at = wasp.watch.rtc.uptime - 1');
  watch.tick();
  assert.ok(!levels.includes(0), `backlight levels ${levels}`);
  // Let it blank
  watch.keepOn(false);
  watch.run('import wasp; wasp.system.sleep_at = wasp.watch.rtc.uptime - 1');
  watch.tick();
  assert.equal(levels.at(-1), 0);
});

test('viper pointers cover whole arrays', {skip: !haveBuild}, async () => {
  const {watch, lines} = await boot({});
  watch.run("import array\n"
            + "h = array.array('H', [0] * 64); i = array.array('i', [0] * 64); b = bytearray(64)\n"
            + "p = ptr16(h); p[63] = 65535\n"
            + "q = ptr32(i); q[63] = -1\n"
            + "r = ptr16(b); r[31] = 1; s = ptr32(b); s[14] = 1\n"
            + "print(h[63], i[63], b[62], b[56])");
  // The last item of each, and little-endian low bytes of the bytearray
  assert.equal(lines.at(-1), '65535 -1 1 1');
});

test('the heart rate app runs', {skip: !haveBuild}, async () => {
  const {watch, lines} = await boot({});
  watch.run("import wasp; wasp.system.switch([a for a in wasp.system.quick_ring + wasp.system.launcher_ring if a.NAME == 'Heart'][0])");
  // Enough ticks for the PPG to fill its buffer and analyse it, a few times
  for (let i = 0; i < 200; i++) {
    watch.run('import wasp; wasp.system.app.tick(1)');
  }
  watch.run('import wasp; print(type(wasp.system.app).__name__)');
  assert.equal(lines.at(-1), 'HeartApp');
  assert.ok(!lines.some(l => /Traceback/.test(l)), lines.join('\n'));
});

// SPDX-License-Identifier: LGPL-3.0-or-later
// Copyright (C) 2026 Michiel W. Beijen
//
// wasp-os in a browser: MicroPython's WebAssembly port runs the wasp-os
// Python code, and this module is the hardware around it. The page
// (index.html) and the tests (tests/) share it.

export const WIDTH = 240;
export const HEIGHT = 240;

// ST7789 commands that the simulation acts on
const CASET = 0x2a;
const RASET = 0x2b;
const RAMWR = 0x2c;
const DISPOFF = 0x28;
const DISPON = 0x29;

// CST816S gestures
export const Gesture = {DOWN: 1, UP: 2, LEFT: 3, RIGHT: 4, TAP: 5};

// The ST7789 display controller, decoding what the driver sends over SPI
// into RGBA pixels
export class Display {
  constructor() {
    this.pixels = new Uint8ClampedArray(WIDTH * HEIGHT * 4);
    for (let i = 3; i < this.pixels.length; i += 4) {
      this.pixels[i] = 255;
    }
    this.cmd = 0;
    this.cols = [0, WIDTH - 1];
    this.rows = [0, HEIGHT - 1];
    this.x = 0;
    this.y = 0;
    this.half = -1;
    this.on = true;
    this.dirty = true;
  }

  // The driver's SPI writes: D/C low for a command, high for its
  // parameters and pixels, at addr in the WebAssembly memory
  write(dc, addr, len) {
    const buf = this.memory.subarray(addr, addr + len);
    if (!dc) {
      this.cmd = buf[0];
      if (this.cmd === DISPOFF) {
        this.on = false;
        this.dirty = true;
      } else if (this.cmd === DISPON) {
        this.on = true;
        this.dirty = true;
      } else if (this.cmd === RAMWR) {
        this.x = this.cols[0];
        this.y = this.rows[0];
        this.half = -1;
      }
      return;
    }
    if (this.cmd === CASET || this.cmd === RASET) {
      const range = [(buf[0] << 8) | buf[1], (buf[2] << 8) | buf[3]];
      if (this.cmd === CASET) {
        this.cols = range;
      } else {
        this.rows = range;
      }
    } else if (this.cmd === RAMWR) {
      this.pixel(buf);
    }
  }

  pixel(buf) {
    const px = this.pixels;
    let i = 0;
    if (this.half >= 0) {
      // A pixel split over two writes
      this.put(px, (this.half << 8) | buf[0]);
      this.half = -1;
      i = 1;
    }
    for (; i + 1 < buf.length; i += 2) {
      this.put(px, (buf[i] << 8) | buf[i + 1]);
    }
    if (i < buf.length) {
      this.half = buf[i];
    }
    this.dirty = true;
  }

  put(px, rgb) {
    if (this.x < WIDTH && this.y < HEIGHT) {
      const p = (this.y * WIDTH + this.x) * 4;
      px[p] = ((rgb >> 8) & 0xf8) | (rgb >> 13);
      px[p + 1] = ((rgb >> 3) & 0xfc) | ((rgb >> 9) & 0x03);
      px[p + 2] = ((rgb << 3) & 0xf8) | ((rgb >> 2) & 0x07);
    }
    if (++this.x > this.cols[1]) {
      this.x = this.cols[0];
      if (++this.y > this.rows[1]) {
        this.y = this.rows[0];
      }
    }
  }
}

// The WebAssembly port has no native code emitter, so viper and native
// functions run as bytecode: drop their decorators and give viper code its
// pointer types (see install()).
export function transform(source) {
  return source.replace(/^([ \t]*)@micropython\.(viper|native)[ \t]*$/gm,
                        '$1# @micropython.$2');
}

const POINTERS = `
import builtins
import uctypes

def ptr8(buf):
    return buf

# len() counts items, not bytes, for an array('H') or array('i'), and this
# port's memoryview has no itemsize: count the bytes of a copy instead
def ptr16(buf):
    return uctypes.struct(uctypes.addressof(buf),
                          {'a': (uctypes.ARRAY, uctypes.UINT16 | len(bytes(buf)) // 2)},
                          uctypes.LITTLE_ENDIAN).a

def ptr32(buf):
    return uctypes.struct(uctypes.addressof(buf),
                          {'a': (uctypes.ARRAY, uctypes.INT32 | len(bytes(buf)) // 4)},
                          uctypes.LITTLE_ENDIAN).a

builtins.ptr8 = ptr8
builtins.ptr16 = ptr16
builtins.ptr32 = ptr32
del builtins, ptr8, ptr16, ptr32
`;

// Start wasp-os.
//
// mp:    a MicroPython instance (from loadMicroPython())
// files: {path: source} of the Python files, as laid out on the watch
// hooks: {backlight(level), motor(duty), powerOff(), reset(hang), lastHang,
//         flash}
//   reset(hang) is the watchdog resetting the watch after the system manager
//   hung, with the hang report [pc, lr, xpsr, ms, button] that the next start
//   should get back as lastHang (it becomes watch.last_hang).
//   flash is {path: base64} of files to put in /flash before wasp-os starts,
//   as flash() returned them: the watch's settings and other files it keeps.
//
// Returns {display, tick(), touch(gesture, x, y), button(pressed), charge(on),
// voltage(mv), step(), hang(hard), keepOn(on), flash(), run(code)}.
// keepOn(true) keeps the display from blanking, for watching the watch.
export function start(mp, files, hooks) {
  const display = new Display();
  // HEAPU8 is replaced when the memory grows, so look it up on each use
  Object.defineProperty(display, 'memory', {get: () => mp._module.HEAPU8});
  globalThis.waspDisplay = display;
  globalThis.waspBacklight = level => hooks.backlight?.(level);
  globalThis.waspMotor = duty => hooks.motor?.(duty);
  globalThis.waspPowerOff = () => hooks.powerOff?.();
  globalThis.waspReset = (pc, lr, xpsr, ms, button) =>
    hooks.reset?.([pc, lr, xpsr, ms, button]);
  globalThis.waspLastHang = () => hooks.lastHang ? hooks.lastHang.join(',') : '';

  for (const [path, source] of Object.entries(files)) {
    const parts = ('/wasp/' + path).split('/');
    for (let i = 2; i < parts.length; i++) {
      const dir = parts.slice(0, i).join('/');
      if (!mp.FS.analyzePath(dir).exists) {
        mp.FS.mkdir(dir);
      }
    }
    mp.FS.writeFile('/wasp/' + path,
                    path.endsWith('.py') ? transform(source) : source);
  }
  mp.FS.mkdir('/flash');
  for (const [path, b64] of Object.entries(hooks.flash ?? {})) {
    // Make the directories on the way, such as logs/2026 for the step logs
    let dir = '/flash';
    for (const part of path.split('/').slice(0, -1)) {
      dir += '/' + part;
      if (!mp.FS.analyzePath(dir).exists) {
        mp.FS.mkdir(dir);
      }
    }
    mp.FS.writeFile('/flash/' + path, Uint8Array.from(atob(b64), c => c.charCodeAt(0)));
  }

  // The files under /flash, {path: base64}
  function flash(dir = '') {
    const out = {};
    for (const name of mp.FS.readdir('/flash/' + dir)) {
      if (name === '.' || name === '..') {
        continue;
      }
      const path = dir ? dir + '/' + name : name;
      if (mp.FS.isDir(mp.FS.stat('/flash/' + path).mode)) {
        Object.assign(out, flash(path));
      } else {
        const bytes = mp.FS.readFile('/flash/' + path);
        out[path] = btoa(Array.from(bytes, b => String.fromCharCode(b)).join(''));
      }
    }
    return out;
  }

  mp.runPython(POINTERS);
  mp.runPython(`
import os, sys
sys.path.insert(0, '/wasp')
os.chdir('/flash')
import main
`);
  const main = mp.pyimport('main');

  return {
    display,
    tick: () => main.tick(),
    touch: (gesture, x, y) => main.touch(gesture, x, y),
    button: pressed => main.button(pressed ? 1 : 0),
    charge: on => main.charge(on),
    voltage: mv => main.voltage(mv),
    step: () => main.step(),
    hang: hard => main.hang(hard ? 1 : 0),
    keepOn: on => main.keep_on(on ? 1 : 0),
    flash,
    run: code => mp.runPython(code),
  };
}

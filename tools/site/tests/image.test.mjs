// SPDX-License-Identifier: LGPL-3.0-or-later
// Run with: node --test tools/site/tests
import assert from 'node:assert/strict';
import test from 'node:test';

import * as image from '../companion/image.js';
import * as watch from '../companion/companion.js';
import {FakeWatch} from './fake_watch.mjs';

// The RGB565 value at x, y of a bottom-up BMP
function pixel(data, x, y) {
  const v = new DataView(data.buffer);
  const width = v.getInt32(18, true), height = v.getInt32(22, true);
  const stride = (2 * width + 3) & ~3;
  return v.getUint16(v.getUint32(10, true) + (height - 1 - y) * stride + 2 * x, true);
}

test('bmp pads odd rows and flips them', () => {
  // 3x2: red, green, blue on top, white below
  const rgba = Uint8Array.from([255, 0, 0, 255, 0, 255, 0, 255, 0, 0, 255, 255,
                                ...Array(12).fill(255)]);
  const data = image.bmp(3, 2, rgba);
  assert.equal(data.length, 138 + 8 * 2);
  assert.deepEqual([0, 1, 2].map(x => pixel(data, x, 0)), [0xf800, 0x07e0, 0x001f]);
  assert.equal(pixel(data, 0, 1), 0xffff);
  // The same bytes as wasptool's image.bmp() writes
  assert.equal(new TextDecoder().decode(data.subarray(0, 2)), 'BM');
  assert.deepEqual([...data.subarray(54, 66)],
                   [0, 0xf8, 0, 0, 0xe0, 0x07, 0, 0, 0x1f, 0, 0, 0]);
});

test('nameFor', () => {
  assert.equal(image.nameFor('C:\\Photos\\Holiday photo (2).JPG'), 'Holiday_photo_2');
  assert.equal(image.nameFor('a'.repeat(40) + '.png'), 'a'.repeat(24));
  assert.equal(image.nameFor('((.jpg'), 'image');
  assert.ok(image.validName(image.nameFor('x y.png')));
  assert.ok(!image.validName('a/b'));
});

test('place keeps the screen covered, or centres', () => {
  // 480x240 filling the screen: it may slide sideways only, by 240
  const s = image.fillScale(480, 240);
  assert.deepEqual(image.place(480, 240, s, 50, 30), {scale: 1, x: 0, y: 0});
  assert.deepEqual(image.place(480, 240, s, -500, 0), {scale: 1, x: -240, y: 0});
  // Fitted, it sits in the middle with bars above and below
  const f = image.fitScale(480, 240);
  assert.deepEqual(image.place(480, 240, f, 0, 0), {scale: .5, x: 0, y: 60});
});

test('centre', () => {
  assert.deepEqual(image.centre(480, 240, 1), {scale: 1, x: -120, y: 0});
});

test('zoom keeps the middle where it is', () => {
  const v = image.zoom(1000, 1000, {scale: 1, x: -380, y: -380}, 2);
  assert.deepEqual(v, {scale: 2, x: -880, y: -880});
});

test('addImage uploads next to gallery/ and renames', async () => {
  const data = Uint8Array.from({length: 1000}, (_, i) => i & 0xff);
  const fake = new FakeWatch(code => code.includes('statvfs') ? '500000' :
                                     code.includes('listdir') ? '["b", "a"]' : '');
  await fake.console.enter();
  const seen = [];
  await watch.addImage(fake.console, data, 'cat', (done, total) => seen.push([done, total]));
  const sent = fake.ran.flatMap(c => [...c.matchAll(/a2b_base64\('([^']*)'\)/g)])
                       .map(m => Buffer.from(m[1], 'base64'));
  assert.deepEqual(new Uint8Array(Buffer.concat(sent)), data);
  assert.ok(fake.ran.some(c => c.includes("open(\"gallery.part\", 'wb')")));
  assert.match(fake.ran.at(-1), /os\.rename\("gallery\.part", "gallery\/cat"\)/);
  assert.deepEqual(seen.at(-1), [1000, 1000]);
  assert.deepEqual(await watch.images(fake.console), ['a', 'b']);
});

test('addImage refuses when the flash is full', async () => {
  const fake = new FakeWatch(code => code.includes('statvfs') ? '20000' : '');
  await fake.console.enter();
  await assert.rejects(watch.addImage(fake.console, new Uint8Array(115338), 'big'),
                       /Not enough room/);
  assert.ok(!fake.ran.some(c => c.includes('gallery.part')));
});

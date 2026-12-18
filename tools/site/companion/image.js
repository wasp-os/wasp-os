// SPDX-License-Identifier: LGPL-3.0-or-later
// Images for the gallery app: the RGB565 BMP files of wasptool's image.py,
// and the sums for cropping a picture to the watch's screen.

export const SIZE = 240;
const MASKS = [0xf800, 0x07e0, 0x001f];

// An RGB565 BMP with a V5 header, from RGBA pixels (as in ImageData)
export function bmp(width, height, rgba) {
  const stride = (2 * width + 3) & ~3;
  const offset = 14 + 124;
  const out = new Uint8Array(offset + stride * height);
  const v = new DataView(out.buffer);
  out.set([0x42, 0x4d]);
  v.setUint32(2, out.length, true);
  v.setUint32(10, offset, true);
  v.setUint32(14, 124, true);
  v.setInt32(18, width, true);
  v.setInt32(22, height, true);
  v.setUint16(26, 1, true);
  v.setUint16(28, 16, true);
  v.setUint32(30, 3, true);
  v.setUint32(34, stride * height, true);
  v.setInt32(38, 2835, true);
  v.setInt32(42, 2835, true);
  MASKS.forEach((m, i) => v.setUint32(54 + 4 * i, m, true));
  for (let y = 0; y < height; y++) {
    // BMP rows go from the bottom up
    let o = offset + (height - 1 - y) * stride;
    for (let i = 4 * width * y; i < 4 * width * (y + 1); i += 4, o += 2) {
      v.setUint16(o, (rgba[i] >> 3) << 11 | (rgba[i + 1] >> 2) << 5 | rgba[i + 2] >> 3, true);
    }
  }
  return out;
}

// A name for the image on the watch, from its file name
export function nameFor(filename) {
  const stem = filename.replace(/^.*[\\/]/, '').replace(/\.[^.]*$/, '');
  return stem.replace(/[^A-Za-z0-9_-]+/g, '_').replace(/^_+|_+$/g, '').slice(0, 24) || 'image';
}

export const validName = name => /^[A-Za-z0-9_-]{1,24}$/.test(name);

// Scales at which the image fits on the screen, or fills it
export const fitScale = (w, h) => Math.min(SIZE / w, SIZE / h);
export const fillScale = (w, h) => Math.max(SIZE / w, SIZE / h);

// Where the image goes on the screen, as {scale, x, y} for its top left
// corner: centred where it is smaller than the screen, and with no gap
// at the edges where it is larger
export function place(w, h, scale, x, y) {
  const along = (pos, size) => size <= SIZE ? (SIZE - size) / 2 :
      Math.min(0, Math.max(SIZE - size, pos));
  return {scale, x: along(x, w * scale), y: along(y, h * scale)};
}

// The image at this scale, in the middle of the screen
export const centre = (w, h, scale) =>
    place(w, h, scale, (SIZE - w * scale) / 2, (SIZE - h * scale) / 2);

// The same view at another scale, zoomed about the middle of the screen
export function zoom(w, h, view, scale) {
  const k = scale / view.scale, c = SIZE / 2;
  return place(w, h, scale, c - (c - view.x) * k, c - (c - view.y) * k);
}

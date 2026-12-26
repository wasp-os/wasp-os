// SPDX-License-Identifier: LGPL-3.0-or-later
// ROMFS images of wasp-os apps, put together from a catalogue: the same
// as wasptool's romfs.py. A catalogue (wasp-os-apps-<version>.json, from
// tools/mkromfs.py catalog) holds every app and watch face of a build,
// compiled; an image holds the ones picked, apps.json with the lists the
// watch's appregistry takes from it, and VERSION: the watch mounts only an
// image for its own firmware.

const enc = s => new TextEncoder().encode(s);

// MicroPython's ROMFS varint: 7 bits a byte, most significant first
function uint(value) {
  const out = [value & 0x7f];
  for (value = Math.floor(value / 128); value; value = Math.floor(value / 128)) {
    out.unshift(0x80 | (value & 0x7f));
  }
  return out;
}

const record = (kind, payload) => [...uint(kind), ...uint(payload.length), ...payload];

// An image of files ({name: Uint8Array}), padded to whole words
export function image(files) {
  const body = [];
  for (const name of Object.keys(files).sort()) {
    const n = enc(name);
    body.push(...record(5, [...uint(n.length), ...n, ...record(2, files[name])]));
  }
  const head = [0xd2, 0xcd, 0x31];
  let size = uint(body.length);
  if ((head.length + size.length + body.length) % 2) size = [0x80, ...size];
  const data = [...head, ...size, ...body];
  while (data.length % 4) data.push(0xff);
  return Uint8Array.from(data);
}

export class CatalogError extends Error {}

function base64(s) {
  return Uint8Array.from(atob(s), c => c.charCodeAt(0));
}

// apps.json for these modules, as tools/configure_wasp_apps.py makes it
// for a wasp.toml whose apps all load at startup. The watch has one watch
// face, plus those frozen into the firmware, so that the Faces app can go
// back to them.
export function registry(catalog, apps, face, quickRing = []) {
  const entry = Object.fromEntries(catalog.apps.map(a => [a.module, a]));
  if (entry[face]?.kind !== 'face') throw new CatalogError('Pick a watch face.');
  const faces = [face, ...catalog.apps.filter(a => a.kind === 'face' && a.builtin &&
                                                   a.module !== face).map(a => a.module)];
  const path = m => `apps.user.${m}.${entry[m].class}`;
  return {
    software: apps.filter(m => !quickRing.includes(m))
                  .map(m => [`apps.user.${m}`, entry[m].label]),
    faces: faces.map(m => [`apps.user.${m}`, entry[m].label]),
    autoload: [[path(face), true, false, true],
               ...apps.map(m => [path(m), quickRing.includes(m), false, false])],
    apps: [...apps],
    watchfaces: [face],
    quick_ring: quickRing.filter(m => apps.includes(m)),
  };
}

// The modules an image of these holds: with what they import, without
// those frozen into the firmware
export function closure(catalog, modules) {
  const entry = Object.fromEntries(catalog.apps.map(a => [a.module, a]));
  const wanted = [...modules];
  for (let i = 0; i < wanted.length; i++) {
    for (const r of entry[wanted[i]].requires) if (!wanted.includes(r)) wanted.push(r);
  }
  return wanted.filter(m => !entry[m].builtin);
}

// The image for these apps (module names) and this watch face
export function build(catalog, apps, face, quickRing = []) {
  const entry = Object.fromEntries(catalog.apps.map(a => [a.module, a]));
  const files = {};
  for (const m of closure(catalog, [...apps, face])) files[m + '.mpy'] = base64(entry[m].mpy);
  files['apps.json'] = enc(JSON.stringify(registry(catalog, apps, face, quickRing)));
  files.VERSION = enc(catalog.version);
  const data = image(files);
  if (data.length > catalog.romfs_size) {
    throw new CatalogError(`These take ${data.length} bytes, the watch has room for ` +
                           `${catalog.romfs_size}: leave some out.`);
  }
  return data;
}

// How much room these take, and for each app or face not picked yet
// whether it would still fit: a face replaces the one picked
export function room(catalog, apps, face, quickRing = []) {
  const used = build(catalog, apps, face, quickRing).length;
  const fits = {};
  for (const a of catalog.apps) {
    const picked = a.kind === 'face' ? a.module === face : apps.includes(a.module);
    if (a.builtin || picked) {
      fits[a.module] = true;
      continue;
    }
    try {
      if (a.kind === 'face') build(catalog, apps, a.module, quickRing);
      else build(catalog, [...apps, a.module], face, quickRing);
      fits[a.module] = true;
    } catch (e) {
      if (!(e instanceof CatalogError)) throw e;
      fits[a.module] = false;
    }
  }
  return {used, free: catalog.romfs_size - used, fits};
}

// The catalogue published with a firmware version, from releases.json
export async function published(version, base = '../') {
  const manifest = await (await fetch(new URL('releases.json', new URL(base, location.href)))).json();
  const release = manifest.releases.find(r => r.version === version);
  // Each board has the same apps: the .mpy files do not depend on it
  const file = release && Object.values(release.boards).map(b => b.files?.apps).find(Boolean);
  if (!file) return null;
  const response = await fetch(new URL(file.url, new URL(manifest.url || base, location.href)));
  if (!response.ok) throw new Error(`Could not fetch ${file.url}`);
  return response.json();
}

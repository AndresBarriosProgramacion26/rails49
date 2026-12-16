#!/usr/bin/env node
/**
 * A stand-in occupancy service, for checking the live view by hand (#331).
 *
 * It serves the built page and the live contract from one origin, because
 * that is what the page expects: `/live` is on the page's own origin and there
 * is no setting for anything else. One command therefore puts both on the LAN,
 * which is what the check on a real iPhone or iPad needs — see
 * `README.md` § Checking the live view against a service.
 *
 * It is not the service. The real one is occupancy-service, and the
 * contract it follows is that project's `LIVE.md`. This answers `latest`,
 * `events` and the archive with made-up data so that a person can see frames,
 * sensor states, L0 boxes and a frame rate on a device, and every optional
 * field of `LIVE.md` with real PNG patches for the Details panel (#332).
 * `POST /live/align` answers the frame unchanged (#410).
 * `PUT /live/classify-paused` makes every sensor read `unknown` with the reason
 * `classifier paused` until it is set running again (#1871). Frames go on
 * coming meanwhile, with no scores, patches or stage times (#1877).
 * The made-up detector runs on one frame each `every_s`, 10 s at the start.
 * Between runs `latest` carries the same `l0`, and `l0_age_ms` in `timings` says
 * how old it is (#1958). `PUT /live/detect-every` sets the interval, the wait in
 * progress included. `PUT /live/detect-paused` drops the `l0` and starts no run
 * until it is set running again, which runs the detector at once. Both hold
 * until the stand-in stops (#1908). Any other method on a `PUT` path or on
 * `align` answers 404.
 *
 * Node's http and fs only: no dependency, nothing to install, and nothing here
 * is built or typechecked by the gate.
 *
 *     node bin/live-stub.mjs [--port 8080] [--fps 5] [--no-frames] [--churn]
 *                            [--power-off] [--archive <dir>]
 *
 * `--no-frames` answers `latest` with only the `json` part, which is how the
 * service says it has no frame: the page should keep its last picture, show
 * "No picture from the camera", read every sensor `unknown` with the reason, and
 * drop the rate to 0. `--churn` drops every `events` client every 20 s, which is
 * what the real service does after a save and what makes the page re-read the
 * manifest. `--power-off` holds track power off for the whole run: each new
 * frame is served with no `l0`, drift reading, scores, patches or stage times,
 * and each sensor reads `unknown` with the reason `track power off` where it has
 * no reason of its own, as `LIVE.md` § A frame that was not scored says (#1908).
 *
 * The archive is a version 5 folder of r49's FORMAT.md, served at
 * `/live/archive/`: the list of files at `GET /live/archive/` and each file
 * under it. `--archive <dir>` serves that folder and accepts writes into it,
 * which is what the editor saves to (#333): `PUT` and `DELETE` per file, the
 * SHA-256 of the manifest in `ETag`, `If-Match` on every write, 412 on a stale
 * one and 411 on a body with no `Content-Length`. The folder's `sensors.json` is
 * also what `latest` keys its L1 on, so the live view and the editor agree
 * about which sensors exist. Without the flag the stand-in serves its own
 * made-up archive and no `ETag`, which is a read-only archive from the page's
 * side. `POST /live/reference`, the create and the corpus are not served.
 *
 * `occupancy-service`'s `live-check` passes against it; see `README.md`.
 */

import { createServer } from 'node:http';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { mkdir, readdir, readFile, unlink, writeFile } from 'node:fs/promises';
import { crc32, deflateSync } from 'node:zlib';
import { dirname, extname, join, normalize, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = resolve(fileURLToPath(new URL('..', import.meta.url)));
const DIST = join(ROOT, 'ui', 'dist');

const args = process.argv.slice(2);
const flag = name => args.includes(name);
/**
 * An option's value, or `fallback` where it was not given.
 *
 * A name with nothing after it, or the next flag after it, is a mistake rather
 * than a value — `--archive --churn` would otherwise serve a folder called
 * `--churn`, and the page would find no service with nothing on screen to say
 * why.
 */
const option = (name, fallback) => {
  const at = args.indexOf(name);
  if (at === -1) return fallback;
  const value = args[at + 1];
  if (value === undefined || value.startsWith('--')) {
    console.error(`live-stub: ${name} needs a value`);
    process.exit(2);
  }
  return value;
};

const PORT = Number(option('--port', '8080'));
const FPS = Number(option('--fps', '5'));
const NO_FRAMES = flag('--no-frames');
const CHURN = flag('--churn');
/** Track power off for the whole run: nothing is scored. */
const POWER_OFF = flag('--power-off');
/** The folder served, and written, at `/live/archive/`, or null for the built-in archive. */
const ARCHIVE = option('--archive', null);

/**
 * One real JPEG, 320x240: a dark pane with a length of track across it.
 *
 * Embedded rather than checked in beside this file, so the whole stand-in is
 * one file somebody can read, and real rather than synthesised because the
 * point of the check is that a device decodes what the service sends.
 * Nothing moves in the picture; what moves is the car in `l0`, which is what
 * flips the sensors and is the thing worth watching.
 */
const FRAME_JPEG = Buffer.from(
  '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' +
  'AAAAAAAAAAAAAAAAAAAAAAAAP//Z',

  'base64'
);

/** The frame the service serves, which `camera.resolution` has to agree with. */
const RESOLUTION = { width: 320, height: 240 };

/** The y the track runs along, and where the sensors sit. */
const TRACK_Y = 120;

/**
 * The built-in archive's manifest.
 *
 * Calibrated so that DPT resolves to 20: 100 px over 44.84 model mm in N scale
 * (gauge 8.96875 mm). Without a DPT the page has no track width and draws no
 * sensor at its real size. The camera height is what the page asks for in its
 * settings dialog where a layout has none. The reference image is the frame.
 */
const MANIFEST = {
  version: 5,
  id: 'live-stub',
  layout: {
    name: 'live-stub',
    scale: 'N',
    calibration: {
      camera_height_mm: 1500,
      points: [
        { px: { x: 0, y: 0 }, world: { x: 0, y: 0, z: 0 } },
        { px: { x: 100, y: 0 }, world: { x: 44.84, y: 0, z: 0 } },
      ],
    },
    // Drawn as a centerline while Details is open (#332).
    tracks: [
      {
        nodes: [
          { x: 0, y: TRACK_Y, heading: 0 },
          { x: RESOLUTION.width, y: TRACK_Y, heading: 0 },
        ],
      },
    ],
  },
  camera: { resolution: RESOLUTION },
  reference: 'reference.jpg',
};

/** The built-in archive's sensors file. */
const SENSORS = {
  sensors: [
    { id: 'stub-west', name: 'West', x: 60, y: TRACK_Y },
    { id: 'stub-middle', name: 'Middle', x: 160, y: TRACK_Y },
    { id: 'stub-east', name: 'East', x: 260, y: TRACK_Y },
    // Always `unknown`: the page should show this service's own words for why.
    { id: 'stub-refused', name: 'Refused', x: 160, y: 40 },
  ],
};

/** The built-in archive's files, by path. */
const BUILT_IN = new Map([
  ['manifest.json', Buffer.from(JSON.stringify(MANIFEST, null, 2))],
  ['reference.jpg', FRAME_JPEG],
  ['sensors.json', Buffer.from(JSON.stringify(SENSORS, null, 2))],
]);

/**
 * The sensors `latest` keys L1 on: the folder's `sensors.json` with
 * `--archive`, and the built-in ones otherwise.
 *
 * Re-read after every write, because the editor's save is what changes it.
 */
let archiveSensors = SENSORS.sensors;

/** Read the folder's sensors file into {@link archiveSensors}; none where there is no file. */
function readArchiveSensors() {
  if (ARCHIVE === null) return;
  try {
    archiveSensors = JSON.parse(readFileSync(join(ARCHIVE, 'sensors.json'), 'utf8')).sensors ?? [];
  } catch (err) {
    archiveSensors = [];
    if (err.code !== 'ENOENT') console.warn(`live-stub: unreadable sensors.json in ${ARCHIVE}: ${err.message}`);
  }
}

/** The sensors L1 is keyed on. */
const sensors = () => archiveSensors;

readArchiveSensors();

/** How long the car is, in frame pixels. */
const CAR_LENGTH = 90;

/** Frames are numbered from one, so a restart is visibly a different id. */
let frameNumber = 0;
/** `PUT /live/classify-paused`: while set, every sensor reads `unknown`. Not stored. */
let classifierPaused = false;
/** `PUT /live/detect-paused`: while set, `latest` has no `l0`. Not stored. */
let detectorPaused = false;
/** Whether frames are served unscored: track power off or the classifier paused. */
const unscored = () => POWER_OFF || classifierPaused;
/** `PUT /live/detect-every`: the detector's interval that `detector` reports. Not stored. */
let detectorEvery = 10;
/** Where the car's centre is, which advances with each frame. */
let carX = 0;
/** When the newest frame came, in ms. */
let frameAt = Date.now();
/** When the detector last ran, in ms. */
let detectedAt = 0;
/** The newest L0 as `latest` carries it, or null where there is none. */
let l0 = null;

/** Whoever is waiting on `latest` for a frame newer than the one they have. */
const waiting = new Set();
/** Every open `events` response. */
const streams = new Set();

/** The reason this stand-in gives for a sensor it cannot answer. */
const REFUSED = 'this stand-in never answers this sensor';
/** The reason every sensor carries with `--no-frames`. */
const NO_FRAME_REASON = 'no frames';

const frameId = () => `stub-${frameNumber}`;

/** Each sensor's entry as last sent on `events`, by id. */
let published = l1();
/**
 * How many times each sensor's L1 has changed: every sensor served at startup,
 * and any that a save adds while this runs.
 */
const changes = Object.fromEntries(sensors().map(sensor => [sensor.id, 0]));
/** The last message the `occupancy` profile published per sensor, as `last_messages` holds it. */
const lastMessages = {};

/** A PNG chunk: length, type, data and CRC. */
function chunk(type, data) {
  const head = Buffer.alloc(8);
  head.writeUInt32BE(data.length, 0);
  head.write(type, 4, 'latin1');
  const crc = Buffer.alloc(4);
  crc.writeUInt32BE(crc32(Buffer.concat([head.subarray(4), data])), 0);
  return Buffer.concat([head, data, crc]);
}

/** A real PNG, `size` square, one RGB colour with a darker border. */
function png(size, [r, g, b]) {
  const header = Buffer.alloc(13);
  header.writeUInt32BE(size, 0);
  header.writeUInt32BE(size, 4);
  header.set([8, 2, 0, 0, 0], 8);
  const rows = [];
  for (let y = 0; y < size; y++) {
    const row = [0];
    for (let x = 0; x < size; x++) {
      const edge = x < 2 || y < 2 || x >= size - 2 || y >= size - 2;
      row.push(...(edge ? [r >> 1, g >> 1, b >> 1] : [r, g, b]));
    }
    rows.push(Buffer.from(row));
  }
  return Buffer.concat([
    Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]),
    chunk('IHDR', header),
    chunk('IDAT', deflateSync(Buffer.concat(rows))),
    chunk('IEND', Buffer.alloc(0)),
  ]);
}

/** A patch per state, so the panel's patches change as the car passes. */
const PATCH_PNGS = {
  occupied: png(48, [220, 60, 60]),
  clear: png(48, [60, 180, 90]),
  unknown: png(48, [140, 150, 165]),
};

setInterval(() => {
  frameNumber++;
  carX = (carX + 14) % (RESOLUTION.width + CAR_LENGTH);
  frameAt = Date.now();
  if (frameAt - detectedAt >= detectorEvery * 1000) detect();
  for (const resolveWaiter of waiting) resolveWaiter();
  waiting.clear();
  // `events` carries each change.
  const now = l1();
  for (const [id, entry] of Object.entries(now)) {
    if (JSON.stringify(entry) === JSON.stringify(published[id])) continue;
    for (const stream of streams) sendEvent(stream, id, entry);
    changes[id] = (changes[id] ?? 0) + 1;
    lastMessages[id] = { occupancy: { message: entry, time: new Date().toISOString() } };
  }
  published = now;
}, Math.max(20, Math.round(1000 / FPS)));

if (CHURN) {
  setInterval(() => {
    for (const stream of streams) stream.end();
    streams.clear();
  }, 20_000);
}

/** The car as one detection, in reference pixels: `camera.resolution` pixels before the alignment. */
function car() {
  return {
    centre: { x: carX, y: TRACK_Y },
    length: CAR_LENGTH,
    width: 42,
    angle: 0,
    class: 'stock',
    confidence: 0.91,
  };
}

/** Run the detector on the newest frame. Paused or with track power off, there is no run. */
function detect() {
  if (detectorPaused || POWER_OFF) return;
  detectedAt = Date.now();
  l0 = { frame_id: frameId(), captured_at: new Date(frameAt).toISOString(), detections: [car()] };
}

detect();

/** L1: one entry per sensor of the archive, as `LIVE.md` requires. */
function l1() {
  const box = car();
  const states = {};
  for (const sensor of sensors()) {
    // A sensor's own reason comes first, as the service's does.
    if (sensor.id === 'stub-refused') {
      states[sensor.id] = { state: 'unknown', reason: REFUSED };
    } else if (NO_FRAMES) {
      states[sensor.id] = { state: 'unknown', reason: NO_FRAME_REASON };
    } else if (POWER_OFF) {
      states[sensor.id] = { state: 'unknown', reason: 'track power off' };
    } else if (classifierPaused) {
      states[sensor.id] = { state: 'unknown', reason: 'classifier paused' };
    } else {
      const covered = Math.abs(sensor.x - box.centre.x) < box.length / 2;
      states[sensor.id] = covered
        ? { state: 'occupied', confidence: box.confidence }
        : { state: 'clear' };
    }
  }
  return states;
}

/** Each sensor's made-up P(occupied): how much of the car covers it. */
function scores() {
  const box = car();
  return Object.fromEntries(
    sensors().map(sensor => {
      const off = Math.abs(sensor.x - box.centre.x) / box.length;
      return [sensor.id, Math.round(Math.max(0.02, Math.min(0.98, 1.5 - 2 * off)) * 100) / 100];
    })
  );
}

/**
 * The JSON part of a `latest` answer, with every optional field.
 *
 * @param patchIds the sensors whose patch goes in this answer, in part order;
 *                 empty unless `?patches=1` was asked.
 */
function payload(patchIds) {
  // What an answer with no frame still carries. `LIVE.md`: `detector`,
  // `last_messages` and `drift` do not come from the served frame; `camera`
  // reports the camera, which is what says it is lost.
  const optional = {
    detector: { state: 'ok', engine: 'stub', device: 'CPU', every_s: detectorEvery, paused: detectorPaused },
    last_messages: lastMessages,
    camera: NO_FRAMES ? { state: 'lost' } : { state: 'ok', rate_fps: FPS, frame_age_ms: 12 },
    // With track power off from the start the drift check has had no frame.
    drift: NO_FRAMES
      ? { unmeasured: 'no frames' }
      : POWER_OFF
      ? { unmeasured: 'no reading yet' }
      : { px: 1.5, alignment: [1, 0, 1.5, 0, 1, 0, 0, 0, 1], error_px: 0.4, tolerance_px: 5, past: false },
  };
  if (NO_FRAMES) {
    return { version: 1, frame_id: null, captured_at: null, l1: l1(), ...optional };
  }
  return {
    version: 1,
    frame_id: frameId(),
    captured_at: new Date(frameAt).toISOString(),
    l1: l1(),
    ...(l0 === null ? {} : { l0 }),
    // `LIVE.md` § A frame that was not scored: with track power off or the
    // classifier paused, the frame comes with no scores, patches or stage times.
    ...(unscored() ? {} : { scores: scores() }),
    threshold: 0.5,
    ...(patchIds.length > 0
      ? { patches: Object.fromEntries(patchIds.map((id, i) => [id, `patch-${i}`])) }
      : {}),
    changes,
    ...(unscored()
      ? {}
      : {
          timings: {
            capture_ms: 2.5,
            decode_ms: 11,
            cut_ms: 1.25,
            classify_ms: 30,
            rate_fps: FPS,
            ...(l0 === null ? {} : { l0_age_ms: Date.now() - Date.parse(l0.captured_at) }),
          },
        }),
    classifier: { engine: 'stub', device: 'CPU', version: '0.0.0', paused: classifierPaused },
    ...optional,
  };
}

const BOUNDARY = 'liveStubBoundary';

/**
 * One `latest` answer: the `json` part, the `frame` part where there is one,
 * then each patch as `patch-0`, `patch-1`, ... in the order `json.patches` names them.
 */
function writeMultipart(res, json, frame, patchPngs = []) {
  const parts = [
    Buffer.from(
      `--${BOUNDARY}\r\nContent-Disposition: form-data; name="json"\r\n` +
        `Content-Type: application/json\r\n\r\n${JSON.stringify(json)}\r\n`
    ),
  ];
  if (frame !== null) {
    parts.push(
      Buffer.from(
        `--${BOUNDARY}\r\nContent-Disposition: form-data; name="frame"; filename="frame.jpg"\r\n` +
          'Content-Type: image/jpeg\r\n\r\n'
      ),
      frame,
      Buffer.from('\r\n')
    );
  }
  for (const [i, bytes] of patchPngs.entries()) {
    parts.push(
      Buffer.from(
        `--${BOUNDARY}\r\nContent-Disposition: form-data; name="patch-${i}"; filename="patch-${i}.png"\r\n` +
          'Content-Type: image/png\r\n\r\n'
      ),
      bytes,
      Buffer.from('\r\n')
    );
  }
  parts.push(Buffer.from(`--${BOUNDARY}--\r\n`));
  const body = Buffer.concat(parts);
  res.writeHead(200, {
    'content-type': `multipart/form-data; boundary=${BOUNDARY}`,
    'content-length': String(body.length),
    'cache-control': 'no-store',
  });
  res.end(body);
}

function writeJson(res, json, status = 200) {
  const body = Buffer.from(JSON.stringify(json));
  res.writeHead(status, {
    'content-type': 'application/json',
    'content-length': String(body.length),
    'cache-control': 'no-store',
  });
  res.end(body);
}

/** Wait up to about 1 s for the next frame, or until the caller leaves. */
function nextFrame(req) {
  return new Promise(done => {
    const give = () => {
      clearTimeout(timer);
      waiting.delete(give);
      done();
    };
    const timer = setTimeout(give, 1000);
    waiting.add(give);
    req.on('close', give);
  });
}

/**
 * Answer `latest`, as `LIVE.md` states it.
 *
 * With `after` set to the current id, wait up to about 1 s for a newer frame,
 * then answer with what there is. With no frames, wait about 1 s and answer
 * with only the `json` part.
 */
async function latest(req, res, after, patches) {
  if (NO_FRAMES || after === frameId()) await nextFrame(req);
  if (res.writableEnded || req.destroyed) return;
  if (NO_FRAMES) {
    writeMultipart(res, payload([]), null);
    return;
  }
  // `stub-refused` has no patch, so its cell stays empty.
  const states = l1();
  const patchIds =
    patches && !unscored() ? Object.keys(states).filter(id => id !== 'stub-refused') : [];
  writeMultipart(
    res,
    payload(patchIds),
    FRAME_JPEG,
    patchIds.map(id => PATCH_PNGS[states[id].state])
  );
}

/** One sensor's L1 entry on `events`, with its id in `sensor`. */
function sendEvent(res, id, entry) {
  res.write(`data: ${JSON.stringify({ sensor: id, ...entry })}\n\n`);
}

/** The event stream: every sensor's state on connect, then each change. */
function events(res) {
  res.writeHead(200, {
    'content-type': 'text/event-stream',
    'cache-control': 'no-store',
    connection: 'keep-alive',
  });
  for (const [id, entry] of Object.entries(published)) sendEvent(res, id, entry);
  streams.add(res);
  const beat = setInterval(() => res.write(': beat\n\n'), 15_000);
  res.on('close', () => {
    clearInterval(beat);
    streams.delete(res);
  });
}

const TYPES = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.mjs': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.ico': 'image/x-icon',
};

/** Serve the built page, falling back to `index.html`. */
async function serveStatic(req, res, pathname) {
  const wanted = pathname === '/' ? '/index.html' : pathname;
  const onDisk = join(DIST, normalize(wanted).replace(/^(\.\.[/\\])+/, ''));
  try {
    const body = await readFile(onDisk);
    res.writeHead(200, { 'content-type': TYPES[extname(onDisk)] ?? 'application/octet-stream' });
    res.end(body);
  } catch {
    try {
      const body = await readFile(join(DIST, 'index.html'));
      res.writeHead(200, { 'content-type': 'text/html; charset=utf-8' });
      res.end(body);
    } catch {
      res.writeHead(404, { 'content-type': 'text/plain' });
      res.end(`Nothing built at ${DIST}. Run: pnpm --filter @occupancy/ui build\n`);
    }
  }
}

/** The archive path prefix every file of it hangs off. */
const ARCHIVE_PREFIX = '/live/archive/';

const sha256 = bytes => createHash('sha256').update(bytes).digest('hex');

/** Whether a segment of `name` starts with a dot, which an archive ignores. */
const isDotPath = name => name.split('/').some(segment => segment.startsWith('.'));

/** Where the archive folder keeps its manifest. */
const manifestPath = () => join(ARCHIVE, 'manifest.json');

/**
 * The archive's version: the SHA-256 of its `manifest.json` in double quotes,
 * or null where there is none to read.
 *
 * One version for the whole archive rather than one per file, because that is
 * what makes a save atomic from the page's side: every write of one save
 * carries the version the page opened at, and a copy somebody else moved on
 * refuses all of them.
 */
async function archiveEtag() {
  try {
    return `"${sha256(await readFile(manifestPath()))}"`;
  } catch {
    return null;
  }
}

/** Every file of the folder, by its path from the root, sorted, leaving out dot paths. */
async function folderNames() {
  const entries = await readdir(ARCHIVE, { recursive: true, withFileTypes: true });
  return entries
    .filter(entry => entry.isFile())
    .map(entry => join(entry.parentPath, entry.name).slice(resolve(ARCHIVE).length + 1).split(sep).join('/'))
    .filter(name => !isDotPath(name))
    .sort();
}

/** The archive's files, by path: the folder's with `--archive`, the built-in ones otherwise. */
async function archiveFiles() {
  if (ARCHIVE === null) return BUILT_IN;
  const files = new Map();
  for (const name of await folderNames()) files.set(name, await readFile(join(ARCHIVE, name)));
  return files;
}

/** `GET /live/archive/`: every file with its size and SHA-256, in order of path. */
async function listFiles(res) {
  const files = [...(await archiveFiles())].map(([path, bytes]) => ({
    path,
    size: bytes.length,
    sha256: sha256(bytes),
  }));
  writeJson(res, { files });
}

/**
 * The name of a request's file, decoded, or null for a name the archive does
 * not hold: one with a dot segment, or one that would leave the folder.
 *
 * The page percent-encodes each segment, so this decodes before it checks — a
 * decoded `%2F` or a `..` would otherwise address anything on the machine.
 */
function archiveName(pathname) {
  let name;
  try {
    name = decodeURIComponent(pathname.slice(ARCHIVE_PREFIX.length));
  } catch {
    return null;
  }
  if (name === '' || isDotPath(name)) return null;
  if (ARCHIVE === null) return name;
  const root = resolve(ARCHIVE);
  const onDisk = resolve(root, normalize(name));
  return onDisk.startsWith(root + sep) ? name : null;
}

/** The whole request body, as one buffer. */
function readBody(req) {
  return new Promise((resolve_, reject) => {
    const chunks = [];
    req.on('data', chunk => chunks.push(chunk));
    req.on('end', () => resolve_(Buffer.concat(chunks)));
    req.on('error', reject);
  });
}

/**
 * A request under `/live/archive/`: the list, a file, or a write.
 *
 * The rules are `LIVE.md`'s saving rules, which is what makes this worth
 * running the built page against by hand (#333): `If-Match` on every write,
 * 412 where it is not the version on disk, 411 for a body with no
 * `Content-Length`, and the new version in the answer to a `manifest.json`
 * write so the page can go on saving without reloading. The built-in archive
 * has no `ETag`, and answers every write 405.
 */
async function archiveRequest(req, res, pathname) {
  const reading = req.method === 'GET' || req.method === 'HEAD';
  if (reading && pathname === ARCHIVE_PREFIX) {
    await listFiles(res);
    return;
  }
  const name = archiveName(pathname);
  if (name === null) {
    writeJson(res, { error: 'no such file in the archive' }, 404);
    return;
  }

  if (reading) {
    const body = ARCHIVE === null ? BUILT_IN.get(name) : await readFile(join(ARCHIVE, name)).catch(() => undefined);
    if (body === undefined) {
      writeJson(res, { error: 'no such file in the archive' }, 404);
      return;
    }
    const etag = ARCHIVE !== null && name === 'manifest.json' ? await archiveEtag() : null;
    res.writeHead(200, {
      'content-type': TYPES[extname(name)] ?? 'application/octet-stream',
      'content-length': String(body.length),
      'cache-control': 'no-store',
      ...(etag === null ? {} : { etag }),
    });
    res.end(req.method === 'HEAD' ? undefined : body);
    return;
  }

  if (ARCHIVE === null || (req.method !== 'PUT' && req.method !== 'DELETE')) {
    res.writeHead(405, { allow: ARCHIVE === null ? 'GET' : 'GET, HEAD, PUT, DELETE', 'content-length': '0' });
    res.end();
    return;
  }

  // The length is required, not inferred: a chunked body would have the file
  // on disk depend on a connection staying up.
  if (req.method === 'PUT' && req.headers['content-length'] === undefined) {
    writeJson(res, { error: 'a write needs a Content-Length' }, 411);
    return;
  }

  const current = await archiveEtag();
  if (req.headers['if-match'] !== current) {
    writeJson(
      res,
      { error: `If-Match ${req.headers['if-match'] ?? '(absent)'} is not ${current ?? '(no archive)'}` },
      412
    );
    return;
  }

  const onDisk = join(ARCHIVE, name);
  if (req.method === 'PUT') {
    await mkdir(dirname(onDisk), { recursive: true });
    await writeFile(onDisk, await readBody(req));
  } else {
    // Already gone is the state the caller wanted.
    await unlink(onDisk).catch(() => undefined);
  }
  if (name === 'sensors.json') readArchiveSensors();
  // The manifest is the version, so only its own write answers with a new
  // one — and that is the one the page carries into the writes after it.
  const etag = req.method === 'PUT' && name === 'manifest.json' ? await archiveEtag() : null;
  res.writeHead(204, { ...(etag === null ? {} : { etag }), 'content-length': '0' });
  res.end();
}

/**
 * The JSON object a `PUT` body holds, or null once the request is refused as
 * `LIVE.md` says: 411 with no `Content-Length`, 422 `body/json` for anything
 * but a JSON object.
 */
async function objectIn(req, res) {
  if (req.headers['content-length'] === undefined) {
    writeJson(res, { error: 'a body needs a Content-Length' }, 411);
    return null;
  }
  let sent;
  try {
    sent = JSON.parse(await readBody(req));
  } catch {
    sent = undefined;
  }
  if (sent === null || typeof sent !== 'object' || Array.isArray(sent)) {
    writeJson(res, { error: 'body/json' }, 422);
    return null;
  }
  return sent;
}

/** The boolean of a `{"paused": <boolean>}` body, or null once the request is refused. */
async function pausedIn(req, res) {
  const sent = await objectIn(req, res);
  if (sent === null) return null;
  if (typeof sent.paused !== 'boolean') {
    writeJson(res, { error: 'paused/boolean' }, 422);
    return null;
  }
  return sent.paused;
}

function noContent(res) {
  res.writeHead(204, { 'content-length': '0' });
  res.end();
}

function notFound(res) {
  res.writeHead(404, { 'content-length': '0' });
  res.end();
}

/** `PUT /live/classify-paused`: `{"paused": <boolean>}`, answered as `LIVE.md` says. */
async function classifyPaused(req, res) {
  const paused = await pausedIn(req, res);
  if (paused === null) return;
  classifierPaused = paused;
  published = l1();
  noContent(res);
}

/** `PUT /live/detect-paused`: `{"paused": <boolean>}`, answered as `LIVE.md` says. */
async function detectPaused(req, res) {
  const paused = await pausedIn(req, res);
  if (paused === null) return;
  if (paused !== detectorPaused) {
    detectorPaused = paused;
    l0 = null;
    detect();
  }
  noContent(res);
}

/** `PUT /live/detect-every`: `{"seconds": <number above 0>}`, answered as `LIVE.md` says. */
async function detectEvery(req, res) {
  const sent = await objectIn(req, res);
  if (sent === null) return;
  if (typeof sent.seconds !== 'number' || !Number.isFinite(sent.seconds) || sent.seconds <= 0) {
    writeJson(res, { error: 'seconds/number' }, 422);
    return;
  }
  detectorEvery = sent.seconds;
  noContent(res);
}

/**
 * `POST /live/align` (#410): the frame back unchanged, as the service answers
 * with nothing to measure against. The stand-in fits no alignment.
 */
async function align(req, res) {
  if (req.headers['content-length'] === undefined) {
    writeJson(res, { error: 'a frame needs a Content-Length' }, 411);
    return;
  }
  const body = await readBody(req);
  res.writeHead(200, {
    'content-type': 'image/jpeg',
    'content-length': String(body.length),
    'cache-control': 'no-store',
  });
  res.end(body);
}

const server = createServer((req, res) => {
  const url = new URL(req.url ?? '/', `http://${req.headers.host ?? 'localhost'}`);
  if (url.pathname.startsWith(ARCHIVE_PREFIX)) {
    // Caught, not floated: an aborted upload or an unwritable path would
    // otherwise be an unhandled rejection, and that ends the stand-in in the
    // middle of a hand-check.
    archiveRequest(req, res, url.pathname).catch(err => {
      console.error(`live-stub: ${req.method} ${url.pathname} failed`, err);
      if (!res.headersSent) writeJson(res, { error: String(err) }, 500);
      else res.end();
    });
    return;
  }
  switch (url.pathname) {
    case '/live/latest':
      void latest(req, res, url.searchParams.get('after'), url.searchParams.get('patches') === '1');
      return;
    case '/live/events':
      events(res);
      return;
    case '/live/classify-paused':
    case '/live/detect-paused':
    case '/live/detect-every':
      if (req.method === 'PUT') {
        answer(req, res, url.pathname, WRITES[url.pathname]);
      } else {
        notFound(res);
      }
      return;
    case '/live/align':
      if (req.method === 'POST') {
        answer(req, res, url.pathname, align);
      } else {
        notFound(res);
      }
      return;
  }
  void serveStatic(req, res, url.pathname);
});

/** The handler of each `PUT` path that sets a switch or a value while the stand-in runs. */
const WRITES = {
  '/live/classify-paused': classifyPaused,
  '/live/detect-paused': detectPaused,
  '/live/detect-every': detectEvery,
};

/** Run `handler`, answering 500 where it fails. */
function answer(req, res, pathname, handler) {
  handler(req, res).catch(err => {
    console.error(`live-stub: ${req.method} ${pathname} failed`, err);
    if (!res.headersSent) writeJson(res, { error: String(err) }, 500);
    else res.end();
  });
}

server.listen(PORT, '0.0.0.0', () => {
  // `--port 0` takes a free port; this is the one it got.
  const { port } = server.address();
  console.log(`live-stub: serving ${DIST} and /live on port ${port}`);
  console.log(`  this machine:  http://localhost:${port}/`);
  console.log('  on the LAN:    http://<this machine’s IP>:' + port + '/');
  console.log(
    `  ${FPS} frames/s, ${NO_FRAMES ? 'no frames' : 'frames on'}` +
      `${POWER_OFF ? ', track power off' : ''}${CHURN ? ', churning events' : ''}`
  );
  console.log(
    ARCHIVE === null
      ? '  archive:       the built-in one, read-only (no ETag)'
      : `  archive:       ${resolve(ARCHIVE)}, writable`
  );
});

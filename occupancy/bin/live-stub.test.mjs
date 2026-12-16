/**
 * `bin/live-stub.mjs` serves a version 5 archive through the routes the page
 * opens and saves it with (occupancy-service `LIVE.md` § `<base>/archive/`):
 * the list, each file, and saving with `If-Match`. `@rails49/r49` reads what
 * it serves, so a format the page would refuse fails here.
 *
 *     node --test bin/live-stub.test.mjs
 */

import { spawn } from 'node:child_process';
import { request } from 'node:http';
import { createHash } from 'node:crypto';
import { mkdtemp, mkdir, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { after, afterEach, before, beforeEach, describe, test } from 'node:test';
import assert from 'node:assert/strict';
import { R49Archive, calibrationFit } from '@rails49/r49';

const STUB = new URL('live-stub.mjs', import.meta.url).pathname;

/** The stub started with `args` on a free port, and its base URL once it listens. */
async function start(args = []) {
  const child = spawn(process.execPath, [STUB, '--port', '0', ...args], { stdio: ['ignore', 'pipe', 'inherit'] });
  const port = await new Promise((resolve, reject) => {
    let out = '';
    child.stdout.on('data', chunk => {
      out += chunk;
      const found = /on port (\d+)/.exec(out);
      if (found) resolve(Number(found[1]));
    });
    child.on('exit', code => reject(new Error(`live-stub exited with ${code}: ${out}`)));
  });
  return { child, base: `http://127.0.0.1:${port}/live` };
}

/** The `ArchiveFiles` of the archive at `base`, as the page's `ServiceFiles` reads and writes it. */
function serviceFiles(base, etag) {
  const url = name => `${base}/archive/${name.split('/').map(encodeURIComponent).join('/')}`;
  return {
    async list() {
      const answer = await fetch(`${base}/archive/`);
      assert.equal(answer.status, 200);
      return (await answer.json()).files.map(file => file.path);
    },
    async read(name) {
      const answer = await fetch(url(name));
      return answer.status === 404 ? null : new Uint8Array(await answer.arrayBuffer());
    },
    async write(name, bytes) {
      const answer = await fetch(url(name), { method: 'PUT', headers: { 'If-Match': etag }, body: bytes });
      assert.equal(answer.status, 204, `PUT ${name}`);
    },
    async remove(name) {
      const answer = await fetch(url(name), { method: 'DELETE', headers: { 'If-Match': etag } });
      assert.equal(answer.status, 204, `DELETE ${name}`);
    },
  };
}

/** `PUT`s `body` to `path`, a string as it is and anything else as JSON, and gives the answer. */
const put = (base, path, body) =>
  fetch(`${base}/${path}`, { method: 'PUT', body: typeof body === 'string' ? body : JSON.stringify(body) });

/** The JSON part of `latest`, of a frame newer than `seen` where it is given. */
async function latest(base, seen) {
  const query = seen === undefined ? '' : `?after=${seen.frame_id}`;
  return JSON.parse((await (await fetch(`${base}/latest${query}`)).formData()).get('json'));
}

const sha256 = bytes => createHash('sha256').update(bytes).digest('hex');

/** The reason the stand-in gives for `stub-refused`, which no other reason replaces. */
const REFUSED = 'this stand-in never answers this sensor';

/** Every sensor of `l1` `unknown` with `reason`, but `stub-refused` with its own. */
function assertUnknown(l1, reason) {
  for (const [id, entry] of Object.entries(l1)) {
    assert.deepEqual(entry, { state: 'unknown', reason: id === 'stub-refused' ? REFUSED : reason }, id);
  }
}

describe('the built-in archive', () => {
  let stub;
  before(async () => (stub = await start()));
  after(() => stub.child.kill());

  test('lists its files with their size and SHA-256, and is not stored', async () => {
    const answer = await fetch(`${stub.base}/archive/`);
    assert.equal(answer.status, 200);
    assert.equal(answer.headers.get('cache-control'), 'no-store');
    const { files } = await answer.json();
    assert.deepEqual(
      files.map(file => file.path),
      ['manifest.json', 'reference.jpg', 'sensors.json']
    );
    for (const file of files) {
      const bytes = new Uint8Array(await (await fetch(`${stub.base}/archive/${file.path}`)).arrayBuffer());
      assert.equal(file.size, bytes.length);
      assert.equal(file.sha256, sha256(bytes));
    }
  });

  test('opens as a version 5 archive with sensors and a track, read-only', async () => {
    const manifest = await fetch(`${stub.base}/archive/manifest.json`);
    assert.equal(manifest.headers.get('etag'), null);
    const archive = await R49Archive.load(serviceFiles(stub.base, null));
    assert.equal(archive.getManifest().version, 5);
    assert.equal(archive.getManifest().reference, 'reference.jpg');
    assert.equal(archive.getManifest().layout.tracks.length, 1);
    assert.deepEqual(
      archive.getSensors().map(sensor => sensor.id),
      ['stub-west', 'stub-middle', 'stub-east', 'stub-refused']
    );
    const put = await fetch(`${stub.base}/archive/sensors.json`, { method: 'PUT', body: '{}' });
    assert.equal(put.status, 405);
    assert.equal(put.headers.get('allow'), 'GET');
  });

  test('has a camera height above its calibration points, so the page asks for nothing', async () => {
    const archive = await R49Archive.load(serviceFiles(stub.base, null));
    const manifest = archive.getManifest();
    assert.equal(manifest.layout.calibration.camera_height_mm, 1500);
    assert.equal(calibrationFit(manifest).cameraHeightFits, true);
  });

  test('keys L1 on the sensors file', async () => {
    const form = await (await fetch(`${stub.base}/latest`)).formData();
    const json = JSON.parse(form.get('json'));
    assert.deepEqual(Object.keys(json.l1), ['stub-west', 'stub-middle', 'stub-east', 'stub-refused']);
  });
});

describe('the classifier switch', () => {
  let stub;
  before(async () => (stub = await start()));
  after(() => stub.child.kill());

  const put = body =>
    fetch(`${stub.base}/classify-paused`, { method: 'PUT', body: typeof body === 'string' ? body : JSON.stringify(body) });
  const classifier = async () => JSON.parse((await (await fetch(`${stub.base}/latest`)).formData()).get('json'));

  test('pauses and resumes, and each sensor reads unknown while paused, one with its own reason', async () => {
    assert.equal((await classifier()).classifier.paused, false);
    assert.equal((await put({ paused: true })).status, 204);
    const paused = await classifier();
    assert.equal(paused.classifier.paused, true);
    assertUnknown(paused.l1, 'classifier paused');
    assert.equal((await put({ paused: false })).status, 204);
    assert.equal((await classifier()).classifier.paused, false);
  });

  test('serves each new frame while paused, with no scores, patches or stage times', async () => {
    assert.equal((await put({ paused: true })).status, 204);
    let seen = null;
    const ids = [];
    for (let i = 0; i < 2; i++) {
      const query = seen === null ? 'patches=1' : `patches=1&after=${seen}`;
      const form = await (await fetch(`${stub.base}/latest?${query}`)).formData();
      const json = JSON.parse(form.get('json'));
      assert.ok(form.get('frame') instanceof Blob);
      assert.equal(json.scores, undefined);
      assert.equal(json.patches, undefined);
      assert.equal(json.timings, undefined);
      assert.equal(form.get('patch-0'), null);
      assertUnknown(json.l1, 'classifier paused');
      seen = json.frame_id;
      ids.push(seen);
    }
    assert.notEqual(ids[0], ids[1]);
    assert.equal((await put({ paused: false })).status, 204);
  });

  test('refuses a body that is not a JSON object with a boolean', async () => {
    assert.equal((await put('not json')).status, 422);
    const answer = await put({ paused: 1 });
    assert.equal(answer.status, 422);
    assert.deepEqual(await answer.json(), { error: 'paused/boolean' });
  });
});

describe('--power-off', () => {
  let stub;
  before(async () => (stub = await start(['--power-off'])));
  after(() => stub.child.kill());

  test('serves each new frame unscored and with no drift reading, with each sensor unknown for track power off but one with its own reason', async () => {
    let seen = null;
    const ids = [];
    for (let i = 0; i < 2; i++) {
      const query = seen === null ? 'patches=1' : `patches=1&after=${seen}`;
      const form = await (await fetch(`${stub.base}/latest?${query}`)).formData();
      const json = JSON.parse(form.get('json'));
      assert.ok(form.get('frame') instanceof Blob);
      assert.equal(json.scores, undefined);
      assert.equal(json.patches, undefined);
      assert.equal(json.timings, undefined);
      assert.equal(form.get('patch-0'), null);
      assert.equal(json.l0, undefined);
      assert.deepEqual(json.drift, { unmeasured: 'no reading yet' });
      assert.deepEqual(Object.keys(json.l1), ['stub-west', 'stub-middle', 'stub-east', 'stub-refused']);
      assertUnknown(json.l1, 'track power off');
      seen = json.frame_id;
      ids.push(seen);
    }
    assert.notEqual(ids[0], ids[1]);
  });

  test('puts track power off before a paused classifier, and holds it after the classifier runs again', async () => {
    const put = paused =>
      fetch(`${stub.base}/classify-paused`, { method: 'PUT', body: JSON.stringify({ paused }) });
    for (const paused of [true, false]) {
      assert.equal((await put(paused)).status, 204);
      const json = JSON.parse((await (await fetch(`${stub.base}/latest`)).formData()).get('json'));
      assertUnknown(json.l1, 'track power off');
    }
  });

  test('sends each sensor as unknown for track power off on events, but one with its own reason', async () => {
    const controller = new AbortController();
    const answer = await fetch(`${stub.base}/events`, { signal: controller.signal });
    const reader = answer.body.getReader();
    let text = '';
    while ((text.match(/^data: /gm) ?? []).length < 4) text += new TextDecoder().decode((await reader.read()).value);
    controller.abort();
    const events = text.match(/^data: .*$/gm).map(line => JSON.parse(line.slice('data: '.length)));
    for (const event of events) {
      assert.equal(event.reason, event.sensor === 'stub-refused' ? REFUSED : 'track power off');
    }
  });
});

describe('the detector', () => {
  let stub;
  before(async () => (stub = await start()));
  after(() => stub.child.kill());

  test('is sent as an ok detector with its interval, running', async () => {
    assert.deepEqual((await latest(stub.base)).detector, {
      state: 'ok',
      engine: 'stub',
      device: 'CPU',
      every_s: 10,
      paused: false,
    });
  });

  test('pauses with no L0, and runs again with it', async () => {
    assert.equal((await put(stub.base, 'detect-paused', { paused: true })).status, 204);
    const paused = await latest(stub.base);
    assert.equal(paused.detector.paused, true);
    assert.equal(paused.l0, undefined);
    assert.equal((await put(stub.base, 'detect-paused', { paused: false })).status, 204);
    const running = await latest(stub.base);
    assert.equal(running.detector.paused, false);
    assert.ok(running.l0);
  });

  test('takes a new interval', async () => {
    assert.equal((await put(stub.base, 'detect-every', { seconds: 2.5 })).status, 204);
    assert.equal((await latest(stub.base)).detector.every_s, 2.5);
  });

  test('refuses a body that is not a JSON object, a paused that is not a boolean and seconds not above 0', async () => {
    const before = (await latest(stub.base)).detector;
    for (const path of ['detect-paused', 'detect-every']) {
      const answer = await put(stub.base, path, '[]');
      assert.equal(answer.status, 422);
      assert.deepEqual(await answer.json(), { error: 'body/json' });
    }
    const paused = await put(stub.base, 'detect-paused', { paused: 'yes' });
    assert.equal(paused.status, 422);
    assert.deepEqual(await paused.json(), { error: 'paused/boolean' });
    for (const body of ['{"seconds": 0}', '{"seconds": "5"}', '{"seconds": 1e999}', '{}']) {
      const answer = await put(stub.base, 'detect-every', body);
      assert.equal(answer.status, 422, body);
      assert.deepEqual(await answer.json(), { error: 'seconds/number' });
    }
    assert.deepEqual((await latest(stub.base)).detector, before);
  });

  test('refuses a body with no Content-Length', async () => {
    const before = (await latest(stub.base)).detector;
    for (const [path, body] of [
      ['detect-paused', { paused: !before.paused }],
      ['detect-every', { seconds: before.every_s + 1 }],
    ]) {
      const status = await new Promise((resolve, reject) => {
        // `fetch` sends a Content-Length for every body. A write before `end` goes chunked.
        const req = request(`${stub.base}/${path}`, { method: 'PUT' }, res => {
          res.resume();
          resolve(res.statusCode);
        });
        req.on('error', reject);
        req.write(JSON.stringify(body));
        req.end();
      });
      assert.equal(status, 411, path);
    }
    assert.deepEqual((await latest(stub.base)).detector, before);
  });
});

describe('the L0', () => {
  let stub;
  beforeEach(async () => (stub = await start(['--fps', '20'])));
  afterEach(() => stub.child.kill());

  const sinceL0 = (json, l0) => Date.parse(json.captured_at) - Date.parse(l0.captured_at);

  test('stays the same within the interval, and is a newer one after it', async () => {
    const first = await latest(stub.base);
    const second = await latest(stub.base, first);
    assert.notEqual(second.frame_id, first.frame_id);
    assert.deepEqual(second.l0, first.l0);

    assert.equal((await put(stub.base, 'detect-every', { seconds: 0.3 })).status, 204);
    let { l0 } = second;
    let json = second;
    for (let newer = 0; newer < 2; ) {
      json = await latest(stub.base, json);
      if (sinceL0(json, l0) < 300) {
        assert.deepEqual(json.l0, l0);
      } else if (json.l0.frame_id !== l0.frame_id) {
        assert.ok(Date.parse(json.l0.captured_at) - Date.parse(l0.captured_at) >= 300);
        l0 = json.l0;
        newer++;
      }
    }
  });

  test('comes with its age, and neither is there while the detector is paused', async () => {
    const first = await latest(stub.base);
    const second = await latest(stub.base, first);
    assert.ok(second.timings.l0_age_ms >= sinceL0(second, second.l0));
    assert.equal((await put(stub.base, 'detect-paused', { paused: true })).status, 204);
    const paused = await latest(stub.base);
    assert.equal(paused.l0, undefined);
    assert.ok(paused.timings);
    assert.equal(paused.timings.l0_age_ms, undefined);
  });

  test('is a new one at once when the detector runs again, and not when it was running', async () => {
    const first = await latest(stub.base);
    assert.equal((await put(stub.base, 'detect-paused', { paused: true })).status, 204);
    const paused = await latest(stub.base, first);
    assert.equal((await put(stub.base, 'detect-paused', { paused: false })).status, 204);
    const running = await latest(stub.base);
    assert.ok(Date.parse(running.l0.captured_at) >= Date.parse(paused.captured_at));
    const next = await latest(stub.base, running);
    assert.equal((await put(stub.base, 'detect-paused', { paused: false })).status, 204);
    assert.deepEqual((await latest(stub.base, next)).l0, running.l0);
  });
});

test('a wrong method on a PUT path or on align answers 404', async () => {
  const stub = await start();
  const assertNotFound = async (path, method) => {
    const answer = await fetch(`${stub.base}/${path}`, { method });
    assert.equal(answer.status, 404, `${method} ${path}`);
    // With no page built, the static file server answers 404 too, with a body.
    assert.equal(await answer.text(), '', `${method} ${path}`);
  };
  try {
    for (const path of ['classify-paused', 'detect-paused', 'detect-every']) {
      for (const method of ['GET', 'POST']) {
        await assertNotFound(path, method);
      }
    }
    await assertNotFound('align', 'GET');
  } finally {
    stub.child.kill();
  }
});

describe('an --archive folder', () => {
  let stub;
  let folder;
  const manifest = {
    version: 5,
    id: 'yard',
    layout: { scale: 'N' },
    camera: { resolution: { width: 320, height: 240 } },
    reference: 'reference.jpg',
  };

  before(async () => {
    folder = await mkdtemp(join(tmpdir(), 'live-stub-'));
    await writeFile(join(folder, 'manifest.json'), JSON.stringify(manifest));
    await writeFile(join(folder, 'reference.jpg'), Uint8Array.from([1, 2, 3]));
    await writeFile(join(folder, 'sensors.json'), JSON.stringify({ sensors: [{ id: 'yard-1', x: 10, y: 20 }] }));
    await mkdir(join(folder, '.hidden'));
    await writeFile(join(folder, '.hidden', 'x.jpg'), 'x');
    stub = await start(['--archive', folder]);
  });
  after(async () => {
    stub.child.kill();
    await rm(folder, { recursive: true, force: true });
  });

  test("lists the folder's files, leaving out dot paths", async () => {
    const { files } = await (await fetch(`${stub.base}/archive/`)).json();
    assert.deepEqual(
      files.map(file => file.path),
      ['manifest.json', 'reference.jpg', 'sensors.json']
    );
  });

  test("serves the manifest with the SHA-256 of its bytes as its ETag", async () => {
    const answer = await fetch(`${stub.base}/archive/manifest.json`);
    const bytes = await readFile(join(folder, 'manifest.json'));
    assert.equal(answer.headers.get('etag'), `"${sha256(bytes)}"`);
  });

  test('saves a new image and its label file under images/, as the page does', async () => {
    const etag = (await fetch(`${stub.base}/archive/manifest.json`)).headers.get('etag');
    const archive = await R49Archive.load(serviceFiles(stub.base, etag));
    await archive.addImage('images/a.jpg', Uint8Array.from([9, 9]));
    archive.getImages().find(image => image.filename === 'images/a.jpg').labeled_complete = true;
    await archive.save();

    assert.deepEqual([...(await readFile(join(folder, 'images', 'a.jpg')))], [9, 9]);
    const label = JSON.parse(await readFile(join(folder, 'images', 'a.jpg.json'), 'utf8'));
    assert.equal(label.labeled_complete, true);
  });

  test('refuses a write with a stale If-Match', async () => {
    const answer = await fetch(`${stub.base}/archive/sensors.json`, {
      method: 'PUT',
      headers: { 'If-Match': '"stale"' },
      body: '{"sensors": []}',
    });
    assert.equal(answer.status, 412);
  });
});

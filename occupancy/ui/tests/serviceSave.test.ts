import { describe, it, expect, vi, afterEach } from 'vitest';
import { MANIFEST_VERSION, R49Archive, type ManifestData } from '@rails49/r49';
import { EditSession } from '../src/editSession.js';
import { ServiceFiles } from '../src/serviceArchive.js';
import { AUTOSAVE_MS, ServiceSave, type SaveOutcome } from '../src/serviceSave.js';
import { jsonBytes, serveArchive, textOf, type StandIn } from './serviceStandIn.js';

/**
 * Saving one session to an occupancy service, against a stand-in for the
 * service, with nothing mounted.
 */

const BASE = '/live';

const MANIFEST: ManifestData = {
  version: MANIFEST_VERSION,
  id: 'archive',
  layout: { name: 'Served', scale: 'N', calibration: { points: [] } },
  camera: { resolution: { width: 640, height: 480 } },
  reference: 'ref.jpg',
};

/** The stand-in serving an archive of the manifest and its reference image. */
function serve(): StandIn {
  return serveArchive(
    new Map([
      ['manifest.json', jsonBytes(MANIFEST)],
      ['ref.jpg', new Uint8Array([1, 2, 3])],
    ])
  );
}

/** What a test watches: the session, its files, the saver and each outcome it told of. */
interface Saving {
  readonly session: EditSession;
  readonly files: ServiceFiles;
  readonly save: ServiceSave;
  readonly outcomes: SaveOutcome[];
}

/** The archive `service` serves, opened as the page opens it, with a saver on it. */
async function opened(service: StandIn, settingsOpen = () => false): Promise<Saving> {
  const files = new ServiceFiles(BASE, service.etag());
  const session = new EditSession(await R49Archive.load(files));
  const outcomes: SaveOutcome[] = [];
  const save = new ServiceSave(session, files, outcome => outcomes.push(outcome), settingsOpen);
  return { session, files, save, outcomes };
}

/**
 * A fresh archive on a service with none, as `rr-app` starts one (#382):
 * named `name`, with no camera height, and its reference image, with a saver
 * on it.
 */
async function fresh(settingsOpen = () => false): Promise<Saving> {
  const files = new ServiceFiles(BASE, null, { creating: true });
  const archive = new R49Archive(files);
  archive.setManifest({
    ...MANIFEST,
    id: 'fresh',
    layout: { name: 'Riverton', scale: 'N', calibration: { points: [] } },
  });
  await archive.addImage('ref.jpg', new Uint8Array([1, 2, 3]));
  const session = new EditSession(archive, { saved: false });
  const outcomes: SaveOutcome[] = [];
  const save = new ServiceSave(session, files, outcome => outcomes.push(outcome), settingsOpen);
  return { session, files, save, outcomes };
}

/**
 * Holds each write to the service until the function it returns is called,
 * once for all of them.
 */
function holdWrites(): () => void {
  let release!: () => void;
  const held = new Promise<void>(resolve => (release = resolve));
  const standIn = globalThis.fetch;
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      if ((init?.method ?? 'GET') !== 'GET') await held;
      return await standIn(url, init);
    })
  );
  return release;
}

/** The manifest on the service. */
const servedManifest = (service: StandIn) =>
  JSON.parse(textOf(service.files.get('manifest.json')!)) as ManifestData;

/** The manifest writes the stand-in saw. */
const manifestPuts = (service: StandIn) =>
  service.writes().filter(write => write === 'PUT manifest.json');

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe('the autosave', () => {
  it('saves 10 s after the last edit', async () => {
    const service = serve();
    const { session, outcomes } = await opened(service);
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });

    await session.editLayout({ name: 'One', scale: 'N' });
    await vi.advanceTimersByTimeAsync(AUTOSAVE_MS - 1000);
    await session.editLayout({ name: 'Two', scale: 'N' });
    await vi.advanceTimersByTimeAsync(AUTOSAVE_MS - 1);
    expect(manifestPuts(service)).toHaveLength(0);

    await vi.advanceTimersByTimeAsync(1);
    await vi.waitFor(() => expect(session.history.isDirty).toBe(false));
    expect(manifestPuts(service)).toHaveLength(1);
    expect(outcomes).toEqual([{ kind: 'saved' }]);
  });

  it('saves what an undo restored', async () => {
    const service = serve();
    const { session, save } = await opened(service);
    await session.editLayout({ name: 'One', scale: 'N' });
    await save.saveNow();
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });

    await session.undo();
    await vi.advanceTimersByTimeAsync(AUTOSAVE_MS);

    await vi.waitFor(() => expect(manifestPuts(service)).toHaveLength(2));
    expect(servedManifest(service).layout.name).toBe('Served');
  });

  it('is not started over by a change that is not an edit', async () => {
    const service = serve();
    const { session } = await opened(service);
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });

    await session.editLayout({ name: 'One', scale: 'N' });
    await vi.advanceTimersByTimeAsync(AUTOSAVE_MS - 1000);
    session.setView('label');
    await vi.advanceTimersByTimeAsync(1000);

    await vi.waitFor(() => expect(manifestPuts(service)).toHaveLength(1));
  });

  it('waits no longer once a save was asked for', async () => {
    const service = serve();
    const { session, save } = await opened(service);
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });

    await session.editLayout({ name: 'One', scale: 'N' });
    await save.saveNow();
    await vi.advanceTimersByTimeAsync(AUTOSAVE_MS);

    expect(manifestPuts(service)).toHaveLength(1);
  });

  it('is cleared by stop, and nothing saves after', async () => {
    const service = serve();
    const { session, save } = await opened(service);
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });

    await session.editLayout({ name: 'One', scale: 'N' });
    save.stop();
    await vi.advanceTimersByTimeAsync(AUTOSAVE_MS);
    await session.editLayout({ name: 'Two', scale: 'N' });
    await vi.advanceTimersByTimeAsync(AUTOSAVE_MS);
    await save.saveNow();

    expect(service.writes()).toEqual([]);
    expect(session.history.isDirty).toBe(true);
  });
});

describe('a save', () => {
  it('writes to the service, marks the archive saved and holds the new version', async () => {
    const service = serve();
    const { session, files, save, outcomes } = await opened(service);
    await session.editLayout({ name: 'Renamed', scale: 'N' });

    await save.saveNow();

    expect(service.writes()).toEqual(['PUT manifest.json']);
    expect(session.history.isDirty).toBe(false);
    expect(files.etag).toBe(service.etag());
    expect(outcomes).toEqual([{ kind: 'saved' }]);
  });

  it('sends nothing where nothing was edited', async () => {
    const service = serve();
    const { save, outcomes } = await opened(service);

    await save.saveNow();

    expect(service.writes()).toEqual([]);
    expect(outcomes).toEqual([]);
  });

  it('sends nothing on an archive served with no ETag', async () => {
    const service = serve();
    const files = new ServiceFiles(BASE, null);
    const session = new EditSession(await R49Archive.load(files));
    const save = new ServiceSave(session, files, () => {}, () => false);
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });

    await session.editLayout({ name: 'Renamed', scale: 'N' });
    await vi.advanceTimersByTimeAsync(AUTOSAVE_MS);
    await save.saveNow();

    expect(service.writes()).toEqual([]);
  });

  it('leaves an edit made while it runs unsaved', async () => {
    const service = serve();
    const { session, save } = await opened(service);
    await session.editLayout({ name: 'One', scale: 'N' });
    const release = holdWrites();

    const saving = save.saveNow();
    await session.editLayout({ name: 'Two', scale: 'N' });
    release();
    await saving;

    expect(manifestPuts(service)).toHaveLength(1);
    expect(servedManifest(service).layout.name).toBe('One');
    expect(session.history.isDirty).toBe(true);
  });

  it('asked for while one runs, runs once more when it ends', async () => {
    const service = serve();
    const { session, save } = await opened(service);
    await session.editLayout({ name: 'One', scale: 'N' });
    const release = holdWrites();

    const saving = save.saveNow();
    await session.editLayout({ name: 'Two', scale: 'N' });
    await save.saveNow();
    await save.saveNow();
    release();
    await saving;

    expect(manifestPuts(service)).toHaveLength(2);
    expect(servedManifest(service).layout.name).toBe('Two');
    expect(session.history.isDirty).toBe(false);
  });

  it('asked for while one runs with nothing new to save, sends nothing more', async () => {
    const service = serve();
    const { session, save } = await opened(service);
    await session.editLayout({ name: 'One', scale: 'N' });
    const release = holdWrites();

    const saving = save.saveNow();
    await save.saveNow();
    release();
    await saving;

    expect(manifestPuts(service)).toHaveLength(1);
  });

  it("is refused with the service's words, and leaves the archive dirty at the version it had", async () => {
    const service = serve();
    const { session, files, save, outcomes } = await opened(service);
    const etag = files.etag;
    service.override(request =>
      request.method === 'PUT'
        ? new Response(JSON.stringify({ error: 'manifest/provenance' }), {
            status: 422,
            headers: { 'content-type': 'application/json' },
          })
        : undefined
    );
    await session.editLayout({ name: 'Renamed', scale: 'N' });

    await save.saveNow();

    expect(outcomes).toEqual([
      { kind: 'refused', message: 'The occupancy service refused the save: manifest/provenance' },
    ]);
    expect(session.history.isDirty).toBe(true);
    expect(files.etag).toBe(etag);
  });

  it('is refused where a DELETE fails, and leaves the archive dirty', async () => {
    const service = serveArchive(
      new Map([
        ['manifest.json', jsonBytes(MANIFEST)],
        ['ref.jpg', new Uint8Array([1, 2, 3])],
        ['images/img_1.jpg', new Uint8Array([4, 5, 6])],
      ])
    );
    const { session, save, outcomes } = await opened(service);
    service.override(request => (request.method === 'DELETE' ? new Response(null, { status: 500 }) : undefined));
    await session.deleteImage('images/img_1.jpg');

    await save.saveNow();

    expect(service.writes()).toContain('DELETE images/img_1.jpg');
    expect(outcomes).toEqual([{ kind: 'refused', message: 'The occupancy service answered 500 to the save.' }]);
    expect(session.history.isDirty).toBe(true);
  });

  it('fails on a network failure with the error, and leaves the archive dirty', async () => {
    const service = serve();
    const { session, save, outcomes } = await opened(service);
    await session.editLayout({ name: 'Renamed', scale: 'N' });
    const failure = new TypeError('Failed to fetch');
    vi.stubGlobal('fetch', vi.fn(async () => Promise.reject(failure)));

    await save.saveNow();

    expect(outcomes).toEqual([{ kind: 'failed', error: failure }]);
    expect(session.history.isDirty).toBe(true);
  });
});

describe('a 412', () => {
  it('is told as stale, and nothing saves after it', async () => {
    const service = serve();
    const { session, save, outcomes } = await opened(service);
    service.override(request => (request.method === 'PUT' ? new Response(null, { status: 412 }) : undefined));
    await session.editLayout({ name: 'One', scale: 'N' });

    await save.saveNow();
    expect(outcomes).toEqual([{ kind: 'stale', creating: false }]);

    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
    await session.editLayout({ name: 'Two', scale: 'N' });
    await vi.advanceTimersByTimeAsync(AUTOSAVE_MS);
    await save.saveNow();
    expect(service.writes()).toEqual(['PUT manifest.json']);
  });

  it('ends a save asked for while it ran', async () => {
    const service = serve();
    const { session, save, outcomes } = await opened(service);
    service.override(request => (request.method === 'PUT' ? new Response(null, { status: 412 }) : undefined));
    await session.editLayout({ name: 'One', scale: 'N' });
    const release = holdWrites();

    const saving = save.saveNow();
    await save.saveNow();
    release();
    await saving;

    expect(service.writes()).toEqual(['PUT manifest.json']);
    expect(outcomes).toEqual([{ kind: 'stale', creating: false }]);
  });
});

describe('an archive the first save creates (#382)', () => {
  it('is not saved while the settings dialog is open, even after the autosave time', async () => {
    const service = serveArchive();
    let open = true;
    const { session, save, files } = await fresh(() => open);
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });

    await session.setCameraHeight(1150);
    await vi.advanceTimersByTimeAsync(AUTOSAVE_MS + 1000);
    await save.saveNow();
    expect(service.writes()).toEqual([]);
    expect(files.creating).toBe(true);

    open = false;
    await save.saveNow();
    expect(files.creating).toBe(false);
  });

  it('is not saved while its layout lacks a camera height', async () => {
    const service = serveArchive();
    const { session, save, files } = await fresh();

    await session.editLayout({ name: 'Renamed', scale: 'N' });
    await save.saveNow();

    expect(service.writes()).toEqual([]);
    expect(files.creating).toBe(true);
  });

  it('is created with the reference image and then the manifest, and saved file by file after', async () => {
    const service = serveArchive();
    const { session, save, files, outcomes } = await fresh();
    await session.setCameraHeight(1150);

    await save.saveNow();

    expect(service.writes()).toEqual(['PUT ref.jpg', 'PUT manifest.json']);
    expect(files.creating).toBe(false);
    expect(files.etag).toBe(service.etag());
    expect(session.history.isDirty).toBe(false);
    // The first save of a fresh archive mints no id.
    expect(servedManifest(service).id).toBe('fresh');
    expect(outcomes).toEqual([{ kind: 'saved' }]);

    await session.editLayout({ name: 'Riverton North', scale: 'N' });
    await save.saveNow();

    expect(service.writes().slice(2)).toEqual(['PUT manifest.json']);
    expect(servedManifest(service).layout.name).toBe('Riverton North');
  });

  it('saves an image added while the create runs with the next save', async () => {
    const service = serveArchive();
    const { session, save } = await fresh();
    await session.setCameraHeight(1150);
    const release = holdWrites();

    const saving = save.saveNow();
    await session.addImage('capture_1.jpg', new Uint8Array([7, 8, 9]), { width: 640, height: 480 });
    release();
    await saving;
    expect(session.history.isDirty).toBe(true);
    await save.saveNow();

    expect(service.files.has('images/capture_1.jpg')).toBe(true);
    expect(session.history.isDirty).toBe(false);
  });

  it('is told as stale where another page created it first', async () => {
    const service = serveArchive();
    const { session, save, outcomes } = await fresh();
    await session.setCameraHeight(1150);
    service.override(request =>
      request.path === 'manifest.json' ? new Response(null, { status: 412 }) : undefined
    );

    await save.saveNow();

    expect(outcomes).toEqual([{ kind: 'stale', creating: true }]);
  });

  it('stays to be created, and dirty, where the create is refused', async () => {
    const service = serveArchive();
    const { session, save, files, outcomes } = await fresh();
    await session.setCameraHeight(1150);
    service.override(request =>
      request.path === 'manifest.json'
        ? new Response(JSON.stringify({ error: 'images/missing' }), {
            status: 422,
            headers: { 'content-type': 'application/json' },
          })
        : undefined
    );

    await save.saveNow();

    expect(outcomes).toEqual([{ kind: 'refused', message: 'The occupancy service refused the save: images/missing' }]);
    expect(files.creating).toBe(true);
    expect(session.history.isDirty).toBe(true);
  });
});

describe('the id (#460)', () => {
  it('is a new one after a layout change, and the session says so', async () => {
    const service = serve();
    const { session, save } = await opened(service);
    await session.editLayout({ scale: 'HO' });

    await save.saveNow();

    expect(servedManifest(service).id).not.toBe('archive');
    expect(servedManifest(service).id).toBe(session.archive.getManifest().id);
    expect(session.newArchive).toBe(true);
  });

  it('starts no autosave when a second save makes another one', async () => {
    const service = serve();
    const { session, save } = await opened(service);
    await session.editLayout({ scale: 'HO' });
    await save.saveNow();
    await session.editLayout({ scale: 'O' });
    await save.saveNow();
    const first = servedManifest(service).id;
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });

    await session.editLayout({ scale: 'G' });
    await save.saveNow();

    expect(servedManifest(service).id).not.toBe(first);
    expect(vi.getTimerCount()).toBe(0);
  });

  it('stays after a sensor edit', async () => {
    const service = serve();
    const { session, save } = await opened(service);
    await session.history.record('add sensor', { kind: 'layout' }, () =>
      session.archive.setSensors([{ id: 'abcdefghijk', x: 10, y: 10 }])
    );

    await save.saveNow();

    expect(service.files.has('sensors.json')).toBe(true);
    expect(servedManifest(service).id).toBe('archive');
    expect(session.newArchive).toBe(false);
  });

  it("is kept where the service refuses it as layout/same-id, and so is the edit", async () => {
    const service = serve();
    const { session, save, outcomes } = await opened(service);
    service.override(request =>
      request.path === 'manifest.json'
        ? new Response(JSON.stringify({ error: 'layout/same-id' }), {
            status: 422,
            headers: { 'content-type': 'application/json' },
          })
        : undefined
    );
    await session.editLayout({ scale: 'HO' });

    await save.saveNow();

    expect(outcomes).toEqual([{ kind: 'refused', message: 'The occupancy service refused the save: layout/same-id' }]);
    expect(session.archive.getManifest().layout.scale).toBe('HO');
    expect(session.history.isDirty).toBe(true);
    expect(session.newArchive).toBe(false);
  });
});

describe('leave', () => {
  it('saves, and may leave once the save landed', async () => {
    const service = serve();
    const { session, save } = await opened(service);
    await session.editLayout({ name: 'Renamed', scale: 'N' });

    expect(await save.leave()).toBe(true);
    expect(manifestPuts(service)).toHaveLength(1);
  });

  it('may not leave where the save was refused', async () => {
    const service = serve();
    const { session, save } = await opened(service);
    service.override(request => (request.method === 'PUT' ? new Response(null, { status: 403 }) : undefined));
    await session.editLayout({ name: 'Renamed', scale: 'N' });

    expect(await save.leave()).toBe(false);
  });

  it('waits for a save that runs, then saves an edit made meanwhile (#1946)', async () => {
    const service = serve();
    const { session, save } = await opened(service);
    await session.editLayout({ name: 'One', scale: 'N' });
    const release = holdWrites();

    const saving = save.saveNow();
    const leaving = save.leave();
    await session.editLayout({ name: 'Two', scale: 'N' });
    release();
    await saving;

    expect(await leaving).toBe(true);

    expect(manifestPuts(service)).toHaveLength(2);
    expect(session.history.isDirty).toBe(false);
  });

  it('saves and leaves after a save that failed before its first request (#1946)', async () => {
    const service = serve();
    const { session, save, outcomes } = await opened(service);
    await session.editLayout({ name: 'Renamed', scale: 'N' });
    vi.spyOn(session, 'prepareSave').mockImplementationOnce(() => {
      throw new Error('Clock moved backwards');
    });

    await save.saveNow();
    expect(outcomes.map(outcome => outcome.kind)).toEqual(['failed']);
    await save.saveNow();

    expect(manifestPuts(service)).toHaveLength(1);
    expect(await save.leave()).toBe(true);
  });

  it('may not leave after a 412', async () => {
    const service = serve();
    const { session, save } = await opened(service);
    service.override(request => (request.method === 'PUT' ? new Response(null, { status: 412 }) : undefined));
    await session.editLayout({ name: 'Renamed', scale: 'N' });

    expect(await save.leave()).toBe(false);
  });

  it('may leave a clean archive, saving nothing', async () => {
    const service = serve();
    const { save } = await opened(service);

    expect(await save.leave()).toBe(true);
    expect(service.writes()).toEqual([]);
  });
});

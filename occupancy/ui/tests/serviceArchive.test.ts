import { describe, it, expect, vi, afterEach } from 'vitest';
import { MANIFEST_VERSION, R49Archive, type CarLabel, type ManifestData } from '@rails49/r49';
import { ServiceFiles, postReference, saveToService } from '../src/serviceArchive.js';
import { jsonBytes, serveArchive, textOf, type StandIn } from './serviceStandIn.js';

/**
 * A version 5 archive on an occupancy service, opened and saved through
 * `ServiceFiles`, against a stand-in for the service that answers as
 * occupancy-service's `LIVE.md` says.
 */

const BASE = '/live';

const MANIFEST: ManifestData = {
  version: MANIFEST_VERSION,
  id: 'archive-1',
  layout: { name: 'west-yard', scale: 'N', calibration: { points: [] } },
  camera: { resolution: { width: 1920, height: 1080 } },
  reference: 'reference.jpg',
};

const car = (id: string, x = 10): CarLabel => ({
  id,
  class: 'stock',
  p0: { x, y: 10 },
  p1: { x: x + 50, y: 10 },
  provenance: 'human',
});

/** One image's bytes, told apart by their first byte. */
const bytesFor = (seed: number) => new Uint8Array([seed, 2, 3, 4]);

/** A reference image, two images under `images/` with labels on one, and two sensors. */
function archiveFiles(): Map<string, Uint8Array> {
  return new Map([
    ['manifest.json', jsonBytes(MANIFEST)],
    ['reference.jpg', bytesFor(1)],
    ['images/a.jpg', bytesFor(2)],
    ['images/a.jpg.json', jsonBytes({ labeled_complete: true, labels: [car('c1')] })],
    ['images/b.jpg', bytesFor(3)],
    [
      'sensors.json',
      jsonBytes({
        sensors: [
          { id: 's1', x: 100, y: 200 },
          { id: 's2', x: 300, y: 400 },
        ],
      }),
    ],
  ]);
}

/** The archive the stand-in serves, opened as the page opens it. */
async function open(service: StandIn): Promise<{ archive: R49Archive; files: ServiceFiles }> {
  const files = new ServiceFiles(BASE, service.etag());
  return { archive: await R49Archive.load(files), files };
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe('opening an archive on a service', () => {
  it('opens a reference image and two images under images/ with their labels and sensors', async () => {
    const service = serveArchive(archiveFiles());

    const { archive } = await open(service);

    expect(archive.getImages().map(image => image.filename)).toEqual([
      'images/a.jpg',
      'images/b.jpg',
      'reference.jpg',
    ]);
    expect(archive.getImages()[0]).toMatchObject({ labeled_complete: true, labels: [car('c1')] });
    expect(archive.getImages()[1]).toMatchObject({ labeled_complete: false, labels: [] });
    expect(archive.getSensors().map(sensor => sensor.id)).toEqual(['s1', 's2']);
    expect(archive.getManifest().reference).toBe('reference.jpg');
  });
});

describe('saving an archive to a service', () => {
  it('sends one PUT, of the label file, for one label edit', async () => {
    const service = serveArchive(archiveFiles());
    const { archive } = await open(service);

    archive.getImages()[1].labels.push(car('c2'));
    const written = await saveToService(archive);

    expect(written).toEqual({ kind: 'wrote' });
    expect(service.writes()).toEqual(['PUT images/b.jpg.json']);
    expect(JSON.parse(textOf(service.files.get('images/b.jpg.json')!)).labels).toEqual([car('c2')]);
  });

  it('sends one PUT, of sensors.json, for a moved sensor, and none of the manifest', async () => {
    const service = serveArchive(archiveFiles());
    const { archive } = await open(service);

    archive.setSensors([
      { id: 's1', x: 110, y: 200 },
      { id: 's2', x: 300, y: 400 },
    ]);
    await saveToService(archive);

    expect(service.writes()).toEqual(['PUT sensors.json']);
  });

  it('holds the version in If-Match, and takes the new one from the manifest', async () => {
    const service = serveArchive(archiveFiles());
    const { archive, files } = await open(service);
    const first = service.etag();

    archive.getManifest().layout.name = 'east-yard';
    archive.getImages()[1].labeled_complete = true;
    await saveToService(archive);

    expect(service.writes()).toEqual(['PUT images/b.jpg.json', 'PUT manifest.json']);
    const writes = service.seen.filter(request => request.method !== 'GET');
    expect(writes.map(request => request.headers['If-Match'])).toEqual([first, first]);
    expect(files.etag).toBe(service.etag());
    expect(files.etag).not.toBe(first);
  });

  it('puts a captured image under images/', async () => {
    const service = serveArchive(archiveFiles());
    const { archive } = await open(service);

    await archive.addImage('images/capture_1.jpg', bytesFor(9));
    await saveToService(archive);

    expect(service.writes()).toEqual(['PUT images/capture_1.jpg']);
    expect(service.files.get('images/capture_1.jpg')).toEqual(bytesFor(9));
    const put = service.seen.find(request => request.method === 'PUT')!;
    expect(put.headers['Content-Type']).toBe('image/jpeg');
  });

  it('deletes an image and its label file', async () => {
    const service = serveArchive(archiveFiles());
    const { archive } = await open(service);

    archive.removeImage('images/a.jpg');
    await saveToService(archive);

    expect(service.writes()).toEqual(['DELETE images/a.jpg', 'DELETE images/a.jpg.json']);
    expect(service.files.has('images/a.jpg')).toBe(false);
    expect(service.files.has('images/a.jpg.json')).toBe(false);
  });

  it('reports a 412 on a label file as stale', async () => {
    const service = serveArchive(archiveFiles());
    const { archive } = await open(service);
    service.override(request =>
      request.method === 'PUT' ? new Response(null, { status: 412 }) : undefined
    );

    archive.getImages()[1].labels.push(car('c2'));

    expect(await saveToService(archive)).toEqual({ kind: 'stale' });
  });

  it('reports a 422 on a label file as a refusal, quoting its rule', async () => {
    const service = serveArchive(archiveFiles());
    const { archive } = await open(service);
    service.override(request =>
      request.method === 'PUT'
        ? new Response(JSON.stringify({ error: 'manifest/schema' }), {
            status: 422,
            headers: { 'content-type': 'application/json' },
          })
        : undefined
    );

    archive.getImages()[1].labels.push(car('c2'));

    expect(await saveToService(archive)).toEqual({
      kind: 'refused',
      message: 'The occupancy service refused the save: manifest/schema',
    });
  });

  it('sends a refused file again with the next save', async () => {
    const service = serveArchive(archiveFiles());
    const { archive } = await open(service);
    service.override(request => (request.method === 'PUT' ? new Response(null, { status: 409 }) : undefined));

    archive.getImages()[1].labels.push(car('c2'));
    expect((await saveToService(archive)).kind).toBe('refused');
    expect(await saveToService(archive)).toEqual({ kind: 'wrote' });

    expect(service.writes()).toEqual(['PUT images/b.jpg.json', 'PUT images/b.jpg.json']);
  });

  it('quotes layout/same-id when the service refuses a layout change under the same id', async () => {
    const service = serveArchive(archiveFiles());
    const { archive } = await open(service);

    archive.getManifest().layout.scale = 'HO';

    expect(await saveToService(archive)).toEqual({
      kind: 'refused',
      message: 'The occupancy service refused the save: layout/same-id',
    });
  });

  it('reports a 412 on a DELETE as stale', async () => {
    const service = serveArchive(archiveFiles());
    const { archive } = await open(service);
    service.override(request => (request.method === 'DELETE' ? new Response(null, { status: 412 }) : undefined));

    archive.removeImage('images/a.jpg');

    expect(await saveToService(archive)).toEqual({ kind: 'stale' });
  });

  it('stands when a DELETE finds the file already gone', async () => {
    const service = serveArchive(archiveFiles());
    const { archive } = await open(service);
    service.override(request => (request.method === 'DELETE' ? new Response(null, { status: 404 }) : undefined));

    archive.removeImage('images/a.jpg');

    expect(await saveToService(archive)).toEqual({ kind: 'wrote' });
    expect(service.writes()).toEqual(['DELETE images/a.jpg', 'DELETE images/a.jpg.json']);
  });

  it('reports any other failed DELETE as a refusal', async () => {
    const service = serveArchive(archiveFiles());
    const { archive } = await open(service);
    service.override(request => (request.method === 'DELETE' ? new Response(null, { status: 500 }) : undefined));

    archive.setSensors([]);

    expect(await saveToService(archive)).toEqual({
      kind: 'refused',
      message: 'The occupancy service answered 500 to the save.',
    });
  });

  it('rejects on a network failure', async () => {
    const service = serveArchive(archiveFiles());
    const { archive } = await open(service);
    service.override(request => {
      if (request.method === 'PUT') throw new TypeError('Failed to fetch');
      return undefined;
    });

    archive.getImages()[1].labels.push(car('c2'));

    await expect(saveToService(archive)).rejects.toThrow('Failed to fetch');
  });
});

describe('creating an archive on a service with none', () => {
  /** A fresh archive, as the page makes one from the service's frame. */
  async function fresh(): Promise<{ archive: R49Archive; files: ServiceFiles }> {
    const files = new ServiceFiles(BASE, null, { creating: true });
    const archive = new R49Archive(files);
    archive.setManifest({ ...MANIFEST, reference: 'capture_1.jpg' });
    await archive.addImage('capture_1.jpg', bytesFor(7));
    return { archive, files };
  }

  it('sends the reference image and then the manifest, each with If-None-Match: *', async () => {
    const service = serveArchive();
    const { archive, files } = await fresh();

    expect(await saveToService(archive)).toEqual({ kind: 'wrote' });

    expect(service.writes()).toEqual(['PUT capture_1.jpg', 'PUT manifest.json']);
    expect(service.seen.map(request => request.headers['If-None-Match'])).toEqual(['*', '*']);
    expect(service.seen.map(request => request.headers['If-Match'])).toEqual([undefined, undefined]);
    expect(files.creating).toBe(false);
    expect(files.etag).toBe(service.etag());
  });

  it('sends the sensors and labels after the manifest, with its ETag', async () => {
    const service = serveArchive();
    const { archive } = await fresh();
    archive.setSensors([{ id: 's1', x: 1, y: 2 }]);
    await archive.addImage('images/a.jpg', bytesFor(8));
    archive.getImages().find(image => image.filename === 'images/a.jpg')!.labels.push(car('c1'));

    await saveToService(archive);

    expect(service.writes()).toEqual([
      'PUT capture_1.jpg',
      'PUT manifest.json',
      'PUT images/a.jpg',
      'PUT images/a.jpg.json',
      'PUT sensors.json',
    ]);
    const after = service.seen.slice(2);
    expect(after.every(request => request.headers['If-Match'] === service.etag())).toBe(true);
  });

  it('saves file by file once it is created', async () => {
    const service = serveArchive();
    const { archive } = await fresh();
    await saveToService(archive);

    archive.setSensors([{ id: 's1', x: 1, y: 2 }]);
    await saveToService(archive);

    expect(service.writes()).toEqual(['PUT capture_1.jpg', 'PUT manifest.json', 'PUT sensors.json']);
  });

  it('reports a 412 as stale: another page created it first', async () => {
    const service = serveArchive();
    const { archive } = await fresh();
    service.override(() => new Response(null, { status: 412 }));

    expect(await saveToService(archive)).toEqual({ kind: 'stale' });
  });

  it('sends the whole create again after a refused manifest', async () => {
    const service = serveArchive();
    const { archive, files } = await fresh();
    service.override(request =>
      request.path === 'manifest.json'
        ? new Response(JSON.stringify({ error: 'manifest/schema' }), {
            status: 422,
            headers: { 'content-type': 'application/json' },
          })
        : undefined
    );

    expect((await saveToService(archive)).kind).toBe('refused');
    expect(files.creating).toBe(true);
    archive.getManifest().layout.name = 'Riverton';
    expect(await saveToService(archive)).toEqual({ kind: 'wrote' });

    expect(service.writes()).toEqual([
      'PUT capture_1.jpg',
      'PUT manifest.json',
      'PUT capture_1.jpg',
      'PUT manifest.json',
    ]);
    expect(service.files.has('capture_1.jpg')).toBe(true);
  });
});

describe('a new reference image (#461)', () => {
  /** The manifest of a new reference image: a new id, and `reference` naming it. */
  const renewed = (): ManifestData => ({ ...MANIFEST, id: 'archive-2', reference: 'capture_9.jpg' });

  it('sends one POST of the manifest and the image, and the service keeps only them and the sensors', async () => {
    const service = serveArchive(archiveFiles());
    const { files } = await open(service);

    expect(await postReference(files, renewed(), bytesFor(9))).toEqual({ kind: 'wrote' });

    expect(service.writes()).toEqual(['POST /live/reference']);
    expect(service.seen.at(-1)!.headers['If-Match']).not.toBeUndefined();
    expect([...service.files.keys()].sort()).toEqual(['capture_9.jpg', 'manifest.json', 'sensors.json']);
    expect(service.files.get('capture_9.jpg')).toEqual(bytesFor(9));
    expect(JSON.parse(textOf(service.files.get('manifest.json')!))).toEqual(renewed());
    expect(files.etag).toBe(service.etag());
  });

  it('quotes layout/same-id for a manifest that keeps the id, and changes nothing', async () => {
    const service = serveArchive(archiveFiles());
    const { files } = await open(service);
    const before = new Map(service.files);

    expect(await postReference(files, { ...renewed(), id: MANIFEST.id }, bytesFor(9))).toEqual({
      kind: 'refused',
      message: 'The occupancy service refused the new reference image: layout/same-id',
    });
    expect(service.files).toEqual(before);
  });

  it('reports a 412 as stale', async () => {
    const service = serveArchive(archiveFiles());
    const files = new ServiceFiles(BASE, '"old"');

    expect(await postReference(files, renewed(), bytesFor(9))).toEqual({ kind: 'stale' });
    expect(service.files.has('images/a.jpg')).toBe(true);
  });
});

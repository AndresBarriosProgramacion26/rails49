import { describe, it, expect, vi, afterEach } from 'vitest';
import { R49Archive } from '@rails49/r49';
import type { ManifestData } from '@rails49/r49';
import { writeArchive, type ServiceBinding } from '../src/persistence.js';
import { archiveBase } from '../src/liveContract.js';

/**
 * The save to the occupancy service (#333), run end to end against a stubbed
 * `fetch`.
 */

/** A v4 manifest with no images, which is all these routes need. */
function manifest(): ManifestData {
  return {
    version: 4,
    id: 'archive',
    layout: { name: 'west-yard', scale: 'N', calibration: { points: [] }, sensors: [] },
    camera: { resolution: { width: 1920, height: 1080 } },
    images: [],
  } as ManifestData;
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe('writeArchive', () => {
  const BASE = '/live';

  /** The requests `fetch` was given, as `<METHOD> <url>`. */
  let seen: string[];

  /** Answers every write with a 204, and the manifest read with the manifest. */
  function stubService(answer: (key: string) => Response = () => new Response(null, { status: 204 })) {
    seen = [];
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string, init?: RequestInit) => {
        // The path, not the URL: `R49Archive.load` is given the absolute base
        // and the writer's requests are origin-relative.
        const key = `${init?.method ?? 'GET'} ${new URL(url, window.location.href).pathname}`;
        seen.push(key);
        if (key === 'GET /live/archive/manifest.json') {
          return new Response(JSON.stringify(manifest()), {
            headers: { 'content-type': 'application/json' },
          });
        }
        return answer(key);
      })
    );
  }

  async function opened() {
    stubService();
    return await R49Archive.load(archiveBase(BASE));
  }

  afterEach(() => vi.unstubAllGlobals());

  it('writes to the service, and hands back the new ETag in the binding', async () => {
    const archive = await opened();
    stubService(() => new Response(null, { status: 204, headers: { etag: '"v2"' } }));

    const outcome = await writeArchive(archive, { base: BASE, etag: '"v1"' });

    expect(seen).toEqual(['PUT /live/archive/manifest.json']);
    expect(outcome).toEqual({
      kind: 'served',
      binding: { base: BASE, etag: '"v2"' },
    });
  });

  // A service with no archive (#382): the first save creates it, and the
  // binding then saves file by file.
  it('creates the archive on a create binding, and hands back its ETag without create', async () => {
    const archive = new R49Archive();
    archive.setManifest(manifest());
    stubService(() => new Response(null, { status: 204, headers: { etag: '"v1"' } }));

    const outcome = await writeArchive(archive, { base: BASE, etag: null, create: true });

    expect(seen).toEqual(['PUT /live/archive.r49']);
    expect(outcome).toEqual({
      kind: 'served',
      binding: { base: BASE, etag: '"v1"' },
    });
  });

  it('reports a refusal and leaves the binding on the service', async () => {
    const archive = await opened();
    stubService(() => new Response(null, { status: 422 }));
    const binding: ServiceBinding = { base: BASE, etag: '"v1"' };

    const outcome = await writeArchive(archive, binding);

    expect(outcome.kind).toBe('refused');
    expect(outcome.kind === 'refused' && outcome.binding).toEqual(binding);
  });

  it('reports a 412 as stale', async () => {
    const archive = await opened();
    stubService(() => new Response(null, { status: 412 }));

    const outcome = await writeArchive(archive, { base: BASE, etag: '"v1"' });

    expect(outcome).toEqual({ kind: 'stale' });
  });

  // A binding and an archive that disagree is a bug here, not a save the
  // person can do anything about; the format refuses it rather than writing a
  // zip's files to a URL.
  it('refuses to write an archive that did not come from a service', async () => {
    const archive = new R49Archive();
    archive.setManifest(manifest());
    await expect(
      writeArchive(archive, { base: BASE, etag: '"v1"' })
    ).rejects.toThrow(/URL archive/);
  });

  // The service route writes changed files, never an archive: exporting for it
  // would fetch every image the page has not looked at for nothing.
  it('exports nothing for a save that goes to the service', async () => {
    const archive = await opened();
    const exported = vi.spyOn(archive, 'export');
    stubService();

    await writeArchive(archive, { base: BASE, etag: '"v1"' });

    expect(exported).not.toHaveBeenCalled();
  });
});

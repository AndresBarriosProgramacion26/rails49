import { describe, it, expect, vi, afterEach } from 'vitest';
import { MANIFEST_VERSION, type ManifestData } from '@rails49/r49';
import { jsonBytes, serveArchive } from './serviceStandIn.js';

/** The stand-in answers a write as occupancy-service's `LIVE.md` says. */

const MANIFEST: ManifestData = {
  version: MANIFEST_VERSION,
  id: 'archive-1',
  layout: { name: 'west-yard', scale: 'N', calibration: { points: [] } },
  camera: { resolution: { width: 1920, height: 1080 } },
  reference: 'reference.jpg',
};

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('the stand-in', () => {
  async function put(name: string, value: unknown): Promise<Response> {
    const service = serveArchive(
      new Map([
        ['manifest.json', jsonBytes(MANIFEST)],
        ['reference.jpg', new Uint8Array([1, 2, 3])],
      ])
    );
    return await fetch(`/live/archive/${name}`, {
      method: 'PUT',
      headers: { 'If-Match': service.etag(), 'Content-Type': 'application/json' },
      body: jsonBytes(value) as unknown as BodyInit,
    });
  }

  it('refuses a label file the format refuses, with 422 and its rule', async () => {
    const answer = await put('images/a.jpg.json', { labeled_complete: 'yes', labels: [] });

    expect(answer.status).toBe(422);
    expect(await answer.json()).toEqual({ error: 'manifest/schema' });
  });

  it('stores a label file the format takes', async () => {
    const answer = await put('images/a.jpg.json', { labeled_complete: true, labels: [] });

    expect(answer.status).toBe(204);
  });
});

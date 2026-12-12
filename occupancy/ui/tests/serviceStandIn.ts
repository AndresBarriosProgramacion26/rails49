/**
 * A stand-in for an occupancy service's archive routes, as occupancy-service's
 * `LIVE.md` gives them for version 5: the list `GET <base>/archive/`, each file
 * under it, saving with `If-Match`, creating with `If-None-Match: *`, and
 * `POST <base>/reference`, a new reference image.
 *
 * It holds the archive's files in a map and answers `fetch` from it, with the
 * status codes and headers `LIVE.md` names. Every request is recorded, so a
 * test can say which requests a save sent.
 */

import { createHash } from 'node:crypto';
import { vi } from 'vitest';
import { R49Archive, memoryFiles, type ManifestData } from '@rails49/r49';

/** One request the stand-in answered. */
export interface SeenRequest {
  readonly method: string;
  /** The path under `<base>/archive/`, decoded, or the whole path for any other URL. */
  readonly path: string;
  readonly headers: Record<string, string>;
  readonly body: Uint8Array | null;
  /** The body where it was a `FormData`, as `POST <base>/reference` takes it. */
  readonly form: FormData | null;
}

/** A canned answer for one request, in place of what the stand-in would say. */
export type Override = (request: SeenRequest) => Response | undefined;

const encoder = new TextEncoder();

/** Bytes of `value` as JSON. */
export function jsonBytes(value: unknown): Uint8Array {
  return encoder.encode(JSON.stringify(value, null, 2));
}

/** The text of some bytes. */
export function textOf(bytes: Uint8Array | null): string {
  return new TextDecoder().decode(bytes ?? new Uint8Array());
}

function sha256(bytes: Uint8Array): string {
  return createHash('sha256').update(bytes).digest('hex');
}

function json(status: number, value: unknown, headers: Record<string, string> = {}): Response {
  return new Response(JSON.stringify(value), {
    status,
    headers: { 'content-type': 'application/json', ...headers },
  });
}

function empty(status: number, headers: Record<string, string> = {}): Response {
  return new Response(null, { status, headers });
}

/** The bytes of a jsdom `Blob`, which has no `arrayBuffer`. */
function blobBytes(blob: Blob): Promise<Uint8Array> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(new Uint8Array(reader.result as ArrayBuffer));
    reader.onerror = () => reject(reader.error);
    reader.readAsArrayBuffer(blob);
  });
}

/** Whether two manifests name the same layout, as `layout/same-id` compares them. */
function sameLayout(a: ManifestData, b: ManifestData): boolean {
  const key = (m: ManifestData) =>
    JSON.stringify([m.layout.calibration, m.layout.tracks ?? [], m.layout.scale, m.camera.resolution, m.reference]);
  return key(a) === key(b);
}

export interface StandIn {
  /** The archive's files, by path. Empty with no archive. */
  readonly files: Map<string, Uint8Array>;
  /** Every request answered, in order. */
  readonly seen: SeenRequest[];
  /** The writes among {@link seen}: `PUT` and `DELETE`, as `<METHOD> <path>`. */
  writes(): string[];
  /** The manifest's current `ETag`. */
  etag(): string;
  /** Answers the next request `override` returns a response for with that response. */
  override(override: Override): void;
}

/**
 * Serves `files` as the archive at `base`, or no archive when `files` is
 * undefined, through a stubbed global `fetch`. With no archive, `railroad` is
 * the name the 404 carries.
 */
export function serveArchive(
  files?: Map<string, Uint8Array>,
  { base = '/live', railroad = 'Riverton' }: { base?: string; railroad?: string } = {}
): StandIn {
  let archive = files ?? null;
  /** The reference image saved with `If-None-Match: *`, before its manifest. */
  let pending: { name: string; bytes: Uint8Array } | null = null;
  const seen: SeenRequest[] = [];
  const overrides: Override[] = [];
  const prefix = `${base}/archive/`;

  const etag = () => `"${sha256(archive!.get('manifest.json')!)}"`;
  const manifest = () => JSON.parse(textOf(archive!.get('manifest.json')!)) as ManifestData;

  /** The rule `@rails49/r49` refuses `bytes` under as `name`, or null. */
  async function refusal(name: string, bytes: Uint8Array): Promise<string | null> {
    if (!name.endsWith('.json')) return null;
    try {
      const probe =
        name === 'manifest.json'
          ? new Map([[name, bytes]])
          : new Map([
              ['manifest.json', archive!.get('manifest.json')!],
              [name, bytes],
            ]);
      await R49Archive.load(memoryFiles(probe));
      return null;
    } catch (err) {
      return (err as { rule?: string }).rule ?? 'manifest/schema';
    }
  }

  async function answer(request: SeenRequest): Promise<Response> {
    const { method, path, headers } = request;
    const body = request.body ?? new Uint8Array();

    if (archive === null) {
      if (method === 'GET') return json(404, { error: 'archive/none', railroad });
      if (headers['If-None-Match'] === '*') {
        if (path === 'manifest.json') {
          const refused = await refusalOfNew(body);
          if (refused) return json(422, { error: refused });
          archive = new Map([[pending!.name, pending!.bytes], ['manifest.json', body]]);
          pending = null;
          return empty(204, { etag: etag() });
        }
        if (path.includes('/') || path.endsWith('.json')) return empty(409);
        pending = { name: path, bytes: body };
        return empty(204);
      }
      return empty(headers['If-Match'] ? 412 : 428);
    }

    if (method === 'GET') {
      if (path === '') {
        const listed = [...archive.keys()].sort().map(name => ({
          path: name,
          size: archive!.get(name)!.length,
          sha256: sha256(archive!.get(name)!),
        }));
        return json(200, { files: listed }, { 'cache-control': 'no-store' });
      }
      const bytes = archive.get(path);
      if (!bytes) return empty(404);
      const type = path.endsWith('.json') ? 'application/json' : 'image/jpeg';
      return new Response(bytes as unknown as BodyInit, {
        headers: { 'content-type': type, ...(path === 'manifest.json' ? { etag: etag() } : {}) },
      });
    }

    if (headers['If-None-Match'] === '*') return empty(412);
    if (!headers['If-Match']) return empty(428);
    if (headers['If-Match'] !== etag()) return empty(412);

    if (method === 'POST' && path === `${base}/reference`) return await newReference(request.form);

    const reference = manifest().reference;
    if (method === 'DELETE') {
      if (path === 'manifest.json' || path === reference) return empty(409);
      if (!archive.delete(path)) return empty(404);
      return empty(204);
    }

    if (path === 'manifest.json') {
      const rule = await refusal(path, body);
      if (rule) return json(422, { error: rule });
      const next = JSON.parse(textOf(body)) as ManifestData;
      if (!archive.has(next.reference)) return json(422, { error: 'images/missing' });
      if (next.id === manifest().id && !sameLayout(next, manifest())) {
        return json(422, { error: 'layout/same-id' });
      }
      archive.set(path, body);
      return empty(204, { etag: etag() });
    }
    const atRoot = !path.includes('/');
    if (atRoot && path !== reference && path !== `${reference}.json` && path !== 'sensors.json') {
      return empty(409);
    }
    if (path === reference && sha256(archive.get(path)!) !== sha256(body)) {
      return json(422, { error: 'layout/same-id' });
    }
    const rule = await refusal(path, body);
    if (rule) return json(422, { error: rule });
    archive.set(path, body);
    return empty(204);
  }

  /**
   * `POST <base>/reference`: the image goes at the root under the name the
   * manifest's `reference` gives, the manifest in place, and the old reference
   * image, its label file and everything under `images/` go. `sensors.json`
   * stays. A refusal changes nothing.
   */
  async function newReference(form: FormData | null): Promise<Response> {
    const parts = form ? [...form.keys()].sort() : [];
    if (JSON.stringify(parts) !== JSON.stringify(['image', 'manifest'])) {
      return json(422, { error: 'body/multipart' });
    }
    const body = await blobBytes(new Blob([form!.get('manifest')!]));
    const image = await blobBytes(form!.get('image') as Blob);
    const rule = await refusal('manifest.json', body);
    if (rule) return json(422, { error: rule });
    const next = JSON.parse(textOf(body)) as ManifestData;
    if (next.reference.split('/').some(segment => segment.startsWith('.'))) {
      return json(422, { error: 'images/missing' });
    }
    if (next.id === manifest().id) return json(422, { error: 'layout/same-id' });
    const old = manifest().reference;
    for (const name of [...archive!.keys()]) {
      if (name === old || name === `${old}.json` || name.startsWith('images/')) archive!.delete(name);
    }
    archive!.set(next.reference, image);
    archive!.set('manifest.json', body);
    return empty(204, { etag: etag() });
  }

  /** Why a create's manifest is refused, or null. */
  async function refusalOfNew(body: Uint8Array): Promise<string | null> {
    let data: ManifestData;
    try {
      data = JSON.parse(textOf(body)) as ManifestData;
    } catch {
      return 'manifest/not-json';
    }
    const rule = await refusal('manifest.json', body);
    if (rule) return rule;
    return pending?.name === data.reference ? null : 'images/missing';
  }

  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    const pathname = new URL(String(url), window.location.href).pathname;
    const raw = init?.body;
    const form = raw != null && typeof (raw as FormData).getAll === 'function' ? (raw as FormData) : null;
    const path = pathname.startsWith(prefix)
      ? pathname.slice(prefix.length).split('/').map(decodeURIComponent).join('/')
      : pathname;
    const request: SeenRequest = {
      method: init?.method ?? 'GET',
      path,
      headers: { ...((init?.headers as Record<string, string> | undefined) ?? {}) },
      // `instanceof` fails across jsdom's and Node's realms.
      body: ArrayBuffer.isView(raw)
        ? new Uint8Array(raw.buffer, raw.byteOffset, raw.byteLength)
        : raw == null || form
          ? null
          : encoder.encode(String(raw)),
      form,
    };
    seen.push(request);
    for (const [i, override] of overrides.entries()) {
      const canned = override(request);
      if (canned) {
        overrides.splice(i, 1);
        return canned;
      }
    }
    if (!pathname.startsWith(prefix) && pathname !== prefix.slice(0, -1) && pathname !== `${base}/reference`) {
      throw new TypeError(`Failed to fetch: the stand-in serves no ${pathname}`);
    }
    return await answer(request);
  });
  vi.stubGlobal('fetch', fetchMock);

  return {
    get files() {
      return archive ?? new Map();
    },
    seen,
    writes: () => seen.filter(r => r.method !== 'GET').map(r => `${r.method} ${r.path}`),
    etag,
    override: override => overrides.push(override),
  };
}

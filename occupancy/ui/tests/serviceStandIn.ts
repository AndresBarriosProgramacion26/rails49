/**
 * A stand-in for an occupancy service's archive routes, as occupancy-service's
 * `LIVE.md` gives them for version 5: the list `GET <base>/archive/`, each file
 * under it, saving with `If-Match`, creating with `If-None-Match: *`, and
 * `POST <base>/reference`, a new reference image. Given a copy of the corpus,
 * it serves that too: `GET <base>/corpus/`, each archive's face under
 * `<base>/corpus/<path>/`, the two findings files, `GET <base>/corpus/changes`
 * and `POST <base>/corpus/main` (#463), and `GET <base>/corpus/statistics`
 * (#464).
 *
 * It holds the archive's files in a map and answers `fetch` from it, with the
 * status codes and headers `LIVE.md` names. Every request is recorded, so a
 * test can say which requests a save sent.
 */

import { createHash } from 'node:crypto';
import { vi } from 'vitest';
import { R49Archive, getDPT, memoryFiles, type CheckedPoint, type ManifestData } from '@rails49/r49';

/** One request the stand-in answered. */
export interface SeenRequest {
  readonly method: string;
  /**
   * The path under `<base>/archive/`, decoded, or the whole path, decoded, for
   * any other URL. A query is left out.
   */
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

/** An archive's files, by path. */
export type ArchiveFiles = Map<string, Uint8Array>;

/** A findings file the service serves, with the model tag it names. */
export interface ServedFindings {
  readonly modelTag: string;
  readonly text: string;
}

/** The copy of the corpus a stand-in serves. */
export interface CorpusOptions {
  /** The commit the copy is at. */
  readonly commit: string;
  /** The copy's archives at {@link commit}, by path under `archives/`. */
  readonly archives: Map<string, ArchiveFiles>;
  /** The findings files served. One left out answers `findings/none`. */
  readonly findings?: {
    readonly 'predictions.json'?: ServedFindings;
    readonly 'scored-positions.json'?: ServedFindings;
  };
  /** The remote's `main`, which `POST <base>/corpus/main` brings the copy to. Its commit by default. */
  readonly main?: { readonly commit: string; readonly archives: Map<string, ArchiveFiles> };
}

/** The copy of the corpus as a stand-in holds it now. */
export interface CorpusCopy {
  readonly commit: string;
  readonly archives: Map<string, ArchiveFiles>;
}

/** A deep copy of some archives. */
function copyArchives(archives: Map<string, ArchiveFiles>): Map<string, ArchiveFiles> {
  return new Map([...archives].map(([path, files]) => [path, new Map(files)]));
}

/** Every file of some archives, by its path under `archives/`. */
function flatten(archives: Map<string, ArchiveFiles>): Map<string, Uint8Array> {
  return new Map(
    [...archives].flatMap(([path, files]) => [...files].map(([name, bytes]) => [`${path}/${name}`, bytes] as const))
  );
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
  /** The copy of the corpus, or null with none. */
  corpus(): CorpusCopy | null;
}

/**
 * Serves `files` as the archive at `base`, or no archive when `files` is
 * undefined, through a stubbed global `fetch`. With no archive, `railroad` is
 * the name the 404 carries. With `corpus`, it serves that copy of the corpus.
 */
export function serveArchive(
  files?: Map<string, Uint8Array>,
  {
    base = '/live',
    railroad = 'Riverton',
    corpus,
  }: { base?: string; railroad?: string; corpus?: CorpusOptions } = {}
): StandIn {
  let archive = files ?? null;
  /** The copy of the corpus, and its files at the commit it is at. */
  let copy: CorpusCopy | null = corpus ? { commit: corpus.commit, archives: copyArchives(corpus.archives) } : null;
  let atCommit = corpus ? flatten(corpus.archives) : new Map<string, Uint8Array>();
  const main = corpus?.main ?? (corpus && { commit: corpus.commit, archives: corpus.archives });
  const corpusPrefix = `${base}/corpus/`;
  /** The reference image saved with `If-None-Match: *`, before its manifest. */
  let pending: { name: string; bytes: Uint8Array } | null = null;
  const seen: SeenRequest[] = [];
  const overrides: Override[] = [];
  const prefix = `${base}/archive/`;

  const etagOf = (files: ArchiveFiles) => `"${sha256(files.get('manifest.json')!)}"`;
  const manifestOf = (files: ArchiveFiles) => JSON.parse(textOf(files.get('manifest.json')!)) as ManifestData;
  const etag = () => etagOf(archive!);
  const manifest = () => manifestOf(archive!);

  /**
   * The rule `@rails49/r49` refuses `bytes` under as `name` in `files`, or
   * null. A label file is loaded beside its image, since the load parses only
   * the label files of images it finds.
   */
  async function refusal(name: string, bytes: Uint8Array, files: ArchiveFiles = archive!): Promise<string | null> {
    if (!name.endsWith('.json')) return null;
    try {
      const probe = new Map([[name, bytes]]);
      if (name !== 'manifest.json') {
        probe.set('manifest.json', files.get('manifest.json')!);
        const image = name.slice(0, -'.json'.length);
        if (name !== 'sensors.json') probe.set(image, files.get(image) ?? new Uint8Array());
      }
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

    if (method === 'POST' && path === `${base}/reference`) {
      const refused = writeRefusal(headers, archive);
      return refused ?? (await newReference(request.form));
    }
    return await face(request, archive, true);
  }

  /** Why a write to `files` is refused before its route, or null. */
  function writeRefusal(headers: Record<string, string>, files: ArchiveFiles): Response | null {
    if (headers['If-None-Match'] === '*') return empty(412);
    if (!headers['If-Match']) return empty(428);
    if (headers['If-Match'] !== etagOf(files)) return empty(412);
    return null;
  }

  /**
   * The face of an archive held in `files`: the list, each file, and saving.
   * `layout/same-id` holds for the box's own archive alone (`box`).
   */
  async function face(request: SeenRequest, files: ArchiveFiles, box: boolean): Promise<Response> {
    const { method, path, headers } = request;
    const body = request.body ?? new Uint8Array();
    if (method === 'GET') {
      if (path === '') {
        const listed = [...files.keys()].sort().map(name => ({
          path: name,
          size: files.get(name)!.length,
          sha256: sha256(files.get(name)!),
        }));
        return json(200, { files: listed }, { 'cache-control': 'no-store' });
      }
      const bytes = files.get(path);
      if (!bytes) return empty(404);
      const type = path.endsWith('.json') ? 'application/json' : 'image/jpeg';
      return new Response(bytes as unknown as BodyInit, {
        headers: { 'content-type': type, ...(path === 'manifest.json' ? { etag: etagOf(files) } : {}) },
      });
    }

    const refused = writeRefusal(headers, files);
    if (refused) return refused;

    const current = manifestOf(files);
    const reference = current.reference;
    if (method === 'DELETE') {
      if (path === 'manifest.json' || path === reference) return empty(409);
      if (!files.delete(path)) return empty(404);
      return empty(204);
    }

    if (path === 'manifest.json') {
      const rule = await refusal(path, body, files);
      if (rule) return json(422, { error: rule });
      const next = JSON.parse(textOf(body)) as ManifestData;
      if (!files.has(next.reference)) return json(422, { error: 'images/missing' });
      if (box && next.id === current.id && !sameLayout(next, current)) {
        return json(422, { error: 'layout/same-id' });
      }
      files.set(path, body);
      return empty(204, { etag: etagOf(files) });
    }
    const atRoot = !path.includes('/');
    if (atRoot && path !== reference && path !== `${reference}.json` && path !== 'sensors.json') {
      return empty(409);
    }
    if (box && path === reference && sha256(files.get(path)!) !== sha256(body)) {
      return json(422, { error: 'layout/same-id' });
    }
    const rule = await refusal(path, body, files);
    if (rule) return json(422, { error: rule });
    files.set(path, body);
    return empty(204);
  }

  /**
   * A request under `<base>/corpus/`, `rest` the path after it, decoded, and
   * `query` the URL's search.
   */
  async function corpusAnswer(request: SeenRequest, rest: string, query: string): Promise<Response> {
    const { method } = request;
    if (rest === 'predictions.json' || rest === 'scored-positions.json') {
      const served = copy && corpus?.findings?.[rest];
      if (method !== 'GET' || !served) return json(404, { error: 'findings/none' });
      return new Response(served.text, {
        headers: { 'content-type': 'application/json', 'cache-control': 'no-store', 'Model-Tag': served.modelTag },
      });
    }
    if (copy === null) return json(404, { error: 'corpus/none' });
    if (method === 'GET' && rest === '') {
      const archives = [...copy.archives.keys()].sort().map(path => {
        const data = manifestOf(copy!.archives.get(path)!);
        return { path, id: data.id, name: data.layout.name ?? null };
      });
      return json(200, { commit: copy.commit, archives }, { 'cache-control': 'no-store' });
    }
    if (method === 'GET' && rest === 'statistics') {
      return json(200, { archives: statistics() }, { 'cache-control': 'no-store' });
    }
    if (method === 'GET' && rest === 'changes') {
      return json(200, { commit: copy.commit, ...changes() }, { 'cache-control': 'no-store' });
    }
    if (method === 'POST' && rest === 'main') {
      const { changed, deleted } = changes();
      const mainFiles = flatten(main!.archives);
      const unsent = [
        ...changed.filter(path => {
          const bytes = mainFiles.get(path);
          return !bytes || sha256(bytes) !== sha256(flatten(copy!.archives).get(path)!);
        }),
        ...deleted.filter(path => mainFiles.has(path)),
      ].sort();
      if (unsent.length > 0 && query !== '?discard') return json(409, { error: 'corpus/unsent', files: unsent });
      copy = { commit: main!.commit, archives: copyArchives(main!.archives) };
      atCommit = mainFiles;
      return json(200, { commit: copy.commit }, { 'cache-control': 'no-store' });
    }
    const path = [...copy.archives.keys()].find(key => rest === `${key}/` || rest.startsWith(`${key}/`));
    if (!path) return empty(404);
    return await face({ ...request, path: rest.slice(path.length + 1) }, copy.archives.get(path)!, false);
  }

  /**
   * Each archive of the copy, in order of path: its DPT, the hash of its
   * reference image, and the checked points of its label files in order of
   * the image's path.
   */
  function statistics() {
    return [...copy!.archives.keys()].sort().map(path => {
      const files = copy!.archives.get(path)!;
      const data = manifestOf(files);
      const reference = files.get(data.reference);
      const checked = [...files.keys()]
        .filter(name => name !== 'manifest.json' && name !== 'sensors.json' && name.endsWith('.json'))
        .sort()
        .flatMap(name => {
          const points = (JSON.parse(textOf(files.get(name)!)) as { checked: CheckedPoint[] }).checked;
          return points.map(({ x, y, reason }) => ({ image: name.slice(0, -'.json'.length), x, y, reason: reason ?? null }));
        });
      return { path, dpt: getDPT(data), reference_sha256: reference ? sha256(reference) : null, checked };
    });
  }

  /** The files of the copy added or changed, and removed, since its commit. */
  function changes(): { changed: string[]; deleted: string[] } {
    const now = flatten(copy!.archives);
    const changed = [...now].filter(([path, bytes]) => {
      const before = atCommit.get(path);
      return !before || sha256(before) !== sha256(bytes);
    });
    return {
      changed: changed.map(([path]) => path).sort(),
      deleted: [...atCommit.keys()].filter(path => !now.has(path)).sort(),
    };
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
    const parsed = new URL(String(url), window.location.href);
    const pathname = parsed.pathname;
    const raw = init?.body;
    const form = raw != null && typeof (raw as FormData).getAll === 'function' ? (raw as FormData) : null;
    const decoded = pathname.split('/').map(decodeURIComponent).join('/');
    const path = pathname.startsWith(prefix) ? decoded.slice(prefix.length) : decoded;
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
    if (pathname.startsWith(corpusPrefix)) {
      return await corpusAnswer(request, decoded.slice(corpusPrefix.length), parsed.search);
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
    corpus: () => copy,
  };
}

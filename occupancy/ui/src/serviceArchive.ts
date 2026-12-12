/**
 * The archive on an occupancy service, as `@rails49/r49` reads and writes it.
 *
 * The format is `@rails49/r49`'s (org ADR-0022): `R49Archive.load` reads the
 * files, and `R49Archive.save` writes only the files whose content changed.
 * What lives here is {@link ServiceFiles}, the `ArchiveFiles` those two go
 * through, for the service's own archive or a corpus archive (#463): the list route, one request per file, `If-Match` on each
 * write, and the create of occupancy-service's `LIVE.md` where the service has
 * no archive. {@link postReference} sends a new reference image.
 */

import type { ArchiveFiles, ManifestData, R49Archive } from '@rails49/r49';
import {
  BOX_ARCHIVE,
  MANIFEST_NAME,
  SAVE_REFUSED,
  SAVE_STALE,
  archiveFileUrl,
  readEtag,
  referenceUrl,
  saveRefusalRule,
} from './liveContract.js';

/** What a save to the service did. A network failure rejects instead. */
export type ServiceWrite =
  /** Every changed file landed. */
  | { readonly kind: 'wrote' }
  /** The service said no, in words the caller shows as they are. */
  | { readonly kind: 'refused'; readonly message: string }
  /** A 412: the archive on the service changed since this page read it (#381). */
  | { readonly kind: 'stale' };

/** The content type a file is written with, from its name. */
function contentType(name: string): string {
  if (/\.jpe?g$/i.test(name)) return 'image/jpeg';
  if (/\.png$/i.test(name)) return 'image/png';
  if (/\.json$/i.test(name)) return 'application/json';
  return 'application/octet-stream';
}

/**
 * A refusal, thrown so it ends `R49Archive.save`, and turned back into a value
 * by {@link saveToService}.
 */
class ServiceRefusal extends Error {
  /** Whether the answer was a 412. */
  readonly stale: boolean;

  constructor(message: string, stale: boolean) {
    super(message);
    this.name = 'ServiceRefusal';
    this.stale = stale;
  }
}

/**
 * The files of an archive an occupancy service serves: its own at
 * `<base>/archive/`, or a corpus archive at `<base>/corpus/<path>/` (#463),
 * `folder` naming which.
 *
 * `list` is the service's list route, `read` a `GET` of one file, `write` a
 * `PUT` and `remove` a `DELETE`, each write with the manifest's `ETag` in
 * `If-Match`. The manifest's answer carries the new `ETag`, which the writes
 * after it hold.
 *
 * With no archive on the service ({@link creating}), the writes are held here
 * until the manifest's: then the reference image goes, then the manifest, each
 * with `If-None-Match: *`, and the rest after them with the `ETag` the
 * manifest's answer gave. A create that is refused keeps them all for the next
 * save.
 */
export class ServiceFiles implements ArchiveFiles {
  /** Where the service answers, as `liveContract.ts`'s `LIVE_BASE`. */
  readonly base: string;
  /** The manifest's `ETag` as last seen, or `null` for a read-only archive or one not yet created. */
  etag: string | null;
  /** Whether the service has no archive yet, so the next save creates it (#382). */
  creating: boolean;
  /** The folder under `base` the archive is served from, as `liveContract.ts` names it. */
  readonly folder: string;
  /** The writes held until the create's manifest, in the order they came. */
  private readonly held = new Map<string, Uint8Array>();

  /**
   * The archive in `folder` at `base`, read at the version `etag`. `null` with
   * `creating` false is a service that serves its archive read-only.
   */
  constructor(
    base: string,
    etag: string | null,
    { creating = false, folder = BOX_ARCHIVE }: { creating?: boolean; folder?: string } = {}
  ) {
    this.base = base;
    this.etag = etag;
    this.creating = creating;
    this.folder = folder;
  }

  /** Where the file `name` lives. */
  private url(name: string): string {
    return archiveFileUrl(this.base, name, this.folder);
  }

  /** Every file the service lists. */
  async list(): Promise<string[]> {
    if (this.creating) return [...this.held.keys()];
    const answer = await fetch(this.url(''));
    if (!answer.ok) throw new Error(`the occupancy service answered ${answer.status} to the list of files`);
    const { files } = (await answer.json()) as { files: { path: string }[] };
    return files.map(file => file.path);
  }

  /** The bytes of one file, or null where the service has none. */
  async read(name: string): Promise<Uint8Array | null> {
    if (this.creating) return this.held.get(name) ?? null;
    const answer = await fetch(this.url(name));
    if (answer.status === 404) return null;
    if (!answer.ok) throw new Error(`the occupancy service answered ${answer.status} to ${name}`);
    return new Uint8Array(await answer.arrayBuffer());
  }

  /**
   * One file onto the service.
   *
   * @throws {ServiceRefusal} on any answer that is not a 2xx, which ends the
   *         save: what it has not reached is written by the next one.
   */
  async write(name: string, bytes: Uint8Array): Promise<void> {
    if (this.creating) {
      this.held.set(name, bytes);
      if (name === MANIFEST_NAME) await this.create(bytes);
      return;
    }
    await this.put(name, bytes, { 'If-Match': this.etag! });
  }

  /**
   * One file off the service. A failed `DELETE` is logged and resolves, so the
   * save stands and the file stays as an orphan, which does no harm.
   */
  async remove(name: string): Promise<void> {
    if (this.creating) {
      this.held.delete(name);
      return;
    }
    try {
      const gone = await fetch(this.url(name), {
        method: 'DELETE',
        headers: { 'If-Match': this.etag! },
      });
      if (!gone.ok) {
        console.error(`The occupancy service answered ${gone.status} deleting ${name}; it stays there as an orphan.`);
      }
    } catch (err) {
      console.error(`Failed to delete ${name} from the occupancy service`, err);
    }
  }

  /** The create: the reference image, the manifest, then what was held. */
  private async create(manifest: Uint8Array): Promise<void> {
    const { reference } = JSON.parse(new TextDecoder().decode(manifest)) as { reference: string };
    const image = this.held.get(reference);
    if (image) await this.put(reference, image, { 'If-None-Match': '*' });
    await this.put(MANIFEST_NAME, manifest, { 'If-None-Match': '*' });
    this.creating = false;
    this.held.delete(reference);
    this.held.delete(MANIFEST_NAME);
    for (const [name, bytes] of [...this.held]) {
      await this.put(name, bytes, { 'If-Match': this.etag! });
      this.held.delete(name);
    }
  }

  /** A `PUT` of one file with `headers`, taking the new `ETag` from the manifest's answer. */
  private async put(name: string, bytes: Uint8Array, headers: Record<string, string>): Promise<void> {
    const answer = await fetch(this.url(name), {
      method: 'PUT',
      headers: { ...headers, 'Content-Type': contentType(name) },
      body: bytes as unknown as BodyInit,
    });
    if (!answer.ok) throw new ServiceRefusal(await refusalMessage(answer), answer.status === SAVE_STALE);
    if (name === MANIFEST_NAME) this.etag = readEtag(answer) ?? this.etag;
  }
}

/**
 * Saves `archive`, opened from a {@link ServiceFiles}, back to the service:
 * only the files whose content changed, as `R49Archive.save` writes them. What goes is
 * the archive as it was when the save started; an edit made meanwhile goes
 * with the next save.
 *
 * @throws on a network failure, which the caller reports as a failed save. A
 *         refusal, and a 412 as `stale`, come back as a value.
 */
export async function saveToService(archive: R49Archive): Promise<ServiceWrite> {
  try {
    await archive.save();
  } catch (err) {
    if (err instanceof ServiceRefusal) {
      return err.stale ? { kind: 'stale' } : { kind: 'refused', message: err.message };
    }
    throw err;
  }
  return { kind: 'wrote' };
}

/**
 * `POST <base>/reference` (#461): `image` becomes the reference image of the
 * archive `files` reads, under the name `manifest.reference` gives, with
 * `manifest`, which carries a new id. The service deletes the old reference
 * image and every image under `images/`, and keeps `sensors.json`. On success
 * `files` holds the new manifest's `ETag`.
 *
 * @throws on a network failure. A refusal, and a 412 as `stale`, come back as a value.
 */
export async function postReference(
  files: ServiceFiles,
  manifest: ManifestData,
  image: Uint8Array
): Promise<ServiceWrite> {
  const form = new FormData();
  form.append('manifest', new Blob([JSON.stringify(manifest)], { type: 'application/json' }));
  form.append('image', new Blob([image as BlobPart], { type: contentType(manifest.reference) }), manifest.reference);
  const answer = await fetch(referenceUrl(files.base), {
    method: 'POST',
    headers: { 'If-Match': files.etag! },
    body: form,
  });
  if (answer.status === SAVE_STALE) return { kind: 'stale' };
  if (!answer.ok) return { kind: 'refused', message: await refusalMessage(answer, 'the new reference image') };
  files.etag = readEtag(answer) ?? files.etag;
  return { kind: 'wrote' };
}

/** A refusal of `what`, in the words the toast shows. */
async function refusalMessage(response: Response, what = 'the save'): Promise<string> {
  if (response.status === SAVE_REFUSED) {
    const rule = await saveRefusalRule(response);
    return rule === null
      ? `The occupancy service refused ${what} (${SAVE_REFUSED}).`
      : `The occupancy service refused ${what}: ${rule}`;
  }
  return `The occupancy service answered ${response.status} to ${what}.`;
}

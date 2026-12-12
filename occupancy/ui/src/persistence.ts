/**
 * Where a session's work goes when it is saved: the occupancy service the page
 * opened its archive from (#333).
 *
 * `rr-app` holds a {@link ServiceBinding} and calls {@link writeArchive}. The
 * archive is written back a file at a time, which needs no file handle and so
 * works in every supported browser, on a phone too.
 */

import type { R49Archive } from '@rails49/r49';
import { createOnService, saveToService } from './serviceArchive.js';

/**
 * The archive on an occupancy service this session writes back to (#333).
 *
 * `etag` is the version the manifest was read at, and it is what `If-Match`
 * holds: a save over a copy that moved on is refused rather than merged.
 * `null` is a service that serves the archive read-only — a `.r49` zip, or a
 * folder it cannot write. The page turns editing off for it (#381).
 *
 * `create` is a service with no archive yet: the page made a fresh one, and
 * the first save creates it on the service, after which the binding carries
 * the `ETag` the create answered with (#382).
 */
export interface ServiceBinding {
  /** Where the service answers, as `liveContract.ts`'s `LIVE_BASE`. */
  readonly base: string;
  /** The manifest's `ETag` as last seen, or `null` for a read-only copy or one not yet created. */
  readonly etag: string | null;
  /** Whether the service has no archive yet, so the next save creates it (#382). */
  readonly create?: boolean;
}

/** What a save did, so the caller can say so. */
export type SaveOutcome =
  /** Written back to the occupancy service; `binding` carries the new `ETag`. */
  | { kind: 'served'; binding: ServiceBinding }
  /**
   * The service said no, in its own words (#333). Nothing was written, and the
   * archive is still dirty and still bound to the service. This page merges
   * nothing.
   */
  | { kind: 'refused'; binding: ServiceBinding; message: string }
  /**
   * A 412: the archive on the service changed since this page read it, and
   * nothing was written (#381). The caller reloads the page.
   */
  | { kind: 'stale' };

/**
 * Writes the archive back to the occupancy service.
 *
 * A binding with an `ETag` sends the changed files, the manifest and the
 * deletes (`serviceArchive.ts`'s writer over `R49Archive.writeChanges`). A
 * binding with `create` sends the whole archive as one zip instead, and the
 * binding returned carries its `ETag` and no `create` (#382). A 412 comes back
 * as `stale`, any other refusal as `refused`, and both leave the binding alone;
 * a network failure throws.
 *
 * The caller does not save a read-only binding, one with neither an `ETag` nor
 * `create`.
 */
export async function writeArchive(archive: R49Archive, binding: ServiceBinding): Promise<SaveOutcome> {
  const written = binding.create
    ? await createOnService(archive, binding.base)
    : await saveToService(archive, binding.base, binding.etag!);
  switch (written.kind) {
    case 'wrote':
      return { kind: 'served', binding: { base: binding.base, etag: written.etag } };
    case 'stale':
      return written;
    case 'refused':
      return { kind: 'refused', binding, message: written.message };
  }
}

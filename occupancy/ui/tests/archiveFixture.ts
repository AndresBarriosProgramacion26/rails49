/**
 * Version 5 archives for the tests, held in memory through `@rails49/r49`'s
 * `memoryFiles`.
 */

import { R49Archive, memoryFiles, type ManifestData, type Sensor } from '@rails49/r49';

/** The files each archive made here is held in, so {@link reopen} can read them again. */
const filesOf = new WeakMap<R49Archive, Map<string, Uint8Array>>();

const encoder = new TextEncoder();

/** A label file's content. */
export interface LabelContent {
  readonly labeled_complete?: boolean;
  readonly labels?: readonly unknown[];
  readonly checked?: readonly unknown[];
}

/**
 * An archive of `manifest`, holding an image at each path of `images`, with
 * the label files `labels` gives by image path and the sensors `sensors`. An
 * image's bytes are `[i + 1, 2, 3]`, `i` its place in `images`.
 */
export async function archiveOf({
  manifest,
  images = [],
  labels = {},
  sensors = [],
}: {
  manifest: ManifestData;
  images?: readonly string[];
  labels?: Readonly<Record<string, LabelContent>>;
  sensors?: readonly Sensor[];
}): Promise<R49Archive> {
  const files = new Map<string, Uint8Array>([['manifest.json', encoder.encode(JSON.stringify(manifest))]]);
  for (const [i, path] of images.entries()) files.set(path, Uint8Array.from([i + 1, 2, 3]));
  for (const [path, content] of Object.entries(labels)) {
    files.set(`${path}.json`, encoder.encode(JSON.stringify(content)));
  }
  if (sensors.length > 0) files.set('sensors.json', encoder.encode(JSON.stringify({ sensors })));
  const archive = await R49Archive.load(memoryFiles(files));
  filesOf.set(archive, files);
  return archive;
}

/** `archive` saved, and the file at `path` it saved, parsed. */
export async function savedJson(archive: R49Archive, path: string): Promise<unknown> {
  const files = filesOf.get(archive);
  if (!files) throw new Error('savedJson takes an archive made by archiveOf');
  await archive.save();
  return JSON.parse(new TextDecoder().decode(files.get(path)));
}

/** `archive` saved, and read again from what it saved. */
export async function reopen(archive: R49Archive): Promise<R49Archive> {
  const files = filesOf.get(archive);
  if (!files) throw new Error('reopen takes an archive made by archiveOf');
  await archive.save();
  const reopened = await R49Archive.load(memoryFiles(files));
  filesOf.set(reopened, files);
  return reopened;
}

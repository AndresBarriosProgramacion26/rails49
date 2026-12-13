/**
 * The box's copy of the corpus, as an occupancy service serves it for review
 * (#463): its archives, the findings files of the newest model tags, each
 * archive's count of findings, its statistics table (#464), opening one, and
 * bringing the copy to `main`. No DOM. The routes are `liveContract.ts`'s.
 */

import { R49Archive } from '@rails49/r49';
import { readPredictions, readScoredPositions } from './findingsFiles.js';
import { findingsQueue, type FindingsFiles, type RowFilter } from './findingsQueue.js';
import { statisticsTable, type StatisticsTable } from './statisticsTable.js';
import {
  LIVE_BASE,
  MANIFEST_NAME,
  archiveFileUrl,
  corpusArchiveFolder,
  postCorpusMain,
  readEtag,
  readCorpusStatistics,
  readFindingsFile,
  type CorpusArchive,
  type CorpusMain,
} from './liveContract.js';
import { ServiceFiles } from './serviceArchive.js';

export {
  readCorpus,
  readCorpusStatistics,
  type ArchiveStatistics,
  type Corpus,
  type CorpusArchive,
  type CorpusMain,
} from './liveContract.js';

/** The model tag of each findings file, or `null` for a file not served. */
export interface FindingsModelTags {
  readonly predictions: string | null;
  readonly scoredPositions: string | null;
}

/** No findings file served. */
export const NO_MODEL_TAGS: FindingsModelTags = { predictions: null, scoredPositions: null };

/** The findings files the service serves, read. */
export interface ServedFindings {
  /** Whether the service served either file, so the page offers Review. */
  readonly served: boolean;
  /** Each file the reader took. */
  readonly files: FindingsFiles;
  /** The model tag of each file served, or `null`. */
  readonly modelTags: FindingsModelTags;
  /** Why a file served was not read, or `null`. */
  readonly refusal: string | null;
}

/**
 * Both findings files, from `<base>/corpus/`. A file the reader refuses is
 * left out, and {@link ServedFindings.refusal} says why.
 */
export async function loadFindings(base: string = LIVE_BASE): Promise<ServedFindings> {
  const [predictions, scored] = await Promise.all([
    readFindingsFile('predictions.json', base),
    readFindingsFile('scored-positions.json', base),
  ]);
  const refusals: string[] = [];
  /** `read` of `served`, or null where it refuses, with its reason kept. */
  const take = <T>(name: string, served: typeof predictions, read: (text: string) => T): T | null => {
    if (!served) return null;
    try {
      return read(served.text);
    } catch (err) {
      const reason = err instanceof Error ? err.message : String(err);
      refusals.push(`The ${name} file of ${served.modelTag ?? 'no model tag'} was not read: ${reason}`);
      return null;
    }
  };
  return {
    served: predictions !== null || scored !== null,
    files: {
      predictions: take('predictions', predictions, readPredictions),
      scoredPositions: take('scored-positions', scored, readScoredPositions),
    },
    modelTags: { predictions: predictions?.modelTag ?? null, scoredPositions: scored?.modelTag ?? null },
    refusal: refusals.length === 0 ? null : refusals.join(' '),
  };
}

/** A corpus archive with its count of findings. */
export interface CorpusRow extends CorpusArchive {
  /** The findings its queue holds, or `null` where the archive did not load. */
  readonly findings: number | null;
}

/**
 * Each of `archives` with the count of findings its queue holds against
 * `files`, most first, then by path. With `row`, a row of the statistics
 * table picked, the queue holds only the findings it counts (#465). An
 * archive that will not load is logged and counted `null`, last. Each archive
 * is read through its list of files: its manifest and label files, and no
 * image.
 */
export async function countFindings(
  base: string,
  archives: readonly CorpusArchive[],
  files: FindingsFiles,
  row: RowFilter | null = null
): Promise<CorpusRow[]> {
  const rows = await Promise.all(
    archives.map(async archive => {
      try {
        const opened = await R49Archive.load(new ServiceFiles(base, null, { folder: corpusArchiveFolder(archive.path) }));
        const queue = findingsQueue(opened.getManifest(), opened.getImages(), files, new Set(), row);
        const findings = queue.images.reduce((sum, image) => sum + image.findings.length, 0);
        return { ...archive, findings };
      } catch (err) {
        console.error(`Failed to count the findings of ${archive.path}`, err);
        return { ...archive, findings: null };
      }
    })
  );
  return rows.sort(
    (a, b) => (b.findings ?? -1) - (a.findings ?? -1) || a.path.localeCompare(b.path)
  );
}

/**
 * The statistics table (#464) of `archives` against the scored-positions file
 * of `files`, from `GET <base>/corpus/statistics`.
 *
 * @throws where the service does not answer it.
 */
export async function loadStatistics(
  base: string,
  archives: readonly CorpusArchive[],
  files: FindingsFiles
): Promise<StatisticsTable> {
  return statisticsTable(files.scoredPositions, archives, await readCorpusStatistics(base));
}

/**
 * The corpus archive at `path`, writable through its own face: the manifest's
 * `ETag` is read first, as for the box's archive, then the archive loads.
 *
 * @throws where the manifest or the archive will not load.
 */
export async function openCorpusArchive(
  base: string,
  path: string
): Promise<{ archive: R49Archive; files: ServiceFiles }> {
  const folder = corpusArchiveFolder(path);
  const answer = await fetch(archiveFileUrl(base, MANIFEST_NAME, folder));
  if (!answer.ok) throw new Error(`the occupancy service answered ${answer.status} to ${path}`);
  const files = new ServiceFiles(base, readEtag(answer), { folder });
  return { archive: await R49Archive.load(files), files };
}

/** `POST <base>/corpus/main`: the service brings its copy to `main`. */
export function bringToMain(base: string = LIVE_BASE): Promise<CorpusMain> {
  return postCorpusMain(base);
}

/**
 * The statistics table of Review (#464): where the classifier fails, counted
 * over the scored-positions file and what the service gives for every archive
 * of the box's copy of the corpus. No DOM. `docs/UI.md` § Review shows the
 * statistics table says what each group of rows counts.
 */

import { CHECKED_REASONS } from '@rails49/r49';
import type { ScoredPositions } from './findingsFiles.js';
import { endStep, type RowFilter } from './findingsQueue.js';
import type { ArchiveStatistics, CorpusArchive } from './liveContract.js';

/** One row of positions: how many there are and how many the classifier got wrong. */
export interface CountRow {
  /** Names the row among all the table's rows. */
  readonly key: string;
  readonly label: string;
  /** The findings the row counts, for the queue (#465). */
  readonly filter: RowFilter;
  /** Positions the run labeled occupied. */
  readonly occupied: number;
  /** Positions the run labeled clear. */
  readonly clear: number;
  /** Occupied positions scored below the threshold. */
  readonly falseClear: number;
  /** Clear positions scored at or above the threshold. */
  readonly falseOccupied: number;
}

/** One row of checked points: those of one reason, or of none. */
export interface ReasonRow {
  readonly label: string;
  readonly checked: number;
}

export interface StatisticsTable {
  /** Per pose: archives that share a reference image are one pose. */
  readonly pose: readonly CountRow[];
  /** Per track of a pose, by the track's index in the layout. */
  readonly track: readonly CountRow[];
  /** By the archive's DPT, in steps of one pixel. */
  readonly dpt: readonly CountRow[];
  /** By the class of the nearest car on the track. */
  readonly carClass: readonly CountRow[];
  /** By the distance to the nearest car end on the track, in half-gauge steps. */
  readonly distance: readonly CountRow[];
  /** Checked points by reason, in r49's order, then other reasons, then those with none. */
  readonly reasons: readonly ReasonRow[];
}

/** The label of the row of checked points with no reason. */
export const NO_REASON = 'No reason';

/** Where a row goes: compared entry by entry, numbers as numbers. */
type Order = readonly (number | string)[];

function compareOrder(a: Order, b: Order): number {
  for (let i = 0; i < Math.min(a.length, b.length); i++) {
    const x = a[i];
    const y = b[i];
    const sign = typeof x === 'number' && typeof y === 'number' ? x - y : String(x).localeCompare(String(y));
    if (sign !== 0) return sign;
  }
  return a.length - b.length;
}

/** Counts kept by key, each with its label and its place in the order. */
class Rows {
  private readonly rows = new Map<string, { order: Order; row: CountRow }>();

  private readonly group: string;

  constructor(group: string) {
    this.group = group;
  }

  /** Counts one position in the row of `key`, made with `filter()` where it is new. */
  add(key: string, label: string, filter: () => RowFilter, order: Order, wrong: boolean, occupied: boolean) {
    const entry = this.rows.get(key) ?? {
      order,
      row: { key: `${this.group} ${key}`, label, filter: filter(), occupied: 0, clear: 0, falseClear: 0, falseOccupied: 0 },
    };
    const { row } = entry;
    entry.row = {
      ...row,
      occupied: row.occupied + (occupied ? 1 : 0),
      clear: row.clear + (occupied ? 0 : 1),
      falseClear: row.falseClear + (wrong && occupied ? 1 : 0),
      falseOccupied: row.falseOccupied + (wrong && !occupied ? 1 : 0),
    };
    this.rows.set(key, entry);
  }

  list(): CountRow[] {
    return [...this.rows.values()]
      .sort((a, b) => compareOrder(a.order, b.order))
      .map(entry => entry.row);
  }
}

/**
 * The table. A position of an archive the corpus does not hold is in no row.
 * A position is counted whatever its findings: one a checked point covers and
 * one of an archive not open count alike.
 *
 * @param scored  The scored-positions file, or `null` where none is served:
 *                then only the checked points are counted.
 * @param corpus  The copy's archives, as `GET <base>/corpus/` names them.
 * @param archives What `GET <base>/corpus/statistics` gives for each.
 */
export function statisticsTable(
  scored: ScoredPositions | null,
  corpus: readonly CorpusArchive[],
  archives: readonly ArchiveStatistics[]
): StatisticsTable {
  const statisticsOf = new Map(archives.map(archive => [archive.path, archive]));
  /** Each pose's key: the reference image's hash, or the path where there is none. */
  const poseKey = (archive: ArchiveStatistics) => archive.referenceSha256 ?? archive.path;
  const sorted = [...archives].sort((a, b) => a.path.localeCompare(b.path));
  const posePaths = new Map<string, string[]>();
  for (const archive of sorted) {
    const key = poseKey(archive);
    posePaths.set(key, [...(posePaths.get(key) ?? []), archive.path]);
  }
  const poseLabel = (key: string) => posePaths.get(key)!.join(', ');
  const byId = new Map(
    corpus.flatMap(archive => {
      const statistics = statisticsOf.get(archive.path);
      return statistics ? [[archive.id, statistics] as const] : [];
    })
  );
  const idOf = new Map(corpus.map(archive => [archive.path, archive.id]));
  /** The ids of the archives at `paths`, in their order. */
  const ids = (paths: readonly string[]) => paths.flatMap(path => idOf.get(path) ?? []);
  const pixelsOf = (archive: ArchiveStatistics) => (archive.dpt === null ? null : Math.floor(archive.dpt));
  /** The ids of the archives of each DPT row. */
  const dptIds = (pixels: number | null) => ids(sorted.filter(archive => pixelsOf(archive) === pixels).map(a => a.path));

  const pose = new Rows('pose');
  const track = new Rows('track');
  const dpt = new Rows('dpt');
  const carClass = new Rows('class');
  const distance = new Rows('distance');
  for (const image of scored?.images ?? []) {
    const archive = byId.get(image.archive);
    if (!archive) continue;
    const key = poseKey(archive);
    const label = poseLabel(key);
    const pixels = pixelsOf(archive);
    const poseIds = ids(posePaths.get(key)!);
    for (const scoredTrack of image.tracks) {
      for (const position of scoredTrack.positions) {
        const occupied = position.label === 'occupied';
        const wrong = (position.score >= scored!.threshold) !== occupied;
        const add = (rows: Rows, rowKey: string, rowLabel: string, filter: () => RowFilter, order: Order) =>
          rows.add(rowKey, rowLabel, filter, order, wrong, occupied);
        add(pose, key, label, () => ({ archives: poseIds }), [label]);
        add(
          track,
          `${key} ${scoredTrack.track}`,
          `${label} track ${scoredTrack.track}`,
          () => ({ archives: poseIds, track: scoredTrack.track }),
          [label, scoredTrack.track]
        );
        const dptLabel = pixels === null ? 'No DPT' : `${pixels}–${pixels + 1} px`;
        add(dpt, String(pixels), dptLabel, () => ({ archives: dptIds(pixels) }), [pixels ?? Infinity]);
        const carClassOf = position.carClass;
        if (carClassOf !== null) add(carClass, carClassOf, carClassOf, () => ({ carClass: carClassOf }), [carClassOf]);
        if (position.endG !== null) {
          const step = endStep(position.endG);
          const stepLabel = `${(step / 2).toFixed(1)}–${((step + 1) / 2).toFixed(1)} g`;
          add(distance, String(step), stepLabel, () => ({ endStep: step }), [step]);
        }
      }
    }
  }

  return {
    pose: pose.list(),
    track: track.list(),
    dpt: dpt.list(),
    carClass: carClass.list(),
    distance: distance.list(),
    reasons: reasonRows(archives),
  };
}

/** Checked points by reason: r49's reasons in its order, then any other alphabetically, then none. */
function reasonRows(archives: readonly ArchiveStatistics[]): ReasonRow[] {
  const counts = new Map<string | null, number>();
  for (const point of archives.flatMap(archive => archive.checked)) {
    counts.set(point.reason, (counts.get(point.reason) ?? 0) + 1);
  }
  const others = [...counts.keys()]
    .filter((reason): reason is string => reason !== null && !CHECKED_REASONS.includes(reason))
    .sort();
  return [...CHECKED_REASONS, ...others, null]
    .filter(reason => counts.has(reason))
    .map(reason => ({ label: reason ?? NO_REASON, checked: counts.get(reason)! }));
}

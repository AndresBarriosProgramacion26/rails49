/**
 * The queue of findings for the open archive: the places where a run's model
 * and the labels as they are now disagree, worst first. No DOM.
 *
 * The detector's boxes come from a predictions file (`findingsFiles.ts`) and
 * are matched with the diagnostics view's matcher (`diagnostics.ts`) at the
 * file's confidence threshold. `docs/UI.md` § The editor steps through a
 * findings file says how the editor uses it.
 */

import { getDPT } from '@rails49/r49';
import type { CarLabel, ManifestData } from '@rails49/r49';
import type { Detection } from '@rails49/detector';
import { polygonIoU } from '@rails49/detector';
import { MATCH_IOU, diagnoseImage, normalizedBoxCorners } from './diagnostics.js';
import type { Finding, FindingKind } from './diagnostics.js';
import type { Predictions } from './findingsFiles.js';
import { carCorners } from './geometry.js';

/** The detector's kinds of finding. A duplicate is not one. */
export type DetectorFindingKind = Extract<FindingKind, 'missed' | 'phantom' | 'pose-off'>;

/** A place where the detector's boxes and the labels disagree. */
export interface DetectorFinding {
  readonly model: 'detector';
  readonly kind: DetectorFindingKind;
  readonly filename: string;
  /**
   * In 0 to 1, higher first. A phantom's and a pose-off's is the box's
   * confidence; a miss's is 1 minus the highest confidence of any box on the
   * label, taken as the file's floor where none is.
   */
  readonly score: number;
  /** The matcher's result: the label, the box, or both. */
  readonly match: Finding;
}

/** One finding in the queue. */
export type QueuedFinding = DetectorFinding;

/** One image's findings, in order of score. */
export interface QueuedImage {
  readonly filename: string;
  readonly findings: readonly QueuedFinding[];
}

export interface FindingsQueue {
  /** Images with findings, in order of their highest-scoring finding. */
  readonly images: readonly QueuedImage[];
  /** How many entries of the predictions file are for other archives. */
  readonly predictionsElsewhere: number;
}

/** The findings files open beside the archive. */
export interface FindingsFiles {
  readonly predictions: Predictions | null;
}

/**
 * The queue for `manifest` from the open files.
 *
 * An entry of this archive for an image it no longer holds gives nothing.
 * An archive whose DPT does not resolve gives no findings.
 */
export function findingsQueue(manifest: ManifestData, files: FindingsFiles): FindingsQueue {
  const predictions = files.predictions;
  if (!predictions) return { images: [], predictionsElsewhere: 0 };

  const entries = predictions.images.filter(entry => entry.archive === manifest.id);
  const predictionsElsewhere = predictions.images.length - entries.length;
  const dpt = getDPT(manifest);
  if (dpt === null) return { images: [], predictionsElsewhere };

  const labelsOf = new Map(manifest.images.map(image => [image.filename, image]));
  const images: QueuedImage[] = [];
  for (const entry of entries) {
    const image = labelsOf.get(entry.filename);
    if (!image) continue;
    const diagnosed = diagnoseImage({
      filename: image.filename,
      labeledComplete: image.labeled_complete,
      labels: image.labels,
      detections: entry.boxes.filter(box => box.confidence >= predictions.confidenceThreshold),
      dpt,
    });
    const findings: DetectorFinding[] = [];
    for (const match of diagnosed.findings) {
      if (match.kind !== 'missed' && match.kind !== 'phantom' && match.kind !== 'pose-off') continue;
      const score =
        match.kind === 'missed'
          ? 1 - highestOn(match.label!, entry.boxes, dpt, predictions.confidenceFloor)
          : match.detection!.confidence;
      findings.push({ model: 'detector', kind: match.kind, filename: image.filename, score, match });
    }
    if (findings.length === 0) continue;
    findings.sort((a, b) => b.score - a.score);
    images.push({ filename: image.filename, findings });
  }
  images.sort((a, b) => b.findings[0].score - a.findings[0].score);
  return { images, predictionsElsewhere };
}

/** The highest confidence of a box the matcher would pair with `label`, or `floor`. */
function highestOn(
  label: CarLabel,
  boxes: readonly Detection[],
  dpt: number,
  floor: number
): number {
  const corners = carCorners(label.p0, label.p1, dpt);
  let highest = floor;
  for (const box of boxes) {
    if (polygonIoU(normalizedBoxCorners(box, dpt), corners) < MATCH_IOU) continue;
    highest = Math.max(highest, box.confidence);
  }
  return highest;
}

/**
 * Where the editor is in a queue: the image on screen, the finding of it that
 * is current, and the rank in the queue's images that the image holds or last
 * held.
 */
export interface QueuePlace {
  readonly filename: string;
  readonly finding: number;
  readonly rank: number;
}

/**
 * The place for the image on screen, after the queue or the image changed.
 *
 * The same image keeps its finding, down to its last one. Another image starts
 * at its first. An image outside the queue keeps the rank the place had.
 */
export function settle(
  queue: FindingsQueue,
  filename: string | null,
  place: QueuePlace | null
): QueuePlace | null {
  if (filename === null) return null;
  const rank = queue.images.findIndex(image => image.filename === filename);
  if (rank < 0) return { filename, finding: 0, rank: place?.rank ?? 0 };
  const last = queue.images[rank].findings.length - 1;
  const finding = place?.filename === filename ? Math.min(place.finding, last) : 0;
  return { filename, finding, rank };
}

/**
 * One finding on or back. Past an image's last finding is the next image's
 * first, and before its first is the image before's last. From an image
 * outside the queue, on is the image now at its rank and back the one before.
 * `null` where there is nothing further.
 */
export function step(queue: FindingsQueue, place: QueuePlace, delta: 1 | -1): QueuePlace | null {
  const current = queue.images.findIndex(image => image.filename === place.filename);
  let rank: number;
  if (current >= 0) {
    const finding = place.finding + delta;
    if (finding >= 0 && finding < queue.images[current].findings.length) {
      return { ...place, finding };
    }
    rank = current + delta;
  } else {
    rank = delta > 0 ? place.rank : place.rank - 1;
  }
  const image = queue.images[rank];
  if (!image) return null;
  return {
    filename: image.filename,
    finding: delta > 0 ? 0 : image.findings.length - 1,
    rank,
  };
}

/** The finding at `place`, or `null` on an image outside the queue. */
export function findingAt(queue: FindingsQueue, place: QueuePlace): QueuedFinding | null {
  const image = queue.images.find(queued => queued.filename === place.filename);
  return image?.findings[place.finding] ?? null;
}

/**
 * A small copy of the corpus for the tests (#463): three calibrated archives
 * and findings files whose findings are phantoms, so each archive's count is
 * the number of boxes given for it.
 */

import { MANIFEST_VERSION, type ManifestData } from '@rails49/r49';
import { jsonBytes, type ArchiveFiles, type CorpusOptions } from './serviceStandIn.js';

/** The commit the copy is at, and the one `main` moves to. */
export const COMMIT = 'a'.repeat(40);
export const MAIN_COMMIT = 'b'.repeat(40);

/** The model tags the findings files are served under. */
export const DETECTOR_TAG = 'model-2026-12-10b';
export const CLASSIFIER_TAG = 'classifier-2026-12-11';

/** A calibrated manifest with one track along y = 500. */
export function corpusManifest(id: string, name: string): ManifestData {
  return {
    version: MANIFEST_VERSION,
    id,
    layout: {
      name,
      scale: 'N',
      calibration: {
        points: [
          { px: { x: 0, y: 0 }, world: { x: 0, y: 0, z: 0 } },
          { px: { x: 100, y: 0 }, world: { x: 10, y: 0, z: 0 } },
        ],
      },
      tracks: [{ nodes: [{ x: -1000, y: 500, heading: 0 }, { x: 5000, y: 500, heading: 0 }] }],
    },
    camera: { resolution: { width: 4000, height: 1000 } },
    reference: 'ref.jpg',
  };
}

/** An archive of `id`: the reference image and `images/a.jpg`, labeled complete with no car. */
export function corpusArchive(id: string, name: string): ArchiveFiles {
  return new Map([
    ['manifest.json', jsonBytes(corpusManifest(id, name))],
    ['ref.jpg', new Uint8Array([1, 2, 3])],
    ['images/a.jpg', new Uint8Array([4, 5, 6])],
    ['images/a.jpg.json', jsonBytes({ labeled_complete: true, labels: [], checked: [] })],
  ]);
}

/** A predictions file with `count` boxes on `images/a.jpg` of each archive id given. */
export function predictionsText(counts: Record<string, number>): string {
  return JSON.stringify({
    format: 'predictions-1',
    r49_commit: COMMIT,
    confidence_threshold: 0.25,
    confidence_floor: 0.05,
    images: Object.entries(counts).map(([archive, count]) => ({
      archive,
      image: 'images/a.jpg',
      main_model: true,
      boxes: Array.from({ length: count }, (_, i) => ({
        cx: 150 + 1000 * i,
        cy: 500,
        length: 300,
        width: 180,
        angle: 0,
        class: 'stock',
        confidence: 0.9,
      })),
    })),
  });
}

/** A false occupied the classifier gives: on a track, near a car of a class. */
export interface ScoredStretch {
  readonly track: number;
  readonly carClass: string;
}

/**
 * A scored-positions file with, on `images/a.jpg` of each archive id given,
 * one false occupied of one position for each stretch, apart from each other.
 * With none given it has no image.
 */
export function scoredPositionsText(stretches: Record<string, readonly ScoredStretch[]> = {}): string {
  return JSON.stringify({
    format: 'scored-positions-2',
    r49_commit: COMMIT,
    threshold: 0.5,
    patch: { across_g: 3, along_g: 6 },
    images: Object.entries(stretches).map(([archive, list]) => ({
      archive,
      image: 'images/a.jpg',
      tracks: list.map(({ track, carClass }, i) => ({
        track,
        along_g: [10 * i],
        x: [3000 + 100 * i],
        y: [500],
        occupied: [0],
        score: [0.9],
        end_g: [0.2],
        car_class: [carClass],
      })),
    })),
  });
}

/**
 * The copy: `alice/yard.r49` with one finding, `bob/shed.r49` with three and
 * `carol/loop.r49` with none, both findings files served, and `main` at
 * {@link MAIN_COMMIT} holding the same archives. The scored-positions file
 * gives the false occupieds of `stretches` ({@link scoredPositionsText}).
 */
export function corpusOptions(stretches: Record<string, readonly ScoredStretch[]> = {}): CorpusOptions {
  const archives = (): Map<string, ArchiveFiles> =>
    new Map([
      ['alice/yard.r49', corpusArchive('yard', "Alice's Yard")],
      ['bob/shed.r49', corpusArchive('shed', "Bob's Shed")],
      ['carol/loop.r49', corpusArchive('loop', "Carol's Loop")],
    ]);
  return {
    commit: COMMIT,
    archives: archives(),
    findings: {
      'predictions.json': { modelTag: DETECTOR_TAG, text: predictionsText({ yard: 1, shed: 3 }) },
      'scored-positions.json': { modelTag: CLASSIFIER_TAG, text: scoredPositionsText(stretches) },
    },
    main: { commit: MAIN_COMMIT, archives: archives() },
  };
}

import { describe, it, expect } from 'vitest';
import { MANIFEST_VERSION, getDPT } from '@rails49/r49';
import type { CarLabel, Image, ManifestData, Point } from '@rails49/r49';
import type { Detection } from '../src/detection.js';
import { EditSession } from '../src/editSession.js';
import { carWidthPx } from '../src/geometry.js';
import { archiveOf } from './archiveFixture.js';
import type {
  PredictedImage,
  Predictions,
  ScoredImage,
  ScoredPosition,
  ScoredPositions,
} from '../src/findingsFiles.js';
import {
  FindingsStepper,
  findingAt,
  findingCentre,
  findingsQueue,
  nextStillQueued,
  queuePosition,
  sameFinding,
  settle,
  step,
  strike,
} from '../src/findingsQueue.js';
import type { FindingsFiles, FindingsQueue, QueuePlace } from '../src/findingsQueue.js';

const ARCHIVE = 'archive-a';

/** An archive's manifest with its images and their labels. */
interface TestArchive {
  readonly manifest: ManifestData;
  readonly images: readonly Image[];
}

/** A calibrated archive of `images`, in a frame large enough for every car below. */
function manifest(images: Image[]): TestArchive {
  return { manifest: layoutOf(), images };
}

/** {@link findingsQueue} for a test archive. */
function queueOf(archive: TestArchive, files: FindingsFiles, struck?: ReadonlySet<string>): FindingsQueue {
  return findingsQueue(archive.manifest, archive.images, files, struck);
}

/** {@link strike} for a test archive. */
function strikeOf(queue: FindingsQueue, archive: TestArchive, struck?: ReadonlySet<string>): Set<string> {
  return strike(queue, archive.manifest, archive.images, struck);
}

function layoutOf(): ManifestData {
  return {
    version: MANIFEST_VERSION,
    id: ARCHIVE,
    layout: {
      name: 'Test',
      scale: 'N',
      calibration: {
        points: [
          { px: { x: 0, y: 0 }, world: { x: 0, y: 0, z: 0 } },
          { px: { x: 100, y: 0 }, world: { x: 10, y: 0, z: 0 } },
        ],
      },
    },
    camera: { resolution: { width: 4000, height: 1000 } },
    reference: 'ref.jpg',
  };
}

/** A car along y = 500 from x0 to x1. */
function car(id: string, x0: number, x1: number): CarLabel {
  return { id, class: 'stock', provenance: 'human', p0: { x: x0, y: 500 }, p1: { x: x1, y: 500 } };
}

/** A box along y = 500 from x0 to x1. */
function box(x0: number, x1: number, confidence: number): Detection {
  return {
    centre: { x: (x0 + x1) / 2, y: 500 },
    length: x1 - x0,
    width: 20,
    angle: 0,
    class: 'stock',
    confidence,
  };
}

function image(filename: string, labels: CarLabel[]): Image {
  return { filename, labeled_complete: true, labels };
}

function predicted(filename: string, boxes: Detection[], archive = ARCHIVE): PredictedImage {
  return { archive, filename, mainModel: false, boxes };
}

function predictions(images: PredictedImage[]): Predictions {
  return { r49Commit: 'c0ffee', confidenceThreshold: 0.25, confidenceFloor: 0.05, images };
}

/** Each queued image as its filename and its findings' kinds and scores, in queue order. */
function summary(queue: FindingsQueue) {
  return queue.images.map(queued => ({
    filename: queued.filename,
    findings: queued.findings.map(finding => [finding.kind, Number(finding.score.toFixed(3))]),
  }));
}

/** The queue's first finding, which is the detector's. */
function detectorFinding(queue: FindingsQueue) {
  const finding = queue.images[0].findings[0];
  if (finding.model !== 'detector') throw new Error('a classifier finding');
  return finding;
}

describe('findingsQueue', () => {
  it('the test archive is calibrated', () => {
    expect(getDPT(manifest([]).manifest)).not.toBeNull();
  });

  it("leaves out and counts the entries for other archives", () => {
    const queue = queueOf(manifest([image('images/a.jpg', [])]), {
      scoredPositions: null,
      predictions: predictions([
        predicted('images/a.jpg', [box(0, 300, 0.9)]),
        predicted('images/a.jpg', [box(0, 300, 0.9)], 'archive-b'),
        predicted('images/c.jpg', [box(0, 300, 0.9)], 'archive-c'),
      ]),
    });

    expect(queue.predictionsElsewhere).toBe(2);
    expect(summary(queue)).toEqual([{ filename: 'images/a.jpg', findings: [['phantom', 0.9]] }]);
  });

  it('scores a phantom by its confidence, and ignores a box under the threshold', () => {
    const queue = queueOf(manifest([image('images/a.jpg', [])]), {
      scoredPositions: null,
      predictions: predictions([predicted('images/a.jpg', [box(0, 300, 0.6), box(1000, 1300, 0.2)])]),
    });

    expect(summary(queue)).toEqual([{ filename: 'images/a.jpg', findings: [['phantom', 0.6]] }]);
    expect(detectorFinding(queue).match.detection).toEqual(box(0, 300, 0.6));
  });

  it('scores a miss by the most confident box on its label, under the threshold too', () => {
    const queue = queueOf(manifest([image('images/a.jpg', [car('c1', 0, 300)])]), {
      scoredPositions: null,
      predictions: predictions([predicted('images/a.jpg', [box(0, 300, 0.2), box(10, 300, 0.1)])]),
    });

    expect(summary(queue)).toEqual([{ filename: 'images/a.jpg', findings: [['missed', 0.8]] }]);
    expect(detectorFinding(queue).match.label?.id).toBe('c1');
  });

  it('scores a miss with no box on its label as though one were at the floor', () => {
    const queue = queueOf(manifest([image('images/a.jpg', [car('c1', 0, 300)])]), {
      scoredPositions: null,
      predictions: predictions([predicted('images/a.jpg', [box(2000, 2300, 0.9)])]),
    });

    expect(summary(queue)).toEqual([
      { filename: 'images/a.jpg', findings: [['missed', 0.95], ['phantom', 0.9]] },
    ]);
  });

  it('scores a pose-off by its confidence', () => {
    const queue = queueOf(manifest([image('images/a.jpg', [car('c1', 0, 300)])]), {
      scoredPositions: null,
      predictions: predictions([predicted('images/a.jpg', [box(0, 180, 0.7)])]),
    });

    expect(summary(queue)).toEqual([{ filename: 'images/a.jpg', findings: [['pose-off', 0.7]] }]);
  });

  it('lists neither an agreed box nor a duplicate', () => {
    const queue = queueOf(manifest([image('images/a.jpg', [car('c1', 0, 300)])]), {
      scoredPositions: null,
      predictions: predictions([predicted('images/a.jpg', [box(0, 300, 0.9), box(5, 300, 0.8)])]),
    });

    expect(queue.images).toEqual([]);
  });

  it('orders images by their highest-scoring finding, and findings within one by score', () => {
    const queue = queueOf(
      manifest([image('images/a.jpg', []), image('images/b.jpg', []), image('images/c.jpg', [])]),
      {
        scoredPositions: null,
        predictions: predictions([
          predicted('images/a.jpg', [box(0, 300, 0.5), box(1000, 1300, 0.6)]),
          predicted('images/b.jpg', [box(0, 300, 0.3), box(1000, 1300, 0.9)]),
          predicted('images/c.jpg', []),
        ]),
      }
    );

    expect(summary(queue)).toEqual([
      { filename: 'images/b.jpg', findings: [['phantom', 0.9], ['phantom', 0.3]] },
      { filename: 'images/a.jpg', findings: [['phantom', 0.6], ['phantom', 0.5]] },
    ]);
  });

  it('matches against the labels as they are now: a label added under a phantom ends it', () => {
    const file = {
      predictions: predictions([predicted('images/a.jpg', [box(0, 300, 0.9)])]),
      scoredPositions: null,
    };
    expect(summary(queueOf(manifest([image('images/a.jpg', [])]), file))).toHaveLength(1);

    const fixed = queueOf(manifest([image('images/a.jpg', [car('c1', 0, 300)])]), file);

    expect(fixed.images).toEqual([]);
  });

  it('gives no findings for an image the archive does not hold', () => {
    const queue = queueOf(manifest([]), {
      scoredPositions: null,
      predictions: predictions([predicted('images/gone.jpg', [box(0, 300, 0.9)])]),
    });

    expect(queue).toEqual({
      images: [],
      predictionsElsewhere: 0,
      scoredPositionsElsewhere: 0,
      hiddenByChecked: 0,
      hiddenStretches: [],
    });
  });

  it('is empty with no file open', () => {
    const files = { predictions: null, scoredPositions: null };
    expect(queueOf(manifest([image('images/a.jpg', [])]), files)).toEqual({
      images: [],
      predictionsElsewhere: 0,
      scoredPositionsElsewhere: 0,
      hiddenByChecked: 0,
      hiddenStretches: [],
    });
  });
});

/**
 * A position at `alongG` gauges along track 0's line y = 500, ten pixels a
 * gauge. An occupied one lies a gauge inside a car; a clear one on a track
 * with no car.
 */
function at(alongG: number, label: 'occupied' | 'clear', score: number): ScoredPosition {
  const car = label === 'occupied' ? { endG: 1, carClass: 'stock' } : { endG: null, carClass: null };
  return { alongG, point: { x: alongG * 10, y: 500 }, label, score, ...car };
}

function scoredImage(
  filename: string,
  tracks: { track: number; positions: ScoredPosition[] }[],
  archive = ARCHIVE
): ScoredImage {
  return { archive, filename, tracks };
}

function scored(images: ScoredImage[]): ScoredPositions {
  return { r49Commit: null, threshold: 0.5, patch: { acrossG: 3, alongG: 6 }, images };
}

/** Each classifier finding of the queue as its image, kind, score and the stretch's `alongG`s. */
function stretches(queue: FindingsQueue) {
  return queue.images.flatMap(queued =>
    queued.findings.map(finding => {
      if (finding.model !== 'classifier') throw new Error('a detector finding');
      return [
        queued.filename,
        finding.kind,
        Number(finding.score.toFixed(3)),
        finding.positions.map(position => position.alongG),
      ];
    })
  );
}

describe('classifier findings', () => {
  it('lists a position on the wrong side of the threshold as a false clear or a false occupied', () => {
    const queue = queueOf(manifest([image('images/a.jpg', [car('c1', 20, 40)])]), {
      predictions: null,
      scoredPositions: scored([
        scoredImage('images/a.jpg', [
          {
            track: 0,
            positions: [
              at(0, 'clear', 0.1),
              at(2, 'occupied', 0.9),
              at(4, 'occupied', 0.3),
              at(6, 'clear', 0.8),
              at(8, 'clear', 0.5),
              at(10, 'occupied', 0.5),
            ],
          },
        ]),
      ]),
    });

    expect(stretches(queue)).toEqual([
      ['images/a.jpg', 'false-occupied', 0.8, [6]],
      ['images/a.jpg', 'false-clear', 0.7, [4]],
      ['images/a.jpg', 'false-occupied', 0.5, [8]],
    ]);
  });

  it('merges consecutive positions on one track into a stretch with its worst score', () => {
    const queue = queueOf(manifest([image('images/a.jpg', [])]), {
      predictions: null,
      scoredPositions: scored([
        scoredImage('images/a.jpg', [
          {
            track: 0,
            positions: [
              at(10, 'clear', 0.6),
              at(11, 'clear', 0.9),
              at(12, 'clear', 0.7),
              // A gap: 13 was left out.
              at(14, 'clear', 0.65),
              // Another kind next to it.
              at(15, 'occupied', 0.2),
              at(16, 'clear', 0.6),
            ],
          },
          // Another track: next to 16 along, of the same kind.
          { track: 1, positions: [at(17, 'clear', 0.55)] },
        ]),
      ]),
    });

    expect(stretches(queue)).toEqual([
      ['images/a.jpg', 'false-occupied', 0.9, [10, 11, 12]],
      ['images/a.jpg', 'false-clear', 0.8, [15]],
      ['images/a.jpg', 'false-occupied', 0.65, [14]],
      ['images/a.jpg', 'false-occupied', 0.6, [16]],
      ['images/a.jpg', 'false-occupied', 0.55, [17]],
    ]);
    const first = queue.images[0].findings[0];
    expect(first.model === 'classifier' && first.track).toBe(0);
  });

  it('leaves out and counts the entries for other archives', () => {
    const queue = queueOf(manifest([image('images/a.jpg', [])]), {
      predictions: null,
      scoredPositions: scored([
        scoredImage('images/a.jpg', [{ track: 0, positions: [at(0, 'clear', 0.9)] }]),
        scoredImage('images/a.jpg', [{ track: 0, positions: [at(0, 'clear', 0.9)] }], 'archive-b'),
        scoredImage('images/gone.jpg', [{ track: 0, positions: [at(0, 'clear', 0.9)] }]),
      ]),
    });

    expect(queue.scoredPositionsElsewhere).toBe(1);
    expect(queue.predictionsElsewhere).toBe(0);
    expect(stretches(queue)).toEqual([['images/a.jpg', 'false-occupied', 0.9, [0]]]);
  });

  it('orders images by their highest-scoring finding of either model', () => {
    const queue = queueOf(manifest([image('images/a.jpg', []), image('images/b.jpg', [])]), {
      predictions: predictions([
        predicted('images/a.jpg', [box(1000, 1300, 0.7)]),
        predicted('images/b.jpg', [box(1000, 1300, 0.6)]),
      ]),
      scoredPositions: scored([
        scoredImage('images/a.jpg', [{ track: 0, positions: [at(0, 'clear', 0.65)] }]),
        scoredImage('images/b.jpg', [{ track: 0, positions: [at(0, 'clear', 0.95)] }]),
      ]),
    });

    expect(summary(queue)).toEqual([
      { filename: 'images/b.jpg', findings: [['false-occupied', 0.95], ['phantom', 0.6]] },
      { filename: 'images/a.jpg', findings: [['phantom', 0.7], ['false-occupied', 0.65]] },
    ]);
  });

  describe('striking', () => {
    // A false occupied at x 100 to 120 and a false clear under c1, at x 300 to 310.
    const files: FindingsFiles = {
      predictions: null,
      scoredPositions: scored([
        scoredImage('images/a.jpg', [
          {
            track: 0,
            positions: [
              at(10, 'clear', 0.9),
              at(11, 'clear', 0.8),
              at(12, 'clear', 0.7),
              at(30, 'occupied', 0.2),
              at(31, 'occupied', 0.1),
            ],
          },
        ]),
      ]),
    };
    const before = manifest([image('images/a.jpg', [car('c1', 290, 320), car('c2', 2000, 2300)])]);
    const queue = queueOf(before, files);

    function after(labels: CarLabel[]) {
      const now = manifest([image('images/a.jpg', labels)]);
      return queueOf(now, files, strikeOf(queue, now));
    }

    it('strikes a false occupied once a label is added under it', () => {
      const labels = [car('c1', 290, 320), car('c2', 2000, 2300), car('c3', 90, 130)];

      expect(stretches(after(labels))).toEqual([['images/a.jpg', 'false-clear', 0.9, [30, 31]]]);
    });

    it('strikes a false clear once its label is moved', () => {
      const labels = [car('c1', 295, 320), car('c2', 2000, 2300)];

      expect(stretches(after(labels))).toEqual([['images/a.jpg', 'false-occupied', 0.9, [10, 11, 12]]]);
    });

    it('leaves both for a change elsewhere', () => {
      const labels = [car('c1', 290, 320)];

      expect(stretches(after(labels))).toEqual(stretches(queue));
      expect(stretches(queue)).toHaveLength(2);
    });

    it('strikes a finding a checked point hid, once a label under it changes and the point goes', () => {
      const hiding = manifest([
        { ...image('images/a.jpg', [car('c1', 290, 320), car('c2', 2000, 2300)]), checked: [{ x: 50, y: 330 }] },
      ]);
      const hidden = queueOf(hiding, files);
      expect(stretches(hidden)).toEqual([['images/a.jpg', 'false-clear', 0.9, [30, 31]]]);
      // A car is labelled under the false occupied, and the point is gone.
      const now = manifest([image('images/a.jpg', [car('c1', 290, 320), car('c2', 2000, 2300), car('c3', 90, 130)])]);

      expect(stretches(queueOf(now, files, strikeOf(hidden, now)))).toEqual([
        ['images/a.jpg', 'false-clear', 0.9, [30, 31]],
      ]);
    });

    it('keeps a finding struck once the label is back', () => {
      const moved = manifest([image('images/a.jpg', [car('c1', 295, 320), car('c2', 2000, 2300)])]);
      const struck = strikeOf(queue, moved);

      const back = queueOf(before, files, struck);

      expect(stretches(back)).toEqual([['images/a.jpg', 'false-occupied', 0.9, [10, 11, 12]]]);
    });
  });
});

describe('a row of the statistics table picked', () => {
  /** A position like {@link at}'s, near a car of `carClass` whose end is `endG` away. */
  function near(alongG: number, label: 'occupied' | 'clear', score: number, carClass: string, endG: number) {
    return { ...at(alongG, label, score), carClass, endG };
  }

  const archive = manifest([image('images/a.jpg', []), image('images/b.jpg', [])]);
  const files: FindingsFiles = {
    predictions: predictions([predicted('images/a.jpg', [box(1000, 1300, 0.99)])]),
    scoredPositions: scored([
      scoredImage('images/a.jpg', [
        { track: 0, positions: [near(0, 'clear', 0.6, 'stock.loco', 0.2), near(1, 'clear', 0.7, 'stock.freight', 1.1)] },
        { track: 1, positions: [near(5, 'occupied', 0.1, 'stock.loco', 0.7)] },
      ]),
      scoredImage('images/b.jpg', [
        { track: 0, positions: [near(3, 'clear', 0.8, 'stock.freight', 0.3)] },
        { track: 1, positions: [near(7, 'occupied', 0.4, 'stock.freight', 2.0)] },
      ]),
    ]),
  };

  it('holds the whole queue with no row picked', () => {
    expect(summary(queueOf(archive, files))).toEqual([
      { filename: 'images/a.jpg', findings: [['phantom', 0.99], ['false-clear', 0.9], ['false-occupied', 0.7]] },
      { filename: 'images/b.jpg', findings: [['false-occupied', 0.8], ['false-clear', 0.6]] },
    ]);
  });

  it("holds a track row's findings and no other, in the queue's order, and no detector finding", () => {
    const queue = findingsQueue(archive.manifest, archive.images, files, new Set(), { archives: [ARCHIVE], track: 0 });

    expect(summary(queue)).toEqual([
      { filename: 'images/b.jpg', findings: [['false-occupied', 0.8]] },
      { filename: 'images/a.jpg', findings: [['false-occupied', 0.7]] },
    ]);
  });

  it('holds a finding with one of its positions near a car of the class', () => {
    const queue = findingsQueue(archive.manifest, archive.images, files, new Set(), { carClass: 'stock.loco' });

    expect(summary(queue)).toEqual([
      { filename: 'images/a.jpg', findings: [['false-clear', 0.9], ['false-occupied', 0.7]] },
    ]);
  });

  it("holds the findings of a half-gauge step of distance from the car's end", () => {
    const queue = findingsQueue(archive.manifest, archive.images, files, new Set(), { endStep: 0 });

    expect(summary(queue)).toEqual([
      { filename: 'images/b.jpg', findings: [['false-occupied', 0.8]] },
      { filename: 'images/a.jpg', findings: [['false-occupied', 0.7]] },
    ]);
  });

  it('holds nothing for a row of other archives', () => {
    const queue = findingsQueue(archive.manifest, archive.images, files, new Set(), { archives: ['archive-b'] });

    expect(queue.images).toEqual([]);
  });

  it("counts only the row's findings hidden by checked points", () => {
    const checked = manifest([
      { ...image('images/a.jpg', []), checked: [{ x: 50, y: 500 }] },
      { ...image('images/b.jpg', []), checked: [{ x: 30, y: 500 }] },
    ]);
    const queue = findingsQueue(checked.manifest, checked.images, files, new Set(), { carClass: 'stock.loco' });

    // Each point hides both of its image's classifier findings; only image a's are near a loco.
    expect(queueOf(checked, files).hiddenByChecked).toBe(4);
    expect(queue.hiddenByChecked).toBe(2);
  });
});

describe('an exclusion zone', () => {
  /** A test archive with one zone over x 1000 to 2000 of the cars' line y = 500. */
  function zoned(images: Image[]): TestArchive {
    const { manifest: plain } = manifest(images);
    const points = [
      { x: 1000, y: 400 },
      { x: 2000, y: 400 },
      { x: 2000, y: 600 },
      { x: 1000, y: 600 },
    ];
    return { manifest: { ...plain, layout: { ...plain.layout, exclusion_zones: [{ points }] } }, images };
  }

  it('raises no detector finding whose car has its centre in the zone, and one outside', () => {
    // Misses centred at 1500 and 3500, phantoms at 1950 and 2150: the second phantom only
    // reaches into the zone.
    const archive = zoned([image('images/a.jpg', [car('in', 1400, 1600), car('out', 3400, 3600)])]);
    const queue = queueOf(archive, {
      scoredPositions: null,
      predictions: predictions([predicted('images/a.jpg', [box(1850, 2050, 0.9), box(2050, 2250, 0.8)])]),
    });

    expect(summary(queue)).toEqual([
      { filename: 'images/a.jpg', findings: [['missed', 0.95], ['phantom', 0.8]] },
    ]);
    expect(detectorFinding(queue).match.label?.id).toBe('out');
  });

  it('raises no classifier finding on a position in the zone, and one outside', () => {
    const archive = zoned([image('images/a.jpg', [])]);
    const queue = queueOf(archive, {
      predictions: null,
      scoredPositions: scored([
        scoredImage('images/a.jpg', [
          {
            track: 0,
            positions: [at(98, 'clear', 0.9), at(99, 'clear', 0.9), at(100, 'clear', 0.9), at(150, 'clear', 0.8)],
          },
        ]),
      ]),
    });

    expect(stretches(queue)).toEqual([['images/a.jpg', 'false-occupied', 0.9, [98, 99]]]);
  });
});

describe('checked points', () => {
  const dpt = getDPT(manifest([]).manifest)!;
  /** Half a label's box across the track, in pixels. */
  const halfCar = carWidthPx(dpt) / 2;
  /** One patch width across the track, in pixels: `scored`'s `acrossG` of 3. */
  const patchPx = 3 * dpt;

  function checkedImage(filename: string, labels: CarLabel[], checked: Point[]): Image {
    return { ...image(filename, labels), checked };
  }

  /** The queue's findings as kinds, and the count hidden by checked points. */
  function kinds(queue: FindingsQueue) {
    return {
      kinds: queue.images.flatMap(queued => queued.findings.map(finding => finding.kind)),
      hidden: queue.hiddenByChecked,
    };
  }

  const missFile = predictions([predicted('images/a.jpg', [box(2000, 2300, 0.9)])]);

  it('counts nothing hidden with no checked point', () => {
    const queue = queueOf(manifest([image('images/a.jpg', [car('c1', 0, 300)])]), {
      scoredPositions: null,
      predictions: missFile,
    });

    expect(kinds(queue)).toEqual({ kinds: ['missed', 'phantom'], hidden: 0 });
  });

  it("hides a miss with a point in the label's box, and counts it", () => {
    const at = { x: 150, y: 500 + halfCar - 1 };
    const queue = queueOf(
      manifest([checkedImage('images/a.jpg', [car('c1', 0, 300)], [at])]),
      { scoredPositions: null, predictions: missFile }
    );

    expect(kinds(queue)).toEqual({ kinds: ['phantom'], hidden: 1 });
  });

  it("leaves a miss with a point just outside the label's box", () => {
    const at = { x: 150, y: 500 + halfCar + 1 };
    const queue = queueOf(
      manifest([checkedImage('images/a.jpg', [car('c1', 0, 300)], [at])]),
      { scoredPositions: null, predictions: missFile }
    );

    expect(kinds(queue)).toEqual({ kinds: ['missed', 'phantom'], hidden: 0 });
  });

  it("hides a pose-off with a point in the label's box, outside the model's", () => {
    // The box covers x 0 to 180; the label goes on to 300.
    const files = { scoredPositions: null, predictions: predictions([predicted('images/a.jpg', [box(0, 180, 0.7)])]) };
    const inside = queueOf(
      manifest([checkedImage('images/a.jpg', [car('c1', 0, 300)], [{ x: 250, y: 500 }])]),
      files
    );
    const outside = queueOf(
      manifest([checkedImage('images/a.jpg', [car('c1', 0, 300)], [{ x: 301, y: 500 }])]),
      files
    );

    expect(kinds(inside)).toEqual({ kinds: [], hidden: 1 });
    expect(kinds(outside)).toEqual({ kinds: ['pose-off'], hidden: 0 });
  });

  it('hides a phantom with a point in the box the model gave, at its own width', () => {
    // `box` is 20 pixels wide, much narrower than a label.
    const files = { scoredPositions: null, predictions: predictions([predicted('images/a.jpg', [box(0, 300, 0.9)])]) };
    const inside = queueOf(
      manifest([checkedImage('images/a.jpg', [], [{ x: 299, y: 509 }])]),
      files
    );
    const outside = queueOf(
      manifest([checkedImage('images/a.jpg', [], [{ x: 150, y: 511 }])]),
      files
    );

    expect(kinds(inside)).toEqual({ kinds: [], hidden: 1 });
    expect(kinds(outside)).toEqual({ kinds: ['phantom'], hidden: 0 });
  });

  it('hides a classifier finding with a point within one patch width across of the stretch', () => {
    const files = {
      predictions: null,
      scoredPositions: scored([
        scoredImage('images/a.jpg', [
          { track: 0, positions: [at(10, 'clear', 0.9), at(11, 'clear', 0.8)] },
        ]),
      ]),
    };
    const inside = queueOf(
      manifest([checkedImage('images/a.jpg', [], [{ x: 110, y: 500 + patchPx - 1 }])]),
      files
    );
    const outside = queueOf(
      manifest([checkedImage('images/a.jpg', [], [{ x: 110, y: 500 + patchPx + 1 }])]),
      files
    );

    expect(kinds(inside)).toEqual({ kinds: [], hidden: 1 });
    expect(kinds(outside)).toEqual({ kinds: ['false-occupied'], hidden: 0 });
  });

  it('hides a detector finding and a classifier finding at the same place with one point', () => {
    const queue = queueOf(
      manifest([checkedImage('images/a.jpg', [], [{ x: 150, y: 500 }])]),
      {
        predictions: predictions([predicted('images/a.jpg', [box(0, 300, 0.9)])]),
        scoredPositions: scored([
          scoredImage('images/a.jpg', [{ track: 0, positions: [at(15, 'clear', 0.9)] }]),
        ]),
      }
    );

    expect(kinds(queue)).toEqual({ kinds: [], hidden: 2 });
  });

  it("gives a finding's centre, which hides it", () => {
    const files: FindingsFiles = {
      predictions: predictions([predicted('images/a.jpg', [box(2000, 2400, 0.9), box(500, 680, 0.8)])]),
      scoredPositions: scored([
        scoredImage('images/a.jpg', [
          { track: 0, positions: [at(100, 'clear', 0.97), at(101, 'clear', 0.9), at(102, 'clear', 0.9)] },
        ]),
      ]),
    };
    const labels = [car('c1', 3000, 3300), car('c2', 500, 800)];
    const queue = queueOf(manifest([image('images/a.jpg', labels)]), files);
    const findings = queue.images[0].findings;
    const centres = findings.map(finding => [finding.kind, findingCentre(finding)]);

    expect(centres).toEqual([
      ['false-occupied', { x: 1010, y: 500 }],
      ['missed', { x: 3150, y: 500 }],
      ['phantom', { x: 2200, y: 500 }],
      ['pose-off', { x: 650, y: 500 }],
    ]);
    for (const finding of findings) {
      const checked = [findingCentre(finding)];
      const hidden = queueOf(manifest([checkedImage('images/a.jpg', labels, checked)]), files);
      expect(kinds(hidden).kinds).not.toContain(finding.kind);
    }
  });
});

describe('FindingsStepper', () => {
  // b.jpg first with phantoms of 0.9 and 0.3, then a.jpg with 0.6 and 0.5.
  const files: FindingsFiles = {
    scoredPositions: null,
    predictions: predictions([
      predicted('images/a.jpg', [box(0, 300, 0.5), box(1000, 1300, 0.6)]),
      predicted('images/b.jpg', [box(0, 300, 0.3), box(1000, 1300, 0.9)]),
    ]),
  };
  const IMAGES = ['images/a.jpg', 'images/b.jpg', 'images/c.jpg'];

  /**
   * A stepper on a session in Review on an archive of the reference image and
   * `images`, each labelled complete and with no car, along a track at
   * y = 500, and what it told its listener: whether each change selected
   * another image. The reference image is on screen.
   */
  async function stepperOn(images: readonly string[] = IMAGES) {
    const layout = layoutOf();
    const all = [layout.reference, ...images];
    const archive = await archiveOf({
      manifest: {
        ...layout,
        layout: {
          ...layout.layout,
          tracks: [{ nodes: [{ x: -1000, y: 500, heading: 0 }, { x: 5000, y: 500, heading: 0 }] }],
        },
      },
      images: all,
      labels: Object.fromEntries(all.map(filename => [filename, { labeled_complete: true }])),
    });
    const session = new EditSession(archive);
    session.setView('review');
    const stepper = new FindingsStepper(session);
    const told: boolean[] = [];
    stepper.subscribe(selected => told.push(selected));
    return { session, stepper, told };
  }

  /** The current finding's score, and its position and the total. */
  function where(stepper: FindingsStepper) {
    return [stepper.finding?.score ?? null, stepper.position.position, stepper.position.total];
  }

  it("starts files at the queue's first finding, and selects its image", async () => {
    const { session, stepper, told } = await stepperOn();

    stepper.setFiles(files, null);

    expect(session.image?.filename).toBe('images/b.jpg');
    expect(where(stepper)).toEqual([0.9, 1, 4]);
    expect(told).toContain(true);
  });

  it('steps within an image, then to the next image, and back to the last finding of the image before', async () => {
    const { session, stepper } = await stepperOn();
    stepper.setFiles(files, null);

    stepper.step(1);
    expect([session.image?.filename, ...where(stepper)]).toEqual(['images/b.jpg', 0.3, 2, 4]);
    stepper.step(1);
    expect([session.image?.filename, ...where(stepper)]).toEqual(['images/a.jpg', 0.6, 3, 4]);
    stepper.step(-1);
    expect([session.image?.filename, ...where(stepper)]).toEqual(['images/b.jpg', 0.3, 2, 4]);
  });

  it('steps no further than the first and the last finding', async () => {
    const { stepper } = await stepperOn();
    stepper.setFiles(files, null);
    expect([stepper.canStep(-1), stepper.canStep(1)]).toEqual([false, true]);

    stepper.step(-1);
    expect(where(stepper)).toEqual([0.9, 1, 4]);
    stepper.step(1);
    stepper.step(1);
    stepper.step(1);
    expect([stepper.canStep(-1), stepper.canStep(1)]).toEqual([true, false]);
    stepper.step(1);
    expect(where(stepper)).toEqual([0.5, 4, 4]);
  });

  it('tells its listener after a step, and whether it selected another image', async () => {
    const { stepper, told } = await stepperOn();
    stepper.setFiles(files, null);
    told.length = 0;

    stepper.step(1);
    stepper.step(1);

    expect(told.filter(selected => selected)).toHaveLength(1);
    expect(told.at(-1)).toBe(true);
    expect(told[0]).toBe(false);
  });

  it('settles on the first finding of an image chosen, and keeps the finding on the same image', async () => {
    const { session, stepper } = await stepperOn();
    stepper.setFiles(files, null);

    session.selectImage('images/a.jpg');
    expect(where(stepper)).toEqual([0.6, 3, 4]);
    stepper.step(1);
    session.selectTool('car');
    expect(where(stepper)).toEqual([0.5, 4, 4]);
  });

  it('steps from an image outside the queue to the image at the rank it last held', async () => {
    const { session, stepper } = await stepperOn();
    stepper.setFiles(files, null);
    stepper.step(1);
    stepper.step(1);

    session.selectImage('images/c.jpg');
    expect(where(stepper)).toEqual([null, 0, 4]);
    expect([stepper.canStep(-1), stepper.canStep(1)]).toEqual([true, true]);
    stepper.step(1);
    expect([session.image?.filename, ...where(stepper)]).toEqual(['images/a.jpg', 0.6, 3, 4]);

    session.selectImage('images/c.jpg');
    stepper.step(-1);
    expect([session.image?.filename, ...where(stepper)]).toEqual(['images/b.jpg', 0.3, 2, 4]);
  });

  describe('a check (#441)', () => {
    const checked = (session: EditSession, filename: string) =>
      session.archive.getImages().find(image => image.filename === filename)!.checked;

    it("adds a checked point at the finding's centre, as one entry, and steps on; undo brings the finding back", async () => {
      const { session, stepper } = await stepperOn();
      stepper.setFiles(files, null);

      await stepper.check();

      expect(checked(session, 'images/b.jpg')).toEqual([{ x: 1150, y: 500 }]);
      expect(session.history.size).toBe(1);
      expect(stepper.queue!.hiddenByChecked).toBe(1);
      // b.jpg, with 0.3 left, falls behind a.jpg.
      expect([session.image?.filename, ...where(stepper)]).toEqual(['images/b.jpg', 0.3, 3, 3]);

      await session.undo();

      expect(checked(session, 'images/b.jpg')).toBe(undefined);
      expect(stepper.position.total).toBe(4);
    });

    it('goes to the first later finding still in the queue, wherever it now is', async () => {
      const { session, stepper } = await stepperOn();
      // a.jpg's 0.6 and b.jpg's 0.9 are checked: b.jpg, with 0.3 left, falls behind a.jpg.
      stepper.setFiles(files, null);
      session.selectImage('images/a.jpg');
      await stepper.check();
      stepper.step(-1);
      stepper.step(-1);
      expect([session.image?.filename, ...where(stepper)]).toEqual(['images/b.jpg', 0.9, 1, 3]);

      await stepper.check();

      expect([session.image?.filename, ...where(stepper)]).toEqual(['images/b.jpg', 0.3, 2, 2]);
    });

    it('goes past a later finding its point hides too, and stays with nothing after the last', async () => {
      const { session, stepper } = await stepperOn(['images/a.jpg', 'images/b.jpg']);
      // A phantom on a.jpg and a stretch under it, then b.jpg's phantom.
      stepper.setFiles(
        {
          predictions: predictions([
            predicted('images/a.jpg', [box(0, 300, 0.9)]),
            predicted('images/b.jpg', [box(0, 300, 0.5)]),
          ]),
          scoredPositions: scored([
            scoredImage('images/a.jpg', [{ track: 0, positions: [at(15, 'clear', 0.8)] }]),
          ]),
        },
        null
      );

      await stepper.check();
      expect([session.image?.filename, ...where(stepper)]).toEqual(['images/b.jpg', 0.5, 1, 1]);

      await stepper.check();
      expect([session.image?.filename, ...where(stepper)]).toEqual(['images/b.jpg', null, 0, 0]);
    });

    it('sets the point at the centre of each kind of finding, which hides it', async () => {
      const { session, stepper } = await stepperOn(['images/a.jpg']);
      session.archive.getImages().find(image => image.filename === 'images/a.jpg')!.labels = [
        car('c1', 3000, 3300),
        car('c2', 500, 800),
      ];
      stepper.setFiles(
        {
          predictions: predictions([predicted('images/a.jpg', [box(2000, 2400, 0.9), box(500, 680, 0.8)])]),
          scoredPositions: scored([
            scoredImage('images/a.jpg', [
              { track: 0, positions: [at(100, 'clear', 0.97), at(101, 'clear', 0.9), at(102, 'clear', 0.9)] },
            ]),
          ]),
        },
        null
      );
      const kinds = [];

      for (let i = 0; i < 4; i++) {
        kinds.push(stepper.finding!.kind);
        await stepper.check();
      }

      expect(kinds).toEqual(['false-occupied', 'missed', 'phantom', 'pose-off']);
      expect(checked(session, 'images/a.jpg')).toEqual([
        { x: 1010, y: 500 },
        { x: 3150, y: 500 },
        { x: 2200, y: 500 },
        { x: 650, y: 500 },
      ]);
      expect(stepper.position.total).toBe(0);
    });

    it('sets the reason on the point the last check set, on its image, as its own entry', async () => {
      const { session, stepper } = await stepperOn();
      stepper.setFiles(files, null);
      stepper.step(1);

      const check = stepper.check();
      const reason = stepper.reason('car end');
      await Promise.all([check, reason]);

      expect(session.image?.filename).toBe('images/a.jpg');
      expect(checked(session, 'images/b.jpg')).toEqual([{ x: 150, y: 500, reason: 'car end' }]);
      expect(session.history.size).toBe(2);
    });

    it('sets no reason before a check', async () => {
      const { session, stepper } = await stepperOn();
      stepper.setFiles(files, null);

      await stepper.reason('car end');

      expect(checked(session, 'images/b.jpg')).toBe(undefined);
      expect(session.history.size).toBe(0);
    });
  });

  describe('striking', () => {
    // A false occupied at x 100 to 120 and a false clear under c1, at x 300 to 310.
    const stretchFile = scored([
      scoredImage('images/a.jpg', [
        {
          track: 0,
          positions: [
            at(10, 'clear', 0.9),
            at(11, 'clear', 0.8),
            at(12, 'clear', 0.7),
            at(30, 'occupied', 0.2),
            at(31, 'occupied', 0.1),
          ],
        },
      ]),
    ]);
    const stretchFiles: FindingsFiles = { predictions: null, scoredPositions: stretchFile };
    const FALSE_OCCUPIED = ['images/a.jpg', 'false-occupied', 0.9, [10, 11, 12]];
    const FALSE_CLEAR = ['images/a.jpg', 'false-clear', 0.9, [30, 31]];

    /** A stepper on a.jpg, with cars c1 at x 290 to 320 and c2 at x 2000 to 2300, and `stretchFiles` open. */
    async function struckOn() {
      const on = await stepperOn(['images/a.jpg']);
      on.session.archive.getImages().find(image => image.filename === 'images/a.jpg')!.labels = [
        car('c1', 290, 320),
        car('c2', 2000, 2300),
      ];
      on.stepper.setFiles(stretchFiles, null);
      on.session.selectTool('car');
      return on;
    }

    /** Labels a car from x `x0` to `x1` along the track, as two clicks of the car tool. */
    async function label(session: EditSession, x0: number, x1: number) {
      await session.click({ x: x0, y: 500 }, 1);
      await session.click({ x: x1, y: 500 }, 1);
    }

    it('strikes a false occupied once a car is labelled under it', async () => {
      const { session, stepper } = await struckOn();
      expect(stretches(stepper.queue!)).toEqual([FALSE_OCCUPIED, FALSE_CLEAR]);

      await label(session, 90, 130);

      expect(stretches(stepper.queue!)).toEqual([FALSE_CLEAR]);
    });

    it('strikes a false clear once its car is moved', async () => {
      const { session, stepper } = await struckOn();

      const drag = session.beginDrag({ x: 290, y: 500 }, 1)!;
      drag.move({ x: 295, y: 500 });
      await drag.end();

      expect(stretches(stepper.queue!)).toEqual([FALSE_OCCUPIED]);
    });

    it('strikes neither for a car labelled elsewhere', async () => {
      const { session, stepper } = await struckOn();

      await label(session, 1000, 1300);

      expect(session.image?.labels).toHaveLength(3);
      expect(stretches(stepper.queue!)).toEqual([FALSE_OCCUPIED, FALSE_CLEAR]);
    });

    it('keeps a finding struck once the car is gone again', async () => {
      const { session, stepper } = await struckOn();
      await label(session, 90, 130);

      await session.undo();

      expect(session.image?.labels).toHaveLength(2);
      expect(stretches(stepper.queue!)).toEqual([FALSE_CLEAR]);
    });

    it('strikes a finding a checked point hid once a car is labelled under it, so the point can go', async () => {
      const { session, stepper } = await struckOn();
      await session.addCheckedPoint({ x: 50, y: 330 });
      expect(stretches(stepper.queue!)).toEqual([FALSE_CLEAR]);
      expect(stepper.queue!.hiddenByChecked).toBe(1);

      await label(session, 90, 130);
      await session.removeCheckedPoint({ x: 50, y: 330 });

      expect(session.image?.checked).toBe(undefined);
      expect(stretches(stepper.queue!)).toEqual([FALSE_CLEAR]);
      expect(stepper.queue!.hiddenByChecked).toBe(0);
    });

    it('forgets what it struck for another scored-positions file, and not for the same file again or a row', async () => {
      const { session, stepper } = await struckOn();
      await label(session, 90, 130);

      stepper.setFiles({ ...stretchFiles }, null);
      expect(stretches(stepper.queue!)).toEqual([FALSE_CLEAR]);
      stepper.setFiles(stretchFiles, { track: 0 });
      expect(stretches(stepper.queue!)).toEqual([FALSE_CLEAR]);

      stepper.setFiles({ predictions: null, scoredPositions: { ...stretchFile } }, null);
      expect(stretches(stepper.queue!)).toEqual([FALSE_OCCUPIED, FALSE_CLEAR]);
    });
  });

  describe('a drag in progress', () => {
    /**
     * A stepper on a.jpg with two false occupied stretches, at x 100 to 120
     * scored 0.95 and x 600 to 610 scored 0.8, and a car c1 between them
     * from x 300 to 400, whose left end is dragged over the first stretch.
     */
    async function dragOver() {
      const on = await stepperOn(['images/a.jpg']);
      on.session.archive.getImages().find(image => image.filename === 'images/a.jpg')!.labels = [
        car('c1', 300, 400),
      ];
      const positions = [9, 10, 11, 12, 13, 59, 60, 61, 62].map((along, i) =>
        at(along, 'clear', [0.1, 0.95, 0.8, 0.7, 0.2, 0.1, 0.8, 0.7, 0.1][i])
      );
      on.stepper.setFiles(
        { predictions: null, scoredPositions: scored([scoredImage('images/a.jpg', [{ track: 0, positions }])]) },
        null
      );
      on.session.selectTool('car');
      expect(where(on.stepper)).toEqual([0.95, 1, 2]);
      const drag = on.session.beginDrag({ x: 300, y: 500 }, 1)!;
      drag.move({ x: 50, y: 500 });
      expect(on.session.image?.labels[0].p0.x).toBe(50);
      return { ...on, drag };
    }

    it('strikes nothing it only passed over, and keeps the queue and the place on the way', async () => {
      const { session, stepper, drag } = await dragOver();
      expect(where(stepper)).toEqual([0.95, 1, 2]);

      drag.move({ x: 250, y: 500 });
      await drag.end();

      expect(session.image?.labels[0].p0.x).toBe(250);
      expect(where(stepper)).toEqual([0.95, 1, 2]);
    });

    it('keeps the queue it had until the drag ends', async () => {
      const { stepper, drag } = await dragOver();
      const queue = stepper.queue;

      drag.move({ x: 60, y: 500 });

      expect(stepper.queue).toBe(queue);
      await drag.end();
      expect(stepper.queue).not.toBe(queue);
    });

    it('strikes nothing when it is cancelled', async () => {
      const { session, stepper, drag } = await dragOver();

      await drag.cancel();

      expect(session.image?.labels[0].p0.x).toBe(300);
      expect(where(stepper)).toEqual([0.95, 1, 2]);
    });

    it('strikes what it leaves under a car when it ends', async () => {
      const { stepper, drag } = await dragOver();

      await drag.end();

      expect(where(stepper)).toEqual([0.8, 1, 1]);
    });
  });

  describe('the files', () => {
    it('has no queue with no file open, and none once the files close', async () => {
      const { session, stepper } = await stepperOn();
      expect(stepper.queue).toBe(null);

      stepper.setFiles(files, null);
      stepper.setFiles({ predictions: null, scoredPositions: null }, null);

      expect(stepper.queue).toBe(null);
      expect(where(stepper)).toEqual([null, 0, 0]);
      expect(session.image?.filename).toBe('images/b.jpg');
    });

    it("starts other files with no place, at their queue's first finding", async () => {
      const { session, stepper } = await stepperOn();
      stepper.setFiles(files, null);
      stepper.step(1);
      stepper.step(1);

      stepper.setFiles({ ...files }, null);

      expect([session.image?.filename, ...where(stepper)]).toEqual(['images/b.jpg', 0.9, 1, 4]);
    });

    it('keeps the place for files that come with a refusal', async () => {
      const { session, stepper } = await stepperOn();
      stepper.setFiles(files, null);
      stepper.step(1);
      stepper.step(1);

      stepper.setFiles({ ...files }, null, true);

      expect([session.image?.filename, ...where(stepper)]).toEqual(['images/a.jpg', 0.6, 3, 4]);
    });

    it("holds only a row's classifier findings, from the first of them", async () => {
      const { session, stepper } = await stepperOn();
      const both: FindingsFiles = {
        ...files,
        scoredPositions: scored([
          scoredImage('images/c.jpg', [
            { track: 0, positions: [at(0, 'clear', 0.7)] },
            { track: 1, positions: [at(50, 'clear', 0.95)] },
          ]),
        ]),
      };
      stepper.setFiles(both, null);
      stepper.step(1);
      stepper.step(1);
      expect([session.image?.filename, ...where(stepper)]).toEqual(['images/b.jpg', 0.9, 3, 6]);

      stepper.setFiles(both, { track: 0 });

      expect([session.image?.filename, ...where(stepper)]).toEqual(['images/c.jpg', 0.7, 1, 1]);
    });
  });

  it("goes to a replaced archive's first finding with the files kept", async () => {
    // Another archive, with no b.jpg.
    const { session, stepper } = await stepperOn(['images/a.jpg', 'images/c.jpg']);

    stepper.setFiles(files, null);

    expect([session.image?.filename, ...where(stepper)]).toEqual(['images/a.jpg', 0.6, 1, 2]);
  });

  it('settles on the changes of the session only while something listens to it', async () => {
    const { session } = await stepperOn();
    const stepper = new FindingsStepper(session);
    stepper.setFiles(files, null);
    session.selectImage('images/c.jpg');
    expect(where(stepper)).toEqual([0.9, 1, 4]);

    const stop = stepper.subscribe(() => {});
    session.selectImage('images/a.jpg');
    expect(where(stepper)).toEqual([0.6, 3, 4]);

    stop();
    session.selectImage('images/c.jpg');
    expect(where(stepper)).toEqual([0.6, 3, 4]);
  });
});

describe('stepping through the queue', () => {
  const files: FindingsFiles = {
    scoredPositions: null,
    predictions: predictions([
      predicted('images/a.jpg', [box(0, 300, 0.5), box(1000, 1300, 0.6)]),
      predicted('images/b.jpg', [box(0, 300, 0.3), box(1000, 1300, 0.9)]),
    ]),
  };
  // b.jpg first with two findings, then a.jpg with two.
  const queue = queueOf(manifest([image('images/a.jpg', []), image('images/b.jpg', []), image('images/c.jpg', [])]), files);

  const at = (filename: string, finding: number, rank: number): QueuePlace => ({
    filename,
    finding,
    rank,
  });

  it('settles on the first finding of the image on screen', () => {
    expect(settle(queue, 'images/a.jpg', null)).toEqual(at('images/a.jpg', 0, 1));
    expect(settle(queue, 'images/a.jpg', at('images/b.jpg', 1, 0))).toEqual(at('images/a.jpg', 0, 1));
  });

  it('keeps the finding on the same image, within its findings', () => {
    expect(settle(queue, 'images/a.jpg', at('images/a.jpg', 1, 1))).toEqual(at('images/a.jpg', 1, 1));
    expect(settle(queue, 'images/a.jpg', at('images/a.jpg', 5, 0))).toEqual(at('images/a.jpg', 1, 1));
  });

  it('keeps the rank of an image that has left the queue', () => {
    expect(settle(queue, 'images/c.jpg', at('images/c.jpg', 0, 1))).toEqual(at('images/c.jpg', 0, 1));
    expect(settle(queue, 'images/c.jpg', null)).toEqual(at('images/c.jpg', 0, 0));
    expect(settle(queue, null, null)).toBeNull();
  });

  it('steps within an image, then to the next image', () => {
    expect(step(queue, at('images/b.jpg', 0, 0), 1)).toEqual(at('images/b.jpg', 1, 0));
    expect(step(queue, at('images/b.jpg', 1, 0), 1)).toEqual(at('images/a.jpg', 0, 1));
    expect(step(queue, at('images/a.jpg', 1, 1), 1)).toBeNull();
  });

  it('steps back to the last finding of the image before', () => {
    expect(step(queue, at('images/a.jpg', 0, 1), -1)).toEqual(at('images/b.jpg', 1, 0));
    expect(step(queue, at('images/b.jpg', 0, 0), -1)).toBeNull();
  });

  it('steps from an image outside the queue to the image at its rank', () => {
    expect(step(queue, at('images/c.jpg', 0, 1), 1)).toEqual(at('images/a.jpg', 0, 1));
    expect(step(queue, at('images/c.jpg', 0, 1), -1)).toEqual(at('images/b.jpg', 1, 0));
    expect(step(queue, at('images/c.jpg', 0, 2), 1)).toBeNull();
  });

  it('names the finding at a place, and none on an image outside the queue', () => {
    expect(findingAt(queue, at('images/b.jpg', 0, 0))?.score).toBe(0.9);
    expect(findingAt(queue, at('images/c.jpg', 0, 0))).toBeNull();
  });

  it("counts a place's finding from 1 among all the queue's, and 0 on an image outside it", () => {
    expect(queuePosition(queue, at('images/b.jpg', 0, 0))).toEqual({ position: 1, total: 4 });
    expect(queuePosition(queue, at('images/a.jpg', 1, 1))).toEqual({ position: 4, total: 4 });
    expect(queuePosition(queue, at('images/c.jpg', 0, 1))).toEqual({ position: 0, total: 4 });
    expect(queuePosition(queue, null)).toEqual({ position: 0, total: 4 });
  });

  describe('after a checked point', () => {
    /** The queue with a checked point at each of `points` on b.jpg. */
    function checkedOnB(...points: Point[]) {
      return queueOf(
        manifest([image('images/a.jpg', []), { ...image('images/b.jpg', []), checked: points }, image('images/c.jpg', [])]),
        files
      );
    }

    it('names the same finding in a queue made again, and no other', () => {
      const again = checkedOnB();

      expect(sameFinding(queue.images[0].findings[0], again.images[0].findings[0])).toBe(true);
      expect(sameFinding(queue.images[0].findings[0], again.images[0].findings[1])).toBe(false);
      expect(sameFinding(null, null)).toBe(true);
      expect(sameFinding(queue.images[0].findings[0], null)).toBe(false);
    });

    it('goes to the first later finding still in the queue, wherever it now is', () => {
      // b.jpg's 0.9 is hidden: b.jpg falls behind a.jpg.
      const now = checkedOnB({ x: 1150, y: 500 });

      expect(nextStillQueued(queue, at('images/b.jpg', 0, 0), now)).toEqual(at('images/b.jpg', 0, 1));
    });

    it("goes past a later finding that is gone, and to nothing after the queue's last", () => {
      const now = checkedOnB({ x: 1150, y: 500 }, { x: 150, y: 500 });

      expect(nextStillQueued(queue, at('images/b.jpg', 0, 0), now)).toEqual(at('images/a.jpg', 0, 0));
      expect(nextStillQueued(queue, at('images/a.jpg', 1, 1), now)).toBeNull();
    });
  });
});

import { describe, it, expect } from 'vitest';
import { getDPT } from '@rails49/r49';
import type { CarLabel, Image, ManifestData } from '@rails49/r49';
import type { Detection } from '@rails49/detector';
import type { PredictedImage, Predictions } from '../src/findingsFiles.js';
import { findingAt, findingsQueue, settle, step } from '../src/findingsQueue.js';
import type { FindingsQueue, QueuePlace } from '../src/findingsQueue.js';

const ARCHIVE = 'archive-a';

/** A calibrated archive of `images`, in a frame large enough for every car below. */
function manifest(images: Image[]): ManifestData {
  return {
    version: 4,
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
      sensors: [],
    },
    camera: { resolution: { width: 4000, height: 1000 } },
    images,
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

describe('findingsQueue', () => {
  it('the test archive is calibrated', () => {
    expect(getDPT(manifest([]))).not.toBeNull();
  });

  it("leaves out and counts the entries for other archives", () => {
    const queue = findingsQueue(manifest([image('a.jpg', [])]), {
      predictions: predictions([
        predicted('a.jpg', [box(0, 300, 0.9)]),
        predicted('a.jpg', [box(0, 300, 0.9)], 'archive-b'),
        predicted('c.jpg', [box(0, 300, 0.9)], 'archive-c'),
      ]),
    });

    expect(queue.predictionsElsewhere).toBe(2);
    expect(summary(queue)).toEqual([{ filename: 'a.jpg', findings: [['phantom', 0.9]] }]);
  });

  it('scores a phantom by its confidence, and ignores a box under the threshold', () => {
    const queue = findingsQueue(manifest([image('a.jpg', [])]), {
      predictions: predictions([predicted('a.jpg', [box(0, 300, 0.6), box(1000, 1300, 0.2)])]),
    });

    expect(summary(queue)).toEqual([{ filename: 'a.jpg', findings: [['phantom', 0.6]] }]);
    expect(queue.images[0].findings[0].match.detection).toEqual(box(0, 300, 0.6));
  });

  it('scores a miss by the most confident box on its label, under the threshold too', () => {
    const queue = findingsQueue(manifest([image('a.jpg', [car('c1', 0, 300)])]), {
      predictions: predictions([predicted('a.jpg', [box(0, 300, 0.2), box(10, 300, 0.1)])]),
    });

    expect(summary(queue)).toEqual([{ filename: 'a.jpg', findings: [['missed', 0.8]] }]);
    expect(queue.images[0].findings[0].match.label?.id).toBe('c1');
  });

  it('scores a miss with no box on its label as though one were at the floor', () => {
    const queue = findingsQueue(manifest([image('a.jpg', [car('c1', 0, 300)])]), {
      predictions: predictions([predicted('a.jpg', [box(2000, 2300, 0.9)])]),
    });

    expect(summary(queue)).toEqual([
      { filename: 'a.jpg', findings: [['missed', 0.95], ['phantom', 0.9]] },
    ]);
  });

  it('scores a pose-off by its confidence', () => {
    const queue = findingsQueue(manifest([image('a.jpg', [car('c1', 0, 300)])]), {
      predictions: predictions([predicted('a.jpg', [box(0, 180, 0.7)])]),
    });

    expect(summary(queue)).toEqual([{ filename: 'a.jpg', findings: [['pose-off', 0.7]] }]);
  });

  it('lists neither an agreed box nor a duplicate', () => {
    const queue = findingsQueue(manifest([image('a.jpg', [car('c1', 0, 300)])]), {
      predictions: predictions([predicted('a.jpg', [box(0, 300, 0.9), box(5, 300, 0.8)])]),
    });

    expect(queue.images).toEqual([]);
  });

  it('orders images by their highest-scoring finding, and findings within one by score', () => {
    const queue = findingsQueue(
      manifest([image('a.jpg', []), image('b.jpg', []), image('c.jpg', [])]),
      {
        predictions: predictions([
          predicted('a.jpg', [box(0, 300, 0.5), box(1000, 1300, 0.6)]),
          predicted('b.jpg', [box(0, 300, 0.3), box(1000, 1300, 0.9)]),
          predicted('c.jpg', []),
        ]),
      }
    );

    expect(summary(queue)).toEqual([
      { filename: 'b.jpg', findings: [['phantom', 0.9], ['phantom', 0.3]] },
      { filename: 'a.jpg', findings: [['phantom', 0.6], ['phantom', 0.5]] },
    ]);
  });

  it('matches against the labels as they are now: a label added under a phantom ends it', () => {
    const file = { predictions: predictions([predicted('a.jpg', [box(0, 300, 0.9)])]) };
    expect(summary(findingsQueue(manifest([image('a.jpg', [])]), file))).toHaveLength(1);

    const fixed = findingsQueue(manifest([image('a.jpg', [car('c1', 0, 300)])]), file);

    expect(fixed.images).toEqual([]);
  });

  it('gives no findings for an image the archive does not hold', () => {
    const queue = findingsQueue(manifest([]), {
      predictions: predictions([predicted('gone.jpg', [box(0, 300, 0.9)])]),
    });

    expect(queue).toEqual({ images: [], predictionsElsewhere: 0 });
  });

  it('is empty with no file open', () => {
    expect(findingsQueue(manifest([image('a.jpg', [])]), { predictions: null })).toEqual({
      images: [],
      predictionsElsewhere: 0,
    });
  });
});

describe('stepping through the queue', () => {
  // b.jpg first with two findings, then a.jpg with two.
  const queue = findingsQueue(manifest([image('a.jpg', []), image('b.jpg', []), image('c.jpg', [])]), {
    predictions: predictions([
      predicted('a.jpg', [box(0, 300, 0.5), box(1000, 1300, 0.6)]),
      predicted('b.jpg', [box(0, 300, 0.3), box(1000, 1300, 0.9)]),
    ]),
  });

  const at = (filename: string, finding: number, rank: number): QueuePlace => ({
    filename,
    finding,
    rank,
  });

  it('settles on the first finding of the image on screen', () => {
    expect(settle(queue, 'a.jpg', null)).toEqual(at('a.jpg', 0, 1));
    expect(settle(queue, 'a.jpg', at('b.jpg', 1, 0))).toEqual(at('a.jpg', 0, 1));
  });

  it('keeps the finding on the same image, within its findings', () => {
    expect(settle(queue, 'a.jpg', at('a.jpg', 1, 1))).toEqual(at('a.jpg', 1, 1));
    expect(settle(queue, 'a.jpg', at('a.jpg', 5, 0))).toEqual(at('a.jpg', 1, 1));
  });

  it('keeps the rank of an image that has left the queue', () => {
    expect(settle(queue, 'c.jpg', at('c.jpg', 0, 1))).toEqual(at('c.jpg', 0, 1));
    expect(settle(queue, 'c.jpg', null)).toEqual(at('c.jpg', 0, 0));
    expect(settle(queue, null, null)).toBeNull();
  });

  it('steps within an image, then to the next image', () => {
    expect(step(queue, at('b.jpg', 0, 0), 1)).toEqual(at('b.jpg', 1, 0));
    expect(step(queue, at('b.jpg', 1, 0), 1)).toEqual(at('a.jpg', 0, 1));
    expect(step(queue, at('a.jpg', 1, 1), 1)).toBeNull();
  });

  it('steps back to the last finding of the image before', () => {
    expect(step(queue, at('a.jpg', 0, 1), -1)).toEqual(at('b.jpg', 1, 0));
    expect(step(queue, at('b.jpg', 0, 0), -1)).toBeNull();
  });

  it('steps from an image outside the queue to the image at its rank', () => {
    expect(step(queue, at('c.jpg', 0, 1), 1)).toEqual(at('a.jpg', 0, 1));
    expect(step(queue, at('c.jpg', 0, 1), -1)).toEqual(at('b.jpg', 1, 0));
    expect(step(queue, at('c.jpg', 0, 2), 1)).toBeNull();
  });

  it('names the finding at a place, and none on an image outside the queue', () => {
    expect(findingAt(queue, at('b.jpg', 0, 0))?.score).toBe(0.9);
    expect(findingAt(queue, at('c.jpg', 0, 0))).toBeNull();
  });
});

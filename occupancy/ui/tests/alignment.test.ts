import { describe, expect, it } from 'vitest';
import { alignOverlay, type Homography } from '../src/alignment.ts';

const SENSOR = { id: 'S1', x: 100, y: 50, name: 'Siding' };
const TRACK = {
  nodes: [
    { x: 100, y: 50, heading: 0 },
    { x: 200, y: 50, heading: 0 },
  ],
  clicks: [{ x: 100, y: 50 }, { x: 200, y: 50, straight: true }],
};
const DETECTION = { centre: { x: 100, y: 50 }, length: 40, width: 19, angle: 0, class: 'car', confidence: 0.9 };
const POINT = { px: { x: 100, y: 50 }, world: { x: 3, y: 4, z: 0 } };
const OVERLAY = { sensors: [SENSOR], tracks: [TRACK], calibrationPoints: [POINT], detections: [DETECTION] };

describe('alignOverlay', () => {
  it('moves everything by a shift and turns nothing', () => {
    const shift: Homography = [1, 0, 5, 0, 1, -3, 0, 0, 1];
    const { sensors, tracks, calibrationPoints, detections } = alignOverlay(shift, OVERLAY);

    expect(sensors).toEqual([{ id: 'S1', x: 105, y: 47, name: 'Siding' }]);
    expect(calibrationPoints).toEqual([{ px: { x: 105, y: 47 }, world: { x: 3, y: 4, z: 0 } }]);
    expect(tracks).toEqual([
      {
        nodes: [
          { x: 105, y: 47, heading: 0 },
          { x: 205, y: 47, heading: 0 },
        ],
        clicks: [{ x: 105, y: 47 }, { x: 205, y: 47, straight: true }],
      },
    ]);
    expect(detections).toEqual([{ ...DETECTION, centre: { x: 105, y: 47 } }]);
  });

  it('moves and turns each point by the tilt where it stands', () => {
    // w = 0.001·x + 1, so (100, 50) has w = 1.1 and lands at (1000/11, 500/11).
    // Along x there, the frame moves 0.909/1.1 across and −0.0455/1.1 down:
    // a heading of 0 turns to −atan(0.05).
    const tilt: Homography = [1, 0, 0, 0, 1, 0, 0.001, 0, 1];
    const { sensors, tracks, calibrationPoints, detections } = alignOverlay(tilt, OVERLAY);

    expect(sensors[0].x).toBeCloseTo(90.909, 3);
    expect(sensors[0].y).toBeCloseTo(45.455, 3);
    expect(calibrationPoints[0].px).toEqual({ x: sensors[0].x, y: sensors[0].y });
    const [near, far] = tracks[0].nodes;
    expect(near.heading).toBeCloseTo(-0.049958, 5);
    // (200, 50) has w = 1.2: (166.667, 41.667). A line stays a line, so its
    // heading is the same.
    expect(far.x).toBeCloseTo(166.667, 3);
    expect(far.y).toBeCloseTo(41.667, 3);
    expect(far.heading).toBeCloseTo(-0.049958, 5);
    expect(tracks[0].clicks![1]).toEqual({ x: far.x, y: far.y, straight: true });
    // A box keeps its length and width, and turns as a track would.
    expect(detections![0].centre.x).toBeCloseTo(90.909, 3);
    expect(detections![0].angle).toBeCloseTo(-0.049958, 5);
    expect(detections![0].length).toBe(40);
    expect(detections![0].width).toBe(19);
  });

  it('leaves a null L0 null', () => {
    const shift: Homography = [1, 0, 5, 0, 1, -3, 0, 0, 1];
    expect(alignOverlay(shift, { ...OVERLAY, detections: null }).detections).toBeNull();
  });
});

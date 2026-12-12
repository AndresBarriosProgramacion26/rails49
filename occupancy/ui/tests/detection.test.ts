import { describe, it, expect } from 'vitest';
import { boxCorners, carWidthPx, polygonIoU } from '../src/detection.js';
import type { Detection } from '../src/detection.js';

function box(overrides: Partial<Detection> = {}): Detection {
  return {
    centre: { x: 50, y: 20 },
    length: 40,
    width: 10,
    angle: 0,
    class: 'stock',
    confidence: 0.9,
    ...overrides,
  };
}

describe('carWidthPx', () => {
  it('is 3000 mm over the 1435 mm gauge, in DPT pixels', () => {
    expect(carWidthPx(1435)).toBe(3000);
    expect(carWidthPx(20)).toBeCloseTo(41.81, 2);
  });
});

describe('boxCorners', () => {
  it('walks the perimeter of an unrotated box', () => {
    expect(boxCorners(box())).toEqual([
      { x: 30, y: 25 },
      { x: 70, y: 25 },
      { x: 70, y: 15 },
      { x: 30, y: 15 },
    ]);
  });

  it('turns with the angle', () => {
    const corners = boxCorners(box({ angle: Math.PI / 2 }));
    const rounded = corners.map(c => ({ x: Math.round(c.x) + 0, y: Math.round(c.y) + 0 }));
    expect(rounded).toEqual([
      { x: 45, y: 0 },
      { x: 45, y: 40 },
      { x: 55, y: 40 },
      { x: 55, y: 0 },
    ]);
  });
});

describe('polygonIoU', () => {
  const square = (x: number, y: number, side: number) => [
    { x, y },
    { x: x + side, y },
    { x: x + side, y: y + side },
    { x, y: y + side },
  ];

  it('is 1 for a box against itself', () => {
    expect(polygonIoU(square(0, 0, 10), square(0, 0, 10))).toBeCloseTo(1);
  });

  it('is 0 for boxes that do not touch', () => {
    expect(polygonIoU(square(0, 0, 10), square(20, 0, 10))).toBe(0);
  });

  it('is a third for two squares sharing half their area', () => {
    expect(polygonIoU(square(0, 0, 10), square(5, 0, 10))).toBeCloseTo(1 / 3);
  });

  it('does not depend on winding', () => {
    expect(polygonIoU(square(0, 0, 10), square(5, 0, 10).reverse())).toBeCloseTo(1 / 3);
  });
});

import { readFileSync } from 'node:fs';
import { describe, expect, it, vi } from 'vitest';
import { carWidthPx } from '../src/geometry.ts';
import { resample, type Pixels } from '../src/resample.ts';
import { inputLayout, type Tile } from '../src/tiles.ts';
import type { Frame } from '../src/types.ts';

/**
 * The layout and resample cases, which `lib/detector-py/tests/test_conformance.py`
 * reads too. They state
 * their own configuration, `conformance/model.json`, which stands in for the
 * generated constants.
 */

vi.mock('../src/generated.ts', async () => {
  const { readFileSync } = await import('node:fs');
  const config = JSON.parse(readFileSync(new URL('../../../conformance/model.json', import.meta.url), 'utf8'));
  return {
    DETECTOR_CANVAS: config.canvas,
    DETECTOR_DPT: config.dpt,
    DETECTOR_TILE_OVERLAP_MM: config.tile_overlap_mm,
    DETECTOR_CLASSES: config.classes,
    STANDARD_WIDTH: config.standard_width,
    STANDARD_GAUGE: config.standard_gauge,
  };
});

function cases<T>(name: string): T {
  return JSON.parse(readFileSync(new URL(`../../../conformance/${name}.json`, import.meta.url), 'utf8')) as T;
}

interface RgbFrame extends Frame {
  readonly rgb: string;
}

function pixels({ rgb, width, height }: RgbFrame): Pixels {
  const packed = Buffer.from(rgb, 'base64');
  const data = new Uint8ClampedArray(width * height * 4);
  for (let i = 0; i < width * height; i++) {
    data.set([packed[i * 3], packed[i * 3 + 1], packed[i * 3 + 2], 255], i * 4);
  }
  return { data, width, height };
}

const layoutCases = cases<{
  tolerance: number;
  cases: {
    name: string;
    frame: Frame;
    dpt: number;
    scale: number;
    size: Frame;
    tiles: Tile[];
  }[];
  car_width: { dpt: number; px: number }[];
}>('layout');

describe('the input layout', () => {
  it.each(layoutCases.cases)('$name', c => {
    const actual = inputLayout(c.frame, c.dpt);
    expect(Math.abs(actual.scale - c.scale)).toBeLessThanOrEqual(layoutCases.tolerance);
    expect(actual.size).toEqual(c.size);
    expect(actual.tiles).toEqual(c.tiles);
  });

  it.each(layoutCases.car_width)('car width at DPT $dpt', c => {
    expect(Math.abs(carWidthPx(c.dpt) - c.px)).toBeLessThanOrEqual(layoutCases.tolerance);
  });
});

const resampling = cases<{
  tolerance: number;
  source: RgbFrame;
  cases: { name: string; size: Frame; rgb: string }[];
}>('resample');

describe('the resample against sharp', () => {
  it.each(resampling.cases)('$name', c => {
    const actual = resample(pixels(resampling.source), c.size);
    const expected = Buffer.from(c.rgb, 'base64');
    let worst = 0;
    for (let i = 0; i < c.size.width * c.size.height; i++) {
      for (let channel = 0; channel < 3; channel++) {
        worst = Math.max(worst, Math.abs(actual.data[i * 4 + channel] - expected[i * 3 + channel]));
      }
    }
    expect(worst).toBeLessThanOrEqual(resampling.tolerance);
  });
});

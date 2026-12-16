import { describe, it, expect } from 'vitest';
import { blockLabel, blockName, blockNameRefusal, blockSensorIds, pairName } from '../src/block.js';

describe('blockSensorIds', () => {
  it('names end A and end B after the block', () => {
    expect(blockSensorIds('c3')).toEqual(['c3.A', 'c3.B']);
  });
});

describe('pairName', () => {
  it('gives x for x.A then x.B', () => {
    expect(pairName('c3.A', 'c3.B')).toBe('c3');
    expect(pairName('yard.west.A', 'yard.west.B')).toBe('yard.west');
  });

  it('gives null for any other pair, or a place with no sensor', () => {
    expect(pairName('c3.B', 'c3.A')).toBeNull();
    expect(pairName('c3.A', 'c4.B')).toBeNull();
    expect(pairName('c3.a', 'c3.b')).toBeNull();
    expect(pairName(null, 'c3.B')).toBeNull();
    expect(pairName('c3.A', null)).toBeNull();
  });
});

describe('blockName', () => {
  it('trims the ends and keeps inner spaces', () => {
    expect(blockName('  yard throat ')).toBe('yard throat');
  });
});

describe('blockNameRefusal', () => {
  it('takes a name whose sensor ids no other sensor has', () => {
    expect(blockNameRefusal('c3', ['c3', 'c4.A'])).toBeNull();
  });

  it('refuses a blank name', () => {
    expect(blockNameRefusal('  ', [])).toBe('A name is required — the block’s sensors are named after it.');
  });

  it('refuses a character a sensor id cannot carry', () => {
    for (const name of ['c+3', 'c#3', 'c/3']) expect(blockNameRefusal(name, []), name).toMatch(/cannot contain/);
  });

  it('names the sensor id another sensor already has', () => {
    expect(blockNameRefusal('c3', ['c3.A'])).toBe('Another sensor in this layout already has the id c3.A.');
    expect(blockNameRefusal(' c3 ', ['c3.B'])).toBe('Another sensor in this layout already has the id c3.B.');
  });
});

describe('blockLabel', () => {
  const points = [{ x: 0, y: 0 }];

  it('gives the name and the length in mm', () => {
    expect(blockLabel({ name: 'c3', points, lengthMm: 412, reason: null })).toBe('c3: 412 mm');
  });

  it('gives the name and why there is no length', () => {
    expect(blockLabel({ name: 'c3', points, lengthMm: null, reason: 'not-on-one-track' })).toBe('c3: no length, not on one track');
    expect(blockLabel({ name: 'c3', points, lengthMm: null, reason: 'not-calibrated' })).toBe('c3: no length, no calibration');
  });
});

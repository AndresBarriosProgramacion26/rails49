import { describe, expect, it } from 'vitest';
import { blackOut, type RawImage } from '../src/yolo_pixels.ts';

/**
 * Blacking out the exclusion zones of an image's pixels, before it is cut into
 * tiles.
 */

/** A 10x8 image of one grey, `channels` bytes per pixel. */
const grey = (channels: 1 | 3): RawImage => ({
  data: Buffer.alloc(10 * 8 * channels, 200),
  width: 10,
  height: 8,
  channels,
});

/** The pixels as rows of `#` for black and `.` for untouched, from the first channel. */
const picture = ({ data, width, height, channels }: RawImage) =>
  Array.from({ length: height }, (_, y) =>
    Array.from({ length: width }, (_, x) => (data[(y * width + x) * channels] === 0 ? '#' : '.')).join('')
  );

/** A square from (2, 2) to (6, 5): pixels 2 to 5 across and 2 to 4 down have their centres in it. */
const SQUARE = {
  points: [
    { x: 2, y: 2 },
    { x: 6, y: 2 },
    { x: 6, y: 5 },
    { x: 2, y: 5 },
  ],
};

describe('blackOut', () => {
  it('blacks out every pixel whose centre is in a zone, in every channel, and no other', () => {
    const image = grey(3);
    blackOut(image, [SQUARE]);
    expect(picture(image)).toEqual([
      '..........',
      '..........',
      '..####....',
      '..####....',
      '..####....',
      '..........',
      '..........',
      '..........',
    ]);
    const inside = (3 * 10 + 3) * 3;
    expect([...image.data.subarray(inside, inside + 3)]).toEqual([0, 0, 0]);
    const outside = (3 * 10 + 7) * 3;
    expect([...image.data.subarray(outside, outside + 3)]).toEqual([200, 200, 200]);
  });

  it('blacks out a greyscale image, and a zone that reaches past the frame up to its edge', () => {
    const image = grey(1);
    const corner = {
      points: [
        { x: 7, y: -5 },
        { x: 20, y: -5 },
        { x: 20, y: 2 },
        { x: 7, y: 2 },
      ],
    };
    blackOut(image, [corner, SQUARE]);
    expect(picture(image)).toEqual([
      '.......###',
      '.......###',
      '..####....',
      '..####....',
      '..####....',
      '..........',
      '..........',
      '..........',
    ]);
  });

  it('leaves an image with no zone as it is', () => {
    const image = grey(3);
    blackOut(image, []);
    expect(image.data.every(b => b === 200)).toBe(true);
  });
});

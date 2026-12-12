import { STANDARD_GAUGE, STANDARD_WIDTH } from './generated.ts';
import type { CarLabel, Point } from '@rails49/r49';
import type { Frame } from './types.ts';

/**
 * Car boxes: an authored span becomes a training label (`spanToPolygon`), a
 * chord plus a half-width normal, wound around the perimeter.
 */

/** Pixel width of a car, from the resolution it was photographed at.
 *
 * `DPT × STANDARD_WIDTH / STANDARD_GAUGE`. The scale ratio cancels — a car is
 * the same 2.09 track-widths wide in every scale — which is why this needs the
 * DPT and nothing else. Width is derived rather than stored per label, and
 * derived from the *widest* real prototype: an over-wide box biases toward
 * `occupied`, the direction the occupancy output deliberately errs in.
 */
export function carWidthPx(dpt: number): number {
  return (dpt * STANDARD_WIDTH) / STANDARD_GAUGE;
}

/**
 * The four corners of a rectangle given its long axis as a chord, wound around
 * the perimeter: `p0 + n`, `p1 + n`, `p1 - n`, `p0 - n`, where `n` is half a
 * car width along the chord's normal.
 *
 * Walking the perimeter rather than pairing the ends is what makes it a simple
 * quadrilateral — pairing them draws a bowtie. The chord carries centre,
 * orientation and length already, so no trigonometry is involved and none
 * should be reintroduced: an angle would have to be unwrapped somewhere, and
 * the corner form has no branch to get wrong.
 *
 * @param unit Unit vector along `p0 → p1`. Passed in rather than derived so
 *             that the one caller with a degenerate case to report (a
 *             zero-length authored span) can say so in its own words.
 */
function offsetCorners(p0: Point, p1: Point, unit: Point, widthPx: number): Point[] {
  const half = widthPx / 2;
  const nx = -unit.y * half;
  const ny = unit.x * half;

  return [
    { x: p0.x + nx, y: p0.y + ny },
    { x: p1.x + nx, y: p1.y + ny },
    { x: p1.x - nx, y: p1.y - ny },
    { x: p0.x - nx, y: p0.y - ny },
  ];
}

/**
 * A car span as the four **normalized** polygon corners Ultralytics reads,
 * flattened in `x1 y1 x2 y2 x3 y3 x4 y4` order and wound around the perimeter.
 *
 * Corners are **clamped** into `[0, 1]`. A car at the frame edge genuinely has
 * corners outside it, and Ultralytics rejects a label file containing one
 * outright, so the choice is between a clamped box and no box at all — and no
 * box is the unlabeled-car-as-background failure. Clamping bends the rectangle
 * into a quad, which training re-fits to the tightest enclosing rotated rect;
 * the caller is told how many corners moved so it is never silent.
 *
 * @throws If the chord has zero length. Two coincident points name no
 *         orientation, so there is no box to derive — a malformed label, not a
 *         degenerate case to paper over with a default.
 */
export function spanToPolygon(
  label: Pick<CarLabel, 'id' | 'p0' | 'p1'>,
  widthPx: number,
  frame: Frame
): { readonly corners: readonly number[]; readonly clamped: number } {
  const corners = spanCorners(label, widthPx).flatMap(c => [c.x, c.y]);

  let clamped = 0;
  const normalized = corners.map((value, i) => {
    const scaled = value / (i % 2 === 0 ? frame.width : frame.height);
    if (scaled < 0 || scaled > 1) clamped++;
    return Math.min(1, Math.max(0, scaled));
  });

  return { corners: normalized, clamped };
}

/**
 * A car span's four corners in the span's own pixels, unclamped, in the same
 * winding as `spanToPolygon`.
 *
 * @throws If the chord has zero length, as `spanToPolygon` does.
 */
export function spanCorners(label: Pick<CarLabel, 'id' | 'p0' | 'p1'>, widthPx: number): readonly Point[] {
  const dx = label.p1.x - label.p0.x;
  const dy = label.p1.y - label.p0.y;
  const length = Math.hypot(dx, dy);

  if (length === 0) {
    throw new Error(
      `label ${label.id}: p0 and p1 coincide at (${label.p0.x}, ${label.p0.y}), ` +
        `so the span has no orientation and no box can be derived from it`
    );
  }

  return offsetCorners(label.p0, label.p1, { x: dx / length, y: dy / length }, widthPx);
}

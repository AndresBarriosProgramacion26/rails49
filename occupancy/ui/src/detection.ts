import r49Data from '@rails49/r49/data.json';
import type { Point } from '@rails49/r49';

/**
 * A detected car box, and the plane geometry the page needs to draw one or
 * match it to a label.
 *
 * The page runs no model. The boxes come from an occupancy service's answers
 * and from a detector predictions file (`docs/SYSTEM.md` § Findings files),
 * both in the shape below.
 */

/** The frame a set of pixel coordinates is expressed in. */
export interface Frame {
  readonly width: number;
  readonly height: number;
}

/**
 * One detected car: its pose as the detector gave it.
 *
 * `width` is the detector's own, not the DPT-derived {@link carWidthPx}.
 * `length` is the long axis and `width` the short one.
 */
export interface Detection {
  /** Box centre, in frame pixels. */
  readonly centre: Point;
  /** Long axis, in frame pixels. */
  readonly length: number;
  /** Short axis, in frame pixels, as predicted. */
  readonly width: number;
  /** Orientation of the long axis, in radians from the +x axis. */
  readonly angle: number;
  /** The detector's class name. */
  readonly class: string;
  /** The detector's score for this box, in `0…1`. */
  readonly confidence: number;
}

/**
 * The DPT below which cars are too few pixels across for reliable detection:
 * r49's recommended DPT.
 */
export const MIN_DPT: number = r49Data.recommended_dpt;

/** The widest real prototype car, in mm. */
const STANDARD_WIDTH_MM = 3000;

/**
 * Pixel width of a car: `dpt × 3000 / 1435`, the widest prototype over the
 * prototype gauge. The scale cancels, so a car is 2.09 track widths wide in
 * every scale. A wide box errs toward occupied.
 */
export function carWidthPx(dpt: number): number {
  return (dpt * STANDARD_WIDTH_MM) / r49Data.standard_gauge;
}

/**
 * A detection's four corners, wound around the perimeter: the long axis's
 * start and end offset by half the detection's own width to one side, then
 * the other.
 */
export function boxCorners(detection: Detection): Point[] {
  const ux = Math.cos(detection.angle);
  const uy = Math.sin(detection.angle);
  const hx = (ux * detection.length) / 2;
  const hy = (uy * detection.length) / 2;
  const nx = (-uy * detection.width) / 2;
  const ny = (ux * detection.width) / 2;
  const p0 = { x: detection.centre.x - hx, y: detection.centre.y - hy };
  const p1 = { x: detection.centre.x + hx, y: detection.centre.y + hy };
  return [
    { x: p0.x + nx, y: p0.y + ny },
    { x: p1.x + nx, y: p1.y + ny },
    { x: p1.x - nx, y: p1.y - ny },
    { x: p0.x - nx, y: p0.y - ny },
  ];
}

/** Area of a simple polygon, by the shoelace formula. Sign-free. */
function polygonArea(polygon: readonly Point[]): number {
  return Math.abs(twiceSignedArea(polygon)) / 2;
}

function twiceSignedArea(polygon: readonly Point[]): number {
  let twice = 0;
  for (let i = 0; i < polygon.length; i++) {
    const a = polygon[i];
    const b = polygon[(i + 1) % polygon.length];
    twice += a.x * b.y - b.x * a.y;
  }
  return twice;
}

/**
 * Area shared by two convex polygons, by Sutherland–Hodgman clipping. Both are
 * made counter-clockwise first, since a mismatched pair would clip to nothing.
 */
function convexIntersectionArea(a: readonly Point[], b: readonly Point[]): number {
  let output = counterClockwise(a);
  const clip = counterClockwise(b);
  for (let i = 0; i < clip.length && output.length > 0; i++) {
    const edgeStart = clip[i];
    const edgeEnd = clip[(i + 1) % clip.length];
    const input = output;
    output = [];
    for (let j = 0; j < input.length; j++) {
      const current = input[j];
      const previous = input[(j + input.length - 1) % input.length];
      const currentInside = side(edgeStart, edgeEnd, current) >= 0;
      const previousInside = side(edgeStart, edgeEnd, previous) >= 0;
      if (currentInside) {
        if (!previousInside) output.push(intersect(previous, current, edgeStart, edgeEnd));
        output.push(current);
      } else if (previousInside) {
        output.push(intersect(previous, current, edgeStart, edgeEnd));
      }
    }
  }
  return output.length < 3 ? 0 : polygonArea(output);
}

/** Intersection over union of two convex polygons. */
export function polygonIoU(a: readonly Point[], b: readonly Point[]): number {
  const intersection = convexIntersectionArea(a, b);
  if (intersection === 0) return 0;
  const union = polygonArea(a) + polygonArea(b) - intersection;
  return union <= 0 ? 0 : intersection / union;
}

/** Positive when `p` is left of the directed edge `a → b`. */
function side(a: Point, b: Point, p: Point): number {
  return (b.x - a.x) * (p.y - a.y) - (b.y - a.y) * (p.x - a.x);
}

function counterClockwise(polygon: readonly Point[]): Point[] {
  return twiceSignedArea(polygon) < 0 ? [...polygon].reverse() : [...polygon];
}

/** Where segment `p → q` crosses the line through `a → b`. */
function intersect(p: Point, q: Point, a: Point, b: Point): Point {
  const dx1 = q.x - p.x;
  const dy1 = q.y - p.y;
  const dx2 = b.x - a.x;
  const dy2 = b.y - a.y;
  const denominator = dx1 * dy2 - dy1 * dx2;
  // Parallel: floating-point noise on a near-tangent crossing. `p` keeps the
  // polygon closed instead of emitting NaN.
  if (denominator === 0) return { ...p };
  const t = ((a.x - p.x) * dy2 - (a.y - p.y) * dx2) / denominator;
  return { x: p.x + t * dx1, y: p.y + t * dy1 };
}

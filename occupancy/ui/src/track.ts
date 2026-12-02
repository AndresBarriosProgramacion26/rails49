import { headingAt, nearestOnTrack as nearestUncapped, pointAt, segment } from '@rails49/r49';
import type { Click, Point, Segment, Track, TrackNode } from '@rails49/r49';

export type { Track, TrackNode };

/**
 * Tracks as G1 curves (#284): what the editor draws and hits, kept out of the
 * components so jsdom can test it. The curve between two nodes is
 * `@rails49/r49`'s `segment` (FORMAT.md § Node).
 */

/** Spacing, in image pixels, of the points a curve is drawn through. */
export const SAMPLE_PX = 2;

/** The segments between consecutive nodes. */
export function segments(nodes: readonly TrackNode[]): Segment[] {
  return nodes.slice(1).map((node, i) => segment(nodes[i], node));
}

/** How many steps a segment is sampled in: one per {@link SAMPLE_PX} of its chord, and at least four. */
function samples(s: Segment): number {
  return Math.max(4, Math.ceil(Math.hypot(s.p1.x - s.p0.x, s.p1.y - s.p0.y) / SAMPLE_PX));
}

/** An SVG path through the nodes: one `C` command per segment. */
export function trackPath(nodes: readonly TrackNode[]): string {
  if (nodes.length === 0) return '';
  const curves = segments(nodes).map(
    s => `C ${s.c0.x} ${s.c0.y} ${s.c1.x} ${s.c1.y} ${s.p1.x} ${s.p1.y}`
  );
  return [`M ${nodes[0].x} ${nodes[0].y}`, ...curves].join(' ');
}

/**
 * Points along the line, `offset` image pixels to its right (looking along the
 * nodes; negative is left). Offset curves are not Béziers, so they are sampled.
 */
export function offsetPoints(nodes: readonly TrackNode[], offset: number): Point[] {
  const points: Point[] = [];
  for (const [i, s] of segments(nodes).entries()) {
    const n = samples(s);
    for (let k = i === 0 ? 0 : 1; k <= n; k++) {
      const t = k / n;
      const p = pointAt(s, t);
      const h = headingAt(s, t);
      points.push({ x: p.x - offset * Math.sin(h), y: p.y + offset * Math.cos(h) });
    }
  }
  return points;
}

/**
 * How far from a track, in track widths, a sensor, a car end or a ruler
 * mark still lands on it. Parallel tracks sit farther apart than this, so
 * the nearest track is the one under the pointer.
 */
export const SNAP_TRACK_WIDTHS = 1.5;

/** The point on `tracks` nearest `at` and no farther than `maxPx`, or null. */
export function nearestOnTrack(tracks: readonly Track[], at: Point, maxPx: number): Point | null {
  const on = nearestUncapped(tracks, at);
  return on && on.distance <= maxPx ? on.point : null;
}

/**
 * A place on a track: line `line`, at `along`, which runs from 0 at the first
 * node to `nodes.length − 1` at the last. Its whole part is the segment, and
 * its fraction the segment's `t`.
 */
export interface TrackPosition {
  readonly line: number;
  readonly along: number;
  readonly point: Point;
}

/**
 * The place on `tracks` nearest `at` and no farther than `maxPx`, or null.
 * Each segment is sampled every {@link SAMPLE_PX}, and the nearest sample
 * refined between its neighbours to where the distance stops falling.
 */
export function positionOnTrack(tracks: readonly Track[], at: Point, maxPx: number): TrackPosition | null {
  let best: { line: number; i: number; s: Segment; t: number; step: number } | null = null;
  let bestD = Infinity;
  for (const [line, track] of tracks.entries()) {
    for (const [i, s] of segments(track.nodes).entries()) {
      const n = samples(s);
      for (let k = 0; k <= n; k++) {
        const p = pointAt(s, k / n);
        const d = Math.hypot(p.x - at.x, p.y - at.y);
        if (d < bestD) {
          best = { line, i, s, t: k / n, step: 1 / n };
          bestD = d;
        }
      }
    }
  }
  if (!best) return null;
  // Bisect on the sign of the distance's slope, (P(t) − at) · P'(t).
  const { line, i, s } = best;
  let lo = Math.max(0, best.t - best.step);
  let hi = Math.min(1, best.t + best.step);
  for (let k = 0; k < 60; k++) {
    const mid = (lo + hi) / 2;
    const p = pointAt(s, mid);
    const v = velocity(s, mid);
    if ((p.x - at.x) * v.x + (p.y - at.y) * v.y < 0) lo = mid;
    else hi = mid;
  }
  const t = (lo + hi) / 2;
  const point = pointAt(s, t);
  return Math.hypot(point.x - at.x, point.y - at.y) <= maxPx ? { line, along: i + t, point } : null;
}

/**
 * The length of the line through `nodes` between positions `a` and `b`, in
 * image pixels, either way round: the arc length of the stored segments
 * between them, by Simpson's rule.
 */
export function lengthAlong(nodes: readonly TrackNode[], a: number, b: number): number {
  const lo = Math.min(a, b);
  const hi = Math.max(a, b);
  let length = 0;
  for (const [i, s] of segments(nodes).entries()) {
    const t0 = Math.min(Math.max(lo - i, 0), 1);
    const t1 = Math.min(Math.max(hi - i, 0), 1);
    if (t1 <= t0) continue;
    const h = (t1 - t0) / SIMPSON_STEPS;
    let sum = 0;
    for (let k = 0; k <= SIMPSON_STEPS; k++) {
      const weight = k === 0 || k === SIMPSON_STEPS ? 1 : k % 2 ? 4 : 2;
      const v = velocity(s, t0 + k * h);
      sum += weight * Math.hypot(v.x, v.y);
    }
    length += (sum * h) / 3;
  }
  return length;
}

/**
 * Points along the line through `nodes` from position `a` to position `b`,
 * either way round, sampled every {@link SAMPLE_PX} or so, both ends included.
 */
export function pointsAlong(nodes: readonly TrackNode[], a: number, b: number): Point[] {
  const lo = Math.min(a, b);
  const hi = Math.max(a, b);
  const parts = segments(nodes);
  const at = (u: number) => {
    const i = Math.min(Math.floor(u), parts.length - 1);
    return pointAt(parts[i], u - i);
  };
  const points = [at(lo)];
  for (const [i, s] of parts.entries()) {
    const n = samples(s);
    for (let k = 1; k <= n; k++) {
      const u = i + k / n;
      if (u > lo && u < hi) points.push(pointAt(s, k / n));
    }
  }
  points.push(at(hi));
  return a <= b ? points : points.reverse();
}

/**
 * The way along the line through `nodes` from position `a` to position `b`:
 * the points it runs through and its length in image pixels. A line whose
 * two ends lie within `closedPx` of each other is closed, and on it the way
 * runs the shorter way round, across the gap between its ends where that is
 * shorter. On any other line it is {@link pointsAlong} and {@link lengthAlong}.
 */
export function wayAlong(
  nodes: readonly TrackNode[],
  a: number,
  b: number,
  closedPx: number
): { points: Point[]; px: number } {
  const direct = { points: pointsAlong(nodes, a, b), px: lengthAlong(nodes, a, b) };
  const first = nodes[0];
  const end = nodes.length - 1;
  const gap = Math.hypot(nodes[end].x - first.x, nodes[end].y - first.y);
  if (gap > closedPx) return direct;
  const lo = Math.min(a, b);
  const hi = Math.max(a, b);
  const px = lengthAlong(nodes, hi, end) + gap + lengthAlong(nodes, 0, lo);
  if (px >= direct.px) return direct;
  const points = [...pointsAlong(nodes, hi, end), ...pointsAlong(nodes, 0, lo)];
  return { points: a <= b ? points.reverse() : points, px };
}

/** Steps of Simpson's rule over one segment's part: even, and far more than a smooth cubic needs. */
const SIMPSON_STEPS = 32;

/** The derivative of `s` at `t`. */
function velocity(s: Segment, t: number): Point {
  const u = 1 - t;
  return {
    x: 3 * (u * u * (s.c0.x - s.p0.x) + 2 * u * t * (s.c1.x - s.c0.x) + t * t * (s.p1.x - s.c1.x)),
    y: 3 * (u * u * (s.c0.y - s.p0.y) + 2 * u * t * (s.c1.y - s.c0.y) + t * t * (s.p1.y - s.c1.y)),
  };
}

/** A pointer on a line: track `line`. */
export interface TrackHit {
  readonly line: number;
}

/** The line nearest `at` and no farther than `radius`, or null. */
export function hitTrack(tracks: readonly Track[], at: Point, radius: number): TrackHit | null {
  const near = tracks.flatMap((track, line) =>
    segments(track.nodes).flatMap(s => {
      const n = samples(s);
      return Array.from({ length: n + 1 }, (_, k) => [{ line }, pointAt(s, k / n)] as const);
    })
  );
  return nearestWithin(near, at, radius);
}

/**
 * The gap of `track` whose part of the line is nearest `at`: the index of
 * the click it starts from. The track has two or more clicks.
 */
export function nearestGap(track: Track, at: Point): number {
  // Points along the line in order; a click's place is its nearest point's index.
  const samples = offsetPoints(track.nodes, 0);
  const place = (p: Point) => {
    let best = 0;
    samples.forEach((q, i) => {
      if (Math.hypot(q.x - p.x, q.y - p.y) < Math.hypot(samples[best].x - p.x, samples[best].y - p.y)) best = i;
    });
    return best;
  };
  const along = place(at);
  const clicks = track.clicks!;
  const passed = clicks.slice(1).filter(p => place(p) < along).length;
  return Math.min(passed, clicks.length - 2);
}

/** Whether click `i` of `clicks` ends a straight gap, and is drawn as a square. */
export function squareAt(clicks: readonly Click[], i: number): boolean {
  return !!(clicks[i].straight || clicks[i - 1]?.straight);
}

/** A pointer on a click: click `index` of track `line`. */
export interface ClickHit {
  readonly line: number;
  readonly index: number;
}

/** The click nearest `at` and no farther than `radius`, or null. */
export function hitClick(tracks: readonly Track[], at: Point, radius: number): ClickHit | null {
  const near = tracks.flatMap((track, line) => (track.clicks ?? []).map((p, index) => [{ line, index }, p] as const));
  return nearestWithin(near, at, radius);
}

/** The item whose point is nearest `at` and no farther than `radius`, or null; a tie goes to the later item. */
function nearestWithin<T>(items: readonly (readonly [T, Point])[], at: Point, radius: number): T | null {
  let best: T | null = null;
  let bestD = radius;
  for (const [item, p] of items) {
    const d = Math.hypot(p.x - at.x, p.y - at.y);
    if (d <= bestD) {
      best = item;
      bestD = d;
    }
  }
  return best;
}

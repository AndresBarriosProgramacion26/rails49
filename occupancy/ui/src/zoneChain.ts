import { inExclusionZone } from '@rails49/r49';
import type { ExclusionZone, Point } from '@rails49/r49';
import { grabRadius, pixel, NONE } from './chain.js';
import type { Chain, ChainContext, ChainTool, ChainView, ClickResult } from './chain.js';

/**
 * The zone tool (#1889): an exclusion zone drawn click by click. The first
 * two points are the chain's alone; the third writes the zone, and each
 * click after it adds a point, one layout entry each. Right-click or Escape
 * ends the chain, and the zone is closed as it stands.
 */

/** The fewest points a zone is written with. */
const MIN_POINTS = 3;

/** The layout's exclusion zones. */
export function zones(ctx: ChainContext): readonly ExclusionZone[] {
  return ctx.manifest().layout.exclusion_zones ?? [];
}

/** Writes `points` as zone `index`, or as a new zone when `index` is the number of zones. */
export function writeZone(ctx: ChainContext, index: number, points: readonly Point[]) {
  const all = [...zones(ctx)];
  all[index] = { points: points.map(p => ({ x: p.x, y: p.y })) };
  ctx.writeLayout({ zones: all });
}

/** `points` with point `index` at `to`. */
export function withPointAt(points: readonly Point[], index: number, to: Point): Point[] {
  return points.map((p, i) => (i === index ? { x: to.x, y: to.y } : p));
}

/** A point of a zone: the zone's index and the point's. */
export interface ZonePointHit {
  readonly zone: number;
  readonly index: number;
}

/** The zone point nearest `at` within the grab radius, or null. */
export function zonePointAt(all: readonly ExclusionZone[], at: Point, scale: number): ZonePointHit | null {
  let best: (ZonePointHit & { d: number }) | null = null;
  for (const [zone, { points }] of all.entries()) {
    for (const [index, p] of points.entries()) {
      const d = Math.hypot(p.x - at.x, p.y - at.y);
      if (d <= grabRadius(scale) && (!best || d < best.d)) best = { zone, index, d };
    }
  }
  return best && { zone: best.zone, index: best.index };
}

/**
 * The zone under `at`: the zone of a point within the grab radius, else the
 * last zone `at` is in. Null when there is none.
 */
export function zoneAt(all: readonly ExclusionZone[], at: Point, scale: number): number | null {
  const point = zonePointAt(all, at, scale);
  if (point) return point.zone;
  const index = all.findLastIndex(zone => inExclusionZone([zone], at));
  return index < 0 ? null : index;
}

/** The zone tool's click with no chain live: a zone starts there, even on a sensor. */
export const zoneTool: ChainTool = (ctx, at) => ({ kind: 'chain', chain: new ZoneChain(ctx, pixel(at)) });

/** An exclusion zone being drawn. */
export class ZoneChain implements Chain {
  readonly tool = 'zone';
  private readonly _ctx: ChainContext;
  /** The zone's index, or null before the third click writes it. */
  private _index: number | null = null;
  private _points: Point[];
  /** The points before each entry this chain wrote, oldest first. */
  private _before: Point[][] = [];

  constructor(ctx: ChainContext, start: Point) {
    this._ctx = ctx;
    this._points = [start];
  }

  view(): ChainView {
    return { tool: 'zone', end: this._points.at(-1)!, zone: this._index, points: this._points };
  }

  atStart(): boolean {
    return this._before.length === 0;
  }

  /**
   * Adds a point at `at`. From the third point on, writes the zone as one
   * entry. A click within the grab radius of the last point adds nothing.
   */
  async extend(at: Point, scale: number): Promise<ClickResult> {
    const p = pixel(at);
    const end = this._points.at(-1)!;
    if (Math.hypot(p.x - end.x, p.y - end.y) <= grabRadius(scale)) return NONE;
    const points = [...this._points, p];
    if (points.length < MIN_POINTS) {
      this._points = points;
      this._ctx.changed();
      return NONE;
    }
    const label = this._index === null ? 'place zone' : 'extend zone';
    const index = this._index ?? zones(this._ctx).length;
    this._before.push(this._points);
    this._points = points;
    this._index = index;
    await this._ctx.record(label, { kind: 'layout' }, () => writeZone(this._ctx, index, points));
    return NONE;
  }

  /**
   * Takes the stored zone when it differs from the chain's, as after an undo.
   * A zone an undo removed takes the chain back to its first two points.
   */
  settle(): boolean {
    if (this._index === null) return true;
    const stored = zones(this._ctx)[this._index];
    if (!stored) {
      this._index = null;
      this._points = this._before[0] ?? this._points.slice(0, MIN_POINTS - 1);
      this._before = [];
      return true;
    }
    if (samePoints(stored.points, this._points)) return true;
    const before = this._before.pop();
    if (!before || !samePoints(stored.points, before)) this._before = [];
    this._points = stored.points.map(p => ({ x: p.x, y: p.y }));
    return true;
  }
}

/** Whether two point lists hold the same points in the same order. */
function samePoints(a: readonly Point[], b: readonly Point[]): boolean {
  return a.length === b.length && a.every((p, i) => p.x === b[i].x && p.y === b[i].y);
}

/** What to do next with the zone tool: while a zone is drawn, or otherwise. */
export function zoneHint(drawing: boolean): string {
  return drawing
    ? 'Click each point of the zone. Right-click or Escape closes it.'
    : 'Click to start a zone. Drag a point of a zone to move it. Right-click a zone to delete it.';
}

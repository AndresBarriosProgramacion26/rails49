/**
 * What the drawing alone answers: the frame a fit and an export are drawn in,
 * the pose of a direction arrow and the place of the head's dot, which symbol
 * an address is worn by, and what a click on a point would ask for. Pure
 * reading of the document — no DOM, so it lives here and not in the component
 * (README.md).
 */

import type { Position } from "../symbols.generated.js";
import { motorised, pinsOf, type Drawing, type SymbolSpec } from "./drawing.js";
import { anchorOf, centreOf, type Point } from "./geometry.js";
import { blockOf, endOf, type EndRef } from "./panel.js";
import type { PointWanted } from "./trace.js";
import { widgetBounds } from "./widgets.js";

export interface Box {
  x: number;
  y: number;
  w: number;
  h: number;
}

/** Around the drawing: one square each side, half more top and bottom so a
 *  marker's note under a block end stays on the sheet. */
const MARGIN = 1;
const HEADROOM = 1.5;

/**
 * The whole drawing with a margin, as a box.
 *
 * It is what fit looks at and what an exported file is framed to, so it is the
 * one answer to "where is the drawing" and neither view has its own. `extra`
 * carries points that are on the sheet without being pins — the label a portal
 * pairing with nothing wears sits a whole square past the pin the margin is
 * measured from, and it is the very mark that wants looking at.
 */
export function fitBox(drawing: Drawing, extra: readonly Point[] = []): Box {
  const points = [
    ...Object.values(drawing.symbols).flatMap((spec: SymbolSpec) =>
      pinsOf(spec).map((pin) => anchorOf(spec, pin)),
    ),
    // A widget has no pins, so the corners of where it is stand in for them.
    ...Object.entries(drawing.widgets ?? {}).flatMap(([name, spec]) => {
      const { x, y, w, h } = widgetBounds(name, spec);
      return [
        { x, y },
        { x: x + w, y: y + h },
      ];
    }),
    ...extra,
  ];
  if (points.length === 0) return { x: -1, y: -1, w: 16, h: 11 };
  const xs = points.map((point) => point.x);
  const ys = points.map((point) => point.y);
  const [x, y] = [Math.min(...xs) - MARGIN, Math.min(...ys) - HEADROOM];
  return {
    x,
    y,
    w: Math.max(...xs) - x + MARGIN,
    h: Math.max(...ys) - y + HEADROOM,
  };
}

/** How far along the track from a block's centre the arrow sits. */
const AHEAD = 1.1;

export interface Pose {
  x: number;
  y: number;
  /** Degrees, as SVG `rotate` takes it. */
  angle: number;
}

/** Where a block's direction arrow goes and which way it points: on the
 *  track, ahead of the block's centre, at the end the train faces. */
export function arrowPose(spec: SymbolSpec, toward: string): Pose {
  const centre = centreOf(spec);
  const nose = anchorOf(spec, toward);
  const [dx, dy] = [nose.x - centre.x, nose.y - centre.y];
  const length = Math.hypot(dx, dy);
  const at = Math.min(AHEAD, length) / length;
  return {
    x: centre.x + dx * at,
    y: centre.y + dy * at,
    angle: (Math.atan2(dy, dx) * 180) / Math.PI,
  };
}

/** How far along the track from a block's centre the head's dot sits: past
 *  the arrow, so the two do not overlap on a block of the usual length. */
const HEAD_AT = 2.0;

/** Where the dot marking a train's head goes: on the track, `HEAD_AT` from
 *  the block's centre toward the end the head stands at, or at that end
 *  where the block is shorter. */
export function headPlace(spec: SymbolSpec, head: string): Point {
  const centre = centreOf(spec);
  const end = anchorOf(spec, head);
  const [dx, dy] = [end.x - centre.x, end.y - centre.y];
  const at = Math.min(HEAD_AT, Math.hypot(dx, dy)) / Math.hypot(dx, dy);
  return { x: centre.x + dx * at, y: centre.y + dy * at };
}

/** Where a block end sits on the sheet, or nothing where the drawing has no
 *  such symbol or pin. Request markers and the drag's rings both ask this, so
 *  an end ref is read apart in one place. */
export function anchorAt(drawing: Drawing, end: EndRef): Point | null {
  const spec = drawing.symbols[blockOf(end)];
  if (spec === undefined || !pinsOf(spec).includes(endOf(end))) return null;
  return anchorOf(spec, endOf(end));
}

/**
 * Where each point on the sheet lies, keyed by symbol, from the positions the
 * alignment command commanded by address (ui/PANEL.md, #98).
 *
 * A point is addressed rather than named
 * ([ADR-0022](../../../docs/adr/0022-a-symbol-carries-its-hardware-address.md)),
 * so the drawing is what turns an address back into a symbol to draw. Two
 * points may wear one address, and then they answer to one accessory output
 * and lie the same way.
 *
 * An address no symbol wears is left out. The railroad is wired by hand and
 * the drawing is edited by hand, so the two can disagree; that is one point
 * the panel cannot show rather than a panel that cannot draw.
 */
export function positionsBySymbol(
  drawing: Drawing,
  commanded: ReadonlyMap<string, Position>,
): Map<string, Position> {
  const found = new Map<string, Position>();
  for (const [name, spec] of Object.entries(drawing.symbols)) {
    const position =
      spec.addr === undefined ? undefined : commanded.get(spec.addr);
    if (position !== undefined) found.set(name, position);
  }
  return found;
}

/**
 * The reported points holding a train, keyed by symbol, each with what it
 * reports (`Panel.stuck`, ADR-0097). Every symbol wearing a marked address
 * is marked, the flag being the address's; an address no symbol wears is
 * left out, as `positionsBySymbol` leaves it.
 */
export function stuckBySymbol(
  drawing: Drawing,
  stuck: ReadonlyMap<string, Position | null>,
): Map<string, Position | null> {
  const found = new Map<string, Position | null>();
  for (const [name, spec] of Object.entries(drawing.symbols)) {
    if (spec.addr !== undefined && stuck.has(spec.addr)) {
      found.set(name, stuck.get(spec.addr)!);
    }
  }
  return found;
}

/**
 * What a click on each point would ask for, keyed by symbol: its address and
 * the other position from the one it lies in, `thrown` where nothing has
 * commanded it
 * ([ADR-0068](../../../docs/adr/0068-a-person-throws-a-point-and-the-dispatcher-drops-it-on-a-lit-road.md)).
 *
 * A point is left out where the dispatcher would drop the request: on a lit
 * road, or wearing an address a lit point also wears, the two answering to
 * one accessory output (ADR-0031). So is a point with no address, which
 * nothing could throw. The dispatcher still judges what is sent — the
 * picture here can be a moment old — and this is only what the panel
 * offers, so the drop is visible before the click.
 */
export function pointsOffered(
  drawing: Drawing,
  lit: ReadonlyMap<string, unknown>,
  commanded: ReadonlyMap<string, Position>,
): Map<string, PointWanted> {
  const points = Object.entries(drawing.symbols).filter(
    ([, spec]) => motorised(spec.kind) && spec.addr !== undefined,
  );
  const held = new Set(
    points.filter(([name]) => lit.has(name)).map(([, spec]) => spec.addr),
  );
  const offered = new Map<string, PointWanted>();
  for (const [name, { addr }] of points) {
    if (addr === undefined || held.has(addr)) continue;
    const position = commanded.get(addr) === "thrown" ? "closed" : "thrown";
    offered.set(name, { addr, position });
  }
  return offered;
}

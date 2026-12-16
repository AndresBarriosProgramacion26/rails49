/**
 * The run view's picture as one value (ui/PANEL.md, #1779): what `tc-panel`
 * paints over the drawing and lists in its pane, built from the panel model,
 * the drawing and what the session holds. The session builds it on each read
 * (`Session.run`), and the run view draws it.
 *
 * No DOM, as nothing under `model/` has.
 */

import type { Drawing } from "./drawing.js";
import type { TrainColour } from "../colour.generated.js";
import {
  colours,
  locomotives,
  roster,
  takenOff,
  type Overlay,
  type Panel,
  type RosterRow,
} from "./panel.js";
import type { RequestRow } from "./requests.js";
import { pointsOffered, positionsBySymbol, stuckBySymbol } from "./scene.js";
import type { TrainDoc } from "./store.js";
import { starts, type Timetable } from "./timetable.js";

/** The run view's whole picture. */
export interface RunView {
  /** What the run has painted over the drawing, for the canvas to draw
   *  (#168), `null` with no panel model, no drawing, or the railroad not
   *  built. */
  overlay: Overlay | null;
  /** Whether the railroad the session is joined to reads `built: false`:
   *  nothing runs on its drawing, which is drawn grey with nothing on it
   *  (ADR-0085, decision 4). */
  unbuilt: boolean;
  /** Whether a session is joined to a railroad that was built: the lists
   *  and the controls in the pane take a gesture, and a roster row may be
   *  picked up. Where it is not, the request list, the timetable and the
   *  lines taken off below are empty. The roster still lists the trains on
   *  a railroad not built, and none with no session joined. */
  live: boolean;
  /** The request list, in the order the dispatcher serves them. */
  requests: RequestRow[];
  /** The loaded timetable as the scheduler says it, `null` for none. */
  timetable: Timetable | null;
  /** One line per train the last rebuild took off, and why (#709). */
  takenOff: string[];
  /** The roster pane's rows: every train the railroad owns, marked with
   *  where the run has it (`roster` in `model/panel.ts`). None with no
   *  session joined. */
  roster: RosterRow[];
  /** train → its colour, for each train the railroad owns, for the dots in
   *  the pane. */
  colours: ReadonlyMap<string, TrainColour>;
  /** Whether the roster draws its Start column (`Panel.startColumn`). */
  startColumn: boolean;
  /** The names of the railroad's blocks, which an entry's open row offers. */
  blocks: readonly string[];
  /** Whether a request may be marked arrived by hand: the railroad runs
   *  without sensors (#1322). */
  arrivable: boolean;
}

/** What the picture is built from: the session's panel model and drawing,
 *  whether it is joined and the railroad built, the trains the railroad owns
 *  (none with no session joined), and the widget rows. */
export interface RunSources {
  panel: Panel | null;
  drawing: Drawing | null;
  joined: boolean;
  built: boolean;
  stock: Record<string, TrainDoc>;
  widgets: ReadonlyMap<string, string>;
}

/** The run view's picture with no session: nothing to draw. */
export const NO_RUN: RunView = runView({
  panel: null,
  drawing: null,
  joined: false,
  built: true,
  stock: {},
  widgets: new Map(),
});

/** The run view's picture, worked out afresh from `sources`. */
export function runView(sources: RunSources): RunView {
  const { panel, joined, built, stock } = sources;
  const live = joined && built;
  const standing = joined ? (panel?.placed() ?? []) : [];
  return {
    overlay: overlayOf(sources),
    unbuilt: !built,
    live,
    requests: live ? (panel?.requestList() ?? []) : [],
    timetable: live ? (panel?.timetable ?? null) : null,
    takenOff: live ? takenOff(panel?.unfit() ?? []) : [],
    roster: roster(
      stock,
      standing,
      joined ? panel?.refused() : undefined,
      starts(panel?.timetable ?? null, standing),
      panel?.taken(),
    ),
    colours: colours(stock),
    startColumn: panel?.startColumn ?? false,
    blocks: panel?.blockNames ?? [],
    arrivable: panel?.withoutSensors ?? false,
  };
}

/**
 * Every entry is the panel model's own answer, each the last frame's. Point
 * positions, and the throws a click on a point would ask for, are what the
 * model cannot answer alone: they are commanded by address, and the drawing
 * is what turns an address back into a symbol (ADR-0022, ADR-0068,
 * ui/PANEL.md).
 */
function overlayOf({ panel, drawing, built, stock, widgets }: RunSources): Overlay | null {
  if (panel === null || drawing === null || !built) return null;
  const lit = panel.lit();
  const commanded = panel.positionsByAddress();
  const blocks = panel.blocks();
  return {
    blocks,
    lit,
    aspects: panel.aspects(),
    detected: panel.detected(),
    positions: positionsBySymbol(drawing, commanded),
    stuck: stuckBySymbol(drawing, panel.stuck()),
    offered: pointsOffered(drawing, lit.legs, commanded),
    markers: panel.markers(),
    widgets,
    locomotives: locomotives(stock, blocks),
    colours: colours(stock),
  };
}

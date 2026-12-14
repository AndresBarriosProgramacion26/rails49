/**
 * The panel model: bus payloads in, render state out (ui/PANEL.md, #70).
 *
 * No DOM anywhere. The component paints what this class answers — block
 * states, direction arrows, signal aspects, request markers, the lit route —
 * and a trace replay or the broker's own feed the same `apply`, which is what
 * lets the live panel consume this model unchanged.
 *
 * The train on a block comes from the dispatcher: a sensor names no train,
 * and `occupied` on `tc49/dispatch/state/allocation` does.
 * Nothing here computes topology — which legs a transit's way takes comes
 * from the store's `/review`, handed in at construction, and which wires it
 * runs over from the rule `inspect.wiresOn` transcribes from the store.
 *
 * It holds **no scheduler state**
 * ([ADR-0036](../../../docs/adr/0036-the-scheduler-is-an-app-the-panel-is-a-view.md)):
 * facing arrives on `tc49/schedule/state/facing` and ids arrive on
 * `request_submitted`, both written by an app that is always running, so
 * there is no cold start to seed and nothing two tabs can disagree about.
 */

import type { TrainColour } from "../colour.generated.js";
import type { PlacementRefusal, Reason } from "../rejection.generated.js";
import type { Aspect, Reading } from "../render/artwork.js";
import type { Position } from "../symbols.generated.js";
import { curveCleared, curveTop } from "./curve.js";
import {
  listedMakes,
  setupCleared,
  setupRow,
  type ListedMake,
  type SetupRow,
} from "./decoder-setup.js";
import type { Wire } from "./drawing.js";
import { WHOLE, wiresOn } from "./inspect.js";
import { requestRows, type Refused, type RequestRow } from "./requests.js";
import type { Explained, Layout, TrainDoc } from "./store.js";
import { startShown, timetableOf, type Start, type Timetable } from "./timetable.js";
import {
  Ordering,
  sensorReport,
  type DrivingMode,
  type Gesture,
  type PointWanted,
  type Power,
  type Submission,
  type TraceEvent,
} from "./trace.js";

/** A block end, written `<block>.<end>` as the bus writes it. */
export type EndRef = string;

/** A train's facing, written `<block>.A-to-B` or `<block>.B-to-A` as the
 *  scheduler publishes it: the run the train would make across its block,
 *  which says which way it points without a convention to look up (#241). */
export type FacingRef = string;

/**
 * How strong a claim the dispatcher has on a resource a route runs over:
 * `occupied` on the transit a train is crossing, which nothing detects and
 * the dispatcher holds as occupied from the grant until the move ends;
 * `locked` where it holds the lock and the train may move; `committed` where
 * the route is chosen and the claim has not been made yet. The same words a
 * block view uses, so blocks, transits and wires are drawn by one rule
 * (ui/PANEL.md).
 *
 * Named for the pair and not for one of them: ui/PANEL.md builds a request out
 * of three layers and defines the third as the locked one specifically, so a
 * union spanning the last two must not wear that layer's name.
 */
export type Claim = "occupied" | "locked" | "committed";

/** Strongest first: where two claims land on one leg or wire, the one
 *  earlier here is drawn. */
export const CLAIMS: readonly Claim[] = ["occupied", "locked", "committed"];

/** How strong a claim is: `0` for a way lit with none, as the editor lights
 *  one, and more for a claim earlier in `CLAIMS`. A stronger claim is drawn
 *  over a weaker one. */
export function strength(claim: Claim | undefined): number {
  return claim === undefined ? 0 : CLAIMS.length - CLAIMS.indexOf(claim);
}

/** One block a train has ahead of it on the route it is committed to, and
 *  how strong a claim the dispatcher has on it. The two words a route is lit
 *  in, in a list rather than on a picture: what a person driving by hand
 *  reads off the road in front of them (ui/THROTTLE.md). */
export interface Ahead {
  block: string;
  claim: Claim;
}

/** One train's row on `tc49/layout/state/speeds` (#1565): the speed
 *  `layout` last wrote for it in scale km/h, signed positive the way it
 *  faces, its maximum speed and its throttle maximum, the speed a throttle
 *  may run it at (#1852), in scale km/h, the acceleration and
 *  deceleration in force in scale km/h per second, and the full-power speed
 *  in force in scale km/h (#1576), and its speed limit in scale km/h
 *  (GLOSSARY.md, **Speed limit**, #1660). */
export interface Speeds {
  speed: number;
  maximum: number;
  throttle_maximum: number;
  acceleration: number;
  deceleration: number;
  full_power_speed: number;
  limit: number;
}

/** A claim on a leg or a wire and the train holding it: the lock holder for
 *  a locked one, the train whose `occupied` list it is on for an occupied
 *  one, and the request's train for a committed one. */
export interface Held {
  claim: Claim;
  train: string;
}

/** What the routes light: the legs of each symbol their transits cross and
 *  the wires those transits are drawn over, each with its claim and the
 *  train holding it. One answer, because a route reads as one run and the
 *  component paints it as one. */
export interface LitRoute {
  /** symbol → leg → its claim, `WHOLE` for a symbol with no legs of its
   *  own. */
  legs: Map<string, Map<string, Held>>;
  /** wire, as `wireKey` names it → its claim. */
  wires: Map<string, Held>;
}

export type { Aspect, Reading };

/** How long a reported point's report may differ from what was asked before
 *  the Run view marks it, in milliseconds: longer than a point takes to
 *  throw, so a point on its way is not called stuck (ADR-0097, decision 8). */
export const STUCK_MS = 2000;


/**
 * A train on the layout, and where it is standing: the block, or `null` while
 * it is crossing and standing in none (GLOSSARY.md, **Placed**).
 *
 * Presence in the run's picture is the whole of being placed, absence being
 * off the layout rather than a sentinel
 * ([ADR-0039](../../../docs/adr/0039-a-train-may-be-off-the-layout.md)).
 */
export interface Placed {
  train: string;
  block: string | null;
}

/**
 * One row of the roster pane: a train the railroad owns, how long it is, what
 * it is drawn as, and where the run has it.
 *
 * `placed` is the whole of being on the layout, `block` saying where within
 * it — `null` for a train holding a transit and standing in no block. A train
 * that is not placed is **off the layout**, which is an ordinary state and
 * not a fault ([ADR-0039](../../../docs/adr/0039-a-train-may-be-off-the-layout.md)).
 */
export interface RosterRow extends Placed {
  /** Its length, `null` where nothing the page has read names one — a train
   *  the picture has and the railroad's roster does not. */
  length: number | null;
  /** The model of its first locomotive, whose photo the row shows, as the
   *  throttle's picker does (#1012); `null` where the train has none or
   *  nothing the page has read names it. */
  locomotive: string | null;
  placed: boolean;
  /** Why the dispatcher last refused to place it, in words, said in place of
   *  where it is until it is placed, removed or picked up again (#1011). */
  refused?: string;
  /** Where the loaded timetable starts it and whether it is there (`starts`
   *  in `model/timetable.ts`, #1392). A train with no start block has
   *  none, and no train has one unless the timetable's phase is `starting`
   *  or `stopped`. */
  start?: Start;
  /** Set where a throttle holds it, as `state/taken` last said (#1442). */
  taken?: true;
}

/**
 * The roster pane's rows: every train the railroad owns, and every train the
 * run has, ordered by name.
 *
 * Two sources because they are two things — the store says which trains the
 * railroad owns, how long each is and the model of its first locomotive
 * (`/rosters/<railroad>/trains`, #866), the bus says where they are
 * (ADR-0010) — and one list, because a person looking at the pane is looking
 * for a train and does not care which half named it. A train the picture has
 * and the roster does not still gets a row: it is on the layout, and a pane
 * that hid it would hide the thing the operator can see.
 */
export function roster(
  stock: Record<string, Pick<TrainDoc, "length" | "locomotive">>,
  placed: readonly Placed[],
  refused: ReadonlyMap<string, string> = new Map(),
  starts: ReadonlyMap<string, Start> = new Map(),
  taken: ReadonlyMap<string, string> = new Map(),
): RosterRow[] {
  const where = new Map(placed.map((train) => [train.train, train.block]));
  const names = new Set([...Object.keys(stock), ...where.keys()]);
  return [...names].sort().map((train) => {
    const said = refused.get(train);
    const start = starts.get(train);
    return {
      train,
      length: stock[train]?.length ?? null,
      locomotive: stock[train]?.locomotive ?? null,
      block: where.get(train) ?? null,
      placed: where.has(train),
      ...(said === undefined ? {} : { refused: said }),
      ...(start === undefined ? {} : { start }),
      ...(taken.has(train) ? { taken: true as const } : {}),
    };
  });
}

export interface BlockView {
  state: "free" | "occupied" | "locked" | "committed";
  /** The train standing, holding or heading here, where one is. */
  train?: string;
  /** The train whose name this block carries, whatever its colour: a block on
   *  the train's `occupied` list, or the block `trains` gives where none on
   *  the list is one (#897, #1172). One train can name two blocks while it
   *  passes from one to the next, and a press on either takes hold of it. */
  named?: string;
  /** Set where the train named here is crossing a transit: no block is its
   *  own to be moved from, so a drop on one means nothing (ADR-0069). */
  crossing?: true;
  /** The end the occupying train faces, as the scheduler says. */
  toward?: string;
  /** The end the occupying train's head stands at: `toward` where its
   *  leading end is `head`, the block's other end where it is `rear`
   *  (GLOSSARY.md, **Leading end**). Set where `toward` is. */
  head?: string;
  /** What the detectors say about this block where the dispatcher has said
   *  that contradicts its own placement (#153): `occupied` with nothing
   *  claiming it. Absent otherwise, which covers both agreement and a block
   *  nothing has reported on. */
  dispute?: "occupied";
  /** Set where `state/unknown_sensors` lists either of this block's sensors,
   *  stopped or never heard alike (#1153). */
  unknownSensor?: true;
  /** Set where the train named here is on `state/overdue`: `layout` stopped
   *  it for not arriving within its allowance (#1192). */
  overdue?: true;
  /** Set where a throttle holds the train named here, as `state/taken` last
   *  said (#1442). */
  taken?: true;
}

/** One sensor `state/unknown_sensors` lists (BUS.md). */
interface UnknownSensor {
  sensor: string;
  /** Free text for a person, and what the band groups by. */
  reason: string;
  /** Whether it has reported a level since `layout` started: one that has
   *  stopped, against one never heard. */
  reported: boolean;
}

/** More sensors than this under one reason, or more disputed blocks, are
 *  counted rather than named. */
const NAMED_SENSORS = 4;

/** What `state/unknown_sensors` lists, or `null` for a row that cannot be read.
 *  All of it or none, as the dispatcher reads it (`lib/payload.py`): a list read
 *  in part would take a fault off the band while the sensor is still silent. */
function readUnknownSensors(sensors: unknown): UnknownSensor[] | null {
  if (!Array.isArray(sensors)) return null;
  const read: UnknownSensor[] = [];
  for (const entry of sensors as unknown[]) {
    const { sensor, reason, reported } = (entry ?? {}) as Partial<
      Record<keyof UnknownSensor, unknown>
    >;
    if (
      typeof sensor !== "string" ||
      !/^.+\.[AB]$/.test(sensor) ||
      typeof reason !== "string" ||
      typeof reported !== "boolean"
    ) {
      return null;
    }
    read.push({ sensor, reason, reported });
  }
  return read;
}

/** One train `state/overdue` lists (BUS.md). */
interface Overdue {
  train: string;
  /** The block it was driven into. */
  into: string;
  /** Free text for a person, as the band says it. */
  reason: string;
}

/** What `state/overdue` lists, or `null` for a row that cannot be read. All
 *  of it or none, as `readUnknownSensors` reads its row: a list read in part
 *  would take a train off the band while it still stands stopped. */
function readOverdue(trains: unknown): Overdue[] | null {
  if (!Array.isArray(trains)) return null;
  const read: Overdue[] = [];
  for (const entry of trains as unknown[]) {
    if (typeof entry !== "object" || entry === null || Array.isArray(entry)) return null;
    const { train, into, reason } = entry as Partial<Record<keyof Overdue, unknown>>;
    if (
      typeof train !== "string" ||
      train === "" ||
      typeof into !== "string" ||
      typeof reason !== "string"
    ) {
      return null;
    }
    read.push({ train, into, reason });
  }
  return read;
}

/**
 * What a run paints over the drawing: everything the canvas draws in run mode
 * and nothing it works out for itself (ui/PANEL.md, #168).
 *
 * One object because the canvas takes it in one go and because the parts move
 * together — every one of them is the next frame's answer. Point positions,
 * and the throws offered on points, are the entries that are not this model's
 * own: they arrive by address and the drawing is what turns an address back
 * into a symbol (`scene.positionsBySymbol`, `scene.pointsOffered`, ADR-0022).
 */
export interface Overlay {
  blocks: Map<string, BlockView>;
  lit: LitRoute;
  aspects: ReadonlyMap<EndRef, Aspect>;
  /** What each block end's detector reads, by the end (#898). An end no
   *  row has named is absent, and drawn as `unknown`. */
  detected: ReadonlyMap<EndRef, Reading>;
  positions: ReadonlyMap<string, Position>;
  /** symbol → what a reported point that holds a train reports, `null` for
   *  none yet (`Panel.stuck`, ADR-0097). By symbol for the reason positions
   *  are. */
  stuck: ReadonlyMap<string, Position | null>;
  /** symbol → what a click on that point asks for, the points the panel
   *  offers a throw on (`scene.pointsOffered`, ADR-0068). Like positions, the
   *  drawing's answer as much as this model's. */
  offered: ReadonlyMap<string, PointWanted>;
  markers: Marker[];
  /** The widget rows by their whole topic, as the session holds them
   *  (ADR-0087, #929): the session's and not this model's, a widget's topic
   *  naming no railroad. */
  widgets: ReadonlyMap<string, string>;
  /** train → the model of its first locomotive, for each train a block names
   *  that has one: the photo the block shows in place of the name (#1018).
   *  The roster's and not this model's, read as `RosterRow.locomotive` is
   *  (`locomotives`). */
  locomotives: ReadonlyMap<string, string>;
  /** train → its colour, for each train the roster has (`colours`). A train
   *  it does not have, such as the holder of a lock left behind, is absent,
   *  and drawn in `--hint`. */
  colours: ReadonlyMap<string, TrainColour>;
}

/** train → its colour, for each train in the roster the photos are read
 *  from (`locomotives`), so a route and its train's row agree. */
export function colours(
  stock: Record<string, Pick<TrainDoc, "colour">>,
): Map<string, TrainColour> {
  return new Map(Object.entries(stock).map(([train, { colour }]) => [train, colour]));
}

/**
 * train → the model of its first locomotive, for each train a block names
 * that has one (#1018). Read off the roster the roster pane reads its photos
 * from (`roster`), so a block and the pane's row show one picture.
 */
export function locomotives(
  stock: Record<string, Pick<TrainDoc, "locomotive">>,
  blocks: ReadonlyMap<string, BlockView>,
): Map<string, string> {
  return new Map(
    [...blocks.values()].flatMap(({ named }) => {
      const model = named === undefined ? null : (stock[named]?.locomotive ?? null);
      return model === null ? [] : [[named!, model] as const];
    }),
  );
}

/** One endpoint of a request still worth marking: a pending or rejected
 *  request renders as endpoints only, never as a predicted path. */
export interface Marker {
  id: string;
  train: string;
  at: EndRef;
  role: "depart" | "arrival" | "pruned" | "rejected";
  /** The reason in words, on a rejection's departure and on pruned ends. */
  note?: string;
}

interface Request {
  id: string;
  train: string;
  /** `null` on a request chained `after` an earlier one, whose start is
   *  where that one ends. */
  depart: EndRef | null;
  after?: string;
  dest: EndRef[];
  pruned: { end: EndRef; reason: string }[];
  phase: "requested" | "admitted" | "committed" | "rejected";
  reason?: string;
  route?: string[];
  /** Why the dispatcher last refused it a launch or a move, as the picture
   *  carries it until it is granted one (#1117). */
  refused?: Refused;
  /** The block the outstanding move enters, while the picture says a cancel
   *  is held for that move (#1117). */
  cancelling?: string;
}

/** A rejection reason spelled out, as the spec words them (#67). The last
 *  three answer a payload the dispatcher could not read as a request at all
 *  (ADR-0034); an honest drag cannot produce one, so what they are here for
 *  is a stale page, a race or a buggy client — which is exactly the reader
 *  who needs to be told plainly. */
const REJECTED: Record<Reason, string> = {
  no_fit: "the train doesn't fit",
  no_entry: "no arrival end is enterable",
  unreachable: "no path exists",
  wrong_origin: "the train is elsewhere",
  crossing: "the train is between two blocks: place it first",
  no_origin: "the train is off the layout",
  unknown_train: "the session has no such train",
  unknown_block: "the layout has no such block",
  malformed: "the request could not be read",
};

/** A pruned arrival end's reason, short enough to sit at the end it marks.
 *  Only the reasons that drop one arrival end and leave the others standing:
 *  a whole-request rejection has no end of its own to sit at. */
const PRUNED: Partial<Record<Reason, string>> = {
  no_fit: "doesn't fit",
  no_entry: "not enterable",
  unreachable: "unreachable",
};

/** A reason in the words a table gives it, or the raw token where the
 *  dispatcher answering is newer than the page reading it. Neither table is
 *  indexed directly: what arrives on the bus is a string, and only the
 *  generated set says which strings are reasons. */
/** Whether a payload value is a map of names: an object, and not a list. */
function mapping(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function spell(table: Partial<Record<Reason, string>>, reason: string): string {
  const wordings: Record<string, string | undefined> = table;
  return wordings[reason] ?? reason;
}

/** `refused` on a request in the picture, or nothing where it is absent or
 *  cannot be read: a note is for a person, and one that cannot be read says
 *  nothing rather than something wrong. */
function readRefused(value: unknown): { refused: Refused } | null {
  if (!mapping(value)) return null;
  const { reason, obstacles } = value;
  if (typeof reason !== "string" || !Array.isArray(obstacles)) return null;
  const read = obstacles.filter(
    (obstacle): obstacle is { resource: string; holder: string } =>
      mapping(obstacle) &&
      typeof obstacle.resource === "string" &&
      typeof obstacle.holder === "string",
  );
  return { refused: { reason, obstacles: read.map(({ resource, holder }) => ({ resource, holder })) } };
}

/** A refused placement in words, by its reason, as the roster pane says it
 *  under the train's row (#1011). Keyed by the generated set, so a reason
 *  minted in Python and left unworded here is a compile error. `block` is the
 *  block the gesture named, `null` for a removal, which only `unknown_train`
 *  answers. */
const REFUSED: Record<PlacementRefusal, (block: string | null) => string> = {
  unknown_train: () => "not on the roster",
  unknown_block: (block) => `${block} is not on the drawing`,
  not_free: (block) => `${block} is not free`,
};

/** A refusal's reason and block in words, or the raw token where the
 *  dispatcher answering is newer than the page reading it. */
export function refusal(reason: string, block: string | null): string {
  const wordings: Record<string, ((block: string | null) => string) | undefined> = REFUSED;
  return wordings[reason]?.(block) ?? reason;
}

/** A train the last rebuild under the same name took off the layout: the
 *  block it stood in and why it no longer stands there, `gone` from the
 *  drawing (#709). */
export interface Unfit {
  train: string;
  block: string;
  why: string;
}

/**
 * One line per train a rebuild took off, saying why, for the run view to show
 * while the list stands. A `why` this page does not know is said as it came,
 * the dispatcher answering being newer than the page reading it.
 */
export function takenOff(unfit: Unfit[]): string[] {
  return unfit.map(({ train, block, why }) => {
    const said = why === "gone" ? "is gone" : why;
    return `${train}: block ${block} ${said}`;
  });
}

/** The two halves of an end ref, `<block>.<end>`. */
export function blockOf(end: EndRef): string {
  return end.slice(0, end.lastIndexOf("."));
}

export function endOf(end: EndRef): string {
  return end.slice(end.lastIndexOf(".") + 1);
}

export class Panel {
  /** resource → holding train: blocks and transits alike, the lock ledger. */
  private locks = new Map<string, string>();
  /** block end → the aspect its signal shows, last as the dispatcher said. */
  private shown = new Map<EndRef, Aspect>();
  /** block end → what its detector last read, off the `sensor` event
   *  (#898). Kept for a person debugging the layout: a block's colour does
   *  not come from it (#1172). */
  private readings = new Map<EndRef, Reading>();
  /** address → the position its `wanted/point` row last said: what was
   *  asked, and where a point lies unless its address is reported. */
  private lyingByAddress = new Map<string, Position>();
  /** address → the position its `device/point` row last said: where the
   *  point lies, for an address the layout lists as reported (ADR-0097).
   *  Kept for every address, so one the layout lists after a rebuild under
   *  the same name has its retained row (#1235). */
  private reports = new Map<string, Position>();
  /** reported address → since when, on `now`, its report has differed from
   *  its `wanted/point` row. No report differs from any row: a point that
   *  never reports holds a train as surely as one reporting the other way. */
  private differing = new Map<string, number>();
  /** block → the train standing in it. */
  private standing = new Map<string, string>();
  /** train → the transit it is crossing, as the picture says. A train in it
   *  is between two blocks and stands in none: `trains` goes on naming the
   *  block the sensors last confirmed it in, and this is the whole of what
   *  says it has left (#154). */
  private crossing = new Map<string, string>();
  /** train → the blocks and transits it occupies, tail to head, as the
   *  picture's `occupied` says (#1172). A lock on no train's list is held
   *  ahead. */
  private occupied = new Map<string, string[]>();
  /** train → the block it last stood in: `trains` in the picture. Every train
   *  the run has placed is here, crossing or not, and a train it has taken off
   *  is not. */
  private stood = new Map<string, string>();
  /** train → the block it faces out of, the end its facing runs to and the
   *  end its head stands at, as the scheduler last said. Read, never
   *  derived: facing is scheduler state (ADR-0019), and the topic carries it
   *  whole. */
  private heading = new Map<string, { block: string; toward: string; head: string }>();
  /** The loaded timetable, as the scheduler last said on `state/timetable`,
   *  `null` where it said none is loaded or has said nothing. Read, never
   *  derived, as facing is. */
  private timetableRow: Timetable | null = null;
  /** The trains and the blocks the detectors dispute, as the dispatcher last
   *  said (#153). Read and never derived: which blocks the layout has
   *  reported on at all is knowledge only the dispatcher holds, and a panel
   *  working it out would call every unreported block clear. */
  private disputed = new Set<string>();
  /** The trains the last rebuild under the same name took off the layout,
   *  as the dispatcher last said (#709). Read and never derived: which
   *  trains the last build had standing is the dispatcher's alone. */
  private unfitRows: Unfit[] = [];
  /** The lock table's rules the dispatcher last said it found broken, each
   *  a line of its own (ADR-0076, #1118). Read and never derived. */
  private brokenRules: string[] = [];
  /** The sensors `layout` last said are not reporting, whole from the row
   *  (#1153). Read and never derived: the silence is `layout`'s to time. */
  private unknownRows: UnknownSensor[] = [];
  /** The trains `layout` last said it stopped for not arriving, whole from
   *  the row (#1192). Read and never derived: the allowance is `layout`'s to
   *  time. */
  private overdueRows: Overdue[] = [];
  /** What `state/moving` last said about any train crossing
   *  (ADR-0078), `null` where it said nothing — before the
   *  dispatcher has spoken, and for a row whose `moving` is not a boolean.
   *  The three are kept apart rather than collapsed here, because what a
   *  silence means is the reader's to decide (#408). */
  private movingWord: boolean | null = null;
  /** The railroad's driving mode, as `layout` last said on `state/driving`,
   *  `null` before it has said anything
   *  ([ADR-0079](../../../docs/adr/0079-the-railroad-has-one-driving-mode-and-a-train-one-throttle.md)). */
  private drivingWord: DrivingMode | null = null;
  /** Whether the layout says a train may move at all, `null` before it has
   *  said anything (ADR-0041). The layout states it from its constructor, so
   *  a session that has joined has been told; silence is a page that has not
   *  joined one, and not a claim that the rails are dead. */
  private powerWord: Power | null = null;
  /** What the hardware says is wrong with the supply, in its own words,
   *  `null` where it says nothing (BUS.md, device vocabulary). Read off
   *  `device/track`, a device row a view reads: `power` there
   *  is folded into `state/power` above and `powerWord` is what the picture
   *  draws, and the free-text `reason` beside it is the only place a tripped
   *  district or a participant that cannot reach the supply can be said — a
   *  district reaches no topic of its own, so that frame reads like a
   *  railroad with nothing wrong with it unless this is read
   *  ([ADR-0050](../../../docs/adr/0050-broken-hardware-is-reported-never-worked-around.md),
   *  [#602](https://github.com/rails49/control/issues/602)). */
  private faultWord: string | null = null;
  /** train → the id of the throttle holding it, as `layout` last said on
   *  `state/taken`. A train the map does not name, no throttle holds
   *  ([ADR-0079](../../../docs/adr/0079-the-railroad-has-one-driving-mode-and-a-train-one-throttle.md)). */
  private holders = new Map<string, string>();
  /** train → function name → whether it is on, as `layout` last said on
   *  `state/functions` ([#849](https://github.com/rails49/control/issues/849)).
   *  A name the map does not give for a train is off. */
  private switched = new Map<string, ReadonlyMap<string, boolean>>();
  /** train → its speed now, maximum speed and rates, as `layout` last said
   *  on `state/speeds` (#1565). A train the map does not name has no row. */
  private running = new Map<string, Speeds>();
  /** address → its locomotive's top speed in mm/s, as `curves` last said on
   *  `tc49/curves/state/curve/<addr>` (#1469, #1480). */
  private curveTops = new Map<string, number>();
  /** address → the highest speed in mm/s its curve row last said was
   *  measured, where it said (#1534, #1537). */
  private curveMeasured = new Map<string, number>();
  /** address → how many measurements its curve row last said it was fitted
   *  from, where it said (#1481). */
  private curveCounts = new Map<string, number>();
  /** address → the top speed in mm/s its curve row last said was estimated
   *  from the passes since the top-speed CV was last written, where it said
   *  (rails49/.github#116). */
  private curveEstimated = new Map<string, number>();
  /** address → how the last action on its decoder stands, as `curves` last
   *  said on `tc49/curves/state/setup/<addr>` (rails49/.github#116). An
   *  address the map does not give has had no action since the last build. */
  private setupRows = new Map<string, SetupRow>();
  /** The decoder makes as `curves` last listed them on
   *  `tc49/curves/state/makes`, `null` before the row is heard
   *  (rails49/.github#116). */
  private listedMakes: readonly ListedMake[] | null = null;
  private requests = new Map<string, Request>();
  /** train → its last refused placement in words, as `placement_refused`
   *  said, until `train_placed` or `train_removed` answers for it or its row
   *  is picked up again (#1011). An event and in no picture, so a page that
   *  joined after it has none. */
  private refusals = new Map<string, string>();
  /** Whether the opening picture has arrived: a lock on a block before it is
   *  the run's opening placement. The dispatcher publishes `allocation` right
   *  after the standing locks, so the picture is the marker. */
  private started = false;
  /** The stamp held against each state leaf: what keeps the later of two
   *  values of one state topic when the two arrive backwards (#240). A page
   *  is a consumer of state topics like any other, and the frames it is
   *  handed came off the same wire. */
  private readonly ordering = new Ordering();
  /** Whether the railroad runs without sensors, as the last
   *  `tc49/layout/state/settings` row said (#1322). The session sets it from
   *  that row, and to `false` before any row and whenever it drops its
   *  settings; `reset()` leaves it. While it is `true` the sensors not
   *  reporting mark nothing, and one fault says the railroad runs without
   *  sensors. */
  withoutSensors = false;

  /** The layout the store last derived, as `relayout` was last handed it. */
  private layout!: Layout;
  /** The names of that layout's blocks, the same list until `relayout`. */
  blockNames: readonly string[] = [];
  /** transit resource → the legs its way takes and the wires it is drawn
   *  over, both the store's — the wires through the rule `inspect.wiresOn`
   *  transcribes from it. Worked out in `relayout`. */
  private readonly ways = new Map<string, { legs: [string, string][]; wires: string[] }>();
  /** transit resource → the reported addresses among the points it needs,
   *  as the layout marks them (ADR-0097). Worked out in `relayout`. */
  private readonly reportedOn = new Map<string, string[]>();
  /** Every reported address the layout names. */
  private readonly reported = new Set<string>();

  /** `now` is the wall clock in milliseconds, which only a reported point's
   *  mark reads: two seconds are a person's, and no topic carries them. */
  constructor(
    layout: Layout,
    explain: Explained,
    wires: readonly Wire[],
    private readonly now: () => number = () => Date.now(),
  ) {
    this.relayout(layout, explain, wires);
  }

  /**
   * The layout, explanation and wires read from now on, in place of those
   * held: the railroad built again under the same name (#1235). Everything
   * the bus has said is kept, and every point is compared again against what
   * was asked.
   */
  relayout(layout: Layout, explain: Explained, wires: readonly Wire[]): void {
    this.layout = layout;
    this.blockNames = Object.keys(layout.blocks);
    this.ways.clear();
    this.reportedOn.clear();
    this.reported.clear();
    for (const [connection, { transits, points }] of Object.entries(layout.connections)) {
      for (const [transit, needed] of Object.entries(points ?? {})) {
        const addrs = needed.filter((point) => point.reported === true).map((point) => point.addr);
        if (addrs.length === 0) continue;
        this.reportedOn.set(`${connection}.${transit}`, addrs);
        for (const addr of addrs) this.reported.add(addr);
      }
      for (const transit of Object.keys(transits)) {
        const crossing = explain.connections[connection]?.transits[transit];
        if (crossing === undefined) continue;
        this.ways.set(`${connection}.${transit}`, {
          legs: crossing.way,
          wires: wiresOn(crossing, wires),
        });
      }
    }
    for (const addr of [...this.differing.keys()]) {
      if (!this.reported.has(addr)) this.differing.delete(addr);
    }
    for (const addr of this.lyingByAddress.keys()) this.compare(addr);
  }

  reset(): void {
    this.locks.clear();
    this.readings.clear();
    this.lyingByAddress.clear();
    this.reports.clear();
    this.differing.clear();
    this.standing.clear();
    this.crossing.clear();
    this.occupied.clear();
    this.stood.clear();
    this.heading.clear();
    this.timetableRow = null;
    this.disputed = new Set();
    this.unfitRows = [];
    this.brokenRules = [];
    this.unknownRows = [];
    this.overdueRows = [];
    this.movingWord = null;
    this.drivingWord = null;
    this.powerWord = null;
    this.faultWord = null;
    this.holders.clear();
    this.switched.clear();
    this.running.clear();
    this.curveTops.clear();
    this.curveMeasured.clear();
    this.curveCounts.clear();
    this.curveEstimated.clear();
    this.setupRows.clear();
    this.listedMakes = null;
    this.requests.clear();
    this.refusals.clear();
    this.started = false;
    this.ordering.reset();
  }

  /**
   * What a drag means on the bus: the gesture, and nothing else.
   *
   * A gesture is not a request. It names a train and where to put it; the id
   * and the departure end are the two fields the scheduler owns and supplies
   * (ADR-0036), so there is nothing here to mint, nothing to look up, and no
   * drop this can refuse — the panel judging a request is the one thing it
   * must never do (#67).
   */
  compose(train: string, dest: EndRef[]): Gesture {
    return { train, dest };
  }

  apply(event: TraceEvent): void {
    // A state value older than the one already held is ignored, whoever
    // published it and whatever it says: the wire handed the pair over
    // backwards, and showing a person the older one is the failure the stamp
    // exists for (#240). Events pass straight through — a repeated sensor
    // reading re-asserts a level, and nothing is replayed.
    if (!this.ordering.accepts(event)) return;
    switch (event.event) {
      case "lock_granted": {
        const { train, resources } = event as unknown as {
          train: string;
          resources: string[];
        };
        for (const resource of resources) {
          this.locks.set(resource, train);
          if (!this.started && resource in this.layout.blocks) {
            this.standing.set(resource, train);
            this.stood.set(train, resource);
            this.occupied.set(train, [...(this.occupied.get(train) ?? []), resource]);
          }
        }
        return;
      }
      case "lock_released": {
        const { train, resources } = event as unknown as {
          train: string;
          resources: string[];
        };
        for (const resource of resources) {
          if (this.locks.get(resource) === train) this.locks.delete(resource);
        }
        // Off the list at once, so released track is not drawn occupied until
        // the next picture.
        const listed = this.occupied.get(train);
        if (listed !== undefined) {
          this.occupied.set(train, listed.filter((entry) => !resources.includes(entry)));
        }
        return;
      }
      case "wanted/point": {
        // What `layout` asked the point at this address for, on a retained
        // row (ADR-0068): every `align` lands here, a person's throw as much
        // as a route's, and a page opened mid-session is handed the lot.
        const { addr, position } = event as unknown as {
          addr: string;
          position: Position;
        };
        this.lyingByAddress.set(addr, position);
        this.compare(addr);
        return;
      }
      case "device/point": {
        // Where the hardware at this address says the point lies, which is
        // where it lies for an address the drawing lists as reported and is
        // nothing to draw for any other (ADR-0097, decisions 3 and 4).
        const { addr, position } = event as unknown as {
          addr?: unknown;
          position?: unknown;
        };
        if (typeof addr !== "string") return;
        if (position === "closed" || position === "thrown") this.reports.set(addr, position);
        else this.reports.delete(addr);
        this.compare(addr);
        return;
      }
      case "allocation": {
        // The run's picture, as the dispatcher holds it (ADR-0032): standing
        // trains, the lock table, and every request still alive. A train's
        // facing is not in it and stays where the scheduler's own topic put
        // it — facing is scheduler state and on no dispatcher topic at all
        // (ADR-0019).
        const { trains, crossing, occupied, locks, requests } = event as unknown as {
          trains: Record<string, string>;
          crossing?: Record<string, string>;
          occupied: Record<string, string[]>;
          locks: Record<string, string>;
          requests: {
            id: string;
            train: string;
            depart: EndRef | null;
            dest: EndRef[];
            after?: string;
            route?: string[];
            refused?: unknown;
            cancelling?: unknown;
          }[];
        };
        this.locks = new Map(Object.entries(locks));
        // A crossing train is named in both maps and stands in neither block:
        // `trains` says which one the sensors last confirmed, `crossing` says
        // it has left it. Its name is drawn in each block on its list, and in
        // that last block where the list has none (#897, #1172).
        this.crossing = new Map(Object.entries(crossing ?? {}));
        this.occupied = new Map(Object.entries(occupied));
        this.stood = new Map(Object.entries(trains));
        this.standing = new Map(
          Object.entries(trains)
            .filter(([train]) => !this.crossing.has(train))
            .map(([train, block]) => [block, train]),
        );
        // A rejection is not in the picture — the dispatcher does not hold
        // the request it refused — and stays until the train is dragged
        // again, so the reason does not leave the screen the moment anything
        // else on the railroad moves.
        const refused = [...this.requests].filter(
          ([, request]) => request.phase === "rejected",
        );
        this.requests = new Map([
          ...refused,
          ...requests.map(({ refused, cancelling, ...request }): [string, Request] => [
            request.id,
            {
              ...request,
              ...(readRefused(refused) ?? {}),
              // A held cancel is in the picture until the request leaves it,
              // so the mark goes with the row (#1115).
              ...(typeof cancelling === "string" ? { cancelling } : {}),
              // Which ends were pruned is an admission-time fact the
              // dispatcher does not keep, so it is in no picture and this
              // page's own copy is the only one there is. A client that
              // joined later has none and shows none, which is what ADR-0032
              // means by rejoining not being recovery.
              pruned: this.requests.get(request.id)?.pruned ?? [],
              // A request the dispatcher still holds has passed admission;
              // one it has given a route is running it.
              phase: request.route === undefined ? "admitted" : "committed",
            },
          ]),
        ]);
        this.started = true;
        return;
      }
      case "moving": {
        // Whether any train is crossing, whole from the
        // dispatcher's own topic (ADR-0078). A row whose `moving` is not a
        // boolean says nothing rather than saying false, and what a reader
        // makes of that silence is the reader's (#408).
        const { moving } = event as unknown as { moving?: unknown };
        this.movingWord = typeof moving === "boolean" ? moving : null;
        return;
      }
      case "driving": {
        // The railroad's driving mode, whole from the topic: `layout` holds
        // it, and the band's driving control draws it rather than its own
        // press (ADR-0035). An unreadable row reads as `manual`, the mode the
        // railroad comes up in (BUS.md).
        const { driving } = event as unknown as { driving?: unknown };
        this.drivingWord = driving === "automatic" ? "automatic" : "manual";
        return;
      }
      case "power": {
        // Power as `layout` says it, whole from the topic: `on`, `draining`
        // or `off` (ADR-0078). The dispatcher reads the same value and routes
        // only while it is `on`, and a word outside the three reads as `off`,
        // as `tc49.lib.payload.power` reads it.
        const { power } = event as unknown as { power?: unknown };
        this.powerWord = power === "on" || power === "draining" ? power : "off";
        return;
      }
      case "device/track": {
        // What the hardware says about the supply, and why where it says
        // why. Only the reason is kept: `power` here is one translator's
        // reading of its own hardware, and what a page draws is the
        // railroad-wide `state/power` that `layout` folds it into (BUS.md).
        //
        // The reason is what nothing else carries. A command station that
        // cuts one district by itself goes on reading `power: on` while the
        // rest of the railroad is powered, and a district reaches no topic,
        // so the sentence is the whole of what says a trip is standing
        // (ADR-0050). It is read whichever way `power` stands, for that
        // reason.
        //
        // Free text, so a reason that is not a sentence is nothing to show:
        // a frame without one is the hardware saying nothing is wrong, an
        // empty string is a chip with nothing in it, and a value that is not
        // a string is a publisher this page cannot read.
        const { reason } = event as unknown as { reason?: unknown };
        this.faultWord = typeof reason === "string" && reason !== "" ? reason : null;
        return;
      }
      case "sensor": {
        // One detector's reading at the block end the report names (BUS.md);
        // a report naming no end is about nothing on the drawing.
        const report = sensorReport(event);
        if (report !== null) this.readings.set(report.addr, report.level);
        return;
      }
      case "taken": {
        // Which throttle holds each train, whole from the topic: `layout`
        // holds it and publishes it, and the throttle view reads it rather
        // than its own gesture — a train is taken when the map says so and
        // not when the person pressed (ui/THROTTLE.md).
        //
        // Read an entry at a time (BUS.md): an entry that is not a non-empty
        // string leaves its train held by nobody, and a payload whose `taken`
        // is not a map holds nothing. Last value wins, so a train the map
        // stops naming is released.
        const { taken } = event as unknown as { taken?: unknown };
        const read = new Map<string, string>();
        if (typeof taken === "object" && taken !== null && !Array.isArray(taken)) {
          for (const [train, throttle] of Object.entries(taken)) {
            if (typeof throttle === "string" && throttle !== "") read.set(train, throttle);
          }
        }
        this.holders = read;
        return;
      }
      case "functions": {
        // Which of each train's functions are on, whole from the topic as
        // `state/taken` is: `layout` writes the device rows and says what it
        // wrote, and the throttle's buttons read this rather than their own
        // press (ui/THROTTLE.md).
        //
        // Read an entry at a time: a value that is not a boolean leaves its
        // function off, a train whose entry is not a map has every function
        // off, and a payload whose `functions` is not a map has them all off.
        const { functions } = event as unknown as { functions?: unknown };
        const read = new Map<string, ReadonlyMap<string, boolean>>();
        if (mapping(functions)) {
          for (const [train, names] of Object.entries(functions)) {
            if (!mapping(names)) continue;
            const on = new Map<string, boolean>();
            for (const [name, value] of Object.entries(names)) {
              if (typeof value === "boolean") on.set(name, value);
            }
            read.set(train, on);
          }
        }
        this.switched = read;
        return;
      }
      case "speeds": {
        // Each train's speed now, maximum speed, throttle maximum, rates,
        // full-power speed and speed limit, whole from the topic as
        // `state/taken` is (#1565). An entry whose seven values are not all
        // finite numbers is no row, and a
        // payload whose `speeds` is not a map has none.
        const { speeds } = event as unknown as { speeds?: unknown };
        const read = new Map<string, Speeds>();
        if (mapping(speeds)) {
          for (const [train, row] of Object.entries(speeds)) {
            if (!mapping(row)) continue;
            const {
              speed,
              maximum,
              throttle_maximum,
              acceleration,
              deceleration,
              full_power_speed,
              limit,
            } = row;
            const values = [
              speed,
              maximum,
              throttle_maximum,
              acceleration,
              deceleration,
              full_power_speed,
              limit,
            ];
            if (!values.every((one) => typeof one === "number" && Number.isFinite(one))) {
              continue;
            }
            read.set(train, {
              speed,
              maximum,
              throttle_maximum,
              acceleration,
              deceleration,
              full_power_speed,
              limit,
            } as Speeds);
          }
        }
        this.running = read;
        return;
      }
      case "curve": {
        // One locomotive's speed curve, of which the page reads the top
        // speed, the highest speed measured, the count of measurements and
        // the estimated top speed (#1480, #1481, #1537, rails49/.github#116).
        // A row that was cleared is no row. One that does not read leaves
        // the one held.
        const gone = curveCleared(event);
        if (gone !== null) {
          this.curveTops.delete(gone);
          this.curveMeasured.delete(gone);
          this.curveCounts.delete(gone);
          this.curveEstimated.delete(gone);
          return;
        }
        const read = curveTop(event);
        if (read === null) return;
        this.curveTops.set(read.addr, read.top);
        if (read.measured === null) this.curveMeasured.delete(read.addr);
        else this.curveMeasured.set(read.addr, read.measured);
        if (read.measurements === null) this.curveCounts.delete(read.addr);
        else this.curveCounts.set(read.addr, read.measurements);
        if (read.estimated === null) this.curveEstimated.delete(read.addr);
        else this.curveEstimated.set(read.addr, read.estimated);
        return;
      }
      case "setup": {
        // How the last action on one decoder stands (rails49/.github#116).
        // A row that was cleared is no row. One that does not read leaves
        // the one held.
        const gone = setupCleared(event);
        if (gone !== null) {
          this.setupRows.delete(gone);
          return;
        }
        const read = setupRow(event);
        if (read !== null) this.setupRows.set(read.addr, read);
        return;
      }
      case "makes": {
        // The decoder makes `curves` lists (rails49/.github#116). A row that
        // does not read leaves the list held.
        const read = listedMakes(event);
        if (read !== null) this.listedMakes = read;
        return;
      }
      case "disputed": {
        // The blocks that read occupied with no train explaining them, at
        // every power value (#153, #1154, #1164). Last-value like every other
        // state topic, so this replaces the set rather than adding to it —
        // which is how it empties as a person walks the railroad placing trains.
        const { blocks } = event as unknown as { blocks: string[] };
        this.disputed = new Set(blocks);
        return;
      }
      case "unfit": {
        // The trains a rebuild took off, whole from the topic: the
        // dispatcher republishes it without a train a person has placed, so
        // last value wins and the list empties as they are put back (#709).
        const { trains } = event as unknown as { trains?: Unfit[] };
        this.unfitRows = Array.isArray(trains) ? [...trains] : [];
        return;
      }
      case "broken": {
        // The rules the dispatcher found broken, whole from the topic, so
        // last value wins and `[]` takes them off (#1118). A line that is
        // not a non-empty string is nothing to show.
        const { rules } = event as unknown as { rules?: unknown };
        this.brokenRules = Array.isArray(rules)
          ? rules.filter((rule): rule is string => typeof rule === "string" && rule !== "")
          : [];
        return;
      }
      case "unknown_sensors": {
        // The sensors not reporting, whole from the topic, so last value wins
        // and `[]` takes them off (#1153). A row that cannot be read is dropped
        // and the last value stands (BUS.md).
        const read = readUnknownSensors(event["sensors"]);
        if (read !== null) this.unknownRows = read;
        return;
      }
      case "overdue": {
        // The trains stopped for not arriving, whole from the topic, so last
        // value wins and `[]` takes them off (#1192). A row that cannot be
        // read is dropped and the last value stands (BUS.md).
        const read = readOverdue(event["trains"]);
        if (read !== null) this.overdueRows = read;
        return;
      }
      case "aspects": {
        const { aspects } = event as unknown as {
          aspects: Record<EndRef, Aspect>;
        };
        this.shown = new Map(Object.entries(aspects));
        return;
      }
      case "facing": {
        // The scheduler's whole answer, last-value-wins: the run each train
        // would make across the block it stands in, whose far end is the one
        // it would depart through nose-first. The panel renders that as the
        // direction arrow and derives none of it — a train that has never
        // moved has an arrow for the same reason a moved one does
        // (ADR-0036). A train named in one map and not the other, or led by
        // neither end, has no facing on the page (BUS.md).
        const { facing, leading } = event as unknown as {
          facing: Record<string, FacingRef>;
          leading?: Record<string, string>;
        };
        this.heading = new Map();
        for (const [train, run] of Object.entries(facing)) {
          const end = leading?.[train];
          if (end !== "head" && end !== "rear") continue;
          const [from, toward] = endOf(run).split("-to-");
          this.heading.set(train, {
            block: blockOf(run),
            toward,
            head: end === "head" ? toward : from,
          });
        }
        return;
      }
      case "timetable": {
        // The scheduler's whole answer, last-value-wins. A row that cannot be
        // read is dropped and the last value stands (BUS.md).
        const read = timetableOf(event);
        if (read !== undefined) this.timetableRow = read;
        return;
      }
      case "placement_refused": {
        // A placement the dispatcher did not accept, and why (ADR-0092). It
        // names what the gesture named, so the train is the whole key.
        const { train, block, reason } = event as unknown as {
          train?: unknown;
          block?: unknown;
          reason?: unknown;
        };
        if (typeof train !== "string" || typeof reason !== "string") return;
        this.refusals.set(train, refusal(reason, typeof block === "string" ? block : null));
        return;
      }
      case "train_placed":
      case "train_removed": {
        const { train, block } = event as unknown as { train?: unknown; block?: unknown };
        if (typeof train !== "string") return;
        this.refusals.delete(train);
        if (event.event === "train_placed" && typeof block === "string") {
          this.occupied.set(train, [block]);
        }
        return;
      }
      case "request_submitted": {
        const { id, train, depart, dest, after } = event as unknown as Submission;
        for (const [old, request] of this.requests) {
          if (request.train === train && request.phase === "rejected") {
            this.requests.delete(old);
          }
        }
        this.requests.set(id, {
          id,
          train,
          depart,
          dest,
          ...(after === undefined ? {} : { after }),
          pruned: [],
          phase: "requested",
        });
        return;
      }
      case "request_admitted": {
        const { id, dest, pruned } = event as unknown as {
          id: string;
          dest: EndRef[];
          pruned: { end: EndRef; reason: string }[];
        };
        const request = this.requests.get(id);
        if (request === undefined || request.phase === "rejected") return;
        request.phase = "admitted";
        request.dest = dest;
        request.pruned = pruned ?? [];
        return;
      }
      case "request_rejected": {
        const { id, reason } = event as unknown as { id: string; reason: string };
        const request = this.requests.get(id);
        if (request === undefined) return;
        request.phase = "rejected";
        request.reason = reason;
        return;
      }
      case "route_chosen": {
        const { id, route } = event as unknown as { id: string; route: string[] };
        const request = this.requests.get(id);
        if (request === undefined) return;
        request.phase = "committed";
        request.route = route;
        return;
      }
      case "request_completed": {
        const { id } = event as unknown as { id: string };
        this.requests.delete(id);
        return;
      }
      default:
        return; // boundaries aside, the panel reads a subset of the bus
    }
  }

  /** Whether any train is crossing, so a power cut now would
   *  strand it (GLOSSARY.md, **Moving**), as `state/moving` last said, `null`
   *  where it has said nothing readable. Read and never derived: the picture
   *  a page draws says where trains stand, not what the dispatcher has
   *  granted. */
  get moving(): boolean | null {
    return this.movingWord;
  }

  /** The railroad's driving mode, as `layout` last said, `null` before it has
   *  said anything (ADR-0079). What the rail's driving control draws. */
  get driving(): DrivingMode | null {
    return this.drivingWord;
  }

  /** Whether a train may move at all, as the layout last said, `null` before
   *  it has said anything (ADR-0078). What the band's power control
   *  draws. */
  get power(): Power | null {
    return this.powerWord;
  }

  /** What the hardware says is wrong with the supply, in its own words,
   *  `null` where it says nothing — before it has spoken, and again once it
   *  publishes a frame without a reason (BUS.md, device vocabulary). The band
   *  shows it as a fault, whichever way `power` stands: a trip with the other
   *  districts still powered reads `on`, and the sentence is the whole of
   *  what says so (ADR-0050, #602). Nothing branches on it — it is read by a
   *  person and never by this model. */
  get fault(): string | null {
    return this.faultWord;
  }

  /** The lock table's rules the dispatcher last said it found broken, in
   *  its own words (ADR-0076, #1118). A broken rule is a bug, and the reason
   *  a drain nobody pressed for happened; the band shows each as a fault. */
  broken(): string[] {
    return [...this.brokenRules];
  }

  /** What the detectors dispute, as the dispatcher last said (#153): the blocks
   *  with a sensor reading occupied that no train explains, at every power
   *  value (#1154, #1164). A block a train occupies can be one (#1492). */
  disputes(): { blocks: string[] } {
    return { blocks: [...this.disputed] };
  }

  /** The same set in words for the band, so a person is told while the others
   *  run (#1154): one line, naming up to four blocks and counting more, as the
   *  sensors not reporting are (#1583). None while nothing is disputed. */
  disputeFaults(): string[] {
    const blocks = [...this.disputed];
    if (blocks.length === 0) return [];
    const named =
      blocks.length > NAMED_SENSORS ? `${blocks.length} blocks` : blocks.join(", ");
    return [`${named}: a sensor reads occupied and no train explains it`];
  }

  /** The sensors not reporting in words, for the band (#1153). Those that
   *  stopped are a fault in any driving mode, one line per reason. Those never
   *  heard are what a railroad with no sensors wired yet looks like, so they
   *  are one line and only while `automatic` depends on them. None while the
   *  railroad runs without sensors. */
  unknownSensorFaults(): string[] {
    if (this.withoutSensors) return [];
    const stopped = new Map<string, string[]>();
    for (const { sensor, reason, reported } of this.unknownRows) {
      if (reported) stopped.set(reason, [...(stopped.get(reason) ?? []), sensor]);
    }
    const faults = [...stopped].map(([reason, sensors]) =>
      sensors.length > NAMED_SENSORS
        ? `${sensors.length} sensors: ${reason}`
        : `${sensors.join(", ")}: ${reason}`,
    );
    if (this.drivingWord !== "automatic") return faults;
    const unheard = new Set(
      this.unknownRows
        .filter(({ reported }) => !reported)
        .map(({ sensor }) => blockOf(sensor))
        .filter((block) => block in this.layout.blocks),
    );
    const total = Object.keys(this.layout.blocks).length;
    return unheard.size === 0
      ? faults
      : [...faults, `automatic: ${unheard.size} of ${total} blocks have no sensor report`];
  }

  /** The trains `layout` stopped for not arriving in words, for the band
   *  (#1192): one line per train in the row's order, each with its reason as
   *  `layout` wrote it. Not grouped, so the band names each train. */
  overdueFaults(): string[] {
    return this.overdueRows.map(({ train, reason }) => `${train}: ${reason}`);
  }

  /** The band's faults in band order and its words (#1186): the supply's,
   *  each broken rule as the dispatcher's, the disputes, the sensors not
   *  reporting — or, while the railroad runs without sensors, the one line
   *  that says so (#1322) — then the trains overdue. The band shows the first
   *  of its faults and a count of the rest (#1583). */
  faults(): string[] {
    return [
      ...(this.fault === null ? [] : [this.fault]),
      ...this.broken().map((rule) => `dispatcher: ${rule}`),
      ...this.disputeFaults(),
      ...(this.withoutSensors ? ["without sensors: trains are driven by throttle"] : []),
      ...this.unknownSensorFaults(),
      ...this.overdueFaults(),
    ];
  }

  /** The trains the last rebuild under the same name took off the layout,
   *  each with the block it stood in and why, as the dispatcher last said
   *  (#709). Empty until a rebuild leaves one off, and again once each is
   *  placed. */
  unfit(): Unfit[] {
    return [...this.unfitRows];
  }

  /** Each train's last refused placement in words (#1011), for the roster
   *  pane to say under its row. */
  refused(): ReadonlyMap<string, string> {
    return new Map(this.refusals);
  }

  /** A train's row picked up again: what was said about its last placement
   *  goes, the person trying again (#1011). */
  picked(train: string): void {
    this.refusals.delete(train);
  }

  /** Every block of the layout, at the strongest state that holds for it:
   *  on a train's `occupied` list, a lock holding it, a committed route heading
   *  through it ahead of its train, or nothing. Occupancy outranks both route
   *  states — an occupied block is still a lock, and the picture must never
   *  lose which block a train is actually in (ui/PANEL.md). */
  blocks(): Map<string, BlockView> {
    const committed = new Map<string, string>();
    for (const request of this.requests.values()) {
      if (request.phase !== "committed") continue;
      for (const resource of this.remaining(request)) {
        // The earlier request's, as on a leg two committed routes share.
        if (resource in this.layout.blocks && !committed.has(resource)) {
          committed.set(resource, request.train);
        }
      }
    }
    const occupying = new Map<string, string>();
    for (const [train, listed] of this.occupied) {
      for (const entry of listed) occupying.set(entry, train);
    }
    const names = this.names();
    const unknown = this.unknownBlocks();
    const overdue = new Set(this.overdueRows.map(({ train }) => train));
    const views = new Map<string, BlockView>();
    for (const block of Object.keys(this.layout.blocks)) {
      const train = occupying.get(block);
      // The name rides on the block whatever its colour, as the dispute does:
      // a train in a block its route has lit is still the thing worth reading
      // there, and what a press on it takes hold of (#897).
      const named = names.get(block);
      const naming: Pick<BlockView, "named" | "crossing"> =
        named === undefined
          ? {}
          : this.crossing.has(named)
            ? { named, crossing: true }
            : { named };
      // What the detectors dispute rides on the block whatever else is true
      // of it, rather than being a fifth state: a dispute is about the block
      // being other than the picture says, so hiding the picture behind it
      // would take away the half a person is checking.
      const dispute: Pick<BlockView, "dispute"> = this.disputed.has(block)
        ? { dispute: "occupied" }
        : {};
      const marks: Pick<
        BlockView,
        "dispute" | "unknownSensor" | "overdue" | "taken"
      > = {
        ...dispute,
        ...(unknown.has(block) ? { unknownSensor: true } : {}),
        ...(named !== undefined && overdue.has(named) ? { overdue: true } : {}),
        ...(named !== undefined && this.holders.has(named) ? { taken: true } : {}),
      };
      if (train !== undefined) {
        const heading = this.heading.get(train);
        views.set(block, {
          state: "occupied",
          train,
          ...(heading?.block === block
            ? { toward: heading.toward, head: heading.head }
            : {}),
          ...naming, ...marks,
        });
        continue;
      }
      const holder = this.locks.get(block);
      if (holder !== undefined) {
        views.set(block, { state: "locked", train: holder, ...naming, ...marks });
        continue;
      }
      const expecting = committed.get(block);
      if (expecting !== undefined) {
        views.set(block, { state: "committed", train: expecting, ...naming, ...marks });
        continue;
      }
      views.set(block, { state: "free", ...naming, ...marks });
    }
    return views;
  }

  /**
   * block → the train whose name it carries (ui/PANEL.md, #897).
   *
   * A train is named in each block on its `occupied` list, so one passing
   * from one block to the next is in the old one, then both, then the new one.
   * With no block on its list, its tail having left one before its head reached
   * the next, it is named in the block `trains` gives (#1172). Only trains the
   * run has placed are named: one it took off keeps its blocks until they
   * read clear, as locked track and no marker (ADR-0069).
   */
  private names(): Map<string, string> {
    const names = new Map<string, string>();
    for (const [train, last] of this.stood) {
      const listed = (this.occupied.get(train) ?? []).filter(
        (entry) => entry in this.layout.blocks,
      );
      for (const block of listed.length > 0 ? listed : [last]) {
        if (!names.has(block)) names.set(block, train);
      }
    }
    return names;
  }

  /**
   * What each signalled block end is showing, exactly as the dispatcher said
   * (ADR-0025). The panel derives nothing here: an aspect is a function of
   * locks the dispatcher holds and routes it committed, and a second party
   * working it out is a second authority to disagree with.
   *
   * An end the dispatcher did not name carries no signal — a siding's blind
   * end can only ever show `stop` — and is absent rather than dark.
   */
  aspects(): ReadonlyMap<EndRef, Aspect> {
    return this.shown;
  }

  /**
   * What each block end's detector reads, exactly as its last `sensor` report
   * said (#898), shown for a person debugging the layout. An end no row has
   * named is absent.
   */
  detected(): ReadonlyMap<EndRef, Reading> {
    return this.readings;
  }

  /**
   * Where each point lies, by the address its motor answers to
   * ([ADR-0022](../../../docs/adr/0022-a-symbol-carries-its-hardware-address.md)).
   *
   * `layout` writes a retained `wanted/point` row for each point every
   * `align` names, a route's or a person's throw
   * ([ADR-0068](../../../docs/adr/0068-a-person-throws-a-point-and-the-dispatcher-drops-it-on-a-lit-road.md)),
   * so this is a ledger of those rows rather than anything derived: the panel
   * neither knows which points a transit traverses nor works out how each
   * must lie. An address stays where its row last left it, and a page opened
   * mid-session is handed every row since the broker came up.
   *
   * An address the drawing lists as reported is drawn from its
   * `device/point` row instead, and is absent until it has one: there
   * `wanted/point` is only what was asked
   * ([ADR-0097](../../../docs/adr/0097-a-reported-point-lies-where-device-point-says-and-a-train-waits-for-it.md)).
   */
  positionsByAddress(): ReadonlyMap<string, Position> {
    if (this.reported.size === 0) return this.lyingByAddress;
    const lying = [...this.lyingByAddress].filter(([addr]) => !this.reported.has(addr));
    const reports = [...this.reports].filter(([addr]) => this.reported.has(addr));
    return new Map([...lying, ...reports]);
  }

  /**
   * The reported points holding a train, by address, each with what it
   * reports, `null` where it has reported nothing (ADR-0097, decision 8).
   *
   * One is marked when it lies on a transit locked to a train and its report
   * has differed from its `wanted/point` row for more than `STUCK_MS`: a
   * train waiting for it to throw, or one it stopped by moving under it. A
   * reported point on no locked transit is not marked, whatever it reports —
   * a person may throw it, and nothing waits for it.
   */
  stuck(): ReadonlyMap<string, Position | null> {
    const now = this.now();
    const marked = new Map<string, Position | null>();
    for (const addr of this.held()) {
      const since = this.differing.get(addr);
      if (since !== undefined && now - since > STUCK_MS) {
        marked.set(addr, this.reports.get(addr) ?? null);
      }
    }
    return marked;
  }

  /** How many milliseconds until the next reported point is marked, `null`
   *  where none is about to be. A mark falls due with no frame arriving, so
   *  the view asks this to know when to draw again. */
  markDue(): number | null {
    const now = this.now();
    let due: number | null = null;
    for (const addr of this.held()) {
      const since = this.differing.get(addr);
      if (since === undefined || now - since > STUCK_MS) continue;
      const wait = since + STUCK_MS + 1 - now;
      due = due === null ? wait : Math.min(due, wait);
    }
    return due;
  }

  /** The reported addresses on a transit some train holds the lock on. */
  private held(): Set<string> {
    const held = new Set<string>();
    for (const [resource, addrs] of this.reportedOn) {
      if (this.locks.has(resource)) for (const addr of addrs) held.add(addr);
    }
    return held;
  }

  /** Start or stop the clock on a reported address whose report and
   *  `wanted/point` row now differ, or now agree. A difference already
   *  running keeps the moment it began. */
  private compare(addr: string): void {
    if (!this.reported.has(addr)) return;
    const asked = this.lyingByAddress.get(addr);
    if (asked === undefined || this.reports.get(addr) === asked) {
      this.differing.delete(addr);
    } else if (!this.differing.has(addr)) {
      this.differing.set(addr, this.now());
    }
  }

  /**
   * What the committed routes light, each from its train onward: the legs of
   * the symbols their transits cross, keyed as `inspect.lit` keys them — `""`
   * from the store means the symbol has no legs of its own and lights whole —
   * the wires those transits are drawn over, and the claim on each and the
   * train holding it.
   *
   * `locked` is read from the lock ledger alone, not from a route intersected
   * with it, which is how the block view already works. Its consequence is
   * intended: a lock the dispatcher still holds after the request completes
   * stays locked until it is released, because the dispatcher really does
   * still hold it.
   *
   * A transit on a train's `occupied` list is `occupied` until the picture
   * drops it there, the dispatcher's own word that the tail has been seen to
   * leave it (#1116, #1172): nothing detects a train on a transit.
   *
   * Claim and train are kept per leg and per wire. Where one is carried by
   * more than one claim, the strongest wins — occupied over locked over
   * committed, as the block view rules it — and of two committed routes, the
   * request earlier in the request list (ui/PANEL.md).
   */
  lit(): LitRoute {
    const legs = new Map<string, Map<string, Held>>();
    const wires = new Map<string, Held>();
    const stronger = (claim: Claim, held: Held | undefined) =>
      held === undefined || strength(claim) > strength(held.claim);
    const light = (resource: string, claim: Claim, train: string) => {
      const way = this.ways.get(resource);
      if (way === undefined) return; // a block, or a transit off this drawing
      for (const [symbol, named] of way.legs) {
        const taken = legs.get(symbol) ?? new Map<string, Held>();
        const leg = named === "" ? WHOLE : named;
        if (stronger(claim, taken.get(leg))) taken.set(leg, { claim, train });
        legs.set(symbol, taken);
      }
      for (const wire of way.wires) {
        if (stronger(claim, wires.get(wire))) wires.set(wire, { claim, train });
      }
    };
    for (const [train, listed] of this.occupied) {
      for (const resource of listed) light(resource, "occupied", train);
    }
    for (const [resource, train] of this.locks) light(resource, "locked", train);
    for (const request of this.requests.values()) {
      if (request.phase !== "committed") continue;
      for (const resource of this.remaining(request)) {
        light(resource, "committed", request.train);
      }
    }
    return { legs, wires };
  }

  /**
   * The part of a request's route still ahead of its train, which is all a
   * committed route lights (ui/PANEL.md, #1423): from the first entry on the
   * train's `occupied` list, or the whole route where none of them is on it.
   */
  private remaining(request: Request): string[] {
    const route = request.route ?? [];
    const listed = this.occupied.get(request.train) ?? [];
    const from = route.findIndex((resource) => listed.includes(resource));
    return from === -1 ? route : route.slice(from);
  }

  /**
   * Every train the run has placed, with the block it stands in, ordered by
   * name so the pane that lists them does not reshuffle as the railroad
   * moves (#169).
   *
   * The roster pane draws a row each. The freeze rule does not count them:
   * track power on or draining freezes the drawing, whatever trains stand
   * (ADR-0071). A crossing train is placed and stands in no block: it is
   * holding a transit, which is as on the layout as a train gets.
   *
   * A train whose head is in the next block while its tail has not cleared
   * the last occupies both, and is one row: the block `trains` gives.
   */
  placed(): Placed[] {
    const where = new Map<string, string | null>();
    for (const [block, train] of this.standing) where.set(train, block);
    for (const train of this.crossing.keys()) where.set(train, null);
    return [...where.keys()]
      .sort()
      .map((train) => ({ train, block: where.get(train)! }));
  }

  /**
   * Which throttle holds each train, by the id its page minted, as `layout`
   * last said on `state/taken`. A train the map does not name, no throttle
   * holds.
   *
   * Read and never derived, and never written from a gesture: the topic is
   * the truth about who is driving, and a view that marked a train taken on
   * its own press would show a person holding a train `layout` never handed
   * them (ADR-0035, ui/THROTTLE.md).
   */
  taken(): ReadonlyMap<string, string> {
    return this.holders;
  }

  /**
   * Which of each train's functions are on, by name, as `layout` last said
   * on `state/functions`: train → name → on. A train or a name the map does
   * not give is off, and so is every function before the row is heard.
   *
   * Read and never written from a press, for the reason `taken()` is: the
   * button says what `layout` wrote, not what a person asked for.
   */
  functions(): ReadonlyMap<string, ReadonlyMap<string, boolean>> {
    return this.switched;
  }

  /**
   * Each train's speed now, maximum speed and rates in force, as `layout`
   * last said on `state/speeds`: train → its row. A train the map does not
   * name has no row, and none has before the row is heard (#1565).
   */
  speeds(): ReadonlyMap<string, Speeds> {
    return this.running;
  }

  /**
   * Each locomotive's top speed in mm/s on the track, by address, as `curves`
   * last said on `tc49/curves/state/curve/<addr>`: address → mm/s. An
   * address the map does not give has no curve row, and none has before a
   * row is heard (#1480).
   */
  tops(): ReadonlyMap<string, number> {
    return this.curveTops;
  }

  /**
   * The highest speed in mm/s each locomotive's speed curve was measured at,
   * by address, as its curve row last said. An address the map does not
   * give has no row, or one that gave none: its decoder has no measurement
   * (#1534, #1537).
   */
  measured(): ReadonlyMap<string, number> {
    return this.curveMeasured;
  }

  /**
   * How many measurements each locomotive's speed curve was fitted from, by
   * address, as its curve row last said. An address the map does not give
   * has no row, or one that gave no count (#1481).
   */
  counts(): ReadonlyMap<string, number> {
    return this.curveCounts;
  }

  /**
   * Each locomotive's estimated top speed in mm/s at fraction 1, by address,
   * as its curve row last said: fitted to the passes made since its decoder's
   * top-speed CV was last written. An address the map does not give has no
   * row, or one that gave none (rails49/.github#116).
   */
  estimated(): ReadonlyMap<string, number> {
    return this.curveEstimated;
  }

  /**
   * How the last action on each decoder stands, by address, as `curves` last
   * said on `tc49/curves/state/setup/<addr>`. An address the map does not
   * give has had no action since `curves` last built (rails49/.github#116).
   */
  setups(): ReadonlyMap<string, SetupRow> {
    return this.setupRows;
  }

  /** The decoder makes as `curves` last listed them, `null` before the row
   *  is heard (rails49/.github#116). */
  makes(): readonly ListedMake[] | null {
    return this.listedMakes;
  }

  /**
   * The end of its block each placed train points at, `<block>.<end>`: where
   * its facing runs to, which is the end it would depart through nose-first
   * and the end whose signal it is reading (GLOSSARY.md, **Facing**).
   *
   * The scheduler's answer with nothing added — the same value the run
   * view's direction arrow is drawn from — put in the form the aspects are
   * keyed by, so a throttle can ask what the train it is driving faces.
   */
  noses(): ReadonlyMap<string, EndRef> {
    return new Map(
      [...this.heading].map(([train, { block, toward }]) => [
        train,
        `${block}.${toward}`,
      ]),
    );
  }

  /**
   * The blocks each train has ahead of it on the route it is committed to,
   * in the order it would run them, with how strong a claim the dispatcher
   * has on each: `locked` where it holds the lock and the train may move,
   * `committed` where the route is chosen and the claim is not made yet.
   *
   * The same two words and the same ledger the picture lights a route with
   * (ui/PANEL.md), read a train at a time because a person driving by hand
   * is reading one train's road. The train's own block is not in it — what
   * is ahead begins past where it stands — and a train with no committed
   * route has nothing ahead, a route being the only thing that says which
   * way it is going.
   */
  ahead(): Map<string, Ahead[]> {
    const where = new Map<string, string | null>();
    for (const { train, block } of this.placed()) where.set(train, block);
    const found = new Map<string, Ahead[]>();
    for (const request of this.requests.values()) {
      if (request.phase !== "committed") continue;
      const route = request.route ?? [];
      const standing = where.get(request.train) ?? null;
      const at = standing === null ? -1 : route.indexOf(standing);
      found.set(
        request.train,
        route
          .slice(at + 1)
          .filter((resource) => resource in this.layout.blocks)
          .map((block) => ({
            block,
            claim:
              this.locks.get(block) === request.train
                ? ("locked" as const)
                : ("committed" as const),
          })),
      );
    }
    return found;
  }

  /**
   * Whether `train` may be put in `block` by hand: no other train stands
   * there (the block `train` stands in is free to it, #1440), it is on no
   * train's `occupied` list, a train's tail not being a place to drop
   * another, no other train holds its lock, and it is on no other train's
   * remaining route — the dispatcher's `DispatchState.free()`, read off
   * `state/allocation` (BUS.md, `placement_wanted`). Power is not asked: a
   * placement is accepted at any power (ADR-0080).
   *
   * The train's own claims are left out, because the dispatcher cancels its
   * request before it asks, and a lock it holds where it does not stand is
   * either that request's or residue of its own removal, free to it
   * (ADR-0069). The dispatcher stays the authority: this only keeps a drop
   * it would drop from being sent.
   */
  free(block: string, train: string): boolean {
    const own = this.standing.get(block) === train;
    if (this.standing.has(block) && !own) return false;
    for (const [owner, listed] of this.occupied) {
      if (listed.includes(block) && !(own && owner === train)) return false;
    }
    const holder = this.locks.get(block);
    if (holder !== undefined && holder !== train) return false;
    const where = new Map<string, string | null>();
    for (const one of this.placed()) where.set(one.train, one.block);
    return ![...this.requests.values()].some((request) => {
      if (request.phase !== "committed" || request.train === train) return false;
      const route = request.route ?? [];
      const standing = where.get(request.train) ?? null;
      const at = standing === null ? 0 : Math.max(route.indexOf(standing), 0);
      return route.slice(at).includes(block);
    });
  }

  /** Whether that block still carries that train's name. The right-click
   *  menu is about one train in one block, and a menu left open outlives
   *  both: a train that has moved on is turned around somewhere else
   *  entirely (ui/PANEL.md). */
  shows(train: string, block: string): boolean {
    return this.names().get(block) === train;
  }

  /**
   * Whether the train has a request in flight: submitted, admitted or
   * committed, but not one already answered with a rejection.
   *
   * The panel pre-judges Turn around and Front at other end on this and no
   * other gesture (ui/PANEL.md), the scheduler dropping both for a train
   * with a request in flight (#1509).
   * Turning a train around while a request of its own is queued would flip
   * the arrow under it: the request still departs the end the facing named
   * when it was composed, so the train would leave the other way round from
   * the way the arrow now points (#295). A rejected request
   * leaves the train idle — its marker stays on screen, but nothing is going
   * to move it — and that is precisely when the operator wants to turn it
   * around.
   */
  inFlight(train: string): boolean {
    for (const request of this.requests.values()) {
      if (request.train === train && request.phase !== "rejected") return true;
    }
    return false;
  }

  /** The id a Cancel request on this train names: its first request in
   *  flight, in the order the dispatcher serves them, or `null` where it has
   *  none. Cancelling that one ends the requests chained after it as well
   *  ([ADR-0080](../../../docs/adr/0080-the-waiting-requests-are-a-list-a-person-orders.md)),
   *  so the gesture still ends whatever the train has. */
  firstRequest(train: string): string | null {
    for (const request of this.requests.values()) {
      if (request.train === train && request.phase !== "rejected") return request.id;
    }
    return null;
  }

  /** The request list, one row per request the dispatcher holds, in the
   *  order it serves them (`state/allocation`'s `requests`,
   *  [ADR-0080](../../../docs/adr/0080-the-waiting-requests-are-a-list-a-person-orders.md)).
   *  A request only submitted is not listed yet, and a rejected one never is:
   *  the dispatcher holds neither. A row whose train a throttle holds, as
   *  `state/taken` last said, is marked `taken` (#1442). */
  requestList(): RequestRow[] {
    const rows = requestRows(
      [...this.requests.values()].filter(
        (request) => request.phase === "admitted" || request.phase === "committed",
      ),
      // A train is left standing in a block: one holding a transit is to
      // leave the block it last stood in.
      (holder, resource) =>
        resource in this.layout.blocks ? resource : (this.stood.get(holder) ?? resource),
      this.unknownBlocks(),
    );
    return rows.map((row) => (this.holders.has(row.train) ? { ...row, taken: true } : row));
  }

  /** The loaded timetable as `tc49/schedule/state/timetable` last said it,
   *  `null` where it said none is loaded or has said nothing (#1356). The
   *  same object until the next row. The pane's list is `listRows` of it and
   *  `requestList()` (`model/timetable.ts`). */
  get timetable(): Timetable | null {
    return this.timetableRow;
  }

  /** Whether the roster draws its Start column (`startShown` in
   *  `model/timetable.ts`, #1392). */
  get startColumn(): boolean {
    return startShown(this.timetableRow);
  }

  /** The blocks with a sensor not reporting, none while the railroad runs
   *  without sensors (#1322). */
  private unknownBlocks(): Set<string> {
    if (this.withoutSensors) return new Set();
    return new Set(this.unknownRows.map(({ sensor }) => blockOf(sensor)));
  }

  /** The endpoints worth marking: pending requests as endpoints only — never
   *  a predicted path — and rejections with their reason in words. */
  markers(): Marker[] {
    const found: Marker[] = [];
    for (const request of this.requests.values()) {
      const { id, train } = request;
      if (request.phase === "requested" || request.phase === "admitted") {
        if (request.depart !== null) {
          found.push({ id, train, at: request.depart, role: "depart" });
        }
        for (const end of request.dest) {
          found.push({ id, train, at: end, role: "arrival" });
        }
        for (const { end, reason } of request.pruned) {
          found.push({
            id,
            train,
            at: end,
            role: "pruned",
            note: spell(PRUNED, reason),
          });
        }
      } else if (request.phase === "rejected") {
        const note = spell(REJECTED, request.reason ?? "");
        // A chained request has no departure end of its own, so its arrival
        // ends carry the reason instead.
        if (request.depart !== null) {
          found.push({ id, train, at: request.depart, role: "rejected", note });
        }
        for (const end of request.dest) {
          found.push({
            id,
            train,
            at: end,
            role: "rejected",
            ...(request.depart === null ? { note } : {}),
          });
        }
      }
    }
    return found;
  }
}

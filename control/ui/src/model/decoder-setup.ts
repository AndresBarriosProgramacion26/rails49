/**
 * The setup row and the makes row as the page reads them, a decoder's top
 * speed verdict, and the words the stock view shows for them
 * ([rails49/.github#116](https://github.com/rails49/.github/issues/116),
 * BUS.md `tc49/curves/state/setup/<addr>` and `tc49/curves/state/makes`).
 * The names follow `tc49.lib.decoder_setup`. No DOM.
 */

import { CV_MAX, VALUE_MAX, whole } from "./cv.js";
import { kmhOf, wholeKmh } from "./curve.js";
import type { Scale } from "./settings.js";
import type { DecoderDoc } from "./store.js";
import type { DecoderAction, TraceEvent } from "./trace.js";

/** How an action on a decoder stands. */
export type SetupState = "running" | "done" | "failed";

/** One setup row, read: `detail` `null` where the row has none. */
export interface SetupRow {
  addr: string;
  action: DecoderAction;
  state: SetupState;
  detail: string | null;
}

/** A CV write refused for a decoder of a make: every write of `cv` where
 *  `value` is `null`, else a write of that value. */
export interface NeverWrite {
  cv: number;
  value: number | null;
}

/** One make the makes row lists: `make` is the name a record and
 *  `decoder_wanted` give it by, `name` the one a person reads. */
export interface ListedMake {
  make: string;
  name: string;
  never: readonly NeverWrite[];
}

const ACTIONS: ReadonlySet<unknown> = new Set(["setup", "adjust"]);
const STATES: ReadonlySet<unknown> = new Set(["running", "done", "failed"]);

/** Whether `value` is a non-empty string. */
function named(value: unknown): value is string {
  return typeof value === "string" && value !== "";
}

/** Whether `value` is a JSON object, not a list. */
function object(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

/**
 * A `setup` event read, `null` where it does not read as BUS.md states it.
 * `addr` is a non-empty string, `action` `setup` or `adjust`, and `state`
 * one of `running`, `done` and `failed`. `detail` absent reads as `null`, and
 * present is a string; present and `null` is refused. `null` for any other
 * event and for a cleared row.
 */
export function setupRow(event: TraceEvent): SetupRow | null {
  if (event.event !== "setup") return null;
  const { addr, action, state, detail } = event;
  if (!named(addr) || !ACTIONS.has(action) || !STATES.has(state)) return null;
  if (detail !== undefined && typeof detail !== "string") return null;
  return {
    addr,
    action: action as DecoderAction,
    state: state as SetupState,
    detail: detail ?? null,
  };
}

/** The address of a `setup` event that says its row was cleared
 *  (`Live.read`), `null` for any other event. */
export function setupCleared(event: TraceEvent): string | null {
  const { addr } = event;
  if (event.event !== "setup" || event["cleared"] !== true) return null;
  return named(addr) ? addr : null;
}

/** One `never` entry read, `null` where it does not read. */
function neverWrite(entry: unknown): NeverWrite | null {
  if (!object(entry)) return null;
  const { cv, value } = entry;
  if (!whole(cv, 1, CV_MAX)) return null;
  if (value !== undefined && !whole(value, 0, VALUE_MAX)) return null;
  return { cv, value: value ?? null };
}

/** One `makes` entry read, `null` where it does not read. */
function listedMake(entry: unknown): ListedMake | null {
  if (!object(entry)) return null;
  const { make, name, never } = entry;
  if (!named(make) || !named(name) || !Array.isArray(never)) return null;
  const writes: NeverWrite[] = [];
  for (const write of never) {
    const one = neverWrite(write);
    if (one === null) return null;
    writes.push(one);
  }
  return { make, name, never: writes };
}

/**
 * A `makes` event read: each make in the row's order, `null` where the row
 * does not read as BUS.md states it. `makes` is a list, and each entry has
 * `make` and `name` non-empty strings and `never` a list of `{cv}` or
 * `{cv, value}`, `cv` a whole number from 1 to 1024 and `value` from 0 to
 * 255. `value` absent reads as `null`, and present and `null` is refused.
 * One entry that does not read refuses the whole row.
 */
export function listedMakes(event: TraceEvent): readonly ListedMake[] | null {
  if (event.event !== "makes" || !Array.isArray(event["makes"])) return null;
  const makes: ListedMake[] = [];
  for (const entry of event["makes"] as unknown[]) {
    const one = listedMake(entry);
    if (one === null) return null;
    makes.push(one);
  }
  return makes;
}

/** The entry of `make`, `null` where there is no list, no `make` or no such
 *  entry. */
export function listed(
  makes: readonly ListedMake[] | null,
  make: string | undefined,
): ListedMake | null {
  return makes?.find((entry) => entry.make === make) ?? null;
}

/** Whether the decoder whose record is `record` is set up: the record has
 *  `cvs`. */
export function isSetUp(record: DecoderDoc | null): boolean {
  return record?.cvs !== undefined;
}

/** The Setup line: not set up, or set up with the record's make by the name
 *  the makes row gives it, else as the record writes it. */
export function setupLine(record: DecoderDoc | null, makes: readonly ListedMake[] | null): string {
  if (!isSetUp(record)) return "Not set up";
  const make = record?.make;
  if (make === undefined) return "Set up";
  return `Set up, ${listed(makes, make)?.name ?? make}`;
}

/** How many of `record`'s passes are later than its `set_at`, when the top
 *  speed was last written, as `curves` counts them; `null` where the record
 *  has no `set_at`. A pass whose `at` is not a string is not counted. */
export function passesSince(record: DecoderDoc | null): number | null {
  const setAt = record?.set_at;
  if (setAt === undefined) return null;
  return record!.measurements.filter(
    (one) => object(one) && typeof one["at"] === "string" && one["at"] > setAt,
  ).length;
}

/**
 * The Top speed numbers on one line: up to which speed the curve is
 * measured, in whole km/h rounded down as the throttle's lever rounds it
 * (`wholeKmh`), and from how many passes, the record's count, and how many
 * of them since the top speed was last written where `since` is not `null`;
 * the estimated top speed; and the maximum speed. Not measured yet where there is no
 * measurement, no highest speed measured or no scale. The estimate is left
 * out where there is none or no scale. `measured` and `estimated` are the
 * curve row's, in mm/s; `maxSpeed` is in scale km/h.
 */
export function numbersLine(
  passes: number,
  since: number | null,
  measured: number | null,
  estimated: number | null,
  maxSpeed: number,
  scale: Scale | null,
): string {
  const parts = [
    passes === 0 || measured === null || scale === null
      ? "Not measured yet."
      : `Up to ${wholeKmh(measured, scale)} km/h measured, ${passes === 1 ? "1 pass" : `${passes} passes`}${since === null ? "" : `, ${since} since the top speed was last written`}.`,
  ];
  if (estimated !== null && scale !== null) {
    parts.push(`Estimated top speed ${wholeKmh(estimated, scale)} km/h.`);
  }
  parts.push(`Maximum speed ${String(maxSpeed)} km/h.`);
  return parts.join(" ");
}

/** How a set-up decoder's top speed stands: no estimate to judge, there
 *  being none since the top speed was last written or no scale to put it in
 *  km/h, or its estimate within the band or outside it. */
export type Verdict = "no-estimate" | "within" | "outside";

/** The allowance on each edge of the band, in km/h, that `wholeKmh` makes:
 *  75 km/h in N is 130.20833333333334 mm/s and reads as 75. */
const ALLOWANCE_KMH = 1e-6;

/** The share of a car's maximum speed `adjust` aims for before rounding up,
 *  `THROTTLE_SHARE` in `tc49.lib.top_speed`. */
const THROTTLE_SHARE = 1.2;

/**
 * The speed `adjust` brings a decoder's top speed to, in scale km/h, for a
 * car whose maximum speed is `maxSpeed`: 120% of it rounded up to a
 * multiple of 5 km/h, as `throttle_maximum` in `tc49.lib.top_speed` gives
 * it (#1852). The share is rounded to 9 places first, so that 1.2 times 75
 * is 90.
 */
export function adjustTarget(maxSpeed: number): number {
  return 5 * Math.ceil(Number(((THROTTLE_SHARE * maxSpeed) / 5).toFixed(9)));
}

/** The band a set-up decoder's top speed is judged by, in scale km/h: from
 *  the car's maximum speed `maxSpeed` to 10% above `adjustTarget`, both
 *  edges included, the upper one to 0.1 km/h. */
export function band(maxSpeed: number): [number, number] {
  return [maxSpeed, Math.round(adjustTarget(maxSpeed) * 11) / 10];
}

/**
 * The verdict on a set-up decoder's top speed. `estimated` is the curve
 * row's, in mm/s; `maxSpeed` the car's maximum speed in scale km/h. No
 * estimate where there is none or no scale to put it in km/h. Within where
 * the estimate is in `band(maxSpeed)`; outside otherwise.
 */
export function verdict(estimated: number | null, maxSpeed: number, scale: Scale | null): Verdict {
  if (estimated === null || scale === null) return "no-estimate";
  const kmh = kmhOf(estimated, scale);
  const [low, high] = band(maxSpeed);
  const within = kmh >= low - ALLOWANCE_KMH && kmh <= high + ALLOWANCE_KMH;
  return within ? "within" : "outside";
}

/** The words for verdict `said` on a car whose maximum speed is `maxSpeed`. */
export function verdictWords(said: Verdict, maxSpeed: number): string {
  const [low, high] = band(maxSpeed);
  switch (said) {
    case "no-estimate":
      return "No pass since the top speed was last written. Run the locomotive.";
    case "within":
      return `Within ${low} to ${high} km/h.`;
    case "outside":
      return `Outside ${low} to ${high} km/h. Press Adjust top speed.`;
  }
}

/** Where the locomotive stands for a setup. */
export const SETUP_WHERE = "The locomotive stands on the programming track, and nothing else does.";
/** What a second setup costs. */
export const AGAIN_HINT = "Set up again starts the measurements again.";
/** Where the locomotive stands for an adjustment. */
export const ADJUST_WHERE = "The locomotive stands anywhere on the railroad, power on.";
/** What stands in place of Adjust top speed before setup. */
export const SET_UP_FIRST = "Set up the decoder first.";

/** What each action is, as a person reads it. */
const ACTION_WORDS: Record<DecoderAction, string> = {
  setup: "Setup on the programming track",
  adjust: "Adjustment on the main",
};

/** What the action is and how it stands. */
export function outcome(row: SetupRow): string {
  return `${ACTION_WORDS[row.action]}: ${row.state}`;
}

export const RECOGNISE = "Recognise it";
export const MAKE_HINT = "Recognise it reads the make off the decoder. Pick one where that fails.";
export const MAKES_UNSAID = "The list of makes has not arrived yet.";

/** Why Adjust top speed is disabled where the curve row gives no estimate:
 *  no pass since the top speed was last written. */
export const RUN_FIRST = "Run the locomotive first.";

/** Why the buttons are disabled while an action runs. */
export const BUSY = "A decoder action is running.";

/** Why the buttons are disabled where `curves` has no curve row for the
 *  address. */
export function notRunning(addr: string): string {
  return `The running railroad has no locomotive at address ${addr}.`;
}

/** The refusal of a CV write `make` lists under `never`, `null` where
 *  `make` is `null` or lists no entry for it. An entry lists the write where
 *  its `cv` is `cv` and its `value` is `null` or `value`. */
export function neverRefusal(make: ListedMake | null, cv: number, value: number): string | null {
  const entry = make?.never.find((write) => write.cv === cv && (write.value ?? value) === value);
  if (make === null || entry === undefined) return null;
  return entry.value === null
    ? `Not sent: ${make.name} refuses any write of CV ${cv}.`
    : `Not sent: ${make.name} refuses the value ${value} in CV ${cv}.`;
}

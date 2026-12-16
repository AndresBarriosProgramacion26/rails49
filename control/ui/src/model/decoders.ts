/**
 * Each decoder's status by address, as `curves` says it on the bus, and the
 * last answer to a CV request of this page (GLOSSARY.md, **Decoder**,
 * **Decoder setup**, **Speed curve**; #1777).
 *
 * The session hands it the `curve`, `setup`, `makes` and `cv_answered` events
 * whether or not a panel model is built, and the id of each CV request it
 * sends. It answers a snapshot, the same object until an event changes what
 * it says, and the stock view's decoder section reads one address's status
 * off it (`DecoderSnapshot.of`).
 *
 * It follows the bus: a cleared row removes its entry, and it empties nothing
 * by itself. `curves` clears its rows at every rebuild. It fetches nothing.
 *
 * No DOM.
 */

import { curveCleared, curveTop } from "./curve.js";
import { cvAnswer, type CvAnswer } from "./cv.js";
import {
  listedMakes,
  setupCleared,
  setupRow,
  type ListedMake,
  type SetupRow,
} from "./decoder-setup.js";
import { Ordering, type TraceEvent } from "./trace.js";

/** The events `Decoders` takes. */
export const DECODER_EVENTS: ReadonlySet<string> = new Set([
  "curve",
  "setup",
  "makes",
  "cv_answered",
]);

/** One address's decoder status. */
export interface DecoderStatus {
  /** The curve row's top speed in mm/s on the track, `null` where `curves`
   *  has published no row for the address. */
  readonly top: number | null;
  /** The curve row's highest speed measured in mm/s, `null` where there is
   *  no row or it gives none. */
  readonly measured: number | null;
  /** How many measurements the curve row says the curve was fitted from,
   *  `null` where there is no row or it gives no count. */
  readonly count: number | null;
  /** The curve row's estimated top speed in mm/s, `null` where there is no
   *  row or it gives none. */
  readonly estimated: number | null;
  /** How the last action on the decoder stands, `null` where it has had none
   *  since `curves` last built. */
  readonly setup: SetupRow | null;
  /** The decoder makes as the makes row lists them, `null` before the row is
   *  heard. The same for every address. */
  readonly makes: readonly ListedMake[] | null;
  /** Whether any decoder's action runs: `curves` runs one at a time. The
   *  same for every address. */
  readonly busy: boolean;
  /** The last answer to a CV request this page sent, `null` before one. The
   *  same for every address: the CV section takes it where its `id` is the
   *  one it waits for. */
  readonly cvAnswer: CvAnswer | null;
  /** How many times `curves` may have written the address's record: its
   *  top, highest speed measured, count or estimate changed, or its setup
   *  row said `done`. The decoder section reads the record again when it
   *  changes. */
  readonly writes: number;
}

/** The status of an address nothing has been said of, with nothing said of
 *  any. */
const NOTHING: DecoderStatus = {
  top: null,
  measured: null,
  count: null,
  estimated: null,
  setup: null,
  makes: null,
  busy: false,
  cvAnswer: null,
  writes: 0,
};

/** What `Decoders` says at one moment. */
export class DecoderSnapshot {
  constructor(
    private readonly statuses: ReadonlyMap<string, DecoderStatus>,
    private readonly rest: DecoderStatus,
  ) {}

  /** The status of the decoder at `addr`: the same object from one snapshot
   *  to the next while nothing in it changes. */
  of(addr: string): DecoderStatus {
    return this.statuses.get(addr) ?? this.rest;
  }
}

/** The snapshot that says nothing of any decoder. */
export const NO_DECODERS = new DecoderSnapshot(new Map(), NOTHING);

export class Decoders {
  /** What it says now. */
  snapshot: DecoderSnapshot = NO_DECODERS;

  /** address → top speed in mm/s, as its curve row last said. */
  private readonly curveTops = new Map<string, number>();
  /** address → highest speed measured in mm/s, where its row said one. */
  private readonly curveMeasured = new Map<string, number>();
  /** address → count of measurements, where its row said one. */
  private readonly curveCounts = new Map<string, number>();
  /** address → estimated top speed in mm/s, where its row said one. */
  private readonly curveEstimated = new Map<string, number>();
  /** address → its setup row. */
  private readonly setupRows = new Map<string, SetupRow>();
  private listedMakes: readonly ListedMake[] | null = null;
  /** The stamp held for each row, so an older one arriving late is not
   *  taken. */
  private readonly ordering = new Ordering();
  /** address → its count of record writes. Never set back. */
  private readonly written = new Map<string, number>();
  /** The ids of this page's CV requests not yet answered (`ask`). */
  private readonly asked = new Set<string>();
  /** The last answer to one of them. */
  private answer: CvAnswer | null = null;
  /** The statuses the snapshot answers, by address, and the one it answers
   *  for every other address. */
  private statuses = new Map<string, DecoderStatus>();
  private rest: DecoderStatus = NOTHING;

  /** A CV request of this page sent with `id`: its answer is taken. */
  ask(id: string): void {
    this.asked.add(id);
  }

  /** An event read off the bus. Any but the four it takes changes nothing,
   *  and so does a `cv_answered` that cannot be read, or whose id this page
   *  did not send or has had answered already. */
  apply(event: TraceEvent): void {
    if (event.event === "cv_answered") {
      const answer = cvAnswer(event);
      if (answer === null || !this.asked.delete(answer.id)) return;
      this.answer = answer;
      this.settle();
      return;
    }
    if (!DECODER_EVENTS.has(event.event) || !this.ordering.accepts(event)) return;
    if (event.event === "curve") this.curve(event);
    else if (event.event === "setup") this.setup(event);
    else this.listedMakes = listedMakes(event) ?? this.listedMakes;
    this.settle();
  }

  /** Every row and the makes forgotten, and the stamps: the session's
   *  connection is about to be replayed every retained row. The CV answer
   *  stays. Each address whose curve row goes counts a write. */
  reset(): void {
    for (const addr of this.curveTops.keys()) this.wrote(addr);
    this.curveTops.clear();
    this.curveMeasured.clear();
    this.curveCounts.clear();
    this.curveEstimated.clear();
    this.setupRows.clear();
    this.listedMakes = null;
    this.ordering.reset();
    this.settle();
  }

  /** Each address's top speed in mm/s, as its curve row last said. The
   *  throttle's lever runs to a train's (`model/throttle.ts`). */
  tops(): ReadonlyMap<string, number> {
    return this.curveTops;
  }

  /** Each address's highest speed measured in mm/s, where its curve row
   *  last said one. */
  measured(): ReadonlyMap<string, number> {
    return this.curveMeasured;
  }

  /** A `curve` event: a cleared row removes the address's values, one that
   *  does not read leaves them. */
  private curve(event: TraceEvent): void {
    const gone = curveCleared(event);
    if (gone !== null) {
      if (this.curveTops.has(gone)) this.wrote(gone);
      this.curveTops.delete(gone);
      this.curveMeasured.delete(gone);
      this.curveCounts.delete(gone);
      this.curveEstimated.delete(gone);
      return;
    }
    const read = curveTop(event);
    if (read === null) return;
    const { addr } = read;
    const was = this.curveOf(addr);
    this.curveTops.set(addr, read.top);
    held(this.curveMeasured, addr, read.measured);
    held(this.curveCounts, addr, read.measurements);
    held(this.curveEstimated, addr, read.estimated);
    const now = this.curveOf(addr);
    if (now.some((value, at) => value !== was[at])) this.wrote(addr);
  }

  /** The address's top, highest speed measured, count and estimate. */
  private curveOf(addr: string): (number | null)[] {
    return [this.curveTops, this.curveMeasured, this.curveCounts, this.curveEstimated].map(
      (values) => values.get(addr) ?? null,
    );
  }

  /** One more write counted for `addr`. */
  private wrote(addr: string): void {
    this.written.set(addr, (this.written.get(addr) ?? 0) + 1);
  }

  /** A `setup` event: a cleared row removes the address's row, one that
   *  does not read leaves it. */
  private setup(event: TraceEvent): void {
    const gone = setupCleared(event);
    if (gone !== null) {
      this.setupRows.delete(gone);
      return;
    }
    const read = setupRow(event);
    if (read === null) return;
    this.setupRows.set(read.addr, read);
    // `curves` writes the record at the end of an action that succeeded.
    if (read.state === "done") this.wrote(read.addr);
  }

  /** `snapshot` brought up to date, each status kept as the same object
   *  where nothing in it has changed. */
  private settle(): void {
    const busy = [...this.setupRows.values()].some(({ state }) => state === "running");
    const rest = kept(this.rest, {
      ...NOTHING,
      makes: this.listedMakes,
      busy,
      cvAnswer: this.answer,
    });
    const statuses = new Map<string, DecoderStatus>();
    for (const addr of new Set([...this.written.keys(), ...this.setupRows.keys()])) {
      const was = this.statuses.get(addr) ?? this.rest;
      const status = kept(was, {
        ...rest,
        top: this.curveTops.get(addr) ?? null,
        measured: this.curveMeasured.get(addr) ?? null,
        count: this.curveCounts.get(addr) ?? null,
        estimated: this.curveEstimated.get(addr) ?? null,
        setup: this.setupRows.get(addr) ?? null,
        writes: this.written.get(addr) ?? 0,
      });
      if (!same(status, rest)) statuses.set(addr, status);
    }
    const moved =
      rest !== this.rest ||
      statuses.size !== this.statuses.size ||
      [...statuses].some(([addr, status]) => this.statuses.get(addr) !== status);
    if (!moved) return;
    this.rest = rest;
    this.statuses = statuses;
    this.snapshot = new DecoderSnapshot(statuses, rest);
  }
}

/** `value` set for `addr`, or `addr` dropped where it is `null`. */
function held(map: Map<string, number>, addr: string, value: number | null): void {
  if (value === null) map.delete(addr);
  else map.set(addr, value);
}

/** `was` where it says the same as `now`, else `now`. */
function kept(was: DecoderStatus, now: DecoderStatus): DecoderStatus {
  return same(was, now) ? was : now;
}

/** Whether two statuses say the same thing, field by field. */
function same(was: DecoderStatus, now: DecoderStatus): boolean {
  return (
    was.top === now.top &&
    was.measured === now.measured &&
    was.count === now.count &&
    was.estimated === now.estimated &&
    was.setup === now.setup &&
    was.makes === now.makes &&
    was.busy === now.busy &&
    was.cvAnswer === now.cvAnswer &&
    was.writes === now.writes
  );
}

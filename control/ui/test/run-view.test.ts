/**
 * The run view's picture as the session answers it (`model/run.ts`, #1779),
 * driven by the broker double with nothing mounted, as `session.test.ts`
 * drives the session: the overlay, the roster rows, the request rows, the
 * timetable and the lines taken off, and where the page has joined no
 * railroad or the railroad is not built.
 */

import { beforeEach, describe, expect, it } from "vitest";

import type { Drawing } from "../src/model/drawing.js";
import { Session, type Client } from "../src/model/session.js";
import type { Explained, Layout, Review } from "../src/model/store.js";
import { Broker, DERIVES, RAILROAD, STOCK, stored } from "./support/session.js";
import { CLEAN } from "./support/shell.js";

const URL = "ws://localhost:5173/mqtt";

const ALLOCATION = "tc49/dispatch/state/allocation";
const TIMETABLE = "tc49/schedule/state/timetable";
const UNFIT = "tc49/dispatch/state/unfit";
const TAKEN = "tc49/layout/state/taken";
const REFUSED = "tc49/dispatch/placement_refused";
const FACING = "tc49/schedule/state/facing";
const UNKNOWN_SENSORS = "tc49/layout/state/unknown_sensors";
const OVERDUE = "tc49/layout/state/overdue";
const SETTINGS = "tc49/layout/state/settings";

/** The timetable `evening`, starting `goods` in `a` and `shunter` in `b`. */
const EVENING = {
  timetable: "evening",
  phase: "starting",
  record: false,
  start: "06:00",
  repeat: "1d00:00",
  trains: {
    goods: { at: "a", facing: "A-to-B" },
    shunter: { at: "b", facing: "A-to-B" },
  },
  positioning: [],
  entries: [],
};

/** `goods` standing in `a`. */
const GOODS_IN_A = {
  trains: { goods: "a" },
  occupied: { goods: ["a"] },
  locks: { a: "goods" },
  requests: [],
};

/** A session over the broker double, and the broker. The app hands the
 *  documents back as soon as the row names a railroad, as a store that
 *  answers at once does: the toy railroad's unless `drawing` and `review`
 *  say otherwise. */
function standing(
  drawing: (railroad: string) => Drawing = stored,
  review: Review = DERIVES,
): { session: Session; broker: Broker } {
  const session: Session = new Session(URL, (url): Client => new Broker(url), {
    notify: () => {},
    named: (railroad) => {
      if (railroad === "") session.documents(null, null, {});
      else session.documents(drawing(railroad), review, STOCK);
    },
    rebuilt: () => {},
  });
  return { session, broker: Broker.last! };
}

/** A session joined to the toy railroad, the row saying whether it was
 *  built. */
function joined(built = true): { session: Session; broker: Broker } {
  const stood = standing();
  stood.broker.retains(RAILROAD, { name: "toy", at: 5, built });
  stood.broker.opens();
  return stood;
}

beforeEach(() => {
  Broker.last = null;
  Broker.opened = [];
});

describe("the overlay", () => {
  it("stands a train the dispatcher's picture places in its block", () => {
    const { session, broker } = joined();
    broker.says(ALLOCATION, GOODS_IN_A);

    const overlay = session.run.overlay!;
    expect(overlay.blocks.get("a")).toMatchObject({ state: "occupied", named: "goods" });
    expect(overlay.locomotives).toEqual(new Map([["goods", "BR 218"]]));
  });

  /** The picture the last frame left stays on screen once the broker has
   *  gone, with no train's photo or colour: the page has left the session
   *  and holds none of its trains. */
  it("stays once the broker has gone, with no trains read", () => {
    const { session, broker } = joined();
    broker.says(ALLOCATION, GOODS_IN_A);
    broker.closes();

    const overlay = session.run.overlay!;
    expect(overlay.blocks.get("a")).toMatchObject({ state: "occupied", named: "goods" });
    expect(overlay.locomotives).toEqual(new Map());
    expect(overlay.colours).toEqual(new Map());
  });

  /**
   * A route the run holds: the wires its way runs over, in the claim that
   * holds them (#140, #142). The toy railroad has no connection to light, so
   * this one has: two blocks through a turnout, and a third off its diverging
   * road owning a wire the way does not run over.
   */
  it("lights a locked route's wires, and no other", () => {
    const YARD: Drawing = {
      drawing: "yard",
      symbols: {
        a: { kind: "block", at: [0, 0], length: 1000 },
        sw: { kind: "turnout", at: [7, 0] },
        b: { kind: "block", at: [10, 0], length: 1000 },
        north: { kind: "block", at: [10, 3], length: 1000 },
      },
      wires: [
        ["a.B", "sw.toe"],
        ["sw.diverging", "north.A"],
        ["sw.straight", "b.A"],
      ],
    };
    const LAYOUT: Layout = {
      layout: "yard",
      blocks: { a: { length: 1000 }, b: { length: 1000 }, north: { length: 1000 } },
      connections: { c: { transits: { t: ["a.B", "b.A"] } } },
    };
    const EXPLAIN: Explained = {
      layout: "yard",
      connections: {
        c: {
          transits: { t: { ends: ["a.B", "b.A"], way: [["sw", "straight"]] } },
          exclusive: [],
        },
      },
    };
    const { session, broker } = standing(() => structuredClone(YARD), {
      ...CLEAN,
      layout: LAYOUT,
      explain: EXPLAIN,
    });
    broker.retains(RAILROAD, { name: "yard", built: true });
    broker.opens();
    broker.says(ALLOCATION, { ...GOODS_IN_A, locks: { a: "goods", "c.t": "goods" } });

    expect(session.run.overlay!.lit.wires).toEqual(
      new Map([
        ["a.B sw.toe", { claim: "locked", train: "goods" }],
        ["b.A sw.straight", { claim: "locked", train: "goods" }],
      ]),
    );
  });

  /** Either kind of listed sensor marks its block, and the mark goes with
   *  the row (#1153). */
  it.each([true, false])("marks a block with a sensor not reporting, reported %s", (reported) => {
    const { session, broker } = joined();
    broker.says(UNKNOWN_SENSORS, { sensors: [{ sensor: "a.A", reason: "no report", reported }] });
    const marked = () =>
      [...session.run.overlay!.blocks].filter(([, view]) => view.unknownSensor).map(([b]) => b);
    expect(marked()).toEqual(["a"]);

    broker.says(UNKNOWN_SENSORS, { sensors: [] });
    expect(marked()).toEqual([]);
  });

  /** Running without sensors the mark is a fault the owner already knows
   *  about, and what each sensor reads is still there to be checked as it is
   *  installed (#1322). */
  it("marks no block while the railroad runs without sensors, and reads its sensors", () => {
    const { session, broker } = joined();
    broker.says(UNKNOWN_SENSORS, {
      sensors: [{ sensor: "a.A", reason: "no report", reported: true }],
    });
    broker.says("tc49/layout/sensor", { addr: "a.A", occupancy: "occupied" });
    const detected = session.run.overlay!.detected;
    expect(detected).toEqual(new Map([["a.A", "occupied"]]));

    broker.says(SETTINGS, { at: 1, without_sensors: true });
    expect(session.run.overlay!.blocks.get("a")!.unknownSensor).toBeUndefined();
    expect(session.run.overlay!.detected).toEqual(detected);

    broker.says(SETTINGS, { at: 2, without_sensors: false });
    expect(session.run.overlay!.blocks.get("a")!.unknownSensor).toBe(true);
  });

  /** A train `layout` stopped for not arriving (#1192): marked in the block
   *  that names it, and in no other, until the row drops it. */
  it("marks the block of a train overdue", () => {
    const { session, broker } = joined();
    broker.says(ALLOCATION, GOODS_IN_A);
    broker.says(OVERDUE, {
      trains: [{ train: "goods", into: "b", reason: "no arrival for 60 s" }],
    });
    const overdue = () =>
      [...session.run.overlay!.blocks].filter(([, view]) => view.overdue).map(([b]) => b);
    expect(overdue()).toEqual(["a"]);

    broker.says(OVERDUE, { trains: [] });
    expect(overdue()).toEqual([]);
  });

  /** #1442: in either driving mode, until a release. */
  it("marks the block of a train a throttle holds", () => {
    const { session, broker } = joined();
    broker.says(ALLOCATION, GOODS_IN_A);
    const taken = () =>
      [...session.run.overlay!.blocks].filter(([, view]) => view.taken).map(([b]) => b);
    for (const driving of ["manual", "automatic"]) {
      broker.says("tc49/layout/state/driving", { driving });
      broker.says(TAKEN, { taken: { goods: "another-page" } });
      expect(taken()).toEqual(["a"]);
      broker.says(TAKEN, { taken: {} });
      expect(taken()).toEqual([]);
    }
  });

  it("is null with no drawing", () => {
    const { session } = joined();
    session.documents(null, null, STOCK);

    expect(session.run.overlay).toBeNull();
  });

  it("is null before a railroad is named", () => {
    const { session, broker } = standing();
    broker.opens();

    expect(session.run.overlay).toBeNull();
  });
});

/** The lists in the pane and the lines taken off are the run's while a
 *  session is joined to a railroad that was built, and so is a gesture from
 *  them. */
describe("what is live", () => {
  /** A joined toy railroad with `goods` in `a` asking for `b`, a timetable
   *  loaded and a train a rebuild took off. */
  function busy(built = true): { session: Session; broker: Broker } {
    const stood = joined(built);
    stood.broker.says(ALLOCATION, {
      ...GOODS_IN_A,
      requests: [{ id: "g1", train: "goods", depart: "a.B", dest: ["b.A"] }],
    });
    stood.broker.says(TIMETABLE, EVENING);
    stood.broker.says(UNFIT, { trains: [{ train: "ore", block: "S3", why: "gone" }] });
    return stood;
  }

  it("is all of it on a railroad joined and built", () => {
    const run = busy().session.run;

    expect(run.live).toBe(true);
    expect(run.requests.map(({ id }) => id)).toEqual(["g1"]);
    expect(run.timetable?.name).toBe("evening");
    expect(run.takenOff).toEqual(["ore: block S3 is gone"]);
  });

  /** #1442. */
  it("marks a request whose train a throttle holds", () => {
    const { session, broker } = busy();
    broker.says(TAKEN, { taken: { goods: "another-page" } });

    expect(session.run.requests.map(({ id, taken }) => [id, taken])).toEqual([["g1", true]]);
  });

  it("is none of it on a railroad not built", () => {
    const run = busy(false).session.run;

    expect(run).toMatchObject({ live: false, requests: [], timetable: null, takenOff: [] });
  });

  it("is none of it once the broker has gone", () => {
    const { session, broker } = busy();
    broker.closes();

    expect(session.run).toMatchObject({
      live: false,
      requests: [],
      timetable: null,
      takenOff: [],
    });
  });
});

/** The apps built nothing from the railroad's saved drawing, so there is no
 *  run to paint: the drawing is drawn grey, with no trains (ADR-0085,
 *  decision 4). The panel model the page's own review built is there all the
 *  same. */
describe("a railroad not built", () => {
  it("is unbuilt, with no overlay", () => {
    const { session, broker } = joined(false);
    broker.says(ALLOCATION, GOODS_IN_A);

    expect(session.panel).not.toBeNull();
    expect(session.run.unbuilt).toBe(true);
    expect(session.run.overlay).toBeNull();
  });

  it("has its overlay once it is built", () => {
    const { session, broker } = joined(false);
    broker.says(ALLOCATION, GOODS_IN_A);
    broker.says(RAILROAD, { name: "toy", at: 6, built: true });

    expect(session.run.unbuilt).toBe(false);
    expect(session.run.overlay!.blocks.get("a")).toMatchObject({ named: "goods" });
  });
});

/** #709: the trains a rebuild under the same name took off, one line each,
 *  for as long as the dispatcher lists them. */
describe("the lines taken off", () => {
  it("say one line per listed train, and why", () => {
    const { session, broker } = joined();
    broker.says(UNFIT, {
      trains: [
        { train: "ore", block: "S3", why: "gone" },
        { train: "t1", block: "b", why: "gone" },
      ],
    });

    expect(session.run.takenOff).toEqual(["ore: block S3 is gone", "t1: block b is gone"]);
  });

  it("drop a train's line when the list is republished without it", () => {
    const { session, broker } = joined();
    broker.says(UNFIT, { trains: [{ train: "ore", block: "S3", why: "gone" }] });
    broker.says(UNFIT, { trains: [] });

    expect(session.run.takenOff).toEqual([]);
  });
});

/** What the request list in the pane is handed besides its rows. */
describe("the request list", () => {
  it("names the railroad's blocks", () => {
    const { session } = joined();
    expect(session.run.blocks).toEqual(["a", "b"]);
  });

  /** A request may be marked arrived by hand while the railroad runs
   *  without sensors (#1322). */
  it("takes an arrival while the railroad runs without sensors", () => {
    const { session, broker } = joined();
    expect(session.run.arrivable).toBe(false);

    broker.says(SETTINGS, { at: 1, without_sensors: true });
    expect(session.run.arrivable).toBe(true);
  });

  it("has neither with no panel model", () => {
    const { session, broker } = standing();
    broker.opens();
    expect(session.run).toMatchObject({ blocks: [], arrivable: false });
  });
});

/** The roster pane's rows: every train the railroad owns, from the trains
 *  read, marked with where the run has it, from the bus (ADR-0010,
 *  ADR-0039). */
describe("the roster rows", () => {
  /** Each row's train and where the run has it. */
  function where(session: Session): [string, string | null, boolean][] {
    return session.run.roster.map(({ train, block, placed }) => [train, block, placed]);
  }

  it("list the whole roster, marking which trains the run has", () => {
    const { session, broker } = joined();
    expect(where(session)).toEqual([
      ["goods", null, false],
      ["shunter", null, false],
    ]);

    broker.says(ALLOCATION, GOODS_IN_A);

    expect(where(session)).toEqual([
      ["goods", "a", true],
      ["shunter", null, false],
    ]);
  });

  it("each train's colour from the trains read", () => {
    const { session } = joined();
    expect(session.run.colours).toEqual(
      new Map([
        ["goods", "orange"],
        ["shunter", "orange"],
      ]),
    );
  });

  /** The loaded railroad is the session (#171), so another named is how a
   *  session ends, and where the last one's trains stood goes with it. */
  it("forget where the last railroad's trains stood when another is loaded", () => {
    const { session, broker } = joined();
    broker.says(ALLOCATION, GOODS_IN_A);

    broker.says(RAILROAD, { name: "other", at: 6, built: true });

    expect(where(session)).toEqual([
      ["goods", null, false],
      ["shunter", null, false],
    ]);
  });

  it("are none before a railroad is named, and none once the broker has gone", () => {
    const { session, broker } = standing();
    broker.opens();
    expect(session.run.roster).toEqual([]);
    expect(session.run.colours).toEqual(new Map());

    broker.retains(RAILROAD, { name: "toy", built: true });
    broker.says(RAILROAD, { name: "toy", built: true });
    broker.says(ALLOCATION, GOODS_IN_A);
    broker.closes();
    expect(session.run.roster).toEqual([]);
    expect(session.run.colours).toEqual(new Map());
  });

  /** Listed on a railroad not built, where the panel model stands, and not
   *  live: no row may be picked up. */
  it("are listed on a railroad not built, and are not live", () => {
    const { session, broker } = joined(false);
    broker.says(ALLOCATION, GOODS_IN_A);

    expect(where(session)).toEqual([
      ["goods", "a", true],
      ["shunter", null, false],
    ]);
    expect(session.run.live).toBe(false);
  });

  /** #1442. */
  it("mark a train a throttle holds", () => {
    const { session, broker } = joined();
    broker.says(ALLOCATION, GOODS_IN_A);
    broker.says(TAKEN, { taken: { goods: "another-page" } });

    expect(session.run.roster.map(({ train, taken }) => [train, taken])).toEqual([
      ["goods", true],
      ["shunter", undefined],
    ]);
  });
});

/**
 * Why a placement was refused (ADR-0092 decision 3, #1011). The dispatcher
 * answers a placement it does not accept on `placement_refused`, and the row
 * says it until the train is placed or removed, or the row is picked up to
 * try again.
 */
describe("a placement refused", () => {
  /** What the row of `train` says it was refused, `undefined` for nothing. */
  function refused(session: Session, train: string): string | undefined {
    return session.run.roster.find((row) => row.train === train)!.refused;
  }

  it("is said on that train's row", () => {
    const { session, broker } = joined();

    broker.says(REFUSED, { train: "shunter", block: "b", reason: "not_free" });

    expect(refused(session, "shunter")).toBe("b is not free");
    expect(refused(session, "goods")).toBeUndefined();
  });

  it("goes once the train is placed", () => {
    const { session, broker } = joined();
    broker.says(REFUSED, { train: "shunter", block: "b", reason: "not_free" });

    broker.says("tc49/dispatch/train_placed", { train: "shunter", block: "a" });
    broker.says(ALLOCATION, {
      trains: { shunter: "a" },
      occupied: { shunter: ["a"] },
      locks: { a: "shunter" },
      requests: [],
    });

    const row = session.run.roster.find(({ train }) => train === "shunter")!;
    expect(row.refused).toBeUndefined();
    expect(row.block).toBe("a");
  });

  it("goes once the train is removed", () => {
    const { session, broker } = joined();
    broker.says(REFUSED, { train: "goods", block: "b", reason: "unknown_block" });

    broker.says("tc49/dispatch/train_removed", { train: "goods" });

    expect(refused(session, "goods")).toBeUndefined();
  });

  it("goes when the row is picked up again", () => {
    const { session, broker } = joined();
    broker.says(REFUSED, { train: "shunter", block: null, reason: "unknown_train" });
    expect(refused(session, "shunter")).toBe("not on the roster");

    session.picked("shunter");

    expect(refused(session, "shunter")).toBeUndefined();
  });
});

/**
 * The Start column (#1357, #1392): the loaded timetable read against where
 * the run has each train. The cells are `model/timetable.ts`'s.
 */
describe("the Start column", () => {
  /** Each row's train and the state of its start cell. */
  function noted(session: Session): [string, string | undefined][] {
    return session.run.roster.map(({ train, start }) => [train, start?.state]);
  }

  /** The block is the dispatcher's allocation. The facing does not count:
   *  the scheduler turns a train in its start block (#1509). */
  it("reads the loaded timetable against the allocation, whichever way the train faces", () => {
    const { session, broker } = joined();
    broker.says(TIMETABLE, EVENING);
    expect(session.run.startColumn).toBe(true);
    expect(noted(session)).toEqual([
      ["goods", "missed"],
      ["shunter", "missed"],
    ]);

    broker.says(ALLOCATION, GOODS_IN_A);
    broker.says(FACING, { facing: { goods: "a.B-to-A" }, leading: { goods: "head" } });
    expect(noted(session)).toEqual([
      ["goods", "met"],
      ["shunter", "missed"],
    ]);

    broker.says(FACING, { facing: { goods: "a.A-to-B" }, leading: { goods: "head" } });
    expect(noted(session)).toEqual([
      ["goods", "met"],
      ["shunter", "missed"],
    ]);

    broker.says(ALLOCATION, {
      trains: { goods: "b" },
      occupied: { goods: ["b"] },
      locks: { b: "goods" },
      requests: [],
    });
    expect(noted(session)).toEqual([
      ["goods", "missed"],
      ["shunter", "missed"],
    ]);
  });

  it("is not drawn with no timetable loaded", () => {
    const { session } = joined();
    expect(session.run.startColumn).toBe(false);
    expect(noted(session)).toEqual([
      ["goods", undefined],
      ["shunter", undefined],
    ]);
  });

  /** Stopped with `goods` in `b`: its cell names `b`, and `shunter`, which
   *  `stop.trains` does not name, has none (#1676). */
  it("is drawn while stopped, naming the block stop.trains gives", () => {
    const { session, broker } = joined();
    broker.says(TIMETABLE, {
      ...EVENING,
      phase: "stopped",
      stop: { at: "07:30", trains: { goods: { at: "b", facing: "B-to-A" } } },
    });
    broker.says(ALLOCATION, {
      trains: { goods: "b", shunter: "c" },
      occupied: { goods: ["b"], shunter: ["c"] },
      locks: { b: "goods", c: "shunter" },
      requests: [],
    });
    expect(session.run.startColumn).toBe(true);
    expect(session.run.roster.map(({ start }) => start)).toEqual([
      { block: "b", state: "met" },
      undefined,
    ]);

    broker.says(ALLOCATION, GOODS_IN_A);
    expect(noted(session)).toEqual([
      ["goods", "missed"],
      ["shunter", undefined],
    ]);
  });

  it("is not drawn once the timetable runs", () => {
    const { session, broker } = joined();
    broker.says(TIMETABLE, { ...EVENING, phase: "running" });
    expect(session.run.startColumn).toBe(false);
    expect(noted(session)).toEqual([
      ["goods", undefined],
      ["shunter", undefined],
    ]);
  });
});

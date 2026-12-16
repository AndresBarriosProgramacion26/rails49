/**
 * What the throttle is handed: which throttle holds each train, whether it
 * has a move outstanding, which way it points,
 * what it is reading and what is in front of it (ui/THROTTLE.md, #207).
 *
 * No DOM. The three readings the panel model grew for this view are driven
 * the way every other one is — bus payloads in, an answer out — and `cabs`
 * puts them beside the railroad's roster.
 */

import { describe, expect, it } from "vitest";

import { Decoders } from "../src/model/decoders.js";
import type { Wire } from "../src/model/drawing.js";
import { Panel } from "../src/model/panel.js";
import { settingsOf, type Scale } from "../src/model/settings.js";
import type { Explained, Layout, TrainDoc } from "../src/model/store.js";
import { cabs, driveRefusal } from "../src/model/throttle.js";
import type { TraceEvent } from "../src/model/trace.js";
import { trainDoc } from "./support/trains.js";

/** Two blocks joined by one transit: enough for a train to stand, face an
 *  end, be granted a route and have a block ahead of it. */
const LAYOUT: Layout = {
  layout: "toy",
  blocks: { a: { length: 1000 }, b: { length: 1000 } },
  connections: { j: { transits: { over: ["a.B", "b.A"] } } },
};

const EXPLAIN: Explained = {
  layout: "toy",
  connections: {
    j: { transits: { over: { ends: ["a.B", "b.A"], way: [["p1", ""]] } }, exclusive: [] },
  },
};

const WIRES: Wire[] = [
  ["a.B", "p1.P"],
  ["p1.P", "b.A"],
];

function panel(): Panel {
  return new Panel(LAYOUT, EXPLAIN, WIRES);
}

function feed(model: Panel, ...events: Partial<TraceEvent>[]): void {
  for (const event of events) model.apply({ event: "?", ...event } as TraceEvent);
}

/** A train standing in `a`, facing B, as a run opens with it. */
function standing(model: Panel): void {
  feed(
    model,
    { event: "lock_granted", train: "t1", resources: ["a"] },
    {
      event: "allocation",
      trains: { t1: "a" },
      occupied: { t1: ["a"] },
      locks: { a: "t1" },
      requests: [],
    },
    { event: "facing", facing: { t1: "a.A-to-B" }, leading: { t1: "head" } },
  );
}

/** Two throttles' ids: a cab names whichever holds the train, and compares
 *  neither with a panel's own (ADR-0089). */
const HERE = "th-here";
const ELSEWHERE = "th-elsewhere";

/** What the model and the decoders answer, put together the way the session
 *  does. */
function drive(
  model: Panel,
  stock: Record<string, TrainDoc> = {},
  scale: Scale | null = null,
  decoders = new Decoders(),
) {
  const placed = model.placed();
  return cabs({
    placed,
    taken: model.taken(),
    functions: model.functions(),
    noses: model.noses(),
    aspects: model.aspects(),
    ahead: model.ahead(),
    speeds: model.speeds(),
    stock,
    tops: decoders.tops(),
    measured: decoders.measured(),
    scale,
  });
}

describe("who holds a train", () => {
  /** A train the map does not name, no throttle holds (BUS.md). */
  it("reads every train as held by nobody before anything has said", () => {
    const model = panel();
    standing(model);
    expect(drive(model)[0]).toMatchObject({ train: "t1", holder: null });
  });

  it("names the throttle state/taken names for the train", () => {
    for (const holder of [HERE, ELSEWHERE]) {
      const model = panel();
      standing(model);
      feed(model, { event: "taken", taken: { t1: holder } });
      expect(model.taken().get("t1")).toBe(holder);
      expect(drive(model)[0]).toMatchObject({ holder });
    }
  });

  /** Last value wins, so a train the map stops naming is released. */
  it("releases a train the map stops naming", () => {
    const model = panel();
    standing(model);
    feed(model, { event: "taken", taken: { t1: HERE } }, { event: "taken", taken: {} });
    expect(drive(model)[0]).toMatchObject({ holder: null });
  });

  /** Read an entry at a time: an unreadable entry leaves its train held by
   *  nobody, and an unreadable payload holds nothing (BUS.md). */
  it("holds nothing for an entry or a payload it cannot read", () => {
    const model = panel();
    standing(model);
    feed(model, { event: "taken", taken: { t1: HERE } }, { event: "taken", taken: { t1: 7 } });
    expect(drive(model)[0]).toMatchObject({ holder: null });
    feed(model, { event: "taken", taken: { t1: HERE } }, { event: "taken", taken: "t1" });
    expect(model.taken().size).toBe(0);
  });

  it("forgets who held what when the page starts over", () => {
    const model = panel();
    standing(model);
    feed(model, { event: "taken", taken: { t1: HERE } });
    model.reset();
    expect(model.taken().size).toBe(0);
  });
});

describe("what the train faces", () => {
  /** The scheduler's facing, in the form the aspects are keyed by: the end
   *  the train would depart through nose-first (GLOSSARY.md, **Facing**). */
  it("names the end the train points at", () => {
    const model = panel();
    standing(model);
    expect(drive(model)[0]).toMatchObject({ nose: "a.B" });
  });

  it("shows the aspect at that end and no other", () => {
    const model = panel();
    standing(model);
    feed(model, { event: "aspects", aspects: { "a.B": "caution", "a.A": "clear" } });
    expect(drive(model)[0]).toMatchObject({ aspect: "caution" });
  });

  /** Run tail first, the train leaves by the block's other end, and reads
   *  the signal there: the view shows whichever the reverser points at. */
  it("carries the aspect at the block's other end as well", () => {
    const model = panel();
    standing(model);
    feed(model, { event: "aspects", aspects: { "a.B": "caution", "a.A": "clear" } });
    expect(drive(model)[0]).toMatchObject({ aspect: "caution", tailAspect: "clear" });
  });

  /** An end that leads nowhere carries no signal and the dispatcher names
   *  none, so there is nothing to read rather than a dark lamp. */
  it("shows no aspect where none has been named", () => {
    const model = panel();
    standing(model);
    expect(drive(model)[0]).toMatchObject({ aspect: null });
  });

  it("has no facing for a train the scheduler has not said one for", () => {
    const model = panel();
    feed(
      model,
      { event: "lock_granted", train: "t1", resources: ["a"] },
      {
        event: "allocation",
        trains: { t1: "a" },
        occupied: { t1: ["a"] },
        locks: { a: "t1" },
        requests: [],
      },
    );
    expect(drive(model)[0]).toMatchObject({ nose: null, aspect: null, tailAspect: null });
  });
});

describe("the road in front", () => {
  it("has nothing ahead of a train with no committed route", () => {
    const model = panel();
    standing(model);
    expect(drive(model)[0]).toMatchObject({ ahead: [] });
  });

  /** Two of the words the picture lights a route in: locked where the
   *  dispatcher holds the lock and the train may move, committed where it
   *  does not (ui/PANEL.md). */
  it("lists the route's blocks past the one the train stands in", () => {
    const model = panel();
    standing(model);
    feed(
      model,
      { event: "request_submitted", id: "r1", train: "t1", depart: "a.B", dest: ["b.A"] },
      { event: "route_chosen", id: "r1", route: ["a", "j.over", "b"] },
    );
    expect(drive(model)[0]!.ahead).toEqual([{ block: "b", claim: "committed" }]);
  });

  it("says which of them the dispatcher has locked", () => {
    const model = panel();
    standing(model);
    feed(
      model,
      { event: "request_submitted", id: "r1", train: "t1", depart: "a.B", dest: ["b.A"] },
      { event: "route_chosen", id: "r1", route: ["a", "j.over", "b"] },
      { event: "lock_granted", train: "t1", resources: ["j.over", "b"] },
    );
    expect(drive(model)[0]!.ahead).toEqual([{ block: "b", claim: "locked" }]);
  });
});

describe("a request in flight", () => {
  /** Turning a train round is the scheduler's, composed in the run view's
   *  menu, which reads a request in flight off the run's picture itself: a
   *  throttle has no Turn around, so a cab does not carry it (#968). */
  it("is not a cab's", () => {
    const model = panel();
    standing(model);
    feed(model, {
      event: "request_submitted",
      id: "r1",
      train: "t1",
      depart: "a.B",
      dest: ["b.A"],
    });
    expect(drive(model)[0]).not.toHaveProperty("inFlight");
  });
});

describe("the trains there are to drive", () => {
  /** A throttle moves a train that is on the layout; a train off it has
   *  nothing to move (ADR-0039), and placing one is the run view's pane. */
  it("offers the trains the railroad has placed and no others", () => {
    const model = panel();
    standing(model);
    expect(drive(model, { t1: trainDoc(400), spare: trainDoc(200) }).map((cab) => cab.train)).toEqual([
      "t1",
    ]);
  });

  it("offers a crossing train, which stands in no block", () => {
    const model = panel();
    standing(model);
    feed(model, {
      event: "allocation",
      trains: { t1: "a" },
      crossing: { t1: "j.over" },
      occupied: { t1: ["a", "j.over"] },
      locks: { a: "t1" },
      requests: [],
    });
    expect(drive(model)[0]).toMatchObject({ train: "t1", block: null });
  });

  it("orders them by name, so the list does not reshuffle as the railroad moves", () => {
    const model = panel();
    feed(model, {
      event: "allocation",
      trains: { zulu: "a", alpha: "b" },
      occupied: { zulu: ["a"], alpha: ["b"] },
      locks: {},
      requests: [],
    });
    expect(drive(model).map((cab) => cab.train)).toEqual(["alpha", "zulu"]);
  });
});

describe("what a person can switch", () => {
  it("hands over the functions the roster gives the train, by name", () => {
    const model = panel();
    standing(model);
    const stock = {
      t1: trainDoc(400, {
        functions: [
          { name: "headlights", mode: "latching" },
          { name: "vacuum", mode: "latching" },
        ],
      }),
    };
    expect(drive(model, stock)[0]!.functions).toEqual([
      { name: "headlights", mode: "latching", on: false },
      { name: "vacuum", mode: "latching", on: false },
    ]);
  });

  it("carries each function's mode", () => {
    const model = panel();
    standing(model);
    const stock = {
      t1: trainDoc(400, {
        functions: [
          { name: "horn", mode: "momentary" },
          { name: "headlights", mode: "latching" },
        ],
      }),
    };
    expect(drive(model, stock)[0]!.functions.map(({ name, mode }) => [name, mode])).toEqual([
      ["horn", "momentary"],
      ["headlights", "latching"],
    ]);
  });

  /** Most of the stock a railroad owns declares none, and a train the
   *  picture has and the roster does not is the other way to have none. */
  it("has none where the cars declare none, and none for a train off the roster", () => {
    const model = panel();
    standing(model);
    expect(drive(model, { t1: trainDoc(400) })[0]!.functions).toEqual([]);
    expect(drive(model)[0]!.functions).toEqual([]);
  });
});

describe("which functions are on", () => {
  const STOCK = {
    t1: trainDoc(400, {
      functions: [
        { name: "headlights", mode: "latching" },
        { name: "vacuum", mode: "latching" },
      ],
    }),
  };

  function on(model: Panel): Record<string, boolean> {
    return Object.fromEntries(drive(model, STOCK)[0]!.functions.map(({ name, on }) => [name, on]));
  }

  /** `layout` says which are on (#849), and the cab reads it: a name the row
   *  gives as on reads on, one it gives as off or does not name reads off. */
  it("reads on what state/functions gives as on for the train", () => {
    const model = panel();
    standing(model);
    feed(model, { event: "functions", functions: { t1: { headlights: true } } });
    expect(on(model)).toEqual({ headlights: true, vacuum: false });
    feed(model, { event: "functions", functions: { t1: { headlights: false, vacuum: true } } });
    expect(on(model)).toEqual({ headlights: false, vacuum: true });
  });

  it("reads off a function the row does not name, and one named for another train", () => {
    const model = panel();
    standing(model);
    feed(model, { event: "functions", functions: { t2: { headlights: true } } });
    expect(on(model)).toEqual({ headlights: false, vacuum: false });
  });

  it("reads everything off before the row is heard", () => {
    const model = panel();
    standing(model);
    expect(on(model)).toEqual({ headlights: false, vacuum: false });
  });

  /** Read an entry at a time, as `state/taken` is: what cannot be read is
   *  off, and the row replaces what the last one said. */
  it("reads off where the payload cannot be read", () => {
    const model = panel();
    standing(model);
    const on1 = { event: "functions", functions: { t1: { headlights: true, vacuum: true } } };
    for (const functions of ["t1", ["t1"], null, { t1: "headlights" }, { t1: [true] }]) {
      feed(model, on1, { event: "functions", functions });
      expect(on(model)).toEqual({ headlights: false, vacuum: false });
    }
    feed(model, on1, { event: "functions" });
    expect(on(model)).toEqual({ headlights: false, vacuum: false });
    feed(model, on1, { event: "functions", functions: { t1: { headlights: "on", vacuum: 1 } } });
    expect(on(model)).toEqual({ headlights: false, vacuum: false });
  });

  it("is forgotten on a reset", () => {
    const model = panel();
    standing(model);
    feed(model, { event: "functions", functions: { t1: { headlights: true } } });
    model.reset();
    expect(model.functions().size).toBe(0);
  });
});

/** What the throttle draws the train as: the model of its first locomotive,
 *  from the roster route (#866). */
describe("the train's picture", () => {
  it("is the trains route's locomotive", () => {
    const model = panel();
    standing(model);
    const stock = { t1: trainDoc(400, { locomotive: "BR 218" }) };
    expect(drive(model, stock)[0]!.locomotive).toBe("BR 218");
  });

  /** A train the picture has and the roster does not has no roster entry at
   *  all. */
  it("is null where the route says null, or the roster lacks the train", () => {
    const model = panel();
    standing(model);
    expect(drive(model, { t1: trainDoc(400, { locomotive: null }) })[0]!.locomotive).toBeNull();
    expect(drive(model)[0]!.locomotive).toBeNull();
  });
});

/** What the throttle shows a person to copy onto another throttle (#1033). */
describe("the train's addresses", () => {
  it("are the trains route's, head first", () => {
    const model = panel();
    standing(model);
    const stock = { t1: trainDoc(400, { addresses: ["12", "47"] }) };
    expect(drive(model, stock)[0]!.addresses).toEqual(["12", "47"]);
  });

  it("are none where the route names none or the roster lacks the train", () => {
    const model = panel();
    standing(model);
    expect(drive(model, { t1: trainDoc(400) })[0]!.addresses).toEqual([]);
    expect(drive(model)[0]!.addresses).toEqual([]);
  });
});

/** How far the lever runs: the lower of the train's throttle maximum and
 *  the lowest top speed of the curve rows for its addresses, in whole km/h
 *  at the scale `state/settings` says (#1480, #1691, #1852). */
describe("the train's top speed", () => {
  // 120 km/h in N, as `tc49.lib.settings.mm_per_s` gives it.
  const TOP_120 = 208.33333333333334;
  const N = settingsOf({ scale: "N" }).scale;
  const stock = { t1: trainDoc(400, { addresses: ["12", "47"] }) };

  /** Decoders fed the curve rows `rows`. */
  function curves(...rows: Record<string, unknown>[]): Decoders {
    const decoders = new Decoders();
    for (const row of rows) decoders.apply({ event: "curve", ...row });
    return decoders;
  }

  it("is the assumed 250 km/h before any curve row", () => {
    const model = panel();
    standing(model);
    expect(drive(model, stock, N)[0]!.top).toBe(250);
  });

  it("is a curve row's top for one of its addresses", () => {
    const model = panel();
    standing(model);
    const decoders = curves({ addr: "47", top: TOP_120 });
    expect(drive(model, stock, N, decoders)[0]!.top).toBe(120);
  });

  it("is left by a row for another address", () => {
    const model = panel();
    standing(model);
    const decoders = curves({ addr: "48", top: TOP_120 });
    expect(drive(model, stock, N, decoders)[0]!.top).toBe(250);
  });

  it("is a row that cannot be read dropped, the one held standing", () => {
    const model = panel();
    standing(model);
    const decoders = curves({ addr: "47", top: TOP_120 }, { addr: "47" });
    expect(drive(model, stock, N, decoders)[0]!.top).toBe(120);
  });

  it("is 250 again once its address's row is cleared", () => {
    const model = panel();
    standing(model);
    const decoders = curves({ addr: "47", top: TOP_120 }, { addr: "47", cleared: true });
    expect(drive(model, stock, N, decoders)[0]!.top).toBe(250);
  });

  /** `curves` publishes a row for every addressed locomotive, and its top is
   *  the assumed 250 km/h until the locomotive is measured at full (#1691). */
  it("is the train's throttle maximum under a curve row whose top is above it", () => {
    const model = panel();
    standing(model);
    feed(model, {
      event: "speeds",
      speeds: {
        t1: {
          speed: 0,
          maximum: 100,
          throttle_maximum: 120,
          acceleration: 16,
          deceleration: 13,
          full_power_speed: 60,
          limit: 30,
          shunting: false,
          shunting_speed: 30,
        },
      },
    });
    const decoders = curves({
      addr: "47",
      top: 434.0277777777777,
      measured: 119.325,
      measurements: 16,
    });
    expect(drive(model, stock, N, decoders)[0]!.top).toBe(120);
  });

  it("is 250 again once the decoders are reset", () => {
    const model = panel();
    standing(model);
    const decoders = curves({ addr: "47", top: TOP_120 });
    decoders.reset();
    expect(drive(model, stock, N, decoders)[0]!.top).toBe(250);
  });
});

/** Whether the throttle shows the camera car's picture: the trains route's
 *  `camera`, and only `true` (#857). */
describe("the camera a train carries", () => {
  it("is there exactly where the trains route says camera: true", () => {
    const model = panel();
    standing(model);
    expect(drive(model, { t1: trainDoc(400, { camera: true }) })[0]!.camera).toBe(true);
  });

  it("is not there where the route says false, or lacks the train", () => {
    const model = panel();
    standing(model);
    expect(drive(model, { t1: trainDoc(400) })[0]!.camera).toBe(false);
    expect(drive(model)[0]!.camera).toBe(false);
  });
});

/** Why nothing can be driven: a session that is not answering first, then
 *  the track as the layout last said it (ui/THROTTLE.md, ADR-0078). */
describe("why a train cannot be driven", () => {
  it.each(["on", "draining", "off", null] as const)(
    "is refused with no broker answering, power %s",
    (power) => {
      expect(driveRefusal(false, power)).toBe("no broker answering — is the bus running?");
    },
  );

  it.each([
    ["on", null],
    ["draining", "the railroad is draining — switch it on to drive"],
    ["off", "the track has no power — switch it on to drive"],
    [null, "the layout has not said whether the track is live"],
  ] as const)("with a session and power %s says %s", (power, said) => {
    expect(driveRefusal(true, power)).toBe(said);
  });
});

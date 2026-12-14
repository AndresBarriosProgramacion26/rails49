/**
 * The panel model, driven as the trace replay drives it: bus payloads in,
 * render state out (ui/PANEL.md, #70). No DOM anywhere — block states,
 * signal aspects and request markers are data the component only paints.
 */

import { describe, expect, it } from "vitest";

import type { Wire } from "../src/model/drawing.js";
import { WHOLE } from "../src/model/inspect.js";
import {
  colours,
  locomotives,
  Panel,
  refusal,
  roster,
  STUCK_MS,
  type Claim,
  type LitRoute,
} from "../src/model/panel.js";
import type { Explained, Layout } from "../src/model/store.js";
import type { TraceEvent } from "../src/model/trace.js";
import type { Position } from "../src/symbols.generated.js";

/**
 * A toy railroad: block `a` faces a turnout `sw1` whose two ways lead to `b`
 * and `c`, and `b` and `c` are joined at their far ends by a joint routed
 * through a bend. On the bus its resources are `a`, `b`, `c`, `sw.main`,
 * `sw.side`, `jt.back`.
 */
const LAYOUT: Layout = {
  layout: "toy",
  blocks: { a: { length: 1000 }, b: { length: 1000 }, c: { length: 1000 } },
  connections: {
    sw: {
      transits: { main: ["a.B", "b.A"], side: ["a.B", "c.A"] },
    },
    jt: {
      transits: { back: ["b.B", "c.B"] },
    },
  },
};

const EXPLAIN: Explained = {
  layout: "toy",
  connections: {
    sw: {
      transits: {
        main: { ends: ["a.B", "b.A"], way: [["sw1", "straight"]] },
        side: {
          ends: ["a.B", "c.A"],
          way: [
            ["sw1", "diverging"],
            ["p1", ""],
          ],
        },
      },
      exclusive: [],
    },
    jt: {
      transits: { back: { ends: ["b.B", "c.B"], way: [["p2", ""]] } },
      exclusive: [],
    },
  },
};

/**
 * The drawing the layout above derives from, as far as its wires go: what
 * `sw.side` runs over inside the throat, and the two wires of the joint —
 * which crosses no symbol declaring a transit and so lights nothing but its
 * wires.
 */
const WIRES: Wire[] = [
  ["a.B", "sw1.toe"],
  ["sw1.straight", "b.A"],
  ["sw1.diverging", "p1.P"],
  ["p1.P", "c.A"],
  ["b.B", "p2.P"],
  ["p2.P", "c.B"],
];

const wire = (one: string, two: string) => [one, two].sort().join(" ");

/** The claims on a symbol's lit legs, one per leg. */
const claims = (lit: LitRoute, symbol: string): Claim[] =>
  [...(lit.legs.get(symbol)?.values() ?? [])].map(({ claim }) => claim);

function panel(): Panel {
  return new Panel(LAYOUT, EXPLAIN, WIRES);
}

/** The scheduler's facing topic, which is where every arrow comes from: one
 *  run across a block per train, `t1` first (#241), each led by its head
 *  (#1510). */
function facing(...runs: string[]): Partial<TraceEvent> {
  return {
    event: "facing",
    facing: Object.fromEntries(
      runs.map((run, at) => [`t${at + 1}`, run] as const),
    ),
    leading: Object.fromEntries(
      runs.map((_, at) => [`t${at + 1}`, "head"] as const),
    ),
  };
}

function feed(model: Panel, ...events: Partial<TraceEvent>[]): void {
  for (const event of events)
    model.apply({ event: "?", ...event } as TraceEvent);
}

/** The placement locks a run opens with, then the opening picture. */
function placed(model: Panel): void {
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
}

describe("occupancy", () => {
  it("stands a train where its pre-picture lock says", () => {
    const model = panel();
    placed(model);
    expect(model.blocks().get("a")).toMatchObject({
      state: "occupied",
      train: "t1",
    });
    expect(model.blocks().get("b")).toMatchObject({ state: "free" });
  });

  it("names an occupied block's train from its list", () => {
    const model = panel();
    placed(model);
    feed(
      model,
      { event: "lock_granted", train: "t1", resources: ["sw.main", "b"] },
      {
        event: "allocation",
        trains: { t1: "a" },
        occupied: { t1: ["a", "sw.main", "b"] },
        locks: { a: "t1", "sw.main": "t1", b: "t1" },
        requests: [],
      },
    );
    expect(model.blocks().get("b")).toMatchObject({
      state: "occupied",
      train: "t1",
    });
  });

  it("shades a locked but empty block as locked, one the train has left too", () => {
    const model = panel();
    placed(model);
    feed(model, {
      event: "lock_granted",
      train: "t1",
      resources: ["sw.main", "b"],
    });
    expect(model.blocks().get("b")).toMatchObject({
      state: "locked",
      train: "t1",
    });
    feed(model, {
      event: "allocation",
      trains: { t1: "b" },
      occupied: { t1: ["b"] },
      locks: { a: "t1", "sw.main": "t1", b: "t1" },
      requests: [],
    });
    expect(model.blocks().get("a")).toMatchObject({
      state: "locked",
      train: "t1",
    });
    feed(model, {
      event: "lock_released",
      train: "t1",
      resources: ["a", "sw.main"],
    });
    expect(model.blocks().get("a")).toMatchObject({ state: "free" });
  });

  it("derives no direction of its own from a granted move", () => {
    // The move below would have turned the arrow under the old derivation.
    // Facing is the scheduler's, on its own topic (ADR-0036), and a second
    // party working it out is a second authority to disagree with.
    const model = panel();
    placed(model);
    feed(
      model,
      { event: "lock_granted", train: "t1", resources: ["sw.main", "b"] },
      {
        event: "move_granted",
        id: "t1-1",
        train: "t1",
        transit: "sw.main",
        into: "b",
      },
      {
        event: "allocation",
        trains: { t1: "b" },
        occupied: { t1: ["b"] },
        locks: { "sw.main": "t1", b: "t1" },
        requests: [],
      },
    );
    expect(model.blocks().get("b")).toMatchObject({
      state: "occupied",
      train: "t1",
    });
    expect(model.blocks().get("b")?.toward).toBeUndefined();
  });
});

describe("request layers", () => {
  const submitted: Partial<TraceEvent> = {
    event: "request_submitted",
    id: "t1-1",
    train: "t1",
    depart: "a.B",
    dest: ["b.A", "c.A"],
  };

  it("renders a submitted request as endpoints only", () => {
    const model = panel();
    placed(model);
    feed(model, submitted);
    expect(model.markers()).toEqual([
      { id: "t1-1", train: "t1", at: "a.B", role: "depart" },
      { id: "t1-1", train: "t1", at: "b.A", role: "arrival" },
      { id: "t1-1", train: "t1", at: "c.A", role: "arrival" },
    ]);
    expect(model.lit().legs.size).toBe(0);
  });

  it("keeps surviving ends and words the pruned ones at admission", () => {
    const model = panel();
    placed(model);
    feed(model, submitted, {
      event: "request_admitted",
      id: "t1-1",
      dest: ["b.A"],
      pruned: [{ end: "c.A", reason: "no_entry" }],
    });
    expect(model.markers()).toEqual([
      { id: "t1-1", train: "t1", at: "a.B", role: "depart" },
      { id: "t1-1", train: "t1", at: "b.A", role: "arrival" },
      {
        id: "t1-1",
        train: "t1",
        at: "c.A",
        role: "pruned",
        note: "not enterable",
      },
    ]);
    expect(model.lit().legs.size).toBe(0);
  });

  it("keeps a pruned end's reason when the picture is republished", () => {
    const model = panel();
    placed(model);
    feed(model, submitted, {
      event: "request_admitted",
      id: "t1-1",
      dest: ["b.A"],
      pruned: [{ end: "c.A", reason: "no_entry" }],
    });
    // The dispatcher publishes the picture as it admits, and does not hold
    // the pruning — an admission-time fact. The panel does, so a republish
    // must not wipe the note off the end it marks.
    feed(model, {
      event: "allocation",
      trains: { t1: "a" },
      occupied: { t1: ["a"] },
      locks: { a: "t1" },
      requests: [{ id: "t1-1", train: "t1", depart: "a.B", dest: ["b.A"] }],
    });
    expect(model.markers()).toEqual([
      { id: "t1-1", train: "t1", at: "a.B", role: "depart" },
      { id: "t1-1", train: "t1", at: "b.A", role: "arrival" },
      {
        id: "t1-1",
        train: "t1",
        at: "c.A",
        role: "pruned",
        note: "not enterable",
      },
    ]);
  });

  it("marks no departure end on a request chained after an earlier one", () => {
    const model = panel();
    placed(model);
    feed(model, submitted, {
      event: "request_submitted",
      id: "t1-2",
      train: "t1",
      depart: null,
      dest: ["a.A"],
      after: "t1-1",
    });
    expect(model.markers().filter((marker) => marker.id === "t1-2")).toEqual([
      { id: "t1-2", train: "t1", at: "a.A", role: "arrival" },
    ]);
  });

  it("words a chained request's rejection on its arrival ends", () => {
    const model = panel();
    placed(model);
    feed(
      model,
      {
        event: "request_submitted",
        id: "t1-2",
        train: "t1",
        depart: null,
        dest: ["a.A"],
        after: "t1-1",
      },
      { event: "request_rejected", id: "t1-2", reason: "unreachable" },
    );
    expect(model.markers()).toEqual([
      {
        id: "t1-2",
        train: "t1",
        at: "a.A",
        role: "rejected",
        note: "no path exists",
      },
    ]);
  });

  it("lights the chosen route and drops the endpoint markers", () => {
    const model = panel();
    placed(model);
    feed(model, submitted, {
      event: "route_chosen",
      id: "t1-1",
      route: ["a", "sw.side", "c"],
    });
    expect(model.markers()).toEqual([]);
    expect(new Set(model.lit().legs.get("sw1")!.keys())).toEqual(new Set(["diverging"]));
    expect(new Set(model.lit().legs.get("p1")!.keys())).toEqual(new Set([WHOLE]));
    expect(model.blocks().get("c")).toMatchObject({
      state: "committed",
      train: "t1",
    });
  });

  it("lights the wires the route's transits run over, junction and all", () => {
    // The wire between the frog and the bend is inside the throat, and it is
    // what makes the route read as one run rather than as scattered lit frogs.
    const model = panel();
    placed(model);
    feed(model, submitted, {
      event: "route_chosen",
      id: "t1-1",
      route: ["a", "sw.side", "c"],
    });
    expect([...model.lit().wires.keys()].sort()).toEqual(
      [
        wire("a.B", "sw1.toe"),
        wire("sw1.diverging", "p1.P"),
        wire("p1.P", "c.A"),
      ].sort(),
    );
  });

  it("lights every wire of a joint's chain, which lights nothing else", () => {
    // A joint crosses no symbol declaring a transit, so it has no leg to
    // light: before the wires it was a dark gap between two lit blocks.
    // Routed round a corner it is several wires, and all of them are on it.
    const model = panel();
    placed(model);
    feed(model, submitted, {
      event: "route_chosen",
      id: "t1-1",
      route: ["b", "jt.back", "c"],
    });
    expect([...model.lit().wires.keys()].sort()).toEqual(
      [wire("b.B", "p2.P"), wire("p2.P", "c.B")].sort(),
    );
  });

  it("leaves the wires of the road not taken dark", () => {
    const model = panel();
    placed(model);
    feed(model, submitted, {
      event: "route_chosen",
      id: "t1-1",
      route: ["a", "sw.main", "b"],
    });
    expect([...model.lit().wires.keys()].sort()).toEqual(
      [wire("a.B", "sw1.toe"), wire("sw1.straight", "b.A")].sort(),
    );
  });

  /**
   * Two of the claims (#143): locked where the dispatcher holds the lock and
   * the train may move, committed where the route is chosen and the claim has
   * not been made yet. Both are read off resources the model already holds — the lock
   * ledger and the committed route — so nothing here is derived twice.
   */
  it("locks what the ledger holds and plans the rest of the route", () => {
    const model = panel();
    placed(model);
    feed(
      model,
      submitted,
      { event: "route_chosen", id: "t1-1", route: ["a", "sw.side", "c"] },
      { event: "lock_granted", train: "t1", resources: ["sw.side"] },
    );
    const lit = model.lit();
    expect(claims(lit, "sw1")).toEqual(["locked"]);
    expect(claims(lit, "p1")).toEqual(["locked"]);
    expect(lit.wires.get(wire("a.B", "sw1.toe"))?.claim).toBe("locked");
    expect(model.blocks().get("c")).toMatchObject({ state: "committed" });
  });

  it("lights a committed route the dispatcher has not claimed yet", () => {
    const model = panel();
    placed(model);
    feed(model, submitted, {
      event: "route_chosen",
      id: "t1-1",
      route: ["a", "sw.side", "c"],
    });
    const lit = model.lit();
    expect(claims(lit, "sw1")).toEqual(["committed"]);
    expect([...lit.wires.values()].map(({ claim }) => claim)).toEqual([
      "committed",
      "committed",
      "committed",
    ]);
  });

  it("advances the lock along the route, and drops it when released", () => {
    // Locking is incremental (ADR-0026), so the locked stretch creeping
    // forward along a committed one is a reading of how far the train may go.
    const model = panel();
    placed(model);
    feed(model, submitted, {
      event: "route_chosen",
      id: "t1-1",
      route: ["a", "sw.side", "c"],
    });
    expect(claims(model.lit(), "sw1")).toEqual(["committed"]);
    feed(model, { event: "lock_granted", train: "t1", resources: ["sw.side"] });
    expect(claims(model.lit(), "sw1")).toEqual(["locked"]);
    feed(model, {
      event: "lock_released",
      train: "t1",
      resources: ["sw.side"],
    });
    expect(claims(model.lit(), "sw1")).toEqual(["committed"]);
  });

  /**
   * The third claim (#1116): nothing detects a train on a transit, so the
   * one a train is crossing is drawn occupied from the grant until the
   * picture drops it from `crossing`, as the dispatcher holds it all that
   * time.
   */
  const crossing = (
    transits: Record<string, string>,
    locks: Record<string, string>,
  ) => ({
    event: "allocation",
    trains: { t1: "a", t2: "c" },
    crossing: transits,
    occupied: {
      t1: transits["t1"] === undefined ? ["a"] : ["a", transits["t1"]],
      t2: transits["t2"] === undefined ? ["c"] : ["c", transits["t2"]],
    },
    locks,
    requests: [],
  });

  it("draws the transit a train is crossing occupied", () => {
    const model = panel();
    placed(model);
    feed(model, crossing({ t1: "sw.side" }, { "sw.side": "t1", c: "t1" }));
    const lit = model.lit();
    expect(new Set(lit.legs.get("sw1")!.keys())).toEqual(new Set(["diverging"]));
    expect(claims(lit, "sw1")).toEqual(["occupied"]);
    expect(claims(lit, "p1")).toEqual(["occupied"]);
    expect([...lit.wires.values()].map(({ claim }) => claim)).toEqual([
      "occupied",
      "occupied",
      "occupied",
    ]);
  });

  it("keeps each leg's own claim on a symbol an occupied and a locked transit share", () => {
    const model = panel();
    placed(model);
    feed(
      model,
      crossing({ t1: "sw.main" }, { "sw.main": "t1", "sw.side": "t2" }),
    );
    const lit = model.lit();
    expect(lit.legs.get("sw1")).toEqual(
      new Map([
        ["straight", { claim: "occupied", train: "t1" }],
        ["diverging", { claim: "locked", train: "t2" }],
      ]),
    );
    expect(claims(lit, "p1")).toEqual(["locked"]);
    expect(lit.wires.get(wire("a.B", "sw1.toe"))?.claim).toBe("occupied");
    expect(lit.wires.get(wire("p1.P", "c.A"))?.claim).toBe("locked");
  });

  it("keeps the transit occupied with its head in the block it leads to", () => {
    // The page stops naming the train crossing at the arrival, but the tail
    // has not been seen to leave and the train may still stand on the points.
    const model = panel();
    placed(model);
    feed(model, {
      ...crossing({}, { "sw.side": "t1", c: "t1" }),
      occupied: { t1: ["sw.side", "c"] },
    });
    expect(claims(model.lit(), "sw1")).toEqual(["occupied"]);
  });

  it("stops drawing a transit occupied once the train is no longer crossing it", () => {
    const model = panel();
    placed(model);
    feed(model, crossing({ t1: "sw.side" }, { "sw.side": "t1", c: "t1" }));
    feed(model, crossing({}, { "sw.side": "t1", c: "t1" }));
    expect(claims(model.lit(), "sw1")).toEqual(["locked"]);
    feed(model, crossing({}, {}));
    expect(model.lit().legs.has("sw1")).toBe(false);
  });

  it("keeps a lock the dispatcher still holds after its request completes", () => {
    // Locked is the ledger's answer, not the route's intersected with it, so
    // the picture never claims the railroad is freer than it is.
    const model = panel();
    placed(model);
    feed(
      model,
      submitted,
      { event: "route_chosen", id: "t1-1", route: ["a", "sw.side", "c"] },
      { event: "lock_granted", train: "t1", resources: ["sw.side"] },
      { event: "request_completed", id: "t1-1" },
    );
    expect(claims(model.lit(), "sw1")).toEqual(["locked"]);
    feed(model, {
      event: "lock_released",
      train: "t1",
      resources: ["sw.side"],
    });
    expect(model.lit().legs.size).toBe(0);
  });

  it("gives a wire two transits run over to the stronger of the two", () => {
    // The wire to the turnout's toe is on both ways out of `a`. One train
    // holds its lock and the other only has it committed.
    const model = panel();
    placed(model);
    feed(
      model,
      submitted,
      { event: "route_chosen", id: "t1-1", route: ["a", "sw.side", "c"] },
      {
        event: "request_submitted",
        id: "t2-1",
        train: "t2",
        depart: "a.B",
        dest: ["b.A"],
      },
      { event: "route_chosen", id: "t2-1", route: ["a", "sw.main", "b"] },
      { event: "lock_granted", train: "t2", resources: ["sw.main"] },
    );
    expect(model.lit().wires.get(wire("a.B", "sw1.toe"))).toEqual({
      claim: "locked",
      train: "t2",
    });
  });

  it("keeps the block a train stands in occupied while its route runs", () => {
    const model = panel();
    placed(model);
    feed(
      model,
      submitted,
      { event: "route_chosen", id: "t1-1", route: ["a", "sw.side", "c"] },
      { event: "lock_granted", train: "t1", resources: ["sw.side", "c"] },
    );
    expect(model.blocks().get("a")).toMatchObject({
      state: "occupied",
      train: "t1",
    });
    expect(model.blocks().get("c")).toMatchObject({ state: "locked" });
  });

  it("clears the route's lighting when the request completes", () => {
    const model = panel();
    placed(model);
    feed(
      model,
      submitted,
      { event: "route_chosen", id: "t1-1", route: ["a", "sw.main", "b"] },
      { event: "request_completed", id: "t1-1" },
    );
    expect(model.lit().legs.size).toBe(0);
    expect(model.lit().wires.size).toBe(0);
  });

  it("spells a rejection out at the request's endpoints", () => {
    const model = panel();
    placed(model);
    feed(model, submitted, {
      event: "request_rejected",
      id: "t1-1",
      reason: "unreachable",
    });
    expect(model.markers()).toEqual([
      {
        id: "t1-1",
        train: "t1",
        at: "a.B",
        role: "rejected",
        note: "no path exists",
      },
      { id: "t1-1", train: "t1", at: "b.A", role: "rejected" },
      { id: "t1-1", train: "t1", at: "c.A", role: "rejected" },
    ]);
  });

  it("spells a stale departure out, so a joining panel sees why (#73)", () => {
    const model = panel();
    placed(model);
    feed(model, submitted, {
      event: "request_rejected",
      id: "t1-1",
      reason: "wrong_origin",
    });
    expect(model.markers()[0]).toEqual({
      id: "t1-1",
      train: "t1",
      at: "a.B",
      role: "rejected",
      note: "the train is elsewhere",
    });
  });

  it("spells out a payload the dispatcher could not read (#107)", () => {
    const spelled = {
      unknown_train: "the session has no such train",
      unknown_block: "the layout has no such block",
      malformed: "the request could not be read",
    };
    for (const [reason, note] of Object.entries(spelled)) {
      const model = panel();
      placed(model);
      feed(model, submitted, { event: "request_rejected", id: "t1-1", reason });
      expect(model.markers()[0]).toEqual({
        id: "t1-1",
        train: "t1",
        at: "a.B",
        role: "rejected",
        note,
      });
    }
  });

  it("clears a rejection when the train asks again", () => {
    const model = panel();
    placed(model);
    feed(
      model,
      submitted,
      { event: "request_rejected", id: "t1-1", reason: "no_fit" },
      { ...submitted, id: "t1-2", dest: ["b.A"] },
    );
    expect(model.markers().every((marker) => marker.id === "t1-2")).toBe(true);
  });
});

/**
 * Whose route each leg and wire is on (#1409): the claim and the train
 * holding it, per leg, so a symbol two routes cross is drawn in each
 * route's own colour.
 */
describe("the train on each leg", () => {
  const second = (id: string, train: string, route: string[]): Partial<TraceEvent>[] => [
    { event: "request_submitted", id, train, depart: "a.B", dest: [`${route.at(-1)}.A`] },
    { event: "route_chosen", id, route },
  ];

  it("names the claim and the train for each leg and each wire", () => {
    const model = panel();
    placed(model);
    feed(
      model,
      ...second("t1-1", "t1", ["a", "sw.side", "c"]),
      { event: "lock_granted", train: "t1", resources: ["sw.side"] },
      ...second("t2-1", "t2", ["a", "sw.main", "b"]),
    );
    const lit = model.lit();
    expect(lit.legs.get("sw1")).toEqual(
      new Map([
        ["diverging", { claim: "locked", train: "t1" }],
        ["straight", { claim: "committed", train: "t2" }],
      ]),
    );
    expect(lit.legs.get("p1")).toEqual(new Map([[WHOLE, { claim: "locked", train: "t1" }]]));
    expect(lit.wires.get(wire("p1.P", "c.A"))).toEqual({ claim: "locked", train: "t1" });
    expect(lit.wires.get(wire("sw1.straight", "b.A"))).toEqual({
      claim: "committed",
      train: "t2",
    });
  });

  it("gives a leg two committed routes share to the earlier request", () => {
    for (const [first, then] of [
      ["t1", "t2"],
      ["t2", "t1"],
    ] as const) {
      const model = panel();
      placed(model);
      feed(
        model,
        ...second(`${first}-1`, first, ["a", "sw.side", "c"]),
        ...second(`${then}-1`, then, ["a", "sw.side", "c"]),
      );
      const lit = model.lit();
      expect(lit.legs.get("sw1")!.get("diverging")).toEqual({ claim: "committed", train: first });
      expect(lit.wires.get(wire("a.B", "sw1.toe"))).toEqual({ claim: "committed", train: first });
      expect(model.blocks().get("c")).toMatchObject({ state: "committed", train: first });
    }
  });

  it("gives a leg a lock and a committed route share to the lock", () => {
    const model = panel();
    placed(model);
    feed(
      model,
      ...second("t1-1", "t1", ["a", "sw.side", "c"]),
      { event: "lock_granted", train: "t2", resources: ["sw.side"] },
    );
    expect(model.lit().legs.get("sw1")!.get("diverging")).toEqual({
      claim: "locked",
      train: "t2",
    });
  });

  it("reports each leg of a double slip carrying two trains on its own train", () => {
    const model = new Panel(
      {
        layout: "slip",
        blocks: { w: { length: 1000 }, e: { length: 1000 }, n: { length: 1000 }, s: { length: 1000 } },
        connections: { x: { transits: { we: ["w.B", "e.A"], ns: ["n.B", "s.A"] } } },
      },
      {
        layout: "slip",
        connections: {
          x: {
            transits: {
              we: { ends: ["w.B", "e.A"], way: [["ds1", "a"]] },
              ns: { ends: ["n.B", "s.A"], way: [["ds1", "b"]] },
            },
            exclusive: [],
          },
        },
      },
      [],
    );
    feed(
      model,
      {
        event: "allocation",
        trains: { t1: "w", t2: "n" },
        occupied: { t1: ["w"], t2: ["n"] },
        locks: { w: "t1", n: "t2", "x.we": "t1" },
        requests: [],
      },
      { event: "request_submitted", id: "t2-1", train: "t2", depart: "n.B", dest: ["s.A"] },
      { event: "route_chosen", id: "t2-1", route: ["n", "x.ns", "s"] },
    );
    expect(model.lit().legs.get("ds1")).toEqual(
      new Map([
        ["a", { claim: "locked", train: "t1" }],
        ["b", { claim: "committed", train: "t2" }],
      ]),
    );
  });
});

/**
 * A committed route lights from the first entry its train occupies (#1423):
 * what the train has left behind is no longer counted by the dispatcher, so
 * it draws as whatever else holds it.
 */
describe("a route behind its train", () => {
  const ROUTE = ["a", "sw.main", "b", "jt.back", "c"];

  /** t1 on its way from a to c, at the step `occupied` and `locks` say. */
  const picture = (
    occupied: Record<string, string[]>,
    locks: Record<string, string>,
    more: Partial<TraceEvent> = {},
  ): Partial<TraceEvent> => ({
    event: "allocation",
    trains: { t1: occupied.t1[0] === "a" ? "a" : "b" },
    occupied,
    locks,
    requests: [{ id: "t1-1", train: "t1", depart: "a.B", dest: ["c.B"], route: ROUTE }],
    ...more,
  });

  it("lights nothing before the first entry the train occupies", () => {
    for (const [locks, ahead] of [
      [{ "jt.back": "t1", c: "t1" }, "locked"],
      [{ "jt.back": "t1" }, "committed"],
    ] as const) {
      const model = panel();
      feed(model, picture({ t1: ["jt.back"] }, locks, { crossing: { t1: "jt.back" } }));
      expect(model.blocks().get("a")).toMatchObject({ state: "free" });
      expect(model.blocks().get("b")).toMatchObject({ state: "free" });
      expect(model.blocks().get("c")).toMatchObject({ state: ahead, train: "t1" });
      const lit = model.lit();
      expect(lit.legs.has("sw1")).toBe(false);
      expect(lit.wires.has(wire("a.B", "sw1.toe"))).toBe(false);
      expect(lit.wires.has(wire("sw1.straight", "b.A"))).toBe(false);
      expect(claims(lit, "p2")).toEqual(["occupied"]);
    }
  });

  it("lights from the block the train's tail is still in", () => {
    const model = panel();
    feed(model, picture({ t1: ["b", "jt.back"] }, { b: "t1", "jt.back": "t1", c: "t1" }));
    expect(model.blocks().get("a")).toMatchObject({ state: "free" });
    expect(model.blocks().get("b")).toMatchObject({ state: "occupied", train: "t1" });
    const lit = model.lit();
    expect(lit.legs.has("sw1")).toBe(false);
    expect(lit.wires.has(wire("a.B", "sw1.toe"))).toBe(false);
    expect(claims(lit, "p2")).toEqual(["occupied"]);
  });

  it("lights the whole route of a train launched and not yet moved", () => {
    const model = panel();
    feed(model, picture({ t1: ["a"] }, { a: "t1" }));
    expect(model.blocks().get("a")).toMatchObject({ state: "occupied", train: "t1" });
    expect(model.blocks().get("b")).toMatchObject({ state: "committed", train: "t1" });
    expect(model.blocks().get("c")).toMatchObject({ state: "committed", train: "t1" });
    const lit = model.lit();
    expect(claims(lit, "sw1")).toEqual(["committed"]);
    expect(claims(lit, "p2")).toEqual(["committed"]);
    expect(lit.wires.get(wire("a.B", "sw1.toe"))).toEqual({ claim: "committed", train: "t1" });
  });

  it("leaves a leg it has passed to another train's committed route", () => {
    const model = panel();
    feed(
      model,
      picture({ t1: ["jt.back"], t2: ["a"] }, { "jt.back": "t1", a: "t2" }, {
        trains: { t1: "b", t2: "a" },
        crossing: { t1: "jt.back" },
        requests: [
          { id: "t1-1", train: "t1", depart: "a.B", dest: ["c.B"], route: ROUTE },
          { id: "t2-1", train: "t2", depart: "a.B", dest: ["b.A"], route: ["a", "sw.main", "b"] },
        ],
      }),
    );
    const lit = model.lit();
    expect(lit.legs.get("sw1")).toEqual(new Map([["straight", { claim: "committed", train: "t2" }]]));
    expect(lit.wires.get(wire("a.B", "sw1.toe"))).toEqual({ claim: "committed", train: "t2" });
    expect(model.blocks().get("b")).toMatchObject({ state: "committed", train: "t2" });
  });
});

/** The colour each train's route and marks are drawn in, off the roster the
 *  pane's photos come from (#1409). A train the roster does not have, such
 *  as the holder of a lock left behind, has none. */
describe("the colours the trains wear", () => {
  it("gives each train in the roster its colour and no other train one", () => {
    const stock = {
      goods: { colour: "teal" as const },
      rake: { colour: "orange" as const },
    };
    expect(colours(stock)).toEqual(
      new Map([
        ["goods", "teal"],
        ["rake", "orange"],
      ]),
    );
    expect(colours(stock).has("ghost")).toBe(false);
  });
});

describe("signals", () => {
  const shown = (model: ReturnType<typeof panel>) =>
    Object.fromEntries(model.aspects());

  it("shows nothing until the dispatcher has said anything", () => {
    const model = panel();
    placed(model);
    expect(model.aspects().size).toBe(0);
  });

  it("shows what it is told, and nothing it was not told", () => {
    const model = panel();
    placed(model);
    feed(model, {
      event: "aspects",
      aspects: { "a.B": "clear", "b.A": "stop", "b.B": "caution" },
    });
    expect(shown(model)).toEqual({
      "a.B": "clear",
      "b.A": "stop",
      "b.B": "caution",
    });
    // a.A was never named: nothing ever leaves it, so it carries no signal
    // and is absent rather than dark.
    expect(model.aspects().has("a.A")).toBe(false);
  });

  it("replaces the whole picture, the topic being last-value", () => {
    const model = panel();
    placed(model);
    feed(
      model,
      { event: "aspects", aspects: { "a.B": "clear", "b.A": "stop" } },
      { event: "aspects", aspects: { "a.B": "stop", "b.A": "caution" } },
    );
    expect(shown(model)).toEqual({ "a.B": "stop", "b.A": "caution" });
  });

  it("derives no aspect of its own from the lock ledger", () => {
    // The locks below would have lit a.B green under the old locked-ahead
    // derivation. One authority publishes aspects now (ADR-0025), so the
    // panel waits to be told and shows nothing meanwhile.
    const model = panel();
    placed(model);
    feed(model, {
      event: "lock_granted",
      train: "t1",
      resources: ["sw.main", "b"],
    });
    expect(model.aspects().size).toBe(0);

    feed(model, { event: "aspects", aspects: { "a.B": "caution" } });
    expect(shown(model)).toEqual({ "a.B": "caution" });
    feed(model, {
      event: "lock_released",
      train: "t1",
      resources: ["sw.main"],
    });
    expect(shown(model)).toEqual({ "a.B": "caution" });
  });
});

/**
 * Joining a running session (#106, ADR-0032). The dispatcher publishes its
 * picture on `state/allocation` and the relay hands a connecting client each
 * state topic's last value, so the page opens on where the railroad *is*
 * rather than on where the scenario says it started.
 */
describe("the run's picture", () => {
  const PICTURE = {
    event: "allocation",
    trains: { t1: "b" },
    occupied: { t1: ["b"] },
    locks: { b: "t1", "jt.back": "t1", c: "t1" },
    requests: [
      {
        id: "t1-7",
        train: "t1",
        depart: "b.B",
        dest: ["c.B"],
        route: ["b", "jt.back", "c"],
      },
    ],
  };

  it("stands the trains where it says, and holds what it says is held", () => {
    const model = panel();
    feed(model, PICTURE);
    expect(model.blocks().get("b")).toMatchObject({
      state: "occupied",
      train: "t1",
    });
    expect(model.blocks().get("c")).toMatchObject({
      state: "locked",
      train: "t1",
    });
    expect(model.blocks().get("a")).toMatchObject({ state: "free" });
  });

  it("draws a committed route from the request that owns it", () => {
    const model = panel();
    feed(model, PICTURE);
    expect(model.lit().legs).toEqual(
      new Map([["p2", new Map([[WHOLE, { claim: "locked", train: "t1" }]])]]),
    );
  });

  /** A joining page is served the same picture a replay would have built, so
   *  it must open on the same claims (ADR-0032). The picture holds the
   *  joint's lock, so the whole of this route is locked. */
  it("opens on the claims the events that built it would have given", () => {
    const model = panel();
    feed(model, PICTURE);
    expect(claims(model.lit(), "p2")).toEqual(["locked"]);
    expect([...model.lit().wires.values()].map(({ claim }) => claim)).toEqual(["locked", "locked"]);

    const replayed = panel();
    placed(replayed);
    feed(
      replayed,
      {
        event: "request_submitted",
        id: "t1-7",
        train: "t1",
        depart: "b.B",
        dest: ["c.B"],
      },
      { event: "route_chosen", id: "t1-7", route: ["b", "jt.back", "c"] },
      { event: "lock_granted", train: "t1", resources: ["jt.back", "c"] },
    );
    expect(replayed.lit()).toEqual(model.lit());
  });

  it("marks a live request that has not been committed", () => {
    const model = panel();
    feed(model, {
      event: "allocation",
      trains: { t1: "a" },
      occupied: { t1: ["a"] },
      locks: { a: "t1" },
      requests: [
        { id: "t1-7", train: "t1", depart: "a.B", dest: ["b.A", "c.A"] },
      ],
    });
    expect(model.markers()).toEqual([
      { id: "t1-7", train: "t1", at: "a.B", role: "depart" },
      { id: "t1-7", train: "t1", at: "b.A", role: "arrival" },
      { id: "t1-7", train: "t1", at: "c.A", role: "arrival" },
    ]);
  });

  it("is where a joining page opens, whatever order the two topics arrive", () => {
    // Both are last values the relay hands a connecting client before any
    // live frame (ADR-0032), and neither writes the other's half: the
    // picture stands the trains, the scheduler's topic turns them.
    const model = panel();
    feed(model, facing("b.A-to-B"), PICTURE);
    expect(model.blocks().get("a")).toMatchObject({ state: "free" });
    expect(model.blocks().get("b")).toMatchObject({ train: "t1", toward: "B" });

    const other = panel();
    feed(other, PICTURE, facing("b.A-to-B"));
    expect(other.blocks().get("b")).toMatchObject({ train: "t1", toward: "B" });
  });

  it("leaves a rejection standing, the picture never carrying one", () => {
    // A rejection is the panel's whole answer to a filter-free drag, and the
    // dispatcher does not hold the request it refused. Letting the next
    // picture wipe the marker would take the reason off the screen the moment
    // anything else on the railroad moved.
    const model = panel();
    feed(
      model,
      {
        event: "request_submitted",
        id: "t1-9",
        train: "t1",
        depart: "a.B",
        dest: ["b.A"],
      },
      { event: "request_rejected", id: "t1-9", reason: "unreachable" },
      PICTURE,
    );
    expect(model.markers().filter((marker) => marker.id === "t1-9")).toEqual([
      {
        id: "t1-9",
        train: "t1",
        at: "a.B",
        role: "rejected",
        note: "no path exists",
      },
      { id: "t1-9", train: "t1", at: "b.A", role: "rejected" },
    ]);
  });

  it("forgets a request the picture no longer carries", () => {
    const model = panel();
    feed(model, PICTURE, { ...PICTURE, requests: [] });
    expect(model.markers()).toEqual([]);
    // What the picture still holds keeps its colour: green is read from the
    // ledger, and the dispatcher really does still hold these locks.
    expect(claims(model.lit(), "p2")).toEqual(["locked"]);
    feed(model, { ...PICTURE, requests: [], locks: { b: "t1" } });
    expect(model.lit().legs.size).toBe(0);
    expect(model.lit().wires.size).toBe(0);
  });

  it("does not read a lock after it as a placement", () => {
    // The picture is the placement a joining page gets, so what follows is
    // an ordinary reservation — the same rule the opening picture sets in a
    // replay.
    const model = panel();
    feed(model, PICTURE, {
      event: "lock_granted",
      train: "t1",
      resources: ["sw.main", "a"],
    });
    expect(model.blocks().get("a")).toMatchObject({ state: "locked" });
  });
});

describe("reset", () => {
  it("forgets everything, placement rule included", () => {
    const model = panel();
    placed(model);
    model.reset();
    expect(model.blocks().get("a")).toMatchObject({ state: "free" });
    feed(model, { event: "lock_granted", train: "t1", resources: ["a"] });
    expect(model.blocks().get("a")).toMatchObject({ state: "occupied" });
  });
});

/**
 * Facing, which the panel reads and never derives (ADR-0036). The scheduler
 * holds it and publishes the whole map on a last-value topic, so a train that
 * has never moved has an arrow for the same reason a moved one does — and two
 * tabs cannot disagree about one, neither of them holding it.
 */
describe("facing", () => {
  it("turns each train where the topic says, on the block it names", () => {
    const model = panel();
    placed(model);
    feed(model, facing("a.A-to-B"));
    expect(model.blocks().get("a")).toMatchObject({
      state: "occupied",
      train: "t1",
      toward: "B",
    });
  });

  it("replaces the whole map, the topic being last-value", () => {
    const model = panel();
    feed(
      model,
      {
        event: "allocation",
        trains: { t1: "a", t2: "c" },
        occupied: { t1: ["a"], t2: ["c"] },
        locks: {},
        requests: [],
      },
      facing("a.A-to-B", "c.A-to-B"),
      { event: "facing", facing: { t1: "a.B-to-A" }, leading: { t1: "head" } },
    );
    expect(model.blocks().get("a")).toMatchObject({ train: "t1", toward: "A" });
    expect(model.blocks().get("c")?.toward).toBeUndefined();
  });

  it("draws no arrow while facing names a block the train is not in yet", () => {
    // A grant names the next block before the sensor does, and the
    // scheduler follows the grant. Until the sensor speaks the train is drawn
    // where it stands, with no arrow — rather than with the next block's
    // arrow on this one.
    const model = panel();
    placed(model);
    feed(model, facing("b.A-to-B"));
    expect(model.blocks().get("a")).toMatchObject({
      state: "occupied",
      train: "t1",
    });
    expect(model.blocks().get("a")?.toward).toBeUndefined();
    feed(
      model,
      { event: "lock_granted", train: "t1", resources: ["sw.main", "b"] },
      {
        event: "allocation",
        trains: { t1: "b" },
        occupied: { t1: ["b"] },
        locks: { "sw.main": "t1", b: "t1" },
        requests: [],
      },
    );
    expect(model.blocks().get("b")).toMatchObject({ train: "t1", toward: "B" });
  });

  it("puts the head at the end the arrow points at, led by the head", () => {
    const model = panel();
    placed(model);
    feed(model, { event: "facing", facing: { t1: "a.A-to-B" }, leading: { t1: "head" } });
    expect(model.blocks().get("a")).toMatchObject({ toward: "B", head: "B" });
  });

  it("puts the head at the other end, led by the rear", () => {
    const model = panel();
    placed(model);
    feed(model, { event: "facing", facing: { t1: "a.A-to-B" }, leading: { t1: "rear" } });
    expect(model.blocks().get("a")).toMatchObject({ toward: "B", head: "A" });
  });

  /** A reader takes a train named in one map and not the other, or with a
   *  leading end that is neither word, as a train with no facing (#1509). */
  it.each([
    ["named in facing only", { facing: { t1: "a.A-to-B" }, leading: {} }],
    ["named in leading only", { facing: {}, leading: { t1: "head" } }],
    ["led by neither end", { facing: { t1: "a.A-to-B" }, leading: { t1: "front" } }],
  ])("has no facing for a train %s", (_, row) => {
    const model = panel();
    placed(model);
    feed(model, { event: "facing", ...row });
    const view = model.blocks().get("a");
    expect(view).toMatchObject({ state: "occupied", train: "t1" });
    expect(view?.toward).toBeUndefined();
    expect(view?.head).toBeUndefined();
    expect(model.noses().has("t1")).toBe(false);
  });

  it("forgets it on reset, as it forgets everything else", () => {
    const model = panel();
    placed(model);
    feed(model, facing("a.A-to-B"));
    model.reset();
    feed(model, { event: "lock_granted", train: "t1", resources: ["a"] });
    expect(model.blocks().get("a")?.toward).toBeUndefined();
  });
});

/**
 * The loaded timetable is the scheduler's too, on
 * `tc49/schedule/state/timetable`: the model keeps the row as it keeps
 * facing, whole and last-value, and the list in the pane is drawn from it
 * ([#1356](https://github.com/rails49/control/issues/1356)).
 */
describe("the timetable", () => {
  /** The row with one entry, `t1` to `b`, in `state`. */
  function timetable(state: string, at?: number): Partial<TraceEvent> {
    return {
      event: "timetable",
      timetable: "evening",
      phase: "running",
      record: true,
      start: "06:00",
      repeat: "1d00:00",
      trains: { t1: { at: "a", facing: "A-to-B" } },
      positioning: [],
      entries: [{ at: "06:02", train: "t1", to: ["b.A"], state, round: 0 }],
      ...(at === undefined ? {} : { at }),
    };
  }

  it("is none before the scheduler has said", () => {
    expect(panel().timetable).toBeNull();
  });

  it("is the row the scheduler last said", () => {
    const model = panel();
    feed(model, timetable("later"), timetable("held"));
    expect(model.timetable).toMatchObject({
      name: "evening",
      entries: [{ entry: { at: "06:02", train: "t1", to: ["b.A"] }, state: "held" }],
    });
  });

  it("is none once the row says none is loaded", () => {
    const model = panel();
    feed(model, timetable("later"), { event: "timetable", timetable: null });
    expect(model.timetable).toBeNull();
  });

  /** BUS.md: a row with an unreadable payload is dropped and the last value
   *  stands. */
  it("stands where the next row cannot be read", () => {
    const model = panel();
    feed(model, timetable("later"), timetable("lost"));
    expect(model.timetable?.entries[0]?.state).toBe("later");
  });

  it("keeps the later of two rows that arrive backwards", () => {
    const model = panel();
    feed(model, timetable("held", 20), timetable("later", 10));
    expect(model.timetable?.entries[0]?.state).toBe("held");
  });

  it("is forgotten on reset, as everything else is", () => {
    const model = panel();
    feed(model, timetable("later"));
    model.reset();
    expect(model.timetable).toBeNull();
  });

  /** The roster's Start column (#1676). */
  it("has the Start column drawn while starting or stopped, and not while running or with none loaded", () => {
    const model = panel();
    expect(model.startColumn).toBe(false);
    const drawn = (phase: string): boolean => {
      feed(model, { ...timetable("later"), phase });
      return model.startColumn;
    };
    expect(drawn("starting")).toBe(true);
    expect(drawn("running")).toBe(false);
    expect(drawn("stopped")).toBe(true);
    feed(model, { event: "timetable", timetable: null });
    expect(model.startColumn).toBe(false);
  });
});

/**
 * What a drag puts on the bus (ADR-0036). A gesture is not a request: it
 * names a train and where to put it, and the scheduler adds the id it mints
 * and the departure end it holds. The panel keeps neither, so there is
 * nothing here a reload could re-use and nothing a second tab could diverge
 * from.
 */
describe("gestures", () => {
  it("names the train and the ends, and carries nothing else", () => {
    const model = panel();
    placed(model);
    expect(model.compose("t1", ["b.A", "b.B"])).toEqual({
      train: "t1",
      dest: ["b.A", "b.B"],
    });
  });

  it("composes for a train it has been shown nothing about", () => {
    // Filter-free to the end (#67): the panel refusing a drop would be the
    // panel judging a request, and the scheduler drops what it cannot
    // compose — in silence, and to the trace.
    expect(panel().compose("ghost", ["b.A"])).toEqual({
      train: "ghost",
      dest: ["b.A"],
    });
  });

  it("does not read an id off the bus, whatever shape it has", () => {
    // The relay echoes every request back. Parsing an ordinal out of one was
    // a third reader the shape never promised to have (ADR-0033), and there
    // is no counter left here for it to move.
    const model = panel();
    placed(model);
    feed(model, {
      event: "request_submitted",
      id: "t1-4",
      train: "t1",
      depart: "a.B",
      dest: ["b.A"],
    });
    expect(model.compose("t1", ["b.A"])).toEqual({
      train: "t1",
      dest: ["b.A"],
    });
  });
});

/**
 * Whether a train has a request in flight, which is the one thing the panel
 * pre-judges a gesture on (#124): "Turn around" is offered greyed while it
 * has, because a disabled item says *this train is busy* where silence says
 * nothing.
 */
describe("a request in flight", () => {
  const submitted: Partial<TraceEvent> = {
    event: "request_submitted",
    id: "t1-1",
    train: "t1",
    depart: "a.B",
    dest: ["b.A"],
  };

  it("is nothing at all before a train is dragged", () => {
    const model = panel();
    placed(model);
    expect(model.inFlight("t1")).toBe(false);
  });

  it("holds from submit through admission and commitment", () => {
    const model = panel();
    placed(model);
    feed(model, submitted);
    expect(model.inFlight("t1")).toBe(true);
    feed(model, {
      event: "request_admitted",
      id: "t1-1",
      dest: ["b.A"],
      pruned: [],
    });
    expect(model.inFlight("t1")).toBe(true);
    feed(model, {
      event: "route_chosen",
      id: "t1-1",
      route: ["a", "sw.main", "b"],
    });
    expect(model.inFlight("t1")).toBe(true);
  });

  it("ends when the request completes", () => {
    const model = panel();
    placed(model);
    feed(model, submitted, { event: "request_completed", id: "t1-1" });
    expect(model.inFlight("t1")).toBe(false);
  });

  /** A rejected request's marker stays on screen until the train is dragged
   *  again, and that is precisely when you want to turn around. */
  it("ends on a rejection, whose marker is still shown", () => {
    const model = panel();
    placed(model);
    feed(model, submitted, {
      event: "request_rejected",
      id: "t1-1",
      reason: "no_entry",
    });
    expect(model.inFlight("t1")).toBe(false);
    expect(model.markers().map((marker) => marker.role)).toContain("rejected");
  });

  it("says whether a train is still named where it was clicked", () => {
    // A menu opened over a parked train outlives the train: the request it
    // was greyed for completes, and the train is somewhere else by the time
    // the item ungreys.
    const model = panel();
    placed(model);
    expect(model.shows("t1", "a")).toBe(true);
    feed(
      model,
      { event: "lock_granted", train: "t1", resources: ["sw.main", "b"] },
      {
        event: "allocation",
        trains: { t1: "b" },
        occupied: { t1: ["b"] },
        locks: { "sw.main": "t1", b: "t1" },
        requests: [],
      },
    );
    expect(model.shows("t1", "a")).toBe(false);
    expect(model.shows("t1", "b")).toBe(true);
    expect(model.shows("t2", "b")).toBe(false);
  });

  it("is asked of one train and answered for that one", () => {
    const model = panel();
    placed(model);
    feed(model, submitted);
    expect(model.inFlight("t2")).toBe(false);
  });

  /** A page joining a running session is served the dispatcher's picture,
   *  and every request in it is one the train is busy with. */
  it("is read off the run's picture a joining page is served", () => {
    const model = panel();
    feed(model, {
      event: "allocation",
      trains: { t1: "a" },
      occupied: { t1: ["a"] },
      locks: {},
      requests: [{ id: "t1-9", train: "t1", depart: "a.B", dest: ["b.A"] }],
    });
    expect(model.inFlight("t1")).toBe(true);
  });
});

/**
 * Where each point lies, as `layout`'s `wanted/point` rows say (ADR-0068,
 * #666). The panel works nothing out: `layout` writes a row for each point an
 * `align` names, and this is the ledger of what those rows last said.
 */
describe("point positions", () => {
  /** A `wanted/point` row as `Live` reads it: the two levels past
   *  `tc49/layout/state/`, then the payload. */
  function wanted(addr: string, position: Position): Partial<TraceEvent> {
    return { event: "wanted/point", addr, position };
  }

  it("reads them off the wanted/point rows, address by address", () => {
    const model = panel();
    feed(model, wanted("12", "thrown"), wanted("13", "closed"));
    expect(model.positionsByAddress()).toEqual(
      new Map([
        ["12", "thrown"],
        ["13", "closed"],
      ]),
    );
  });

  it("leaves a point where the last row for its address left it", () => {
    const model = panel();
    feed(
      model,
      wanted("12", "thrown"),
      wanted("13", "closed"),
      wanted("12", "closed"),
    );
    expect(model.positionsByAddress()).toEqual(
      new Map([
        ["12", "closed"],
        ["13", "closed"],
      ]),
    );
  });

  it("no longer reads them off the alignment command", () => {
    // `align` is the dispatcher asking `layout`; the row is what `layout`
    // asked the hardware for, and is retained where the command is not.
    const model = panel();
    feed(model, {
      event: "align",
      connection: "sw",
      transit: "side",
      points: [{ addr: "12", position: "thrown" }],
    });
    expect(model.positionsByAddress()).toEqual(new Map());
  });

  it("forgets where they lie when a replay starts over", () => {
    // A run's points belong to that run: replaying from the top shows a
    // railroad nothing has commanded yet, not the last run's last word.
    const model = panel();
    feed(model, wanted("12", "thrown"));
    model.reset();
    expect(model.positionsByAddress()).toEqual(new Map());
  });
});

/**
 * A reported point (ADR-0097, #1108): one at an address the drawing lists as
 * `reported`, which the layout marks on each transit's points. It is drawn
 * from `device/point`, and marked where a train is held on it.
 */
describe("a reported point", () => {
  /** The toy railroad, `sw.main` needing `12` closed and `sw.side` needing
   *  it thrown, `12` reported; `sw.side` also needs `13`, which is not. */
  const REPORTED: Layout = {
    ...LAYOUT,
    connections: {
      ...LAYOUT.connections,
      sw: {
        ...LAYOUT.connections.sw!,
        points: {
          main: [{ addr: "12", position: "closed", reported: true }],
          side: [
            { addr: "12", position: "thrown", reported: true },
            { addr: "13", position: "thrown" },
          ],
        },
      },
    },
  };

  /** The panel, on a clock the test moves. */
  function clocked(): { model: Panel; tick: (ms: number) => void } {
    let now = 1_000_000;
    const model = new Panel(REPORTED, EXPLAIN, WIRES, () => now);
    return { model, tick: (ms) => (now += ms) };
  }

  function wanted(addr: string, position: Position): Partial<TraceEvent> {
    return { event: "wanted/point", addr, position };
  }

  function reported(addr: string, position: Position): Partial<TraceEvent> {
    return { event: "device/point", addr, position };
  }

  const locked: Partial<TraceEvent> = {
    event: "lock_granted",
    train: "t1",
    resources: ["sw.side", "c"],
  };

  it("has no position before any report, whatever was asked", () => {
    const { model } = clocked();
    feed(model, wanted("12", "thrown"));
    expect(model.positionsByAddress().has("12")).toBe(false);
  });

  it("stays where it reported when asked for the other position", () => {
    const { model } = clocked();
    feed(model, reported("12", "closed"), wanted("12", "thrown"));
    expect(model.positionsByAddress().get("12")).toBe("closed");
  });

  it("has no position once it reports neither closed nor thrown", () => {
    const { model } = clocked();
    feed(model, wanted("12", "thrown"), reported("12", "thrown"));
    feed(model, {
      event: "device/point",
      addr: "12",
      position: "moving" as Position,
    });
    expect(model.positionsByAddress().has("12")).toBe(false);
  });

  it("is drawn where device/point says, whatever was asked", () => {
    const { model } = clocked();
    feed(model, wanted("12", "thrown"), reported("12", "closed"));
    expect(model.positionsByAddress().get("12")).toBe("closed");
  });

  /** The railroad built again with `13` reported in place of `12` (#1235). */
  it("lies where it was asked once the layout no longer lists it", () => {
    const { model, tick } = clocked();
    feed(model, locked, wanted("12", "thrown"), reported("12", "closed"));
    const moved: Layout = {
      ...LAYOUT,
      connections: {
        ...LAYOUT.connections,
        sw: {
          ...LAYOUT.connections.sw!,
          points: { side: [{ addr: "13", position: "thrown", reported: true }] },
        },
      },
    };
    model.relayout(moved, EXPLAIN, WIRES);
    tick(STUCK_MS + 1);
    expect(model.positionsByAddress().get("12")).toBe("thrown");
    expect(model.stuck()).toEqual(new Map());
  });

  it("leaves any other address drawn from wanted/point", () => {
    const { model } = clocked();
    feed(model, wanted("13", "thrown"), reported("13", "closed"));
    expect(model.positionsByAddress().get("13")).toBe("thrown");
  });

  it("is marked once its report has differed for more than two seconds on a locked transit", () => {
    const { model, tick } = clocked();
    feed(model, locked, reported("12", "closed"), wanted("12", "thrown"));
    tick(2000);
    expect(model.stuck()).toEqual(new Map());
    tick(1);
    expect(model.stuck()).toEqual(new Map([["12", "closed"]]));
  });

  it("is marked when it never reports, a train waiting for it", () => {
    const { model, tick } = clocked();
    feed(model, locked, wanted("12", "thrown"));
    tick(2001);
    expect(model.stuck()).toEqual(new Map([["12", null]]));
  });

  it("is not marked on a transit no train has locked, whatever it reports", () => {
    const { model, tick } = clocked();
    feed(model, wanted("12", "thrown"), reported("12", "closed"));
    tick(10_000);
    expect(model.stuck()).toEqual(new Map());
  });

  it("is not marked once it reports what was asked", () => {
    const { model, tick } = clocked();
    feed(model, locked, wanted("12", "thrown"), reported("12", "closed"));
    tick(1500);
    feed(model, reported("12", "thrown"));
    tick(1500);
    expect(model.stuck()).toEqual(new Map());
  });

  it("is not marked for an address that is not reported", () => {
    const { model, tick } = clocked();
    feed(model, locked, wanted("13", "thrown"), reported("13", "closed"));
    tick(10_000);
    expect(model.stuck()).toEqual(new Map());
  });

  it("says when its mark falls due, so the view can draw it then", () => {
    const { model, tick } = clocked();
    feed(model, wanted("12", "thrown"), reported("12", "closed"));
    expect(model.markDue()).toBeNull();
    feed(model, locked);
    tick(500);
    expect(model.markDue()).toBe(1501);
    tick(1501);
    expect(model.markDue()).toBeNull();
  });

  it("forgets its report when a replay starts over", () => {
    const { model } = clocked();
    feed(model, wanted("12", "thrown"), reported("12", "closed"));
    model.reset();
    expect(model.positionsByAddress()).toEqual(new Map());
  });
});

/**
 * What the page draws of the track a train is on (#1172): the dispatcher's own
 * table, `occupied` on `state/allocation`, each train's blocks and transits tail
 * to head. A lock on no train's list is held ahead. No reading is fed here:
 * a page opened at any moment draws what every other page draws.
 */
describe("what state/allocation says a train occupies", () => {
  const picture = (fields: Record<string, unknown>): Partial<TraceEvent> => ({
    event: "allocation",
    trains: { t: "b" },
    occupied: { t: ["b"] },
    locks: {},
    requests: [],
    ...fields,
  });

  const named = (model: Panel) =>
    [...model.blocks()].flatMap(([block, view]) =>
      view.named === undefined ? [] : [[block, view.named]],
    );

  it("draws the list occupied and the locks beyond it held ahead", () => {
    const model = panel();
    feed(
      model,
      picture({
        occupied: { t: ["a", "sw.main", "b"] },
        locks: { a: "t", "sw.main": "t", b: "t", "jt.back": "t", c: "t" },
      }),
    );
    expect(model.blocks().get("a")).toMatchObject({
      state: "occupied",
      train: "t",
      named: "t",
    });
    expect(model.blocks().get("b")).toMatchObject({
      state: "occupied",
      train: "t",
      named: "t",
    });
    expect(model.blocks().get("c")).toMatchObject({
      state: "locked",
      train: "t",
    });
    expect(model.blocks().get("c")?.named).toBeUndefined();
    expect(claims(model.lit(), "sw1")).toEqual(["occupied"]);
    expect(claims(model.lit(), "p2")).toEqual(["locked"]);
  });

  it("names a train with only a transit on its list in the block trains gives", () => {
    const model = panel();
    feed(
      model,
      picture({
        occupied: { t: ["sw.main"] },
        crossing: { t: "sw.main" },
        locks: { "sw.main": "t" },
      }),
    );
    expect(claims(model.lit(), "sw1")).toEqual(["occupied"]);
    expect(model.blocks().get("b")).toMatchObject({
      named: "t",
      crossing: true,
    });
    expect(model.blocks().get("a")).toEqual({ state: "free" });
  });

  it("draws a train between its sensors with no reading ever fed", () => {
    const model = panel();
    feed(model, picture({ occupied: { t: ["b"] }, locks: { b: "t" } }));
    expect(model.blocks().get("b")).toEqual({
      state: "occupied",
      train: "t",
      named: "t",
    });
  });

  it("names a train passing between blocks in the old, then both, then the new", () => {
    const model = panel();
    const at = (occupied: string[]) => picture({ occupied: { t: occupied } });
    feed(model, at(["a"]));
    expect(named(model)).toEqual([["a", "t"]]);
    feed(model, at(["a", "sw.main", "b"]));
    expect(named(model)).toEqual([
      ["a", "t"],
      ["b", "t"],
    ]);
    feed(model, at(["b"]));
    expect(named(model)).toEqual([["b", "t"]]);
  });

  it("draws the arrow only in the block the train is recorded in", () => {
    const model = panel();
    feed(
      model,
      { event: "facing", facing: { t: "b.A-to-B" }, leading: { t: "head" } },
      picture({ occupied: { t: ["a", "sw.main", "b"] } }),
    );
    expect(model.blocks().get("a")?.toward).toBeUndefined();
    expect(model.blocks().get("b")?.toward).toBe("B");
  });

  it("changes nothing it draws on a settled reading", () => {
    const model = panel();
    feed(model, picture({ occupied: { t: ["b"] }, locks: { b: "t", c: "t" } }));
    const blocks = model.blocks();
    const lit = model.lit();
    const placed = model.placed();
    feed(
      model,
      { event: "settled/sensor", addr: "c.A", occupancy: "occupied" },
      { event: "settled/sensor", addr: "a.A", occupancy: "occupied" },
      { event: "settled/sensor", addr: "b.A", occupancy: "clear" },
    );
    expect(model.blocks()).toEqual(blocks);
    expect(model.lit()).toEqual(lit);
    expect(model.placed()).toEqual(placed);
  });

  it("keeps an idle train's transit lit occupied until the next picture", () => {
    const model = panel();
    feed(
      model,
      picture({
        occupied: { t: ["sw.main", "b"] },
        locks: { "sw.main": "t", b: "t" },
      }),
    );
    expect(claims(model.lit(), "sw1")).toEqual(["occupied"]);
    feed(model, picture({ occupied: { t: ["b"] }, locks: { b: "t" } }));
    expect(model.lit().legs.has("sw1")).toBe(false);
  });

  it("calls a block on a train's list not free, a tail not being a place to drop one", () => {
    const model = panel();
    feed(model, picture({ occupied: { t: ["a", "b"] }, locks: { b: "t" } }));
    expect(model.free("a", "other")).toBe(false);
    expect(model.free("a", "t")).toBe(false);
    expect(model.free("c", "other")).toBe(true);
  });

  it("stops drawing a block released off the list before the next picture", () => {
    const model = panel();
    feed(
      model,
      picture({
        occupied: { t: ["a", "sw.main", "b"] },
        locks: { a: "t", "sw.main": "t", b: "t" },
      }),
      { event: "lock_released", train: "t", resources: ["a", "sw.main"] },
    );
    expect(model.blocks().get("a")).toEqual({ state: "free" });
    expect(model.lit().legs.has("sw1")).toBe(false);
    expect(named(model)).toEqual([["b", "t"]]);
  });

  it("leaves a list alone on another train's release", () => {
    const model = panel();
    feed(model, picture({ occupied: { t: ["b"] }, locks: { b: "t" } }), {
      event: "lock_released",
      train: "other",
      resources: ["b"],
    });
    expect(model.blocks().get("b")).toMatchObject({
      state: "occupied",
      train: "t",
    });
  });

  it("sets the list to the one block a placement names", () => {
    const model = panel();
    feed(
      model,
      picture({
        occupied: { t: ["a", "sw.main", "b"] },
        locks: { a: "t", "sw.main": "t", b: "t" },
      }),
      { event: "train_placed", train: "t", block: "c" },
    );
    expect(model.blocks().get("c")).toMatchObject({
      state: "occupied",
      train: "t",
      named: "t",
    });
    expect(model.blocks().get("a")).toMatchObject({ state: "locked" });
    expect(claims(model.lit(), "sw1")).toEqual(["locked"]);
  });

  it("draws a removed train's residue locked with no name", () => {
    const model = panel();
    feed(model, {
      event: "allocation",
      trains: {},
      occupied: {},
      locks: { a: "gone" },
      requests: [],
    });
    expect(model.blocks().get("a")).toEqual({ state: "locked", train: "gone" });
    expect(named(model)).toEqual([]);
  });

  it("forgets every list on a reset", () => {
    const model = panel();
    feed(model, picture({ occupied: { t: ["sw.main", "b"] } }));
    model.reset();
    expect(model.blocks().get("b")).toEqual({ state: "free" });
    expect(model.lit().legs.size).toBe(0);
  });
});

/**
 * Where a train's name is drawn (#897, #1172): in each block on its `occupied`
 * list, whatever that block's colour, and in the block `trains` gives where the
 * list has none. The picture's `crossing` says it has left that block for a
 * transit.
 */
describe("where a train is named", () => {
  /** t1 standing in `a`, its route through `sw.main` to `b` committed and
   *  locked, and the dispatcher marking it crossing at the grant. */
  const CROSSING = {
    event: "allocation",
    trains: { t1: "a" },
    crossing: { t1: "sw.main" },
    occupied: { t1: ["sw.main"] },
    locks: { a: "t1", "sw.main": "t1", b: "t1" },
    requests: [
      {
        id: "t1-1",
        train: "t1",
        depart: "a.B",
        dest: ["b.A"],
        route: ["a", "sw.main", "b"],
      },
    ],
  };

  /** The run opens with t1 in `a`. */
  function standing(): Panel {
    const model = panel();
    placed(model);
    return model;
  }

  const named = (model: Panel) =>
    [...model.blocks()].flatMap(([block, view]) =>
      view.named === undefined ? [] : [[block, view.named]],
    );

  it("keeps a train's name in the block its route has lit", () => {
    const model = standing();
    feed(model, CROSSING);
    expect(model.blocks().get("a")).toEqual({
      state: "locked",
      train: "t1",
      named: "t1",
      crossing: true,
    });
    expect(model.shows("t1", "a")).toBe(true);
    expect(named(model)).toEqual([["a", "t1"]]);
  });

  it("keeps it in a block a committed route heads through", () => {
    // A lock the dispatcher has not yet granted on `a`, the block t1 stands
    // in, leaves it committed: the name is drawn whatever the colour.
    const model = standing();
    const held = {
      ...CROSSING,
      crossing: {},
      locks: { "sw.main": "t1", b: "t1" },
    };
    feed(model, { ...held, occupied: { t1: ["a"] } });
    expect(model.blocks().get("a")).toMatchObject({
      state: "occupied",
      named: "t1",
    });
    feed(model, { ...held, occupied: { t1: [] } });
    expect(model.blocks().get("a")).toMatchObject({
      state: "committed",
      named: "t1",
    });
  });

  it("names a crossing train in both blocks while both are on its list", () => {
    const model = standing();
    feed(model, { ...CROSSING, occupied: { t1: ["a", "sw.main", "b"] } });
    expect(named(model)).toEqual([
      ["a", "t1"],
      ["b", "t1"],
    ]);
    feed(model, { ...CROSSING, occupied: { t1: ["sw.main", "b"] } });
    expect(named(model)).toEqual([["b", "t1"]]);
  });

  it("names it in the block it left while no block is on its list", () => {
    const model = standing();
    feed(model, CROSSING);
    expect(named(model)).toEqual([["a", "t1"]]);
  });

  it("names a train the run took off nowhere, though its block is held", () => {
    // ADR-0069: the block it reads occupied in stays held by it until it
    // reads clear, drawn as locked track with no marker.
    const model = standing();
    feed(model, {
      event: "allocation",
      trains: {},
      occupied: {},
      locks: { a: "t1" },
      requests: [],
    });
    expect(named(model)).toEqual([]);
    expect(model.blocks().get("a")).toEqual({ state: "locked", train: "t1" });
  });

  it("stands in one again once the picture says it arrived", () => {
    // The mark is written at the grant and dropped when the head is in.
    const model = panel();
    feed(model, CROSSING, {
      ...CROSSING,
      trains: { t1: "b" },
      crossing: {},
      occupied: { t1: ["sw.main", "b"] },
    });
    expect(model.blocks().get("b")).toMatchObject({
      state: "occupied",
      train: "t1",
      named: "t1",
    });
    expect(model.blocks().get("b")?.crossing).toBeUndefined();
    expect(model.placed()).toEqual([{ train: "t1", block: "b" }]);
  });

  it("is forgotten when a replay starts over", () => {
    const model = standing();
    feed(model, CROSSING);
    model.reset();
    expect(named(model)).toEqual([]);
  });
});

/**
 * What the detectors dispute (#153). At every power value the dispatcher
 * compares its placement against the occupancy the layout has reported and
 * publishes the two contradictions; the panel marks them, because they are
 * where a person is sent first. It judges none of it — which blocks were
 * reported on at all is knowledge only the dispatcher has.
 */
/**
 * The sensors not reporting (#1153). `layout` lists them and says why; the
 * panel words them for a person and marks their blocks. A sensor that stopped
 * is a fault wherever the railroad stands; one never heard is what a railroad
 * with no sensors wired yet looks like, so it is said only where a train
 * depends on it.
 */
describe("the sensors not reporting", () => {
  const unheard = (sensor: string, reason = "no report since start") => ({
    sensor,
    reason,
    reported: false,
  });
  const stopped = (sensor: string, reason = "no report for 3 s") => ({
    sensor,
    reason,
    reported: true,
  });
  const row = (...sensors: unknown[]) => ({
    event: "unknown_sensors",
    sensors,
  });

  it("says those that stopped, grouped by reason", () => {
    const model = panel();
    feed(
      model,
      row(
        stopped("a.A"),
        stopped("a.B"),
        stopped("b.A", "camera offline"),
        stopped("c.B"),
      ),
    );
    expect(model.unknownSensorFaults()).toEqual([
      "a.A, a.B, c.B: no report for 3 s",
      "b.A: camera offline",
    ]);
  });

  it("takes the fault off once the row no longer lists them", () => {
    const model = panel();
    feed(model, row(stopped("a.A")), row());
    expect(model.unknownSensorFaults()).toEqual([]);
  });

  it("names four in a group, and counts five", () => {
    const model = panel();
    const listed = ["a.A", "a.B", "b.A", "b.B", "c.A"].map((sensor) =>
      stopped(sensor),
    );
    feed(model, row(...listed.slice(0, 4)));
    expect(model.unknownSensorFaults()).toEqual([
      "a.A, a.B, b.A, b.B: no report for 3 s",
    ]);
    feed(model, row(...listed));
    expect(model.unknownSensorFaults()).toEqual([
      "5 sensors: no report for 3 s",
    ]);
  });

  it("says nothing of those never heard in manual, or before the mode is said", () => {
    const model = panel();
    feed(model, row(unheard("a.A")));
    expect(model.unknownSensorFaults()).toEqual([]);
    feed(model, { event: "driving", driving: "manual" });
    expect(model.unknownSensorFaults()).toEqual([]);
  });

  it("says one line of those never heard in automatic, counting blocks", () => {
    const model = panel();
    feed(
      model,
      { event: "driving", driving: "automatic" },
      row(unheard("a.A"), unheard("a.B"), unheard("b.A")),
    );
    expect(model.unknownSensorFaults()).toEqual([
      "automatic: 2 of 3 blocks have no sensor report",
    ]);
  });

  it("says both kinds together, those that stopped first", () => {
    const model = panel();
    feed(
      model,
      { event: "driving", driving: "automatic" },
      row(unheard("a.A"), stopped("b.A")),
    );
    expect(model.unknownSensorFaults()).toEqual([
      "b.A: no report for 3 s",
      "automatic: 1 of 3 blocks have no sensor report",
    ]);
  });

  it("marks a block with either kind listed, and no other", () => {
    const model = panel();
    feed(model, row(unheard("a.A"), stopped("b.B")));
    const blocks = model.blocks();
    expect(blocks.get("a")?.unknownSensor).toBe(true);
    expect(blocks.get("b")?.unknownSensor).toBe(true);
    expect(blocks.get("c")?.unknownSensor).toBeUndefined();
  });

  it("marks a block over whatever state it is in, beside a dispute", () => {
    const model = panel();
    feed(
      model,
      {
        event: "allocation",
        trains: { t1: "a" },
        crossing: {},
        occupied: { t1: ["a"] },
        locks: { a: "t1" },
        requests: [],
      },
      { event: "disputed", blocks: ["a"] },
      row(stopped("a.A")),
    );
    expect(model.blocks().get("a")).toMatchObject({
      state: "occupied",
      dispute: "occupied",
      unknownSensor: true,
    });
  });

  it("takes the mark off once the row no longer lists it", () => {
    const model = panel();
    feed(model, row(stopped("a.A")), row());
    expect(model.blocks().get("a")?.unknownSensor).toBeUndefined();
  });

  /** A list read in part would take a fault off the band while the sensor is
   *  still silent, so the row is all or nothing, as the dispatcher reads it. */
  it.each([
    ["no list", { event: "unknown_sensors" }],
    ["a list that is not one", { event: "unknown_sensors", sensors: "a.A" }],
    ["an entry that is no object", row(stopped("b.A"), "a.A")],
    [
      "an entry naming no sensor",
      row(stopped("b.A"), { reason: "x", reported: true }),
    ],
    ["a sensor of no end", row(stopped("b.A"), stopped("a"))],
    ["a sensor of another end", row(stopped("b.A"), stopped("a.C"))],
    [
      "a reason that is no string",
      row(stopped("b.A"), { ...stopped("a.A"), reason: 3 }),
    ],
    [
      "a reported that is no boolean",
      row(stopped("b.A"), { ...stopped("a.A"), reported: 1 }),
    ],
  ])("ignores an unreadable row: %s", (_, unreadable) => {
    const model = panel();
    feed(model, row(stopped("a.B")), unreadable);
    expect(model.unknownSensorFaults()).toEqual(["a.B: no report for 3 s"]);
    expect(model.blocks().get("b")?.unknownSensor).toBeUndefined();
  });

  it("forgets the list on a reset", () => {
    const model = panel();
    feed(model, row(stopped("a.A")));
    model.reset();
    expect(model.unknownSensorFaults()).toEqual([]);
    expect(model.blocks().get("a")?.unknownSensor).toBeUndefined();
  });

  it("keeps the later of two rows delivered backwards", () => {
    const model = panel();
    feed(model, { ...row(), at: 2 }, { ...row(stopped("a.A")), at: 1 });
    expect(model.unknownSensorFaults()).toEqual([]);
  });

  /** Running without sensors (#1322), the sensors not reporting are faults
   *  the owner already knows about: the band says the one thing that is
   *  true instead, and no block is marked. */
  describe("while the railroad runs without sensors", () => {
    const unreported = () => {
      const model = panel();
      feed(
        model,
        { event: "driving", driving: "automatic" },
        row(stopped("a.A"), unheard("b.A")),
      );
      return model;
    };

    it("says them with the setting off", () => {
      const model = unreported();
      expect(model.faults()).toEqual([
        "a.A: no report for 3 s",
        "automatic: 1 of 3 blocks have no sensor report",
      ]);
    });

    it("says none of them, and says trains are driven by throttle", () => {
      const model = unreported();
      model.withoutSensors = true;
      expect(model.unknownSensorFaults()).toEqual([]);
      expect(model.faults()).toEqual(["without sensors: trains are driven by throttle"]);
    });

    it("marks no block", () => {
      const model = unreported();
      model.withoutSensors = true;
      for (const view of model.blocks().values()) expect(view.unknownSensor).toBeUndefined();
    });
  });
});

/**
 * The trains `layout` stopped for not arriving within the arrival allowance
 * (#1192): one fault per train in the band, and a mark on each block that
 * names it.
 */
describe("the trains overdue", () => {
  const late = (train: string, reason = "no arrival for 60 s") => ({
    train,
    into: "b",
    reason,
  });
  const row = (...trains: unknown[]) => ({ event: "overdue", trains });
  const overdue = (model: Panel) =>
    [...model.blocks()].flatMap(([block, view]) =>
      view.overdue === undefined ? [] : [block],
    );

  /** t1 standing in `a`, and t2 in `c`. */
  function standing(): Panel {
    const model = panel();
    feed(model, {
      event: "allocation",
      trains: { t1: "a", t2: "c" },
      crossing: {},
      occupied: { t1: ["a"], t2: ["c"] },
      locks: { a: "t1", c: "t2" },
      requests: [],
    });
    return model;
  }

  it("says each train listed, one line each, with its own reason", () => {
    const model = panel();
    feed(model, row(late("IC 2"), late("RE 4")));
    expect(model.overdueFaults()).toEqual([
      "IC 2: no arrival for 60 s",
      "RE 4: no arrival for 60 s",
    ]);
    feed(model, row(late("IC 2"), late("RE 4", "no arrival for 90 s")));
    expect(model.overdueFaults()).toEqual([
      "IC 2: no arrival for 60 s",
      "RE 4: no arrival for 90 s",
    ]);
  });

  it("takes the fault off once the row no longer lists the train", () => {
    const model = panel();
    feed(model, row(late("IC 2")), row());
    expect(model.overdueFaults()).toEqual([]);
  });

  it("marks the block that names a listed train, and no other", () => {
    const model = standing();
    feed(model, row(late("t1")));
    expect(overdue(model)).toEqual(["a"]);
    expect(model.blocks().get("a")).toMatchObject({
      state: "occupied",
      named: "t1",
      overdue: true,
    });
  });

  it("marks both blocks while the train passes from one to the next", () => {
    const model = standing();
    feed(
      model,
      {
        event: "allocation",
        trains: { t1: "a", t2: "c" },
        crossing: { t1: "sw.main" },
        occupied: { t1: ["a", "sw.main", "b"], t2: ["c"] },
        locks: { a: "t1", "sw.main": "t1", b: "t1", c: "t2" },
        requests: [],
      },
      row(late("t1")),
    );
    expect(overdue(model)).toEqual(["a", "b"]);
  });

  it("marks the block trains gives while the train crosses a transit", () => {
    const model = standing();
    feed(
      model,
      {
        event: "allocation",
        trains: { t1: "a", t2: "c" },
        crossing: { t1: "sw.main" },
        occupied: { t1: ["sw.main"], t2: ["c"] },
        locks: { "sw.main": "t1", b: "t1", c: "t2" },
        requests: [],
      },
      row(late("t1")),
    );
    expect(overdue(model)).toEqual(["a"]);
  });

  it("takes the mark off once the row empties", () => {
    const model = standing();
    feed(model, row(late("t1")), row());
    expect(overdue(model)).toEqual([]);
  });

  /** A list read in part would take a train off the band while it still
   *  stands stopped, so the row is all or nothing. */
  it.each([
    ["no list", { event: "overdue" }],
    ["a list that is not one", { event: "overdue", trains: "t2" }],
    ["an entry that is no object", row(late("t2"), "t2")],
    ["an entry naming no train", row(late("t2"), { into: "b", reason: "x" })],
    ["an empty train", row(late("t2"), late(""))],
    ["an into that is no string", row(late("t2"), { ...late("t1"), into: 3 })],
    [
      "a reason that is no string",
      row(late("t2"), { ...late("t1"), reason: null }),
    ],
  ])("ignores an unreadable row: %s", (_, unreadable) => {
    const model = standing();
    feed(model, row(late("t1")), unreadable);
    expect(model.overdueFaults()).toEqual(["t1: no arrival for 60 s"]);
    expect(overdue(model)).toEqual(["a"]);
  });

  it("forgets the row on a reset", () => {
    const model = panel();
    feed(model, row(late("t1")));
    model.reset();
    expect(model.overdueFaults()).toEqual([]);
  });

  it("keeps the later of two rows delivered backwards", () => {
    const model = panel();
    feed(model, { ...row(), at: 2 }, { ...row(late("t1")), at: 1 });
    expect(model.overdueFaults()).toEqual([]);
  });
});

/**
 * Which trains are on the layout, and where each of them stands (#169).
 *
 * The roster pane lists them and the stock view's train editor reads them, and
 * both read this one answer: **placed** is presence in the run's picture, and a train
 * that is not in it is off the layout
 * ([ADR-0039](../../docs/adr/0039-a-train-may-be-off-the-layout.md)).
 */
describe("the trains the run has placed", () => {
  it("names each with the block it stands in, in one order", () => {
    const model = panel();
    feed(model, {
      event: "allocation",
      trains: { t2: "b", t1: "a" },
      occupied: { t2: ["b"], t1: ["a"] },
      locks: { a: "t1", b: "t2" },
      requests: [],
    });
    expect(model.placed()).toEqual([
      { train: "t1", block: "a" },
      { train: "t2", block: "b" },
    ]);
  });

  /** A train between two blocks is on the layout as much as a standing one —
   *  it is holding a transit — and stands in none, which is what the pane
   *  says of it and what the train editor reads. */
  it("keeps a crossing train, standing in no block", () => {
    const model = panel();
    feed(model, {
      event: "allocation",
      trains: { t1: "a" },
      crossing: { t1: "sw.main" },
      occupied: { t1: ["a", "sw.main"] },
      locks: { a: "t1", "sw.main": "t1", b: "t1" },
      requests: [],
    });
    expect(model.placed()).toEqual([{ train: "t1", block: null }]);
  });

  /** A train whose head is in the next block and whose tail has not cleared
   *  the last one is in two blocks at once, and is one train: the pane draws
   *  it one row, in the block it is arriving in. */
  it("draws a train holding two blocks once, in the newer of them", () => {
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
      { event: "lock_granted", train: "t1", resources: ["b"] },
      {
        event: "allocation",
        trains: { t1: "b" },
        occupied: { t1: ["a", "b"] },
        locks: { a: "t1", b: "t1" },
        requests: [],
      },
    );
    expect(model.placed()).toEqual([{ train: "t1", block: "b" }]);
  });

  it("has nothing to say about an empty layout", () => {
    const model = panel();
    expect(model.placed()).toEqual([]);
    feed(model, { event: "allocation", trains: {}, occupied: {}, locks: {}, requests: [] });
    expect(model.placed()).toEqual([]);
  });
});

/**
 * Which blocks a train may be put in by hand (#831): the dispatcher's
 * `DispatchState.free()`, read off `state/allocation` — no train standing
 * there, no other train's lock, and on no other train's remaining route.
 * Power is not asked: a placement is accepted at any power (BUS.md,
 * `placement_wanted`).
 */
describe("which blocks are free to place in", () => {
  it("calls a block nothing claims free", () => {
    const model = panel();
    placed(model);
    expect(model.free("b", "t2")).toBe(true);
  });

  /** The dispatcher's rule of #1440: placing a train where it stands ends
   *  its requests and leaves it there. */
  it("calls the block a train stands in free to it, and not to another", () => {
    const model = panel();
    placed(model);
    expect(model.free("a", "t2")).toBe(false);
    expect(model.free("a", "t1")).toBe(true);
  });

  it("calls a block another train holds the lock on not free", () => {
    const model = panel();
    feed(model, {
      event: "allocation",
      trains: { t1: "a" },
      occupied: { t1: ["a"] },
      locks: { a: "t1", b: "t1" },
      requests: [],
    });
    expect(model.free("b", "t2")).toBe(false);
  });

  /** Under `Incremental` a committed route runs on ahead of its locks, and a
   *  block on it is claimed all the same. */
  it("calls a block on another train's remaining route not free", () => {
    const model = panel();
    feed(model, {
      event: "allocation",
      trains: { t1: "a" },
      occupied: { t1: ["a"] },
      locks: { a: "t1" },
      requests: [
        {
          id: "r1",
          train: "t1",
          depart: "a.B",
          dest: ["c.A"],
          route: ["a", "sw.side", "c"],
        },
      ],
    });
    expect(model.free("c", "t2")).toBe(false);
    expect(model.free("b", "t2")).toBe(true);
  });

  /** The placement cancels the train's own request before the dispatcher
   *  asks, so what that request claims is no obstacle to it. */
  it("leaves the train's own route and its own locks out", () => {
    const model = panel();
    feed(model, {
      event: "allocation",
      trains: { t1: "a" },
      occupied: { t1: ["a"] },
      locks: { a: "t1", "sw.side": "t1", c: "t1" },
      requests: [
        {
          id: "r1",
          train: "t1",
          depart: "a.B",
          dest: ["c.A"],
          route: ["a", "sw.side", "c"],
        },
      ],
    });
    expect(model.free("c", "t1")).toBe(true);
    expect(model.free("c", "t2")).toBe(false);
  });

  /** What a request has already run through is behind it, not claimed. */
  it("calls a block the route has left behind free", () => {
    const model = panel();
    feed(model, {
      event: "allocation",
      trains: { t1: "c" },
      occupied: { t1: ["c"] },
      locks: { c: "t1" },
      requests: [
        {
          id: "r1",
          train: "t1",
          depart: "a.B",
          dest: ["b.B"],
          route: ["a", "sw.side", "c", "jt.back", "b"],
        },
      ],
    });
    expect(model.free("a", "t2")).toBe(true);
    expect(model.free("b", "t2")).toBe(false);
  });
});

/**
 * The roster pane's rows: what the railroad owns joined to what the run has
 * (#170). Two sources because they are two things — the store says what stock
 * there is, the bus says where it stands (ADR-0010).
 */
describe("the roster's rows", () => {
  const STOCK = {
    goods: { length: 400, locomotive: "BR 218" },
    shunter: { length: 200, locomotive: null },
  };

  it("marks the placed trains and leaves the rest off the layout", () => {
    expect(roster(STOCK, [{ train: "goods", block: "a" }])).toEqual([
      {
        train: "goods",
        block: "a",
        length: 400,
        placed: true,
        locomotive: "BR 218",
      },
      {
        train: "shunter",
        block: null,
        length: 200,
        placed: false,
        locomotive: null,
      },
    ]);
  });

  /** A railroad at rest says what stock it has without saying where any of it
   *  stands (ADR-0039). */
  it("lists the whole roster with nothing on the layout", () => {
    expect(roster(STOCK, []).map((row) => row.placed)).toEqual([false, false]);
  });

  /** A train the picture has and the roster does not is on the layout, and a
   *  pane that hid it would hide what the operator can see. Its length is
   *  blank rather than nought: nothing the page has read names one. */
  it("keeps a placed train the roster does not name", () => {
    expect(roster({}, [{ train: "ghost", block: null }])).toEqual([
      {
        train: "ghost",
        block: null,
        length: null,
        placed: true,
        locomotive: null,
      },
    ]);
  });
});

/** The photo a block shows is its train's first locomotive, off the roster
 *  the pane's photos come from (#1018). */
describe("the locomotives the blocks show", () => {
  it("gives the model of each train a block names that has one", () => {
    const blocks = new Map([
      ["a", { state: "occupied" as const, train: "goods", named: "goods" }],
      ["b", { state: "occupied" as const, train: "goods", named: "goods" }],
      ["c", { state: "occupied" as const, train: "rake", named: "rake" }],
      ["d", { state: "locked" as const, train: "express" }],
      ["e", { state: "occupied" as const, train: "ghost", named: "ghost" }],
    ]);
    const stock = {
      goods: { length: 400, locomotive: "BR 218" },
      rake: { length: 300, locomotive: null },
      express: { length: 1100, locomotive: "Re 460" },
    };
    expect(locomotives(stock, blocks)).toEqual(new Map([["goods", "BR 218"]]));
  });
});

describe("a refused placement", () => {
  /** The pane's wording, one line per reason in the generated set (#1011). */
  it("words each reason, naming the block the gesture named", () => {
    expect(refusal("unknown_train", null)).toBe("not on the roster");
    expect(refusal("unknown_block", "q")).toBe("q is not on the drawing");
    expect(refusal("not_free", "b")).toBe("b is not free");
  });

  /** A dispatcher newer than the page: said as it came. */
  it("says a reason it has no words for as it came", () => {
    expect(refusal("haunted", "b")).toBe("haunted");
  });

  it("keeps the last refusal for each train", () => {
    const model = panel();
    feed(
      model,
      { event: "placement_refused", train: "t1", block: "b", reason: "unknown_block" },
      {
        event: "placement_refused",
        train: "t1",
        block: "a",
        reason: "not_free",
      },
      {
        event: "placement_refused",
        train: "t2",
        block: null,
        reason: "unknown_train",
      },
    );
    expect(model.refused()).toEqual(
      new Map([
        ["t1", "a is not free"],
        ["t2", "not on the roster"],
      ]),
    );
  });

  it("forgets it once the train is placed, removed or picked up", () => {
    const model = panel();
    feed(
      model,
      { event: "placement_refused", train: "t1", block: "b", reason: "not_free" },
      { event: "placement_refused", train: "t2", block: "b", reason: "not_free" },
      { event: "placement_refused", train: "t3", block: "b", reason: "not_free" },
      { event: "train_placed", train: "t1", block: "a" },
      { event: "train_removed", train: "t2" },
    );
    model.picked("t3");
    expect(model.refused()).toEqual(new Map());
  });

  it("puts it on the train's roster row", () => {
    expect(
      roster(
        { goods: { length: 400, locomotive: null } },
        [],
        new Map([["goods", "b is not free"]]),
      ),
    ).toEqual([
      {
        train: "goods",
        block: null,
        length: 400,
        placed: false,
        locomotive: null,
        refused: "b is not free",
      },
    ]);
  });
});

describe("the detectors' dispute", () => {
  const STANDING = {
    event: "allocation",
    trains: { t1: "a" },
    crossing: {},
    occupied: { t1: ["a"] },
    locks: { a: "t1" },
    requests: [],
  };

  it("marks a block held ahead whatever the block's state", () => {
    const model = panel();
    feed(model, STANDING, { event: "disputed", blocks: ["a"] });
    expect(model.blocks().get("a")).toMatchObject({
      state: "occupied",
      train: "t1",
      dispute: "occupied",
    });
  });

  it("says a disputed block reads occupied, with nothing in it", () => {
    const model = panel();
    feed(model, STANDING, { event: "disputed", blocks: ["b"] });
    expect(model.blocks().get("b")).toEqual({
      state: "free",
      dispute: "occupied",
    });
  });

  it("marks nothing else on the railroad", () => {
    const model = panel();
    feed(model, STANDING, { event: "disputed", blocks: ["b"] });
    expect(model.blocks().get("c")?.dispute).toBeUndefined();
  });

  it("replaces the whole set, the topic being last-value", () => {
    // Which is how it empties as the railroad is walked: each placement
    // republishes what is left, and an entry resolved simply is not in it.
    const model = panel();
    feed(
      model,
      STANDING,
      { event: "disputed", blocks: ["b"] },
      { event: "disputed", blocks: [] },
    );
    expect(model.blocks().get("b")?.dispute).toBeUndefined();
  });

  it("is forgotten when the model starts over", () => {
    const model = panel();
    feed(model, STANDING, { event: "disputed", blocks: ["b"] });
    model.reset();
    expect(model.blocks().get("b")?.dispute).toBeUndefined();
  });

  it("marks them with the power on", () => {
    const model = panel();
    feed(
      model,
      STANDING,
      { event: "power", power: "on" },
      { event: "disputed", blocks: ["b"] },
    );
    expect(model.blocks().get("b")?.dispute).toBe("occupied");
  });

  it("names the blocks in one line for the band", () => {
    const model = panel();
    feed(model, STANDING, { event: "disputed", blocks: ["b", "c"] });
    expect(model.disputeFaults()).toEqual([
      "b, c: a sensor reads occupied and no train explains it",
    ]);
  });

  it("names four in a group, and counts five", () => {
    const model = panel();
    const blocks = ["a", "b", "c", "d", "e"];
    feed(model, STANDING, { event: "disputed", blocks: blocks.slice(0, 4) });
    expect(model.disputeFaults()).toEqual([
      "a, b, c, d: a sensor reads occupied and no train explains it",
    ]);
    feed(model, { event: "disputed", blocks });
    expect(model.disputeFaults()).toEqual([
      "5 blocks: a sensor reads occupied and no train explains it",
    ]);
  });

  it("hands back what is outstanding", () => {
    const model = panel();
    feed(model, STANDING, { event: "disputed", blocks: ["b"] });
    expect(model.disputes()).toEqual({ blocks: ["b"] });
  });

  it("is outstanding in nothing where the two agree", () => {
    expect(panel().disputes()).toEqual({ blocks: [] });
  });
});

/** Whether a train may move at all (ADR-0041): the layout's own value, read
 *  and never derived. The layout states it from its constructor, so a joined
 *  session has been told, and silence is a page that has joined none. */
describe("whether the rails have power", () => {
  it("says nothing before the layout has", () => {
    expect(panel().power).toBeNull();
  });

  it("takes the value the topic carries", () => {
    const model = panel();
    feed(model, { event: "power", power: "off" });
    expect(model.power).toBe("off");
    feed(model, { event: "power", power: "draining" });
    expect(model.power).toBe("draining");
    feed(model, { event: "power", power: "on" });
    expect(model.power).toBe("on");
  });

  /** As `tc49.lib.payload.power` reads it: the retired `stopped`, and any
   *  other word outside the three, is `off` (ADR-0078, #834). */
  it("reads a word outside the three as off", () => {
    const model = panel();
    feed(model, { event: "power", power: "on" });
    feed(model, { event: "power", power: "stopped" });
    expect(model.power).toBe("off");
    feed(model, { event: "power", power: "on" });
    feed(model, { event: "power" });
    expect(model.power).toBe("off");
  });

  it("is forgotten when the model starts over", () => {
    const model = panel();
    feed(model, { event: "power", power: "off" });
    model.reset();
    expect(model.power).toBeNull();
  });
});

/**
 * What the hardware says is wrong with the supply, in its own words
 * (BUS.md, device vocabulary; #602).
 *
 * The one device row a view reads. `power` on it is the translator's own
 * reading and `layout` folds it into `state/power`, which is what the picture
 * draws; what only this row carries is the free-text `reason`, and a tripped
 * district has nowhere else to be said — a district reaches no topic, so the
 * frame reads like a railroad with nothing wrong with it unless the reason is
 * read ([ADR-0050](../../docs/adr/0050-broken-hardware-is-reported-never-worked-around.md)).
 */
describe("what the hardware says about the supply", () => {
  it("says nothing before the hardware has", () => {
    expect(panel().fault).toBeNull();
  });

  /** Whichever way `power` stands. A trip while the other districts are
   *  powered reads `on`, and the reason is the whole of what says so. */
  it("keeps the reason the row carries, powered or dark", () => {
    const model = panel();
    feed(model, {
      event: "device/track",
      power: "on",
      reason: "district B tripped",
    });
    expect(model.fault).toBe("district B tripped");
    feed(model, {
      event: "device/track",
      power: "off",
      reason: "no station on /dev/ttyACM0",
    });
    expect(model.fault).toBe("no station on /dev/ttyACM0");
  });

  /** A row without one is a supply with nothing wrong with it: the trip is a
   *  condition that holds until somebody resets it, and the frame that stops
   *  naming it is the hardware saying it is over. */
  it("clears on a frame that carries no reason", () => {
    const model = panel();
    feed(model, {
      event: "device/track",
      power: "on",
      reason: "district B tripped",
    });
    feed(model, { event: "device/track", power: "on" });
    expect(model.fault).toBeNull();
  });

  /** Free text, so anything that is not a sentence says nothing: an empty
   *  string is a chip with nothing in it, and a number is a publisher this
   *  page cannot read. */
  it("reads nothing off a reason that is not words", () => {
    const model = panel();
    feed(model, {
      event: "device/track",
      power: "on",
      reason: "district B tripped",
    });
    feed(model, { event: "device/track", power: "on", reason: "" });
    expect(model.fault).toBeNull();
    feed(model, {
      event: "device/track",
      power: "on",
      reason: "district B tripped",
    });
    feed(model, { event: "device/track", power: "on", reason: 7 });
    expect(model.fault).toBeNull();
  });

  /** The desired supply is a different row under the same leaf, and it
   *  carries no reason: `layout` writing what it wants of the hardware must
   *  not read as the hardware answering (`model/trace.ts`). */
  it("is untouched by what the supply was asked for", () => {
    const model = panel();
    feed(model, {
      event: "device/track",
      power: "on",
      reason: "district B tripped",
    });
    feed(model, { event: "wanted/track", power: "off" });
    expect(model.fault).toBe("district B tripped");
  });

  it("is forgotten when the model starts over", () => {
    const model = panel();
    feed(model, {
      event: "device/track",
      power: "on",
      reason: "district B tripped",
    });
    model.reset();
    expect(model.fault).toBeNull();
  });
});

/**
 * The band's faults as one list (#1186): the supply's, each broken rule, each
 * dispute, the sensors not reporting and the trains overdue (#1192), in that
 * order and in the band's words.
 */
describe("the band's faults", () => {
  it("lists each kind in band order, a broken rule prefixed by who found it", () => {
    const model = panel();
    feed(
      model,
      {
        event: "unknown_sensors",
        sensors: [
          { sensor: "a.A", reason: "no report for 3 s", reported: true },
        ],
      },
      { event: "disputed", blocks: ["b"] },
      { event: "broken", rules: ["a locked twice"] },
      { event: "device/track", power: "on", reason: "district B tripped" },
      {
        event: "overdue",
        trains: [{ train: "t1", into: "b", reason: "no arrival for 60 s" }],
      },
    );
    expect(model.faults()).toEqual([
      "district B tripped",
      "dispatcher: a locked twice",
      "b: a sensor reads occupied and no train explains it",
      "a.A: no report for 3 s",
      "t1: no arrival for 60 s",
    ]);
  });

  it("says the railroad runs without sensors where the sensor chips go (#1322)", () => {
    const model = panel();
    model.withoutSensors = true;
    feed(
      model,
      {
        event: "unknown_sensors",
        sensors: [
          { sensor: "a.A", reason: "no report for 3 s", reported: true },
        ],
      },
      { event: "disputed", blocks: ["b"] },
      {
        event: "overdue",
        trains: [{ train: "t1", into: "b", reason: "no arrival for 60 s" }],
      },
    );
    expect(model.faults()).toEqual([
      "b: a sensor reads occupied and no train explains it",
      "without sensors: trains are driven by throttle",
      "t1: no arrival for 60 s",
    ]);
  });

  it("is empty where nothing is wrong", () => {
    expect(panel().faults()).toEqual([]);
  });
});

/**
 * What each block end's detector reads (#898): the `sensor` report
 * naming that end, kept as it came so the run view can show it while
 * the layout is being debugged. Read and never folded: which blocks are
 * occupied is the picture's `occupied`, and no block's colour comes from here.
 */
describe("what the detectors read", () => {
  it("reads nothing before a detector has", () => {
    expect(panel().detected().size).toBe(0);
  });

  it("keeps each end's reading by the end its report names", () => {
    const model = panel();
    feed(
      model,
      { event: "sensor", addr: "a.A", occupancy: "occupied" },
      { event: "sensor", addr: "a.B", occupancy: "clear" },
      {
        event: "sensor",
        addr: "b.A",
        occupancy: "unknown",
        reason: "camera down",
      },
    );
    expect(model.detected()).toEqual(
      new Map([
        ["a.A", "occupied"],
        ["a.B", "clear"],
        ["b.A", "unknown"],
      ]),
    );
  });

  it("takes the last reading at an end", () => {
    const model = panel();
    feed(
      model,
      { event: "sensor", addr: "a.A", occupancy: "occupied" },
      { event: "sensor", addr: "a.A", occupancy: "clear" },
    );
    expect(model.detected().get("a.A")).toBe("clear");
  });

  /** A word outside the three is a detector this page cannot read, which
   *  is what `unknown` says; a report with no address is about no end. */
  it("reads a word it does not know as unknown, and a report with no end as nothing", () => {
    const model = panel();
    feed(
      model,
      { event: "sensor", addr: "a.A", occupancy: "lit" },
      { event: "sensor", occupancy: "occupied" },
    );
    expect(model.detected()).toEqual(new Map([["a.A", "unknown"]]));
  });

  it("is forgotten when the model starts over", () => {
    const model = panel();
    feed(model, { event: "sensor", addr: "a.A", occupancy: "occupied" });
    model.reset();
    expect(model.detected().size).toBe(0);
  });
});

/** Whether any train is crossing (ADR-0078): the dispatcher's own
 *  value on `state/moving`, read and never derived. A row that carries no
 *  boolean says nothing rather than saying false (#408). */
describe("whether anything is moving", () => {
  it("says nothing at all before the dispatcher has said", () => {
    expect(panel().moving).toBe(null);
  });

  it("takes the boolean the row carries", () => {
    const model = panel();
    feed(model, { event: "moving", moving: true });
    expect(model.moving).toBe(true);
    feed(model, { event: "moving", moving: false });
    expect(model.moving).toBe(false);
  });

  it("reads a row without a boolean as nothing said", () => {
    const model = panel();
    feed(model, { event: "moving", moving: true });
    feed(model, { event: "moving" });
    expect(model.moving).toBe(null);
  });

  /** `state/run` carries `moving` until #834 retires it, and it is no longer
   *  what this reads. */
  it("reads nothing off state/run", () => {
    const model = panel();
    feed(model, { event: "run", run: "held", moving: false });
    expect(model.moving).toBe(null);
  });

  it("is forgotten when the model starts over", () => {
    const model = panel();
    feed(model, { event: "moving", moving: true });
    model.reset();
    expect(model.moving).toBe(null);
  });
});

/** The railroad's driving mode (ADR-0079): `layout`'s own value on
 *  `state/driving`, read and never derived, an unreadable row reading as
 *  `manual` (BUS.md). */
describe("the driving mode", () => {
  it("says nothing before layout has said", () => {
    expect(panel().driving).toBe(null);
  });

  it("takes the mode the row carries", () => {
    const model = panel();
    feed(model, { event: "driving", driving: "automatic" });
    expect(model.driving).toBe("automatic");
    feed(model, { event: "driving", driving: "manual" });
    expect(model.driving).toBe("manual");
  });

  it("reads an unreadable row as manual", () => {
    const model = panel();
    feed(model, { event: "driving", driving: "automatic" });
    feed(model, { event: "driving", driving: "auto" });
    expect(model.driving).toBe("manual");
  });

  it("is forgotten when the model starts over", () => {
    const model = panel();
    feed(model, { event: "driving", driving: "automatic" });
    model.reset();
    expect(model.driving).toBe(null);
  });
});

/** The stamp every state payload carries (#240): a page is a consumer of
 *  state topics like any other, and two values of one topic can come off the
 *  wire in the order they were not published in. */
describe("a state value that arrives out of order", () => {
  it("keeps the later of two the wire handed over backwards", () => {
    const model = panel();
    // The supply went off, then came back on; the two arrive the other way
    // about. Showing a person the `off` would be the failure the stamp is
    // for — a page saying the rails are dead over live track.
    feed(
      model,
      { event: "power", at: 20, power: "on" },
      { event: "power", at: 10, power: "off" },
    );
    expect(model.power).toBe("on");
  });

  it("lets an equal stamp replace", () => {
    const model = panel();
    feed(
      model,
      { event: "power", at: 10, power: "on" },
      { event: "power", at: 10, power: "off" },
    );
    expect(model.power).toBe("off");
  });

  it("takes an unstamped value and starts ordering again", () => {
    const model = panel();
    feed(
      model,
      { event: "power", at: 20, power: "on" },
      { event: "power", power: "draining" },
      { event: "power", at: 1, power: "off" },
    );
    expect(model.power).toBe("off");
  });

  it("orders each state topic against itself alone", () => {
    const model = panel();
    feed(
      model,
      { event: "power", at: 20, power: "off" },
      { event: "driving", at: 1, driving: "automatic" },
    );
    expect(model.driving).toBe("automatic");
  });

  it("orders no event, however late", () => {
    // Gated on the leaf being a state topic's and never on a payload
    // carrying a number: an event reports something that happened, and the
    // second of these two must land whatever it says about when it was sent.
    const model = panel();
    placed(model);
    feed(
      model,
      { event: "lock_granted", at: 20, train: "t1", resources: ["b"] },
      { event: "lock_released", at: 1, train: "t1", resources: ["b"] },
    );
    expect(model.blocks().get("b")).toMatchObject({ state: "free" });
  });

  it("forgets the stamps when the model starts over", () => {
    const model = panel();
    feed(model, { event: "power", at: 20, power: "off" });
    model.reset();
    // A rejoined page meets a session whose clock starts where that session
    // did, so a stamp from the last one must not refuse what this one says.
    feed(model, { event: "power", at: 1, power: "on" });
    expect(model.power).toBe("on");
  });
});

/**
 * The trains a throttle holds, as `state/taken` says (#1442): each block that
 * names one, each of its requests and its roster row are marked, worked out
 * from the topic and the rows whenever they are read.
 */
describe("the trains a throttle holds", () => {
  const taken = (held: Record<string, string>) => ({ event: "taken", taken: held });
  const held = (model: Panel) =>
    [...model.blocks()].flatMap(([block, view]) => (view.taken === undefined ? [] : [block]));

  /** t1 standing in `a` with a request to `b`, and t2 in `c`. */
  function standing(): Panel {
    const model = panel();
    feed(model, {
      event: "allocation",
      trains: { t1: "a", t2: "c" },
      crossing: {},
      occupied: { t1: ["a"], t2: ["c"] },
      locks: { a: "t1", c: "t2" },
      requests: [{ id: "r1", train: "t1", depart: "a.B", dest: ["b.A"] }],
    });
    return model;
  }

  it("marks the block that names a held train, and no other", () => {
    const model = standing();
    expect(held(model)).toEqual([]);
    feed(model, taken({ t1: "page-1" }));
    expect(held(model)).toEqual(["a"]);
    expect(model.blocks().get("a")).toMatchObject({ named: "t1", taken: true });
  });

  it("marks each request of a held train", () => {
    const model = standing();
    expect(model.requestList().map((row) => row.taken)).toEqual([undefined]);
    feed(model, taken({ t1: "page-1" }));
    expect(model.requestList().map((row) => row.taken)).toEqual([true]);
  });

  /** A release after a throttle goes silent is the same row with the train
   *  no longer named. */
  it("drops the marks once state/taken no longer names the train", () => {
    const model = standing();
    feed(model, taken({ t1: "page-1" }), taken({}));
    expect(held(model)).toEqual([]);
    expect(model.requestList().map((row) => row.taken)).toEqual([undefined]);
  });

  it("marks the roster row of a train the map names", () => {
    const rows = roster(
      { goods: { length: 400, locomotive: null }, shunter: { length: 200, locomotive: null } },
      [],
      new Map(),
      new Map(),
      new Map([["goods", "page-1"]]),
    );
    expect(rows.map((row) => [row.train, row.taken])).toEqual([
      ["goods", true],
      ["shunter", undefined],
    ]);
  });
});

/** `tc49/layout/state/speeds` (#1565): each train's row, read whole. */
describe("the trains' speed rows", () => {
  const ROW = {
    speed: 20,
    maximum: 80,
    throttle_maximum: 100,
    acceleration: 30,
    deceleration: 45,
    full_power_speed: 20,
  };

  it("reads an entry with a finite limit with it", () => {
    const model = panel();
    feed(model, { event: "speeds", speeds: { goods: { ...ROW, limit: 40 } } });
    expect(model.speeds()).toEqual(new Map([["goods", { ...ROW, limit: 40 }]]));
  });

  it("reads an entry with no limit, or one that is not a finite number, as no row", () => {
    const model = panel();
    feed(model, {
      event: "speeds",
      speeds: {
        none: ROW,
        text: { ...ROW, limit: "40" },
        nothing: { ...ROW, limit: null },
        infinite: { ...ROW, limit: Infinity },
        goods: { ...ROW, limit: 60 },
      },
    });
    expect([...model.speeds().keys()]).toEqual(["goods"]);
  });
});

describe("the speed curve rows", () => {
  /** `tc49/curves/state/curve/<addr>` (#1534): `measured` is the highest
   *  speed measured in mm/s, absent where the decoder has no measurement. */
  it("holds each row's highest speed measured, and none for a row without one", () => {
    const model = panel();
    feed(
      model,
      { event: "curve", addr: "460", top: 434, measured: 104.2, measurements: 3 },
      { event: "curve", addr: "461", top: 434, measurements: 0 },
    );
    expect(model.measured()).toEqual(new Map([["460", 104.2]]));
    expect(model.counts()).toEqual(new Map([["460", 3], ["461", 0]]));
    expect(model.tops()).toEqual(new Map([["460", 434], ["461", 434]]));
  });

  it("drops the highest speed measured when the next row has none, or one that does not read", () => {
    const model = panel();
    feed(
      model,
      { event: "curve", addr: "460", top: 434, measured: 104.2 },
      { event: "curve", addr: "461", top: 434, measured: 90 },
      { event: "curve", addr: "460", top: 434 },
      { event: "curve", addr: "461", top: 434, measured: 0 },
    );
    expect(model.measured()).toEqual(new Map());
  });

  it("drops the highest speed measured of a row that was cleared", () => {
    const model = panel();
    feed(
      model,
      { event: "curve", addr: "460", top: 434, measured: 104.2 },
      { event: "curve", addr: "460", cleared: true },
    );
    expect(model.measured()).toEqual(new Map());
  });

  it("holds each row's estimated top speed, and drops it with a row without one or a cleared row", () => {
    const model = panel();
    feed(
      model,
      { event: "curve", addr: "460", top: 434, estimated: 142 },
      { event: "curve", addr: "461", top: 434, estimated: 150 },
      { event: "curve", addr: "462", top: 434, estimated: 160 },
    );
    expect(model.estimated()).toEqual(
      new Map([
        ["460", 142],
        ["461", 150],
        ["462", 160],
      ]),
    );
    feed(
      model,
      { event: "curve", addr: "460", top: 434 },
      { event: "curve", addr: "461", cleared: true },
    );
    expect(model.estimated()).toEqual(new Map([["462", 160]]));
  });
});

describe("the decoder setup rows", () => {
  /** `tc49/curves/state/setup/<addr>` (rails49/.github#116). */
  const row = (addr: string, state: string, at?: number): Partial<TraceEvent> => ({
    event: "setup",
    addr,
    action: "setup",
    state,
    ...(at === undefined ? {} : { at }),
  });
  const makes = {
    event: "makes",
    makes: [{ make: "nmra", name: "NMRA standard CVs", never: [{ cv: 8 }] }],
  };

  it("holds the row read for each address", () => {
    const model = panel();
    feed(model, row("460", "running"), row("461", "done"));
    expect([...model.setups().keys()]).toEqual(["460", "461"]);
    expect(model.setups().get("460")).toEqual({
      addr: "460",
      action: "setup",
      state: "running",
      detail: null,
    });
  });

  it("keeps the row held when one does not read", () => {
    const model = panel();
    feed(model, row("460", "running"), row("460", "waiting"));
    expect(model.setups().get("460")?.state).toBe("running");
  });

  it("drops the address of a cleared row and leaves another's", () => {
    const model = panel();
    feed(model, row("460", "done"), row("461", "done"), {
      event: "setup",
      addr: "460",
      cleared: true,
    });
    expect([...model.setups().keys()]).toEqual(["461"]);
  });

  it("does not take an older row for the same address", () => {
    const model = panel();
    feed(model, row("460", "done", 20), row("460", "running", 10));
    expect(model.setups().get("460")?.state).toBe("done");
  });

  it("holds the makes row's list, and keeps it when a row does not read", () => {
    const model = panel();
    expect(model.makes()).toBeNull();
    feed(model, makes);
    const list = model.makes();
    expect(list?.map((entry) => entry.make)).toEqual(["nmra"]);
    feed(model, { event: "makes", makes: {} });
    expect(model.makes()).toBe(list);
  });

  it("forgets the rows and the estimates at a reset", () => {
    const model = panel();
    feed(model, row("460", "done"), makes, {
      event: "curve",
      addr: "460",
      top: 434,
      estimated: 142,
    });
    model.reset();
    expect(model.estimated()).toEqual(new Map());
    expect(model.setups()).toEqual(new Map());
    expect(model.makes()).toBeNull();
  });
});

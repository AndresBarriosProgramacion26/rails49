/**
 * Each decoder's status by address, as `curves` says it on the bus, and the
 * last answer to a CV request of this page (`model/decoders.ts`, #1777).
 *
 * No DOM: the events are fed as the session reads them off the broker.
 */

import { describe, expect, it } from "vitest";

import { Decoders, NO_DECODERS } from "../src/model/decoders.js";
import type { TraceEvent } from "../src/model/trace.js";

function feed(decoders: Decoders, ...events: TraceEvent[]): void {
  for (const event of events) decoders.apply(event);
}

describe("a speed curve row", () => {
  it("gives its address's top, highest speed measured, count and estimate", () => {
    const decoders = new Decoders();
    feed(decoders, {
      event: "curve",
      addr: "460",
      top: 434,
      measured: 104.2,
      measurements: 3,
      estimated: 142,
    });
    expect(decoders.snapshot.of("460")).toMatchObject({
      top: 434,
      measured: 104.2,
      count: 3,
      estimated: 142,
    });
  });
});

describe("the speed curve rows", () => {
  it("gives no highest speed measured, count or estimate where the row gives none", () => {
    const decoders = new Decoders();
    feed(decoders, { event: "curve", addr: "461", top: 434, measurements: 0 });
    expect(decoders.snapshot.of("461")).toMatchObject({
      top: 434,
      measured: null,
      count: 0,
      estimated: null,
    });
  });

  it("drops the highest speed measured and the estimate when the next row has none, or one that does not read", () => {
    const decoders = new Decoders();
    feed(
      decoders,
      { event: "curve", addr: "460", top: 434, measured: 104.2, estimated: 142 },
      { event: "curve", addr: "461", top: 434, measured: 90, estimated: 150 },
      { event: "curve", addr: "460", top: 434 },
      { event: "curve", addr: "461", top: 434, measured: 0, estimated: 0 },
    );
    expect(decoders.snapshot.of("460")).toMatchObject({ measured: null, estimated: null });
    expect(decoders.snapshot.of("461")).toMatchObject({ measured: null, estimated: null });
  });

  it("keeps the row held when one does not read", () => {
    const decoders = new Decoders();
    feed(decoders, { event: "curve", addr: "460", top: 434 }, { event: "curve", addr: "460" });
    expect(decoders.snapshot.of("460").top).toBe(434);
  });

  /** `curves` clears its rows at a rebuild with empty payloads (#1478). */
  it("has nothing for an address whose row is cleared, and leaves another's", () => {
    const decoders = new Decoders();
    feed(
      decoders,
      { event: "curve", addr: "460", top: 208.33, measured: 100, measurements: 34, estimated: 142 },
      { event: "curve", addr: "461", top: 190, measured: 80, measurements: 2 },
      { event: "curve", addr: "460", cleared: true },
    );
    expect(decoders.snapshot.of("460")).toMatchObject({
      top: null,
      measured: null,
      count: null,
      estimated: null,
    });
    expect(decoders.snapshot.of("461")).toMatchObject({ top: 190, measured: 80, count: 2 });
  });

  it("does not take an older row for the same address", () => {
    const decoders = new Decoders();
    feed(
      decoders,
      { event: "curve", addr: "460", top: 434, at: 20 },
      { event: "curve", addr: "460", top: 190, at: 10 },
    );
    expect(decoders.snapshot.of("460").top).toBe(434);
  });

  it("gives the tops and highest speeds measured by address, for the throttle", () => {
    const decoders = new Decoders();
    feed(
      decoders,
      { event: "curve", addr: "460", top: 434, measured: 104.2 },
      { event: "curve", addr: "461", top: 190 },
    );
    expect(decoders.tops()).toEqual(new Map([["460", 434], ["461", 190]]));
    expect(decoders.measured()).toEqual(new Map([["460", 104.2]]));
  });
});

describe("the setup rows", () => {
  /** `tc49/curves/state/setup/<addr>` (rails49/.github#116). */
  const row = (addr: string, state: string, at?: number): TraceEvent => ({
    event: "setup",
    addr,
    action: "setup",
    state,
    ...(at === undefined ? {} : { at }),
  });

  it("gives the row read for its address, and none for another", () => {
    const decoders = new Decoders();
    feed(decoders, row("460", "running"));
    expect(decoders.snapshot.of("460").setup).toEqual({
      addr: "460",
      action: "setup",
      state: "running",
      detail: null,
    });
    expect(decoders.snapshot.of("461").setup).toBeNull();
  });

  it("keeps the row held when one does not read", () => {
    const decoders = new Decoders();
    feed(decoders, row("460", "running"), row("460", "waiting"));
    expect(decoders.snapshot.of("460").setup?.state).toBe("running");
  });

  it("drops the address of a cleared row and leaves another's", () => {
    const decoders = new Decoders();
    feed(decoders, row("460", "done"), row("461", "done"), {
      event: "setup",
      addr: "460",
      cleared: true,
    });
    expect(decoders.snapshot.of("460").setup).toBeNull();
    expect(decoders.snapshot.of("461").setup?.state).toBe("done");
  });

  it("does not take an older row for the same address", () => {
    const decoders = new Decoders();
    feed(decoders, row("460", "done", 20), row("460", "running", 10));
    expect(decoders.snapshot.of("460").setup?.state).toBe("done");
  });

  it("says a decoder action runs, for every address, while any row says running", () => {
    const decoders = new Decoders();
    feed(decoders, row("460", "running"));
    expect(decoders.snapshot.of("460").busy).toBe(true);
    expect(decoders.snapshot.of("462").busy).toBe(true);

    feed(decoders, row("460", "done"));
    expect(decoders.snapshot.of("462").busy).toBe(false);

    feed(decoders, { ...row("461", "running"), action: "adjust" });
    expect(decoders.snapshot.of("460").busy).toBe(true);

    feed(decoders, { event: "setup", addr: "461", cleared: true });
    expect(decoders.snapshot.of("460").busy).toBe(false);
  });
});

describe("the makes row", () => {
  const MAKES: TraceEvent = {
    event: "makes",
    makes: [{ make: "nmra", name: "NMRA standard CVs", never: [{ cv: 8 }] }],
  };

  it("gives its list for every address, and keeps it when a row does not read", () => {
    const decoders = new Decoders();
    expect(decoders.snapshot.of("460").makes).toBeNull();
    feed(decoders, MAKES);
    const list = decoders.snapshot.of("460").makes;
    expect(list).toEqual([
      { make: "nmra", name: "NMRA standard CVs", never: [{ cv: 8, value: null }] },
    ]);
    expect(decoders.snapshot.of("461").makes).toBe(list);

    const before = decoders.snapshot;
    feed(decoders, { event: "makes", makes: {} });
    expect(decoders.snapshot).toBe(before);
  });
});

/** A CV request of this page (#1614): its answer handed on where its `id` is
 *  one this page sent. */
describe("the CV answer", () => {
  const answered = (fields: Record<string, unknown>): TraceEvent => ({
    event: "cv_answered",
    ...fields,
  });

  it("is the answer to an id this page sent, for every address", () => {
    const decoders = new Decoders();
    decoders.ask("k3x9-1");
    feed(decoders, answered({ id: "k3x9-1", cv: 8, value: 151 }));
    const answer = { id: "k3x9-1", cv: 8, value: 151, failed: null };
    expect(decoders.snapshot.of("460").cvAnswer).toEqual(answer);
    expect(decoders.snapshot.of("461").cvAnswer).toEqual(answer);
  });

  it("is none for another page's answer, one not read and one said again", () => {
    const decoders = new Decoders();
    decoders.ask("k3x9-1");
    const before = decoders.snapshot;
    feed(decoders, answered({ id: "other-1", cv: 8, value: 151 }));
    feed(decoders, answered({ id: "k3x9-1", cv: 8 }));
    expect(decoders.snapshot).toBe(before);

    feed(decoders, answered({ id: "k3x9-1", cv: 8, value: 151 }));
    const heard = decoders.snapshot;
    feed(decoders, answered({ id: "k3x9-1", cv: 8, value: 151 }));
    expect(decoders.snapshot).toBe(heard);
  });

  it("is the last one, not one by address", () => {
    const decoders = new Decoders();
    decoders.ask("k3x9-1");
    decoders.ask("k3x9-2");
    feed(
      decoders,
      answered({ id: "k3x9-1", cv: 8, value: 151 }),
      answered({ id: "k3x9-2", cv: 5, value: 84 }),
    );
    expect(decoders.snapshot.of("460").cvAnswer?.id).toBe("k3x9-2");
  });
});

/** How many times `curves` may have written an address's record: what tells
 *  the decoder section to read it again. */
describe("the count of record writes", () => {
  const writes = (decoders: Decoders, addr = "460") => decoders.snapshot.of(addr).writes;

  it("is 0 for an address nothing has been said of", () => {
    expect(writes(new Decoders())).toBe(0);
  });

  it("goes up when the top, the highest speed measured, the count or the estimate changes", () => {
    const decoders = new Decoders();
    const row = { event: "curve", addr: "460", top: 434, measured: 100, measurements: 3 };
    feed(decoders, row);
    expect(writes(decoders)).toBe(1);
    feed(decoders, { ...row, top: 400 });
    expect(writes(decoders)).toBe(2);
    feed(decoders, { ...row, top: 400, measured: 120 });
    expect(writes(decoders)).toBe(3);
    feed(decoders, { ...row, top: 400, measured: 120, measurements: 4 });
    expect(writes(decoders)).toBe(4);
    feed(decoders, { ...row, top: 400, measured: 120, measurements: 4, estimated: 142 });
    expect(writes(decoders)).toBe(5);
    expect(writes(decoders, "461")).toBe(0);
  });

  it("stays for a row that says the same again, or does not read", () => {
    const decoders = new Decoders();
    const row = { event: "curve", addr: "460", top: 434, measured: 100 };
    feed(decoders, row, row, { event: "curve", addr: "460" });
    expect(writes(decoders)).toBe(1);
  });

  it("goes up when the row is cleared, and stays for one cleared with none held", () => {
    const decoders = new Decoders();
    feed(decoders, { event: "curve", addr: "460", top: 434 });
    feed(decoders, { event: "curve", addr: "460", cleared: true });
    expect(writes(decoders)).toBe(2);
    feed(decoders, { event: "curve", addr: "460", cleared: true });
    expect(writes(decoders)).toBe(2);
  });

  it("goes up with each setup row that says done, and for no other", () => {
    const decoders = new Decoders();
    const row = { event: "setup", addr: "460", action: "setup" };
    feed(decoders, { ...row, state: "running" });
    expect(writes(decoders)).toBe(0);
    feed(decoders, { ...row, state: "done" });
    expect(writes(decoders)).toBe(1);
    feed(decoders, { ...row, state: "done" });
    expect(writes(decoders)).toBe(2);
    feed(decoders, { ...row, state: "failed" }, { event: "setup", addr: "460", cleared: true });
    expect(writes(decoders)).toBe(2);
  });

  it("is not set back when the row is cleared and comes again", () => {
    const decoders = new Decoders();
    feed(decoders, { event: "curve", addr: "460", top: 434 });
    feed(decoders, { event: "curve", addr: "460", cleared: true });
    feed(decoders, { event: "curve", addr: "460", top: 434 });
    expect(writes(decoders)).toBe(3);
  });
});

/** A connection about to be replayed every retained row (`Session`). */
describe("a reset", () => {
  it("forgets the rows, the makes and the stamps, and keeps the CV answer", () => {
    const decoders = new Decoders();
    decoders.ask("k3x9-1");
    feed(
      decoders,
      { event: "curve", addr: "460", top: 434, estimated: 142, at: 20 },
      { event: "setup", addr: "460", action: "setup", state: "running" },
      { event: "makes", makes: [{ make: "nmra", name: "NMRA standard CVs" }] },
      { event: "cv_answered", id: "k3x9-1", cv: 8, value: 151 },
    );
    decoders.reset();
    expect(decoders.snapshot.of("460")).toMatchObject({
      top: null,
      estimated: null,
      setup: null,
      makes: null,
      busy: false,
      cvAnswer: { id: "k3x9-1" },
    });
    expect(decoders.tops()).toEqual(new Map());

    feed(decoders, { event: "curve", addr: "460", top: 190, at: 10 });
    expect(decoders.snapshot.of("460").top).toBe(190);
  });

  it("counts a write for each address whose curve row it forgets", () => {
    const decoders = new Decoders();
    feed(
      decoders,
      { event: "curve", addr: "460", top: 434 },
      { event: "setup", addr: "461", action: "setup", state: "running" },
    );
    decoders.reset();
    expect(decoders.snapshot.of("460").writes).toBe(2);
    expect(decoders.snapshot.of("461").writes).toBe(0);
  });
});

describe("the snapshot", () => {
  it("is the same object for an event that changes nothing it says", () => {
    const decoders = new Decoders();
    const row = { event: "curve", addr: "460", top: 434 };
    feed(decoders, row);
    const heard = decoders.snapshot;
    feed(decoders, row, { event: "curve", addr: "461", cleared: true }, { event: "power" });
    expect(decoders.snapshot).toBe(heard);
  });

  it("is a new one when an event changes what it says", () => {
    const decoders = new Decoders();
    const before = decoders.snapshot;
    feed(decoders, { event: "curve", addr: "460", top: 434 });
    expect(decoders.snapshot).not.toBe(before);
  });

  it("keeps the status of an address that did not change as the same object", () => {
    const decoders = new Decoders();
    feed(decoders, { event: "curve", addr: "460", top: 434 });
    const status = decoders.snapshot.of("460");
    const elsewhere = decoders.snapshot.of("462");
    feed(decoders, { event: "curve", addr: "461", top: 190 });
    expect(decoders.snapshot.of("460")).toBe(status);
    expect(decoders.snapshot.of("462")).toBe(elsewhere);
  });

  it("gives every address a new status when what all share changes", () => {
    const decoders = new Decoders();
    feed(decoders, { event: "curve", addr: "460", top: 434 });
    const status = decoders.snapshot.of("460");
    const elsewhere = decoders.snapshot.of("462");
    feed(decoders, { event: "setup", addr: "461", action: "setup", state: "running" });
    expect(decoders.snapshot.of("460")).not.toBe(status);
    expect(decoders.snapshot.of("462")).not.toBe(elsewhere);
  });

  it("keeps the status of an address whose setup row is cleared, where it says the same", () => {
    const decoders = new Decoders();
    feed(decoders, { event: "setup", addr: "460", action: "setup", state: "failed" });
    const elsewhere = decoders.snapshot.of("462");
    feed(decoders, { event: "setup", addr: "460", cleared: true });
    expect(decoders.snapshot.of("460")).toBe(elsewhere);
  });

  it("says nothing of any decoder before anything is said", () => {
    expect(NO_DECODERS.of("460")).toEqual({
      top: null,
      measured: null,
      count: null,
      estimated: null,
      setup: null,
      makes: null,
      busy: false,
      cvAnswer: null,
      writes: 0,
    });
    expect(new Decoders().snapshot).toBe(NO_DECODERS);
  });
});

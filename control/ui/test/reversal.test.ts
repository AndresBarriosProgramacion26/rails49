// @vitest-environment happy-dom

/**
 * Turning a train around, moving its front and cancelling its request: the
 * right-click over the block it stands in, and the one frame choosing *Turn
 * around*, *Front at other end* or *Cancel request* writes
 * ([#124](https://github.com/rails49/control/issues/124),
 * [#660](https://github.com/rails49/control/issues/660),
 * [#1519](https://github.com/rails49/control/issues/1519),
 * [ui/PANEL.md](../../docs/ui/PANEL.md)).
 *
 * A DOM suite because none of it is a model's. `Drag.trainAt` answers which
 * train was clicked and `Panel.shows` and `Panel.inFlight` answer what the
 * item is worth, each tested at its own seam; what only mounting `tc-panel`
 * can see is whether the component asked — that the offer is made over a train
 * and nowhere else, that the browser's own menu is suppressed either way, that
 * choosing sends one frame and no more, and that a menu the run has outlived
 * comes down ([#157](https://github.com/rails49/control/issues/157)).
 *
 * The last of those is the shape both bugs #124 found in Chrome took: a menu
 * that outlives what it is about — the train leaving the block, or the session
 * going — and then acts on a railroad that has moved.
 */

import { afterEach, beforeEach, describe, expect, it } from "vitest";

import "../src/ui/tc-app.js";
import type { Point } from "../src/model/geometry.js";
import type { TcApp } from "../src/ui/tc-app.js";
import { chose, running, settled } from "./support/shell.js";
import {
  Broker,
  brokering,
  joined,
  loads,
  MIDDLE,
  PAPER,
  said,
  unbrokered,
  written,
} from "./support/session.js";

beforeEach(brokering);

afterEach(unbrokered);

const ALLOCATION = "tc49/dispatch/state/allocation";

/** The dispatcher's picture with `goods` standing in `a`, and whatever
 *  requests it has for the train. */
function picture(requests: unknown[] = []): Record<string, unknown> {
  return { trains: { goods: "a" }, occupied: { goods: ["a"] }, locks: { a: "goods" }, requests };
}

/** A right-click on the drawing surface, and whether the browser was left to
 *  put its own menu up. Cancellable, so `defaultPrevented` means the view
 *  suppressed it rather than the event never having been suppressible. */
async function clicked(shell: TcApp, at: Point): Promise<{ native: boolean }> {
  const event = new MouseEvent("contextmenu", {
    bubbles: true,
    cancelable: true,
    clientX: at.x,
    clientY: at.y,
  });
  running(shell)
    .renderRoot.querySelector("tc-canvas")!
    .renderRoot.querySelector("svg")!
    .dispatchEvent(event);
  await settled(shell);
  return { native: !event.defaultPrevented };
}

/** What the run view's menu is offering, and whether each row can be chosen. */
function offered(shell: TcApp): { label: string; greyed: boolean }[] {
  const menu = running(shell).renderRoot.querySelector("tc-menu")!;
  return [...menu.renderRoot.querySelectorAll("li button")].map((row) => ({
    label: row.querySelector("span")!.textContent!.trim(),
    greyed: (row as HTMLButtonElement).disabled,
  }));
}

/** A joined session with `goods` standing in `a` and the run held, which is
 *  where a train is turned around. */
async function standing(requests: unknown[] = []): Promise<TcApp> {
  const shell = await joined();
  await said(shell, ALLOCATION, picture(requests));
  return shell;
}

describe("what the right-click offers", () => {
  it("offers Turn around over the block a train stands in", async () => {
    const shell = await standing();
    expect(await clicked(shell, MIDDLE.a)).toEqual({ native: false });
    expect(offered(shell)).toEqual([
      { label: "Turn around", greyed: false },
      { label: "Front at other end", greyed: false },
      { label: "Cancel request", greyed: true },
    ]);
  });

  it("offers nothing over a block no train stands in", async () => {
    const shell = await standing();
    expect(await clicked(shell, MIDDLE.b)).toEqual({ native: false });
    expect(offered(shell)).toEqual([]);
  });

  it("offers nothing over paper", async () => {
    const shell = await standing();
    expect(await clicked(shell, PAPER)).toEqual({ native: false });
    expect(offered(shell)).toEqual([]);
  });

  /** A railroad on screen that no session is feeding: the picture the last
   *  session left is still painted, so the train is there to click, and there
   *  is nowhere to gesture at. Loading a railroad in the settings dialog is
   *  what gets back in (#171). */
  it("offers nothing over a train with no session joined", async () => {
    const shell = await standing();
    Broker.last!.closes();
    await settled(shell);

    expect(await clicked(shell, MIDDLE.a)).toEqual({ native: false });
    expect(offered(shell)).toEqual([]);
  });

  /** The panel's one pre-judgement of a gesture, against the filter-free drag
   *  (ui/PANEL.md): turning a train around while a request of its own is
   *  queued would flip the arrow under it. Greyed rather than absent, a still
   *  row saying *this train is busy* where silence says nothing. */
  it("greys Turn around and Front at other end while that train has a request in flight", async () => {
    const shell = await standing([
      { id: "r1", train: "goods", depart: "a.B", dest: ["b.A"] },
    ]);
    await clicked(shell, MIDDLE.a);
    expect(offered(shell)).toEqual([
      { label: "Turn around", greyed: true },
      { label: "Front at other end", greyed: true },
      { label: "Cancel request", greyed: false },
    ]);
  });
});

/** Front at other end: the leading end becomes the other value and the
 *  facing stays, for a train put on the track the other way round (#1509). */
describe("choosing Front at other end", () => {
  it("writes one leading_end_wanted naming the train, and no more", async () => {
    const shell = await standing();
    await clicked(shell, MIDDLE.a);
    await chose(shell, "Front at other end");

    expect(written()).toEqual([
      { topic: "tc49/schedule/leading_end_wanted", payload: { train: "goods" } },
    ]);
    expect(offered(shell)).toEqual([]);
  });
});

describe("choosing Turn around", () => {
  it("writes one reversal_wanted naming the train, and no more", async () => {
    const shell = await standing();
    await clicked(shell, MIDDLE.a);
    await chose(shell, "Turn around");

    expect(written()).toEqual([
      { topic: "tc49/schedule/reversal_wanted", payload: { train: "goods" } },
    ]);
    expect(offered(shell)).toEqual([]);
  });
});

/** Ending a train's request without it arriving (#660, ADR-0049). The
 *  gesture names the train's first request by id, and the dispatcher ends
 *  it and those chained after it (ADR-0080). */
describe("choosing Cancel request", () => {
  it("writes one cancel_wanted naming the train's request, and no more", async () => {
    const shell = await standing([
      { id: "r1", train: "goods", depart: "a.B", dest: ["b.A"] },
    ]);
    await clicked(shell, MIDDLE.a);
    await chose(shell, "Cancel request");

    expect(written()).toEqual([
      { topic: "tc49/dispatch/cancel_wanted", payload: { id: "r1" } },
    ]);
    expect(offered(shell)).toEqual([]);
  });
});

describe("a roster row dropped on a block", () => {
  /** The pane's own event for a row let go at `at`, the pointer's client
   *  pixels, as `tc-roster` raises it. */
  async function dropped(shell: TcApp, train: string, at: Point): Promise<void> {
    // happy-dom lays nothing out, so the drawing surface has no box for the
    // drop to be on; give it one that holds every point the toy drawing uses.
    const canvas = running(shell).renderRoot.querySelector("tc-canvas")!;
    canvas.getBoundingClientRect = () => new DOMRect(0, 0, 100, 100);
    running(shell).renderRoot.querySelector("tc-roster")!.dispatchEvent(
      new CustomEvent("roster-dropped", {
        detail: { train, x: at.x, y: at.y },
        bubbles: true,
        composed: true,
      }),
    );
    await settled(shell);
  }

  it("places the train in the block it stands in, one placement_wanted and no more", async () => {
    const shell = await standing([
      { id: "r1", train: "goods", depart: "a.B", dest: ["b.A"] },
    ]);
    await dropped(shell, "goods", MIDDLE.a);

    expect(written()).toEqual([
      { topic: "tc49/dispatch/placement_wanted", payload: { train: "goods", block: "a" } },
    ]);
  });

  it("writes nothing over a block another train stands in", async () => {
    const shell = await standing();
    await dropped(shell, "express", MIDDLE.a);

    expect(written()).toEqual([]);
  });
});

/**
 * The menu is about one train in one block, and the run can end both. Both
 * bugs #124 found running a live session were here: a menu that stayed up over
 * a railroad that had moved, and one left up over a socket that had gone.
 */
describe("a menu the run has outlived", () => {
  it("takes it down when the train leaves the block it was opened over", async () => {
    const shell = await standing();
    await clicked(shell, MIDDLE.a);
    expect(offered(shell)).toHaveLength(3);

    await said(shell, ALLOCATION, {
      trains: { goods: "b" },
      occupied: { goods: ["b"] },
      locks: { b: "goods" },
      requests: [],
    });
    expect(offered(shell)).toEqual([]);

    // Taken down and not merely filtered out of the render: a menu still held
    // in state springs back the moment that train stands there again, and
    // nothing was ever left on screen to dismiss.
    await said(shell, ALLOCATION, picture());
    expect(offered(shell)).toEqual([]);
  });

  it("takes it down when the session goes", async () => {
    const shell = await standing();
    await clicked(shell, MIDDLE.a);
    expect(offered(shell)).toHaveLength(3);

    Broker.last!.closes();
    await settled(shell);

    expect(offered(shell)).toEqual([]);
  });

  /** A railroad swapped under an open menu is the same thing again: the
   *  broker names another and the menu is about a train on the one that
   *  went. */
  it("takes it down when the app loads another railroad", async () => {
    const shell = await standing();
    await clicked(shell, MIDDLE.a);
    expect(offered(shell)).toHaveLength(3);

    await loads(shell, "other");

    expect(offered(shell)).toEqual([]);
  });
});

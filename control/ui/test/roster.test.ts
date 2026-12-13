// @vitest-environment happy-dom

/**
 * The roster pane in the run view
 * ([#169](https://github.com/rails49/control/issues/169),
 * [#170](https://github.com/rails49/control/issues/170)).
 *
 * Three parts. The pane itself works nothing out, so what is asked of it is
 * what it draws for the rows it is handed. Then the path that fills it: the
 * store's roster for what the railroad owns, the bus's picture for where each
 * train is. Then its two drags — a row onto a block places a train, a marker
 * onto the pane takes one off the layout — which are the whole point of
 * listing trains that are not on the rails.
 */

import { afterEach, beforeEach, describe, expect, it } from "vitest";

import "../src/ui/tc-roster.js";
import "../src/ui/tc-app.js";
import type { Point } from "../src/model/geometry.js";
import type { RosterRow } from "../src/model/panel.js";
import { photoUrl } from "../src/model/store.js";
import { starts, type Timetable } from "../src/model/timetable.js";
import type { TcApp } from "../src/ui/tc-app.js";
import type { TcRoster } from "../src/ui/tc-roster.js";
import { rosterStyles } from "../src/ui/tc-roster.styles.js";
import { running, settled, surface } from "./support/shell.js";
import {
  brokering,
  joined,
  loads,
  MIDDLE,
  said,
  unbrokered,
  written,
} from "./support/session.js";

/** The pane, holding the rows it was handed, with a session joined so its
 *  rows can be picked up, and the Start column drawn where `startColumn`. */
async function pane(trains: RosterRow[], live = true, startColumn = false): Promise<TcRoster> {
  const roster = document.createElement("tc-roster");
  roster.trains = trains;
  roster.live = live;
  roster.startColumn = startColumn;
  document.body.append(roster);
  await roster.updateComplete;
  return roster;
}

/** What the pane reads, one row at a time: the name, the length and where the
 *  train is. */
function rows(roster: TcRoster): string[][] {
  return [...roster.renderRoot.querySelectorAll("tbody tr")].map((row) =>
    [".name", ".length", ".where"].map(
      (part) => row.querySelector(part)!.textContent!.trim(),
    ),
  );
}

/** The column headings, the photo's empty one first. */
function headings(roster: TcRoster): string[] {
  return [...roster.renderRoot.querySelectorAll("thead th")].map((cell) =>
    cell.textContent!.trim(),
  );
}

/** The pane the run view is drawing. */
function paneOf(shell: TcApp): TcRoster {
  return running(shell).renderRoot.querySelector("tc-roster")!;
}

afterEach(() => {
  document.body.replaceChildren();
});

describe("what the pane lists", () => {
  /** In a heading bar, as the timetable's heading is (#1390). */
  it("is headed Trains", async () => {
    const roster = await pane([]);
    expect(roster.renderRoot.querySelector("header > h2")?.textContent).toBe("Trains");
  });

  it("gives each train its name, its length and the block it stands in", async () => {
    const roster = await pane([
      { train: "goods", block: "a", length: 400, placed: true, locomotive: null },
      { train: "express", block: "b", length: 1100, placed: true, locomotive: null },
    ]);
    expect(rows(roster)).toEqual([
      ["goods", "400", "a"],
      ["express", "1100", "b"],
    ]);
  });

  /** The name's rule wraps it at any character and sets no ellipsis (#1305). */
  it("draws a long name whole, wrapped and not cut short", async () => {
    const long = "Trans Europ Express Rheingold, second section";
    const roster = await pane([
      { train: long, block: "a", length: 400, placed: true, locomotive: null },
    ]);
    expect(rows(roster)[0]![0]).toBe(long);

    const name = /^\s*\.name \{([^}]*)\}/m.exec(rosterStyles.cssText)![1]!;
    expect(name).toContain("overflow-wrap: anywhere");
    expect(name).not.toContain("nowrap");
    expect(rosterStyles.cssText).not.toContain("text-overflow");
  });

  /** Safari stops selecting only for the prefixed rule, and a finger resting
   *  on a row would select its text instead of dragging it (#1312). happy-dom
   *  selects nothing either way, so this reads the rule. A table row takes no
   *  `touch-action`, so the rule is on its cells. */
  it("leaves Safari no text to select on a row", () => {
    const row = /^\s*tbody td \{([^}]*)\}/m.exec(rosterStyles.cssText)![1]!;
    expect(row).toMatch(/touch-action:\s*none/);
    expect(row).toMatch(/-webkit-user-select:\s*none/);
    expect(row).toMatch(/-webkit-touch-callout:\s*none/);
  });

  /** The order is the model's (`panel.roster`), so the pane draws what it is
   *  handed and never sorts: two parties ordering the list is one of them
   *  reshuffling it under the reader. */
  it("keeps the order it was handed", async () => {
    const roster = await pane([
      { train: "z", block: "a", length: 1, placed: true, locomotive: null },
      { train: "a", block: "b", length: 2, placed: true, locomotive: null },
    ]);
    expect(rows(roster).map(([name]) => name)).toEqual(["z", "a"]);
  });

  /** A train between two blocks stands in none and is on the layout all the
   *  same, holding the transit that is taking it out of the last one. */
  it("says a train that stands in no block is crossing a transit", async () => {
    const roster = await pane([
      { train: "goods", block: null, length: 400, placed: true, locomotive: null },
    ]);
    expect(rows(roster)).toEqual([["goods", "400", "crossing a transit"]]);
  });

  /** Nothing the page has read names the length of a train the run has, which
   *  is a blank rather than a nought: a train with no length is not one of
   *  length zero. */
  it("leaves the length blank where nothing names one", async () => {
    const roster = await pane([
      { train: "goods", block: "a", length: null, placed: true, locomotive: null },
    ]);
    expect(rows(roster)).toEqual([["goods", "", "a"]]);
  });

  /** A train off the layout is on the roster and not on the rails, which is
   *  an ordinary state and not a fault (ADR-0039). It keeps its row, because
   *  the row is what there is to drag onto a block. */
  it("says a train that is not placed is off the layout", async () => {
    const roster = await pane([
      { train: "shunter", block: null, length: 200, placed: false, locomotive: null },
    ]);
    expect(rows(roster)).toEqual([["shunter", "200", "off the layout"]]);
  });

  /** The train drawn as its first locomotive, as the throttle's picker draws
   *  it: the model's photo route, which the store answers (#1012). */
  it("shows the photo of a train's first locomotive", async () => {
    const roster = await pane([
      { train: "goods", block: "a", length: 400, placed: true, locomotive: "BR 218" },
    ]);
    const photo = roster.renderRoot.querySelector("tbody tr img")!;
    expect(photo.getAttribute("src")).toBe(photoUrl("BR 218"));
    expect(photo.getAttribute("draggable")).toBe("false");
  });

  /** A train with no locomotive has no picture, and its row keeps the slot
   *  so the rows stay one height. */
  it("shows no picture for a train with no locomotive", async () => {
    const roster = await pane([
      { train: "rake", block: "a", length: 300, placed: true, locomotive: null },
    ]);
    expect(roster.renderRoot.querySelector("tbody tr img")).toBeNull();
    expect(roster.renderRoot.querySelector("tbody tr .photo")).not.toBeNull();
  });

  /** A photo that does not load is no picture either, not a broken one. */
  it("drops a photo that does not load", async () => {
    const roster = await pane([
      { train: "goods", block: "a", length: 400, placed: true, locomotive: "BR 218" },
    ]);
    roster.renderRoot.querySelector("tbody tr img")!.dispatchEvent(new Event("error"));
    await roster.updateComplete;
    expect(roster.renderRoot.querySelector("tbody tr img")).toBeNull();
    expect(roster.renderRoot.querySelector("tbody tr .photo")).not.toBeNull();
  });

  /** So a person can match a row to its train's route (#1410). A train the
   *  picture has and the trains read does not has its dot in the hint
   *  colour. */
  it("starts each name with a dot in the train's colour", async () => {
    const roster = document.createElement("tc-roster");
    roster.colours = new Map([["goods", "teal"]]);
    roster.trains = [
      { train: "goods", block: "a", length: 400, placed: true, locomotive: null },
      { train: "stray", block: "b", length: null, placed: true, locomotive: null },
    ];
    document.body.append(roster);
    await roster.updateComplete;
    const names = [...roster.renderRoot.querySelectorAll("tbody .name")];
    expect(names.map((name) => name.firstElementChild!.className)).toEqual(["dot", "dot"]);
    expect(names.map((name) => name.firstElementChild!.getAttribute("style"))).toEqual([
      "--train: var(--train-teal)",
      "--train: var(--hint)",
    ]);
  });

  /** #1442. */
  it("puts a person after the name of a train a throttle holds", async () => {
    const roster = await pane([
      { train: "goods", block: "a", length: 400, placed: true, locomotive: null, taken: true },
      { train: "shunter", block: "b", length: 200, placed: true, locomotive: null },
    ]);
    const marks = [...roster.renderRoot.querySelectorAll("tbody .name")].map((name) => {
      const icon = name.querySelector("sl-icon.taken");
      return icon && [icon.getAttribute("name"), icon.getAttribute("label")];
    });
    expect(marks).toEqual([["person-fill", "held by a throttle"], null]);
    expect(rows(roster)).toEqual([
      ["goods", "400", "a"],
      ["shunter", "200", "b"],
    ]);
    expect(headings(roster)).toEqual(["", "Train", "Where", "Length mm"]);
  });

  /** Why the last placement was refused is said where the train is, which
   *  is where a person looks after letting go of the row (#1011). */
  it("says why a train's placement was refused in place of where it is", async () => {
    const roster = await pane([
      {
        train: "goods",
        block: null,
        length: 400,
        placed: false,
        locomotive: null,
        refused: "b is not free",
      },
    ]);
    expect(rows(roster)).toEqual([["goods", "400", "b is not free"]]);
    expect(roster.renderRoot.querySelector(".where.refused")).not.toBeNull();
  });

  /** A railroad with no roster and a page with no session look the same from
   *  here: nothing has been named. */
  it("says so when it is handed no trains at all", async () => {
    const roster = await pane([]);
    expect(roster.renderRoot.querySelectorAll("tbody tr")).toHaveLength(0);
    expect(roster.renderRoot.querySelector(".hint")!.textContent!.trim()).toBe(
      "no trains on the roster",
    );
  });
});

/**
 * Why a placement was refused (ADR-0092 decision 3, #1011). The dispatcher
 * answers a placement it does not accept on `placement_refused`, and the pane
 * says it under that train's row until the train is placed or removed, or the
 * row is picked up to try again.
 */
describe("why a placement was refused", () => {
  beforeEach(brokering);

  afterEach(unbrokered);

  /** What the pane says where `train` is. */
  function where(shell: TcApp, train: string): string {
    return rows(paneOf(shell)).find(([name]) => name === train)![2]!;
  }

  it("says the refusal under that train's row", async () => {
    const shell = await joined();

    await said(shell, "tc49/dispatch/placement_refused", {
      train: "shunter",
      block: "b",
      reason: "not_free",
    });

    expect(where(shell, "shunter")).toBe("b is not free");
    expect(where(shell, "goods")).toBe("off the layout");
  });

  it("drops the line once the train is placed", async () => {
    const shell = await joined();
    await said(shell, "tc49/dispatch/placement_refused", {
      train: "shunter",
      block: "b",
      reason: "not_free",
    });

    await said(shell, "tc49/dispatch/train_placed", { train: "shunter", block: "a" });
    await said(shell, "tc49/dispatch/state/allocation", {
      trains: { shunter: "a" },
      occupied: { shunter: ["a"] },
      locks: { a: "shunter" },
      requests: [],
    });

    expect(where(shell, "shunter")).toBe("a");
  });

  it("drops the line once the train is removed", async () => {
    const shell = await joined();
    await said(shell, "tc49/dispatch/placement_refused", {
      train: "goods",
      block: "b",
      reason: "unknown_block",
    });

    await said(shell, "tc49/dispatch/train_removed", { train: "goods" });

    expect(where(shell, "goods")).toBe("off the layout");
  });

  it("drops the line when the row is picked up again", async () => {
    const shell = await joined();
    await said(shell, "tc49/dispatch/placement_refused", {
      train: "shunter",
      block: null,
      reason: "unknown_train",
    });
    expect(where(shell, "shunter")).toBe("not on the roster");

    const index = paneOf(shell).trains.findIndex((one) => one.train === "shunter");
    [...paneOf(shell).renderRoot.querySelectorAll("tbody tr")][index]!.dispatchEvent(
      new PointerEvent("pointerdown", { bubbles: true, composed: true }),
    );
    await settled(shell);

    expect(where(shell, "shunter")).toBe("off the layout");
  });
});

/**
 * The Start column (#1357, #1392). The timetable's `trains` say where each
 * train stood when it was made, and a row's start cell names that block and
 * whether the train is there. The cells are `model/timetable.ts`'s.
 */
describe("the Start column", () => {
  /** `goods` starts in `a` facing `A-to-B`, `express` in `b`, `local` in `c`
   *  and `mail` in `d`. `shunter` is not named. */
  const EVENING: Timetable = {
    name: "evening",
    phase: "starting",
    record: false,
    start: 6 * 3600,
    repeat: 86_400,
    trains: {
      express: { at: "b", facing: "B-to-A" },
      goods: { at: "a", facing: "A-to-B" },
      local: { at: "c", facing: "A-to-B" },
      mail: { at: "d", facing: "A-to-B" },
    },
    entries: [],
  };

  /** `goods` and `mail` are in place, `express` is off the layout, `local`
   *  stands in `e`. */
  const PLACED = [
    { train: "goods", block: "a" },
    { train: "local", block: "e" },
    { train: "mail", block: "d" },
    { train: "shunter", block: "f" },
  ];

  const cells = starts(EVENING, PLACED);

  /** The scheduler turns a train that stands in its start block facing the
   *  other way than recorded (#1509), so a person has nothing to correct. */
  it("is met for a train in its start block, whichever way it faces", () => {
    expect(cells.get("goods")).toEqual({ block: "a", state: "met" });
    expect(cells.get("mail")).toEqual({ block: "d", state: "met" });
  });

  it("is missed for a train the timetable names and the run does not have", () => {
    expect(cells.get("express")).toEqual({ block: "b", state: "missed" });
  });

  it("is missed for a train standing in another block", () => {
    expect(cells.get("local")).toEqual({ block: "c", state: "missed" });
  });

  it("is missed for a train crossing a transit", () => {
    const crossing = starts(EVENING, [{ train: "goods", block: null }]);
    expect(crossing.get("goods")).toEqual({ block: "a", state: "missed" });
  });

  it("is not given for a train the timetable does not name", () => {
    expect(cells.has("shunter")).toBe(false);
  });

  it("is not given with no timetable loaded", () => {
    expect(starts(null, PLACED).size).toBe(0);
  });

  /** A train leaves its start block when the timetable runs. */
  it("is not given while the timetable runs", () => {
    expect(starts({ ...EVENING, phase: "running" }, PLACED).size).toBe(0);
  });

  /** `goods` met in `a`, `local` missed, `shunter` not named. */
  const STARTING: RosterRow[] = [
    { train: "goods", block: "a", length: 400, placed: true, locomotive: null, start: { block: "a", state: "met" } },
    { train: "local", block: "e", length: 300, placed: true, locomotive: null, start: { block: "c", state: "missed" } },
    { train: "shunter", block: "f", length: 100, placed: true, locomotive: null },
  ];

  /** Each row's start cell: its words and its classes. */
  function started(roster: TcRoster): [string, string][] {
    return [...roster.renderRoot.querySelectorAll("tbody tr")].map((row) => {
      const cell = row.querySelector("td.start")!;
      return [cell.textContent!.trim(), cell.className];
    });
  }

  it("is headed Start where the column is drawn", async () => {
    expect(headings(await pane(STARTING, true, true))).toEqual([
      "",
      "Train",
      "Where",
      "Start",
      "Length mm",
    ]);
  });

  it("is not drawn, heading or cells, otherwise", async () => {
    const roster = await pane(STARTING, true, false);
    expect(headings(roster)).toEqual(["", "Train", "Where", "Length mm"]);
    expect(roster.renderRoot.querySelector(".start")).toBeNull();
  });

  /** Met in the hint colour, missed in red: the block alone, and no other
   *  state (#1509). */
  it("reads the start block alone, in the hint colour where met and red where missed", async () => {
    expect(started(await pane(STARTING, true, true))).toEqual([
      ["a", "start met"],
      ["c", "start missed"],
      ["", "start"],
    ]);
    const css = rosterStyles.cssText;
    expect(/^\s*\.start \{([^}]*)\}/m.exec(css)![1]).toMatch(/color:\s*var\(--hint\)/);
    expect(/^\s*\.start\.missed \{([^}]*)\}/m.exec(css)![1]).toMatch(/color:\s*var\(--red\)/);
    expect(css).not.toContain("turned");
  });

  it("leaves the start cell out of where the train is", async () => {
    expect(rows(await pane(STARTING, true, true))[1]).toEqual(["local", "300", "e"]);
  });

  /** Where says off the layout, and Start names the block to put it in. */
  it("says off the layout once for a train off the layout", async () => {
    const roster = await pane(
      [
        {
          train: "express",
          block: null,
          length: 900,
          placed: false,
          locomotive: null,
          start: { block: "b", state: "missed" },
        },
      ],
      true,
      true,
    );
    const row = roster.renderRoot.querySelector("tbody tr")!.textContent!;
    expect(row.split("off the layout")).toHaveLength(2);
    expect(started(roster)).toEqual([["b", "start missed"]]);
  });

  describe("in a live session", () => {
    beforeEach(brokering);

    afterEach(unbrokered);

    /** Each row's name and start cell, `null` where the Start column is not
     *  drawn. */
    function noted(shell: TcApp): [string, string | null][] {
      return [...paneOf(shell).renderRoot.querySelectorAll("tbody tr")].map((row) => [
        row.querySelector(".name")!.textContent!.trim(),
        row.querySelector(".start")?.className.replace("start", "").trim() ?? null,
      ]);
    }

    const STARTING = {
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

    /** The block is the dispatcher's allocation. The facing does not count:
     *  the scheduler turns a train in its start block (#1509). */
    it("reads the loaded timetable against the allocation, whichever way the train faces", async () => {
      const shell = await joined();
      await said(shell, "tc49/schedule/state/timetable", STARTING);
      expect(noted(shell)).toEqual([
        ["goods", "missed"],
        ["shunter", "missed"],
      ]);

      await said(shell, "tc49/dispatch/state/allocation", {
        trains: { goods: "a" },
        occupied: { goods: ["a"] },
        locks: { a: "goods" },
        requests: [],
      });
      await said(shell, "tc49/schedule/state/facing", { facing: { goods: "a.B-to-A" }, leading: { goods: "head" } });
      expect(noted(shell)).toEqual([
        ["goods", "met"],
        ["shunter", "missed"],
      ]);

      await said(shell, "tc49/schedule/state/facing", { facing: { goods: "a.A-to-B" }, leading: { goods: "head" } });
      expect(noted(shell)).toEqual([
        ["goods", "met"],
        ["shunter", "missed"],
      ]);

      await said(shell, "tc49/dispatch/state/allocation", {
        trains: { goods: "b" },
        occupied: { goods: ["b"] },
        locks: { b: "goods" },
        requests: [],
      });
      expect(noted(shell)).toEqual([
        ["goods", "missed"],
        ["shunter", "missed"],
      ]);
    });

    it("is not drawn with no timetable loaded", async () => {
      const shell = await joined();
      expect(noted(shell)).toEqual([
        ["goods", null],
        ["shunter", null],
      ]);
    });

    /** Stopped with `goods` in `b`: its cell names `b`, and `shunter`, which
     *  `stop.trains` does not name, has an empty cell (#1676). */
    it("is drawn while stopped, naming the block stop.trains gives", async () => {
      const shell = await joined();
      await said(shell, "tc49/schedule/state/timetable", {
        ...STARTING,
        phase: "stopped",
        stop: { at: "07:30", trains: { goods: { at: "b", facing: "B-to-A" } } },
      });
      await said(shell, "tc49/dispatch/state/allocation", {
        trains: { goods: "b", shunter: "c" },
        occupied: { goods: ["b"], shunter: ["c"] },
        locks: { b: "goods", c: "shunter" },
        requests: [],
      });
      expect(headings(paneOf(shell))).toContain("Start");
      const cells = [...paneOf(shell).renderRoot.querySelectorAll("td.start")].map((cell) => [
        cell.textContent!.trim(),
        cell.className,
      ]);
      expect(cells).toEqual([
        ["b", "start met"],
        ["", "start"],
      ]);

      await said(shell, "tc49/dispatch/state/allocation", {
        trains: { goods: "a" },
        occupied: { goods: ["a"] },
        locks: { a: "goods" },
        requests: [],
      });
      expect(noted(shell)).toEqual([
        ["goods", "missed"],
        ["shunter", ""],
      ]);
    });

    it("is not drawn once the timetable runs", async () => {
      const shell = await joined();
      await said(shell, "tc49/schedule/state/timetable", { ...STARTING, phase: "running" });
      expect(noted(shell)).toEqual([
        ["goods", null],
        ["shunter", null],
      ]);
    });
  });
});

describe("what fills it in a live session", () => {
  beforeEach(brokering);

  afterEach(unbrokered);

  /** Two sources, one list: the store says what the railroad owns and how
   *  long each train is, the bus says which of them are on the layout
   *  (ADR-0010, ADR-0039). Joining is enough for the first half. */
  it("lists the whole roster, marking which trains the run has", async () => {
    const shell = await joined();
    expect(rows(paneOf(shell))).toEqual([
      ["goods", "400", "off the layout"],
      ["shunter", "200", "off the layout"],
    ]);

    await said(shell, "tc49/dispatch/state/allocation", {
      trains: { goods: "a" },
      occupied: { goods: ["a"] },
      locks: { a: "goods" },
      requests: [],
    });

    expect(rows(paneOf(shell))).toEqual([
      ["goods", "400", "a"],
      ["shunter", "200", "off the layout"],
    ]);
  });

  /** The colour is the trains read's, which names both trains orange. */
  it("dots each train in its colour from the trains read", async () => {
    const shell = await joined();
    const dots = [...paneOf(shell).renderRoot.querySelectorAll("tbody .name .dot")];
    expect(dots.map((dot) => dot.getAttribute("style"))).toEqual([
      "--train: var(--train-orange)",
      "--train: var(--train-orange)",
    ]);
  });

  /** The loaded railroad is the session (#171), so loading another is how a
   *  session ends. Where the last one's trains stood goes with it: this run
   *  has said nothing yet, and a pane still showing block `a` would be
   *  another railroad's picture under this railroad's roster. */
  it("forgets where the last railroad's trains stood when another is loaded", async () => {
    const shell = await joined();
    await said(shell, "tc49/dispatch/state/allocation", {
      trains: { goods: "a" },
      occupied: { goods: ["a"] },
      locks: { a: "goods" },
      requests: [],
    });

    await loads(shell, "other");

    expect(rows(paneOf(shell))).toEqual([
      ["goods", "400", "off the layout"],
      ["shunter", "200", "off the layout"],
    ]);
  });
});

/**
 * The pane's two drags (ADR-0039). **The source decides what a drag means**:
 * a row picked up in the pane places its train, a marker picked up on the
 * canvas asks for a request, and dropping a marker back on the pane takes the
 * train off the layout. Never the run's state — one motion cannot mean two
 * things depending on a word in the band. Both are live at any power
 * (ADR-0080): a placement only into a free block, a removal anywhere
 * (ADR-0069).
 *
 * happy-dom's `getScreenCTM` is the identity, so a client pixel reads as a
 * grid square and a block's centre is the point to let go over.
 */
describe("its drags", () => {
  beforeEach(brokering);

  afterEach(unbrokered);

  /** `goods` standing in `a` and `shunter` off the layout: the state both
   *  drags are made from. */
  async function held(): Promise<TcApp> {
    const shell = await joined();
    await said(shell, "tc49/dispatch/state/allocation", {
      trains: { goods: "a" },
      occupied: { goods: ["a"] },
      locks: { a: "goods" },
      requests: [],
    });
    return shell;
  }

  /** Where the two parts of the view sit, which is what says whether a
   *  release landed on the sheet or on the pane. happy-dom gives every element
   *  a zero box, so the suite states the layout the browser would: the pane
   *  beside the sheet, and the blocks of the toy drawing inside the sheet. */
  function laid(shell: TcApp): void {
    const boxes: [Element, DOMRect][] = [
      [paneOf(shell), { left: 500, right: 600, top: 0, bottom: 800 } as DOMRect],
      [
        running(shell).renderRoot.querySelector("tc-canvas")!,
        { left: 0, right: 400, top: 0, bottom: 800 } as DOMRect,
      ],
    ];
    for (const [part, box] of boxes) part.getBoundingClientRect = () => box;
  }

  /** One row of the pane, by the train it is about. */
  function row(shell: TcApp, train: string): HTMLElement {
    const index = paneOf(shell).trains.findIndex((one) => one.train === train);
    return [...paneOf(shell).renderRoot.querySelectorAll<HTMLElement>("tbody tr")][index]!;
  }

  /** A drag of a row, let go at a client point. */
  async function dragRow(shell: TcApp, train: string, at: Point): Promise<void> {
    laid(shell);
    for (const [name, point] of [
      ["pointerdown", at],
      ["pointerup", at],
    ] as const) {
      row(shell, train).dispatchEvent(
        new PointerEvent(name, {
          bubbles: true,
          composed: true,
          clientX: point.x,
          clientY: point.y,
        }),
      );
    }
    await settled(shell);
  }

  /** A drag of a train's marker across the canvas, let go at a client point.
   *  The pane sits beside the sheet, so where the drag ended is what decides
   *  what it meant. */
  async function dragMarker(shell: TcApp, from: Point, to: Point): Promise<void> {
    laid(shell);
    const sheet = surface(shell);
    for (const [name, at] of [
      ["pointerdown", from],
      ["pointermove", to],
      ["pointerup", to],
    ] as const) {
      sheet.dispatchEvent(
        new PointerEvent(name, { bubbles: true, clientX: at.x, clientY: at.y }),
      );
    }
    await settled(shell);
  }

  /** The photo is part of the row: a press on it picks the train up as a
   *  press on the name does (#1012). */
  it("places a train whose photo was dragged onto a block", async () => {
    const shell = await joined();
    laid(shell);
    const photo = row(shell, "goods").querySelector("img")!;
    expect(photo).not.toBeNull();
    for (const name of ["pointerdown", "pointerup"] as const) {
      photo.dispatchEvent(
        new PointerEvent(name, {
          bubbles: true,
          composed: true,
          clientX: MIDDLE.b.x,
          clientY: MIDDLE.b.y,
        }),
      );
    }
    await settled(shell);

    expect(written()).toContainEqual({
      topic: "tc49/dispatch/placement_wanted",
      payload: { train: "goods", block: "b" },
    });
  });

  it("places a train dragged out of the pane onto a block", async () => {
    const shell = await held();

    await dragRow(shell, "shunter", MIDDLE.b);

    expect(written()).toContainEqual({
      topic: "tc49/dispatch/placement_wanted",
      payload: { train: "shunter", block: "b" },
    });
  });

  /** Over bare paper: on the sheet, and no block under the pointer. */
  it("writes nothing for a row let go where no block is", async () => {
    const shell = await held();

    await dragRow(shell, "shunter", { x: 300, y: 700 });

    expect(written()).toEqual([]);
  });

  /** Off the sheet: how a drag started by mistake is abandoned. Whether the
   *  release was on the sheet is read off the surface's own box and never off
   *  the drawing, because the drawing runs past the viewport: the transform
   *  below is a pan that parks block `b` behind the pane's own pixels, and a
   *  release read through it alone would place the train in a block nobody
   *  can see. */
  it("writes nothing for a row let go back on the pane", async () => {
    const shell = await held();
    const at = { x: 550, y: 400 };
    surface(shell).getScreenCTM = () =>
      new DOMMatrix([1, 0, 0, 1, at.x - MIDDLE.b.x, at.y - MIDDLE.b.y]);

    await dragRow(shell, "shunter", at);

    expect(written()).toEqual([]);
  });

  /** The other direction of the one gesture: `block: null` is off the layout,
   *  and the key is always written — the dispatcher reads it for presence. */
  it("takes a train off the layout when its marker is dropped on the pane", async () => {
    const shell = await held();

    await dragMarker(shell, MIDDLE.a, { x: 550, y: 400 });

    expect(written()).toEqual([
      {
        topic: "tc49/dispatch/placement_wanted",
        payload: { train: "goods", block: null },
      },
    ]);
  });

  /** With power on: a placement is accepted at any power into a free block
   *  (#831), and the drag comes before the cars go down. */
  it("places a train into a free block with power on", async () => {
    const shell = await joined();
    await said(shell, "tc49/layout/state/power", { power: "on" });
    await said(shell, "tc49/dispatch/state/allocation", {
      trains: { goods: "a" },
      occupied: { goods: ["a"] },
      locks: { a: "goods" },
      requests: [],
    });

    await dragRow(shell, "shunter", MIDDLE.b);

    expect(written()).toContainEqual({
      topic: "tc49/dispatch/placement_wanted",
      payload: { train: "shunter", block: "b" },
    });
    expect(paneOf(shell).renderRoot.querySelector(".hint")).toBeNull();
  });

  /** A block another train holds the lock on is not free: the dispatcher
   *  would drop the placement, so it is not sent. */
  it("places nothing into a locked block", async () => {
    const shell = await joined();
    await said(shell, "tc49/layout/state/power", { power: "on" });
    await said(shell, "tc49/dispatch/state/allocation", {
      trains: { goods: "a" },
      occupied: { goods: ["a"] },
      locks: { a: "goods", b: "goods" },
      requests: [],
    });

    await dragRow(shell, "shunter", MIDDLE.b);

    expect(written()).toEqual([]);
  });

  /** Nor is a block on an active train's remaining route, locked or not. */
  it("places nothing into a block on an active route", async () => {
    const shell = await joined();
    await said(shell, "tc49/layout/state/power", { power: "on" });
    await said(shell, "tc49/dispatch/state/allocation", {
      trains: { goods: "a" },
      occupied: { goods: ["a"] },
      locks: { a: "goods" },
      requests: [
        { id: "r1", train: "goods", depart: "a.B", dest: ["b.A"], route: ["a", "b"] },
      ],
    });

    await dragRow(shell, "shunter", MIDDLE.b);

    expect(written()).toEqual([]);
  });

  /** Nor a block a train stands in. */
  it("places nothing into a block a train stands in", async () => {
    const shell = await held();

    await dragRow(shell, "shunter", MIDDLE.a);

    expect(written()).toEqual([]);
  });

  /** A removal is not (ADR-0069): the dispatcher keeps what still reads
   *  occupied until it reads clear, so taking a train off is safe at any
   *  power. */
  it("takes a train off the layout with power on", async () => {
    const shell = await joined();
    await said(shell, "tc49/layout/state/power", { power: "on" });
    await said(shell, "tc49/dispatch/state/allocation", {
      trains: { goods: "a" },
      occupied: { goods: ["a"] },
      locks: { a: "goods" },
      requests: [],
    });

    await dragMarker(shell, MIDDLE.a, { x: 550, y: 400 });

    expect(written()).toEqual([
      {
        topic: "tc49/dispatch/placement_wanted",
        payload: { train: "goods", block: null },
      },
    ]);
  });
});

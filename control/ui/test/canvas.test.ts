// @vitest-environment happy-dom

/**
 * The one thing the canvas draws that only `/review` can know: the label a
 * portal pairing with nothing wears (EDITOR.md#symbol-geometry).
 *
 * A DOM test because the whole of it is what the component renders, and
 * because what it renders rests on a contract with the store — that
 * `unpaired_portals` names symbols and not pins. A test at the model seam
 * cannot see that mismatch: the map would be keyed by `p1.P`, no symbol would
 * ever match, and nothing would be drawn while every test stayed green.
 */

import { afterEach, describe, expect, it, vi } from "vitest";

import "../src/ui/tc-canvas.js";
import { Drag, schedulingMachine, type Drop } from "../src/model/drag.js";
import type { Drawing } from "../src/model/drawing.js";
import { Editor } from "../src/model/editor.js";
import { editingMachine, Gesture } from "../src/model/gesture.js";
import type { Chosen } from "../src/model/inspect.js";
import type { BlockView, Overlay } from "../src/model/panel.js";
import {
  photoUrl,
  UNREVIEWED,
  type Review,
  type Transit,
  type UnpairedPortal,
} from "../src/model/store.js";
import { BLOCK } from "../src/render/units.js";
import type { TcCanvas } from "../src/ui/tc-canvas.js";
import { canvasStyles } from "../src/ui/tc-canvas.styles.js";

/**
 * A pair, both halves wearing `p1`, their mouths facing outwards at either end
 * of the sheet — track that vanishes west and continues east, which is what a
 * portal pair is for.
 */
const DRAWING: Drawing = {
  drawing: "two-portals",
  symbols: {
    p1: { kind: "portal", at: [0, 0], rot: 180, label: "p1" },
    p2: { kind: "portal", at: [10, 0], label: "p1" },
  },
  wires: [],
};

function reviewed(unpaired: UnpairedPortal[]): Review {
  return {
    red_pins: [],
    unpaired_portals: unpaired,
    junctions: [],
    joints: [],
    motor_faults: [],
    layout: null,
    explain: null,
    refused: null,
    offending: [],
  };
}

/** A canvas mounted on a drawing, driven by the editor's own machine: the
 *  canvas holds none, each view handing over the one that is its own
 *  (model/machine.ts). */
async function canvasOn(drawing: Drawing, review: Review): Promise<TcCanvas> {
  const canvas = document.createElement("tc-canvas");
  const editor = new Editor(structuredClone(drawing));
  canvas.editor = editor;
  canvas.review = review;
  canvas.machine = editingMachine(
    new Gesture(),
    () => editor,
    () => canvas.review ?? UNREVIEWED,
    () => false,
  );
  document.body.append(canvas);
  await canvas.updateComplete;
  return canvas;
}

async function canvasOf(unpaired: UnpairedPortal[]) {
  return await canvasOn(DRAWING, reviewed(unpaired));
}

/** The marks the canvas draws, each as its text, where it sits and which end
 *  of it sits there. */
async function marks(
  unpaired: UnpairedPortal[],
): Promise<{ label: string; x: number; anchor: string }[]> {
  const canvas = await canvasOf(unpaired);
  const found = [...canvas.renderRoot.querySelectorAll("text.unpaired")].map(
    (text) => ({
      label: text.textContent!.trim(),
      x: Number(text.getAttribute("x")),
      anchor: text.getAttribute("text-anchor")!,
    }),
  );
  canvas.remove();
  return found;
}

describe("the label a portal pairing with nothing wears", () => {
  it("draws it on the portal the review names, keyed by symbol", async () => {
    const found = await marks([{ label: "p1", portals: ["p1"] }]);
    expect(found.map((one) => one.label)).toEqual(["p1"]);
    // p1 is turned, so its mouth and its label are west of where it sits.
    expect(found[0]!.x).toBeCloseTo(-0.2);
  });

  it("draws nothing where every label pairs", async () => {
    expect(await marks([])).toEqual([]);
  });

  it("marks every portal wearing a label that does not pair", async () => {
    const found = await marks([{ label: "p1", portals: ["p1", "p2"] }]);
    expect(found.map((one) => one.label)).toEqual(["p1", "p1"]);
  });

  it("runs the label away from the mouth, whichever way it points", async () => {
    // Centred text would run back over the artwork it marks as soon as the
    // label is more than a glyph or two, and which way is back depends on the
    // turn: the mark starts at the end nearest the mouth.
    const [west, east] = await marks([{ label: "p1", portals: ["p1", "p2"] }]);
    expect(west!.anchor).toBe("end");
    expect(east!.anchor).toBe("start");
    expect(east!.x).toBeCloseTo(11.2);
  });
});

/**
 * The viewport, which is the canvas's own and the same in both modes (#168):
 * the middle button pans it, two fingers pinch and pan it, the bar's buttons
 * zoom about its middle, and fit frames the whole drawing. None of it is a gesture machine's — a machine
 * cannot reach the viewBox, and both views want the same answer.
 */
describe("the viewport", () => {
  /** The four numbers of the `viewBox`, which is the whole of what the canvas
   *  is looking at. */
  function looking(canvas: TcCanvas): number[] {
    return canvas.renderRoot
      .querySelector("svg")!
      .getAttribute("viewBox")!
      .split(" ")
      .map(Number);
  }

  /** A pointer event on the sheet. happy-dom's `getScreenCTM` is the identity,
   *  so a client pixel reads as a grid square and the two are the same numbers
   *  here. */
  function press(canvas: TcCanvas, name: string, at: Partial<PointerEventInit>) {
    canvas.renderRoot
      .querySelector("svg")!
      .dispatchEvent(new PointerEvent(name, { bubbles: true, ...at }));
  }

  it("keeps the marks on the sheet when fitting", async () => {
    // A portal's one pin is on the side away from its mouth, so the outermost
    // thing in the drawing can be the very mark that wants looking at: here
    // the pins span 1 to 10 and the two marks sit at -0.2 and 11.2.
    const canvas = await canvasOf([
      { label: "p1", portals: ["p1"] },
      { label: "p2", portals: ["p2"] },
    ]);
    canvas.fit();
    await canvas.updateComplete;
    const [x, , w] = looking(canvas);
    expect(x!).toBeLessThanOrEqual(-0.2);
    expect(x! + w!).toBeGreaterThanOrEqual(11.2);
    canvas.remove();
  });

  it("zooms a button press about the middle of the view", async () => {
    const canvas = await canvasOf([]);
    const [x, y, w, h] = looking(canvas);
    canvas.zoom(2);
    await canvas.updateComplete;
    const [now, then, wide, high] = looking(canvas);
    expect(wide).toBeCloseTo(w! * 2);
    expect(high).toBeCloseTo(h! * 2);
    expect(now! + wide! / 2).toBeCloseTo(x! + w! / 2);
    expect(then! + high! / 2).toBeCloseTo(y! + h! / 2);
    canvas.remove();
  });

  /** The anchor stays put: the view moves under the pointer, so the same
   *  screen position reads as the anchor again on the next event. */
  it("pans under the middle button", async () => {
    const canvas = await canvasOf([]);
    const [x, y] = looking(canvas);
    press(canvas, "pointerdown", { button: 1, clientX: 2, clientY: 1 });
    press(canvas, "pointermove", { clientX: 3, clientY: 1.5 });
    await canvas.updateComplete;
    expect(looking(canvas)[0]).toBeCloseTo(x! - 1);
    expect(looking(canvas)[1]).toBeCloseTo(y! - 0.5);
    canvas.remove();
  });

  /** A finger on the sheet: a touch pointer, told apart from the others by
   *  its id. */
  function finger(
    canvas: TcCanvas,
    name: string,
    pointerId: number,
    clientX: number,
    clientY: number,
  ) {
    press(canvas, name, { pointerType: "touch", pointerId, clientX, clientY });
  }

  /** What the canvas asked of the machine, call by call. */
  function recording(canvas: TcCanvas): string[] {
    const asked: string[] = [];
    canvas.machine = {
      down: () => (asked.push("down"), "quiet"),
      moved: () => (asked.push("moved"), "quiet"),
      up: () => (asked.push("up"), "quiet"),
      left: () => (asked.push("left"), "quiet"),
      abandon: () => (asked.push("abandon"), "render"),
      menu: () => ({ outcome: "quiet", found: null }),
      shift: () => ({ x: 0, y: 0 }),
      marks: null,
    };
    return asked;
  }

  it("zooms about the midpoint of two fingers spreading (#894)", async () => {
    const canvas = await canvasOf([]);
    const [x, y, w, h] = looking(canvas);
    finger(canvas, "pointerdown", 1, 4, 3);
    finger(canvas, "pointerdown", 2, 6, 3);
    finger(canvas, "pointermove", 1, 3, 3);
    finger(canvas, "pointermove", 2, 7, 3);
    await canvas.updateComplete;
    const [now, then, wide, high] = looking(canvas);
    expect(wide).toBeCloseTo(w! / 2);
    expect(high).toBeCloseTo(h! / 2);
    // The midpoint (5, 3) is where on the sheet it was.
    expect((5 - now!) / wide!).toBeCloseTo((5 - x!) / w!);
    expect((3 - then!) / high!).toBeCloseTo((3 - y!) / h!);
    canvas.remove();
  });

  it("pans under two fingers moving together (#894)", async () => {
    const canvas = await canvasOf([]);
    const [x, y, w] = looking(canvas);
    finger(canvas, "pointerdown", 1, 4, 3);
    finger(canvas, "pointerdown", 2, 6, 3);
    finger(canvas, "pointermove", 1, 5, 2);
    finger(canvas, "pointermove", 2, 7, 2);
    await canvas.updateComplete;
    const [now, then, wide] = looking(canvas);
    expect(now).toBeCloseTo(x! - 1);
    expect(then).toBeCloseTo(y! + 1);
    expect(wide).toBeCloseTo(w!);
    canvas.remove();
  });

  it("abandons what one finger began when a second lands (#894)", async () => {
    const canvas = await canvasOf([]);
    const asked = recording(canvas);
    finger(canvas, "pointerdown", 1, 4, 3);
    finger(canvas, "pointermove", 1, 5, 3);
    finger(canvas, "pointerdown", 2, 6, 3);
    // From the second finger until the last lifts, nothing is a gesture:
    // neither the moves nor the releases, the last one included.
    finger(canvas, "pointermove", 1, 3, 3);
    finger(canvas, "pointerup", 2, 6, 3);
    finger(canvas, "pointermove", 1, 2, 3);
    finger(canvas, "pointerup", 1, 2, 3);
    expect(asked).toEqual(["down", "moved", "abandon"]);
    // And the next finger alone presses again.
    finger(canvas, "pointerdown", 3, 4, 3);
    expect(asked.at(-1)).toBe("down");
    canvas.remove();
  });

  it("leaves a mouse's presses to the machine", async () => {
    const canvas = await canvasOf([]);
    const asked = recording(canvas);
    press(canvas, "pointerdown", { pointerType: "mouse", pointerId: 1 });
    press(canvas, "pointerdown", { pointerType: "mouse", pointerId: 2 });
    expect(asked).toEqual(["down", "down"]);
    canvas.remove();
  });
});

/**
 * What `File ▸ Export SVG…` writes (#86, model/export.ts).
 *
 * A DOM test because the clone is the one part of the export that needs a
 * document: what the file says around it is the model's and has its own test
 * with no DOM.
 */
describe("the drawing as a standalone file", () => {
  /** Two blocks and the wire between them, drawn well apart so the frame is
   *  plainly not the pane's shape. */
  const RAILROAD: Drawing = {
    drawing: "two-blocks",
    symbols: {
      west: { kind: "block", at: [0, 0], length: 1000 },
      east: { kind: "block", at: [6, 0], length: 1000 },
    },
    wires: [["west.B", "east.A"]],
  };

  async function drawn() {
    return await canvasOn(RAILROAD, reviewed([]));
  }

  it("frames the whole drawing wherever the canvas is looking", async () => {
    const canvas = await drawn();
    canvas.zoom(8);
    await canvas.updateComplete;
    const written = canvas.exported();
    const [x, y, w, h] = /viewBox="([^"]*)"/
      .exec(written)![1]!
      .split(" ")
      .map(Number);
    // The pins span 0 to 8 across and sit on the one row.
    expect(x!).toBeLessThanOrEqual(0);
    expect(x! + w!).toBeGreaterThanOrEqual(8);
    expect(y!).toBeLessThanOrEqual(0.5);
    expect(y! + h!).toBeGreaterThanOrEqual(0.5);
    // The sheet is drawn to the pane on screen, so it is redrawn to the frame.
    expect(written).toContain(
      `<rect class="sheet" x="${x}" y="${y}" width="${w}" height="${h}"`,
    );
    canvas.remove();
  });

  it("keeps what is on the sheet: the pins and the block names", async () => {
    const canvas = await drawn();
    const written = canvas.exported();
    expect(written).toContain('class="pin"');
    expect(written).toContain(">west</text>");
    expect(written).toContain(">east</text>");
    canvas.remove();
  });

  /** Lit leaves a marker between the parts of a template, and each carries a
   *  number minted per page load: left in, the same drawing would export
   *  differently every session. */
  it("leaves out lit's bookkeeping", async () => {
    const canvas = await drawn();
    expect(canvas.exported()).not.toContain("<!--");
    canvas.remove();
  });

  /** A gesture in progress is not the drawing, so the same drawing gives the
   *  same bytes whether or not one is under way. */
  it("leaves out a selection and a wire in flight", async () => {
    const canvas = await drawn();
    const quiet = canvas.exported();
    canvas.editor!.select(["west"]);
    canvas.editor!.startWire("east.B");
    canvas.requestUpdate();
    await canvas.updateComplete;
    expect(canvas.renderRoot.querySelector(".symbol.selected")).not.toBeNull();
    expect(canvas.renderRoot.querySelector(".faces")).not.toBeNull();
    expect(canvas.exported()).toBe(quiet);
    canvas.remove();
  });

  /** The colours and widths live in the canvas's own stylesheet, so a file
   *  without them renders as unstyled black. */
  it("carries the colours the canvas draws with", async () => {
    const canvas = await drawn();
    const written = canvas.exported();
    expect(written).toContain("--paper: #fbfbfa;");
    expect(written).toContain("fill: var(--paper)");
    canvas.remove();
  });
});

/**
 * The way behind a refusal, lit red on the canvas (ADR-0024, #93).
 *
 * A DOM test for the reason the portal label's is: what the store returns has
 * to reach the artwork keyed by symbol, and a model-seam test would stay green
 * with the mark landing nowhere.
 */
describe("the way a refusal is about", () => {
  /** A turnout whose two roads run back into the block they left, which is the
   *  reversal derivation refuses. */
  const LOOP: Drawing = {
    drawing: "loop",
    symbols: {
      west: { kind: "block", at: [0, 0], length: 1000 },
      points: { kind: "turnout", at: [7, 0] },
      east: { kind: "block", at: [10, 0], length: 1000 },
    },
    wires: [],
  };

  async function drawn(offending: Transit[], chosen: Chosen | null = null) {
    const canvas = await canvasOn(LOOP, { ...reviewed([]), offending });
    canvas.chosen = chosen;
    await canvas.updateComplete;
    return canvas;
  }

  /** Which symbols are marked as the offending way, and whether the way is
   *  lit at all. */
  async function marked(offending: Transit[]) {
    const canvas = await drawn(offending);
    const symbols = [...canvas.renderRoot.querySelectorAll("g.symbol.offending")]
      .map((group) => group.getAttribute("data-symbol")!)
      .sort();
    const legs = canvas.renderRoot.querySelectorAll(
      "g.symbol.offending .lit",
    ).length;
    canvas.remove();
    return { symbols, legs };
  }

  it("lights the symbols on a way that loops back into its own block", async () => {
    const { symbols, legs } = await marked([
      { ends: ["west.B", "west.B"], way: [["points", "straight"]] },
    ]);
    expect(symbols).toEqual(["points", "west"]);
    expect(legs).toBeGreaterThan(0);
  });

  it("lights both ways where two transits derive one name", async () => {
    const { symbols } = await marked([
      { ends: ["east.A", "west.B"], way: [["points", "straight"]] },
      { ends: ["east.A", "west.B"], way: [["points", "diverging"]] },
    ]);
    expect(symbols).toEqual(["east", "points", "west"]);
  });

  it("lights nothing where the refusal is not about a way", async () => {
    expect(await marked([])).toEqual({ symbols: [], legs: 0 });
  });

  it("leaves a transit chosen in the netlist pane lit as it was", async () => {
    const canvas = await drawn([], { connection: "c", transit: "t" });
    canvas.review = {
      ...canvas.review!,
      explain: {
        layout: "loop",
        connections: {
          c: {
            transits: {
              t: { ends: ["east.A", "west.B"], way: [["points", "straight"]] },
            },
            exclusive: [],
          },
        },
      },
    };
    await canvas.updateComplete;
    expect(canvas.renderRoot.querySelectorAll(".lit").length).toBeGreaterThan(0);
    expect(canvas.renderRoot.querySelectorAll(".symbol.offending")).toHaveLength(
      0,
    );
    canvas.remove();
  });
});

/**
 * The wires a lit way runs over (#142).
 *
 * A DOM test because what is being checked is the picture: which lines carry
 * the lit class, and that the canvas emits them in the order the model gives.
 * The two rules behind it are `inspect.wiresOn` and `inspect.litLast`, each
 * tested at its own seam; what no model answer can see is whether this
 * component asked.
 */
describe("the wires a lit way runs over", () => {
  /** `west` faces a turnout whose straight road leads to `east` and whose
   *  diverging road leads to `north`, with a buffer stop off west's other
   *  end — two wires on the straight way and two off it. */
  const YARD: Drawing = {
    drawing: "yard",
    symbols: {
      west: { kind: "block", at: [0, 0], length: 1000 },
      points: { kind: "turnout", at: [7, 0] },
      east: { kind: "block", at: [10, 0], length: 1000 },
      north: { kind: "block", at: [10, 3], length: 1000 },
      stop: { kind: "terminal", at: [0, 3] },
    },
    wires: [
      ["west.B", "points.toe"],
      ["points.straight", "east.A"],
      ["points.diverging", "north.A"],
      ["west.A", "stop.P"],
    ],
  };

  const STRAIGHT: Transit = {
    ends: ["east.A", "west.B"],
    way: [["points", "straight"]],
  };

  async function lines(review: Partial<Review>, chosen: Chosen | null = null) {
    const canvas = await canvasOn(YARD, { ...reviewed([]), ...review });
    canvas.chosen = chosen;
    await canvas.updateComplete;
    const drawn = [...canvas.renderRoot.querySelectorAll("line.wire")].map(
      (line) => [...line.classList].join(" "),
    );
    canvas.remove();
    return drawn;
  }

  /** The review a chosen transit is read out of: the netlist pane names the
   *  connection and the transit, and the way comes from the explanation. */
  const explained: Partial<Review> = {
    explain: {
      layout: "yard",
      connections: {
        c: { transits: { t: STRAIGHT }, exclusive: [] },
      },
    },
  };

  it("lights the wires of a transit chosen in the netlist pane", async () => {
    const drawn = await lines(explained, { connection: "c", transit: "t" });
    expect(drawn.filter((classes) => classes.includes("lit"))).toHaveLength(2);
  });

  it("draws the lit wires last, so a crossing unlit one cannot hide one", async () => {
    const drawn = await lines(explained, { connection: "c", transit: "t" });
    expect(drawn.map((classes) => classes.includes("lit"))).toEqual([
      false,
      false,
      true,
      true,
    ]);
  });

  it("lights nothing while nothing is chosen and nothing is refused", async () => {
    const drawn = await lines(explained);
    expect(drawn.filter((classes) => classes.includes("lit"))).toHaveLength(0);
  });

  /** A refusal is about a route, so it points at the whole route — wires
   *  included — in the red that means derivation stopped (ADR-0024). */
  it("lights the wires of a refused way in the refusal colour", async () => {
    const drawn = await lines({ offending: [STRAIGHT] });
    expect(drawn.filter((classes) => classes.includes("offending"))).toHaveLength(
      2,
    );
  });
});

/**
 * A run that changes direction is drawn with a curve there (#1297).
 *
 * Where the curves go is `wiring`'s and has its own tests. A DOM test because
 * what those cannot see is whether the canvas draws what it was told: the
 * wires' curves as paths, the wires stopped short for them, and a symbol's
 * own track carried round its half of a curve that begins on it.
 */
describe("a run that changes direction", () => {
  /** Level from `west` to a bend at (8, 0.5), then down at 45 degrees to
   *  `east`'s A end at (9, 1.5), which the wire meets out of line. */
  const DOGLEG: Drawing = {
    drawing: "dogleg",
    symbols: {
      west: { kind: "block", at: [0, 0], length: 1000 },
      bend: { kind: "pin", at: [8, 0] },
      east: { kind: "block", at: [9, 1], length: 1000 },
    },
    wires: [
      ["west.B", "bend.P"],
      ["bend.P", "east.A"],
    ],
  };

  it("draws the curve at the bend, and the wire's half of the one at the pin", async () => {
    const canvas = await canvasOn(DOGLEG, reviewed([]));
    const curves = [...canvas.renderRoot.querySelectorAll("path.wire")];
    expect(curves.map((curve) => curve.getAttribute("d"))).toEqual([
      "M7.293 0.5 Q8 0.5 8.5 1",
      "M9.052 1.375 Q8.75 1.25 8.5 1",
    ]);
    canvas.remove();
  });

  it("stops each wire where its curve begins, and draws no line for one with nothing left", async () => {
    const canvas = await canvasOn(DOGLEG, reviewed([]));
    const ends = [...canvas.renderRoot.querySelectorAll("line.wire")].map((line) =>
      ["x1", "y1", "x2", "y2"].map((at) => Number(line.getAttribute(at))),
    );
    expect(ends).toEqual([[6, 0.5, 7.293, 0.5]]);
    canvas.remove();
  });

  it("carries the block's stub round its half of the curve, and no other", async () => {
    const canvas = await canvasOn(DOGLEG, reviewed([]));
    const stubs = (name: string) =>
      [
        ...canvas.renderRoot.querySelectorAll(`[data-symbol="${name}"] path.track`),
      ].map((stub) => stub.getAttribute("d"));
    // The stub's half ends where the wire's begins: (9.052, 1.375) on the
    // sheet, which is (0.052, 0.375) of a block at (9, 1).
    expect(stubs("east")).toEqual([
      "M0.052 0.375 Q0.354 0.5 0.707 0.5 L1 0.5",
      "M5 0.5 L6 0.5",
    ]);
    expect(stubs("west")).toEqual(["M0 0.5 L1 0.5", "M5 0.5 L6 0.5"]);
    canvas.remove();
  });
});

/**
 * The quiet mark a motorised symbol with no address wears (#96, ADR-0024).
 *
 * A DOM test because the mark is a shape on the canvas rather than an answer
 * in the model — `Editor.unaddressed` has its own test — and because what is
 * worth checking is that it sits on the symbol it is about and that no review
 * is consulted for it: a drawing that derives still carries it.
 */
describe("the mark a symbol with no address wears", () => {
  /** One turnout addressed, one not, a slip with none, and a fixed crossing,
   *  which has no motor to address at all. */
  const YARD: Drawing = {
    drawing: "yard",
    symbols: {
      sw1: { kind: "turnout", at: [0, 0], addr: "31" },
      sw2: { kind: "turnout", at: [3, 0] },
      ss1: { kind: "single_slip", at: [6, 0] },
      x1: { kind: "crossing", at: [9, 0] },
      b1: { kind: "block", at: [0, 3], length: 1000 },
    },
    wires: [],
  };

  async function drawn(drawing: Drawing = YARD) {
    return await canvasOn(drawing, reviewed([]));
  }

  /** Which symbols wear the mark, by the group each one is drawn in. */
  function worn(canvas: TcCanvas): string[] {
    return [...canvas.renderRoot.querySelectorAll(".unaddressed")]
      .map((mark) => mark.closest("g.symbol")!.getAttribute("data-symbol")!)
      .sort();
  }

  it("marks a turnout and a slip carrying none, and nothing else", async () => {
    const canvas = await drawn();
    expect(worn(canvas)).toEqual(["ss1", "sw2"]);
    canvas.remove();
  });

  it("draws it on the squares the symbol covers", async () => {
    const canvas = await drawn();
    const mark = canvas.renderRoot.querySelector(
      'g[data-symbol="ss1"] .unaddressed',
    )!;
    const box = (name: string) => Number(mark.getAttribute(name));
    // A single slip is two squares wide, and the ring sits inside them.
    expect(box("x")).toBeGreaterThanOrEqual(6);
    expect(box("x") + box("width")).toBeLessThanOrEqual(8);
    expect(box("y")).toBeGreaterThanOrEqual(0);
    expect(box("y") + box("height")).toBeLessThanOrEqual(1);
    canvas.remove();
  });

  it("turns with the symbol, the footprint turning with it", async () => {
    const canvas = await drawn({
      ...YARD,
      symbols: { ss1: { kind: "single_slip", at: [6, 0], rot: 90 } },
    });
    const mark = canvas.renderRoot.querySelector(".unaddressed")!;
    expect(Number(mark.getAttribute("width"))).toBeLessThan(
      Number(mark.getAttribute("height")),
    );
    canvas.remove();
  });

  it("clears on the keystroke, no second review being asked for", async () => {
    const canvas = await drawn();
    const spec = canvas.editor!.drawing.symbols.sw2!;
    canvas.editor!.edit("sw2", "sw2", { ...spec, addr: "32" });
    canvas.requestUpdate();
    await canvas.updateComplete;
    expect(worn(canvas)).toEqual(["ss1"]);
    canvas.remove();
  });
});

/**
 * The two modes (#168). One canvas paints the drawing for both views, and
 * `mode` decides what only one of them has: the editor's pins and face marks,
 * and the run's live state.
 *
 * A DOM test because that is the whole of the claim — which marks are on the
 * sheet — and because a mode that painted nothing at all would leave every
 * model test green.
 */
describe("what each mode draws", () => {
  /** Two blocks and the wire between them. */
  const RAILROAD: Drawing = {
    drawing: "two-blocks",
    symbols: {
      west: { kind: "block", at: [0, 0], length: 1000 },
      east: { kind: "block", at: [6, 0], length: 1000 },
    },
    wires: [["west.B", "east.A"]],
  };

  /** A run mid-move: a train standing in `west` facing B, the signal there
   *  clear, and a request marked at the end it is going to. */
  const LIVE: Overlay = {
    blocks: new Map([
      ["west", { state: "occupied", train: "goods", named: "goods", toward: "B", head: "B" }],
      ["east", { state: "locked", train: "goods" }],
    ]),
    lit: { legs: new Map(), wires: new Map() },
    aspects: new Map([["west.B", "clear"]]),
    detected: new Map(),
    positions: new Map(),
    stuck: new Map(),
    offered: new Map(),
    markers: [{ id: "goods-1", train: "goods", at: "east.A", role: "arrival" }],
    widgets: new Map(),
    locomotives: new Map(),
    colours: new Map(),
  };

  /** The run view's surface: the same canvas, told it is running, with the
   *  run view's own machine — which is quiet with nothing to gesture at. */
  async function running(live: Overlay = LIVE): Promise<TcCanvas> {
    const canvas = document.createElement("tc-canvas");
    canvas.mode = "run";
    canvas.drawing = structuredClone(RAILROAD);
    canvas.review = reviewed([]);
    canvas.live = live;
    canvas.machine = schedulingMachine(new Drag(), {
      painted: () => null,
      submit: () => undefined,
      remove: () => undefined,
      throwPoint: () => undefined,
      pressWidget: () => undefined,
      onRoster: () => false,
      showName: () => undefined,
    });
    document.body.append(canvas);
    await canvas.updateComplete;
    return canvas;
  }

  /** What a symbol's group is wearing. */
  function worn(canvas: TcCanvas, name: string): string[] {
    return [
      ...canvas.renderRoot.querySelector(`g[data-symbol="${name}"]`)!.classList,
    ];
  }

  /** A reported point holding a train is outlined amber and says what it
   *  reports (ADR-0097, #1108); one that is not wears neither. */
  it("marks a reported point holding a train, in words under it", async () => {
    const canvas = await running({ ...LIVE, stuck: new Map([["sw1", "closed"]]) });
    canvas.drawing = {
      ...structuredClone(RAILROAD),
      symbols: {
        ...structuredClone(RAILROAD.symbols),
        sw1: { kind: "turnout", at: [0, 4], addr: "12" },
        sw2: { kind: "turnout", at: [6, 4], addr: "13" },
      },
    };
    await canvas.updateComplete;
    expect(worn(canvas, "sw1")).toContain("stuck");
    expect(worn(canvas, "sw2")).not.toContain("stuck");
    const notes = [...canvas.renderRoot.querySelectorAll("text.note.stuck")];
    expect(notes.map((note) => note.textContent!.trim())).toEqual(["reports closed"]);
    canvas.remove();
  });

  /** The outline marks the block and the band says what is wrong. A note
   *  beneath it lay over the name in the block drawn there (#1955). */
  it("marks a disputed block and writes nothing beneath it", async () => {
    const canvas = await running({
      ...LIVE,
      blocks: new Map([...LIVE.blocks, ["east", { state: "free", dispute: "occupied" }]]),
    });
    expect(worn(canvas, "east")).toContain("disputed");
    expect(canvas.renderRoot.querySelectorAll("text.note")).toHaveLength(0);
    canvas.remove();
  });

  it("draws every pin while editing and none on a run", async () => {
    const editing = await canvasOn(RAILROAD, reviewed([]));
    expect(editing.renderRoot.querySelectorAll("circle.pin").length).toBe(4);
    editing.remove();

    const run = await running();
    expect(run.renderRoot.querySelectorAll("circle.pin")).toHaveLength(0);
    run.remove();
  });

  it("paints the run's state on a run and nothing of it while editing", async () => {
    const run = await running();
    expect(worn(run, "west")).toContain("occupied");
    expect(worn(run, "east")).toContain("locked");
    expect(run.renderRoot.querySelector(".signal.end-B.clear")).not.toBeNull();
    expect(run.renderRoot.querySelectorAll("circle.marker.arrival")).toHaveLength(1);
    expect(run.renderRoot.querySelectorAll("path.arrow")).toHaveLength(1);
    run.remove();

    const editing = await canvasOn(RAILROAD, reviewed([]));
    expect(worn(editing, "west")).toEqual(["symbol"]);
    expect(editing.renderRoot.querySelector(".signal.end-B.clear")).toBeNull();
    expect(editing.renderRoot.querySelectorAll(".marker")).toHaveLength(0);
    expect(editing.renderRoot.querySelectorAll("path.arrow")).toHaveLength(0);
    editing.remove();
  });

  /** The head's dot (#1519): at the end of the block the train's head stands
   *  at, in the train's colour, for a train with an arrow and no other. */
  describe("the head's dot", () => {
    /** `goods` in `west` facing B with its head at `head`, coloured orange. */
    function led(head: string): Overlay {
      return {
        ...LIVE,
        blocks: new Map([
          ["west", { state: "occupied", train: "goods", named: "goods", toward: "B", head }],
          ["east", { state: "locked", train: "goods" }],
        ]),
        colours: new Map([["goods", "orange"]]),
      };
    }

    /** Each dot: where it is and the style it wears. */
    function dots(canvas: TcCanvas): [number, number, string | null][] {
      return [...canvas.renderRoot.querySelectorAll("circle.head")].map((dot) => [
        Number(dot.getAttribute("cx")),
        Number(dot.getAttribute("cy")),
        dot.getAttribute("style"),
      ]);
    }

    it("is drawn at the end the arrow points at, for a train led by its head", async () => {
      // `west` runs from (0, 0.5) to (6, 0.5): the dot is 2 short of B.
      const run = await running(led("B"));
      expect(dots(run)).toEqual([[5, 0.5, "--train: var(--train-orange)"]]);
      run.remove();
    });

    it("is drawn at the other end, for a train led by its rear", async () => {
      const run = await running(led("A"));
      expect(dots(run)).toEqual([[1, 0.5, "--train: var(--train-orange)"]]);
      run.remove();
    });

    it("is smaller than the arrow and drawn after it", async () => {
      const run = await running(led("B"));
      const dot = run.renderRoot.querySelector("circle.head")!;
      expect(Number(dot.getAttribute("r"))).toBe(0.1);
      const arrow = run.renderRoot.querySelector("path.arrow")!;
      expect(arrow.compareDocumentPosition(dot) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
      run.remove();
    });

    it("is not drawn for a block with no arrow", async () => {
      const run = await running({
        ...LIVE,
        blocks: new Map([
          ["west", { state: "occupied", train: "goods", named: "goods" }],
          ["east", { state: "locked", train: "goods" }],
        ]),
      });
      expect(dots(run)).toEqual([]);
      run.remove();
    });
  });

  /** A waiting request's circles are in its train's colour (#1581), grey for
   *  a train the roster lacks. */
  it("draws each request marker in its train's colour", async () => {
    const run = await running({
      ...LIVE,
      markers: [
        { id: "goods-1", train: "goods", at: "west.B", role: "depart" },
        { id: "goods-1", train: "goods", at: "east.A", role: "arrival" },
        { id: "stray-1", train: "stray", at: "east.B", role: "arrival" },
      ],
      colours: new Map([["goods", "orange"]]),
    });
    const styles = [...run.renderRoot.querySelectorAll("circle.marker")].map((circle) => [
      circle.getAttribute("class"),
      circle.getAttribute("style"),
    ]);
    expect(styles).toEqual([
      ["marker depart", "--train: var(--train-orange)"],
      ["marker arrival", "--train: var(--train-orange)"],
      ["marker arrival", "--train: var(--hint)"],
    ]);
    run.remove();
  });

  /** A train's name is drawn in every block that carries it, whatever the
   *  block's colour, and nowhere else: no label on the connection (#897). */
  it("labels each block carrying a train, lit or not", async () => {
    const run = await running({
      ...LIVE,
      blocks: new Map([
        ["west", { state: "locked", train: "goods", named: "goods" }],
        ["east", { state: "committed", train: "goods", named: "goods" }],
      ]),
    });
    const names = [...run.renderRoot.querySelectorAll("text.name")].map(
      (text) => [text.textContent!.trim(), [...text.classList].join(" ")],
    );
    expect(names).toEqual([
      ["goods", "name train"],
      ["goods", "name train"],
    ]);
    run.remove();
  });

  /** A drop's arrival ends as a shade over the target block's body: the half
   *  at the one end named, the whole body for both (#896). The shade sits in
   *  the block's own group, so a turned or flipped block shades the half its
   *  pins say. No ring is drawn at a pin any more. */
  it("shades the half of the target block a drop would arrive at", async () => {
    const run = await running();
    const shade = (ends: ("A" | "B")[]) => {
      run.machine = {
        ...run.machine,
        marks: {
          reach: { from: { x: 0, y: 0 }, to: { x: 1, y: 0 } },
          target: { block: "east", ends },
        },
      };
      run.requestUpdate();
      return run.updateComplete.then(() => {
        expect(run.renderRoot.querySelectorAll("circle.marker.hover")).toHaveLength(0);
        const all = run.renderRoot.querySelectorAll("rect.arriving");
        expect(all).toHaveLength(1);
        const rect = all[0]!;
        expect(rect.closest("g[data-symbol]")!.getAttribute("data-symbol")).toBe("east");
        return [rect.getAttribute("x"), rect.getAttribute("width")].map(Number);
      });
    };
    const { x, w } = BLOCK.body;
    expect(await shade(["A"])).toEqual([x, w / 2]);
    expect(await shade(["B"])).toEqual([x + w / 2, w / 2]);
    expect(await shade(["A", "B"])).toEqual([x, w]);
    run.remove();
  });

  /** What each block end's detector reads, as a square inside the body at
   *  that end (#898): filled for occupied, hollow for clear, grey for unknown
   *  and for an end no row has named. Every end has one on a run, and none is
   *  drawn while editing. Square and not round, and in no lamp colour: the
   *  signals at the same ends are round red and green lamps. */
  it("draws each block end's detector reading on a run and none while editing", async () => {
    const run = await running({
      ...LIVE,
      detected: new Map([
        ["west.A", "occupied"],
        ["west.B", "clear"],
        ["east.A", "unknown"],
      ]),
    });
    const squares = [...run.renderRoot.querySelectorAll("rect.detector")].map(
      (rect) => [
        rect.closest("g[data-symbol]")!.getAttribute("data-symbol"),
        [...rect.classList].join(" "),
      ],
    );
    expect(squares).toEqual([
      ["west", "detector end-A occupied"],
      ["west", "detector end-B clear"],
      ["east", "detector end-A unknown"],
      ["east", "detector end-B unknown"],
    ]);
    // Each square sits inside the body, at the half of its own end.
    const { x, y, w, h } = BLOCK.body;
    for (const rect of run.renderRoot.querySelectorAll("rect.detector")) {
      const [left, top, width, height] = ["x", "y", "width", "height"].map((key) =>
        Number(rect.getAttribute(key)),
      );
      expect(width).toBe(height);
      expect(left).toBeGreaterThanOrEqual(x);
      expect(left + width).toBeLessThanOrEqual(x + w);
      expect(top).toBeGreaterThanOrEqual(y);
      expect(top + height).toBeLessThanOrEqual(y + h);
      const centre = left + width / 2;
      if (rect.classList.contains("end-A")) expect(centre).toBeLessThan(x + w / 2);
      else expect(centre).toBeGreaterThan(x + w / 2);
    }
    run.remove();

    const editing = await canvasOn(RAILROAD, reviewed([]));
    expect(editing.renderRoot.querySelectorAll("rect.detector")).toHaveLength(0);
    editing.remove();
  });

  /** The label is one rule with two answers: a block's own name in the editor,
   *  and the train standing in it on a run, which is the thing worth reading. */
  it("labels a block with its train on a run and with its name while editing", async () => {
    const run = await running();
    const names = [...run.renderRoot.querySelectorAll("text.name")].map(
      (text) => [text.textContent!.trim(), [...text.classList].join(" ")],
    );
    expect(names).toEqual([
      ["goods", "name train"],
      ["east", "name dim"],
    ]);
    run.remove();

    const editing = await canvasOn(RAILROAD, reviewed([]));
    expect(
      [...editing.renderRoot.querySelectorAll("text.name")].map((text) => [
        text.textContent!.trim(),
        [...text.classList].join(" "),
      ]),
    ).toEqual([
      ["west", "name"],
      ["east", "name"],
    ]);
    editing.remove();
  });

  /** The rule that puts lit wires last is one rule for both modes (#142), so a
   *  route's wire cannot be half hidden by a crossing unlit one either. */
  it("draws a route's lit wires last, wearing the claim and the train's colour", async () => {
    const run = await running({
      ...LIVE,
      lit: {
        legs: new Map(),
        wires: new Map([["east.A west.B", { claim: "locked", train: "goods" }]]),
      },
      colours: new Map([["goods", "teal"]]),
    });
    expect(
      [...run.renderRoot.querySelectorAll("line.wire")].map((line) => [
        [...line.classList].join(" "),
        line.getAttribute("style"),
      ]),
    ).toEqual([["wire lit locked", "--train: var(--train-teal)"]]);
    run.remove();
  });

  /** A committed wire is a thin line along the middle of the plain one, so the
   *  plain one is drawn under it (#1409). */
  it("draws a committed wire over the plain wire", async () => {
    const run = await running({
      ...LIVE,
      lit: {
        legs: new Map(),
        wires: new Map([["east.A west.B", { claim: "committed", train: "goods" }]]),
      },
      colours: new Map([["goods", "teal"]]),
    });
    expect(
      [...run.renderRoot.querySelectorAll("line.wire")].map((line) =>
        [...line.classList].join(" "),
      ),
    ).toEqual(["wire", "wire lit committed"]);
    run.remove();
  });

  /** A lock whose train the roster does not have is drawn in `--hint`
   *  (#1409). */
  it("sets the hint colour on a wire or a block whose train the roster lacks", async () => {
    const run = await running({
      ...LIVE,
      lit: {
        legs: new Map(),
        wires: new Map([["east.A west.B", { claim: "locked", train: "ghost" }]]),
      },
      blocks: new Map([["east", { state: "locked", train: "ghost" }]]),
    });
    expect(run.renderRoot.querySelector("line.wire.lit")!.getAttribute("style")).toBe(
      "--train: var(--hint)",
    );
    expect(
      run.renderRoot.querySelector(`g[data-symbol="east"]`)!.getAttribute("style"),
    ).toBe("--train: var(--hint)");
    run.remove();
  });

  it("sets the train's colour on a block it stands in, holds or heads for", async () => {
    const run = await running({ ...LIVE, colours: new Map([["goods", "olive"]]) });
    for (const block of ["west", "east"]) {
      expect(
        run.renderRoot.querySelector(`g[data-symbol="${block}"]`)!.getAttribute("style"),
      ).toBe("--train: var(--train-olive)");
    }
    run.remove();
  });
});

/**
 * A block a train stands in shows the photo of the train's first locomotive
 * in place of its name, the one the roster pane shows (#1018), and the name
 * where there is no photo. A tap shows the name for a while; a press that
 * moves picks the train up, as a press on the name did.
 *
 * Driven through the run view's own machine with something painted, so the
 * tap and the drag are told apart by the same rules a person meets.
 * happy-dom's `getScreenCTM` is the identity, so a client pixel is a square.
 */
describe("a train's photo in its block", () => {
  /** Two blocks, `west` over x 0…6 and `east` over x 6…12, on row 0. */
  const RAILROAD: Drawing = {
    drawing: "two-blocks",
    symbols: {
      west: { kind: "block", at: [0, 0], length: 1000 },
      east: { kind: "block", at: [6, 0], length: 1000 },
    },
    wires: [["west.B", "east.A"]],
  };

  /** `goods` standing in `west`, its first locomotive a BR 218. */
  const LIVE: Overlay = {
    blocks: new Map([
      ["west", { state: "occupied", train: "goods", named: "goods" }],
      ["east", { state: "free" }],
    ]),
    lit: { legs: new Map(), wires: new Map() },
    aspects: new Map(),
    detected: new Map(),
    positions: new Map(),
    stuck: new Map(),
    offered: new Map(),
    markers: [],
    widgets: new Map(),
    locomotives: new Map([["goods", "BR 218"]]),
    colours: new Map(),
  };

  let canvas: TcCanvas;
  let sent: Drop[];

  async function running(live: Overlay = LIVE): Promise<TcCanvas> {
    sent = [];
    canvas = document.createElement("tc-canvas");
    canvas.mode = "run";
    canvas.drawing = structuredClone(RAILROAD);
    canvas.review = reviewed([]);
    canvas.live = live;
    canvas.machine = schedulingMachine(new Drag(), {
      painted: () => ({
        drawing: canvas.drawing,
        review: canvas.review!,
        blocks: live.blocks,
        offered: new Map(),
      }),
      submit: (drop) => {
        sent.push(drop);
      },
      remove: () => undefined,
      throwPoint: () => undefined,
      pressWidget: () => undefined,
      onRoster: () => false,
      showName: (block) => canvas.showName(block),
    });
    document.body.append(canvas);
    await canvas.updateComplete;
    return canvas;
  }

  afterEach(() => {
    canvas.remove();
    vi.useRealTimers();
  });

  /** What a block's rectangle shows: the photo's route, or the text. */
  function shown(name: string): { photo: string | null; text: string | null } {
    const group = canvas.renderRoot.querySelector(`g[data-symbol="${name}"]`)!;
    return {
      photo: group.querySelector("image.photo")?.getAttribute("href") ?? null,
      text: group.querySelector("text.name")?.textContent!.trim() ?? null,
    };
  }

  function pointer(name: string, x: number, touch = false) {
    canvas.renderRoot.querySelector("svg")!.dispatchEvent(
      new PointerEvent(name, {
        bubbles: true,
        clientX: x,
        clientY: 0.5,
        pointerType: touch ? "touch" : "mouse",
      }),
    );
  }

  it("shows the photo of the train's first locomotive and not its name", async () => {
    await running();
    expect(shown("west")).toEqual({ photo: photoUrl("BR 218"), text: null });
    expect(shown("east")).toEqual({ photo: null, text: "east" });
  });

  /** Centred and fitted inside the rectangle, never cropped, and turned as
   *  the name is: outside the artwork's own group, so never mirrored. */
  it("fits the photo inside the rectangle, turned as the name is", async () => {
    await running();
    const photo = canvas.renderRoot.querySelector("image.photo")!;
    expect(photo.getAttribute("preserveAspectRatio")).toBe("xMidYMid meet");
    const [x, y, w, h] = ["x", "y", "width", "height"].map((key) =>
      Number(photo.getAttribute(key)),
    );
    expect(x! + w! / 2).toBeCloseTo(3);
    expect(y! + h! / 2).toBeCloseTo(0.5);
    expect(w).toBeLessThanOrEqual(BLOCK.body.w);
    expect(h).toBeLessThanOrEqual(BLOCK.body.h);
    expect(photo.getAttribute("transform")).toBe("rotate(0 3 0.5)");
    expect(photo.closest("g[transform]")!.getAttribute("data-symbol")).toBe("west");
  });

  /** A vertical block reads bottom to top, as its name does (`labelTurn`). */
  it("turns the photo on a vertical block", async () => {
    await running();
    canvas.drawing = {
      ...RAILROAD,
      symbols: { west: { kind: "block", at: [0, 0], rot: 90, length: 1000 } },
      wires: [],
    };
    await canvas.updateComplete;
    const photo = canvas.renderRoot.querySelector("image.photo")!;
    expect(photo.getAttribute("transform")).toBe("rotate(-90 0.5 3)");
  });

  it("shows the name where the train has no locomotive", async () => {
    await running({ ...LIVE, locomotives: new Map() });
    expect(shown("west")).toEqual({ photo: null, text: "goods" });
  });

  /** #1442. */
  it("fades the photo or the name of a train a throttle holds", async () => {
    const taken = new Map<string, BlockView>([
      ["west", { state: "occupied", train: "goods", named: "goods", taken: true }],
      ["east", { state: "free" }],
    ]);
    const faded = () =>
      [...canvas.renderRoot.querySelectorAll(".taken")].map((mark) => [
        mark.tagName.toLowerCase(),
        mark.closest("[data-symbol]")?.getAttribute("data-symbol") ?? null,
      ]);
    await running();
    expect(faded()).toEqual([]);
    canvas.live = { ...LIVE, blocks: taken };
    await canvas.updateComplete;
    expect(faded()).toEqual([["image", "west"]]);
    canvas.live = { ...LIVE, blocks: taken, locomotives: new Map() };
    await canvas.updateComplete;
    expect(faded()).toEqual([["text", "west"]]);
    expect(canvasStyles.cssText).toMatch(/\.photo\.taken,\s*\.name\.taken \{\s*opacity: 0\.45;/);
  });

  it("shows the name where the photo does not load", async () => {
    await running();
    canvas.renderRoot.querySelector("image.photo")!.dispatchEvent(new Event("error"));
    await canvas.updateComplete;
    expect(shown("west")).toEqual({ photo: null, text: "goods" });
  });

  /** Both blocks a train passing from one to the next is named in (#897). */
  it("shows the photo in both blocks a passing train is named in", async () => {
    await running({
      ...LIVE,
      blocks: new Map([
        ["west", { state: "occupied", train: "goods", named: "goods" }],
        ["east", { state: "occupied", train: "goods", named: "goods" }],
      ]),
    });
    expect(shown("west").photo).toBe(photoUrl("BR 218"));
    expect(shown("east").photo).toBe(photoUrl("BR 218"));
  });

  it("shows the name for three seconds after a tap, with a mouse or a finger", async () => {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    await running();
    for (const touch of [false, true]) {
      pointer("pointerdown", 3, touch);
      pointer("pointerup", 3.5, touch);
      await canvas.updateComplete;
      expect(shown("west")).toEqual({ photo: null, text: "goods" });
      expect(sent).toEqual([]);

      vi.advanceTimersByTime(2900);
      await canvas.updateComplete;
      expect(shown("west").text).toBe("goods");
      vi.advanceTimersByTime(100);
      await canvas.updateComplete;
      expect(shown("west")).toEqual({ photo: photoUrl("BR 218"), text: null });
    }
  });

  it("picks the train up on a press that moves past the slop", async () => {
    await running();
    pointer("pointerdown", 3);
    pointer("pointermove", 9);
    pointer("pointerup", 9);
    await canvas.updateComplete;
    expect(sent).toEqual([
      { train: "goods", block: "east", dest: ["east.A", "east.B"] },
    ]);
    expect(shown("west").photo).toBe(photoUrl("BR 218"));
  });

  /** #1153: a ring in the symbol's own group, on the block the overlay
   *  marks and no other. */
  it("rings a block with a sensor not reporting", async () => {
    await running({
      ...LIVE,
      blocks: new Map<string, BlockView>([
        ["west", { state: "free" }],
        ["east", { state: "free", unknownSensor: true }],
      ]),
    });
    const ringed = [...canvas.renderRoot.querySelectorAll(".unknown-sensor")].map((mark) =>
      mark.closest("g.symbol")!.getAttribute("data-symbol"),
    );
    expect(ringed).toEqual(["east"]);
  });

  /** #1192: `no arrival` under the block naming a train overdue, and under
   *  no other. */
  it("says no arrival under the block of a train overdue", async () => {
    await running({
      ...LIVE,
      blocks: new Map<string, BlockView>([
        ["west", { state: "occupied", train: "goods", named: "goods", overdue: true }],
        ["east", { state: "free" }],
      ]),
    });
    const notes = [...canvas.renderRoot.querySelectorAll("text.note.overdue")].map((note) => [
      note.getAttribute("x"),
      note.textContent!.trim(),
    ]);
    expect(notes).toEqual([["3", "no arrival"]]);
  });
});

/** A long press with a finger or a pen opens the menu a right-click opens
 *  (#1275). */
describe("a long press", () => {
  /** `goods` standing in `west` over x 0…6, `east` free over x 20…26, and a
   *  turnout below `west` offered a throw. */
  const RAILROAD: Drawing = {
    drawing: "block-and-point",
    symbols: {
      west: { kind: "block", at: [0, 0], length: 1000 },
      east: { kind: "block", at: [20, 0], length: 1000 },
      point: { kind: "turnout", at: [0, 4], addr: "8" },
    },
    wires: [],
  };

  const LIVE: Overlay = {
    blocks: new Map([
      ["west", { state: "occupied", train: "goods", named: "goods" }],
      ["east", { state: "free" }],
    ]),
    lit: { legs: new Map(), wires: new Map() },
    aspects: new Map(),
    detected: new Map(),
    positions: new Map(),
    stuck: new Map(),
    offered: new Map(),
    markers: [],
    widgets: new Map(),
    locomotives: new Map(),
    colours: new Map(),
  };

  const OFFERED = new Map([["point", { addr: "8", position: "thrown" as const }]]);

  let canvas: TcCanvas;
  let menus: object[];
  let sent: string[];

  async function running(): Promise<void> {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    menus = [];
    sent = [];
    canvas = document.createElement("tc-canvas");
    canvas.mode = "run";
    canvas.drawing = structuredClone(RAILROAD);
    canvas.review = reviewed([]);
    canvas.live = LIVE;
    canvas.machine = schedulingMachine(new Drag(), {
      painted: () => ({
        drawing: canvas.drawing,
        review: canvas.review!,
        blocks: LIVE.blocks,
        offered: OFFERED,
      }),
      submit: (drop) => sent.push(`drop ${drop.block}`),
      remove: (train) => sent.push(`remove ${train}`),
      throwPoint: (wanted) => sent.push(`throw ${wanted.addr}`),
      pressWidget: (name) => sent.push(`widget ${name}`),
      onRoster: () => false,
      showName: (block) => sent.push(`name ${block}`),
    });
    canvas.addEventListener("canvas-menu", (event) =>
      menus.push((event as CustomEvent<object>).detail),
    );
    document.body.append(canvas);
    await canvas.updateComplete;
  }

  /** The same railroad in the editor, driven by its own machine. */
  async function editing(): Promise<Editor> {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    menus = [];
    canvas = document.createElement("tc-canvas");
    const editor = new Editor(structuredClone(RAILROAD));
    canvas.editor = editor;
    canvas.review = reviewed([]);
    canvas.machine = editingMachine(
      new Gesture(),
      () => editor,
      () => canvas.review ?? UNREVIEWED,
      () => false,
    );
    canvas.addEventListener("canvas-menu", (event) =>
      menus.push((event as CustomEvent<object>).detail),
    );
    document.body.append(canvas);
    await canvas.updateComplete;
    return editor;
  }

  afterEach(() => {
    canvas.remove();
    vi.useRealTimers();
  });

  function pointer(
    name: string,
    x: number,
    y: number,
    pointerType = "touch",
    pointerId = 1,
  ) {
    canvas.renderRoot.querySelector("svg")!.dispatchEvent(
      new PointerEvent(name, {
        bubbles: true,
        clientX: x,
        clientY: y,
        pointerType,
        pointerId,
      }),
    );
  }

  it("opens the menu over a train held for half a second, and the release does nothing", async () => {
    await running();
    pointer("pointerdown", 3, 0.5);
    vi.advanceTimersByTime(499);
    expect(menus).toEqual([]);
    vi.advanceTimersByTime(1);
    expect(menus).toEqual([{ x: 3, y: 0.5, train: "goods", block: "west" }]);
    pointer("pointerup", 3, 0.5);
    vi.advanceTimersByTime(5000);
    expect(sent).toEqual([]);
  });

  it("opens it the same for a pen", async () => {
    await running();
    pointer("pointerdown", 3, 0.5, "pen");
    vi.advanceTimersByTime(500);
    expect(menus).toEqual([{ x: 3, y: 0.5, train: "goods", block: "west" }]);
    pointer("pointerup", 3, 0.5, "pen");
    expect(sent).toEqual([]);
  });

  it("throws no point released after a long press on it", async () => {
    await running();
    pointer("pointerdown", 0.5, 4.5);
    vi.advanceTimersByTime(500);
    pointer("pointerup", 0.5, 4.5);
    expect(sent).toEqual([]);
    expect(menus).toEqual([]);
  });

  it("throws the point on a tap, the timer running out after the release", async () => {
    await running();
    pointer("pointerdown", 0.5, 4.5);
    vi.advanceTimersByTime(400);
    pointer("pointerup", 0.5, 4.5);
    vi.advanceTimersByTime(5000);
    expect(sent).toEqual(["throw 8"]);
    expect(menus).toEqual([]);
  });

  it("shows the name on a tap on a train, and opens no menu", async () => {
    await running();
    pointer("pointerdown", 3, 0.5);
    pointer("pointerup", 3, 0.5);
    vi.advanceTimersByTime(500);
    expect(sent).toEqual(["name west"]);
    expect(menus).toEqual([]);
  });

  it("drags a train moved past the slop before the half second", async () => {
    await running();
    pointer("pointerdown", 3, 0.5);
    pointer("pointermove", 23, 0.5);
    vi.advanceTimersByTime(500);
    expect(menus).toEqual([]);
    pointer("pointerup", 23, 0.5);
    expect(sent).toEqual(["drop east"]);
  });

  it("opens no menu once a second finger lands", async () => {
    await running();
    pointer("pointerdown", 3, 0.5, "touch", 1);
    pointer("pointerdown", 5, 0.5, "touch", 2);
    vi.advanceTimersByTime(500);
    expect(menus).toEqual([]);
  });

  it("opens no menu for a pen held still while two fingers pinch", async () => {
    await running();
    pointer("pointerdown", 3, 0.5, "touch", 1);
    pointer("pointerdown", 5, 0.5, "touch", 2);
    pointer("pointerdown", 3, 0.5, "pen", 3);
    vi.advanceTimersByTime(500);
    expect(menus).toEqual([]);
  });

  it("leaves a mouse held still to the machine", async () => {
    await running();
    pointer("pointerdown", 3, 0.5, "mouse");
    vi.advanceTimersByTime(500);
    expect(menus).toEqual([]);
  });

  it("opens one menu where the browser raises contextmenu on the long press too", async () => {
    await running();
    pointer("pointerdown", 3, 0.5);
    vi.advanceTimersByTime(500);
    canvas.renderRoot
      .querySelector("svg")!
      .dispatchEvent(
        new MouseEvent("contextmenu", { bubbles: true, cancelable: true, clientX: 3, clientY: 0.5 }),
      );
    expect(menus).toHaveLength(1);
  });

  it("leaves Safari no text to select under the finger (#1310)", () => {
    // Safari stops selecting only for the prefixed rule, and a selection
    // under a long press brings its own Copy / Look Up menu up. happy-dom
    // selects nothing either way, so this reads the rule and a browser reads
    // what it does.
    const sheet = canvasStyles.cssText
      .replace(/\/\*[\s\S]*?\*\//g, "")
      .match(/\bsvg\s*\{[^{}]*\}/)?.[0];
    expect(sheet).toMatch(/-webkit-user-select:\s*none/);
    expect(sheet).toMatch(/-webkit-touch-callout:\s*none/);
  });

  it("opens the editor's menu over a symbol, and the release moves nothing", async () => {
    const editor = await editing();
    pointer("pointerdown", 3, 0.5);
    vi.advanceTimersByTime(500);
    expect(menus).toMatchObject([{ x: 3, y: 0.5, symbol: "west" }]);
    pointer("pointermove", 3, 20.5);
    pointer("pointerup", 3, 20.5);
    expect(editor.drawing.symbols.west!.at).toEqual([0, 0]);
    expect([...editor.selection]).toEqual(["west"]);
  });

  it("drops a symbol drag the press began inside its slop", async () => {
    // The editor's drag starts after 4 pixels and the long press allows 12,
    // so a press can be both: the menu takes it, and the release moves
    // nothing.
    const editor = await editing();
    pointer("pointerdown", 3, 0.5);
    pointer("pointermove", 3, 8.5);
    vi.advanceTimersByTime(500);
    pointer("pointerup", 3, 8.5);
    expect(editor.drawing.symbols.west!.at).toEqual([0, 0]);
  });
});

/**
 * A point on a run (ADR-0068, #666). The lit road says how a point on it lies,
 * so nothing on a lit point is drawn set against; an unlit point whose
 * position is known fades the road it does not offer.
 */
describe("a point on a run", () => {
  /** Three turnouts in a row: `lit` on a locked transit, `known` lying thrown
   *  off any lit road, and `unknown` nothing has commanded. */
  const POINTS: Drawing = {
    drawing: "points",
    symbols: {
      lit: { kind: "turnout", at: [0, 0], addr: "7" },
      known: { kind: "turnout", at: [4, 0], addr: "8" },
      unknown: { kind: "turnout", at: [8, 0], addr: "9" },
    },
    wires: [],
  };

  const LIVE: Overlay = {
    blocks: new Map(),
    lit: {
      legs: new Map([["lit", new Map([["straight", { claim: "locked", train: "goods" }]])]]),
      wires: new Map(),
    },
    aspects: new Map(),
    detected: new Map(),
    positions: new Map([
      ["lit", "thrown"],
      ["known", "thrown"],
    ]),
    stuck: new Map(),
    offered: new Map([
      ["known", { addr: "8", position: "closed" }],
      ["unknown", { addr: "9", position: "thrown" }],
    ]),
    markers: [],
    widgets: new Map(),
    locomotives: new Map(),
    colours: new Map(),
  };

  async function running(live: Overlay = LIVE): Promise<TcCanvas> {
    const canvas = document.createElement("tc-canvas");
    canvas.mode = "run";
    canvas.drawing = structuredClone(POINTS);
    canvas.review = reviewed([]);
    canvas.live = live;
    canvas.machine = schedulingMachine(new Drag(), {
      painted: () => null,
      submit: () => undefined,
      remove: () => undefined,
      throwPoint: () => undefined,
      pressWidget: () => undefined,
      onRoster: () => false,
      showName: () => undefined,
    });
    document.body.append(canvas);
    await canvas.updateComplete;
    return canvas;
  }

  /** The classes of every stroke a symbol draws. */
  function strokes(canvas: TcCanvas, name: string): string[] {
    return [
      ...canvas.renderRoot.querySelectorAll(`g[data-symbol="${name}"] path`),
    ].map((path) => path.getAttribute("class")!);
  }

  it("draws nothing set against on a point a lit road crosses", async () => {
    // Its lit leg is not the one its position offers — the align is still on
    // its way — and the road shows how it will lie, not a fade over it.
    const run = await running();
    expect(strokes(run, "lit").some((one) => one.includes("against"))).toBe(
      false,
    );
    run.remove();
  });

  /** Each leg wears its own claim and train, so two routes through one
   *  point are each drawn in their own colour, a wider line over a thinner
   *  one; a committed leg is a thin line over the plain track (#1409). */
  it("draws each leg of a point in its own train's colour, the weaker first", async () => {
    const run = await running({
      ...LIVE,
      lit: {
        legs: new Map([
          [
            "lit",
            new Map([
              ["straight", { claim: "locked", train: "goods" }],
              ["diverging", { claim: "committed", train: "rake" }],
            ]),
          ],
        ]),
        wires: new Map(),
      },
      colours: new Map([
        ["goods", "teal"],
        ["rake", "gold"],
      ]),
    });
    expect(
      [...run.renderRoot.querySelectorAll(`g[data-symbol="lit"] path`)].map((path) => [
        path.getAttribute("class"),
        path.getAttribute("style"),
      ]),
    ).toEqual([
      ["track", null],
      ["track lit committed", "--train: var(--train-gold)"],
      ["track lit locked", "--train: var(--train-teal)"],
    ]);
    expect(run.renderRoot.querySelector(`g[data-symbol="lit"]`)!.classList).not.toContain(
      "locked",
    );
    run.remove();
  });

  it("fades the road an unlit point does not offer, and nothing unknown", async () => {
    const run = await running();
    expect(strokes(run, "known")).toEqual(["track against", "track"]);
    expect(strokes(run, "unknown")).toEqual(["track", "track"]);
    run.remove();
  });

  it("puts the click cursor on the points offered a throw, and no other", async () => {
    // Which points those are is `scene.pointsOffered`'s; the canvas wears
    // the answer, so a lit point shows before the click that it throws
    // nothing (ADR-0068).
    const run = await running();
    const offered = [
      ...run.renderRoot.querySelectorAll("g.symbol.offered"),
    ].map((group) => group.getAttribute("data-symbol"));
    expect(offered).toEqual(["known", "unknown"]);
    const rules = canvasStyles.cssText
      .replace(/\/\*[\s\S]*?\*\//g, "")
      .match(/[^{}]*\.offered[^{}]*\{[^{}]*\}/g);
    expect(rules?.some((rule) => /cursor:\s*pointer/.test(rule))).toBe(true);
    run.remove();
  });
});

/** A widget is a box at its place and size with its name and kind, and a text
 *  widget shows its default text (ADR-0087, #928). */
describe("a widget in the editor", () => {
  const WIDGETS: Drawing = {
    drawing: "widgets",
    symbols: {},
    wires: [],
    widgets: {
      current: { kind: "text", at: [2, 1], default: "0.4 A" },
      horn: { kind: "button", at: [2, 3], payload: "horn" },
    },
  };

  it("draws a button as a ring round a disc on its square, and nothing else", async () => {
    const canvas = await canvasOn(WIDGETS, UNREVIEWED);
    const horn = canvas.renderRoot.querySelector('[data-widget="horn"]')!;
    const ring = horn.querySelector(".widget-ring")!;
    expect(["cx", "cy"].map((one) => ring.getAttribute(one))).toEqual(["2.5", "3.5"]);
    expect(horn.querySelector(".widget-disc")).not.toBeNull();
    expect(horn.querySelector("text, rect")).toBeNull();
  });

  it("shows a text widget's default text and nothing else", async () => {
    const canvas = await canvasOn(WIDGETS, UNREVIEWED);
    const current = canvas.renderRoot.querySelector('[data-widget="current"]')!;
    expect(current.querySelector(".widget-text")!.textContent).toBe("0.4 A");
    expect(current.querySelectorAll("text").length).toBe(1);
    expect(current.querySelector("rect, svg")).toBeNull();
  });

  it("draws a text widget's default with its codes read, as a run does (#1280)", async () => {
    const canvas = await canvasOn(
      {
        ...WIDGETS,
        widgets: { current: { kind: "text", at: [2, 1], default: "\x1b[1mStop\x1b[0m" } },
      },
      UNREVIEWED,
    );
    const text = canvas.renderRoot.querySelector('[data-widget="current"] .widget-text')!;
    const runs = [...text.querySelectorAll("tspan")];
    expect(runs.map((one) => [one.textContent, one.getAttribute("class")])).toEqual([
      ["Stop", "bold"],
    ]);
    expect(text.classList).not.toContain("placeholder");
  });

  it("shows a text widget with no default by its name, in the hint's colour", async () => {
    const canvas = await canvasOn(
      { ...WIDGETS, widgets: { current: { kind: "text", at: [2, 1] } } },
      UNREVIEWED,
    );
    const text = canvas.renderRoot.querySelector('[data-widget="current"] .widget-text')!;
    expect(text.textContent).toBe("current?");
    expect(text.classList).toContain("placeholder");
  });

  /** The ghost shows what a drop places, so its words are at the size a new
   *  text widget starts at, not the palette tile's larger one (#1279). */
  it("draws a text widget in flight at the normal size, and drops one with no size", async () => {
    const canvas = await canvasOn(WIDGETS, UNREVIEWED);
    canvas.editor!.beginPlace("text");
    const svg = canvas.renderRoot.querySelector("svg")!;
    svg.dispatchEvent(
      new PointerEvent("pointermove", { bubbles: true, clientX: 6.2, clientY: 5.2 }),
    );
    await canvas.updateComplete;
    const ghost = canvas.renderRoot.querySelector(".ghost .widget-text")!;
    expect(ghost.getAttribute("font-size")).toBe("0.4");
    svg.dispatchEvent(
      new PointerEvent("pointerup", { bubbles: true, clientX: 6.2, clientY: 5.2 }),
    );
    const placed = Object.entries(canvas.editor!.widgets).filter(
      ([name]) => !(name in WIDGETS.widgets!),
    );
    expect(placed).toHaveLength(1);
    expect(placed[0]![1].kind).toBe("text");
    expect(placed[0]![1]).not.toHaveProperty("text");
    canvas.remove();
  });

  it("shows a toggle at its default, or off where it has none", async () => {
    const canvas = await canvasOn(
      {
        ...WIDGETS,
        widgets: {
          plain: { kind: "toggle", at: [0, 0], on: "1", off: "0" },
          lit: { kind: "toggle", at: [0, 2], on: "1", off: "0", default: "on" },
        },
      },
      UNREVIEWED,
    );
    const track = (name: string) =>
      canvas.renderRoot.querySelector(`[data-widget="${name}"] .widget-track`)!.classList;
    expect(track("plain")).toContain("off");
    expect(track("lit")).toContain("on");
  });
});

/** A widget's `at` may be a half square (#1278), and the canvas draws and
 *  hit-tests it where it says, in the editor and on a run. */
describe("a widget on a half square", () => {
  const HALVES: Drawing = {
    drawing: "halves",
    symbols: {},
    wires: [],
    widgets: {
      whole: { kind: "button", at: [2, 1], payload: "whole" },
      half: { kind: "button", at: [2.5, 1], payload: "half" },
    },
  };

  const QUIET: Overlay = {
    blocks: new Map(),
    lit: { legs: new Map(), wires: new Map() },
    aspects: new Map(),
    detected: new Map(),
    positions: new Map(),
    stuck: new Map(),
    offered: new Map(),
    markers: [],
    widgets: new Map(),
    locomotives: new Map(),
    colours: new Map(),
  };

  function ringX(canvas: TcCanvas, name: string): number {
    return Number(
      canvas.renderRoot
        .querySelector(`[data-widget="${name}"] .widget-ring`)!
        .getAttribute("cx"),
    );
  }

  /** happy-dom's `getScreenCTM` is the identity, so a client pixel is a
   *  square. */
  function click(canvas: TcCanvas, x: number, y: number): void {
    const svg = canvas.renderRoot.querySelector("svg")!;
    for (const name of ["pointerdown", "pointerup"]) {
      svg.dispatchEvent(
        new PointerEvent(name, { bubbles: true, clientX: x, clientY: y }),
      );
    }
  }

  it("is drawn half a square right of a whole one, and a press takes it, in the editor", async () => {
    const canvas = await canvasOn(HALVES, UNREVIEWED);
    expect(ringX(canvas, "half") - ringX(canvas, "whole")).toBe(0.5);
    click(canvas, 3.2, 1.5);
    expect([...canvas.editor!.selection]).toEqual(["widget/half"]);
    canvas.remove();
  });

  it("is drawn half a square right of a whole one, and a press takes it, on a run", async () => {
    const pressed: string[] = [];
    const canvas = document.createElement("tc-canvas");
    canvas.mode = "run";
    canvas.drawing = structuredClone(HALVES);
    canvas.review = reviewed([]);
    canvas.live = QUIET;
    canvas.machine = schedulingMachine(new Drag(), {
      painted: () => ({
        drawing: canvas.drawing,
        review: canvas.review!,
        blocks: QUIET.blocks,
        offered: new Map(),
      }),
      submit: () => undefined,
      remove: () => undefined,
      throwPoint: () => undefined,
      pressWidget: (name) => pressed.push(name),
      onRoster: () => false,
      showName: () => undefined,
    });
    document.body.append(canvas);
    await canvas.updateComplete;
    expect(ringX(canvas, "half") - ringX(canvas, "whole")).toBe(0.5);
    click(canvas, 3.2, 1.5);
    expect(pressed).toEqual(["half"]);
    canvas.remove();
  });
});

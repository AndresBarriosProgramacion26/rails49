/**
 * The drag gesture on the live panel (#72), tested the way the editor's
 * gesture model is: grid points in, an arrival-end set or a cancel out. No
 * DOM — the component converts pixels into squares and nothing else.
 */

import { describe, expect, it } from "vitest";

import {
  Drag,
  schedulingMachine,
  trainAt,
  type Drop,
  type Painted,
} from "../src/model/drag.js";
import type { Drawing } from "../src/model/drawing.js";
import type { BlockView } from "../src/model/panel.js";
import type { Review } from "../src/model/store.js";
import type { PointWanted } from "../src/model/trace.js";

/**
 * Two blocks side by side, each six squares long with A at its west end:
 * `a` spans x 0…6 on row 0, `b` spans x 0…6 on row 2.
 */
const DRAWING: Drawing = {
  drawing: "toy",
  symbols: {
    a: { kind: "block", at: [0, 0], length: 1000 },
    b: { kind: "block", at: [0, 2], length: 1000 },
  },
  wires: [],
};

const REVIEW: Review = {
  red_pins: [],
  unpaired_portals: [],
  junctions: [],
  joints: [],
  motor_faults: [],
  layout: null,
  explain: null,
  refused: null,
  offending: [],
};

const BLOCKS = new Map<string, BlockView>([
  ["a", { state: "occupied", train: "t1", named: "t1", toward: "B" }],
  ["b", { state: "free" }],
]);

/** A point inside block `b`, `along` of the way from its A end to its B end. */
function on(block: "a" | "b", along: number) {
  return { x: along * 6, y: block === "a" ? 0.5 : 2.5 };
}

function held(): Drag {
  const drag = new Drag();
  expect(drag.down(DRAWING, REVIEW, BLOCKS, on("a", 0.5))).toBe(true);
  return drag;
}

describe("taking hold", () => {
  it("takes hold of the train standing under the press", () => {
    const drag = held();
    expect(drag.train).toBe("t1");
  });

  it("ignores a press on a block with no train in it", () => {
    const drag = new Drag();
    expect(drag.down(DRAWING, REVIEW, BLOCKS, on("b", 0.5))).toBe(false);
    expect(drag.train).toBeNull();
  });

  it("ignores a press on bare paper", () => {
    const drag = new Drag();
    expect(drag.down(DRAWING, REVIEW, BLOCKS, { x: 20, y: 20 })).toBe(false);
  });
});

/**
 * The one question the press and the right-click share (#124): which train
 * was clicked. Asked once so the drag and the "Turn around" menu can never
 * disagree about it.
 */
describe("the train under a point", () => {
  const asked = (point: { x: number; y: number }) =>
    trainAt(DRAWING, REVIEW, BLOCKS, point);

  it("names the train and the block it stands in", () => {
    expect(asked(on("a", 0.5))).toEqual({ train: "t1", block: "a" });
  });

  it("names none over an empty block or over bare paper", () => {
    expect(asked(on("b", 0.5))).toBeNull();
    expect(asked({ x: 20, y: 20 })).toBeNull();
  });

  /** A block locked ahead of a train does not carry its name: the train is
   *  somewhere else, and that is where a press finds it. */
  it("names none over a block merely locked or committed ahead of it", () => {
    const ahead = new Map<string, BlockView>([
      ["a", { state: "locked", train: "t1" }],
      ["b", { state: "committed", train: "t1" }],
    ]);
    expect(trainAt(DRAWING, REVIEW, ahead, on("a", 0.5))).toBeNull();
    expect(trainAt(DRAWING, REVIEW, ahead, on("b", 0.5))).toBeNull();
  });

  /** A route lights the block the train stands in, and the train is still
   *  there to be clicked: the name is what a press finds, not the colour
   *  (#897). */
  it("names the train in a block its route has locked or committed", () => {
    const lit = new Map<string, BlockView>([
      ["a", { state: "locked", train: "t1", named: "t1" }],
      ["b", { state: "committed", train: "t2", named: "t2" }],
    ]);
    expect(trainAt(DRAWING, REVIEW, lit, on("a", 0.5))).toEqual({ train: "t1", block: "a" });
    expect(trainAt(DRAWING, REVIEW, lit, on("b", 0.5))).toEqual({ train: "t2", block: "b" });
  });

  it("names a train passing between two blocks in both", () => {
    const both = new Map<string, BlockView>([
      ["a", { state: "locked", train: "t1", named: "t1" }],
      ["b", { state: "occupied", train: "t1", named: "t1" }],
    ]);
    expect(trainAt(DRAWING, REVIEW, both, on("a", 0.5))).toEqual({ train: "t1", block: "a" });
    expect(trainAt(DRAWING, REVIEW, both, on("b", 0.5))).toEqual({ train: "t1", block: "b" });
  });
});

describe("the thirds rule", () => {
  it("names the end the train enters through, dropping on an outer third", () => {
    const drag = held();
    drag.moved(DRAWING, REVIEW, on("b", 0.1));
    expect(drag.drop?.dest).toEqual(["b.A"]);
    drag.moved(DRAWING, REVIEW, on("b", 0.9));
    expect(drag.drop?.dest).toEqual(["b.B"]);
  });

  it("names both ends — either way round — on the middle third", () => {
    const drag = held();
    drag.moved(DRAWING, REVIEW, on("b", 0.5));
    expect(drag.drop).toEqual({ train: "t1", block: "b", dest: ["b.A", "b.B"] });
  });

  it("splits the block at the thirds, whichever way it is drawn", () => {
    const turned: Drawing = {
      ...DRAWING,
      symbols: { ...DRAWING.symbols, b: { kind: "block", at: [3, 2], rot: 90 } },
    };
    const drag = new Drag();
    drag.down(turned, REVIEW, BLOCKS, on("a", 0.5));
    // Turned a quarter, `b` runs south from (3.5, 2) to (3.5, 8): A on top.
    drag.moved(turned, REVIEW, { x: 3.5, y: 2.5 });
    expect(drag.drop?.dest).toEqual(["b.A"]);
    drag.moved(turned, REVIEW, { x: 3.5, y: 7.5 });
    expect(drag.drop?.dest).toEqual(["b.B"]);
    drag.moved(turned, REVIEW, { x: 3.5, y: 5 });
    expect(drag.drop?.dest).toEqual(["b.A", "b.B"]);
  });

  it("reads the ends of a flipped block from its pins, not from the page", () => {
    const flipped: Drawing = {
      ...DRAWING,
      symbols: { ...DRAWING.symbols, b: { kind: "block", at: [0, 2], flip: true } },
    };
    const drag = new Drag();
    drag.down(flipped, REVIEW, BLOCKS, on("a", 0.5));
    drag.moved(flipped, REVIEW, on("b", 0.1));
    expect(drag.drop?.dest).toEqual(["b.B"]);
  });
});

describe("dropping", () => {
  it("hands back what the hover showed", () => {
    const drag = held();
    drag.moved(DRAWING, REVIEW, on("b", 0.9));
    expect(drag.up(DRAWING, REVIEW, on("b", 0.9))).toEqual({
      train: "t1",
      block: "b",
      dest: ["b.B"],
    });
  });

  it("cancels on the train's own block, wherever in it", () => {
    const drag = held();
    drag.moved(DRAWING, REVIEW, on("a", 0.1));
    expect(drag.drop).toBeNull();
    expect(drag.up(DRAWING, REVIEW, on("a", 0.1))).toBeNull();
  });

  it("cancels on bare paper", () => {
    const drag = held();
    expect(drag.up(DRAWING, REVIEW, { x: 20, y: 20 })).toBeNull();
  });

  it("cancels when nothing was taken hold of", () => {
    const drag = new Drag();
    expect(drag.up(DRAWING, REVIEW, on("b", 0.5))).toBeNull();
  });

  it("lets go, so the next press starts a drag of its own", () => {
    const drag = held();
    drag.up(DRAWING, REVIEW, on("b", 0.5));
    expect(drag.train).toBeNull();
    expect(drag.drop).toBeNull();
  });

  it("submits a drop on an occupied block: the dispatcher decides, not this", () => {
    const busy = new Map(BLOCKS).set("b", {
      state: "occupied",
      train: "t2",
      named: "t2",
    } as BlockView);
    const drag = new Drag();
    drag.down(DRAWING, REVIEW, busy, on("a", 0.5));
    expect(drag.up(DRAWING, REVIEW, on("b", 0.5))?.dest).toEqual([
      "b.A",
      "b.B",
    ]);
  });
});

describe("what the drag draws", () => {
  it("runs from where the press was to where the pointer is", () => {
    const drag = held();
    drag.moved(DRAWING, REVIEW, on("b", 0.9));
    expect(drag.from).toEqual(on("a", 0.5));
    expect(drag.to).toEqual(on("b", 0.9));
  });

  it("abandons the gesture when the pointer leaves", () => {
    const drag = held();
    drag.cancel();
    expect(drag.train).toBeNull();
    expect(drag.from).toBeNull();
  });
});

/**
 * The same rules driven the way the canvas drives them (#168): one call per
 * pointer event, an `Outcome` back, and the gesture in flight as marks in grid
 * squares. `Drag` answers the same `Machine` the editor's `Gesture` does, so
 * the surface asks one question of both and this is the run view's half of it.
 */
describe("the run view's machine", () => {
  const PAINTED: Painted = {
    drawing: DRAWING,
    review: REVIEW,
    blocks: BLOCKS,
    offered: new Map(),
  };

  /** Where the roster pane is, in the screen pixels the machine reads: a drop
   *  at the origin is on it and one anywhere else is not. */
  const OVER_ROSTER = { x: 0, y: 0 };
  const OVER_CANVAS = { x: 500, y: 500 };

  /** A machine over the drawing above, with the drops it submitted, the
   *  trains it took off the layout and the blocks it showed a name in. */
  function machine(painting: Painted | null = PAINTED) {
    const sent: Drop[] = [];
    const lifted: string[] = [];
    const thrown: PointWanted[] = [];
    const pressed: string[] = [];
    const named: string[] = [];
    const it = schedulingMachine(new Drag(), {
      painted: () => painting,
      submit: (drop) => {
        sent.push(drop);
      },
      remove: (train) => {
        lifted.push(train);
      },
      throwPoint: (wanted) => {
        thrown.push(wanted);
      },
      pressWidget: (name) => {
        pressed.push(name);
      },
      onRoster: (screen) => screen.x === OVER_ROSTER.x && screen.y === OVER_ROSTER.y,
      showName: (block) => {
        named.push(block);
      },
    });
    return { sent, lifted, thrown, pressed, named, it };
  }

  const press = { button: 0, shift: false, touch: false, screen: { x: 0, y: 0 } };

  describe("a widget", () => {
    /** A button over block `a`, where a train stands: drawn over the
     *  symbols, so a press there is the widget's. */
    const COVERED: Painted = {
      ...PAINTED,
      drawing: {
        ...DRAWING,
        widgets: { horn: { kind: "button", at: [3, 0], payload: "horn" } },
      },
    };

    /** A text widget's words over block `a`: a press on one does nothing, so
     *  it is the train's (#939). */
    it("lets a press on a text widget through to the train under it", () => {
      const { pressed, it } = machine({
        ...PAINTED,
        drawing: {
          ...DRAWING,
          widgets: { current: { kind: "text", at: [3, 0], default: "0.4 A" } },
        },
      });
      expect(it.down(on("a", 0.5), press)).toBe("render");
      expect(pressed).toEqual([]);
    });

    it("is pressed by a click, before the train under it is taken hold of", () => {
      const { pressed, sent, it } = machine(COVERED);
      expect(it.down(on("a", 0.5), press)).toBe("quiet");
      expect(it.marks).toBeNull();
      it.up(on("a", 0.5), press.screen);
      expect(pressed).toEqual(["horn"]);
      expect(sent).toEqual([]);
    });

    it("is not pressed by a release off it, nor by a press that strayed", () => {
      const { pressed, it } = machine(COVERED);
      it.down(on("a", 0.5), press);
      it.up({ x: 40, y: 40 }, press.screen);
      it.down(on("a", 0.5), press);
      it.moved(on("a", 0.5), { x: 30, y: 0 });
      it.up(on("a", 0.5), { x: 30, y: 0 });
      expect(pressed).toEqual([]);
    });

    it("is not pressed with nothing to gesture at", () => {
      const { pressed, it } = machine(null);
      it.down(on("a", 0.5), press);
      it.up(on("a", 0.5), press.screen);
      expect(pressed).toEqual([]);
    });
  });

  it("is quiet through and through with nothing to gesture at", () => {
    // No railroad on screen, or no session to submit to: every call answers
    // quiet and nothing is drawn or written. That is the whole of the gate.
    const { sent, it } = machine(null);
    expect(it.down(on("a", 0.5), press)).toBe("quiet");
    expect(it.moved(on("b", 0.5), { x: 0, y: 0 })).toBe("quiet");
    expect(it.up(on("b", 0.5), OVER_CANVAS)).toBe("quiet");
    expect(it.left()).toBe("quiet");
    expect(it.marks).toBeNull();
    expect(it.menu(on("a", 0.5)).found).toBeNull();
    expect(sent).toEqual([]);
  });

  it("draws the reach and the ends a drop would ask for", () => {
    const { it } = machine();
    expect(it.down(on("a", 0.5), press)).toBe("render");
    expect(it.marks).toEqual({ reach: { from: on("a", 0.5), to: on("a", 0.5) } });

    it.moved(on("b", 0.9), { x: 0, y: 0 });
    // The outer third asks for one end, and the mark names it: the canvas
    // shades that half of the block (#896).
    expect(it.marks).toEqual({
      reach: { from: on("a", 0.5), to: on("b", 0.9) },
      target: { block: "b", ends: ["B"] },
    });

    it.moved(on("b", 0.1), { x: 0, y: 0 });
    expect(it.marks?.target).toEqual({ block: "b", ends: ["A"] });

    it.moved(on("b", 0.5), { x: 0, y: 0 });
    expect(it.marks?.target).toEqual({ block: "b", ends: ["A", "B"] });
  });

  it("submits the drop, and nothing where the release cancels", () => {
    const { sent, it } = machine();
    it.down(on("a", 0.5), press);
    expect(it.up(on("b", 0.5), OVER_CANVAS)).toBe("render");
    expect(sent).toEqual([{ train: "t1", block: "b", dest: ["b.A", "b.B"] }]);
    expect(it.marks).toBeNull();

    it.down(on("a", 0.5), press);
    it.up(on("a", 0.1), OVER_CANVAS);
    expect(sent).toHaveLength(1);
  });

  /**
   * A press on a train released within the slop is a tap: the block pressed
   * shows the train's name in place of its photo, and nothing is dropped
   * (#1018). A finger may wander further than a mouse before it is a drag.
   */
  describe("a tap on a train", () => {
    const at = (x: number, touch = false) => ({ ...press, touch, screen: { x, y: 500 } });

    it("shows its name and drops nothing", () => {
      const { named, sent, it } = machine();
      it.down(on("a", 0.5), at(500));
      it.moved(on("a", 0.5), { x: 503, y: 500 });
      expect(it.up(on("a", 0.5), { x: 503, y: 500 })).toBe("render");
      expect(named).toEqual(["a"]);
      expect(sent).toEqual([]);
      expect(it.marks).toBeNull();
    });

    it("allows twelve pixels of wander for a finger and four for a mouse", () => {
      const { named, it } = machine();
      it.down(on("a", 0.5), at(500, true));
      it.up(on("a", 0.5), { x: 512, y: 500 });
      it.down(on("a", 0.5), at(500));
      it.up(on("a", 0.5), { x: 508, y: 500 });
      it.down(on("a", 0.5), at(500, true));
      it.up(on("a", 0.5), { x: 513, y: 500 });
      expect(named).toEqual(["a"]);
    });

    it("is a drag once the pointer has moved past the slop, even back again", () => {
      const { named, sent, it } = machine();
      it.down(on("a", 0.5), at(500));
      it.moved(on("b", 0.5), { x: 520, y: 500 });
      it.moved(on("a", 0.5), { x: 500, y: 500 });
      it.up(on("a", 0.5), { x: 500, y: 500 });
      it.down(on("a", 0.5), at(500));
      it.moved(on("b", 0.5), { x: 520, y: 500 });
      it.up(on("b", 0.5), { x: 520, y: 500 });
      expect(named).toEqual([]);
      expect(sent).toEqual([{ train: "t1", block: "b", dest: ["b.A", "b.B"] }]);
    });

    it("is nothing on a block with no train in it", () => {
      const { named, it } = machine();
      it.down(on("b", 0.5), at(500));
      it.up(on("b", 0.5), { x: 500, y: 500 });
      expect(named).toEqual([]);
    });
  });

  /** The pointer left the sheet, or the gesture under it was cancelled. */
  it("abandons a drag in flight and nothing otherwise", () => {
    const { sent, it } = machine();
    it.down(on("a", 0.5), press);
    expect(it.left()).toBe("render");
    expect(it.marks).toBeNull();
    expect(sent).toEqual([]);
    expect(it.left()).toBe("quiet");
  });

  /** A second finger landed: the drag goes as it does on a cancel (#894). */
  it("abandons a drag when told to, submitting nothing", () => {
    const { sent, it } = machine();
    it.down(on("a", 0.5), { ...press, touch: true });
    expect(it.abandon()).toBe("render");
    expect(it.marks).toBeNull();
    expect(it.up(on("b", 0.5), OVER_CANVAS)).toBe("quiet");
    expect(sent).toEqual([]);
  });

  /** The right-click asks the same question of the same point the press does,
   *  and takes the gesture over from a drag the press had started. */
  it("finds the train under a right-click, abandoning any drag", () => {
    const { it } = machine();
    it.down(on("a", 0.5), press);
    expect(it.menu(on("a", 0.5))).toEqual({
      outcome: "render",
      found: { train: "t1", block: "a" },
    });
    expect(it.marks).toBeNull();
    expect(it.menu(on("b", 0.5)).found).toBeNull();
  });

  /** Nothing on a run's sheet is drawn out of place: a train's marker moves
   *  with the pointer and the drawing under it does not. */
  it("shifts no symbol", () => {
    const { it } = machine();
    it.down(on("a", 0.5), press);
    it.moved(on("b", 0.5), { x: 0, y: 0 });
    expect(it.shift("a")).toEqual({ x: 0, y: 0 });
  });

  /**
   * A click on a point asks for its other position (ADR-0068, #666): a press
   * released without moving, on a point the panel offers. Which points those
   * are, and what each asks for, is `scene.pointsOffered`'s; the machine only
   * tells a click from a drag.
   */
  describe("a click on a point", () => {
    /** Between the two blocks: `sw` at x 7…8 on row 0, which the panel
     *  offers, and `held` at x 7…8 on row 2, which it does not — a lit point,
     *  one sharing a lit point's address and one with none all look like
     *  this to the machine. */
    const POINTS: Painted = {
      ...PAINTED,
      drawing: {
        ...DRAWING,
        symbols: {
          ...DRAWING.symbols,
          sw: { kind: "turnout", at: [7, 0], addr: "7" },
          held: { kind: "turnout", at: [7, 2], addr: "8" },
        },
      },
      offered: new Map([["sw", { addr: "7", position: "thrown" }]]),
    };
    const SW = { x: 7.5, y: 0.5 };
    const HELD = { x: 7.5, y: 2.5 };
    const at = (screen: { x: number; y: number }) => ({ ...press, screen });

    it("asks for what the panel offers on a press released in place", () => {
      const { thrown, sent, it } = machine(POINTS);
      it.down(SW, at(OVER_CANVAS));
      expect(it.up(SW, OVER_CANVAS)).toBe("quiet");
      expect(thrown).toEqual([{ addr: "7", position: "thrown" }]);
      expect(sent).toEqual([]);
    });

    it("asks for nothing on a point the panel does not offer", () => {
      const { thrown, it } = machine(POINTS);
      it.down(HELD, at(OVER_CANVAS));
      it.up(HELD, OVER_CANVAS);
      expect(thrown).toEqual([]);
    });

    it("asks for nothing where the point stopped being offered mid-press", () => {
      // A route was committed through it between the press and the release:
      // what is on screen at the release is what is asked of.
      let painting: Painted = POINTS;
      const thrown: PointWanted[] = [];
      const it = schedulingMachine(new Drag(), {
        painted: () => painting,
        submit: () => undefined,
        remove: () => undefined,
        throwPoint: (wanted) => {
          thrown.push(wanted);
        },
        pressWidget: () => undefined,
        onRoster: () => false,
        showName: () => undefined,
      });
      it.down(SW, at(OVER_CANVAS));
      painting = { ...POINTS, offered: new Map() };
      it.up(SW, OVER_CANVAS);
      expect(thrown).toEqual([]);
    });

    it("is no click once the pointer has moved away, or off the point", () => {
      const { thrown, it } = machine(POINTS);
      it.down(SW, at(OVER_CANVAS));
      it.moved(SW, { x: OVER_CANVAS.x + 20, y: OVER_CANVAS.y });
      it.up(SW, { x: OVER_CANVAS.x + 20, y: OVER_CANVAS.y });
      it.down(SW, at(OVER_CANVAS));
      it.up(HELD, OVER_CANVAS);
      expect(thrown).toEqual([]);
    });

    it("is only a plain left press", () => {
      const { thrown, it } = machine(POINTS);
      it.down(SW, { button: 2, shift: false, touch: false, screen: OVER_CANVAS });
      it.up(SW, OVER_CANVAS);
      it.down(SW, { button: 0, shift: true, touch: false, screen: OVER_CANVAS });
      it.up(SW, OVER_CANVAS);
      expect(thrown).toEqual([]);
    });

    it("is dropped by the pointer leaving or a right-click", () => {
      const { thrown, it } = machine(POINTS);
      it.down(SW, at(OVER_CANVAS));
      it.left();
      it.up(SW, OVER_CANVAS);
      it.down(SW, at(OVER_CANVAS));
      it.menu(SW);
      it.up(SW, OVER_CANVAS);
      expect(thrown).toEqual([]);
    });

    it("is never what dragging a train across a point does", () => {
      // The press took hold of the train, so the release is a drop: let go on
      // the point it is a cancel, and carried on to a block it is a request.
      const { thrown, sent, it } = machine(POINTS);
      it.down(on("a", 0.5), at(OVER_CANVAS));
      it.moved(SW, { x: 600, y: 500 });
      it.up(SW, { x: 600, y: 500 });
      it.down(on("a", 0.5), at(OVER_CANVAS));
      it.moved(SW, { x: 600, y: 500 });
      it.moved(on("b", 0.5), { x: 500, y: 600 });
      it.up(on("b", 0.5), { x: 500, y: 600 });
      expect(thrown).toEqual([]);
      expect(sent).toEqual([{ train: "t1", block: "b", dest: ["b.A", "b.B"] }]);
    });

    /**
     * A fingertip covers more than a square at most zooms, so a tap is not
     * asked to land on the point: it throws the offered point nearest it,
     * within a square of the tap, and may wander further before it stops
     * being one (#893).
     */
    describe("tapped on a touch screen", () => {
      const tap = (screen: { x: number; y: number }) => ({
        ...press,
        touch: true,
        screen,
      });
      /** Half a square below `sw`, on a square with nothing on it. */
      const BELOW = { x: 7.5, y: 1 };

      it("throws the offered point half a square off the tap", () => {
        const { thrown, it } = machine(POINTS);
        it.down(BELOW, tap(OVER_CANVAS));
        it.up(BELOW, OVER_CANVAS);
        expect(thrown).toEqual([{ addr: "7", position: "thrown" }]);
      });

      it("is no click with a mouse at the same place", () => {
        const { thrown, it } = machine(POINTS);
        it.down(BELOW, at(OVER_CANVAS));
        it.up(BELOW, OVER_CANVAS);
        expect(thrown).toEqual([]);
      });

      it("throws the nearer of two offered points", () => {
        // `sw2` standing on end at x 9…10, on rows 0 and 1, beside `sw`.
        const TWO: Painted = {
          ...POINTS,
          drawing: {
            ...POINTS.drawing,
            symbols: {
              ...POINTS.drawing.symbols,
              sw2: { kind: "turnout", at: [9, 0], rot: 90, addr: "9" },
            },
          },
          offered: new Map([
            ["sw", { addr: "7", position: "thrown" }],
            ["sw2", { addr: "9", position: "closed" }],
          ]),
        };
        // Both taps on a bare square, each within a square of both points.
        const NEARER_SW2 = { x: 8.8, y: 1.05 };
        const NEARER_SW = { x: 8.6, y: 1.1 };
        const { thrown, it } = machine(TWO);
        it.down(NEARER_SW2, tap(OVER_CANVAS));
        it.up(NEARER_SW2, OVER_CANVAS);
        it.down(NEARER_SW, tap(OVER_CANVAS));
        it.up(NEARER_SW, OVER_CANVAS);
        expect(thrown).toEqual([
          { addr: "9", position: "closed" },
          { addr: "7", position: "thrown" },
        ]);
      });

      it("throws nothing more than a square from any offered point", () => {
        const { thrown, it } = machine(POINTS);
        it.down({ x: 7.5, y: 1.6 }, tap(OVER_CANVAS));
        it.up({ x: 7.5, y: 1.6 }, OVER_CANVAS);
        expect(thrown).toEqual([]);
      });

      it("allows twelve pixels of wander, and no more", () => {
        const { thrown, it } = machine(POINTS);
        const off = (dx: number) => ({ x: OVER_CANVAS.x + dx, y: OVER_CANVAS.y });
        it.down(SW, tap(OVER_CANVAS));
        it.moved(SW, off(12));
        it.up(SW, off(12));
        it.down(SW, tap(OVER_CANVAS));
        it.moved(SW, off(13));
        it.up(SW, off(13));
        expect(thrown).toEqual([{ addr: "7", position: "thrown" }]);
      });

      it("still takes hold of a train", () => {
        const { thrown, sent, it } = machine(POINTS);
        it.down(on("a", 0.95), tap(OVER_CANVAS));
        it.moved(on("b", 0.5), { x: 500, y: 600 });
        it.up(on("b", 0.5), { x: 500, y: 600 });
        expect(thrown).toEqual([]);
        expect(sent).toEqual([{ train: "t1", block: "b", dest: ["b.A", "b.B"] }]);
      });
    });
  });

  /**
   * A crossing train stands in no block, and its marker is its name in the
   * blocks that carry it (ADR-0069, #897). It is held like any other train:
   * a drop on the block its name is in asks for nothing, and a drop on any
   * other block asks for that block (#1424).
   */
  describe("a crossing train", () => {
    const CROSSING: Painted = {
      ...PAINTED,
      blocks: new Map<string, BlockView>([
        ["a", { state: "locked", train: "t2", named: "t2", crossing: true }],
        ["b", { state: "locked", train: "t2" }],
      ]),
    };

    const MARKER = on("a", 0.5);

    it("is taken hold of by a press on its name in a block", () => {
      const { it } = machine(CROSSING);
      expect(it.down(MARKER, press)).toBe("render");
      expect(it.marks).toEqual({ reach: { from: MARKER, to: MARKER } });
    });

    it("opens its menu there", () => {
      const { it } = machine(CROSSING);
      expect(it.menu(MARKER).found).toEqual({ train: "t2", block: "a" });
    });

    it("comes off the layout when dropped on the roster pane", () => {
      const { sent, lifted, it } = machine(CROSSING);
      it.down(MARKER, press);
      it.moved(on("b", 0.5), { x: 0, y: 0 });
      expect(it.up(on("b", 0.5), OVER_ROSTER)).toBe("render");
      expect(lifted).toEqual(["t2"]);
      expect(sent).toEqual([]);
    });

    it("asks for a block its name is not in when dropped on it", () => {
      const { sent, lifted, it } = machine(CROSSING);
      it.down(MARKER, press);
      it.moved(on("b", 0.5), { x: 0, y: 0 });
      expect(it.marks).toEqual({
        reach: { from: MARKER, to: on("b", 0.5) },
        target: { block: "b", ends: ["A", "B"] },
      });
      expect(it.up(on("b", 0.5), OVER_CANVAS)).toBe("render");
      expect(sent).toEqual([{ train: "t2", block: "b", dest: ["b.A", "b.B"] }]);
      expect(lifted).toEqual([]);
    });

    it("asks for nothing when dropped on the block its name is in", () => {
      const { sent, lifted, it } = machine(CROSSING);
      it.down(MARKER, press);
      it.moved(on("a", 0.9), { x: 0, y: 0 });
      expect(it.up(on("a", 0.9), OVER_CANVAS)).toBe("render");
      expect(sent).toEqual([]);
      expect(lifted).toEqual([]);
    });

    it("is not taken hold of in a block its name is not in", () => {
      const { it } = machine(CROSSING);
      expect(it.down(on("b", 0.5), press)).toBe("quiet");
    });
  });

  /** A train named in two blocks, its head in the next while its tail has
   *  not cleared the last: a drop back on either is the cancel gesture. */
  it("cancels a drop on either block a train passing between them is named in", () => {
    const { sent, it } = machine({
      ...PAINTED,
      blocks: new Map<string, BlockView>([
        ["a", { state: "occupied", train: "t1", named: "t1" }],
        ["b", { state: "occupied", train: "t1", named: "t1" }],
      ]),
    });
    it.down(on("a", 0.5), press);
    it.moved(on("b", 0.5), OVER_CANVAS);
    expect(it.marks).toEqual({ reach: { from: on("a", 0.5), to: on("b", 0.5) } });
    it.up(on("b", 0.5), OVER_CANVAS);
    expect(sent).toEqual([]);
  });
});

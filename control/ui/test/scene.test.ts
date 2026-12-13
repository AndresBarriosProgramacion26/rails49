/**
 * The panel's static view of a drawing: the fitted viewBox and the pose of a
 * direction arrow. Pure geometry, tested as numbers in, numbers out.
 */

import { describe, expect, it } from "vitest";

import type { Drawing } from "../src/model/drawing.js";
import type { Position } from "../src/symbols.generated.js";
import {
  arrowPose,
  fitBox,
  headPlace,
  pointsOffered,
  positionsBySymbol,
} from "../src/model/scene.js";

describe("fitBox", () => {
  it("frames every pin with a margin and headroom for notes", () => {
    const drawing: Drawing = {
      drawing: "scene",
      symbols: { b1: { kind: "block", at: [2, 3], length: 1000 } },
      wires: [],
    };
    // A block's pins sit at (2, 3.5) and (8, 3.5).
    expect(fitBox(drawing)).toEqual({ x: 1, y: 2, w: 8, h: 3 });
  });

  it("gives an empty drawing somewhere to look", () => {
    const drawing: Drawing = { drawing: "scene", symbols: {}, wires: [] };
    expect(fitBox(drawing)).toEqual({ x: -1, y: -1, w: 16, h: 11 });
  });
});

describe("arrowPose", () => {
  const block = { kind: "block" as const, at: [0, 0] as [number, number] };

  it("sits ahead of the centre, pointing at the end the train faces", () => {
    // Centre (3, 0.5), pin B at (6, 0.5): due east.
    const pose = arrowPose(block, "B");
    expect(pose.x).toBeCloseTo(4.1);
    expect(pose.y).toBeCloseTo(0.5);
    expect(pose.angle).toBeCloseTo(0);
  });

  it("turns with the facing and with the symbol", () => {
    expect(Math.abs(arrowPose(block, "A").angle)).toBeCloseTo(180);
    const turned = { ...block, rot: 90 as const };
    expect(Math.abs(arrowPose(turned, "B").angle)).toBeCloseTo(90);
  });
});

/** Where the head's dot goes: on the track, 2 squares from the block's
 *  centre toward the end the head stands at (#1519). */
describe("headPlace", () => {
  const block = { kind: "block" as const, at: [0, 0] as [number, number] };

  it("sits toward the B end for a head at B", () => {
    // Centre (3, 0.5), pin B at (6, 0.5).
    expect(headPlace(block, "B")).toEqual({ x: 5, y: 0.5 });
  });

  it("sits toward the A end for a head at A", () => {
    expect(headPlace(block, "A")).toEqual({ x: 1, y: 0.5 });
  });

  it("turns with the symbol", () => {
    // Stood on end the block is one square wide and six tall, its centre at
    // (0.5, 3), so the dot is 2 squares up or down from it.
    const turned = { ...block, rot: 90 as const };
    const [a, b] = [headPlace(turned, "A"), headPlace(turned, "B")];
    expect(a.x).toBeCloseTo(0.5);
    expect(b.x).toBeCloseTo(0.5);
    expect([a.y, b.y].sort()).toEqual([1, 5]);
  });

  it("sits at the end itself where the symbol is shorter than that", () => {
    // A one-square symbol: its pin is half a square from its centre.
    const short = { kind: "terminal" as const, at: [4, 2] as [number, number] };
    expect(headPlace(short, "P")).toEqual({ x: 4, y: 2.5 });
  });
});

/**
 * Where each point on the sheet lies: the alignment command's addresses read
 * back as the symbols wearing them (#98).
 */
describe("positionsBySymbol", () => {
  const drawing: Drawing = {
    drawing: "yard",
    symbols: {
      sw1: { kind: "turnout", at: [0, 0], addr: "12" },
      sw2: { kind: "turnout", at: [3, 0], addr: "12" },
      sw3: { kind: "turnout", at: [6, 0], addr: "13" },
      sw4: { kind: "turnout", at: [9, 0] },
      x1: { kind: "crossing", at: [12, 0] },
      b1: { kind: "block", at: [0, 3], length: 1000 },
    },
    wires: [],
  };

  const commanded = new Map<string, Position>([
    ["12", "thrown"],
    ["13", "closed"],
  ]);

  it("puts an address on every symbol wearing it", () => {
    // Two points on one address answer to one accessory output and move
    // together (ADR-0022), so both lie the way it was commanded.
    expect(positionsBySymbol(drawing, commanded)).toEqual(
      new Map([
        ["sw1", "thrown"],
        ["sw2", "thrown"],
        ["sw3", "closed"],
      ]),
    );
  });

  it("leaves an address no symbol wears out of it", () => {
    // The railroad is wired by hand and the drawing is edited by hand, so a
    // command can name an address this drawing knows nothing about. It is
    // one point the panel cannot show, not a panel that cannot draw.
    expect(positionsBySymbol(drawing, new Map([["99", "thrown"]]))).toEqual(
      new Map(),
    );
  });

  it("says nothing about a point no command has named", () => {
    expect(positionsBySymbol(drawing, new Map()).size).toBe(0);
  });
});

/**
 * What a click on each point asks for (ADR-0068, #666): the other position
 * from the one it is drawn in, `thrown` from one nothing has commanded, and
 * nothing at all from a point the dispatcher would drop it for.
 */
describe("pointsOffered", () => {
  const drawing: Drawing = {
    drawing: "yard",
    symbols: {
      sw1: { kind: "turnout", at: [0, 0], addr: "12" },
      sw2: { kind: "turnout", at: [3, 0], addr: "12" },
      sw3: { kind: "single_slip", at: [6, 0], addr: "13" },
      sw4: { kind: "turnout", at: [9, 0], addr: "14" },
      sw5: { kind: "turnout", at: [12, 0] },
      x1: { kind: "crossing", at: [15, 0] },
      b1: { kind: "block", at: [0, 3], length: 1000, addr: "15" },
    },
    wires: [],
  };

  const commanded = new Map<string, Position>([
    ["12", "thrown"],
    ["13", "closed"],
  ]);

  it("asks for the other position, and thrown where none is known", () => {
    expect(pointsOffered(drawing, new Map(), commanded)).toEqual(
      new Map([
        ["sw1", { addr: "12", position: "closed" }],
        ["sw2", { addr: "12", position: "closed" }],
        ["sw3", { addr: "13", position: "thrown" }],
        ["sw4", { addr: "14", position: "thrown" }],
      ]),
    );
  });

  it("offers nothing on a lit point, nor on one sharing its address", () => {
    // sw1 is on a lit road and sw2 wears the same address, so a throw of
    // either would throw sw1 under the route: the dispatcher drops it, and
    // the panel offers no click to be dropped.
    const lit = new Map([["sw1", new Set(["straight"])]]);
    expect([...pointsOffered(drawing, lit, commanded).keys()]).toEqual([
      "sw3",
      "sw4",
    ]);
  });
});

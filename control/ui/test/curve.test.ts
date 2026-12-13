/**
 * A locomotive's speed curve as the page reads it, and a train's top speed in
 * km/h from its addresses' curves (#1480). No DOM.
 */

import { describe, expect, it } from "vitest";

import { curveCleared, curveTop, kmhOf, topKmh } from "../src/model/curve.js";

describe("kmhOf", () => {
  /** 250 km/h in N is 434.03 mm/s on the track. */
  it("reads mm/s on the track as scale km/h", () => {
    expect(kmhOf(434.0277, "N")).toBeCloseTo(250, 2);
  });
});

describe("curveTop", () => {
  const curve = (fields: Record<string, unknown>) => ({ event: "curve", ...fields });

  it("reads a row's address, top speed, highest speed measured and count of measurements", () => {
    expect(
      curveTop(
        curve({ addr: "11", points: [[1, 208.33]], measured: 104.2, top: 208.33, measurements: 34 }),
      ),
    ).toEqual({
      addr: "11",
      top: 208.33,
      measured: 104.2,
      measurements: 34,
      estimated: null,
    });
  });

  it("reads a count that is not a whole number from 0 as none", () => {
    for (const measurements of [undefined, -1, 1.5, "3", true]) {
      expect(curveTop(curve({ addr: "11", top: 200, measurements }))).toEqual({
        addr: "11",
        top: 200,
        measured: null,
        measurements: null,
        estimated: null,
      });
    }
  });

  /** `curves` leaves `measured` out where the decoder has no measurement
   *  (#1534). */
  it("reads a row with no highest speed measured as having none", () => {
    expect(curveTop(curve({ addr: "11", top: 200, measurements: 0 }))?.measured).toBeNull();
  });

  it("reads a highest speed measured that is not a finite number above 0 as none", () => {
    for (const measured of [0, -5, NaN, Infinity, "100", null, true]) {
      expect(curveTop(curve({ addr: "11", top: 200, measured }))?.measured).toBeNull();
    }
  });

  it("reads a row's estimated top speed", () => {
    expect(curveTop(curve({ addr: "11", top: 200, estimated: 142 }))?.estimated).toBe(142);
  });

  it("reads an estimated top speed that is not a finite number above 0 as none", () => {
    for (const estimated of [undefined, 0, -5, NaN, Infinity, "100", null, true]) {
      expect(curveTop(curve({ addr: "11", top: 200, estimated }))?.estimated).toBeNull();
    }
  });

  /** The estimate is fitted to the passes since the top-speed CV was last
   *  written, so it is checked against no other field (#1617). */
  it("reads an estimated top speed above the row's top", () => {
    expect(curveTop(curve({ addr: "11", top: 200, estimated: 450 }))?.estimated).toBe(450);
  });

  it("refuses a row with no address or an empty one", () => {
    expect(curveTop(curve({ top: 200 }))).toBeNull();
    expect(curveTop(curve({ addr: "", top: 200 }))).toBeNull();
  });

  it("refuses a top that is not a number above 0", () => {
    expect(curveTop(curve({ addr: "11", top: 0 }))).toBeNull();
    expect(curveTop(curve({ addr: "11", top: "240" }))).toBeNull();
    expect(curveTop(curve({ addr: "11", top: NaN }))).toBeNull();
  });

  it("reads no other event", () => {
    expect(curveTop({ event: "power", addr: "11", top: 200 })).toBeNull();
  });

  it("reads no cleared row", () => {
    expect(curveTop(curve({ addr: "11", cleared: true }))).toBeNull();
  });
});

describe("curveCleared", () => {
  it("is the address of a row that was cleared", () => {
    expect(curveCleared({ event: "curve", addr: "11", cleared: true })).toBe("11");
  });

  it("is null for a row that says a curve, and for any other event", () => {
    expect(curveCleared({ event: "curve", addr: "11", top: 200 })).toBeNull();
    expect(curveCleared({ event: "power", addr: "11", cleared: true })).toBeNull();
  });
});

describe("topKmh", () => {
  // In N, 1 km/h is 1.736 mm/s: these are 150 km/h and 120 km/h, as
  // `tc49.lib.settings.mm_per_s` gives them.
  const tops = new Map([
    ["11", 260.4166666666667],
    ["12", 208.33333333333334],
    ["99", 50],
  ]);

  it("is the lowest of the train's addresses' tops, in whole km/h", () => {
    expect(topKmh(["11", "12"], tops, "N")).toBe(120);
    expect(topKmh(["11"], tops, "N")).toBe(150);
  });

  it("rounds down to a whole km/h", () => {
    expect(topKmh(["7"], new Map([["7", 208.33]]), "N")).toBe(119);
    expect(topKmh(["7"], new Map([["7", 434.03]]), "N")).toBe(250);
  });

  it("ignores rows for other addresses", () => {
    expect(topKmh(["11", "13"], tops, "N")).toBe(150);
  });

  it("is the assumed 250 km/h where none of its addresses has a row", () => {
    expect(topKmh(["13"], tops, "N")).toBe(250);
    expect(topKmh([], tops, "N")).toBe(250);
  });

  it("is the train's maximum speed where none of its addresses has a row", () => {
    expect(topKmh(["13"], tops, "N", 65)).toBe(65);
    expect(topKmh(["13"], tops, "N", 79.6)).toBe(79);
    expect(topKmh(["13"], tops, "N", null)).toBe(250);
  });

  it("is the lower of the maximum speed and the lowest row's top", () => {
    expect(topKmh(["11"], tops, "N", 65)).toBe(65);
    expect(topKmh(["11"], tops, "N", 200)).toBe(150);
    expect(topKmh(["11", "12"], tops, "N", 130.7)).toBe(120);
  });

  it("is the assumed 250 km/h where the scale is not said", () => {
    expect(topKmh(["11"], tops, null)).toBe(250);
  });

  it("turns the top into km/h at the scale", () => {
    // 208.33 mm/s at 1:87 is 65.2 km/h.
    expect(topKmh(["12"], tops, "H0")).toBe(65);
  });
});

/**
 * The setup row and the makes row as the page reads them, and the words the
 * stock view shows for them (rails49/.github#116). No DOM.
 */

import { describe, expect, it } from "vitest";

import {
  adjustTarget,
  band,
  listed,
  listedMakes,
  neverRefusal,
  notRunning,
  outcome,
  setupCleared,
  setupRow,
} from "../src/model/decoder-setup.js";

/** 120% of the maximum speed rounded up to a multiple of 5 km/h, as
 *  `tc49.lib.top_speed.throttle_maximum` gives it (#1852). */
describe("adjustTarget", () => {
  it.each([
    [100, 120],
    [80, 100],
    [90, 110],
    [160, 195],
    [75, 90],
    [82.5, 100],
  ])("brings %s km/h to %s km/h", (maxSpeed, target) => {
    expect(adjustTarget(maxSpeed)).toBe(target);
  });
});

describe("band", () => {
  it("runs from the maximum speed to 10% above the target, to 0.1 km/h", () => {
    expect(band(75)).toEqual([75, 99]);
    expect(band(160)).toEqual([160, 214.5]);
  });
});

describe("setupRow", () => {
  const setup = (fields: Record<string, unknown>) => ({ event: "setup", at: 31, ...fields });

  it("reads a done adjustment with its detail", () => {
    expect(
      setupRow(
        setup({ addr: "11", action: "adjust", state: "done", detail: "CV 5 from 255 to 84" }),
      ),
    ).toEqual({ addr: "11", action: "adjust", state: "done", detail: "CV 5 from 255 to 84" });
  });

  it("reads a row with nothing optional as having no detail", () => {
    expect(setupRow(setup({ addr: "11", action: "setup", state: "running" }))).toEqual({
      addr: "11",
      action: "setup",
      state: "running",
      detail: null,
    });
  });

  it("reads a failed row's detail", () => {
    const detail = "reading CV 29: no acknowledgement";
    expect(
      setupRow(setup({ addr: "11", action: "setup", state: "failed", detail }))?.detail,
    ).toBe(detail);
  });

  const good = { addr: "11", action: "setup", state: "done" };
  it.each([
    ["an event named curve", { event: "curve", ...good }],
    ["no addr", { event: "setup", action: "setup", state: "done" }],
    ["an empty addr", { event: "setup", ...good, addr: "" }],
    ["an addr that is a number", { event: "setup", ...good, addr: 11 }],
    ["the action reset", { event: "setup", ...good, action: "reset" }],
    ["the action read", { event: "setup", ...good, action: "read" }],
    ["the state waiting", { event: "setup", ...good, state: "waiting" }],
    ["a detail that is a number", { event: "setup", ...good, detail: 7 }],
    ["a detail that is null", { event: "setup", ...good, detail: null }],
    ["a cleared row", { event: "setup", addr: "11", cleared: true }],
  ])("is null for %s", (_, event) => {
    expect(setupRow(event)).toBeNull();
  });
});

describe("setupCleared", () => {
  it("is the address of a row that was cleared", () => {
    expect(setupCleared({ event: "setup", addr: "11", cleared: true })).toBe("11");
  });

  it("is null for a row that says a state, and for any other event", () => {
    expect(
      setupCleared({ event: "setup", addr: "11", action: "setup", state: "done" }),
    ).toBeNull();
    expect(setupCleared({ event: "curve", addr: "11", cleared: true })).toBeNull();
  });
});

const ROW = {
  event: "makes",
  at: 3,
  makes: [
    {
      make: "esu-lokpilot-5-micro-dcc",
      name: "ESU LokPilot 5 micro DCC",
      never: [{ cv: 8 }, { cv: 54, value: 0 }],
    },
    { make: "nmra", name: "NMRA standard CVs", never: [{ cv: 8 }] },
  ],
};

describe("listedMakes", () => {
  it("reads each make in the row's order, a write with no value as every write", () => {
    expect(listedMakes(ROW)).toEqual([
      {
        make: "esu-lokpilot-5-micro-dcc",
        name: "ESU LokPilot 5 micro DCC",
        never: [
          { cv: 8, value: null },
          { cv: 54, value: 0 },
        ],
      },
      { make: "nmra", name: "NMRA standard CVs", never: [{ cv: 8, value: null }] },
    ]);
  });

  it("reads no makes as none listed", () => {
    expect(listedMakes({ event: "makes", makes: [] })).toEqual([]);
  });

  const good = { make: "nmra", name: "NMRA standard CVs", never: [] };
  const makes = (...entries: unknown[]) => ({ event: "makes", makes: entries });
  const never = (...writes: unknown[]) => makes({ ...good, never: writes });
  it.each([
    ["no makes", { event: "makes" }],
    ["makes an object", { event: "makes", makes: {} }],
    ["an empty make", makes({ ...good, make: "" })],
    ["an entry with no name", makes({ make: "nmra", never: [] })],
    ["an entry with no never", makes({ make: "nmra", name: "NMRA" })],
    ["never an object", makes({ ...good, never: {} })],
    ["a never write {}", never({})],
    ["a never write at CV 0", never({ cv: 0 })],
    ["a never value of 256", never({ cv: 8, value: 256 })],
    ["a never value that is null", never({ cv: 8, value: null })],
    ["one good entry and one bad one", makes(good, { ...good, make: "" })],
  ])("is null for %s", (_, event) => {
    expect(listedMakes(event)).toBeNull();
  });
});

describe("listed", () => {
  const makes = listedMakes(ROW);

  it("is the entry of the make", () => {
    expect(listed(makes, "nmra")?.name).toBe("NMRA standard CVs");
  });

  it("is null with no list, no make or no such entry", () => {
    expect(listed(null, "nmra")).toBeNull();
    expect(listed(makes, undefined)).toBeNull();
    expect(listed(makes, "other")).toBeNull();
  });
});

describe("the words", () => {
  it("says what the action is and how it stands", () => {
    const row = { addr: "460", detail: null } as const;
    expect(outcome({ ...row, action: "setup", state: "running" })).toBe(
      "Setup on the programming track: running",
    );
    expect(outcome({ ...row, action: "adjust", state: "done" })).toBe(
      "Adjustment on the main: done",
    );
  });

  it("says the running railroad has no such locomotive", () => {
    expect(notRunning("460")).toBe("The running railroad has no locomotive at address 460.");
  });
});

describe("neverRefusal", () => {
  const esu = listed(listedMakes(ROW), "esu-lokpilot-5-micro-dcc");

  it("refuses every write of a CV listed with no value", () => {
    expect(neverRefusal(esu, 8, 3)).toBe(
      "Not sent: ESU LokPilot 5 micro DCC refuses any write of CV 8.",
    );
  });

  it("refuses the one value listed", () => {
    expect(neverRefusal(esu, 54, 0)).toBe(
      "Not sent: ESU LokPilot 5 micro DCC refuses the value 0 in CV 54.",
    );
  });

  it("refuses nothing else, and nothing with no make", () => {
    expect(neverRefusal(esu, 54, 1)).toBeNull();
    expect(neverRefusal(esu, 5, 84)).toBeNull();
    expect(neverRefusal(null, 8, 3)).toBeNull();
  });
});

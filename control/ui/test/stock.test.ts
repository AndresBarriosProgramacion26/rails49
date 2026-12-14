// @vitest-environment happy-dom

/**
 * The roster document's calls: which route each one asks, and what it makes of
 * the answer (#388).
 *
 * At the client rather than through the screen that now edits them
 * (`test/making.test.ts`): what is under test is that the document's route and
 * the run views' derived one are two routes — `GET` and `PUT` on
 * `/rosters/<railroad>` are inverses over the file, and
 * `/rosters/<railroad>/trains` is what the panel and the throttle read.
 *
 * Then the speed graph of a locomotive's model and car, through the screen
 * (#1636, #1646): where *Speed graph* shows, what the dialog opens at, and
 * what *Apply* and *Cancel* leave in the four fields.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import "../src/ui/tc-app.js";
import type { RosterDoc } from "../src/model/store.js";
import { readRoster, readTrains, saveRoster } from "../src/model/store.js";
import type { TcApp } from "../src/ui/tc-app.js";
import { mounted, serving, settled, stocking, tabbed, type Answers } from "./support/shell.js";
import { brokering, loads, stored, unbrokered } from "./support/session.js";

/** A car for each of the two Krokodils, and a rake of anonymous hoppers behind
 *  one of them: `cars` holds what there is something to say about, and the
 *  hoppers are named by their model where they are used (ADR-0061). */
const OVAL: RosterDoc = {
  roster: "oval",
  cars: {
    "krokodil-a": { model: "arnold-ce68", addr: "3" },
    "krokodil-b": { model: "arnold-ce68", addr: "4" },
  },
  trains: {
    ore: {
      colour: "orange",
      cars: [{ car: "krokodil-a" }, { model: "hopper" }, { model: "hopper" }],
    },
    shunt: { colour: "orange", cars: [{ car: "krokodil-b", orientation: "reverse" }] },
  },
};

interface Asked {
  path: string;
  method: string;
  body: unknown;
}

const asked: Asked[] = [];
let answer: { ok: boolean; body: unknown } = { ok: true, body: {} };
let real: typeof globalThis.fetch;

describe("a railroad's roster", () => {
  beforeEach(() => {
    real = globalThis.fetch;
    asked.length = 0;
    globalThis.fetch = ((path: string, init?: RequestInit) => {
      asked.push({
        path,
        method: init?.method ?? "GET",
        body: init?.body === undefined ? undefined : JSON.parse(String(init.body)),
      });
      return Promise.resolve({
        ok: answer.ok,
        json: () => Promise.resolve(answer.body),
      } as unknown as Response);
    }) as unknown as typeof fetch;
  });

  afterEach(() => {
    globalThis.fetch = real;
  });

  it("reads the document at the railroad's own path", async () => {
    answer = { ok: true, body: OVAL };
    expect(await readRoster("oval")).toEqual(OVAL);
    expect(asked).toEqual([{ path: "/rosters/oval", method: "GET", body: undefined }]);
  });

  it("reads a railroad that owns nothing as the empty document", async () => {
    // A drawing saved this morning has no roster file beside it, and that is
    // what the screen writing the first car draws itself from.
    answer = { ok: true, body: { roster: "oval", cars: {}, trains: {} } };
    expect(await readRoster("oval")).toEqual({
      roster: "oval",
      cars: {},
      trains: {},
    });
  });

  it("saves it under the railroad the document names itself for", async () => {
    answer = { ok: true, body: { saved: "oval" } };
    await saveRoster(OVAL);
    expect(asked).toEqual([{ path: "/rosters/oval", method: "PUT", body: OVAL }]);
  });

  it("saves the whole document, so a car left out is a car removed", async () => {
    answer = { ok: true, body: { saved: "oval" } };
    await saveRoster({ ...OVAL, cars: { "krokodil-a": { model: "arnold-ce68" } } });
    expect((asked[0]!.body as RosterDoc).cars).toEqual({
      "krokodil-a": { model: "arnold-ce68" },
    });
  });

  it("throws what the store said where a roster does not validate", async () => {
    // Strict, unlike a drawing: there is no picture to look at, so nothing is
    // written and there is one thing to report and nothing to undo.
    answer = { ok: false, body: { error: "roster 'oval': names unknown model …" } };
    await expect(saveRoster(OVAL)).rejects.toThrow("names unknown model");
  });

  it("reads the derived trains at a path below the document", async () => {
    answer = { ok: true, body: { roster: "oval", trains: { ore: { length: 722 } } } };
    expect(await readTrains("oval")).toEqual({
      roster: "oval",
      trains: { ore: { length: 722 } },
    });
    expect(asked[0]!.path).toBe("/rosters/oval/trains");
  });

  it("encodes a railroad whose name needs it, on both routes", async () => {
    answer = { ok: true, body: OVAL };
    await readRoster("east & west");
    await readTrains("east & west");
    expect(asked.map((one) => one.path)).toEqual([
      "/rosters/east%20%26%20west",
      "/rosters/east%20%26%20west/trains",
    ]);
  });
});

describe("the speed graph", () => {
  let store: Answers;

  beforeEach(() => {
    brokering();
    store = serving({
      drawings: ["toy"],
      read: stored,
      catalogue: {
        re460: { model: "re460", name: "Re 460", kind: "locomotive", length: 189, max_speed: 140 },
        coach: { model: "coach", name: "EW IV B", kind: "passenger", length: 280 },
      },
      documentOf: () => ({
        roster: "toy",
        cars: { "Re 460 001": { model: "re460", acceleration: 20 }, "EW 1": { model: "coach" } },
        trains: {},
      }),
    });
  });

  afterEach(() => {
    vi.restoreAllMocks();
    unbrokered();
  });

  async function opened(): Promise<TcApp> {
    const shell = await mounted("stock");
    await loads(shell, "toy");
    return shell;
  }

  function part(shell: TcApp, selector: string): HTMLElement | null {
    return stocking(shell).renderRoot.querySelector<HTMLElement>(selector);
  }

  async function pressed(shell: TcApp, selector: string): Promise<void> {
    part(shell, selector)!.click();
    await settled(shell);
  }

  /** One card of a list, by the name it shows, and its editor open. */
  async function chosen(shell: TcApp, list: "cars" | "models", name: string): Promise<void> {
    await tabbed(shell, part(shell, `sl-tab[panel="${list}"]`)!);
    const cards = [...stocking(shell).renderRoot.querySelectorAll<HTMLElement>("button.card")];
    cards.find((one) => one.querySelector(".name")!.textContent!.trim() === name)!.click();
    await settled(shell);
  }

  const FIELDS = ["max-speed", "acceleration", "deceleration", "full-power"];

  /** The four fields of the editor open, as typed. */
  function fields(shell: TcApp): string[] {
    return FIELDS.map((field) => (part(shell, `.motion sl-input.${field}`) as HTMLInputElement).value);
  }

  const SLIDERS = ["asked", "acceleration", "deceleration", "full-power"];

  /** The four sliders of the dialog, by their values. */
  function sliders(shell: TcApp): string[] {
    return SLIDERS.map(
      (field) => (part(shell, `look-dialog.speed-graph input.${field}`) as HTMLInputElement).value,
    );
  }

  /** A slider moved to `value`. */
  async function slid(shell: TcApp, field: string, value: string): Promise<void> {
    const slider = part(shell, `look-dialog.speed-graph input.${field}`) as HTMLInputElement;
    slider.value = value;
    slider.dispatchEvent(new Event("input"));
    await settled(shell);
  }

  it("shows on a locomotive's model and on a car of one, and on no other", async () => {
    const shell = await opened();
    const shown: [string, boolean][] = [];
    for (const [list, name] of [
      ["models", "Re 460"],
      ["models", "EW IV B"],
      ["cars", "Re 460 001"],
      ["cars", "EW 1"],
    ] as const) {
      await chosen(shell, list, name);
      shown.push([name, part(shell, "sl-button.speed-graph") !== null]);
    }
    expect(shown).toEqual([
      ["Re 460", true],
      ["EW IV B", false],
      ["Re 460 001", true],
      ["EW 1", false],
    ]);
  });

  it("opens at the values in force: the car's own where set, else its model's", async () => {
    const shell = await opened();
    await chosen(shell, "models", "Re 460");
    await pressed(shell, "sl-button.speed-graph");
    expect(sliders(shell)).toEqual(["140", "30", "45", "33"]);

    await pressed(shell, "look-dialog.speed-graph .cancel");
    await chosen(shell, "cars", "Re 460 001");
    await pressed(shell, "sl-button.speed-graph");
    expect(sliders(shell)).toEqual(["140", "20", "45", "33"]);
  });

  it("asks the maximum speed in force at most", async () => {
    const shell = await opened();
    await chosen(shell, "cars", "Re 460 001");
    await pressed(shell, "sl-button.speed-graph");
    const asked = part(shell, "look-dialog.speed-graph input.asked") as HTMLInputElement;
    expect(asked.max).toBe("140");
    expect(part(shell, "look-dialog.speed-graph sl-input.max-speed")).toBeNull();
  });

  it("runs Up and Down to 100 and Full power % to 100", async () => {
    const shell = await opened();
    await chosen(shell, "models", "Re 460");
    await pressed(shell, "sl-button.speed-graph");
    const top = (field: string) =>
      (part(shell, `look-dialog.speed-graph input.${field}`) as HTMLInputElement).max;
    expect(SLIDERS.map(top)).toEqual(["140", "100", "100", "100"]);
  });

  it("shows a rate above 100 and keeps it on Apply unless its slider moves", async () => {
    store.catalogue["re460"]!.acceleration = 200;
    const shell = await opened();
    await chosen(shell, "models", "Re 460");
    await pressed(shell, "sl-button.speed-graph");
    const amount = part(shell, "look-dialog.speed-graph input.acceleration")!.nextElementSibling!;
    expect(amount.textContent!.trim()).toBe("200");
    expect(sliders(shell)[1]).toBe("100");
    await pressed(shell, "look-dialog.speed-graph .apply");
    expect(fields(shell)).toEqual(["140", "200", "", ""]);

    await pressed(shell, "sl-button.speed-graph");
    await slid(shell, "deceleration", "60");
    await pressed(shell, "look-dialog.speed-graph .apply");
    expect(fields(shell)).toEqual(["140", "200", "60", ""]);
  });

  it("writes no maximum speed on Apply after the speed asked moves", async () => {
    const shell = await opened();
    await chosen(shell, "models", "Re 460");
    await pressed(shell, "sl-button.speed-graph");
    await slid(shell, "asked", "80");
    await pressed(shell, "look-dialog.speed-graph .apply");
    expect(fields(shell)).toEqual(["140", "", "", ""]);

    await chosen(shell, "cars", "Re 460 001");
    await pressed(shell, "sl-button.speed-graph");
    await slid(shell, "asked", "80");
    await pressed(shell, "look-dialog.speed-graph .apply");
    expect(fields(shell)).toEqual(["", "20", "", ""]);
  });

  it("writes Up alone on Apply with a changed Up", async () => {
    const shell = await opened();
    await chosen(shell, "models", "Re 460");
    await pressed(shell, "sl-button.speed-graph");
    await slid(shell, "acceleration", "50");
    await pressed(shell, "look-dialog.speed-graph .apply");
    expect(fields(shell)).toEqual(["140", "50", "", ""]);

    await chosen(shell, "cars", "Re 460 001");
    await pressed(shell, "sl-button.speed-graph");
    await slid(shell, "acceleration", "40");
    await pressed(shell, "look-dialog.speed-graph .apply");
    expect(fields(shell)).toEqual(["", "40", "", ""]);
  });

  it("redraws the graph as a slider moves", async () => {
    const shell = await opened();
    await chosen(shell, "models", "Re 460");
    await pressed(shell, "sl-button.speed-graph");
    const graph = part(shell, "look-dialog.speed-graph tc-speed-graph")!;
    const up = () => graph.shadowRoot!.querySelector(".up")!.textContent;
    const before = up();
    await slid(shell, "acceleration", "60");
    expect(up()).not.toBe(before);
  });

  it("leaves a car's four empty on Apply with its model's values", async () => {
    const shell = await opened();
    await chosen(shell, "cars", "Re 460 001");
    expect(fields(shell)).toEqual(["", "20", "", ""]);
    await pressed(shell, "sl-button.speed-graph");
    await slid(shell, "acceleration", "30");
    await slid(shell, "asked", "100");
    await pressed(shell, "look-dialog.speed-graph .apply");
    expect(fields(shell)).toEqual(["", "", "", ""]);
    expect(part(shell, "look-dialog.speed-graph")).toBeNull();
  });

  it("sets the one field changed on Apply, and no other", async () => {
    const shell = await opened();
    await chosen(shell, "models", "Re 460");
    expect(fields(shell)).toEqual(["140", "", "", ""]);
    await pressed(shell, "sl-button.speed-graph");
    await slid(shell, "deceleration", "60");
    await pressed(shell, "look-dialog.speed-graph .apply");
    expect(fields(shell)).toEqual(["140", "", "60", ""]);
  });

  it("leaves a model's field that holds the default as it was on Apply", async () => {
    store.catalogue["re460"]!.acceleration = 30;
    const shell = await opened();
    await chosen(shell, "models", "Re 460");
    await pressed(shell, "sl-button.speed-graph");
    await slid(shell, "deceleration", "60");
    await pressed(shell, "look-dialog.speed-graph .apply");
    expect(fields(shell)).toEqual(["140", "30", "60", ""]);
  });
  it("sets none on Cancel", async () => {
    const shell = await opened();
    await chosen(shell, "cars", "Re 460 001");
    await pressed(shell, "sl-button.speed-graph");
    await slid(shell, "full-power", "80");
    await pressed(shell, "look-dialog.speed-graph .cancel");
    expect(fields(shell)).toEqual(["", "20", "", ""]);
    expect(part(shell, "look-dialog.speed-graph")).toBeNull();
    expect(store.saved).toEqual([]);
  });
});

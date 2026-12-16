// @vitest-environment happy-dom

/**
 * A person makes cars and trains, end to end through the app (ui/STOCK.md,
 * #393).
 *
 * A DOM test because it crosses the screen, the two store routes and the run
 * view: what is under test is that a fresh box — no `catalogue/`, no roster —
 * reaches a saved roster with one car entry and three model entries, that the
 * run view sees a train made up here without a reload, and that the edits
 * that wait for power off are open with power off while the run has the train
 * placed.
 *
 * The rules underneath are `test/composing.test.ts`'s, driven from plain
 * values; nothing is asserted twice.
 */

import { press } from "@rails49/look/testing";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import "../src/ui/tc-app.js";
import { TRAIN_COLOURS } from "../src/colour.generated.js";
import type { RosterDoc } from "../src/model/store.js";
import type { TcApp } from "../src/ui/tc-app.js";
import type { TcBackup } from "../src/ui/tc-backup.js";
import type { TcStock } from "../src/ui/tc-stock.js";
import { RETRY_MS } from "../src/model/store.js";
import {
  band,
  mounted,
  power,
  running,
  serving,
  settled,
  shows,
  stocking,
  tabbed,
  throttling,
  type Answers,
} from "./support/shell.js";
import {
  Broker,
  brokering,
  DERIVES,
  loads,
  said,
  stored,
  unbrokered,
  written as published,
} from "./support/session.js";
import { trainDoc } from "./support/trains.js";

let store: Answers;

beforeEach(() => {
  brokering();
  // A fresh box: the installation has written no model and the railroad has
  // no roster file, which is what the screen writing the first car draws
  // itself from and not a fault.
  store = serving({
    drawings: ["toy"],
    read: stored,
    review: () => Promise.resolve(DERIVES),
    rosterOf: () => ({}),
    catalogue: {},
  });
});

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  unbrokered();
});

/** The app with the toy railroad loaded, showing the stock screen. The
 *  broker's retained row is the only thing that loads a railroad
 *  (#371, ADR-0059 decision 2). */
async function opened(): Promise<TcApp> {
  const shell = await mounted("stock");
  await loads(shell, "toy");
  return shell;
}

function screen(shell: TcApp): TcStock {
  return stocking(shell);
}

function parts(shell: TcApp, selector: string): HTMLElement[] {
  return [...screen(shell).renderRoot.querySelectorAll<HTMLElement>(selector)];
}

function part(shell: TcApp, selector: string): HTMLElement {
  return screen(shell).renderRoot.querySelector<HTMLElement>(selector)!;
}

/** What the bar says went wrong, `null` where it is saying nothing wrong. A
 *  failed read, a refused edit and a refused Save are all said there. */
function trouble(shell: TcApp): string | null {
  const line = screen(shell).renderRoot.querySelector(".bar .said.trouble");
  return line === null ? null : line.textContent!.trim();
}

/** Everything the bar says, whatever its tone. */
function bar(shell: TcApp): string {
  return part(shell, ".bar .said").textContent!.trim();
}

/** A page from something in front of the store on the paths `which` picks
 *  out, as a stale route table puts one in front of a store that is up. */
function between(which: (path: string) => boolean): void {
  store.intercepted = (path) =>
    which(path) ? { status: 404, statusText: "" } : null;
}

/** A Shoelace control by the name a screen reader reads for it: its label
 *  slot, or a switch's text. */
function labelled(within: Element, name: string): HTMLElement {
  const controls = within.querySelectorAll<HTMLElement>(
    "sl-input, sl-textarea, sl-select, sl-switch, sl-radio-group, sl-range",
  );
  return [...controls].find((one) => {
    const label =
      one.localName === "sl-switch" ? one : one.querySelector(':scope > [slot="label"]');
    return label?.textContent!.trim() === name;
  })!;
}

/** Type into a control and leave it, which is when an edit is taken. */
async function typed(
  shell: TcApp,
  field: HTMLElement,
  value: string,
): Promise<void> {
  (field as HTMLInputElement).value = value;
  field.dispatchEvent(new Event("sl-change"));
  await settled(shell);
}

/** Type into a control and leave the edit standing: no `change`, so nothing
 *  is committed and the field is still a person's to finish (#444). */
function typing(field: HTMLElement, value: string): void {
  (field as HTMLInputElement).value = value;
}

async function pressed(shell: TcApp, selector: string, at = 0): Promise<void> {
  parts(shell, selector)[at]!.click();
  await settled(shell);
}

/** One of the three lists shown, by its tab. */
async function tab(
  shell: TcApp,
  which: "trains" | "cars" | "models",
): Promise<void> {
  await tabbed(shell, part(shell, `sl-tab[panel="${which}"]`));
}

/** The cards the list shown draws, by name. */
function cards(shell: TcApp): string[] {
  return parts(shell, "button.card .name").map((one) =>
    one.textContent!.trim(),
  );
}

/** Make a product in the model editor, which is where one is made: New
 *  model, then its name, kind and length typed over what it starts as. */
async function product(
  shell: TcApp,
  name: string,
  kind: string,
  length: string,
): Promise<void> {
  await tab(shell, "models");
  await pressed(shell, "sl-button.new");
  await typed(shell, part(shell, ".model-editor sl-input.name"), name);
  await typed(shell, labelled(part(shell, ".model-editor"), "Kind"), kind);
  await typed(shell, part(shell, ".model-editor sl-input.length"), length);
}

/** One model chosen in the Models list, by the name its card shows. */
async function chosen(shell: TcApp, name: string): Promise<void> {
  await tab(shell, "models");
  await pressed(shell, "button.card.model", cards(shell).indexOf(name));
}

/** A field of the model editor, for the model chosen. */
function model(shell: TcApp, selector: string): HTMLInputElement {
  return part(shell, `.model-editor ${selector}`) as HTMLInputElement;
}

/** The picker put away, as its close does. */
async function away(shell: TcApp): Promise<void> {
  part(shell, "look-dialog.picker").dispatchEvent(new Event("sl-after-hide"));
  await settled(shell);
}

/** Make a train up: New train, the picker it opens put away, and the name
 *  typed over *New train*. */
async function train(shell: TcApp, name: string): Promise<void> {
  await tab(shell, "trains");
  await pressed(shell, "sl-button.new");
  await away(shell);
  await typed(shell, part(shell, ".train-editor sl-input.name"), name);
}

/** The names on the picker's cards, in the tab it shows. */
function offered(shell: TcApp): string[] {
  return parts(shell, "look-dialog.picker button.card .name").map((one) =>
    one.textContent!.trim(),
  );
}

/** Add on the chosen train's strip, then one card of the picker's Cars or
 *  Models tab, by the name it shows. */
async function add(
  shell: TcApp,
  list: "cars" | "models",
  name: string,
): Promise<void> {
  await tab(shell, "trains");
  await pressed(shell, ".train-editor button.add-tile");
  await tabbed(shell, part(shell, `look-dialog.picker sl-tab[panel="${list}"]`));
  const at = offered(shell).indexOf(name);
  expect(at).toBeGreaterThanOrEqual(0);
  await pressed(shell, "look-dialog.picker button.card", at);
}

/** The chosen train's tiles, by the name each shows. */
async function tiles(shell: TcApp): Promise<string[]> {
  await tab(shell, "trains");
  return parts(shell, ".train-editor .tile .tn").map((one) =>
    one.textContent!.trim(),
  );
}

/** A field of the car chosen, the first in the list unless `at` says
 *  another. */
async function car(
  shell: TcApp,
  field: string,
  at = 0,
): Promise<HTMLInputElement> {
  await tab(shell, "cars");
  if (at > 0) await pressed(shell, "button.card.car", at);
  return part(shell, `.car-editor .${field}`) as HTMLInputElement;
}

/** A locomotive's four in an editor, row by row, by each input's class
 *  (#1632). */
function motionRows(shell: TcApp, editor: string): string[][] {
  return parts(shell, `${editor} .motion > .row`).map((row) =>
    [...row.querySelectorAll("sl-input")].map((one) => one.className),
  );
}

/** What both editors say a deceleration is. */
const DECELERATION_WORDS =
  "Deceleration is the rate a train slows at while its brake is held, and the ceiling of the slowing control drives.";

/** The words under an editor's motion rows. */
function motionWords(shell: TcApp, editor: string): string {
  return parts(shell, `${editor} .motion > .hint`)
    .map((one) => one.textContent!.replace(/\s+/g, " ").trim())
    .join();
}

/** The roster the screen last wrote, as the store was given it. */
function written(): RosterDoc | undefined {
  const put = store.saved
    .filter((one) => one.path.startsWith("/rosters/"))
    .at(-1);
  return put?.body as RosterDoc | undefined;
}

/** Build the ore train of the acceptance: a locomotive with a decoder, put
 *  in as a car made for it and given its address when asked, and three
 *  hoppers with nothing of their own. */
async function ore(shell: TcApp): Promise<void> {
  await product(shell, "arnold-ce68", "locomotive", "122");
  await pressed(shell, ".model-editor sl-switch.decoder");
  await product(shell, "hopper", "freight", "100");
  await train(shell, "ore");
  await add(shell, "models", "arnold-ce68");
  await answered(shell, "3");
  await add(shell, "models", "hopper");
  await add(shell, "models", "hopper");
  await add(shell, "models", "hopper");
}

/** The address a new car of a decoder model is asked for, typed and set. */
async function answered(shell: TcApp, addr: string): Promise<void> {
  typing(labelled(part(shell, "look-dialog.address"), "DCC address"), addr);
  await pressed(shell, "look-dialog.address .set");
}

/** The view left for the run view and come back to, which is what saves the
 *  roster and the models changed: the bar has no Save (#1233). */
async function saved(shell: TcApp): Promise<void> {
  await shows(shell, "run");
  await shows(shell, "stock");
}

/**
 * Nothing is loaded until the broker names a railroad (ADR-0060), and this
 * screen is one of the app's views of the one that is: with none there is no
 * roster and no catalogue, so the presses that write have nothing to write
 * into (#565).
 */
describe("with no railroad loaded", () => {
  /** The app mounted on this view with nothing loaded: `mounted` alone, the
   *  retained row the other suites replay being what loads a railroad. */
  async function empty(): Promise<TcApp> {
    return await mounted("stock");
  }

  it("leaves New model dead, and says what to do first", async () => {
    const shell = await empty();
    await tab(shell, "models");
    const button = part(shell, "sl-button.new") as HTMLButtonElement;

    expect(button.textContent!.trim()).toBe("New model");
    expect(button.disabled).toBe(true);
    expect(trouble(shell)).toBe("load a railroad first");

    await pressed(shell, "sl-button.new");

    expect(cards(shell)).toEqual([]);
    expect(store.saved).toEqual([]);
  });

  it("leaves New train dead, and asks for no name it would drop", async () => {
    const shell = await empty();
    const button = part(shell, "sl-button.new") as HTMLButtonElement;
    const asked = vi.fn(() => "ore");
    vi.stubGlobal("prompt", asked);

    expect(button.disabled).toBe(true);

    await pressed(shell, "sl-button.new");

    expect(asked).not.toHaveBeenCalled();
    expect(cards(shell)).toEqual([]);
  });

  it("says which read failed where a railroad is loaded and its read failed", async () => {
    between((path) => path === "/catalogue");
    const shell = await opened();

    expect((part(shell, "sl-button.new") as HTMLButtonElement).disabled).toBe(true);
    expect(trouble(shell)).toBe("GET /catalogue answered 404");
  });
});

describe("the bar", () => {
  it("names the railroad, says everything is saved, and has no Save", async () => {
    const shell = await opened();
    expect(part(shell, ".bar h1").textContent).toBe("Stock");
    expect(part(shell, ".bar .railroad").textContent).toBe("toy");
    expect(bar(shell)).toBe("Everything is saved");
    expect(parts(shell, ".bar button")).toEqual([]);
  });

  /** A save made as the view was left says nothing on return: *Saved* is for
   *  a save that lands while the view is on screen (#1233). */
  it("counts what is unsaved, and says everything is saved on return once leaving wrote it", async () => {
    const shell = await opened();
    await product(shell, "hopper", "freight", "100");
    expect(bar(shell)).toBe("4 unsaved changes");

    await saved(shell);

    expect(bar(shell)).toBe("Everything is saved");
  });
});

describe("a fresh box", () => {
  it("draws nothing to begin with and says what to do first", async () => {
    const shell = await opened();
    await tab(shell, "models");
    expect(cards(shell)).toEqual([]);
    expect(
      parts(shell, "p.hint").map((one) => one.textContent!.trim()),
    ).toContain("no models yet — a train is made of them");
    expect(part(shell, ".editor .empty").textContent!.trim()).toBe(
      "Nothing here yet. Press New model.",
    );
  });

  /** A model is written by Save, ahead of the roster, so the roster never
   *  names a model the store lacks (#978). */
  it("writes a model made here only on Save, before the roster", async () => {
    const shell = await opened();
    await product(shell, "hopper", "freight", "100");
    expect(store.saved).toEqual([]);
    expect(cards(shell)).toEqual(["hopper"]);

    await saved(shell);

    expect(store.saved.map((one) => one.path)).toEqual([
      "/catalogue/hopper",
      "/rosters/toy",
    ]);
    expect(store.saved[0]!.body).toEqual({
      model: "hopper",
      name: "hopper",
      kind: "freight",
      scale: "H0",
      length: 100,
      decoder: false,
    });
  });
});

/** The model editor, as the mockup draws it (#978). */
describe("the model editor", () => {
  /** A catalogue with one model nothing uses, beside the toy railroad's
   *  empty roster. */
  function catalogued(): void {
    store.catalogue = {
      coach: {
        model: "coach",
        name: "EW IV B",
        kind: "passenger",
        length: 280,
      },
    };
  }

  it("makes New model, then New model (2), chosen with its name selected", async () => {
    const shell = await opened();
    await tab(shell, "models");
    await pressed(shell, "sl-button.new");
    await pressed(shell, "sl-button.new");

    expect(cards(shell)).toEqual(["New model", "New model (2)"]);
    expect(
      part(shell, "button.card.model[aria-current='true'] .name").textContent,
    ).toBe("New model (2)");
    expect(model(shell, "sl-input.name").value).toBe("New model (2)");
    expect(
      part(shell, "sl-tab[panel='models'] .count").textContent,
    ).toBe("2");
  });

  it("saves a model named Ae 6/6 under the key ae-6-6", async () => {
    const shell = await opened();
    await product(shell, "Ae 6/6", "locomotive", "230");

    await saved(shell);

    expect(store.saved[0]).toEqual({
      path: "/catalogue/ae-6-6",
      body: {
        model: "ae-6-6",
        name: "Ae 6/6",
        kind: "locomotive",
        scale: "H0",
        length: 230,
        decoder: false,
      },
    });
    expect(model(shell, "sl-input.name").value).toBe("Ae 6/6");
  });

  it("refuses a name another model has, and puts the field back", async () => {
    const shell = await opened();
    await product(shell, "Ae 6/6", "locomotive", "230");
    await product(shell, "Re 460", "locomotive", "220");

    await typed(shell, model(shell, "sl-input.name"), "Ae 6/6");

    expect(trouble(shell)).toBe("There is already a model 'Ae 6/6'.");
    expect(model(shell, "sl-input.name").value).toBe("Re 460");
  });

  it("refuses an empty name, and puts the field back", async () => {
    const shell = await opened();
    await product(shell, "Ae 6/6", "locomotive", "230");

    await typed(shell, model(shell, "sl-input.name"), "  ");

    expect(trouble(shell)).toBe("A model needs a name.");
    expect(model(shell, "sl-input.name").value).toBe("Ae 6/6");
  });

  it("writes the scale, the notes and the kind", async () => {
    catalogued();
    const shell = await opened();
    await tab(shell, "models");
    await typed(shell, model(shell, "sl-select.scale"), "N");
    await typed(
      shell,
      part(shell, ".model-editor sl-textarea.notes"),
      "Second class, green.",
    );
    await typed(shell, labelled(part(shell, ".model-editor"), "Kind"), "special");

    await saved(shell);

    expect(store.saved[0]!.body).toEqual({
      model: "coach",
      name: "EW IV B",
      kind: "special",
      scale: "N",
      length: 280,
      notes: "Second class, green.",
    });
  });

  it("says beside the length that it is every item's", async () => {
    const shell = await opened();
    await product(shell, "hopper", "freight", "100");

    expect(
      model(shell, "sl-input.length").parentElement!.querySelector(".hint")!
        .textContent,
    ).toBe("On every item of this product.");
  });

  it("refuses a length that is not one, and puts the field back", async () => {
    const shell = await opened();
    await product(shell, "hopper", "freight", "100");

    await typed(shell, model(shell, "sl-input.length"), "a hundred");

    expect(trouble(shell)).toMatch("positive whole number");
    expect(model(shell, "sl-input.length").value).toBe("100");
  });

  /** A locomotive's momentum and maximum speed, each empty where the model
   *  gives none and reads as the default (#1567). */
  describe("its acceleration, deceleration and maximum speed", () => {
    const FIELDS = ["acceleration", "deceleration", "max-speed", "full-power"] as const;

    function engines(): void {
      store.catalogue = {
        re460: { model: "re460", name: "Re 460", kind: "locomotive", length: 189 },
        coach: { model: "coach", name: "EW IV B", kind: "passenger", length: 280 },
      };
    }

    /** Each of the three the model editor shows: its value and placeholder. */
    function shown(shell: TcApp): [string, string, string][] {
      return FIELDS.flatMap((field) => {
        const one = screen(shell).renderRoot.querySelector<HTMLInputElement>(
          `.model-editor sl-input.${field}`,
        );
        return one === null
          ? []
          : [[field, one.value, one.placeholder] as [string, string, string]];
      });
    }

    it("shows a locomotive's three, empty with the defaults as placeholders, and a coach's none", async () => {
      engines();
      const shell = await opened();
      await chosen(shell, "Re 460");
      expect(shown(shell)).toEqual([
        ["acceleration", "", "30"],
        ["deceleration", "", "45"],
        ["max-speed", "", "60"],
        ["full-power", "", "33"],
      ]);
      await chosen(shell, "EW IV B");
      expect(shown(shell)).toEqual([]);
    });

    it("puts maximum speed alone on the first row, and the other three on the second", async () => {
      engines();
      const shell = await opened();
      await chosen(shell, "Re 460");
      expect(motionRows(shell, ".model-editor")).toEqual([
        ["max-speed"],
        ["acceleration", "deceleration", "full-power"],
      ]);
    });

    it("says under the rows what a deceleration is (#1916)", async () => {
      engines();
      const shell = await opened();
      await chosen(shell, "Re 460");
      expect(motionWords(shell, ".model-editor")).toBe(DECELERATION_WORDS);
    });

    it("writes each typed under its key, 500 among them, and takes it off when emptied", async () => {
      engines();
      const shell = await opened();
      await chosen(shell, "Re 460");
      await typed(shell, model(shell, "sl-input.acceleration"), "20");
      await typed(shell, model(shell, "sl-input.deceleration"), "35.5");
      await typed(shell, model(shell, "sl-input.max-speed"), "500");
      await saved(shell);
      expect(store.saved[0]).toMatchObject({
        path: "/catalogue/re460",
        body: { acceleration: 20, deceleration: 35.5, max_speed: 500 },
      });

      store.saved.length = 0;
      await typed(shell, model(shell, "sl-input.acceleration"), "");
      await saved(shell);
      expect(store.saved[0]!.path).toBe("/catalogue/re460");
      expect("acceleration" in (store.saved[0]!.body as object)).toBe(false);
    });

    it.each([
      ["acceleration", "Acceleration"],
      ["deceleration", "Deceleration"],
      ["max-speed", "Maximum speed"],
    ])(
      "refuses a %s of 0, below 0 or over 500, naming it, and saves none",
      async (field, words) => {
        engines();
        const shell = await opened();
        await chosen(shell, "Re 460");
        for (const wrong of ["0", "-5", "501"]) {
          await typed(shell, model(shell, `sl-input.${field}`), wrong);
          expect(trouble(shell)).toBe(
            `${words} must be a number above 0 and at most 500.`,
          );
          expect(model(shell, `sl-input.${field}`).value).toBe("");
        }
        await saved(shell);
        expect(store.saved).toEqual([]);
      },
    );

    /** Its full-power speed, a percentage of its maximum speed (#1579). */
    it("labels full power as a percentage of the maximum speed", async () => {
      engines();
      const shell = await opened();
      await chosen(shell, "Re 460");
      expect(labelled(part(shell, ".model-editor"), "Full power, % of maximum speed")).toBe(
        model(shell, "sl-input.full-power"),
      );
    });

    it("writes full power, 100 among it, and takes it off when emptied", async () => {
      engines();
      const shell = await opened();
      await chosen(shell, "Re 460");
      await typed(shell, model(shell, "sl-input.full-power"), "100");
      await saved(shell);
      expect(store.saved[0]).toMatchObject({
        path: "/catalogue/re460",
        body: { full_power: 100 },
      });

      store.saved.length = 0;
      await typed(shell, model(shell, "sl-input.full-power"), "");
      await saved(shell);
      expect("full_power" in (store.saved[0]!.body as object)).toBe(false);
    });

    it("refuses full power of 0, below 0 or over 100, naming it, and saves none", async () => {
      engines();
      const shell = await opened();
      await chosen(shell, "Re 460");
      for (const wrong of ["0", "-5", "101"]) {
        await typed(shell, model(shell, "sl-input.full-power"), wrong);
        expect(trouble(shell)).toBe("Full power must be a number above 0 and at most 100.");
        expect(model(shell, "sl-input.full-power").value).toBe("");
      }
      await saved(shell);
      expect(store.saved).toEqual([]);
    });
  });

  describe("its decoder and functions", () => {
    async function decoded(shell: TcApp): Promise<void> {
      await product(shell, "Ae 6/6", "locomotive", "230");
      await pressed(shell, ".model-editor sl-switch.decoder");
    }

    function rows(shell: TcApp): HTMLElement[] {
      return parts(shell, ".model-editor li.function");
    }

    it("names the decoder switch and each control of a function row", async () => {
      const shell = await opened();
      await product(shell, "Ae 6/6", "locomotive", "230");
      labelled(part(shell, ".model-editor"), "Has a decoder").click();
      await settled(shell);

      const row = rows(shell)[0]!;
      expect((labelled(row, "Function number") as HTMLInputElement).value).toBe("0");
      expect((labelled(row, "Function name") as HTMLInputElement).value).toBe("Headlights");
      expect((labelled(row, "Toggle, hold or off") as HTMLInputElement).value).toBe(
        "latching",
      );
    });

    it("adds F0 Headlights when the decoder is turned on", async () => {
      const shell = await opened();
      await decoded(shell);

      expect((part(shell, "sl-switch.decoder") as HTMLInputElement).checked).toBe(true);
      expect(rows(shell)).toHaveLength(1);
      expect(
        (rows(shell)[0]!.querySelector("sl-input.number") as HTMLInputElement)
          .value,
      ).toBe("0");
      expect(
        (rows(shell)[0]!.querySelector("sl-input.fn-name") as HTMLInputElement)
          .value,
      ).toBe("Headlights");
      expect(part(shell, "button.card.model .pill").textContent).toBe(
        "decoder",
      );
    });

    it("reaches the document with each function's mode", async () => {
      const shell = await opened();
      await decoded(shell);
      await pressed(shell, ".model-editor sl-button.add-function");
      await typed(
        shell,
        rows(shell)[1]!.querySelector("sl-input.fn-name")!,
        "Horn",
      );
      await typed(shell, labelled(rows(shell)[1]!, "Toggle, hold or off"), "momentary");

      await saved(shell);

      expect(store.saved[0]!.body).toMatchObject({
        decoder: true,
        functions: {
          "0": { name: "Headlights" },
          "1": { name: "Horn", mode: "momentary" },
        },
      });
    });

    it("reaches the document with a function that is off", async () => {
      const shell = await opened();
      await decoded(shell);
      await pressed(shell, ".model-editor sl-button.add-function");
      await typed(
        shell,
        rows(shell)[1]!.querySelector("sl-input.fn-name")!,
        "Shunting",
      );
      await typed(shell, labelled(rows(shell)[1]!, "Toggle, hold or off"), "off");

      await saved(shell);

      expect(store.saved[0]!.body).toMatchObject({
        functions: { "1": { name: "Shunting", mode: "off" } },
      });
      const mode = labelled(rows(shell)[1]!, "Toggle, hold or off") as HTMLInputElement;
      expect(
        [...mode.querySelectorAll("sl-radio-button")].map((one) => one.textContent!.trim()),
      ).toEqual(["Toggle", "Hold", "Off"]);
      expect(mode.value).toBe("off");
    });

    it("drops the functions when the decoder is turned off", async () => {
      const shell = await opened();
      await decoded(shell);
      await pressed(shell, ".model-editor sl-switch.decoder");

      expect(rows(shell)).toHaveLength(0);
      await saved(shell);
      expect(store.saved[0]!.body).toMatchObject({ decoder: false });
      expect(store.saved[0]!.body).not.toHaveProperty("functions");
    });

    it("refuses Save while a number is listed twice, and says so", async () => {
      const shell = await opened();
      await decoded(shell);
      await pressed(shell, ".model-editor sl-button.add-function");
      await typed(
        shell,
        rows(shell)[1]!.querySelector("sl-input.fn-name")!,
        "Horn",
      );
      await typed(shell, rows(shell)[1]!.querySelector("sl-input.number")!, "0");

      const twice = "F0 is listed twice. One number names one function.";
      expect(part(shell, ".model-editor p.twice").textContent).toBe(twice);
      await saved(shell);

      expect(store.saved).toEqual([]);
      expect(trouble(shell)).toBe(twice);
    });
  });

  describe("its Delete", () => {
    it("is dead while anything on the railroad uses the model, and says what", async () => {
      const shell = await opened();
      await ore(shell);
      await chosen(shell, "hopper");

      expect(
        (part(shell, ".model-editor sl-button.delete") as HTMLButtonElement)
          .disabled,
      ).toBe(true);
      expect(
        parts(shell, ".model-editor ul.uses li").map((one) => one.textContent),
      ).toEqual(["train 'ore'"]);
    });

    it("asks first, then sends DELETE and takes the model off the list", async () => {
      catalogued();
      const shell = await opened();
      await tab(shell, "models");
      await pressed(shell, ".model-editor sl-button.delete");

      const asked = part(shell, "look-dialog.delete");
      expect(asked.getAttribute("label")).toBe("Delete EW IV B?");
      expect(asked.querySelector("p")!.textContent).toBe(
        "Its photo goes with it. A backup can bring it back.",
      );
      expect(store.deleted).toEqual([]);

      await pressed(shell, "look-dialog.delete .confirm");

      expect(store.deleted).toEqual(["/catalogue/coach"]);
      expect(cards(shell)).toEqual([]);
      expect(
        screen(shell).renderRoot.querySelector("look-dialog.delete"),
      ).toBeNull();
    });

    it("says the store's refusal under the button, and keeps the model", async () => {
      catalogued();
      const words = "model 'EW IV B' is used by railroad 'otira': car 'ew-1'";
      store.refuses = (path) =>
        path === "/catalogue/coach" ? { status: 400, error: words } : null;
      const shell = await opened();
      await tab(shell, "models");
      await pressed(shell, ".model-editor sl-button.delete");

      await pressed(shell, "look-dialog.delete .confirm");

      expect(part(shell, ".model-editor .delete-trouble").textContent).toBe(
        words,
      );
      expect(cards(shell)).toEqual(["EW IV B"]);
    });

    it("drops a model made here without asking the store", async () => {
      const shell = await opened();
      await product(shell, "Ae 6/6", "locomotive", "230");
      await pressed(shell, ".model-editor sl-button.delete");
      await pressed(shell, "look-dialog.delete .confirm");

      expect(store.deleted).toEqual([]);
      expect(cards(shell)).toEqual([]);
    });
  });

  it("makes a car of the model with New car, and shows it in the Cars list", async () => {
    catalogued();
    const shell = await opened();
    await tab(shell, "models");

    await pressed(shell, ".ed-head sl-button.new-car");

    expect(part(shell, "sl-tab[active]").getAttribute("panel")).toBe(
      "cars",
    );
    expect(cards(shell)).toEqual(["EW IV B"]);
    await saved(shell);
    expect(written()!.cars).toEqual({ "EW IV B": { model: "coach" } });
  });
});

/** The car editor (#979): what a car is beyond its model, each edit held for
 *  the one Save. */
describe("the car editor", () => {
  /** A catalogue with a locomotive that has a decoder and a coach that has
   *  none, and a roster with a Re 460 on address 460 in a train. */
  function owned(): void {
    store.catalogue = {
      re460: {
        model: "re460",
        name: "Re 460",
        kind: "locomotive",
        length: 189,
        decoder: true,
        notes: "Roco 73283.",
        functions: {
          "0": { name: "Headlights" },
          "2": { name: "Horn", mode: "momentary" },
        },
      },
      coach: {
        model: "coach",
        name: "EW IV B",
        kind: "passenger",
        length: 300,
      },
    };
    store.documentOf = () => ({
      roster: "toy",
      cars: { "Re 460 001": { model: "re460", addr: "460" } },
      trains: { IC: { colour: "orange", cars: [{ car: "Re 460 001" }, { model: "coach" }] } },
    });
  }

  /** The address question a new car of a decoder model asks. */
  function question(shell: TcApp): HTMLElement | null {
    return screen(shell).renderRoot.querySelector<HTMLElement>(
      "look-dialog.address",
    );
  }

  it("asks a second car of a decoder model for its address, refusing the first car's", async () => {
    owned();
    const shell = await opened();
    await chosen(shell, "Re 460");
    await pressed(shell, ".ed-head sl-button.new-car");

    expect(question(shell)!.getAttribute("label")).toBe("Address for Re 460");
    typing(part(shell, "look-dialog.address sl-input"), "460");
    await pressed(shell, "look-dialog.address .set");
    expect(part(shell, "look-dialog.address .trouble").textContent).toBe(
      "Car Re 460 001 already has address 460.",
    );

    typing(part(shell, "look-dialog.address sl-input"), "461");
    await pressed(shell, "look-dialog.address .set");
    expect(question(shell)).toBeNull();
    await saved(shell);
    expect(written()!.cars!["Re 460"]).toEqual({ model: "re460", addr: "461" });
  });

  it("asks a car of a model with no decoder nothing, and shows no address field", async () => {
    owned();
    const shell = await opened();
    await chosen(shell, "EW IV B");
    await pressed(shell, ".ed-head sl-button.new-car");

    expect(question(shell)).toBeNull();
    expect(
      screen(shell).renderRoot.querySelector(".car-editor sl-input.addr"),
    ).toBeNull();
    expect(part(shell, ".car-editor .field p.hint").textContent).toBe(
      "EW IV B has no decoder.",
    );

    await pressed(shell, ".car-editor sl-button.fitted");
    await typed(shell, await car(shell, "addr"), "7");
    await saved(shell);
    expect(written()!.cars!["EW IV B"]).toEqual({ model: "coach", addr: "7" });
  });

  it("refuses an address that is none, and puts the field back", async () => {
    owned();
    const shell = await opened();

    await typed(shell, await car(shell, "addr"), "abc");

    expect(trouble(shell)).toBe(
      "'abc' is not a DCC address. Use a number from 1 to 10239.",
    );
    expect((await car(shell, "addr")).value).toBe("460");
  });

  /** A car named by its model shows the name once, and its address reads
   *  `#460`; the photo says nothing over it (#1030). */
  it("shows a card's model name only where the car has a name of its own", async () => {
    owned();
    const shell = await opened();
    await chosen(shell, "Re 460");
    await pressed(shell, ".ed-head sl-button.new-car");
    await answered(shell, "461");
    await tab(shell, "cars");

    expect(
      parts(shell, "button.card.car .facts span").map((one) => one.textContent),
    ).toEqual(["#461", "Re 460", "#460"]);
    expect(part(shell, ".car-editor .chip")).toBeNull();
  });

  it("refuses a name another car has, and puts the field back", async () => {
    owned();
    const shell = await opened();
    await chosen(shell, "Re 460");
    await pressed(shell, ".ed-head sl-button.new-car");
    await pressed(shell, "look-dialog.address .later");

    await typed(shell, await car(shell, "name"), "Re 460 001");

    expect(trouble(shell)).toBe("There is already a car 'Re 460 001'.");
    expect((await car(shell, "name")).value).toBe("Re 460");
  });

  it("sets a camera's stream URL, refuses a bare host, and empties it", async () => {
    owned();
    const shell = await opened();
    await typed(shell, await car(shell, "camera"), "http://cam-1/media/?action=stream");
    await typed(shell, await car(shell, "camera"), "cam-1.local");
    expect(trouble(shell)).toBe(
      "'cam-1.local' is not the URL of a camera's stream — it must start http://",
    );
    expect((await car(shell, "camera")).value).toBe("http://cam-1/media/?action=stream");
    await saved(shell);
    expect(written()!.cars!["Re 460 001"]!.camera).toBe("http://cam-1/media/?action=stream");

    await typed(shell, await car(shell, "camera"), "");
    await saved(shell);
    expect(written()!.cars!["Re 460 001"]).toEqual({
      model: "re460",
      addr: "460",
    });
  });

  it("writes a length override to the car, and removes it when emptied", async () => {
    owned();
    const shell = await opened();
    expect((await car(shell, "length")).placeholder).toBe("189");

    await typed(shell, await car(shell, "length"), "190");
    await saved(shell);
    expect(written()!.cars!["Re 460 001"]!.length).toBe(190);

    await typed(shell, await car(shell, "length"), "");
    await saved(shell);
    expect("length" in written()!.cars!["Re 460 001"]!).toBe(false);
  });

  it("shows a locomotive's three with its model's or the defaults as placeholders", async () => {
    owned();
    store.catalogue["re460"]!.max_speed = 140;
    const shell = await opened();
    const placeholders: string[] = [];
    for (const field of ["acceleration", "deceleration", "max-speed", "full-power"])
      placeholders.push((await car(shell, field)).placeholder);
    expect(placeholders).toEqual(["30", "45", "140", "33"]);
  });

  it("puts a locomotive's maximum speed alone on the first row, and the other three on the second", async () => {
    owned();
    const shell = await opened();
    await tab(shell, "cars");
    expect(motionRows(shell, ".car-editor")).toEqual([
      ["max-speed"],
      ["acceleration", "deceleration", "full-power"],
    ]);
  });

  it("says under the rows what a deceleration is (#1916)", async () => {
    owned();
    const shell = await opened();
    await tab(shell, "cars");
    expect(motionWords(shell, ".car-editor")).toBe(DECELERATION_WORDS);
  });

  it("shows the model's full power as a car's placeholder, and writes the car's own", async () => {
    owned();
    store.catalogue["re460"]!.full_power = 50;
    const shell = await opened();
    expect((await car(shell, "full-power")).placeholder).toBe("50");

    await typed(shell, await car(shell, "full-power"), "25");
    await saved(shell);
    expect(written()!.cars!["Re 460 001"]!.full_power).toBe(25);
    expect(store.catalogue["re460"]!.full_power).toBe(50);

    await typed(shell, await car(shell, "full-power"), "101");
    expect(trouble(shell)).toBe("Full power must be a number above 0 and at most 100.");
    expect((await car(shell, "full-power")).value).toBe("25");
  });

  it("writes a locomotive's own maximum speed, refuses 501, and removes it when emptied", async () => {
    owned();
    const shell = await opened();
    await typed(shell, await car(shell, "max-speed"), "120");
    await saved(shell);
    expect(written()!.cars!["Re 460 001"]!.max_speed).toBe(120);

    await typed(shell, await car(shell, "max-speed"), "501");
    expect(trouble(shell)).toBe(
      "Maximum speed must be a number above 0 and at most 500.",
    );
    expect((await car(shell, "max-speed")).value).toBe("120");

    await typed(shell, await car(shell, "max-speed"), "");
    await saved(shell);
    expect("max_speed" in written()!.cars!["Re 460 001"]!).toBe(false);
  });

  it("shows a car of a coach none of the three", async () => {
    owned();
    store.documentOf = () => ({
      roster: "toy",
      cars: { "EW 1": { model: "coach" } },
      trains: {},
    });
    const shell = await opened();
    await tab(shell, "cars");
    expect((await car(shell, "name")).value).toBe("EW 1");
    expect(part(shell, ".car-editor sl-input.acceleration")).toBeNull();
  });

  it("shows the model's functions, writes the car's own and removes them", async () => {
    owned();
    const shell = await opened();
    await tab(shell, "cars");
    expect(
      parts(shell, ".car-editor .fchip").map((chip) => chip.textContent),
    ).toEqual(["F0Headlights", "F2Hornhold"]);

    await pressed(shell, ".car-editor sl-button.own-functions");
    await pressed(shell, ".car-editor sl-button.add-function");
    await typed(shell, parts(shell, ".car-editor sl-input.fn-name")[2]!, "Smoke");
    await saved(shell);
    expect(written()!.cars!["Re 460 001"]!.functions).toEqual({
      "0": { name: "Headlights" },
      "1": { name: "Smoke" },
      "2": { name: "Horn", mode: "momentary" },
    });
    expect(
      store.saved.filter((one) => one.path.startsWith("/catalogue/")),
    ).toEqual([]);

    await pressed(shell, ".car-editor sl-button.model-functions");
    await saved(shell);
    expect("functions" in written()!.cars!["Re 460 001"]!).toBe(false);
  });

  it("shows a function of the model that is off as off", async () => {
    owned();
    store.catalogue.re460!.functions!["4"] = { name: "Shunting", mode: "off" };
    const shell = await opened();
    await tab(shell, "cars");
    expect(
      parts(shell, ".car-editor .fchip").map((chip) => chip.textContent),
    ).toEqual(["F0Headlights", "F2Hornhold", "F4Shuntingoff"]);
    expect(part(shell, ".car-editor .fchip.off em").textContent).toBe("off");
  });

  it("writes the car's own notes beside the model's", async () => {
    owned();
    const shell = await opened();
    await tab(shell, "cars");
    expect(part(shell, ".car-editor .model-notes").textContent).toBe(
      "Roco 73283.",
    );

    await typed(shell, part(shell, ".car-editor sl-textarea.notes"), "Weathered.");
    await saved(shell);

    expect(written()!.cars!["Re 460 001"]!.notes).toBe("Weathered.");
  });

  it("leaves Remove disabled while a train holds the car, the reason beside it naming the train", async () => {
    owned();
    const shell = await opened();
    await tab(shell, "cars");
    const remove = part(
      shell,
      ".ed-head sl-button.remove-car",
    ) as HTMLButtonElement;

    expect(remove.disabled).toBe(true);
    expect(part(shell, ".ed-head .why").textContent).toBe(
      "In train IC. Take it out of the train first.",
    );
    expect(
      parts(shell, ".car-editor .in-trains sl-button").map((one) =>
        one.textContent!.trim(),
      ),
    ).toEqual(["IC"]);
  });

  it("removes a car no train holds", async () => {
    owned();
    const shell = await opened();
    await chosen(shell, "EW IV B");
    await pressed(shell, ".ed-head sl-button.new-car");

    await pressed(shell, ".ed-head sl-button.remove-car");

    expect(cards(shell)).toEqual(["Re 460 001"]);
  });

  it("opens its model in the Models list, and its train in the Trains list", async () => {
    owned();
    const shell = await opened();
    await tab(shell, "cars");
    await pressed(shell, ".car-editor sl-button.open-model");
    expect(model(shell, "sl-input.name").value).toBe("Re 460");

    await tab(shell, "cars");
    await pressed(shell, ".car-editor .in-trains sl-button");
    expect(part(shell, "sl-tab[active]").getAttribute("panel")).toBe(
      "trains",
    );
    expect(
      (part(shell, ".train-editor sl-input.name") as HTMLInputElement).value,
    ).toBe("IC");
  });
});

/** Car and train names take any character, as model names do: no topic level
 *  or path carries one unencoded (#978). */
/** Every field and choice of the three editors, found by the name a screen
 *  reader reads for it (#1869). */
describe("the editors' names for a screen reader", () => {
  it("names each field of the model, car and train editors", async () => {
    const shell = await opened();
    await ore(shell);
    const names = (editor: string, wanted: string[]) =>
      wanted.filter((name) => labelled(part(shell, editor), name) === undefined);

    await chosen(shell, "arnold-ce68");
    expect(
      names(".model-editor", [
        "Name",
        "Kind",
        "Scale",
        "Length over buffers, mm",
        "Notes",
        "Has a decoder",
      ]),
    ).toEqual([]);
    await tab(shell, "cars");
    expect(
      names(".car-editor", [
        "Name",
        "DCC address",
        "Camera address",
        "Length over buffers, mm",
        "Notes",
      ]),
    ).toEqual([]);
    await tab(shell, "trains");
    expect(names(".train-editor", ["Name", "Priority", "Colour"])).toEqual([]);
  });
});

describe("a name of any characters", () => {
  it("saves a car named Re 4/4 II and a train named S 1/S 2", async () => {
    const shell = await opened();
    await ore(shell);
    await typed(shell, await car(shell, "name"), "Re 4/4 II");
    await tab(shell, "trains");
    await typed(shell, part(shell, ".train-editor sl-input.name"), "S 1/S 2");

    await saved(shell);

    expect(Object.keys(written()!.cars!)).toEqual(["Re 4/4 II"]);
    expect(Object.keys(written()!.trains)).toEqual(["S 1/S 2"]);
    expect(written()!.trains["S 1/S 2"]!.cars![0]).toEqual({
      car: "Re 4/4 II",
    });
  });
});

describe("the list", () => {
  it("says how a car is made where there is none", async () => {
    const shell = await opened();
    await tab(shell, "cars");
    expect(part(shell, ".cards").textContent!.trim()).toBe(
      "no cars yet — press New car on a model to make one",
    );
  });

  it("counts each list on its tab, and draws a card's facts", async () => {
    const shell = await opened();
    await ore(shell);

    expect(
      parts(shell, "sl-tab .count").map((one) => one.textContent),
    ).toEqual(["1", "1", "2"]);
    await tab(shell, "trains");
    expect(
      part(shell, "button.card.train .facts").textContent!.replace(/\s+/g, " "),
    ).toMatch("4 cars422 mmfreight");
    await tab(shell, "cars");
    expect(
      parts(shell, "button.card.car .facts span").map((one) => one.textContent),
    ).toEqual(["#3"]);
  });

  /** A rule for another button must not reach a card: `button.model` did,
   *  and the card lost its grid and its photo spilled over the next (#1003). */
  it("lays out every card as a grid", async () => {
    const shell = await opened();
    await ore(shell);
    for (const which of ["trains", "cars", "models"] as const) {
      await tab(shell, which);
      for (const card of parts(shell, "button.card")) {
        expect(getComputedStyle(card).display).toBe("grid");
      }
    }
  });

  /** The Name field is the one place an item's name appears (#1004). */
  it("heads each editor with its kind and not its name", async () => {
    const shell = await opened();
    await ore(shell);
    const heads: string[] = [];
    for (const which of ["trains", "cars", "models"] as const) {
      await tab(shell, which);
      heads.push(part(shell, ".ed-head .title").textContent!.trim());
    }
    expect(heads).toEqual(["Train", "Car", "Model"]);
  });

  /** One column where the view is narrower than 760 px: a card pressed
   *  stands the editor in place of the list, and its back button puts the
   *  list back. */
  it("stands the editor in place of the list where a card is pressed, until Back", async () => {
    const shell = await opened();
    await ore(shell);
    await tab(shell, "trains");
    expect(part(shell, ".cols").classList.contains("editing")).toBe(true);
    await pressed(shell, "sl-icon-button.back");
    expect(part(shell, ".cols").classList.contains("editing")).toBe(false);
    await pressed(shell, "button.card.train");
    expect(part(shell, ".cols").classList.contains("editing")).toBe(true);
  });
});

describe("making up a train", () => {
  /** The acceptance: one car entry and three model entries, the address
   *  written once (ADR-0061). */
  it("saves a document with one car entry and three model entries", async () => {
    const shell = await opened();
    await ore(shell);
    await saved(shell);

    expect(written()).toEqual({
      roster: "toy",
      cars: { "arnold-ce68": { model: "arnold-ce68", addr: "3" } },
      trains: {
        ore: {
          colour: "orange",
          cars: [
            { car: "arnold-ce68" },
            { model: "hopper" },
            { model: "hopper" },
            { model: "hopper" },
          ],
        },
      },
    });
  });

  it("shows the train's length as the sum of all four", async () => {
    const shell = await opened();
    await ore(shell);
    expect(part(shell, ".derived").textContent).toMatch("422 mm");
    expect(part(shell, ".derived").textContent).toMatch("freight");
  });

  it("makes New train, then New train (2), chosen with the picker open on it", async () => {
    const shell = await opened();
    await tab(shell, "trains");
    await pressed(shell, "sl-button.new");

    expect(part(shell, "look-dialog.picker").getAttribute("label")).toBe(
      "Add to New train",
    );
    await away(shell);
    await pressed(shell, "sl-button.new");

    expect(cards(shell)).toEqual(["New train", "New train (2)"]);
    expect(part(shell, "look-dialog.picker").getAttribute("label")).toBe(
      "Add to New train (2)",
    );
    expect(
      (part(shell, ".train-editor sl-input.name") as HTMLInputElement).value,
    ).toBe("New train (2)");
  });

  /** New train's name gives way to its first locomotive's, and the train
   *  stays chosen under it (#1005). */
  it("names New train after the first locomotive put in it, and keeps it chosen", async () => {
    const shell = await opened();
    await product(shell, "arnold-ce68", "locomotive", "122");
    await pressed(shell, ".model-editor sl-switch.decoder");
    await train(shell, "a");
    await pressed(shell, "sl-button.new");
    await add(shell, "models", "arnold-ce68");
    await answered(shell, "3");

    expect(cards(shell)).toEqual(["arnold-ce68", "a"]);
    expect(
      (part(shell, ".train-editor sl-input.name") as HTMLInputElement).value,
    ).toBe("arnold-ce68");
  });

  it("refuses a name another train has, and puts the field back", async () => {
    const shell = await opened();
    await train(shell, "ore");
    await train(shell, "shunt");

    await typed(shell, part(shell, ".train-editor sl-input.name"), "ore");

    expect(trouble(shell)).toBe("There is already a train 'ore'.");
    expect(
      (part(shell, ".train-editor sl-input.name") as HTMLInputElement).value,
    ).toBe("shunt");
  });

  it("writes a priority, and takes it off when emptied", async () => {
    const shell = await opened();
    await ore(shell);
    await typed(shell, part(shell, ".train-editor sl-input.priority"), "2");
    await saved(shell);
    expect(written()!.trains.ore!.priority).toBe(2);
    expect(part(shell, "button.card.train .pill").textContent).toBe("P2");

    await typed(shell, part(shell, ".train-editor sl-input.priority"), "");
    await saved(shell);
    expect(written()!.trains.ore!.priority).toBeUndefined();
  });

  /** The colour reaches the stylesheet as `--train` on the element (#1411). */
  it("shows the train's colour on its card, and writes one chosen from the list", async () => {
    const shell = await opened();
    await ore(shell);
    const dot = () => part(shell, "button.card.train .dot");
    expect(dot().style.getPropertyValue("--train")).toBe("var(--train-orange)");

    const options = parts(shell, ".train-editor sl-select.colour sl-option");
    expect(options.map((one) => one.getAttribute("value"))).toEqual([
      ...TRAIN_COLOURS,
    ]);
    expect(options.map((one) => one.textContent!.trim())).toEqual([
      ...TRAIN_COLOURS,
    ]);
    expect(
      options.map((one) =>
        one.querySelector<HTMLElement>(".dot")!.style.getPropertyValue("--train"),
      ),
    ).toEqual(TRAIN_COLOURS.map((one) => `var(--train-${one})`));

    const select = part(shell, ".train-editor sl-select.colour");
    (select as HTMLSelectElement).value = "teal";
    select.dispatchEvent(new Event("sl-change"));
    await settled(shell);
    await saved(shell);
    expect(written()!.trains.ore!.colour).toBe("teal");
    expect(dot().style.getPropertyValue("--train")).toBe("var(--train-teal)");
  });

  /** A tile says the car's address and its length; a model entry has no
   *  address to show (#1095). */
  it("draws one tile per entry, head first, with what each is", async () => {
    const shell = await opened();
    await ore(shell);

    expect(await tiles(shell)).toEqual([
      "arnold-ce68",
      "hopper",
      "hopper",
      "hopper",
    ]);
    expect(
      parts(shell, ".tile .tm").map((one) => one.textContent!.trim()),
    ).toEqual([
      "#3 · 122 mm",
      "100 mm",
      "100 mm",
      "100 mm",
    ]);
    expect(part(shell, ".train-editor .chip")).toBeNull();
  });

  /** A decoder's address belongs to one item, so a model with a decoder goes
   *  in as a car, made for it where the railroad has none (#980). */
  it("makes a car of a decoder model added to a train, and asks its address at once", async () => {
    const shell = await opened();
    await product(shell, "Re 460", "locomotive", "189");
    await pressed(shell, ".model-editor sl-switch.decoder");
    await train(shell, "IC");

    await add(shell, "models", "Re 460");

    expect(part(shell, "look-dialog.address").getAttribute("label")).toBe(
      "Address for Re 460",
    );
    await answered(shell, "460");
    await saved(shell);
    expect(written()!.cars).toEqual({
      "Re 460": { model: "re-460", addr: "460" },
    });
    expect(written()!.trains.IC!.cars).toEqual([{ car: "Re 460" }]);
  });

  /** A car stands in at most one train (#1067): the railroad's only
   *  Krokodil is the ore train's, and a second car of it would be a
   *  locomotive nobody owns. */
  it("puts in nothing where the model's only car is in another train, and says which", async () => {
    const shell = await opened();
    await ore(shell);
    await train(shell, "light");

    await add(shell, "models", "arnold-ce68");

    expect(
      screen(shell).renderRoot.querySelector("look-dialog.address"),
    ).toBeNull();
    expect(
      screen(shell).renderRoot.querySelector("look-dialog.picker"),
    ).toBeNull();
    expect(trouble(shell)).toBe(
      "arnold-ce68 is in ore. Take it out of that train first.",
    );
    expect(await tiles(shell)).toEqual([]);
    await tab(shell, "cars");
    expect(parts(shell, "button.card.car")).toHaveLength(1);
  });

  it("greys a car another train holds, among the Cars and in Which", async () => {
    const shell = await opened();
    await ore(shell);
    await chosen(shell, "arnold-ce68");
    await pressed(shell, ".ed-head sl-button.new-car");
    await answered(shell, "4");
    await chosen(shell, "arnold-ce68");
    await pressed(shell, ".ed-head sl-button.new-car");
    await answered(shell, "5");
    await train(shell, "light");

    await pressed(shell, ".train-editor button.add-tile");
    await tabbed(shell, part(shell, 'look-dialog.picker sl-tab[panel="cars"]'));
    const among = parts(
      shell,
      "look-dialog.picker button.card.car",
    ) as HTMLButtonElement[];
    const theirs = among[offered(shell).indexOf("arnold-ce68")]!;
    expect(theirs.disabled).toBe(true);
    expect(theirs.querySelector(".facts")!.textContent!.trim()).toBe("in ore");
    await away(shell);

    await add(shell, "models", "arnold-ce68");
    expect(part(shell, "look-dialog.picker").getAttribute("label")).toBe(
      "Which arnold-ce68?",
    );
    const choices = parts(
      shell,
      "look-dialog.picker button.card",
    ) as HTMLButtonElement[];
    expect(choices.map((one) => one.disabled)).toEqual([true, false, false]);
    expect(choices[0]!.querySelector(".facts")!.textContent!.trim()).toBe(
      "in ore",
    );
  });

  /** Two cars of the model, one already in the train, leave one to put in:
   *  it goes in without a question (#980). */
  it("adds the one car the train does not already hold, and says so", async () => {
    const shell = await opened();
    await ore(shell);
    await chosen(shell, "arnold-ce68");
    await pressed(shell, ".ed-head sl-button.new-car");
    await answered(shell, "4");
    await tab(shell, "trains");

    await add(shell, "models", "arnold-ce68");

    expect(
      screen(shell).renderRoot.querySelector("look-dialog.picker"),
    ).toBeNull();
    expect(part(shell, ".toast").textContent).toBe(
      "Added arnold-ce68 (2), your only arnold-ce68.",
    );
    expect((await tiles(shell))[4]).toBe("arnold-ce68 (2)");
  });

  /** A model entry of a decoder model has no address to be driven by: its
   *  tile gives it one by making it a car in its place (#993). */
  it("gives a decoder model's entry an address from its tile, as a car in its place", async () => {
    store.catalogue = {
      "re-460": {
        model: "re-460",
        name: "Re 460",
        kind: "locomotive",
        length: 189,
        decoder: true,
      },
      hopper: { model: "hopper", kind: "freight", length: 100 },
    };
    store.documentOf = (railroad) => ({
      roster: railroad,
      trains: { IC: { colour: "orange", cars: [{ model: "hopper" }, { model: "re-460" }] } },
    });
    const shell = await opened();
    await pressed(shell, "button.card.train");

    const tiles = parts(shell, ".train-editor .tile");
    expect(
      tiles.map((one) => one.querySelector("sl-button.address") !== null),
    ).toEqual([false, true]);
    expect(tiles[1]!.querySelector("sl-button.address")!.textContent!.trim()).toBe(
      "Give it an address",
    );
    await pressed(shell, ".tile sl-button.address");

    expect(part(shell, "look-dialog.address").getAttribute("label")).toBe(
      "Address for Re 460",
    );
    await answered(shell, "7");
    await saved(shell);
    expect(written()!.cars).toEqual({
      "Re 460": { model: "re-460", addr: "7" },
    });
    expect(written()!.trains.IC!.cars).toEqual([
      { model: "hopper" },
      { car: "Re 460" },
    ]);
  });

  it("asks which car where two are free, greying the one in the train", async () => {
    const shell = await opened();
    await ore(shell);
    await chosen(shell, "arnold-ce68");
    await pressed(shell, ".ed-head sl-button.new-car");
    await answered(shell, "4");
    await chosen(shell, "arnold-ce68");
    await pressed(shell, ".ed-head sl-button.new-car");
    await answered(shell, "5");
    await tab(shell, "trains");

    await add(shell, "models", "arnold-ce68");

    expect(part(shell, "look-dialog.picker").getAttribute("label")).toBe(
      "Which arnold-ce68?",
    );
    expect(offered(shell)).toEqual([
      "arnold-ce68",
      "arnold-ce68 (2)",
      "arnold-ce68 (3)",
    ]);
    const choices = parts(
      shell,
      "look-dialog.picker button.card",
    ) as HTMLButtonElement[];
    expect(choices.map((one) => one.disabled)).toEqual([true, false, false]);
    await pressed(shell, "look-dialog.picker button.card", 2);

    expect(
      screen(shell).renderRoot.querySelector("look-dialog.picker"),
    ).toBeNull();
    expect((await tiles(shell))[4]).toBe("arnold-ce68 (3)");
  });

  /** A model without a decoder that has a car in no train: the car or a
   *  model entry is the person's to choose (#1592). */
  describe("a model without a decoder that has a free car", () => {
    async function camera(): Promise<TcApp> {
      store.catalogue = {
        "kato-8203": {
          model: "kato-8203",
          name: "Kato 8203",
          kind: "freight",
          length: 100,
        },
      };
      store.documentOf = (railroad) => ({
        roster: railroad,
        cars: {
          "camera-car": {
            model: "kato-8203",
            camera: "http://192.0.2.58/media/?action=stream",
          },
        },
        trains: { ore: { colour: "orange", cars: [] } },
      });
      const shell = await opened();
      await pressed(shell, "button.card.train");
      await add(shell, "models", "Kato 8203");
      return shell;
    }

    it("asks which, offering its car and No name", async () => {
      const shell = await camera();
      expect(part(shell, "look-dialog.picker").getAttribute("label")).toBe(
        "Which Kato 8203?",
      );
      expect(offered(shell)).toEqual(["camera-car", "No name"]);
      expect(part(shell, "look-dialog.picker p.hint").textContent!.trim()).toBe(
        "Pick a car you named, or one with no name. A car already in a train is greyed.",
      );
    });

    it("puts in a model entry for No name", async () => {
      const shell = await camera();
      await pressed(
        shell,
        "look-dialog.picker button.card",
        offered(shell).indexOf("No name"),
      );
      expect(
        screen(shell).renderRoot.querySelector("look-dialog.picker"),
      ).toBeNull();
      await saved(shell);
      expect(written()!.trains.ore!.cars).toEqual([{ model: "kato-8203" }]);
    });

    it("puts in the car pressed", async () => {
      const shell = await camera();
      await pressed(
        shell,
        "look-dialog.picker button.card",
        offered(shell).indexOf("camera-car"),
      );
      expect(
        screen(shell).renderRoot.querySelector("look-dialog.picker"),
      ).toBeNull();
      await saved(shell);
      expect(written()!.trains.ore!.cars).toEqual([{ car: "camera-car" }]);
    });
  });

  /** One item cannot stand in a train twice. */
  /** Models are what is picked far more often (#1036). */
  it("opens the picker on Models, its first tab, from Add and New train", async () => {
    const shell = await opened();
    await ore(shell);
    const shown = () =>
      parts(shell, "look-dialog.picker sl-tab").map(
        (one) => `${one.getAttribute("panel")}:${one.getAttribute("aria-selected")}`,
      );
    await tab(shell, "trains");
    await pressed(shell, ".train-editor button.add-tile");
    expect(shown()).toEqual(["models:true", "cars:false"]);
    await tabbed(shell, part(shell, 'look-dialog.picker sl-tab[panel="cars"]'));
    await away(shell);
    await pressed(shell, ".train-editor button.add-tile");
    expect(shown()).toEqual(["models:true", "cars:false"]);
    await away(shell);
    await pressed(shell, "sl-button.new");
    expect(shown()).toEqual(["models:true", "cars:false"]);
  });

  it("greys a car already in the train, and puts it in no second place", async () => {
    const shell = await opened();
    await ore(shell);
    await tab(shell, "trains");
    await pressed(shell, ".train-editor button.add-tile");
    await tabbed(shell, part(shell, 'look-dialog.picker sl-tab[panel="cars"]'));

    const car = part(
      shell,
      "look-dialog.picker button.card.car",
    ) as HTMLButtonElement;
    expect(car.disabled).toBe(true);
    expect(car.querySelector(".facts")!.textContent!.trim()).toBe("in ore");
    car.click();
    await settled(shell);
    expect(await tiles(shell)).toEqual([
      "arnold-ce68",
      "hopper",
      "hopper",
      "hopper",
    ]);
  });

  it("adds a model without a decoder as a model entry", async () => {
    const shell = await opened();
    await product(shell, "hopper", "freight", "100");
    await train(shell, "ore");

    await add(shell, "models", "hopper");

    expect(screen(shell).renderRoot.querySelector("look-dialog")).toBeNull();
    await saved(shell);
    expect(written()!.cars).toBeUndefined();
    expect(written()!.trains.ore!.cars).toEqual([{ model: "hopper" }]);
  });

  /** HTML drag and drop, which iPadOS has: the tile dragged is put where it
   *  is dropped. */
  it("reorders by drag, and saves the order", async () => {
    const shell = await opened();
    await ore(shell);
    await tab(shell, "trains");
    const strip = parts(shell, ".train-editor .tile");

    strip[0]!.dispatchEvent(new Event("dragstart"));
    strip[3]!.dispatchEvent(new Event("dragover", { cancelable: true }));
    strip[3]!.dispatchEvent(new Event("drop", { cancelable: true }));
    await settled(shell);

    expect(await tiles(shell)).toEqual([
      "hopper",
      "hopper",
      "hopper",
      "arnold-ce68",
    ]);
    await saved(shell);
    expect(written()!.trains.ore!.cars).toEqual([
      { model: "hopper" },
      { model: "hopper" },
      { model: "hopper" },
      { car: "arnold-ce68" },
    ]);
  });

  /** A tile held near the strip's edge scrolls it, so a tile out of view
   *  can be dropped on (#1088). */
  it("scrolls the strip while a dragged tile is held near its edge", async () => {
    vi.useFakeTimers();
    try {
      const shell = await opened();
      await ore(shell);
      await tab(shell, "trains");
      const strip = part(shell, ".train-editor .strip");
      strip.getBoundingClientRect = () =>
        ({ left: 0, right: 300, top: 0, bottom: 100 }) as DOMRect;
      const held = (x: number) =>
        strip.dispatchEvent(
          new MouseEvent("dragover", { bubbles: true, clientX: x, clientY: 50 }),
        );
      const row = parts(shell, ".train-editor .tile");

      row[0]!.dispatchEvent(new Event("dragstart"));
      held(290);
      await vi.advanceTimersByTimeAsync(160);
      const scrolled = strip.scrollLeft;
      expect(scrolled).toBeGreaterThan(0);

      held(150);
      await vi.advanceTimersByTimeAsync(160);
      expect(strip.scrollLeft).toBe(scrolled);

      held(10);
      await vi.advanceTimersByTimeAsync(160);
      expect(strip.scrollLeft).toBeLessThan(scrolled);

      row[3]!.dispatchEvent(new Event("drop", { cancelable: true }));
      const dropped = strip.scrollLeft;
      await vi.advanceTimersByTimeAsync(160);
      expect(strip.scrollLeft).toBe(dropped);
      expect(await tiles(shell)).toEqual([
        "hopper",
        "hopper",
        "hopper",
        "arnold-ce68",
      ]);
    } finally {
      vi.useRealTimers();
    }
  });

  it("flips an entry, writing orientation reverse, and takes one out", async () => {
    const shell = await opened();
    await ore(shell);
    await tab(shell, "trains");

    await pressed(shell, ".tile sl-button.flip", 1);
    expect(
      parts(shell, ".tile sl-button.flip").map((one) => one.textContent!.trim()),
    ).toEqual(["Forward", "Reversed", "Forward", "Forward"]);
    expect(parts(shell, ".tile")[1]!.classList.contains("rev")).toBe(true);
    await pressed(shell, ".tile sl-icon-button.out", 3);
    await saved(shell);

    expect(written()!.trains.ore!.cars).toEqual([
      { car: "arnold-ce68" },
      { model: "hopper", orientation: "reverse" },
      { model: "hopper" },
    ]);
  });

  /** The Cars section takes the editor's width. Every other part of the
   *  train editor, and the model and car editors, are at most 760px wide
   *  (#1402). */
  it("caps the editor's content at 760px, all but a train's cars", async () => {
    const shell = await opened();
    await ore(shell);
    const cap = (one: Element) => getComputedStyle(one).maxWidth;

    await tab(shell, "trains");
    const body = part(shell, ".body.train-editor");
    const cars = part(shell, ".body.train-editor > section.sec.cars");
    for (const box of [cars, body, part(shell, "section.editor")]) {
      expect(["", "none"]).toContain(cap(box));
    }
    const rest = [...body.children].filter((one) => one !== cars);
    expect(rest.map(cap)).toEqual(["760px", "760px", "760px"]);

    await tab(shell, "cars");
    expect(cap(part(shell, ".body.car-editor"))).toBe("760px");
    await tab(shell, "models");
    expect(cap(part(shell, ".body.model-editor"))).toBe("760px");
  });

  /** The functions follow from the cars, a momentary one saying *hold*. */
  it("shows the functions the cars have, a momentary one saying hold", async () => {
    store.catalogue = {
      re460: {
        model: "re460",
        name: "Re 460",
        kind: "locomotive",
        length: 189,
        decoder: true,
        functions: {
          "0": { name: "Headlights" },
          "2": { name: "Horn", mode: "momentary" },
        },
      },
    };
    store.documentOf = () => ({
      roster: "toy",
      cars: { "Re 460 001": { model: "re460", addr: "460" } },
      trains: { IC: { colour: "orange", cars: [{ car: "Re 460 001" }] } },
    });
    const shell = await opened();
    await tab(shell, "trains");

    expect(
      parts(shell, ".train-editor dd.functions .fchip").map((one) =>
        one.textContent!.trim(),
      ),
    ).toEqual(["Headlights", "Hornhold"]);
    expect(part(shell, ".train-editor .fchip.hold em").textContent).toBe(
      "hold",
    );
  });

  /** As the trains route does (#1624): a function that is off has no chip. */
  it("shows no chip for a function that is off", async () => {
    store.catalogue = {
      re460: {
        model: "re460",
        name: "Re 460",
        kind: "locomotive",
        length: 189,
        decoder: true,
        functions: {
          "0": { name: "Headlights" },
          "2": { name: "Horn", mode: "momentary" },
          "4": { name: "Shunting", mode: "off" },
        },
      },
    };
    store.documentOf = () => ({
      roster: "toy",
      cars: { "Re 460 001": { model: "re460", addr: "460" } },
      trains: { IC: { colour: "orange", cars: [{ car: "Re 460 001" }] } },
    });
    const shell = await opened();
    await tab(shell, "trains");

    expect(
      parts(shell, ".train-editor dd.functions .fchip").map((one) =>
        one.textContent!.trim(),
      ),
    ).toEqual(["Headlights", "Hornhold"]);
  });

  it("unmakes the train, and leaves its cars on the roster", async () => {
    const shell = await opened();
    await ore(shell);
    await tab(shell, "trains");
    expect(part(shell, ".ed-head .hint").textContent).toBe(
      "The cars stay on the roster.",
    );

    await pressed(shell, ".ed-head sl-button.unmake");
    await saved(shell);

    expect(written()!.trains).toEqual({});
    expect(Object.keys(written()!.cars!)).toEqual(["arnold-ce68"]);
  });

  /** The screen invites this order of work — make a train up, then fill it —
   *  so an empty train is easy to save. The store refuses one, and the
   *  refusal it answers is about a document; this one is about the row
   *  (#412). */
  it("refuses the save while a train has nothing in it, and sends no PUT", async () => {
    const shell = await opened();
    await product(shell, "hopper", "freight", "100");
    await train(shell, "ore");
    await saved(shell);

    expect(store.saved).toEqual([]);
    expect(trouble(shell)).toBe(
      "train 'ore' has nothing in it — press Add to put a car or a model in it, or unmake it",
    );
    // Still there to be filled, and the next leave tries again.
    expect(cards(shell)).toEqual(["ore"]);
    expect(marked(shell)).toBe("unsaved");

    await add(shell, "models", "hopper");
    await saved(shell);
    expect(written()!.trains.ore!.cars).toEqual([{ model: "hopper" }]);
    expect(trouble(shell)).toBeNull();
    expect(marked(shell)).toBe("");
  });
});

/** A camera is the item's own as an address is, and Save carries it in the
 *  whole roster like any other edit (ADR-0082, ui/STOCK.md). */
describe("a car's camera", () => {
  it("is taken off a car cleared on its row, and the car stays", async () => {
    const shell = await opened();
    await ore(shell);
    await typed(shell, await car(shell, "camera"), "http://cam-1/media/?action=stream");
    await saved(shell);
    expect(written()!.cars).toEqual({
      "arnold-ce68": { model: "arnold-ce68", addr: "3", camera: "http://cam-1/media/?action=stream" },
    });

    await typed(shell, await car(shell, "camera"), "");
    await saved(shell);
    expect(written()!.cars).toEqual({
      "arnold-ce68": { model: "arnold-ce68", addr: "3" },
    });
  });

  it("puts a malformed camera back to the roster's, says why, and saves none", async () => {
    const shell = await opened();
    await ore(shell);
    await typed(shell, await car(shell, "camera"), "http://cam-1/media/?action=stream");

    await typed(shell, await car(shell, "camera"), "http://admin@cam-1:8080/");

    expect(trouble(shell)).toBe(
      "'http://admin@cam-1:8080/' is not the URL of a camera's stream — leave the login out: the camera app has it",
    );
    expect((await car(shell, "camera")).value).toBe("http://cam-1/media/?action=stream");
    await saved(shell);
    expect(written()!.cars!["arnold-ce68"]!.camera).toBe("http://cam-1/media/?action=stream");
  });
});

/** A roster saved on another page reaches this one with no reload when the
 *  save builds the railroad again under the same name: the row's new `at`
 *  makes the page read the trains again (BUS.md, #1593). */
describe("a roster saved on another page", () => {
  it("gives a train a camera car was put into its picture on this page's throttle", async () => {
    store.rosterOf = () => ({ ore: trainDoc(422) });
    const shell = await mounted("throttle");
    Broker.last!.retains(RAILROAD, { name: "toy", at: 5, built: true });
    Broker.last!.opens();
    await settled(shell);
    await said(shell, "tc49/dispatch/state/allocation", {
      trains: { ore: "a" },
      occupied: { ore: ["a"] },
      locks: { a: "ore" },
      requests: [],
    });
    const camera = () => throttling(shell).cabs.map((cab) => cab.camera);
    expect(camera()).toEqual([false]);

    store.rosterOf = () => ({ ore: trainDoc(422, { camera: true }) });
    await said(shell, RAILROAD, { name: "toy", at: 6, built: true });

    expect(camera()).toEqual([true]);
  });
});

const POWER = "tc49/layout/state/power";
const RAILROAD_WANTED = "tc49/layout/railroad_wanted";
const HELD = "track power is on — turn it off to change this";
const WAITS =
  "an edit needs the railroad loaded again — turn track power off to save";
const UNHEARD =
  "the layout has not said whether the track has power, so this cannot be changed";

const POWER_WANTED = "tc49/layout/power_wanted";
const RAILROAD = "tc49/layout/state/railroad";

/** The band's word beside the railroad's name: *unsaved* where edits could
 *  not be saved. */
function marked(shell: TcApp): string {
  return band(shell).querySelector("look-about")!.detail;
}

/** What the page has asked for on `power_wanted`. */
function powers(): unknown[] {
  return published().filter(
    (one) => (one as { topic: string }).topic === POWER_WANTED,
  );
}

/** What the page has asked for on `railroad_wanted`. */
function wants(): unknown[] {
  return published().filter(
    (one) => (one as { topic: string }).topic === RAILROAD_WANTED,
  );
}

/** The length field of one model, chosen in the Models list by name. */
async function length(shell: TcApp, name: string): Promise<HTMLInputElement> {
  await chosen(shell, name);
  return model(shell, "sl-input.length");
}

/** The reason drawn beside a field, `null` where none is. */
function reason(field: HTMLElement): string | null {
  return field.parentElement!.querySelector(".why")?.textContent ?? null;
}

/** Whether each model's length field is disabled and the reason beside it,
 *  each model chosen in turn. */
async function lengths(
  shell: TcApp,
): Promise<{ disabled: boolean; reason: string | null }[]> {
  const said = [];
  for (const name of ["arnold-ce68", "hopper"]) {
    const field = await length(shell, name);
    said.push({ disabled: field.disabled, reason: reason(field) });
  }
  return said;
}

/** The ore train saved and standing in block `a`, with track power as given. */
async function placed(
  shell: TcApp,
  power: "on" | "draining" | "off",
): Promise<void> {
  await ore(shell);
  await saved(shell);
  store.rosterOf = () => ({ ore: trainDoc(422) });
  await said(shell, "tc49/dispatch/state/allocation", {
    trains: { ore: "a" },
    occupied: { ore: ["a"] },
    locks: { a: "ore" },
    requests: [],
  });
  await said(shell, POWER, { power });
  await shows(shell, "stock");
}

describe("edits that wait for power off", () => {
  /** A UI guard in one browser: `tc-app` holds the run's power and passes it
   *  down (ADR-0071). A second browser editing stock during a run is not
   *  covered. */
  it.each(["on", "draining"] as const)(
    "kills length editing while power is %s, and says why",
    async (power) => {
      const shell = await opened();
      await placed(shell, power);

      const field = await car(shell, "length");
      expect(field.disabled).toBe(true);
      expect(reason(field)).toBe(HELD);
      for (const model of await lengths(shell)) {
        expect(model.disabled).toBe(true);
        expect(model.reason).toBe(HELD);
      }
    },
  );

  /** Every guarded control is drawn as the length field is: disabled, its
   *  box kept, the reason beside it. */
  it("kills the address, the function rows and the train's controls while power is on", async () => {
    const shell = await opened();
    await placed(shell, "on");

    const addr = await car(shell, "addr");
    expect(addr.disabled).toBe(true);
    expect(reason(addr)).toBe(HELD);

    await chosen(shell, "arnold-ce68");
    const row = model(shell, "li.function sl-input.fn-name");
    expect(row.disabled).toBe(true);
    expect(model(shell, "sl-switch.decoder").disabled).toBe(true);
    expect(model(shell, "sl-button.add-function").disabled).toBe(true);
    expect(
      parts(shell, ".model-editor .why").map((one) => one.textContent),
    ).toContain(HELD);

    await tab(shell, "trains");
    const flip = part(shell, ".train-editor .tile sl-button.flip") as HTMLButtonElement;
    expect(flip.disabled).toBe(true);
    for (const dead of [
      ".train-editor .tile sl-icon-button.out",
      ".train-editor button.add-tile",
      ".train-editor sl-input.priority",
    ]) {
      expect((part(shell, dead) as HTMLButtonElement).disabled).toBe(true);
    }
    expect(part(shell, ".train-editor .tile").getAttribute("draggable")).toBe(
      "false",
    );
    expect(part(shell, ".train-editor .sec.cars .why").textContent).toBe(HELD);
    expect(
      (part(shell, ".train-editor sl-select.colour") as HTMLSelectElement)
        .disabled,
    ).toBe(false);
  });

  /** A train made up during a run is placed once saved, the apps reading it
   *  for a train they have not got (ADR-0092). */
  it("leaves a train made here and not saved open while power is on", async () => {
    const shell = await opened();
    await placed(shell, "on");
    await train(shell, "mail");
    await add(shell, "models", "hopper");

    const flip = part(shell, ".train-editor .tile sl-button.flip") as HTMLButtonElement;
    expect(flip.disabled).toBe(false);
    await pressed(shell, ".train-editor .tile sl-button.flip");
    expect(parts(shell, ".train-editor .why")).toHaveLength(0);
    expect(screen(shell).railroad!.stock!.roster.trains.mail!.cars).toEqual([
      { model: "hopper", orientation: "reverse" },
    ]);
  });

  /** Placed trains hold nothing with power off: the save names the railroad
   *  again and the rebuild keeps them where they still fit. */
  it("leaves length editing alone with power off and the train placed", async () => {
    const shell = await opened();
    await placed(shell, "off");
    expect((await car(shell, "length")).disabled).toBe(false);
    expect(parts(shell, ".car-editor .why")).toHaveLength(0);
    for (const model of await lengths(shell)) {
      expect(model.disabled).toBe(false);
    }
  });

  it("writes a correction to the store only on Save", async () => {
    const shell = await opened();
    await placed(shell, "off");
    store.saved.length = 0;

    await typed(shell, await car(shell, "length"), "150");
    expect(store.saved).toEqual([]);

    await saved(shell);
    expect(written()!.cars!["arnold-ce68"]!.length).toBe(150);
  });

  it("leaves length editing alone with nothing placed", async () => {
    const shell = await opened();
    await ore(shell);
    expect((await car(shell, "length")).disabled).toBe(false);
    expect(parts(shell, ".car-editor .why")).toHaveLength(0);
  });

  /** A page that has lost the broker still holds the roster, and cannot know
   *  whether the track has power: the broker, `layout` and the dispatcher may
   *  be running without it (#804). The hold lifts once the row is heard again
   *  with power off; nothing is latched. */
  describe("with the broker gone", () => {
    async function every(
      shell: TcApp,
    ): Promise<{ disabled: boolean; reason: string | null }[]> {
      const field = await car(shell, "length");
      return [
        { disabled: field.disabled, reason: reason(field) },
        ...(await lengths(shell)),
      ];
    }

    it("holds every length, refuses one typed, and saves no length edit", async () => {
      const shell = await opened();
      await placed(shell, "off");
      await typed(shell, await car(shell, "length"), "150");
      store.saved.length = 0;
      Broker.last!.closes();
      await settled(shell);

      for (const field of await every(shell)) {
        expect(field.disabled).toBe(true);
        expect(field.reason).toBe(UNHEARD);
      }
      await typed(shell, await length(shell, "hopper"), "110");
      expect(trouble(shell)).toBe(UNHEARD);

      await saved(shell);
      expect(store.saved).toEqual([]);
      expect(marked(shell)).toBe("unsaved");
    });

    it("lifts once the row is heard again with power off, and leaving writes", async () => {
      const shell = await opened();
      await placed(shell, "off");
      await typed(shell, await car(shell, "length"), "150");
      store.saved.length = 0;
      Broker.last!.closes();
      await settled(shell);
      Broker.last!.opens();
      await settled(shell);

      for (const field of await every(shell)) {
        expect(field.disabled).toBe(false);
      }
      await saved(shell);
      expect(written()!.cars!["arnold-ce68"]!.length).toBe(150);
    });

    it("says power is on once the row is heard again with power on", async () => {
      const shell = await opened();
      await placed(shell, "off");
      Broker.last!.closes();
      await settled(shell);
      Broker.last!.says(POWER, { power: "on" });
      Broker.last!.opens();
      await settled(shell);

      for (const field of await every(shell)) {
        expect(field.disabled).toBe(true);
        expect(field.reason).toBe(HELD);
      }
    });
  });
});

/**
 * A length correction is saved with the roster (ADR-0071, decision 6). The
 * layout builds only with power off, so while power is on or draining leaving
 * the view writes nothing where the edits change a length — the other edits
 * waiting with it (#1233); a save that changed one names the loaded railroad
 * again, so the dispatcher fits trains with the new length.
 */
describe("the roster's save with a length corrected", () => {
  it("writes nothing while power is on, the other edits waiting with it, and says why", async () => {
    const shell = await opened();
    await placed(shell, "off");
    store.saved.length = 0;
    await typed(shell, await car(shell, "length"), "150");
    await typed(shell, await car(shell, "addr"), "7");
    await said(shell, POWER, { power: "on" });

    await saved(shell);

    expect(store.saved).toEqual([]);
    expect(bar(shell)).toBe(WAITS);
    expect(marked(shell)).toBe("unsaved");

    await said(shell, POWER, { power: "off" });
    expect(marked(shell)).toBe("");
    await saved(shell);

    expect(written()!.cars!["arnold-ce68"]).toMatchObject({ length: 150, addr: "7" });
    expect(wants()).toEqual([
      { topic: RAILROAD_WANTED, payload: { railroad: "toy" } },
    ]);
  });

  it("writes an edit no app built from while power is on", async () => {
    const shell = await opened();
    await placed(shell, "on");
    await typed(shell, await car(shell, "camera"), "http://cam-1/");

    await saved(shell);

    expect(written()!.cars!["arnold-ce68"]!.camera).toBe("http://cam-1/");
    expect(wants()).toEqual([]);
  });

  it("writes the roster and then names the loaded railroad again, with power off", async () => {
    const shell = await opened();
    await placed(shell, "off");
    store.saved.length = 0;
    await typed(shell, await car(shell, "length"), "150");
    expect(wants()).toEqual([]);

    await saved(shell);

    expect(written()!.cars!["arnold-ce68"]!.length).toBe(150);
    expect(wants()).toEqual([
      { topic: RAILROAD_WANTED, payload: { railroad: "toy" } },
    ]);
    expect(bar(shell)).toBe("Everything is saved");
  });

  /** A save that lands with the broker gone has nobody to name the railroad
   *  to, and the row coming back names the same one, so the press is owed
   *  and sent once the row and power off are replayed (#803). It is pressed
   *  while the broker is up and lands after it went: a length edit is not
   *  saved with the broker gone (#804). */
  it("names the railroad once the broker is back, for a save landing while it was gone", async () => {
    const shell = await opened();
    await placed(shell, "off");
    await typed(shell, await car(shell, "length"), "150");
    let answer: () => void = () => {};
    store.held = (path) =>
      path.startsWith("/rosters/")
        ? new Promise<void>((resolve) => (answer = resolve))
        : null;

    await saved(shell);
    Broker.last!.closes();
    await settled(shell);
    store.held = () => null;
    answer();
    await settled(shell);
    expect(written()!.cars!["arnold-ce68"]!.length).toBe(150);
    expect(wants()).toEqual([]);

    Broker.last!.opens();
    await settled(shell);

    expect(wants()).toEqual([
      { topic: RAILROAD_WANTED, payload: { railroad: "toy" } },
    ]);
  });

  /** A model's length corrected on its row is written as the view is left,
   *  before the roster, and names the railroad again like any other length
   *  (#718). */
  describe("on a model's row", () => {
    /** Correct the hopper, in the model editor. */
    async function corrected(shell: TcApp, mm: string): Promise<void> {
      await typed(shell, await length(shell, "hopper"), mm);
    }

    function paths(): string[] {
      return store.saved.map((one) => one.path);
    }

    it("writes the model, then the roster, then names the railroad again", async () => {
      const shell = await opened();
      await placed(shell, "off");
      store.saved.length = 0;
      await corrected(shell, "110");
      expect(store.saved).toEqual([]);

      await saved(shell);

      expect(paths()).toEqual(["/catalogue/hopper", "/rosters/toy"]);
      expect(store.saved[0]!.body).toMatchObject({
        model: "hopper",
        kind: "freight",
        length: 110,
      });
      expect(wants()).toEqual([
        { topic: RAILROAD_WANTED, payload: { railroad: "toy" } },
      ]);
    });

    it.each(["on", "draining"] as const)(
      "writes nothing while power is %s, and says why",
      async (power) => {
        const shell = await opened();
        await placed(shell, "off");
        store.saved.length = 0;
        await corrected(shell, "110");
        await said(shell, POWER, { power });

        await saved(shell);

        expect(store.saved).toEqual([]);
        expect(bar(shell)).toBe(WAITS);
      },
    );

    /** Power is off, so the railroad can be named again, and the dispatcher
     *  must not go on fitting trains by a length the store no longer holds. */
    it("names the railroad again where the roster is refused after the model", async () => {
      const shell = await opened();
      await placed(shell, "off");
      store.saved.length = 0;
      await corrected(shell, "110");
      between((path) => path.startsWith("/rosters/"));

      await saved(shell);

      expect(paths()).toEqual(["/catalogue/hopper"]);
      expect(trouble(shell)).not.toBeNull();
      expect(wants()).toEqual([
        { topic: RAILROAD_WANTED, payload: { railroad: "toy" } },
      ]);
      expect(marked(shell)).toBe("unsaved");

      store.intercepted = () => null;
      store.saved.length = 0;
      await saved(shell);
      expect(paths()).toEqual(["/rosters/toy"]);
      expect(trouble(shell)).toBeNull();
    });

    it("writes nothing else where the model is refused, and keeps it", async () => {
      const shell = await opened();
      await placed(shell, "off");
      store.saved.length = 0;
      await corrected(shell, "110");
      between((path) => path.startsWith("/catalogue/"));

      await saved(shell);

      expect(store.saved).toEqual([]);
      expect(trouble(shell)).not.toBeNull();
      expect(wants()).toEqual([]);

      store.intercepted = () => null;
      await saved(shell);
      expect(paths()).toEqual(["/catalogue/hopper", "/rosters/toy"]);
    });

    it("is an edit a restore asks about", async () => {
      const shell = await opened();
      await placed(shell, "off");
      await corrected(shell, "110");

      const backup = shell.renderRoot.querySelector<TcBackup>("tc-backup")!;
      expect(backup.unsaved).toBe("the roster");
    });
  });

  /** With nothing loaded there is no roster to write into: nothing is
   *  written and nothing is named. */
  it("names nothing with no railroad loaded", async () => {
    const shell = await mounted("stock");
    await saved(shell);
    expect(store.saved).toEqual([]);
    expect(wants()).toEqual([]);
  });
});

/**
 * Every field `layout` and the dispatcher read at build is saved as a length
 * is (ui/STOCK.md#edits-that-wait-for-power-off): with power off the save
 * names the loaded railroad again, so the apps read what was written; with
 * power on it waits. Nothing else an app drives by names anything.
 */
describe("the roster's save with an edit the apps built from", () => {
  const EDITS: [string, (shell: TcApp) => Promise<void>, (doc: RosterDoc) => unknown, unknown][] = [
    [
      "a car's new address",
      async (shell) => typed(shell, await car(shell, "addr"), "7"),
      (doc) => doc.cars!["arnold-ce68"]!.addr,
      "7",
    ],
    [
      "a car turned in a train",
      async (shell) => {
        await tab(shell, "trains");
        await pressed(shell, ".train-editor .tile sl-button.flip");
      },
      (doc) => doc.trains.ore!.cars![0],
      { car: "arnold-ce68", orientation: "reverse" },
    ],
    [
      "a car added to a train",
      async (shell) => {
        await chosen(shell, "hopper");
        await pressed(shell, "sl-button.new-car");
        await add(shell, "cars", "hopper");
      },
      (doc) => doc.trains.ore!.cars!.at(-1),
      { car: "hopper" },
    ],
    [
      "a train's priority",
      async (shell) => {
        await tab(shell, "trains");
        await typed(shell, part(shell, ".train-editor sl-input.priority"), "1");
      },
      (doc) => doc.trains.ore!.priority,
      1,
    ],
  ];

  it.each(EDITS)(
    "writes %s with power off, then names the railroad once",
    async (_what, edit, read, wanted) => {
      const shell = await opened();
      await placed(shell, "off");
      store.saved.length = 0;
      await edit(shell);

      await saved(shell);

      expect(read(written()!)).toEqual(wanted);
      expect(wants()).toEqual([
        { topic: RAILROAD_WANTED, payload: { railroad: "toy" } },
      ]);
    },
  );

  it("writes a function renamed on a model with power off, then names the railroad once", async () => {
    const shell = await opened();
    await placed(shell, "off");
    store.saved.length = 0;
    await chosen(shell, "arnold-ce68");
    await typed(shell, model(shell, "li.function sl-input.fn-name"), "Lights");

    await saved(shell);

    expect(store.saved.map((one) => one.path)).toEqual([
      "/catalogue/arnold-ce68",
      "/rosters/toy",
    ]);
    expect(store.saved[0]!.body).toMatchObject({
      functions: { "0": { name: "Lights" } },
    });
    expect(wants()).toEqual([
      { topic: RAILROAD_WANTED, payload: { railroad: "toy" } },
    ]);
  });

  it("names nothing for a name, a kind, notes or a camera", async () => {
    const shell = await opened();
    await placed(shell, "on");
    store.saved.length = 0;
    await typed(shell, await car(shell, "camera"), "http://cam-1/");
    await typed(shell, await car(shell, "notes"), "dented");
    await typed(shell, await car(shell, "name"), "krokodil");
    await chosen(shell, "hopper");
    await typed(shell, labelled(part(shell, ".model-editor"), "Kind"), "special");

    await saved(shell);

    expect(written()!.cars!["krokodil"]).toMatchObject({
      camera: "http://cam-1/",
      notes: "dented",
    });
    expect(wants()).toEqual([]);
  });

  /** ON saves first and the fields are dead with power on, so this is
   *  reached only where power came on from another page. */
  it("writes nothing with an address unsaved and power on from elsewhere, and says why", async () => {
    const shell = await opened();
    await placed(shell, "off");
    store.saved.length = 0;
    await typed(shell, await car(shell, "addr"), "7");
    await said(shell, POWER, { power: "on" });

    await saved(shell);

    expect(store.saved).toEqual([]);
    expect(bar(shell)).toBe(WAITS);
    expect(marked(shell)).toBe("unsaved");
  });
});

/** One save at a time: leaving again while one is in flight is that one, and
 *  an edit made meanwhile is written by the next (#723, #1233). */
describe("the roster's save in flight", () => {
  /** The next `PUT` on a path starting with `prefix` held in flight, and the
   *  press that lets it answer, settled. */
  function holding(shell: TcApp, prefix = "/rosters/"): () => Promise<void> {
    let answer: () => void = () => {};
    store.held = (path) =>
      path.startsWith(prefix)
        ? new Promise<void>((resolve) => (answer = resolve))
        : null;
    return async () => {
      store.held = () => null;
      answer();
      await settled(shell);
    };
  }

  function puts(): number {
    return store.saved.filter((one) => one.path.startsWith("/rosters/")).length;
  }

  it("writes once where the view is left again before the write answers", async () => {
    const shell = await opened();
    await placed(shell, "off");
    store.saved.length = 0;
    await typed(shell, await car(shell, "addr"), "7");
    const answer = holding(shell);

    await saved(shell);
    await saved(shell);
    await answer();

    expect(puts()).toBe(1);
    expect(bar(shell)).toBe("Saved");
  });

  it("writes a corrected model once where the view is left again during its write", async () => {
    const shell = await opened();
    await placed(shell, "off");
    store.saved.length = 0;
    await typed(shell, await length(shell, "hopper"), "110");
    const answer = holding(shell, "/catalogue/");

    await saved(shell);
    await saved(shell);
    await answer();

    expect(store.saved.map((one) => one.path)).toEqual([
      "/catalogue/hopper",
      "/rosters/toy",
    ]);
  });

  it("says the refusal once the write is refused, and the band marks it unsaved", async () => {
    const shell = await opened();
    await placed(shell, "off");
    await typed(shell, await car(shell, "addr"), "7");
    const answer = holding(shell);
    between((path) => path.startsWith("/rosters/"));

    await saved(shell);
    expect(marked(shell)).toBe("");
    await answer();

    expect(trouble(shell)).not.toBeNull();
    expect(marked(shell)).toBe("unsaved");
  });

  it("keeps an edit typed during the write, and is live for it", async () => {
    const shell = await opened();
    await placed(shell, "off");
    await typed(shell, await car(shell, "addr"), "7");
    const answer = holding(shell);

    await saved(shell);
    await typed(shell, await car(shell, "addr"), "8");
    await answer();

    expect(written()!.cars!["arnold-ce68"]!.addr).toBe("7");
    expect((await car(shell, "addr")).value).toBe("8");
    expect(bar(shell)).toBe("1 unsaved change");

    await saved(shell);
    expect(written()!.cars!["arnold-ce68"]!.addr).toBe("8");
    expect(bar(shell)).toBe("Saved");
  });

  it("keeps a length typed during the write waiting for power off", async () => {
    const shell = await opened();
    await placed(shell, "off");
    await typed(shell, await car(shell, "addr"), "7");
    const answer = holding(shell);

    await saved(shell);
    await typed(shell, await car(shell, "length"), "150");
    await answer();
    await said(shell, POWER, { power: "on" });

    expect(bar(shell)).toBe(WAITS);
    expect(marked(shell)).toBe("unsaved");
  });
});

/**
 * The roster is saved at the moments the drawing is: the view left, the page
 * hidden or closed, and ON (ADR-0085, decision 1; #1233). What the save writes
 * and names is `Railroad`'s, and tested there (test/railroad.test.ts); these
 * check the ways in.
 */
describe("when the roster is saved", () => {
  /** Whether each `PUT` went with `keepalive`, by path, wrapped round the
   *  store. */
  function kept(): { path: string; keepalive: boolean }[] {
    const through = globalThis.fetch;
    const seen: { path: string; keepalive: boolean }[] = [];
    globalThis.fetch = ((path: string, init?: RequestInit) => {
      if (init?.method === "PUT") seen.push({ path, keepalive: init.keepalive === true });
      return through(path, init);
    }) as typeof fetch;
    return seen;
  }

  /** The band's power toggle pressed, asking `on` from `off`. */
  async function on(shell: TcApp): Promise<void> {
    press(power(shell), "toggle");
    await settled(shell);
  }

  it("writes the roster once on a switch to the run view", async () => {
    const shell = await opened();
    await placed(shell, "off");
    store.saved.length = 0;
    await typed(shell, await car(shell, "addr"), "7");

    await shows(shell, "run");

    expect(store.saved.map((one) => one.path)).toEqual(["/rosters/toy"]);
    await shows(shell, "stock");
    expect(bar(shell)).toBe("Everything is saved");
  });

  it("writes nothing on a switch with nothing unsaved", async () => {
    const shell = await opened();
    await placed(shell, "off");
    store.saved.length = 0;

    await saved(shell);

    expect(store.saved).toEqual([]);
  });

  it("writes the models and the roster with keepalive when the page is hidden", async () => {
    const shell = await opened();
    await placed(shell, "off");
    await typed(shell, await length(shell, "hopper"), "110");
    const seen = kept();
    Object.defineProperty(document, "visibilityState", {
      configurable: true,
      get: () => "hidden",
    });
    try {
      document.dispatchEvent(new Event("visibilitychange"));
      await settled(shell);
    } finally {
      Reflect.deleteProperty(document, "visibilityState");
    }

    expect(seen).toEqual([
      { path: "/catalogue/hopper", keepalive: true },
      { path: "/rosters/toy", keepalive: true },
    ]);
  });

  it("writes a length on ON, and sends on only once the build arrives", async () => {
    const shell = await opened();
    await placed(shell, "off");
    store.saved.length = 0;
    await typed(shell, await car(shell, "length"), "150");

    await on(shell);

    expect(written()!.cars!["arnold-ce68"]!.length).toBe(150);
    expect(wants()).toEqual([
      { topic: RAILROAD_WANTED, payload: { railroad: "toy" } },
    ]);
    expect(powers()).toEqual([]);

    await said(shell, RAILROAD, { name: "toy", built: true });

    expect(powers()).toEqual([{ topic: POWER_WANTED, payload: { power: "on" } }]);
  });

  it("writes any other edit on ON, sends on at once, and says Saved", async () => {
    const shell = await opened();
    await placed(shell, "off");
    await typed(shell, await car(shell, "camera"), "http://cam-1/");

    await on(shell);

    expect(written()!.cars!["arnold-ce68"]!.camera).toBe("http://cam-1/");
    expect(wants()).toEqual([]);
    expect(powers()).toEqual([{ topic: POWER_WANTED, payload: { power: "on" } }]);
    expect(bar(shell)).toBe("Saved");
  });

  it("sends nothing on ON where the save is refused", async () => {
    const shell = await opened();
    await placed(shell, "off");
    store.saved.length = 0;
    await train(shell, "empty");

    await on(shell);

    expect(store.saved).toEqual([]);
    expect(powers()).toEqual([]);
    expect(trouble(shell)).toContain("train 'empty' has nothing in it");
  });
});

describe("the run view and the screen beside it", () => {
  /** The store is not on the bus, so nothing publishes a roster change: a
   *  person who makes a train up here must see it in Run without a reload. */
  it("shows a train made up here when the run view becomes current", async () => {
    const shell = await opened();
    await ore(shell);
    await saved(shell);
    store.rosterOf = () => ({ ore: trainDoc(422) });

    await shows(shell, "run");

    const rows = [
      ...running(shell)
        .renderRoot.querySelector("tc-roster")!
        .renderRoot.querySelectorAll("tbody tr"),
    ];
    expect(
      rows.map((row) => row.querySelector(".name")!.textContent!.trim()),
    ).toEqual(["ore"]);
    expect(rows[0]!.querySelector(".length")!.textContent!.trim()).toBe("422");
  });

  it("keeps the roster it joined with until the view becomes current", async () => {
    const shell = await opened();
    store.rosterOf = () => ({ ore: trainDoc(422) });
    const rows = () =>
      running(shell)
        .renderRoot.querySelector("tc-roster")!
        .renderRoot.querySelectorAll("tbody tr");
    expect(rows()).toHaveLength(0);

    await shows(shell, "run");
    expect(rows()).toHaveLength(1);
  });
});

/**
 * A read or a write that does not come back with a document (#411).
 *
 * Three ways to fail and three sets of words, decided in the store helper
 * (`test/asking.test.ts`); what is under test here is that the screen shows
 * them rather than a fixed string, and that it reads again after the two a
 * person can only wait out.
 */
describe("a store that does not answer with a document", () => {
  /** What #405 was: the proxy's route table was stale, so `GET /catalogue`
   *  came back as its own 404 page while the store was up and answering the
   *  roster beside it. The screen said `run \`tc49 serve\`` — for a server
   *  that was running. */
  it("says what was asked and what came back, and reads again", async () => {
    vi.useFakeTimers();
    try {
      between((path) => path === "/catalogue");
      store.catalogue = {
        hopper: { model: "hopper", kind: "freight", length: 100 },
      };
      const shell = await opened();
      await tab(shell, "models");

      expect(trouble(shell)).toBe("GET /catalogue answered 404");
      expect(cards(shell)).toEqual([]);

      store.intercepted = () => null;
      await vi.advanceTimersByTimeAsync(RETRY_MS);
      await settled(shell);

      expect(trouble(shell)).toBeNull();
      expect(cards(shell)).toEqual(["hopper"]);
    } finally {
      vi.useRealTimers();
    }
  });

  /** Nothing answered at all keeps the words it had: the store is what is
   *  missing, and starting it is the fix. */
  it("names `tc49 serve` where nothing answered, and reads again", async () => {
    vi.useFakeTimers();
    try {
      store.documentOf = () => {
        throw new TypeError("Failed to fetch");
      };
      const shell = await opened();
      await tab(shell, "models");

      expect(trouble(shell)).toBe(
        "the store is not answering — run `tc49 serve`",
      );

      store.documentOf = (railroad) => ({ roster: railroad, trains: {} });
      store.catalogue = {
        hopper: { model: "hopper", kind: "freight", length: 100 },
      };
      await vi.advanceTimersByTimeAsync(RETRY_MS);
      await settled(shell);

      expect(trouble(shell)).toBeNull();
      expect(cards(shell)).toEqual(["hopper"]);
    } finally {
      vi.useRealTimers();
    }
  });

  /** The same 404 met by a Save writing a model made here: the model is
   *  still there to write again once the route is back, and so is the
   *  roster that names it. */
  it("keeps a model made here where its write did not land, and names the write", async () => {
    const shell = await opened();
    between((path) => path.startsWith("/catalogue/"));
    await product(shell, "hopper", "freight", "100");

    await saved(shell);

    expect(trouble(shell)).toBe("PUT /catalogue/hopper answered 404");
    expect(store.saved).toEqual([]);
    expect(cards(shell)).toEqual(["hopper"]);

    store.intercepted = () => null;
    await saved(shell);
    expect(store.saved.map((one) => one.path)).toEqual([
      "/catalogue/hopper",
      "/rosters/toy",
    ]);
  });
});

/**
 * The chosen train: the one the train editor shows and the picker fills.
 *
 * It is always a train there is (ui/STOCK.md). It used to be left naming one
 * that was gone (#416), and renaming it was the other road there, the train
 * being held as a name and the rename writing the roster under a new key
 * (#445).
 */
describe("the chosen train", () => {
  /** Two trains, the second of which is chosen: making one up chooses it.
   *  They sort `ore` then `shunt`. */
  async function pair(): Promise<TcApp> {
    const shell = await opened();
    await product(shell, "hopper", "freight", "100");
    await train(shell, "ore");
    await train(shell, "shunt");
    return shell;
  }

  /** What the chosen train is called, as its editor's name field says. */
  function current(shell: TcApp): string | null {
    const field = screen(shell).renderRoot.querySelector(
      ".train-editor sl-input.name",
    );
    return field === null ? null : (field as HTMLInputElement).value;
  }

  it("makes the first train left chosen, and adds to that one", async () => {
    const shell = await pair();
    expect(current(shell)).toBe("shunt");
    await pressed(shell, ".ed-head sl-button.unmake");

    expect(cards(shell)).toEqual(["ore"]);
    expect(current(shell)).toBe("ore");

    await add(shell, "models", "hopper");
    expect(await tiles(shell)).toEqual(["hopper"]);
  });

  it("leaves no train to add to where the last train goes", async () => {
    const shell = await pair();
    await pressed(shell, ".ed-head sl-button.unmake");
    await pressed(shell, ".ed-head sl-button.unmake");

    expect(cards(shell)).toEqual([]);
    expect(
      screen(shell).renderRoot.querySelector("button.add-tile"),
    ).toBeNull();
    expect(part(shell, ".editor .empty").textContent!.trim()).toBe(
      "Nothing here yet. Press New train.",
    );
  });

  /** `shunt` is chosen and sorts second, so a fallback to the first train
   *  the roster has would answer `ore`: the rename has to carry the choice. */
  it("goes on naming the train it named when that train is renamed", async () => {
    const shell = await pair();

    await typed(shell, part(shell, ".train-editor sl-input.name"), "shunt-2");

    expect(current(shell)).toBe("shunt-2");
    await add(shell, "models", "hopper");
    expect(await tiles(shell)).toEqual(["hopper"]);
    expect(
      screen(shell).railroad!.stock!.roster.trains["shunt-2"]!.cars,
    ).toHaveLength(1);
  });

  /** A refusal changes the document by construction not at all, so there is
   *  nothing to carry: the roster still has `shunt` and it is still chosen. */
  it("is left as it was where a rename is refused for the name in use", async () => {
    const shell = await pair();

    await typed(shell, part(shell, ".train-editor sl-input.name"), "ore");

    expect(trouble(shell)).toBe("There is already a train 'ore'.");
    expect(current(shell)).toBe("shunt");
  });

  it("is left as it was where a rename is refused for the name itself", async () => {
    const shell = await pair();

    await typed(shell, part(shell, ".train-editor sl-input.name"), " ");

    expect(trouble(shell)).toBe("A train needs a name.");
    expect(current(shell)).toBe("shunt");
  });

  it("is the train whose card is pressed", async () => {
    const shell = await pair();

    await pressed(shell, "button.card.train", 0);

    expect(current(shell)).toBe("ore");
    expect(
      part(shell, "button.card.train[aria-current='true'] .name").textContent,
    ).toBe("ore");
  });
});

/**
 * A refusal changes nothing by construction, so the value bound to a field is
 * the one it was last rendered with: Lit skips the write and the field goes on
 * showing what was typed, which is a value the document has not got (#416).
 */
describe("a refused edit", () => {
  it("puts the car's name back to the one the roster holds", async () => {
    const shell = await opened();
    await ore(shell);
    const field = await car(shell, "name");

    await typed(shell, field, "");

    expect(trouble(shell)).toBe("A car needs a name.");
    expect((await car(shell, "name")).value).toBe("arnold-ce68");
  });

  it("puts a length refused under power back to the document's", async () => {
    const shell = await opened();
    await ore(shell);
    await typed(shell, await car(shell, "length"), "150");
    await saved(shell);

    await said(shell, POWER, { power: "on" });
    await shows(shell, "stock");
    await typed(shell, await car(shell, "length"), "200");

    expect(trouble(shell)).toBe(HELD);
    expect((await car(shell, "length")).value).toBe("150");
  });
});

/**
 * An edit standing in a field: text typed and the field not left, so no
 * `change` has fired and nothing has been committed. A frame about the
 * railroad is not news about what somebody is typing (#444).
 *
 * The stock view redraws for reasons that have nothing to do with the field
 * being typed in — the app hands it `placed`, and every new status the
 * session answers replaces the run state whole — so power going off is a
 * render, and the person correcting a length is halfway through the number.
 */
describe("an edit standing in a field", () => {
  /** A frame every one of these publishes: power going off is a real change
   *  and hands the app a fresh run state, which redraws this view. */
  async function power(shell: TcApp): Promise<void> {
    await said(shell, "tc49/layout/state/power", { power: "off" });
  }

  it("keeps a half-typed length in the model editor", async () => {
    const shell = await opened();
    await ore(shell);
    await chosen(shell, "arnold-ce68");
    typing(model(shell, "sl-input.length"), "12");

    await power(shell);

    expect(model(shell, "sl-input.length").value).toBe("12");
  });

  it("keeps a car's name and its address", async () => {
    const shell = await opened();
    await ore(shell);
    typing(await car(shell, "name"), "krokodil-");
    typing(await car(shell, "addr"), "37");

    await power(shell);

    expect((await car(shell, "name")).value).toBe("krokodil-");
    expect((await car(shell, "addr")).value).toBe("37");
  });

  it("keeps a train's name", async () => {
    const shell = await opened();
    await ore(shell);
    await tab(shell, "trains");
    typing(part(shell, ".train-editor sl-input.name"), "ore up");

    await power(shell);

    expect(
      (part(shell, ".train-editor sl-input.name") as HTMLInputElement).value,
    ).toBe("ore up");
  });

  /** A refusal is about the field it was typed in. What stands in another
   *  field was not refused and is nobody's to take back. */
  it("is left alone where another field's edit is refused", async () => {
    const shell = await opened();
    await ore(shell);
    typing(await car(shell, "addr"), "37");

    await typed(shell, await car(shell, "name"), "");

    expect(trouble(shell)).toBe("A car needs a name.");
    expect((await car(shell, "name")).value).toBe("arnold-ce68");
    expect((await car(shell, "addr")).value).toBe("37");
  });
});

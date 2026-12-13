/**
 * Composing stock: what the screen holds and every rule over it
 * (`model/stock.ts`, ui/STOCK.md, #393).
 *
 * No DOM. What is under test is the third kind of thing the app has — neither
 * the document nor the DOM (ui/README.md): what a model put in a train goes
 * in as, what a train's length and kind derive to, what holds a thing
 * somebody asked to remove, and why an edit the apps built from waits for power off.
 *
 * The derivations are pinned against `tc49.lib.roster.Train`'s, which is the
 * other implementation of the same three rules: the browser derives a train
 * that has not been saved, and the store derives one that has.
 */

import { describe, expect, it } from "vitest";

import {
  REBUILD_UNHEARD,
  LIGHT_ENGINE,
  powerHeld,
  MIXED,
  keyFor,
  merged,
  Stock,
  trainFunctions,
  trainKind,
  trainLength,
} from "../src/model/stock.js";
import type { CarDoc, ModelDoc, RosterDoc } from "../src/model/store.js";
import { TRAIN_COLOURS, type TrainColour } from "../src/colour.generated.js";

const CATALOGUE: Record<string, ModelDoc> = {
  "arnold-ce68": {
    model: "arnold-ce68",
    kind: "locomotive",
    length: 122,
    functions: { "0": { name: "headlights" } },
  },
  hopper: { model: "hopper", kind: "freight", length: 100 },
  coach: { model: "coach", kind: "passenger", length: 200 },
  van: {
    model: "van",
    kind: "freight",
    length: 90,
    functions: { "3": { name: "vacuum" } },
  },
};

/** The ore train of ADR-0061: a Krokodil with something to say about it, and
 *  three hoppers with nothing. */
const OVAL: RosterDoc = {
  roster: "oval",
  cars: { "krokodil-a": { model: "arnold-ce68", addr: "3" } },
  trains: {
    ore: {
      colour: "orange",
      cars: [
        { car: "krokodil-a" },
        { model: "hopper" },
        { model: "hopper" },
        { model: "hopper" },
      ],
    },
  },
};

/** A fresh screen over a copy, so one test's edits are not the next's. */
function stock(roster: RosterDoc = OVAL): Stock {
  return new Stock(JSON.parse(JSON.stringify(roster)) as RosterDoc, CATALOGUE);
}

const EMPTY: RosterDoc = { roster: "oval", trains: {} };

describe("what a train derives to", () => {
  it("is the sum of every entry, car and model alike", () => {
    expect(trainLength(OVAL.trains.ore!, OVAL, CATALOGUE)).toBe(122 + 100 * 3);
  });

  it("has no length where an entry names something the documents have not", () => {
    const roster: RosterDoc = {
      roster: "oval",
      trains: { ore: { colour: "orange", cars: [{ model: "flat" }] } },
    };
    expect(trainLength(roster.trains.ore!, roster, CATALOGUE)).toBeNull();
  });

  /** Every hauled train has a locomotive, so counting them would make every
   *  train mixed (GLOSSARY.md, **Kind**). */
  it("takes its kind from what it hauls, ignoring locomotives", () => {
    expect(trainKind(OVAL.trains.ore!, OVAL, CATALOGUE)).toBe("freight");
  });

  it("is mixed where it hauls more than one sort", () => {
    const roster: RosterDoc = {
      roster: "oval",
      trains: { mail: { colour: "orange", cars: [{ model: "hopper" }, { model: "coach" }] } },
    };
    expect(trainKind(roster.trains.mail!, roster, CATALOGUE)).toBe(MIXED);
  });

  it("has no kind where it names nothing at all", () => {
    const bare: RosterDoc = { roster: "oval", trains: { new: { colour: "orange", cars: [] } } };
    expect(trainKind(bare.trains.new!, bare, CATALOGUE)).toBeNull();
  });

  it("is a light engine where it hauls nothing", () => {
    const roster: RosterDoc = {
      roster: "oval",
      cars: { "krokodil-a": { model: "arnold-ce68", addr: "3" } },
      trains: { light: { colour: "orange", cars: [{ car: "krokodil-a" }] } },
    };
    expect(trainKind(roster.trains.light!, roster, CATALOGUE)).toBe(
      LIGHT_ENGINE,
    );
  });

  /** In the train's frame: a set with a locomotive at each end has one
   *  headlight to press, not two, and no number is shown. */
  it("collects its functions by name, first entry first and each name once", () => {
    const roster: RosterDoc = {
      roster: "oval",
      cars: {
        a: { model: "arnold-ce68", addr: "3" },
        b: { model: "arnold-ce68", addr: "4" },
      },
      trains: {
        topped: { colour: "orange", cars: [{ car: "a" }, { model: "van" }, { car: "b" }] },
      },
    };
    expect(trainFunctions(roster.trains.topped!, roster, CATALOGUE)).toEqual([
      { name: "headlights", mode: "latching" },
      { name: "vacuum", mode: "latching" },
    ]);
  });

  /** As `Train.functions` does (#1624): an `off` function is skipped before
   *  its name is taken, so a later car's latching one of that name stands. */
  it("leaves out a function that is off", () => {
    const roster: RosterDoc = {
      roster: "oval",
      cars: {
        a: {
          model: "arnold-ce68",
          addr: "3",
          functions: { "0": { name: "headlights", mode: "off" } },
        },
        b: { model: "arnold-ce68", addr: "4" },
      },
      trains: {
        alone: { colour: "orange", cars: [{ car: "a" }] },
        topped: { colour: "orange", cars: [{ car: "a" }, { model: "van" }, { car: "b" }] },
      },
    };
    expect(trainFunctions(roster.trains.alone!, roster, CATALOGUE)).toEqual([]);
    expect(trainFunctions(roster.trains.topped!, roster, CATALOGUE)).toEqual([
      { name: "vacuum", mode: "latching" },
      { name: "headlights", mode: "latching" },
    ]);
  });
});

describe("making up a train", () => {
  it("starts with a name and nothing in it", () => {
    const screen = stock(EMPTY);
    expect(screen.addTrain("ore")).toBeNull();
    expect(screen.roster.trains.ore).toEqual({ colour: "orange", cars: [] });
    expect(screen.edits).toBe(true);
  });

  it("takes a name of any characters, and refuses a second train of one name", () => {
    const screen = stock();
    expect(screen.addTrain("S 1/S 2")).toBeNull();
    expect(screen.addTrain("ore")).toBe("There is already a train 'ore'.");
    expect(Object.keys(screen.roster.trains)).toEqual(["ore", "S 1/S 2"]);
  });

  it("adds a model entry as an anonymous item", () => {
    const screen = stock(EMPTY);
    screen.addTrain("ore");
    screen.append("ore", { model: "hopper" });
    expect(screen.roster.trains.ore!.cars).toEqual([{ model: "hopper" }]);
  });

  it("is New train, then New train (2), with nothing in it", () => {
    const screen = stock(EMPTY);
    expect(screen.newTrain()).toBe("New train");
    expect(screen.newTrain()).toBe("New train (2)");
    expect(screen.roster.trains["New train (2)"]).toEqual({
      colour: "purple",
      cars: [],
    });
  });

  /** A train New train named takes its first locomotive's name as that
   *  locomotive goes in, in the same edit (#1005). */
  it("names a new train after the first locomotive put in it", () => {
    const screen = stock();
    const loco = screen.newCar("arnold-ce68")!;
    const made = screen.newTrain();
    screen.append(made, { model: "hopper" });
    expect(screen.trainNow(made)).toBe("New train");
    const unsaved = screen.unsaved;
    expect(screen.append(made, { car: loco })).toBeNull();
    expect(screen.unsaved).toBe(unsaved + 1);
    expect(screen.trainNow(made)).toBe(loco);
    expect(Object.keys(screen.roster.trains)).toEqual(["ore", loco]);
    expect(screen.roster.trains[loco]!.cars).toEqual([
      { model: "hopper" },
      { car: loco },
    ]);
  });

  it("adds (2) where another train has the locomotive's name", () => {
    const screen = stock();
    const loco = screen.newCar("arnold-ce68")!;
    screen.addTrain(loco);
    const made = screen.newTrain();
    screen.append(made, { car: loco });
    expect(screen.trainNow(made)).toBe(`${loco} (2)`);
  });

  it("keeps a name typed by hand when a locomotive goes in", () => {
    const screen = stock();
    const loco = screen.newCar("arnold-ce68")!;
    screen.renameTrain(screen.newTrain(), "Gotthard");
    expect(screen.append("Gotthard", { car: loco })).toBeNull();
    expect(screen.trainNow("Gotthard")).toBe("Gotthard");
    expect(Object.keys(screen.roster.trains)).toEqual(["ore", "Gotthard"]);
  });

  /** One item cannot stand in a train twice. */
  it("refuses a car the train already has", () => {
    const screen = stock();
    expect(screen.append("ore", { car: "krokodil-a" })).toBe(
      "krokodil-a is already in ore. One item cannot stand in a train twice.",
    );
    expect(screen.roster.trains.ore!.cars).toHaveLength(4);
    expect(screen.edits).toBe(false);
  });

  /** A car stands in at most one train (#1067). */
  it("refuses a car another train has, in the car editor's words", () => {
    const screen = stock();
    screen.addTrain("light");
    expect(screen.append("light", { car: "krokodil-a" })).toBe(
      "krokodil-a is in ore. Take it out of that train first.",
    );
    expect(screen.roster.trains.light!.cars).toEqual([]);
  });

  it("moves an entry to where it is dropped", () => {
    const screen = stock();
    screen.moveEntry("ore", 0, 3);
    expect(
      screen.roster.trains.ore!.cars!.map((one) => one.car ?? one.model),
    ).toEqual(["hopper", "hopper", "hopper", "krokodil-a"]);
    screen.moveEntry("ore", 3, 0);
    expect(screen.roster.trains.ore!.cars![0]).toEqual({ car: "krokodil-a" });
  });

  it("sets a priority, takes it off when emptied, and refuses one that is none", () => {
    const screen = stock();
    expect(screen.trainPriority("ore", "2")).toBeNull();
    expect(screen.roster.trains.ore!.priority).toBe(2);
    expect(screen.trainPriority("ore", "0")).toBe(
      "'0' is not a priority. Use a whole number: 1 is highest.",
    );
    expect(screen.trainPriority("ore", "")).toBeNull();
    expect(screen.roster.trains.ore!.priority).toBeUndefined();
  });

  it("turns an item round, and back by taking the key off", () => {
    const screen = stock();
    screen.turn("ore", 0);
    expect(screen.roster.trains.ore!.cars![0]).toEqual({
      car: "krokodil-a",
      orientation: "reverse",
    });
    screen.turn("ore", 0);
    expect(screen.roster.trains.ore!.cars![0]).toEqual({ car: "krokodil-a" });
  });

  /** The store refuses an empty `cars` list, so the screen refuses the save
   *  first and the words name the row to go and fill (#412). */
  it("stops the save while a train has nothing in it, and names the train", () => {
    const screen = stock(EMPTY);
    screen.addTrain("ore");
    expect(screen.stopsSaving()).toBe(
      "train 'ore' has nothing in it — press Add to put a car or a model in it, or unmake it",
    );
    expect(screen.edits).toBe(true);
    screen.append("ore", { model: "hopper" });
    expect(screen.stopsSaving()).toBeNull();
  });

  /** The same rule from a **hand-edited file**, which is a supported way to
   *  work: a train naming no `cars` at all is the same train with
   *  nothing in it, and the store refuses it in the same words as an empty
   *  `cars` list (`lib/stock.py`, *names no cars*). Composing cannot make it
   *  — `addTrain` writes an empty list — so the guard reads the shape rather
   *  than the key, and the words stay the screen's about the row (#447). */
  it("stops the save for a train naming no cars", () => {
    const words =
      "train 'goods' has nothing in it — press Add to put a car or a model in it, or unmake it";
    expect(stock({ roster: "oval", trains: { goods: { colour: "orange" } } }).stopsSaving()).toBe(
      words,
    );
    expect(
      stock({ roster: "oval", trains: { goods: { colour: "orange", cars: [] } } }).stopsSaving(),
    ).toBe(words);
  });

  it("stops nothing where every train has something in it", () => {
    expect(stock().stopsSaving()).toBeNull();
    expect(stock(EMPTY).stopsSaving()).toBeNull();
  });

  it("unmakes a rake without taking its cars off the roster", () => {
    const screen = stock();
    screen.removeTrain("ore");
    expect(screen.roster.trains).toEqual({});
    expect(screen.roster.cars).toEqual({
      "krokodil-a": { model: "arnold-ce68", addr: "3" },
    });
  });
});

/** A train's colour is what its route wears on the panel: one of a fixed
 *  list, and New train gives the one the fewest trains have (#1411). */
describe("a train's colour", () => {
  /** A roster of one train in each colour given, named after it. */
  function wearing(...colours: TrainColour[]): RosterDoc {
    return {
      roster: "oval",
      trains: Object.fromEntries(
        colours.map((colour) => [colour, { colour, cars: [{ model: "hopper" }] }]),
      ),
    };
  }

  function made(screen: Stock): TrainColour {
    const name = screen.newTrain();
    return screen.roster.trains[name]!.colour;
  }

  it("is orange for New train in an empty roster", () => {
    expect(made(stock(EMPTY))).toBe("orange");
  });

  it("is the one colour no train has", () => {
    const others = TRAIN_COLOURS.filter((colour) => colour !== "teal");
    expect(made(stock(wearing(...others)))).toBe("teal");
  });

  it("is the first in the list where every colour is used once", () => {
    expect(made(stock(wearing(...TRAIN_COLOURS)))).toBe("orange");
  });

  it("is the first of those the fewest trains have", () => {
    expect(made(stock(wearing("orange", "orange", "purple")))).toBe("brown");
  });

  it("is on the train's row", () => {
    const screen = stock(wearing("navy"));
    expect(screen.trains().map((row) => row.colour)).toEqual(["navy"]);
  });

  it("is changed to another on the list", () => {
    const screen = stock(wearing("navy"));
    expect(screen.trainColour("navy", "gold")).toBeNull();
    expect(screen.roster.trains.navy!.colour).toBe("gold");
    expect(screen.edits).toBe(true);
  });

  it("refuses a name off the list, and changes nothing", () => {
    const screen = stock(wearing("navy"));
    expect(screen.trainColour("navy", "red")).toBe(
      "'red' is not a train colour. Use one of orange, purple, brown, pink," +
        " olive, teal, navy, magenta, gold, maroon.",
    );
    expect(screen.roster.trains.navy!.colour).toBe("navy");
    expect(screen.edits).toBe(false);
  });
});

/** A model put in a train goes in as a model entry where it has no decoder,
 *  and as a car where it has one: an address belongs to one item (#980). */
describe("a model put in a train", () => {
  it("goes in as a model entry where it has no decoder", () => {
    const screen = stock();
    expect(screen.addModel("ore", "hopper")).toEqual({ as: "model" });
    expect(screen.roster.trains.ore!.cars!.at(-1)).toEqual({ model: "hopper" });
  });

  it("makes a car of a decoder model the railroad has none of to spare", () => {
    const screen = stock();
    expect(screen.addModel("ore", "arnold-ce68")).toEqual({
      as: "made",
      car: "arnold-ce68",
    });
    expect(screen.roster.cars!["arnold-ce68"]).toEqual({
      model: "arnold-ce68",
    });
    expect(screen.roster.trains.ore!.cars!.at(-1)).toEqual({
      car: "arnold-ce68",
    });
  });

  it("puts in the one car of it the railroad has", () => {
    const screen = stock(EMPTY);
    screen.addTrain("light");
    screen.newCar("arnold-ce68");
    expect(screen.addModel("light", "arnold-ce68")).toEqual({
      as: "only",
      car: "arnold-ce68",
    });
    expect(screen.roster.trains.light!.cars).toEqual([{ car: "arnold-ce68" }]);
  });

  /** "Such" is a car the train does not already hold: one in the train and
   *  one free is one choice, not two (#980). */
  it("puts in the one car of it the train does not already hold", () => {
    const screen = stock();
    screen.newCar("arnold-ce68");
    expect(screen.addModel("ore", "arnold-ce68")).toEqual({
      as: "only",
      car: "arnold-ce68",
    });
    expect(screen.roster.trains.ore!.cars!.at(-1)).toEqual({
      car: "arnold-ce68",
    });
  });

  it("puts in nothing yet where there are several, and lists them", () => {
    const screen = stock();
    screen.newCar("arnold-ce68");
    screen.newCar("arnold-ce68");
    expect(screen.addModel("ore", "arnold-ce68")).toEqual({ as: "which" });
    expect(screen.roster.trains.ore!.cars).toHaveLength(4);
    expect(screen.carsOf("ore", "arnold-ce68")).toEqual([
      { car: "arnold-ce68", inTrain: false, elsewhere: null },
      { car: "arnold-ce68 (2)", inTrain: false, elsewhere: null },
      { car: "krokodil-a", inTrain: true, elsewhere: null },
    ]);
  });

  /** A named car is one there is something to say about (ADR-0061):
   *  pressing its model does not put in a different car (#1592). */
  it("puts in nothing yet where a model without a decoder has a car in no train", () => {
    const screen = stock();
    screen.newCar("hopper");
    expect(screen.addModel("ore", "hopper")).toEqual({ as: "which" });
    expect(screen.roster.trains.ore!.cars).toHaveLength(4);
  });

  it("puts in a model entry where every car of a model without a decoder is in another train", () => {
    const screen = stock();
    screen.addTrain("light");
    const car = screen.newCar("hopper")!;
    screen.append("light", { car });
    expect(screen.addModel("ore", "hopper")).toEqual({ as: "model" });
    expect(screen.roster.trains.ore!.cars!.at(-1)).toEqual({ model: "hopper" });
  });

  /** A car stands in at most one train (#1067): the railroad's only
   *  Krokodil is the ore train's, and a second car of it would be a
   *  locomotive nobody owns. */
  it("puts in nothing where its only car is in another train, and names it", () => {
    const screen = stock();
    screen.addTrain("light");
    const cars = Object.keys(screen.roster.cars!);
    expect(screen.addModel("light", "arnold-ce68")).toEqual({
      as: "taken",
      car: "krokodil-a",
      train: "ore",
    });
    expect(screen.roster.trains.light!.cars).toEqual([]);
    expect(Object.keys(screen.roster.cars!)).toEqual(cars);
  });

  /** Taken only where every car of the model is in another train (#1077):
   *  one Krokodil is light's own, so doubling it makes a new car. */
  it("makes a car where one of it is in this train and the other in another", () => {
    const screen = stock();
    screen.addTrain("light");
    screen.newCar("arnold-ce68");
    screen.addModel("light", "arnold-ce68");
    const added = screen.addModel("light", "arnold-ce68");
    expect(added).toEqual({ as: "made", car: expect.any(String) });
    const car = (added as { car: string }).car;
    expect(car).not.toBe("arnold-ce68");
    expect(screen.roster.cars![car]!.model).toBe("arnold-ce68");
    expect(screen.roster.trains.light!.cars).toEqual([
      { car: "arnold-ce68" },
      { car },
    ]);
  });

  it("passes over a car another train holds", () => {
    const screen = stock();
    screen.addTrain("light");
    screen.newCar("arnold-ce68");
    expect(screen.addModel("light", "arnold-ce68")).toEqual({
      as: "only",
      car: "arnold-ce68",
    });
    expect(screen.carsOf("light", "arnold-ce68")).toEqual([
      { car: "arnold-ce68", inTrain: true, elsewhere: null },
      { car: "krokodil-a", inTrain: false, elsewhere: "ore" },
    ]);
  });
});

describe("filling in a camera", () => {
  it("sets a car's camera, trimmed", () => {
    const screen = stock();
    expect(screen.carCamera("krokodil-a", " http://cam-1/media/?action=stream ")).toBeNull();
    expect(screen.roster.cars!["krokodil-a"]).toEqual({
      model: "arnold-ce68",
      addr: "3",
      camera: "http://cam-1/media/?action=stream",
    });
    expect(screen.edits).toBe(true);
  });

  it("clears a camera without taking the car off the roster", () => {
    const screen = stock({
      ...OVAL,
      cars: {
        "krokodil-a": {
          model: "arnold-ce68",
          addr: "3",
          camera: "http://192.0.2.58/media/?action=stream",
        },
      },
    });
    expect(screen.carCamera("krokodil-a", "  ")).toBeNull();
    expect(screen.roster.cars!["krokodil-a"]).toEqual({
      model: "arnold-ce68",
      addr: "3",
    });
  });

  /** The rules and words of `lib/stock.py`, which a save would refuse it
   *  with. */
  it.each([
    "http://192.0.2.58/media/?action=stream",
    "http://cam:8080/?action=stream",
    "http://cam/",
    "http://[fe80::1]:8080/",
  ])("takes %j as written", (typed) => {
    const screen = stock();
    expect(screen.carCamera("krokodil-a", typed)).toBeNull();
    expect(screen.roster.cars!["krokodil-a"]!.camera).toBe(typed);
  });

  it.each([
    ["cam", "it must start http://"],
    ["cam.local:8080", "it must start http://"],
    ["https://cam/", "it must start http://"],
    ["rtsp://cam/", "it must start http://"],
    ["http://admin@cam/", "leave the login out: the camera app has it"],
    ["http://a:b@cam/", "leave the login out: the camera app has it"],
    ["http:///x", "it names no host"],
    ["http://cam:0/", "its port must be 1–65535"],
    ["http://cam:99999/", "its port must be 1–65535"],
    ["http://cam:x/", "its port must be 1–65535"],
    ["http://cam/#x", "leave out the # and what follows it"],
    ["http://ca m/", "it holds whitespace"],
    ["http://cam\x1f/", "it holds whitespace"],
    ["http://[x]/", "it is not a URL"],
    ["http://ca[m]/", "it is not a URL"],
    ["http://[]/", "it is not a URL"],
    ["http://[::1/", "it is not a URL"],
  ])("refuses %j: %s", (typed, why) => {
    const screen = stock();
    expect(screen.carCamera("krokodil-a", typed)).toBe(
      `'${typed}' is not the URL of a camera's stream — ${why}`,
    );
    expect(screen.roster.cars!["krokodil-a"]).toEqual({
      model: "arnold-ce68",
      addr: "3",
    });
    expect(screen.edits).toBe(false);
  });

  /** One camera rides in one car: two naming it would put one picture on two
   *  trains. The store refuses it; this says which car has it. */
  it("refuses a camera another car already carries, and names it", () => {
    const screen = stock({
      ...OVAL,
      cars: {
        "krokodil-a": { model: "arnold-ce68", addr: "3", camera: "http://cam-1/media/?action=stream" },
        "van-1": { model: "van" },
      },
    });
    expect(screen.carCamera("van-1", "http://cam-1/media/?action=stream")).toBe(
      "car 'krokodil-a' already carries camera 'http://cam-1/media/?action=stream'",
    );
    expect(screen.roster.cars!["van-1"]).toEqual({ model: "van" });
    expect(screen.carCamera("krokodil-a", "http://cam-1/media/?action=stream")).toBeNull();
  });
});

describe("a car of one's own", () => {
  it("can stand in no train at all", () => {
    const screen = stock(EMPTY);
    screen.addTrain("ore");
    screen.addModel("ore", "arnold-ce68");
    screen.removeTrain("ore");
    expect(screen.cars().map((car) => car.name)).toEqual(["arnold-ce68"]);
  });

  it("is renamed everywhere a train names it", () => {
    const screen = stock();
    expect(screen.renameCar("krokodil-a", "krokodil")).toBeNull();
    expect(Object.keys(screen.roster.cars!)).toEqual(["krokodil"]);
    expect(screen.roster.trains.ore!.cars![0]).toEqual({ car: "krokodil" });
  });

  it("draws its model's length until it corrects one", () => {
    const screen = stock();
    expect(screen.cars()[0]).toMatchObject({ length: 122, own: false });
    expect(screen.carLength("krokodil-a", 130)).toBeNull();
    expect(screen.cars()[0]).toMatchObject({ length: 130, own: true });
    expect(screen.carLength("krokodil-a", null)).toBeNull();
    expect(screen.cars()[0]).toMatchObject({ length: 122, own: false });
  });

  it("refuses a length that is not a positive whole number of millimetres", () => {
    const screen = stock();
    expect(screen.carLength("krokodil-a", 0)).toMatch("positive whole number");
  });

  it("refuses a name another car has, in the editor's words", () => {
    const screen = stock();
    screen.newCar("hopper");
    expect(screen.renameCar("hopper", "krokodil-a")).toBe(
      "There is already a car 'krokodil-a'.",
    );
  });

  /** A DCC address is 1 to 10239, the long addresses' top; anything else is
   *  no address a decoder can be programmed with (#979). */
  it("refuses an address that is no DCC address, and changes nothing", () => {
    const screen = stock();
    const refused = "'abc' is not a DCC address. Use a number from 1 to 10239.";
    expect(screen.carAddress("krokodil-a", "abc")).toBe(refused);
    expect(screen.carAddress("krokodil-a", "0")).toMatch(
      "'0' is not a DCC address",
    );
    expect(screen.carAddress("krokodil-a", "10240")).toMatch(
      "'10240' is not a DCC address",
    );
    expect(screen.roster.cars!["krokodil-a"]!.addr).toBe("3");
    expect(screen.edits).toBe(false);
  });

  it("refuses an address another car has, naming that car", () => {
    const screen = stock();
    const name = screen.newCar("arnold-ce68")!;
    expect(screen.carAddress(name, "3")).toBe(
      "Car krokodil-a already has address 3.",
    );
    expect(screen.carAddress(name, "10239")).toBeNull();
    expect(screen.roster.cars![name]!.addr).toBe("10239");
  });

  it("writes its own notes, and takes the key off where they are emptied", () => {
    const screen = stock();
    screen.carNotes("krokodil-a", "repainted");
    expect(screen.roster.cars!["krokodil-a"]!.notes).toBe("repainted");
    expect(screen.cars()[0]).toMatchObject({ notes: "repainted" });
    screen.carNotes("krokodil-a", "");
    expect("notes" in screen.roster.cars!["krokodil-a"]!).toBe(false);
  });

  it("draws what the editor shows of it: its model's decoder, notes and the trains holding it", () => {
    const screen = stock();
    expect(screen.cars()[0]).toMatchObject({
      decoder: true,
      modelLength: 122,
      modelNotes: null,
      notes: null,
      ownFunctions: false,
      trains: ["ore"],
    });
  });
});

/** A car whose decoder is not its model's: the model's functions copied onto
 *  it as rows to edit, and taken off again to read the model's (#979). */
describe("a car's own functions", () => {
  it("starts as a copy of the model's, written on the car", () => {
    const screen = stock();
    screen.ownFunctions("krokodil-a");
    expect(screen.functionRows({ car: "krokodil-a" })).toEqual([
      { number: "0", name: "headlights", mode: "latching" },
    ]);
    expect(screen.roster.cars!["krokodil-a"]!.functions).toEqual({
      "0": { name: "headlights" },
    });
    expect(screen.cars()[0]!.ownFunctions).toBe(true);
  });

  it("is edited as the model's rows are, and leaves the model alone", () => {
    const screen = stock();
    const krokodil = { car: "krokodil-a" };
    screen.ownFunctions("krokodil-a");
    screen.addFunction(krokodil);
    screen.functionName(krokodil, 1, "Horn");
    screen.functionMode(krokodil, 1, "momentary");
    expect(screen.roster.cars!["krokodil-a"]!.functions).toEqual({
      "0": { name: "headlights" },
      "1": { name: "Horn", mode: "momentary" },
    });
    expect(screen.model("arnold-ce68")!.functions).toEqual({
      "0": { name: "headlights" },
    });
    expect(screen.corrections).toEqual([]);
  });

  it("stops Save while one of its rows has no name", () => {
    const screen = stock();
    screen.ownFunctions("krokodil-a");
    screen.addFunction({ car: "krokodil-a" });
    expect(screen.stopsSaving()).toBe("F1 needs a name.");
  });

  it("goes with Use the model's functions again", () => {
    const screen = stock();
    screen.ownFunctions("krokodil-a");
    screen.addFunction({ car: "krokodil-a" });
    screen.modelFunctions("krokodil-a");
    expect("functions" in screen.roster.cars!["krokodil-a"]!).toBe(false);
    expect(screen.stopsSaving()).toBeNull();
    expect(screen.functionRows({ car: "krokodil-a" })).toEqual([]);
  });

  it("follows the car through a rename", () => {
    const screen = stock();
    screen.ownFunctions("krokodil-a");
    screen.addFunction({ car: "krokodil-a" });
    screen.renameCar("krokodil-a", "krokodil");
    expect(screen.stopsSaving()).toBe("F1 needs a name.");
    expect(screen.functionRows({ car: "krokodil" })).toHaveLength(2);
  });
});

/**
 * What a car says over its model, and what counts as saying it.
 *
 * The two bindings have to agree, `tc49.lib.stock._car` being the other one:
 * it branches on the key being written, so a car that wrote `functions:` with
 * a YAML null is a correction typed wrong and the store refuses the whole
 * document. A browser that read that null as "nothing said" would draw a
 * train off the product's functions and hand the store a roster it will not
 * take.
 */
describe("a car merged onto its model", () => {
  it("inherits what it says nothing about", () => {
    expect(merged({ model: "van" }, CATALOGUE)).toEqual({
      model: "van",
      kind: "freight",
      length: 90,
      addr: null,
      functions: { "3": { name: "vacuum" } },
    });
  });

  it("takes what it corrects", () => {
    expect(
      merged({ model: "van", kind: "special", length: 95 }, CATALOGUE),
    ).toMatchObject({
      kind: "special",
      length: 95,
    });
  });

  /** A null the store refuses reaches no fallback: what is written is the
   *  correction, whatever was written. The cast is the point — the shape is
   *  one no document may have, and it arrives from a file all the same. */
  it("does not read a written null as nothing said", () => {
    const wrong = { model: "van", functions: null } as unknown as CarDoc;
    expect(merged(wrong, CATALOGUE)!.functions).toBeNull();
  });

  /** An item with no decoder has no address rather than its product's, which
   *  is `spec.get("addr")` at the other end. */
  it("has no address of its own until one is programmed", () => {
    expect(merged({ model: "van" }, CATALOGUE)!.addr).toBeNull();
    expect(merged({ model: "van", addr: "7" }, CATALOGUE)!.addr).toBe("7");
  });

  it("is nothing at all where the catalogue has no such model", () => {
    expect(merged({ model: "nothing-like-it" }, CATALOGUE)).toBeNull();
  });
});

describe("a refusal names what holds the thing", () => {
  it("keeps a car a train is made of, and says which train", () => {
    const screen = stock();
    expect(screen.removeCar("krokodil-a")).toBe(
      "car 'krokodil-a' is held by train 'ore'",
    );
    expect(screen.roster.cars!["krokodil-a"]).toBeDefined();
  });

  it("removes a car no train is made of", () => {
    const screen = stock();
    screen.removeTrain("ore");
    expect(screen.removeCar("krokodil-a")).toBeNull();
    expect(screen.roster.cars).toEqual({});
  });

  /** A model is held by a car that is one and by an entry that names it, and
   *  the row says both — the catalogue has no delete verb, so what holds a
   *  model is read rather than run into. */
  it("says what names a model: the cars that are one, then the trains", () => {
    const screen = stock();
    const rows = Object.fromEntries(
      screen.modelRows().map((row) => [row.model, row.holders]),
    );
    expect(rows["arnold-ce68"]).toEqual(["car 'krokodil-a'"]);
    expect(rows["hopper"]).toEqual(["train 'ore'"]);
    expect(rows["coach"]).toEqual([]);
  });
});

/**
 * An edit to a field the apps built from waits for power off (ADR-0071,
 * decision 5; ui/STOCK.md#edits-that-wait-for-power-off): with power on the
 * run moves trains by what `layout` and the dispatcher read at build, and only
 * a build with power off can bring them the edit. Placed trains no longer
 * hold it. An item made on this page and not yet saved is none of theirs.
 */
describe("edits that wait for power off", () => {
  const WORDS = "track power is on — turn it off to change this";
  const UNHEARD =
    "the layout has not said whether the track has power, so this cannot be changed";

  /** The ore train with a van of its own functions, as a saved roster. */
  const HELD: RosterDoc = {
    roster: "oval",
    cars: {
      "krokodil-a": { model: "arnold-ce68", addr: "3" },
      "van-1": { model: "van", addr: "5", functions: { "3": { name: "vacuum" } } },
      "spare-1": { model: "arnold-ce68", addr: "9" },
    },
    trains: {
      ore: {
        colour: "orange",
        cars: [
          { car: "krokodil-a" },
          { model: "hopper" },
          { car: "van-1" },
          { model: "arnold-ce68" },
        ],
        priority: 2,
      },
    },
  };

  /** Every guarded edit of step 2, each on an item the store holds, and what
   *  it answers. */
  const EDITS: [string, (one: Stock) => unknown][] = [
    ["carLength", (one) => one.carLength("krokodil-a", 130)],
    ["modelLength", (one) => one.modelLength("hopper", 110)],
    ["setModelMotion", (one) => one.setModelMotion("arnold-ce68", "acceleration", 20)],
    ["carMotion", (one) => one.carMotion("krokodil-a", "max_speed", 120)],
    ["carAddress", (one) => one.carAddress("krokodil-a", "7")],
    ["turn", (one) => one.turn("ore", 1)],
    ["append", (one) => one.append("ore", { car: "spare-1" })],
    ["addModel", (one) => one.addModel("ore", "coach")],
    ["carFor", (one) => one.carFor("ore", 3)],
    ["removeEntry", (one) => one.removeEntry("ore", 1)],
    ["moveEntry", (one) => one.moveEntry("ore", 0, 2)],
    ["trainPriority", (one) => one.trainPriority("ore", "1")],
    ["modelDecoder", (one) => one.modelDecoder("hopper", true)],
    ["ownFunctions", (one) => one.ownFunctions("krokodil-a")],
    ["modelFunctions", (one) => one.modelFunctions("van-1")],
    ["addFunction", (one) => one.addFunction("arnold-ce68")],
    ["removeFunction", (one) => one.removeFunction({ car: "van-1" }, 0)],
    ["functionNumber", (one) => one.functionNumber("arnold-ce68", 0, "4")],
    ["functionName", (one) => one.functionName({ car: "van-1" }, 0, "brake")],
    ["functionMode", (one) => one.functionMode("arnold-ce68", 0, "momentary")],
  ];

  /** What each answers while held: the words, what it answers when it makes
   *  nothing, or nothing at all. */
  const ANSWERS: Record<string, unknown> = {
    carLength: WORDS,
    modelLength: WORDS,
    setModelMotion: WORDS,
    carMotion: WORDS,
    carAddress: WORDS,
    append: WORDS,
    trainPriority: WORDS,
    functionNumber: WORDS,
    addModel: { as: "nothing" },
    carFor: null,
  };

  function held(power: "on" | "draining" | "off" | null, heard = true): Stock {
    const screen = stock(HELD);
    screen.setPower(power, heard);
    return screen;
  }

  it.each(EDITS)(
    "%s leaves the roster and the model as they were while power is on",
    (name, edit) => {
      for (const power of ["on", "draining"] as const) {
        const screen = held(power);
        const roster = JSON.stringify(screen.roster);
        const catalogue = JSON.stringify(screen.catalogue);
        expect(edit(screen)).toEqual(ANSWERS[name]);
        expect(JSON.stringify(screen.roster)).toBe(roster);
        expect(JSON.stringify(screen.catalogue)).toBe(catalogue);
        expect(screen.edits).toBe(false);
        expect(screen.rebuildEdits).toBe(false);
      }
    },
  );

  it.each(EDITS)(
    "%s is refused in its own words while the row is not heard",
    (name, edit) => {
      const screen = held("off", false);
      const roster = JSON.stringify(screen.roster);
      const answer = ANSWERS[name] === WORDS ? UNHEARD : ANSWERS[name];
      expect(edit(screen)).toEqual(answer);
      expect(JSON.stringify(screen.roster)).toBe(roster);
      expect(screen.edits).toBe(false);
    },
  );

  /** A train placed with power off holds nothing: the save names the railroad
   *  again and the rebuild keeps it where it still fits. */
  it.each(EDITS)(
    "%s is made with power off, or with no session, and is a rebuild edit",
    (_name, edit) => {
      for (const power of ["off", null] as const) {
        const screen = held(power);
        edit(screen);
        expect(screen.edits).toBe(true);
        expect(screen.rebuildEdits).toBe(true);
      }
    },
  );

  it("marks every covered row held, in the words for why", () => {
    const on = held("on");
    expect(on.cars().every((row) => row.held === WORDS)).toBe(true);
    expect(on.modelRows().every((row) => row.held === WORDS)).toBe(true);
    expect(on.trains().every((row) => row.held === WORDS)).toBe(true);
    const unheard = held(null, false);
    expect(unheard.cars().every((row) => row.held === UNHEARD)).toBe(true);
    const off = held("off");
    expect(off.cars().every((row) => row.held === null)).toBe(true);
    expect(off.trains().every((row) => row.held === null)).toBe(true);
  });

  it("answers why, whatever power last read", () => {
    expect(powerHeld(null, false)).toBe(UNHEARD);
    expect(powerHeld("off", false)).toBe(UNHEARD);
    expect(powerHeld("on", false)).toBe(WORDS);
    expect(powerHeld("draining", false)).toBe(WORDS);
    expect(powerHeld(null)).toBeNull();
  });

  /** A train made up during a run is placed once saved, the apps reading it
   *  for a train they have not got (ADR-0092). */
  it("lets a train made here be composed with power on, of new and existing cars", () => {
    const screen = held("on");
    const train = "mail";
    expect(screen.addTrain(train)).toBeNull();
    const made = screen.newCar("coach")!;
    expect(screen.append(train, { car: "spare-1" })).toBeNull();
    expect(screen.append(train, { car: made })).toBeNull();
    expect(screen.addModel(train, "hopper")).toEqual({ as: "model" });
    screen.turn(train, 0);
    screen.moveEntry(train, 2, 0);
    screen.removeEntry(train, 1);
    expect(screen.trainPriority(train, "3")).toBeNull();
    expect(screen.carAddress(made, "12")).toBeNull();
    expect(screen.carLength(made, 210)).toBeNull();
    expect(screen.roster.trains[train]).toEqual({
      colour: "purple",
      cars: [{ model: "hopper" }, { car: made }],
      priority: 3,
    });
    expect(screen.roster.cars![made]).toEqual({
      model: "coach",
      addr: "12",
      length: 210,
    });
    expect(screen.trains().find((row) => row.train === train)!.held).toBeNull();
    expect(screen.cars().find((row) => row.name === made)!.held).toBeNull();
    expect(screen.rebuildEdits).toBe(false);
    expect(screen.waitsForPower("on")).toBeNull();
  });

  it("follows a train and a car made here through a rename", () => {
    const screen = held("on");
    const made = screen.newCar("coach")!;
    screen.renameCar(made, "coach-1");
    expect(screen.carAddress("coach-1", "12")).toBeNull();
    screen.addTrain("mail");
    screen.renameTrain("mail", "post");
    expect(screen.append("post", { car: "coach-1" })).toBeNull();
  });

  it("covers what was made here once a roster naming it is kept", () => {
    const screen = held("off");
    const train = screen.newTrain();
    const made = screen.newCar("coach")!;
    screen.append(train, { car: made });
    const written = screen.roster;
    screen.addTrain("later");
    screen.kept(written);
    screen.setPower("on");
    expect(screen.carAddress(made, "12")).toBe(WORDS);
    expect(screen.append(train, { model: "hopper" })).toBe(WORDS);
    expect(screen.append("later", { model: "hopper" })).toBeNull();
  });

  /** A model made here is no product a train the apps built is made of. */
  it("lets a model made here take its length, decoder and functions with power on", () => {
    const screen = held("on");
    const made = screen.newModel();
    expect(screen.modelLength(made, 230)).toBeNull();
    screen.modelDecoder(made, true);
    screen.addFunction(made);
    expect(screen.functionNumber(made, 1, "5")).toBeNull();
    expect(screen.model(made)).toMatchObject({ length: 230, decoder: true });
    expect(screen.functionRows(made).map((row) => row.number)).toEqual([
      "0",
      "5",
    ]);
    expect(screen.rebuildEdits).toBe(false);
  });

  /** No running program reads a train's colour, so it is written with power
   *  on, where a priority is held (#1411). */
  it("writes a train's colour with power on, and it is no rebuild edit", () => {
    const screen = held("on");
    expect(screen.trainPriority("ore", "1")).toBe(WORDS);
    expect(screen.trainColour("ore", "teal")).toBeNull();
    expect(screen.roster.trains.ore!.colour).toBe("teal");
    expect(screen.edits).toBe(true);
    expect(screen.rebuildEdits).toBe(false);
    expect(screen.waitsForPower("on")).toBeNull();
  });

  /** Nothing an app drives by: names, kinds, notes, photos and cameras. */
  it("leaves every other edit open with power on, and none is a rebuild edit", () => {
    const screen = held("on");
    expect(screen.renameCar("krokodil-a", "krokodil-b")).toBeNull();
    expect(screen.renameModel("hopper", "Hopper")).toBeNull();
    screen.modelKind("coach", "special");
    screen.modelNotes("coach", "green");
    screen.carNotes("van-1", "dented");
    expect(screen.carCamera("van-1", "http://cam-1/")).toBeNull();
    screen.setPhoto("coach", { jpeg: new Uint8Array([1]), shown: "data:," });
    expect(screen.edits).toBe(true);
    expect(screen.rebuildEdits).toBe(false);
    expect(screen.waitsForPower("on")).toBeNull();
  });
});

/** An edit the apps built from waits for power off to be saved, and the
 *  roster records that it holds one until the store takes it (ADR-0071,
 *  decision 6). */
describe("a rebuild edit in the roster", () => {
  const WAITS =
    "an edit needs the railroad loaded again — turn track power off to save";

  it("is recorded by a car's length, set or taken off, and cleared by kept", () => {
    const screen = stock();
    expect(screen.carLength("krokodil-a", 130)).toBeNull();
    expect(screen.rebuildEdits).toBe(true);
    screen.kept(screen.roster);
    expect(screen.rebuildEdits).toBe(false);
    expect(screen.carLength("krokodil-a", null)).toBeNull();
    expect(screen.rebuildEdits).toBe(true);
  });

  it("is recorded by a model's length", () => {
    const screen = stock();
    screen.modelLength("hopper", 110);
    expect(screen.rebuildEdits).toBe(true);
  });

  /** A corrected model is written on the roster's Save, so it is an edit the
   *  page holds like any other (#718). */
  it("marks the roster as holding edits for a model's length", () => {
    const screen = stock();
    screen.modelLength("hopper", 110);
    expect(screen.edits).toBe(true);
    expect(screen.corrections).toEqual([
      { ...screen.catalogue["hopper"]!, length: 110 },
    ]);
  });

  it("holds one correction per model, with the latest length", () => {
    const screen = stock();
    screen.modelLength("hopper", 110);
    screen.modelLength("hopper", 120);
    expect(
      screen.corrections.map((model) => [model.model, model.length]),
    ).toEqual([["hopper", 120]]);
  });

  it("drops a correction once it is written, and keeps the roster's edits", () => {
    const screen = stock();
    screen.modelLength("hopper", 110);
    screen.landed(screen.corrections[0]!);
    expect(screen.corrections).toEqual([]);
    expect(screen.edits).toBe(true);
  });

  /** A length typed while the older one is being written is still to write. */
  it("keeps a correction made again while the older one was written", () => {
    const screen = stock();
    screen.modelLength("hopper", 110);
    const writing = screen.corrections[0]!;
    screen.modelLength("hopper", 120);
    screen.landed(writing);
    expect(screen.corrections.map((model) => model.length)).toEqual([120]);
  });

  it("is clear once each correction has landed and the roster is kept", () => {
    const screen = stock();
    screen.modelLength("hopper", 110);
    screen.landed(screen.corrections[0]!);
    screen.kept(screen.roster);
    expect(screen.corrections).toEqual([]);
    expect(screen.edits).toBe(false);
    expect(screen.rebuildEdits).toBe(false);
  });

  it("is not recorded by an edit that writes nothing, or by a refused one", () => {
    const screen = stock();
    screen.carCamera("krokodil-a", "http://cam-1/");
    expect(screen.carLength("krokodil-a", 0)).toMatch(
      "positive whole number",
    );
    expect(screen.trainPriority("ore", "")).toBeNull();
    expect(screen.edits).toBe(true);
    expect(screen.rebuildEdits).toBe(false);
  });

  it("holds the Save while power is on or draining, and only then", () => {
    const screen = stock();
    screen.carAddress("krokodil-a", "7");
    expect(screen.waitsForPower("on")).toBe(WAITS);
    expect(screen.waitsForPower("draining")).toBe(WAITS);
    expect(screen.waitsForPower("off")).toBeNull();
    expect(screen.waitsForPower(null)).toBeNull();
  });

  /** The row not heard, a rebuild edit waits for it: the page cannot know
   *  whether the track has power (#804). */
  it("holds the Save while the row is not heard, in its own words", () => {
    const screen = stock();
    screen.carLength("krokodil-a", 130);
    expect(REBUILD_UNHEARD).toBe(
      "an edit needs the railroad loaded again — the layout has not said whether the track has power",
    );
    expect(screen.waitsForPower(null, false)).toBe(REBUILD_UNHEARD);
    expect(screen.waitsForPower("off", false)).toBe(REBUILD_UNHEARD);
    expect(screen.waitsForPower("on", false)).toBe(WAITS);
  });

  it("holds nothing for another edit with the row not heard", () => {
    const screen = stock();
    screen.carCamera("krokodil-a", "http://cam-1/");
    expect(screen.waitsForPower(null, false)).toBeNull();
  });

  it("holds nothing for another edit with power on", () => {
    const screen = stock();
    screen.carCamera("krokodil-a", "http://cam-1/");
    expect(screen.waitsForPower("on")).toBeNull();
  });
});

/** Save writes the corrected models and then the roster, and the page stays
 *  editable while it does: what the store took is cleared and nothing else, so
 *  an edit made during the write is written by the next Save (#723). */
describe("an edit made during a Save", () => {
  const WAITS =
    "an edit needs the railroad loaded again — turn track power off to save";

  it("leaves the roster holding edits", () => {
    const screen = stock();
    screen.carCamera("krokodil-a", "http://cam-1/");
    const written = screen.roster;
    screen.carCamera("krokodil-a", "http://cam-2/");
    screen.kept(written);
    expect(screen.edits).toBe(true);
    expect(screen.rebuildEdits).toBe(false);
  });

  it("is nothing to clear when there was none", () => {
    const screen = stock();
    screen.carCamera("krokodil-a", "http://cam-1/");
    screen.kept(screen.roster);
    expect(screen.edits).toBe(false);
  });

  it("keeps a car's length waiting for power off", () => {
    const screen = stock();
    screen.carCamera("krokodil-a", "http://cam-1/");
    const written = screen.roster;
    expect(screen.carLength("krokodil-a", 130)).toBeNull();
    screen.kept(written);
    expect(screen.rebuildEdits).toBe(true);
    expect(screen.waitsForPower("on")).toBe(WAITS);
  });

  it("clears a car's length that was written, when the edit since is not one", () => {
    const screen = stock();
    screen.carLength("krokodil-a", 130);
    const written = screen.roster;
    screen.carCamera("krokodil-a", "http://cam-1/");
    screen.kept(written);
    expect(screen.edits).toBe(true);
    expect(screen.rebuildEdits).toBe(false);
  });

  it("keeps a model corrected for the first time to write", () => {
    const screen = stock();
    screen.modelLength("hopper", 110);
    const writing = screen.corrections[0]!;
    const written = screen.roster;
    screen.modelLength("coach", 50);
    screen.landed(writing);
    screen.kept(written);
    expect(screen.corrections.map((model) => model.model)).toEqual(["coach"]);
    expect(screen.edits).toBe(true);
    expect(screen.rebuildEdits).toBe(true);
  });

  it("keeps a model corrected while only the roster is written", () => {
    const screen = stock();
    screen.carCamera("krokodil-a", "http://cam-1/");
    const written = screen.roster;
    screen.modelLength("coach", 50);
    screen.kept(written);
    expect(screen.corrections.map((model) => model.model)).toEqual(["coach"]);
    expect(screen.edits).toBe(true);
    expect(screen.rebuildEdits).toBe(true);
  });

  it("keeps a model corrected again with its newer length", () => {
    const screen = stock();
    screen.modelLength("hopper", 110);
    const writing = screen.corrections[0]!;
    const written = screen.roster;
    screen.modelLength("hopper", 120);
    screen.landed(writing);
    screen.kept(written);
    expect(screen.corrections.map((model) => model.length)).toEqual([120]);
    expect(screen.edits).toBe(true);
    expect(screen.rebuildEdits).toBe(true);
  });
});

/** The model editor's rules: a model is made here and written by Save, under
 *  a key minted from its name at that write (#978). */
describe("making a model", () => {
  it("is New model, then New model (2), and owed a write", () => {
    const screen = stock();
    const one = screen.newModel();
    const two = screen.newModel();
    expect(screen.model(one)).toMatchObject({
      name: "New model",
      decoder: false,
    });
    expect(screen.model(two)!.name).toBe("New model (2)");
    expect(screen.isFresh(one)).toBe(true);
    expect(screen.corrections.map((model) => model.name)).toEqual([
      "New model",
      "New model (2)",
    ]);
    expect(screen.unsaved).toBe(2);
  });

  it("is filed under a key minted from its name, and keeps it", () => {
    const screen = stock();
    const made = screen.newModel();
    expect(screen.renameModel(made, "Ae 6/6")).toBeNull();
    screen.append("ore", { model: made });

    screen.mintKeys();

    expect(screen.keyOf(made)).toBe("ae-6-6");
    expect(screen.model(made)).toMatchObject({
      model: "ae-6-6",
      name: "Ae 6/6",
    });
    expect(screen.roster.trains.ore!.cars!.at(-1)).toEqual({ model: "ae-6-6" });
    screen.renameModel(made, "Ae 6/6 II");
    screen.mintKeys();
    expect(screen.keyOf(made)).toBe("ae-6-6");
  });

  it("mints past a key another model has", () => {
    const screen = stock();
    const made = screen.newModel();
    screen.renameModel(made, "Hopper");
    screen.mintKeys();
    expect(screen.keyOf(made)).toBe("hopper-2");
  });

  /** No train the dispatcher fits is made of a model the store has not got,
   *  so its length is neither held under power nor a rebuild edit. */
  it("takes a length with power on, and makes no rebuild edit of it", () => {
    const screen = stock();
    screen.setPower("on");
    const made = screen.newModel();
    expect(screen.modelLength(made, 230)).toBeNull();
    expect(screen.rebuildEdits).toBe(false);
    expect(
      screen.modelRows().find((row) => row.model === made)!.held,
    ).toBeNull();
  });

  it("is written once, and fresh no longer", () => {
    const screen = stock();
    const made = screen.newModel();
    screen.mintKeys();
    screen.landed(screen.corrections[0]!);
    expect(screen.isFresh(made)).toBe(false);
    expect(screen.corrections).toEqual([]);
  });
});

describe("a model's key", () => {
  it("drops accents, lower-cases and joins every other run with -", () => {
    expect(keyFor("Ae 6/6", [])).toBe("ae-6-6");
    expect(keyFor("  Ćrème Brûlée! ", [])).toBe("creme-brulee");
    expect(keyFor("/// ", [])).toBe("model");
    expect(keyFor("Ae 6/6", ["ae-6-6", "ae-6-6-2"])).toBe("ae-6-6-3");
  });
});

describe("a model's name", () => {
  it("is the key where the document states none", () => {
    expect(stock().model("hopper")!.name).toBeUndefined();
    expect(
      stock()
        .modelRows()
        .find((row) => row.model === "hopper")!.name,
    ).toBe("hopper");
  });

  it("refuses empty, and a name another model has", () => {
    const screen = stock();
    expect(screen.renameModel("coach", " ")).toBe("A model needs a name.");
    expect(screen.renameModel("coach", "hopper")).toBe(
      "There is already a model 'hopper'.",
    );
    expect(screen.edits).toBe(false);
  });

  it("takes any characters", () => {
    const screen = stock();
    expect(screen.renameModel("coach", "EW IV B/2")).toBeNull();
    expect(screen.corrections).toEqual([
      { ...CATALOGUE["coach"]!, name: "EW IV B/2" },
    ]);
  });
});

describe("a model's decoder and functions", () => {
  it("reads a decoder where functions are listed and none where none are", () => {
    const rows = Object.fromEntries(
      stock()
        .modelRows()
        .map((row) => [row.model, row.decoder]),
    );
    expect(rows).toMatchObject({ "arnold-ce68": true, hopper: false });
  });

  it("gets F0 Headlights when the decoder goes on, and loses its functions off", () => {
    const screen = stock();
    screen.modelDecoder("hopper", true);
    expect(screen.model("hopper")).toMatchObject({
      decoder: true,
      functions: { "0": { name: "Headlights" } },
    });
    screen.modelDecoder("hopper", false);
    expect(screen.model("hopper")!.decoder).toBe(false);
    expect(screen.model("hopper")!.functions).toBeUndefined();
    expect(screen.functionRows("hopper")).toEqual([]);
  });

  it("adds a function on the lowest number not in use, latching", () => {
    const screen = stock();
    screen.addFunction("arnold-ce68");
    expect(screen.functionRows("arnold-ce68")).toEqual([
      { number: "0", name: "headlights", mode: "latching" },
      { number: "1", name: "", mode: "latching" },
    ]);
  });

  it("writes a momentary function's mode, and none for a latching one", () => {
    const screen = stock();
    screen.addFunction("arnold-ce68");
    screen.functionName("arnold-ce68", 1, " Horn ");
    screen.functionMode("arnold-ce68", 1, "momentary");
    expect(screen.model("arnold-ce68")!.functions).toEqual({
      "0": { name: "headlights" },
      "1": { name: "Horn", mode: "momentary" },
    });
  });

  it("writes a function that is off", () => {
    const screen = stock();
    screen.addFunction("arnold-ce68");
    screen.functionName("arnold-ce68", 1, "Shunting");
    screen.functionMode("arnold-ce68", 1, "off");
    expect(screen.model("arnold-ce68")!.functions).toEqual({
      "0": { name: "headlights" },
      "1": { name: "Shunting", mode: "off" },
    });
  });

  it("stops Save while a number is listed twice, and says which", () => {
    const screen = stock();
    screen.addFunction("arnold-ce68");
    screen.functionName("arnold-ce68", 1, "Horn");
    expect(screen.functionNumber("arnold-ce68", 1, "0")).toBeNull();
    expect(screen.stopsSaving()).toBe(
      "F0 is listed twice. One number names one function.",
    );
    screen.functionNumber("arnold-ce68", 1, "2");
    expect(screen.stopsSaving()).toBeNull();
  });

  it("stops Save for a function with no name", () => {
    const screen = stock();
    screen.addFunction("arnold-ce68");
    expect(screen.stopsSaving()).toBe("F1 needs a name.");
  });

  it("refuses a number no decoder has", () => {
    const screen = stock();
    expect(screen.functionNumber("arnold-ce68", 0, "69")).toBe(
      "A function number is 0 to 68.",
    );
    expect(screen.functionNumber("arnold-ce68", 0, "x")).toBe(
      "A function number is 0 to 68.",
    );
    expect(screen.edits).toBe(false);
  });
});

describe("a model's photo and notes", () => {
  const PICTURE = { jpeg: new Uint8Array([1]), shown: "data:," };

  it("holds a photo for the next Save, and counts the write once landed", () => {
    const screen = stock();
    screen.setPhoto("hopper", PICTURE);
    expect(screen.photos).toEqual([["hopper", PICTURE]]);
    expect(screen.edits).toBe(true);
    screen.photoLanded("hopper", PICTURE);
    expect(screen.photos).toEqual([]);
    expect(screen.photoVersion("hopper")).toBe(1);
  });

  it("writes notes, and takes the key off where they are emptied", () => {
    const screen = stock();
    screen.modelNotes("hopper", "brown");
    expect(screen.model("hopper")!.notes).toBe("brown");
    screen.modelNotes("hopper", "");
    expect("notes" in screen.model("hopper")!).toBe(false);
  });
});

/** A locomotive's acceleration and deceleration, in km/h per second, and its
 *  maximum speed, in km/h: on the model, overridden on a car, each absent
 *  where it is the default or the model's (#1567). */
describe("a locomotive's momentum and maximum speed", () => {
  it("writes a model's, and takes the key off where it is emptied", () => {
    const screen = stock();
    expect(screen.setModelMotion("arnold-ce68", "acceleration", 20)).toBeNull();
    expect(screen.setModelMotion("arnold-ce68", "deceleration", 35.5)).toBeNull();
    expect(screen.setModelMotion("arnold-ce68", "max_speed", 500)).toBeNull();
    expect(screen.model("arnold-ce68")).toMatchObject({
      acceleration: 20,
      deceleration: 35.5,
      max_speed: 500,
    });
    expect(screen.edits).toBe(true);
    screen.setModelMotion("arnold-ce68", "acceleration", null);
    expect("acceleration" in screen.model("arnold-ce68")!).toBe(false);
  });

  it("draws a model's own values, null where it gives none", () => {
    const screen = stock();
    screen.setModelMotion("arnold-ce68", "max_speed", 75);
    const row = screen.modelRows().find((one) => one.model === "arnold-ce68")!;
    expect(row.motion).toEqual({
      acceleration: null,
      deceleration: null,
      max_speed: 75,
      full_power: null,
    });
  });

  it.each([
    ["acceleration", "Acceleration"],
    ["deceleration", "Deceleration"],
    ["max_speed", "Maximum speed"],
  ] as const)(
    "refuses a %s of 0, below 0, over 500 or no number, naming the field",
    (field, words) => {
      const screen = stock();
      for (const wrong of [0, -5, 501, Number.NaN]) {
        expect(screen.setModelMotion("arnold-ce68", field, wrong)).toBe(
          `${words} must be a number above 0 and at most 500.`,
        );
        expect(screen.carMotion("krokodil-a", field, wrong)).toBe(
          `${words} must be a number above 0 and at most 500.`,
        );
      }
      expect(field in screen.model("arnold-ce68")!).toBe(false);
      expect(field in screen.roster.cars!["krokodil-a"]!).toBe(false);
      expect(screen.edits).toBe(false);
    },
  );

  it("writes a car's own, and takes the key off where it is emptied", () => {
    const screen = stock();
    expect(screen.carMotion("krokodil-a", "max_speed", 500)).toBeNull();
    expect(screen.roster.cars!["krokodil-a"]!.max_speed).toBe(500);
    expect(screen.carMotion("krokodil-a", "max_speed", null)).toBeNull();
    expect("max_speed" in screen.roster.cars!["krokodil-a"]!).toBe(false);
  });

  it("draws a car's own values, and its model's or the defaults beside them", () => {
    const screen = stock();
    screen.setModelMotion("arnold-ce68", "deceleration", 20);
    screen.carMotion("krokodil-a", "acceleration", 12);
    expect(screen.cars()[0]).toMatchObject({
      motion: { acceleration: 12, deceleration: null, max_speed: null },
      modelMotion: { acceleration: 30, deceleration: 20, max_speed: 60, full_power: 33 },
    });
  });
});

describe("a car made from a model", () => {
  it("is named after the model and has no address", () => {
    const screen = stock();
    expect(screen.newCar("hopper")).toBe("hopper");
    expect(screen.newCar("hopper")).toBe("hopper (2)");
    expect(screen.roster.cars!["hopper (2)"]).toEqual({ model: "hopper" });
  });
});

describe("a model dropped", () => {
  it("goes from the catalogue and owes no write", () => {
    const screen = stock();
    const made = screen.newModel();
    screen.dropModel(made);
    expect(screen.model(made)).toBeNull();
    expect(screen.corrections).toEqual([]);
  });
});

describe("what the lists draw", () => {
  /** Kind first, in the order the kind list reads, then name, case aside
   *  (#1035). */
  it("orders models by kind, then name", () => {
    expect(stock().modelRows().map((one) => one.model)).toEqual([
      "arnold-ce68",
      "coach",
      "hopper",
      "van",
    ]);
  });

  it("orders cars by kind, then name, a car of no model last", () => {
    const screen = stock({
      roster: "oval",
      cars: {
        Van: { model: "van" },
        gone: { model: "unknown" },
        coach: { model: "coach" },
        "b-hopper": { model: "hopper" },
        Krokodil: { model: "arnold-ce68" },
      },
      trains: {},
    });
    expect(screen.cars().map((one) => one.name)).toEqual([
      "Krokodil",
      "coach",
      "b-hopper",
      "Van",
      "gone",
    ]);
  });

  it("orders trains by kind, then name, a train of no kind last", () => {
    const screen = stock({
      roster: "oval",
      cars: { "krokodil-a": { model: "arnold-ce68", addr: "3" } },
      trains: {
        empty: { colour: "orange", cars: [] },
        shunt: { colour: "orange", cars: [{ car: "krokodil-a" }] },
        pick: { colour: "orange", cars: [{ model: "coach" }, { model: "hopper" }] },
        Ore: { colour: "orange", cars: [{ model: "hopper" }] },
        goods: { colour: "orange", cars: [{ model: "van" }] },
        local: { colour: "orange", cars: [{ model: "coach" }] },
      },
    });
    expect(screen.trains().map((one) => one.train)).toEqual([
      "local",
      "goods",
      "Ore",
      "pick",
      "shunt",
      "empty",
    ]);
  });

  it("draws a train with what it derives to and where the run has it", () => {
    const [row] = stock().trains(["ore"]);
    expect(row).toMatchObject({
      train: "ore",
      length: 422,
      kind: "freight",
      placed: true,
    });
    expect(row!.entries.map((one) => one.model)).toEqual([
      "arnold-ce68",
      "hopper",
      "hopper",
      "hopper",
    ]);
    expect(row!.entries[0]).toMatchObject({ car: "krokodil-a", addr: "3" });
    expect(row!.entries[1]).toMatchObject({ car: null, addr: null });
  });
});

/** A model entry of a model with a decoder cannot be driven, having no
 *  address; it is given one by becoming a car in its place (#993). */
describe("a decoder model's entry given an address", () => {
  const HELD: RosterDoc = {
    roster: "oval",
    cars: { "krokodil-a": { model: "arnold-ce68", addr: "3" } },
    trains: {
      ore: {
        colour: "orange",
        cars: [
          { car: "krokodil-a" },
          { model: "arnold-ce68", orientation: "reverse" },
          { model: "hopper" },
        ],
      },
    },
  };

  it("becomes a car in the entry's place, still reversed, in one edit", () => {
    const screen = stock(HELD);
    expect(screen.carFor("ore", 1)).toBe("arnold-ce68");
    expect(screen.roster.cars!["arnold-ce68"]).toEqual({
      model: "arnold-ce68",
    });
    expect(screen.roster.trains.ore!.cars).toEqual([
      { car: "krokodil-a" },
      { car: "arnold-ce68", orientation: "reverse" },
      { model: "hopper" },
    ]);
    expect(screen.unsaved).toBe(1);
  });

  it("states no orientation where the entry stated none", () => {
    const screen = stock({
      roster: "oval",
      trains: { light: { colour: "orange", cars: [{ model: "arnold-ce68" }] } },
    });
    expect(screen.carFor("light", 0)).toBe("arnold-ce68");
    expect(screen.roster.trains.light!.cars).toEqual([{ car: "arnold-ce68" }]);
  });

  it("writes nothing for a car entry or a model without a decoder", () => {
    const screen = stock(HELD);
    expect(screen.carFor("ore", 0)).toBeNull();
    expect(screen.carFor("ore", 2)).toBeNull();
    expect(screen.carFor("ore", 7)).toBeNull();
    expect(screen.carFor("goods", 0)).toBeNull();
    expect(screen.roster).toEqual(HELD);
    expect(screen.unsaved).toBe(0);
  });
});

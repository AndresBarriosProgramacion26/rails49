// @vitest-environment happy-dom

/**
 * What the properties dialog holds, per kind (EDITOR.md#properties).
 *
 * A DOM test at the dialog's own seam: it is handed a symbol and answers with
 * the spec to write back, and which fields it offers is the whole of what a
 * kind can be given. The shell around it is `refusals.test.ts`.
 */

import { describe, expect, it } from "vitest";

import "../src/ui/tc-properties.js";
import type { Properties, TcProperties } from "../src/ui/tc-properties.js";
import type { SymbolSpec } from "../src/model/drawing.js";
import type SlInput from "@shoelace-style/shoelace/dist/components/input/input.js";
import type SlCheckbox from "@shoelace-style/shoelace/dist/components/checkbox/checkbox.js";
import type SlSelect from "@shoelace-style/shoelace/dist/components/select/select.js";

/** The dialog, opened on one symbol. The drawing holds that symbol's name
 *  and, where the caller says so, the names of its neighbours too. */
async function opened(
  name: string,
  spec: SymbolSpec,
  taken: readonly string[] = [name],
  reported: readonly string[] = [],
): Promise<TcProperties> {
  const dialog = document.createElement("tc-properties");
  dialog.reported = reported;
  dialog.editing = { name, spec };
  dialog.taken = taken;
  document.body.append(dialog);
  await dialog.updateComplete;
  return dialog;
}

/** The labels of the fields the dialog is showing, in order. */
function fields(dialog: TcProperties): string[] {
  return [...dialog.renderRoot.querySelectorAll<SlInput>("sl-input")].map(
    (input) => input.label,
  );
}

function field(dialog: TcProperties, label: string): SlInput {
  return [...dialog.renderRoot.querySelectorAll<SlInput>("sl-input")].find(
    (input) => input.label === label,
  )!;
}

/** Whether a field is marked as holding what the dialog will not take. */
function refused(dialog: TcProperties, label: string): boolean {
  return field(dialog, label).classList.contains("refused");
}

/** Type into a field, the way a keystroke reaches it. */
async function typed(
  dialog: TcProperties,
  label: string,
  value: string,
): Promise<void> {
  const input = field(dialog, label);
  input.value = value;
  input.dispatchEvent(new CustomEvent("sl-input"));
  await dialog.updateComplete;
}

/** Press Apply, and answer with what the dialog handed back. */
async function applied(dialog: TcProperties): Promise<Properties> {
  const handed = new Promise<Properties>((resolve) => {
    dialog.addEventListener("properties", (event) =>
      resolve((event as CustomEvent<Properties>).detail),
    );
  });
  const buttons = [...dialog.renderRoot.querySelectorAll("sl-button")];
  (buttons.find((one) => one.textContent!.trim() === "Apply") as HTMLElement).click();
  return handed;
}

/** Press Apply, and answer with every `properties` event it emitted — none
 *  where the dialog refused what it is holding. */
function applying(dialog: TcProperties): Properties[] {
  const handed: Properties[] = [];
  dialog.addEventListener("properties", (event) =>
    handed.push((event as CustomEvent<Properties>).detail),
  );
  const buttons = [...dialog.renderRoot.querySelectorAll("sl-button")];
  (buttons.find((one) => one.textContent!.trim() === "Apply") as HTMLElement).click();
  return handed;
}

/**
 * A turnout and a slip are addressed by `addr` rather than by their key
 * (ADR-0022), so the address is the one thing the dialog asks them for.
 */
describe("a motorised symbol", () => {
  it("is asked for its address and for nothing else", async () => {
    for (const kind of ["turnout", "single_slip", "double_slip"] as const) {
      expect(fields(await opened("sw1", { kind }))).toEqual(["Address"]);
    }
  });

  it("keeps the address it already carries", async () => {
    const dialog = await opened("sw1", { kind: "turnout", addr: "31" });
    expect(field(dialog, "Address").value).toBe("31");
  });

  it("takes a typed address back into the drawing", async () => {
    const dialog = await opened("sw1", { kind: "turnout", at: [0, 0] });
    await typed(dialog, "Address", "31");
    expect((await applied(dialog)).spec).toEqual({
      kind: "turnout",
      at: [0, 0],
      addr: "31",
    });
  });

  /** Nothing checks an address: what a physical point answers to is not
   *  knowledge the drawing can hold, so `LH-3/2` is as good as `31`. */
  it("takes an address that is not a number", async () => {
    const dialog = await opened("sw1", { kind: "turnout" });
    await typed(dialog, "Address", "LH-3/2");
    expect((await applied(dialog)).spec.addr).toBe("LH-3/2");
  });

  /** An empty field is no address rather than an empty one: the schema takes
   *  a drawing with none, and a key holding "" would be a third state. */
  it("writes no address at all where the field was cleared", async () => {
    const dialog = await opened("sw1", { kind: "turnout", addr: "31" });
    await typed(dialog, "Address", "");
    expect((await applied(dialog)).spec).not.toHaveProperty("addr");
  });
});

/**
 * Whether the hardware at the address reports where the point lies
 * (ADR-0097, #1108). The flag is the address's, so the box reads the
 * drawing's `reported` for whatever address the field holds.
 */
describe("a reported address", () => {
  function box(dialog: TcProperties): SlCheckbox {
    return dialog.renderRoot.querySelector<SlCheckbox>("sl-checkbox")!;
  }

  async function ticked(dialog: TcProperties, checked: boolean): Promise<void> {
    box(dialog).checked = checked;
    box(dialog).dispatchEvent(new CustomEvent("sl-change"));
    await dialog.updateComplete;
  }

  it("shows the drawing's flag for the address the symbol wears", async () => {
    const dialog = await opened("sw1", { kind: "turnout", addr: "12" }, ["sw1"], ["12"]);
    expect(box(dialog).checked).toBe(true);
  });

  it("is handed back as set", async () => {
    const dialog = await opened("sw1", { kind: "single_slip", addr: "12" });
    await ticked(dialog, true);
    expect((await applied(dialog)).reported).toBe(true);
  });

  it("is handed back cleared", async () => {
    const dialog = await opened("sw1", { kind: "turnout", addr: "12" }, ["sw1"], ["12"]);
    await ticked(dialog, false);
    expect((await applied(dialog)).reported).toBe(false);
  });

  it("follows a typed address rather than carrying the old one's", async () => {
    const dialog = await opened("sw1", { kind: "turnout", addr: "12" }, ["sw1"], ["12"]);
    await typed(dialog, "Address", "13");
    expect(box(dialog).checked).toBe(false);
    await typed(dialog, "Address", "12");
    expect(box(dialog).checked).toBe(true);
  });

  it("cannot be set without an address", async () => {
    const dialog = await opened("sw1", { kind: "turnout" });
    expect(box(dialog).disabled).toBe(true);
  });

  it("is not offered to a block", async () => {
    const dialog = await opened("b1", { kind: "block", length: 1000 });
    expect(dialog.renderRoot.querySelector("sl-checkbox")).toBeNull();
    expect(await applied(dialog)).not.toHaveProperty("reported");
  });
});

/** A turnout's straight road is turned onto the diagonal (#1295), so the pane
 *  asks for no leg. */
describe("a point's closed leg", () => {
  it("is offered on no kind", async () => {
    for (const kind of ["turnout", "single_slip", "double_slip"] as const) {
      const dialog = await opened("sw1", { kind });
      expect(dialog.renderRoot.querySelector("sl-select")).toBeNull();
    }
  });
});

/** A fixed crossing has no motor, so there is nothing for an address to answer
 *  to and nothing else it can be given either. */
describe("a fixed crossing", () => {
  it("is asked for nothing", async () => {
    for (const kind of ["crossing", "crossing_90", "crossing_90d"] as const) {
      expect(fields(await opened("x1", { kind }))).toEqual([]);
    }
  });
});

/** A signal is fixed wiring standing at one end, and the address it answers to
 *  is typed here the way a turnout's is (ADR-0022, #286). A sensor is
 *  addressed by the block end it watches, so what is typed for one is not that
 *  address but the name its own hardware knows it by (ADR-0063). */
describe("a block", () => {
  it("is asked for its name, its length and a signal and a sensor at each end", async () => {
    const dialog = await opened("b1", { kind: "block", length: 1000 });
    expect(fields(dialog)).toEqual([
      "Name",
      "Length",
      "Signal at A",
      "Signal at B",
      "Sensor at A",
      "Sensor at B",
      "Passing speed",
      "Stopping speed",
    ]);
  });

  /**
   * The store takes a positive whole number of millimetres and nothing else
   * (`tc49.lib.layout.check_length`). A `0` used to be written onto the
   * drawing here and answered with a 400 on the save; the dialog now refuses
   * it beside the Length field it was typed in, the way it refuses a name
   * beside the Name field (ADR-0023).
   */
  it("refuses a length that is not a positive whole number, beside Length", async () => {
    const dialog = await opened("b1", { kind: "block", length: 1000 });
    await typed(dialog, "Length", "0");
    expect(applying(dialog)).toEqual([]);
    expect(field(dialog, "Length").helpText).toBe(
      "a length is a positive whole number of millimetres",
    );
    expect(refused(dialog, "Length")).toBe(true);
    expect(field(dialog, "Name").helpText).toBe(
      "The id every transit through this symbol is prefixed with.",
    );
    expect(refused(dialog, "Name")).toBe(false);
  });

  /** Neither refusal hides the other: a name the drawing will not take used
   *  to be answered first, and a bad length went unsaid until the name was
   *  corrected. */
  it("says a name and a length are both wrong at once", async () => {
    const dialog = await opened("b1", { kind: "block", length: 1000 }, ["b1", "b2"]);
    await typed(dialog, "Name", "b2");
    await typed(dialog, "Length", "0");
    expect(applying(dialog)).toEqual([]);
    expect(field(dialog, "Name").helpText).toBe("'b2' is already taken");
    expect(field(dialog, "Length").helpText).toBe(
      "a length is a positive whole number of millimetres",
    );
    expect(refused(dialog, "Name")).toBe(true);
    expect(refused(dialog, "Length")).toBe(true);
  });

  it("hands back a length that is one, marking neither field", async () => {
    const dialog = await opened("b1", { kind: "block", length: 1000 });
    await typed(dialog, "Length", "1200");
    expect(refused(dialog, "Name")).toBe(false);
    expect(refused(dialog, "Length")).toBe(false);
    expect(applying(dialog).map((one) => one.spec.length)).toEqual([1200]);
  });

  it("keeps the signal addresses it already carries", async () => {
    const dialog = await opened("b1", {
      kind: "block",
      length: 1000,
      signals: { A: "40", B: "41" },
    });
    expect(field(dialog, "Signal at A").value).toBe("40");
    expect(field(dialog, "Signal at B").value).toBe("41");
  });

  it("shows nothing at an end no signal stands at", async () => {
    const dialog = await opened("b1", {
      kind: "block",
      length: 1000,
      signals: { B: "41" },
    });
    expect(field(dialog, "Signal at A").value).toBe("");
  });

  it("takes a typed signal address back into the drawing", async () => {
    const dialog = await opened("b1", { kind: "block", length: 1000 });
    await typed(dialog, "Signal at B", "41");
    expect((await applied(dialog)).spec).toEqual({
      kind: "block",
      length: 1000,
      signals: { B: "41" },
    });
  });

  /** The round trip: a drawing carrying signals is opened, applied untouched,
   *  and hands back exactly what it was given. */
  it("round-trips the signals it was opened on", async () => {
    const spec: SymbolSpec = {
      kind: "block",
      length: 1000,
      at: [2, 4],
      signals: { A: "40", B: "41" },
    };
    const dialog = await opened("b1", spec);
    expect((await applied(dialog)).spec).toEqual(spec);
  });

  /** An empty field is no signal rather than an empty address, the way a
   *  cleared turnout address is no address: an end carries one or it does
   *  not, and the schema takes a block with neither. */
  it("writes no signal at all where the field was cleared", async () => {
    const dialog = await opened("b1", {
      kind: "block",
      length: 1000,
      signals: { A: "40" },
    });
    await typed(dialog, "Signal at A", "");
    expect((await applied(dialog)).spec).not.toHaveProperty("signals");
  });

  it("keeps the other end's signal when one is cleared", async () => {
    const dialog = await opened("b1", {
      kind: "block",
      length: 1000,
      signals: { A: "40", B: "41" },
    });
    await typed(dialog, "Signal at A", "");
    expect((await applied(dialog)).spec.signals).toEqual({ B: "41" });
  });

  /** The default, shown rather than typed: an end says nothing and is watched
   *  under `<block>.<end>`, so an empty field is a watched end and not an
   *  unwatched one. It follows the name as that is typed, the default being
   *  the key's. */
  it("offers the block end's own name as the sensor to be expected", async () => {
    const dialog = await opened("b1", { kind: "block", length: 1000 });
    expect(field(dialog, "Sensor at A").value).toBe("");
    expect(field(dialog, "Sensor at A").placeholder).toBe("b1.A");
    expect(field(dialog, "Sensor at B").placeholder).toBe("b1.B");
  });

  it("keeps the sensor names it already carries", async () => {
    const dialog = await opened("b1", {
      kind: "block",
      length: 1000,
      sensors: { A: "jmri/LS3" },
    });
    expect(field(dialog, "Sensor at A").value).toBe("jmri/LS3");
    expect(field(dialog, "Sensor at B").value).toBe("");
  });

  it("takes a typed sensor name back into the drawing", async () => {
    const dialog = await opened("b1", { kind: "block", length: 1000 });
    await typed(dialog, "Sensor at B", "jmri/LS4");
    expect((await applied(dialog)).spec).toEqual({
      kind: "block",
      length: 1000,
      sensors: { B: "jmri/LS4" },
    });
  });

  it("round-trips the sensors it was opened on", async () => {
    const spec: SymbolSpec = {
      kind: "block",
      length: 1000,
      at: [2, 4],
      sensors: { A: "jmri/LS3", B: "jmri/LS4" },
    };
    const dialog = await opened("b1", spec);
    expect((await applied(dialog)).spec).toEqual(spec);
  });

  /** A cleared field is the default rather than an empty name, the way a
   *  cleared signal address is no signal: the drawing carries only the ends
   *  the hardware names something else. */
  it("writes no sensor at all where the field was cleared", async () => {
    const dialog = await opened("b1", {
      kind: "block",
      length: 1000,
      sensors: { A: "jmri/LS3" },
    });
    await typed(dialog, "Sensor at A", "");
    expect((await applied(dialog)).spec).not.toHaveProperty("sensors");
  });

  it("keeps the other end's sensor when one is cleared", async () => {
    const dialog = await opened("b1", {
      kind: "block",
      length: 1000,
      sensors: { A: "jmri/LS3", B: "jmri/LS4" },
    });
    await typed(dialog, "Sensor at A", "");
    expect((await applied(dialog)).spec.sensors).toEqual({ B: "jmri/LS4" });
  });
});

/** A block's passing speed, stopping speed and stop position, one set for both
 *  directions (DRAWING.md). An empty speed and the far sensor are what a block
 *  that gives none has, and are left out of the spec. */
describe("a block's speeds and stop position", () => {
  const SPEED = "a speed is a number of km/h above 0 and at most 500";

  function position(dialog: TcProperties): SlSelect {
    return dialog.renderRoot.querySelector<SlSelect>("sl-select")!;
  }

  async function chosen(dialog: TcProperties, value: string): Promise<void> {
    position(dialog).value = value;
    position(dialog).dispatchEvent(new CustomEvent("sl-change"));
    await dialog.updateComplete;
  }

  it("shows a block that gives none as no limit, 30 and the far sensor", async () => {
    const dialog = await opened("b1", { kind: "block", length: 1000 });
    expect(field(dialog, "Passing speed").value).toBe("");
    expect(field(dialog, "Passing speed").placeholder).toBe("no limit");
    expect(field(dialog, "Stopping speed").value).toBe("");
    expect(field(dialog, "Stopping speed").placeholder).toBe("30");
    expect(position(dialog).label).toBe("Stop position");
    expect(position(dialog).value).toBe("far");
    const options = [...position(dialog).querySelectorAll("sl-option")].map((one) => [
      one.getAttribute("value"),
      one.textContent!.trim(),
    ]);
    expect(options).toEqual([
      ["far", "At the far sensor"],
      ["centered", "Centered"],
    ]);
    expect((await applied(dialog)).spec).toEqual({ kind: "block", length: 1000 });
  });

  it("writes typed speeds as numbers and Centered as centered", async () => {
    const dialog = await opened("b1", { kind: "block", length: 1000 });
    await typed(dialog, "Passing speed", "40");
    await typed(dialog, "Stopping speed", "25");
    await chosen(dialog, "centered");
    expect((await applied(dialog)).spec).toEqual({
      kind: "block",
      length: 1000,
      passing_speed: 40,
      stopping_speed: 25,
      stop_position: "centered",
    });
  });

  it("shows the three it was opened on and writes them back", async () => {
    const spec: SymbolSpec = {
      kind: "block",
      length: 1000,
      at: [2, 4],
      passing_speed: 80,
      stopping_speed: 25,
      stop_position: "centered",
    };
    const dialog = await opened("b1", spec);
    expect(field(dialog, "Passing speed").value).toBe("80");
    expect(field(dialog, "Stopping speed").value).toBe("25");
    expect(position(dialog).value).toBe("centered");
    expect((await applied(dialog)).spec).toEqual(spec);
  });

  it("removes a cleared speed and the far sensor from the spec", async () => {
    const dialog = await opened("b1", {
      kind: "block",
      length: 1000,
      passing_speed: 80,
      stopping_speed: 25,
      stop_position: "centered",
    });
    await typed(dialog, "Passing speed", "");
    await typed(dialog, "Stopping speed", "");
    await chosen(dialog, "far");
    expect((await applied(dialog)).spec).toEqual({ kind: "block", length: 1000 });
  });

  it("refuses a speed the store would, beside its field", async () => {
    for (const label of ["Passing speed", "Stopping speed"]) {
      for (const value of ["0", "-1", "501"]) {
        const dialog = await opened("b1", { kind: "block", length: 1000 });
        await typed(dialog, label, value);
        expect(applying(dialog)).toEqual([]);
        expect(field(dialog, label).helpText).toBe(SPEED);
        expect(refused(dialog, label)).toBe(true);
        expect(refused(dialog, "Length")).toBe(false);
      }
    }
  });

  it("says a bad length and a bad speed together", async () => {
    const dialog = await opened("b1", { kind: "block", length: 1000 });
    await typed(dialog, "Length", "0");
    await typed(dialog, "Stopping speed", "501");
    expect(applying(dialog)).toEqual([]);
    expect(refused(dialog, "Length")).toBe(true);
    expect(refused(dialog, "Stopping speed")).toBe(true);
    expect(field(dialog, "Stopping speed").helpText).toBe(SPEED);
  });

  /** The stopping distance went with the speeds (#1652): a block still
   *  carrying one is shown no field for it. */
  it("shows no stopping distance, even on a block that carries one", async () => {
    const dialog = await opened("b1", {
      kind: "block",
      length: 1000,
      stopping: { B: 40 },
    } as SymbolSpec);
    expect(fields(dialog).some((label) => label.includes("Stopping distance"))).toBe(false);
  });
});

/** A block's length that occupancy measures and publishes on
 *  `state/block_lengths` (#1900). The dialog shows it and takes no typing;
 *  the drawing keeps the length it holds. */
describe("a block with a published length", () => {
  const MEASURES = "Occupancy measures this block.";

  async function measured(spec: SymbolSpec, published: number | null): Promise<TcProperties> {
    const dialog = document.createElement("tc-properties");
    dialog.published = published;
    dialog.editing = { name: "b1", spec };
    dialog.taken = ["b1"];
    document.body.append(dialog);
    await dialog.updateComplete;
    return dialog;
  }

  it("shows the published length read-only and says occupancy measures it", async () => {
    const dialog = await measured({ kind: "block", length: 1000 }, 1240);
    expect(field(dialog, "Length").value).toBe("1240");
    expect(field(dialog, "Length").readonly).toBe(true);
    expect(field(dialog, "Length").helpText).toBe(MEASURES);
  });

  it("writes back the drawing's length, not the published one", async () => {
    const dialog = await measured({ kind: "block", length: 1000 }, 1240);
    expect((await applied(dialog)).spec).toEqual({ kind: "block", length: 1000 });
  });

  /** Nothing was typed, so there is nothing to refuse beside the field. */
  it("refuses no drawing's length it shows no field for", async () => {
    const dialog = await measured({ kind: "block" }, 1240);
    expect(refused(dialog, "Length")).toBe(false);
    expect(applying(dialog).map((one) => one.spec)).toEqual([{ kind: "block" }]);
  });

  it("leaves a block without one its typed field", async () => {
    const dialog = await measured({ kind: "block", length: 1000 }, null);
    expect(field(dialog, "Length").value).toBe("1000");
    expect(field(dialog, "Length").readonly).toBe(false);
    await typed(dialog, "Length", "1200");
    expect(applying(dialog).map((one) => one.spec.length)).toEqual([1200]);
  });

  it("is typed again, showing the drawing's length, once the published one goes", async () => {
    const dialog = await measured({ kind: "block", length: 1000 }, 1240);
    dialog.published = null;
    await dialog.updateComplete;
    expect(field(dialog, "Length").value).toBe("1000");
    expect(field(dialog, "Length").readonly).toBe(false);
    expect(field(dialog, "Length").helpText).toBe("");
    await typed(dialog, "Length", "1200");
    expect(applying(dialog).map((one) => one.spec.length)).toEqual([1200]);
  });

  /** A length typed before the row arrives is not written: the field shows
   *  the published one and takes no typing. */
  it.each([
    ["0", "a length the store would refuse"],
    ["1200", "a length the store would take"],
  ])("writes back the drawing's length over a typed %s (%s)", async (length) => {
    const dialog = await measured({ kind: "block", length: 1000 }, null);
    await typed(dialog, "Length", length);
    dialog.published = 1240;
    await dialog.updateComplete;
    expect(applying(dialog).map((one) => one.spec)).toEqual([{ kind: "block", length: 1000 }]);
  });

  it("keeps other edits when a published length arrives and when it goes", async () => {
    const dialog = await measured({ kind: "block", length: 1000 }, null);
    await typed(dialog, "Signal at A", "40");
    dialog.published = 1240;
    await dialog.updateComplete;
    await typed(dialog, "Passing speed", "60");
    dialog.published = null;
    await dialog.updateComplete;
    expect(field(dialog, "Signal at A").value).toBe("40");
    expect(field(dialog, "Passing speed").value).toBe("60");
    expect(field(dialog, "Length").value).toBe("1000");
    expect(applying(dialog).map((one) => one.spec)).toEqual([
      { kind: "block", length: 1000, signals: { A: "40" }, passing_speed: 60 },
    ]);
  });
});

describe("a portal", () => {
  it("is asked for the label that pairs it with its mate", async () => {
    expect(fields(await opened("p1", { kind: "portal" }))).toEqual([
      "Portal label",
    ]);
  });
});

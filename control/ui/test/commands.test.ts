/**
 * What a view offers and what is dead, with no DOM.
 *
 * The enablement rules are neither the document nor the DOM, so they are a
 * module in `model/` with a test (EDITOR.md#tests). Every one of them is a
 * thing that would otherwise be read off a component: Export dead with nothing
 * open, Rotate dead on an empty selection, Undo dead at the end of the stack.
 */

import { describe, expect, it } from "vitest";

import {
  asked,
  backupWords,
  COMMANDS,
  driving,
  frozen,
  isLoaded,
  NOTHING,
  owed,
  RAIL,
  stranded,
  supply,
  type CommandId,
  type Standing,
} from "../src/model/commands.js";
import { VIEWS } from "../src/model/views.js";

function standing(parts: Partial<Standing> = {}): Standing {
  return { ...NOTHING, ...parts };
}

/** Whether a command applies where the editor stands. */
function on(id: CommandId, parts: Partial<Standing> = {}): boolean {
  return COMMANDS[id].enabled(standing(parts));
}

/** The four verbs the rail deliberately leaves out. They apply to a selection
 *  and read in the editor's right-click menu with their keys beside them
 *  (ADR-0064); `menu.test.ts` is where that menu is checked. */
const SELECTION: CommandId[] = ["rotate", "flip", "delete", "properties"];

describe("the rail", () => {
  it("carries the editor's groups in the order the rail draws them", () => {
    expect(RAIL.edit.map((group) => [group.name, group.items])).toEqual([
      ["View", ["zoom-out", "zoom-in", "fit", "netlist"]],
      ["File", ["export-svg"]],
      ["Edit", ["undo", "redo"]],
    ]);
  });

  /** The run view's document is a railroad somebody else is running, so it
   *  has no File and no Edit. The driving control is on the band (#871). */
  it("gives the run view a View group and nothing else", () => {
    expect(RAIL.run.map((group) => [group.name, group.items])).toEqual([
      ["View", ["zoom-out", "zoom-in", "fit"]],
    ]);
  });

  /** Zoom and fit are pressed constantly in both views, and both draw on the
   *  one canvas (#168), so a person who has learnt where Fit is does not learn
   *  it again on the other view. */
  it("opens every view that has a group with the same three", () => {
    for (const groups of Object.values(RAIL)) {
      if (groups.length === 0) continue;
      expect(groups[0]!.items.slice(0, 3)).toEqual(["zoom-out", "zoom-in", "fit"]);
    }
  });

  it("puts every command but the selection verbs on the editor's rail", () => {
    const placed = RAIL.edit.flatMap((group) => group.items);
    const wanted = Object.keys(COMMANDS).filter(
      (id) => !SELECTION.includes(id as CommandId),
    );
    expect([...placed].sort()).toEqual(wanted.sort());
  });

  /** Four buttons that are dead whenever nothing is selected say less than a
   *  menu that opens on the thing they act on (ADR-0064). */
  it("leaves the selection verbs to the right-click menu", () => {
    const placed = Object.values(RAIL).flatMap((groups) =>
      groups.flatMap((group) => group.items),
    );
    for (const id of SELECTION) expect(placed).not.toContain(id);
  });

  /** Every button a view draws has to be a command, or the rail would look one
   *  up and find nothing. */
  it("names only commands in every view's groups", () => {
    for (const groups of Object.values(RAIL)) {
      for (const group of groups) {
        for (const id of group.items) expect(COMMANDS[id]).toBeDefined();
      }
    }
  });
});

describe("the key beside the label", () => {
  it("names the key of every command that has one", () => {
    const keys = Object.fromEntries(
      Object.entries(COMMANDS).map(([id, command]) => [id, command.key]),
    );
    expect(keys).toEqual({
      "export-svg": undefined,
      undo: "Mod+Z",
      redo: "Shift+Mod+Z",
      rotate: "R",
      flip: "F",
      delete: "⌫",
      properties: undefined,
      "zoom-in": "+",
      "zoom-out": "−",
      fit: "0",
      netlist: "N",
    });
  });
});

/** The glyph on each button: Bootstrap Icons as Shoelace ships them, and
 *  look's own `throttle` and `rotate` where Bootstrap has none (look#12). */
describe("the glyph on the button", () => {
  it("names one for every command", () => {
    const icons = Object.fromEntries(
      Object.entries(COMMANDS).map(([id, command]) => [id, command.icon]),
    );
    expect(icons).toEqual({
      "export-svg": "box-arrow-up",
      undo: "arrow-counterclockwise",
      redo: "arrow-clockwise",
      rotate: "rotate",
      flip: "symmetry-vertical",
      delete: "trash",
      properties: "sliders",
      "zoom-in": "zoom-in",
      "zoom-out": "zoom-out",
      fit: "fullscreen",
      netlist: "layout-sidebar-reverse",
    });
  });

  it("names one for every view", () => {
    expect(VIEWS.map((view) => [view.id, view.icon])).toEqual([
      ["run", "stoplights"],
      ["throttle", "throttle"],
      ["stock", "train-freight-front"],
      ["edit", "pencil"],
    ]);
  });
});

describe("what a drawing has to be open for", () => {
  /** The export writes the drawing that is open, saved or not: it is a
   *  picture of what is on the sheet, so unsaved edits belong in it. */
  it("exports only a drawing that is open", () => {
    expect(on("export-svg")).toBe(false);
    expect(on("export-svg", { opened: "reversing-loops" })).toBe(true);
    expect(on("export-svg", { opened: "reversing-loops", saved: false })).toBe(true);
  });
});

describe("what the selection has to hold", () => {
  it("transforms only a selection with something in it", () => {
    for (const id of ["rotate", "flip", "delete"] as const) {
      expect(on(id)).toBe(false);
      expect(on(id, { selection: 1, turnable: true })).toBe(true);
      expect(on(id, { selection: 4, turnable: true })).toBe(true);
    }
  });

  /** A widget does not turn (ADR-0087): a selection of widgets alone can be
   *  deleted and not rotated or flipped. */
  it("turns only a selection holding a symbol", () => {
    expect(on("rotate", { selection: 2, turnable: false })).toBe(false);
    expect(on("flip", { selection: 2, turnable: false })).toBe(false);
    expect(on("delete", { selection: 2, turnable: false })).toBe(true);
  });

  /** A group selection is a move about to happen, not a question about one
   *  symbol, and a kind with nothing to set opens no dialog at all. */
  it("offers properties to one symbol that has any", () => {
    expect(on("properties", { selection: 1, editable: true })).toBe(true);
    expect(on("properties", { selection: 1, editable: false })).toBe(false);
    expect(on("properties", { selection: 4, editable: true })).toBe(false);
    expect(on("properties")).toBe(false);
  });
});

describe("the ends of the snapshot stack", () => {
  it("undoes and redoes only where there is a snapshot to take", () => {
    expect(on("undo")).toBe(false);
    expect(on("redo")).toBe(false);
    expect(on("undo", { undo: true })).toBe(true);
    expect(on("redo", { redo: true })).toBe(true);
  });
});

/**
 * Track power on or draining freezes the drawing
 * ([ADR-0071](../../docs/adr/0071-a-rebuild-under-the-same-name-keeps-the-placements.md),
 * decision 5). With power on the run moves trains over what the dispatcher
 * built, so every command that changes the document is dead and the rest are
 * not. With power off a train standing on the layout freezes nothing: a save
 * of the loaded railroad names it again and the rebuild keeps the train.
 *
 * The rule is here rather than on a component for the reason the others are:
 * it is neither the document nor the DOM, and the bar and the keyboard both
 * ask it, so a menu item and the key printed beside it cannot come to mean
 * different things (EDITOR.md#tests).
 */
describe("what track power freezes", () => {
  /** Everything that would change the drawing, alive where it would be alive
   *  with power off. */
  const CHANGES: Partial<Record<CommandId, Partial<Standing>>> = {
    undo: { undo: true },
    redo: { redo: true },
    rotate: { selection: 1, turnable: true },
    flip: { selection: 1, turnable: true },
    delete: { selection: 1 },
    properties: { selection: 1, editable: true },
  };

  it("kills every command that changes the drawing while power is on or draining", () => {
    for (const [id, alive] of Object.entries(CHANGES)) {
      for (const power of ["on", "draining"] as const) {
        expect(on(id as CommandId, { ...alive, power }), `${id} ${power}`).toBe(false);
      }
    }
  });

  /** No session is no run to drift from, and power off is a rebuild away. */
  it("leaves them alive with power off, or with no session", () => {
    for (const [id, alive] of Object.entries(CHANGES)) {
      expect(on(id as CommandId, { ...alive, power: "off" }), `${id} off`).toBe(true);
      expect(on(id as CommandId, { ...alive, power: null }), `${id} none`).toBe(true);
    }
  });

  /** Look, zoom, inspect the netlist: a frozen drawing is read-only and not
   *  gone. */
  it("leaves looking at the drawing alone", () => {
    const open = { opened: "reversing-loops", power: "on" as const };
    for (const id of ["zoom-in", "zoom-out", "fit"] as const) {
      expect(on(id, open), id).toBe(true);
    }
    expect(on("netlist", open)).toBe(true);
    expect(on("export-svg", open)).toBe(true);
  });

  /** One reading of the freeze, for whoever says why: the band prints its
   *  word off this rather than reading power itself. */
  it("is one question, asked of where the app stands", () => {
    expect(frozen(standing())).toBe(false);
    expect(frozen(standing({ power: "off" }))).toBe(false);
    expect(frozen(standing({ power: "on" }))).toBe(true);
    expect(frozen(standing({ power: "draining" }))).toBe(true);
  });

  /** The rule is read off power afresh rather than latched, so switching it
   *  off thaws the drawing on its own. */
  it("thaws when power goes off", () => {
    expect(on("rotate", { selection: 1, turnable: true, power: "on" })).toBe(false);
    expect(on("rotate", { selection: 1, turnable: true, power: "off" })).toBe(true);
  });

  /** A drawing open with no row heard is the loaded railroad's, the editor
   *  holding no other (ADR-0072, decision 3): the page has lost the broker,
   *  and cannot know whether the track has power. A page with nothing open
   *  holds no railroad to drift from. It keys on the row and not on power,
   *  which reads null too on a joined page whose drawing is invalid. */
  it("freezes an open drawing while the row naming the loaded railroad is not heard", () => {
    expect(frozen(standing({ opened: "toy", loaded: null, power: null }))).toBe(true);
    expect(frozen(standing({ opened: "toy", loaded: null, power: "off" }))).toBe(true);
    expect(frozen(standing({ opened: "", loaded: null }))).toBe(false);
    expect(frozen(standing({ opened: "toy", loaded: "toy", power: null }))).toBe(false);
    expect(owed(standing({ opened: "toy", loaded: null, saved: false, power: "off" }))).toBe(
      false,
    );
  });
});

/**
 * The editor saves when it is left, before ON and before a railroad is
 * picked, and only with power off: the save names the loaded railroad again,
 * and the layout builds only with power off (ADR-0071, ADR-0085). There is no
 * Save of a person's own.
 */
describe("saving the loaded railroad", () => {
  const edited = { opened: "toy", loaded: "toy", saved: false };

  it("is no command", () => {
    expect(Object.keys(COMMANDS)).not.toContain("save");
  });

  it("is owed for edits with power off, and not while power is on or draining", () => {
    expect(isLoaded(standing(edited))).toBe(true);
    expect(owed(standing({ ...edited, power: "off" }))).toBe(true);
    expect(owed(standing({ ...edited, power: "on" }))).toBe(false);
    expect(owed(standing({ ...edited, power: "draining" }))).toBe(false);
    expect(owed(standing({ ...edited, power: null }))).toBe(false);
  });

  it("is not owed without edits, or for a drawing that is not the loaded railroad", () => {
    expect(owed(standing({ ...edited, saved: true, power: "off" }))).toBe(false);
    expect(owed(standing({ ...edited, opened: "fork", power: "off" }))).toBe(false);
  });
});

/**
 * The band says *unsaved* only where edits could not be saved: power came on
 * from elsewhere while the page had edits, or the save failed (ADR-0085).
 */
describe("what the band marks unsaved", () => {
  const edited = { opened: "toy", loaded: "toy", saved: false };

  it("is nothing for edits a save is owed for", () => {
    expect(stranded(standing({ ...edited, power: "off" }))).toBe(false);
    expect(stranded(standing({ ...edited, saved: true, power: "on" }))).toBe(false);
  });

  it("is edits held while power is on or draining", () => {
    expect(stranded(standing({ ...edited, power: "on" }))).toBe(true);
    expect(stranded(standing({ ...edited, power: "draining" }))).toBe(true);
  });

  it("is edits whose save failed", () => {
    expect(stranded(standing({ ...edited, power: "off", failed: true }))).toBe(true);
  });
});

/** The view is the surface's own, so it is there to be changed whatever the
 *  drawing is and whichever view is current: an empty sheet still zooms, and
 *  both views draw on the one canvas (#168). */
describe("the view", () => {
  it("is never dead, there being one viewport under both views", () => {
    for (const id of ["zoom-in", "zoom-out", "fit"] as const) {
      expect(on(id)).toBe(true);
    }
  });

  /** The netlist is not the canvas's view but what the drawing derives to
   *  (ADR-0024), and with nothing open there is no derivation to consult: the
   *  pane would open on a hint and take a fifth of the width to say it. The
   *  keyboard asks this same rule, so `N` on an empty page does nothing
   *  either. */
  it("consults the netlist only of a drawing that is open", () => {
    expect(on("netlist")).toBe(false);
    expect(on("netlist", { opened: "reversing-loops" })).toBe(true);
    expect(on("netlist", { opened: "reversing-loops", saved: false })).toBe(true);
  });
});

/**
 * What backup says without being opened (#321): the band's note wears these,
 * and a press on it opens Settings on its Backup tab (#688, #733, #1075).
 */
describe("what backup says without being opened", () => {
  it("says nothing where there is nothing to say", () => {
    expect(backupWords("quiet")).toBeNull();
  });

  it("names what is wrong", () => {
    expect(backupWords("unset")).toBe("no backup set up");
    expect(backupWords("behind")).toBe("backup behind");
    expect(backupWords("blocked")).toBe("backup cannot run");
    expect(backupWords("off")).toBe("backup is off");
    expect(backupWords("refused")).toBe("backup refused");
  });

  it("says nothing of a store inside another repository", () => {
    expect(backupWords("inside")).toBeNull();
  });
});

/**
 * What the band's power control shows: the state, and why it is dead
 * (look#12). Power is `layout`'s, `draining` included, so the control draws
 * it as `layout` says it (ADR-0078).
 */
describe("what the power control shows", () => {
  const LINKED = { linked: true, built: true };

  it("shows where power stands, each of the three", () => {
    for (const power of ["on", "draining", "off"] as const) {
      expect(supply(standing({ power }), LINKED)).toEqual({
        state: power,
        reason: "",
        toggle: "",
      });
    }
  });

  it("is dead, and off, before the station has said", () => {
    expect(supply(standing({ power: null }), LINKED)).toEqual({
      state: "off",
      reason: "Waiting for the station",
      toggle: "",
    });
  });

  /** A broker that is not answering would swallow the press. */
  it("is dead while the broker is not answering", () => {
    expect(supply(standing({ power: "on" }), { ...LINKED, linked: false })).toEqual({
      state: "on",
      reason: "Waiting for the station",
      toggle: "",
    });
  });

  /** ON saves the edits first rather than being dead over them (ADR-0085,
   *  decision 2). */
  it("is live over unsaved edits", () => {
    const edited = { opened: "toy", loaded: "toy", saved: false };
    expect(supply(standing({ ...edited, power: "off" }), LINKED)).toEqual({
      state: "off",
      reason: "",
      toggle: "",
    });
  });

  /** A loaded railroad whose saved drawing is invalid built nothing, so ON
   *  waits for the drawing to be fixed (ADR-0085, decision 4). */
  it("refuses ON while the loaded railroad reads built: false", () => {
    for (const power of ["off", "draining"] as const) {
      expect(supply(standing({ power }), { ...LINKED, built: false })).toEqual({
        state: power,
        reason: "",
        toggle: "Fix the drawing first",
      });
    }
  });

  /** From on the toggle is the drain, and a supply that is on may always be
   *  taken off. */
  it("leaves the drain and the stop live while the railroad is not built", () => {
    expect(supply(standing({ power: "on" }), { ...LINKED, built: false })).toEqual({
      state: "on",
      reason: "",
      toggle: "",
    });
  });
});

/**
 * What a press on the power control asks `layout` for (ADR-0078). look's
 * toggle asks `off` from `on` and `on` from anything else, and its stop sign
 * asks `stopped`; the railroad's words for those are the drain, `on`, and the
 * emergency stop.
 */
describe("what a press on the power control asks for", () => {
  it("asks for the drain from on", () => {
    expect(asked("off")).toBe("draining");
  });

  /** From `draining` it ends the drain, and from `off` it is the one press
   *  that turns the railroad on. */
  it("asks for on from off and from draining", () => {
    expect(asked("on")).toBe("on");
  });

  /** The emergency stop: `off` at once, without a drain. */
  it("asks for off from the stop sign", () => {
    expect(asked("stopped")).toBe("off");
  });
});

/** The driving control: the railroad's mode as `layout` says it, by its
 *  glyph and tooltip, and the other one a press asks for (ADR-0079, #871). */
describe("the driving control", () => {
  it("shows manual and asks for automatic", () => {
    expect(driving("manual")).toEqual({
      icon: "person-fill",
      label: "Driving mode manual: press for automatic",
      next: "automatic",
      dead: false,
    });
  });

  it("shows automatic and asks for manual", () => {
    expect(driving("automatic")).toEqual({
      icon: "robot",
      label: "Driving mode automatic: press for manual",
      next: "manual",
      dead: false,
    });
  });

  /** A press against a mode not heard could ask for the one standing. It
   *  shows the person meanwhile, as the word showed MANUAL (#873). */
  it("is dead until layout has said", () => {
    expect(driving(null)).toEqual({
      icon: "person-fill",
      label: "Driving mode manual: press for automatic",
      next: "automatic",
      dead: true,
    });
  });
});

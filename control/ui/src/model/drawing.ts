/**
 * The drawing document, exactly as the store serves and takes it back
 * (store/DRAWING.md).
 *
 * The editor holds the document itself rather than a model of its own. A
 * second model would have to be converted both ways on every load and save,
 * and the conversion is where a symbol's comment, or a key the editor does
 * not know about, would quietly go missing.
 *
 * Nothing here derives anything. Which pin joins which is the document's, but
 * what that means — junctions, transits, what excludes what — comes from the
 * store's `/review` (EDITOR.md).
 */

import {
  PINS,
  POSITIONS,
  type Kind,
  type MotorisedKind,
  type Rotation,
} from "../symbols.generated.js";
import { isName } from "./rules.js";

/** A pin, written `<symbol>.<pin>`. */
export type PinRef = string;

/**
 * A wire is a pair of pins. The mapping form is for a wire that joins two
 * blocks, which is itself the connection holding their transit and so needs a
 * name.
 */
export type Wire =
  | [PinRef, PinRef]
  | { pins: [PinRef, PinRef]; connection: string };

export interface SymbolSpec {
  kind: Kind;
  /** The grid cell of the symbol's top-left square. */
  at?: [number, number];
  rot?: Rotation;
  flip?: boolean;
  /** Blocks. */
  length?: number;
  /**
   * A block's signals, keyed by the end each stands at (`A` or `B`) and
   * holding the address that signal answers to. An end carrying none is
   * absent: a signal is fixed wiring, and whether one is installed at an end
   * is a fact about the railroad
   * ([ADR-0022](../../../docs/adr/0022-a-symbol-carries-its-hardware-address.md)).
   */
  signals?: Record<string, string>;
  /**
   * The name the hardware watching a block end knows that sensor by, keyed by
   * the end. An end saying nothing is watched under `<block>.<end>`, which is
   * the string the topic uses everywhere, so only an end whose hardware names
   * its own sensors is written here
   * ([ADR-0063](../../../docs/adr/0063-the-desired-half-may-ask-for-what-the-observed-half-cannot-report.md)).
   */
  sensors?: Record<string, string>;
  /** A block's passing speed in scale km/h, one for both directions. Absent
   *  is no limit ([DRAWING.md](../../../docs/store/DRAWING.md)). */
  passing_speed?: number;
  /** A block's stopping speed in scale km/h. Absent is 30. */
  stopping_speed?: number;
  /** Where a train stopping in the block comes to rest. Absent is `far`, at
   *  the far sensor. */
  stop_position?: "far" | "centered";
  /** A portal's pairing label: two portals wearing one label join. */
  label?: string;
  /** What the hardware behind a motorised symbol answers to. */
  addr?: string;
  /** The junction this symbol belongs to. */
  connection?: string;
  /** Transit names, keyed by the symbol leg the way through takes. */
  names?: Record<string, string>;
}

/** A symbol's pins, which its kind fixes. */
export function pinsOf(spec: SymbolSpec): readonly string[] {
  return PINS[spec.kind];
}

/**
 * The kinds whose name is the user's to choose. A name is typed only where a
 * person has to say it out loud
 * ([ADR-0023](../../../docs/adr/0023-internal-names-are-minted-and-hidden.md)):
 * a block, which the operator names, the bus carries and a person places
 * trains in. Every other name is minted and hidden — a turnout and a slip are
 * addressed by `addr` rather than by their key
 * ([ADR-0022](../../../docs/adr/0022-a-symbol-carries-its-hardware-address.md)),
 * a fixed crossing has nothing to command, a pin and a terminal are wiring,
 * and a portal is known by its label. The hidden ones are still in the yaml and
 * still read in the netlist pane.
 */
const NAMED = new Set<Kind>(["block"]);

export function named(kind: Kind): boolean {
  return NAMED.has(kind);
}

/**
 * Whether a kind has a motor, and so carries the address hardware answers to
 * ([ADR-0022](../../../docs/adr/0022-a-symbol-carries-its-hardware-address.md)).
 * A turnout and both slips do; a fixed crossing has nothing to command and
 * takes none. The library's leg-to-position table is the roll of them, so
 * there is no second list here to fall out of step with it.
 */
export function motorised(kind: Kind): kind is MotorisedKind {
  return kind in POSITIONS;
}

/** A widget's kind: a text, a button or a toggle (ADR-0087). */
export type WidgetKind = "text" | "button" | "toggle";

/**
 * A widget, as the drawing writes it beside its symbols
 * ([DRAWING.md](../../../docs/store/DRAWING.md#widgets)). It has no pins and
 * no transits, so nothing derives from it, and it does not turn: `at` is all
 * its placement.
 */
export interface WidgetSpec {
  kind: WidgetKind;
  /** The grid cell it is drawn from. */
  at: [number, number];
  /** A text widget's: the size of its words, `normal` where absent. */
  text?: "small" | "normal" | "large";
  /** A text widget's: which way its words run from `at`, `center` where
   *  absent. */
  align?: "left" | "center" | "right";
  /** A text widget's text, or a toggle's position, `on` or `off`: what it
   *  shows until a row arrives. */
  default?: string;
  /** A button's, what a press sends. */
  payload?: string;
  /** A toggle's two payloads, which differ. */
  on?: string;
  off?: string;
}

export interface Drawing {
  drawing: string;
  units?: string;
  symbols: Record<string, SymbolSpec>;
  wires: Wire[];
  /** Absent in a drawing that has none. */
  widgets?: Record<string, WidgetSpec>;
  /**
   * The addresses whose position the hardware reports, each one some
   * symbol's `addr`
   * ([ADR-0097](../../../docs/adr/0097-a-reported-point-lies-where-device-point-says-and-a-train-waits-for-it.md)).
   * The flag is the address's and not a symbol's, so two symbols sharing an
   * address cannot disagree. Absent in a drawing that has none.
   */
  reported?: string[];
}

export function emptyDrawing(name: string): Drawing {
  return { drawing: name, symbols: {}, wires: [] };
}

/** Why a name cannot name a new drawing, or `null` for one that can. It
 *  becomes `layouts/<name>.drawing.yaml` under the store's root, and a taken
 *  name is refused rather than overwritten: overwriting deliberately is
 *  open-and-save. */
export function nameTrouble(name: string, taken: readonly string[]): string | null {
  if (name.includes("/")) return `'${name}' cannot name a file`;
  if (taken.includes(name)) return `'${name}' is already a railroad`;
  return null;
}

/**
 * Why a symbol name will not do, or `null` for one that will. The properties
 * dialog is the only place a symbol name is typed, so it is the only place a
 * collision can be made, and it asks this before it closes: a refusal read
 * across the screen was telling the author about a keystroke they had just
 * made (ADR-0023).
 *
 * `was` is the name being replaced, so applying a dialog nothing was typed
 * into is not a rename onto a name the drawing already has. `taken` is every
 * name the drawing holds, `was` among them.
 */
export function symbolTrouble(
  name: string,
  was: string,
  taken: readonly string[],
): string | null {
  if (name === "") return "a symbol needs a name";
  if (!isName(name)) return `'${name}' cannot name a symbol`;
  if (name !== was && taken.includes(name)) return `'${name}' is already taken`;
  return null;
}

/** Whether the hardware at an address reports its position: `false` for no
 *  address at all, which nothing can report on (ADR-0097). */
export function isReported(drawing: Drawing, addr: string | undefined): boolean {
  return addr !== undefined && (drawing.reported ?? []).includes(addr);
}

/**
 * Say whether an address is reported, in place. Every symbol wearing it
 * follows, the flag being the address's. Addresses no symbol wears any more
 * go with it: the store refuses a `reported` naming one, and a symbol whose
 * address changed leaves its old one behind rather than carrying the flag to
 * the new one. A drawing left with none writes no `reported` at all, which is
 * how it was before the first was set.
 */
export function setReported(drawing: Drawing, addr: string | undefined, on: boolean): void {
  const listed = new Set(drawing.reported ?? []);
  if (addr !== undefined && addr !== "") {
    if (on) listed.add(addr);
    else listed.delete(addr);
  }
  const worn = new Set(Object.values(drawing.symbols).map((spec) => spec.addr));
  const kept = [...listed].filter((one) => worn.has(one));
  if (kept.length > 0) drawing.reported = kept;
  else delete drawing.reported;
}

/** Drop from `reported` every address no symbol wears any more, as after a
 *  symbol is deleted or readdressed. */
export function pruneReported(drawing: Drawing): void {
  if (drawing.reported !== undefined) setReported(drawing, undefined, false);
}

export function clone(drawing: Drawing): Drawing {
  return structuredClone(drawing);
}

export function wirePins(wire: Wire): [PinRef, PinRef] {
  return Array.isArray(wire) ? wire : wire.pins;
}

export function wireConnection(wire: Wire): string | undefined {
  return Array.isArray(wire) ? undefined : wire.connection;
}

/** The two pins a wire joins, sorted, which is how one is identified. */
export function wireKey(wire: Wire): string {
  return [...wirePins(wire)].sort().join(" ");
}

export function symbolOf(pin: PinRef): string {
  return pin.slice(0, pin.indexOf("."));
}

export function pinName(pin: PinRef): string {
  return pin.slice(pin.indexOf(".") + 1);
}

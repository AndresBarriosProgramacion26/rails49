/**
 * The properties dialog: a symbol's name, and per kind what only that kind
 * has (EDITOR.md).
 *
 * **A name is typed only where a person has to say it out loud** (ADR-0023).
 * That is a block, which the operator names and the bus carries, and a portal
 * label, which is how a pair of mouths is known to be a pair. Every other name
 * — a turnout's, a slip's, a fixed crossing's, a pin's, a terminal's — is
 * minted and hidden (`named` in model/drawing.ts). A kind left with nothing to
 * edit does not open the dialog at all — an empty modal is worse than none,
 * and the netlist pane is where a hidden name is read.
 *
 * A turnout and a slip are left with something: `addr`, the address the
 * hardware behind the points answers to (ADR-0022). It is what the bus
 * commands them by, so it is theirs to type where their key is not. Beside it
 * is whether the hardware at that address reports its position (ADR-0097):
 * the drawing's `reported`, which is the address's and not the symbol's, so
 * every symbol wearing the address shows the same state, and typing another
 * address shows that one's. A fixed crossing has no motor and so still
 * holds nothing.
 *
 * A block's key is the name it is known by everywhere: on the canvas, in the
 * netlist, and as the prefix of every transit id in a trace. Renaming one is a
 * real change and every wire that names its pins is rewritten with it, which
 * is why they are minted short. A block is asked for two things more, per end:
 * the address of the signal standing there, where one stands there, and the
 * name the hardware watching that end knows its sensor by. Both are typed
 * where the person who knows them is (ADR-0022, ADR-0063). An end left empty
 * carries no signal rather than one with an empty address, and is watched
 * under `<block>.<end>` rather than under nothing. A block is also asked for
 * its passing speed, its stopping speed and its stop position, one set for
 * both directions. An empty speed and the far sensor are what a block that
 * gives none has, and are written out of the document.
 *
 * **Transit names are not edited here.** A drawing can still write one on a
 * symbol's leg and derivation honours it, but the dialog does not offer it: a
 * derived transit is named for the two block ends it joins, and those names
 * carry the context. Dropping the field leaves a fixed crossing with nothing
 * to set at all, so it opens no dialog.
 */

import { LitElement, html, nothing } from "lit";
import { customElement, property, state } from "lit/decorators.js";
import { live } from "lit/directives/live.js";
import { lookTheme, type LookDialog } from "@rails49/look";
import "@shoelace-style/shoelace/dist/components/button/button.js";
import "@shoelace-style/shoelace/dist/components/checkbox/checkbox.js";
import "@shoelace-style/shoelace/dist/components/input/input.js";
import "@shoelace-style/shoelace/dist/components/option/option.js";
import "@shoelace-style/shoelace/dist/components/select/select.js";

import {
  motorised,
  named,
  symbolTrouble,
  type SymbolSpec,
} from "../model/drawing.js";
import { STOPPING_SPEED_KMH, lengthTrouble, speedTrouble } from "../model/rules.js";
import { PINS, type Kind } from "../symbols.generated.js";
import { propertiesStyles } from "./tc-properties.styles.js";

/** A block's two speeds, the keys its spec holds them under. */
type SpeedKey = "passing_speed" | "stopping_speed";

/** What the dialog hands back: a new name where it changed, the spec, and
 *  for a motorised symbol whether its address is reported (ADR-0097). */
export interface Properties {
  was: string;
  name: string;
  spec: SymbolSpec;
  reported?: boolean;
}

@customElement("tc-properties")
export class TcProperties extends LitElement {
  static override styles = [lookTheme, propertiesStyles];

  /** The symbol being edited, or null when the dialog is closed. */
  @property({ attribute: false }) editing: { name: string; spec: SymbolSpec } | null =
    null;

  /** Every name the drawing holds, the one being edited among them. What a
   *  rename is refused against, the dialog being the only place a name is
   *  typed. */
  @property({ attribute: false }) taken: readonly string[] = [];

  /** The drawing's reported addresses (ADR-0097): what the `Reported` box
   *  starts from, for the address the symbol wears and for any typed. */
  @property({ attribute: false }) reported: readonly string[] = [];

  /** The length in mm that occupancy publishes for the block being edited,
   *  `null` where it publishes none. The Length field shows it and takes no
   *  typing; the drawing keeps the length it holds. */
  @property({ attribute: false }) published: number | null = null;

  @state() private draft: SymbolSpec = { kind: "block" };
  @state() private name = "";
  @state() private checked = false;

  override willUpdate(changed: Map<string, unknown>): void {
    if (changed.has("editing") && this.editing !== null) {
      this.draft = structuredClone(this.editing.spec);
      this.name = this.editing.name;
      this.checked = this.reports(this.draft.addr);
    }
    // A published length takes back a length typed before it arrived: Apply
    // writes the drawing's, and the field shows it again once the published
    // one goes.
    if (changed.has("published") && this.published !== null && this.editing !== null) {
      const { length: _typed, ...rest } = this.draft;
      const { length } = this.editing.spec;
      this.draft = length === undefined ? rest : { ...rest, length };
    }
  }

  private reports(addr: string | undefined): boolean {
    return addr !== undefined && this.reported.includes(addr);
  }

  override render() {
    if (this.editing === null) return nothing;
    return html`
      <look-dialog open label="Properties" @sl-after-hide=${this.afterHide}>
        ${named(this.draft.kind) ? this.nameField() : nothing}
        ${this.perKind()}
        <sl-button slot="footer" @click=${this.close}>Cancel</sl-button>
        <sl-button slot="footer" variant="primary" @click=${this.apply}>
          Apply
        </sl-button>
      </look-dialog>
    `;
  }

  /** The name field, and why what is in it will not do. The reason stands
   *  where the name was typed rather than in a panel across the screen, and it
   *  is shown as it is typed rather than only on Apply. */
  private nameField() {
    const trouble = this.nameTrouble;
    return html`
      <sl-input
        class=${trouble === null ? "" : "refused"}
        label="Name"
        help-text=${trouble ??
        "The id every transit through this symbol is prefixed with."}
        value=${this.name}
        @sl-input=${(event: Event) => {
          this.name = (event.target as HTMLInputElement).value;
        }}
      ></sl-input>
    `;
  }

  /** Why the name in the field will not do, or `null` where it will. Shown
   *  beside the Name field, which is where it was typed (ADR-0023). Nothing to
   *  say where the kind has no name to type (model/drawing.ts). */
  private get nameTrouble(): string | null {
    if (this.editing === null || !named(this.draft.kind)) return null;
    return symbolTrouble(this.name, this.editing.name, this.taken);
  }

  /**
   * Why a block's length will not do, or `null` where it will, for a kind
   * that has no length and for a block with a published length, whose field
   * takes no typing. Shown beside the Length field, which is where it was
   * typed (ADR-0023).
   *
   * The store refuses one that is not a positive whole number, so a `0` typed
   * into the field used to be written onto the drawing and answered with a
   * 400 on the save — the same keystroke reported from across the network
   * instead of beside the field. It is answered on its own rather than after
   * the name, so a name the drawing will not take does not hide a length it
   * will not take either.
   */
  private get lengthTrouble(): string | null {
    if (this.editing === null || this.draft.kind !== "block") return null;
    if (this.published !== null) return null;
    return lengthTrouble(this.draft.length ?? 0);
  }

  /** Why a block's speed will not do, or `null`: an empty field has none
   *  to refuse. */
  private speedTroubleOf(key: SpeedKey): string | null {
    const kmh = this.draft[key];
    if (this.editing === null || this.draft.kind !== "block") return null;
    if (kmh === undefined) return null;
    return speedTrouble(kmh);
  }

  private perKind() {
    if (this.draft.kind === "block") return this.block();
    if (this.draft.kind === "portal") {
      return html`
        <sl-input
          label="Portal label"
          help-text="Two portals with the same label join their wires as if directly connected."
          value=${this.draft.label ?? ""}
          @sl-input=${this.take("label")}
        ></sl-input>
      `;
    }
    if (motorised(this.draft.kind)) {
      return html`
        <sl-input
          label="Address"
          help-text="What the points answer to. A DCC accessory number is a string that happens to be digits."
          value=${this.draft.addr ?? ""}
          @sl-input=${(event: Event) => {
            this.take("addr")(event);
            // The flag is the address's: another address shows its own,
            // rather than carrying this one's over (ADR-0097).
            this.checked = this.reports(this.draft.addr);
          }}
        ></sl-input>
        <sl-checkbox
          help-text="The hardware at this address says where the point lies, and trains wait for it."
          ?checked=${this.checked}
          ?disabled=${!this.draft.addr}
          @sl-change=${(event: Event) => {
            this.checked = (event.target as HTMLInputElement).checked;
          }}
          >Reported</sl-checkbox
        >
      `;
    }
    // Every other kind is drawn one way, so there is nothing per-kind to set.
    return nothing;
  }

  private block() {
    return html`
      ${this.length()}
      ${PINS.block.map((end) => this.signal(end))}
      ${PINS.block.map((end) => this.sensor(end))}
      ${this.speed("passing_speed", "Passing speed", "no limit")}
      ${this.speed("stopping_speed", "Stopping speed", String(STOPPING_SPEED_KMH))}
      <sl-select
        label="Stop position"
        hoist
        .value=${live(this.draft.stop_position ?? "far")}
        @sl-change=${(event: Event) => {
          const { value } = event.target as HTMLSelectElement;
          const { stop_position: _gone, ...rest } = this.draft;
          this.draft = value === "centered" ? { ...rest, stop_position: "centered" } : rest;
        }}
      >
        <sl-option value="far">At the far sensor</sl-option>
        <sl-option value="centered">Centered</sl-option>
      </sl-select>
    `;
  }

  /** A block's length in mm: the published one, read-only, where occupancy
   *  measures the block, and the drawing's, typed, everywhere else. */
  private length() {
    if (this.published !== null) {
      return html`
        <sl-input
          type="number"
          label="Length"
          help-text="Occupancy measures this block."
          readonly
          value=${String(this.published)}
        ></sl-input>
      `;
    }
    const trouble = this.lengthTrouble;
    return html`
      <sl-input
        type="number"
        class=${trouble === null ? "" : "refused"}
        label="Length"
        help-text=${trouble ?? nothing}
        value=${String(this.draft.length ?? 0)}
        @sl-input=${(event: Event) => {
          this.draft = {
            ...this.draft,
            length: Number((event.target as HTMLInputElement).value),
          };
        }}
      ></sl-input>
    `;
  }

  /** The address of the signal at one end of a block. One field per end, in
   *  end order, so which end is being addressed is read rather than worked
   *  out; empty is an end no signal stands at. */
  private signal(end: string) {
    return html`
      <sl-input
        label="Signal at ${end}"
        help-text="What the signal at this end answers to. Empty where no signal stands there."
        value=${this.draft.signals?.[end] ?? ""}
        @sl-input=${(event: Event) => {
          this.draft = {
            ...this.draft,
            signals: {
              ...this.draft.signals,
              [end]: (event.target as HTMLInputElement).value,
            },
          };
        }}
      ></sl-input>
    `;
  }

  /** The name the hardware watching one end knows its sensor by. Empty is the
   *  default, `<block>.<end>`, shown as the placeholder so the end reads as
   *  watched rather than as unwatched, and following the name as it is typed:
   *  the drawing writes nothing where the two agree (ADR-0063). */
  private sensor(end: string) {
    return html`
      <sl-input
        label="Sensor at ${end}"
        help-text="What the hardware watching this end calls its sensor. Empty where it is called after the block end."
        placeholder=${`${this.name}.${end}`}
        value=${this.draft.sensors?.[end] ?? ""}
        @sl-input=${(event: Event) => {
          this.draft = {
            ...this.draft,
            sensors: {
              ...this.draft.sensors,
              [end]: (event.target as HTMLInputElement).value,
            },
          };
        }}
      ></sl-input>
    `;
  }

  /** A block's passing or stopping speed in scale km/h. Empty is what a
   *  block that gives none has, shown as the placeholder, and is written out
   *  of the document. */
  private speed(key: SpeedKey, label: string, placeholder: string) {
    const trouble = this.speedTroubleOf(key);
    return html`
      <sl-input
        type="number"
        class=${trouble === null ? "" : "refused"}
        label=${label}
        placeholder=${placeholder}
        help-text=${trouble ?? "In scale km/h, one for both directions."}
        value=${String(this.draft[key] ?? "")}
        @sl-input=${(event: Event) => {
          const { value } = event.target as HTMLInputElement;
          const { [key]: _gone, ...rest } = this.draft;
          this.draft = value === "" ? rest : { ...rest, [key]: Number(value) };
        }}
      ></sl-input>
    `;
  }

  private take(key: "label" | "addr") {
    return (event: Event) => {
      this.draft = {
        ...this.draft,
        [key]: (event.target as HTMLInputElement).value,
      };
    };
  }

  private apply(): void {
    if (this.editing === null) return;
    // A name the drawing will not take, or a length or speed the store will
    // not, leaves the dialog open holding it, so it can be corrected where it
    // was typed (ADR-0023).
    if (
      this.nameTrouble !== null ||
      this.lengthTrouble !== null ||
      this.speedTroubleOf("passing_speed") !== null ||
      this.speedTroubleOf("stopping_speed") !== null
    ) {
      return;
    }
    this.dispatchEvent(
      new CustomEvent<Properties>("properties", {
        detail: {
          was: this.editing.name,
          name: this.name,
          spec: tidy(this.draft),
          ...(motorised(this.draft.kind) ? { reported: this.checked } : {}),
        },
        bubbles: true,
        composed: true,
      }),
    );
    this.close();
  }

  /** Only the dialog's own `sl-after-hide` closes it, the one that comes
   *  once it is no longer open: a select's dropdown sends one too, and it
   *  bubbles here. */
  private afterHide(event: Event): void {
    if (!(event.currentTarget as LookDialog).open) this.close();
  }

  private close(): void {
    this.dispatchEvent(
      new CustomEvent("properties-closed", { bubbles: true, composed: true }),
    );
  }
}

/** Whether a kind has anything to edit: a name of its own, a portal's label,
 *  or a motor's address. A pin, a terminal and a fixed crossing have none of
 *  them, and the menu offers them no properties. */
export function editable(kind: Kind): boolean {
  return named(kind) || kind === "portal" || motorised(kind);
}

/** Drop what the drawing schema would refuse: an empty label is not a name,
 *  and an empty mapping is a key the file does not need. A cleared address
 *  is no address rather than an empty one — a drawing with none is valid, an
 *  end whose signal field was left empty carries no signal, and an end whose
 *  sensor field was left empty is watched under the default. */
function tidy(spec: SymbolSpec): SymbolSpec {
  const tidied: SymbolSpec = { ...spec };
  if (!tidied.label) delete tidied.label;
  if (!tidied.addr) delete tidied.addr;
  if (tidied.names && Object.keys(tidied.names).length === 0) {
    delete tidied.names;
  }
  for (const key of ["signals", "sensors"] as const) {
    const written = tidied[key];
    if (!written) continue;
    const kept = Object.fromEntries(
      Object.entries(written).filter(([, addr]) => addr !== ""),
    );
    if (Object.keys(kept).length === 0) delete tidied[key];
    else tidied[key] = kept;
  }
  return tidied;
}

declare global {
  interface HTMLElementTagNameMap {
    "tc-properties": TcProperties;
  }
}

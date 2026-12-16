/**
 * The Setup and Top speed parts of a locomotive's Decoder section
 * (ui/STOCK.md, rails49/.github#116, #1638): whether the decoder is set up
 * and its make, the press that sets it up, its top speed numbers and verdict,
 * and the press that adjusts its top speed.
 *
 * It reads no document and no bus: `tc-decoder` hands it the record, and
 * from the decoder's status the curve row's highest speed measured and
 * estimate, the setup row and the makes. A press goes up as a `decoder-wanted` event, which the
 * app hands to `Session.pressDecoder`.
 */

import "@shoelace-style/shoelace/dist/components/button/button.js";
import "@shoelace-style/shoelace/dist/components/option/option.js";
import "@shoelace-style/shoelace/dist/components/select/select.js";
import { LitElement, html, nothing, type PropertyValues } from "lit";
import { customElement, property, state } from "lit/decorators.js";
import { live } from "lit/directives/live.js";
import { lookTheme } from "@rails49/look";

import {
  ADJUST_WHERE,
  AGAIN_HINT,
  BUSY,
  isSetUp,
  MAKE_HINT,
  MAKES_UNSAID,
  notRunning,
  numbersLine,
  outcome,
  passesSince,
  RECOGNISE,
  RUN_FIRST,
  SET_UP_FIRST,
  SETUP_WHERE,
  setupLine,
  verdict,
  verdictWords,
  type ListedMake,
  type SetupRow,
} from "../model/decoder-setup.js";
import type { Scale } from "../model/settings.js";
import { MAX_SPEED } from "../model/stock.js";
import type { DecoderDoc } from "../model/store.js";
import type { DecoderAction } from "../model/trace.js";
import { decoderSetupStyles } from "./tc-decoder-setup.styles.js";

/** The detail of a `decoder-wanted` event: the press `Session.pressDecoder`
 *  publishes. `make` is left out where none goes with it. */
export interface DecoderWanted {
  addr: string;
  action: DecoderAction;
  make?: string;
}

/** The Make picker's value for *Recognise it*: an `sl-select` takes no
 *  empty value. It stands for no make chosen. */
const RECOGNISE_VALUE = "recognise";

@customElement("tc-decoder-setup")
export class TcDecoderSetup extends LitElement {
  static override styles = [lookTheme, decoderSetupStyles];

  /** The decoder's address. */
  @property({ attribute: false }) addr = "";

  /** The record as `tc-decoder` last read it, `null` where the store has
   *  none. */
  @property({ attribute: false }) record: DecoderDoc | null = null;

  /** The curve row's highest speed measured for the address, mm/s. */
  @property({ attribute: false }) measured: number | null = null;

  /** The curve row's estimated top speed for the address, mm/s. */
  @property({ attribute: false }) estimated: number | null = null;

  /** The car's maximum speed in scale km/h. */
  @property({ attribute: false }) maxSpeed = MAX_SPEED;

  @property({ attribute: false }) scale: Scale | null = null;

  /** Whether `curves` publishes a curve row for the address. It publishes
   *  one for every addressed locomotive car of the railroad it runs, and
   *  drops a `decoder_wanted` for any other address. */
  @property({ attribute: false }) hasCurve = false;

  /** The setup row of the address. */
  @property({ attribute: false }) setup: SetupRow | null = null;

  /** The makes row's list. */
  @property({ attribute: false }) makes: readonly ListedMake[] | null = null;

  /** Whether any decoder's action runs (`DecoderStatus.busy`). */
  @property({ attribute: false }) busy = false;

  /** The `make` chosen for the next setup, `""` for Recognise it. It stays
   *  until another address is shown. */
  @state() private picked = "";

  override willUpdate(changed: PropertyValues<this>): void {
    if (changed.has("addr")) this.picked = "";
  }

  override render() {
    const set = isSetUp(this.record);
    const why = !this.hasCurve ? notRunning(this.addr) : this.busy ? BUSY : null;
    return html`
      <div class="part setup">
        <h4>Setup</h4>
        <p class="line">${setupLine(this.record, this.makes)}</p>
        <div class="pick">
          <sl-select
            class="next-make field"
            label="Make"
            .value=${live(this.picked === "" ? RECOGNISE_VALUE : this.picked)}
            @sl-change=${(event: Event) => {
              const value = (event.target as HTMLSelectElement).value;
              this.picked = value === RECOGNISE_VALUE ? "" : value;
            }}
          >
            <sl-option value=${RECOGNISE_VALUE}>${RECOGNISE}</sl-option>
            ${(this.makes ?? []).map(
              ({ make, name }) => html`<sl-option value=${make}>${name}</sl-option>`,
            )}
          </sl-select>
          ${this.button("set-up", set ? "Set up again" : "Set up decoder", "setup", why)}
        </div>
        <p class="hint">${this.makes === null ? MAKES_UNSAID : MAKE_HINT}</p>
        <p class="hint">${SETUP_WHERE}</p>
        ${set ? html`<p class="hint">${AGAIN_HINT}</p>` : nothing}
        ${this.row("setup")}
      </div>
      <div class="part top-speed">
        <h4>Top speed</h4>
        <p class="numbers">
          ${numbersLine(
            this.record?.measurements.length ?? 0,
            passesSince(this.record),
            this.measured,
            this.estimated,
            this.maxSpeed,
            this.scale,
          )}
        </p>
        ${set
          ? html`<p class="verdict">
                ${verdictWords(verdict(this.estimated, this.maxSpeed, this.scale), this.maxSpeed)}
              </p>
              ${this.button(
                "adjust",
                "Adjust top speed",
                "adjust",
                why ?? (this.estimated === null ? RUN_FIRST : null),
              )}
              <p class="hint">${ADJUST_WHERE}</p>`
          : html`<p class="hint">${SET_UP_FIRST}</p>`}
        ${this.row("adjust")}
      </div>
    `;
  }

  /** A button of class `className`, and beside it why it is disabled, where
   *  it is. */
  private button(className: string, words: string, action: DecoderAction, why: string | null) {
    return html`
      <div class="buttons">
        <sl-button
          class=${className}
          ?disabled=${why !== null}
          @click=${() => this.pressed(action)}
        >
          ${words}
        </sl-button>
        ${why === null ? nothing : html`<span class="why">${why}</span>`}
      </div>
    `;
  }

  /** What `curves` last said of an action on this decoder, where it was
   *  `action`. */
  private row(action: DecoderAction) {
    const setup = this.setup;
    if (setup === null || setup.action !== action) return nothing;
    const { detail } = setup;
    return html`
      <p class="state ${setup.state === "failed" ? "trouble" : ""}">${outcome(setup)}</p>
      ${detail === null ? nothing : html`<p class="detail">${detail}</p>`}
    `;
  }

  /** A button pressed: the press sent up, the make chosen with a setup. */
  private pressed(action: DecoderAction): void {
    const detail: DecoderWanted =
      action === "setup" && this.picked !== ""
        ? { addr: this.addr, action, make: this.picked }
        : { addr: this.addr, action };
    this.dispatchEvent(
      new CustomEvent<DecoderWanted>("decoder-wanted", { detail, bubbles: true, composed: true }),
    );
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "tc-decoder-setup": TcDecoderSetup;
  }
}

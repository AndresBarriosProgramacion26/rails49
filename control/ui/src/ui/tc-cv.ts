/**
 * A locomotive's CV section in the car editor (ui/STOCK.md, #1614): one CV
 * read or written by number, on the programming track or the main.
 *
 * It sends a request up as a `cv-wanted` event, which the app hands to
 * `Session.pressCv`, and takes the answer the view hands down
 * (`DecoderStatus.cvAnswer`) where its `id` is the one it waits for. A request
 * with no answer within `ANSWER_LIMIT_MS` has failed. It is, with the
 * decoder setup (`tc-decoder-setup`), one of the two parts of the stock view
 * whose presses are published on the bus.
 */

import "@shoelace-style/shoelace/dist/components/button/button.js";
import "@shoelace-style/shoelace/dist/components/input/input.js";
import type SlInput from "@shoelace-style/shoelace/dist/components/input/input.js";
import "@shoelace-style/shoelace/dist/components/option/option.js";
import "@shoelace-style/shoelace/dist/components/select/select.js";
import type SlSelect from "@shoelace-style/shoelace/dist/components/select/select.js";
import { LitElement, html, nothing, type PropertyValues } from "lit";
import { customElement, property, state } from "lit/decorators.js";
import { live } from "lit/directives/live.js";
import { lookTheme } from "@rails49/look";

import {
  ANSWER_LIMIT_MS,
  answered,
  asking,
  CV_MAX,
  CV_REFUSED,
  cvId,
  VALUE_MAX,
  VALUE_REFUSED,
  wholeIn,
  type CvAnswer,
  type CvRequest,
  type CvTrack,
} from "../model/cv.js";
import { neverRefusal, type ListedMake } from "../model/decoder-setup.js";
import { cvStyles } from "./tc-cv.styles.js";

/** The line under the buttons: its words, and whether they say a failure. */
interface Line {
  text: string;
  failed: boolean;
}

@customElement("tc-cv")
export class TcCv extends LitElement {
  static override styles = [lookTheme, cvStyles];

  /** The car's address. */
  @property({ attribute: false }) addr = "";

  /** The last answer to a CV request of this page (`DecoderStatus.cvAnswer`). */
  @property({ attribute: false }) answer: CvAnswer | null = null;

  /** The make of the car's decoder as the makes row lists it, `null` where
   *  the record has none, the row has not arrived or the row does not list
   *  it. A write it lists under `never` is not sent. */
  @property({ attribute: false }) make: ListedMake | null = null;

  /** The CV number as typed. */
  @state() private cv = "";

  /** The value as typed. */
  @state() private value = "";

  @state() private track: CvTrack = "programming";

  /** The request sent and not yet answered, `null` for none. */
  @state() private waiting: CvRequest | null = null;

  /** The line shown, `null` before the first press. */
  @state() private line: Line | null = null;

  /** The timer that counts the waiting request failed. */
  private timer: ReturnType<typeof setTimeout> | undefined;

  override willUpdate(changed: PropertyValues<this>): void {
    if (changed.has("addr")) {
      clearTimeout(this.timer);
      this.cv = "";
      this.value = "";
      this.track = "programming";
      this.waiting = null;
      this.line = null;
      return;
    }
    const answer = this.answer;
    if (!changed.has("answer") || answer === null || this.waiting?.id !== answer.id) return;
    clearTimeout(this.timer);
    this.line = { text: answered(this.waiting, answer), failed: answer.failed !== null };
    this.waiting = null;
  }

  override disconnectedCallback(): void {
    super.disconnectedCallback();
    clearTimeout(this.timer);
  }

  override render() {
    const main = this.track === "main";
    const busy = this.waiting !== null;
    return html`
      <div class="field">
        <div class="fields">
          <sl-input
            class="cv"
            label="Number"
            inputmode="numeric"
            placeholder=${`1 to ${CV_MAX}`}
            .value=${live(this.cv)}
            @sl-change=${(event: Event) => {
              this.cv = (event.target as SlInput).value;
            }}
          ></sl-input>
          <sl-input
            class="value"
            label="Value"
            inputmode="numeric"
            placeholder=${`0 to ${VALUE_MAX}`}
            .value=${live(this.value)}
            @sl-change=${(event: Event) => {
              this.value = (event.target as SlInput).value;
            }}
          ></sl-input>
          <sl-select
            class="track"
            label="Track"
            .value=${live(this.track)}
            @sl-change=${(event: Event) => {
              this.track = (event.target as SlSelect).value as CvTrack;
            }}
          >
            <sl-option value="programming">Programming track</sl-option>
            <sl-option value="main">Main</sl-option>
          </sl-select>
        </div>
        <p class="hint">
          ${main
            ? `Writes to address ${this.addr} wherever the locomotive stands.`
            : "Reads or writes whichever decoder stands on the programming track."}
        </p>
        <div class="presses">
          <sl-button class="read" ?disabled=${main || busy} @click=${() => this.pressed(false)}>
            Read
          </sl-button>
          <sl-button class="write" ?disabled=${busy} @click=${() => this.pressed(true)}>
            Write
          </sl-button>
          ${main ? html`<span class="why">Read works on the programming track only.</span>` : nothing}
        </div>
        ${this.shown()}
      </div>
    `;
  }

  /** The line under the buttons. */
  private shown() {
    if (this.waiting !== null) return html`<p class="hint waiting">${asking(this.waiting)}</p>`;
    if (this.line === null) return nothing;
    return this.line.failed
      ? html`<p class="trouble">${this.line.text}</p>`
      : html`<p class="answer">${this.line.text}</p>`;
  }

  /** Read or Write pressed: the fields checked, and the request sent up. */
  private pressed(write: boolean): void {
    const cv = wholeIn(this.cv, 1, CV_MAX);
    if (cv === null) {
      this.line = { text: CV_REFUSED, failed: true };
      return;
    }
    const value = write ? wholeIn(this.value, 0, VALUE_MAX) : null;
    if (write && value === null) {
      this.line = { text: VALUE_REFUSED, failed: true };
      return;
    }
    const never = value === null ? null : neverRefusal(this.make, cv, value);
    if (never !== null) {
      this.line = { text: never, failed: true };
      return;
    }
    const request: CvRequest = {
      id: cvId(),
      track: this.track,
      ...(this.track === "main" ? { addr: this.addr } : {}),
      cv,
      ...(value === null ? {} : { value }),
    };
    this.waiting = request;
    this.timer = setTimeout(() => {
      if (this.waiting !== request) return;
      this.line = { text: answered(request, null), failed: true };
      this.waiting = null;
    }, ANSWER_LIMIT_MS);
    this.dispatchEvent(
      new CustomEvent<CvRequest>("cv-wanted", { detail: request, bubbles: true, composed: true }),
    );
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "tc-cv": TcCv;
  }
}

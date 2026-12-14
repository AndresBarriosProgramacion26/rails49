/**
 * The **journal** view's controls: the period, the toggle, the reload, the
 * file's size and the download.
 *
 * **It decides nothing.** Which period is read, whether the routine lines are
 * shown and when the journal is asked for again are the view's, kept there and
 * handed down; a press hands the answer up (`dccex-journal.ts`). One direction
 * each, the way the **rail** hands a **view** up — a control that kept its
 * own answer would draw one period while the table counted another.
 *
 * **The periods are one list.** The three spans, every **build** the journal
 * carries and every day it has a line on are the same kind of answer — which
 * lines are read — so they are one chooser rather than several controls
 * (`incidents.js`'s `choices()`).
 *
 * **The download is the browser's own fetch.** It is a link to the face's
 * address with `download` on it, so the file a person keeps is the bytes the
 * mirror served and not something this page rendered (ADR-0022 d.4,
 * `face.ts`).
 */

import { lookTheme } from "@rails49/look";
import "@shoelace-style/shoelace/dist/components/button/button.js";
import "@shoelace-style/shoelace/dist/components/option/option.js";
import "@shoelace-style/shoelace/dist/components/select/select.js";
import type SlSelect from "@shoelace-style/shoelace/dist/components/select/select.js";
import "@shoelace-style/shoelace/dist/components/switch/switch.js";
import type SlSwitch from "@shoelace-style/shoelace/dist/components/switch/switch.js";
import { LitElement, html, type TemplateResult } from "lit";

import { JOURNAL_PATH } from "../face.js";
import { DOWNLOADS, RELOADS, ROUTINE, size } from "../incidents.js";
import { controlsStyles } from "./dccex-controls.styles.js";

/** What the chooser is labelled. The word is the one the glossary spends on
 *  the thing a reading is made over. */
const PERIOD = "period";

/** What the file the download link points at is called where a browser is left
 *  to name it. The journal is one JSON object per line (ADR-0022 d.1). */
const FILE = "journal.jsonl";

export class DccexControls extends LitElement {
  static override readonly styles = [lookTheme, controlsStyles];

  static override readonly properties = {
    choices: { attribute: false },
    choice: { attribute: false },
    picks: { attribute: false },
    routine: { attribute: false },
    toggles: { attribute: false },
    bytes: { attribute: false },
    reloads: { attribute: false },
  };

  /** The periods on offer: the spans, and one per build in the journal. */
  choices: readonly string[] = [];

  /** Which of them is being read, as the view hands it down. */
  choice = "";

  /** What picks one. A control nobody handed one to picks nothing: the period
   *  is the view's, and chrome that wrote it would be a second answer to which
   *  lines are counted. */
  picks: (choice: string) => void = () => {};

  /** Whether the lines no incident took are rows as well. */
  routine = false;

  /** What turns them on and off. */
  toggles: (routine: boolean) => void = () => {};

  /** How big the journal is, or `null` where the face has not served it — a
   *  size drawn for a file nobody read would be a reading nobody took
   *  (ADR-0009 d.2). */
  bytes: number | null = null;

  /** What asks the face for the journal again. */
  reloads: () => void = () => {};

  override render(): TemplateResult {
    return html`
      <div class="controls">
        <sl-select
          class="choices"
          size="large"
          label=${PERIOD}
          value=${String(this.choices.indexOf(this.choice))}
          @sl-change=${this.#chosen}
        >
          ${this.choices.map(
            (choice: string, at: number) => html`
              <sl-option value=${String(at)}>${choice}</sl-option>
            `,
          )}
        </sl-select>
        <sl-switch
          class="toggle"
          size="large"
          ?checked=${this.routine}
          @sl-change=${this.#toggled}
          >${ROUTINE}</sl-switch
        >
        <sl-button class="reloads" size="large" @click=${this.#reloads}
          >${RELOADS}</sl-button
        >
        <span class="size">${this.bytes === null ? "" : size(this.bytes)}</span>
        <a class="downloads" href=${JOURNAL_PATH} download=${FILE}>
          ${DOWNLOADS}
        </a>
      </div>
    `;
  }

  /** A period chosen, handed up as the word it is. An option's value is
   *  where it is in the list, because Shoelace takes no space in a value and
   *  `last day` has one. */
  readonly #chosen = (event: Event): void => {
    const at = Number((event.target as SlSelect).value);
    const choice = this.choices[at];
    if (choice !== undefined) {
      this.picks(choice);
    }
  };

  /** The routine lines asked for, or given up. */
  readonly #toggled = (event: Event): void => {
    this.toggles((event.target as SlSwitch).checked);
  };

  /** The journal asked for again. What is in front of a person is what the
   *  face last served, so this is the one way to see a line written since
   *  (ADR-0010 d.1: the page asks). */
  readonly #reloads = (): void => {
    this.reloads();
  };
}

customElements.define("dccex-controls", DccexControls);

declare global {
  interface HTMLElementTagNameMap {
    "dccex-controls": DccexControls;
  }
}

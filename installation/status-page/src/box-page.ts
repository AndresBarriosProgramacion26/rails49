// The page: look's shell and band, and the status `GET /box/status` answered.
// It holds the status and whether `box` answers, and passes both down to the
// groups it draws as `.status` and `.answering`. The release group is
// `box-release`, and `box-progress` while a run goes. The setup form is
// hidden while a run goes.
//
// It fetches the status every 2 seconds while a run or a download goes or
// while `box` does not answer, and every 30 seconds otherwise. A fetch `box`
// does not answer in 5 seconds fails. Where fetches overlap, only the answer
// of the one started last is kept. While `box` does not answer it keeps the
// status it last showed and says so above it, and after 3 minutes from its
// last answer says that too.
// It reloads once when the box runs an installation commit other than the
// one the page was built from; an empty commit on either side never reloads.
//
// A group asks for a press with a `box-press` event (`press.ts`). The page
// posts it, form-encoded, and fetches the status at once after. A refusal's
// sentence is shown among the errors until a press succeeds.

import "@rails49/look";
import { css, html, LitElement, nothing, type TemplateResult } from "lit";

import "./box-facts.js";
import "./box-messages.js";
import "./box-progress.js";
import "./box-release.js";
import "./box-setup.js";
import "./box-stacks.js";
import { COMMIT } from "./commit.js";
import type { Press } from "./press.js";
import type { Status } from "./status.js";

const TITLE = "Server (box) status & updates";

/** How long `box` may not answer before the page says so. */
const QUIET = 3 * 60_000;

/** How long a fetch of the status waits for `box`. */
const PATIENCE = 5_000;

export class BoxPage extends LitElement {
  static override readonly styles = css`
    :host {
      display: block;
    }

    main {
      margin: 0 auto;
      max-width: 48rem;
      padding: 2rem 1.5rem;
    }

    .restarting {
      font-weight: var(--sl-font-weight-semibold);
    }

    h2 {
      font-size: var(--sl-font-size-large);
      margin: 2rem 0 1rem;
    }

    a {
      color: inherit;
    }
  `;

  static override readonly properties = {
    status: { state: true },
    answering: { state: true },
    refusal: { state: true },
  };

  /** What `box` last answered, or null before it has. */
  status: Status | null = null;

  /** Whether `box` answered the last fetch. False until it has. */
  answering = false;

  /** Why `box` refused the last press, in its sentence, or null. */
  refusal: string | null = null;

  /** The installation commit the page was built from, empty where the build
   *  named none. */
  commit = COMMIT;

  /** Loads the page again, from `box`. */
  reload: () => void = () => location.reload();

  /** Whether the last fetch failed. */
  #failing = false;

  /** When `box` last answered, or when the page was made before it has. */
  #answered = Date.now();

  /** How many fetches of the status have started. */
  #fetches = 0;

  #timer: ReturnType<typeof setTimeout> | undefined;

  #reloaded = false;

  constructor() {
    super();
    this.addEventListener("box-press", (event) => void this.#press((event as CustomEvent<Press>).detail));
  }

  /** Posts a press, keeps a refusal's sentence, and fetches the status. */
  async #press({ route, body }: Press): Promise<void> {
    try {
      const answer = await fetch(route, {
        method: "POST",
        headers: { "content-type": "application/x-www-form-urlencoded" },
        body,
      });
      if (answer.status === 409) this.refusal = await answer.text();
      else if (answer.ok) this.refusal = null;
    } catch {
      // The fetch after it says whether the box answers.
    }
    await this.refresh();
  }

  override connectedCallback(): void {
    super.connectedCallback();
    void this.refresh();
  }

  override disconnectedCallback(): void {
    super.disconnectedCallback();
    clearTimeout(this.#timer);
  }

  /** Fetches the status now, as after a press, and the next one after the
   *  usual wait. */
  async refresh(): Promise<void> {
    const started = ++this.#fetches;
    try {
      const answer = await fetch("/box/status", { signal: AbortSignal.timeout(PATIENCE) });
      if (!answer.ok) throw new Error(`GET /box/status answered ${answer.status}`);
      const status = (await answer.json()) as Status;
      if (started !== this.#fetches) return;
      this.status = status;
      const runs = this.status.stacks.find((stack) => stack.stack === "installation")?.commit;
      if (runs && this.commit && runs !== this.commit && !this.#reloaded) {
        this.#reloaded = true;
        this.reload();
      }
      this.answering = true;
      this.#failing = false;
      this.#answered = Date.now();
    } catch {
      if (started !== this.#fetches) return;
      this.answering = false;
      this.#failing = true;
      // The sentence changes with the time alone.
      this.requestUpdate();
    }
    const often = !this.answering || this.status?.updating?.running || this.status?.download?.running;
    clearTimeout(this.#timer);
    if (this.isConnected) this.#timer = setTimeout(() => void this.refresh(), often ? 2_000 : 30_000);
  }

  override updated(): void {
    document.title = this.status ? `${TITLE}: ${this.status.name}` : TITLE;
  }

  /** What the page says while `box` does not answer. */
  #restarting(): TemplateResult | typeof nothing {
    if (!this.#failing) return nothing;
    const said =
      Date.now() - this.#answered >= QUIET ? "The box has not answered for 3 minutes." : "The box is restarting.";
    return html`<p class="restarting">${said}</p>`;
  }

  override render(): TemplateResult {
    return html`
      <look-shell>
        <look-band ui="status" help="https://github.com/rails49/rails49/tree/main/installation#the-status-page">
          <look-about name=${this.status?.name ?? ""}></look-about>
        </look-band>
        <main>
          ${this.#restarting()}
          <box-messages .status=${this.status} .refusal=${this.refusal}></box-messages>
          <h2>Release and setup</h2>
          ${this.status?.updating?.running
            ? html`<box-progress .status=${this.status}></box-progress>`
            : html`<box-release .status=${this.status} .answering=${this.answering}></box-release>`}
          ${this.status && !this.status.updating?.running
            ? html`<box-setup .status=${this.status} .answering=${this.answering}></box-setup>`
            : nothing}
          <h2>Status</h2>
          <box-stacks .status=${this.status}></box-stacks>
          <box-facts .status=${this.status}></box-facts>
          <p><a href="/box/bundle" download>Download the log bundle</a></p>
        </main>
      </look-shell>
    `;
  }
}

customElements.define("box-page", BoxPage);

declare global {
  interface HTMLElementTagNameMap {
    "box-page": BoxPage;
  }
}

import { LitElement, html, css } from 'lit';
import { lookTheme } from '@rails49/look';
import { CHECKED_REASONS } from '@rails49/r49';
import { customElement, property, state } from 'lit/decorators.js';
import { FINDING_COLOR, FINDING_LABEL, describeQueuedFinding } from './findingsQueue.js';
import type { QueuedFinding } from './findingsQueue.js';
import { isInsideOpenDialog, isTypingTarget } from './keyboard.js';
import '@shoelace-style/shoelace/dist/components/button/button.js';
import '@shoelace-style/shoelace/dist/components/tooltip/tooltip.js';

/** Detail of `rr-findings-step`: one finding on, or one back. */
export interface FindingsStepDetail {
  readonly delta: 1 | -1;
}

/** Detail of `rr-findings-reason`: the reason for the checked point just set. */
export interface FindingsReasonDetail {
  readonly reason: string;
}

/** What the bar says of one open findings file. */
export interface FindingsFileSummary {
  /** What the file is, such as `Predictions`. */
  readonly name: string;
  /** The file's r49 commit; `null` for a run from a local path. */
  readonly r49Commit: string | null;
  /** The file's entries for other archives. */
  readonly elsewhere: number;
}

/**
 * The editor's bar for the open findings files (#439, #440): each file's r49
 * commit and its entries for other archives, the current finding's kind,
 * score and description, the count of findings hidden by checked points, the
 * step back and on, and the label-is-right button (#441). After a check it
 * offers r49's reasons for the point just set, in r49's order, each with its
 * digit key (#462), until a reason is picked or the next step. With a row of
 * the statistics table picked it names the row and offers to clear it (#465).
 * The editor decides what a step, a check, a reason and a clear do.
 *
 * **Properties:** `finding` (the current one, or `null` on an image with
 * none), `position` (its place in the queue, from 1), `total`, `files` (one
 * `FindingsFileSummary` per open file), `hiddenByChecked`, `canPrevious`,
 * `canNext`, `canCheck`, `rowLabel` (the label of the row picked, or `null`).
 *
 * @fires rr-findings-step - `FindingsStepDetail`, from the buttons, the arrow
 *   keys, `j` and `k`.
 * @fires rr-findings-check - No detail, from the button and `c` with no
 *   modifier, while `canCheck`.
 * @fires rr-findings-reason - `FindingsReasonDetail`, from a reason's button
 *   or its digit key, once after a check.
 * @fires rr-findings-clear - No detail, from the button that clears the row picked.
 */
@customElement('rr-findings-queue')
export class RRFindingsQueue extends LitElement {
  @property({ attribute: false }) finding: QueuedFinding | null = null;
  @property({ attribute: false }) position = 0;
  @property({ attribute: false }) total = 0;
  @property({ attribute: false }) files: readonly FindingsFileSummary[] = [];
  @property({ attribute: false }) hiddenByChecked = 0;
  @property({ attribute: false }) canPrevious = false;
  @property({ attribute: false }) canNext = false;
  @property({ attribute: false }) canCheck = false;
  @property({ attribute: false }) rowLabel: string | null = null;
  /** Whether the reasons are offered for the point just set. */
  @state() private _choosing = false;

  static styles = [
    lookTheme,
    css`
      :host {
        display: block;
      }

      .bar {
        display: flex;
        align-items: center;
        gap: 1rem;
        padding: 0.4rem 1rem;
        font-size: var(--sl-font-size-small);
        background: var(--sl-color-neutral-100);
        color: var(--sl-color-neutral-700);
        border-top: 1px solid var(--sl-color-neutral-200);
        border-left: 5px solid var(--kind, var(--sl-color-neutral-500));
      }

      .finding {
        flex-grow: 1;
        min-width: 0;
      }

      .kind {
        font-weight: 600;
        color: color-mix(in srgb, var(--kind) 65%, var(--sl-color-neutral-1000));
      }

      .score {
        margin: 0 0.5rem;
        font-family: var(--sl-font-mono);
      }

      .files {
        display: flex;
        flex-direction: column;
      }

      .reasons {
        display: flex;
        gap: 0.25rem;
      }

      .row-filter {
        display: flex;
        align-items: center;
        gap: 0.25rem;
        white-space: nowrap;
        font-weight: 600;
        color: var(--sl-color-neutral-900);
      }

      .file,
      .counter,
      .hidden {
        color: var(--sl-color-neutral-600);
        white-space: nowrap;
      }
    `,
  ];

  connectedCallback() {
    super.connectedCallback();
    window.addEventListener('keydown', this._onKeyDown);
  }

  disconnectedCallback() {
    window.removeEventListener('keydown', this._onKeyDown);
    super.disconnectedCallback();
  }

  private _onKeyDown = (event: KeyboardEvent) => {
    if (isTypingTarget(event) || isInsideOpenDialog(event)) return;
    const reason = this._choosing && !modified(event) ? reasonOfKey(event.key) : undefined;
    if (event.key === 'ArrowDown' || event.key === 'j') this._step(1);
    else if (event.key === 'ArrowUp' || event.key === 'k') this._step(-1);
    else if (event.key === 'c' && !modified(event)) this._check();
    else if (reason) this._reason(reason);
    else return;
    event.preventDefault();
  };

  private _check() {
    if (!this.canCheck) return;
    this.dispatchEvent(new CustomEvent('rr-findings-check', { bubbles: true, composed: true }));
    this._choosing = true;
  }

  private _reason(reason: string) {
    this._choosing = false;
    this.dispatchEvent(
      new CustomEvent<FindingsReasonDetail>('rr-findings-reason', {
        detail: { reason },
        bubbles: true,
        composed: true,
      })
    );
  }

  private _clear() {
    this.dispatchEvent(new CustomEvent('rr-findings-clear', { bubbles: true, composed: true }));
  }

  private _step(delta: 1 | -1) {
    this._choosing = false;
    this.dispatchEvent(
      new CustomEvent<FindingsStepDetail>('rr-findings-step', {
        detail: { delta },
        bubbles: true,
        composed: true,
      })
    );
  }

  private _renderFile(file: FindingsFileSummary) {
    const commit = file.r49Commit ? `r49 ${file.r49Commit.slice(0, 7)}` : 'no r49 commit';
    const other = file.elsewhere === 1 ? 'entry' : 'entries';
    return html`<span class="file" title=${file.r49Commit ?? ''}>
      ${file.name} from ${commit} · ${file.elsewhere} ${other} for other archives
    </span>`;
  }

  render() {
    const finding = this.finding;
    const kind = finding ? `--kind:${FINDING_COLOR[finding.kind]}` : '';
    return html`<div class="bar" style="${kind}">
      <span class="files">${this.files.map(file => this._renderFile(file))}</span>
      ${this.rowLabel === null
        ? ''
        : html`<span class="row-filter">
            Only ${this.rowLabel}
            <sl-button size="small" @click=${() => this._clear()}>Show all</sl-button>
          </span>`}
      <span class="finding">
        ${finding
          ? html`<span class="kind">${FINDING_LABEL[finding.kind]}</span
              ><span class="score">score ${finding.score.toFixed(2)}</span
              ><span class="description">${describeQueuedFinding(finding)}</span>`
          : this.total > 0
            ? 'No findings on this image.'
            : 'No findings for this archive.'}
      </span>
      <span class="counter">
        ${finding ? `${this.position} of ${this.total}` : `${this.total} findings`}
      </span>
      <span class="hidden">${this.hiddenByChecked} hidden by checked points</span>
      <sl-tooltip content="Previous finding — ↑ arrow, or k">
        <sl-button size="small" ?disabled=${!this.canPrevious} @click=${() => this._step(-1)}>
          ↑ Previous
        </sl-button>
      </sl-tooltip>
      <sl-tooltip content="Next finding — ↓ arrow, or j">
        <sl-button size="small" ?disabled=${!this.canNext} @click=${() => this._step(1)}>
          Next ↓
        </sl-button>
      </sl-tooltip>
      <sl-tooltip content="The label is right: set a checked point here and go on — c">
        <sl-button class="check" size="small" ?disabled=${!this.canCheck} @click=${() => this._check()}>
          ✓ Label is right
        </sl-button>
      </sl-tooltip>
      ${this._choosing ? this._renderReasons() : ''}
    </div>`;
  }

  private _renderReasons() {
    return html`<span class="reasons" title="Why the model was wrong; the next step skips it">
      ${CHECKED_REASONS.map(
        (reason, i) =>
          html`<sl-button class="reason" size="small" @click=${() => this._reason(reason)}>
            ${i + 1} ${reason}
          </sl-button>`
      )}
    </span>`;
  }
}

/** Whether a key came with a modifier held. */
function modified(event: KeyboardEvent): boolean {
  return event.metaKey || event.ctrlKey || event.altKey;
}

/** The reason a digit key picks, from 1, or undefined. */
function reasonOfKey(key: string): string | undefined {
  return /^[1-9]$/.test(key) ? CHECKED_REASONS[Number(key) - 1] : undefined;
}

declare global {
  interface HTMLElementTagNameMap {
    'rr-findings-queue': RRFindingsQueue;
  }
}

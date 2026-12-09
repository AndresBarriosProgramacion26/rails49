import { LitElement, html, css } from 'lit';
import { lookTheme } from '@rails49/look';
import { customElement, property } from 'lit/decorators.js';
import { FINDING_COLOR, FINDING_LABEL, describeQueuedFinding } from './findingsQueue.js';
import type { QueuedFinding } from './findingsQueue.js';
import { isInsideOpenDialog, isTypingTarget } from './keyboard.js';
import '@shoelace-style/shoelace/dist/components/button/button.js';
import '@shoelace-style/shoelace/dist/components/tooltip/tooltip.js';

/** Detail of `rr-findings-step`: one finding on, or one back. */
export interface FindingsStepDetail {
  readonly delta: 1 | -1;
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
 * score and description, and the step back and on. The editor decides what a
 * step does.
 *
 * **Properties:** `finding` (the current one, or `null` on an image with
 * none), `position` (its place in the queue, from 1), `total`, `files` (one
 * `FindingsFileSummary` per open file), `canPrevious`, `canNext`.
 *
 * @fires rr-findings-step - `FindingsStepDetail`, from the buttons, the arrow
 *   keys, `j` and `k`.
 */
@customElement('rr-findings-queue')
export class RRFindingsQueue extends LitElement {
  @property({ attribute: false }) finding: QueuedFinding | null = null;
  @property({ attribute: false }) position = 0;
  @property({ attribute: false }) total = 0;
  @property({ attribute: false }) files: readonly FindingsFileSummary[] = [];
  @property({ attribute: false }) canPrevious = false;
  @property({ attribute: false }) canNext = false;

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

      .file,
      .counter {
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
    if (event.key === 'ArrowDown' || event.key === 'j') this._step(1);
    else if (event.key === 'ArrowUp' || event.key === 'k') this._step(-1);
    else return;
    event.preventDefault();
  };

  private _step(delta: 1 | -1) {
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
    </div>`;
  }
}

declare global {
  interface HTMLElementTagNameMap {
    'rr-findings-queue': RRFindingsQueue;
  }
}

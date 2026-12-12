import { LitElement, html, css } from 'lit';
import { lookTheme } from '@rails49/look';
import { customElement, property } from 'lit/decorators.js';
import type { CorpusRow } from './serviceCorpus.js';
import '@shoelace-style/shoelace/dist/components/button/button.js';

/** Detail of `rr-corpus-open`: the archive picked, by its path in the corpus. */
export interface CorpusOpenDetail {
  readonly path: string;
}

/** The model tag of each findings file, or `null` for a file not served. */
export interface FindingsModelTags {
  readonly predictions: string | null;
  readonly scoredPositions: string | null;
}

/**
 * Review's list of the box's copy of the corpus (#463): the commit the copy is
 * at, the model tag of each findings file, every archive with its count of
 * findings in the order given, and a button that asks for the copy to be
 * brought to `main`. After a refusal it lists the files not yet sent. The
 * archive open is marked. With a row of the statistics table picked, the
 * counts are that row's, and the list names the row (#465). What it is given
 * as children goes under the archives (#464). `rr-app` decides what a pick
 * and the button do.
 *
 * **Properties:** `commit`, `rows` (`CorpusRow[]`, or `null` while they are
 * counted), `modelTags`, `open` (the path of the archive open, or `null`),
 * `rowLabel` (the label of the row picked, or `null`), `unsent` (the files a
 * refusal named, or `null`), `busy`.
 *
 * @fires rr-corpus-open - `CorpusOpenDetail`, when an archive is picked.
 * @fires rr-corpus-main - No detail, from the button.
 */
@customElement('rr-corpus-list')
export class RRCorpusList extends LitElement {
  @property({ attribute: false }) commit: string | null = null;
  @property({ attribute: false }) rows: readonly CorpusRow[] | null = null;
  @property({ attribute: false }) modelTags: FindingsModelTags = { predictions: null, scoredPositions: null };
  @property({ attribute: false }) open: string | null = null;
  @property({ attribute: false }) rowLabel: string | null = null;
  @property({ attribute: false }) unsent: readonly string[] | null = null;
  /** Whether the copy is being brought to `main`, which turns the button off. */
  @property({ attribute: false }) busy = false;

  static styles = [
    lookTheme,
    css`
      :host {
        display: flex;
        flex-direction: column;
        gap: 0.5rem;
        width: 22rem;
        flex-shrink: 0;
        padding: 0.75rem;
        overflow-y: auto;
        font-size: var(--sl-font-size-small);
        background: var(--sl-color-neutral-50);
        color: var(--sl-color-neutral-700);
        border-left: 1px solid var(--sl-color-neutral-200);
      }

      .commit {
        font-weight: 600;
        color: var(--sl-color-neutral-900);
      }

      .row-picked {
        font-weight: 600;
        color: var(--sl-color-neutral-900);
      }

      .model-tag,
      .counting {
        color: var(--sl-color-neutral-600);
      }

      .unsent {
        padding: 0.5rem;
        background: var(--sl-color-warning-100);
        color: var(--sl-color-warning-800);
      }

      .unsent p,
      .unsent ul {
        margin: 0;
      }

      .unsent li {
        font-family: var(--sl-font-mono);
        overflow-wrap: anywhere;
      }

      .archives {
        display: flex;
        flex-direction: column;
      }

      .archive {
        display: flex;
        justify-content: space-between;
        gap: 0.5rem;
        padding: 0.4rem 0.5rem;
        border: none;
        border-bottom: 1px solid var(--sl-color-neutral-200);
        background: none;
        color: inherit;
        font: inherit;
        text-align: left;
        cursor: pointer;
      }

      .archive:hover {
        background: var(--sl-color-neutral-100);
      }

      .archive[aria-current='true'] {
        font-weight: 600;
        color: var(--sl-color-neutral-900);
        background: var(--sl-color-neutral-100);
      }

      .count {
        font-family: var(--sl-font-mono);
        white-space: nowrap;
      }
    `,
  ];

  private _open(path: string) {
    this.dispatchEvent(
      new CustomEvent<CorpusOpenDetail>('rr-corpus-open', { detail: { path }, bubbles: true, composed: true })
    );
  }

  private _main() {
    this.dispatchEvent(new CustomEvent('rr-corpus-main', { bubbles: true, composed: true }));
  }

  render() {
    const { predictions, scoredPositions } = this.modelTags;
    return html`
      <span class="commit" title=${this.commit ?? ''}>
        Copy of the corpus at ${this.commit ? this.commit.slice(0, 7) : '…'}
      </span>
      <sl-button class="main" size="small" ?disabled=${this.busy} @click=${() => this._main()}>
        Bring the Copy to main
      </sl-button>
      ${this.unsent
        ? html`<div class="unsent">
            <p>The copy was not brought to main. These changes are not yet sent:</p>
            <ul>
              ${this.unsent.map(file => html`<li>${file}</li>`)}
            </ul>
          </div>`
        : ''}
      <span class="model-tag">${predictions ? `Predictions from ${predictions}` : 'No predictions file'}</span>
      <span class="model-tag">
        ${scoredPositions ? `Scored positions from ${scoredPositions}` : 'No scored-positions file'}
      </span>
      ${this.rowLabel === null ? '' : html`<span class="row-picked">Findings of ${this.rowLabel}</span>`}
      ${this.rows === null
        ? html`<span class="counting">Counting the findings…</span>`
        : html`<div class="archives">
            ${this.rows.map(
              row => html`<button
                class="archive"
                aria-current=${row.path === this.open ? 'true' : 'false'}
                title=${row.path}
                @click=${() => this._open(row.path)}
              >
                <span class="name">${row.name ?? row.path}</span>
                <span class="count">${row.findings === null ? 'not read' : row.findings}</span>
              </button>`
            )}
          </div>`}
      <slot></slot>
    `;
  }
}

declare global {
  interface HTMLElementTagNameMap {
    'rr-corpus-list': RRCorpusList;
  }
}

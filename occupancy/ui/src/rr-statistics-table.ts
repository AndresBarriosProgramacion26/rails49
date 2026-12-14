import { LitElement, html, css } from 'lit';
import { lookTheme } from '@rails49/look';
import { customElement, property } from 'lit/decorators.js';
import type { CountRow, ReasonRow, StatisticsTable } from './statisticsTable.js';

/** Detail of `rr-statistics-pick`: the row of positions picked. */
export interface StatisticsPickDetail {
  readonly row: CountRow;
}

/**
 * Review's statistics table (#464): the rows `statisticsTable.ts` computes,
 * group by group, as it gives them. It counts nothing itself. A row of
 * positions can be picked (#465), and the row picked is marked; `rr-app`
 * decides what a pick does.
 *
 * **Properties:** `table` (`StatisticsTable`, or `null` while it is counted),
 * `picked` (the key of the row picked, or `null`).
 *
 * @fires rr-statistics-pick - `StatisticsPickDetail`, when a row of positions is picked.
 */
@customElement('rr-statistics-table')
export class RRStatisticsTable extends LitElement {
  @property({ attribute: false }) table: StatisticsTable | null = null;
  @property({ attribute: false }) picked: string | null = null;

  static styles = [
    lookTheme,
    css`
      :host {
        display: block;
        font-size: var(--sl-font-size-small);
        color: var(--sl-color-neutral-700);
      }

      .counting,
      .none {
        color: var(--sl-color-neutral-600);
      }

      table {
        width: 100%;
        border-collapse: collapse;
      }

      th {
        text-align: left;
        font-weight: 600;
        color: var(--sl-color-neutral-900);
      }

      thead th {
        font-weight: 400;
        color: var(--sl-color-neutral-600);
      }

      tbody th {
        padding-top: 0.5rem;
      }

      td,
      thead th {
        padding: 0.15rem 0.25rem;
        border-bottom: 1px solid var(--sl-color-neutral-200);
      }

      td:not(:first-child),
      thead th:not(:first-child) {
        text-align: right;
        font-family: var(--sl-font-mono);
      }

      td:first-child {
        overflow-wrap: anywhere;
      }

      .pick {
        padding: 0;
        border: none;
        background: none;
        color: inherit;
        font: inherit;
        text-align: left;
        cursor: pointer;
      }

      .pick:hover {
        text-decoration: underline;
      }

      .pick[aria-pressed='true'] {
        font-weight: 600;
        color: var(--sl-color-neutral-900);
      }

      tr.picked {
        background: var(--sl-color-neutral-100);
      }
    `,
  ];

  private _pick(row: CountRow) {
    this.dispatchEvent(
      new CustomEvent<StatisticsPickDetail>('rr-statistics-pick', { detail: { row }, bubbles: true, composed: true })
    );
  }

  private _counts(title: string, rows: readonly CountRow[]) {
    return html`<tbody>
      <tr><th colspan="5">${title}</th></tr>
      ${rows.length === 0 ? html`<tr><td class="none" colspan="5">None</td></tr>` : ''}
      ${rows.map(
        row => html`<tr class="row ${row.key === this.picked ? 'picked' : ''}">
          <td>
            <!-- // own control: a table row's label, which narrows the queue to the row's findings -->
            <button
              class="pick"
              aria-pressed=${row.key === this.picked ? 'true' : 'false'}
              title="Narrow the queue to these findings"
              @click=${() => this._pick(row)}
            >
              ${row.label}
            </button>
          </td>
          <td>${row.occupied}</td>
          <td>${row.clear}</td>
          <td>${row.falseClear}</td>
          <td>${row.falseOccupied}</td>
        </tr>`
      )}
    </tbody>`;
  }

  private _reasons(rows: readonly ReasonRow[]) {
    return html`<tbody>
      <tr><th colspan="5">Checked points by reason</th></tr>
      ${rows.length === 0 ? html`<tr><td class="none" colspan="5">None</td></tr>` : ''}
      ${rows.map(row => html`<tr class="row"><td>${row.label}</td><td>${row.checked}</td></tr>`)}
    </tbody>`;
  }

  render() {
    const table = this.table;
    if (table === null) return html`<span class="counting">Counting the statistics…</span>`;
    return html`<table>
      <thead>
        <tr>
          <th></th>
          <th>Occupied</th>
          <th>Clear</th>
          <th>False clear</th>
          <th>False occupied</th>
        </tr>
      </thead>
      ${this._counts('Pose', table.pose)} ${this._counts('Track', table.track)} ${this._counts('DPT', table.dpt)}
      ${this._counts('Car class', table.carClass)} ${this._counts("Distance from the car's end", table.distance)}
      ${this._reasons(table.reasons)}
    </table>`;
  }
}

declare global {
  interface HTMLElementTagNameMap {
    'rr-statistics-table': RRStatisticsTable;
  }
}

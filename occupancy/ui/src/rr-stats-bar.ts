import { LitElement, html, css } from 'lit';
import { lookTheme } from '@rails49/look';
import { customElement, property } from 'lit/decorators.js';
import type { PropertyValues } from 'lit';
import type { LiveDelays } from './liveContract.js';
import { localTime } from './serviceTime.js';

/**
 * Overlay for the occupancy service's delay: its maximum, its median and mean,
 * and when the period they cover started, from `delays`. With no `delays` it
 * shows no row, and hides itself.
 *
 * **Properties:** `delays`.
 */
@customElement('rr-stats-bar')
export class RRStatsBar extends LitElement {
  /** The service's `delays`, or `null` where it sent none. */
  @property({ attribute: false }) delays: LiveDelays | null = null;

  static styles = [
    lookTheme,
    css`
    :host {
      display: block;
      position: absolute;
      top: 1rem;
      right: 1rem;
      background: color-mix(in srgb, var(--sl-color-neutral-0) 70%, transparent);
      color: var(--sl-color-success-700);
      padding: 0.5rem 1rem;
      border-radius: 4px;
      font-family: monospace;
      font-size: 0.9rem;
      pointer-events: none;
      z-index: 1000;
      border: 1px solid color-mix(in srgb, currentColor 30%, transparent);
      backdrop-filter: blur(4px);
    }

    :host([hidden]) {
      display: none;
    }

    .stat {
      display: flex;
      justify-content: space-between;
      gap: 1rem;
    }

    .label {
      color: var(--sl-color-neutral-600);
    }
  `,
  ];

  protected willUpdate(changed: PropertyValues<this>) {
    if (changed.has('delays')) this.hidden = this.delays === null;
  }

  /** The service delay rows, or nothing where the service sent no `delays`. */
  private _renderDelays() {
    const delays = this.delays;
    if (delays === null) return '';
    const ms = (value: number) => value.toFixed(0);
    return html`
      <div class="stat">
        <span class="label">Service delay max:</span>
        <span>${ms(delays.max_ms)}ms</span>
      </div>
      <div class="stat">
        <span class="label">Service delay median / mean:</span>
        <span>${ms(delays.median_ms)} / ${ms(delays.mean_ms)}ms</span>
      </div>
      <div class="stat">
        <span class="label">Since:</span>
        <span>${localTime(delays.since)}</span>
      </div>
    `;
  }

  render() {
    return this._renderDelays();
  }
}

declare global {
  interface HTMLElementTagNameMap {
    'rr-stats-bar': RRStatsBar;
  }
}

import { LitElement, html, css, nothing } from 'lit';
import { lookTheme } from '@rails49/look';
import { customElement, property } from 'lit/decorators.js';
import { live } from 'lit/directives/live.js';
import type { SlInput } from '@shoelace-style/shoelace';
import '@shoelace-style/shoelace/dist/components/switch/switch.js';
import '@shoelace-style/shoelace/dist/components/input/input.js';
import '@shoelace-style/shoelace/dist/components/visually-hidden/visually-hidden.js';
import type { ServiceDetails } from './liveSources.js';
import { errorText, putClassifyPaused, putDetectEvery, putDetectPaused, resetDelays, saveRefusalRule } from './liveContract.js';

/** `rr-details-toggle`'s detail: the state the Details panel is asked to take. */
export interface DetailsToggleDetail {
  readonly open: boolean;
}

/** `rr-refusal-change`'s detail: why the last write did not take, or `null` from the start of a write. */
export interface RefusalChangeDetail {
  readonly refusal: string | null;
}

/**
 * The live view's controls, one group on the rail (#1878): the Details switch,
 * the Classifier switch where the service sends `classifier` with `paused`, the
 * Detector switch and the detector's interval where the service runs a detector
 * and sends `every_s`, then Reset delays.
 *
 * Classifier, Detector, the interval and Reset delays write to the service.
 * Each switch shows the state the service last sent: `live` sets it back on the
 * next render, so a change the service refused does not leave it moved.
 *
 * **Properties:** `details`, `detailsOpen`.
 * **Events:** `rr-details-toggle` (`DetailsToggleDetail`), `rr-refusal-change`
 * (`RefusalChangeDetail`).
 */
@customElement('rr-live-rail')
export class RRLiveRail extends LitElement {
  /** What the service sent beyond L0 and L1 with its last answer, or `null`. */
  @property({ attribute: false }) details: ServiceDetails | null = null;
  /** Whether the live view's Details panel is open. */
  @property({ type: Boolean }) detailsOpen = false;

  static styles = [
    lookTheme,
    css`
      :host {
        display: contents;
      }

      /* The track above its word, in the rail's ink. */
      .rail-switch::part(base) {
        flex-direction: column;
        gap: 0.2em;
      }

      .rail-switch::part(label) {
        margin: 0;
        color: var(--band-ink);
        font-size: var(--sl-font-size-x-small);
      }

      /* Room for a few digits and the unit in the rail's width. */
      .interval {
        width: calc(100% - 8px);
      }

      .interval::part(input) {
        padding: 0 0.3em;
        text-align: right;
      }

      .interval::part(suffix) {
        margin-inline-end: 0.3em;
      }
    `,
  ];

  /**
   * The detector's interval in seconds as the service last sent it, or `null`
   * where it sent no `detector` that is `ok` with `every_s`.
   */
  private get _everyS(): number | null {
    const detector = this.details?.detector;
    return detector?.state === 'ok' ? detector.every_s ?? null : null;
  }

  /** Whether the service last said its detector is paused. */
  private get _paused(): boolean {
    const detector = this.details?.detector;
    return detector?.state === 'ok' && detector.paused === true;
  }

  /**
   * Whether the service last said its classifier is paused, or `null` where it
   * sent no `classifier` with a `paused` boolean.
   */
  private get _classifierPaused(): boolean | null {
    return this.details?.classifier?.paused ?? null;
  }

  private _fire<T>(type: string, detail: T) {
    this.dispatchEvent(new CustomEvent<T>(type, { detail, bubbles: true, composed: true }));
  }

  /** Details: ask for the panel's other state. */
  private _toggleDetails() {
    this._fire<DetailsToggleDetail>('rr-details-toggle', { open: !this.detailsOpen });
  }

  /** Classifier: pause the classifier, or set it scoring again. */
  private _toggleClassifier() {
    const paused = !this._classifierPaused;
    void this._write(
      () => putClassifyPaused(paused),
      paused ? 'pause the classifier' : 'set the classifier running'
    );
  }

  /** Detector: pause the detector while it runs, or set it running again. */
  private _toggleDetector() {
    const paused = !this._paused;
    void this._write(
      () => putDetectPaused(paused),
      paused ? 'pause the detector' : 'set the detector running'
    );
  }

  /**
   * Send one write to the service, and say whether it took. A refusal, or a
   * request that failed, is fired as `rr-refusal-change`, in the service's
   * words where its answer has an `error`.
   */
  private async _write(send: () => Promise<Response>, what: string): Promise<boolean> {
    this._fire<RefusalChangeDetail>('rr-refusal-change', { refusal: null });
    let refusal: string | null = null;
    try {
      const response = await send();
      if (!response.ok) {
        const rule = await saveRefusalRule(response);
        refusal = `The occupancy service refused to ${what} (${rule ?? `it answered ${response.status}`}).`;
      }
    } catch (err) {
      refusal = `Cannot reach the occupancy service to ${what} (${errorText(err)}).`;
    }
    if (refusal !== null) {
      this._fire<RefusalChangeDetail>('rr-refusal-change', { refusal });
      // A switch the service refused goes back to the state in use.
      this.requestUpdate();
    }
    return refusal === null;
  }

  /** Reset delays: the service starts a new period of service delays. */
  private _resetDelays() {
    void this._write(() => resetDelays(), 'reset the service delays');
  }

  /** Enter leaves the interval field, and leaving it is what sends. */
  private _onIntervalKey(e: KeyboardEvent) {
    if (e.key === 'Enter') (e.currentTarget as SlInput).blur();
  }

  /**
   * Send the interval in the field, unless it is the one in use. An empty or
   * non-numeric entry sends nothing; it, and a refused value, are replaced by
   * the one in use.
   */
  private async _sendInterval(e: Event) {
    const input = e.currentTarget as SlInput;
    const seconds = input.valueAsNumber;
    if (this._everyS === null || seconds === this._everyS) return;
    if (Number.isNaN(seconds)) {
      input.value = String(this._everyS);
      return;
    }
    const took = await this._write(() => putDetectEvery(seconds), 'set the detector interval');
    if (!took && this._everyS !== null) input.value = String(this._everyS);
  }

  render() {
    const everyS = this._everyS;
    const classifierPaused = this._classifierPaused;
    return html`<look-group label="Live">
      <sl-switch
        class="rail-switch"
        size="small"
        .checked=${live(this.detailsOpen)}
        @sl-change=${this._toggleDetails}
      >
        Details
      </sl-switch>
      ${classifierPaused === null
        ? nothing
        : html`<sl-switch
            class="rail-switch"
            size="small"
            .checked=${live(!classifierPaused)}
            @sl-change=${this._toggleClassifier}
          >
            Classifier
          </sl-switch>`}
      ${everyS === null
        ? nothing
        : html`<sl-switch
              class="rail-switch"
              size="small"
              .checked=${live(!this._paused)}
              @sl-change=${this._toggleDetector}
            >
              Detector
            </sl-switch>
            <sl-input
              class="interval"
              size="small"
              type="number"
              min="0"
              step="any"
              no-spin-buttons
              .value=${String(everyS)}
              @keydown=${this._onIntervalKey}
              @sl-blur=${this._sendInterval}
            >
              <sl-visually-hidden slot="label">Detector interval in seconds</sl-visually-hidden>
              <span slot="suffix">s</span>
            </sl-input>`}
      <look-command
        icon="stopwatch"
        label="Reset delays"
        @look-press=${this._resetDelays}
      ></look-command>
    </look-group>`;
  }
}

declare global {
  interface HTMLElementTagNameMap {
    'rr-live-rail': RRLiveRail;
  }
}

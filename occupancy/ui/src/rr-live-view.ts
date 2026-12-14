import { LitElement, html, css } from 'lit';
import { lookTheme } from '@rails49/look';
import type { LookGapMoveDetail } from '@rails49/look';
import { customElement, property, state } from 'lit/decorators.js';
import type { Detection, Frame } from './detection.js';
import type { FrameSource, LiveSources, ResultSource, ServiceDetails, ShownFrame, SourceLayout } from './liveSources.js';
import type { SensorState } from './occupancy.js';
import { LEAST, REST, heightAt, keep, kept } from './detailsHeight.js';
import { alignOverlay } from './alignment.js';
import { errorText, putDetectEvery, putDetectPaused, resetDelays, saveRefusalRule } from './liveContract.js';
import './rr-viewer.js';
import './rr-stats-bar.js';
import './rr-service-details.js';

/** The frame drawn in before the service's layout has been read. */
const DEFAULT_RESOLUTION: Frame = { width: 1920, height: 1080 };

/**
 * A frame the person asked to be put into the archive — Freeze (#334).
 *
 * The view owns no session and no toast, so this is everything the add needs:
 * the bytes to store, and the id of the answer they came in so `rr-app` can
 * tell a second press on one frame from a press on the next. Neither is read
 * here.
 */
export interface FrameAddDetail {
  /** The frame on screen, exactly as the service sent it. */
  readonly bytes: Blob;
  /** The source's id for the answer it came in; a token, only ever compared. */
  readonly frameId: string;
}

/**
 * The live view: the occupancy service's frames, its answers, and the two
 * layers of those answers drawn over the frame.
 *
 * The page computes nothing here. The loop asks the service for a frame and
 * that frame's L0 and L1 (`liveSources.ts`, `occupancyService.ts`), and draws
 * what came back. Drift is the service's: its state arrives in the answer's
 * `drift`, and its alignment places the overlay (#409).
 *
 * A Details button opens `rr-service-details` below the viewer, and while it is
 * open the viewer draws the layout's tracks and calibration points (#409) and
 * the service is asked for patches (#332). **Freeze** stands beside it: one
 * press sends the frame on screen up as `rr-frame-add` for `rr-app` to add to
 * the archive (#334), and the feed goes on running. **Reset**, **Detector**,
 * which pauses the detector or sets it running (#1855), and the detector
 * interval field write to the service, and a refused or failed write is shown
 * as a refusal (rails49/occupancy-service#188).
 *
 * A divider between the viewer and the panel sets the panel's height when
 * dragged, and the browser keeps it (#398, `detailsHeight.ts`).
 *
 * **Properties:** `sources`. **Emits:** `rr-frame-add` ({@link FrameAddDetail}).
 */
@customElement('rr-live-view')
export class RRLiveView extends LitElement {
  /**
   * The occupancy service's sources, or `null` where there is none, which
   * runs nothing.
   *
   * Read **on connect**: the loop and the source's lifetime hang off one mount.
   */
  @property({ attribute: false }) sources: LiveSources | null = null;

  /**
   * The picture on screen, or `null` before the first frame. The URL is the
   * source's: it created it and it releases it.
   */
  @state() private _src: string | null = null;
  /**
   * L0 for the frame on screen. Empty, not stale, when a model looked and found
   * nothing; `null` where the source published no L0 at all (#331).
   */
  @state() private _detections: readonly Detection[] | null = null;
  /** L1 for the same frame, keyed by sensor id: one entry per sensor. */
  @state() private _sensorStates: ReadonlyMap<string, SensorState> = new Map();
  /** What the service said about the last answer, or `null`. Cleared by the next answer. */
  @state() private _notice: string | null = null;
  /**
   * The layout the source answers against, or `null` before it has one (#331).
   * With none, no sensors are drawn and DPT is `null` (#353).
   *
   * Re-read on every frame, not once: a service re-reads its manifest when its
   * event stream reconnects, and a sensor that moved has to reach the viewer.
   */
  @state() private _sourceLayout: SourceLayout | null = null;
  /** Why the service's manifest could not be read, or `null` when it could. */
  @state() private _sourceError: string | null = null;
  /** Whether the Details panel is open (#332). Closed each time the view opens. */
  @state() private _detailsOpen = false;
  /** The height the divider was dragged to, or `null` until it is dragged (#398). */
  @state() private _detailsHeight: number | null = kept();
  /**
   * The frame on screen, or `null` where the current answer carried none
   * (#334) — which is what disables Freeze.
   *
   * The source's, read once per turn beside the answers rather than at the
   * press: between the source taking a newer frame and this view rendering it
   * there is a window where the source is ahead of the screen, and Freeze adds
   * what the person is looking at.
   */
  @state() private _shownFrame: ShownFrame | null = null;
  /** What the service sent beyond L0 and L1 with the last answer, or `null` (#332). */
  @state() private _details: ServiceDetails | null = null;
  /**
   * Why the last Reset or interval write did not take, refused or unsent, or `null`. Kept
   * until the next write, not cleared by the next answer as `_notice` is.
   */
  @state() private _writeFailure: string | null = null;

  private _frames: FrameSource | null = null;
  private _results: ResultSource | null = null;
  /** Bumped on each connect and disconnect, so a loop can tell its session is over. */
  private _session = 0;

  static styles = [
    lookTheme,
    css`
    :host {
      display: flex;
      flex-direction: column;
      flex-grow: 1;
      height: 100%;
      position: relative;
      background: var(--sl-color-neutral-0);
    }

    rr-viewer {
      flex-grow: 1;
    }

    .notice {
      padding: 0.5rem 1rem;
      background: var(--sl-color-warning-100);
      color: var(--sl-color-warning-800);
      font-size: 0.9rem;
    }

    /* A refused or failed write to the service. */
    .notice.refusing {
      background: var(--sl-color-danger-100);
      color: var(--sl-color-danger-800);
    }

    .details-bar {
      padding: 0.25rem 1rem;
      background: var(--sl-color-neutral-100);
      color: var(--sl-color-neutral-700);
      font-size: 0.9rem;
    }

    /* The table's width must not widen the view: the panel scrolls it. */
    rr-service-details {
      flex: 0 1 auto;
      max-height: 40%;
      contain: inline-size;
    }

    /* Once the divider is dragged the panel has the dragged height, held to
       the limits a drag is held to (detailsHeight.ts). */
    rr-service-details.dragged {
      flex: none;
      box-sizing: border-box;
      height: clamp(${LEAST}px, var(--details-height), 100% - ${REST}px);
      max-height: none;
    }

    /* The divider's grey at rest. */
    .divider {
      background: var(--sl-color-neutral-200);
    }

    .details-bar label {
      margin-left: 0.75rem;
    }

    .details-bar input {
      width: 5em;
      font: inherit;
    }

    .details-bar button {
      margin-left: 0.75rem;
      padding: 0.15rem 0.6rem;
      font: inherit;
      color: inherit;
      background: color-mix(in srgb, currentColor 12%, transparent);
      border: 1px solid currentColor;
      border-radius: 4px;
      cursor: pointer;
    }

    /* Freeze with no frame to add: it stays in place and says it cannot be
       pressed, rather than coming and going with the service's answers. */
    .details-bar button[disabled] {
      opacity: 0.5;
      cursor: default;
    }
  `,
  ];

  async connectedCallback() {
    super.connectedCallback();
    this._frames = this.sources?.frames ?? null;
    this._results = this.sources?.results ?? null;
    this._detailsOpen = false;
    this._results?.setPatches?.(false);
    const session = ++this._session;
    if (!this._frames || !this._results) return;
    await this._frames.start();
    if (session !== this._session) return;
    this._sourceError = await this._results.open();
    if (session !== this._session) return;
    // Before the first frame, so the viewer draws the service's sensors rather
    // than none while the first `latest` is in flight.
    this._sourceLayout = this._results.layout ?? null;
    await this._loop(session);
  }

  disconnectedCallback() {
    super.disconnectedCallback();
    this._session++;
    this._frames?.stop();
    this._results?.close();
  }

  /** Open or close the Details panel, and ask for patches only while it is open. */
  private _toggleDetails() {
    this._detailsOpen = !this._detailsOpen;
    this._results?.setPatches?.(this._detailsOpen);
  }

  /** The divider dragged to a client point: the panel's height there, kept in the browser (#398). */
  private _onDividerMove(e: CustomEvent<LookGapMoveDetail>) {
    this._detailsHeight = heightAt(this.getBoundingClientRect(), e.detail);
    keep(this._detailsHeight);
  }

  /**
   * Send the frame on screen up to be added to the archive (#334).
   *
   * The picture does not stop and the loop is not touched: freezing a frame is
   * taking a copy of it, not pausing the feed. What becomes of the copy is
   * `rr-app`'s — this view owns no session, so it cannot judge the add, record
   * it, or say what happened to it.
   */
  private _freeze() {
    const frame = this._shownFrame;
    if (frame === null) return;
    this.dispatchEvent(
      new CustomEvent<FrameAddDetail>('rr-frame-add', {
        detail: { bytes: frame.bytes, frameId: frame.id },
        bubbles: true,
        composed: true,
      })
    );
  }

  /**
   * The detector's interval in seconds as the service last sent it, or `null`
   * where it sent no `detector` that is `ok` with `every_s`.
   */
  private get _everyS(): number | null {
    const detector = this._details?.detector;
    return detector?.state === 'ok' ? detector.every_s ?? null : null;
  }

  /** Whether the service last said its detector is paused. */
  private get _paused(): boolean {
    const detector = this._details?.detector;
    return detector?.state === 'ok' && detector.paused === true;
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
   * request that failed, goes in `_writeFailure`, in the service's words where
   * its answer has an `error`.
   */
  private async _write(send: () => Promise<Response>, what: string): Promise<boolean> {
    this._writeFailure = null;
    let response: Response;
    try {
      response = await send();
    } catch (err) {
      this._writeFailure = `Cannot reach the occupancy service to ${what} (${errorText(err)}).`;
      return false;
    }
    if (response.ok) return true;
    const rule = await saveRefusalRule(response);
    this._writeFailure = `The occupancy service refused to ${what} (${rule ?? `it answered ${response.status}`}).`;
    return false;
  }

  /** Reset: the service starts a new period of service delays. */
  private _resetDelays() {
    void this._write(() => resetDelays(), 'reset the service delays');
  }

  /** Enter leaves the interval field, and leaving it is what sends. */
  private _onIntervalKey(e: KeyboardEvent) {
    if (e.key === 'Enter') (e.target as HTMLInputElement).blur();
  }

  /**
   * Send the interval in the field, unless it is the one in use. An empty or
   * non-numeric entry sends nothing; it, and a refused value, are replaced by
   * the one in use.
   */
  private async _sendInterval(e: FocusEvent) {
    const input = e.target as HTMLInputElement;
    const seconds = input.valueAsNumber;
    if (this._everyS === null || seconds === this._everyS) return;
    if (Number.isNaN(seconds)) {
      input.value = String(this._everyS);
      return;
    }
    const took = await this._write(() => putDetectEvery(seconds), 'set the detector interval');
    if (!took && this._everyS !== null) input.value = String(this._everyS);
  }

  /**
   * The service bar: Details, Freeze, Reset, and the Detector button and the
   * detector's interval where the service runs a detector and sends `every_s`.
   * Detector is pressed while the detector runs.
   *
   * Freeze is disabled while the current answer has no frame — before the
   * first one, on an answer with only the `json` part, and on a request that
   * failed. The last picture is still on screen in all three, and it is out of
   * date; a button that added it anyway would write a photograph of a moment
   * the service has just said it cannot see.
   */
  private _renderServiceBar() {
    const everyS = this._everyS;
    return html`<div class="details-bar">
      <button aria-pressed=${this._detailsOpen ? 'true' : 'false'} @click=${this._toggleDetails}>
        Details
      </button>
      <button ?disabled=${this._shownFrame === null} @click=${this._freeze}>Freeze</button>
      <button @click=${this._resetDelays}>Reset</button>
      ${everyS === null
        ? ''
        : html`<button aria-pressed=${this._paused ? 'false' : 'true'} @click=${this._toggleDetector}>
              Detector
            </button>
            <label
              >every
            <input
              type="number"
              min="0"
              step="any"
              .value=${String(everyS)}
              @keydown=${this._onIntervalKey}
              @blur=${this._sendInterval}
            />
            s</label
          >`}
    </div>`;
  }

  /**
   * One frame at a time: ask the frame source for a picture, then the result
   * source for what it means. The source paces the loop, and the `null` it
   * gives after `stop()` is the one way out.
   *
   * @param session the `_session` this loop belongs to.
   */
  private async _loop(session: number) {
    const frames = this._frames!;
    const results = this._results!;
    while (session === this._session) {
      const frame = await frames.next();
      if (frame === null || session !== this._session) return;
      if (frame.fresh !== false) {
        if (frame.src !== undefined) this._src = frame.src;
        // Beside the picture, not beside the answers: what Freeze offers is
        // the frame on screen, and the answer below may be skipped (#334).
        this._shownFrame = frames.shownFrame ?? null;
      } else {
        // This turn carried no frame, so there is nothing to add, though the
        // last picture is still up. Its answers are still taken below: that is
        // how every sensor reads `unknown` while the service is quiet, instead
        // of the last answers staying on screen.
        this._shownFrame = null;
      }

      let result;
      try {
        result = await results.resultFor(frame);
      } catch (err) {
        // `resultFor` is contracted never to reject. A loop that died here
        // would leave the last answers on screen, so skip the frame.
        console.error('The result source rejected this frame', err);
        continue;
      }
      if (session !== this._session) return;

      this._detections = result.detections ?? null;
      this._sensorStates = result.sensorStates;
      // Per answer, so it clears itself when the next one lands.
      this._notice = result.notice ?? null;
      this._details = result.details ?? null;
      // Read every frame: a service that re-read its manifest on a reconnect
      // has new sensor positions, and the states are keyed on them.
      this._sourceLayout = results.layout ?? null;
      // A service whose manifest failed at `open()` and read on a reconnect
      // must not keep the notice saying it could not be read.
      if (this._sourceLayout !== null) this._sourceError = null;
    }
  }

  /** Why the service's manifest could not be read. */
  private _renderSourceError() {
    if (this._sourceError === null) return '';
    return html`<div class="notice">
      The occupancy service could not be read, so every sensor reads
      <strong>unknown</strong>. (${this._sourceError})
    </div>`;
  }

  render() {
    // The service's layout is the only thing its frames are drawn against, so
    // an unsaved edit in the editor cannot move what this view draws (#331).
    // With no layout yet nothing is drawn (#353).
    const layout = this._sourceLayout;
    const sensors = layout?.sensors ?? [];
    const resolution = layout?.resolution ?? DEFAULT_RESOLUTION;
    const showDetails = this._detailsOpen;
    const height = this._detailsHeight;
    // A service's sensors, tracks and L0 are in reference pixels, and its
    // alignment puts them in the frame (#409).
    const drift = this._details?.drift;
    const unaligned = {
      sensors,
      tracks: showDetails ? layout?.tracks ?? [] : [],
      calibrationPoints: showDetails ? layout?.calibrationPoints ?? [] : [],
      detections: this._detections,
    };
    const drawn = drift && 'alignment' in drift ? alignOverlay(drift.alignment, unaligned) : unaligned;

    return html`
      <rr-stats-bar .delays=${this._details?.delays ?? null}></rr-stats-bar>

      ${this._renderSourceError()}

      ${this._notice ? html`<div class="notice">${this._notice}</div>` : ''}

      ${this._writeFailure ? html`<div class="notice refusing">${this._writeFailure}</div>` : ''}

      ${this.sources ? this._renderServiceBar() : ''}

      <rr-viewer
        .src=${this._src}
        .detections=${drawn.detections ?? []}
        .sensors=${drawn.sensors}
        .sensorStates=${this._sensorStates}
        .dpt=${layout?.dpt ?? null}
        .resolution=${resolution}
        .tracks=${drawn.tracks}
        .calibrationPoints=${drawn.calibrationPoints}
      ></rr-viewer>

      ${showDetails
        ? html`<div class="divider">
              <look-gap axis="y" @look-gap-move=${this._onDividerMove}></look-gap>
            </div>
            <rr-service-details
              class="${height === null ? '' : 'dragged'}"
              style="${height === null ? '' : `--details-height: ${height}px`}"
              .details=${this._details}
              .sensors=${sensors}
              .states=${this._sensorStates}
            ></rr-service-details>`
        : ''}
    `;
  }
}

declare global {
  interface HTMLElementTagNameMap {
    'rr-live-view': RRLiveView;
  }
}

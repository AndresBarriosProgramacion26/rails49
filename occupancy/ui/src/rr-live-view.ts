import { LitElement, html, css } from 'lit';
import { lookTheme } from '@rails49/look';
import type { LookGapMoveDetail } from '@rails49/look';
import { customElement, property, state, query } from 'lit/decorators.js';
import type { R49Archive } from '@rails49/r49';
import type { Detection, Frame } from '@rails49/detector';
import type { DriftResult } from '@occupancy/drift';
import { cameraFrameSource } from './cameraFrameSource.js';
import { localModelResultSource } from './localModelResultSource.js';
import { videoFileFrameSource } from './videoFileFrameSource.js';
import type {
  FrameSource,
  LiveSources,
  Playback,
  ResultSource,
  ServiceDetails,
  ShownFrame,
  SourceFrame,
  SourceLayout,
} from './liveSources.js';
import type { SensorState } from './occupancy.js';
import {
  MAX_DRIFT_TRACK_FRACTION,
  driftVerdict,
  grabPlane,
  maxDriftPx,
  openDriftCheck,
} from './driftSession.js';
import type { DriftSession } from './driftSession.js';
import { downloadDriftCsv, driftCsvName, driftRow } from './driftRecording.js';
import type { DriftRow } from './driftRecording.js';
import { LEAST, REST, heightAt, keep, kept } from './detailsHeight.js';
import { alignOverlay } from './alignment.js';
import { errorText, putDetectEvery, resetDelays, saveRefusalRule } from './liveContract.js';
import './rr-viewer.js';
import './rr-stats-bar.js';
import './rr-service-details.js';
import './rr-video-bar.js';

import type { RrViewer } from './rr-viewer.js';

/** What `camera.resolution` stands in as when an archive declares none. */
const DEFAULT_RESOLUTION: Frame = { width: 1920, height: 1080 };

/**
 * How long to wait after one drift sample before taking the next.
 *
 * Not per frame: a check is **~0.27 s** against the archive's single reference
 * image (measured on the 2017 i7 in Chrome), where the detector is tens of
 * milliseconds against one graph. It is also measuring something that changes on
 * the timescale of somebody knocking the tripod — sampling it at 30 Hz would spend
 * the whole frame budget confirming that furniture has not moved. At 3 s that is
 * under a 10% duty cycle.
 *
 * It was ~0.9 s while every archive image was a reference; one reference (#118)
 * bought that back, which is a happy side effect of a change made for correctness.
 *
 * Measured from the end of the previous sample rather than the start, so a slow
 * device stretches the gap instead of queueing checks it cannot finish.
 */
const DRIFT_SAMPLE_INTERVAL_MS = 3000;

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
 * The live view: a frame, its occupancy answer, and the two layers of that
 * output drawn over the frame.
 *
 * **This is the occupancy contract, not a demo.** What stood here before ran
 * the CNN once per sensor point and emitted marker glyphs — SPEC's "Testing and
 * Demo" item, explicitly not the contract. It is gone (#7, #85). The loop now
 * runs the detector **once per frame** and derives every sensor from its output
 * by pure geometry, which is what `SPEC.md` § Occupancy Output specifies: L1 is
 * a function of L0, never a second model, so it cannot contradict the boxes
 * drawn beside it and it costs the same for three sensors or three hundred.
 *
 * **The loop runs whether or not a model loaded.** That is not resilience for
 * its own sake: `occupancy()` is total, and with `detections: null` it answers
 * every sensor `unknown` / `no-model` — which is a state SPEC names and the
 * user needs to see. Suppressing the loop instead would leave the last frame's
 * answers on screen, which is the one thing worse than saying nothing.
 *
 * **On drift, it refuses L1 and keeps L0** (#94). The detector goes on running
 * and the boxes go on being drawn, because they are computed *in the live
 * frame* and are true of it; what a moved camera invalidates is the mapping from
 * those boxes onto sensors, which were authored in the archive's frame. So every
 * sensor reads `unknown` / `drift` while the boxes stay — and the sensor
 * diamonds visibly sitting off the track beside correct boxes is the clearest
 * available statement of *why* the view is refusing. Occupancy is
 * machine-consumable, so withholding it is the honest response where a banner
 * alone would not be; the banner is for the human, and it carries the override.
 *
 * **"Record drift" keeps every sample** (#217): while on, each drift reading is
 * appended as a row, and turning it off or leaving the view downloads the rows
 * as a CSV. Recording goes on while refusing, as sampling does.
 *
 * **The frames and the answers come from sources** (#330). The loop asks a
 * `FrameSource` for a frame and a `ResultSource` for that frame's L0 and L1, so
 * a video file or a service can stand in for either without this file knowing
 * (#286, #331). `sources` is `null` for the camera and the model in this page,
 * and what stays here is the drift check, the notices, the recording, `_dpt`
 * and the frame rate — the view's own judgement, which is the same whatever is
 * answering.
 *
 * A video file stands in for the camera (#286). The camera path offers a Video
 * file button and a transport; a pick swaps the frame source in place
 * (`_openFrames`). A file the browser cannot play is refused in the frame
 * source's words — see `_framesError`.
 *
 * In service mode (sources that declare themselves a service's, #331) the view
 * runs no drift check and shows no recorder, Video file button, alignment
 * readout, or model and DPT notices: the service publishes states this page cannot withhold. An
 * archive may be bound at the same time — the service's own, since #333 — and
 * it changes none of that. See `_judging`. In its
 * place a Details button opens `rr-service-details` below the viewer, and
 * while it is open the viewer draws the layout's tracks and calibration points
 * (#409) and the service is asked for patches (#332). **Freeze** stands beside it: one press sends the
 * frame on screen up as `rr-frame-add` for `rr-app` to add to the archive
 * (#334), and the feed goes on running. **Reset** and the detector interval
 * field write to the service, and a refused or failed write is shown as a
 * refusal (rails49/occupancy-service#188).
 *
 * A divider between the viewer and the panel sets the panel's height when
 * dragged, and the browser keeps it (#398, `detailsHeight.ts`).
 *
 * **Properties:** `archive`, `dpt`, `sources`. **Emits:** `rr-frame-add`
 * ({@link FrameAddDetail}).
 */
@customElement('rr-live-view')
export class RRLiveView extends LitElement {
  @property({ attribute: false }) archive: R49Archive | null = null;
  /**
   * The archive's DPT, or `null` when its calibration resolves none, from
   * `rr-app` (#166). Read on the camera path only: a source that brings its
   * own layout brings its own DPT.
   */
  @property({ attribute: false }) dpt: number | null = null;
  /**
   * Where frames and results come from, or `null` for the camera and the model
   * in this page.
   *
   * Read **on connect**, like the camera it replaces: the loop, the drift
   * check and the result source's lifetime all hang off one mount, and
   * swapping a source mid-session would mean tearing down and rebuilding all
   * three. A different source is a different session.
   *
   * A video file swaps the frame source alone, in place (#286, `_openFrames`).
   * The result source, the model, the drift check and the archive stay.
   */
  @property({ attribute: false }) sources: LiveSources | null = null;

  @state() private _stream: MediaStream | null = null;
  /**
   * The picture on screen, for a source whose frames arrive one at a time
   * (#331), or `null` for a stream and before the first frame.
   *
   * The URL is the source's: it created it and it releases it, and this holds
   * only what to show.
   */
  @state() private _src: string | null = null;
  /**
   * The video file the viewer is playing, as the source's object URL, or `null`
   * where the frames are a camera's or a service's (#286).
   *
   * The URL is the source's, like `_src`: it created it and it releases it on
   * `stop()`, and this holds only what to show.
   */
  @state() private _videoSrc: string | null = null;
  /**
   * Why no frames are coming, as the frame source worded it, or `null` where
   * they are (#286).
   *
   * Distinct from `_sourceError`, which is why the *answers* cannot be given:
   * this one is about the pixels, and today the one source that reports it is a
   * video file the browser cannot decode. Cleared when another source is
   * opened — the refusal is about the file that was chosen, not the view.
   */
  @state() private _framesError: string | null = null;
  /**
   * L0 for the frame on screen. Empty, not stale, when a model looked and found
   * nothing; `null` where the source published no L0 at all (#331) — then no
   * boxes are drawn and the stats bar shows no car count.
   */
  @state() private _detections: readonly Detection[] | null = null;
  /** L1 for the same frame, keyed by sensor id — total, one entry per sensor. */
  @state() private _sensorStates: ReadonlyMap<string, SensorState> = new Map();
  @state() private _fps = 0;
  /** Milliseconds in the last inference, or `null` where nothing has run one. */
  @state() private _inference: number | null = null;
  /**
   * What the source says about the answers it just gave, or `null` when it says
   * nothing (#331).
   *
   * Separate from `_sourceError`, which is why it cannot answer at all: this
   * one comes and goes with the frames — a service with nothing to send, a
   * request of its that failed — and has to clear itself when the next answer
   * lands.
   */
  @state() private _notice: string | null = null;
  /**
   * The layout the source answers against, or `null` where it brings none
   * (#331).
   *
   * Where it is `null` the camera path falls back to `archive`, and service
   * mode has no fallback at all: no sensors drawn and DPT `null`, whatever
   * archive is bound (#353).
   *
   * Re-read on every frame, not once: a service re-reads its manifest when its
   * event stream reconnects, and a sensor that moved has to reach the viewer.
   */
  @state() private _sourceLayout: SourceLayout | null = null;
  /**
   * Why the result source cannot answer, or `null` when it can.
   *
   * Held as the message rather than a boolean: the causes are different jobs —
   * the published package holds no model yet, a deployed bundle that 404s
   * was built without the model — and the sensors all read `unknown` either
   * way, which says nothing about which. The notice still names the local
   * model, which is the only source that reports an error today.
   */
  @state() private _sourceError: string | null = null;
  /**
   * The most recent drift measurement, or `null` before the first one lands.
   *
   * `null` is "not measured yet", never "steady" — which is why the refusal
   * reads it as such. A session's first few seconds run unrefused because
   * nothing has been measured, not because something was.
   */
  @state() private _drift: DriftResult | null = null;
  /**
   * Why drift cannot be measured, or `null` when it can.
   *
   * Distinct from `_drift === null`: this one says the check itself is
   * unavailable — an archive with no images, a decode that failed — and a view
   * that cannot measure drift must not imply that it found none.
   */
  @state() private _driftError: string | null = null;
  /**
   * Whether the user has overridden the refusal for this session.
   *
   * The override exists because the check's false-positive rate is young:
   * `MAX_DRIFT_TRACK_FRACTION` is set from one rig's stills
   * (`docs/research/drift-tolerance-basis.md`) and the bench's grades are
   * synthetic warps, while a live camera brings rolling shutter and autofocus
   * that neither reproduces (#89 § Notes). It is deliberately **not** sticky
   * across a remount — a new session should start by telling the truth again.
   */
  @state() private _overrideDrift = false;
  /** When recording started and the drift rows since, or `null` when not recording (#217). */
  @state() private _recording: { started: Date; rows: readonly DriftRow[] } | null = null;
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

  @query('rr-viewer') private _viewer!: RrViewer;

  /**
   * Where the frames come from. Replacing it re-renders the transport and the
   * file's name at once, before the new source has started (#366).
   */
  @state() private _frames: FrameSource | null = null;
  private _results: ResultSource | null = null;
  private _driftSession: DriftSession | null = null;
  private _driftInFlight = false;
  private _driftSampledAt = 0;
  private _running = false;
  private _lastFrameTime = 0;
  /**
   * Which frame source the loop is running on, bumped by every swap (#286).
   *
   * The session outlives the swap — the result source, the model, the drift
   * check and the recording are about the archive and not about where the
   * pixels come from — so the old loop has to be told it is over by something
   * other than `_running`, which the new one sets straight back to `true`. A
   * `resultFor` still in flight when the file is opened would otherwise write
   * the camera's last answer over the file's first.
   */
  private _frameRun = 0;
  /** Bumped on each connect, so a `connectedCallback` still awaiting its frames can tell it was replaced. */
  private _connects = 0;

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

    /* A refusal is louder than the two notices above it, and deliberately: they
       report a capability that is missing, this reports an answer being
       withheld from a system that could otherwise give one. */
    .notice.refusing {
      background: var(--sl-color-danger-100);
      color: var(--sl-color-danger-800);
    }

    .recorder,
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

    .notice button,
    .recorder button,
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

  /**
   * The DPT everything here reads: the source's layout where it brings one,
   * `dpt` on the camera path, and `null` in service mode with no layout yet.
   *
   * A service's DPT is the service's manifest's, and it is what the service's
   * own boxes are sized by (#331). `dpt` is a fallback for the camera only,
   * for the reason `render()` gives (#353).
   */
  private get _dpt(): number | null {
    if (this._sourceLayout) return this._sourceLayout.dpt;
    return this._judging ? this.dpt : null;
  }

  /**
   * Whether this page runs the model itself: the camera path, and a video file
   * standing in for it, with or without an archive. False in service mode,
   * which the sources declare (#331).
   *
   * The drift check, the recorder, the alignment readout, Inference before a
   * first answer, and the notices about a missing model or DPT belong to the
   * camera path only. Cars is not among them: it is the length of the current
   * L0 wherever the L0 came from, and `null` on every path where there is none
   * (#362).
   *
   * It read "sources handed in and no archive" until #333. An archive opened
   * from the service is now bound to the page while the live view watches that
   * same service, so the absence of an archive no longer tells the two apart —
   * and measuring drift against the service's own archive would be this page
   * second-guessing the judgement it is only relaying.
   */
  private get _judging(): boolean {
    return this.sources?.service !== true;
  }

  async connectedCallback() {
    super.connectedCallback();
    // The frames are acquired whatever else happens, as the camera was: a
    // layout that is not loaded yet still shows what the camera sees.
    this._frames = this.sources?.frames ?? cameraFrameSource(() => this._viewer);
    this._results =
      this.sources?.results ?? (this.archive ? localModelResultSource(this.archive) : null);
    this._detailsOpen = false;
    this._results?.setPatches?.(false);
    const connect = ++this._connects;
    const run = ++this._frameRun;
    await this._frames.start();
    // Left while the frames were being acquired — the permission prompt is a
    // dialog the user can walk away from — and maybe come back, which started
    // a session of its own. `disconnectedCallback` has already stopped this
    // one's source; opening the model here as well would load a second
    // detector that nothing disposes.
    if (!this.isConnected || connect !== this._connects) return;
    // A file picked during the prompt has read its own frames and started its
    // own loop. `_run` still opens the result source and the drift check.
    if (run === this._frameRun) this._readFrames();
    void this._run(run);
  }

  disconnectedCallback() {
    super.disconnectedCallback();
    this._running = false;
    // A swap still acquiring its source reads this and stops it rather than
    // starting a loop on a detached view (#286).
    this._frameRun++;
    this._frames?.stop();
    this._stream = null;
    this._videoSrc = null;
    // Leaving the view mid-recording downloads the rows rather than dropping them.
    this._stopRecording();
    this._results?.close();
    // Nothing to dispose — a drift check holds only JS memory — but dropping it
    // is what stops an in-flight sample from writing state into a detached view.
    this._driftSession = null;
  }

  /**
   * What the view shows and says for the frame source it now holds.
   *
   * Three readings, taken together because a source answers exactly one of the
   * first two: a camera hands over a `MediaStream`, a video file an object URL
   * (#286), and a service neither — its pictures arrive one frame at a time as
   * `SourceFrame.src`.
   */
  private _readFrames() {
    this._stream = this._frames?.stream ?? null;
    this._videoSrc = this._frames?.videoSrc ?? null;
    // The one read of the source's refusal. It is re-read when the source runs
    // out as well as when one is opened (`_frameTurns`), because running out is
    // when a file the browser cannot play has something to say.
    this._framesError = this._frames?.error ?? null;
  }

  /**
   * Run on a different frame source, without ending the session (#286).
   *
   * Opening a video file, or going back to the camera, changes where the pixels
   * come from and nothing else: the result source, the model it holds, the
   * drift check, the recording and the archive are all about the layout, and
   * tearing them down would reload the detector to answer the same sensors.
   * This is why `sources` is still read once, on connect — a *service* is a
   * different session, and a frame source is not.
   *
   * The loop running on the old source ends on the `null` its `stop()` makes
   * `next()` give, and `_frameRun` is what keeps an answer still in flight from
   * writing into the new one.
   *
   * The drift reading is dropped rather than carried over: it was measured
   * against other pixels entirely, and a readout that kept it would be
   * reporting the camera's alignment under a video file's picture. The next
   * sample is taken at once, because `_drift` is `null` again.
   */
  private async _openFrames(frames: FrameSource) {
    const run = ++this._frameRun;
    this._running = false;
    this._frames?.stop();
    this._frames = frames;
    this._framesError = null;
    this._drift = null;
    this._driftSampledAt = 0;
    this._fps = 0;
    this._lastFrameTime = 0;
    await frames.start();
    // Left, or a second file picked, while this one was being acquired.
    if (!this.isConnected || run !== this._frameRun) {
      frames.stop();
      return;
    }
    this._readFrames();
    this._running = true;
    if (this._results) void this._loop();
    else void this._drainFrames(frames, run);
  }

  /**
   * Every turn one frame source has to give, and no turn belonging to another.
   *
   * The two loops below read a source — `_loop` to answer the frames,
   * `_drainFrames` to drop them — and the reading is the same for both: take
   * turns while this session and this source are still the ones the view
   * holds, and stop on the `null` that says the source is done.
   *
   * That `null` is what makes the reading worth one place rather than two. It
   * means either that the view stopped the source, which says nothing, or that
   * the source ran out on its own, which has a refusal to show — and each loop
   * used to decide which for itself, off its own copy of the two checks that
   * tell them apart.
   *
   * @param frames the source, which is `this._frames` for as long as `run`
   *               holds — a swap bumps `_frameRun`.
   * @param run the `_frameRun` this loop reads on.
   */
  private async *_frameTurns(frames: FrameSource, run: number): AsyncGenerator<SourceFrame> {
    while (this._running && run === this._frameRun) {
      const frame = await frames.next();
      // Left the view, or another source took over, while this turn was being
      // waited for: the turn is about a session or a file that is over.
      if (!this._running || run !== this._frameRun) return;
      if (frame === null) {
        // Not a stop — the check above is that — so this source ran out on its
        // own, which today means a file the browser could not play (#286). The
        // refusal is the source's to word and `_readFrames` is where the view
        // reads it; showing it is `_renderFramesError`'s.
        this._readFrames();
        return;
      }
      yield frame;
    }
  }

  /**
   * Read the frames of a source nothing is answering, and say where they stop.
   *
   * `_loop` does this as part of running, but it does not run at all without a
   * result source — no archive is open, so there is nothing to ask about the
   * pixels. Two things still need the turns. A video file the browser cannot
   * play has something to say, and the person who just chose it is owed the
   * refusal rather than a black rectangle. And the transport's clock and slider
   * are rendered from the element, so without a turn per frame they would sit
   * at wherever the file was when it was opened while the picture ran on.
   *
   * The frames themselves are dropped: there is nobody to answer them.
   */
  private async _drainFrames(frames: FrameSource, run: number) {
    for await (const _frame of this._frameTurns(frames, run)) {
      this.requestUpdate();
    }
  }

  /** Run on the file the bar reports was picked (#286). */
  private _onVideoPick(e: CustomEvent<File>) {
    void this._openFrames(videoFileFrameSource(() => this._viewer, e.detail));
  }

  /** Go back to this device's camera, releasing the file (#286). */
  private _useCamera() {
    void this._openFrames(cameraFrameSource(() => this._viewer));
  }

  /** The transport the frame source offers, or `null` for a feed of the present. */
  private get _playback(): Playback | null {
    return this._frames?.playback ?? null;
  }

  /**
   * What the frames are coming from, where it has a name: the open file (#359).
   *
   * Read off the source at render time, as `_playback` is, rather than written
   * beside each `_openFrames` call. A new session needs no reset either — it
   * starts on a camera, which names nothing.
   */
  private get _framesName(): string | null {
    return this._frames?.name ?? null;
  }

  /**
   * Open the result source, prepare the drift check, then run the loop.
   *
   * The result source is the one requirement, not the archive (#331): an
   * occupancy service brings its own layout, and what the view draws comes from
   * it whether or not an archive is bound as well. Without a source there is
   * nothing to ask — no archive and no service — and the frames go on showing
   * with nothing read off them.
   *
   * @param run the `_frameRun` the session opened its frames on. Taken before
   *            the camera prompt, so a file picked during the prompt or the
   *            model load counts as a later source.
   */
  private async _run(run: number) {
    if (!this._results) return;
    // Set before the awaits, so that leaving the view while a model is still
    // loading stops the loop before it starts.
    this._running = true;

    // A source that cannot answer is not fatal, and deliberately so — see the
    // class comment. The loop starts anyway and every sensor reports `unknown`.
    this._sourceError = await this._results.open();
    // Before the first frame, so the viewer draws the service's sensors rather
    // than none while the first `latest` is in flight.
    this._sourceLayout = this._results.layout ?? null;

    await this._openDriftCheck();

    // A file picked during the camera prompt or the model load has a loop of
    // its own already, started by `_openFrames`.
    if (run !== this._frameRun) return;

    await this._loop();
  }

  /**
   * Prepare the drift check, before the loop starts.
   *
   * Awaited rather than raced with the first frames: the per-reference FFTs are
   * the expensive half, and doing them while the loop is already running would
   * put a multi-hundred-millisecond stall into the first second of a session for
   * no gain — the loop cannot refuse on a measurement that does not exist yet
   * either way.
   *
   * A failure here is not fatal, for the same reason a missing model is not: the
   * view still has a job. It reports that drift is unmeasured, which is a weaker
   * claim than reporting no drift and the only honest one available.
   */
  private async _openDriftCheck() {
    // Not in service mode, whatever archive is bound: the service runs its own
    // check (#336), and since #333 the archive bound may be the service's own.
    if (!this._judging || !this.archive) return;
    try {
      this._driftSession = await openDriftCheck(this.archive);
      this._driftError =
        this._driftSession === null
          ? 'this layout has no images to compare the camera against'
          : null;
    } catch (err) {
      this._driftSession = null;
      this._driftError = err instanceof Error ? err.message : String(err);
      console.error('Failed to prepare the camera-drift check', err);
    }
  }

  /**
   * The drift tolerance for this layout, in `camera.resolution` pixels, or
   * `null` when no DPT resolves.
   *
   * A fraction of a track width, so it depends on the layout's scale and on how
   * close the camera is — see `driftSession.maxDriftPx`. `null` withholds the
   * verdict rather than defaulting it: an uncalibrated layout already reports
   * every sensor `unknown` / `no-calibration`, and inventing a pixel tolerance
   * for it would be a second wrong answer in a quieter voice.
   */
  private get _driftTolerancePx(): number | null {
    return maxDriftPx(this._dpt);
  }

  /**
   * Whether the camera has moved further than the layout tolerates.
   *
   * `false` until something has been measured. An unmeasured session is not a
   * steady one, but it is also not evidence of drift, and the notice says which
   * of the two it is rather than letting this boolean imply either. Also `false`
   * when no tolerance resolves — see `_driftTolerancePx`.
   */
  private get _drifted(): boolean {
    return this._driftVerdict?.past ?? false;
  }

  /** The latest measurement judged against the tolerance, or `null` without one or the other. */
  private get _driftVerdict() {
    return this._drift && driftVerdict(this._drift.displacementPx, this._dpt);
  }

  /** Drift found, and not overridden — the state that withholds L1. */
  private get _refusing(): boolean {
    return this._drifted && !this._overrideDrift;
  }

  /**
   * Take a drift sample if one is due, without blocking the frame.
   *
   * Deliberately not awaited by the caller. A check yields to the host between
   * references (`@occupancy/drift`'s async signature is reserved for exactly
   * this), so leaving it to run alongside the render loop costs the loop a few
   * interleaved milliseconds instead of the whole check — and the loop keeps
   * drawing L0 and reporting the refusal from the *previous* sample while the
   * next one is computed.
   *
   * Runs while refusing too. Nothing else would ever clear a refusal: putting
   * the camera back is the fix, and a gate that stopped measuring the moment it
   * fired could not see it happen.
   */
  private _maybeSampleDrift(frame: SourceFrame) {
    const session = this._driftSession;
    if (!session || this._driftInFlight) return;
    if (this._drift !== null && performance.now() - this._driftSampledAt < DRIFT_SAMPLE_INTERVAL_MS) {
      return;
    }

    this._driftInFlight = true;
    const run = this._frameRun;
    void (async () => {
      try {
        // The grab is synchronous and must happen now, on this frame: awaiting
        // first would measure whatever the camera was pointing at by the time
        // the check got round to it.
        const at = new Date();
        const plane = grabPlane(frame.source, frame.width, frame.height);
        const result = await session.check.check(plane);
        // A view that was disconnected mid-check, handed a different archive,
        // or switched to another frame source must not take the answer: it is
        // about references or pixels this view no longer holds.
        if (this._running && this._driftSession === session && run === this._frameRun) {
          this._drift = result;
          this._driftError = null;
          // A frame grabbed before recording started is not part of the recording.
          if (this._recording && at >= this._recording.started) {
            const settings = this._frames?.settings ?? {};
            const row = driftRow(at, result.displacementPx, this._dpt, this._overrideDrift, settings);
            this._recording = { ...this._recording, rows: [...this._recording.rows, row] };
          }
        }
      } catch (err) {
        if (this._running && this._driftSession === session && run === this._frameRun) {
          this._driftError = err instanceof Error ? err.message : String(err);
        }
        console.error('Camera-drift check failed for this frame', err);
      } finally {
        this._driftInFlight = false;
        this._driftSampledAt = performance.now();
      }
    })();
  }

  /** Start recording, or stop and download what was recorded. */
  private _toggleRecording() {
    if (this._recording === null) {
      this._recording = { started: new Date(), rows: [] };
      return;
    }
    this._stopRecording();
  }

  /** Download what was recorded, if recording, and stop. */
  private _stopRecording() {
    if (this._recording === null) return;
    downloadDriftCsv(this._recording.rows, driftCsvName(this._recording.started));
    this._recording = null;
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
   * The service bar: Details, Freeze, Reset, and the detector's interval where
   * the service runs a detector and sends `every_s`.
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
        : html`<label
            >Detector every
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
   * The video-file control, and the transport while one is playing (#286).
   *
   * The camera path only: in service mode the frames are the service's, and a
   * page that chose a source for them would be deciding what it is only
   * relaying (#331).
   *
   * `rr-video-bar` draws it and acts on the `Playback`; what comes back here is
   * the file to open and the press that goes back to the camera, because
   * swapping the frame source is this view's job (#359). The transport is
   * dropped while the file is refused — there is nothing to play — by handing
   * over no `Playback`, which leaves the picker in place to choose another file
   * with.
   */
  private _renderVideoBar() {
    return html`<rr-video-bar
      .playback=${this._framesError === null ? this._playback : null}
      .name=${this._framesName}
      @rr-video-pick=${this._onVideoPick}
      @rr-camera-use=${this._useCamera}
    ></rr-video-bar>`;
  }

  private _renderRecorder() {
    const rows = this._recording?.rows.length ?? 0;
    return html`<div class="recorder">
      <button aria-pressed=${this._recording ? 'true' : 'false'} @click=${this._toggleRecording}>
        ${this._recording
          ? `Stop and download drift (${rows} ${rows === 1 ? 'row' : 'rows'})`
          : 'Record drift'}
      </button>
    </div>`;
  }

  /**
   * One frame at a time: ask the frame source for pixels, then the result
   * source for what they mean.
   *
   * The turns are `_frameTurns`', and so is the one way out: the `null` a
   * source that is done gives. They are awaited rather than polled — the
   * pacing belongs to the source (an animation frame for the camera, a poll
   * for a service), and the view runs exactly as fast as it is fed.
   */
  private async _loop() {
    const frames = this._frames;
    const results = this._results;
    if (!frames || !results) return;
    // Captured once: the context below reads the refusal off the view, and an
    // object literal's getter cannot see `this`.
    const view = this;
    // Which source this loop is reading. A swap bumps it, and checking it
    // here, in `_frameTurns` and after each answer is what stops two loops
    // from answering into one view (#286).
    const run = this._frameRun;

    for await (const frame of this._frameTurns(frames, run)) {
      // A turn that carried no new picture carries no new pixels either, so
      // there is nothing to measure drift against and nothing to count toward
      // the rate — and the rate is 0 rather than stale, because none is what
      // the view is getting (#331). The answers that came with it are still
      // taken below: that is how every sensor reads `unknown` while a service
      // is quiet instead of the last good answers staying frozen on screen.
      const fresh = frame.fresh !== false;
      const startTime = performance.now();
      if (fresh) {
        this._maybeSampleDrift(frame);
        if (this._lastFrameTime) this._fps = 1000 / (startTime - this._lastFrameTime);
        this._lastFrameTime = startTime;
        if (frame.src !== undefined) this._src = frame.src;
        // Beside the picture, not beside the answers: what Freeze offers is
        // the frame on screen, and the two must not be able to disagree — the
        // answer below may be skipped (#334).
        this._shownFrame = frames.shownFrame ?? null;
      } else {
        // The next new frame starts the count again rather than being timed
        // from before the gap.
        this._fps = 0;
        this._lastFrameTime = 0;
        // This turn carried no frame, so there is nothing to add, even though
        // the last picture is still up.
        this._shownFrame = null;
      }

      // `drifted` is the refusal and `_dpt` is read, not resolved, per frame —
      // from the source's layout where it brings one, from `dpt` on the camera
      // path, and `null` in service mode with no layout yet (#353). The source turns the two into one state
      // per sensor: this view never builds an `unknown` of its own.
      //
      // A getter, not a value: drift lands beside the loop, and a sample that
      // arrives while this frame is being answered refuses this frame rather
      // than the next one — see `ResultContext.drifted`.
      let result;
      try {
        result = await results.resultFor(frame, {
          get drifted() {
            return view._refusing;
          },
          dpt: this._dpt,
        });
      } catch (err) {
        // `resultFor` is contracted never to reject, and the session is not
        // bet on that: a loop that died here would leave the last frame's
        // answers on screen for the rest of it, which is the one outcome worse
        // than saying nothing. Skip the frame and ask again.
        console.error('The result source rejected this frame', err);
        continue;
      }
      // An answer that lands after the view was left, or after another source
      // took over, is about a session or a file that is over.
      if (!this._running || run !== this._frameRun) return;

      // Absent is "no L0 at all", which draws no boxes and shows no car count;
      // an empty list is a model that looked and found none, which shows 0.
      this._detections = result.detections ?? null;
      this._sensorStates = result.sensorStates;
      // Per answer, so it clears itself when the next one lands.
      this._notice = result.notice ?? null;
      this._details = result.details ?? null;
      // Absent is "nothing inferred", so the readout keeps the last real
      // measurement rather than dropping to zero for a frame.
      if (result.inference !== undefined) this._inference = result.inference;
      // Read every frame: a service that re-read its manifest on a reconnect
      // has new sensor positions, and the states below are keyed on them.
      this._sourceLayout = results.layout ?? null;
      // A source answering from a layout was prepared, whatever `open()`
      // said: a service whose manifest failed then and succeeded on a reconnect
      // must not keep the notice saying it could not be read. The local model
      // brings no layout, so its own error is untouched.
      if (this._sourceLayout !== null) this._sourceError = null;
    }
  }

  /** How many sensors read `occupied` — the number a controller would act on. */
  private get _occupiedCount(): number {
    let count = 0;
    for (const state of this._sensorStates.values()) {
      if (state.state === 'occupied') count++;
    }
    return count;
  }

  /**
   * The drift notice: the refusal, the override, or the fact that neither can be
   * said.
   *
   * Three states and no fourth. A measurement inside tolerance renders nothing —
   * "the camera has not moved" is what the view says by working, and a green bar
   * repeating it every session would train the user to stop reading this row,
   * which is where the refusal appears.
   *
   * The refusal names the number and not just the verdict, because the number is
   * what tells a nudged tripod from a camera somebody re-aimed at a different
   * layout — and because the tolerance is young enough that a user
   * deciding whether to trust it needs to see what it decided on.
   */
  private _renderDriftNotice() {
    if (this._driftError !== null) {
      return html`<div class="notice">
        Camera drift is <strong>not being checked</strong> — ${this._driftError}. Sensor states are
        reported as usual, so a camera that has moved since these images were shot will read wrong
        rather than say so.
      </div>`;
    }

    if (!this._drifted) return '';

    const verdict = this._driftVerdict!;
    const px = verdict.px.toFixed(1);
    const tolerance = verdict.tolerancePx.toFixed(1);
    const tracks = verdict.tracks.toFixed(2);
    const against = this._driftSession?.refName;
    // "against", not "closest match": there is one reference now — the archive's
    // first image — so there is nothing to have been closest among (#118).
    const reference = against ? html` (reference: <code>${against}</code>)` : '';

    if (this._overrideDrift) {
      return html`<div class="notice">
        Classifying despite <strong>${px} px</strong> of camera drift${reference} — sensor states may
        be wrong, because the sensors were authored against a view the camera no longer has.
        <button @click=${() => (this._overrideDrift = false)}>Refuse again</button>
      </div>`;
    }

    // Both units, because they answer different questions. The pixel count is
    // what to compare against the readout in the stats bar; the track-width
    // figure is what says whether a sensor can still be expected to sit on the
    // car it reads, which is the failure this tolerance is set from.
    return html`<div class="notice refusing">
      The camera has drifted <strong>${px} px</strong> from this layout's reference image${reference} —
      <strong>${tracks} track widths</strong>, past the ${tolerance} px
      (${MAX_DRIFT_TRACK_FRACTION} of a track) this layout allows.
      <strong>Refusing to classify</strong>: every sensor reads <strong>unknown</strong>, and the
      boxes below are still real. Re-aim the camera to the view the archive was shot from.
      <button @click=${() => (this._overrideDrift = true)}>Classify anyway</button>
    </div>`;
  }

  /**
   * Why no frames are coming, where the frame source said (#286).
   *
   * A refusal rather than a notice: the page is being asked to run on a file it
   * cannot decode, and nothing it could say about occupancy would be about the
   * layout. The words are the source's — it knows which file was chosen.
   */
  private _renderFramesError() {
    if (this._framesError === null) return '';
    return html`<div class="notice refusing">
      <strong>No frames to run on</strong> — ${this._framesError}.
    </div>`;
  }

  /**
   * Why the source cannot answer at all, in the words that fit who it is.
   *
   * The local case names the one job that failed and the command that fixes it:
   * the model is this build's, so "set the pins and rebuild" is actionable. A
   * service's failure is its own — a manifest that would not read — and
   * inventing a local cause for it would send the reader to the wrong place
   * (#331).
   */
  private _renderSourceError() {
    if (this._sourceError === null) return '';
    if (!this._judging) {
      return html`<div class="notice">
        The occupancy service could not be read, so every sensor reads
        <strong>unknown</strong>. (${this._sourceError})
      </div>`;
    }
    return html`<div class="notice">
      No detector loaded, so every sensor reads <strong>unknown</strong>. A build loads the
      model its pins in ui/modelCopy.ts name; to run another, set them and rebuild the UI.
      (${this._sourceError})
    </div>`;
  }

  render() {
    // The source's layout is the only thing a service's frames are drawn
    // against: it answers from a manifest it read from the service, so an
    // unsaved edit in the editor cannot move what this view draws (#331). With
    // no layout yet — before the first `open()` returns, or for as long as the
    // service's manifest will not read — service mode draws no sensors at all
    // rather than the bound archive's, which since #333 is the service's own
    // copy carrying exactly those unsaved edits (#353). The archive is the
    // fallback on the camera path, where it is what the model answers about.
    const layout = this._sourceLayout;
    const manifest = this._judging ? this.archive?.getManifest() : undefined;
    const sensors = layout?.sensors ?? manifest?.layout.sensors ?? [];
    const resolution = layout?.resolution ?? manifest?.camera.resolution ?? DEFAULT_RESOLUTION;
    const showDetails = this._detailsOpen && !this._judging;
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
      <rr-stats-bar
        .service=${!this._judging}
        .delays=${this._details?.delays ?? null}
        .fps=${this._fps}
        .cars=${this._detections?.length ?? null}
        .occupied=${this._occupiedCount}
        .inference=${this._judging ? this._inference ?? 0 : null}
        .alignment=${this._judging ? this._drift?.displacementPx ?? null : null}
        .alignmentTolerance=${this._judging ? this._driftTolerancePx : null}
      ></rr-stats-bar>

      ${this._renderFramesError()}

      ${this._renderSourceError()}

      ${this._notice ? html`<div class="notice">${this._notice}</div>` : ''}

      ${this._writeFailure ? html`<div class="notice refusing">${this._writeFailure}</div>` : ''}

      ${this._judging && this._dpt === null
        ? html`<div class="notice">
            This layout has no calibration, so no DPT resolves. The detector needs it, so no cars
            are detected and every sensor reads <strong>unknown</strong>. Place calibration points
            in the editor.
          </div>`
        : ''}

      ${this._judging ? this._renderDriftNotice() : ''}

      ${this._judging ? this._renderRecorder() : this._renderServiceBar()}

      ${this._judging ? this._renderVideoBar() : ''}

      <rr-viewer
        .src=${this._src}
        .stream=${this._stream}
        .videoSrc=${this._videoSrc}
        .detections=${drawn.detections ?? []}
        .sensors=${drawn.sensors}
        .sensorStates=${this._sensorStates}
        .dpt=${this._dpt}
        .resolution=${resolution}
        .tracks=${drawn.tracks}
        .calibrationPoints=${drawn.calibrationPoints}
        @rr-video-pause=${() => this.requestUpdate()}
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

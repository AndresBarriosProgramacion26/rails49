/**
 * Where the live view's frames and its answers come from (#330).
 *
 * The loop in `rr-live-view` asks a **frame source** for a frame and then asks a
 * **result source** for that frame's L0 and L1. The occupancy service is both
 * (`occupancyService.ts`): it answers `latest` with a frame and its results
 * together, so the same object is handed in as `frames` and as `results`, and a
 * frame may carry data that only its own source reads, which is why
 * {@link SourceFrame} is a floor and not a ceiling. Tests hand in stand-ins.
 */

import type { Detection, Frame } from './detection.js';
import type { ReferencePoint, Sensor, Track } from '@rails49/r49';
import type { LiveDetails } from './liveContract.js';
import type { SensorState } from './occupancy.js';

/**
 * What an occupancy service sent beyond L0 and L1, for `rr-service-details`
 * (#332): `LIVE.md`'s optional fields, with each sensor's patch as an object
 * URL. The source owns those URLs and releases them when its next answer
 * arrives.
 */
export interface ServiceDetails extends Omit<LiveDetails, 'patches'> {
  /** Sensor id to its patch's object URL. Absent where the service sent no `patches`. */
  readonly patches?: ReadonlyMap<string, string>;
}

/**
 * One frame, with the intrinsic size it decoded at.
 *
 * An implementation may carry more on its frames — a service's frame arrives
 * with its results attached (#331) — and only that source reads the extra.
 */
export interface SourceFrame {
  /** The decoded picture. */
  readonly source: CanvasImageSource;
  /** The width it decoded at, in its own pixels. */
  readonly width: number;
  /** The height it decoded at, in its own pixels. */
  readonly height: number;
  /**
   * What `rr-viewer` shows through `src` (#331). Absent on a turn that
   * carried no new picture. The source owns the URL and releases it; the view
   * only shows it.
   */
  readonly src?: string;
  /**
   * Whether this turn carried a picture the view has not shown.
   *
   * Absent is `true` — a frame the source just read. `false` is a turn that
   * carried no new frame: an occupancy service with nothing to send or a
   * request of its that failed (#331). The view keeps the picture already on screen,
   * stops counting the turn toward the rate, and takes the answers that came
   * with it — which is how every sensor reads `unknown` and the rate reads 0
   * while the source is quiet, instead of the last good answers staying frozen
   * on screen.
   *
   * Nothing may read pixels from a turn that is not fresh. `source` is then
   * whatever picture is still up, or an empty image where there has never been
   * one.
   */
  readonly fresh?: boolean;
}

/**
 * The frame on screen as the bytes it arrived in, for a view that can put it
 * into the archive (#334).
 *
 * Held beside the object URL the picture is shown through, and for as long as
 * that picture is up: the URL is released when the next frame replaces it, and
 * these bytes go at the same moment. A `Blob` rather than an array because
 * that is what arrived and nothing here decodes it — whoever stores it reads
 * the bytes out once, at the press.
 */
export interface ShownFrame {
  /**
   * The source's id for the answer this frame came in — a service's
   * `frame_id`, which it sends back as `after`. It is a token, never parsed:
   * all a reader may do is compare it with another, which is how a second
   * press on one frame is told from a press on the next.
   */
  readonly id: string;
  /** The frame's bytes, exactly as the source received them. */
  readonly bytes: Blob;
}

/**
 * Where frames come from.
 *
 * `next()` is the loop's pacing as well as its input — it resolves when there is
 * something to run on, so a source that is not ready yet holds the loop rather
 * than spinning it.
 */
export interface FrameSource {
  /** Acquire whatever the frames come from. */
  start(): Promise<void>;
  /** Release it. A `next()` already being waited for resolves `null`. */
  stop(): void;
  /**
   * The next turn to run, once there is one.
   *
   * `null` after {@link stop}, which is what ends the loop — the one way out, so
   * a stopped source cannot leave the view running on frames nobody owns.
   *
   * A source with no picture to give may resolve a turn that is not fresh
   * rather than holding the loop ({@link SourceFrame.fresh}): the view can
   * only report that it is getting nothing on a turn it takes.
   */
  next(): Promise<SourceFrame | null>;
  /**
   * The frame the **current answer** carried, for Freeze to add (#334), or
   * `null`/absent where that answer carried none.
   *
   * `null` rather than the last frame on a turn with no picture, even though
   * that picture stays on screen: it is out of date, and adding it to the
   * archive as the layout now would be recording a photograph of a moment the
   * service has already said it cannot see.
   *
   * A getter, read by the view per turn: it changes with the picture.
   */
  readonly shownFrame?: ShownFrame | null;
}

/**
 * L0 and L1 for one frame.
 *
 * `sensorStates` holds **every** sensor of the source's layout, always, so the
 * view never builds an `unknown` of its own.
 */
export interface FrameResult {
  /**
   * L0 for this frame, or absent where the source publishes no L0 at all.
   *
   * Empty, never stale, when a model looked and found nothing. Absent is the
   * other fact: nothing counted cars for this frame — an occupancy service that
   * has no DPT produces no boxes to publish (#331) — so no boxes are drawn.
   */
  readonly detections?: readonly Detection[];
  /** L1 for the same frame, keyed by sensor id — one entry per sensor. */
  readonly sensorStates: ReadonlyMap<string, SensorState>;
  /**
   * What to tell the user about this answer, or absent when there is
   * nothing to say.
   *
   * Distinct from {@link ResultSource.open}'s message, which is why the source
   * cannot answer at all. This one comes and goes with the answers: a service
   * with no frames says why, and a request that failed says that it did (#331).
   */
  readonly notice?: string;
  /**
   * What a service sent for this answer beyond L0 and L1 (#332). Absent from
   * a service's failed answer.
   */
  readonly details?: ServiceDetails;
}

/**
 * The layout a result source answers against (#331).
 *
 * An occupancy service holds its own manifest, read from the service and not
 * from anything this page has open, and it is the sensors in *that* manifest
 * that its answers are keyed on and whose positions are drawn. So an unsaved
 * edit in the editor cannot move what the live view draws.
 */
export interface SourceLayout {
  /** The sensors answered, in {@link resolution} pixels. */
  readonly sensors: readonly Sensor[];
  /** The frame those sensors and the detections are expressed in. */
  readonly resolution: Frame;
  /** Dots per track, or `null` where the layout resolves none. */
  readonly dpt: number | null;
  /** The layout's tracks, which the view draws while Details is open (#332). */
  readonly tracks: readonly Track[];
  /** The layout's calibration points, which the view draws while Details is open (#409). */
  readonly calibrationPoints: readonly ReferencePoint[];
}

/**
 * Where a frame's answers come from.
 *
 * `resultFor` never rejects. A frame that fails is one frame, and the loop must
 * keep running and report `unknown` for it rather than freezing the last
 * answer on screen.
 */
export interface ResultSource {
  /**
   * Prepare to answer.
   *
   * @returns why it cannot, as the message to show, or `null` when it can.
   */
  open(): Promise<string | null>;
  /** Release the connection. */
  close(): void;
  /** L0 and L1 for one frame. Never rejects. */
  resultFor(frame: SourceFrame): Promise<FrameResult>;
  /**
   * The layout these answers are about, or `null`/absent before the source
   * has one. Nothing stands in for it: no sensors drawn and DPT `null` (#353).
   *
   * A getter, read by the view on every frame rather than once at `open()`:
   * a service re-reads its manifest whenever its event stream reconnects, and a
   * sensor that moved has to reach the viewer with the state keyed on it (#331).
   */
  readonly layout?: SourceLayout | null;
  /**
   * Ask for each sensor's patch from the next request on, or stop asking
   * (#332). Only a service has patches to send.
   */
  setPatches?(on: boolean): void;
}

/** The pair `rr-live-view` runs on: an occupancy service fills both with the same object. */
export interface LiveSources {
  readonly frames: FrameSource;
  readonly results: ResultSource;
}

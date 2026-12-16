import { LitElement, html, css } from 'lit';
import { customElement, property, query, state } from 'lit/decorators.js';
import { CHECKED_REASONS, getDPT } from '@rails49/r49';
import type { Image, ManifestData, Point } from '@rails49/r49';
import { addPickedFiles } from './imageAdd.js';
import type {
  ClickResult,
  Drag,
  EditSession,
  MenuSubject,
  Reveal,
  RulerView,
} from './editSession.js';
import { NEW_ARCHIVE_MESSAGE } from './editSession.js';
import {
  boundsOfPoints,
  isClick,
  panZoomRect,
  rectBetween,
  revealZoom,
  samePoint,
  wheelZoomFactor,
  wheelZoomRect,
  zoomRectFromDrag,
  CLICK_SLOP_SCREEN_PX,
} from './geometry.js';
import type { FrameSize, Rect, Size } from './geometry.js';
import type { PendingCar } from './carMarker.js';
import type { Track } from './track.js';
import { trackHint } from './trackHint.js';
import { zoneHint } from './zoneChain.js';
import type { TrackCues } from './trackMarker.js';
import { isInsideOpenDialog, isTypingTarget } from './keyboard.js';
import type { RulerDrawing } from './rulerMarker.js';
import type { BlockDrawing } from './blockMarker.js';
import {
  FINDING_COLOR,
  findingAt,
  findingCentre,
  findingsQueue,
  nextStillQueued,
  queuedFindingBounds,
  queuePosition,
  sameFinding,
  settle,
  step,
  strike,
} from './findingsQueue.js';
import type { FindingsFiles, FindingsQueue, QueuePlace, QueuedFinding } from './findingsQueue.js';
import type { FindingsFileSummary, FindingsReasonDetail, FindingsStepDetail } from './rr-findings-queue.js';
import type { CountRow } from './statisticsTable.js';
import { classChoices, rootClass } from './vocabulary.js';
import type { ClassChoice } from './vocabulary.js';
import { lookTheme, TURN_HEIGHT_PX } from '@rails49/look';
import type { HistoryHighlight } from './history.js';
import { HIGHLIGHT_DURATION_MS } from './highlight.js';
import { makeThumbnail } from './thumbnail.js';
import type {
  ViewerContextMenuDetail,
  ViewerDoubleClickDetail,
  ViewerHighlight,
  ViewerMediaFrameDetail,
  ViewerPointerDetail,
  ViewerWheelDetail,
  ViewerViewportDetail,
} from './rr-viewer.js';
import type { CalibrationCommitDetail, RRCalibrationDialog } from './rr-calibration-dialog.js';
import type { SensorCommitDetail, RRSensorDialog } from './rr-sensor-dialog.js';
import type { BlockCommitDetail, RRBlockDialog } from './rr-block-dialog.js';
import { blockLabel, blockSensorIds } from './block.js';
import type { BlockEnd } from './block.js';
import type {
  ContextMenuItem,
  ContextMenuSelectDetail,
  RRContextMenu,
} from './rr-context-menu.js';

import '@shoelace-style/shoelace/dist/components/checkbox/checkbox.js';
import '@shoelace-style/shoelace/dist/components/icon-button/icon-button.js';
import '@shoelace-style/shoelace/dist/components/input/input.js';
import '@shoelace-style/shoelace/dist/components/tooltip/tooltip.js';
import type { SlCheckbox, SlInput } from '@shoelace-style/shoelace';
import './rr-viewer.js';
import './rr-thumbnail-bar.js';
import './rr-calibration-dialog.js';
import './rr-sensor-dialog.js';
import './rr-block-dialog.js';
import './rr-context-menu.js';
import './rr-findings-queue.js';

/** A dialog open on a reference point: a new one, or an existing one. */
type PendingCalibration = Extract<
  ClickResult,
  { kind: 'place-reference-point' } | { kind: 'edit-reference-point' }
>;

/**
 * Delete, the verb every object carries.
 *
 * It is why the editor needs no delete mode at all (`SPEC.md` § Right-click is
 * state-dependent). Reclassify — and the dotted class taxonomy as a submenu —
 * joins it when there are cars to reclassify. The `id` is what the editor
 * dispatches on and the label is what the user reads, so the same verb reads
 * correctly for each subject.
 */
const CALIBRATION_ITEMS: readonly ContextMenuItem[] = [
  { id: 'delete', label: 'Delete calibration point' },
];

/**
 * A sensor's verbs. Edit is here as well as on a click, because a click on an
 * object is not a verb anyone can see, and the menu is where one is looked for.
 */
const SENSOR_ITEMS: readonly ContextMenuItem[] = [
  { id: 'edit', label: 'Edit sensor…' },
  { id: 'delete', label: 'Delete sensor' },
];

/** What the block dialog is open on: the ends of a block to make, or the name of a block to rename. */
type PendingBlock = { readonly ends: readonly [BlockEnd, BlockEnd] } | { readonly rename: string };

/** The verbs a sensor of a block adds (#1897): removing the block leaves both its sensors. */
const BLOCK_SENSOR_ITEMS: readonly ContextMenuItem[] = [
  ...SENSOR_ITEMS,
  { id: 'rename-block', label: 'Rename block…' },
  { id: 'remove-block', label: 'Remove block' },
];

/**
 * Prefix of a row that reclassifies the subject to one class:
 * `reclassify:<class>`.
 *
 * The class is in the id and the car is not, because the subject already holds
 * the car — the menu is opened on one body, and a body is one object however
 * many cars are coupled to it.
 */
const RECLASSIFY_ROW_PREFIX = 'reclassify:';

/**
 * Prefix of a row that only **opens** a reclassify submenu.
 *
 * Its own prefix rather than a reclassify row with the class left off: an id
 * identifies a row, and two rows sharing one would defeat that the first time
 * something looked a row up. It also cannot be mistaken for a verb — the parse
 * below rejects it on the prefix alone.
 */
const RECLASSIFY_GROUP_ROW_PREFIX = 'reclassify-group:';

/** The class a `reclassify:` row names, or null for any other row. */
function classOfReclassifyRow(id: string): string | null {
  // A group row is opened rather than chosen, and its prefix is what says so.
  if (!id.startsWith(RECLASSIFY_ROW_PREFIX)) return null;
  return id.slice(RECLASSIFY_ROW_PREFIX.length) || null;
}

/**
 * The taxonomy as menu rows, for one car.
 *
 * Generated from the vocabulary in `@rails49/r49`'s data file (`vocabulary.ts`), so
 * a release adding a subtype there changes this menu at the version bump with **no code
 * edit** — and the root is not among them, because it is required in the
 * stored class and absent from the UI (detector's `SPEC.md` § Parameters
 * live in `config.yaml`).
 *
 * A subtype that has subtypes of its own is a submenu, and a submenu's first
 * row is that subtype itself: a row that opens something cannot also be chosen,
 * and "a loco whose kind I cannot tell from the photograph" is a real answer
 * that must stay reachable.
 */
function reclassifyItems(choices: readonly ClassChoice[]): ContextMenuItem[] {
  return choices.map(choice => {
    const id = `${RECLASSIFY_ROW_PREFIX}${choice.class}`;
    if (choice.children.length === 0) return { id, label: choice.name };
    return {
      // The row that opens this subtype's submenu, distinct from the row inside
      // it that selects the subtype — see {@link RECLASSIFY_GROUP_ROW_PREFIX}.
      id: `${RECLASSIFY_GROUP_ROW_PREFIX}${choice.class}`,
      label: choice.name,
      items: [{ id, label: `${choice.name} (unspecified)` }, ...reclassifyItems(choice.children)],
    };
  });
}

/**
 * A car's verbs: delete, and reclassify when the taxonomy offers anything.
 *
 * Delete is the whole error-correction path for a label — deleting the middle
 * car of three leaves two cars and no residue, because a train is derived from
 * coincident endpoints and there is nothing else to clean up.
 *
 * Reclassify is **absent, not empty**, when the root has no subtypes: a
 * submenu that opens onto nothing is a worse answer than the absence of one,
 * which is the same rule that keeps a verbless object from opening a menu at
 * all.
 *
 * The rows name no car, because the subject is one (#45). They read the same
 * for a free car and for the middle of a twelve-car consist, which is what
 * naming the subject by its **body** rather than by a shared handle buys.
 */
function carItems(): ContextMenuItem[] {
  const choices = classChoices();

  const items: ContextMenuItem[] = [{ id: 'delete', label: 'Delete' }];
  if (choices.length > 0) {
    items.push({
      // A group row: opened, never chosen. Its class is the root's, so every
      // group row in the tree is `reclassify-group:<class>` and each is unique.
      id: `${RECLASSIFY_GROUP_ROW_PREFIX}${rootClass()}`,
      label: 'Reclassify car',
      items: reclassifyItems(choices),
    });
  }
  return items;
}

/** The rows a menu offers for its subject; `block` is the block a sensor subject is an end of, or null. */
function itemsFor(subject: MenuSubject, block: string | null): readonly ContextMenuItem[] {
  switch (subject.kind) {
    case 'calibration':
      return CALIBRATION_ITEMS;
    case 'sensor':
      return block === null ? SENSOR_ITEMS : BLOCK_SENSOR_ITEMS;
    case 'car':
      return carItems();
    case 'track': {
      const line = { id: 'delete', label: 'Delete line' };
      if (!subject.gap) return [line];
      const mark = subject.gap.straight
        ? { id: 'make-free', label: 'Make free' }
        : { id: 'make-straight', label: 'Make straight' };
      return [mark, line];
    }
    case 'track-click':
      return [
        { id: 'delete', label: 'Delete click' },
        { id: 'delete-line', label: 'Delete line' },
      ];
    case 'zone':
      return [{ id: 'delete', label: 'Delete zone' }];
    case 'checked':
      return [
        { id: 'delete', label: 'Remove checked point' },
        {
          id: 'reason-group',
          label: 'Reason',
          items: [
            ...CHECKED_REASONS.map(reason => ({ id: `${REASON_ROW_PREFIX}${reason}`, label: reason })),
            { id: 'no-reason', label: 'No reason' },
          ],
        },
      ];
  }
}

/** Prefix of a checked point's row that sets its reason (#462); the rest is the reason. */
const REASON_ROW_PREFIX = 'reason:';

/**
 * Whether a press or release is the primary button — the only one that authors.
 *
 * `button` is 0 for a left click, for a touch and for a pen tip, and 2 for a
 * right click; a `pointermove` reports -1, which is why only the ends of a
 * gesture are filtered. The editor reads it off `originalEvent` rather than
 * asking `rr-viewer` to, because which buttons mean something is the editor's
 * decision and the live view has no gestures at all.
 */
function isPrimaryButton(event: PointerEvent): boolean {
  return event.button <= 0;
}

/**
 * What a drag does to the **view** rather than to the manifest (#44), or `null`
 * for the drags that author.
 *
 * Decided once the pointer leaves the click slop, off where it was pressed:
 * whether an object is there, and whether the editor is zoomed.
 *
 * * `zoom-rect` — a plain drag from empty image while unzoomed, and a
 *   **Shift**-drag anywhere. Plain drag is the path that has to work on every
 *   engine and on touch, where the primary button is the only button; Shift is
 *   the desktop escape hatch for a frame with no empty pixel to start from.
 * * `pan` — a plain drag from empty image while zoomed. Making the plain
 *   gesture state-dependent is a real cost, accepted on the same grounds
 *   right-click already accepts it: the two states differ by something the
 *   image itself makes obvious.
 *
 * Neither writes to the manifest, so neither opens a history entry: zoom is
 * view state and never enters the stack (`SPEC.md` § Undo and redo names it).
 */
type ViewGesture = 'zoom-rect' | 'pan';

/**
 * The pointer gesture in flight: one press, its moves, and its end.
 *
 * Whether it is a click, a view gesture or a drag of an object is decided once
 * the pointer leaves the click slop, from the press position.
 */
interface LiveGesture {
  /** Only this pointer drives the gesture; a second finger is ignored. */
  readonly pointerId: number;
  /** Where the press landed, in image pixels. Every delta is measured from here. */
  readonly origin: Point;
  /**
   * Where the press landed on the glass, in client pixels. Only a pan reads
   * it: panning moves the transform image coordinates are reported through.
   */
  readonly originClient: Point;
  /** Image pixels per screen pixel at the press. */
  readonly scale: number;
  /** Shift held at the press: a zoom rect wherever the drag begins. A click reads it not at all. */
  readonly shiftKey: boolean;
  /** The zoom rect the press started on — what a pan's travel is applied to. */
  readonly zoomAt: Rect | null;
  /** What this drag does to the view, or null while it is a click or an object drag. */
  view: ViewGesture | null;
  /** The object drag, once the gesture is one. */
  drag: Drag | null;
  /**
   * Set once the pointer leaves the click slop, and sticky: a drag walked back
   * to where it started is still a drag, not a click.
   */
  dragging: boolean;
}

/**
 * A transient message for the user, carried up to `rr-app`'s toast.
 *
 * The editor states its own refusals rather than swallowing them — a gesture
 * that does nothing and says nothing reads as a broken editor — but it does not
 * own a place to put them: toasts live in `rr-app`, so this goes up with every
 * other `rr-*` event. It is a **notice, not an error**: nothing failed, the
 * editor declined to author something.
 */
export interface NotifyDetail {
  /** Plain text. */
  readonly message: string;
  /** How long the toast stays up, in ms; until closed when absent. */
  readonly duration?: number;
}

/** An image's blob URLs: full size for the viewer, a small copy for the strip. */
interface ImageUrls {
  full: string;
  thumbnail: string | null;
}

/** Revokes both of an image's URLs, and marks them revoked by emptying `full`. */
function revokeImageUrls(urls: ImageUrls) {
  URL.revokeObjectURL(urls.full);
  if (urls.thumbnail) URL.revokeObjectURL(urls.thumbnail);
  urls.full = '';
  urls.thumbnail = null;
}

/** How long a notice from the session stays up, in ms (#324). */
const NOTICE_MS = 3000;

/**
 * One notice for everything a read pass could not get (#333).
 *
 * Named rather than counted up to three, because the name is what tells the
 * person whether the image they are about to label is one of them.
 */
function unreadNotice(filenames: readonly string[]): string {
  const what = filenames.length === 1 ? 'image' : 'images';
  return `Could not read ${filenames.length} ${what}: ${filenames.join(', ')}`;
}

/**
 * Main editor view: shows an archive's images and what is authored on them,
 * and turns pointer, dialog and menu events into calls on an `EditSession`.
 *
 * The session holds the editing rules and the state they depend on: the tool,
 * the chain, drags, and the image on screen. This element holds what is only
 * for display — dialogs and menus and what they are open on, zoom and pan, the
 * highlight after an undo, and blob URLs — and re-renders
 * whenever the session changes. See ADR 0017.
 *
 * Takes `session`, `cameraReady`, `capturable` (false drops the camera button,
 * for a corpus archive, #463), `readOnly` and `emptyMessage`, the
 * sentence shown with no archive in place of its own (#382). Takes
 * `findingsFiles` and `findingsRefusal`, and steps through the files' findings
 * (#439, #440, `findingsQueue.ts`); `findingsRow`, a row of the statistics
 * table picked, narrows them to the row's (#465). Emits `rr-notify` (`NotifyDetail`) when a
 * click is refused, and for `NOTICE_MS` with each notice the session sends
 * (`subscribeNotices`). Emits `rr-frame-capture` (no detail) when the camera
 * button is pressed.
 *
 * It shows what the session's view holds (#458): Setup the reference image
 * alone, with no thumbnail bar; Label every image, with the camera and file
 * buttons and the completeness control; Review every image, with the
 * findings queue. Setup says so once a save gave the archive a new id (#460).
 *
 * The camera button asks `rr-app` for the occupancy service's next frame
 * (#381), and the file button adds images from files. `readOnly` turns authoring off: a
 * click, a drag of a point, a right-click, the completeness control and the
 * thumbnail bar's add and delete. Zoom and pan stay.
 *
 * It owns the zoom (#44): a drag on empty image draws a rect to zoom to, or
 * pans once zoomed, a Shift-drag draws a rect wherever it begins, and the
 * wheel zooms in or out about the pointer (`geometry.ts` § `wheelZoomRect`). Zoom
 * writes nothing, survives an image change and a live chain, and a reveal pans
 * to keep what an undo changed on screen.
 */
/** What a page on a read-only occupancy service says (#381). `rr-app` toasts it too. */
export const READ_ONLY_MESSAGE = 'This occupancy service does not accept changes.';

@customElement('rr-editor-view')
export class RREditorView extends LitElement {
  /** The archive being edited, with its rules and history. Created by `rr-app`. */
  @property({ attribute: false }) session: EditSession | null = null;
  /** Whether the service's answer carries a frame, which enables the camera button (#381). */
  @property({ attribute: false }) cameraReady = false;
  /** Whether editing is off, for a service that does not accept changes (#381). */
  @property({ attribute: false }) readOnly = false;
  /** Whether Label offers the camera button: not on a corpus archive (#463). */
  @property({ attribute: false }) capturable = true;
  /** What to say with no archive, in place of the editor's own sentence, or `null` (#382). */
  @property({ attribute: false }) emptyMessage: string | null = null;
  /**
   * The findings files open beside the archive, from `rr-app` (#439, #440).
   * The queue is made for each archive in turn.
   */
  @property({ attribute: false }) findingsFiles: FindingsFiles = {
    predictions: null,
    scoredPositions: null,
  };
  /** Why the last findings file was refused, or `null`. */
  @property({ attribute: false }) findingsRefusal: string | null = null;
  /** The row of the statistics table picked, which narrows the queue (#465), or `null`. */
  @property({ attribute: false }) findingsRow: CountRow | null = null;
  /**
   * Blob URLs for each image, by filename: the full-size image for the viewer,
   * and a small copy for the thumbnail strip (#252), `null` until it is made.
   */
  @state() private _imageUrls: Map<string, ImageUrls> = new Map();
  /**
   * The loaded image's size against the archive's, when the two are different
   * **shapes**, and `null` whenever they agree.
   *
   * `camera.resolution` is one value for the whole archive while the images are
   * per image (`SPEC.md` § Output encoding), so nothing binds an image's own
   * dimensions to the frame its labels are authored in. The viewer draws the
   * frame stretched over the photograph either way (#41), and the stretch is
   * stated here, above the image it is about.
   */
  @state() private _frameMismatch: ViewerMediaFrameDetail | null = null;
  /**
   * Images whose bytes this session could not get: a read that failed, or a
   * name the archive has no bytes under (#333). Not asked for again — see
   * {@link _syncImageUrls} — and dropped when the name leaves the archive, or
   * with the session.
   */
  private _unreadable = new Set<string>();
  /**
   * The session a read pass is running for, or null when none is.
   *
   * The **session** and not a flag: a pass whose read is still awaiting the
   * network when the archive is replaced must not hold the next session's pass
   * shut, and must not clear a claim that is no longer its own.
   */
  private _reading: EditSession | null = null;
  /** Stops listening to the session. */
  private _unsubscribe: (() => void) | null = null;
  /** Stops listening to the session's notices. */
  private _unsubscribeNotices: (() => void) | null = null;
  /** The reference point a dialog is open on, or null when none is. */
  private _pendingCalibration: PendingCalibration | null = null;
  /** The sensor the dialog is open on, by `id`, or null when none is. */
  private _pendingSensor: { readonly id: string } | null = null;
  /** What the block dialog is open on, or null when it is closed. */
  private _pendingBlock: PendingBlock | null = null;
  /** The press in flight, or null between gestures. At most one at a time. */
  private _gesture: LiveGesture | null = null;
  /** What the context menu is open on, or null when it is closed. */
  private _menuSubject: MenuSubject | null = null;
  /**
   * Where the pointer last was, in whole image pixels, while a car chain is
   * live: the rubber band's far end. Nothing follows the pointer while track
   * is traced.
   */
  @state() private _cursor: Point | null = null;
  /**
   * Where the pointer last was over the image, and its scale, under the
   * track tool: the preview and the hover follow it (#324). Null once it
   * leaves the image.
   */
  @state() private _trackPointer: { readonly at: Point; readonly scale: number } | null = null;
  /** The ruler's height field as typed, so a re-render keeps a half-typed number. */
  @state() private _rulerHeightText = '';
  /**
   * The objects a reveal is pointing at, or `null` when none is. Held as ids
   * and pixels and resolved on every render, so a later edit cannot leave the
   * glow on the wrong object.
   */
  @state() private _highlight: readonly HistoryHighlight[] | null = null;
  /** Clears {@link _highlight}. Restarted by each reveal, cancelled on teardown. */
  private _highlightTimer: ReturnType<typeof setTimeout> | null = null;
  /**
   * The region of the authored frame on screen, or `null` for all of it (#44).
   * View state: it never enters the history, it survives image changes, and
   * it is dropped for a new archive.
   */
  @state() private _zoom: Rect | null = null;
  /** The rect being dragged out, or null when none is. */
  @state() private _zoomPreview: Rect | null = null;
  /**
   * The viewer's viewport in screen pixels, as it last reported it, for the
   * cap on how far a rect may zoom in. Zeros until the viewer has laid out.
   */
  private _viewport: Size = { width: 0, height: 0 };
  /** Keys of the classifier findings struck in this session (`findingsQueue.ts`'s `strike`). */
  private _struck: ReadonlySet<string> = new Set();
  /** The queue for the open file and the archive as it is now, made on each update. */
  private _queue: FindingsQueue | null = null;
  /** Where the editor is in {@link _queue}. */
  private _place: QueuePlace | null = null;
  /** The checked point the last label-is-right set and its image, for its reason (#462). */
  private _justChecked: Promise<{ filename: string; point: Point } | null> = Promise.resolve(null);
  /** The finding the zoom was last set to, so it moves only when the finding does. */
  private _framed: QueuedFinding | null = null;

  @query('rr-calibration-dialog') private _calibrationDialog!: RRCalibrationDialog;
  @query('rr-sensor-dialog') private _sensorDialog!: RRSensorDialog;
  @query('rr-block-dialog') private _blockDialog!: RRBlockDialog;
  @query('rr-context-menu') private _contextMenu!: RRContextMenu;

  static styles = [
    lookTheme,
    css`
    :host {
      display: flex;
      flex-grow: 1;
      height: 100%;
      overflow: hidden;
    }

    .main-content {
      flex-grow: 1;
      /* A flex item will not shrink below its content by default, and the
         thumbnail strip's content is a row of every image: without this a
         narrow window clips the photograph instead of letterboxing it. */
      min-width: 0;
      display: flex;
      flex-direction: column;
      background: var(--sl-color-neutral-0);
      position: relative;
    }

    /* The viewer and the controls drawn on top of it. Positioned, so the fit
       control is placed against the photograph rather than against the column
       of readout bars around it. */
    .viewer-wrap {
      position: relative;
      flex-grow: 1;
      /* A flex item will not shrink below its content by default, and the
         viewer's content is the photograph: without this the readout bars are
         pushed off the bottom of a short window. */
      min-height: 0;
    }

    rr-viewer {
      width: 100%;
      height: 100%;
    }

    /* Present only while zoomed (#44) — "show zoom bars as needed", applied to
       the one control there is. It sits on the glass; see _renderFitControl. */
    .fit-control {
      position: absolute;
      top: 0.5rem;
      right: 0.5rem;
      font-size: 1.5rem;
      background: rgba(0, 0, 0, 0.45);
      border-radius: 8px;
    }

    .fit-control::part(base) {
      color: white;
    }

    .fit-control::part(base):hover {
      color: var(--sl-color-neutral-100);
    }

    rr-thumbnail-bar {
      flex-shrink: 0;
    }

    .placeholder {
      padding: 2rem;
      color: var(--sl-color-neutral-500);
    }

    .frame-warning {
      flex-shrink: 0;
      padding: 0.5rem 1rem;
      font-family: var(--sl-font-mono);
      font-size: var(--sl-font-size-small);
      background: var(--sl-color-warning-100);
      color: var(--sl-color-warning-800);
      border-bottom: 1px solid var(--sl-color-neutral-200);
    }

    .frame-warning .detail {
      margin-left: 1.5rem;
    }

    .track-hint,
    .zone-hint,
    .ruler-bar,
    .read-only,
    .new-archive {
      flex-shrink: 0;
      padding: 0.5rem 1rem;
      font-size: var(--sl-font-size-small);
      background: var(--sl-color-neutral-100);
      color: var(--sl-color-neutral-700);
      border-bottom: 1px solid var(--sl-color-neutral-200);
    }

    .ruler-bar {
      display: flex;
      align-items: center;
      gap: 0.5rem;
    }

    .ruler-bar sl-input {
      width: 7rem;
    }

    .findings-refusal {
      flex-shrink: 0;
      padding: 0.5rem 1rem;
      font-size: var(--sl-font-size-small);
      background: var(--sl-color-danger-100);
      color: var(--sl-color-danger-800);
      border-top: 1px solid var(--sl-color-neutral-200);
    }

    .ruler-bar .refusal {
      color: var(--sl-color-danger-800);
    }

    /* Directly above the thumbnail bar, whose badges are the same flag read for
       every other image. */
    .complete-bar {
      flex-shrink: 0;
      display: flex;
      align-items: center;
      gap: 1.5rem;
      padding: 0.5rem 1rem;
      font-size: var(--sl-font-size-small);
      background: var(--sl-color-neutral-100);
      color: var(--sl-color-neutral-700);
      border-top: 1px solid var(--sl-color-neutral-200);
    }

    .complete-bar .detail {
      color: var(--sl-color-neutral-600);
    }

    /* At look's turn height the rail lies down as a strip along the top of
     * the work pane (#42). The readout bars give back their vertical padding
     * at the same time: they wrap to two lines at this width and were the
     * other thing taking height from the viewer. */
    @media (max-height: ${TURN_HEIGHT_PX}px) {
      .frame-warning,
      .track-hint,
      .zone-hint,
      .ruler-bar,
      .complete-bar {
        padding: 0.3rem 1rem;
      }
    }
  `,
  ];

  protected willUpdate(changedProperties: Map<string, unknown>) {
    if (changedProperties.has('session')) {
      this._listen();
      this._clearHighlight();
      this._frameMismatch = null;
      this._cursor = null;
      this._imageUrls.forEach(revokeImageUrls);
      this._imageUrls = new Map();
      // What the last archive could not read says nothing about this one.
      this._unreadable = new Set();
      // A pass still awaiting the old archive's bytes will see the session has
      // changed and stand down; it must not hold the next pass shut until then.
      this._reading = null;
      // Zoom rects mean nothing on the next archive.
      this._fitZoom();
      // A new archive starts with no finding struck and no place in its queue.
      this._struck = new Set();
      this._queue = null;
      this._place = null;
      this._framed = null;
      this._rulerHeightText = this.session ? String(this.session.ruler.heightMm) : '';
    }
    if (changedProperties.has('findingsFiles')) {
      this._findingsFilesChanged(changedProperties.get('findingsFiles') as FindingsFiles | undefined);
    } else if (changedProperties.has('session') || changedProperties.has('findingsRow')) {
      // Another archive with the files kept, as when Review opens a corpus
      // archive (#463), or another row picked (#465), goes to the queue's
      // first finding as a file just opened does.
      this._findingsFilesChanged(this.findingsFiles);
    }
    if (!this.session?.chain) this._cursor = null;
    this._settleQueue();
  }

  /**
   * A findings file was opened or refused. A new scored-positions file starts
   * with no finding struck. An opened file goes to the queue's first finding.
   */
  private _findingsFilesChanged(before: FindingsFiles | undefined) {
    const files = this.findingsFiles;
    this._queue = null;
    if (before?.scoredPositions !== files.scoredPositions) this._struck = new Set();
    if (this.findingsRefusal !== null || (!files.predictions && !files.scoredPositions)) return;
    this._place = null;
    this._framed = null;
    const first =
      this.session &&
      findingsQueue(
        this.session.archive.getManifest(),
        this.session.archive.getImages(),
        files,
        this._struck,
        this.findingsRow?.filter ?? null
      ).images[0];
    if (first) this._goTo({ filename: first.filename, finding: 0, rank: 0 });
  }

  /**
   * Strikes the classifier findings with a label under them changed since the
   * last queue, makes the queue against the labels as they are now, puts the
   * place on the image on screen, and zooms to the current finding when it is
   * another one than the zoom was last set to. Does nothing while a drag is in
   * progress; the update after its end settles what it left.
   */
  private _settleQueue() {
    if (this._gesture?.drag) return;
    const manifest = this.session?.archive.getManifest();
    if (!manifest || (!this.findingsFiles.predictions && !this.findingsFiles.scoredPositions)) {
      this._queue = null;
      this._place = null;
      this._framed = null;
      return;
    }
    const images = this.session!.archive.getImages();
    if (this._queue) this._struck = strike(this._queue, manifest, images, this._struck);
    this._queue = findingsQueue(manifest, images, this.findingsFiles, this._struck, this.findingsRow?.filter ?? null);
    this._place = settle(this._queue, this.session?.image?.filename ?? null, this._place);
    const finding = this._place && findingAt(this._queue, this._place);
    if (!finding || sameFinding(finding, this._framed)) return;
    this._framed = finding;
    const dpt = getDPT(manifest);
    if (dpt !== null) {
      this._zoom = queuedFindingBounds(finding, dpt, manifest.camera.resolution);
    }
  }

  /** Puts the queue at `place`, selecting its image. */
  private _goTo(place: QueuePlace) {
    if (this.session?.image?.filename !== place.filename) {
      this.session?.selectImage(place.filename);
      this._clearHighlight();
      this._frameMismatch = null;
    }
    this._place = place;
    this.requestUpdate();
  }

  private _onFindingsStep(e: CustomEvent<FindingsStepDetail>) {
    if (!this._queue || !this._place) return;
    const next = step(this._queue, this._place, e.detail.delta);
    if (next) this._goTo(next);
  }

  /**
   * The label is right (#441): sets a checked point at the current finding's
   * centre, which takes it out of the queue, and goes to the first finding
   * after it that is still in the queue.
   */
  private async _onFindingsCheck() {
    const queue = this._queue;
    const place = this._place;
    const finding = queue && place && findingAt(queue, place);
    if (!finding || !this.session || this.readOnly) return;
    const filename = this.session.image!.filename;
    const added = this.session.addCheckedPoint(findingCentre(finding));
    this._justChecked = added.then(point => point && { filename, point });
    await added;
    this._settleQueue();
    const next = nextStillQueued(queue!, place!, this._queue!);
    if (next) this._goTo(next);
  }

  /** A reason for the point the last label-is-right set (#462). */
  private async _onFindingsReason(e: CustomEvent<FindingsReasonDetail>) {
    const checked = await this._justChecked;
    if (!checked || !this.session || this.readOnly) return;
    await this.session.setCheckedReason(checked.filename, checked.point, e.detail.reason);
  }

  /** The refusal of the last file, and the bar for the open files. */
  private _renderFindings() {
    const refusal = this.findingsRefusal
      ? html`<div class="findings-refusal">${this.findingsRefusal}</div>`
      : '';
    const queue = this._queue;
    const place = this._place;
    if (!queue) return refusal;
    const { predictions, scoredPositions } = this.findingsFiles;
    const files: FindingsFileSummary[] = [];
    if (predictions) {
      const elsewhere = queue.predictionsElsewhere;
      files.push({ name: 'Predictions', r49Commit: predictions.r49Commit, elsewhere });
    }
    if (scoredPositions) {
      const elsewhere = queue.scoredPositionsElsewhere;
      files.push({ name: 'Scored positions', r49Commit: scoredPositions.r49Commit, elsewhere });
    }
    const finding = place && findingAt(queue, place);
    const { position, total } = queuePosition(queue, place);
    return html`${refusal}<rr-findings-queue
      .finding=${finding}
      .position=${position}
      .total=${total}
      .files=${files}
      .hiddenByChecked=${queue.hiddenByChecked}
      .canPrevious=${place !== null && step(queue, place, -1) !== null}
      .canNext=${place !== null && step(queue, place, 1) !== null}
      .canCheck=${finding !== null && !this.readOnly}
      .rowLabel=${this.findingsRow?.label ?? null}
      @rr-findings-step=${this._onFindingsStep}
      @rr-findings-check=${this._onFindingsCheck}
      @rr-findings-reason=${this._onFindingsReason}
    ></rr-findings-queue>`;
  }

  /**
   * The current finding's box and, for a miss, its label's ink, or its
   * stretch, for the viewer.
   */
  private _findingInks(labels: readonly { readonly id: string }[]) {
    const finding = this._queue && this._place && findingAt(this._queue, this._place);
    const none = { detections: [], detectionInks: [], carInks: [], stretch: null };
    if (!finding) return none;
    const ink = FINDING_COLOR[finding.kind];
    if (finding.model === 'classifier') {
      return { ...none, stretch: { points: finding.positions.map(p => p.point), ink } };
    }
    const detection = finding.match.detection;
    const missed = finding.kind === 'missed' ? finding.match.label?.id : undefined;
    return {
      detections: detection ? [detection] : [],
      detectionInks: [ink],
      carInks: labels.map(label => (label.id === missed ? ink : null)),
      stretch: null,
    };
  }

  updated() {
    void this._syncImageUrls();
  }

  connectedCallback() {
    super.connectedCallback();
    // On the window, like `rr-app`'s undo shortcut: the viewer takes no focus,
    // so a keystroke aimed at the labeling surface arrives on the body.
    window.addEventListener('keydown', this._onKeyDown);
    if (this.hasUpdated) this._listen();
  }

  disconnectedCallback() {
    super.disconnectedCallback();
    window.removeEventListener('keydown', this._onKeyDown);
    this._unsubscribe?.();
    this._unsubscribe = null;
    this._unsubscribeNotices?.();
    this._unsubscribeNotices = null;
    // An open drag would hold undo shut until the archive is replaced.
    if (this._gesture) void this._endGesture(this._gesture);
    // A timer outliving the element would write state into a detached one.
    this._clearHighlight();
  }

  /** Listens to the current session, and to no other. */
  private _listen() {
    this._unsubscribe?.();
    this._unsubscribe = this.session?.subscribe(this._onSessionChange) ?? null;
    this._unsubscribeNotices?.();
    this._unsubscribeNotices = this.session?.subscribeNotices(message => this._notify(message, NOTICE_MS)) ?? null;
  }

  /** Any change re-renders. After an undo or redo, the changed objects are shown. */
  private readonly _onSessionChange = (reveal: Reveal | null) => {
    if (reveal) this._showHighlight(reveal.highlights);
    this.requestUpdate();
  };

  /** The archive's images, or none without a session. */
  private _images(): readonly Image[] {
    return this.session?.archive.getImages() ?? [];
  }

  /**
   * Makes a blob URL and a thumbnail URL for each image that has none, and
   * revokes those of images that are gone. Filenames are never reused, so a URL
   * stays valid for as long as its image is in the list. Every full-size URL is
   * made before any thumbnail, so the image on screen does not wait for the
   * strip. An image that does not decode uses its full-size URL in the strip.
   *
   * **The image on screen is read first, and the screen is painted after each
   * one** (#333). An archive on an occupancy service reads its images over the
   * network, one request each, so reading them in manifest order and painting
   * once at the end would leave the photograph the person is looking at waiting
   * behind every image before it. The next image to read is chosen afresh on
   * each turn, so selecting one that has not been read yet reads it next rather
   * than at the end of the queue; the rest follow one at a time, because the
   * thumbnail strip is made of them.
   *
   * **A read that fails costs that image and nothing else.** The pass goes on
   * to the next one and ends with a single toast naming what it could not read
   * — one for the pass, not one per image. A name that failed is not asked for
   * again: `updated()` runs this after every render, and a retry per render
   * would be an unbounded loop of failing requests behind an unbroken wall of
   * toasts.
   *
   * One pass at a time, for the same reason: a `requestUpdate` inside it
   * re-enters here through `updated()`.
   */
  private async _syncImageUrls() {
    const session = this.session;
    if (!session) return;
    const filenames = new Set(this._images().map(image => image.filename));
    let changed = false;
    for (const [filename, urls] of this._imageUrls) {
      if (filenames.has(filename)) continue;
      revokeImageUrls(urls);
      this._imageUrls.delete(filename);
      changed = true;
    }
    // A name that leaves the archive takes its failure with it, so an image
    // stored under that name later gets a read of its own.
    for (const filename of this._unreadable) {
      if (!filenames.has(filename)) this._unreadable.delete(filename);
    }
    if (changed) this.requestUpdate();
    if (this._reading === session) return;

    this._reading = session;
    const made = new Map<ImageUrls, Blob>();
    const unread: string[] = [];
    try {
      for (;;) {
        const filename = this._nextToRead();
        if (filename === null) break;
        let data: Uint8Array | null;
        try {
          data = await session.archive.getImage(filename);
        } catch (err) {
          console.error(`Failed to read ${filename}`, err);
          // Checked here too, and before anything is recorded: a read that
          // rejects after the archive was replaced must not put the old
          // archive's name into the new session's `_unreadable` — which would
          // leave an image of the new one permanently unread — nor toast names
          // from an archive nobody is looking at any more.
          if (this.session !== session) return;
          this._unreadable.add(filename);
          unread.push(filename);
          continue;
        }
        if (this.session !== session) return;
        if (this._imageUrls.has(filename)) continue;
        if (!data) {
          // No bytes under that name: a hole in the archive, which
          // `imageMismatches()` is the question for, and not a failed read.
          this._unreadable.add(filename);
          continue;
        }
        const blob = new Blob([data as BlobPart], { type: 'image/jpeg' });
        const urls: ImageUrls = { full: URL.createObjectURL(blob), thumbnail: null };
        this._imageUrls.set(filename, urls);
        made.set(urls, blob);
        // After each one, so the photograph on screen appears as soon as it is
        // here rather than when the last of them is.
        this.requestUpdate();
      }
    } finally {
      // Only if this pass is still the one running: the archive may have been
      // replaced while it was waiting, and the next session's pass owns the
      // claim by then.
      if (this._reading === session) this._reading = null;
    }
    if (unread.length > 0) this._notify(unreadNotice(unread));

    for (const [urls, blob] of made) {
      const thumbnail = await makeThumbnail(blob).catch(() => blob);
      // Revoked while the thumbnail was made: the image went, or the session did.
      if (urls.full === '') continue;
      urls.thumbnail = URL.createObjectURL(thumbnail);
      this.requestUpdate();
    }
  }

  /**
   * The next image to read: the one on screen where it has no URL yet, else
   * the first in manifest order that has none. `null` when there is nothing
   * left to read.
   *
   * Asked again before every read, which is what lets a selection made while
   * the pass is running jump the queue.
   */
  private _nextToRead(): string | null {
    const wanted = (filename: string) =>
      !this._imageUrls.has(filename) && !this._unreadable.has(filename);
    const shown = this.session?.image?.filename;
    if (shown !== undefined && wanted(shown)) return shown;
    return this._images().find(image => wanted(image.filename))?.filename ?? null;
  }

  /**
   * Lights what an entry changed, for as long as {@link HIGHLIGHT_DURATION_MS}.
   *
   * The candidates are **kept as the history gave them** — ids and pixels — and
   * resolved afresh on every render, so nothing here can go stale while the
   * glow is up. What this does decide is whether there is anything to light at
   * all: an entry whose object the apply removed (an undone *add*) resolves to
   * nothing, and lights nothing rather than throwing.
   *
   * Nothing to light clears the glow rather than leaving the previous one up. A
   * completeness toggle changes something the user can see in the checkbox, and
   * a stale glow beside it would name the wrong edit.
   */
  private _showHighlight(highlights: readonly HistoryHighlight[]) {
    const { cars, sensors, calibration, trackClicks } = this._resolveHighlight(highlights);
    this._revealZoom(highlights);

    this._clearHighlight();
    if (cars.length + sensors.length + calibration.length + trackClicks.length === 0) return;

    this._highlight = highlights;
    this._highlightTimer = setTimeout(() => this._clearHighlight(), HIGHLIGHT_DURATION_MS);
  }

  /**
   * The history's candidates as the objects on screen now, dropping what is not
   * there.
   *
   * The one place a highlight is resolved **for drawing**, run both when a
   * reveal lands and on every render after it — {@link _highlightPoints} asks
   * the same question for the zoom, and only at the moment a reveal lands,
   * because a viewport does not follow the glow around. Both drop what the
   * apply removed, and by the same rule.
   *
   * Cars and sensors stay ids all the way to the viewer,
   * so nothing about them can go stale. A calibration point has no id and the
   * viewer can only address one by index, so the pixel becomes an index **here**
   * rather than being stored as one: an edit arriving during the 1400 ms the
   * glow is up — including another undo — renumbers the list, and an index
   * resolved earlier would then light a different crosshair.
   */
  private _resolveHighlight(highlights: readonly HistoryHighlight[]): ViewerHighlight {
    const cars: string[] = [];
    const sensors: string[] = [];
    const calibration: number[] = [];
    const trackClicks: Point[] = [];
    const points = this.session?.archive.getManifest().layout.calibration.points ?? [];

    for (const highlight of highlights) {
      switch (highlight.kind) {
        case 'car':
          if (this.session?.car(highlight.id)) cars.push(highlight.id);
          break;
        case 'sensor':
          if (this.session?.sensor(highlight.id)) sensors.push(highlight.id);
          break;
        case 'calibration': {
          const index = points.findIndex(point => samePoint(point.px, highlight.px));
          if (index >= 0) calibration.push(index);
          break;
        }
        case 'track-click':
          if (this._trackClickIsAt(highlight.px)) trackClicks.push(highlight.px);
          break;
      }
    }

    return { cars, sensors, calibration, trackClicks };
  }

  /**
   * Brings what an undo changed into the zoomed view, or gives the zoom up.
   *
   * The navigation invariant needs this once the view can be a corner of a
   * frame (`SPEC.md` § Undo and redo: undo may move the user, it may never
   * change something they cannot see). Selecting the entry's image answers the
   * case where the change is on another frame; it does not answer being zoomed
   * into one corner and undoing an edit in another corner of the **same**
   * image, which is the case zoom introduces.
   *
   * The bounds are the changed objects' **authored points** — a car's two ends,
   * a sensor, a crosshair's pixel — and not the rectangle a car is drawn
   * inside. The rectangle is derived from DPT and is the wider claim; what the
   * reveal has to show is the geometry the entry actually moved.
   *
   * The decision itself is `geometry.ts` § `revealZoom`: unchanged when it is
   * already on screen, panned at the same zoom where it fits, and fit where it
   * does not.
   */
  private _revealZoom(highlights: readonly HistoryHighlight[]) {
    if (this._zoom === null) return;
    const frame = this._frame();
    if (!frame) return;
    this._zoom = revealZoom(this._zoom, boundsOfPoints(this._highlightPoints(highlights)), frame);
  }

  /**
   * Where the objects a reveal points at are, as points on the current image.
   *
   * Resolved the same way the glow is — by id for a car or a sensor, by pixel
   * for a calibration point — and dropping what the apply removed, so an undone
   * *add* moves the view no more than it lights anything.
   */
  private _highlightPoints(highlights: readonly HistoryHighlight[]): Point[] {
    const points: Point[] = [];
    const calibrationPoints = this.session?.archive.getManifest().layout.calibration.points ?? [];

    for (const highlight of highlights) {
      switch (highlight.kind) {
        case 'car': {
          const car = this.session?.car(highlight.id);
          if (car) points.push(car.p0, car.p1);
          break;
        }
        case 'sensor': {
          const sensor = this.session?.sensor(highlight.id);
          if (sensor) points.push({ x: sensor.x, y: sensor.y });
          break;
        }
        case 'calibration': {
          if (calibrationPoints.some(point => samePoint(point.px, highlight.px))) {
            points.push(highlight.px);
          }
          break;
        }
        case 'track-click':
          if (this._trackClickIsAt(highlight.px)) points.push(highlight.px);
          break;
      }
    }
    return points;
  }

  /** Whether some track has a click at `px`. */
  private _trackClickIsAt(px: Point): boolean {
    return this.session?.tracks.some(track => track.clicks?.some(click => samePoint(click, px))) ?? false;
  }

  /**
   * Takes the glow off, wherever it is being taken off from — the timer, the
   * next reveal, an image change, teardown.
   *
   * One method, because a leaked timer would clear a later reveal's highlight
   * early.
   */
  private _clearHighlight() {
    if (this._highlightTimer !== null) clearTimeout(this._highlightTimer);
    this._highlightTimer = null;
    this._highlight = null;
  }

  /** Asks `rr-app` to show a transient message — see {@link NotifyDetail}. */
  private _notify(message: string, duration?: number) {
    this.dispatchEvent(
      new CustomEvent<NotifyDetail>('rr-notify', {
        detail: duration === undefined ? { message } : { message, duration },
        bubbles: true,
        composed: true,
      })
    );
  }

  /** A thumbnail was chosen. The glow and the frame warning belong to the image being left. */
  private _onImageSelect(e: CustomEvent) {
    const image = this._images()[e.detail.index];
    if (!image) return;
    this.session?.selectImage(image.filename);
    this._clearHighlight();
    this._frameMismatch = null;
  }

  /**
   * The viewer learned what the media actually is. Keep it only when it
   * disagrees in shape with what the archive declares.
   */
  private _onMediaFrame(e: CustomEvent<ViewerMediaFrameDetail>) {
    this._frameMismatch = e.detail.aspectMismatch ? e.detail : null;
  }

  /**
   * The viewer measured its box. Kept for the zoom cap, and for nothing else.
   *
   * Not reactive: no render reads it, and a resize already re-renders through
   * the viewer's own state. It is read at the one moment a rect is authored.
   */
  private _onViewport(e: CustomEvent<ViewerViewportDetail>) {
    this._viewport = { width: e.detail.width, height: e.detail.height };
  }

  /**
   * The unzoomed view, wherever it is asked for — the fit control, Escape, a
   * new archive, a drag that selected the whole frame.
   *
   * The band goes with it: a band belongs to a gesture, and none is in flight
   * by the time anything here runs.
   */
  private _fitZoom() {
    this._zoom = null;
    this._zoomPreview = null;
  }

  /**
   * Under the ruler, Backspace removes its last mark and Escape clears its
   * marks (#415), unless the key is typed into a field or a dialog.
   * Escape ends a live chain (#284), and drops the block tool's first end.
   * Otherwise it fits — a desktop accelerator
   * for the overlay control, never a substitute for it: the labeling device is
   * a phone, which has no Escape at all.
   *
   * Nothing here asks whether a menu is open, and asking would not work:
   * `rr-context-menu` listens on the document in the **capture** phase, so it
   * has already closed by the time a listener out here runs. It therefore
   * **swallows** the Escape that dismissed it, and one that arrives here is one
   * no menu consumed.
   */
  private readonly _onKeyDown = (event: KeyboardEvent) => {
    const session = this.session;
    if (session?.tool === 'ruler' && !isTypingTarget(event) && !isInsideOpenDialog(event)) {
      if (event.key === 'Backspace') {
        session.removeLastMark();
        return;
      }
      if (event.key === 'Escape' && session.markCount > 0) {
        session.clearMarks();
        return;
      }
    }
    if (event.key !== 'Escape') return;
    if (this.session?.chain || this.session?.blockStart) {
      // An Escape that closes a dialog is the dialog's.
      if (!isInsideOpenDialog(event)) this.session.endChain();
    } else if (this._zoom !== null) this._fitZoom();
  };

  /**
   * Images are added, from the picker or from the service's camera. The
   * camera is `rr-app`'s to read (#381), so this asks it with
   * `rr-frame-capture`. Picked files are prepared and judged by `imageAdd.ts`,
   * as the camera button's frames are, and a refusal is toasted naming the files.
   *
   * The picker takes **several files in one pick** (#262) — the photographs of
   * one session are chosen once, not once per photograph — and the whole pick
   * is one history entry and at most one toast.
   */
  private async _onImageAdd(e: CustomEvent) {
    const session = this.session;
    if (!session) return;
    const { source } = e.detail;

    if (source === 'camera') {
      this.dispatchEvent(new CustomEvent('rr-frame-capture', { bubbles: true, composed: true }));
    } else if (source === 'file') {
      const input = document.createElement('input');
      input.type = 'file';
      input.accept = 'image/jpeg,image/png';
      input.multiple = true;
      input.onchange = async (event: Event) => {
        const files = Array.from((event.target as HTMLInputElement).files ?? []);
        if (files.length === 0) return;
        const refusal = await addPickedFiles(session, files);
        if (refusal) this._notify(refusal);
      };
      input.click();
    }
  }

  private async _onImageDelete(e: CustomEvent) {
    const image = this._images()[e.detail.index];
    if (image) await this.session?.deleteImage(image.filename);
  }

  /**
   * A press. Only the primary button authors. A press on the same `pointerId`
   * as a live gesture means that gesture's end never arrived, so it is closed;
   * a different `pointerId` is a second finger, and is ignored.
   */
  private _onViewerPointerDown(e: CustomEvent<ViewerPointerDetail>) {
    const event = e.detail.originalEvent;
    if (!isPrimaryButton(event)) return;

    if (this._gesture) {
      if (this._gesture.pointerId !== event.pointerId) return;
      void this._endGesture(this._gesture);
    }
    if (!this.session) return;

    this._gesture = {
      pointerId: event.pointerId,
      origin: e.detail.point,
      originClient: { x: event.clientX, y: event.clientY },
      scale: e.detail.imagePxPerScreenPx,
      shiftKey: event.shiftKey,
      zoomAt: this._zoom,
      view: null,
      drag: null,
      dragging: false,
    };
  }

  /** The authored frame — `camera.resolution` — or undefined with no session. */
  private _frame(): FrameSize | undefined {
    return this.session?.archive.getManifest().camera.resolution;
  }

  /**
   * Motion. It moves the rubber band while a chain is live, and
   * becomes a drag once it leaves the click slop.
   */
  private _onViewerPointerMove(e: CustomEvent<ViewerPointerDetail>) {
    if (this.session?.chain?.tool === 'car') {
      this._cursor = { x: Math.round(e.detail.point.x), y: Math.round(e.detail.point.y) };
    }
    if (this.session?.tool === 'track') {
      this._trackPointer = { at: e.detail.point, scale: e.detail.imagePxPerScreenPx };
    }

    const gesture = this._current(e);
    if (!gesture) return;

    if (!gesture.dragging) {
      if (isClick(gesture.origin, e.detail.point, this._slop(gesture))) return;
      gesture.dragging = true;
      this._beginDrag(gesture);
    }
    this._applyDrag(gesture, e.detail);
  }

  /** The pointer left the image: nothing follows it. */
  private _onViewerPointerLeave() {
    this._trackPointer = null;
  }

  /**
   * Decides what a drag is, from where it was pressed: Shift always draws a
   * zoom rect; otherwise an object under the press moves, and empty image
   * draws a zoom rect while fit and pans while zoomed.
   */
  private _beginDrag(gesture: LiveGesture) {
    if (!gesture.shiftKey && !this.readOnly) {
      gesture.drag = this.session?.beginDrag(gesture.origin, gesture.scale) ?? null;
      if (gesture.drag) return;
    }
    gesture.view = gesture.shiftKey || gesture.zoomAt === null ? 'zoom-rect' : 'pan';
  }

  /** One motion of a drag, dispatched on what it was decided to be. */
  private _applyDrag(gesture: LiveGesture, detail: ViewerPointerDetail) {
    switch (gesture.view) {
      case 'zoom-rect':
        // The band follows the pointer exactly; the cap and the clamp apply when it lands.
        this._zoomPreview = rectBetween(gesture.origin, detail.point);
        return;
      case 'pan':
        this._panTo(gesture, detail);
        return;
      case null:
        gesture.drag?.move(detail.point);
        return;
    }
  }

  /**
   * Where a pan has taken the view: the pointer's travel on the **glass**,
   * converted to frame pixels and applied to the rect the press started on.
   *
   * Screen coordinates rather than the image ones every other gesture uses, and
   * this is the one place that is right: a pan moves the transform those
   * coordinates are reported through, so measuring the travel in them would
   * measure the pan's own effect.
   */
  private _panTo(gesture: LiveGesture, detail: ViewerPointerDetail) {
    const from = gesture.zoomAt;
    const frame = this._frame();
    if (!from || !frame) return;

    const delta = {
      x: (detail.originalEvent.clientX - gesture.originClient.x) * detail.imagePxPerScreenPx,
      y: (detail.originalEvent.clientY - gesture.originClient.y) * detail.imagePxPerScreenPx,
    };
    this._zoom = panZoomRect(from, delta, frame);
  }

  /**
   * Where a zoom-rect gesture landed: the region drawn, capped and clamped.
   *
   * A rect that turned out to cover the whole frame is `null` rather than a
   * rect — fit is the absence of a zoom (`geometry.ts` § `zoomRectFromDrag`).
   */
  private _applyZoomRect(gesture: LiveGesture, detail: ViewerPointerDetail) {
    const frame = this._frame();
    if (!frame) return;
    this._zoom = zoomRectFromDrag(gesture.origin, detail.point, frame, this._viewport);
  }

  /** The wheel zooms about the pointer: toward the screen in, away out to fit. */
  private _onViewerWheel(e: CustomEvent<ViewerWheelDetail>) {
    const { point, originalEvent } = e.detail;
    originalEvent.preventDefault();
    const frame = this._frame();
    if (!frame) return;
    const factor = wheelZoomFactor(originalEvent.deltaY, originalEvent.deltaMode);
    this._zoom = wheelZoomRect(this._zoom, point, factor, frame, this._viewport);
  }

  /**
   * The end of a press: the end of a drag, or a click. A gesture that dragged
   * never falls through to the click path, even if it ended back inside the
   * slop.
   */
  private async _onViewerPointerUp(e: CustomEvent<ViewerPointerDetail>) {
    // One `pointerId` covers every mouse button, so a secondary release can
    // carry the id of a left drag still in progress.
    if (!isPrimaryButton(e.detail.originalEvent)) return;

    const gesture = this._current(e);
    if (!gesture) return;

    if (gesture.dragging) {
      if (gesture.view === 'zoom-rect') this._applyZoomRect(gesture, e.detail);
      else this._applyDrag(gesture, e.detail);
    }
    this._zoomPreview = null;
    await this._endGesture(gesture);
    if (gesture.dragging || !this.session || this.readOnly) return;
    if (!isClick(gesture.origin, e.detail.point, this._slop(gesture))) return;

    const result = await this.session.click(gesture.origin, gesture.scale, e.detail.originalEvent.altKey);
    const live = this.session.chain;
    this._cursor = live && { ...live.end };
    await this._answer(result);
  }

  /** Does what a click asked for: a dialog, or a notice. */
  private async _answer(result: ClickResult) {
    switch (result.kind) {
      case 'none':
        return;
      case 'notice':
        this._notify(result.message);
        return;
      case 'place-reference-point':
        this._pendingCalibration = result;
        await this._calibrationDialog.show();
        return;
      case 'edit-reference-point':
        this._pendingCalibration = result;
        await this._calibrationDialog.show(result.world, { mode: 'edit' });
        return;
      case 'edit-sensor':
        await this._openSensorDialog(result.id);
        return;
      case 'name-block':
        await this._openBlockDialog({ ends: result.ends }, result.name, result.ends.map(end => end.sensor));
        return;
    }
  }

  /**
   * Opens the block dialog on `pending`, offering `name`. Every sensor id but
   * the block's own ends, `own`, goes with it: the dialog refuses a name whose
   * sensor ids another sensor holds.
   */
  private async _openBlockDialog(
    pending: PendingBlock,
    name: string | null,
    own: readonly (string | null)[]
  ) {
    const sensors = this.session?.archive.getSensors() ?? [];
    this._pendingBlock = pending;
    await this._blockDialog.show(name, { taken: sensors.map(sensor => sensor.id).filter(id => !own.includes(id)) });
  }

  /**
   * Opens the dialog on a sensor, if it is still there.
   *
   * The layout's sensor ids go with it: the dialog refuses an id another sensor
   * holds as the person types, and uniqueness is a property of the layout,
   * which the dialog does not otherwise see. This sensor's own id is among them
   * and is never refused (`sensorId.ts`).
   */
  private async _openSensorDialog(id: string) {
    const session = this.session;
    const sensor = session?.sensor(id);
    if (!session || !sensor) return;
    this._pendingSensor = { id };
    await this._sensorDialog.show(
      { id: sensor.id, name: sensor.name ?? null },
      { taken: session.archive.getSensors().map(other => other.id) }
    );
  }

  /**
   * The browser took the gesture away: what moved goes back, a pan returns to
   * the rect it started on, and nothing is written.
   */
  private async _onViewerPointerCancel(e: CustomEvent<ViewerPointerDetail>) {
    const gesture = this._current(e);
    if (!gesture) return;

    await gesture.drag?.cancel();
    if (gesture.view === 'pan') this._zoom = gesture.zoomAt;
    this._zoomPreview = null;
    await this._endGesture(gesture);
  }

  /**
   * Right-click. The browser's own menu is suppressed for every right-click
   * in the viewer. A live chain ends; otherwise a menu opens on whatever the
   * session finds under the pointer, a checked point first while a findings
   * file is open. Ignored while a press is in flight.
   */
  private async _onViewerContextMenu(e: CustomEvent<ViewerContextMenuDetail>) {
    e.detail.originalEvent.preventDefault();
    if (this._gesture || !this.session || this.readOnly) return;

    const subject = this.session.rightClick(
      e.detail.point,
      e.detail.imagePxPerScreenPx,
      this._queue !== null
    );
    this._menuSubject = null;
    this._contextMenu.hide();
    if (!subject) return;

    this._menuSubject = subject;
    // The menu is placed on the glass, in the frame the right-click was reported in.
    await this._contextMenu.show(
      { x: e.detail.originalEvent.clientX, y: e.detail.originalEvent.clientY },
      itemsFor(subject, subject.kind === 'sensor' ? this.session.blockOf(subject.id) : null)
    );
  }

  /**
   * Double-click, after its two clicks have run: on the click a live track
   * chain goes on from, the gap to the next click is to be straight.
   */
  private _onViewerDoubleClick(e: CustomEvent<ViewerDoubleClickDetail>) {
    if (this.readOnly) return;
    this.session?.doubleClick(e.detail.point, e.detail.imagePxPerScreenPx);
  }

  /** A row was chosen. The menu has closed itself by the time this runs. */
  private async _onContextMenuSelect(e: CustomEvent<ContextMenuSelectDetail>) {
    const subject = this._menuSubject;
    this._menuSubject = null;
    if (!subject || !this.session) return;

    // Only a car offers reclassify, so a row against any other subject is dropped.
    const cls = classOfReclassifyRow(e.detail.id);
    if (cls !== null) {
      if (subject.kind === 'car') await this.session.reclassifyCar(subject.id, cls);
      return;
    }

    switch (e.detail.id) {
      case 'delete':
        await this.session.delete(subject);
        return;
      case 'delete-line':
        if (subject.kind === 'track-click') await this.session.deleteLine(subject);
        return;
      case 'make-straight':
      case 'make-free':
        if (subject.kind === 'track') await this.session.markGap(subject, e.detail.id === 'make-straight');
        return;
      case 'edit':
        if (subject.kind === 'sensor') await this._openSensorDialog(subject.id);
        return;
      case 'rename-block': {
        const block = subject.kind === 'sensor' ? this.session.blockOf(subject.id) : null;
        if (block !== null) await this._openBlockDialog({ rename: block }, block, blockSensorIds(block));
        return;
      }
      case 'remove-block': {
        const block = subject.kind === 'sensor' ? this.session.blockOf(subject.id) : null;
        if (block !== null) await this.session.removeBlock(block);
        return;
      }
      case 'no-reason':
        if (subject.kind === 'checked') await this._setReason(subject.px, null);
        return;
    }
    if (e.detail.id.startsWith(REASON_ROW_PREFIX) && subject.kind === 'checked') {
      await this._setReason(subject.px, e.detail.id.slice(REASON_ROW_PREFIX.length));
    }
  }

  /** Sets or removes the reason of the checked point at `px` on the image on screen. */
  private async _setReason(px: Point, reason: string | null) {
    const filename = this.session?.image?.filename;
    if (filename) await this.session!.setCheckedReason(filename, px, reason);
  }

  /** Closes a gesture, ending its drag: one entry for what moved, or none. */
  private async _endGesture(gesture: LiveGesture) {
    if (this._gesture === gesture) this._gesture = null;
    await gesture.drag?.end();
  }

  /** The live gesture, if this event belongs to it. */
  private _current(e: CustomEvent<ViewerPointerDetail>): LiveGesture | null {
    const gesture = this._gesture;
    if (!gesture || gesture.pointerId !== e.detail.originalEvent.pointerId) return null;
    return gesture;
  }

  /** The click slop at the scale the gesture was pressed at. */
  private _slop(gesture: LiveGesture) {
    return { screenPx: CLICK_SLOP_SCREEN_PX, imagePxPerScreenPx: gesture.scale };
  }

  /** The checkbox: the only control that writes `labeled_complete`. */
  private async _onCompleteToggle(e: Event) {
    await this.session?.setComplete((e.target as SlCheckbox).checked);
  }

  /** The world position came back: write the reference point. */
  private async _onCalibrationCommit(e: CustomEvent<CalibrationCommitDetail>) {
    const pending = this._pendingCalibration;
    this._pendingCalibration = null;
    if (!pending || !this.session) return;

    if (pending.kind === 'place-reference-point') {
      await this.session.placeReferencePoint(pending.px, e.detail.world);
    } else {
      await this.session.editReferencePoint(pending.index, pending.px, e.detail.world);
    }
  }

  /** The fields came back: write both as one entry, the name removed for `null`. */
  private async _onSensorCommit(e: CustomEvent<SensorCommitDetail>) {
    const pending = this._pendingSensor;
    this._pendingSensor = null;
    if (!pending) return;
    await this.session?.editSensor(pending.id, e.detail);
  }

  /** The name came back: make the block, or rename it. */
  private async _onBlockCommit(e: CustomEvent<BlockCommitDetail>) {
    const pending = this._pendingBlock;
    this._pendingBlock = null;
    if (!pending) return;
    if ('ends' in pending) await this.session?.makeBlock(pending.ends, e.detail.name);
    else await this.session?.renameBlock(pending.rename, e.detail.name);
  }

  /**
   * The frame-mismatch warning, or nothing when there is none.
   *
   * It names both sizes rather than saying "mismatch", because the two numbers
   * are what tells the user which half is wrong: a re-cropped photo and a
   * mis-typed `camera.resolution` read identically otherwise. It states the
   * consequence too — the labels on this image are drawn through a stretch, so
   * they are approximate and a car's rectangle is not square to the track.
   */
  private _renderFrameMismatch() {
    const m = this._frameMismatch;
    if (!m) return '';
    return html`<div class="frame-warning">
      Image is ${m.media.width}×${m.media.height}, archive declares
      ${m.frame.width}×${m.frame.height}
      <span class="detail">
        different shapes, so labels are drawn stretched onto this image and are
        approximate. Re-capture it at the declared resolution, or correct the archive's.
      </span>
    </div>`;
  }

  /**
   * The completeness control, for the image on screen.
   *
   * It sits **directly above the thumbnail bar**, which is where the same flag
   * is read for every other image: the control and the readout it changes are
   * adjacent, so what the checkbox does to the strip is visible in one glance
   * rather than inferred.
   *
   * The label states what is being asserted rather than naming the field.
   * `labeled_complete` is a claim about *absence* — no car in this image is
   * unlabeled — and a checkbox reading "complete" invites the reading "I am
   * done with this image", which is a different and much weaker claim. The
   * consequence is stated with it, because it is the one thing that makes the
   * assertion worth making carefully: only complete images are exported.
   */
  private _renderCompleteness(image: Image) {
    return html`<div class="complete-bar">
      <sl-checkbox
        ?checked=${image.labeled_complete}
        ?disabled=${this.readOnly}
        @sl-change=${this._onCompleteToggle}
      >
        Labeled complete
      </sl-checkbox>
      <span class="detail">
        No car in this image is unlabeled. Only complete images will be exported for training.
      </span>
    </div>`;
  }

  /**
   * The rubber band, or null when no car chain is live: to where the pointer
   * lands on the track, or red to the pointer when no track is near. Before
   * the pointer has moved it is the anchor twice over, which draws the
   * anchor's handle.
   */
  private _pendingCar(): PendingCar | null {
    const session = this.session;
    const chain = session?.chain;
    if (!session || chain?.tool !== 'car') return null;
    const cursor = this._cursor;
    if (!cursor) return { anchor: chain.end, to: chain.end };
    const to = session.previewCar(cursor);
    return to ? { anchor: chain.end, to } : { anchor: chain.end, to: cursor, refused: true };
  }

  /**
   * The line drawn blue, or null: the one a track chain traces, or the one a
   * drag of one of its clicks, or an insert into it, is changing (#324).
   */
  private _pendingTrack(): Track | null {
    const chain = this.session?.chain;
    if (chain?.tool === 'track') return chain.trace;
    const held = this.session?.heldLine ?? null;
    return held === null ? null : this.session!.tracks[held];
  }

  /** The stored tracks, less the one drawn blue. */
  private _tracks() {
    const chain = this.session?.chain;
    const line = chain?.tool === 'track' ? chain.line : this.session!.heldLine;
    return this.session!.tracks.filter((_, i) => i !== line);
  }

  /**
   * What the track tool draws over the tracks, or null under another tool
   * or while DPT does not resolve (#324): the ring while a line is traced,
   * and what follows the pointer, which nothing does while a press is in
   * flight.
   */
  private _trackCues(manifest: ManifestData): TrackCues | null {
    const session = this.session!;
    if (session.tool !== 'track' || getDPT(manifest) === null) return null;
    const pointer = this._gesture ? null : this._trackPointer;
    return {
      tracing: session.chain?.tool === 'track',
      preview: pointer && session.previewTrack(pointer.at, pointer.scale),
      hover: pointer && session.hoverTrack(pointer.at, pointer.scale),
    };
  }

  /**
   * What to do next with the track tool, while it is the tool and DPT
   * resolves (`trackHint`). While the preview follows the pointer, why a
   * click there would be refused.
   */
  private _renderTrackHint(cues: TrackCues | null) {
    if (!cues) return '';
    const refusal = cues.preview ? cues.preview.refusal : this.session!.refusal;
    const trace = cues.tracing ? this._pendingTrack() : null;
    return html`<div class="track-hint">${trackHint(trace, refusal)}</div>`;
  }

  /** The zone being drawn, or null when no zone chain is live. */
  private _pendingZone(): readonly Point[] | null {
    const chain = this.session?.chain;
    return chain?.tool === 'zone' ? chain.points : null;
  }

  /** The stored exclusion zones, less the one being drawn. */
  private _zones() {
    const chain = this.session?.chain;
    const zone = chain?.tool === 'zone' ? chain.zone : null;
    return this.session!.zones.filter((_, i) => i !== zone);
  }

  /** What to do next with the zone tool, while it is the tool (`zoneHint`). */
  private _renderZoneHint() {
    const session = this.session!;
    if (session.tool !== 'zone') return '';
    return html`<div class="zone-hint">${zoneHint(session.chain?.tool === 'zone')}</div>`;
  }

  /** Each block as the viewer draws it: along its track with its label, and marked where it has no length. */
  private _blocks(): BlockDrawing[] {
    return this.session!.blocks.map(block => ({ points: block.points, label: blockLabel(block), marked: block.reason !== null }));
  }

  /** The ruler's marks, its legs and the label of its total, or null under another tool. */
  private _ruler(ruler: RulerView | null): RulerDrawing | null {
    if (!ruler) return null;
    const { marks, legs, totalMm, heightMm } = ruler;
    return { marks, legs, label: totalMm === null ? null : `${totalMm} mm at ${heightMm} mm` };
  }

  /** The height the ruler measures at, and why it is refused, while the ruler is the tool. */
  private _renderRulerBar(ruler: RulerView | null) {
    if (!ruler) return '';
    const { heightRefusal } = ruler;
    return html`<div class="ruler-bar">
      <span>Measure at height</span>
      <sl-input
        size="small"
        type="text"
        inputmode="decimal"
        aria-label="Height in mm"
        .value=${this._rulerHeightText}
        @sl-input=${this._onRulerHeight}
      ></sl-input>
      <span>mm</span>
      ${heightRefusal ? html`<span class="refusal">${heightRefusal}</span>` : ''}
    </div>`;
  }

  /** A height typed into the ruler's field. Text that is not a number changes nothing. */
  private _onRulerHeight(e: Event) {
    this._rulerHeightText = (e.target as SlInput).value;
    const mm = Number.parseFloat(this._rulerHeightText);
    if (Number.isFinite(mm)) this.session?.setRulerHeight(mm);
  }

  /** Zoom to fit, present only while zoomed. */
  private _renderFitControl() {
    if (this._zoom === null) return '';
    // The tooltip names the accelerator; the button is the affordance. A phone
    // has no Escape, and the labeling is done on a phone.
    return html`<sl-tooltip content="Zoom to fit (Esc)" placement="left">
      <sl-icon-button
        class="fit-control"
        name="arrows-angle-contract"
        label="Zoom to fit"
        @click=${this._fitZoom}
      ></sl-icon-button>
    </sl-tooltip>`;
  }

  render() {
    const manifest = this.session?.archive.getManifest();
    const currentImage = this.session?.image;
    const src = currentImage ? this._imageUrls.get(currentImage.filename)?.full : null;
    const trackCues = this.session && manifest ? this._trackCues(manifest) : null;
    const ruler = this.session?.tool === 'ruler' ? this.session.ruler : null;
    const inks = this._findingInks(currentImage?.labels ?? []);
    const view = this.session?.view;
    const images = this._images();

    return html`
      <div class="main-content">
        ${!this.session || !manifest
          ? html`<div class="placeholder">
              ${this.emptyMessage ?? 'No archive loaded.'}
            </div>`
          : html`
            ${this.readOnly
              ? html`<div class="read-only">${READ_ONLY_MESSAGE}</div>`
              : ''}

            ${view === 'setup' && this.session.newArchive
              ? html`<div class="new-archive">${NEW_ARCHIVE_MESSAGE}</div>`
              : ''}

            ${this._renderFrameMismatch()}

            ${this._renderTrackHint(trackCues)}

            ${this._renderZoneHint()}

            ${this._renderRulerBar(ruler)}

            <div class="viewer-wrap">
              <rr-viewer
                .src=${src}
                .resolution=${manifest.camera.resolution}
                .calibrationPoints=${manifest.layout.calibration.points}
                .sensors=${this.session.archive.getSensors()}
                .sensorNames=${this.session.tool === 'sensor'}
                .cars=${view === 'setup' ? [] : currentImage?.labels ?? []}
                .carInks=${inks.carInks}
                .detections=${inks.detections}
                .detectionInks=${inks.detectionInks}
                .stretch=${inks.stretch}
                .checkedPoints=${this._queue ? currentImage?.checked ?? [] : []}
                .pendingCar=${this._pendingCar()}
                .tracks=${this._tracks()}
                .pendingTrack=${this._pendingTrack()}
                .trackDetail=${this.session.tool === 'track'}
                .trackCues=${trackCues}
                .ruler=${this._ruler(ruler)}
                .zones=${this._zones()}
                .pendingZone=${this._pendingZone()}
                .zonePoints=${this.session.tool === 'zone'}
                .blocks=${view === 'setup' ? this._blocks() : []}
                .pendingBlock=${this.session.blockStart}
                .highlight=${this._highlight && this._resolveHighlight(this._highlight)}
                .zoom=${this._zoom}
                .zoomPreview=${this._zoomPreview}
                .dpt=${getDPT(manifest)}
                @rr-pointer-down=${this._onViewerPointerDown}
                @rr-pointer-move=${this._onViewerPointerMove}
                @rr-pointer-up=${this._onViewerPointerUp}
                @rr-pointer-cancel=${this._onViewerPointerCancel}
                @rr-pointer-leave=${this._onViewerPointerLeave}
                @rr-pointer-contextmenu=${this._onViewerContextMenu}
                @rr-pointer-dblclick=${this._onViewerDoubleClick}
                @rr-wheel=${this._onViewerWheel}
                @rr-media-frame=${this._onMediaFrame}
                @rr-viewport=${this._onViewport}
              ></rr-viewer>
              ${this._renderFitControl()}
            </div>

            ${view === 'review' ? this._renderFindings() : ''}

            ${view === 'label' && currentImage ? this._renderCompleteness(currentImage) : ''}

            ${view === 'setup'
              ? ''
              : html`<rr-thumbnail-bar
                  .images=${images.map(img => this._imageUrls.get(img.filename)?.thumbnail || '')}
                  .complete=${images.map(img => img.labeled_complete)}
                  .selectedIndex=${this.session.imageIndex}
                  .cameraDisabled=${!this.cameraReady}
                  .capturable=${this.capturable}
                  .readOnly=${this.readOnly}
                  .addable=${view === 'label'}
                  @rr-image-select=${this._onImageSelect}
                  @rr-image-add=${this._onImageAdd}
                  @rr-image-delete=${this._onImageDelete}
                ></rr-thumbnail-bar>`}

            <rr-calibration-dialog
              @rr-calibration-commit=${this._onCalibrationCommit}
            ></rr-calibration-dialog>

            <rr-sensor-dialog
              @rr-sensor-commit=${this._onSensorCommit}
            ></rr-sensor-dialog>

            <rr-block-dialog
              @rr-block-commit=${this._onBlockCommit}
            ></rr-block-dialog>

            <rr-context-menu
              @rr-context-menu-select=${this._onContextMenuSelect}
            ></rr-context-menu>
          `
        }
      </div>
    `;
  }
}

declare global {
  interface HTMLElementTagNameMap {
    'rr-editor-view': RREditorView;
  }
}

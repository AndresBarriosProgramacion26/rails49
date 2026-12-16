import { LitElement, html, css, nothing, type PropertyValues } from 'lit';
import { customElement, query, state } from 'lit/decorators.js';
import {
  R49Archive,
  MANIFEST_VERSION,
  calibrationFit,
  make_id,
  type CalibrationFit,
  type Layout,
  type ManifestData,
} from '@rails49/r49';
import '@rails49/look';
import '@rails49/look/look.css';
import { lookTheme, type LookViewDetail } from '@rails49/look';
import { missingLayoutMetadata, type MissingRequirement } from './requiredMetadata.js';
import { EditSession, type LayoutSettings } from './editSession.js';
import { revealTarget, revealView, type HistoryEntry } from './history.js';
import { ServiceFiles, postReference } from './serviceArchive.js';
import { ServiceSave, type SaveOutcome } from './serviceSave.js';
import {
  bringToMain,
  countFindings,
  loadFindings,
  loadStatistics,
  NO_MODEL_TAGS,
  openCorpusArchive,
  readCorpus,
  type Corpus,
  type CorpusRow,
  type ServedFindings,
} from './serviceCorpus.js';
// Shared with the editor and the findings queue, which bind keys to `window`
// too — see `keyboard.ts` for why the rule has one home.
import { isInsideOpenDialog, isTypingTarget } from './keyboard.js';
import { GATE_REASON } from './tools.js';
import { addPrepared, captureFilename } from './imageAdd.js';
import { imageSize } from './imageSize.js';
import type { Size } from './geometry.js';
import { LIVE_BASE, findService, readEtag, type FoundService } from './liveContract.js';
import { occupancyService } from './occupancyService.js';
import type { LiveSources, ServiceDetails } from './liveSources.js';
import { serviceCamera, type ServiceCamera } from './serviceCamera.js';
import { alignFrame } from './serviceAlign.js';
import { localTime } from './serviceTime.js';
import './rr-editor-view.js';
import { READ_ONLY_MESSAGE, type NotifyDetail } from './rr-editor-view.js';
import type { FindingsFiles } from './findingsQueue.js';
import './rr-corpus-list.js';
import type { CorpusOpenDetail } from './rr-corpus-list.js';
import './rr-statistics-table.js';
import type { StatisticsPickDetail } from './rr-statistics-table.js';
import type { CountRow, StatisticsTable } from './statisticsTable.js';
import './rr-live-view.js';
import type { DetailsChangeDetail } from './rr-live-view.js';
import './rr-live-rail.js';
import type { DetailsToggleDetail, RefusalChangeDetail } from './rr-live-rail.js';
import './rr-settings-dialog.js';
import type { RRSettingsDialog } from './rr-settings-dialog.js';
import './rr-reference-dialog.js';
import type { RRReferenceDialog } from './rr-reference-dialog.js';
import { setBasePath } from '@shoelace-style/shoelace/dist/utilities/base-path.js';
import '@shoelace-style/shoelace/dist/components/alert/alert.js';
import '@shoelace-style/shoelace/dist/components/icon/icon.js';

// Set the base path for Shoelace assets (icons, etc.)
setBasePath('/shoelace');

/**
 * The rail's views, each one click away (#87), with the current one marked
 * (#458). Setup, Label and Review show the editor; Live shows the live view.
 * Review is there only where the service serves a findings file, and Live
 * only while the box's own archive is open (#463).
 */
const VIEW_MODES = [
  { mode: 'live', icon: 'camera-video-fill', label: 'Live' },
  { mode: 'setup', icon: 'sliders', label: 'Setup' },
  { mode: 'label', icon: 'image-fill', label: 'Label' },
  { mode: 'review', icon: 'list-check', label: 'Review' },
] as const;

export type ViewMode = (typeof VIEW_MODES)[number]['mode'];

/** How long the sentence about a refused save shows before the page reloads (#381). */
const RELOAD_MS = 3000;

/** What a 412 on a service page says before the reload (#381). */
const STALE_MESSAGE =
  'The archive was changed on another page. This page reloads, and the edits it had not saved are lost.';

/** What a 412 on the create says before the reload (#382). */
const CREATED_ELSEWHERE_MESSAGE =
  "Another page created this railroad's archive first. This page reloads, and the edits it had not saved are lost.";

/** What the page says where no occupancy service answers at `/live`. */
export const NO_SERVICE_MESSAGE =
  'This page found no occupancy service. The editor runs only as an occupancy service\'s page.';

/** What a service page with no railroad loaded says (#382). */
export const NO_RAILROAD_MESSAGE =
  'No railroad is loaded on this occupancy service. Load one in control, then reload this page.';

/** What a service page with no archive says when the camera sends no picture to size one from (#382). */
export const NO_FRAME_MESSAGE =
  "The occupancy service's camera sends no picture, so no archive can be started. Reload this page once it does.";

/**
 * A new archive on `files` with an id of its own: scale N, no calibration and
 * no sensors, with `frame`, of size `resolution`, as its reference image. A
 * service page with no archive makes one (#382).
 */
async function freshArchive(
  files: ServiceFiles,
  name: string,
  frame: Uint8Array,
  resolution: Size
): Promise<R49Archive> {
  const archive = new R49Archive(files);
  const reference = captureFilename();
  archive.setManifest({
    version: MANIFEST_VERSION,
    id: make_id(),
    layout: {
      name,
      scale: 'N',
      // Uncalibrated is a real state, expressed as an empty point list.
      calibration: { points: [] },
    },
    camera: { resolution },
    reference,
  });
  await archive.addImage(reference, frame);
  return archive;
}

/** No findings file open. */
const NO_FINDINGS_FILES: FindingsFiles = { predictions: null, scoredPositions: null };

/** What the page says when it cannot leave an archive whose edits did not save (#463). */
const UNSAVED_MESSAGE = 'The edits on this archive are not saved yet, so no other archive was opened.';

/**
 * Top-level application shell: look's band and rail around the current view.
 *
 * The page is an occupancy service's page (#381): it holds only the service's
 * archive, its camera is the service's, and edits save to the service by
 * themselves through a {@link ServiceSave} (10 s after the last one, and at
 * once on a view switch, a hidden tab or a settings dialog that closes). A
 * service that sends no `ETag` is read-only and editing is off. A service
 * with no archive gets a fresh one, which the first save creates there
 * (#382); with no railroad loaded the page says so and offers nothing. Where
 * no service answers at `/live`, the page says {@link NO_SERVICE_MESSAGE} and
 * offers nothing else.
 *
 * Where the service serves a findings file, the page loads both and offers
 * Review, which lists the box's copy of the corpus with each archive's count
 * of findings and opens the one picked (#463). While a corpus archive is open
 * there is no Live and no capture, a layout save keeps its id, and one command
 * goes back to the box's own archive. Picking a row of the statistics table
 * narrows the queue to the row's findings, lists each archive's count of
 * them, and opens the archive with the most where another is open (#465).
 */
@customElement('rr-app')
export class RRApp extends LitElement {
  /** The archive being edited, with its rules and history. */
  @state() private _session: EditSession | null = null;
  @state() private _viewMode: ViewMode = 'setup';
  /** Whether the person has picked a view, which the page then does not change (#1873). */
  private _viewChosen = false;

  @query('rr-settings-dialog') private _settingsDialog!: RRSettingsDialog;
  @query('rr-reference-dialog') private _referenceDialog!: RRReferenceDialog;

  /**
   * The findings files the service serves, loaded at page start, or `null`
   * before then (#463). The editor gets them in Review.
   */
  @state() private _findings: ServedFindings | null = null;
  /** The box's copy of the corpus, read on each switch to Review, or `null`. */
  @state() private _corpus: Corpus | null = null;
  /** Its archives with their counts of findings, most first, or `null` while they are counted. */
  @state() private _corpusRows: CorpusRow[] | null = null;
  /**
   * The copy's statistics table (#464), `null` while it is counted, or
   * `undefined` where the service did not answer for it.
   */
  @state() private _statistics: StatisticsTable | null | undefined = null;
  /** The path in the corpus of the corpus archive open, or `null` for the box's own archive. */
  @state() private _corpusOpen: string | null = null;
  /** The row of the statistics table picked (#465), or `null`. */
  @state() private _picked: CountRow | null = null;
  /** The archives with their counts of the picked row's findings, or `null` while they are counted. */
  @state() private _pickedRows: CorpusRow[] | null = null;
  /** The files the service named when it would not bring the copy to `main`, or `null`. */
  @state() private _unsent: string[] | null = null;
  /** Whether the copy is being brought to `main`. */
  @state() private _bringing = false;

  /**
   * The files of the archive on the occupancy service this session reads and
   * writes (#333), or `null` with none open. They, `_session` and
   * `_corpusOpen` change together (#1946), in {@link _open} and
   * {@link _close}.
   */
  @state() private _files: ServiceFiles | null = null;
  /** The number of the last request to open an archive, counted from 1 (#1946). */
  private _asked = 0;
  /** The number of the request the page shows: no earlier one opens or closes an archive. */
  private _shown = 0;

  /** What saves the archive open to the service, or `null` with none open (#333, #381). */
  private _serviceSave: ServiceSave | null = null;

  /**
   * Whether a frame from the service is being added: by the editor's camera
   * button (#381) or a new reference image (#461).
   *
   * A press while one is running does nothing: the add reads the archive and
   * writes it, and two at once would interleave over one history entry.
   */
  private _addingFrame = false;

  /**
   * The occupancy service this origin serves, or `null` before the check at
   * page start has found it (#331). Handed to the live view as both of its
   * sources.
   */
  @state() private _service: LiveSources | null = null;
  /** Whether the service's last answer for the box's archive said it has one (#1903). */
  @state() private _boxArchive = false;
  /** Whether the check at page start found no occupancy service. */
  @state() private _noService = false;
  /** What the service sent beyond L0 and L1 with the live view's last answer, or `null` (#1878). */
  @state() private _liveDetails: ServiceDetails | null = null;
  /** Whether the live view's Details panel is open. Closed each time Live opens. */
  @state() private _liveDetailsOpen = false;
  /** Why the last write from the live view's rail did not take, or `null`. Kept until the next write. */
  @state() private _liveRefusal: string | null = null;
  /**
   * The calibration fit and the metadata still owed of the layout last drawn,
   * worked out again only for another layout object (#1911). Every edit
   * replaces `manifest.layout`.
   */
  private _checked: { layout: Layout; fit: CalibrationFit; missing: MissingRequirement[] } | null = null;

  /** The service's camera, which the editor's camera button reads, or `null` before the service is found (#381). */
  private _camera: ServiceCamera | null = null;
  /** Whether `_camera` is being watched: on a writable service page, in Label. */
  private _watching = false;
  /** Whether the service's last answer carried a frame, which enables the camera button. */
  @state() private _cameraReady = false;

  /** Whether the page is about to reload after a 412, which nothing may hold up (#381). */
  private _reloading = false;
  /** What the editor says with no archive on a service page, or `null` for its own sentence (#382). */
  @state() private _emptyMessage: string | null = null;

  static styles = [
    lookTheme,
    css`
      :host {
        display: block;
        background: var(--sl-color-neutral-0);
        color: var(--sl-color-neutral-900);
      }

      main {
        display: flex;
        height: 100%;
        overflow: hidden;
      }

      .no-service {
        margin: auto;
        padding: var(--sl-spacing-large);
        color: var(--sl-color-neutral-700);
      }
    `,
  ];

  /** Shows `message`, as text, in a Shoelace `sl-alert` toast (#264). */
  private _notify(message: string, variant: 'primary' | 'success' | 'danger' | 'warning' = 'primary', icon = 'info-circle', duration = 3000) {
    const alert = Object.assign(document.createElement('sl-alert'), { variant, closable: true, duration });
    const iconEl = Object.assign(document.createElement('sl-icon'), { slot: 'icon', name: icon });
    alert.append(iconEl, message);
    this.renderRoot.appendChild(alert);
    return alert.toast();
  }

  /**
   * A child's transient message, toasted here because this is where toasts
   * live.
   *
   * `warning` rather than `danger`: everything that reaches this event is the
   * editor **declining** to author something, which is the editor working. A
   * red alert for a refused click would read as a failure the user has to fix.
   *
   * It stays up until the user closes it (#265), or for the detail's
   * `duration` when it gives one.
   */
  private _onNotify(e: CustomEvent<NotifyDetail>) {
    this._notify(e.detail.message, 'warning', 'exclamation-triangle', e.detail.duration ?? Infinity);
  }

  connectedCallback() {
    super.connectedCallback();
    window.addEventListener('keydown', this._onKeyDown);
    window.addEventListener('beforeunload', this._onBeforeUnload);
    document.addEventListener('visibilitychange', this._onVisibilityChange);
    void this._lookForService();
  }

  /**
   * Ask whether this origin serves an occupancy service and, where it does,
   * watch it and open the archive it serves (#331, #333). Where it has one,
   * go to Live unless a view was picked (#1873).
   * Where it has no archive, start a fresh one, or say that no railroad is
   * loaded (#382); the page stays in the view it is in, Setup unless one was
   * picked, and the rail offers no Live (#1903).
   *
   * Only a 2xx with a JSON content type, or a JSON 404 saying `archive/none`,
   * is a service. Any other answer — a static host's HTML, another 404, a
   * network failure — is no service, and the page says
   * {@link NO_SERVICE_MESSAGE} and offers nothing else.
   *
   * The manifest's **`ETag` is read before the archive loads**, from the answer
   * the check already has, and `R49Archive.load` reads the manifest again. A
   * save landing between the two therefore leaves this page holding the older
   * version, and this page's first save is refused rather than overwriting
   * somebody's work — which is the right way round. An answer with no `ETag` is
   * a service serving the archive read-only, and it opens that way.
   *
   * There is no command for any of this and no re-read: a newer copy is one
   * page reload away.
   */
  private async _lookForService() {
    const found = await findService();
    if (found === null) {
      this._noService = true;
      return;
    }
    const service = occupancyService();
    this._service = { frames: service, results: service };
    if (!this._viewChosen && found.kind === 'archive') this._viewMode = 'live';
    this._camera = serviceCamera();
    void loadFindings().then(findings => (this._findings = findings));
    await this._openBox(found, ++this._asked);
  }

  /**
   * The box's own archive, as `found` says the service has it, for request
   * `asked`: opened, or a fresh one, or no archive and the sentence that says
   * why. What is open is saved again first, since it can be edited while the
   * box's loads. It stays where that save or the load fails, where a later
   * request has opened another archive, and where the box's archive is open
   * already (#1946).
   */
  private async _openBox(found: FoundService, asked: number) {
    this._boxArchive = found.kind === 'archive';
    const box = await this._loadBox(found);
    if (box === null || asked < this._shown) return;
    if (!this._boxOpen && !(await this._leave())) return;
    if (!this._claim(asked) || this._boxOpen) return;
    if (typeof box === 'string') {
      this._close(box);
      return;
    }
    const { archive, files, saved } = box;
    this._open(archive, { files, saved });
    if (saved) this._notify('Opened the archive on the occupancy service', 'success', 'file-earmark-check');
  }

  /**
   * The box's own archive with its files, read or fresh, or the sentence for
   * a box with none to open, or `null` where it will not load.
   */
  private async _loadBox(
    found: FoundService
  ): Promise<{ archive: R49Archive; files: ServiceFiles; saved: boolean } | string | null> {
    if (found.kind === 'no-railroad') return NO_RAILROAD_MESSAGE;
    if (found.kind === 'no-archive') return await this._loadFresh(found.railroad ?? '');
    const files = new ServiceFiles(LIVE_BASE, readEtag(found.manifest));
    const archive = await this._loadServiceArchive(files);
    return archive && { archive, files, saved: true };
  }

  /** Whether the box's own archive is open. */
  private get _boxOpen(): boolean {
    return this._session !== null && this._corpusOpen === null;
  }

  /**
   * Makes request `asked` the one shown, and answers true, unless a later
   * request is (#1946).
   */
  private _claim(asked: number): boolean {
    if (asked < this._shown) return false;
    this._shown = asked;
    return true;
  }

  /**
   * Reads the box's copy of the corpus again, then counts each archive's
   * findings (#463) and makes the statistics table (#464). A copy that will
   * not read is logged and left as it was; a table that will not read is
   * logged and left out.
   */
  private async _refreshCorpus() {
    let corpus: Corpus | null;
    try {
      corpus = await readCorpus();
    } catch (err) {
      console.error('Failed to read the copy of the corpus', err);
      return;
    }
    this._corpus = corpus;
    this._corpusRows = null;
    this._statistics = null;
    if (corpus === null) return;
    const files = this._findings?.files ?? NO_FINDINGS_FILES;
    const statistics = loadStatistics(LIVE_BASE, corpus.archives, files).then(
      table => (this._statistics = table),
      err => {
        console.error('Failed to read the statistics of the copy of the corpus', err);
        this._statistics = undefined;
      }
    );
    this._corpusRows = await countFindings(LIVE_BASE, corpus.archives, files);
    if (this._picked) await this._countPicked(this._picked);
    await statistics;
  }

  /**
   * Picks a row of the statistics table (#465): the queue holds its findings,
   * the list each archive's count of them, and the archive with the most
   * opens where another is open. Where it is open already, the pick still
   * counts as the last request (#1946). The row picked again clears the pick.
   */
  private async _pickRow(row: CountRow) {
    if (this._picked?.key === row.key) {
      this._clearRow();
      return;
    }
    this._picked = row;
    const asked = ++this._asked;
    const rows = await this._countPicked(row);
    const most = rows?.[0];
    if (this._picked !== row || !most?.findings) return;
    if (most.path === this._corpusOpen) {
      this._claim(asked);
      return;
    }
    await this._openCorpus(most.path, asked);
  }

  /** Counts each archive's findings of `row`, and shows them while it is still picked. */
  private async _countPicked(row: CountRow): Promise<CorpusRow[] | null> {
    if (!this._corpus) return null;
    this._pickedRows = null;
    const files = this._findings?.files ?? NO_FINDINGS_FILES;
    const rows = await countFindings(LIVE_BASE, this._corpus.archives, files, row.filter);
    if (this._picked === row) this._pickedRows = rows;
    return rows;
  }

  /** Clears the row picked (#465): the queue and the list are whole again. */
  private _clearRow() {
    this._picked = null;
    this._pickedRows = null;
  }

  /**
   * Saves the archive open, and answers whether it may be left: false, with a
   * toast, where an edit did not reach the service, and false while the page
   * is about to reload. Where another archive opens during the save, the
   * answer is for that one.
   */
  private async _leave(): Promise<boolean> {
    if (this._reloading) return false;
    const save = this._serviceSave;
    if (!save) return true;
    const left = await save.leave();
    if (save !== this._serviceSave) return await this._leave();
    if (left) return true;
    if (!this._reloading) this._notify(UNSAVED_MESSAGE, 'warning', 'exclamation-triangle', Infinity);
    return false;
  }

  /**
   * Opens the corpus archive at `path` (#463), once the archive open is
   * saved, and saved again after the load, since it can be edited meanwhile
   * (#1946). Its saves go to its own face, and keep its id. Request `asked`
   * opens nothing where a later one has opened an archive, or where the page
   * has gone to Live, which shows the box's. With `asked` null the archive
   * open is read again, and opens nothing where it is no longer open. An
   * archive edited while it is read again, the edit undone or not, is read
   * once more.
   */
  private async _openCorpus(path: string, asked: number | null = ++this._asked) {
    const dropped = () =>
      this._viewMode === 'live' || (asked === null ? this._corpusOpen !== path : asked < this._shown);
    if (!(await this._leave())) return;
    try {
      let session, moves, loaded;
      do {
        session = this._session;
        moves = session?.history.moves;
        loaded = await openCorpusArchive(LIVE_BASE, path);
        if (dropped() || !(await this._leave()) || dropped()) return;
      } while (this._corpusOpen === path && (this._session !== session || session?.history.moves !== moves));
      if (asked !== null) this._claim(asked);
      this._open(loaded.archive, { files: loaded.files, corpus: path });
    } catch (err) {
      console.error(`Failed to open ${path} from the copy of the corpus`, err);
      this._notify(`Load failed: ${String(err)}`, 'danger', 'exclamation-octagon');
    }
  }

  /**
   * Back to the box's own archive from a corpus archive (#463), once that is
   * saved. The corpus archive stays open until the box's has loaded (#1946).
   */
  private async _backToBox() {
    const asked = ++this._asked;
    if (!(await this._leave())) return;
    const found = await findService();
    if (found === null) {
      this._notify('The occupancy service did not answer, so its archive was not opened.', 'danger', 'exclamation-octagon');
      return;
    }
    await this._openBox(found, asked);
  }

  /**
   * Asks the service to bring its copy of the corpus to `main` (#463), once
   * the archive open is saved. Review then shows the new commit, or lists the
   * files the service names as not yet sent. A corpus archive open is read
   * again, since `main` may have changed its files.
   */
  private async _bringToMain() {
    if (this._bringing) return;
    this._bringing = true;
    try {
      if (!(await this._leave())) return;
      const outcome = await bringToMain();
      if (outcome.kind === 'unsent') {
        this._unsent = [...outcome.files];
        return;
      }
      if (outcome.kind === 'failed') {
        this._notify(outcome.message, 'danger', 'exclamation-diamond', Infinity);
        return;
      }
      this._unsent = null;
      if (this._corpus) this._corpus = { ...this._corpus, commit: outcome.commit };
      if (this._corpusOpen) await this._openCorpus(this._corpusOpen, null);
      await this._refreshCorpus();
    } finally {
      this._bringing = false;
    }
  }

  /**
   * The service's archive, through its list of files: the manifest, the
   * sensors file and the label files now, and each image when something asks
   * for it. `null`, with a toast, where it will not load.
   */
  private async _loadServiceArchive(files: ServiceFiles): Promise<R49Archive | null> {
    try {
      return await R49Archive.load(files);
    } catch (err) {
      console.error('Failed to load the archive on the occupancy service', err);
      this._notify(`Load failed: ${String(err)}`, 'danger', 'exclamation-octagon');
      return null;
    }
  }

  /**
   * A service with no archive (#382): a fresh archive bound to the service,
   * named `name`, with the service's frame as its reference image. The
   * settings dialog opens by itself, since it has no camera height, and the
   * first save creates the archive on the service. {@link NO_FRAME_MESSAGE}
   * where the camera sends no picture.
   */
  private async _loadFresh(name: string) {
    const frame = await this._camera!.next();
    // The watch reports only a change, and this read already set `ready`.
    this._cameraReady = this._camera!.ready;
    const bytes = frame && new Uint8Array(await frame.bytes.arrayBuffer());
    const size = bytes && (await imageSize(bytes));
    if (!bytes || !size) return NO_FRAME_MESSAGE;
    const files = new ServiceFiles(LIVE_BASE, null, { creating: true });
    return { archive: await freshArchive(files, name, bytes, size), files, saved: false };
  }

  disconnectedCallback() {
    window.removeEventListener('keydown', this._onKeyDown);
    window.removeEventListener('beforeunload', this._onBeforeUnload);
    document.removeEventListener('visibilitychange', this._onVisibilityChange);
    this._serviceSave?.stop();
    this._camera?.stop();
    this._watching = false;
    super.disconnectedCallback();
  }

  /**
   * Whether the archive is a service's that takes writes: the service sent an
   * `ETag`, or the first save creates it (#382).
   */
  private get _writable(): boolean {
    return Boolean(this._files?.etag || this._files?.creating);
  }

  /** Whether editing is off: the archive is a service's that sent no `ETag` (#381). */
  private get _readOnly(): boolean {
    return this._files !== null && this._files.etag === null && !this._files.creating;
  }

  /** Live opens with its Details panel closed, no refusal, and nothing from the service yet. */
  protected willUpdate(changed: PropertyValues) {
    if (changed.has('_viewMode')) {
      this._liveDetails = null;
      this._liveDetailsOpen = false;
      this._liveRefusal = null;
    }
  }

  /**
   * Watch the service's camera while its button is on screen: on a writable
   * service page, in Label, with the box's own archive open (#381, #458, #463).
   */
  protected updated() {
    const want =
      this._camera !== null && this._writable && this._viewMode === 'label' && this._corpusOpen === null;
    if (want === this._watching) return;
    this._watching = want;
    if (want) this._camera!.watch(() => (this._cameraReady = this._camera!.ready));
    else this._camera!.stop();
  }

  /** Saves at once when the tab is hidden (#381). */
  private _onVisibilityChange = () => {
    if (document.visibilityState === 'hidden') void this._serviceSave?.saveNow();
  };

  /** Reloads the page. */
  private _reload() {
    location.reload();
  }

  /**
   * The act undo cannot cover: closing or reloading the tab (#49).
   *
   * All `beforeunload` may do is cancel and let the browser ask, in wording
   * nobody can set. That generic dialog is accepted on the cost asymmetry
   * `SPEC.md` § Undo and redo states: one extra click on a deliberate close,
   * against a whole hand-labeling session, since the history is never
   * persisted. The page saves by itself, and still asks while an edit has not
   * reached the service; it does not ask on the reload after a 412, whose
   * edits are lost on purpose.
   *
   * Registration is permanent and the predicate checked here, at fire time —
   * `EditHistory` does not expose `isDirty`'s edges to add and remove on, and
   * the bfcache eligibility that would buy is worthless in an app with no
   * back-navigation to restore.
   */
  private _onBeforeUnload = (event: BeforeUnloadEvent) => {
    if (this._reloading || !this._session?.history.isDirty) return;
    event.preventDefault();
    // The legacy property stays alongside `preventDefault()` deliberately: the
    // engines converged on the modern form at different times, and one still
    // gating on `returnValue` would leave this guard silently inert in exactly
    // the situation it exists for, with nothing to surface it. It is set
    // **truthy, not `''`** — the legacy gate gives the dialog only when
    // `returnValue` is *non-empty*, so the empty string is the value that means
    // "do not ask" and would be the inert guard this line exists to prevent.
    event.returnValue = true;
  };

  /**
   * Cmd/Ctrl+Z and Cmd+Shift+Z / Ctrl+Y, and Cmd/Ctrl+S, in the views that show the editor.
   *
   * The rail's Undo and Redo are not a duplicate of this: they carry the
   * disabled state, which is the only honest signal that the stack has a
   * bottom, and touch devices have no Cmd+Z at all.
   *
   * Cmd/Ctrl+S, with or without Shift, cancels the browser's Save Page
   * everywhere in the editor, a field included, and saves to the service at
   * once (#381), but saves nothing from inside an open dialog or on a key
   * repeat (#326).
   */
  private _onKeyDown = async (event: KeyboardEvent) => {
    if (this._viewMode === 'live' || !this._session) return;
    if (!event.metaKey && !event.ctrlKey) return;

    const key = event.key.toLowerCase();
    if (key === 's') {
      event.preventDefault();
      if (event.repeat || isInsideOpenDialog(event)) return;
      await this._serviceSave?.saveNow();
      return;
    }
    if (isTypingTarget(event)) return;

    if (key === 'z' && !event.shiftKey) {
      event.preventDefault();
      await this._undo();
    } else if ((key === 'z' && event.shiftKey) || key === 'y') {
      event.preventDefault();
      await this._redo();
    }
  };

  /** Undo and redo, which select the view and the image they change. See `EditSession.undo`. */
  private async _undo() {
    await this._session?.undo();
  }

  private async _redo() {
    await this._session?.redo();
  }

  /**
   * Starts editing `archive`, dropping the previous session and its history,
   * and saving it through `files` in place of the archive before, unless the
   * page is about to reload. `corpus` is the path of a corpus archive (#463),
   * or `null` for the box's own. Outside Live the page follows the open
   * session's view, which an undo or a redo can move (#1905).
   */
  private _open(
    archive: R49Archive,
    {
      files = null,
      saved = true,
      newArchive = false,
      corpus = null,
    }: { files?: ServiceFiles | null; saved?: boolean; newArchive?: boolean; corpus?: string | null } = {}
  ) {
    const session = new EditSession(archive, { saved, newArchive, corpus: corpus !== null });
    if (this._viewMode !== 'live') session.setView(this._viewMode);
    this._session = session;
    this._files = files;
    this._corpusOpen = corpus;
    this._emptyMessage = null;
    this._serviceSave?.stop();
    this._serviceSave =
      files && !this._reloading
        ? new ServiceSave(session, files, outcome => this._onSave(outcome), () => this._settingsDialog.open)
        : null;
    session.subscribe(() => {
      if (this._session === session && this._viewMode !== 'live') this._viewMode = session.view;
      this.requestUpdate();
    });
  }

  /** Leaves no archive open, and the editor says `message` (#382, #1946). */
  private _close(message: string) {
    this._serviceSave?.stop();
    this._serviceSave = null;
    this._session = null;
    this._files = null;
    this._corpusOpen = null;
    this._emptyMessage = message;
  }

  /**
   * What a save did (#333, #381): nothing is said of a save that landed. A
   * refusal says what the service said, up until it is closed. A 412 reloads
   * the page. A save that creates a fresh archive (#382) and gets a 412 says
   * another page created it first.
   */
  private _onSave(outcome: SaveOutcome) {
    switch (outcome.kind) {
      case 'saved':
        this.requestUpdate();
        return;
      case 'stale':
        this._stale(outcome.creating ? CREATED_ELSEWHERE_MESSAGE : STALE_MESSAGE);
        return;
      case 'refused':
        this._notify(outcome.message, 'danger', 'exclamation-diamond', Infinity);
        return;
      case 'failed':
        console.error('Failed to save archive', outcome.error);
        this._notify(`Save failed: ${String(outcome.error)}`, 'danger', 'exclamation-diamond');
    }
  }

  /**
   * A 412: the archive on the service changed since this page read it (#381),
   * or another page created it first (#382). Say so in `message`, then reload,
   * losing what was not saved. Nothing saves meanwhile.
   */
  private _stale(message: string) {
    this._reloading = true;
    this._serviceSave?.stop();
    this._notify(message, 'danger', 'exclamation-diamond', Infinity);
    setTimeout(() => this._reload(), RELOAD_MS);
  }

  /**
   * The editor's camera button on a service page (#381): the service's next
   * frame, added to the archive by {@link _addFrame}.
   */
  private async _onFrameCapture() {
    const camera = this._camera;
    if (!camera || this._addingFrame) return;
    this._addingFrame = true;
    let frame;
    try {
      frame = await camera.next();
    } finally {
      this._addingFrame = false;
    }
    this._cameraReady = camera.ready;
    if (frame === null) {
      this._notify(
        'No new picture from the occupancy service\'s camera, so nothing was added.',
        'warning',
        'exclamation-triangle',
        Infinity
      );
      return;
    }
    await this._addFrame(frame.bytes);
  }

  /**
   * One frame from the service into the archive.
   *
   * The frame goes through the service's align first, so the stored picture is
   * in the reference image's pose, and an align the service refuses adds
   * nothing and says why (#410, `serviceAlign.ts`).
   *
   * It takes the editor's path exactly — `imageAdd.ts`'s `addPrepared`, so the
   * orientation tag, the two refusals and the single history entry are the
   * ones a picked file gets — and it is **one history entry**, which autosave
   * writes (#381). What the live view draws does not change until that save,
   * because it draws the service's own manifest (#331).
   *
   * The toast names the file, because a frame added with no visible result is
   * indistinguishable from a button that did nothing. A refusal is the warning
   * toast the editor's refusals get, in the same words. A read-only service
   * adds nothing, and says so.
   */
  private async _addFrame(bytes: Blob) {
    if (this._addingFrame) return;
    const session = this._session;
    if (!session) {
      // Nothing open to add to. Silence would read as a dead button.
      this._notify(
        'No layout is open, so the frame was not added.',
        'warning',
        'exclamation-triangle',
        Infinity
      );
      return;
    }
    if (this._refuseReadOnly()) return;
    this._addingFrame = true;
    try {
      const aligned = await alignFrame(bytes);
      if (aligned.kind === 'refused') {
        this._notify(aligned.message, 'warning', 'exclamation-triangle', Infinity);
        return;
      }
      const filename = captureFilename();
      const refusal = await addPrepared(session, filename, filename, aligned.bytes);
      if (refusal) {
        this._notify(refusal, 'warning', 'exclamation-triangle', Infinity);
        return;
      }
      this._notify(`Added ${filename}`, 'success', 'file-earmark-plus');
    } catch (err) {
      console.error('Failed to add the frame', err);
      this._notify(`Add failed: ${String(err)}`, 'danger', 'exclamation-octagon');
    } finally {
      this._addingFrame = false;
    }
  }

  /**
   * A view switch, which on a service page saves at once (#381). A view that
   * shows the editor is the session's too (#458). A switch to Review reads
   * the copy of the corpus again once the save is done (#463).
   */
  private _onViewChange(e: CustomEvent<LookViewDetail>) {
    this._viewMode = e.detail.name as ViewMode;
    this._viewChosen = true;
    if (this._viewMode !== 'live') this._session?.setView(this._viewMode);
    const saved = this._serviceSave?.saveNow() ?? Promise.resolve();
    if (this._viewMode === 'review') void saved.then(() => this._refreshCorpus());
  }

  /**
   * Whether the rail offers Live: no corpus archive is open (#463), and the
   * service answered that the box has an archive, or files are open that are
   * not waiting for a first save to create them (#1903).
   */
  private get _liveOffered(): boolean {
    if (this._corpusOpen !== null) return false;
    return this._boxArchive || (this._files !== null && !this._files.creating);
  }

  /** The rail's views: Review only with a findings file served, Live only where {@link _liveOffered}. */
  private get _views() {
    return VIEW_MODES.filter(
      ({ mode }) => (mode !== 'review' || this._findings?.served) && (mode !== 'live' || this._liveOffered)
    );
  }

  /**
   * Setup's New Reference Image (#461). Edits not yet saved go first, so that
   * the sensors and the layout the new image keeps are the ones on screen. The
   * dialog then names how many images under `images/` the service deletes, and
   * asks. A save that did not land asks nothing: its toast says why.
   */
  private async _askReference() {
    const session = this._session;
    if (!session || this._addingFrame) return;
    await this._serviceSave?.saveNow();
    if (session.history.isDirty || this._reloading) return;
    const count = session.archive.getImages().filter(image => image.filename.startsWith('images/')).length;
    await this._referenceDialog.show(count);
  }

  /**
   * The confirm (#461): the camera's next picture goes to the service as the
   * new reference image, with the layout as it is under a new id. Once the
   * service takes it, the page opens the archive again: the new image alone,
   * and Setup says that images from now on go to a new archive. A refusal
   * changes nothing and says why; a 412 reloads, as a save's does. Where
   * another archive was opened meanwhile, that one stays (#1946).
   */
  private async _takeReference() {
    const session = this._session;
    const files = this._files;
    const camera = this._camera;
    if (!session || !files || !camera || this._addingFrame) return;
    this._addingFrame = true;
    try {
      const frame = await camera.next();
      this._cameraReady = camera.ready;
      const bytes = frame && new Uint8Array(await frame.bytes.arrayBuffer());
      const size = bytes && (await imageSize(bytes));
      if (!bytes || !size) {
        this._notify(
          "No picture from the occupancy service's camera, so the reference image was not changed.",
          'warning',
          'exclamation-triangle',
          Infinity
        );
        return;
      }
      const old = session.archive.getManifest();
      const manifest: ManifestData = {
        ...structuredClone(old),
        id: make_id(),
        camera: { ...old.camera, resolution: size },
        reference: captureFilename(),
      };
      const outcome = await postReference(files, manifest, bytes);
      if (outcome.kind === 'stale') {
        this._stale(STALE_MESSAGE);
        return;
      }
      if (outcome.kind === 'refused') {
        this._notify(outcome.message, 'danger', 'exclamation-diamond', Infinity);
        return;
      }
      const archive = await this._loadServiceArchive(files);
      if (archive === null || this._session !== session) return;
      this._open(archive, { files, newArchive: true });
    } catch (err) {
      console.error('Failed to take a new reference image', err);
      this._notify(`New reference image failed: ${String(err)}`, 'danger', 'exclamation-diamond');
    } finally {
      this._addingFrame = false;
    }
  }

  /** The settings dialog's edits. A read-only service takes none and says so (#381). */
  private async _onLayoutChange(e: CustomEvent<{ layout: LayoutSettings }>) {
    if (this._refuseReadOnly()) return;
    await this._session?.editLayout(e.detail.layout);
  }

  private async _onCameraHeightChange(e: CustomEvent<{ camera_height_mm: number | undefined }>) {
    if (this._refuseReadOnly()) return;
    await this._session?.setCameraHeight(e.detail.camera_height_mm);
  }

  /** On a read-only service: says it takes no changes, and answers true. */
  private _refuseReadOnly(): boolean {
    if (!this._readOnly) return false;
    this._notify(READ_ONLY_MESSAGE, 'warning', 'exclamation-triangle', Infinity);
    return true;
  }

  /**
   * An edit's phrase, qualified with the view when the step lands in another
   * one, and with the image when it is not the one on screen — "delete car —
   * img_3.jpg", "delete car — Label, img_3.jpg", "make block — Setup" (#1905).
   *
   * The disabled state says the stack has a bottom; this says *where* the next
   * undo will land. Without it "nothing happened" and "it happened on an image
   * you are not looking at" read identically, which is the whole reason the
   * buttons are not a duplicate of Cmd+Z (`SPEC.md` § Undo and redo) — and on a
   * touch device, where the labeling actually happens, there is no Cmd+Z to be
   * a duplicate of.
   */
  private _qualified(verb: string, label: string | null, entry: HistoryEntry | null): string {
    const session = this._session;
    if (!label || !session) return verb;
    const view = revealView(entry, session.view);
    const image = revealTarget(entry);
    const where = [
      view === session.view ? null : VIEW_MODES.find(({ mode }) => mode === view)!.label,
      image && image !== session.image?.filename ? image : null,
    ].filter(part => part !== null);
    return where.length ? `${verb} ${label} — ${where.join(', ')}` : `${verb} ${label}`;
  }

  /**
   * The band: the UI name, the layout's name and scale, its DPT, where a save
   * would land, and in Live the service delay.
   *
   * With no archive open there is no `look-about`: it would repeat the UI
   * name. The scale is what the layout's geometry means (#52). The second
   * `look-reading` names the occupancy service where the archive takes writes
   * (#333), or the corpus archive open (#463). A read-only service stays quiet.
   */
  private _renderBand(manifest: ManifestData | null) {
    const layout = manifest?.layout ?? null;
    const where = this._corpusOpen === null ? 'occupancy service' : `corpus ${this._corpusOpen}`;
    return html`<look-band ui="occupancy">
      ${layout
        ? html`<look-about name=${layout.name ?? ''} detail=${layout.scale}></look-about>`
        : nothing}
      ${manifest ? this._renderDpt(this._check(manifest).fit) : nothing}
      ${this._writable ? html`<look-reading>${where}</look-reading>` : nothing}
      ${this._renderDelay()}
      <look-gear @look-press=${() => this._settingsDialog.show()}></look-gear>
    </look-band>`;
  }

  /**
   * The service delay's median and max, with its mean and the start of its
   * period in the tooltip, while the live view has `delays` from the service
   * (#1879). Nothing otherwise.
   */
  private _renderDelay() {
    const delays = this._liveDetails?.delays;
    if (delays === undefined) return nothing;
    const ms = (value: number) => `${value.toFixed(0)} ms`;
    const label =
      `Service delay: median ${ms(delays.median_ms)}, max ${ms(delays.max_ms)}, ` +
      `mean ${ms(delays.mean_ms)}, since ${localTime(delays.since)}`;
    return html`<look-reading label=${label}
      >Service delay ${delays.median_ms.toFixed(0)} / ${ms(delays.max_ms)}</look-reading
    >`;
  }

  /**
   * The archive's DPT, with the fit residual as its tooltip once the fit is
   * over-determined. With no calibration pair that resolves a scale it says
   * "Not calibrated", and its tooltip says how to calibrate (#1857).
   */
  private _renderDpt({ dpt, residual }: CalibrationFit) {
    if (dpt === null) {
      return html`<look-reading
        label="Click the image to place calibration points. Two points at the same height and different positions resolve DPT."
        >Not calibrated</look-reading
      >`;
    }
    const fit = residual === null ? '' : `fit residual ${residual.toFixed(1)} px`;
    return html`<look-reading label=${fit}>DPT ${dpt.toFixed(1)}</look-reading>`;
  }

  /** {@link _checked} for `manifest`'s layout. */
  private _check(manifest: ManifestData) {
    if (this._checked?.layout !== manifest.layout) {
      this._checked = {
        layout: manifest.layout,
        fit: calibrationFit(manifest),
        missing: missingLayoutMetadata(manifest),
      };
    }
    return this._checked;
  }

  /** The rail: the views, then the live view's controls or the editor's commands. */
  private _renderRail() {
    return html`<look-rail @look-view=${this._onViewChange}>
      ${this._views.map(
        ({ mode, icon, label }) => html`<look-view
          name=${mode}
          icon=${icon}
          label=${label}
          ?current=${this._viewMode === mode}
        ></look-view>`
      )}
      ${this._viewMode === 'live' ? this._renderLiveRail() : this._renderEditorGroups()}
    </look-rail>`;
  }

  /**
   * History and, while a manifest is loaded, the tools the view offers, and in
   * Setup on the box's own archive the reference image's command. A read-only
   * service has none of them (#381). The Corpus group: in Review, the command
   * that brings the copy to `main`, and with a corpus archive open, the one
   * that goes back to the box's archive (#463).
   *
   * **While DPT is unresolved the labeling tools are disabled and the reason
   * is their tooltip** — car width is derived from DPT rather than stored
   * (`SPEC.md` § Location Data), so an uncalibrated archive cannot render the
   * width rectangle that is the only feedback telling a user whether their
   * clicks cover the car. The gate is on **existence, never on completion**
   * (`SPEC.md` § Labeling Workflow), and the editor enforces it too.
   */
  private _renderEditorGroups() {
    const session = this._session;
    const editable = !this._readOnly;
    return html`
      ${editable ? this._renderHistory() : nothing}
      ${session && editable
        ? html`<look-group label="Tools">
            ${session.tools.map(spec => {
              const disabled = spec.needsDpt && !session.calibrated;
              return html`<look-command
                id="tool-${spec.tool}"
                icon=${spec.icon}
                label=${spec.label}
                ?pressed=${spec.tool === session.tool}
                ?disabled=${disabled}
                reason=${disabled ? GATE_REASON : ''}
                @look-press=${() => session.selectTool(spec.tool)}
              ></look-command>`;
            })}
          </look-group>
          ${this._viewMode === 'setup' && this._files?.etag && this._corpusOpen === null
            ? this._renderReference()
            : nothing}`
        : nothing}
      ${this._renderCorpusGroup()}
    `;
  }

  /**
   * The Corpus group (#463): in Review, the command that brings the copy to
   * `main`, off while it runs; with a corpus archive open, the one that goes
   * back to the box's own archive. Nothing where neither is.
   */
  private _renderCorpusGroup() {
    const review = this._viewMode === 'review';
    if (!review && this._corpusOpen === null) return nothing;
    return html`<look-group label="Corpus">
      ${review
        ? html`<look-command
            id="corpus-main"
            icon="arrow-repeat"
            label="Bring the Copy to main"
            ?disabled=${this._bringing}
            @look-press=${() => void this._bringToMain()}
          ></look-command>`
        : nothing}
      ${this._corpusOpen === null
        ? nothing
        : html`<look-command
            id="corpus-back"
            icon="box-arrow-left"
            label="Back to the Box's Archive"
            @look-press=${() => void this._backToBox()}
          ></look-command>`}
    </look-group>`;
  }

  /** The live view's controls (#1878), while a service is found. */
  private _renderLiveRail() {
    if (this._service === null) return nothing;
    return html`<rr-live-rail
      .details=${this._liveDetails}
      .detailsOpen=${this._liveDetailsOpen}
      @rr-details-toggle=${(e: CustomEvent<DetailsToggleDetail>) => (this._liveDetailsOpen = e.detail.open)}
      @rr-refusal-change=${(e: CustomEvent<RefusalChangeDetail>) => (this._liveRefusal = e.detail.refusal)}
    ></rr-live-rail>`;
  }

  /** Setup's command that takes a new reference image (#461). */
  private _renderReference() {
    return html`<look-group label="Reference">
      <look-command
        id="reference-take"
        icon="camera"
        label="New Reference Image"
        @look-press=${() => void this._askReference()}
      ></look-command>
    </look-group>`;
  }

  private _renderHistory() {
    const session = this._session;
    return html`
      <look-group label="History">
        <look-command
          id="edit-undo"
          icon="arrow-counterclockwise"
          label=${this._qualified('Undo', session?.history.undoLabel ?? null, session?.history.undoEntry ?? null)}
          key="Mod+Z"
          ?disabled=${!session?.history.canUndo}
          @look-press=${this._undo}
        ></look-command>
        <look-command
          id="edit-redo"
          icon="arrow-clockwise"
          label=${this._qualified('Redo', session?.history.redoLabel ?? null, session?.history.redoEntry ?? null)}
          key="Shift+Mod+Z"
          ?disabled=${!session?.history.canRedo}
          @look-press=${this._redo}
        ></look-command>
      </look-group>
    `;
  }

  /** Review's list of the box's copy of the corpus (#463), with the statistics table under it (#464). */
  private _renderCorpus() {
    return html`<rr-corpus-list
      .commit=${this._corpus?.commit ?? null}
      .rows=${this._picked ? this._pickedRows : this._corpusRows}
      .modelTags=${this._findings?.modelTags ?? NO_MODEL_TAGS}
      .open=${this._corpusOpen}
      .rowLabel=${this._picked?.label ?? null}
      .unsent=${this._unsent}
      @rr-corpus-open=${(e: CustomEvent<CorpusOpenDetail>) => void this._openCorpus(e.detail.path)}
    >
      ${this._statistics === undefined
        ? nothing
        : html`<rr-statistics-table
            .table=${this._statistics}
            .picked=${this._picked?.key ?? null}
            @rr-statistics-pick=${(e: CustomEvent<StatisticsPickDetail>) => void this._pickRow(e.detail.row)}
          ></rr-statistics-table>`}
    </rr-corpus-list>`;
  }

  render() {
    // Null until a manifest has actually been read (#52).
    let manifest: ManifestData | null = null;
    try {
      if (this._session) manifest = this._session.archive.getManifest();
    } catch (e) {
      // Ignore if manifest not yet ready
    }
    const layout: Layout | null = manifest?.layout ?? null;

    if (this._noService) {
      return html`<look-shell>
        <look-band ui="occupancy"></look-band>
        <main><div class="no-service">${NO_SERVICE_MESSAGE}</div></main>
      </look-shell>`;
    }

    const review = this._viewMode === 'review';
    return html`
      <look-shell>
        ${this._renderBand(manifest)} ${this._renderRail()}
        <main>
          ${this._viewMode !== 'live'
            ? html`
                <rr-editor-view
                  .session=${this._session}
                  .cameraReady=${this._cameraReady}
                  .capturable=${this._corpusOpen === null}
                  .readOnly=${this._readOnly}
                  .emptyMessage=${this._emptyMessage}
                  .findingsFiles=${review ? (this._findings?.files ?? NO_FINDINGS_FILES) : NO_FINDINGS_FILES}
                  .findingsRefusal=${review ? (this._findings?.refusal ?? null) : null}
                  .findingsRow=${review ? this._picked : null}
                  @rr-findings-clear=${() => this._clearRow()}
                  @rr-notify=${this._onNotify}
                  @rr-frame-capture=${this._onFrameCapture}
                ></rr-editor-view>
                ${review ? this._renderCorpus() : nothing}`
            // The live view is torn down when it leaves, which closes its
            // connection to the service.
            : html`<rr-live-view
                .sources=${this._service}
                .detailsOpen=${this._liveDetailsOpen}
                .refusal=${this._liveRefusal}
                @rr-details-change=${(e: CustomEvent<DetailsChangeDetail>) => (this._liveDetails = e.detail.details)}
              ></rr-live-view>`}
        </main>
      </look-shell>

      <!-- The placeholder layout is for the dialog to render against, not an
           answer any archive gave. -->
      <rr-reference-dialog @rr-reference-confirm=${() => void this._takeReference()}></rr-reference-dialog>
      <rr-settings-dialog
        .layout=${layout ?? { name: '', scale: 'N', calibration: { points: [] } }}
        .requiredMissing=${manifest ? this._check(manifest).missing : []}
        @rr-layout-change=${this._onLayoutChange}
        @rr-camera-height-change=${this._onCameraHeightChange}
        @rr-settings-close=${() => void this._serviceSave?.saveNow()}
      ></rr-settings-dialog>
    `;
  }
}

declare global {
  interface HTMLElementTagNameMap {
    'rr-app': RRApp;
  }
}

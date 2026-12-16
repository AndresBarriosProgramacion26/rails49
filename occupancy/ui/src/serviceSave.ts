/**
 * Saving one session's archive to the occupancy service it was opened from
 * (#333, #381): `rr-app` makes a {@link ServiceSave} for each archive it
 * opens, and stops the one before.
 */

import type { EditSession } from './editSession.js';
import { missingLayoutMetadata } from './requiredMetadata.js';
import { saveToService, type ServiceFiles } from './serviceArchive.js';

/** How long after the last edit a service page saves (#381). */
export const AUTOSAVE_MS = 10_000;

/** What one save did. */
export type SaveOutcome =
  /** Every changed file landed, and the history position the save started at is marked saved. */
  | { readonly kind: 'saved' }
  /** A 412 (#381), on the save that creates the archive where `creating` (#382). Nothing saves after it. */
  | { readonly kind: 'stale'; readonly creating: boolean }
  /** The service said no, in words the caller shows as they are. */
  | { readonly kind: 'refused'; readonly message: string }
  /** A network failure. */
  | { readonly kind: 'failed'; readonly error: unknown };

/**
 * Saves `session`'s archive through `files` where the archive takes writes:
 * the service sent an `ETag`, or the first save creates it (#382).
 *
 * It saves {@link AUTOSAVE_MS} after the last edit, and on {@link saveNow}. An
 * edit is a change of the history's position, so an undo or a redo counts and
 * a selection or a tool change does not. One save runs at a time: a call while
 * one runs makes it run once more when it ends.
 *
 * A save takes the history position before its first request, readies the
 * manifest with `EditSession.prepareSave`, writes with `saveToService`, then
 * marks that position saved and hands what it sent to
 * `EditSession.layoutSaved`. An edit made while the requests were in flight
 * stays unsaved. A refused or failed save marks nothing.
 *
 * An archive the first save creates is not saved while `settingsOpen` says
 * the settings dialog is open, or while its layout's metadata is incomplete.
 *
 * `listener` is called with each save's outcome. After a 412 nothing saves.
 */
export class ServiceSave {
  private readonly _session: EditSession;
  private readonly _files: ServiceFiles;
  private readonly _listener: (outcome: SaveOutcome) => void;
  private readonly _settingsOpen: () => boolean;
  private readonly _unsubscribe: () => void;
  /** The history position the autosave last saw, so a change that is not an edit does not restart it. */
  private _seenPosition: number;
  /** The autosave waiting for its 10 s, or `null`. */
  private _autosave: ReturnType<typeof setTimeout> | null = null;
  /** The save running, or `null`. */
  private _running: Promise<void> | null = null;
  /** Whether a save was asked for while one ran, so it runs again after. */
  private _saveAgain = false;
  /** Whether saving has ended: on {@link stop}, or after a 412. */
  private _stopped = false;

  constructor(
    session: EditSession,
    files: ServiceFiles,
    listener: (outcome: SaveOutcome) => void,
    settingsOpen: () => boolean
  ) {
    this._session = session;
    this._files = files;
    this._listener = listener;
    this._settingsOpen = settingsOpen;
    this._seenPosition = session.history.position;
    this._unsubscribe = session.subscribe(() => this._onChange());
  }

  /** Whether the archive takes writes. */
  private get _writable(): boolean {
    return Boolean(this._files.etag || this._files.creating);
  }

  /** After every session change: start the autosave over where the change was an edit. */
  private _onChange() {
    const position = this._session.history.position;
    if (position === this._seenPosition) return;
    this._seenPosition = position;
    if (!this._writable || this._stopped) return;
    this._clearAutosave();
    this._autosave = setTimeout(() => void this.saveNow(), AUTOSAVE_MS);
  }

  private _clearAutosave() {
    if (this._autosave !== null) clearTimeout(this._autosave);
    this._autosave = null;
  }

  /**
   * Saves now, where there is something to save, and resolves when the save
   * is done. A call while a save runs makes that save run once more when it
   * ends, and resolves at once.
   */
  async saveNow(): Promise<void> {
    this._clearAutosave();
    if (!this._writable || this._stopped || !this._session.history.isDirty) return;
    if (
      this._files.creating &&
      (this._settingsOpen() || missingLayoutMetadata(this._session.archive.getManifest()).length > 0)
    ) {
      return;
    }
    if (this._running) {
      this._saveAgain = true;
      return;
    }
    this._running = this._save();
    try {
      await this._running;
    } finally {
      this._running = null;
    }
    if (!this._saveAgain) return;
    this._saveAgain = false;
    await this.saveNow();
  }

  /**
   * Saves, once a save running has ended, and resolves to whether the archive
   * may be left: false after a 412, or where an edit did not reach the service.
   */
  async leave(): Promise<boolean> {
    while (this._running) await this._running;
    await this.saveNow();
    return !this._stopped && !this._session.history.isDirty;
  }

  /** Ends saving: clears the autosave, and nothing saves after. A save running goes on and tells its outcome. */
  stop() {
    this._stopped = true;
    this._clearAutosave();
    this._unsubscribe();
  }

  // Saving does not validate calibration: calibration is a list of points that
  // legitimately starts empty, and "uncalibrated" is a state the format
  // expresses rather than an error to refuse a save over. The editor reports
  // DPT instead. See SPEC.md § Reference points.
  /** One save, told to the listener. */
  private async _save() {
    const session = this._session;
    const position = session.history.position;
    const creating = this._files.creating;
    try {
      const sent = session.prepareSave();
      const outcome = await saveToService(session.archive);
      if (outcome.kind === 'stale') {
        this.stop();
        this._listener({ kind: 'stale', creating });
        return;
      }
      if (outcome.kind === 'refused') {
        this._listener(outcome);
        return;
      }

      // Saving marks the position rather than clearing the stack: what was
      // written is unaffected by anything undone afterwards, so undoing past a
      // save stays legitimate. The marker is what `isDirty` is measured from.
      session.history.markSaved(position);
      session.layoutSaved(sent);
      this._listener({ kind: 'saved' });
    } catch (error) {
      this._listener({ kind: 'failed', error });
    }
  }
}

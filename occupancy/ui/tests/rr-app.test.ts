import { Blob as NodeBlob } from 'node:buffer';
import { describe, it, expect, vi, beforeEach, afterEach, onTestFinished } from 'vitest';
import { fixture, fixtureCleanup, html } from '@open-wc/testing';
import '../src/rr-app.js';
import { RRApp } from '../src/rr-app.js';
import { MANIFEST_VERSION, R49Archive, getDPT, type ManifestData } from '@rails49/r49';
import { archiveOf as fixtureArchive } from './archiveFixture.js';
import { jsonBytes, serveArchive, textOf, type CorpusOptions, type StandIn } from './serviceStandIn.js';
import { CLASSIFIER_TAG, COMMIT, DETECTOR_TAG, MAIN_COMMIT, corpusOptions } from './corpusFixture.js';
import type { RRCorpusList } from '../src/rr-corpus-list.js';
import type { RRStatisticsTable } from '../src/rr-statistics-table.js';
import type { RRFindingsQueue } from '../src/rr-findings-queue.js';
import type { NotifyDetail } from '../src/rr-editor-view.js';
import { NEW_ARCHIVE_MESSAGE } from '../src/editSession.js';
import type { EditHistory } from '../src/history.js';
import type { ServiceFiles } from '../src/serviceArchive.js';
import { FRAME_BYTES, multipartAnswer, useNodeFileGlobals } from './liveFixture.js';
import { jpeg } from './jpegFixture.js';
import type { LookCommand, LookDialog, LookView } from '@rails49/look';
import { press as pressCommand } from '@rails49/look/testing';
import {
  AUTOSAVE_MS,
  NO_FRAME_MESSAGE,
  NO_RAILROAD_MESSAGE,
  NO_SERVICE_MESSAGE,
} from '../src/rr-app.js';
import type { RRSettingsDialog } from '../src/rr-settings-dialog.js';
import type SlIcon from '@shoelace-style/shoelace/dist/components/icon/icon.js';

// The service check at page start never answers here, so a test that opens an
// archive itself is the only one that opens one. The service's own tests below
// stand a service in.
global.fetch = vi.fn(() => new Promise<Response>(() => {})) as unknown as typeof fetch;

/** The text of each reading on the band. */
const readings = (el: RRApp) =>
  [...el.renderRoot.querySelectorAll('look-reading')].map(r => r.textContent!.trim());

describe('rr-app', () => {
  let archive: R49Archive;

  /** A version 5 manifest whose reference image is `frame1.jpg`. */
  const testManifest = (): ManifestData => ({
    version: MANIFEST_VERSION,
    id: 'archive',
    layout: { name: 'Test', scale: 'N', calibration: { points: [] } },
    camera: { resolution: { width: 1920, height: 1080 } },
    reference: 'frame1.jpg',
  });

  beforeEach(async () => {
    archive = await fixtureArchive({ manifest: testManifest(), images: ['frame1.jpg'] });
    vi.spyOn(window, 'alert').mockImplementation(() => {});
  });

  // `fixture` does not tear down on its own under vitest, and `rr-app` listens
  // on `window`: a mounted-and-forgotten app from an earlier test answers the
  // `beforeunload` a later one dispatches.
  afterEach(fixtureCleanup);

  it('is defined', () => {
    const el = document.createElement('rr-app');
    expect(el).to.be.instanceOf(RRApp);
  });

  it("holds Live, Setup and Label in the rail's view group before any findings file is served (#448, #458, #463, #1873)", async () => {
    const el = await fixture<RRApp>(html`<rr-app></rr-app>`);
    const views = [...el.renderRoot.querySelectorAll<LookView>('look-rail look-view')];
    expect(views.map(view => view.label)).toEqual(['Live', 'Setup', 'Label']);
  });

  it('keeps a toast inside the app, so removing the app removes it (#376)', async () => {
    const el = await fixture<RRApp>(html`<rr-app></rr-app>`);
    void (el as unknown as { _notify(message: string): Promise<void> })._notify('Saved');

    fixtureCleanup();

    expect(document.body.querySelector('sl-alert')).toBeNull();
  });

  it('toasts a notice the editor sends up, kept until closed', async () => {
    // The editor states its refusals but owns no place to put them; toasts
    // live here. A refusal is a warning, never a danger — nothing failed.
    const el = await fixture<RRApp>(html`<rr-app></rr-app>`);
    (el as any)._open(archive);
    await el.updateComplete;
    const notify = vi.spyOn(el as any, '_notify').mockImplementation(() => {});

    el.renderRoot.querySelector('rr-editor-view')!.dispatchEvent(
      new CustomEvent<NotifyDetail>('rr-notify', {
        detail: { message: 'That pixel is already inside a labeled car' },
        bubbles: true,
        composed: true,
      })
    );

    expect(notify).toHaveBeenCalledWith(
      'That pixel is already inside a labeled car',
      'warning',
      'exclamation-triangle',
      Infinity
    );
  });

  describe('toasts show their message as text (#264)', () => {
    const MARKUP = '<img src=x onerror=alert(1)>';

    /** The alerts the app built, each where it was appended: `setup.ts` stubs `toast()`. */
    async function mountWithToasts() {
      const el = await fixture<RRApp>(html`<rr-app></rr-app>`);
      return { el, alerts: () => [...el.renderRoot.querySelectorAll('sl-alert')] };
    }

    it('shows a notice from a child as literal text', async () => {
      const { el, alerts } = await mountWithToasts();
      (el as any)._open(archive);
      await el.updateComplete;

      el.renderRoot.querySelector('rr-editor-view')!.dispatchEvent(
        new CustomEvent<NotifyDetail>('rr-notify', {
          detail: { message: MARKUP },
          bubbles: true,
          composed: true,
        })
      );

      const [alert] = alerts();
      expect(alert.textContent!.trim()).toBe(MARKUP);
      expect(alert.querySelector('img')).toBeNull();
      expect(alert.variant).toBe('warning');
      expect(alert.closable).toBe(true);
      expect(alert.duration).toBe(Infinity);
      expect(alert.querySelector<SlIcon>('sl-icon[slot="icon"]')!.name).toBe('exclamation-triangle');
    });
  });

  describe('undo and redo', () => {
    /** An app on an archive of two images, showing the first, with a car placed on the second. */
    async function mountWithEdit() {
      archive = await fixtureArchive({ manifest: testManifest(), images: ['frame1.jpg', 'images/img2.jpg'] });
      const el = await fixture<RRApp>(html`<rr-app></rr-app>`);
      (el as any)._viewMode = 'label';
      (el as any)._open(archive);
      const history = (el as any)._session.history as EditHistory;
      await history.record('place car', { kind: 'image', filename: 'images/img2.jpg' }, () => {
        archive.getImages()[1].labels = [
          {
            id: 'car-a',
            class: 'stock',
            provenance: 'human',
            p0: { x: 10, y: 10 },
            p1: { x: 200, y: 10 },
          },
        ];
      });
      el.requestUpdate();
      await el.updateComplete;
      const view = el.renderRoot.querySelector('rr-editor-view')!;
      await view.updateComplete;
      return { el, history, view };
    }

    const selectedIndex = (view: Element) =>
      view.shadowRoot!.querySelector('rr-thumbnail-bar')!.selectedIndex;

    it('shows the image an undo changed', async () => {
      const { el, history, view } = await mountWithEdit();

      await (el as any)._undo();
      await view.updateComplete;

      expect(archive.getImages()[1].labels).toEqual([]);
      expect(history.canRedo).toBe(true);
      expect(selectedIndex(view)).toBe(1);
    });

    it('highlights what a redo brought back', async () => {
      const { el, view } = await mountWithEdit();
      await (el as any)._undo();
      view.shadowRoot!.querySelector('rr-thumbnail-bar')!.dispatchEvent(
        new CustomEvent('rr-image-select', { detail: { index: 0 }, bubbles: true, composed: true })
      );

      await (el as any)._redo();
      await view.updateComplete;

      expect(selectedIndex(view)).toBe(1);
      expect(view.shadowRoot!.querySelector('rr-viewer')!.highlight).toEqual({
        cars: ['car-a'],
        sensors: [],
        calibration: [],
        trackClicks: [],
      });
    });
  });

  describe('settings edits', () => {
    /** An app on a calibrated archive, showing the editor. */
    async function mountCalibrated() {
      archive.getManifest().layout.calibration.points = [
        { px: { x: 0, y: 0 }, world: { x: 0, y: 0, z: 0 } },
        { px: { x: 100, y: 0 }, world: { x: 10, y: 0, z: 0 } },
      ];
      const el = await fixture<RRApp>(html`<rr-app></rr-app>`);
      (el as any)._open(archive);
      await el.updateComplete;
      const view = el.renderRoot.querySelector('rr-editor-view')!;
      await view.updateComplete;
      return { el, view };
    }

    /** The DPT the editor hands its viewer, to one decimal, or null. */
    const viewerDpt = (view: Element) =>
      view.shadowRoot!.querySelector('rr-viewer')!.dpt?.toFixed(1) ?? null;

    it('re-renders the editor after a scale edit, so its DPT follows', async () => {
      const { el, view } = await mountCalibrated();
      expect(viewerDpt(view)).toBe('89.7');

      el.renderRoot.querySelector('rr-settings-dialog')!.dispatchEvent(
        new CustomEvent('rr-layout-change', { detail: { layout: { scale: 'HO' } } })
      );
      await new Promise(resolve => setTimeout(resolve, 0));
      await view.updateComplete;

      expect(archive.getManifest().layout.scale).toBe('HO');
      expect(viewerDpt(view)).toBe(getDPT(archive.getManifest())!.toFixed(1));
      expect(viewerDpt(view)).not.toBe('89.7');
    });

    it('re-renders the editor after a camera-height edit', async () => {
      // Points above the reference plane resolve DPT only once a camera height is known.
      const { el, view } = await mountCalibrated();
      for (const point of archive.getManifest().layout.calibration.points) point.world.z = 10;
      view.requestUpdate();
      await view.updateComplete;
      expect(viewerDpt(view)).toBeNull();

      el.renderRoot.querySelector('rr-settings-dialog')!.dispatchEvent(
        new CustomEvent('rr-camera-height-change', { detail: { camera_height_mm: 1000 } })
      );
      await new Promise(resolve => setTimeout(resolve, 0));
      await view.updateComplete;

      expect(archive.getManifest().layout.calibration.camera_height_mm).toBe(1000);
      expect(viewerDpt(view)).toBe(getDPT(archive.getManifest())!.toFixed(1));
    });
  });

  // These prove the listener is registered and reads `isDirty`, and nothing
  // more. No browser here renders a leave-site dialog: jsdom dispatches the
  // event and records `defaultPrevented`.
  describe('the guard on closing the tab (#49)', () => {
    /** An app whose history has one unsaved edit on it. */
    async function mountDirty() {
      const el = await fixture<RRApp>(html`<rr-app></rr-app>`);
      (el as any)._viewMode = 'label';
      (el as any)._open(archive);
      const history = (el as any)._session.history as EditHistory;
      await history.record('rename layout', { kind: 'layout' }, () => {
        archive.getManifest().layout.name = 'Renamed';
      });
      return { el, history };
    }

    function fireBeforeUnload(): Event {
      const event = new Event('beforeunload', { cancelable: true });
      window.dispatchEvent(event);
      return event;
    }

    it('cancels the unload while there are unsaved changes', async () => {
      const { history } = await mountDirty();
      expect(history.isDirty).toBe(true);

      expect(fireBeforeUnload().defaultPrevented).toBe(true);
    });

    it('lets a clean session close silently', async () => {
      const el = await fixture<RRApp>(html`<rr-app></rr-app>`);
      (el as any)._open(archive);

      expect(fireBeforeUnload().defaultPrevented).toBe(false);
    });

    // The registration is permanent and the predicate checked at fire time, so
    // a detached `rr-app` left listening would cancel every unload forever —
    // a regression nothing else in the suite would catch.
    it('stops guarding once disconnected', async () => {
      const { el } = await mountDirty();
      el.remove();

      expect(fireBeforeUnload().defaultPrevented).toBe(false);
    });
  });

  describe('Cmd/Ctrl+S (#326)', () => {
    async function mount() {
      const el = await fixture<RRApp>(html`<rr-app></rr-app>`);
      (el as any)._open(archive);
      const save = vi.spyOn(el as any, '_saveNow').mockResolvedValue(undefined);
      return { el, save };
    }

    function press(init: KeyboardEventInit, target: EventTarget = window): KeyboardEvent {
      const event = new KeyboardEvent('keydown', {
        key: 's', bubbles: true, composed: true, cancelable: true, ...init,
      });
      target.dispatchEvent(event);
      return event;
    }

    it('saves on Cmd+S and Ctrl+S, in place of the browser', async () => {
      const { save } = await mount();
      expect(press({ metaKey: true }).defaultPrevented).toBe(true);
      expect(press({ ctrlKey: true }).defaultPrevented).toBe(true);
      expect(save).toHaveBeenCalledTimes(2);
    });

    it('saves on Cmd+Shift+S too', async () => {
      const { save } = await mount();
      expect(press({ key: 'S', metaKey: true, shiftKey: true }).defaultPrevented).toBe(true);
      expect(save).toHaveBeenCalledTimes(1);
    });

    it('saves while a field has focus', async () => {
      const { save } = await mount();
      const input = document.createElement('input');
      document.body.append(input);
      onTestFinished(() => input.remove());
      press({ metaKey: true }, input);
      expect(save).toHaveBeenCalledTimes(1);
    });

    it('saves nothing from inside an open dialog, and still cancels the browser', async () => {
      const { save } = await mount();
      const dialog = document.createElement('dialog');
      dialog.setAttribute('open', '');
      const input = document.createElement('input');
      dialog.append(input);
      document.body.append(dialog);
      onTestFinished(() => dialog.remove());
      expect(press({ metaKey: true }, input).defaultPrevented).toBe(true);
      expect(save).not.toHaveBeenCalled();
    });

    it('ignores a key repeat', async () => {
      const { save } = await mount();
      expect(press({ metaKey: true, repeat: true }).defaultPrevented).toBe(true);
      expect(save).not.toHaveBeenCalled();
    });

    // The save branch runs before the field check, so undo must still leave
    // a field's own Cmd+Z alone.
    it('still leaves Cmd+Z in a field to the field', async () => {
      const { el } = await mount();
      const undo = vi.spyOn(el as any, '_undo');
      const input = document.createElement('input');
      document.body.append(input);
      onTestFinished(() => input.remove());
      expect(press({ key: 'z', metaKey: true }, input).defaultPrevented).toBe(false);
      expect(undo).not.toHaveBeenCalled();
    });

    it('leaves the key to the browser with no archive open', async () => {
      await fixture<RRApp>(html`<rr-app></rr-app>`);
      expect(press({ metaKey: true }).defaultPrevented).toBe(false);
    });

    it('leaves the key to the browser outside the editor view', async () => {
      const { el, save } = await mount();
      (el as any)._viewMode = 'live';
      expect(press({ metaKey: true }).defaultPrevented).toBe(false);
      expect(save).not.toHaveBeenCalled();
    });
  });

  describe('the occupancy service on this origin (#331, #333)', () => {
    const originalFetch = global.fetch;
    // jsdom has no EventSource. The live view opens the service's stream; these
    // tests never connect it.
    beforeEach(() => {
      vi.stubGlobal(
        'EventSource',
        class {
          close() {}
        }
      );
    });
    afterEach(() => {
      // Remove the views first, so none is still opening the service when the
      // stub goes.
      fixtureCleanup();
      global.fetch = originalFetch;
      vi.unstubAllGlobals();
    });

    /** The manifest the service serves, whose reference image is `ref.jpg`. */
    let served: ManifestData;
    /** The images under `images/` the service serves besides the reference image. */
    let servedImages: string[];
    beforeEach(() => {
      served = {
        version: MANIFEST_VERSION,
        id: 'archive',
        layout: { name: 'Served', scale: 'N', calibration: { points: [] } },
        camera: { resolution: { width: 640, height: 480 } },
        reference: 'ref.jpg',
      };
      servedImages = [];
    });

    /** The copy of the corpus the service keeps, or none (#463). */
    let corpus: CorpusOptions | undefined;
    beforeEach(() => {
      corpus = undefined;
    });

    /** Every request the page made, as `<METHOD> <path>`, in order. */
    let seen: string[];
    /** The service's archive routes, as `LIVE.md` gives them. */
    let standIn: StandIn;
    /** The stand-in's own `fetch`, under the stub a test puts in front of it. */
    let standInFetch: typeof fetch;

    /**
     * How the stand-in answers `POST /live/align`, given the body it was sent.
     * By default it sends the body back, as a service with nothing to measure
     * against does (#410).
     */
    let align: (body: Blob) => Response;
    beforeEach(() => {
      align = body => new Response(body, { headers: { 'content-type': 'image/jpeg' } });
    });

    /** What a test answers a request with in place of the stand-in, or undefined to leave it to the stand-in. */
    type Answer = (key: string, init?: RequestInit) => Response | Error | undefined | Promise<Response | undefined>;

    /**
     * Serve `files`, or no archive where it is undefined, through the stand-in,
     * with `answer` first in line, and every `latest` from `latest`.
     *
     * By default `latest` is held open: what most of these tests are about is
     * whether the page found a service and what it opened, not what it does
     * with its frames.
     */
    function standInFor(
      files: Map<string, Uint8Array> | undefined,
      answer: Answer = () => undefined,
      latest: () => Promise<Response> = () => new Promise<Response>(() => {}),
      railroad?: string
    ) {
      seen = [];
      standIn = serveArchive(files, { ...(railroad === undefined ? {} : { railroad }), corpus });
      standInFetch = globalThis.fetch;
      vi.stubGlobal(
        'fetch',
        vi.fn(async (url: string, init?: RequestInit) => {
          const key = `${init?.method ?? 'GET'} ${new URL(String(url), window.location.href).pathname}`;
          seen.push(key);
          if (key === 'POST /live/align') return align(init!.body as Blob);
          const canned = await answer(key, init);
          if (canned instanceof Error) throw canned;
          if (canned) return canned;
          if (String(url).includes('/latest')) return await latest();
          if (
            String(url).includes('/archive') ||
            String(url).includes('/live/corpus/') ||
            String(url).endsWith('/live/reference')
          ) {
            return await standInFetch(url, init);
          }
          return new Promise<Response>(() => {});
        })
      );
    }

    /** The served archive's files: the manifest, the reference image and each of {@link servedImages}. */
    function servedFiles(): Map<string, Uint8Array> {
      return new Map([
        ['manifest.json', jsonBytes(served)],
        ['ref.jpg', new Uint8Array([1, 2, 3])],
        ...servedImages.map(name => [name, new Uint8Array([4, 5, 6])] as [string, Uint8Array]),
      ]);
    }

    /**
     * The served archive, with `manifest` answering each read of the manifest
     * where given, and `write` each write where it answers one.
     */
    function serve(
      manifest?: () => Response | Error,
      write: (key: string) => Response | undefined | Promise<Response | undefined> = () => undefined
    ) {
      standInFor(servedFiles(), key => {
        if (manifest && key === 'GET /live/archive/manifest.json') return manifest();
        if (!key.startsWith('GET ')) return write(key);
        return undefined;
      });
    }

    const jsonManifest = (etag?: string) =>
      new Response(JSON.stringify(served), {
        headers: { 'content-type': 'application/json', ...(etag === undefined ? {} : { etag }) },
      });

    /** A service serving a writable archive. */
    const writable = () => serve();

    /**
     * Mount, let the check settle, and hand back the app and its toasts. The
     * page opens in Live where it finds a service; `view` is the view a test
     * starts in once the check has answered.
     */
    async function mounted(view = 'setup') {
      const el = await fixture<RRApp>(html`<rr-app></rr-app>`);
      const notify = vi.spyOn(el as unknown as { _notify: () => void }, '_notify');
      const app = el as unknown as { _viewMode: string; _service: unknown; _noService: boolean };
      await vi.waitFor(() => expect(app._service !== null || app._noService).toBe(true));
      app._viewMode = view;
      await new Promise(resolve => setTimeout(resolve, 0));
      await el.updateComplete;
      return { el, notify };
    }

    const liveSources = (el: RRApp) => {
      (el as unknown as { _viewMode: string })._viewMode = 'live';
      return el.updateComplete.then(() => el.shadowRoot!.querySelector('rr-live-view'));
    };

    const files = (el: RRApp) => (el as unknown as { _files: ServiceFiles | null })._files;
    const session = (el: RRApp) =>
      (el as unknown as { _session: { history: EditHistory; archive: R49Archive; editLayout(l: unknown): Promise<void> } | null })._session;
    const save = (el: RRApp) => (el as unknown as { _save(): Promise<void> })._save();

    it('hands a service it found to the live view, as both of its sources', async () => {
      writable();
      const { el } = await mounted();

      const view = (await liveSources(el))!;
      expect(view.sources).to.not.be.null;
      // One object answers a frame and that frame's L1 together, so it is both.
      expect(view.sources!.frames).toBe(view.sources!.results);
    });

    it('opens in Live once it finds a service, and the live view reads it (#1873)', async () => {
      const streams: string[] = [];
      vi.stubGlobal(
        'EventSource',
        class {
          constructor(url: string) {
            streams.push(url);
          }
          close() {}
        }
      );
      writable();
      const el = await fixture<RRApp>(html`<rr-app></rr-app>`);

      await vi.waitFor(() => expect(streams).toEqual(['/live/events']));
      await el.updateComplete;
      expect(el.renderRoot.querySelector<LookView>('look-view[current]')!.label).toBe('Live');
      expect(el.shadowRoot!.querySelector('rr-editor-view')).to.be.null;
    });

    // Pressing the view that is current fires nothing, so Setup is chosen
    // after another view.
    for (const [names, label] of [
      [['label'], 'Label'],
      [['label', 'setup'], 'Setup'],
    ] as const) {
      it(`stays in ${label} where it was chosen before the check answered (#1873)`, async () => {
        let answer!: () => void;
        const held = new Promise<void>(resolve => (answer = resolve));
        let first = true;
        standInFor(servedFiles(), async key => {
          if (key !== 'GET /live/archive/manifest.json' || !first) return undefined;
          first = false;
          await held;
          return undefined;
        });
        const el = await fixture<RRApp>(html`<rr-app></rr-app>`);

        for (const name of names) {
          pressCommand(el.renderRoot.querySelector<LookView>(`look-view[name="${name}"]`)!);
          await el.updateComplete;
        }
        answer();
        await vi.waitFor(() => expect(session(el)).to.not.be.null);
        await el.updateComplete;

        expect(el.renderRoot.querySelector<LookView>('look-view[current]')!.label).toBe(label);
      });
    }

    it('opens the archive the service serves, writable, and says so', async () => {
      writable();
      const { el, notify } = await mounted();

      expect(session(el)).to.not.be.null;
      expect(files(el)!.etag).toBe(standIn.etag());
      expect(files(el)!.creating).toBe(false);
      expect(session(el)!.archive.getImages().map(image => image.filename)).toEqual(['ref.jpg']);
      expect(notify).toHaveBeenCalledWith(
        expect.stringContaining('occupancy service'),
        'success',
        'file-earmark-check'
      );
      // The band says where a save goes, as it does for a bound file.
      expect(readings(el)).toContain('occupancy service');
    });

    // A service that cannot write its archive serves the manifest and no
    // version to write against.
    it('opens an archive with no ETag read-only', async () => {
      serve(() => jsonManifest());
      const { el } = await mounted();

      expect(session(el)).to.not.be.null;
      expect(files(el)!.etag).toBeNull();
      // Nothing writable is named in the band.
      expect(readings(el)).not.toContain('occupancy service');
    });

    // The version is read from the answer the check already has, and the load
    // reads the manifest again. A save landing between the two leaves this page
    // holding the older version — and its own save refused, rather than
    // overwriting work it never saw. The live view, which the page opens in,
    // reads it a third time.
    it('reads the ETag before it loads the manifest', async () => {
      const etags = ['"v1"', '"v2"'];
      serve(() => jsonManifest(etags.shift() ?? '"v3"'));
      const { el } = await mounted();

      expect(seen.filter(call => call.includes('manifest.json'))).toEqual([
        'GET /live/archive/manifest.json',
        'GET /live/archive/manifest.json',
        'GET /live/archive/manifest.json',
      ]);
      expect(seen.indexOf('GET /live/archive/')).toBeGreaterThan(0);
      expect(files(el)!.etag).toBe('"v1"');
    });

    const noService: [string, () => Response | Error][] = [
      // A static host answers every unknown path with its own HTML, so
      // `response.ok` alone would find a service there.
      ['a 200 text/html answer', () => new Response('<!doctype html>', { headers: { 'content-type': 'text/html' } })],
      ['a 404', () => new Response('nope', { status: 404, headers: { 'content-type': 'application/json' } })],
      ['a request that failed', () => new TypeError('Failed to fetch')],
    ];

    for (const [what, answer] of noService) {
      it(`finds no service in ${what}, says so, and shows no editor`, async () => {
        serve(answer);
        const { el } = await mounted();

        expect(session(el)).to.be.null;
        expect(el.shadowRoot!.querySelector('.no-service')!.textContent!.trim()).toBe(NO_SERVICE_MESSAGE);
        expect(el.shadowRoot!.querySelector('rr-editor-view')).toBeNull();
        expect(el.shadowRoot!.querySelector('rr-live-view')).toBeNull();
        expect(el.shadowRoot!.querySelector('look-rail')).toBeNull();
        expect(el.shadowRoot!.querySelector('look-gear')).toBeNull();
      });
    }

    // Found, so the live view watches it; the archive did not load, and that
    // is a failed load like any other.
    it('toasts a manifest that will not load the way it toasts any failed load', async () => {
      let first = true;
      serve(() => {
        if (first) {
          first = false;
          return jsonManifest('"v1"');
        }
        return new Response('{"version": 3}', { headers: { 'content-type': 'application/json' } });
      });
      vi.spyOn(console, 'error').mockImplementation(() => {});
      const { el, notify } = await mounted();

      expect(session(el)).to.be.null;
      expect(notify).toHaveBeenCalledWith(
        expect.stringContaining('Load failed'),
        'danger',
        'exclamation-octagon'
      );
      expect((await liveSources(el))!.sources).to.not.be.null;
    });

    const command = (el: RRApp, id: string) =>
      el.shadowRoot!.querySelector<LookCommand>(`#${id}`);
    const groups = (el: RRApp) =>
      [...el.shadowRoot!.querySelectorAll('look-rail look-group')].map(g => g.getAttribute('label'));
    const editor = (el: RRApp) => el.shadowRoot!.querySelector('rr-editor-view')!;

    // The page holds only the service's archive (#381), and no command opens,
    // saves or downloads an archive file.
    it('has no File group', async () => {
      writable();
      const { el } = await mounted();

      for (const id of ['file-new', 'file-open', 'file-save', 'file-download']) {
        expect(command(el, id), id).toBeNull();
      }
      expect(groups(el)).toEqual(['History', 'Tools', 'Reference']);
      expect(editor(el).readOnly).toBe(false);
    });

    // A service with no `ETag` serves the archive and takes no writes.
    describe('read-only', () => {
      it('turns editing off and leaves the views', async () => {
        serve(() => jsonManifest());
        const { el } = await mounted();

        expect(editor(el).readOnly).toBe(true);
        expect(groups(el)).toEqual([]);
      });

      it('takes no settings edit, and says why', async () => {
        serve(() => jsonManifest());
        const { el, notify } = await mounted();

        await (el as unknown as { _onLayoutChange(e: unknown): Promise<void> })._onLayoutChange(
          new CustomEvent('rr-layout-change', { detail: { layout: { name: 'Renamed', scale: 'N' } } })
        );

        expect(session(el)!.archive.getManifest().layout.name).toBe('Served');
        expect(session(el)!.history.isDirty).toBe(false);
        expect(notify).toHaveBeenCalledWith(
          'This occupancy service does not accept changes.',
          'warning',
          'exclamation-triangle',
          Infinity
        );
      });
    });

    // Autosave (#381): 10 s after the last edit, and at once on a switch
    // between the editor and the live view or when the tab is hidden.
    describe('autosave', () => {
      const puts = () => seen.filter(call => call === 'PUT /live/archive/manifest.json');

      afterEach(() => {
        vi.useRealTimers();
        Object.defineProperty(document, 'visibilityState', { value: 'visible', configurable: true });
      });

      it('saves 10 s after the last edit, quietly', async () => {
        writable();
        const { el, notify } = await mounted();
        vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });

        await session(el)!.editLayout({ name: 'One', scale: 'N' });
        await vi.advanceTimersByTimeAsync(AUTOSAVE_MS - 1000);
        await session(el)!.editLayout({ name: 'Two', scale: 'N' });
        await vi.advanceTimersByTimeAsync(AUTOSAVE_MS - 1);
        expect(puts()).toHaveLength(0);

        await vi.advanceTimersByTimeAsync(1);
        await vi.waitFor(() => expect(session(el)!.history.isDirty).toBe(false));
        expect(puts()).toHaveLength(1);
        expect(notify).not.toHaveBeenCalledWith('Saved to the occupancy service', 'success', 'floppy');
      });

      it('saves what an undo restored', async () => {
        writable();
        const { el } = await mounted();
        await session(el)!.editLayout({ name: 'One', scale: 'N' });
        await save(el);
        vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });

        await (session(el) as unknown as { undo(): Promise<void> }).undo();
        await vi.advanceTimersByTimeAsync(AUTOSAVE_MS);

        await vi.waitFor(() => expect(puts()).toHaveLength(2));
      });

      it('saves at once on a switch to the live view', async () => {
        writable();
        const { el } = await mounted();
        await session(el)!.editLayout({ name: 'One', scale: 'N' });

        el.shadowRoot!.querySelector('look-rail')!.dispatchEvent(
          new CustomEvent('look-view', { detail: { name: 'live' } })
        );

        await vi.waitFor(() => expect(puts()).toHaveLength(1));
      });

      it('saves at once when the settings dialog closes', async () => {
        writable();
        const { el } = await mounted();
        await session(el)!.editLayout({ name: 'One', scale: 'N' });

        el.shadowRoot!.querySelector('rr-settings-dialog')!.dispatchEvent(
          new CustomEvent('rr-settings-close', { bubbles: true, composed: true })
        );

        await vi.waitFor(() => expect(puts()).toHaveLength(1));
      });

      it('saves at once when the tab is hidden', async () => {
        writable();
        const { el } = await mounted();
        await session(el)!.editLayout({ name: 'One', scale: 'N' });

        Object.defineProperty(document, 'visibilityState', { value: 'hidden', configurable: true });
        document.dispatchEvent(new Event('visibilitychange'));

        await vi.waitFor(() => expect(puts()).toHaveLength(1));
      });

      it('still asks before the tab closes on an unsaved edit', async () => {
        writable();
        const { el } = await mounted();
        await session(el)!.editLayout({ name: 'One', scale: 'N' });

        const event = new Event('beforeunload', { cancelable: true });
        window.dispatchEvent(event);

        expect(event.defaultPrevented).toBe(true);
      });
    });

    // A 412: the archive changed on another page (#381).
    describe('a refused save', () => {
      afterEach(() => vi.useRealTimers());

      it('says the archive changed on another page, and reloads without asking', async () => {
        serve(() => jsonManifest('"v1"'), () => new Response(null, { status: 412 }));
        const { el, notify } = await mounted();
        const reload = vi
          .spyOn(el as unknown as { _reload(): void }, '_reload')
          .mockImplementation(() => {});
        await session(el)!.editLayout({ name: 'Renamed', scale: 'N' });
        vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });

        await save(el);

        expect(notify).toHaveBeenCalledWith(
          expect.stringContaining('changed on another page'),
          'danger',
          'exclamation-diamond',
          Infinity
        );
        expect(notify).not.toHaveBeenCalledWith(expect.stringMatching(/Save As/), expect.anything(), expect.anything(), expect.anything());
        await vi.advanceTimersByTimeAsync(5000);
        expect(reload).toHaveBeenCalledTimes(1);

        // The edits are lost on purpose, so the browser does not ask.
        const event = new Event('beforeunload', { cancelable: true });
        window.dispatchEvent(event);
        expect(event.defaultPrevented).toBe(false);
      });
    });

    // A service with no archive (#382): the page makes a fresh one from the
    // service's camera, and the first save creates it there.
    describe('no archive', () => {
      const fileGlobals = useNodeFileGlobals();
      beforeEach(() => {
        fileGlobals.install();
        // jsdom has no decoder; this stands for the size of the service's frames.
        vi.stubGlobal('createImageBitmap', vi.fn(async () => ({ width: 1280, height: 720, close() {} })));
      });
      afterEach(() => {
        fileGlobals.restore();
        vi.useRealTimers();
        Object.defineProperty(document, 'visibilityState', { value: 'visible', configurable: true });
      });

      /**
       * A service with no archive, whose 404 carries `body` until a create
       * lands, and each `latest` with a frame unless `frame` is false. The
       * manifest's create (`If-None-Match: *`) is answered by `create`, which
       * may pass it on to the stand-in.
       */
      function serveNone(
        body: Record<string, unknown>,
        { create = forward => forward(), frame = true }:
          { create?: (forward: () => Promise<Response>) => Promise<Response>; frame?: boolean } = {}
      ) {
        let frameIds = 0;
        standInFor(
          undefined,
          async (key, init) => {
            if (key === 'GET /live/archive/manifest.json' && standIn.files.size === 0) {
              return new Response(JSON.stringify(body), {
                status: 404,
                headers: { 'content-type': 'application/json' },
              });
            }
            const headers = (init?.headers ?? {}) as Record<string, string>;
            if (key === 'PUT /live/archive/manifest.json' && headers['If-None-Match'] === '*') {
              return await create(() => standInFetch('/live/archive/manifest.json', init));
            }
            return undefined;
          },
          async () => {
            await new Promise(resolve => setTimeout(resolve, 5));
            return frame
              ? multipartAnswer({ version: 1, frame_id: `f-${++frameIds}`, captured_at: '2026-11-12T10:00:00Z', l1: {} })
              : multipartAnswer({ version: 1, frame_id: null, captured_at: null, l1: {} }, null);
          }
        );
      }

      const named = (railroad?: string | null) =>
        serveNone({ error: 'archive/none', ...(railroad === undefined ? {} : { railroad }) });

      const settings = (el: RRApp) => el.shadowRoot!.querySelector('rr-settings-dialog') as RRSettingsDialog;
      const manifestOf = (el: RRApp) => session(el)!.archive.getManifest();
      const writes = () => seen.filter(call => !call.startsWith('GET ') && !call.startsWith('POST '));
      /** The manifest on the service, once the create landed. */
      const created = () => JSON.parse(textOf(standIn.files.get('manifest.json')!)) as ManifestData;

      /** Mounted, with the fresh archive open. */
      async function opened() {
        const mount = await mounted();
        await vi.waitFor(() => expect(session(mount.el)).to.not.be.null);
        await mount.el.updateComplete;
        return mount;
      }

      /** The settings dialog's camera height, as the person types it. */
      async function enterHeight(el: RRApp, mm = 1150) {
        settings(el).dispatchEvent(
          new CustomEvent('rr-camera-height-change', { detail: { camera_height_mm: mm } })
        );
        await vi.waitFor(() => expect(manifestOf(el).layout.calibration.camera_height_mm).toBe(mm));
      }

      const closeSettings = (el: RRApp) =>
        settings(el).dispatchEvent(new CustomEvent('rr-settings-close', { bubbles: true, composed: true }));

      /** The settings dialog closed as the person closes it, which fires `rr-settings-close`. */
      async function closeDialog(el: RRApp) {
        await vi.waitFor(() => expect(settings(el).open).toBe(true));
        settings(el).hide();
        await vi.waitFor(() => expect(settings(el).open).toBe(false));
      }

      /** A create the stand-in answers once `release` is called. */
      function heldCreate() {
        let release!: () => void;
        const held = new Promise<void>(resolve => (release = resolve));
        serveNone(
          { error: 'archive/none', railroad: 'Riverton' },
          { create: async forward => (await held, await forward()) }
        );
        return () => release();
      }

      it('opens a fresh archive named for the railroad, at the size of its frames, and asks for the camera height', async () => {
        named('Riverton');
        const { el } = await opened();

        const manifest = manifestOf(el);
        expect(manifest.layout.name).toBe('Riverton');
        expect(manifest.id).to.be.a('string').and.not.be.empty;
        expect(manifest.layout.scale).toBe('N');
        expect(manifest.camera.resolution).toEqual({ width: 1280, height: 720 });
        // The service's frame is the reference image.
        expect(session(el)!.archive.getImages().map(image => image.filename)).toEqual([manifest.reference]);
        expect(files(el)!.creating).toBe(true);
        expect(files(el)!.etag).toBeNull();
        expect(settings(el).requiredMissing.map(r => r.field)).toEqual(['camera_height_mm']);
        expect(writes()).toEqual([]);
      });

      // The frame that sized the archive leaves the camera ready before the
      // watch starts, and the watch reports only a change.
      it('enables the camera button', async () => {
        named('Riverton');
        const { el } = await opened();
        await vi.waitFor(() => expect(editor(el).cameraReady).toBe(true));
      });

      it('fills in no name where the archive path names no railroad', async () => {
        named();
        const { el } = await opened();

        expect(manifestOf(el).layout.name).toBe('');
        expect(settings(el).requiredMissing.map(r => r.field)).toEqual(['name', 'camera_height_mm']);
      });

      it('creates it with the reference image and then the manifest when the settings dialog closes, then saves file by file', async () => {
        named('Riverton');
        const { el } = await opened();
        const fresh = session(el);
        const reference = manifestOf(el).reference;

        await enterHeight(el);
        await closeDialog(el);
        await vi.waitFor(() => expect(files(el)!.etag).toBe(standIn.etag()));

        expect(writes().slice(0, 2)).toEqual([`PUT /live/archive/${reference}`, 'PUT /live/archive/manifest.json']);
        const creates = standIn.seen.filter(request => request.method === 'PUT').slice(0, 2);
        for (const request of creates) {
          expect(request.headers['If-None-Match']).toBe('*');
          expect(request.headers['If-Match']).toBeUndefined();
        }
        expect(created().layout.name).toBe('Riverton');
        expect(created().layout.calibration.camera_height_mm).toBe(1150);
        expect(files(el)!.creating).toBe(false);
        // The session goes on: nothing is reopened.
        expect(session(el)).toBe(fresh);
        expect(session(el)!.history.isDirty).toBe(false);

        const before = writes().length;
        await session(el)!.editLayout({ name: 'Riverton North', scale: 'N' });
        await save(el);

        expect(writes().slice(before)).toEqual(['PUT /live/archive/manifest.json']);
        expect(standIn.seen.at(-1)!.headers['If-Match']).toBeDefined();
        expect(created().layout.name).toBe('Riverton North');
      });

      it('saves nothing while the settings dialog still asks for the camera height', async () => {
        named('Riverton');
        const { el } = await opened();
        await session(el)!.editLayout({ name: 'Renamed', scale: 'N' });

        closeSettings(el);
        Object.defineProperty(document, 'visibilityState', { value: 'hidden', configurable: true });
        document.dispatchEvent(new Event('visibilitychange'));
        await new Promise(resolve => setTimeout(resolve, 20));

        expect(writes()).toEqual([]);
        expect(files(el)!.creating).toBe(true);
      });

      it('creates nothing while the dialog stays open, even after the autosave time', async () => {
        named('Riverton');
        const { el } = await opened();
        await vi.waitFor(() => expect(settings(el).open).toBe(true));
        vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });

        await enterHeight(el);
        await vi.advanceTimersByTimeAsync(AUTOSAVE_MS + 1000);

        expect(writes()).toEqual([]);
      });

      it('saves a frame captured while the create runs with the next save', async () => {
        const release = heldCreate();
        const { el } = await opened();
        await vi.waitFor(() => expect(editor(el).cameraReady).toBe(true));
        await enterHeight(el);
        await closeDialog(el);
        await vi.waitFor(() => expect(writes()).toContain('PUT /live/archive/manifest.json'));

        editor(el).dispatchEvent(new CustomEvent('rr-frame-capture', { bubbles: true, composed: true }));
        await vi.waitFor(() => expect(session(el)!.archive.getImages()).toHaveLength(2));
        release();
        await vi.waitFor(() => expect(files(el)!.etag).toBe(standIn.etag()));
        await save(el);

        const captured = session(el)!.archive.getImages().find(image => image.filename.startsWith('images/'))!.filename;
        expect(captured).to.match(/^images\/capture_/);
        expect(standIn.files.has(captured)).toBe(true);
        expect(session(el)!.history.isDirty).toBe(false);
      });

      it('saves an edit made while the create runs with the next save', async () => {
        const release = heldCreate();
        const { el } = await opened();
        await enterHeight(el);
        await closeDialog(el);
        await vi.waitFor(() => expect(writes()).toContain('PUT /live/archive/manifest.json'));

        await session(el)!.editLayout({ name: 'Riverton North', scale: 'N' });
        release();
        await vi.waitFor(() => expect(files(el)!.etag).toBe(standIn.etag()));
        expect(session(el)!.history.isDirty).toBe(true);
        await save(el);

        expect(created().layout.name).toBe('Riverton North');
        expect(session(el)!.history.isDirty).toBe(false);
      });

      it('says another page created it first, and reloads, on a 412', async () => {
        serveNone({ error: 'archive/none', railroad: 'Riverton' }, { create: async () => new Response(null, { status: 412 }) });
        const { el, notify } = await opened();
        const reload = vi
          .spyOn(el as unknown as { _reload(): void }, '_reload')
          .mockImplementation(() => {});
        await enterHeight(el);
        vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });

        await save(el);

        expect(notify).toHaveBeenCalledWith(
          "Another page created this railroad's archive first. This page reloads, and the edits it had not saved are lost.",
          'danger',
          'exclamation-diamond',
          Infinity
        );
        await vi.advanceTimersByTimeAsync(5000);
        expect(reload).toHaveBeenCalledTimes(1);
      });

      it('quotes the rule of a 422, and stays fresh and dirty', async () => {
        serveNone(
          { error: 'archive/none', railroad: 'Riverton' },
          { create: async () => new Response(JSON.stringify({ error: 'images/missing' }), { status: 422, headers: { 'content-type': 'application/json' } }) }
        );
        const { el, notify } = await opened();
        await enterHeight(el);

        await save(el);

        expect(notify).toHaveBeenCalledWith(
          'The occupancy service refused the save: images/missing',
          'danger',
          'exclamation-diamond',
          Infinity
        );
        expect(files(el)!.creating).toBe(true);
        expect(session(el)!.history.isDirty).toBe(true);
      });

      it('says no railroad is loaded, and opens no archive', async () => {
        named(null);
        const { el } = await mounted();
        await new Promise(resolve => setTimeout(resolve, 20));
        await el.updateComplete;

        expect(session(el)).to.be.null;
        expect(files(el)).to.be.null;
        expect(editor(el).shadowRoot!.querySelector('.placeholder')!.textContent!.trim()).toBe(
          NO_RAILROAD_MESSAGE
        );
        expect(writes()).toEqual([]);
      });

      it('says so, and opens no archive, when the camera sends no picture to size one from', async () => {
        serveNone({ error: 'archive/none', railroad: 'Riverton' }, { frame: false });
        const { el } = await mounted();
        await vi.waitFor(() =>
          expect(editor(el).shadowRoot!.querySelector('.placeholder')!.textContent!.trim()).toBe(
            NO_FRAME_MESSAGE
          )
        );
        expect(session(el)).to.be.null;
      });
    });

    describe('Save on a service binding (#333)', () => {
      it('writes to the service and marks the archive saved', async () => {
        writable();
        const { el, notify } = await mounted();
        await session(el)!.editLayout({ name: 'Renamed', scale: 'N' });
        expect(session(el)!.history.isDirty).toBe(true);

        await save(el);

        expect(seen).toContain('PUT /live/archive/manifest.json');
        expect(session(el)!.history.isDirty).toBe(false);
        // The new version, so the next save is not refused as stale.
        expect(files(el)!.etag).toBe(standIn.etag());
        // Quiet: it runs every few seconds while the person edits (#381).
        expect(notify).not.toHaveBeenCalledWith(
          'Saved to the occupancy service',
          'success',
          'floppy'
        );
      });

      const refusals: [number, () => Response, RegExp][] = [
        [
          422,
          () =>
            new Response(JSON.stringify({ error: 'manifest/provenance' }), {
              status: 422,
              headers: { 'content-type': 'application/json' },
            }),
          /manifest\/provenance/,
        ],
        [405, () => new Response(null, { status: 405 }), /405/],
        [403, () => new Response(null, { status: 403 }), /403/],
      ];

      for (const [status, answer, says] of refusals) {
        it(`leaves the archive dirty and bound to the service on a ${status}`, async () => {
          serve(undefined, answer);
          const { el, notify } = await mounted();
          const etag = files(el)!.etag;
          await session(el)!.editLayout({ name: 'Renamed', scale: 'N' });

          await save(el);

          expect(session(el)!.history.isDirty).toBe(true);
          expect(files(el)!.etag).toBe(etag);
          expect(notify).toHaveBeenCalledWith(
            expect.stringMatching(says),
            'danger',
            'exclamation-diamond',
            Infinity
          );
        });
      }

      it('reports a network failure as a failed save, dirty and still bound', async () => {
        serve(undefined, () => Promise.reject(new TypeError('Failed to fetch')));
        const { el, notify } = await mounted();
        vi.spyOn(console, 'error').mockImplementation(() => {});
        await session(el)!.editLayout({ name: 'Renamed', scale: 'N' });

        await save(el);

        expect(session(el)!.history.isDirty).toBe(true);
        expect(files(el)).to.not.be.null;
        expect(notify).toHaveBeenCalledWith(
          expect.stringContaining('Save failed'),
          'danger',
          'exclamation-diamond'
        );
      });

      it('sends nothing for a Save pressed while one is running', async () => {
        let release!: () => void;
        const held = new Promise<void>(resolve => (release = resolve));
        serve(
          () => jsonManifest('"v1"'),
          async () => {
            await held;
            return new Response(null, { status: 204, headers: { etag: '"v2"' } });
          }
        );
        const { el } = await mounted();
        await session(el)!.editLayout({ name: 'Renamed', scale: 'N' });

        const first = save(el);
        await save(el);
        release();
        await first;

        expect(seen.filter(call => call.startsWith('PUT'))).toHaveLength(1);
      });

      // The position is taken when the save starts, so an edit made while the
      // requests were in flight is not in what went.
      it('leaves an edit made during the save dirty', async () => {
        let release!: () => void;
        const held = new Promise<void>(resolve => (release = resolve));
        serve(
          () => jsonManifest('"v1"'),
          async () => {
            await held;
            return new Response(null, { status: 204, headers: { etag: '"v2"' } });
          }
        );
        const { el } = await mounted();

        const saving = save(el);
        await session(el)!.editLayout({ name: 'Renamed', scale: 'N' });
        release();
        await saving;

        expect(session(el)!.history.isDirty).toBe(true);
      });

      it('keeps the archive unsaved when a DELETE fails', async () => {
        servedImages = ['images/img_1.jpg'];
        serve(undefined, key => (key.startsWith('DELETE') ? new Response(null, { status: 500 }) : undefined));
        const { el, notify } = await mounted();
        await (
          el as unknown as { _session: { deleteImage(name: string): Promise<void> } }
        )._session.deleteImage('images/img_1.jpg');

        await save(el);

        expect(seen).toContain('DELETE /live/archive/images/img_1.jpg');
        expect(session(el)!.history.isDirty).toBe(true);
        expect(notify).toHaveBeenCalledWith(
          'The occupancy service answered 500 to the save.',
          'danger',
          'exclamation-diamond',
          Infinity
        );
      });
    });

    describe('a layout change on the box (#460)', () => {
      const newArchiveLine = (el: RRApp) =>
        el.renderRoot.querySelector('rr-editor-view')!.shadowRoot!.querySelector('.new-archive');
      const servedId = () => (JSON.parse(textOf(standIn.files.get('manifest.json')!)) as ManifestData).id;

      it('saves the manifest under a new id, keeps the images, and Setup says so', async () => {
        servedImages = ['images/img_1.jpg'];
        writable();
        const { el } = await mounted();
        await session(el)!.editLayout({ scale: 'HO' });

        await save(el);
        await el.updateComplete;

        expect(servedId()).not.toBe('archive');
        expect([...standIn.files.keys()].sort()).toEqual(['images/img_1.jpg', 'manifest.json', 'ref.jpg']);
        expect(newArchiveLine(el)?.textContent).toBe(NEW_ARCHIVE_MESSAGE);
      });

      it('keeps the id after a sensor edit, and Setup says nothing', async () => {
        writable();
        const { el } = await mounted();
        const s = session(el)!;
        await s.history.record('add sensor', { kind: 'layout' }, () =>
          s.archive.setSensors([{ id: 'abcdefghijk', x: 10, y: 10 }])
        );

        await save(el);
        await el.updateComplete;

        expect(standIn.files.has('sensors.json')).toBe(true);
        expect(servedId()).toBe('archive');
        expect(newArchiveLine(el)).toBeNull();
      });

      it("shows the service's layout/same-id refusal and keeps the edit", async () => {
        serve(undefined, key =>
          key === 'PUT /live/archive/manifest.json'
            ? new Response(JSON.stringify({ error: 'layout/same-id' }), {
                status: 422,
                headers: { 'content-type': 'application/json' },
              })
            : undefined
        );
        const { el, notify } = await mounted();
        await session(el)!.editLayout({ scale: 'HO' });

        await save(el);
        await el.updateComplete;

        expect(notify).toHaveBeenCalledWith(
          'The occupancy service refused the save: layout/same-id',
          'danger',
          'exclamation-diamond',
          Infinity
        );
        expect(session(el)!.archive.getManifest().layout.scale).toBe('HO');
        expect(session(el)!.history.isDirty).toBe(true);
        expect(newArchiveLine(el)).toBeNull();
      });
    });

    describe('Review of the copy of the corpus (#463)', () => {
      beforeEach(() => {
        corpus = corpusOptions();
      });

      const views = (el: RRApp) =>
        [...el.renderRoot.querySelectorAll<LookView>('look-rail look-view')].map(view => view.label);
      const list = (el: RRApp) => el.renderRoot.querySelector<RRCorpusList>('rr-corpus-list');
      const listRows = (el: RRApp) =>
        [...list(el)!.shadowRoot!.querySelectorAll<HTMLElement>('.archive')].map(row => [
          row.querySelector('.name')!.textContent!.trim(),
          row.querySelector('.count')!.textContent!.trim(),
        ]);
      const corpusManifestOf = (path: string) =>
        JSON.parse(textOf(standIn.corpus()!.archives.get(path)!.get('manifest.json')!)) as ManifestData;

      async function switchTo(el: RRApp, view: string) {
        pressCommand(el.renderRoot.querySelector<LookView>(`look-view[name="${view}"]`)!);
        await el.updateComplete;
      }

      /** The page on the box's archive, in Review, once the corpus list is counted. */
      async function inReview() {
        writable();
        const mount = await mounted();
        await vi.waitFor(() => expect(views(mount.el)).toContain('Review'));
        await switchTo(mount.el, 'review');
        await vi.waitFor(() => expect(list(mount.el)!.rows).not.toBeNull());
        await mount.el.updateComplete;
        await list(mount.el)!.updateComplete;
        return mount;
      }

      /** Picks the corpus archive at `path` from the list, and waits for it to open. */
      async function pick(el: RRApp, path: string) {
        const row = [...list(el)!.shadowRoot!.querySelectorAll<HTMLElement>('.archive')].find(
          r => r.title === path
        )!;
        row.click();
        await vi.waitFor(() => expect(session(el)!.archive.getManifest().id).toBe(path.split('/')[1].replace('.r49', '')));
        await el.updateComplete;
      }

      it('has Review in the rail where the service serves findings files', async () => {
        writable();
        const { el } = await mounted();

        await vi.waitFor(() => expect(views(el)).toEqual(['Live', 'Setup', 'Label', 'Review']));
      });

      it('has no Review where the service serves no findings file', async () => {
        corpus = undefined;
        writable();
        const { el } = await mounted();
        await new Promise(resolve => setTimeout(resolve, 0));
        await el.updateComplete;

        expect(seen).toContain('GET /live/corpus/predictions.json');
        expect(seen).toContain('GET /live/corpus/scored-positions.json');
        expect(views(el)).toEqual(['Live', 'Setup', 'Label']);
      });

      it('lists each corpus archive with its count of findings, most first', async () => {
        const { el } = await inReview();

        expect(listRows(el)).toEqual([
          ["Bob's Shed", '3'],
          ["Alice's Yard", '1'],
          ["Carol's Loop", '0'],
        ]);
      });

      it('shows the statistics table of the copy beside the list (#464)', async () => {
        corpus!.archives.get('alice/yard.r49')!.set(
          'images/a.jpg.json',
          jsonBytes({ labeled_complete: true, labels: [], checked: [{ x: 10, y: 20, reason: 'car end' }] })
        );
        const { el } = await inReview();
        const table = el.renderRoot.querySelector<RRStatisticsTable>('rr-corpus-list rr-statistics-table')!;

        await vi.waitFor(() => expect(table.table).not.toBeNull());
        expect(seen).toContain('GET /live/corpus/statistics');
        expect(table.table!.reasons).toEqual([{ label: 'car end', checked: 1 }]);
        expect(table.table!.pose).toEqual([]);
      });

      describe('picking a row of the statistics table (#465)', () => {
        beforeEach(() => {
          corpus = corpusOptions({
            yard: [
              { track: 1, carClass: 'stock.loco' },
              { track: 1, carClass: 'stock.loco' },
            ],
            shed: [
              { track: 0, carClass: 'stock.loco' },
              { track: 0, carClass: 'stock.freight' },
              { track: 1, carClass: 'stock.freight' },
            ],
          });
          // The shed is a pose of its own; the yard and the loop share a reference image.
          corpus.archives.get('bob/shed.r49')!.set('ref.jpg', new Uint8Array([9, 9, 9]));
        });

        const table = (el: RRApp) => el.renderRoot.querySelector<RRStatisticsTable>('rr-statistics-table')!;
        const queue = (el: RRApp) => editor(el).shadowRoot!.querySelector<RRFindingsQueue>('rr-findings-queue')!;

        /** Picks the table's row of `label`, in the group of `group`, and waits for the page to settle. */
        async function pickRow(el: RRApp, group: number, label: string) {
          await vi.waitFor(() => expect(table(el).table).not.toBeNull());
          await table(el).updateComplete;
          const button = [...table(el).shadowRoot!.querySelectorAll('tbody')[group].querySelectorAll<HTMLElement>('button.pick')].find(
            b => b.textContent!.trim() === label
          )!;
          button.click();
          await vi.waitFor(() => expect(list(el)!.rows).not.toBeNull());
          await el.updateComplete;
          await editor(el).updateComplete;
        }

        it('opens the archive a track row belongs to, with the queue narrowed to the track', async () => {
          const { el } = await inReview();

          await pickRow(el, 1, 'alice/yard.r49, carol/loop.r49 track 1');

          await vi.waitFor(() => expect(list(el)!.open).toBe('alice/yard.r49'));
          await editor(el).updateComplete;
          expect(session(el)!.archive.getManifest().id).toBe('yard');
          expect(queue(el).total).toBe(2);
          expect(queue(el).finding!.model).toBe('classifier');
          expect(queue(el).rowLabel).toBe('alice/yard.r49, carol/loop.r49 track 1');
        });

        it("lists each archive's count for a car class row, and opens the one with the most", async () => {
          const { el } = await inReview();

          await pickRow(el, 3, 'stock.loco');

          await vi.waitFor(() => expect(list(el)!.open).toBe('alice/yard.r49'));
          await list(el)!.updateComplete;
          expect(listRows(el)).toEqual([
            ["Alice's Yard", '2'],
            ["Bob's Shed", '1'],
            ["Carol's Loop", '0'],
          ]);
          expect(list(el)!.rowLabel).toBe('stock.loco');
        });

        it('gives the whole queue of the open archive once the filter is cleared from the queue', async () => {
          const { el } = await inReview();
          await pickRow(el, 1, 'alice/yard.r49, carol/loop.r49 track 1');
          await vi.waitFor(() => expect(list(el)!.open).toBe('alice/yard.r49'));
          await editor(el).updateComplete;

          queue(el).shadowRoot!.querySelector<HTMLElement>('.row-filter sl-button')!.click();
          await el.updateComplete;
          await editor(el).updateComplete;

          // One phantom and the two stretches on track 1.
          expect(queue(el).total).toBe(3);
          expect(queue(el).rowLabel).toBeNull();
          expect(table(el).picked).toBeNull();
          expect(list(el)!.rowLabel).toBeNull();
          await list(el)!.updateComplete;
          expect(listRows(el)).toEqual([
            ["Bob's Shed", '6'],
            ["Alice's Yard", '3'],
            ["Carol's Loop", '0'],
          ]);
        });

        it('clears the filter when the row is picked again', async () => {
          const { el } = await inReview();
          await pickRow(el, 3, 'stock.loco');
          await vi.waitFor(() => expect(list(el)!.open).toBe('alice/yard.r49'));

          await pickRow(el, 3, 'stock.loco');

          expect(table(el).picked).toBeNull();
          expect(queue(el).total).toBe(3);
        });
      });

      it('shows the model tag of each file, and offers no button or input that opens a findings file', async () => {
        const { el } = await inReview();

        expect(list(el)!.modelTags).toEqual({ predictions: DETECTOR_TAG, scoredPositions: CLASSIFIER_TAG });
        expect(command(el, 'findings-open')).toBeNull();
        expect(command(el, 'scored-positions-open')).toBeNull();
        expect(el.renderRoot.querySelector('input[type="file"]')).toBeNull();
      });

      it('opens the archive picked with its queue, and says which archive is open', async () => {
        const { el } = await inReview();

        await pick(el, 'bob/shed.r49');
        const queue = editor(el).shadowRoot!.querySelector<RRFindingsQueue>('rr-findings-queue')!;

        expect(files(el)!.folder).toBe('corpus/bob/shed.r49');
        expect(queue.total).toBe(3);
        expect(queue.position).toBe(1);
        expect(readings(el)).toContain('corpus bob/shed.r49');
        expect(list(el)!.open).toBe('bob/shed.r49');
      });

      it('has no Live and no capture while a corpus archive is open', async () => {
        const { el } = await inReview();

        await pick(el, 'bob/shed.r49');
        expect(views(el)).toEqual(['Setup', 'Label', 'Review']);
        await switchTo(el, 'label');

        expect(editor(el).capturable).toBe(false);
        expect(command(el, 'reference-take')).toBeNull();
      });

      it("saves a track edit under the same id to that archive's face", async () => {
        const { el } = await inReview();
        await pick(el, 'bob/shed.r49');
        const s = session(el)!;
        await s.history.record('delete track', { kind: 'layout' }, () => {
          s.archive.getManifest().layout.tracks = [];
        });

        await save(el);

        expect(corpusManifestOf('bob/shed.r49').id).toBe('shed');
        expect(corpusManifestOf('bob/shed.r49').layout.tracks).toEqual([]);
        expect(standIn.writes()).toContain('PUT /live/corpus/bob/shed.r49/manifest.json');
        expect(standIn.writes().some(write => write.includes('/archive'))).toBe(false);
      });

      it("goes back to the box's archive, and the rail has Live again", async () => {
        const { el } = await inReview();
        await pick(el, 'bob/shed.r49');

        pressCommand(command(el, 'corpus-back')!);
        await vi.waitFor(() => expect(session(el)!.archive.getManifest().id).toBe('archive'));
        await el.updateComplete;

        expect(files(el)!.folder).toBe('archive');
        expect(views(el)).toEqual(['Live', 'Setup', 'Label', 'Review']);
        expect(command(el, 'corpus-back')).toBeNull();
        expect(readings(el)).toContain('occupancy service');
      });

      it('shows the commit the copy is at, and the new one once it is brought to main', async () => {
        const { el } = await inReview();
        expect(list(el)!.commit).toBe(COMMIT);

        pressCommand(command(el, 'corpus-main')!);
        await vi.waitFor(() => expect(list(el)!.commit).toBe(MAIN_COMMIT));

        expect(seen).toContain('POST /live/corpus/main');
        expect(list(el)!.unsent).toBeNull();
      });

      it("has the rail's command that brings the copy to main in Review alone, off while it runs", async () => {
        const { el } = await inReview();
        expect(command(el, 'corpus-main')!.hasAttribute('disabled')).toBe(false);

        (el as unknown as { _bringing: boolean })._bringing = true;
        await el.updateComplete;
        expect(command(el, 'corpus-main')!.hasAttribute('disabled')).toBe(true);

        await switchTo(el, 'label');
        expect(command(el, 'corpus-main')).toBeNull();
      });

      it('lists the files the service names when it will not bring the copy to main', async () => {
        const { el } = await inReview();
        await pick(el, 'alice/yard.r49');
        const s = session(el)!;
        await s.history.record('mark incomplete', { kind: 'image', filename: 'images/a.jpg' }, () => {
          s.archive.getImages().find(image => image.filename === 'images/a.jpg')!.labeled_complete = false;
        });

        pressCommand(command(el, 'corpus-main')!);
        await vi.waitFor(() => expect(list(el)!.unsent).not.toBeNull());

        expect(list(el)!.unsent).toEqual(['alice/yard.r49/images/a.jpg.json']);
        expect(list(el)!.commit).toBe(COMMIT);
      });
    });

    describe('a new reference image (#461)', () => {
      /** The camera's picture, a Node `Blob`, since jsdom's has no `arrayBuffer`. */
      const PICTURE = new Uint8Array([9, 9, 9]);
      beforeEach(() => {
        // jsdom has no decoder; this stands for the size of the camera's pictures.
        vi.stubGlobal('createImageBitmap', vi.fn(async () => ({ width: 640, height: 480, close() {} })));
      });

      /** Mounted on a writable archive with three images under `images/`, and a camera with a picture. */
      async function opened() {
        servedImages = ['images/a.jpg', 'images/b.jpg', 'images/c.jpg'];
        writable();
        const mount = await mounted();
        (mount.el as unknown as { _camera: unknown })._camera = {
          ready: true,
          watch() {},
          stop() {},
          next: async () => ({ id: 'f-1', bytes: new NodeBlob([PICTURE]) }),
        };
        return mount;
      }

      const dialog = (el: RRApp) => el.shadowRoot!.querySelector('rr-reference-dialog')!;
      const count = (el: RRApp) => dialog(el).shadowRoot!.querySelector('.count')?.textContent ?? '';
      const posts = () => standIn.seen.filter(request => request.method === 'POST');
      const newArchiveLine = (el: RRApp) =>
        el.renderRoot.querySelector('rr-editor-view')!.shadowRoot!.querySelector('.new-archive');
      const current = (el: RRApp) =>
        (el as unknown as { _session: { image?: { filename: string }; archive: R49Archive } })._session;

      /** Presses Setup's command and waits for the dialog to ask. */
      async function ask(el: RRApp) {
        pressCommand(el.renderRoot.querySelector<LookCommand>('#reference-take')!);
        await vi.waitFor(() =>
          expect(dialog(el).shadowRoot!.querySelector<LookDialog>('look-dialog')!.open).toBe(true)
        );
      }

      async function answer(el: RRApp, button: 'confirm' | 'cancel') {
        dialog(el).shadowRoot!.querySelector<HTMLElement>(`#reference-${button}`)!.click();
        await new Promise(resolve => setTimeout(resolve, 0));
        await el.updateComplete;
      }

      it('is a command in Setup, and not in Label', async () => {
        const { el } = await opened();
        expect(el.renderRoot.querySelector('#reference-take')).not.toBeNull();

        (el as unknown as { _viewMode: string })._viewMode = 'label';
        await el.updateComplete;
        expect(el.renderRoot.querySelector('#reference-take')).toBeNull();
      });

      it('names the three images under images/ before it sends anything', async () => {
        const { el } = await opened();

        await ask(el);

        expect(count(el)).toContain('3 images on the box are in the old pose');
        expect(posts()).toEqual([]);
      });

      it('sends nothing on cancel', async () => {
        const { el } = await opened();
        await ask(el);

        await answer(el, 'cancel');

        expect(posts()).toEqual([]);
        expect(standIn.files.has('images/a.jpg')).toBe(true);
      });

      it('on confirm sends one request with the picture and a manifest under a new id, then shows the new image alone', async () => {
        const { el } = await opened();
        await ask(el);

        await answer(el, 'confirm');
        await vi.waitFor(() => expect(current(el)!.image?.filename).not.toBe('ref.jpg'));
        await el.updateComplete;

        expect(posts()).toHaveLength(1);
        expect([...posts()[0].form!.keys()].sort()).toEqual(['image', 'manifest']);
        const sent = JSON.parse(textOf(standIn.files.get('manifest.json')!)) as ManifestData;
        expect(sent.id).not.toBe('archive');
        expect(sent.layout).toEqual(served.layout);
        expect(standIn.files.get(sent.reference)).toEqual(PICTURE);
        expect(current(el)!.image?.filename).toBe(sent.reference);
        expect(current(el)!.archive.getImages().map(image => image.filename)).toEqual([sent.reference]);
        expect(newArchiveLine(el)?.textContent).toBe(NEW_ARCHIVE_MESSAGE);
      });

      it('stays on the old reference image and says why when the service refuses', async () => {
        const { el, notify } = await opened();
        standIn.override(request =>
          request.method === 'POST'
            ? new Response(JSON.stringify({ error: 'manifest/schema' }), {
                status: 422,
                headers: { 'content-type': 'application/json' },
              })
            : undefined
        );
        await ask(el);

        await answer(el, 'confirm');
        await vi.waitFor(() =>
          expect(notify).toHaveBeenCalledWith(
            'The occupancy service refused the new reference image: manifest/schema',
            'danger',
            'exclamation-diamond',
            Infinity
          )
        );

        expect(current(el)!.image?.filename).toBe('ref.jpg');
        expect(standIn.files.has('ref.jpg')).toBe(true);
        expect(newArchiveLine(el)).toBeNull();
      });
    });

    describe('a frame from the service is added (#381)', () => {
      // The multipart bodies are real bytes, so the frame travels the whole
      // way: `readLatest`, the service's camera, this component's add. `Response.formData()` here is Node's, which brand-checks the
      // global `File` — see `liveFixture.ts`.
      const fileGlobals = useNodeFileGlobals();
      beforeEach(() => {
        fileGlobals.install();
        // jsdom implements neither, and the source's decode step needs both.
        vi.spyOn(URL, 'createObjectURL').mockImplementation(() => 'blob:frame');
        vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {});
        HTMLImageElement.prototype.decode = () => Promise.resolve();
      });
      afterEach(() => fileGlobals.restore());

      /** How many `latest` answers the stand-in has sent. `serve` does not see those. */
      let frames = 0;

      /**
       * The manifest, writable unless `readOnly`, and a frame per `latest`.
       *
       * The frames go through a wrapper around `serve`'s stub rather than
       * through it, because `serve` holds every `latest` open on purpose:
       * these tests are the ones that need the loop to be fed.
       */
      function serveFrames({ readOnly = false, frame = true } = {}) {
        frames = 0;
        serve(readOnly ? () => jsonManifest() : undefined);
        const manifests = global.fetch;
        global.fetch = vi.fn(async (url: string, init?: RequestInit) => {
          if (!String(url).includes('/latest')) {
            return await (manifests as unknown as typeof fetch)(url, init);
          }
          // Paced as `after` paces a service, so the loop does not spin.
          await new Promise(resolve => setTimeout(resolve, 5));
          if (!frame) {
            return multipartAnswer({ version: 1, frame_id: null, captured_at: null, l1: {} }, null);
          }
          return multipartAnswer({
            version: 1,
            frame_id: `f-${++frames}`,
            captured_at: '2026-11-09T10:00:01.500Z',
            l1: {},
          });
        }) as unknown as typeof fetch;
      }

      const archiveOf = (el: RRApp) =>
        (el as unknown as { _session: { archive: R49Archive } })._session.archive;
      /** The images added to the served archive, which holds only its reference image. */
      const images = (el: RRApp) => archiveOf(el).getImages().filter(image => image.filename !== 'ref.jpg');

      const adding = (el: RRApp) => el as unknown as { _addingFrame: boolean };

      /**
       * Resolves once no add is running. A press the guard lets through sets
       * `_addingFrame` before `rr-frame-capture` returns, and the add clears it when it
       * has finished, history entry included, or been refused (#373).
       */
      const idle = (el: RRApp) =>
        vi.waitFor(() => expect(adding(el)._addingFrame).toBe(false), {
          timeout: 2000,
          interval: 5,
        });

      /** A JPEG other than `FRAME_BYTES`: the frame as the service warps it (#410). */
      const ALIGNED_BYTES = jpeg([0xff, 0xfe, 0x00, 0x04, 0x41, 0x4c]);

      /** The stand-in's align answers `ALIGNED_BYTES`, and keeps what it was sent. */
      function aligning(): Blob[] {
        const sent: Blob[] = [];
        align = body => {
          sent.push(body);
          return new Response(ALIGNED_BYTES as BodyInit, { headers: { 'content-type': 'image/jpeg' } });
        };
        return sent;
      }

      /** The stand-in's align refuses the frame, as a service whose fit failed does. */
      function refusing() {
        align = () =>
          new Response(JSON.stringify({ error: 'drift', reason: 'too few usable blocks' }), {
            status: 422,
            headers: { 'content-type': 'application/json' },
          });
      }

      /** The toast a refused align shows. */
      const ALIGN_REFUSAL =
        'The occupancy service could not line the frame up with the reference image ' +
        '(too few usable blocks), so it was not added.';

      const capture = (el: RRApp) =>
        editor(el).dispatchEvent(new CustomEvent('rr-frame-capture', { bubbles: true, composed: true }));

      it('adds nothing for a press while an add is running', async () => {
        serveFrames();
        const { el } = await mounted('label');
        await vi.waitFor(() => expect(editor(el).cameraReady).toBe(true));
        let release!: () => void;
        const held = new Promise<void>(resolve => (release = resolve));
        const stored = R49Archive.prototype.addImage;
        const gated = vi
          .spyOn(R49Archive.prototype, 'addImage')
          .mockImplementation(async function (
            this: R49Archive,
            name: string,
            bytes: Parameters<R49Archive['addImage']>[1]
          ) {
            await held;
            return await stored.call(this, name, bytes);
          });

        capture(el);
        await vi.waitFor(() => expect(gated).toHaveBeenCalled());
        capture(el);
        release();
        await idle(el);
        gated.mockRestore();

        expect(images(el)).toHaveLength(1);
      });

      // Editing is off on a read-only service (#381).
      it('adds nothing on a read-only service, and says why', async () => {
        serveFrames({ readOnly: true });
        const { el, notify } = await mounted('label');
        expect(files(el)!.etag).toBeNull();

        capture(el);

        await vi.waitFor(() =>
          expect(notify).toHaveBeenCalledWith(
            'This occupancy service does not accept changes.',
            'warning',
            'exclamation-triangle',
            Infinity
          )
        );
        expect(images(el)).toHaveLength(0);
      });

      // The editor's camera button on a service page (#381): the same add,
      // from the service's next frame.
      describe('the camera button', () => {
        it('is watched in Label alone, the view with capture (#458)', async () => {
          serveFrames();
          const { el } = await mounted();
          await new Promise(resolve => setTimeout(resolve, 50));
          await el.updateComplete;
          expect(editor(el).cameraReady).toBe(false);

          (el as unknown as { _viewMode: string })._viewMode = 'label';
          await vi.waitFor(() => expect(editor(el).cameraReady).toBe(true));
        });

        it('adds the service\'s next frame, once per press', async () => {
          serveFrames();
          const { el, notify } = await mounted('label');
          await vi.waitFor(() => expect(editor(el).cameraReady).toBe(true));

          capture(el);
          await idle(el);
          capture(el);
          await idle(el);

          expect(images(el)).toHaveLength(2);
          const [first, second] = images(el).map(image => image.filename);
          expect(first).to.match(/^images\/capture_[^.]+\.jpg$/);
          expect(second).not.toBe(first);
          expect(await archiveOf(el).getImage(first)).toEqual(FRAME_BYTES);
          expect(notify).toHaveBeenCalledWith(`Added ${first.slice('images/'.length)}`, 'success', 'file-earmark-plus');
        });

        it('stores the next frame as POST /live/align answers it, as one history entry', async () => {
          serveFrames();
          const sent = aligning();
          const { el, notify } = await mounted('label');
          await vi.waitFor(() => expect(editor(el).cameraReady).toBe(true));
          const before = session(el)!.history.size;

          capture(el);
          await idle(el);

          expect(sent).toHaveLength(1);
          expect(new Uint8Array(await sent[0].arrayBuffer())).toEqual(FRAME_BYTES);
          expect(images(el)).toHaveLength(1);
          const { filename } = images(el)[0];
          expect(await archiveOf(el).getImage(filename)).toEqual(ALIGNED_BYTES);
          expect(session(el)!.history.size).toBe(before + 1);
          expect(notify).toHaveBeenCalledWith(`Added ${filename.slice('images/'.length)}`, 'success', 'file-earmark-plus');
        });

        it('adds nothing when POST /live/align refuses the frame, and says why', async () => {
          serveFrames();
          refusing();
          const { el, notify } = await mounted('label');
          await vi.waitFor(() => expect(editor(el).cameraReady).toBe(true));

          capture(el);
          await idle(el);

          expect(images(el)).toHaveLength(0);
          expect(session(el)!.history.isDirty).toBe(false);
          expect(notify).toHaveBeenCalledWith(ALIGN_REFUSAL, 'warning', 'exclamation-triangle', Infinity);
        });

        it('is disabled while the service sends no frame', async () => {
          serveFrames({ frame: false });
          const { el } = await mounted('label');
          // Long enough for the watch to have had its answer.
          await new Promise(resolve => setTimeout(resolve, 50));
          await el.updateComplete;

          expect(editor(el).cameraReady).toBe(false);
        });

        it('says so when the service sends no frame for a press', async () => {
          serveFrames({ frame: false });
          const { el, notify } = await mounted('label');

          capture(el);
          await idle(el);

          expect(images(el)).toHaveLength(0);
          expect(notify).toHaveBeenCalledWith(
            expect.stringContaining('No new picture'),
            'warning',
            'exclamation-triangle',
            Infinity
          );
        });
      });
    });

    describe("the live view's controls on the rail (#1878)", () => {
      const fileGlobals = useNodeFileGlobals();
      beforeEach(() => {
        fileGlobals.install();
        vi.spyOn(URL, 'createObjectURL').mockImplementation(() => 'blob:frame');
        vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {});
        HTMLImageElement.prototype.decode = () => Promise.resolve();
      });
      afterEach(() => fileGlobals.restore());

      /** A classifier that runs and a detector every 10 s, with each write answered by `write`. */
      function serveLive(write: () => Response = () => new Response(null, { status: 204 })) {
        let frames = 0;
        serve(undefined, key => (key.startsWith('PUT /live/archive/') ? undefined : write()));
        const archive = global.fetch;
        global.fetch = vi.fn(async (url: string, init?: RequestInit) => {
          if (!String(url).includes('/latest')) return await (archive as unknown as typeof fetch)(url, init);
          await new Promise(resolve => setTimeout(resolve, 5));
          return multipartAnswer({
            version: 1,
            frame_id: `f-${++frames}`,
            captured_at: '2026-11-09T10:00:01.500Z',
            l1: {},
            detector: { state: 'ok', every_s: 10, paused: false },
            classifier: { paused: false },
          });
        }) as unknown as typeof fetch;
      }

      const rail = (el: RRApp) => el.renderRoot.querySelector('look-rail rr-live-rail');
      const toggle = (el: RRApp, label: string) =>
        [...(rail(el)?.shadowRoot!.querySelectorAll<HTMLElement & { checked: boolean }>('sl-switch') ?? [])].find(
          s => s.textContent!.trim() === label
        );
      const liveView = (el: RRApp) => el.renderRoot.querySelector('rr-live-view')!;
      const switchTo = async (el: RRApp, name: string) => {
        pressCommand(el.renderRoot.querySelector<LookView>(`look-view[name="${name}"]`)!);
        await el.updateComplete;
      };

      it('are on the rail after the views in Live, and in no other view', async () => {
        serveLive();
        const { el } = await mounted('live');
        await vi.waitFor(() => expect(toggle(el, 'Detector')).toBeDefined());

        expect(rail(el)!.previousElementSibling!.tagName.toLowerCase()).toBe('look-view');
        expect(toggle(el, 'Classifier')!.checked).toBe(true);

        for (const view of ['setup', 'label']) {
          await switchTo(el, view);
          expect(rail(el), view).toBeNull();
        }
      });

      it('open the Details panel, which is closed each time Live opens', async () => {
        serveLive();
        const { el } = await mounted('live');
        await vi.waitFor(() => expect(toggle(el, 'Details')).toBeDefined());

        toggle(el, 'Details')!.click();
        await vi.waitFor(() => expect(liveView(el).shadowRoot!.querySelector('rr-service-details')).not.toBeNull());
        expect(toggle(el, 'Details')!.checked).toBe(true);

        await switchTo(el, 'setup');
        await switchTo(el, 'live');
        await vi.waitFor(() => expect(toggle(el, 'Details')).toBeDefined());
        expect(toggle(el, 'Details')!.checked).toBe(false);
        expect(liveView(el).shadowRoot!.querySelector('rr-service-details')).toBeNull();
      });

      it('show a refused write in the live view, and put the switch back', async () => {
        serveLive(() => new Response(JSON.stringify({ error: 'detector/none' }), {
          status: 409,
          headers: { 'content-type': 'application/json' },
        }));
        const { el } = await mounted('live');
        await vi.waitFor(() => expect(toggle(el, 'Detector')).toBeDefined());

        toggle(el, 'Detector')!.click();
        await vi.waitFor(() =>
          expect(liveView(el).shadowRoot!.querySelector('.notice.refusing')?.textContent).toContain('detector/none')
        );

        expect(seen).toContain('PUT /live/detect-paused');
        expect(toggle(el, 'Detector')!.checked).toBe(true);
      });
    });

    describe('the service delay on the band (#1879)', () => {
      const fileGlobals = useNodeFileGlobals();
      beforeEach(() => {
        fileGlobals.install();
        vi.spyOn(URL, 'createObjectURL').mockImplementation(() => 'blob:frame');
        vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {});
        HTMLImageElement.prototype.decode = () => Promise.resolve();
      });
      afterEach(() => fileGlobals.restore());

      const SINCE = '2026-11-05T09:58:12.500Z';
      const DELAYS = { since: SINCE, count: 1716, max_ms: 212, median_ms: 45, mean_ms: 47.5, slowest: [], by_load: {} };

      /** A service whose every `latest` carries `fields`. */
      function serveLatest(fields: Record<string, unknown>) {
        let frames = 0;
        serve();
        const archive = global.fetch;
        global.fetch = vi.fn(async (url: string, init?: RequestInit) => {
          if (!String(url).includes('/latest')) return await (archive as unknown as typeof fetch)(url, init);
          await new Promise(resolve => setTimeout(resolve, 5));
          return multipartAnswer({
            version: 1,
            frame_id: `f-${++frames}`,
            captured_at: '2026-11-09T10:00:01.500Z',
            l1: {},
            ...fields,
          });
        }) as unknown as typeof fetch;
      }

      const delay = (el: RRApp) =>
        [...el.renderRoot.querySelectorAll<HTMLElement & { label: string }>('look-band look-reading')].find(r =>
          r.textContent!.includes('Service delay')
        );

      it('shows the median and max, with the mean and the start of the period in its tooltip', async () => {
        serveLatest({ delays: DELAYS });
        const { el } = await mounted('live');
        await vi.waitFor(() => expect(delay(el)).toBeDefined());

        expect(delay(el)!.textContent!.trim()).toBe('Service delay 45 / 212 ms');
        expect(delay(el)!.label).toBe(
          `Service delay: median 45 ms, max 212 ms, mean 48 ms, since ${new Date(SINCE).toLocaleString()}`
        );
        // The band's right: after the DPT and where a save goes.
        expect(readings(el).at(-1)).toBe('Service delay 45 / 212 ms');
      });

      it('shows nothing for it while the service reports no delays', async () => {
        serveLatest({ classifier: { paused: false } });
        const { el } = await mounted('live');
        // The Classifier switch shows once an answer has landed.
        const rail = () => el.renderRoot.querySelector('rr-live-rail')?.shadowRoot;
        await vi.waitFor(() =>
          expect([...(rail()?.querySelectorAll('sl-switch') ?? [])].map(s => s.textContent!.trim())).toContain('Classifier')
        );

        expect(delay(el)).toBeUndefined();
      });

      it('shows nothing for it outside Live', async () => {
        serveLatest({ delays: DELAYS });
        const { el } = await mounted('live');
        await vi.waitFor(() => expect(delay(el)).toBeDefined());

        pressCommand(el.renderRoot.querySelector<LookView>('look-view[name="setup"]')!);
        await el.updateComplete;

        expect(delay(el)).toBeUndefined();
      });
    });
  });
});

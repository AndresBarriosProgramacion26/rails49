import { Blob as NodeBlob } from 'node:buffer';
import { describe, it, expect, vi, beforeEach, afterEach, onTestFinished } from 'vitest';
import { fixture, fixtureCleanup, html } from '@open-wc/testing';
import '../src/rr-app.js';
import { RRApp } from '../src/rr-app.js';
import { MANIFEST_VERSION, R49Archive, calibrationFit, getDPT, type ManifestData } from '@rails49/r49';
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
  NO_FRAME_MESSAGE,
  NO_RAILROAD_MESSAGE,
  NO_SERVICE_MESSAGE,
} from '../src/rr-app.js';
import type { RRSettingsDialog } from '../src/rr-settings-dialog.js';
import { AUTOSAVE_MS, ServiceSave } from '../src/serviceSave.js';
import type SlIcon from '@shoelace-style/shoelace/dist/components/icon/icon.js';

// `calibrationFit` as r49 has it, counted (#1911).
vi.mock('@rails49/r49', async importOriginal => {
  const r49 = await importOriginal<typeof import('@rails49/r49')>();
  return { ...r49, calibrationFit: vi.fn(r49.calibrationFit) };
});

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

  // Live comes once the service check answers that the box has an archive (#1903).
  it("holds Setup and Label in the rail's view group before the service check answers (#448, #458, #463, #1903)", async () => {
    const el = await fixture<RRApp>(html`<rr-app></rr-app>`);
    const views = [...el.renderRoot.querySelectorAll<LookView>('look-rail look-view')];
    expect(views.map(view => view.label)).toEqual(['Setup', 'Label']);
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
        blocks: [],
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
     * page opens in Live where it finds a service with an archive; `view` is
     * the view a test starts in once the check has answered. With `view` null
     * the page keeps the view it opened in.
     */
    async function mounted(view: string | null = 'setup') {
      const el = await fixture<RRApp>(html`<rr-app></rr-app>`);
      const notify = vi.spyOn(el as unknown as { _notify: () => void }, '_notify');
      const app = el as unknown as { _viewMode: string; _service: unknown; _noService: boolean };
      await vi.waitFor(() => expect(app._service !== null || app._noService).toBe(true));
      if (view !== null) app._viewMode = view;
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
    /** Cmd+S, as the person presses it. */
    const saveKey = () =>
      window.dispatchEvent(new KeyboardEvent('keydown', { key: 's', metaKey: true, cancelable: true }));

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

    // Found, so the page opens in Live and the live view watches it; the
    // archive did not load, and that is a failed load like any other.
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
      const { el, notify } = await mounted(null);
      await vi.waitFor(() =>
        expect(notify).toHaveBeenCalledWith(
          expect.stringContaining('Load failed'),
          'danger',
          'exclamation-octagon'
        )
      );
      await el.updateComplete;

      expect(session(el)).to.be.null;
      expect(currentView(el)).toBe('Live');
      expect(el.shadowRoot!.querySelector('rr-live-view')!.sources).to.not.be.null;
    });

    const command = (el: RRApp, id: string) =>
      el.shadowRoot!.querySelector<LookCommand>(`#${id}`);
    const groups = (el: RRApp) =>
      [...el.shadowRoot!.querySelectorAll('look-rail look-group')].map(g => g.getAttribute('label'));
    const editor = (el: RRApp) => el.shadowRoot!.querySelector('rr-editor-view')!;
    const viewLabels = (el: RRApp) =>
      [...el.renderRoot.querySelectorAll<LookView>('look-rail look-view')].map(view => view.label);
    const currentView = (el: RRApp) => el.renderRoot.querySelector<LookView>('look-view[current]')?.label;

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

    // Autosave (#381): at once on Cmd+S, a switch between the editor and the
    // live view, a settings dialog that closes, or a hidden tab. The 10 s
    // after the last edit is `serviceSave.test.ts`'s.
    describe('autosave', () => {
      const puts = () => seen.filter(call => call === 'PUT /live/archive/manifest.json');

      afterEach(() => {
        vi.useRealTimers();
        Object.defineProperty(document, 'visibilityState', { value: 'visible', configurable: true });
      });

      it('saves at once on Cmd+S, quietly', async () => {
        writable();
        const { el, notify } = await mounted();
        await session(el)!.editLayout({ name: 'One', scale: 'N' });
        notify.mockClear();

        saveKey();

        await vi.waitFor(() => expect(session(el)!.history.isDirty).toBe(false));
        expect(puts()).toHaveLength(1);
        expect(notify).not.toHaveBeenCalled();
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
        const reload = vi.fn();
        vi.stubGlobal('location', { href: location.href, origin: location.origin, reload });
        await session(el)!.editLayout({ name: 'Renamed', scale: 'N' });
        vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });

        saveKey();

        await vi.waitFor(() =>
          expect(notify).toHaveBeenCalledWith(
            expect.stringContaining('changed on another page'),
            'danger',
            'exclamation-diamond',
            Infinity
          )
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

      /** The settings dialog closed as the person closes it, which fires `rr-settings-close`. */
      async function closeDialog(el: RRApp) {
        await vi.waitFor(() => expect(settings(el).open).toBe(true));
        settings(el).hide();
        await vi.waitFor(() => expect(settings(el).open).toBe(false));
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

      it('creates nothing while the dialog stays open, even after the autosave time', async () => {
        named('Riverton');
        const { el } = await opened();
        await vi.waitFor(() => expect(settings(el).open).toBe(true));
        vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });

        await enterHeight(el);
        await vi.advanceTimersByTimeAsync(AUTOSAVE_MS + 1000);

        expect(writes()).toEqual([]);
      });

      it('says another page created it first, and reloads, on a 412', async () => {
        serveNone({ error: 'archive/none', railroad: 'Riverton' }, { create: async () => new Response(null, { status: 412 }) });
        const { el, notify } = await opened();
        const reload = vi.fn();
        vi.stubGlobal('location', { href: location.href, origin: location.origin, reload });
        await enterHeight(el);
        vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });

        await closeDialog(el);

        await vi.waitFor(() =>
          expect(notify).toHaveBeenCalledWith(
            "Another page created this railroad's archive first. This page reloads, and the edits it had not saved are lost.",
            'danger',
            'exclamation-diamond',
            Infinity
          )
        );
        await vi.advanceTimersByTimeAsync(5000);
        expect(reload).toHaveBeenCalledTimes(1);
      });

      it('stays on Setup, says no railroad is loaded, opens no archive and offers no Live (#1903)', async () => {
        named(null);
        const { el } = await mounted(null);
        await new Promise(resolve => setTimeout(resolve, 20));
        await el.updateComplete;

        expect(currentView(el)).toBe('Setup');
        expect(viewLabels(el)).not.toContain('Live');
        expect(session(el)).to.be.null;
        expect(files(el)).to.be.null;
        expect(editor(el).shadowRoot!.querySelector('.placeholder')!.textContent!.trim()).toBe(
          NO_RAILROAD_MESSAGE
        );
        expect(writes()).toEqual([]);
      });

      it('stays on Setup, says so, opens no archive and offers no Live when the camera sends no picture to size one from (#1903)', async () => {
        serveNone({ error: 'archive/none', railroad: 'Riverton' }, { frame: false });
        const { el } = await mounted(null);
        await vi.waitFor(() =>
          expect(editor(el)?.shadowRoot!.querySelector('.placeholder')?.textContent!.trim()).toBe(
            NO_FRAME_MESSAGE
          )
        );
        expect(currentView(el)).toBe('Setup');
        expect(viewLabels(el)).not.toContain('Live');
        expect(session(el)).to.be.null;
      });

      it('opens the settings dialog over Setup, and offers no Live, on the fresh archive (#1903)', async () => {
        named('Riverton');
        const { el } = await mounted(null);
        await vi.waitFor(() => expect(settings(el).open).toBe(true));
        await el.updateComplete;

        expect(currentView(el)).toBe('Setup');
        expect(viewLabels(el)).not.toContain('Live');
        expect(editor(el).session).toBe(session(el));
      });

      it('offers Live once the first save creates the archive, and stays in the view on screen (#1903)', async () => {
        named('Riverton');
        const { el } = await mounted(null);
        await enterHeight(el);

        await closeDialog(el);

        await vi.waitFor(() => expect(files(el)!.creating).toBe(false));
        await el.updateComplete;
        expect(viewLabels(el)).toEqual(['Live', 'Setup', 'Label']);
        expect(currentView(el)).toBe('Setup');
      });
    });

    describe('Save on a service binding (#333)', () => {
      it("shows the service's refusal, kept until it is closed", async () => {
        serve(undefined, () =>
          new Response(JSON.stringify({ error: 'manifest/provenance' }), {
            status: 422,
            headers: { 'content-type': 'application/json' },
          })
        );
        const { el, notify } = await mounted();
        await session(el)!.editLayout({ name: 'Renamed', scale: 'N' });

        saveKey();

        await vi.waitFor(() =>
          expect(notify).toHaveBeenCalledWith(
            'The occupancy service refused the save: manifest/provenance',
            'danger',
            'exclamation-diamond',
            Infinity
          )
        );
      });

      it('reports a network failure as a failed save', async () => {
        serve(undefined, () => Promise.reject(new TypeError('Failed to fetch')));
        const { el, notify } = await mounted();
        const error = vi.spyOn(console, 'error').mockImplementation(() => {});
        await session(el)!.editLayout({ name: 'Renamed', scale: 'N' });

        saveKey();

        await vi.waitFor(() =>
          expect(notify).toHaveBeenCalledWith(
            'Save failed: TypeError: Failed to fetch',
            'danger',
            'exclamation-diamond'
          )
        );
        expect(error).toHaveBeenCalledWith('Failed to save archive', expect.any(TypeError));
      });
    });

    describe('Cmd/Ctrl+S (#326)', () => {
      async function mount(view = 'setup') {
        writable();
        const { el } = await mounted(view);
        const save = vi.spyOn(ServiceSave.prototype, 'saveNow').mockResolvedValue(undefined);
        onTestFinished(() => save.mockRestore());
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
        const { save } = await mount('live');
        expect(press({ metaKey: true }).defaultPrevented).toBe(false);
        expect(save).not.toHaveBeenCalled();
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
      async function inReview(start = writable) {
        start();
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

        saveKey();

        await vi.waitFor(() => expect(s.history.isDirty).toBe(false));
        expect(corpusManifestOf('bob/shed.r49').id).toBe('shed');
        expect(corpusManifestOf('bob/shed.r49').layout.tracks).toEqual([]);
        expect(standIn.writes()).toContain('PUT /live/corpus/bob/shed.r49/manifest.json');
        expect(standIn.writes().some(write => write.includes('/archive'))).toBe(false);
      });

      describe('a 412 while another corpus archive opens', () => {
        afterEach(() => vi.useRealTimers());

        /** Lets the page run what it has queued: the stand-in answers in macrotasks. */
        async function settle() {
          for (let i = 0; i < 50; i++) await new Promise(resolve => setImmediate(resolve));
        }

        /**
         * In Review on `bob/shed.r49`, a pick of `alice/yard.r49` held at its
         * manifest while a save of the shed gets a 412, then let through: the
         * page counts down to its reload with the shed still open.
         */
        async function pickedWhileReloading() {
          let holding = false;
          let release!: () => void;
          const held = new Promise<void>(resolve => (release = resolve));
          const { el, notify } = await inReview(() =>
            standInFor(servedFiles(), async key => {
              if (key === 'PUT /live/corpus/bob/shed.r49/manifest.json') return new Response(null, { status: 412 });
              if (holding && key === 'GET /live/corpus/alice/yard.r49/manifest.json') await held;
              return undefined;
            })
          );
          await pick(el, 'bob/shed.r49');
          vi.stubGlobal('location', { href: location.href, origin: location.origin, reload: vi.fn() });
          vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
          holding = true;
          [...list(el)!.shadowRoot!.querySelectorAll<HTMLElement>('.archive')].find(r => r.title === 'alice/yard.r49')!.click();
          await settle();
          await session(el)!.editLayout({ name: 'Renamed', scale: 'N' });
          saveKey();
          await vi.waitFor(() =>
            expect(notify).toHaveBeenCalledWith(
              expect.stringContaining('changed on another page'),
              'danger',
              'exclamation-diamond',
              Infinity
            )
          );
          release();
          await settle();
          await el.updateComplete;
          expect(session(el)!.archive.getManifest().id).toBe('shed');
          return { el, notify };
        }

        it('saves nothing while the page counts down to its reload', async () => {
          const { el } = await pickedWhileReloading();
          const s = session(el)!;
          await s.history.record('delete track', { kind: 'layout' }, () => {
            s.archive.getManifest().layout.tracks = [];
          });

          saveKey();
          await settle();

          expect(standIn.writes().filter(write => write.includes('/corpus/'))).toEqual([]);
          expect(s.history.isDirty).toBe(true);
        });

        it('leaves no archive while the page counts down to its reload', async () => {
          const { el, notify } = await pickedWhileReloading();
          const before = seen.length;

          pressCommand(command(el, 'corpus-back')!);
          await settle();

          expect(seen.slice(before)).toEqual([]);
          expect(session(el)!.archive.getManifest().id).toBe('shed');
          expect(notify).not.toHaveBeenCalledWith(
            'The edits on this archive are not saved yet, so no other archive was opened.',
            'warning',
            'exclamation-triangle',
            Infinity
          );
        });
      });

      it('opens no other archive while an edit on the one open is not saved', async () => {
        const { el, notify } = await inReview();
        await pick(el, 'bob/shed.r49');
        const s = session(el)!;
        await s.history.record('delete track', { kind: 'layout' }, () => {
          s.archive.getManifest().layout.tracks = [];
        });
        standIn.override(request => (request.method === 'PUT' ? new Response(null, { status: 403 }) : undefined));

        pressCommand(command(el, 'corpus-back')!);

        await vi.waitFor(() =>
          expect(notify).toHaveBeenCalledWith(
            'The edits on this archive are not saved yet, so no other archive was opened.',
            'warning',
            'exclamation-triangle',
            Infinity
          )
        );
        expect(session(el)).toBe(s);
        expect(s.history.isDirty).toBe(true);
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

      describe('paths between the archives (#1946)', () => {
        const id = (el: RRApp) => session(el)!.archive.getManifest().id;
        const back = (el: RRApp) => pressCommand(command(el, 'corpus-back')!);
        const placeholder = (el: RRApp) =>
          editor(el).shadowRoot!.querySelector('.placeholder')?.textContent!.trim();
        /** Clicks the corpus archive at `path` in the list. */
        const click = (el: RRApp, path: string) =>
          [...list(el)!.shadowRoot!.querySelectorAll<HTMLElement>('.archive')].find(r => r.title === path)!.click();
        const CORPUS_MANIFEST = (path: string) => `GET /live/corpus/${path}/manifest.json`;

        /** Lets the page run what it has queued: the stand-in answers in macrotasks. */
        async function settle(el: RRApp) {
          for (let i = 0; i < 50; i++) await new Promise(resolve => setImmediate(resolve));
          await el.updateComplete;
        }

        /**
         * A service whose answers a test changes while the page is open: `hold`
         * keeps each request of a key waiting until the function it returns is
         * called, and `answers` answers a key itself.
         */
        function steered() {
          const held = new Map<string, Promise<void>>();
          const answers = new Map<string, () => Response | Error>();
          const start = () =>
            standInFor(servedFiles(), async key => {
              await held.get(key);
              const canned = answers.get(key)?.();
              if (canned instanceof Error) throw canned;
              return canned;
            });
          const hold = (key: string) => {
            let release!: () => void;
            held.set(key, new Promise<void>(resolve => (release = resolve)));
            return () => {
              held.delete(key);
              release();
            };
          };
          return { start, hold, answers };
        }

        /** The band, the list, the rail and the files all say `path` is the archive open. */
        function expectCorpus(el: RRApp, path: string) {
          expect(id(el)).toBe(path.split('/')[1].replace('.r49', ''));
          expect(files(el)!.folder).toBe(`corpus/${path}`);
          expect(readings(el)).toContain(`corpus ${path}`);
          expect(readings(el)).not.toContain('occupancy service');
          expect(views(el)).not.toContain('Live');
          expect(command(el, 'corpus-back')).not.toBeNull();
        }

        /** The band, the rail and the files all say the box's archive is open. */
        function expectBox(el: RRApp) {
          expect(id(el)).toBe('archive');
          expect(files(el)!.folder).toBe('archive');
          expect(readings(el)).toContain('occupancy service');
          expect(views(el)).toContain('Live');
          expect(command(el, 'corpus-back')).toBeNull();
        }

        it('leaves the corpus archive open, saving to its own face, where the load of the box\'s fails', async () => {
          const { start, answers } = steered();
          const { el, notify } = await inReview(start);
          await pick(el, 'bob/shed.r49');
          answers.set('GET /live/archive/', () => new Error('offline'));

          back(el);
          await vi.waitFor(() =>
            expect(notify).toHaveBeenCalledWith(expect.stringContaining('Load failed'), 'danger', 'exclamation-octagon')
          );
          await settle(el);

          expectCorpus(el, 'bob/shed.r49');
          const s = session(el)!;
          await s.history.record('delete track', { kind: 'layout' }, () => {
            s.archive.getManifest().layout.tracks = [];
          });
          saveKey();
          await vi.waitFor(() => expect(s.history.isDirty).toBe(false));
          expect(corpusManifestOf('bob/shed.r49').layout.tracks).toEqual([]);
          expect(standIn.writes().some(write => write.includes('/archive'))).toBe(false);
        });

        /** Takes the track out of the corpus archive open, as an edit does. */
        async function deleteTrack(el: RRApp) {
          const s = session(el)!;
          await s.history.record('delete track', { kind: 'layout' }, () => {
            s.archive.getManifest().layout.tracks = [];
          });
        }
        const tracksOnService = (path: string) => corpusManifestOf(path).layout.tracks;
        const UNSAVED = [expect.stringContaining('not saved yet'), 'warning', 'exclamation-triangle', Infinity];

        it('saves an edit made while the box\'s archive loads, then opens it', async () => {
          const { start, hold } = steered();
          const { el } = await inReview(start);
          await pick(el, 'bob/shed.r49');
          const release = hold('GET /live/archive/');
          back(el);
          await settle(el);
          await deleteTrack(el);

          release();
          await settle(el);

          expectBox(el);
          expect(tracksOnService('bob/shed.r49')).toEqual([]);
        });

        it('saves an edit made while the page waits for a camera picture, then has no archive open', async () => {
          const { start, answers } = steered();
          const { el } = await inReview(start);
          await pick(el, 'bob/shed.r49');
          answers.set(
            'GET /live/archive/manifest.json',
            () =>
              new Response(JSON.stringify({ error: 'archive/none', railroad: 'Riverton' }), {
                status: 404,
                headers: { 'content-type': 'application/json' },
              })
          );
          let noPicture!: (frame: null) => void;
          const picture = new Promise<null>(resolve => (noPicture = resolve));
          (el as unknown as { _camera: { next(): Promise<null> } })._camera.next = () => picture;
          back(el);
          await settle(el);
          await deleteTrack(el);

          noPicture(null);
          await settle(el);

          expect(session(el)).toBeNull();
          expect(tracksOnService('bob/shed.r49')).toEqual([]);
        });

        it('saves an edit made while a corpus archive loads, then opens it', async () => {
          const { start, hold } = steered();
          const { el } = await inReview(start);
          await pick(el, 'bob/shed.r49');
          const release = hold(CORPUS_MANIFEST('alice/yard.r49'));
          click(el, 'alice/yard.r49');
          await settle(el);
          await deleteTrack(el);

          release();
          await settle(el);

          expectCorpus(el, 'alice/yard.r49');
          expect(tracksOnService('bob/shed.r49')).toEqual([]);
        });

        for (const { to, key, go } of [
          { to: "the box's archive", key: 'GET /live/archive/', go: back },
          {
            to: 'a corpus archive',
            key: CORPUS_MANIFEST('alice/yard.r49'),
            go: (el: RRApp) => click(el, 'alice/yard.r49'),
          },
        ]) {
          it(`keeps the archive open where an edit made while ${to} loads does not save`, async () => {
            const { start, hold, answers } = steered();
            const { el, notify } = await inReview(start);
            await pick(el, 'bob/shed.r49');
            const release = hold(key);
            go(el);
            await settle(el);
            await deleteTrack(el);
            answers.set('PUT /live/corpus/bob/shed.r49/manifest.json', () => new Response(null, { status: 403 }));

            release();
            await settle(el);

            expectCorpus(el, 'bob/shed.r49');
            expect(session(el)!.history.isDirty).toBe(true);
            expect(notify).toHaveBeenCalledWith(...UNSAVED);
          });
        }

        it('goes back to the box\'s archive where the command is pressed while a picked archive waits for a save', async () => {
          const { start, hold } = steered();
          const { el, notify } = await inReview(start);
          await pick(el, 'bob/shed.r49');
          const release = hold(CORPUS_MANIFEST('alice/yard.r49'));
          click(el, 'alice/yard.r49');
          await settle(el);
          await deleteTrack(el);
          const save = hold('PUT /live/corpus/bob/shed.r49/manifest.json');
          release();
          await settle(el);
          back(el);
          await settle(el);

          save();
          await settle(el);

          expectBox(el);
          expect(tracksOnService('bob/shed.r49')).toEqual([]);
          expect(notify).not.toHaveBeenCalledWith(...UNSAVED);
        });

        it('opens no archive that a later request overtakes while it waits for a save', async () => {
          const { start, hold } = steered();
          const { el } = await inReview(start);
          await pick(el, 'bob/shed.r49');
          const yard = hold(CORPUS_MANIFEST('alice/yard.r49'));
          const box = hold('GET /live/archive/');
          click(el, 'alice/yard.r49');
          await settle(el);
          back(el);
          await settle(el);
          await deleteTrack(el);
          const save = hold('PUT /live/corpus/bob/shed.r49/manifest.json');
          box();
          await settle(el);
          yard();
          await settle(el);

          save();
          await settle(el);

          expectBox(el);
          expect(tracksOnService('bob/shed.r49')).toEqual([]);
        });

        it('keeps an edit made while the archive open is read again', async () => {
          const { start, hold } = steered();
          const { el, notify } = await inReview(start);
          await pick(el, 'bob/shed.r49');
          const release = hold('GET /live/corpus/bob/shed.r49/');
          click(el, 'bob/shed.r49');
          await settle(el);
          await deleteTrack(el);

          release();
          await settle(el);

          expectCorpus(el, 'bob/shed.r49');
          expect(session(el)!.archive.getManifest().layout.tracks).toEqual([]);
          await session(el)!.editLayout({ name: 'Renamed', scale: 'N' });
          saveKey();
          await vi.waitFor(() => expect(corpusManifestOf('bob/shed.r49').layout.name).toBe('Renamed'));
          expect(notify).not.toHaveBeenCalledWith(expect.stringContaining('changed on another page'), 'danger', 'exclamation-diamond', Infinity);
        });

        it('shows no edit saved and then undone while the archive open is read again', async () => {
          const { start, hold } = steered();
          const { el } = await inReview(start);
          await pick(el, 'bob/shed.r49');
          const release = hold(CORPUS_MANIFEST('bob/shed.r49'));
          click(el, 'bob/shed.r49');
          await settle(el);
          await deleteTrack(el);
          saveKey();
          await vi.waitFor(() => expect(session(el)!.history.isDirty).toBe(false));
          await session(el)!.history.undo();

          release();
          await settle(el);

          expectCorpus(el, 'bob/shed.r49');
          expect(tracksOnService('bob/shed.r49')).toHaveLength(1);
          expect(session(el)!.archive.getManifest().layout.tracks).toHaveLength(1);
          await session(el)!.editLayout({ name: 'Renamed', scale: 'N' });
          saveKey();
          await settle(el);
          expect(corpusManifestOf('bob/shed.r49').layout.name).toBe('Renamed');
        });

        describe('a statistics row whose top archive is open', () => {
          beforeEach(() => {
            corpus = corpusOptions({ shed: [{ track: 0, carClass: 'stock.loco' }] });
          });

          /** Picks the row of the car class `stock.loco`, whose top archive is the shed. */
          async function pickLoco(el: RRApp) {
            const table = el.renderRoot.querySelector<RRStatisticsTable>('rr-statistics-table')!;
            await vi.waitFor(() => expect(table.table).not.toBeNull());
            await table.updateComplete;
            [...table.shadowRoot!.querySelectorAll<HTMLElement>('button.pick')]
              .find(button => button.textContent!.trim() === 'stock.loco')!
              .click();
            await settle(el);
          }

          it('stays open where the row is picked while the box\'s archive loads', async () => {
            const { start, hold } = steered();
            const { el } = await inReview(start);
            await pick(el, 'bob/shed.r49');
            const release = hold('GET /live/archive/');
            back(el);
            await settle(el);
            await pickLoco(el);

            release();
            await settle(el);

            expectCorpus(el, 'bob/shed.r49');
          });

          it('is still read again after main where the row is picked meanwhile', async () => {
            const { start, hold } = steered();
            const { el } = await inReview(start);
            await pick(el, 'bob/shed.r49');
            const before = session(el);
            const release = hold('GET /live/corpus/bob/shed.r49/');
            pressCommand(command(el, 'corpus-main')!);
            await settle(el);
            // The count reads the same list, so the pick is told of the count directly.
            (el as unknown as { _countPicked(): Promise<unknown> })._countPicked = async () => [
              { path: 'bob/shed.r49', findings: 1 },
            ];
            await pickLoco(el);

            release();
            await settle(el);

            expect(session(el)).not.toBe(before);
            expectCorpus(el, 'bob/shed.r49');
          });
        });

        it('names the corpus archive until the box\'s has loaded', async () => {
          const { start, hold } = steered();
          const { el } = await inReview(start);
          await pick(el, 'bob/shed.r49');
          const release = hold('GET /live/archive/');

          back(el);
          await settle(el);
          expectCorpus(el, 'bob/shed.r49');

          release();
          await settle(el);
          expectBox(el);
        });

        for (const { what, railroad, message } of [
          { what: 'no archive and no camera picture', railroad: 'Riverton', message: NO_FRAME_MESSAGE },
          { what: 'no railroad loaded', railroad: null, message: NO_RAILROAD_MESSAGE },
        ]) {
          it(`has no archive open after going back to a service with ${what}`, async () => {
            const { start, answers } = steered();
            const { el } = await inReview(start);
            await pick(el, 'bob/shed.r49');
            answers.set(
              'GET /live/archive/manifest.json',
              () =>
                new Response(JSON.stringify({ error: 'archive/none', railroad }), {
                  status: 404,
                  headers: { 'content-type': 'application/json' },
                })
            );
            (el as unknown as { _camera: { next(): Promise<null> } })._camera.next = async () => null;

            back(el);
            await vi.waitFor(() => expect(session(el)).toBeNull());
            await settle(el);

            expect(files(el)).toBeNull();
            expect(placeholder(el)).toBe(message);
            expect(list(el)!.open).toBeNull();
            expect(command(el, 'corpus-back')).toBeNull();
            expect(views(el)).not.toContain('Live');
          });
        }

        it('keeps a corpus archive opened before the first load of the box\'s ends, and goes back to the box\'s after', async () => {
          const { start, hold } = steered();
          const release = hold('GET /live/archive/');
          const { el } = await inReview(start);
          expect(session(el)).toBeNull();
          await pick(el, 'bob/shed.r49');

          release();
          await settle(el);
          expectCorpus(el, 'bob/shed.r49');

          back(el);
          await settle(el);
          expectBox(el);
        });

        it('opens the box\'s archive where a corpus archive picked during its first load fails', async () => {
          const { start, hold, answers } = steered();
          const release = hold('GET /live/archive/');
          answers.set(CORPUS_MANIFEST('bob/shed.r49'), () => new Response(null, { status: 500 }));
          const { el } = await inReview(start);
          click(el, 'bob/shed.r49');
          await settle(el);

          release();
          await settle(el);

          expectBox(el);
        });

        it('keeps the corpus archive picked last where the one picked before it loads later', async () => {
          const { start, hold } = steered();
          const { el } = await inReview(start);
          const release = hold(CORPUS_MANIFEST('alice/yard.r49'));
          click(el, 'alice/yard.r49');
          await settle(el);
          await pick(el, 'bob/shed.r49');

          release();
          await settle(el);

          expectCorpus(el, 'bob/shed.r49');
        });

        it('goes back to the box\'s archive where a corpus archive picked before it loads later', async () => {
          const { start, hold } = steered();
          const { el } = await inReview(start);
          await pick(el, 'bob/shed.r49');
          const release = hold(CORPUS_MANIFEST('alice/yard.r49'));
          click(el, 'alice/yard.r49');
          await settle(el);
          back(el);
          await settle(el);

          release();
          await settle(el);

          expectBox(el);
        });

        it('opens the box\'s archive once where the command is pressed twice', async () => {
          const { start, hold } = steered();
          const { el } = await inReview(start);
          await pick(el, 'bob/shed.r49');
          const release = hold('GET /live/archive/');
          back(el);
          back(el);
          await settle(el);
          const opened = vi.spyOn(el as unknown as { _open: () => void }, '_open');

          release();
          await settle(el);

          expectBox(el);
          expect(opened).toHaveBeenCalledTimes(1);
        });

        it('opens no corpus archive whose load ends after a switch to Live', async () => {
          const { start, hold } = steered();
          const { el } = await inReview(start);
          const release = hold(CORPUS_MANIFEST('bob/shed.r49'));
          click(el, 'bob/shed.r49');
          await settle(el);
          await switchTo(el, 'live');

          release();
          await settle(el);

          expectLive(el);
        });

        /** The page is in Live with the box's archive open. */
        function expectLive(el: RRApp) {
          expect(el.renderRoot.querySelector('rr-live-view')).not.toBeNull();
          expect(id(el)).toBe('archive');
          expect(readings(el)).toContain('occupancy service');
          expect(views(el)).toContain('Live');
        }

        it('keeps a corpus archive opened while the box\'s new reference image is read', async () => {
          const { start, hold } = steered();
          const { el } = await inReview(start);
          vi.stubGlobal('createImageBitmap', vi.fn(async () => ({ width: 640, height: 480, close() {} })));
          const app = el as unknown as { _camera: { next(): Promise<unknown> }; _takeReference(): Promise<void> };
          app._camera.next = async () => ({ id: 'f-1', bytes: new NodeBlob([new Uint8Array([9])]) });
          const release = hold('GET /live/archive/');
          const taken = app._takeReference();
          await vi.waitFor(() => expect(seen).toContain('POST /live/reference'));
          await settle(el);
          await pick(el, 'bob/shed.r49');

          release();
          await taken;
          await settle(el);

          expectCorpus(el, 'bob/shed.r49');
        });

        it('saves nothing of a new reference image\'s archive that opens while the page counts down to its reload', async () => {
          const { start, hold, answers } = steered();
          const { el, notify } = await inReview(start);
          vi.stubGlobal('createImageBitmap', vi.fn(async () => ({ width: 640, height: 480, close() {} })));
          vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
          onTestFinished(() => void vi.useRealTimers());
          const app = el as unknown as { _camera: { next(): Promise<unknown> }; _takeReference(): Promise<void> };
          app._camera.next = async () => ({ id: 'f-1', bytes: new NodeBlob([new Uint8Array([9])]) });
          const release = hold('GET /live/archive/');
          const before = session(el);
          const taken = app._takeReference();
          await settle(el);
          let puts = 0;
          answers.set('PUT /live/archive/manifest.json', () => {
            puts++;
            return new Response(null, { status: 412 });
          });
          await session(el)!.editLayout({ name: 'One', scale: 'N' });
          saveKey();
          await settle(el);
          expect(notify).toHaveBeenCalledWith(expect.stringContaining('changed on another page'), 'danger', 'exclamation-diamond', Infinity);
          expect(puts).toBe(1);

          release();
          await taken;
          expect(session(el)).not.toBe(before);
          await session(el)!.editLayout({ name: 'Two', scale: 'N' });
          saveKey();
          await settle(el);

          expect(puts).toBe(1);
          expect(session(el)!.history.isDirty).toBe(true);
        });

        it('goes back to the box\'s archive where the copy is brought to main meanwhile', async () => {
          const { start, hold } = steered();
          const { el } = await inReview(start);
          await pick(el, 'bob/shed.r49');
          const main = hold('POST /live/corpus/main');
          const corpusAgain = hold(CORPUS_MANIFEST('bob/shed.r49'));
          const box = hold('GET /live/archive/');
          pressCommand(command(el, 'corpus-main')!);
          await settle(el);
          back(el);
          await settle(el);
          main();
          await settle(el);

          box();
          await settle(el);
          corpusAgain();
          await settle(el);

          expectBox(el);
        });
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
            detector: { state: 'ok', engine: 'openvino', device: 'CPU', every_s: 10, paused: false },
            classifier: { engine: 'openvino', device: 'GPU', paused: false },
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

      /** A service whose every `latest` carries `fields`, or what `fields` gives for that answer's number. */
      function serveLatest(fields: Record<string, unknown> | ((frame: number) => Record<string, unknown>)) {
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
            ...(typeof fields === 'function' ? fields(frames) : fields),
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
        serveLatest({ classifier: { engine: 'openvino', device: 'GPU', paused: false } });
        const { el } = await mounted('live');
        // The Classifier switch shows once an answer has landed.
        const rail = () => el.renderRoot.querySelector('rr-live-rail')?.shadowRoot;
        await vi.waitFor(() =>
          expect([...(rail()?.querySelectorAll('sl-switch') ?? [])].map(s => s.textContent!.trim())).toContain('Classifier')
        );

        expect(delay(el)).toBeUndefined();
      });

      it('follows each answer without fitting the calibration again (#1911)', async () => {
        // 2272 px over 1435 mm in N scale => DPT 14.2. With a camera height the
        // settings dialog's check fits the calibration too.
        served.layout.calibration = {
          points: [
            { px: { x: 0, y: 0 }, world: { x: 0, y: 0, z: 0 } },
            { px: { x: 2272, y: 0 }, world: { x: 1435, y: 0, z: 0 } },
          ],
          camera_height_mm: 1150,
        };
        // Each answer's median is its number, so the band changes with each one.
        serveLatest(frame => ({ delays: { ...DELAYS, median_ms: frame } }));
        const asked = () => vi.mocked(global.fetch).mock.calls.filter(([url]) => String(url).includes('/latest')).length;
        const { el } = await mounted('live');
        await vi.waitFor(() => expect(delay(el)).toBeDefined(), { timeout: 500 });
        const fits = vi.mocked(calibrationFit).mock.calls.length;
        const shown = delay(el)!.textContent!.trim();
        const answered = asked();

        await vi.waitFor(() => expect(asked()).toBeGreaterThan(answered + 3), { timeout: 500 });
        await el.updateComplete;

        expect(delay(el)!.textContent!.trim()).not.toBe(shown);
        expect(vi.mocked(calibrationFit).mock.calls.length).toBe(fits);
        expect(readings(el)[0]).toBe('DPT 14.2');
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

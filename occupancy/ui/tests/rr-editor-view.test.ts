import { describe, it, expect, vi, beforeEach } from 'vitest';
import type { MockInstance } from 'vitest';
import { fixture, fixtureCleanup, html } from '@open-wc/testing';
import { MANIFEST_VERSION, R49Archive, getDPT, type ManifestData } from '@rails49/r49';
import { archiveOf } from './archiveFixture.js';
import type { ReferencePoint, CarLabel, Point, Sensor, WorldPoint } from '@rails49/r49';
import { EditSession } from '../src/editSession.js';
import type { EditView } from '../src/tools.js';
import { HIGHLIGHT_DURATION_MS } from '../src/highlight.js';
import { classChoices, rootClass } from '../src/vocabulary.js';
import '../src/rr-editor-view.js';
import { RREditorView } from '../src/rr-editor-view.js';
// The three steps of an image add are `imageAdd.ts`'s, shared with `rr-app`'s
// camera button.
import { portraitRefusal, sizeRefusal } from '../src/imageAdd.js';
import { readExifOrientation } from '../src/exifOrientation.js';
import { jpeg, jpegWithOrientation } from './jpegFixture.ts';
import type { RRCalibrationDialog } from '../src/rr-calibration-dialog.js';
import type { RRSensorDialog } from '../src/rr-sensor-dialog.js';
import type { RRBlockDialog } from '../src/rr-block-dialog.js';
import { BLOCK_REFUSALS } from '../src/block.js';
import type { RRContextMenu } from '../src/rr-context-menu.js';
import type { NotifyDetail } from '../src/rr-editor-view.js';
import type { SlCheckbox, SlInput } from '@shoelace-style/shoelace';
import type { Rect } from '../src/geometry.js';
import { MIDDLE_CLICK } from '../src/trackChain.js';
import { refusalText } from '../src/trackHint.js';


// The image size and the thumbnail are mocked: they need `createImageBitmap`
// and `OffscreenCanvas`, and jsdom has neither. `imageSize.test.ts` and
// `thumbnail.test.ts` cover them.
const THUMBNAIL = new Blob(['thumbnail'], { type: 'image/jpeg' });
const makeThumbnail = vi.fn(async (_image: Blob) => THUMBNAIL);

// The size `imageSize` reports is the resolution the test archive declares, so
// an add is accepted; a test about an image of another size says so with
// `mockResolvedValueOnce`, because that is what is refused (#260).
const imageSize = vi.fn(async (_bytes: Uint8Array) => ({ width: 100, height: 100 }));
vi.mock('../src/imageSize.js', () => ({
  imageSize: (bytes: Uint8Array) => imageSize(bytes),
}));

vi.mock('../src/thumbnail.js', () => ({
  makeThumbnail: (image: Blob) => makeThumbnail(image),
}));

// Mock ResizeObserver for RRViewer
global.ResizeObserver = vi.fn().mockImplementation(function () {
  return {
    observe: vi.fn(),
    unobserve: vi.fn(),
    disconnect: vi.fn(),
  };
});

// Mock IntersectionObserver for Shoelace
global.IntersectionObserver = vi.fn().mockImplementation(function () {
  return {
    observe: vi.fn(),
    unobserve: vi.fn(),
    disconnect: vi.fn(),
  };
});

// Mock matchMedia for Shoelace
window.matchMedia = vi.fn().mockImplementation(query => ({
  matches: false,
  media: query,
  onchange: null,
  addListener: vi.fn(),
  removeListener: vi.fn(),
  addEventListener: vi.fn(),
  removeEventListener: vi.fn(),
  dispatchEvent: vi.fn(),
}));

// Mock getAnimations/animate for Shoelace
if (!Element.prototype.getAnimations) {
  Element.prototype.getAnimations = vi.fn().mockReturnValue([]);
}
if (!Element.prototype.animate) {
  Element.prototype.animate = vi.fn().mockImplementation(() => ({
    finished: Promise.resolve(),
    cancel: vi.fn(),
    pause: vi.fn(),
    play: vi.fn(),
    reverse: vi.fn(),
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  }));
}


/** A version 5 manifest named `name`, `size` pixels square, whose reference image is `reference`. */
function manifestOf(name: string, size: number, reference: string): ManifestData {
  return {
    version: MANIFEST_VERSION,
    id: 'archive',
    layout: { name, scale: 'N', calibration: { points: [] } },
    camera: { resolution: { width: size, height: size } },
    reference,
  };
}

describe('rr-editor-view', () => {
  let archive: R49Archive;

  /** Adds an image under `images/`, with no labels. */
  async function addImage(filename: string) {
    await archive.addImage(filename, new Uint8Array());
  }

  /** Takes every image out of the archive, the reference image too, as an archive whose reference is missing. */
  function emptyArchive() {
    for (const image of archive.getImages()) archive.removeImage(image.filename);
  }

  beforeEach(async () => {
    archive = await archiveOf({ manifest: manifestOf('Test Layout', 100, 'frame1.jpg'), images: ['frame1.jpg'] });

    // Mock getImage to return empty data
    vi.spyOn(archive, 'getImage').mockResolvedValue(new Uint8Array());

    // Mock URL.createObjectURL
    global.URL.createObjectURL = vi.fn().mockReturnValue('blob:mock-url');
    global.URL.revokeObjectURL = vi.fn();
  });

  /** The editor on `archive` in `view`, without stubbing its dialogs. */
  async function render(on: R49Archive = archive, view: EditView = 'label') {
    const session = new EditSession(on);
    session.setView(view);
    return fixture<RREditorView>(html`
      <rr-editor-view .session=${session}></rr-editor-view>
    `);
  }

  it('is defined', () => {
    const el = document.createElement('rr-editor-view');
    expect(el).to.be.instanceOf(RREditorView);
  });

  it('renders placeholder when no session is provided', async () => {
    const el = await fixture<RREditorView>(html`<rr-editor-view></rr-editor-view>`);
    expect(el.shadowRoot!.textContent).to.contain('No archive loaded');
  });

  it('says the sentence it is given in place of its own, with no session (#382)', async () => {
    const el = await fixture<RREditorView>(
      html`<rr-editor-view .emptyMessage=${'No railroad is loaded.'}></rr-editor-view>`
    );
    expect(el.shadowRoot!.querySelector('.placeholder')!.textContent!.trim()).toBe(
      'No railroad is loaded.'
    );
  });

  it('renders components when a session is provided', async () => {
    const el = await render();

    expect(el.shadowRoot!.querySelector('rr-viewer')).to.exist;
    expect(el.shadowRoot!.querySelector('rr-thumbnail-bar')).to.exist;
  });

  describe('the views (#458)', () => {
    beforeEach(async () => {
      await addImage('images/img2.jpg');
    });

    const bar = (el: RREditorView) => el.shadowRoot!.querySelector('rr-thumbnail-bar');

    it('shows the reference image in Setup, with no thumbnail of another image and no completeness control', async () => {
      const el = await render(archive, 'setup');
      el.session!.selectImage('images/img2.jpg');
      await el.updateComplete;

      expect(el.session!.image!.filename).toBe('frame1.jpg');
      expect(bar(el)).to.be.null;
      expect(el.shadowRoot!.querySelector('.complete-bar')).to.be.null;
    });

    it('shows every image in Label, with capture, adding from files and the completeness control', async () => {
      const el = await render(archive, 'label');
      await bar(el)!.updateComplete;

      expect(bar(el)!.images).toHaveLength(2);
      expect(bar(el)!.addable).toBe(true);
      expect(bar(el)!.shadowRoot!.querySelectorAll('.add-btn')).toHaveLength(2);
      expect(el.shadowRoot!.querySelector('.complete-bar')).to.exist;
    });

    it('offers adding from files and no capture in Label on a corpus archive (#463)', async () => {
      const el = await render(archive, 'label');
      el.capturable = false;
      await el.updateComplete;
      await bar(el)!.updateComplete;

      expect(bar(el)!.capturable).toBe(false);
      const buttons = [...bar(el)!.shadowRoot!.querySelectorAll('.add-btn')];
      expect(buttons).toHaveLength(1);
      expect(buttons[0].querySelector('sl-icon')!.getAttribute('name')).toBe('folder-plus');
    });

    it('shows every image in Review, with no add and no completeness control', async () => {
      const el = await render(archive, 'review');

      expect(bar(el)!.images).toHaveLength(2);
      expect(bar(el)!.addable).toBe(false);
      expect(el.shadowRoot!.querySelector('.complete-bar')).to.be.null;
    });

    describe('the reference image\'s cars (#1874)', () => {
      /** Two cars coupled at x = 40, on the reference image. */
      const coupled: CarLabel[] = [
        { id: 'car-a', class: 'stock', provenance: 'human', p0: { x: 10, y: 50 }, p1: { x: 40, y: 50 } },
        { id: 'car-b', class: 'stock', provenance: 'human', p0: { x: 40, y: 50 }, p1: { x: 70, y: 50 } },
      ];

      beforeEach(() => {
        archive.getImages().find(image => image.filename === 'frame1.jpg')!.labels = coupled;
      });

      const viewer = (el: RREditorView) => el.shadowRoot!.querySelector('rr-viewer')!;

      it('gives the viewer no cars, couplings or pending car in Setup', async () => {
        const el = await render(archive, 'setup');
        await viewer(el).updateComplete;

        expect(viewer(el).cars).to.deep.equal([]);
        expect(viewer(el).pendingCar).to.equal(null);
        expect(viewer(el).shadowRoot!.querySelectorAll('.car, .coupler')).toHaveLength(0);
      });

      for (const view of ['label', 'review'] as const) {
        it(`gives the viewer the image's cars in ${view}`, async () => {
          const el = await render(archive, view);
          el.session!.selectImage('frame1.jpg');
          await el.updateComplete;
          await viewer(el).updateComplete;

          expect(viewer(el).cars).to.deep.equal(coupled);
          expect(viewer(el).shadowRoot!.querySelectorAll('.car')).toHaveLength(2);
          expect(viewer(el).shadowRoot!.querySelectorAll('.coupler')).toHaveLength(1);
        });
      }
    });
  });

  describe('DPT (#1857)', () => {
    // DPT is a reading in rr-app's band.
    it('renders no DPT bar and no minimum warning at the classifier\'s DPT', async () => {
      // 2560 px over 1435 mm in N scale (gauge 1435/160 mm) => DPT 16.0.
      archive.getManifest().layout.calibration.points = [
        { px: { x: 0, y: 0 }, world: { x: 0, y: 0, z: 0 } },
        { px: { x: 2560, y: 0 }, world: { x: 1435, y: 0, z: 0 } },
      ];
      const el = await mount();

      expect(getDPT(archive.getManifest())!.toFixed(1)).toBe('16.0');
      expect(el.shadowRoot!.querySelector('.dpt-bar')).to.be.null;
      expect(el.shadowRoot!.textContent).not.to.contain('DPT');
      expect(el.shadowRoot!.textContent).not.to.contain('minimum');
    });
  });

  describe('the frame-mismatch warning (#41)', () => {
    /** What `rr-viewer` emits when the media reports its own size. */
    function reportMedia(
      el: RREditorView,
      media: { width: number; height: number },
      aspectMismatch: boolean
    ) {
      el.shadowRoot!.querySelector('rr-viewer')!.dispatchEvent(
        new CustomEvent('rr-media-frame', {
          detail: { media, frame: { width: 100, height: 100 }, aspectMismatch },
          bubbles: true,
          composed: true,
        })
      );
    }

    it('says nothing while the image is the shape the archive declares', async () => {
      const el = await render();
      reportMedia(el, { width: 400, height: 400 }, false);
      await el.updateComplete;

      expect(el.shadowRoot!.querySelector('.frame-warning')).to.not.exist;
    });

    it('names both sizes when the shapes disagree', async () => {
      // The two numbers are what says which half is wrong: a re-cropped photo
      // and a mis-typed `camera.resolution` read identically without them.
      const el = await render();
      reportMedia(el, { width: 200, height: 100 }, true);
      await el.updateComplete;

      const bar = el.shadowRoot!.querySelector('.frame-warning')!;
      expect(bar).to.exist;
      expect(bar.textContent).to.contain('200×100');
      expect(bar.textContent).to.contain('100×100');
    });

    it('clears the warning when another image is selected', async () => {
      // It belongs to the image that earned it; the next one reports its own
      // size when it decodes, and one that never decodes must not inherit this.
      const el = await render();
      reportMedia(el, { width: 200, height: 100 }, true);
      await el.updateComplete;

      el.shadowRoot!.querySelector('rr-thumbnail-bar')!.dispatchEvent(
        new CustomEvent('rr-image-select', { detail: { index: 0 }, bubbles: true, composed: true })
      );
      await el.updateComplete;

      expect(el.shadowRoot!.querySelector('.frame-warning')).to.not.exist;
    });

    it('does not block editing', async () => {
      // The archive is inconsistent, and the labeler still has work to do on it.
      const el = await render();
      reportMedia(el, { width: 200, height: 100 }, true);
      await el.updateComplete;

      expect(el.shadowRoot!.querySelector('rr-viewer')).to.exist;
    });
  });

  describe('drift (ADR 0020)', () => {
    it('reads each image once, measuring no drift', async () => {
      const el = await render();
      await flush();
      await el.updateComplete;

      expect(archive.getImage).toHaveBeenCalledOnce();
    });
  });

  it('passes no interactive or marker state to the viewer', async () => {
    const el = await render();
    const viewer = el.shadowRoot!.querySelector('rr-viewer')! as any;

    expect(viewer.interactive).to.be.undefined;
    expect(viewer.activeTool).to.be.undefined;
    expect(viewer.calibration).to.be.undefined;
    // Nor the live view's two: the editor shows what a human authored, never
    // what a model predicted. `sensorStates` is `null` rather than empty —
    // nothing is reading these sensors, which is not the same as reading them
    // and finding nothing (#85).
    expect(viewer.detections).to.deep.equal([]);
    expect(viewer.sensorStates).to.be.null;
  });

  it('re-renders on a change made to the session from outside', async () => {
    // `rr-app` writes through the same session: the rail's tools, undo and redo.
    const el = await mount();

    await el.session!.setComplete(true);
    await el.updateComplete;

    expect(el.shadowRoot!.querySelector('sl-checkbox')!.checked).to.be.true;
    expect(el.shadowRoot!.querySelector('rr-thumbnail-bar')!.complete).to.deep.equal([true]);
  });

  it('stops listening to a session it no longer shows', async () => {
    const el = await mount();
    const old = el.session!;
    const next = await archiveOf({ manifest: structuredClone(archive.getManifest()), images: ['frame1.jpg'] });
    vi.spyOn(next, 'getImage').mockResolvedValue(new Uint8Array());
    el.session = new EditSession(next);
    await el.updateComplete;
    await flush();
    await el.updateComplete;
    const update = vi.spyOn(el, 'requestUpdate');

    await old.setComplete(true);

    expect(update).not.toHaveBeenCalled();
  });

  /** Lets the editor's async pointer and commit handlers settle. */
  const flush = () => new Promise(resolve => setTimeout(resolve, 0));

  /**
   * One `rr-pointer-*` event, shaped the way `rr-viewer` emits it.
   *
   * `pointerId` tells a second finger from the first; `button` is 0 for the
   * primary press and 2 for a right-click, which the editor must not author
   * on.
   */
  function gesture(
    el: RREditorView,
    name: string,
    point: Point,
    imagePxPerScreenPx: number,
    {
      pointerId = 1,
      button = 0,
      shiftKey = false,
      altKey = false,
      client,
    }: {
      pointerId?: number;
      button?: number;
      /** Shift means "zoom to a rect wherever this drag began" (#44). */
      shiftKey?: boolean;
      /** Alt keeps a ruler mark where it is clicked (#416). */
      altKey?: boolean;
      /** Where the pointer is on the **glass** — only a pan reads it. */
      client?: { x: number; y: number };
    } = {}
  ) {
    el.shadowRoot!.querySelector('rr-viewer')!.dispatchEvent(
      new CustomEvent(name, {
        detail: {
          point,
          imagePxPerScreenPx,
          originalEvent: Object.assign(
            new MouseEvent(name, {
              button,
              shiftKey,
              altKey,
              clientX: client?.x ?? 0,
              clientY: client?.y ?? 0,
            }),
            { pointerId }
          ),
        },
        bubbles: true,
        composed: true,
      })
    );
  }

  /** A press and a release at the same pixel: a click. */
  async function clickAt(el: RREditorView, point: Point, imagePxPerScreenPx = 1) {
    gesture(el, 'rr-pointer-down', point, imagePxPerScreenPx);
    gesture(el, 'rr-pointer-up', point, imagePxPerScreenPx);
    await flush();
    await el.updateComplete;
  }

  /** A press, a run of moves, and a release. One gesture, one pointerId. */
  async function drag(el: RREditorView, path: readonly Point[], imagePxPerScreenPx = 1) {
    gesture(el, 'rr-pointer-down', path[0], imagePxPerScreenPx);
    for (const point of path.slice(1)) {
      gesture(el, 'rr-pointer-move', point, imagePxPerScreenPx);
    }
    gesture(el, 'rr-pointer-up', path[path.length - 1], imagePxPerScreenPx);
    await flush();
    await el.updateComplete;
  }

  /** What the dialog emits when the user confirms a coordinate. */
  async function commit(el: RREditorView, world: WorldPoint) {
    el.shadowRoot!.querySelector('rr-calibration-dialog')!.dispatchEvent(
      new CustomEvent('rr-calibration-commit', {
        detail: { world },
        bubbles: true,
        composed: true,
      })
    );
    await flush();
    await el.updateComplete;
  }

  function dialogOf(el: RREditorView): RRCalibrationDialog {
    return el.shadowRoot!.querySelector('rr-calibration-dialog')!;
  }

  /** Silences the real dialog's DOM work and records how it was opened. */
  function stubDialog(el: RREditorView) {
    const dialog = dialogOf(el);
    return vi.spyOn(dialog, 'show').mockResolvedValue(undefined);
  }

  /** The same, for the sensor dialog. */
  function stubSensorDialog(el: RREditorView) {
    const dialog = el.shadowRoot!.querySelector<RRSensorDialog>('rr-sensor-dialog')!;
    return vi.spyOn(dialog, 'show').mockResolvedValue(undefined);
  }

  /** The same, for the block dialog. */
  function stubBlockDialog(el: RREditorView) {
    const dialog = el.shadowRoot!.querySelector<RRBlockDialog>('rr-block-dialog')!;
    return vi.spyOn(dialog, 'show').mockResolvedValue(undefined);
  }

  function points(): ReferencePoint[] {
    return archive.getManifest().layout.calibration.points;
  }

  function sensors(): Sensor[] {
    return archive.getSensors();
  }

  function cars(): CarLabel[] {
    return archive.getImages()[0].labels;
  }

  /** Every notice the editor sends up, in order. */
  function noticesOf(el: RREditorView): string[] {
    const notices: string[] = [];
    el.addEventListener('rr-notify', e =>
      notices.push((e as CustomEvent<NotifyDetail>).detail.message)
    );
    return notices;
  }

  /** The editor on a new session over `archive`, with both dialogs stubbed. */
  async function mount(view: EditView = 'label') {
    const el = await render(archive, view);
    stubDialog(el);
    stubSensorDialog(el);
    return el;
  }

  /**
   * Two calibration points at a nonzero separation — exactly "DPT resolves",
   * which is the whole of the gate.
   */
  function calibrate() {
    archive.getManifest().layout.calibration.points = [
      { px: { x: 0, y: 0 }, world: { x: 0, y: 0, z: 0 } },
      { px: { x: 100, y: 0 }, world: { x: 10, y: 0, z: 0 } },
    ];
  }

  /**
   * Straight track along y = 100, 200, … 800, so cars and sensors placed near
   * those rows land on them.
   */
  function layRows() {
    archive.getManifest().layout.tracks = Array.from({ length: 8 }, (_, i) => ({
      nodes: [
        { x: -1000, y: 100 * (i + 1), heading: 0 },
        { x: 3000, y: 100 * (i + 1), heading: 0 },
      ],
    }));
  }

  /**
   * A calibrated editor with `tool` live, as the rail would choose it. The car,
   * sensor and block tools get {@link layRows} to land on.
   */
  async function mountWithTool(tool: 'sensor' | 'block' | 'car' | 'track' | 'ruler' | 'zone') {
    calibrate();
    if (tool === 'sensor' || tool === 'block' || tool === 'car') layRows();
    const el = await mount(tool === 'car' ? 'label' : 'setup');
    el.session!.selectTool(tool);
    await el.updateComplete;
    return el;
  }

  function menuOf(el: RREditorView): RRContextMenu {
    return el.shadowRoot!.querySelector('rr-context-menu')!;
  }

  /**
   * The menu's **top-level** rows, by id. Empty when it is closed.
   *
   * A row that opens a submenu carries its id in `data-id` rather than in
   * `value`, because it is opened rather than chosen — see `rr-context-menu`.
   */
  function menuItems(el: RREditorView): string[] {
    const menu = menuOf(el).shadowRoot!.querySelector('sl-menu');
    return menu ? [...menu.children].map(item => item.getAttribute('data-id') ?? '') : [];
  }

  /** The rows of the submenu under the top-level row with `id`, by id. */
  function submenuItems(el: RREditorView, id: string): string[] {
    const parent = menuOf(el).shadowRoot!.querySelector(`sl-menu-item[data-id="${id}"]`)!;
    return [...parent.querySelector('sl-menu[slot="submenu"]')!.children].map(
      item => item.getAttribute('data-id') ?? ''
    );
  }

  /**
   * A right-click, shaped the way `rr-viewer` emits one. Returns the
   * underlying event so the caller can check the native menu was suppressed.
   */
  async function rightClickAt(
    el: RREditorView,
    point: Point,
    client: { x: number; y: number } = { x: 0, y: 0 },
    imagePxPerScreenPx = 1
  ): Promise<MouseEvent> {
    const originalEvent = new MouseEvent('contextmenu', {
      cancelable: true,
      clientX: client.x,
      clientY: client.y,
    });
    el.shadowRoot!.querySelector('rr-viewer')!.dispatchEvent(
      new CustomEvent('rr-pointer-contextmenu', {
        detail: { point, imagePxPerScreenPx, originalEvent },
        bubbles: true,
        composed: true,
      })
    );
    await flush();
    await el.updateComplete;
    await menuOf(el).updateComplete;
    return originalEvent;
  }

  /**
   * Chooses a row the way `sl-menu` reports one, so the whole chain runs:
   * the menu closes itself and the editor hears the selection.
   */
  async function choose(el: RREditorView, id: string) {
    const menu = menuOf(el);
    const item = menu.shadowRoot!.querySelector(`sl-menu-item[value="${id}"]`)!;
    menu.shadowRoot!.querySelector('sl-menu')!.dispatchEvent(
      new CustomEvent('sl-select', { detail: { item }, bubbles: true, composed: true })
    );
    await flush();
    await el.updateComplete;
  }

  /** Selects an image the way `rr-thumbnail-bar` reports one. */
  async function selectImage(el: RREditorView, index: number) {
    el.shadowRoot!.querySelector('rr-thumbnail-bar')!.dispatchEvent(
      new CustomEvent('rr-image-select', { detail: { index }, bubbles: true, composed: true })
    );
    await el.updateComplete;
  }

  async function addSecondImage() {
    await addImage('images/img2.jpg');
  }

  // The rules behind each gesture are `editSession.test.ts`'s. These check that
  // the gestures reach the session, and that what it asks for reaches a dialog,
  // a menu or a toast.

  describe('reference points', () => {
    it('shows the layout\'s points on the viewer', async () => {
      archive.getManifest().layout.calibration.points = [
        { px: { x: 10, y: 20 }, world: { x: 0, y: 0, z: 0 } },
      ];
      const el = await mount('setup');
      expect(el.shadowRoot!.querySelector('rr-viewer')!.calibrationPoints).to.deep.equal(points());
    });

    it('asks for a coordinate on a click, and places the pixel once it is given', async () => {
      const el = await mount('setup');
      const show = stubDialog(el);

      await clickAt(el, { x: 120.4, y: 200.6 });
      expect(show).toHaveBeenCalledOnce();
      expect(points()).to.have.length(0);

      await commit(el, { x: 0, y: 250, z: 0 });
      expect(points()).to.deep.equal([{ px: { x: 120, y: 201 }, world: { x: 0, y: 250, z: 0 } }]);
    });

    it('places nothing when the dialog is dismissed', async () => {
      const el = await mount('setup');
      await clickAt(el, { x: 10, y: 10 });
      // No commit: the user cancelled.
      expect(points()).to.have.length(0);
      expect(el.session!.history.size).to.equal(0);
    });

    it('opens the dialog on the point under the click, and edits it', async () => {
      archive.getManifest().layout.calibration.points = [
        { px: { x: 100, y: 100 }, world: { x: 0, y: 0, z: 0 } },
      ];
      const el = await mount('setup');
      const show = stubDialog(el);

      await clickAt(el, { x: 105, y: 103 });
      expect(show).toHaveBeenCalledWith({ x: 0, y: 0, z: 0 }, { mode: 'edit' });

      await commit(el, { x: 0, y: 250, z: 0 });
      expect(points()).to.deep.equal([{ px: { x: 100, y: 100 }, world: { x: 0, y: 250, z: 0 } }]);
    });

    it('passes the zoom the viewer reports to the hit-test', async () => {
      archive.getManifest().layout.calibration.points = [
        { px: { x: 100, y: 100 }, world: { x: 0, y: 0, z: 0 } },
      ];
      const el = await mount('setup');
      const show = stubDialog(el);

      // 40 image px away: inside the grab radius only at four image px per screen px.
      await clickAt(el, { x: 140, y: 100 }, 4);

      expect(show).toHaveBeenCalledWith({ x: 0, y: 0, z: 0 }, { mode: 'edit' });
    });

    it('ignores a swipe, so it places nothing', async () => {
      const el = await mount('setup');
      const show = stubDialog(el);

      await drag(el, [{ x: 10, y: 10 }, { x: 60, y: 40 }]);

      expect(show).not.toHaveBeenCalled();
      expect(points()).to.have.length(0);
    });

    it('tolerates the hand tremor inside a click, and uses the press position', async () => {
      const el = await mount('setup');
      // Two image pixels apart at 1:1 — inside the slop.
      gesture(el, 'rr-pointer-down', { x: 30, y: 20 }, 1);
      gesture(el, 'rr-pointer-up', { x: 32, y: 21 }, 1);
      await flush();
      await el.updateComplete;
      await commit(el, { x: 0, y: 0, z: 0 });

      expect(points()[0].px).to.deep.equal({ x: 30, y: 20 });
    });

    it('resolves DPT as points are placed', async () => {
      const el = await mount('setup');
      const dpt = () => el.shadowRoot!.querySelector('rr-viewer')!.dpt;

      await clickAt(el, { x: 0, y: 0 });
      await commit(el, { x: 0, y: 0, z: 0 });
      expect(dpt()).toBeNull();

      await clickAt(el, { x: 100, y: 0 });
      await commit(el, { x: 10, y: 0, z: 0 });
      expect(dpt()!.toFixed(1)).toBe('89.7');
    });

    describe('dragging', () => {
      function seed(...pixels: readonly Point[]) {
        archive.getManifest().layout.calibration.points = pixels.map((px, i) => ({
          px,
          world: { x: i * 10, y: 0, z: 0 },
        }));
      }

      it('moves the point that was grabbed, as one entry, and opens no dialog', async () => {
        seed({ x: 10, y: 10 });
        const el = await mount('setup');
        const show = stubDialog(el);

        await drag(el, [
          { x: 13, y: 12 },
          { x: 30, y: 30 },
          { x: 53, y: 52 },
        ]);

        expect(points()[0].px).to.deep.equal({ x: 50, y: 50 });
        expect(el.session!.history.size).to.equal(1);
        expect(show).not.toHaveBeenCalled();
      });

      it('takes DPT with it, before the pointer is released', async () => {
        seed({ x: 0, y: 0 }, { x: 100, y: 0 });
        const el = await mount('setup');
        const dpt = () => el.shadowRoot!.querySelector('rr-viewer')!.dpt!.toFixed(1);
        expect(dpt()).toBe('89.7');

        gesture(el, 'rr-pointer-down', { x: 100, y: 0 }, 1);
        gesture(el, 'rr-pointer-move', { x: 200, y: 0 }, 1);
        await flush();
        await el.updateComplete;

        expect(dpt()).toBe('179.4');
      });

      it('records nothing for a drag returned to its origin, and opens no dialog', async () => {
        seed({ x: 10, y: 10 });
        const el = await mount('setup');
        const show = stubDialog(el);

        await drag(el, [
          { x: 10, y: 10 },
          { x: 60, y: 40 },
          { x: 10, y: 10 },
        ]);

        expect(el.session!.history.size).to.equal(0);
        expect(show).not.toHaveBeenCalled();
      });

      it('puts the point back and records nothing when the browser cancels', async () => {
        seed({ x: 10, y: 10 });
        const el = await mount('setup');

        gesture(el, 'rr-pointer-down', { x: 10, y: 10 }, 1);
        gesture(el, 'rr-pointer-move', { x: 60, y: 40 }, 1);
        gesture(el, 'rr-pointer-cancel', { x: 60, y: 40 }, 1);
        await flush();
        await el.updateComplete;

        expect(points()[0].px).to.deep.equal({ x: 10, y: 10 });
        expect(el.session!.history.size).to.equal(0);
      });

      it('ignores a second finger arriving mid-drag', async () => {
        seed({ x: 10, y: 10 }, { x: 80, y: 80 });
        const el = await mount('setup');

        gesture(el, 'rr-pointer-down', { x: 10, y: 10 }, 1, { pointerId: 1 });
        gesture(el, 'rr-pointer-down', { x: 80, y: 80 }, 1, { pointerId: 2 });
        gesture(el, 'rr-pointer-move', { x: 90, y: 90 }, 1, { pointerId: 2 });
        gesture(el, 'rr-pointer-up', { x: 90, y: 90 }, 1, { pointerId: 2 });
        gesture(el, 'rr-pointer-move', { x: 40, y: 30 }, 1, { pointerId: 1 });
        gesture(el, 'rr-pointer-up', { x: 40, y: 30 }, 1, { pointerId: 1 });
        await flush();
        await el.updateComplete;

        expect(points()[1].px).to.deep.equal({ x: 80, y: 80 });
        expect(points()[0].px).to.deep.equal({ x: 40, y: 30 });
        expect(el.session!.history.size).to.equal(1);
      });

      it('closes a drag whose end never arrived, rather than wedging on it', async () => {
        // A press on the same pointerId cannot be a second finger, so it ends
        // the stale gesture, which keeps both the editor and undo responsive.
        seed({ x: 10, y: 10 });
        const el = await mount('setup');

        gesture(el, 'rr-pointer-down', { x: 10, y: 10 }, 1);
        gesture(el, 'rr-pointer-move', { x: 30, y: 30 }, 1);
        await flush();

        await drag(el, [{ x: 30, y: 30 }, { x: 35, y: 35 }]);

        expect(points()[0].px).to.deep.equal({ x: 35, y: 35 });
        expect(el.session!.history.size).to.equal(2);
      });

      it('closes an open drag when the element goes away', async () => {
        // `rr-app` replaces this element on the view toggle. A drag left open
        // there would refuse every undo for the rest of the session.
        seed({ x: 10, y: 10 });
        const el = await mount('setup');
        const session = el.session!;

        gesture(el, 'rr-pointer-down', { x: 10, y: 10 }, 1);
        gesture(el, 'rr-pointer-move', { x: 30, y: 30 }, 1);
        await flush();
        el.remove();
        await flush();

        expect(session.history.size).to.equal(1);
        await session.undo();
        expect(points()[0].px).to.deep.equal({ x: 10, y: 10 });
      });
    });

    describe('right-click context menu', () => {
      function seed(...pixels: readonly Point[]) {
        archive.getManifest().layout.calibration.points = pixels.map((px, i) => ({
          px,
          world: { x: i * 10, y: 0, z: 0 },
        }));
      }

      it('opens on the object under the cursor, carrying delete', async () => {
        seed({ x: 10, y: 10 });
        const el = await mount('setup');

        await rightClickAt(el, { x: 13, y: 11 }, { x: 640, y: 400 });

        expect(menuOf(el).open).to.be.true;
        expect(menuItems(el)).to.deep.equal(['delete']);
        // At the cursor, in the client frame the right-click was reported in.
        expect(menuOf(el).style.getPropertyValue('--menu-x')).to.equal('640px');
        expect(menuOf(el).style.getPropertyValue('--menu-y')).to.equal('400px');
      });

      it('opens nothing on empty image', async () => {
        seed({ x: 10, y: 10 });
        const el = await mount('setup');

        await rightClickAt(el, { x: 80, y: 80 });

        expect(menuOf(el).open).to.be.false;
      });

      it('suppresses the browser menu inside the viewer, hit or miss', async () => {
        seed({ x: 10, y: 10 });
        const el = await mount('setup');

        expect((await rightClickAt(el, { x: 10, y: 10 })).defaultPrevented).to.be.true;
        expect((await rightClickAt(el, { x: 80, y: 80 })).defaultPrevented).to.be.true;
      });

      it('deletes the point, closes, and takes DPT with it', async () => {
        seed({ x: 0, y: 0 }, { x: 100, y: 0 });
        const el = await mount('setup');

        await rightClickAt(el, { x: 100, y: 0 });
        await choose(el, 'delete');

        expect(points()).to.have.length(1);
        expect(menuOf(el).open).to.be.false;
        expect(el.shadowRoot!.querySelector('rr-viewer')!.dpt).toBeNull();
      });

      it('does not run the click path for the right button', async () => {
        seed({ x: 10, y: 10 });
        const el = await mount('setup');
        const show = stubDialog(el);

        gesture(el, 'rr-pointer-down', { x: 10, y: 10 }, 1, { button: 2 });
        gesture(el, 'rr-pointer-up', { x: 10, y: 10 }, 1, { button: 2 });
        await flush();
        await el.updateComplete;

        expect(show).not.toHaveBeenCalled();
        expect(el.session!.history.size).to.equal(0);
      });

      it('leaves a live drag alone when a secondary button is released', async () => {
        // One `pointerId` covers every mouse button, so the right button's
        // release carries the left drag's id.
        seed({ x: 10, y: 10 });
        const el = await mount('setup');

        gesture(el, 'rr-pointer-down', { x: 10, y: 10 }, 1);
        gesture(el, 'rr-pointer-move', { x: 30, y: 30 }, 1);
        gesture(el, 'rr-pointer-up', { x: 30, y: 30 }, 1, { button: 2 });
        await flush();
        expect(el.session!.history.size).to.equal(0);

        gesture(el, 'rr-pointer-move', { x: 35, y: 35 }, 1);
        gesture(el, 'rr-pointer-up', { x: 35, y: 35 }, 1);
        await flush();
        await el.updateComplete;

        expect(points()[0].px).to.deep.equal({ x: 35, y: 35 });
        expect(el.session!.history.size).to.equal(1);
      });

      it('ignores a right-click during a drag', async () => {
        seed({ x: 10, y: 10 });
        const el = await mount('setup');

        gesture(el, 'rr-pointer-down', { x: 10, y: 10 }, 1);
        gesture(el, 'rr-pointer-move', { x: 30, y: 30 }, 1);
        await flush();
        await rightClickAt(el, { x: 30, y: 30 });

        expect(menuOf(el).open).to.be.false;
      });
    });
  });

  describe('blocks (#1897)', () => {
    // An earlier test in this file leaves a context menu open, and an open menu
    // swallows Escape.
    beforeEach(fixtureCleanup);

    /** What the block dialog emits when the user saves a name. */
    async function commitName(el: RREditorView, name: string) {
      el.shadowRoot!.querySelector('rr-block-dialog')!.dispatchEvent(
        new CustomEvent('rr-block-commit', { detail: { name }, bubbles: true, composed: true })
      );
      await flush();
      await el.updateComplete;
    }

    it('asks for the name after the second click, and makes the block with it', async () => {
      const el = await mountWithTool('block');
      const show = stubBlockDialog(el);
      archive.setSensors([{ id: 'far', x: 2000, y: 800 }]);

      await clickAt(el, { x: 20, y: 105 });
      expect(show).not.toHaveBeenCalled();
      await clickAt(el, { x: 80, y: 95 });

      expect(show).toHaveBeenCalledWith(null, { taken: ['far'] });
      await commitName(el, 'c3');
      expect(sensors().map(sensor => sensor.id)).to.deep.equal(['far', 'c3.A', 'c3.B']);
      expect(archive.getBlocks()).to.deep.equal([{ name: 'c3' }]);
    });

    it('shows why a block is refused, and asks for no name', async () => {
      const el = await mountWithTool('block');
      const show = stubBlockDialog(el);
      const notices = noticesOf(el);

      await clickAt(el, { x: 20, y: 100 });
      await clickAt(el, { x: 80, y: 200 });

      expect(show).not.toHaveBeenCalled();
      expect(notices).to.deep.equal([BLOCK_REFUSALS['not-on-one-track']]);
      expect(sensors()).to.deep.equal([]);
    });

    it("offers Rename block and Remove block on a block's sensor, and nothing more on another", async () => {
      const el = await mountWithTool('block');
      const show = stubBlockDialog(el);
      archive.setSensors([
        { id: 'c3.A', x: 20, y: 100 },
        { id: 'c3.B', x: 80, y: 100 },
        { id: 'other', x: 50, y: 200 },
      ], [{ name: 'c3' }]);

      await rightClickAt(el, { x: 50, y: 200 });
      expect(menuItems(el)).to.deep.equal(['edit', 'delete']);
      await choose(el, 'edit');

      await rightClickAt(el, { x: 20, y: 100 });
      expect(menuItems(el)).to.deep.equal(['edit', 'delete', 'rename-block', 'remove-block']);
      await choose(el, 'rename-block');
      expect(show).toHaveBeenCalledWith('c3', { taken: ['other'] });
      await commitName(el, 'c4');
      expect(sensors().map(sensor => sensor.id)).to.deep.equal(['c4.A', 'c4.B', 'other']);
      expect(archive.getBlocks()).to.deep.equal([{ name: 'c4' }]);

      await rightClickAt(el, { x: 80, y: 100 });
      await choose(el, 'remove-block');
      expect(archive.getBlocks()).to.deep.equal([]);
      expect(sensors()).to.have.length(3);
    });

    it('hands the viewer each block with its name and length, and the first end, in Setup alone', async () => {
      const el = await mountWithTool('block');
      stubBlockDialog(el);
      const viewer = () => el.shadowRoot!.querySelector('rr-viewer')!;

      await clickAt(el, { x: 20, y: 100 });
      expect(viewer().pendingBlock).to.deep.equal({ x: 20, y: 100 });
      await clickAt(el, { x: 80, y: 100 });
      await commitName(el, 'c3');

      expect(viewer().pendingBlock).toBeNull();
      expect(viewer().blocks).to.deep.equal([{ name: 'c3', points: el.session!.blocks[0].points, label: 'c3: 6 mm', marked: false }]);

      archive.getManifest().layout.tracks = [];
      el.requestUpdate();
      await el.updateComplete;
      expect(viewer().blocks).toMatchObject([{ label: 'c3: no length, not on one track', marked: true }]);

      el.session!.setView('label');
      await el.updateComplete;
      expect(viewer().blocks).to.deep.equal([]);
    });

    it('drops the first end on Escape', async () => {
      const el = await mountWithTool('block');
      await clickAt(el, { x: 20, y: 100 });
      expect(el.session!.blockStart).not.toBeNull();

      document.body.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, composed: true }));

      expect(el.session!.blockStart).toBeNull();
    });
  });

  describe('sensors', () => {
    /** What the sensor dialog emits when the user saves: both fields. */
    async function commit(el: RREditorView, fields: { id: string; name: string | null }) {
      el.shadowRoot!.querySelector('rr-sensor-dialog')!.dispatchEvent(
        new CustomEvent('rr-sensor-commit', {
          detail: fields,
          bubbles: true,
          composed: true,
        })
      );
      await flush();
      await el.updateComplete;
    }

    it('places a sensor on a click with the sensor tool, asking nothing', async () => {
      const el = await mountWithTool('sensor');
      const show = stubSensorDialog(el);

      await clickAt(el, { x: 32, y: 24 });

      expect(sensors()).to.have.length(1);
      expect(show).not.toHaveBeenCalled();
      const viewer = el.shadowRoot!.querySelector('rr-viewer')!;
      expect(viewer.sensors).to.deep.equal(sensors());
      expect(viewer.dpt).to.equal(getDPT(archive.getManifest()));
    });

    it('edits a sensor from the context menu', async () => {
      const el = await mountWithTool('sensor');
      await clickAt(el, { x: 32, y: 74 });
      const show = stubSensorDialog(el);
      const { id } = sensors()[0];

      await rightClickAt(el, { x: 32, y: 74 });
      expect(menuItems(el)).to.deep.equal(['edit', 'delete']);

      await choose(el, 'edit');
      expect(show).toHaveBeenCalledWith({ id, name: null }, { taken: [id] });

      await commit(el, { id: 'c3.a', name: 'Yard throat' });
      expect(sensors()[0]).to.include({ id: 'c3.a', name: 'Yard throat' });
    });

    it('labels an unnamed sensor with the id the edit gave it', async () => {
      // `name` is absent, so the label is the `id` (`sensorLabelText`) — which
      // means an id edit is what the editor shows on the photograph.
      const el = await mountWithTool('sensor');
      await clickAt(el, { x: 32, y: 74 });
      const { id } = sensors()[0];

      await el.session!.editSensor(id, { id: 'c3.a', name: null });
      await el.updateComplete;

      const viewer = el.shadowRoot!.querySelector('rr-viewer')!;
      await viewer.updateComplete;
      const labels = [...viewer.shadowRoot!.querySelectorAll('text')].map(text =>
        text.textContent!.trim()
      );
      expect(labels).to.include('c3.a');
      expect(labels).to.not.include(id);
    });

    it('opens the dialog on every sensor id, so a taken one can be refused', async () => {
      const el = await mountWithTool('sensor');
      await clickAt(el, { x: 32, y: 74 });
      await clickAt(el, { x: 60, y: 74 });
      const show = stubSensorDialog(el);
      const ids = sensors().map(sensor => sensor.id);

      await rightClickAt(el, { x: 32, y: 74 });
      await choose(el, 'edit');

      expect(show).toHaveBeenCalledWith({ id: ids[0], name: null }, { taken: ids });
    });

    it('edits a sensor from a click on it, whatever the tool is', async () => {
      const el = await mountWithTool('sensor');
      await clickAt(el, { x: 32, y: 74 });
      el.session!.selectTool('calibration');
      const show = stubSensorDialog(el);
      const calibrationShow = stubDialog(el);
      const { id } = sensors()[0];

      await clickAt(el, { x: 34, y: 75 });
      await commit(el, { id, name: null });

      expect(show).toHaveBeenCalledOnce();
      expect(calibrationShow).not.toHaveBeenCalled();
      expect('name' in sensors()[0]).to.be.false;
    });

    it('deletes a sensor from the context menu', async () => {
      const el = await mountWithTool('sensor');
      await clickAt(el, { x: 32, y: 74 });

      await rightClickAt(el, { x: 32, y: 74 });
      await choose(el, 'delete');

      expect(sensors()).to.deep.equal([]);
    });
  });

  describe('track (#284)', () => {
    // An earlier test in this file leaves a context menu open, and an open menu
    // swallows Escape.
    beforeEach(fixtureCleanup);

    function pending(el: RREditorView) {
      return el.shadowRoot!.querySelector('rr-viewer')!.pendingTrack;
    }

    function cues(el: RREditorView) {
      return el.shadowRoot!.querySelector('rr-viewer')!.trackCues;
    }

    async function moveTo(el: RREditorView, point: Point) {
      gesture(el, 'rr-pointer-move', point, 1);
      await el.updateComplete;
    }

    async function pressEscape(el: RREditorView) {
      document.body.dispatchEvent(
        new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, composed: true })
      );
      await el.updateComplete;
    }

    async function laid(el: RREditorView) {
      await clickAt(el, { x: 100, y: 100 });
      await clickAt(el, { x: 300, y: 100 });
    }

    it('draws the traced line from its trace, leaving it out of the stored lines', async () => {
      const el = await mountWithTool('track');
      await laid(el);

      expect(pending(el)!.clicks).to.deep.equal([
        { x: 100, y: 100 },
        { x: 300, y: 100 },
      ]);
      expect(el.session!.tracks).to.have.length(1);
      expect(el.shadowRoot!.querySelector('rr-viewer')!.tracks).to.have.length(0);
    });

    it('marks the gap from a double-clicked click straight, written with the next click', async () => {
      const el = await mountWithTool('track');
      await laid(el);
      const at = { x: 500, y: 100 };
      await clickAt(el, at);
      await clickAt(el, at);
      el.shadowRoot!.querySelector('rr-viewer')!.dispatchEvent(
        new CustomEvent('rr-pointer-dblclick', {
          detail: { point: at, imagePxPerScreenPx: 1, originalEvent: new MouseEvent('dblclick') },
          bubbles: true,
          composed: true,
        })
      );
      await el.updateComplete;
      expect(pending(el)!.clicks!.at(-1)).to.deep.equal({ ...at, straight: true });

      await clickAt(el, { x: 700, y: 100 });
      expect(el.session!.tracks[0].clicks!.slice(-2)).to.deep.equal([{ ...at, straight: true }, { x: 700, y: 100 }]);
    });

    it('shows what to do next under the track tool alone', async () => {
      const el = await mountWithTool('track');
      const hint = () => el.shadowRoot!.querySelector('.track-hint')?.textContent?.trim();
      expect(hint()).to.match(/^Click to start a line/);
      await laid(el);
      expect(hint()).to.match(/^Click along the middle of the track/);

      el.session!.selectTool('sensor');
      await el.updateComplete;
      expect(hint()).to.equal(undefined);
    });

    it('extends the line with a Shift-click like a plain click: Shift is the zoom rect\'s', async () => {
      const el = await mountWithTool('track');
      await laid(el);
      const at = { x: 500, y: 100 };
      gesture(el, 'rr-pointer-down', at, 1, { shiftKey: true });
      gesture(el, 'rr-pointer-up', at, 1, { shiftKey: true });
      await flush();
      await el.updateComplete;

      expect(pending(el)!.clicks).to.deep.equal([{ x: 100, y: 100 }, { x: 300, y: 100 }, at]);
    });

    it('draws the next gap to the pointer, and red with the reason live where a click there is refused (#324)', async () => {
      const el = await mountWithTool('track');
      const hint = () => el.shadowRoot!.querySelector('.track-hint')?.textContent?.trim();
      await laid(el);
      const before = pending(el);

      await moveTo(el, { x: 500, y: 120 });
      expect(cues(el)!.tracing).to.equal(true);
      expect(cues(el)!.preview).to.deep.equal(el.session!.previewTrack({ x: 500, y: 120 }, 1));
      const end = cues(el)!.preview!.nodes.at(-1)!;
      expect(end.x).to.be.closeTo(500, 1e-9);
      expect(end.y).to.be.closeTo(120, 1e-9);
      expect(hint()).to.match(/^Click along the middle of the track/);

      // Ahead of the straight, at a right angle to it within 5 G: tighter than 10 G.
      await moveTo(el, { x: 750, y: 550 });
      expect(cues(el)!.preview!.refusal).to.equal('tight');
      expect(hint()).to.equal(refusalText('tight'));
      expect(pending(el)).to.equal(before);
      expect(el.session!.tracks[0].clicks).to.have.length(2);
    });

    it('rings the end a line goes on from, and draws no hover while tracing (#324)', async () => {
      const el = await mountWithTool('track');
      await laid(el);
      await moveTo(el, { x: 300, y: 100 });
      expect(cues(el)).to.deep.equal({ tracing: true, preview: null, hover: null });
    });

    it('draws the line a click of it is dragged on, and puts it back among the lines on release (#324)', async () => {
      const el = await mountWithTool('track');
      for (const p of [{ x: 100, y: 100 }, { x: 997, y: 100 }, { x: 1894, y: 100 }]) await clickAt(el, p);
      await pressEscape(el);
      const viewer = el.shadowRoot!.querySelector('rr-viewer')!;

      gesture(el, 'rr-pointer-down', { x: 997, y: 100 }, 1);
      await moveTo(el, { x: 997, y: 130 });
      expect(pending(el)!.clicks![1]).to.deep.equal({ x: 997, y: 130 });
      expect(viewer.tracks).to.have.length(0);
      expect(cues(el)).to.deep.equal({ tracing: false, preview: null, hover: null });

      gesture(el, 'rr-pointer-up', { x: 997, y: 130 }, 1);
      await flush();
      await el.updateComplete;
      expect(pending(el)).to.equal(null);
      expect(viewer.tracks).to.have.length(1);
    });

    it('rings an end dot under the pointer and shows where a click would insert, with no line traced (#324)', async () => {
      const el = await mountWithTool('track');
      for (const p of [{ x: 100, y: 100 }, { x: 997, y: 100 }, { x: 1894, y: 100 }]) await clickAt(el, p);
      await pressEscape(el);

      await moveTo(el, { x: 1894, y: 102 });
      expect(cues(el)).to.deep.equal({ tracing: false, preview: null, hover: { kind: 'end', at: { x: 1894, y: 100 }, square: false } });
      await moveTo(el, { x: 500, y: 130 });
      expect(cues(el)!.hover).to.deep.equal({ kind: 'insert', at: { x: 500, y: 130 } });
      await moveTo(el, { x: 997, y: 100 });
      expect(cues(el)!.hover).to.equal(null);
      await moveTo(el, { x: 500, y: 400 });
      expect(cues(el)!.hover).to.equal(null);

      await moveTo(el, { x: 1894, y: 100 });
      gesture(el, 'rr-pointer-leave', { x: 1894, y: 100 }, 1);
      await el.updateComplete;
      expect(cues(el)!.hover).to.equal(null);

      el.session!.selectTool('sensor');
      await el.updateComplete;
      expect(cues(el)).to.equal(null);
    });

    it('toasts why a click was refused, and what to do on a middle dot, for 3 s (#324)', async () => {
      const el = await mountWithTool('track');
      const toasts: NotifyDetail[] = [];
      el.addEventListener('rr-notify', e => toasts.push((e as CustomEvent<NotifyDetail>).detail));
      await laid(el);
      await clickAt(el, { x: 300, y: 100 });
      expect(toasts).to.deep.equal([]);

      await clickAt(el, { x: 750, y: 550 });
      expect(toasts).to.deep.equal([{ message: refusalText('tight'), duration: 3000 }]);

      await clickAt(el, { x: 500, y: 100 });
      await pressEscape(el);
      await clickAt(el, { x: 300, y: 100 });
      expect(toasts.at(-1)).to.deep.equal({ message: MIDDLE_CLICK, duration: 3000 });
      expect(toasts).to.have.length(2);
    });

    it('ends the chain on Escape and hands the line to the viewer', async () => {
      const el = await mountWithTool('track');
      await laid(el);

      await pressEscape(el);

      expect(pending(el)).to.equal(null);
      expect(el.shadowRoot!.querySelector('rr-viewer')!.tracks).to.have.length(1);
    });

    it('opens a delete row on a line, and deletes the line', async () => {
      archive.getManifest().layout.tracks = [
        {
          nodes: [
            { x: 100, y: 100, heading: 0 },
            { x: 300, y: 100, heading: 0 },
            { x: 500, y: 100, heading: 0 },
          ],
        },
      ];
      const el = await mountWithTool('track');
      expect(el.shadowRoot!.querySelector('rr-viewer')!.trackDetail).to.equal(true);

      await rightClickAt(el, { x: 300, y: 100 });
      expect(menuItems(el)).to.deep.equal(['delete']);
      await choose(el, 'delete');
      expect(el.session!.tracks).to.have.length(0);
    });

    it('opens Delete click on a click of a line, and deletes the click', async () => {
      const el = await mountWithTool('track');
      await clickAt(el, { x: 100, y: 100 });
      await clickAt(el, { x: 300, y: 100 });
      await clickAt(el, { x: 500, y: 100 });
      await pressEscape(el);

      await rightClickAt(el, { x: 300, y: 100 });
      expect(menuItems(el)).to.deep.equal(['delete', 'delete-line']);
      const label = (id: string) =>
        menuOf(el).shadowRoot!.querySelector(`sl-menu-item[data-id="${id}"]`)!.textContent!.trim();
      expect(label('delete')).to.equal('Delete click');
      expect(label('delete-line')).to.equal('Delete line');
      await choose(el, 'delete');
      expect(el.session!.tracks[0].clicks).to.deep.equal([
        { x: 100, y: 100 },
        { x: 500, y: 100 },
      ]);
    });

    it('offers Make straight on a free gap and Make free on a straight one, next to Delete line (#322)', async () => {
      const el = await mountWithTool('track');
      await clickAt(el, { x: 100, y: 100 });
      await clickAt(el, { x: 300, y: 100 });
      await clickAt(el, { x: 500, y: 100 });
      await pressEscape(el);
      const label = (id: string) =>
        menuOf(el).shadowRoot!.querySelector(`sl-menu-item[data-id="${id}"]`)!.textContent!.trim();

      await rightClickAt(el, { x: 400, y: 100 });
      expect(menuItems(el)).to.deep.equal(['make-straight', 'delete']);
      expect(label('make-straight')).to.equal('Make straight');
      expect(label('delete')).to.equal('Delete line');
      await choose(el, 'make-straight');
      expect(el.session!.tracks[0].clicks).to.deep.equal([
        { x: 100, y: 100 },
        { x: 300, y: 100, straight: true },
        { x: 500, y: 100 },
      ]);

      await rightClickAt(el, { x: 400, y: 100 });
      expect(menuItems(el)).to.deep.equal(['make-free', 'delete']);
      expect(label('make-free')).to.equal('Make free');
      await choose(el, 'make-free');
      expect(el.session!.tracks[0].clicks).to.deep.equal([
        { x: 100, y: 100 },
        { x: 300, y: 100 },
        { x: 500, y: 100 },
      ]);
    });

    it('says why a gap cannot be made straight, and keeps it free (#322)', async () => {
      const el = await mountWithTool('track');
      const hint = () => el.shadowRoot!.querySelector('.track-hint')?.textContent?.trim();
      // Along a curve of radius 20 G: the first three clicks are within the tolerance of a straight, the first four are not.
      const at = [
        { x: 100, y: 170 },
        { x: 300, y: 125 },
        { x: 500, y: 103 },
        { x: 700, y: 103 },
        { x: 900, y: 125 },
      ];
      for (const p of at) await clickAt(el, p);
      await pressEscape(el);
      for (const p of [{ x: 200, y: 145 }, { x: 400, y: 111 }]) {
        await rightClickAt(el, p);
        await choose(el, 'make-straight');
      }
      const before = el.session!.tracks[0];
      expect(before.clicks!.map(p => p.straight === true)).to.deep.equal([true, true, false, false, false]);

      await rightClickAt(el, { x: 600, y: 100 });
      await choose(el, 'make-straight');
      expect(hint()).to.match(/^The track is not straight there/);
      expect(el.session!.tracks[0]).to.equal(before);
    });

    it('opens Delete line on a click of a line too, and deletes the line', async () => {
      const el = await mountWithTool('track');
      await clickAt(el, { x: 100, y: 100 });
      await clickAt(el, { x: 300, y: 100 });
      await clickAt(el, { x: 500, y: 100 });
      await pressEscape(el);

      await rightClickAt(el, { x: 300, y: 100 });
      await choose(el, 'delete-line');
      expect(el.session!.tracks).to.have.length(0);
    });

    it('says why a click was refused, until the next click', async () => {
      const el = await mountWithTool('track');
      const hint = () => el.shadowRoot!.querySelector('.track-hint')?.textContent?.trim();
      await clickAt(el, { x: 100, y: 100 });
      await clickAt(el, { x: 997, y: 100 });

      // Ahead of the straight, at a right angle to it within 11 G: a radius of 7.5 G.
      await clickAt(el, { x: 1087, y: 997 });
      expect(hint()).to.match(/^Needs an arc tighter than 10 G/);
      expect(el.session!.tracks[0].clicks).to.have.length(2);

      await clickAt(el, { x: 1894, y: 100 });
      expect(hint()).to.match(/^Click along the middle of the track/);
    });

    it('says why while a dragged click is where the rule refuses it, and puts it back on release there (#321)', async () => {
      const el = await mountWithTool('track');
      const hint = () => el.shadowRoot!.querySelector('.track-hint')?.textContent?.trim();
      const at = [{ x: 100, y: 100 }, { x: 997, y: 100 }, { x: 1894, y: 100 }];
      for (const p of at) await clickAt(el, p);
      await pressEscape(el);

      gesture(el, 'rr-pointer-down', at[1], 1);
      await moveTo(el, { x: 997, y: 130 });
      expect(pending(el)!.clicks![1]).to.deep.equal({ x: 997, y: 130 });
      expect(hint()).to.match(/^Click to start a line/);
      // Past the last click: behind it.
      await moveTo(el, { x: 2500, y: 100 });
      expect(hint()).to.match(/^Behind the click before it/);
      gesture(el, 'rr-pointer-up', { x: 2500, y: 100 }, 1);
      await flush();
      await el.updateComplete;

      expect(el.session!.tracks[0].clicks).to.deep.equal(at);
      expect(hint()).to.match(/^Behind the click before it/);
    });

    it('ends the chain on right-click, opening no menu', async () => {
      const el = await mountWithTool('track');
      await laid(el);

      await rightClickAt(el, { x: 300, y: 100 });

      expect(pending(el)).to.equal(null);
      expect(menuItems(el)).to.deep.equal([]);
      expect(el.session!.tracks).to.have.length(1);
    });
  });

  describe('ruler (#415)', () => {
    // An earlier test in this file leaves a context menu open, and an open menu
    // swallows Escape.
    beforeEach(fixtureCleanup);

    function viewer(el: RREditorView) {
      return el.shadowRoot!.querySelector('rr-viewer')!;
    }

    async function press(el: RREditorView, key: string) {
      document.body.dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true, composed: true }));
      await el.updateComplete;
    }

    it('draws the total and its height beside the last mark', async () => {
      const el = await mountWithTool('ruler');
      await clickAt(el, { x: 10, y: 10 });
      await viewer(el).updateComplete;
      expect(viewer(el).shadowRoot!.querySelector('.ruler text')).to.not.exist;

      // 30 px and 40 px at 10 px per mm: a leg of 5 mm.
      await clickAt(el, { x: 40, y: 50 });
      await viewer(el).updateComplete;

      const label = viewer(el).shadowRoot!.querySelector('.ruler text')!;
      expect(label.textContent!.trim()).to.equal('5 mm at 0 mm');
      const at = { x: Number(label.getAttribute('x')), y: Number(label.getAttribute('y')) };
      const from = (p: Point) => Math.hypot(at.x - p.x, at.y - p.y);
      expect(from({ x: 40, y: 50 })).to.be.below(from({ x: 10, y: 10 }));
    });

    it('removes the last mark on Backspace and clears them on Escape', async () => {
      const el = await mountWithTool('ruler');
      await clickAt(el, { x: 10, y: 10 });
      await clickAt(el, { x: 40, y: 50 });
      await clickAt(el, { x: 40, y: 90 });

      await press(el, 'Backspace');
      expect(el.session!.ruler.marks).to.deep.equal([{ x: 10, y: 10 }, { x: 40, y: 50 }]);
      await press(el, 'Escape');
      expect(el.session!.ruler.marks).to.deep.equal([]);
    });

    it('leaves the marks alone for a Backspace typed into the height field', async () => {
      const el = await mountWithTool('ruler');
      await clickAt(el, { x: 10, y: 10 });
      const field = el.shadowRoot!.querySelector<SlInput>('.ruler-bar sl-input')!;
      await field.updateComplete;
      field.shadowRoot!.querySelector('input')!.dispatchEvent(
        new KeyboardEvent('keydown', { key: 'Backspace', bubbles: true, composed: true })
      );
      await el.updateComplete;
      expect(el.session!.ruler.marks).to.deep.equal([{ x: 10, y: 10 }]);
    });

    it('sets the height from the field, and refuses one at the camera beside it', async () => {
      archive.getManifest().layout.calibration.camera_height_mm = 1000;
      const el = await mountWithTool('ruler');
      const field = el.shadowRoot!.querySelector<SlInput>('.ruler-bar sl-input')!;
      expect(field.value).to.equal('0');

      field.value = '100';
      field.dispatchEvent(new Event('sl-input'));
      await el.updateComplete;
      expect(el.session!.ruler.heightMm).to.equal(100);
      expect(el.shadowRoot!.querySelector('.ruler-bar .refusal')).to.not.exist;

      field.value = '1000';
      field.dispatchEvent(new Event('sl-input'));
      await el.updateComplete;
      expect(el.shadowRoot!.querySelector('.ruler-bar .refusal')!.textContent).to.contain('1000 mm');
    });

    it('lands a mark on a track, and keeps one clicked with Alt where it is clicked (#416)', async () => {
      const el = await mountWithTool('ruler');
      layRows();
      await clickAt(el, { x: 10, y: 80 });
      gesture(el, 'rr-pointer-down', { x: 40, y: 80 }, 1, { altKey: true });
      gesture(el, 'rr-pointer-up', { x: 40, y: 80 }, 1, { altKey: true });
      await flush();
      const [onRow, free] = el.session!.ruler.marks;
      expect(onRow.x).to.be.closeTo(10, 1e-6);
      expect(onRow.y).to.be.closeTo(100, 1e-6);
      expect(free).to.deep.equal({ x: 40, y: 80 });
    });

    it('draws a leg between two marks on one track along it (#416)', async () => {
      const el = await mountWithTool('ruler');
      archive.getManifest().layout.tracks = [
        {
          nodes: [
            { x: 100, y: 100, heading: 0 },
            { x: 900, y: 900, heading: Math.PI / 2 },
          ],
        },
      ];
      await clickAt(el, { x: 100, y: 100 });
      await clickAt(el, { x: 900, y: 900 });
      await viewer(el).updateComplete;
      const leg = viewer(el).shadowRoot!.querySelector('.ruler .leg')!;
      expect(leg.tagName).to.equal('polyline');
      expect(leg.getAttribute('points')!.trim().split(/\s+/).length).to.be.above(10);
    });

    it('shows the height field under the ruler alone', async () => {
      const el = await mountWithTool('ruler');
      expect(el.shadowRoot!.querySelector('.ruler-bar')).to.exist;
      el.session!.selectTool('sensor');
      await el.updateComplete;
      expect(el.shadowRoot!.querySelector('.ruler-bar')).to.not.exist;
    });
  });

  describe('exclusion zones (#1889)', () => {
    // An earlier test in this file leaves a context menu open, and an open menu
    // swallows Escape.
    beforeEach(fixtureCleanup);

    const viewer = (el: RREditorView) => el.shadowRoot!.querySelector('rr-viewer')!;
    const ZONE = { points: [{ x: 10, y: 10 }, { x: 60, y: 10 }, { x: 60, y: 60 }] };

    for (const view of ['setup', 'label', 'review'] as const) {
      it(`gives the viewer the layout's zones in ${view}`, async () => {
        archive.getManifest().layout.exclusion_zones = [structuredClone(ZONE)];
        const el = await mount(view);
        expect(viewer(el).zones).to.deep.equal([ZONE]);
        expect(viewer(el).zonePoints).to.equal(false);
      });
    }

    it('draws the zone being drawn from its points, out of the stored zones, until Escape closes it', async () => {
      const el = await mountWithTool('zone');
      for (const p of ZONE.points) await clickAt(el, p);

      expect(viewer(el).pendingZone).to.deep.equal(ZONE.points);
      expect(viewer(el).zones).to.deep.equal([]);
      expect(el.session!.zones).to.deep.equal([ZONE]);

      document.body.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, composed: true }));
      await el.updateComplete;
      expect(viewer(el).pendingZone).to.equal(null);
      expect(viewer(el).zones).to.deep.equal([ZONE]);
    });

    it("draws the zones' points under the zone tool alone", async () => {
      const el = await mountWithTool('zone');
      expect(viewer(el).zonePoints).to.equal(true);
      el.session!.selectTool('ruler');
      await el.updateComplete;
      expect(viewer(el).zonePoints).to.equal(false);
    });

    it('offers Delete zone on a right-click in a zone, which deletes it', async () => {
      archive.getManifest().layout.exclusion_zones = [structuredClone(ZONE)];
      const el = await mountWithTool('zone');
      await rightClickAt(el, { x: 50, y: 30 });
      expect(menuItems(el)).to.deep.equal(['delete']);
      expect(menuOf(el).shadowRoot!.querySelector('sl-menu-item[data-id="delete"]')!.textContent!.trim()).to.equal(
        'Delete zone'
      );
      await choose(el, 'delete');
      expect(el.session!.zones).to.deep.equal([]);
    });

    it('says how to draw a zone under the zone tool alone', async () => {
      const el = await mountWithTool('zone');
      const hint = () => el.shadowRoot!.querySelector('.zone-hint')?.textContent?.trim();
      expect(hint()).to.match(/^Click to start a zone/);
      await clickAt(el, { x: 10, y: 10 });
      expect(hint()).to.match(/^Click each point of the zone/);
      el.session!.selectTool('sensor');
      await el.updateComplete;
      expect(hint()).to.equal(undefined);
    });
  });

  describe('cars', () => {
    /** The rubber band the viewer is drawing — the anchor made visible. */
    function band(el: RREditorView) {
      return el.shadowRoot!.querySelector('rr-viewer')!.pendingCar;
    }

    /** A pointer move with no button down — what the band follows. */
    async function moveTo(el: RREditorView, point: Point) {
      gesture(el, 'rr-pointer-move', point, 1);
      await el.updateComplete;
    }

    /** A wide frame and a calibrated archive with the car tool live. */
    async function mountWithCarTool() {
      archive.getManifest().camera.resolution = { width: 2000, height: 2000 };
      return mountWithTool('car');
    }

    it('writes a car from two clicks, and hands it and the DPT to the viewer', async () => {
      const el = await mountWithCarTool();

      await clickAt(el, { x: 200, y: 300 });
      await clickAt(el, { x: 500, y: 300 });

      expect(cars()).to.have.length(1);
      const viewer = el.shadowRoot!.querySelector('rr-viewer')!;
      expect(viewer.cars).to.deep.equal(cars());
      expect(viewer.dpt).to.equal(getDPT(archive.getManifest()));
    });

    it('draws a band from the anchor to the cursor, and re-anchors it on each click', async () => {
      const el = await mountWithCarTool();
      expect(band(el)).to.equal(null);

      await clickAt(el, { x: 100, y: 100 });
      // Before the pointer moves the band is the anchor twice: the handle is
      // the feedback that the first click landed.
      expect(band(el)).to.deep.equal({ anchor: { x: 100, y: 100 }, to: { x: 100, y: 100 } });

      // The band ends where a click would land: on the track along y = 200.
      await moveTo(el, { x: 380.4, y: 220.6 });
      expect(band(el)).to.deep.equal({ anchor: { x: 100, y: 100 }, to: { x: 380, y: 200 } });

      // With no track near, it runs to the pointer, marked refused.
      await moveTo(el, { x: 380, y: 1100 });
      expect(band(el)).to.deep.equal({
        anchor: { x: 100, y: 100 },
        to: { x: 380, y: 1100 },
        refused: true,
      });

      await clickAt(el, { x: 400, y: 100 });
      await moveTo(el, { x: 600, y: 100 });
      expect(band(el)).to.deep.equal({ anchor: { x: 400, y: 100 }, to: { x: 600, y: 100 } });
    });

    it('ends the chain on right-click, opening no menu, and takes the band away', async () => {
      const el = await mountWithCarTool();
      await clickAt(el, { x: 100, y: 100 });
      await clickAt(el, { x: 400, y: 100 });

      await rightClickAt(el, { x: 900, y: 900 });

      expect(band(el)).to.equal(null);
      expect(menuOf(el).open).to.be.false;
      expect(cars()).to.have.length(1);
    });

    it('moves the band back as an undo walks the chain back', async () => {
      const el = await mountWithCarTool();
      await clickAt(el, { x: 100, y: 100 });
      await clickAt(el, { x: 400, y: 100 });
      await clickAt(el, { x: 700, y: 100 });

      await el.session!.undo();
      await el.session!.undo();
      await el.updateComplete;

      // An undo moves the anchor, not the mouse.
      expect(band(el)).to.deep.equal({ anchor: { x: 100, y: 100 }, to: { x: 700, y: 100 } });
    });

    it('says why it refused a click on a coupling', async () => {
      const el = await mountWithCarTool();
      await clickAt(el, { x: 100, y: 100 });
      await clickAt(el, { x: 400, y: 100 });
      await clickAt(el, { x: 700, y: 100 });
      await rightClickAt(el, { x: 900, y: 900 });
      const notices = noticesOf(el);

      await clickAt(el, { x: 400, y: 100 });

      expect(notices).to.deep.equal([
        'That pixel is already inside a labeled car — a car is labeled once.',
      ]);
      expect(band(el)).to.equal(null);
    });

    it('ends the chain on Escape, and takes the band away', async () => {
      const el = await mountWithCarTool();
      await clickAt(el, { x: 100, y: 100 });
      await clickAt(el, { x: 400, y: 100 });

      document.body.dispatchEvent(
        new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, composed: true })
      );
      await el.updateComplete;

      expect(band(el)).to.equal(null);
      expect(cars()).to.have.length(1);
    });

    it('offers delete and the authored vocabulary on a car, never the root', async () => {
      const el = await mountWithCarTool();
      await clickAt(el, { x: 100, y: 100 });
      await clickAt(el, { x: 400, y: 100 });
      await rightClickAt(el, { x: 900, y: 900 });

      await rightClickAt(el, { x: 250, y: 140 });

      expect(menuOf(el).open).to.be.true;
      expect(menuItems(el)).to.deep.equal(['delete', `reclassify-group:${rootClass()}`]);
      // A row's own text, without whatever its submenu contains.
      const labels = [...menuOf(el).shadowRoot!.querySelector('sl-menu')!.children].map(item =>
        [...item.childNodes]
          .filter(node => node.nodeType === Node.TEXT_NODE)
          .map(node => node.textContent)
          .join('')
          .trim()
      );
      expect(labels).to.deep.equal(['Delete', 'Reclassify car']);
      // Generated from the vocabulary in `@rails49/r49`'s data file: a subtype added there changes this
      // menu with no code edit (#35).
      expect(submenuItems(el, `reclassify-group:${rootClass()}`)).to.deep.equal(
        classChoices().map(choice =>
          choice.children.length > 0 ? `reclassify-group:${choice.class}` : `reclassify:${choice.class}`
        )
      );
    });

    it('reclassifies a car from the menu, and does nothing for a group row', async () => {
      const el = await mountWithCarTool();
      await clickAt(el, { x: 100, y: 100 });
      await clickAt(el, { x: 400, y: 100 });
      await rightClickAt(el, { x: 900, y: 900 });
      const [first] = classChoices();
      const target = first.children[0] ?? first;

      await rightClickAt(el, { x: 250, y: 100 });
      menuOf(el).dispatchEvent(
        new CustomEvent('rr-context-menu-select', {
          detail: { id: `reclassify-group:${rootClass()}` },
          bubbles: true,
          composed: true,
        })
      );
      await flush();
      expect(cars()[0].class).to.equal(rootClass());

      await rightClickAt(el, { x: 250, y: 100 });
      await choose(el, `reclassify:${target.class}`);
      expect(cars()[0].class).to.equal(target.class);
    });

    it('deletes a car from the menu', async () => {
      const el = await mountWithCarTool();
      await clickAt(el, { x: 100, y: 100 });
      await clickAt(el, { x: 400, y: 100 });
      await rightClickAt(el, { x: 900, y: 900 });

      await rightClickAt(el, { x: 250, y: 100 });
      await choose(el, 'delete');

      expect(cars()).to.deep.equal([]);
    });

    it('shows the selected image\'s cars, and ends the chain for the switch', async () => {
      await addSecondImage();
      const el = await mountWithCarTool();
      await clickAt(el, { x: 100, y: 100 });
      await clickAt(el, { x: 400, y: 100 });

      await selectImage(el, 1);

      expect(el.session!.image!.filename).to.equal('images/img2.jpg');
      expect(el.shadowRoot!.querySelector('rr-viewer')!.cars).to.deep.equal([]);
      expect(band(el)).to.equal(null);
      expect(el.shadowRoot!.querySelector('rr-thumbnail-bar')!.selectedIndex).to.equal(1);
    });
  });

  describe('labeling completeness', () => {
    /** The `labeled_complete` control for the image on screen. */
    function checkbox(el: RREditorView): SlCheckbox {
      return el.shadowRoot!.querySelector('sl-checkbox')!;
    }

    /** Sets the control the way Shoelace reports a user toggling it. */
    async function setComplete(el: RREditorView, value: boolean) {
      const box = checkbox(el);
      box.checked = value;
      box.dispatchEvent(new CustomEvent('sl-change', { bubbles: true, composed: true }));
      await flush();
      await el.updateComplete;
    }

    function images() {
      return archive.getImages();
    }

    it('offers a control for the image on screen, unchecked by default', async () => {
      // "A human asserts no car is unlabeled" is a claim no default can make.
      const el = await mount();
      expect(checkbox(el)).to.exist;
      expect(checkbox(el).checked).to.be.false;
    });

    it('writes the toggle through the session', async () => {
      const el = await mount();

      await setComplete(el, true);

      expect(images()[0].labeled_complete).to.be.true;
      expect(el.session!.history.size).to.equal(1);
      expect(el.shadowRoot!.querySelector('.complete-bar')!.textContent).to.not.match(/warn/i);
    });

    it('follows an undo back, having been toggled by hand', async () => {
      // A plain `?checked` binding dirty-checks against what it last wrote, and
      // is sufficient only because every toggle writes through: the render after
      // the click resyncs the binding, so the undo after it is a change Lit sees.
      const el = await mount();

      await setComplete(el, true);
      await el.session!.undo();
      await el.updateComplete;

      expect(images()[0].labeled_complete).to.be.false;
      expect(checkbox(el).checked).to.be.false;
    });

    it('shows the flag of the image on screen, and follows a switch', async () => {
      await addSecondImage();
      images()[1].labeled_complete = true;
      const el = await mount();

      expect(checkbox(el).checked).to.be.false;
      await selectImage(el, 1);
      expect(checkbox(el).checked).to.be.true;
    });

    it('hands every image\'s flag to the thumbnail bar', async () => {
      // Visible per image without selecting it: the scan is the workflow.
      await addSecondImage();
      images()[1].labeled_complete = true;
      const el = await mount();

      expect(el.shadowRoot!.querySelector('rr-thumbnail-bar')!.complete).to.deep.equal([
        false,
        true,
      ]);
    });
  });

  // The pictures come from the service's camera (#381), and a service that
  // does not accept changes turns editing off.
  describe('the occupancy service', () => {
    const bar = (el: RREditorView) => el.shadowRoot!.querySelector('rr-thumbnail-bar')!;

    async function mountOnService(props: { cameraReady?: boolean; readOnly?: boolean }) {
      const el = await mount();
      el.cameraReady = props.cameraReady ?? true;
      el.readOnly = props.readOnly ?? false;
      await el.updateComplete;
      return el;
    }

    it('asks for the service\'s frame', async () => {
      const el = await mountOnService({});
      const asked: Event[] = [];
      el.addEventListener('rr-frame-capture', e => asked.push(e));

      bar(el).dispatchEvent(new CustomEvent('rr-image-add', { detail: { source: 'camera' } }));
      await flush();

      expect(asked).to.have.length(1);
      expect(archive.getImages()).to.have.length(1);
    });

    it('disables the camera with no frame', async () => {
      const el = await mountOnService({ cameraReady: false });

      expect(bar(el).cameraDisabled).to.be.true;
    });

    describe('read-only', () => {
      it('says the service does not accept changes', async () => {
        const el = await mountOnService({ readOnly: true });

        expect(el.shadowRoot!.textContent).to.contain('This occupancy service does not accept changes.');
        expect(bar(el).readOnly).to.be.true;
      });

      it('authors nothing on a click, a drag or a right-click', async () => {
        calibrate();
        const el = await mountOnService({ readOnly: true });
        const shown = stubDialog(el);
        const menu = vi.spyOn(el.shadowRoot!.querySelector<RRContextMenu>('rr-context-menu')!, 'show');

        await clickAt(el, { x: 50, y: 50 });
        await drag(el, [{ x: 0, y: 0 }, { x: 20, y: 20 }, { x: 40, y: 40 }]);
        gesture(el, 'rr-pointer-contextmenu', { x: 100, y: 0 }, 1, { button: 2 });
        await flush();

        expect(shown).not.toHaveBeenCalled();
        expect(menu).not.toHaveBeenCalled();
        expect(points().map(p => p.px)).toEqual([{ x: 0, y: 0 }, { x: 100, y: 0 }]);
        expect(el.session!.history.canUndo).to.be.false;
      });

      it('disables the completeness control', async () => {
        const el = await mountOnService({ readOnly: true });

        expect(el.shadowRoot!.querySelector('sl-checkbox')!.disabled).to.be.true;
      });
    });
  });

  describe('images', () => {
    const bar = (el: RREditorView) => el.shadowRoot!.querySelector('rr-thumbnail-bar')!;

    /**
     * The file picker, driven with a whole pick. The editor makes an
     * `<input type="file">` and clicks it, so the click is intercepted, the
     * chosen files put on the input in the order given, and the editor's own
     * change handler left to run.
     */
    async function pickFiles(
      el: RREditorView,
      picked: readonly { readonly name: string; readonly bytes: Uint8Array }[]
    ) {
      const inputs: HTMLInputElement[] = [];
      const click = vi
        .spyOn(HTMLInputElement.prototype, 'click')
        .mockImplementation(function (this: HTMLInputElement) {
          inputs.push(this);
        });
      bar(el).dispatchEvent(new CustomEvent('rr-image-add', { detail: { source: 'file' } }));
      click.mockRestore();

      // jsdom's `Blob` has no `arrayBuffer`, which is how the editor reads
      // a picked file, so the one method it calls is stubbed on each file.
      const files = picked.map(({ name, bytes }) => {
        const file = new File([bytes as BlobPart], name, { type: 'image/jpeg' });
        Object.defineProperty(file, 'arrayBuffer', { value: async () => bytes.slice().buffer });
        return file;
      });
      const input = inputs[0];
      Object.defineProperty(input, 'files', { value: files });
      input.dispatchEvent(new Event('change'));
      await flush();
      await el.updateComplete;
    }

    /** One file through {@link pickFiles}, which is what most tests want. */
    const pickFile = (el: RREditorView, name: string, bytes: Uint8Array) =>
      pickFiles(el, [{ name, bytes }]);

    it('deletes an image from the thumbnail bar', async () => {
      await addSecondImage();
      const el = await mount();

      bar(el).dispatchEvent(new CustomEvent('rr-image-delete', { detail: { index: 1 } }));
      await flush();
      await el.updateComplete;

      expect(archive.getImages().map(image => image.filename)).to.deep.equal(['frame1.jpg']);
    });

    it('adds a picked image and shows it', async () => {
      const el = await mount();

      await pickFile(el, 'IMG_0042.jpg', jpeg());

      expect(archive.getImages()).to.have.length(2);
      expect(bar(el).selectedIndex).to.equal(1);
    });

    it('gives a new archive the size of its first image (#254)', async () => {
      emptyArchive();
      const el = await mount();

      imageSize.mockResolvedValueOnce({ width: 8064, height: 6048 });
      await pickFile(el, 'IMG_0042.jpg', jpeg());

      expect(archive.getManifest().camera.resolution).toEqual({ width: 8064, height: 6048 });
    });

    describe('the stored array is the one array (#255)', () => {
      /** The bytes handed to the archive by the one add in the test. */
      function storedBytes(added: MockInstance<R49Archive['addImage']>): Uint8Array {
        expect(added).toHaveBeenCalledOnce();
        return added.mock.calls[0][1] as Uint8Array;
      }

      it('stores a picked JPEG with its orientation tag set to 1', async () => {
        const picked = jpegWithOrientation(6);
        const added = vi.spyOn(archive, 'addImage');
        const el = await mount();

        await pickFile(el, 'IMG_0042.jpg', picked);

        expect(readExifOrientation(storedBytes(added))).toBe(1);
        expect(storedBytes(added)).toHaveLength(picked.length);
      });

      it('measures the stored array, so camera.resolution is its landscape size', async () => {
        emptyArchive();
        const added = vi.spyOn(archive, 'addImage');
        const el = await mount();

        imageSize.mockResolvedValueOnce({ width: 8064, height: 6048 });

        await pickFile(el, 'IMG_0042.jpg', jpegWithOrientation(6));

        expect(imageSize).toHaveBeenCalledWith(storedBytes(added));
        expect(archive.getManifest().camera.resolution).toEqual({ width: 8064, height: 6048 });
      });

      it('stores a JPEG with no EXIF block byte for byte as picked', async () => {
        const picked = jpeg();
        const added = vi.spyOn(archive, 'addImage');
        const el = await mount();

        await pickFile(el, 'IMG_0042.jpg', picked);

        expect(storedBytes(added)).toEqual(picked);
      });

      it('refuses a portrait image, records nothing, and names the file', async () => {
        imageSize.mockResolvedValueOnce({ width: 6048, height: 8064 });
        const added = vi.spyOn(archive, 'addImage');
        const el = await mount();
        const notices = noticesOf(el);

        await pickFile(el, 'IMG_0042.jpg', jpeg());

        expect(added).not.toHaveBeenCalled();
        expect(archive.getImages()).to.have.length(1);
        expect(el.session!.history.undoEntry).to.be.null;
        expect(notices).to.deep.equal([
          portraitRefusal('IMG_0042.jpg', { width: 6048, height: 8064 }),
        ]);
      });

      it('accepts a square image', async () => {
        // Square is not portrait. It is the archive's size too, so the only
        // rule the add can fail here is the landscape one (#260).
        archive.getManifest().camera.resolution = { width: 4000, height: 4000 };
        imageSize.mockResolvedValueOnce({ width: 4000, height: 4000 });
        const el = await mount();
        const notices = noticesOf(el);

        await pickFile(el, 'IMG_0042.jpg', jpeg());

        expect(archive.getImages()).to.have.length(2);
        expect(notices).to.deep.equal([]);
      });

    });

    describe('an added image is the size the archive declares (#260)', () => {
      const HALF = { width: 5504, height: 4128 };
      const DECLARED = { width: 100, height: 100 };

      it('refuses a picked image of another size, records nothing, and names both sizes', async () => {
        imageSize.mockResolvedValueOnce(HALF);
        const added = vi.spyOn(archive, 'addImage');
        const el = await mount();
        const notices = noticesOf(el);

        await pickFile(el, 'IMG_2871.jpg', jpeg());

        expect(added).not.toHaveBeenCalled();
        expect(archive.getImages()).to.have.length(1);
        expect(el.session!.history.undoEntry).to.be.null;
        expect(notices).to.deep.equal([sizeRefusal('IMG_2871.jpg', HALF, DECLARED)]);
      });

      it('accepts a picked image of the declared size', async () => {
        const el = await mount();
        const notices = noticesOf(el);

        await pickFile(el, 'IMG_2871.jpg', jpeg());

        expect(archive.getImages()).to.have.length(2);
        expect(notices).to.deep.equal([]);
      });

      it('takes any size while nothing is positioned, and that image sets the resolution', async () => {
        emptyArchive();
        imageSize.mockResolvedValueOnce(HALF);
        const el = await mount();
        const notices = noticesOf(el);

        await pickFile(el, 'IMG_2871.jpg', jpeg());

        expect(archive.getImages()).to.have.length(1);
        expect(archive.getManifest().camera.resolution).toEqual(HALF);
        expect(notices).to.deep.equal([]);
      });

      it('refuses the next image of another size once the first one set the size', async () => {
        emptyArchive();
        imageSize.mockResolvedValueOnce(HALF);
        const el = await mount();
        const notices = noticesOf(el);
        await pickFile(el, 'IMG_2871.jpg', jpeg());

        imageSize.mockResolvedValueOnce({ width: 8064, height: 6048 });
        await pickFile(el, 'IMG_2872.jpg', jpeg());

        expect(archive.getImages()).to.have.length(1);
        expect(notices).to.deep.equal([
          sizeRefusal('IMG_2872.jpg', { width: 8064, height: 6048 }, HALF),
        ]);
      });
    });

    describe('a pick adds several files (#262)', () => {
      const filenames = () => archive.getImages().map(image => image.filename);
      /** Three files, handed to the picker out of filename order. */
      const three = [
        { name: 'IMG_2868.jpg', bytes: jpeg() },
        { name: 'IMG_2866.jpg', bytes: jpeg() },
        { name: 'IMG_2867.jpg', bytes: jpeg() },
      ];

      it('lets the picker take several files', async () => {
        const el = await mount();
        let picked: HTMLInputElement | null = null;
        const click = vi
          .spyOn(HTMLInputElement.prototype, 'click')
          .mockImplementation(function (this: HTMLInputElement) {
            picked = this;
          });

        bar(el).dispatchEvent(new CustomEvent('rr-image-add', { detail: { source: 'file' } }));
        click.mockRestore();

        expect(picked!.multiple).to.be.true;
        expect(picked!.accept).to.equal('image/jpeg,image/png');
      });

      it('adds every file, in filename order, under its own name', async () => {
        const el = await mount();

        await pickFiles(el, three);

        expect(filenames()).to.deep.equal([
          'frame1.jpg',
          'images/IMG_2866.jpg',
          'images/IMG_2867.jpg',
          'images/IMG_2868.jpg',
        ]);
      });

      it('orders numerically, so shot9 precedes shot10', async () => {
        const el = await mount();

        await pickFiles(el, [
          { name: 'shot10.jpg', bytes: jpeg() },
          { name: 'shot9.jpg', bytes: jpeg() },
        ]);

        expect(filenames()).to.deep.equal(['frame1.jpg', 'images/shot10.jpg', 'images/shot9.jpg']);
        // Added in numeric order, so shot9 is the first add and the one on screen.
        expect(el.session!.image!.filename).to.equal('images/shot9.jpg');
      });

      it('falls back to a generated name for one the archive holds, keeping the extension', async () => {
        await addImage('images/taken.jpg');
        const el = await mount();

        await pickFiles(el, [
          { name: 'taken.jpg', bytes: jpeg() },
          { name: 'IMG_2866.png', bytes: jpeg() },
        ]);

        const stored = filenames();
        expect(stored).to.have.length(4);
        expect(stored).to.contain('images/IMG_2866.png');
        // `taken.jpg` is taken, so it lands under a generated name — and the
        // picked `.jpg` is what that name keeps, not the other file's `.png`.
        expect(stored.find(name => name.startsWith('images/img_'))).to.match(/^images\/img_\w{11}\.jpg$/);
      });

      it('costs one undo entry and shows the first new image', async () => {
        const el = await mount();

        await pickFiles(el, three);

        expect(el.session!.history.undoEntry!.label).to.equal('add images');
        expect(bar(el).selectedIndex).to.equal(1);
        expect(el.session!.image!.filename).to.equal('images/IMG_2866.jpg');
        await el.session!.undo();
        expect(filenames()).to.deep.equal(['frame1.jpg']);
        expect(el.session!.history.canUndo).to.be.false;
      });

      it('adds nothing for a cancelled pick', async () => {
        const el = await mount();

        await pickFiles(el, []);

        expect(filenames()).to.deep.equal(['frame1.jpg']);
        expect(el.session!.history.canUndo).to.be.false;
      });

      it('takes camera.resolution from the first file and holds the rest to it', async () => {
        emptyArchive();
        const el = await mount();
        const notices = noticesOf(el);
        imageSize
          .mockResolvedValueOnce({ width: 8064, height: 6048 })
          .mockResolvedValueOnce({ width: 8064, height: 6048 })
          .mockResolvedValueOnce({ width: 5504, height: 4128 });

        await pickFiles(el, three);

        expect(archive.getManifest().camera.resolution).toEqual({ width: 8064, height: 6048 });
        expect(filenames()).to.deep.equal(['images/IMG_2866.jpg', 'images/IMG_2867.jpg']);
        expect(notices).to.deep.equal([
          sizeRefusal(
            'IMG_2868.jpg',
            { width: 5504, height: 4128 },
            { width: 8064, height: 6048 }
          ),
        ]);
      });

      it('adds the rest of the pick and names every refusal in one toast', async () => {
        const el = await mount();
        const notices = noticesOf(el);
        // In filename order: 2866 lands, 2867 is portrait, 2868 is another size.
        imageSize
          .mockResolvedValueOnce({ width: 100, height: 100 })
          .mockResolvedValueOnce({ width: 60, height: 80 })
          .mockResolvedValueOnce({ width: 5504, height: 4128 });

        await pickFiles(el, three);

        expect(filenames()).to.deep.equal(['frame1.jpg', 'images/IMG_2866.jpg']);
        expect(notices).to.deep.equal([
          `${portraitRefusal('IMG_2867.jpg', { width: 60, height: 80 })} ` +
            sizeRefusal(
              'IMG_2868.jpg',
              { width: 5504, height: 4128 },
              { width: 100, height: 100 }
            ),
        ]);
      });

      it('names every refused file of a pick in one notice', async () => {
        const el = await mount();
        const notices = noticesOf(el);
        imageSize
          .mockResolvedValueOnce({ width: 60, height: 80 })
          .mockResolvedValueOnce({ width: 5504, height: 4128 })
          .mockResolvedValueOnce({ width: 70, height: 90 });

        await pickFiles(el, three);

        expect(filenames()).to.deep.equal(['frame1.jpg']);
        expect(notices).to.deep.equal([
          [
            portraitRefusal('IMG_2866.jpg', { width: 60, height: 80 }),
            sizeRefusal('IMG_2867.jpg', { width: 5504, height: 4128 }, { width: 100, height: 100 }),
            portraitRefusal('IMG_2868.jpg', { width: 70, height: 90 }),
          ].join(' '),
        ]);
      });

      it('sends no notice for a pick that refuses nothing', async () => {
        const el = await mount();
        const notices = noticesOf(el);

        await pickFiles(el, three);

        expect(filenames()).to.have.length(4);
        expect(notices).to.deep.equal([]);
      });

      it('stores each file\'s own prepared bytes', async () => {
        const added = vi.spyOn(archive, 'addImage');
        const el = await mount();

        await pickFiles(el, [
          { name: 'IMG_2866.jpg', bytes: jpegWithOrientation(6) },
          { name: 'IMG_2867.jpg', bytes: jpeg() },
        ]);

        expect(added.mock.calls.map(call => call[0])).to.deep.equal([
          'images/IMG_2866.jpg',
          'images/IMG_2867.jpg',
        ]);
        expect(readExifOrientation(added.mock.calls[0][1] as Uint8Array)).toBe(1);
        expect(added.mock.calls[1][1]).toEqual(jpeg());
      });
    });

    it('makes a full-size and a thumbnail URL per image once, and revokes both when the image goes', async () => {
      await addSecondImage();
      const el = await mount();
      await flush();
      await el.updateComplete;
      const create = vi.mocked(URL.createObjectURL);
      expect(create).toHaveBeenCalledTimes(4);

      el.session!.selectTool('car');
      await el.session!.setComplete(true);
      await el.session!.undo();
      await flush();
      await el.updateComplete;
      expect(create).toHaveBeenCalledTimes(4);

      bar(el).dispatchEvent(new CustomEvent('rr-image-delete', { detail: { index: 1 } }));
      await flush();
      await el.updateComplete;
      expect(URL.revokeObjectURL).toHaveBeenCalledTimes(2);
    });

    it('gives the strip thumbnails and the viewer the full-size image (#252)', async () => {
      const urls = new Map<string, Blob>();
      vi.mocked(URL.createObjectURL).mockImplementation(blob => {
        const url = `blob:${urls.size}`;
        urls.set(url, blob as Blob);
        return url;
      });
      const el = await mount();
      await flush();
      await el.updateComplete;

      const viewer = el.shadowRoot!.querySelector('rr-viewer')!;
      expect(urls.get(bar(el).images[0])).to.equal(THUMBNAIL);
      expect(urls.get(viewer.src!)).to.not.equal(THUMBNAIL);
      expect(makeThumbnail).toHaveBeenCalledWith(urls.get(viewer.src!));
    });

    it('drops a thumbnail finished after its image was deleted and restored', async () => {
      let finish: (thumb: Blob) => void = () => {};
      await addSecondImage();
      makeThumbnail
        .mockResolvedValueOnce(THUMBNAIL)
        .mockImplementationOnce(() => new Promise(resolve => (finish = resolve)));
      const el = await mount();
      await flush();
      const create = vi.mocked(URL.createObjectURL);
      expect(create).toHaveBeenCalledTimes(3);

      bar(el).dispatchEvent(new CustomEvent('rr-image-delete', { detail: { index: 1 } }));
      await flush();
      await el.session!.undo();
      await flush();
      await el.updateComplete;
      // The restored image has its own full-size and thumbnail URLs.
      expect(create).toHaveBeenCalledTimes(5);

      finish(THUMBNAIL);
      await flush();
      expect(create).toHaveBeenCalledTimes(5);
    });

    it('shows the full-size image in the strip when it does not decode', async () => {
      makeThumbnail.mockRejectedValueOnce(new Error('not an image'));
      const el = await mount();
      await flush();
      await el.updateComplete;

      expect(bar(el).images).to.have.length(1);
      expect(bar(el).images[0]).to.equal('blob:mock-url');
    });

    /**
     * An archive on an occupancy service reads its images over the network, one
     * request each, and a read can fail (#333). Here `getImage` is held open per
     * filename, which is what a slow service looks like from inside the editor.
     */
    describe('reading the images one at a time (#333)', () => {
      /** Each read, in order, and the resolver that lets it answer. */
      let asked: string[];
      let waiting: Map<string, (bytes: Uint8Array | null) => void>;
      let failing: Map<string, (err: Error) => void>;

      beforeEach(async () => {
        asked = [];
        waiting = new Map();
        failing = new Map();
        await addImage('images/img2.jpg');
        await addImage('images/img3.jpg');
        vi.spyOn(archive, 'getImage').mockImplementation(
          (filename: string) =>
            new Promise<Uint8Array | null>((resolve, reject) => {
              asked.push(filename);
              waiting.set(filename, resolve);
              failing.set(filename, reject);
            })
        );
        // One URL per blob, so a test can tell the viewer's image apart.
        let made = 0;
        vi.mocked(URL.createObjectURL).mockImplementation(() => `blob:${made++}`);
      });

      /** Let one read answer, and settle what follows it. */
      async function answer(el: RREditorView, filename: string) {
        waiting.get(filename)!(new Uint8Array([1, 2, 3]));
        await flush();
        await el.updateComplete;
      }

      /** Let one read fail, and settle what follows it. */
      async function fail(el: RREditorView, filename: string) {
        failing.get(filename)!(new Error('the service answered 500'));
        await flush();
        await el.updateComplete;
      }

      const viewer = (el: RREditorView) => el.shadowRoot!.querySelector('rr-viewer')!;

      it('reads the image on screen first, and paints it before the rest are read', async () => {
        const session = new EditSession(archive);
        session.setView('label');
        session.selectImage('images/img3.jpg');
        const el = await fixture<RREditorView>(
          html`<rr-editor-view .session=${session}></rr-editor-view>`
        );
        await flush();

        // The photograph the person is looking at, not the first in the list.
        expect(asked).to.deep.equal(['images/img3.jpg']);

        await answer(el, 'images/img3.jpg');

        // On screen, while the other two are still unread.
        expect(viewer(el).src).to.equal('blob:0');
        expect(asked).to.deep.equal(['images/img3.jpg', 'frame1.jpg']);
      });

      it('reads an image selected mid-pass next, rather than at the end of the queue', async () => {
        const el = await mount();
        await flush();
        expect(asked).to.deep.equal(['frame1.jpg']);

        await selectImage(el, 2);
        await answer(el, 'frame1.jpg');

        expect(asked).to.deep.equal(['frame1.jpg', 'images/img3.jpg']);
        await answer(el, 'images/img3.jpg');
        expect(viewer(el).src).to.equal('blob:1');
      });

      it('goes on past a read that failed, and says so once for the pass', async () => {
        vi.spyOn(console, 'error').mockImplementation(() => {});
        const el = await mount();
        const notices = noticesOf(el);
        await flush();

        await fail(el, 'frame1.jpg');
        await fail(el, 'images/img2.jpg');
        await answer(el, 'images/img3.jpg');

        // Every other image was read, and the two that were not are one notice.
        expect(bar(el).images.filter(url => url !== '')).to.have.length(1);
        expect(notices).to.have.length(1);
        expect(notices[0]).to.contain('frame1.jpg');
        expect(notices[0]).to.contain('images/img2.jpg');
      });

      it('starts a pass for the next archive while the last read is still waiting', async () => {
        const el = await mount();
        await flush();
        expect(asked).to.deep.equal(['frame1.jpg']);

        // Open, with the read of the old archive's first image still in flight.
        const next = await archiveOf({ manifest: manifestOf('Next', 100, 'other.jpg'), images: ['other.jpg'] });
        vi.spyOn(next, 'getImage').mockResolvedValue(new Uint8Array([9]));
        el.session = new EditSession(next);
        await el.updateComplete;
        await flush();

        expect(next.getImage).toHaveBeenCalledWith('other.jpg');
        expect(el.shadowRoot!.querySelector('rr-viewer')!.src).to.not.be.null;

        // And the abandoned read answering later changes nothing.
        await answer(el, 'frame1.jpg');
        expect(el.shadowRoot!.querySelector('rr-viewer')!.src).to.not.be.null;
      });

      it('says nothing for a read that failed after the archive was replaced', async () => {
        vi.spyOn(console, 'error').mockImplementation(() => {});
        const el = await mount();
        const notices = noticesOf(el);
        await flush();
        expect(asked).to.deep.equal(['frame1.jpg']);

        // The next archive names the same image, so a failure recorded against
        // the name by the abandoned pass would be recorded against *this*
        // archive's image.
        const next = await archiveOf({ manifest: manifestOf('Next', 100, 'frame1.jpg'), images: ['frame1.jpg'] });
        vi.spyOn(next, 'getImage').mockResolvedValue(new Uint8Array([9]));
        el.session = new EditSession(next);
        await el.updateComplete;
        await flush();
        expect(viewer(el).src).to.not.be.null;

        // The old archive's read rejects now, with nobody looking at it.
        await fail(el, 'frame1.jpg');

        // No toast naming an archive that is no longer open, and the image the
        // new archive does have is still on screen.
        expect(notices).to.have.length(0);
        expect(viewer(el).src).to.not.be.null;
      });

      it('gives a name that left the archive a fresh read when it comes back', async () => {
        // An image the archive had no bytes for is not asked for again — until
        // its name goes, and something else is stored under it.
        const el = await mount();
        await flush();
        waiting.get('frame1.jpg')!(null);
        await flush();
        await answer(el, 'images/img2.jpg');
        await answer(el, 'images/img3.jpg');
        expect(asked).to.deep.equal(['frame1.jpg', 'images/img2.jpg', 'images/img3.jpg']);

        archive.removeImage('frame1.jpg');
        el.requestUpdate();
        await el.updateComplete;
        await flush();
        await addImage('frame1.jpg');
        el.requestUpdate();
        await el.updateComplete;
        await flush();

        expect(asked.filter(name => name === 'frame1.jpg')).to.have.length(2);
      });

      it('does not ask again for an image whose read failed', async () => {
        // `updated()` runs the pass after every render, so a retry per render
        // would be an unbounded loop of failing requests and toasts.
        vi.spyOn(console, 'error').mockImplementation(() => {});
        const el = await mount();
        const notices = noticesOf(el);
        await flush();
        await fail(el, 'frame1.jpg');
        await answer(el, 'images/img2.jpg');
        await answer(el, 'images/img3.jpg');

        el.requestUpdate();
        await el.updateComplete;
        await flush();

        expect(asked.filter(name => name === 'frame1.jpg')).to.have.length(1);
        expect(notices).to.have.length(1);
      });
    });
  });

  describe('sensor names (#420)', () => {
    it('shows them under the Sensor tool only', async () => {
      const namesUnder = async (tool: 'sensor' | 'car' | 'track' | 'ruler') =>
        (await mountWithTool(tool)).shadowRoot!.querySelector('rr-viewer')!.sensorNames;
      expect(await namesUnder('sensor')).to.equal(true);
      expect(await namesUnder('car')).to.equal(false);
      expect(await namesUnder('track')).to.equal(false);
      expect(await namesUnder('ruler')).to.equal(false);

      const el = await mountWithTool('sensor');
      el.session!.selectTool('calibration');
      await el.updateComplete;
      expect(el.shadowRoot!.querySelector('rr-viewer')!.sensorNames).to.equal(false);
    });
  });

  describe('the reveal after an undo (#37)', () => {
    // The session reports what an undo or redo changed; the editor decides which
    // of those objects still exist on the image now on screen, and lights them.
    // Nothing here asserts that a glow is visible — jsdom neither lays out nor
    // paints — only which objects are marked as lit.

    const car = (id: string, x: number, width = 200): CarLabel => ({
      id,
      class: 'stock',
      provenance: 'human',
      p0: { x, y: 100 },
      p1: { x: x + width, y: 100 },
    });

    /** What the viewer was told to light. */
    const highlightOf = (el: RREditorView) =>
      el.shadowRoot!.querySelector('rr-viewer')!.highlight;

    /** Places `labels` on an image as one entry, the way an edit would. */
    async function place(el: RREditorView, filename: string, labels: CarLabel[]) {
      await el.session!.history.record('place car', { kind: 'image', filename }, () => {
        archive.getImages().find(image => image.filename === filename)!.labels = labels;
      });
    }

    it('lights the car an entry changed, on the image it revealed', async () => {
      await addSecondImage();
      const el = await mount();
      await place(el, 'images/img2.jpg', [car('car-a', 100), car('car-b', 600)]);
      await el.session!.undo();
      await selectImage(el, 0);

      await el.session!.redo();
      await el.updateComplete;

      expect(el.session!.image!.filename).to.equal('images/img2.jpg');
      expect(highlightOf(el)).to.deep.equal({
        cars: ['car-a', 'car-b'],
        sensors: [],
        calibration: [],
        trackClicks: [],
        blocks: [],
      });
    });

    it('drops an object the apply removed, rather than throwing', async () => {
      // The undone *add*: the entry names a car that is no longer there once
      // the snapshot has landed. Revealing it is a no-op, not an error.
      const el = await mount();
      await place(el, 'frame1.jpg', [car('car-a', 100)]);

      await el.session!.undo();
      await el.updateComplete;

      expect(highlightOf(el)).to.be.null;
    });

    it('lights a layout object without changing the image on screen', async () => {
      await addSecondImage();
      const el = await mountWithTool('sensor');
      await clickAt(el, { x: 50, y: 100 });
      const { id } = sensors()[0];
      await el.session!.undo();
      el.session!.setView('label');
      await el.updateComplete;
      await selectImage(el, 1);

      await el.session!.redo();
      await el.updateComplete;

      expect(highlightOf(el)!.sensors).to.deep.equal([id]);
      expect(el.shadowRoot!.querySelector('rr-thumbnail-bar')!.selectedIndex).to.equal(1);
    });

    it('lights the sensor an id change touched, in both directions', async () => {
      // The entry names both ids — it is a diff of its snapshots — and the one
      // the apply left behind is dropped here, so the glow lands on the sensor
      // that is actually there.
      const el = await mountWithTool('sensor');
      await clickAt(el, { x: 50, y: 100 });
      const { id } = sensors()[0];
      await el.session!.editSensor(id, { id: 'c3.a', name: null });

      await el.session!.undo();
      await el.updateComplete;
      expect(highlightOf(el)!.sensors).to.deep.equal([id]);

      await el.session!.redo();
      await el.updateComplete;
      expect(highlightOf(el)!.sensors).to.deep.equal(['c3.a']);
    });

    describe('a block (#1948)', () => {
      /** An editor in Setup whose newest step made the block c3. */
      async function mountWithBlock() {
        const el = await mount();
        await el.session!.history.record('make block', { kind: 'layout' }, () => {
          archive.setSensors([{ id: 'c3.A', x: 20, y: 100 }, { id: 'c3.B', x: 80, y: 100 }], [{ name: 'c3' }]);
        });
        return el;
      }

      /** Undoes or redoes, then says what is lit: the blocks, and the sensors. */
      async function step(el: RREditorView, act: 'undo' | 'redo') {
        await el.session![act]();
        await el.updateComplete;
        const highlight = highlightOf(el);
        return highlight && { blocks: highlight.blocks, sensors: highlight.sensors };
      }

      it('is lit by the undo of its removal, and by nothing on the redo', async () => {
        const el = await mountWithBlock();
        await el.session!.removeBlock('c3');

        expect(await step(el, 'undo')).to.deep.equal({ blocks: ['c3'], sensors: [] });
        expect(await step(el, 'redo')).to.be.null;
      });

      it('is lit under the name it has after the undo and the redo of a rename, with its sensors', async () => {
        const el = await mountWithBlock();
        await el.session!.renameBlock('c3', 'c4');

        expect(await step(el, 'undo')).to.deep.equal({ blocks: ['c3'], sensors: ['c3.A', 'c3.B'] });
        expect(await step(el, 'redo')).to.deep.equal({ blocks: ['c4'], sensors: ['c4.A', 'c4.B'] });
      });

      it('is lit by the redo that makes it, and by nothing on the undo', async () => {
        const el = await mountWithBlock();

        expect(await step(el, 'undo')).to.be.null;
        expect(await step(el, 'redo')).to.deep.equal({ blocks: ['c3'], sensors: ['c3.A', 'c3.B'] });
      });
    });

    it('lights the clicks an undo brought back, by pixel', async () => {
      calibrate();
      archive.getManifest().layout.tracks = [
        {
          nodes: [
            { x: 100, y: 100, heading: 0 },
            { x: 300, y: 100, heading: 0 },
          ],
          clicks: [
            { x: 100, y: 100 },
            { x: 300, y: 100 },
          ],
        },
      ];
      const el = await mountWithTool('track');
      await el.session!.delete({ kind: 'track', line: 0, px: { x: 100, y: 100 } });

      await el.session!.undo();
      await el.updateComplete;

      expect(highlightOf(el)!.trackClicks).to.deep.equal([
        { x: 100, y: 100 },
        { x: 300, y: 100 },
      ]);
    });

    it('resolves a reference point by pixel, and follows it through a renumbering', async () => {
      // The viewer addresses a point by index, and an edit landing while the
      // glow is up renumbers the list.
      archive.getManifest().layout.calibration.points = [
        { px: { x: 10, y: 20 }, world: { x: 0, y: 0, z: 0 } },
        { px: { x: 30, y: 40 }, world: { x: 250, y: 0, z: 0 } },
      ];
      const el = await mount();
      await el.session!.editReferencePoint(1, { x: 30, y: 40 }, { x: 0, y: 250, z: 0 });

      await el.session!.undo();
      await el.updateComplete;
      expect(highlightOf(el)!.calibration).to.deep.equal([1]);

      const layout = archive.getManifest().layout;
      layout.calibration = { points: [layout.calibration.points[1]] };
      el.requestUpdate();
      await el.updateComplete;
      expect(highlightOf(el)!.calibration).to.deep.equal([0]);
    });

    it('takes the glow away again', async () => {
      const el = await mount();
      await place(el, 'frame1.jpg', [car('car-a', 100)]);
      await el.session!.undo();
      vi.useFakeTimers();
      try {
        await el.session!.redo();
        await el.updateComplete;
        expect(highlightOf(el)!.cars).to.deep.equal(['car-a']);

        vi.advanceTimersByTime(HIGHLIGHT_DURATION_MS);
        await el.updateComplete;

        expect(highlightOf(el)).to.be.null;
      } finally {
        vi.useRealTimers();
      }
    });

    it('names a sensor it lights under any tool, until the glow ends (#420)', async () => {
      const el = await mountWithTool('sensor');
      await clickAt(el, { x: 50, y: 100 });
      const { id } = sensors()[0];
      await el.session!.undo();
      el.session!.selectTool('calibration');
      await el.updateComplete;
      const viewer = el.shadowRoot!.querySelector('rr-viewer')!;
      const nameOf = () => viewer.shadowRoot!.querySelector(`.sensor[data-sensor-id="${id}"] text`);
      vi.useFakeTimers();
      try {
        await el.session!.redo();
        await el.updateComplete;
        await viewer.updateComplete;
        expect(nameOf()).to.exist;

        vi.advanceTimersByTime(HIGHLIGHT_DURATION_MS);
        await el.updateComplete;
        await viewer.updateComplete;

        expect(nameOf()).to.be.null;
      } finally {
        vi.useRealTimers();
      }
    });

    it('drops a stale glow when the user switches image', async () => {
      await addSecondImage();
      const el = await mount();
      await place(el, 'frame1.jpg', [car('car-a', 100)]);
      await el.session!.undo();
      await el.session!.redo();
      await el.updateComplete;

      await selectImage(el, 1);

      expect(highlightOf(el)).to.be.null;
    });

    describe('under zoom', () => {
      /** A frame big enough to have corners worth zooming into. */
      function widen() {
        archive.getManifest().camera.resolution = { width: 1000, height: 1000 };
      }

      const zoomOf = (el: RREditorView) => el.shadowRoot!.querySelector('rr-viewer')!.zoom;

      /** Zooms to a rect by drawing it. */
      async function zoomTo(el: RREditorView, rect: Rect) {
        await drag(el, [
          { x: rect.x, y: rect.y },
          { x: rect.x + rect.width, y: rect.y + rect.height },
        ]);
      }

      /** One car placed, undone and redone, with the view zoomed to `rect` before the redo. */
      async function redoUnder(labels: CarLabel[], rect: Rect) {
        widen();
        const el = await mount();
        await place(el, 'frame1.jpg', labels);
        await el.session!.undo();
        await zoomTo(el, rect);
        await el.session!.redo();
        await el.updateComplete;
        return el;
      }

      it('pans to what a redo changed, keeping the zoom level', async () => {
        const el = await redoUnder([car('car-a', 100, 40)], { x: 700, y: 700, width: 200, height: 200 });
        // Centred on the car, at the same 200x200, clamped to the frame.
        expect(zoomOf(el)).to.deep.equal({ x: 20, y: 0, width: 200, height: 200 });
      });

      it('leaves the zoom alone when what changed is already on screen', async () => {
        const el = await redoUnder([car('car-a', 720, 40)], { x: 700, y: 50, width: 200, height: 200 });
        expect(zoomOf(el)).to.deep.equal({ x: 700, y: 50, width: 200, height: 200 });
      });

      it('gives the zoom up when what changed does not fit at this level', async () => {
        const el = await redoUnder([car('car-a', 50, 900)], { x: 700, y: 700, width: 200, height: 200 });
        expect(zoomOf(el)).to.be.null;
      });

      it('moves the view no more than it lights anything, for an undone add', async () => {
        widen();
        const el = await mount();
        await place(el, 'frame1.jpg', [car('car-a', 100, 40)]);
        await zoomTo(el, { x: 700, y: 700, width: 200, height: 200 });

        await el.session!.undo();
        await el.updateComplete;

        expect(zoomOf(el)).to.deep.equal({ x: 700, y: 700, width: 200, height: 200 });
      });
    });
  });

  describe('zoom (#44)', () => {
    // The editor's half of the feature: which gesture means what, and what the
    // viewer is handed. Nothing here claims the photograph moved — jsdom
    // neither lays out nor paints, and the arithmetic itself is covered in
    // geometry.test.ts.

    /** A frame big enough to have corners worth zooming into. */
    function widen() {
      archive.getManifest().camera.resolution = { width: 1000, height: 1000 };
    }

    const viewerOf = (el: RREditorView) => el.shadowRoot!.querySelector('rr-viewer')!;
    const zoomOf = (el: RREditorView) => viewerOf(el).zoom;
    const fitControl = (el: RREditorView) => el.shadowRoot!.querySelector('.fit-control');

    /** What `rr-viewer` reports once it has a laid-out box to measure. */
    async function reportViewport(el: RREditorView, size: { width: number; height: number }) {
      viewerOf(el).dispatchEvent(
        new CustomEvent('rr-viewport', { detail: size, bubbles: true, composed: true })
      );
      await el.updateComplete;
    }

    /**
     * A drag whose pointer is reported on the glass as well as on the image.
     *
     * At one image pixel per screen pixel the two are the same number, which is
     * the simplest honest stand-in for an unzoomed viewport — and a pan is the
     * one gesture that reads the screen pair.
     */
    async function viewDrag(
      el: RREditorView,
      path: readonly Point[],
      { shiftKey = false }: { shiftKey?: boolean } = {}
    ) {
      const options = (point: Point) => ({ shiftKey, client: { x: point.x, y: point.y } });
      gesture(el, 'rr-pointer-down', path[0], 1, options(path[0]));
      for (const point of path.slice(1)) {
        gesture(el, 'rr-pointer-move', point, 1, options(point));
      }
      gesture(el, 'rr-pointer-up', path[path.length - 1], 1, options(path[path.length - 1]));
      await flush();
      await el.updateComplete;
    }

    /** Zooms to a rect by drawing it. */
    async function zoomTo(el: RREditorView, rect: Rect) {
      await viewDrag(el, [
        { x: rect.x, y: rect.y },
        { x: rect.x + rect.width, y: rect.y + rect.height },
      ]);
    }

    /** Escape as the browser delivers it: on the focused element, bubbling. */
    async function pressEscape(el: RREditorView) {
      document.body.dispatchEvent(
        new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, composed: true })
      );
      await el.updateComplete;
    }

    /** A wheel turn over `at`, as the viewer reports it. A negative `deltaY` zooms in. */
    function wheel(el: RREditorView, at: Point, deltaY: number) {
      const originalEvent = new WheelEvent('wheel', { deltaY, cancelable: true });
      viewerOf(el).dispatchEvent(
        new CustomEvent('rr-wheel', {
          detail: { point: at, imagePxPerScreenPx: 1, originalEvent },
          bubbles: true,
          composed: true,
        })
      );
      return originalEvent;
    }

    it('zooms in about the pointer when the wheel turns toward the screen', async () => {
      widen();
      const el = await mount();

      const event = wheel(el, { x: 250, y: 500 }, -100);
      await el.updateComplete;

      const rect = zoomOf(el)!;
      expect(rect.width).to.be.below(1000);
      expect((250 - rect.x) / rect.width).to.be.closeTo(0.25, 1e-9);
      expect((500 - rect.y) / rect.height).to.be.closeTo(0.5, 1e-9);
      expect(event.defaultPrevented).to.be.true;
    });

    it('zooms back out to fit when the wheel turns away', async () => {
      widen();
      const el = await mount();
      await zoomTo(el, { x: 400, y: 400, width: 200, height: 200 });

      wheel(el, { x: 500, y: 500 }, 2000);
      await el.updateComplete;

      expect(zoomOf(el)).to.be.null;
    });

    it('is unzoomed until a gesture zooms it', async () => {
      widen();
      const el = await mount();
      expect(zoomOf(el)).to.be.null;
      expect(fitControl(el)).to.not.exist;
    });

    it('zooms to the rectangle a drag draws on empty image', async () => {
      widen();
      const el = await mount();

      await viewDrag(el, [
        { x: 100, y: 100 },
        { x: 400, y: 300 },
      ]);

      expect(zoomOf(el)).to.deep.equal({ x: 100, y: 100, width: 300, height: 200 });
    });

    it('draws the band while the drag is in flight, and takes it away after', async () => {
      widen();
      const el = await mount();

      gesture(el, 'rr-pointer-down', { x: 100, y: 100 }, 1);
      gesture(el, 'rr-pointer-move', { x: 400, y: 300 }, 1);
      await el.updateComplete;
      expect(viewerOf(el).zoomPreview).to.deep.equal({ x: 100, y: 100, width: 300, height: 200 });

      gesture(el, 'rr-pointer-up', { x: 400, y: 300 }, 1);
      await flush();
      await el.updateComplete;
      expect(viewerOf(el).zoomPreview).to.be.null;
    });

    it('caps a few-pixel drag at one frame pixel per grab radius', async () => {
      widen();
      const el = await mount();
      await reportViewport(el, { width: 700, height: 700 });

      await viewDrag(el, [
        { x: 500, y: 500 },
        { x: 506, y: 506 },
      ]);

      // 700 screen px over 14 per frame px: 50 frame px, not six.
      expect(zoomOf(el)!.width).to.be.closeTo(50, 1e-9);
      expect(zoomOf(el)!.height).to.be.closeTo(50, 1e-9);
    });

    it('zooms on a Shift-drag that begins on an object, and moves nothing', async () => {
      widen();
      archive.getManifest().layout.calibration.points = [
        { px: { x: 100, y: 100 }, world: { x: 0, y: 0, z: 0 } },
      ];
      const el = await mount();
      const history = el.session!.history;

      await viewDrag(
        el,
        [
          { x: 100, y: 100 },
          { x: 400, y: 400 },
        ],
        { shiftKey: true }
      );

      expect(zoomOf(el)).to.deep.equal({ x: 100, y: 100, width: 300, height: 300 });
      expect(points()[0].px).to.deep.equal({ x: 100, y: 100 });
      expect(history.size).to.equal(0);
    });

    it('pans while zoomed, against the pointer and clamped to the frame', async () => {
      widen();
      const el = await mount();
      await zoomTo(el, { x: 400, y: 400, width: 200, height: 200 });

      await viewDrag(el, [
        { x: 500, y: 500 },
        { x: 600, y: 520 },
      ]);
      // The photograph follows the finger, so the region shown moves the other
      // way — and stays the same size.
      expect(zoomOf(el)).to.deep.equal({ x: 300, y: 380, width: 200, height: 200 });

      await viewDrag(el, [
        { x: 500, y: 500 },
        { x: 1500, y: 500 },
      ]);
      expect(zoomOf(el)!.x).to.equal(0);
    });

    it('converts a pan through the ratio the viewer reports', async () => {
      // Every other test here runs at one frame pixel per screen pixel, where
      // the conversion is invisible. Zoomed **out** — two frame pixels per
      // screen pixel — the same travel on the glass has to move the view twice
      // as far across the photograph.
      widen();
      const el = await mount();
      await zoomTo(el, { x: 400, y: 400, width: 200, height: 200 });

      const client = (x: number) => ({ shiftKey: false, client: { x, y: 500 } });
      gesture(el, 'rr-pointer-down', { x: 500, y: 500 }, 2, client(500));
      gesture(el, 'rr-pointer-move', { x: 560, y: 500 }, 2, client(550));
      gesture(el, 'rr-pointer-up', { x: 560, y: 500 }, 2, client(550));
      await flush();
      await el.updateComplete;

      // 50 screen px of travel, 100 frame px of view.
      expect(zoomOf(el)!.x).to.equal(300);
    });

    it('grabs a handle at the same screen distance at every zoom', async () => {
      // The tolerance the viewer reports is what makes this true, and nothing
      // in the hit-test changed for zoom: 20 frame pixels away is a hit at two
      // frame pixels per screen pixel (10 screen px, inside the 14 px radius)
      // and a miss at one half (40 screen px, outside it).
      widen();
      archive.getManifest().layout.calibration.points = [
        { px: { x: 100, y: 100 }, world: { x: 0, y: 0, z: 0 } },
      ];
      const el = await mount('setup');
      const history = el.session!.history;

      const drag = async (ratio: number) => {
        gesture(el, 'rr-pointer-down', { x: 120, y: 100 }, ratio);
        gesture(el, 'rr-pointer-move', { x: 220, y: 100 }, ratio);
        gesture(el, 'rr-pointer-up', { x: 220, y: 100 }, ratio);
        await flush();
        await el.updateComplete;
      };

      await drag(0.5);
      expect(points()[0].px).to.deep.equal({ x: 100, y: 100 });
      expect(history.size).to.equal(0);

      await drag(2);
      expect(points()[0].px).to.deep.equal({ x: 200, y: 100 });
      expect(history.size).to.equal(1);
    });

    it('still moves an object a drag begins on, at any zoom, as one entry', async () => {
      widen();
      archive.getManifest().layout.calibration.points = [
        { px: { x: 100, y: 100 }, world: { x: 0, y: 0, z: 0 } },
      ];
      const el = await mount('setup');
      const history = el.session!.history;
      await zoomTo(el, { x: 0, y: 0, width: 300, height: 300 });

      await viewDrag(el, [
        { x: 100, y: 100 },
        { x: 140, y: 130 },
      ]);

      expect(points()[0].px).to.deep.equal({ x: 140, y: 130 });
      expect(history.size).to.equal(1);
      // The drag moved the point, not the view.
      expect(zoomOf(el)).to.deep.equal({ x: 0, y: 0, width: 300, height: 300 });
    });

    it('records nothing for a zoom, a pan or a fit', async () => {
      widen();
      const el = await mount();
      const history = el.session!.history;

      await zoomTo(el, { x: 400, y: 400, width: 200, height: 200 });
      await viewDrag(el, [
        { x: 500, y: 500 },
        { x: 550, y: 550 },
      ]);
      await pressEscape(el);

      expect(history.size).to.equal(0);
      expect(history.canUndo).to.be.false;
    });

    it('offers the fit control only while zoomed, and fits when it is used', async () => {
      widen();
      const el = await mount();
      await zoomTo(el, { x: 400, y: 400, width: 200, height: 200 });
      expect(fitControl(el)).to.exist;

      (fitControl(el) as HTMLElement).click();
      await el.updateComplete;

      expect(zoomOf(el)).to.be.null;
      expect(fitControl(el)).to.not.exist;
    });

    it('fits on Escape', async () => {
      widen();
      const el = await mount();
      await zoomTo(el, { x: 400, y: 400, width: 200, height: 200 });

      await pressEscape(el);

      expect(zoomOf(el)).to.be.null;
    });

    it('leaves the zoom alone when Escape closes a context menu', async () => {
      // The menu swallows its own dismissing keystroke, exactly as it swallows
      // the dismissing press: one Escape closes one thing.
      widen();
      archive.setSensors([{ id: 'sensor-a', x: 500, y: 500 }]);
      const el = await mount('setup');
      await zoomTo(el, { x: 400, y: 400, width: 200, height: 200 });
      await rightClickAt(el, { x: 500, y: 500 });
      expect(menuOf(el).open).to.be.true;

      await pressEscape(el);

      expect(menuOf(el).open).to.be.false;
      expect(zoomOf(el)).to.deep.equal({ x: 400, y: 400, width: 200, height: 200 });
    });

    it('keeps the zoom across an image change and drops it for a new archive', async () => {
      widen();
      await addImage('images/img2.jpg');
      const el = await mount();
      await zoomTo(el, { x: 400, y: 400, width: 200, height: 200 });

      el.shadowRoot!.querySelector('rr-thumbnail-bar')!.dispatchEvent(
        new CustomEvent('rr-image-select', { detail: { index: 1 }, bubbles: true, composed: true })
      );
      await el.updateComplete;
      // The rect is in the per-layout authored frame, so it names the same
      // region on every image of the archive.
      expect(zoomOf(el)).to.deep.equal({ x: 400, y: 400, width: 200, height: 200 });

      const fresh = await archiveOf({ manifest: manifestOf('Other', 1000, 'ref.jpg') });
      vi.spyOn(fresh, 'getImage').mockResolvedValue(new Uint8Array());
      el.session = new EditSession(fresh);
      await el.updateComplete;

      expect(zoomOf(el)).to.be.null;
    });

    it('lets a chain survive a zoom', async () => {
      // The case zoom earns its keep on: chaining a consist while aiming at
      // couplers. Zoom writes nothing and changes no geometry, so the anchor
      // is still there afterwards.
      widen();
      calibrate();
      layRows();
      const el = await mount();
      el.session!.selectTool('car');

      await clickAt(el, { x: 100, y: 100 });
      await zoomTo(el, { x: 50, y: 50, width: 300, height: 300 });
      await clickAt(el, { x: 300, y: 100 });

      const labels = archive.getImages()[0].labels;
      expect(labels).to.have.length(1);
      expect(labels[0].p0).to.deep.equal({ x: 100, y: 100 });
      expect(labels[0].p1).to.deep.equal({ x: 300, y: 100 });
      expect(zoomOf(el)).to.deep.equal({ x: 50, y: 50, width: 300, height: 300 });
    });
  });
});

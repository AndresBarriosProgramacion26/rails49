import { describe, it, expect, vi, beforeEach } from 'vitest';
import { fixture, html } from '@open-wc/testing';
import { MANIFEST_VERSION, R49Archive, type ManifestData } from '@rails49/r49';
import { archiveOf } from './archiveFixture.js';
import type { Point } from '@rails49/r49';
import { EditSession } from '../src/editSession.js';
import { readPredictions, readScoredPositions } from '../src/findingsFiles.js';
import '../src/rr-editor-view.js';
import type { RREditorView } from '../src/rr-editor-view.js';
import type { RRFindingsQueue } from '../src/rr-findings-queue.js';

/** A session on `archive` in the Review view, where the queue shows (#458). */
function review(archive: R49Archive): EditSession {
  const session = new EditSession(archive);
  session.setView('review');
  return session;
}

// The thumbnail needs `createImageBitmap`, which jsdom lacks.
vi.mock('../src/thumbnail.js', () => ({
  makeThumbnail: async (image: Blob) => image,
}));

const COMMIT = '8d0e41a3b7c2f95e6a1d4c07b3e9f2a5c6d81b40';

/** A box in the predictions file's fields, along y = 500 from x0 to x1. */
function box(x0: number, x1: number, confidence: number) {
  return {
    cx: (x0 + x1) / 2,
    cy: 500,
    length: x1 - x0,
    width: 180,
    angle: 0,
    class: 'stock',
    confidence,
  };
}

/** A predictions file: b.jpg's two phantoms, then a.jpg's one, and two entries elsewhere. */
function predictionsFile(commit: string | null = COMMIT) {
  const entry = (archive: string, image: string, boxes: ReturnType<typeof box>[]) => ({
    archive,
    image,
    main_model: false,
    boxes,
  });
  return JSON.stringify({
    format: 'predictions-1',
    r49_commit: commit,
    confidence_threshold: 0.25,
    confidence_floor: 0.05,
    images: [
      entry('archive', 'a.jpg', [box(0, 300, 0.6)]),
      entry('archive', 'images/b.jpg', [box(0, 300, 0.9), box(1000, 1300, 0.3)]),
      entry('other', 'a.jpg', [box(0, 300, 0.9)]),
      entry('other', 'z.jpg', []),
    ],
  });
}

/**
 * A scored-positions file: a false occupied on c.jpg at x 100 to 120 on the
 * track, scored above every phantom, and one entry elsewhere.
 */
function scoredPositionsFile(commit: string | null = null, falseOccupied = 0.95) {
  const entry = (archive: string, image: string, along: number[], score: number[]) => ({
    archive,
    image,
    tracks: [
      {
        track: 0,
        along_g: along,
        x: along.map(a => a * 10),
        y: along.map(() => 500),
        occupied: along.map(() => 0),
        score,
        end_g: along.map(() => null),
        car_class: along.map(() => null),
      },
    ],
  });
  return JSON.stringify({
    format: 'scored-positions-2',
    r49_commit: commit,
    threshold: 0.5,
    patch: { across_g: 3, along_g: 6 },
    images: [
      entry('archive', 'images/c.jpg', [9, 10, 11, 12, 13], [0.1, falseOccupied, 0.8, 0.7, 0.2]),
      entry('other', 'images/c.jpg', [10], [0.9]),
    ],
  });
}

const flush = () => new Promise(resolve => setTimeout(resolve, 0));

describe('rr-editor-view with a predictions file (#439)', () => {
  let archive: R49Archive;

  /** The calibrated test layout, whose reference image is `reference`. */
  function manifestOf(reference: string): ManifestData {
    return {
      version: MANIFEST_VERSION,
      id: 'archive',
      layout: {
        name: 'Test',
        scale: 'N',
        calibration: {
          points: [
            { px: { x: 0, y: 0 }, world: { x: 0, y: 0, z: 0 } },
            { px: { x: 100, y: 0 }, world: { x: 10, y: 0, z: 0 } },
          ],
        },
        tracks: [{ nodes: [{ x: -1000, y: 500, heading: 0 }, { x: 5000, y: 500, heading: 0 }] }],
      },
      camera: { resolution: { width: 4000, height: 1000 } },
      reference,
    };
  }

  /** An archive of `images`, each labeled complete, the first its reference image. */
  async function archiveOfImages(images: readonly string[]): Promise<R49Archive> {
    const labels = Object.fromEntries(images.map(filename => [filename, { labeled_complete: true }]));
    return await archiveOf({ manifest: manifestOf(images[0]), images, labels });
  }

  beforeEach(async () => {
    archive = await archiveOfImages(['a.jpg', 'images/b.jpg', 'images/c.jpg']);
    vi.spyOn(archive, 'getImage').mockResolvedValue(new Uint8Array());
    global.URL.createObjectURL = vi.fn().mockReturnValue('blob:mock-url');
    global.URL.revokeObjectURL = vi.fn();
  });

  async function mount() {
    return fixture<RREditorView>(html`
      <rr-editor-view .session=${review(archive)}></rr-editor-view>
    `);
  }

  /** Opens `text` as a file of `model`'s, as `rr-app` passes it down. */
  async function open(
    el: RREditorView,
    text: string,
    model: 'predictions' | 'scoredPositions' = 'predictions'
  ) {
    el.findingsFiles =
      model === 'predictions'
        ? { ...el.findingsFiles, predictions: readPredictions(text) }
        : { ...el.findingsFiles, scoredPositions: readScoredPositions(text) };
    el.findingsRefusal = null;
    await flush();
    await el.updateComplete;
  }

  const queueOf = (el: RREditorView) =>
    el.shadowRoot!.querySelector<RRFindingsQueue>('rr-findings-queue');

  async function stepOn(el: RREditorView, delta: 1 | -1 = 1) {
    queueOf(el)!.dispatchEvent(
      new CustomEvent('rr-findings-step', { detail: { delta }, bubbles: true, composed: true })
    );
    await el.updateComplete;
  }

  it("shows the queue, the file's r49 commit and its count for other archives", async () => {
    const el = await mount();

    await open(el, predictionsFile());

    const queue = queueOf(el)!;
    expect(queue.files).to.deep.equal([{ name: 'Predictions', r49Commit: COMMIT, elsewhere: 2 }]);
    expect(queue.total).to.equal(3);
    expect(queue.position).to.equal(1);
    expect(queue.finding?.kind).to.equal('phantom');
    expect(queue.finding?.score).to.equal(0.9);
  });

  it('shows the queue only in the Review view (#458)', async () => {
    const el = await mount();
    await open(el, predictionsFile());

    el.session!.setView('label');
    await el.updateComplete;

    expect(queueOf(el)).to.be.null;
  });

  it("goes to a replaced archive's first finding with the files kept (#463)", async () => {
    const el = await mount();
    await open(el, predictionsFile());
    await stepOn(el);
    await stepOn(el);
    expect(el.session!.image?.filename).to.equal('a.jpg');

    // Another archive, whose first image, 0.jpg, has no finding.
    const next = await archiveOfImages(['0.jpg', 'images/b.jpg', 'images/c.jpg']);
    vi.spyOn(next, 'getImage').mockResolvedValue(new Uint8Array());

    el.session = review(next);
    await flush();
    await el.updateComplete;

    expect(el.session.image?.filename).to.equal('images/b.jpg');
    expect(queueOf(el)!.position).to.equal(1);
  });

  it("goes to the first finding's image, zoomed to it, with its box drawn", async () => {
    const el = await mount();

    await open(el, predictionsFile());

    expect(el.session!.image?.filename).to.equal('images/b.jpg');
    const viewer = el.shadowRoot!.querySelector('rr-viewer')!;
    expect(viewer.zoom).to.not.equal(null);
    expect(viewer.zoom!.x).to.equal(0);
    expect(viewer.detections).to.have.length(1);
    expect(viewer.detections[0].confidence).to.equal(0.9);
  });

  it('takes a step from the bar, and shows where it went', async () => {
    const el = await mount();
    await open(el, predictionsFile());

    await stepOn(el);

    expect(queueOf(el)!.finding?.score).to.equal(0.3);
    expect(queueOf(el)!.position).to.equal(2);
    expect(queueOf(el)!.canPrevious).to.be.true;
  });

  it('shows the refusal it is given, and no queue with no file open', async () => {
    const el = await mount();
    await open(el, predictionsFile());

    el.findingsFiles = { predictions: null, scoredPositions: null };
    el.findingsRefusal = 'The predictions file was not opened: a reason';
    await el.updateComplete;

    expect(queueOf(el)).to.equal(null);
    const refusal = el.shadowRoot!.querySelector('.findings-refusal')!;
    expect(refusal.textContent).to.equal('The predictions file was not opened: a reason');
  });

  it('replaces the open file with the next one', async () => {
    const el = await mount();
    await open(el, predictionsFile());

    await open(el, predictionsFile(null));

    expect(queueOf(el)!.files).to.deep.equal([
      { name: 'Predictions', r49Commit: null, elsewhere: 2 },
    ]);
    expect(el.shadowRoot!.querySelector('.findings-refusal')).to.equal(null);
  });

  it('holds a file of each model at once, each with its r49 commit and count', async () => {
    const el = await mount();
    await open(el, predictionsFile());

    await open(el, scoredPositionsFile(), 'scoredPositions');

    const queue = queueOf(el)!;
    expect(queue.files).to.deep.equal([
      { name: 'Predictions', r49Commit: COMMIT, elsewhere: 2 },
      { name: 'Scored positions', r49Commit: null, elsewhere: 1 },
    ]);
    expect(queue.total).to.equal(4);
  });

  it('shows a refusal above the queue of the file still open', async () => {
    const el = await mount();
    await open(el, predictionsFile());

    el.findingsRefusal = 'The scored-positions file was not opened: a reason';
    await el.updateComplete;

    expect(queueOf(el)!.files.map(file => file.name)).to.deep.equal(['Predictions']);
    expect(el.shadowRoot!.querySelector('.findings-refusal')).to.not.equal(null);
  });

  it('shows a classifier finding as a stretch of track, with the zoom framing it', async () => {
    const el = await mount();

    await open(el, scoredPositionsFile(), 'scoredPositions');

    expect(el.session!.image?.filename).to.equal('images/c.jpg');
    const queue = queueOf(el)!;
    expect(queue.finding?.kind).to.equal('false-occupied');
    expect(queue.finding?.score).to.equal(0.95);
    const viewer = el.shadowRoot!.querySelector('rr-viewer')!;
    expect(viewer.stretch?.points).to.deep.equal([
      { x: 100, y: 500 },
      { x: 110, y: 500 },
      { x: 120, y: 500 },
    ]);
    expect(viewer.detections).to.have.length(0);
    const zoom = viewer.zoom!;
    expect(zoom.x).to.be.below(100);
    expect(zoom.x + zoom.width).to.be.above(120);
    expect(zoom.y).to.be.below(500);
    expect(zoom.y + zoom.height).to.be.above(500);
  });

  it('keeps the zoom the person set on a classifier finding', async () => {
    const el = await mount();
    await open(el, scoredPositionsFile(), 'scoredPositions');

    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }));
    await el.updateComplete;

    expect(el.shadowRoot!.querySelector('rr-viewer')!.zoom).to.equal(null);
  });

  describe('a drag', () => {
    /**
     * Two false occupied stretches on c.jpg, at x 100 to 120 and x 600 to 610,
     * and a car between them from x 300 to 400.
     */
    async function mountTwoStretches() {
      archive.getImages()[2].labels = [
        {
          id: 'C1abcdefghi',
          class: 'stock',
          provenance: 'human',
          p0: { x: 300, y: 500 },
          p1: { x: 400, y: 500 },
        },
      ];
      const el = await mount();
      const along = [9, 10, 11, 12, 13, 59, 60, 61, 62];
      const file = JSON.parse(scoredPositionsFile());
      file.images[0].tracks[0] = {
        track: 0,
        along_g: along,
        x: along.map(a => a * 10),
        y: along.map(() => 500),
        occupied: along.map(() => 0),
        score: [0.1, 0.95, 0.8, 0.7, 0.2, 0.1, 0.8, 0.7, 0.1],
        end_g: along.map(() => null),
        car_class: along.map(() => null),
      };
      await open(el, JSON.stringify(file), 'scoredPositions');
      expect(queueOf(el)!.total).to.equal(2);
      return el;
    }

    /** Presses on the car's left end and drags it over the first stretch, with an update on the way. */
    async function dragOver(el: RREditorView) {
      pointer(el, 'rr-pointer-down', { x: 300, y: 500 });
      pointer(el, 'rr-pointer-move', { x: 50, y: 500 });
      await el.updateComplete;
      expect(el.session!.image?.labels[0].p0.x).to.equal(50);
    }

    it('keeps the zoom on the way, and frames the next finding once it ends', async () => {
      const el = await mountTwoStretches();
      const viewer = el.shadowRoot!.querySelector('rr-viewer')!;
      const zoom = viewer.zoom;

      await dragOver(el);
      expect(viewer.zoom).to.deep.equal(zoom);
      pointer(el, 'rr-pointer-up', { x: 50, y: 500 });
      await flush();
      await el.updateComplete;

      expect(queueOf(el)!.finding?.score).to.equal(0.8);
      expect(viewer.zoom).to.not.deep.equal(zoom);
      expect(viewer.zoom!.x).to.be.below(600);
      expect(viewer.zoom!.x + viewer.zoom!.width).to.be.above(610);
    });
  });

  describe('the label is right (#441)', () => {
    const checked = (el: RREditorView, filename: string) =>
      el.session!.archive.getImages().find(image => image.filename === filename)!.checked;

    async function press(el: RREditorView, key: string) {
      window.dispatchEvent(new KeyboardEvent('keydown', { key }));
      await flush();
      await el.updateComplete;
    }

    it("adds a checked point at the finding's centre with the key, and steps on", async () => {
      const el = await mount();
      await open(el, predictionsFile());

      await press(el, 'c');

      expect(checked(el, 'images/b.jpg')).to.deep.equal([{ x: 150, y: 500 }]);
      expect(queueOf(el)!.hiddenByChecked).to.equal(1);
      expect(queueOf(el)!.finding?.score).to.equal(0.3);
    });

    it('draws the checked points while a findings file is open, and not otherwise', async () => {
      const el = await mount();
      el.session!.selectImage('images/b.jpg');
      await el.session!.addCheckedPoint({ x: 2000, y: 100 });
      await el.updateComplete;
      const viewer = () => el.shadowRoot!.querySelector('rr-viewer')!;
      expect(viewer().checkedPoints).to.deep.equal([]);

      await open(el, predictionsFile());

      expect(el.session!.image?.filename).to.equal('images/b.jpg');
      expect(viewer().checkedPoints).to.deep.equal([{ x: 2000, y: 100 }]);
    });

    it('removes a checked point from the context menu, and the finding it covered is back', async () => {
      const el = await mount();
      await open(el, predictionsFile());
      await press(el, 'c');
      expect(queueOf(el)!.total).to.equal(2);

      el.shadowRoot!.querySelector('rr-viewer')!.dispatchEvent(
        new CustomEvent('rr-pointer-contextmenu', {
          detail: {
            point: { x: 155, y: 500 },
            imagePxPerScreenPx: 1,
            originalEvent: new MouseEvent('contextmenu', { cancelable: true }),
          },
          bubbles: true,
          composed: true,
        })
      );
      await flush();
      const menu = el.shadowRoot!.querySelector('rr-context-menu')!;
      await menu.updateComplete;
      const item = menu.shadowRoot!.querySelector('sl-menu-item[value="delete"]')!;
      expect(item.textContent).to.contain('Remove checked point');
      menu.shadowRoot!.querySelector('sl-menu')!.dispatchEvent(
        new CustomEvent('sl-select', { detail: { item }, bubbles: true, composed: true })
      );
      await flush();
      await el.updateComplete;

      expect(checked(el, 'images/b.jpg')).to.equal(undefined);
      expect(queueOf(el)!.total).to.equal(3);
      expect(queueOf(el)!.hiddenByChecked).to.equal(0);
    });
  });

  describe('a reason for a checked point (#462)', () => {
    const checked = (el: RREditorView, filename: string) =>
      el.session!.archive.getImages().find(image => image.filename === filename)!.checked;

    async function press(el: RREditorView, key: string) {
      window.dispatchEvent(new KeyboardEvent('keydown', { key }));
      await flush();
      await el.updateComplete;
    }

    /** Opens the menu at `at` and picks the row `value`, which may sit in a submenu. */
    async function pick(el: RREditorView, at: Point, value: string) {
      el.shadowRoot!.querySelector('rr-viewer')!.dispatchEvent(
        new CustomEvent('rr-pointer-contextmenu', {
          detail: {
            point: at,
            imagePxPerScreenPx: 1,
            originalEvent: new MouseEvent('contextmenu', { cancelable: true }),
          },
          bubbles: true,
          composed: true,
        })
      );
      await flush();
      const menu = el.shadowRoot!.querySelector('rr-context-menu')!;
      await menu.updateComplete;
      const item = menu.shadowRoot!.querySelector(`sl-menu-item[value="${value}"]`)!;
      item.closest('sl-menu')!.dispatchEvent(
        new CustomEvent('sl-select', { detail: { item }, bubbles: true, composed: true })
      );
      await flush();
      await el.updateComplete;
    }

    it('one more key after the check sets the reason of the point just set, as its own entry', async () => {
      const el = await mount();
      await open(el, predictionsFile());

      await press(el, 'c');
      await press(el, '4');

      expect(checked(el, 'images/b.jpg')).to.deep.equal([{ x: 150, y: 500, reason: 'car end' }]);
      expect(el.session!.history.size).to.equal(2);
    });

    it('changes and removes the reason from the context menu', async () => {
      const el = await mount();
      await open(el, predictionsFile());
      await press(el, 'c');
      await press(el, '4');

      await pick(el, { x: 155, y: 500 }, 'reason:scenery');
      expect(checked(el, 'images/b.jpg')).to.deep.equal([{ x: 150, y: 500, reason: 'scenery' }]);

      await pick(el, { x: 155, y: 500 }, 'no-reason');
      expect(checked(el, 'images/b.jpg')).to.deep.equal([{ x: 150, y: 500 }]);
    });
  });

  /** A pointer event at `point`, shaped the way `rr-viewer` emits it. */
  function pointer(el: RREditorView, name: string, point: Point) {
    el.shadowRoot!.querySelector('rr-viewer')!.dispatchEvent(
      new CustomEvent(name, {
        detail: {
          point,
          imagePxPerScreenPx: 1,
          originalEvent: Object.assign(new MouseEvent(name, { button: 0 }), { pointerId: 1 }),
        },
        bubbles: true,
        composed: true,
      })
    );
  }
});

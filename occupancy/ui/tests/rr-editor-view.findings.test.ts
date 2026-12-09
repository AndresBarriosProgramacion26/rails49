import { describe, it, expect, vi, beforeEach } from 'vitest';
import { fixture, html } from '@open-wc/testing';
import { R49Archive } from '@rails49/r49';
import type { Point } from '@rails49/r49';
import { EditSession } from '../src/editSession.js';
import '../src/rr-editor-view.js';
import type { RREditorView } from '../src/rr-editor-view.js';
import type { RRFindingsQueue } from '../src/rr-findings-queue.js';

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
function predictionsFile(commit: string | null = COMMIT, format = 'predictions-1') {
  const entry = (archive: string, image: string, boxes: ReturnType<typeof box>[]) => ({
    archive,
    image,
    main_model: false,
    boxes,
  });
  return JSON.stringify({
    format,
    r49_commit: commit,
    confidence_threshold: 0.25,
    confidence_floor: 0.05,
    images: [
      entry('archive', 'a.jpg', [box(0, 300, 0.6)]),
      entry('archive', 'b.jpg', [box(0, 300, 0.9), box(1000, 1300, 0.3)]),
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
      },
    ],
  });
  return JSON.stringify({
    format: 'scored-positions-1',
    r49_commit: commit,
    threshold: 0.5,
    patch: { across_g: 3, along_g: 6 },
    images: [
      entry('archive', 'c.jpg', [9, 10, 11, 12, 13], [0.1, falseOccupied, 0.8, 0.7, 0.2]),
      entry('other', 'c.jpg', [10], [0.9]),
    ],
  });
}

const flush = () => new Promise(resolve => setTimeout(resolve, 0));

describe('rr-editor-view with a predictions file (#439)', () => {
  let archive: R49Archive;

  beforeEach(() => {
    archive = new R49Archive();
    archive.setManifest({
      version: 4,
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
        sensors: [],
        tracks: [{ nodes: [{ x: -1000, y: 500, heading: 0 }, { x: 5000, y: 500, heading: 0 }] }],
      },
      camera: { resolution: { width: 4000, height: 1000 } },
      images: ['a.jpg', 'b.jpg', 'c.jpg'].map(filename => ({
        filename,
        labeled_complete: true,
        labels: [],
      })),
    });
    vi.spyOn(archive, 'getImage').mockResolvedValue(new Uint8Array());
    global.URL.createObjectURL = vi.fn().mockReturnValue('blob:mock-url');
    global.URL.revokeObjectURL = vi.fn();
  });

  async function mount() {
    return fixture<RREditorView>(html`
      <rr-editor-view .session=${new EditSession(archive)}></rr-editor-view>
    `);
  }

  /**
   * Opens `text` through the editor's file picker: the click on the input it
   * makes is intercepted, and the file put on it.
   */
  async function open(
    el: RREditorView,
    text: string,
    picker: 'openPredictions' | 'openScoredPositions' = 'openPredictions'
  ) {
    const inputs: HTMLInputElement[] = [];
    const click = vi
      .spyOn(HTMLInputElement.prototype, 'click')
      .mockImplementation(function (this: HTMLInputElement) {
        inputs.push(this);
      });
    el[picker]();
    click.mockRestore();

    // jsdom's `File` may lack `text`, which is how the editor reads it.
    const file = new File([text], 'predictions.json', { type: 'application/json' });
    Object.defineProperty(file, 'text', { value: async () => text });
    Object.defineProperty(inputs[0], 'files', { value: [file] });
    inputs[0].dispatchEvent(new Event('change'));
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

  it('shows no queue until a file is opened', async () => {
    const el = await mount();

    expect(queueOf(el)).to.equal(null);
  });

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

  it("goes to the first finding's image, zoomed to it, with its box drawn", async () => {
    const el = await mount();

    await open(el, predictionsFile());

    expect(el.session!.image?.filename).to.equal('b.jpg');
    const viewer = el.shadowRoot!.querySelector('rr-viewer')!;
    expect(viewer.zoom).to.not.equal(null);
    expect(viewer.zoom!.x).to.equal(0);
    expect(viewer.detections).to.have.length(1);
    expect(viewer.detections[0].confidence).to.equal(0.9);
  });

  it("selects the next image on a step past an image's last finding", async () => {
    const el = await mount();
    await open(el, predictionsFile());

    await stepOn(el);
    expect(el.session!.image?.filename).to.equal('b.jpg');
    expect(queueOf(el)!.finding?.score).to.equal(0.3);
    expect(queueOf(el)!.position).to.equal(2);

    await stepOn(el);
    expect(el.session!.image?.filename).to.equal('a.jpg');
    expect(queueOf(el)!.finding?.score).to.equal(0.6);
    expect(queueOf(el)!.canNext).to.be.false;

    await stepOn(el, -1);
    expect(el.session!.image?.filename).to.equal('b.jpg');
    expect(queueOf(el)!.finding?.score).to.equal(0.3);
  });

  it('refuses a file in another format with the reader’s error, and shows no queue', async () => {
    const el = await mount();
    await open(el, predictionsFile());

    await open(el, predictionsFile(COMMIT, 'predictions-2'));

    expect(queueOf(el)).to.equal(null);
    const refusal = el.shadowRoot!.querySelector('.findings-refusal')!;
    expect(refusal.textContent).to.contain(
      'the predictions file states format "predictions-2", but the editor reads format "predictions-1"'
    );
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

    await open(el, scoredPositionsFile(), 'openScoredPositions');

    const queue = queueOf(el)!;
    expect(queue.files).to.deep.equal([
      { name: 'Predictions', r49Commit: COMMIT, elsewhere: 2 },
      { name: 'Scored positions', r49Commit: null, elsewhere: 1 },
    ]);
    expect(queue.total).to.equal(4);
  });

  it('replaces the open scored-positions file with the next one, and keeps the predictions', async () => {
    const el = await mount();
    await open(el, predictionsFile());
    await open(el, scoredPositionsFile(), 'openScoredPositions');

    await open(el, scoredPositionsFile(COMMIT, 0.6), 'openScoredPositions');

    const queue = queueOf(el)!;
    expect(queue.files.map(file => file.r49Commit)).to.deep.equal([COMMIT, COMMIT]);
    expect(queue.total).to.equal(4);
    expect(queue.position).to.equal(1);
    expect(queue.finding?.score).to.equal(0.9);
  });

  it('refuses a scored-positions file in another format, and keeps the predictions', async () => {
    const el = await mount();
    await open(el, predictionsFile());

    await open(el, predictionsFile(), 'openScoredPositions');

    expect(queueOf(el)!.files.map(file => file.name)).to.deep.equal(['Predictions']);
    const refusal = el.shadowRoot!.querySelector('.findings-refusal')!;
    expect(refusal.textContent).to.contain('The scored-positions file was not opened');
    expect(refusal.textContent).to.contain('format "predictions-1"');
  });

  it('shows a classifier finding as a stretch of track, with the zoom framing it', async () => {
    const el = await mount();

    await open(el, scoredPositionsFile(), 'openScoredPositions');

    expect(el.session!.image?.filename).to.equal('c.jpg');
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

  it('strikes a classifier finding once a car is labelled under it', async () => {
    const el = await mount();
    await open(el, scoredPositionsFile(), 'openScoredPositions');
    el.session!.selectTool('car');

    await clickAt(el, { x: 90, y: 500 });
    await clickAt(el, { x: 130, y: 500 });
    expect(el.session!.image?.labels).to.have.length(1);

    expect(queueOf(el)!.total).to.equal(0);
    expect(queueOf(el)!.finding).to.equal(null);
    expect(el.shadowRoot!.querySelector('rr-viewer')!.stretch).to.equal(null);
  });

  it('keeps the editing tools live: a car labelled under a phantom takes it out of the queue', async () => {
    const el = await mount();
    await open(el, predictionsFile());
    el.session!.selectTool('car');

    await clickAt(el, { x: 0, y: 500 });
    await clickAt(el, { x: 300, y: 500 });

    expect(el.session!.image?.labels).to.have.length(1);
    const queue = queueOf(el)!;
    expect(queue.total).to.equal(2);
    expect(queue.finding?.score).to.equal(0.3);
  });

  it('keeps the zoom the person set on a classifier finding', async () => {
    const el = await mount();
    await open(el, scoredPositionsFile(), 'openScoredPositions');

    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }));
    await el.updateComplete;

    expect(el.shadowRoot!.querySelector('rr-viewer')!.zoom).to.equal(null);
  });

  describe('the label is right (#441)', () => {
    const checked = (el: RREditorView, filename: string) =>
      el.session!.archive.getManifest().images.find(image => image.filename === filename)!.checked;

    async function press(el: RREditorView, key: string) {
      window.dispatchEvent(new KeyboardEvent('keydown', { key }));
      await flush();
      await el.updateComplete;
    }

    it("adds a checked point at the finding's centre and steps on; undo brings the finding back", async () => {
      const el = await mount();
      await open(el, predictionsFile());

      await press(el, 'c');

      expect(checked(el, 'b.jpg')).to.deep.equal([{ x: 150, y: 500 }]);
      expect(el.session!.history.size).to.equal(1);
      const queue = queueOf(el)!;
      expect(queue.total).to.equal(2);
      expect(queue.hiddenByChecked).to.equal(1);
      expect(el.session!.image?.filename).to.equal('b.jpg');
      expect(queue.finding?.score).to.equal(0.3);

      await el.session!.undo();
      await el.updateComplete;

      expect(checked(el, 'b.jpg')).to.equal(undefined);
      expect(queueOf(el)!.total).to.equal(3);
      expect(queueOf(el)!.hiddenByChecked).to.equal(0);
    });

    it("steps on to the next image from an image's last finding", async () => {
      const el = await mount();
      await open(el, predictionsFile());
      await stepOn(el);

      await press(el, 'c');

      expect(checked(el, 'b.jpg')).to.deep.equal([{ x: 1150, y: 500 }]);
      expect(el.session!.image?.filename).to.equal('a.jpg');
      expect(queueOf(el)!.finding?.score).to.equal(0.6);
    });

    it('steps on to a classifier finding on the next image', async () => {
      const el = await mount();
      await open(el, predictionsFile());
      // c.jpg's stretch scores 0.8: after b.jpg's 0.9 and 0.3, before a.jpg's 0.6.
      await open(el, scoredPositionsFile(null, 0.6), 'openScoredPositions');
      await stepOn(el);
      expect(queueOf(el)!.finding?.score).to.equal(0.3);

      await press(el, 'c');

      expect(el.session!.image?.filename).to.equal('c.jpg');
      expect(queueOf(el)!.finding?.kind).to.equal('false-occupied');
    });

    it('adds nothing with a modifier held', async () => {
      const el = await mount();
      await open(el, predictionsFile());

      window.dispatchEvent(new KeyboardEvent('keydown', { key: 'c', metaKey: true }));
      await flush();

      expect(checked(el, 'b.jpg')).to.equal(undefined);
    });

    it('draws the checked points while a findings file is open, and not otherwise', async () => {
      const el = await mount();
      el.session!.selectImage('b.jpg');
      await el.session!.addCheckedPoint({ x: 2000, y: 100 });
      await el.updateComplete;
      const viewer = () => el.shadowRoot!.querySelector('rr-viewer')!;
      expect(viewer().checkedPoints).to.deep.equal([]);

      await open(el, predictionsFile());

      expect(el.session!.image?.filename).to.equal('b.jpg');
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

      expect(checked(el, 'b.jpg')).to.equal(undefined);
      expect(queueOf(el)!.total).to.equal(3);
      expect(queueOf(el)!.hiddenByChecked).to.equal(0);
    });
  });

  /** A press and a release at one pixel, shaped the way `rr-viewer` emits them. */
  async function clickAt(el: RREditorView, point: Point) {
    for (const name of ['rr-pointer-down', 'rr-pointer-up']) {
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
    await flush();
    await el.updateComplete;
  }
});

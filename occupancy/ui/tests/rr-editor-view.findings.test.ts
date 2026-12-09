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
  async function open(el: RREditorView, text: string) {
    const inputs: HTMLInputElement[] = [];
    const click = vi
      .spyOn(HTMLInputElement.prototype, 'click')
      .mockImplementation(function (this: HTMLInputElement) {
        inputs.push(this);
      });
    el.openPredictions();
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
    expect(queue.r49Commit).to.equal(COMMIT);
    expect(queue.elsewhere).to.equal(2);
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

    expect(queueOf(el)!.r49Commit).to.equal(null);
    expect(el.shadowRoot!.querySelector('.findings-refusal')).to.equal(null);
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

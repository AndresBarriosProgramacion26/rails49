import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { fixture, fixtureCleanup, html } from '@open-wc/testing';
import { MANIFEST_VERSION, R49Archive } from '@rails49/r49';
import { archiveOf } from './archiveFixture.js';
import type { LookCommand, LookView } from '@rails49/look';
import { press } from '@rails49/look/testing';
import '../src/rr-app.js';
import { RRApp, type ViewMode } from '../src/rr-app.js';
import type { EditHistory } from '../src/history.js';
import type { EditSession } from '../src/editSession.js';
import { GATE_REASON } from '../src/tools.js';
import { LIVE_BASE } from '../src/liveContract.js';
import { ServiceFiles } from '../src/serviceArchive.js';

/**
 * The rail, as `rr-app` declares it on look's elements: the views, then
 * History and Tools while the editor is shown. How the rail draws is look's;
 * these assert what this app puts on it and what a press does.
 */

let archive: R49Archive;

beforeEach(async () => {
  // The service check at page start never answers, so the archive each test
  // opens is the page's.
  vi.stubGlobal('fetch', vi.fn(() => new Promise<Response>(() => {})));
  archive = await archiveOf({
    manifest: {
      version: MANIFEST_VERSION,
      id: 'archive',
      layout: { name: 'Test', scale: 'N', calibration: { points: [] } },
      camera: { resolution: { width: 1920, height: 1080 } },
      reference: 'frame1.jpg',
    },
    images: ['frame1.jpg', 'images/img2.jpg'],
  });
  vi.spyOn(archive, 'getImage').mockResolvedValue(new Uint8Array());
});

// `rr-app` listens on `window`, so a mounted-and-forgotten app would answer a
// later test's keystrokes.
afterEach(() => {
  fixtureCleanup();
  vi.unstubAllGlobals();
});

/** Lets the editor report its state and the app draw the rail from it. */
async function settle(el: RRApp) {
  for (let i = 0; i < 5; i++) {
    await el.updateComplete;
    await el.renderRoot.querySelector('rr-editor-view')?.updateComplete;
    await new Promise(resolve => setTimeout(resolve, 0));
  }
}

/**
 * Findings files served, so the rail has Review (#463). What they hold is
 * `rr-app.test.ts`'s.
 */
const SERVED = {
  served: true,
  files: { predictions: null, scoredPositions: null },
  modelTags: { predictions: null, scoredPositions: null },
  refusal: null,
};

async function mount(open: R49Archive | null = archive, view: ViewMode = 'setup', findings = true) {
  const el = await fixture<RRApp>(html`<rr-app></rr-app>`);
  if (findings) (el as any)._findings = SERVED;
  await el.updateComplete;
  if (view !== 'setup') await switchTo(el, view);
  if (open) (el as any)._open(open);
  await settle(el);
  return el;
}

/** Presses the view named `view` on the rail. */
async function switchTo(el: RRApp, view: ViewMode) {
  press(el.renderRoot.querySelector<LookView>(`look-view[name="${view}"]`)!);
  await settle(el);
}

/** The box's own archive open on the service, so the rail offers Live (#1903). */
async function onBox(el: RRApp) {
  (el as any)._files = new ServiceFiles(LIVE_BASE, '"v1"');
  await settle(el);
}

const command = (el: RRApp, id: string) => el.renderRoot.querySelector<LookCommand>(`#${id}`)!;

const groups = (el: RRApp) =>
  [...el.renderRoot.querySelectorAll('look-rail look-group')].map(g => g.getAttribute('label'));

/** Two calibration points at a nonzero separation: exactly "DPT resolves". */
function calibrate() {
  archive.getManifest().layout.calibration.points = [
    { px: { x: 0, y: 0 }, world: { x: 0, y: 0, z: 0 } },
    { px: { x: 100, y: 0 }, world: { x: 10, y: 0, z: 0 } },
  ];
}

describe('the views', () => {
  it('offers four views, Live, Setup, Label and Review, so none is two clicks away (#87, #458, #1873)', async () => {
    const el = await mount(null);
    await onBox(el);
    const labels = [...el.renderRoot.querySelectorAll<LookView>('look-view')].map(v => v.label);
    expect(labels).toEqual(['Live', 'Setup', 'Label', 'Review']);
  });

  it('offers no Review with no findings file served (#463)', async () => {
    const el = await mount(null, 'setup', false);
    await onBox(el);
    const labels = [...el.renderRoot.querySelectorAll<LookView>('look-view')].map(v => v.label);
    expect(labels).toEqual(['Live', 'Setup', 'Label']);
  });

  it('marks the current view, on exactly one, and is on Setup until a service answers (#1873)', async () => {
    const el = await mount(null);
    const current = el.renderRoot.querySelectorAll<LookView>('look-view[current]');
    expect(current).toHaveLength(1);
    expect(current[0].label).toBe('Setup');
  });

  it("makes the view chosen the session's, in each view that shows the editor", async () => {
    const el = await mount();
    for (const view of ['label', 'review', 'setup'] as const) {
      await switchTo(el, view);
      expect(el.renderRoot.querySelector('rr-editor-view')!.session!.view, view).toBe(view);
    }
  });

  it('opens an archive in the view on screen', async () => {
    const el = await mount(archive, 'label');
    expect(el.renderRoot.querySelector('rr-editor-view')!.session!.view).toBe('label');
  });

  it('switches to the view chosen', async () => {
    const el = await mount(null);
    await onBox(el);
    const live = el.renderRoot.querySelector<LookView>('look-view[name="live"]')!;

    press(live);
    await settle(el);

    expect(el.renderRoot.querySelector('rr-live-view')).not.toBeNull();
    expect(el.renderRoot.querySelector<LookView>('look-view[current]')!.label).toBe('Live');
  });

  it('shows History and Tools in the views that show the editor, and only the views outside it', async () => {
    const el = await mount();
    expect(groups(el)).toEqual(['History', 'Tools']);

    await switchTo(el, 'label');
    expect(groups(el)).toEqual(['History', 'Tools']);

    // No group opens a findings file (#463). Corpus brings the copy to main.
    await switchTo(el, 'review');
    expect(groups(el)).toEqual(['History', 'Tools', 'Corpus']);

    await onBox(el);
    await switchTo(el, 'live');
    expect(groups(el)).toEqual([]);
  });
});

describe('History', () => {
  /** An app on the first image, with one car placed on the second. */
  async function mountWithEdit() {
    const el = await mount(archive, 'label');
    const history = (el as any)._session.history as EditHistory;
    await history.record('place car', { kind: 'image', filename: 'images/img2.jpg' }, () => {
      archive.getImages()[1].labels = [
        { id: 'car-a', class: 'stock', provenance: 'human', p0: { x: 10, y: 10 }, p1: { x: 200, y: 10 } },
      ];
    });
    el.requestUpdate();
    await settle(el);
    return { el, history };
  }

  // The disabled state is the point of having buttons at all: it is the only
  // signal that distinguishes "the stack is empty" from "the undo landed on an
  // image you are not looking at". Keys alone cannot say that.
  it('disables Undo and Redo when there is no history', async () => {
    const el = await mount();
    expect(command(el, 'edit-undo').disabled).toBe(true);
    expect(command(el, 'edit-redo').disabled).toBe(true);
  });

  it('names the keys', async () => {
    const el = await mount();
    expect(command(el, 'edit-undo').key).toBe('Mod+Z');
    expect(command(el, 'edit-redo').key).toBe('Shift+Mod+Z');
  });

  it('names the image when the undo would land on another one', async () => {
    const { el } = await mountWithEdit();
    expect(command(el, 'edit-undo').disabled).toBe(false);
    expect(command(el, 'edit-undo').label).toBe('Undo place car — images/img2.jpg');
  });

  it('says only the edit when it lands on the image on screen', async () => {
    const { el } = await mountWithEdit();
    (el as any)._session.selectImage('images/img2.jpg');
    await settle(el);

    expect(command(el, 'edit-undo').label).toBe('Undo place car');
  });

  it('says only the edit for a layout-scoped entry, which has no image', async () => {
    const el = await mount();
    const history = (el as any)._session.history as EditHistory;
    await history.record('rename layout', { kind: 'layout' }, () => {
      archive.getManifest().layout.name = 'Renamed';
    });
    el.requestUpdate();
    await settle(el);

    expect(command(el, 'edit-undo').label).toBe('Undo rename layout');
  });

  describe('a step that lands in another view (#1905)', () => {
    const current = (el: RRApp) => el.renderRoot.querySelector<LookView>('look-view[current]')!.label;
    const tools = (el: RRApp) => [...el.renderRoot.querySelectorAll('look-command[id^="tool-"]')].map(c => c.id);
    const editor = (el: RRApp) => el.renderRoot.querySelector('rr-editor-view')!;

    /** An app in `view` whose newest step is the block c3, made in Setup as one layout entry, then `edit` in Setup. */
    async function mountWithBlock(view: ViewMode, edit: (session: EditSession) => Promise<unknown> = async () => {}) {
      const el = await mount(archive, 'setup');
      const session = (el as any)._session as EditSession;
      await session.history.record('make block', { kind: 'layout' }, () => {
        archive.setSensors(
          [
            { id: 'c3.A', x: 300, y: 200 },
            { id: 'c3.B', x: 900, y: 200 },
          ],
          [{ name: 'c3' }]
        );
      });
      await edit(session);
      await switchTo(el, view);
      return el;
    }

    const blockSteps: [string, (session: EditSession) => Promise<unknown>, string[], string[]][] = [
      ['made', async () => {}, [], ['c3']],
      ['renamed', session => session.renameBlock('c3', 'c4'), ['c3'], ['c4']],
      ['removed', session => session.removeBlock('c3'), ['c3'], []],
    ];

    it('moves to Label on the car\'s image for an undo and a redo in Setup of a car edit made in Label', async () => {
      const { el } = await mountWithEdit();
      await switchTo(el, 'setup');

      press(command(el, 'edit-undo'));
      await settle(el);

      expect(current(el)).toBe('Label');
      expect(tools(el)).toEqual(['tool-car']);
      expect(editor(el).session!.image!.filename).toBe('images/img2.jpg');
      expect(archive.getImages()[1].labels).toEqual([]);

      await switchTo(el, 'setup');
      press(command(el, 'edit-redo'));
      await settle(el);

      expect(current(el)).toBe('Label');
      expect(tools(el)).toEqual(['tool-car']);
      expect(editor(el).session!.image!.filename).toBe('images/img2.jpg');
      expect(editor(el).shadowRoot!.querySelector('rr-viewer')!.highlight!.cars).toEqual(['car-a']);
    });

    const blockNames = () => archive.getBlocks().map(block => block.name);

    for (const [step, edit, undone, done] of blockSteps) {
      for (const view of ['label', 'review'] as const) {
        it(`moves from ${view} to Setup for an undo and a redo of a block ${step} in Setup`, async () => {
          const el = await mountWithBlock(view, edit);

          press(command(el, 'edit-undo'));
          await settle(el);

          expect(current(el)).toBe('Setup');
          expect(tools(el)).toContain('tool-block');
          expect(blockNames()).toEqual(undone);

          await switchTo(el, view);
          press(command(el, 'edit-redo'));
          await settle(el);

          expect(current(el)).toBe('Setup');
          expect(blockNames()).toEqual(done);
        });
      }
    }

    describe('a step on the image list (#1948)', () => {
      const filenames = () => archive.getImages().map(image => image.filename);
      const WITH = ['frame1.jpg', 'images/img2.jpg'];
      const WITHOUT = ['frame1.jpg'];
      const ADDED = 'images/img3.jpg';

      const imageSteps: [string, (session: EditSession) => Promise<unknown>, string[], string[]][] = [
        [
          'add image',
          session => session.addImage('img3.jpg', new Uint8Array([1]), { width: 1920, height: 1080 }),
          WITH,
          [...WITH, ADDED],
        ],
        ['delete image', session => session.deleteImage('images/img2.jpg'), WITH, WITHOUT],
      ];

      for (const [step, edit, undone, done] of imageSteps) {
        for (const [from, to] of [['setup', 'Label'], ['label', 'Label'], ['review', 'Review']] as const) {
          it(`leaves the page in ${to} for an undo and a redo of ${step} from ${from}`, async () => {
            const el = await mount(archive, 'label');
            await edit((el as any)._session);
            await switchTo(el, from);
            const where = from === 'setup' ? ' — Label' : '';
            expect(command(el, 'edit-undo').label).toBe(`Undo ${step}${where}`);

            press(command(el, 'edit-undo'));
            await settle(el);

            expect(current(el)).toBe(to);
            expect(filenames()).toEqual(undone);

            await switchTo(el, from);
            expect(command(el, 'edit-redo').label).toBe(`Redo ${step}${where}`);
            press(command(el, 'edit-redo'));
            await settle(el);

            expect(current(el)).toBe(to);
            expect(filenames()).toEqual(done);
          });
        }
      }

      it('moves to Label where the step sets the resolution too', async () => {
        const el = await mount(archive, 'setup');
        const manifest = archive.getManifest();
        await ((el as any)._session.history as EditHistory).record('add image', { kind: 'images' }, async () => {
          manifest.camera.resolution = { width: 640, height: 480 };
          await archive.addImage(ADDED, new Uint8Array([1]));
        });
        el.requestUpdate();
        await settle(el);

        press(command(el, 'edit-undo'));
        await settle(el);

        expect(current(el)).toBe('Label');
        expect(archive.getManifest().camera.resolution).toEqual({ width: 1920, height: 1080 });
      });
    });

    it('changes no view for a step the view on screen draws: a sensor moved in Setup, undone in Label', async () => {
      const el = await mount(archive, 'setup');
      const history = (el as any)._session.history as EditHistory;
      await history.record('move sensor', { kind: 'layout' }, () => {
        archive.setSensors([{ id: 'S1abcdefghi', x: 300, y: 200 }]);
      });
      await switchTo(el, 'label');

      press(command(el, 'edit-undo'));
      await settle(el);

      expect(current(el)).toBe('Label');
      expect(tools(el)).toEqual(['tool-car']);
      expect(archive.getSensors()).toEqual([]);
      expect(command(el, 'edit-redo').label).toBe('Redo move sensor');
    });

    it('moves to Label on a corpus archive, which offers no Live (#463)', async () => {
      const el = await fixture<RRApp>(html`<rr-app></rr-app>`);
      (el as any)._open(archive, { corpus: 'corpus/a.r49' });
      await settle(el);
      await (el as any)._session.history.record('place car', { kind: 'image', filename: 'images/img2.jpg' }, () => {
        archive.getImages()[1].labels = [
          { id: 'car-a', class: 'stock', provenance: 'human', p0: { x: 10, y: 10 }, p1: { x: 200, y: 10 } },
        ];
      });
      el.requestUpdate();
      await settle(el);

      press(command(el, 'edit-undo'));
      await settle(el);

      expect(current(el)).toBe('Label');
      expect([...el.renderRoot.querySelectorAll<LookView>('look-view')].map(v => v.label)).toEqual(['Setup', 'Label']);
    });

    it('takes no view from a session that is no longer the open one', async () => {
      const el = await mount(archive, 'setup');
      const replaced = (el as any)._session;
      (el as any)._open(await archiveOf({ manifest: { ...archive.getManifest() }, images: ['frame1.jpg'] }));
      await settle(el);

      replaced.setView('label');
      await settle(el);

      expect(current(el)).toBe('Setup');
      expect(tools(el)).toContain('tool-block');
    });

    it('stays in Live while the session changes, since undo is off there', async () => {
      const el = await mount();
      await onBox(el);
      await switchTo(el, 'live');

      (el as any)._session.selectTool('zone');
      await settle(el);

      expect(current(el)).toBe('Live');
    });

    it('names the view, and the image when it is not the one on screen', async () => {
      const { el } = await mountWithEdit();
      await switchTo(el, 'setup');
      expect(command(el, 'edit-undo').label).toBe('Undo place car — Label, images/img2.jpg');

      const history = (el as any)._session.history as EditHistory;
      await history.record('label complete', { kind: 'image', filename: 'frame1.jpg' }, () => {
        archive.getImages()[0].labeled_complete = true;
      });
      el.requestUpdate();
      await settle(el);
      expect(command(el, 'edit-undo').label).toBe('Undo label complete — Label');
    });

    it('names Setup for a block step in Label', async () => {
      const el = await mountWithBlock('label');
      expect(command(el, 'edit-undo').label).toBe('Undo make block — Setup');
    });
  });

  it('undoes on Undo, and moves the edit to Redo', async () => {
    const { el, history } = await mountWithEdit();

    press(command(el, 'edit-undo'));
    await settle(el);

    expect(history.canUndo).toBe(false);
    expect(command(el, 'edit-redo').disabled).toBe(false);
    expect(command(el, 'edit-redo').label).toBe('Redo place car');
  });
});

describe('Tools', () => {
  it('shows only while a manifest is loaded', async () => {
    expect(groups(await mount(null))).not.toContain('Tools');
    fixtureCleanup();
    expect(groups(await mount())).toContain('Tools');
  });

  const tools = (el: RRApp) => [...el.renderRoot.querySelectorAll('look-command[id^="tool-"]')].map(c => c.id);

  it('offers calibration point, track, sensor, block, ruler and zone in Setup, in the order they are used, and no car', async () => {
    const el = await mount();
    expect(tools(el)).toEqual(['tool-calibration', 'tool-track', 'tool-sensor', 'tool-block', 'tool-ruler', 'tool-zone']);
  });

  it('offers the car tool alone in Label and in Review (#458)', async () => {
    const el = await mount(archive, 'label');
    expect(tools(el)).toEqual(['tool-car']);
    await switchTo(el, 'review');
    expect(tools(el)).toEqual(['tool-car']);
  });

  it('marks the active tool, because a click means something different per tool', async () => {
    const el = await mount();
    expect(command(el, 'tool-calibration').pressed).toBe(true);
    expect(command(el, 'tool-sensor').pressed).toBe(false);
  });

  it('hands the chosen tool to the session, and marks it', async () => {
    calibrate();
    const el = await mount();

    press(command(el, 'tool-sensor'));
    await settle(el);

    expect(el.renderRoot.querySelector('rr-editor-view')!.session!.tool).toBe('sensor');
    expect(command(el, 'tool-sensor').pressed).toBe(true);
    expect(command(el, 'tool-calibration').pressed).toBe(false);
  });

  describe('the calibration gate', () => {
    it('disables the labeling tools while DPT is unresolved, and says why', async () => {
      const el = await mount();

      for (const tool of ['track', 'sensor', 'ruler']) {
        expect(command(el, `tool-${tool}`).disabled, tool).toBe(true);
        expect(command(el, `tool-${tool}`).reason, tool).toBe(GATE_REASON);
      }
      await switchTo(el, 'label');
      expect(command(el, 'tool-car').disabled).toBe(true);
      expect(command(el, 'tool-car').reason).toBe(GATE_REASON);
      await switchTo(el, 'setup');
      // Calibration is the tool that *produces* the DPT: gating it deadlocks.
      expect(command(el, 'tool-calibration').disabled).toBe(false);
      expect(command(el, 'tool-calibration').reason).toBe('');
    });

    it('names calibration and DPT in the reason', () => {
      expect(GATE_REASON.toLowerCase()).toContain('calibrate');
      expect(GATE_REASON).toContain('DPT');
    });

    it('opens them the moment calibration resolves', async () => {
      // Gated on existence, never on completion.
      calibrate();
      const el = await mount();

      for (const tool of ['track', 'sensor', 'ruler']) {
        expect(command(el, `tool-${tool}`).disabled, tool).toBe(false);
        expect(command(el, `tool-${tool}`).reason, tool).toBe('');
      }
      await switchTo(el, 'label');
      expect(command(el, 'tool-car').disabled).toBe(false);
    });
  });
});

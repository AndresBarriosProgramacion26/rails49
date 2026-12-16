import { describe, it, expect, vi } from 'vitest';
import { R49Archive, MANIFEST_VERSION, getDPT, memoryFiles } from '@rails49/r49';
import type { ReferencePoint, CarLabel, Click, Image, Track, ManifestData, Point, Sensor } from '@rails49/r49';
import { archiveOf, reopen, savedJson } from './archiveFixture.js';
import { EditSession, REFERENCE_DELETE_MESSAGE } from '../src/editSession.js';
import { ALREADY_LABELED } from '../src/carChain.js';
import { NO_TRACK } from '../src/chain.js';
import { BLOCK_REFUSALS } from '../src/block.js';
import { MIDDLE_CLICK, NO_CLICKS } from '../src/trackChain.js';
import { refusalText } from '../src/trackHint.js';
import { buildLine, fitNodes, fitOptions } from '../src/trackFit.js';
import type { Refusal } from '../src/trackFit.js';
import { G, along, laidAlong, offLine, positionsAlong, tightClicks, tooTight, type Piece } from './trackClicks.js';
import type { ClickResult, MenuSubject, Reveal } from '../src/editSession.js';
import { TOOLS, toolsFor } from '../src/tools.js';
import type { EditorTool, EditView } from '../src/tools.js';
import { classChoices, rootClass } from '../src/vocabulary.js';

// No DOM: the session is a plain module, driven here the way the editor drives
// it, with image-pixel points and the screen scale of the pointer event.

/** Image pixels per screen pixel: the unzoomed scale, unless a test says otherwise. */
const SCALE = 1;

/** Two reference points at a nonzero separation: DPT 89.7, so the gate is open. */
const CALIBRATION: readonly ReferencePoint[] = [
  { px: { x: 0, y: 0 }, world: { x: 0, y: 0, z: 0 } },
  { px: { x: 100, y: 0 }, world: { x: 10, y: 0, z: 0 } },
];

type HumanCar = Extract<CarLabel, { provenance: 'human' }>;

/**
 * Straight track along y = 100, 200, … 800, from x = -1000 to 3000, so cars
 * and sensors placed on those rows land where they are clicked. DPT 89.7 puts
 * the snap reach at 134 px, so every row between is near one of them.
 */
const ROWS: readonly Track[] = Array.from({ length: 8 }, (_, i) => ({
  nodes: [
    { x: -1000, y: 100 * (i + 1), heading: 0 },
    { x: 3000, y: 100 * (i + 1), heading: 0 },
  ],
}));

/** A manifest whose reference image is `reference`. */
function manifest(reference: string, calibrated: boolean, rows = true): ManifestData {
  return {
    version: MANIFEST_VERSION,
    id: 'archive',
    layout: {
      name: 'Test Layout',
      scale: 'N',
      calibration: { points: calibrated ? structuredClone([...CALIBRATION]) : [] },
      ...(rows ? { tracks: structuredClone([...ROWS]) } : {}),
    },
    camera: { resolution: { width: 2000, height: 2000 } },
    reference,
  };
}

/**
 * A session on an archive of `images`, each a path as stored: the first is the
 * reference image, at the root, and the rest are under `images/`. With no
 * images, the manifest names `ref.jpg` and the archive holds no file of it.
 */
async function session({
  images = ['frame1.jpg'],
  calibrated = true,
  tool,
  rows = true,
  view = viewOf(tool),
  corpus = false,
}: {
  images?: readonly string[];
  calibrated?: boolean;
  tool?: EditorTool;
  /** Whether the layout has the {@link ROWS} of track. */
  rows?: boolean;
  /** The view the session edits in: by default the one that offers `tool`, and Setup with no tool. */
  view?: EditView;
  /** Whether the session is on a corpus archive (#463). */
  corpus?: boolean;
} = {}): Promise<EditSession> {
  const archive = await archiveOf({ manifest: manifest(images[0] ?? 'ref.jpg', calibrated, rows), images });
  const s = new EditSession(archive, { corpus });
  s.setView(view);
  if (tool) s.selectTool(tool);
  return s;
}

/** The view that offers `tool`, and Setup with none. */
function viewOf(tool: EditorTool | undefined): EditView {
  return tool && !toolsFor('setup').some(spec => spec.tool === tool) ? 'label' : 'setup';
}

/** A calibrated session in Label on an archive of `filenames`, as {@link session} takes them. */
async function withBytes(filenames: readonly string[]): Promise<EditSession> {
  return await session({ images: filenames, view: 'label' });
}

/** Where the next car of a live car chain starts, or null when none is live. */
function anchor(s: EditSession): Point | null {
  const chain = s.chain;
  return chain?.tool === 'car' ? chain.end : null;
}

/** A live track chain's clicks and the line it writes, or null when none is live. */
function trackChain(s: EditSession) {
  const chain = s.chain;
  return chain?.tool === 'track' ? { line: chain.line, clicks: chain.trace.clicks } : null;
}

/** What the editor draws of a live track chain, as `rr-editor-view` reads it, or null when none is live. */
function pendingTrack(s: EditSession): Track | null {
  const chain = s.chain;
  return chain?.tool === 'track' ? chain.trace : null;
}

/** The session's DPT, a gauge in image pixels; the track tests run with the gate open. */
function dptOf(s: EditSession): number {
  return getDPT(s.archive.getManifest())!;
}

/** The nodes of the line of `at` (`buildLine`), at this session's DPT. */
function nodesOf(s: EditSession, at: readonly Click[]): Track['nodes'] {
  const built = buildLine(at, fitOptions(dptOf(s)));
  if (built.kind !== 'line') throw new Error(`refused: ${built.reason}`);
  return fitNodes(built.fit);
}

function points(s: EditSession): ReferencePoint[] {
  return s.archive.getManifest().layout.calibration.points;
}

function sensors(s: EditSession): Sensor[] {
  return s.archive.getSensors();
}

/** The cars on an image, by filename; the first given to {@link session} by default. */
function cars(s: EditSession, filename?: string): CarLabel[] {
  return imageOf(s, filename).labels;
}

/** An image of the archive, by filename; the first given to {@link session} by default. */
function imageOf(s: EditSession, filename = s.archive.getManifest().reference): Image {
  return s.archive.getImages().find(image => image.filename === filename)!;
}

function seedPoints(s: EditSession, ...pixels: readonly Point[]) {
  s.archive.getManifest().layout.calibration.points = pixels.map((px, i) => ({
    px,
    world: { x: i * 10, y: 0, z: 0 },
  }));
}

function seedCar(s: EditSession, over: Partial<HumanCar> = {}): HumanCar {
  const car: HumanCar = {
    id: 'C1abcdefghi',
    class: 'stock',
    provenance: 'human',
    p0: { x: 100, y: 100 },
    p1: { x: 400, y: 100 },
    ...over,
  };
  imageOf(s).labels.push(car);
  return car;
}

async function clicks(s: EditSession, ...at: Point[]) {
  for (const point of at) await s.click(point, SCALE);
}

/** A drag along `path`, ended. Returns whether anything was grabbed. */
async function drag(s: EditSession, path: readonly Point[], scale = SCALE): Promise<boolean> {
  const d = s.beginDrag(path[0], scale);
  if (!d) return false;
  for (const point of path.slice(1)) d.move(point);
  await d.end();
  return true;
}

/** Cars chained end to end along y, one per pair of neighbouring xs, then the chain ended. */
async function train(s: EditSession, xs: readonly number[], y = 100) {
  await clicks(s, ...xs.map(x => ({ x, y })));
  s.endChain();
}

describe('EditSession', () => {
  describe('the views (#458)', () => {
    const offered = (s: EditSession) => s.tools.map(spec => spec.tool);

    it('opens in Setup', async () => {
      const archive = await archiveOf({ manifest: manifest('frame1.jpg', true), images: ['frame1.jpg'] });
      expect(new EditSession(archive).view).toBe('setup');
    });

    it('offers the calibration point, track, sensor, block, ruler and zone tools in Setup, and no car tool', async () => {
      const s = await session({ view: 'setup' });
      expect(offered(s)).toEqual(['calibration', 'track', 'sensor', 'block', 'ruler', 'zone']);

      s.selectTool('car');
      expect(s.tool).toBe('calibration');
    });

    it('offers no sensor tool and no block tool in Setup on a corpus archive (#463, #1897)', async () => {
      const s = await session({ view: 'setup', corpus: true });
      expect(offered(s)).toEqual(['calibration', 'track', 'ruler', 'zone']);

      s.selectTool('sensor');
      expect(s.tool).toBe('calibration');
      s.selectTool('block');
      expect(s.tool).toBe('calibration');
    });

    it('offers the car tool alone in Label and in Review', async () => {
      for (const view of ['label', 'review'] as const) {
        const s = await session({ view });
        expect(offered(s), view).toEqual(['car']);
        expect(s.tool, view).toBe('car');

        for (const tool of ['calibration', 'track', 'sensor', 'block', 'ruler'] as const) {
          s.selectTool(tool);
          expect(s.tool, `${view} ${tool}`).toBe('car');
        }
      }
    });

    it("starts each view on its first tool, and ends a chain on a view change", async () => {
      const s = await session({ tool: 'car' });
      await clicks(s, { x: 100, y: 100 });

      s.setView('setup');
      expect(s.tool).toBe('calibration');
      expect(s.chain).toBeNull();
      s.setView('label');
      expect(s.tool).toBe('car');
    });

    it('shows the reference image in Setup, the one the manifest names, and no other', async () => {
      const s = await session({ images: ['ref.jpg', 'images/b.jpg', 'images/c.jpg'], view: 'label' });
      s.selectImage('images/c.jpg');

      s.setView('setup');
      expect(s.image!.filename).toBe('ref.jpg');
      s.selectImage('images/b.jpg');
      expect(s.image!.filename).toBe('ref.jpg');

      s.setView('label');
      expect(s.image!.filename).toBe('images/c.jpg');
    });

    it('edits no sensor or reference point in Label', async () => {
      const s = await session({ tool: 'car' });
      sensors(s).push({ id: 'S1abcdefghi', x: 500, y: 300 });

      expect(s.rightClick({ x: 500, y: 300 }, SCALE)).toBeNull();
      expect(s.rightClick({ x: 100, y: 0 }, SCALE)).toBeNull();
      expect(s.beginDrag({ x: 100, y: 0 }, SCALE)).toBeNull();
    });

    it('edits no car in Setup', async () => {
      const s = await session({ tool: 'car' });
      await train(s, [100, 400], 500);

      s.setView('setup');
      expect(s.rightClick({ x: 250, y: 500 }, SCALE)).toBeNull();
      expect(s.beginDrag({ x: 400, y: 500 }, SCALE)).toBeNull();
    });
  });

  describe('the tool and the calibration gate', () => {
    it('opens on calibration, with an uncalibrated archive gated', async () => {
      const s = await session({ calibrated: false });
      expect(s.tool).toBe('calibration');
      expect(s.calibrated).toBe(false);
    });

    it('opens on calibration for a calibrated archive too', async () => {
      expect((await session()).tool).toBe('calibration');
    });

    it('opens the gate the moment a second point resolves DPT', async () => {
      const s = await session({ calibrated: false });

      await s.placeReferencePoint({ x: 0, y: 0 }, { x: 0, y: 0, z: 0 });
      expect(s.calibrated).toBe(false);

      await s.placeReferencePoint({ x: 100, y: 0 }, { x: 10, y: 0, z: 0 });
      expect(s.calibrated).toBe(true);
    });

    it('stays gated for two points at the same position', async () => {
      const s = await session({ calibrated: false });
      const point = { px: { x: 50, y: 50 }, world: { x: 0, y: 0, z: 0 } };
      s.archive.getManifest().layout.calibration.points = [point, structuredClone(point)];
      expect(s.calibrated).toBe(false);
    });

    it('drops a gated tool back to calibration when DPT stops resolving', async () => {
      const s = await session({ tool: 'sensor' });

      const subject = s.rightClick({ x: 100, y: 0 }, SCALE)!;
      await s.delete(subject);

      expect(s.calibrated).toBe(false);
      expect(s.tool).toBe('calibration');
      // A click now asks for a reference point rather than placing nothing.
      expect(await s.click({ x: 400, y: 400 }, SCALE)).toEqual({
        kind: 'place-reference-point',
        px: { x: 400, y: 400 },
      });
      expect(sensors(s)).toHaveLength(0);
    });

    it('keeps calibration when a gated tool is chosen without DPT', async () => {
      const s = await session({ calibrated: false, tool: 'sensor' });

      expect(s.tool).toBe('calibration');
      expect(await s.click({ x: 100, y: 100 }, SCALE)).toMatchObject({
        kind: 'place-reference-point',
      });
      expect(sensors(s)).toHaveLength(0);
    });

    it('keeps the car tool in Label without DPT, and authors no car', async () => {
      const s = await session({ calibrated: false, tool: 'car' });

      expect(s.tool).toBe('car');
      expect(await s.click({ x: 100, y: 100 }, SCALE)).toEqual({ kind: 'none' });
      expect(cars(s)).toHaveLength(0);
    });

    it('gates each tool by its needsDpt in tools.ts', async () => {
      // A tool that needs no DPT stays live on an uncalibrated archive.
      const sensor = TOOLS.find(spec => spec.tool === 'sensor') as { needsDpt: boolean };
      sensor.needsDpt = false;
      try {
        const s = await session({ calibrated: false, tool: 'sensor' });

        expect(s.tool).toBe('sensor');
        await s.click({ x: 300, y: 300 }, SCALE);
        expect(sensors(s)).toHaveLength(1);
      } finally {
        sensor.needsDpt = true;
      }
    });
  });

  describe('reference points', () => {
    it('asks for the world position of a click on empty image, writing nothing yet', async () => {
      const s = await session({ calibrated: false });

      expect(await s.click({ x: 120.4, y: 200.6 }, SCALE)).toEqual({
        kind: 'place-reference-point',
        px: { x: 120, y: 201 },
      });
      expect(points(s)).toHaveLength(0);
      expect(s.history.size).toBe(0);
    });

    it('writes a point as one layout entry, and undo reverses it', async () => {
      const s = await session({ calibrated: false });

      await s.placeReferencePoint({ x: 10, y: 10 }, { x: 0, y: 0, z: 0 });
      await s.placeReferencePoint({ x: 110, y: 10 }, { x: 10, y: 0, z: 0 });

      expect(points(s)).toEqual([
        { px: { x: 10, y: 10 }, world: { x: 0, y: 0, z: 0 } },
        { px: { x: 110, y: 10 }, world: { x: 10, y: 0, z: 0 } },
      ]);
      expect(s.history.size).toBe(2);
      expect(s.history.undoEntry!.target).toEqual({ kind: 'layout' });
      expect(s.history.undoLabel).toContain('calibration');

      await s.undo();
      expect(points(s)).toHaveLength(1);
      await s.redo();
      expect(points(s)).toHaveLength(2);
    });

    it('asks to edit the point under a click rather than stacking another on it', async () => {
      const s = await session({ calibrated: false });
      seedPoints(s, { x: 100, y: 100 });

      // Inside the grab radius.
      expect(await s.click({ x: 105, y: 103 }, SCALE)).toEqual({
        kind: 'edit-reference-point',
        index: 0,
        px: { x: 100, y: 100 },
        world: { x: 0, y: 0, z: 0 },
      });

      await s.editReferencePoint(0, { x: 100, y: 100 }, { x: 0, y: 250, z: 0 });
      expect(points(s)).toEqual([{ px: { x: 100, y: 100 }, world: { x: 0, y: 250, z: 0 } }]);
      expect(s.history.size).toBe(1);

      await s.undo();
      expect(points(s)[0].world).toEqual({ x: 0, y: 0, z: 0 });
    });

    it('asks to place a new point for a click beyond the grab radius', async () => {
      const s = await session({ calibrated: false });
      seedPoints(s, { x: 100, y: 100 });

      expect(await s.click({ x: 300, y: 300 }, SCALE)).toMatchObject({
        kind: 'place-reference-point',
      });
    });

    it('scales the grab radius with the screen scale', async () => {
      const s = await session({ calibrated: false });
      seedPoints(s, { x: 100, y: 100 });

      // 40 image px away: outside the radius at 1:1, inside it at four image px per screen px.
      expect((await s.click({ x: 140, y: 100 }, 1)).kind).toBe('place-reference-point');
      expect((await s.click({ x: 140, y: 100 }, 4)).kind).toBe('edit-reference-point');
    });

    it('drops an edit whose point moved after the dialog opened', async () => {
      const s = await session({ calibrated: false });
      seedPoints(s, { x: 100, y: 100 }, { x: 400, y: 100 });
      const layout = s.archive.getManifest().layout;

      // An undo removes the first point while the dialog is open on the second.
      layout.calibration = { points: [layout.calibration.points[1]] };
      await s.editReferencePoint(1, { x: 400, y: 100 }, { x: 999, y: 999, z: 999 });

      expect(points(s)).toEqual([{ px: { x: 400, y: 100 }, world: { x: 10, y: 0, z: 0 } }]);
    });

    it('round-trips through a save and reopen', async () => {
      const s = await session({ calibrated: false });
      await s.placeReferencePoint({ x: 0, y: 0 }, { x: 0, y: 0, z: 0 });
      await s.placeReferencePoint({ x: 100, y: 0 }, { x: 10, y: 0, z: 0 });

      const reopened = await reopen(s.archive);

      expect(reopened.getManifest().layout.calibration.points).toEqual(points(s));
      expect(getDPT(reopened.getManifest())).toBe(getDPT(s.archive.getManifest()));
    });

    describe('dragging', () => {
      it('moves the point that was grabbed, keeping the grab offset', async () => {
        const s = await session({ calibrated: false });
        seedPoints(s, { x: 100, y: 100 });

        await drag(s, [
          { x: 103, y: 102 },
          { x: 150, y: 150 },
          { x: 203, y: 202 },
        ]);

        expect(points(s)[0].px).toEqual({ x: 200, y: 200 });
      });

      it('writes one entry however many moves there were', async () => {
        const s = await session({ calibrated: false });
        seedPoints(s, { x: 100, y: 100 });

        const path: Point[] = [{ x: 100, y: 100 }];
        for (let i = 1; i <= 200; i++) path.push({ x: 100 + i, y: 100 });
        await drag(s, path);

        expect(points(s)[0].px).toEqual({ x: 300, y: 100 });
        expect(s.history.size).toBe(1);
        expect(s.history.undoLabel).toContain('calibration');
        expect(s.history.undoEntry!.target).toEqual({ kind: 'layout' });

        await s.undo();
        expect(points(s)[0].px).toEqual({ x: 100, y: 100 });
        await s.redo();
        expect(points(s)[0].px).toEqual({ x: 300, y: 100 });
      });

      it('writes the manifest on every move, before the drag ends', async () => {
        const s = await session();
        const d = s.beginDrag({ x: 100, y: 0 }, SCALE)!;

        d.move({ x: 200, y: 0 });

        expect(points(s)[1].px).toEqual({ x: 200, y: 0 });
        expect(getDPT(s.archive.getManifest())).toBeCloseTo(179.4, 1);
        expect(s.history.size).toBe(0);
      });

      it('writes nothing for a drag returned to its origin', async () => {
        const s = await session({ calibrated: false });
        seedPoints(s, { x: 100, y: 100 });

        await drag(s, [
          { x: 100, y: 100 },
          { x: 400, y: 250 },
          { x: 100, y: 100 },
        ]);

        expect(points(s)[0].px).toEqual({ x: 100, y: 100 });
        expect(s.history.size).toBe(0);
        expect(s.history.isDirty).toBe(false);
      });

      it('writes a drag that ends outside the image', async () => {
        const s = await session({ calibrated: false });
        seedPoints(s, { x: 100, y: 100 });

        await drag(s, [
          { x: 100, y: 100 },
          { x: -400, y: -300 },
        ]);

        expect(points(s)[0].px).toEqual({ x: -400, y: -300 });
        expect(s.history.size).toBe(1);
      });

      it('says a drag is in progress from its start to its end or cancel', async () => {
        const s = await session({ calibrated: false });
        seedPoints(s, { x: 100, y: 100 }, { x: 300, y: 100 });
        expect(s.dragging).toBe(false);

        const ended = s.beginDrag({ x: 100, y: 100 }, SCALE)!;
        expect(s.dragging).toBe(true);
        const end = ended.end();
        expect(s.dragging).toBe(false);
        await end;

        const cancelled = s.beginDrag({ x: 300, y: 100 }, SCALE)!;
        expect(s.dragging).toBe(true);
        await cancelled.cancel();
        expect(s.dragging).toBe(false);
      });

      it('puts the point back and writes nothing when cancelled', async () => {
        const s = await session({ calibrated: false });
        seedPoints(s, { x: 100, y: 100 });

        const d = s.beginDrag({ x: 100, y: 100 }, SCALE)!;
        d.move({ x: 400, y: 250 });
        await d.cancel();

        expect(points(s)[0].px).toEqual({ x: 100, y: 100 });
        expect(s.history.size).toBe(0);
        expect(s.history.canUndo).toBe(false);
      });

      it('grabs nothing on empty image', async () => {
        const s = await session({ calibrated: false });
        seedPoints(s, { x: 100, y: 100 });

        expect(s.beginDrag({ x: 600, y: 600 }, SCALE)).toBeNull();
        expect(points(s)[0].px).toEqual({ x: 100, y: 100 });
      });

      it('starts no second drag while one is open', async () => {
        const s = await session({ calibrated: false });
        seedPoints(s, { x: 100, y: 100 }, { x: 500, y: 500 });

        expect(s.beginDrag({ x: 100, y: 100 }, SCALE)).not.toBeNull();
        expect(s.beginDrag({ x: 500, y: 500 }, SCALE)).toBeNull();
      });

      it('grabs at the same screen distance at every scale', async () => {
        const s = await session({ calibrated: false });
        seedPoints(s, { x: 100, y: 100 });
        const path = [
          { x: 120, y: 100 },
          { x: 220, y: 100 },
        ];

        // 20 image px is 40 screen px at 0.5, outside the radius, and 10 at 2, inside it.
        expect(await drag(s, path, 0.5)).toBe(false);
        expect(await drag(s, path, 2)).toBe(true);
        expect(points(s)[0].px).toEqual({ x: 200, y: 100 });
        expect(s.history.size).toBe(1);
      });
    });

    describe('the menu', () => {
      it('acts on the point under a right-click', async () => {
        const s = await session({ calibrated: false });
        seedPoints(s, { x: 100, y: 100 });

        expect(s.rightClick({ x: 103, y: 101 }, SCALE)).toEqual({
          kind: 'calibration',
          index: 0,
          px: { x: 100, y: 100 },
        });
        expect(s.rightClick({ x: 500, y: 500 }, SCALE)).toBeNull();
      });

      it('deletes the point as one layout entry, and undo restores it', async () => {
        const s = await session({ calibrated: false });
        seedPoints(s, { x: 100, y: 100 }, { x: 400, y: 100 });
        const before = structuredClone(points(s));

        await s.delete(s.rightClick({ x: 400, y: 100 }, SCALE)!);

        expect(points(s)).toEqual([before[0]]);
        expect(s.history.undoLabel).toContain('calibration');
        expect(s.history.undoEntry!.target).toEqual({ kind: 'layout' });

        await s.undo();
        expect(points(s)).toEqual(before);
        await s.redo();
        expect(points(s)).toEqual([before[0]]);
      });

      it('drops a delete whose point moved after the menu opened', async () => {
        const s = await session({ calibrated: false });
        seedPoints(s, { x: 100, y: 100 }, { x: 400, y: 100 });
        const layout = s.archive.getManifest().layout;

        const subject = s.rightClick({ x: 400, y: 100 }, SCALE)!;
        layout.calibration = { points: [layout.calibration.points[1]] };
        await s.delete(subject);

        expect(points(s)).toEqual([{ px: { x: 400, y: 100 }, world: { x: 10, y: 0, z: 0 } }]);
      });
    });
  });

  describe('sensors', () => {
    it('places an unnamed sensor on the nearest track, with a snowflake id', async () => {
      const s = await session({ tool: 'sensor' });

      // A sensor needs nothing from the editor.
      expect(await s.click({ x: 320.4, y: 240.6 }, SCALE)).toEqual({ kind: 'none' });

      expect(sensors(s)).toHaveLength(1);
      const [sensor] = sensors(s);
      expect(sensor).toMatchObject({ x: 320, y: 200 });
      expect(sensor.name).toBeUndefined();
      expect(sensor.id).toHaveLength(11);
    });

    it('gives every sensor its own id', async () => {
      const s = await session({ tool: 'sensor' });
      await clicks(s, { x: 100, y: 400 }, { x: 200, y: 400 }, { x: 300, y: 400 });
      expect(new Set(sensors(s).map(sensor => sensor.id)).size).toBe(3);
    });

    it('writes one layout entry per sensor, and undo reverses it', async () => {
      const s = await session({ tool: 'sensor' });
      await clicks(s, { x: 320, y: 240 });

      expect(s.history.size).toBe(1);
      expect(s.history.undoLabel).toContain('sensor');
      expect(s.history.undoEntry!.target).toEqual({ kind: 'layout' });

      await s.undo();
      expect(sensors(s)).toHaveLength(0);
      await s.redo();
      expect(sensors(s)).toHaveLength(1);
    });

    it('asks for the fields of a sensor under a click, whatever the tool', async () => {
      const s = await session({ tool: 'sensor' });
      await clicks(s, { x: 320, y: 240 });
      s.selectTool('calibration');

      expect(await s.click({ x: 322, y: 241 }, SCALE)).toEqual({
        kind: 'edit-sensor',
        id: sensors(s)[0].id,
        name: null,
      });
      expect(points(s)).toHaveLength(2);
    });

    it('grabs a sensor anywhere on the symbol it is drawn as', async () => {
      // At DPT 89.7 the symbol is about 90 image px across, wider than the grab radius.
      const s = await session({ tool: 'sensor' });
      await clicks(s, { x: 600, y: 400 });

      expect((await s.click({ x: 640, y: 400 }, SCALE)).kind).toBe('edit-sensor');
      expect(sensors(s)).toHaveLength(1);
    });

    it('writes both fields as one layout entry, and undo and redo restore both', async () => {
      const s = await session({ tool: 'sensor' });
      await clicks(s, { x: 320, y: 240 });
      const { id } = sensors(s)[0];
      const size = s.history.size;

      await s.editSensor(id, { id: 'c3.a', name: 'Yard throat' });
      expect(sensors(s)[0]).toEqual({ id: 'c3.a', x: 320, y: 200, name: 'Yard throat' });
      expect(s.history.size).toBe(size + 1);
      expect(s.history.undoLabel).toContain('sensor');
      expect(s.history.undoEntry!.target).toEqual({ kind: 'layout' });

      await s.undo();
      expect(sensors(s)[0]).toEqual({ id, x: 320, y: 200 });

      await s.redo();
      expect(sensors(s)[0]).toEqual({ id: 'c3.a', x: 320, y: 200, name: 'Yard throat' });
    });

    it('trims the id it writes', async () => {
      const s = await session({ tool: 'sensor' });
      await clicks(s, { x: 320, y: 240 });

      await s.editSensor(sensors(s)[0].id, { id: '  c3.a  ', name: null });

      expect(sensors(s)[0].id).toBe('c3.a');
    });

    it('removes the name key for a blank name', async () => {
      const s = await session({ tool: 'sensor' });
      await clicks(s, { x: 320, y: 240 });
      const { id } = sensors(s)[0];

      await s.editSensor(id, { id, name: 'Yard throat' });
      await s.editSensor(id, { id, name: null });

      expect('name' in sensors(s)[0]).toBe(false);
    });

    it('writes nothing when neither field changed', async () => {
      const s = await session({ tool: 'sensor' });
      await clicks(s, { x: 320, y: 240 });
      const { id } = sensors(s)[0];
      await s.editSensor(id, { id, name: 'Yard throat' });
      const size = s.history.size;

      await s.editSensor(id, { id, name: 'Yard throat' });

      expect(s.history.size).toBe(size);
    });

    it('writes nothing for an id the rule refuses: blank, taken or a bad character', async () => {
      // The same rule the dialog shows under its field, applied again here, so
      // it is true of the archive however the session is driven.
      const s = await session({ tool: 'sensor' });
      await clicks(s, { x: 320, y: 240 }, { x: 320, y: 440 });
      const [first, second] = sensors(s).map(sensor => sensor.id);
      await s.editSensor(second, { id: 'c3.a', name: null });
      const size = s.history.size;

      for (const id of ['', '   ', 'c3.a', 'c3/a', 'c3+a', 'c3#a']) {
        await s.editSensor(first, { id, name: 'Yard throat' });
        expect(sensors(s)[0], id).toEqual({ id: first, x: 320, y: 200 });
        expect(s.history.size, id).toBe(size);
      }
    });

    it('keeps the id a sensor already holds, so its name stays editable', async () => {
      // An archive may hold an id this rule refuses: the format allows any
      // non-empty string. Naming such a sensor must still work.
      const s = await session();
      s.archive.setSensors([{ id: 'c3/a', x: 320, y: 240 }]);

      await s.editSensor('c3/a', { id: 'c3/a', name: 'Yard throat' });

      expect(sensors(s)).toEqual([{ id: 'c3/a', x: 320, y: 240, name: 'Yard throat' }]);
    });

    it('lights the sensor after an id change, in both directions', async () => {
      // The entry's highlights are a diff of its snapshots, so an id change
      // names both ids; the editor resolves them against the manifest as it
      // stands, where exactly one of them is there.
      const s = await session({ tool: 'sensor' });
      await clicks(s, { x: 320, y: 240 });
      const { id } = sensors(s)[0];
      await s.editSensor(id, { id: 'c3.a', name: null });
      const reveals: (Reveal | null)[] = [];
      s.subscribe(reveal => reveals.push(reveal));

      await s.undo();
      expect(reveals.at(-1)!.highlights).toContainEqual({ kind: 'sensor', id });

      await s.redo();
      expect(reveals.at(-1)!.highlights).toContainEqual({ kind: 'sensor', id: 'c3.a' });
    });

    it('drops an edit of a sensor that is gone', async () => {
      const s = await session({ tool: 'sensor' });
      await s.editSensor('S1abcdefghi', { id: 'c3.a', name: 'Yard throat' });
      expect(s.history.size).toBe(0);
    });

    it('drags a sensor as one layout entry, keeping its id and name', async () => {
      const s = await session({ tool: 'sensor' });
      await clicks(s, { x: 320, y: 200 });
      const { id } = sensors(s)[0];
      await s.editSensor(id, { id, name: 'Yard throat' });
      const size = s.history.size;
      const before = structuredClone(points(s));

      await drag(s, [
        { x: 323, y: 202 },
        { x: 400, y: 260 },
        { x: 423, y: 302 },
      ]);

      expect(sensors(s)[0]).toEqual({ id, x: 420, y: 300, name: 'Yard throat' });
      expect(s.history.size).toBe(size + 1);
      expect(s.history.undoLabel).toContain('sensor');
      expect(s.history.undoEntry!.target).toEqual({ kind: 'layout' });
      expect(points(s)).toEqual(before);

      await s.undo();
      expect(sensors(s)[0]).toMatchObject({ x: 320, y: 200 });
    });

    it('refuses a sensor with no track near, and says why', async () => {
      const s = await session({ tool: 'sensor', rows: false });

      expect(await s.click({ x: 320, y: 200 }, SCALE)).toEqual({ kind: 'notice', message: NO_TRACK });
      expect(sensors(s)).toHaveLength(0);
      expect(s.history.canUndo).toBe(false);
    });

    it('drags a sensor onto the nearest track, and leaves it there past the reach', async () => {
      const s = await session({ tool: 'sensor' });
      await clicks(s, { x: 320, y: 800 });

      const d = s.beginDrag({ x: 320, y: 800 }, SCALE)!;
      d.move({ x: 400, y: 760 });
      expect(sensors(s)[0]).toMatchObject({ x: 400, y: 800 });
      d.move({ x: 500, y: 1100 });
      expect(sensors(s)[0]).toMatchObject({ x: 400, y: 800 });
      await d.end();
      expect(sensors(s)[0]).toMatchObject({ x: 400, y: 800 });
    });

    it('puts a sensor off the track back exactly when its drag is cancelled', async () => {
      const s = await session({ tool: 'sensor' });
      sensors(s).push({ id: 'S1abcdefghi', x: 333, y: 255 });

      const d = s.beginDrag({ x: 333, y: 255 }, SCALE)!;
      d.move({ x: 400, y: 300 });
      expect(sensors(s)[0]).toMatchObject({ x: 400, y: 300 });
      await d.cancel();

      expect(sensors(s)[0]).toMatchObject({ x: 333, y: 255 });
    });

    it('drags whichever object is nearest, whatever the tool', async () => {
      const s = await session({ tool: 'sensor' });
      await clicks(s, { x: 320, y: 200 });

      await drag(s, [
        { x: 100, y: 0 },
        { x: 150, y: 50 },
      ]);

      expect(points(s)[1].px).toEqual({ x: 150, y: 50 });
      expect(sensors(s)[0]).toMatchObject({ x: 320, y: 200 });
    });

    it('deletes a sensor from the menu, and undo restores it whole', async () => {
      const s = await session({ tool: 'sensor' });
      await clicks(s, { x: 320, y: 240 }, { x: 500, y: 240 });
      const before = structuredClone(sensors(s));

      const subject = s.rightClick({ x: 320, y: 240 }, SCALE)!;
      expect(subject).toEqual({ kind: 'sensor', id: before[0].id });
      await s.delete(subject);

      expect(sensors(s)).toEqual([before[1]]);
      expect(s.history.undoLabel).toContain('sensor');

      await s.undo();
      expect(sensors(s)).toEqual(before);
    });

    it('survives a save and reopen, with the id that was typed', async () => {
      const s = await session({ tool: 'sensor' });
      await clicks(s, { x: 320, y: 240 });
      await s.editSensor(sensors(s)[0].id, { id: 'West yard throat', name: 'Yard throat' });

      const reopened = await reopen(s.archive);

      expect(reopened.getSensors()).toEqual(sensors(s));
      expect(reopened.getSensors()[0].id).toBe('West yard throat');
    });
  });

  describe('cars', () => {
    it('writes a car from two clicks on its ends, the first writing nothing', async () => {
      const s = await session({ tool: 'car' });

      await clicks(s, { x: 200.4, y: 290.6 });
      expect(cars(s)).toHaveLength(0);
      expect(s.history.size).toBe(0);

      await clicks(s, { x: 500, y: 330 });

      expect(cars(s)).toHaveLength(1);
      // Both ends land on the track along y = 300, in whole pixels.
      expect(cars(s)[0]).toMatchObject({ p0: { x: 200, y: 300 }, p1: { x: 500, y: 300 } });
    });

    it('refuses to start a chain with no track near, and says why', async () => {
      const s = await session({ tool: 'car', rows: false });

      expect(await s.click({ x: 200, y: 300 }, SCALE)).toEqual({ kind: 'notice', message: NO_TRACK });
      expect(anchor(s)).toBeNull();
    });

    it('refuses a car end with no track near, and keeps the chain', async () => {
      const s = await session({ tool: 'car' });
      await clicks(s, { x: 200, y: 800 });

      expect(await s.click({ x: 500, y: 1000 }, SCALE)).toEqual({ kind: 'notice', message: NO_TRACK });
      expect(cars(s)).toHaveLength(0);
      expect(anchor(s)).toEqual({ x: 200, y: 800 });
    });

    it('previews where the next car would end: on the track, or nowhere', async () => {
      const s = await session({ tool: 'car' });
      expect(s.previewCar({ x: 450, y: 230 })).toEqual({ x: 450, y: 200 });
      expect(s.previewCar({ x: 450, y: 1000 })).toBeNull();
    });

    it('writes a human-authored car at the taxonomy root', async () => {
      const s = await session({ tool: 'car' });
      await clicks(s, { x: 200, y: 300 }, { x: 500, y: 300 });

      const [car] = cars(s);
      expect(car.class).toBe(rootClass());
      expect(car.provenance).toBe('human');
      expect('proposed_by' in car).toBe(false);
      expect(car.id).toHaveLength(11);
    });

    it('gives every car its own id', async () => {
      const s = await session({ tool: 'car' });
      for (const y of [100, 400, 700]) await train(s, [100, 400], y);

      expect(new Set(cars(s).map(car => car.id)).size).toBe(3);
    });

    it('writes one entry per car, on the image it is on', async () => {
      const s = await session({ tool: 'car' });
      await clicks(s, { x: 200, y: 300 }, { x: 500, y: 300 });

      expect(s.history.size).toBe(1);
      expect(s.history.undoLabel).toContain('car');
      expect(s.history.undoEntry!.target).toEqual({ kind: 'image', filename: 'frame1.jpg' });
    });

    it('writes nothing for a car abandoned by a view change', async () => {
      const s = await session({ tool: 'car' });

      await clicks(s, { x: 200, y: 300 });
      s.setView('setup');
      s.selectTool('sensor');
      await clicks(s, { x: 500, y: 300 });

      expect(cars(s)).toHaveLength(0);
      expect(sensors(s)).toHaveLength(1);
      expect(s.history.size).toBe(1);
    });

    it('ends a chain on right-click, writing nothing and naming no menu subject', async () => {
      const s = await session({ tool: 'car' });
      await clicks(s, { x: 200, y: 300 });

      expect(s.rightClick({ x: 500, y: 300 }, SCALE)).toBeNull();
      expect(anchor(s)).toBeNull();
      expect(s.history.size).toBe(0);

      await clicks(s, { x: 600, y: 600 }, { x: 800, y: 600 });
      expect(cars(s)[0].p0).toEqual({ x: 600, y: 600 });
    });

    it('completes a car on a second click that lands on another object', async () => {
      const s = await session({ tool: 'car' });

      await clicks(s, { x: 200, y: 300 });
      sensors(s).push({ id: 'S1abcdefghi', x: 500, y: 300 });
      expect(await s.click({ x: 500, y: 300 }, SCALE)).toEqual({ kind: 'none' });

      expect(cars(s)).toHaveLength(1);
      expect(cars(s)[0].p1).toEqual({ x: 500, y: 300 });
    });

    describe('a click on a car already labeled (#43)', () => {
      it('splits a car where a click lands on its body, as one entry', async () => {
        const s = await session({ tool: 'car' });
        seedCar(s, { class: 'stock.freight' });

        expect(await s.click({ x: 250, y: 110 }, SCALE)).toEqual({ kind: 'none' });

        expect(cars(s).map(car => [car.p0, car.p1])).toEqual([
          [{ x: 100, y: 100 }, { x: 250, y: 100 }],
          [{ x: 250, y: 100 }, { x: 400, y: 100 }],
        ]);
        expect(cars(s)[0].id).toBe('C1abcdefghi');
        expect(cars(s)[1].id).not.toBe('C1abcdefghi');
        expect(cars(s).map(car => car.class)).toEqual(['stock.freight', 'stock.freight']);
        expect(anchor(s)).toBeNull();
        expect(s.history.undoLabel).toBe('split car');
        await s.undo();
        expect(cars(s)).toHaveLength(1);
        expect(cars(s)[0].p1).toEqual({ x: 400, y: 100 });
      });

      it('splits nothing within the grab radius of an end', async () => {
        const s = await session({ tool: 'car' });
        seedCar(s);

        await clicks(s, { x: 110, y: 40 });

        expect(cars(s)).toHaveLength(1);
        expect(s.history.canUndo).toBe(false);
      });

      it('continues a chain from a free end', async () => {
        const s = await session({ tool: 'car' });
        await train(s, [100, 400]);

        await clicks(s, { x: 400, y: 100 });
        expect(anchor(s)).toEqual({ x: 400, y: 100 });
        await clicks(s, { x: 700, y: 100 });

        expect(cars(s)).toHaveLength(2);
        expect(cars(s)[1].p0).toEqual({ x: 400, y: 100 });
        expect(cars(s)[1].p1).toEqual({ x: 700, y: 100 });
      });

      it('continues a chain from the first car\'s free end too', async () => {
        const s = await session({ tool: 'car' });
        await train(s, [400, 700]);

        await clicks(s, { x: 400, y: 100 }, { x: 100, y: 100 });

        expect(cars(s)[1].p0).toEqual({ x: 400, y: 100 });
        expect(cars(s)[1].p1).toEqual({ x: 100, y: 100 });
      });

      it('ends a continued chain on undo once it is back at the end it continued', async () => {
        const s = await session({ tool: 'car' });
        await train(s, [100, 400]);
        await clicks(s, { x: 400, y: 100 }, { x: 700, y: 100 });

        await s.undo();
        expect(anchor(s)).toEqual({ x: 400, y: 100 });
        await s.undo();

        expect(anchor(s)).toBeNull();
        expect(cars(s)).toHaveLength(1);
      });

      it('refuses a click on a coupling, with a notice', async () => {
        const s = await session({ tool: 'car' });
        await train(s, [100, 400, 700]);

        expect(await s.click({ x: 400, y: 100 }, SCALE)).toEqual({
          kind: 'notice',
          message: ALREADY_LABELED,
        });
        expect(anchor(s)).toBeNull();
        expect(cars(s)).toHaveLength(2);
      });

      it('says nothing about a car end under another tool', async () => {
        const s = await session({ tool: 'car' });
        await train(s, [100, 400]);
        s.selectTool('sensor');

        expect(await s.click({ x: 400, y: 100 }, SCALE)).toEqual({ kind: 'none' });
      });

      it('starts a chain outside every car', async () => {
        const s = await session({ tool: 'car' });
        await train(s, [100, 400]);

        await clicks(s, { x: 250, y: 400 });
        expect(anchor(s)).toEqual({ x: 250, y: 400 });
        await clicks(s, { x: 600, y: 400 });
        expect(cars(s)).toHaveLength(2);
      });

      it('lets a live chain end its next car inside an existing car', async () => {
        const s = await session({ tool: 'car' });
        await train(s, [100, 400]);

        await clicks(s, { x: 250, y: 400 }, { x: 250, y: 100 });

        expect(cars(s)).toHaveLength(2);
        expect(cars(s)[1].p1).toEqual({ x: 250, y: 100 });
      });

      it('lets an end be dragged into another car', async () => {
        const s = await session({ tool: 'car' });
        await train(s, [100, 400]);
        await train(s, [250, 600], 400);

        await drag(s, [
          { x: 600, y: 400 },
          { x: 300, y: 100 },
          { x: 250, y: 100 },
        ]);

        expect(cars(s)[1].p1).toEqual({ x: 250, y: 100 });
      });

      it('edits an archive whose cars already overlap', async () => {
        const s = await session({ tool: 'car' });
        seedCar(s, { id: 'aaaaaaaaaaa' });
        seedCar(s, { id: 'bbbbbbbbbbb', p0: { x: 150, y: 100 }, p1: { x: 450, y: 100 } });

        await drag(s, [
          { x: 450, y: 100 },
          { x: 470, y: 100 },
        ]);

        expect(cars(s)[1].p1).toEqual({ x: 470, y: 100 });
      });
    });

    describe('chaining a train', () => {
      it('makes every click after the first one car\'s end and the next car\'s start', async () => {
        const s = await session({ tool: 'car' });

        await clicks(s, { x: 100, y: 100 }, { x: 400, y: 100 }, { x: 700, y: 100 }, { x: 1000, y: 100 });

        expect(cars(s)).toHaveLength(3);
        expect(cars(s)[0].p1).toEqual({ x: 400, y: 100 });
        expect(cars(s)[0].p1).toEqual(cars(s)[1].p0);
        expect(cars(s)[1].p1).toEqual(cars(s)[2].p0);
      });

      it('couples a chain drawn along a diagonal track, pixel for pixel', async () => {
        const s = await session({ tool: 'car', rows: false });
        const heading = Math.atan2(80, 140);
        s.archive.getManifest().layout.tracks = [
          {
            nodes: [
              { x: 0, y: 0, heading },
              { x: 1400, y: 800, heading },
            ],
          },
        ];

        await clicks(s, { x: 100.4, y: 60.6 }, { x: 240.5, y: 140.5 }, { x: 390.2, y: 220.7 });

        expect(cars(s)).toHaveLength(2);
        expect(cars(s)[0].p1).toEqual(cars(s)[1].p0);
        expect(cars(s)[1].p0).toEqual({ x: 242, y: 138 });
      });

      it('writes one entry per car, never one for the train', async () => {
        const s = await session({ tool: 'car' });
        await clicks(s, { x: 100, y: 100 }, { x: 400, y: 100 }, { x: 700, y: 100 });
        expect(s.history.size).toBe(2);
      });

      it('moves the anchor to the coupling each click makes', async () => {
        const s = await session({ tool: 'car' });
        expect(anchor(s)).toBeNull();

        await clicks(s, { x: 100, y: 100 });
        expect(anchor(s)).toEqual({ x: 100, y: 100 });

        await clicks(s, { x: 400, y: 100 });
        expect(anchor(s)).toEqual({ x: 400, y: 100 });
      });

      it('keeps the cars when the chain ends, and starts a new train on the next click', async () => {
        const s = await session({ tool: 'car' });
        await train(s, [100, 400]);

        expect(anchor(s)).toBeNull();
        expect(cars(s)).toHaveLength(1);
        expect(s.history.size).toBe(1);

        await clicks(s, { x: 100, y: 500 }, { x: 400, y: 500 });
        expect(cars(s)[1].p0).toEqual({ x: 100, y: 500 });
      });

      it('writes no car for a second click on the anchor, and keeps the chain', async () => {
        const s = await session({ tool: 'car' });

        await clicks(s, { x: 200, y: 200 }, { x: 200, y: 200 });
        expect(cars(s)).toHaveLength(0);
        expect(s.history.size).toBe(0);

        await clicks(s, { x: 500, y: 200 });
        expect(cars(s)[0].p0).toEqual({ x: 200, y: 200 });
      });

      it('writes no car for a click within the grab radius of the anchor, scaled to the screen', async () => {
        const s = await session({ tool: 'car' });

        await clicks(s, { x: 200, y: 200 }, { x: 210, y: 200 });
        expect(cars(s)).toHaveLength(0);

        await s.click({ x: 210, y: 200 }, 0.5);
        expect(cars(s)).toHaveLength(1);
      });

      it('starts the next car from where a drag left the last one\'s end', async () => {
        const s = await session({ tool: 'car' });
        await clicks(s, { x: 100, y: 500 }, { x: 400, y: 500 });

        await drag(s, [
          { x: 400, y: 500 },
          { x: 400, y: 700 },
        ]);
        expect(anchor(s)).toEqual({ x: 400, y: 700 });
        await clicks(s, { x: 700, y: 700 });

        expect(cars(s)[0].p1).toEqual({ x: 400, y: 700 });
        expect(cars(s)[1].p0).toEqual({ x: 400, y: 700 });
      });

      it('ends a chain still at its first click when something is dragged', async () => {
        const s = await session({ tool: 'car' });
        await train(s, [100, 400]);
        await clicks(s, { x: 800, y: 800 });

        await drag(s, [
          { x: 400, y: 100 },
          { x: 450, y: 100 },
        ]);

        expect(anchor(s)).toBeNull();
        expect(cars(s)[0].p1).toEqual({ x: 450, y: 100 });
      });

      it('leaves the manifest untouched for a chain that never got a second click', async () => {
        const s = await session({ tool: 'car' });
        const before = structuredClone(s.archive.getManifest());

        await clicks(s, { x: 200, y: 200 });
        s.endChain();

        expect(s.archive.getManifest()).toEqual(before);
        expect(s.history.canUndo).toBe(false);
      });

      describe('undo while the chain is live', () => {
        it('takes one car and moves the anchor back to where it started', async () => {
          const s = await session({ tool: 'car' });
          await clicks(s, { x: 100, y: 100 }, { x: 400, y: 100 }, { x: 700, y: 100 });

          await s.undo();

          expect(cars(s)).toHaveLength(1);
          expect(s.history.canRedo).toBe(true);
          expect(anchor(s)).toEqual({ x: 400, y: 100 });

          await clicks(s, { x: 700, y: 400 });
          expect(cars(s)).toHaveLength(2);
          expect(cars(s)[1].p0).toEqual({ x: 400, y: 100 });
        });

        it('walks a whole chain back, one car at a time', async () => {
          const s = await session({ tool: 'car' });
          await clicks(s, { x: 100, y: 100 }, { x: 400, y: 100 }, { x: 700, y: 100 });

          await s.undo();
          await s.undo();

          expect(cars(s)).toHaveLength(0);
          expect(anchor(s)).toEqual({ x: 100, y: 100 });
        });

        it('stops at the chain\'s start: it ends the chain and undoes nothing', async () => {
          const s = await session({ tool: 'car' });
          await train(s, [100, 400]);
          await clicks(s, { x: 100, y: 500 });

          await s.undo();

          expect(anchor(s)).toBeNull();
          expect(cars(s)).toHaveLength(1);
          expect(s.history.size).toBe(1);
          expect(s.history.canRedo).toBe(false);
        });

        it('undoes from the history once the chain has ended', async () => {
          const s = await session({ tool: 'car' });
          await train(s, [100, 400]);

          await s.undo();

          expect(cars(s)).toHaveLength(0);
        });

        it('leaves the anchor where it is when the undo reversed something else', async () => {
          const s = await session({ tool: 'car' });
          await clicks(s, { x: 100, y: 100 }, { x: 400, y: 100 });
          await s.setCameraHeight(1000);

          await s.undo();

          expect(s.archive.getManifest().layout.calibration.camera_height_mm).toBeUndefined();
          expect(cars(s)).toHaveLength(1);
          expect(anchor(s)).toEqual({ x: 400, y: 100 });
        });
      });
    });

    describe('the shared coupler handle', () => {
      it('drags both cars of a coupling as one entry, keeping them coupled', async () => {
        const s = await session({ tool: 'car' });
        await train(s, [100, 400, 700, 1000]);
        const size = s.history.size;

        await drag(s, [
          { x: 400, y: 100 },
          { x: 450, y: 220 },
        ]);

        // Both ends land on the track along y = 200, on one pixel.
        expect(cars(s)[0].p1).toEqual({ x: 450, y: 200 });
        expect(cars(s)[1].p0).toEqual({ x: 450, y: 200 });
        expect(s.history.size).toBe(size + 1);
        expect(s.history.undoLabel).toBe('move coupler');
      });

      it('names one car at a coupling, the first in scene order', async () => {
        const s = await session({ tool: 'car' });
        await train(s, [100, 400, 700, 1000]);
        const [first] = structuredClone(cars(s));

        const subject = s.rightClick({ x: 400, y: 100 }, SCALE)!;
        expect(subject).toEqual({ kind: 'car', id: first.id });

        await s.delete(subject);
        expect(cars(s)).toHaveLength(2);
      });

      it('deletes the middle car of a train through its body, leaving two', async () => {
        const s = await session({ tool: 'car' });
        await train(s, [100, 400, 700, 1000]);
        const [first, middle, last] = structuredClone(cars(s));

        await s.delete(s.rightClick({ x: 550, y: 100 }, SCALE)!);

        expect(cars(s)).toEqual([first, last]);
        expect(s.history.undoEntry!.target).toEqual({ kind: 'image', filename: 'frame1.jpg' });

        await s.undo();
        expect(cars(s)).toEqual([first, middle, last]);
      });

      it('names one car where three ends meet, and reaches the others by body', async () => {
        const s = await session({ tool: 'car' });
        await train(s, [100, 400, 700, 1000]);
        // A fourth car chained into the joint from below.
        await clicks(s, { x: 400, y: 400 }, { x: 400, y: 100 });
        s.endChain();

        expect(s.rightClick({ x: 400, y: 100 }, SCALE)?.kind).toBe('car');

        await s.delete(s.rightClick({ x: 400, y: 300 }, SCALE)!);
        expect(cars(s)).toHaveLength(3);
        expect(cars(s).every(car => car.p0.y === 100 && car.p1.y === 100)).toBe(true);
      });
    });

    describe('dragging an end', () => {
      it('moves the end that was grabbed, keeping the grab offset', async () => {
        const s = await session({ tool: 'car' });
        seedCar(s);

        await drag(s, [
          { x: 103, y: 102 },
          { x: 200, y: 150 },
          { x: 203, y: 202 },
        ]);

        expect(cars(s)[0].p0).toEqual({ x: 200, y: 200 });
        expect(cars(s)[0].p1).toEqual({ x: 400, y: 100 });
      });

      it('writes one entry, on the image, keeping the label whole', async () => {
        const s = await session({ tool: 'car' });
        seedCar(s);

        const path: Point[] = [{ x: 400, y: 100 }];
        for (let i = 1; i <= 100; i++) path.push({ x: 400 + i, y: 100 });
        await drag(s, path);

        expect(cars(s)[0]).toEqual({
          id: 'C1abcdefghi',
          class: 'stock',
          provenance: 'human',
          p0: { x: 100, y: 100 },
          p1: { x: 500, y: 100 },
        });
        expect(s.history.size).toBe(1);
        expect(s.history.undoLabel).toBe('move car endpoint');
        expect(s.history.undoEntry!.target).toEqual({ kind: 'image', filename: 'frame1.jpg' });

        await s.undo();
        expect(cars(s)[0].p1).toEqual({ x: 400, y: 100 });
      });

      it('writes nothing for a drag returned to its origin', async () => {
        const s = await session({ tool: 'car' });
        seedCar(s);

        await drag(s, [
          { x: 100, y: 100 },
          { x: 300, y: 300 },
          { x: 100, y: 100 },
        ]);

        expect(s.history.size).toBe(0);
      });

      it('leaves the layout alone', async () => {
        const s = await session({ tool: 'car' });
        seedCar(s);
        const before = structuredClone(s.archive.getManifest().layout);

        await drag(s, [
          { x: 100, y: 100 },
          { x: 250, y: 250 },
        ]);

        expect(s.archive.getManifest().layout).toEqual(before);
      });

      it('finds the car by id after an undo and redo replaced it', async () => {
        const s = await session({ tool: 'car' });
        await train(s, [100, 400]);
        const { id } = cars(s)[0];

        await s.undo();
        await s.redo();
        await drag(s, [
          { x: 400, y: 100 },
          { x: 500, y: 100 },
        ]);

        expect(cars(s)).toHaveLength(1);
        expect(cars(s)[0]).toMatchObject({ id, p1: { x: 500, y: 100 } });
      });

      it('writes to the image the drag began on', async () => {
        const s = await session({ images: ['frame1.jpg', 'images/img2.jpg'], tool: 'car' });
        seedCar(s);

        const d = s.beginDrag({ x: 100, y: 100 }, SCALE)!;
        s.selectImage('images/img2.jpg');
        d.move({ x: 150, y: 200 });
        await d.end();

        expect(cars(s, 'frame1.jpg')[0].p0).toEqual({ x: 150, y: 200 });
        expect(cars(s, 'images/img2.jpg')).toEqual([]);
      });
    });

    describe('what a right-click acts on (#45)', () => {
      it('names a car by its body', async () => {
        const s = await session({ tool: 'car' });
        await train(s, [100, 400]);

        expect(s.rightClick({ x: 250, y: 140 }, SCALE)).toEqual({ kind: 'car', id: cars(s)[0].id });
      });

      it('names nothing past the end of a car', async () => {
        const s = await session({ tool: 'car' });
        await train(s, [100, 400]);

        expect(s.rightClick({ x: 402, y: 101 }, SCALE)).toBeNull();
      });

      it('names the car under a sensor or a reference point, which Label does not edit (#458)', async () => {
        const s = await session({ tool: 'car' });
        await train(s, [100, 400]);
        sensors(s).push({ id: 'S1abcdefghi', x: 250, y: 100 });

        expect(s.rightClick({ x: 250, y: 100 }, SCALE)?.kind).toBe('car');
        expect(s.rightClick({ x: 100, y: 10 }, SCALE)?.kind).toBe('car');
      });

      it('reaches a car drawn with no rectangle after DPT went away', async () => {
        const s = await session({ tool: 'car' });
        await train(s, [100, 400]);
        s.archive.getManifest().layout.calibration.points = [];

        await s.delete(s.rightClick({ x: 250, y: 100 }, SCALE)!);

        expect(cars(s)).toEqual([]);
      });
    });

    describe('deleting', () => {
      it('deletes that car only, and undo restores it with everything it had', async () => {
        const s = await session({ tool: 'car' });
        await train(s, [100, 400]);
        await train(s, [100, 400], 500);
        const before = structuredClone(cars(s));

        await s.delete(s.rightClick({ x: 250, y: 100 }, SCALE)!);

        expect(cars(s)).toEqual([before[1]]);
        expect(s.history.undoLabel).toContain('car');
        expect(s.history.undoEntry!.target).toEqual({ kind: 'image', filename: 'frame1.jpg' });

        await s.undo();
        expect(cars(s)).toEqual(before);
        await s.redo();
        expect(cars(s)).toEqual([before[1]]);
      });

      it('clears labeled_complete in the same entry (ADR 0011)', async () => {
        const s = await session({ tool: 'car' });
        await train(s, [100, 400]);
        await s.setComplete(true);
        const size = s.history.size;

        await s.delete(s.rightClick({ x: 250, y: 100 }, SCALE)!);

        expect(s.image!.labeled_complete).toBe(false);
        expect(s.history.size).toBe(size + 1);

        await s.undo();
        expect(s.image!.labeled_complete).toBe(true);
        expect(cars(s)).toHaveLength(1);
      });

      it('leaves an already-incomplete image incomplete, and records one entry', async () => {
        const s = await session({ tool: 'car' });
        await train(s, [100, 400]);
        const size = s.history.size;

        await s.delete(s.rightClick({ x: 250, y: 100 }, SCALE)!);

        expect(s.image!.labeled_complete).toBe(false);
        expect(s.history.size).toBe(size + 1);
      });

      it('drops a delete whose car went away after the menu opened', async () => {
        const s = await session({ tool: 'car' });
        await train(s, [100, 400]);
        await train(s, [100, 400], 500);
        const before = structuredClone(cars(s));

        const subject = s.rightClick({ x: 250, y: 100 }, SCALE)!;
        s.archive.getImages()[0].labels = [before[1]];
        await s.delete(subject);

        expect(cars(s)).toEqual([before[1]]);
      });
    });

    describe('reclassifying', () => {
      const [firstChoice] = classChoices();
      const target = firstChoice.children[0] ?? firstChoice;

      it('writes the full dotted class as one image entry, and nothing else', async () => {
        const s = await session({ tool: 'car' });
        await train(s, [100, 400]);
        const before = structuredClone(cars(s));

        await s.reclassifyCar(before[0].id, target.class);

        expect(cars(s)[0]).toEqual({ ...before[0], class: target.class });
        expect(s.history.undoEntry!.target).toEqual({ kind: 'image', filename: 'frame1.jpg' });

        await s.undo();
        expect(cars(s)).toEqual(before);
        await s.redo();
        expect(cars(s)[0].class).toBe(target.class);
      });

      it('reclassifies a coupled car through its body', async () => {
        const s = await session({ tool: 'car' });
        await train(s, [100, 400, 700]);

        const subject = s.rightClick({ x: 550, y: 100 }, SCALE)!;
        await s.reclassifyCar((subject as { id: string }).id, target.class);

        expect(cars(s)[0].class).toBe(rootClass());
        expect(cars(s)[1].class).toBe(target.class);
      });

      it('drops a reclassify for a car that is gone', async () => {
        const s = await session({ tool: 'car' });
        await train(s, [100, 400]);
        const { id } = cars(s)[0];
        s.archive.getImages()[0].labels = [];

        await s.reclassifyCar(id, target.class);

        expect(cars(s)).toEqual([]);
      });
    });

    describe("a person's edit of a proposal (#419)", () => {
      const BY = 'claude-opus-5-5 effort=medium propose-cars 1';

      function seedProposal(s: EditSession): CarLabel {
        const car: CarLabel = {
          id: 'C1abcdefghi',
          class: 'stock',
          provenance: 'proposed',
          proposed_by: BY,
          p0: { x: 100, y: 100 },
          p1: { x: 400, y: 100 },
        };
        s.archive.getImages()[0].labels.push(car);
        return car;
      }

      it('makes a proposal corrected when an end moves, keeping proposed_by', async () => {
        const s = await session({ tool: 'car' });
        seedProposal(s);

        await drag(s, [
          { x: 400, y: 100 },
          { x: 500, y: 100 },
        ]);

        expect(cars(s)[0]).toMatchObject({ provenance: 'corrected', proposed_by: BY, p1: { x: 500, y: 100 } });
        await s.undo();
        expect(cars(s)[0].provenance).toBe('proposed');
      });

      it('makes a proposal corrected when its class changes, keeping proposed_by', async () => {
        const s = await session({ tool: 'car' });
        seedProposal(s);
        const [firstChoice] = classChoices();
        const target = firstChoice.children[0] ?? firstChoice;

        await s.reclassifyCar('C1abcdefghi', target.class);

        expect(cars(s)[0]).toMatchObject({ provenance: 'corrected', proposed_by: BY, class: target.class });
      });

      it('makes both halves of a split proposal corrected', async () => {
        const s = await session({ tool: 'car' });
        seedProposal(s);

        await s.click({ x: 250, y: 110 }, SCALE);

        expect(cars(s).map(car => [car.provenance, car.proposed_by])).toEqual([
          ['corrected', BY],
          ['corrected', BY],
        ]);
      });

      it('leaves a proposal proposed when another car is edited', async () => {
        const s = await session({ tool: 'car' });
        seedProposal(s);
        seedCar(s, { id: 'C2abcdefghi', p0: { x: 100, y: 300 }, p1: { x: 400, y: 300 } });

        await drag(s, [
          { x: 400, y: 300 },
          { x: 500, y: 300 },
        ]);

        expect(cars(s)[0].provenance).toBe('proposed');
        expect(cars(s)[1]).toMatchObject({ provenance: 'human', p1: { x: 500, y: 300 } });
        expect('proposed_by' in cars(s)[1]).toBe(false);
      });
    });

    describe('per image', () => {
      it('writes each image\'s cars to that image, and records nothing for a switch', async () => {
        const s = await session({ images: ['frame1.jpg', 'images/img2.jpg'], tool: 'car' });
        await train(s, [100, 400]);
        const size = s.history.size;

        s.selectImage('images/img2.jpg');
        expect(s.history.size).toBe(size);
        expect(s.image!.filename).toBe('images/img2.jpg');

        await train(s, [200, 500], 200);

        expect(cars(s, 'frame1.jpg')).toHaveLength(1);
        expect(cars(s, 'images/img2.jpg')).toHaveLength(1);
        expect(cars(s, 'images/img2.jpg')[0].p0).toEqual({ x: 200, y: 200 });
      });

      it('ends a chain when the image changes', async () => {
        const s = await session({ images: ['frame1.jpg', 'images/img2.jpg'], tool: 'car' });

        await clicks(s, { x: 100, y: 100 });
        s.selectImage('images/img2.jpg');
        await clicks(s, { x: 400, y: 100 });

        expect(cars(s, 'frame1.jpg')).toHaveLength(0);
        expect(cars(s, 'images/img2.jpg')).toHaveLength(0);
      });

      it('grabs only the cars of the image on screen', async () => {
        const s = await session({ images: ['frame1.jpg', 'images/img2.jpg'], tool: 'car' });
        await train(s, [100, 400]);
        const before = structuredClone(cars(s, 'frame1.jpg'));

        s.selectImage('images/img2.jpg');

        expect(s.beginDrag({ x: 100, y: 100 }, SCALE)).toBeNull();
        expect(cars(s, 'frame1.jpg')).toEqual(before);
      });
    });

    it('round-trips through a save and reopen', async () => {
      const s = await session({ tool: 'car' });
      await train(s, [100, 400]);
      await train(s, [100, 400], 500);

      const reopened = await reopen(s.archive);

      expect(reopened.getImages()[0].labels).toEqual(cars(s));
      expect(cars(s)).toHaveLength(2);
    });
  });

  describe('labeled complete', () => {
    it('writes the flag for the image on screen as one entry', async () => {
      const s = await session({ images: ['frame1.jpg', 'images/img2.jpg'], view: 'label' });
      s.selectImage('images/img2.jpg');

      await s.setComplete(true);

      expect(s.archive.getImages().map(image => image.labeled_complete)).toEqual([false, true]);
      expect(s.history.undoEntry!.target).toEqual({ kind: 'image', filename: 'images/img2.jpg' });

      await s.undo();
      expect(s.image!.labeled_complete).toBe(false);
      await s.redo();
      expect(s.image!.labeled_complete).toBe(true);
    });

    it('writes clearing the flag as its own entry', async () => {
      const s = await session();
      await s.setComplete(true);
      await s.setComplete(false);

      expect(s.image!.labeled_complete).toBe(false);
      expect(s.history.size).toBe(2);
      await s.undo();
      expect(s.image!.labeled_complete).toBe(true);
    });

    it('marks an image with no cars complete', async () => {
      const s = await session();
      await s.setComplete(true);
      expect(s.image).toMatchObject({ labels: [], labeled_complete: true });
    });

    it('round-trips through a save and reopen', async () => {
      const s = await session({ images: ['frame1.jpg', 'images/img2.jpg'] });
      await s.setComplete(true);

      const reopened = await reopen(s.archive);

      expect(reopened.getImages().map(image => image.labeled_complete)).toEqual([true, false]);
    });
  });

  describe('images', () => {
    it('shows the first image of an archive', async () => {
      expect((await session({ images: ['a.jpg', 'images/b.jpg'] })).image!.filename).toBe('a.jpg');
    });

    it('has no image for an archive without one', async () => {
      const s = await session({ images: [] });
      expect(s.image).toBeUndefined();
      expect(s.imageIndex).toBe(0);
    });

    it('adds an image as one entry, incomplete, and shows it', async () => {
      const s = await withBytes(['a.jpg']);

      await s.addImage('b.jpg', Uint8Array.from([9, 9]));

      expect(s.image).toEqual({ filename: 'images/b.jpg', labeled_complete: false, labels: [] });
      expect(s.imageIndex).toBe(1);
      expect(s.history.undoEntry!.target).toEqual({ kind: 'images' });
    });

    describe('the first image sets camera.resolution (#254)', () => {
      const SIZE = { width: 8064, height: 6048 };
      const resolution = (s: EditSession) => s.archive.getManifest().camera.resolution;

      it('takes the size of the first image into an uncalibrated archive', async () => {
        const s = await session({ images: [], calibrated: false });

        await s.addImage('a.jpg', Uint8Array.from([1]), SIZE);

        expect(resolution(s)).toEqual(SIZE);
      });

      it('restores the old size when the add is undone, and the new one on redo', async () => {
        const s = await session({ images: [], calibrated: false });
        await s.addImage('a.jpg', Uint8Array.from([1]), SIZE);

        await s.undo();
        expect(resolution(s)).toEqual({ width: 2000, height: 2000 });
        await s.redo();
        expect(resolution(s)).toEqual(SIZE);
      });

      it('keeps the size once an image is in the archive', async () => {
        const s = await withBytes(['a.jpg']);
        s.archive.getManifest().layout.calibration.points = [];

        await s.addImage('b.jpg', Uint8Array.from([9]), SIZE);

        expect(resolution(s)).toEqual({ width: 2000, height: 2000 });
      });

      it('keeps the size while calibration points are positioned in it', async () => {
        const s = await session({ images: [], calibrated: true });

        await s.addImage('a.jpg', Uint8Array.from([1]), SIZE);

        expect(resolution(s)).toEqual({ width: 2000, height: 2000 });
      });

      it('keeps the size while sensors are positioned in it', async () => {
        const s = await session({ images: [], calibrated: false });
        s.archive.setSensors([{ id: 's1', x: 5, y: 5 }]);

        await s.addImage('a.jpg', Uint8Array.from([1]), SIZE);

        expect(resolution(s)).toEqual({ width: 2000, height: 2000 });
      });

      it('keeps the size when the image did not decode', async () => {
        const s = await session({ images: [], calibrated: false });

        await s.addImage('a.jpg', Uint8Array.from([1]));

        expect(resolution(s)).toEqual({ width: 2000, height: 2000 });
      });
    });

    describe('requiredImageSize (#260)', () => {
      it('is null while nothing is positioned, so the next image sets the size', async () => {
        expect((await session({ images: [], calibrated: false })).requiredImageSize).toBeNull();
      });

      it('is the declared resolution once an image is in the archive', async () => {
        const s = await session({ images: ['a.jpg'], calibrated: false });

        expect(s.requiredImageSize).toEqual({ width: 2000, height: 2000 });
      });

      it('is the declared resolution while calibration points are positioned', async () => {
        expect((await session({ images: [], calibrated: true })).requiredImageSize).toEqual({
          width: 2000,
          height: 2000,
        });
      });

      it('is the declared resolution while sensors are positioned', async () => {
        const s = await session({ images: [], calibrated: false });
        s.archive.setSensors([{ id: 's1', x: 5, y: 5 }]);

        expect(s.requiredImageSize).toEqual({ width: 2000, height: 2000 });
      });
    });

    describe('a pick lands as one entry (#262)', () => {
      const SIZE = { width: 2000, height: 2000 };
      const names = (s: EditSession) =>
        s.archive.getImages().map(image => image.filename);
      const pick = (...filenames: readonly string[]) =>
        filenames.map((filename, i) => ({
          filename,
          bytes: Uint8Array.from([i + 10]),
          size: SIZE,
        }));

      it('adds the images in the order given and shows the first of them', async () => {
        const s = await withBytes(['a.jpg']);

        await s.addImages(pick('IMG_2866.jpg', 'IMG_2867.jpg'));

        expect(names(s)).toEqual(['a.jpg', 'images/IMG_2866.jpg', 'images/IMG_2867.jpg']);
        expect(s.image!.filename).toBe('images/IMG_2866.jpg');
      });

      it('costs one undo entry, labelled for the pick', async () => {
        const s = await withBytes(['a.jpg']);

        await s.addImages(pick('IMG_2866.jpg', 'IMG_2867.jpg', 'IMG_2868.jpg'));

        expect(s.history.undoEntry!.label).toBe('add images');
        expect(s.history.undoEntry!.target).toEqual({ kind: 'images' });
        await s.undo();
        expect(names(s)).toEqual(['a.jpg']);
        expect(s.history.canUndo).toBe(false);
      });

      it('restores every image of the pick, bytes included, on redo', async () => {
        const s = await withBytes(['a.jpg']);
        await s.addImages(pick('IMG_2866.jpg', 'IMG_2867.jpg'));
        await s.undo();

        await s.redo();

        expect(names(s)).toEqual(['a.jpg', 'images/IMG_2866.jpg', 'images/IMG_2867.jpg']);
        expect(await s.archive.getImage('images/IMG_2866.jpg')).toEqual(Uint8Array.from([10]));
        expect(await s.archive.getImage('images/IMG_2867.jpg')).toEqual(Uint8Array.from([11]));
      });

      it('records nothing for an empty pick', async () => {
        const s = await withBytes(['a.jpg']);

        await s.addImages([]);

        expect(names(s)).toEqual(['a.jpg']);
        expect(s.history.canUndo).toBe(false);
      });

      it('takes the size of the first image into an archive where nothing is positioned', async () => {
        const s = await session({ images: [], calibrated: false });

        await s.addImages([
          { filename: 'a.jpg', bytes: Uint8Array.from([1]), size: { width: 8064, height: 6048 } },
          { filename: 'b.jpg', bytes: Uint8Array.from([2]), size: { width: 8064, height: 6048 } },
        ]);

        expect(s.archive.getManifest().camera.resolution).toEqual({ width: 8064, height: 6048 });
      });

      it('takes the size of the first image that decoded', async () => {
        const s = await session({ images: [], calibrated: false });

        await s.addImages([
          { filename: 'broken.jpg', bytes: Uint8Array.from([1]) },
          { filename: 'b.jpg', bytes: Uint8Array.from([2]), size: { width: 8064, height: 6048 } },
        ]);

        expect(s.archive.getManifest().camera.resolution).toEqual({ width: 8064, height: 6048 });
      });

      describe('a taken filename falls back to a generated one (#256)', () => {
        it('keeps a name the archive does not hold', async () => {
          const s = await withBytes(['a.jpg']);

          await s.addImages(pick('IMG_2866.jpg'));

          expect(names(s)).toEqual(['a.jpg', 'images/IMG_2866.jpg']);
        });

        it('generates a name for one the archive already holds, keeping the extension', async () => {
          const s = await withBytes(['a.jpg', 'images/IMG_2866.jpg']);

          await s.addImages(pick('IMG_2866.jpg'));

          const [, kept, generated] = names(s);
          expect(kept).toBe('images/IMG_2866.jpg');
          expect(generated).toMatch(/^images\/img_\w{11}\.jpg$/);
          expect(s.image!.filename).toBe(generated);
        });

        it('keeps a PNG a PNG', async () => {
          const s = await withBytes(['a.jpg', 'images/shot.png']);

          await s.addImages(pick('shot.png'));

          expect(names(s)[1]).toMatch(/^images\/img_\w{11}\.png$/);
        });

        it('counts a name an earlier image of the same pick took', async () => {
          const s = await withBytes(['a.jpg']);

          await s.addImages(pick('IMG_2866.jpg', 'IMG_2866.jpg'));

          const stored = names(s);
          expect(stored).toHaveLength(3);
          expect(stored[1]).toBe('images/IMG_2866.jpg');
          expect(stored[2]).toMatch(/^images\/img_\w{11}\.jpg$/);
        });

        it('falls back to .jpg for a name with no extension', async () => {
          const s = await withBytes(['a.jpg', 'images/photo']);

          await s.addImages(pick('photo'));

          expect(names(s)[1]).toMatch(/^images\/img_\w{11}\.jpg$/);
        });
      });
    });

    it('ends a live chain when an image is added', async () => {
      const s = await withBytes(['a.jpg']);
      s.selectTool('car');
      await clicks(s, { x: 100, y: 100 });

      await s.addImage('b.jpg', Uint8Array.from([9, 9]));
      await clicks(s, { x: 400, y: 100 });

      expect(cars(s, 'a.jpg')).toEqual([]);
      expect(cars(s, 'images/b.jpg')).toEqual([]);
    });

    it('shows the next image when the one on screen is deleted, and ends its chain', async () => {
      const s = await withBytes(['a.jpg', 'images/b.jpg', 'images/c.jpg']);
      s.selectImage('images/b.jpg');
      s.selectTool('car');
      await clicks(s, { x: 100, y: 100 });

      await s.deleteImage('images/b.jpg');

      expect(s.image!.filename).toBe('images/c.jpg');
      expect(anchor(s)).toBeNull();
    });

    it('shows the previous image when the last one is deleted', async () => {
      const s = await withBytes(['a.jpg', 'images/b.jpg']);
      s.selectImage('images/b.jpg');

      await s.deleteImage('images/b.jpg');

      expect(s.image!.filename).toBe('a.jpg');
    });

    it('keeps the image on screen when an image before it is deleted', async () => {
      const s = await withBytes(['a.jpg', 'images/b.jpg', 'images/c.jpg']);
      s.selectImage('images/c.jpg');
      s.selectTool('car');
      await clicks(s, { x: 100, y: 100 });

      await s.deleteImage('images/b.jpg');
      await clicks(s, { x: 400, y: 100 });

      expect(s.image!.filename).toBe('images/c.jpg');
      expect(cars(s, 'images/c.jpg')).toHaveLength(1);
      expect(cars(s, 'a.jpg')).toEqual([]);
    });

    it('refuses to delete the reference image, and says so', async () => {
      const s = await withBytes(['a.jpg', 'images/b.jpg']);
      const heard: string[] = [];
      s.subscribeNotices(message => heard.push(message));

      await s.deleteImage('a.jpg');

      expect(s.archive.getImages().map(image => image.filename)).toEqual(['a.jpg', 'images/b.jpg']);
      expect(s.history.canUndo).toBe(false);
      expect(heard).toEqual([REFERENCE_DELETE_MESSAGE]);
    });

    // An archive on an occupancy service reads its images over the network, and
    // a read can fail (#333). `retain` reads them before the mutation, so the
    // refusal lands before anything is removed.
    it('leaves an image whose bytes cannot be read in place, and says so', async () => {
      const s = await withBytes(['a.jpg', 'images/b.jpg']);
      const heard: string[] = [];
      s.subscribeNotices(message => heard.push(message));
      vi.spyOn(console, 'error').mockImplementation(() => {});
      vi.spyOn(s.archive, 'getImage').mockRejectedValue(new Error('the service answered 500'));

      await s.deleteImage('images/b.jpg');

      expect(s.archive.getImages().map(image => image.filename)).toEqual([
        'a.jpg',
        'images/b.jpg',
      ]);
      expect(s.history.canUndo).toBe(false);
      expect(heard).toEqual(['Could not read images/b.jpg, so it was not deleted.']);
    });

    it('undoes a delete with the image\'s bytes', async () => {
      const s = await withBytes(['a.jpg', 'images/b.jpg']);

      await s.deleteImage('images/b.jpg');
      expect(await s.archive.getImage('images/b.jpg')).toBeNull();

      await s.undo();
      expect(s.archive.getImages().map(image => image.filename)).toEqual(['a.jpg', 'images/b.jpg']);
      expect(await s.archive.getImage('images/b.jpg')).toEqual(Uint8Array.from([2, 2, 3]));
    });

    it('shows a neighbour when an undo removes the image on screen', async () => {
      const s = await withBytes(['a.jpg']);
      await s.addImage('b.jpg', Uint8Array.from([9, 9]));

      await s.undo();

      expect(s.image!.filename).toBe('a.jpg');
    });
  });

  describe('undo and redo', () => {
    it('selects the image an entry is on before applying it, and reports what changed', async () => {
      const s = await session({ images: ['frame1.jpg', 'images/img2.jpg'], tool: 'car' });
      await train(s, [100, 400]);
      const { id } = cars(s)[0];
      s.selectImage('images/img2.jpg');
      const reveals: (Reveal | null)[] = [];
      s.subscribe(reveal => reveals.push(reveal));

      await s.undo();

      expect(s.image!.filename).toBe('frame1.jpg');
      expect(cars(s, 'frame1.jpg')).toEqual([]);
      expect(reveals.at(-1)).toEqual({ highlights: [{ kind: 'car', id }] });

      s.selectImage('images/img2.jpg');
      await s.redo();

      expect(s.image!.filename).toBe('frame1.jpg');
      expect(cars(s, 'frame1.jpg')).toHaveLength(1);
      expect(reveals.at(-1)).toEqual({ highlights: [{ kind: 'car', id }] });
    });

    it('leaves the image alone for an entry on the layout', async () => {
      const s = await session({ images: ['frame1.jpg', 'images/img2.jpg'], tool: 'sensor' });
      await clicks(s, { x: 300, y: 300 });
      s.setView('label');
      s.selectImage('images/img2.jpg');

      await s.undo();

      expect(s.image!.filename).toBe('images/img2.jpg');
      expect(sensors(s)).toEqual([]);
    });

    it('does nothing with nothing to undo or redo', async () => {
      const s = await session();
      const reveals: (Reveal | null)[] = [];
      s.subscribe(reveal => reveals.push(reveal));

      await s.undo();
      await s.redo();

      expect(reveals.every(reveal => reveal === null)).toBe(true);
    });

    it('refuses an undo while a drag is open', async () => {
      const s = await session({ tool: 'car' });
      await train(s, [100, 400]);
      const d = s.beginDrag({ x: 100, y: 100 }, SCALE)!;
      d.move({ x: 150, y: 150 });

      await s.undo();

      expect(cars(s)).toHaveLength(1);
      expect(s.history.size).toBe(1);
      await d.end();
      expect(s.history.size).toBe(2);
    });

    it('does not move to another image for an undo refused during a drag', async () => {
      const s = await session({ images: ['frame1.jpg', 'images/img2.jpg'], tool: 'car' });
      await train(s, [100, 400]);
      s.selectImage('images/img2.jpg');
      await train(s, [100, 400], 500);
      const d = s.beginDrag({ x: 400, y: 500 }, SCALE)!;
      d.move({ x: 450, y: 500 });

      await s.undo();

      expect(s.image!.filename).toBe('images/img2.jpg');
      expect(cars(s, 'frame1.jpg')).toHaveLength(1);
      d.move({ x: 460, y: 500 });
      expect(cars(s, 'images/img2.jpg')[0].p1).toEqual({ x: 460, y: 500 });
    });

    it('ends a live chain on redo', async () => {
      const s = await session({ tool: 'car' });
      await clicks(s, { x: 100, y: 100 }, { x: 400, y: 100 }, { x: 700, y: 100 });
      await s.undo();

      await s.redo();

      expect(anchor(s)).toBeNull();
      expect(cars(s)).toHaveLength(2);
    });

    describe('moves to a view that draws the step (#1905)', () => {
      /** A session in Setup whose newest step is a car placed in Label on `filename`. */
      async function carMadeInLabel(filename = 'images/img2.jpg') {
        const s = await session({ images: ['frame1.jpg', 'images/img2.jpg'], tool: 'car' });
        s.selectImage(filename);
        await train(s, [100, 400]);
        const { id } = cars(s, filename)[0];
        s.selectImage(filename === 'frame1.jpg' ? 'images/img2.jpg' : 'frame1.jpg');
        s.setView('setup');
        return { s, id };
      }

      it('moves from Setup to Label on the car\'s image for an undo and a redo of a car edit', async () => {
        const { s, id } = await carMadeInLabel();
        const heard: { view: EditView; image?: string; cars: number; reveal: Reveal | null }[] = [];
        s.subscribe(reveal =>
          heard.push({ view: s.view, image: s.image?.filename, cars: cars(s, 'images/img2.jpg').length, reveal })
        );

        await s.undo();

        expect(heard).toEqual([
          { view: 'label', image: 'images/img2.jpg', cars: 0, reveal: { highlights: [{ kind: 'car', id }] } },
        ]);
        expect(s.tool).toBe('car');

        s.setView('setup');
        heard.length = 0;
        await s.redo();

        expect(heard).toEqual([
          { view: 'label', image: 'images/img2.jpg', cars: 1, reveal: { highlights: [{ kind: 'car', id }] } },
        ]);
      });

      it('moves to Label for a car edit on the reference image, which Setup shows without its cars', async () => {
        const { s } = await carMadeInLabel('frame1.jpg');

        await s.undo();

        expect(s.view).toBe('label');
        expect(s.image!.filename).toBe('frame1.jpg');
        expect(cars(s, 'frame1.jpg')).toEqual([]);
      });

      it('moves to Label, never to Review, from Setup', async () => {
        const { s } = await carMadeInLabel();
        s.setView('review');
        s.setView('setup');

        await s.undo();

        expect(s.view).toBe('label');
      });

      /** A session in Setup with the block c3 on the row at y = 200, made with the block tool. */
      async function withBlock(): Promise<EditSession> {
        const s = await session({ tool: 'block' });
        await clicks(s, { x: 300, y: 200 });
        const asked = await s.click({ x: 900, y: 200 }, SCALE);
        if (asked.kind !== 'name-block') throw new Error(`no name asked: ${JSON.stringify(asked)}`);
        await s.makeBlock(asked.ends, 'c3');
        return s;
      }

      const blockSteps: [string, (s: EditSession) => Promise<unknown>, readonly string[]][] = [
        ['made', async () => {}, []],
        ['renamed', s => s.renameBlock('c3', 'c4'), ['c3']],
        ['removed', s => s.removeBlock('c3'), ['c3']],
        [
          'made again with its ends swapped',
          s =>
            s.makeBlock(
              [
                { at: { x: 900, y: 200 }, sensor: 'c3.B' },
                { at: { x: 300, y: 200 }, sensor: 'c3.A' },
              ],
              'c3'
            ),
          ['c3'],
        ],
      ];

      for (const [step, edit, undone] of blockSteps) {
        for (const view of ['label', 'review'] as const) {
          it(`moves from ${view} to Setup for an undo and a redo of a block ${step} in Setup`, async () => {
            const s = await withBlock();
            await edit(s);
            const done = s.archive.getBlocks().map(block => block.name);
            s.setView(view);
            const heard: { view: EditView; blocks: string[] }[] = [];
            s.subscribe(() => heard.push({ view: s.view, blocks: s.archive.getBlocks().map(block => block.name) }));

            await s.undo();

            expect(heard).toEqual([{ view: 'setup', blocks: undone }]);
            expect(s.tool).toBe('calibration');

            s.setView(view);
            heard.length = 0;
            await s.redo();

            expect(heard).toEqual([{ view: 'setup', blocks: done }]);
          });
        }
      }

      it('stays in the view that draws the step: a sensor in Label, a car in Review, a track in Setup', async () => {
        const s = await session({ images: ['frame1.jpg', 'images/img2.jpg'], tool: 'sensor' });
        await clicks(s, { x: 300, y: 300 });
        s.setView('label');
        await s.undo();
        expect(s.view).toBe('label');

        s.setView('review');
        await train(s, [100, 400]);
        await s.undo();
        expect(s.view).toBe('review');

        s.setView('setup');
        s.selectTool('track');
        await clicks(s, { x: 100, y: 1000 }, { x: 400, y: 1000 });
        s.endChain();
        await s.undo();
        expect(s.view).toBe('setup');
      });
    });

    it('drops a gated tool back to calibration when an undo takes DPT away', async () => {
      const s = await session({ calibrated: false });
      await s.placeReferencePoint({ x: 0, y: 0 }, { x: 0, y: 0, z: 0 });
      await s.placeReferencePoint({ x: 100, y: 0 }, { x: 10, y: 0, z: 0 });
      s.selectTool('car');

      await s.undo();

      expect(s.calibrated).toBe(false);
      expect(s.tool).toBe('calibration');
    });
  });

  describe('layout settings', () => {
    it('writes a layout field as one layout entry named for the field', async () => {
      const s = await session();

      await s.editLayout({ scale: 'HO' });

      expect(s.archive.getManifest().layout.scale).toBe('HO');
      expect(s.history.undoLabel).toBe('edit scale');
      expect(s.history.undoEntry!.target).toEqual({ kind: 'layout' });
      await s.undo();
      expect(s.archive.getManifest().layout.scale).toBe('N');
    });

    it('writes the camera height, and removes the key for none', async () => {
      const s = await session();

      await s.setCameraHeight(1200);
      expect(s.archive.getManifest().layout.calibration).toMatchObject({ camera_height_mm: 1200 });
      expect(s.history.undoLabel).toBe('edit camera height');

      await s.setCameraHeight(undefined);
      expect('camera_height_mm' in s.archive.getManifest().layout.calibration).toBe(false);
      expect(points(s)).toEqual(CALIBRATION);
    });

    it('drops a gated tool and ends a live chain when a settings edit takes DPT away', async () => {
      // Points above the reference plane resolve DPT only with a camera height.
      const s = await session({ calibrated: false });
      s.archive.getManifest().layout.calibration = {
        points: CALIBRATION.map(point => ({ ...point, world: { ...point.world, z: 50 } })),
        camera_height_mm: 1000,
      };
      s.setView('label');
      await clicks(s, { x: 100, y: 100 });
      expect(anchor(s)).toEqual({ x: 100, y: 100 });

      await s.setCameraHeight(undefined);

      expect(s.calibrated).toBe(false);
      expect(s.tool).toBe('car');
      expect(anchor(s)).toBeNull();
    });
  });

  describe('the archive id (#460)', () => {
    /** Saves `s` as `rr-app` does, and returns the id the saved manifest holds. */
    async function savedId(s: EditSession): Promise<string> {
      const sent = s.prepareSave();
      const reopened = await reopen(s.archive);
      s.layoutSaved(sent);
      return reopened.getManifest().id;
    }

    it('is new after a track edit', async () => {
      const s = await session({ tool: 'track' });
      await s.delete(s.rightClick({ x: 500, y: 100 }, SCALE)!);
      expect(s.tracks).toHaveLength(ROWS.length - 1);

      const id = await savedId(s);

      expect(id).not.toBe('archive');
      expect(s.newArchive).toBe(true);
    });

    it('is new after a moved calibration point', async () => {
      const s = await session();
      expect(await drag(s, [{ x: 0, y: 0 }, { x: 0, y: 20 }])).toBe(true);

      expect(await savedId(s)).not.toBe('archive');
    });

    it('is new after a changed scale', async () => {
      const s = await session();
      await s.editLayout({ scale: 'HO' });

      expect(await savedId(s)).not.toBe('archive');
    });

    it('stays after a moved sensor', async () => {
      const s = await session({ tool: 'sensor' });
      await clicks(s, { x: 600, y: 400 });
      expect(await savedId(s)).toBe('archive');

      expect(await drag(s, [{ x: 600, y: 400 }, { x: 900, y: 400 }])).toBe(true);
      expect(sensors(s)[0].x).not.toBe(600);

      expect(await savedId(s)).toBe('archive');
      expect(s.newArchive).toBe(false);
    });

    it('stays after a changed name or description', async () => {
      const s = await session();
      await s.editLayout({ description: 'The yard' });
      await s.editLayout({ name: 'Riverton' });

      expect(await savedId(s)).toBe('archive');
      expect(s.newArchive).toBe(false);
    });

    it('is minted once for two layout edits in one save', async () => {
      const s = await session({ tool: 'track' });
      await s.delete(s.rightClick({ x: 500, y: 100 }, SCALE)!);
      s.selectTool('calibration');
      await drag(s, [{ x: 0, y: 0 }, { x: 0, y: 20 }]);

      const sent = s.prepareSave();
      expect(s.prepareSave()).toEqual(sent);
      const reopened = await reopen(s.archive);
      s.layoutSaved(sent);

      expect(reopened.getManifest().id).toBe(sent.id);
      expect(await savedId(s)).toBe(sent.id);
    });

    it('is minted again for a layout edit after a save under the new id', async () => {
      const s = await session();
      await s.editLayout({ scale: 'HO' });
      const first = await savedId(s);

      await s.editLayout({ scale: 'O' });

      expect(await savedId(s)).not.toBe(first);
    });

    it('tells the listeners of each save that made an id, and of no other', async () => {
      const s = await session();
      let told = 0;
      s.subscribe(() => told++);
      const save = () => s.layoutSaved(s.prepareSave());

      for (const scale of ['HO', 'O'] as const) {
        await s.editLayout({ scale });
        told = 0;
        save();
        expect(told).toBe(1);
      }
      told = 0;
      save();
      expect(told).toBe(0);
    });

    it('keeps the id a save that failed minted, for the next save', async () => {
      const s = await session();
      await s.editLayout({ scale: 'HO' });
      const minted = s.prepareSave().id;

      expect(await savedId(s)).toBe(minted);
    });

    it('is not minted on the save that creates a fresh archive', async () => {
      const archive = await archiveOf({ manifest: manifest('frame1.jpg', false), images: ['frame1.jpg'] });
      const s = new EditSession(archive, { saved: false });
      await s.setCameraHeight(1200);

      const sent = s.prepareSave();
      s.layoutSaved(sent);

      expect(sent.id).toBe('archive');
      expect(s.newArchive).toBe(false);
    });

    it('stays after a track edit on a corpus archive (#463)', async () => {
      const s = await session({ tool: 'track', corpus: true });
      await s.delete(s.rightClick({ x: 500, y: 100 }, SCALE)!);
      expect(s.tracks).toHaveLength(ROWS.length - 1);

      expect(await savedId(s)).toBe('archive');
      expect(s.newArchive).toBe(false);
    });

    it('is new from the start on an archive a new reference image started (#461)', async () => {
      const archive = await archiveOf({ manifest: manifest('frame1.jpg', false), images: ['frame1.jpg'] });
      const s = new EditSession(archive, { newArchive: true });

      expect(s.newArchive).toBe(true);
      expect(await savedId(s)).toBe('archive');
    });

    it('tells the listeners when the archive is new', async () => {
      const s = await session();
      await s.editLayout({ scale: 'HO' });
      const listener = vi.fn();
      s.subscribe(listener);

      await savedId(s);

      expect(listener).toHaveBeenCalledOnce();
    });
  });

  describe('listeners', () => {
    it('hear every change, and stop when unsubscribed', async () => {
      const s = await session({ images: ['frame1.jpg', 'images/img2.jpg'] });
      const listener = vi.fn();
      const stop = s.subscribe(listener);

      s.setView('label');
      s.selectImage('images/img2.jpg');
      await clicks(s, { x: 100, y: 100 });
      await clicks(s, { x: 400, y: 100 });
      s.endChain();
      const d = s.beginDrag({ x: 400, y: 100 }, SCALE)!;
      d.move({ x: 420, y: 100 });
      await d.end();

      expect(listener).toHaveBeenCalledTimes(7);
      expect(listener).toHaveBeenCalledWith(null);

      stop();
      s.setView('setup');
      expect(listener).toHaveBeenCalledTimes(7);
    });
  });
});
describe('EditSession track tool (#284, #298)', () => {
  /** The true centerline point `s` gauges along `pieces`, at this session's DPT. */
  function trueAt(s: EditSession, pieces: readonly Piece[], gauges: number): Point {
    const k = getDPT(s.archive.getManifest())! / G;
    const p = along(pieces, gauges);
    return { x: p.x * k, y: p.y * k };
  }

  function line(s: EditSession, index = 0): Track {
    return s.archive.getManifest().layout.tracks![index];
  }

  it('writes the clicks and the nodes of their line along a straight, one layout entry per click', async () => {
    const s = await session({ tool: 'track', rows: false });
    const pieces = [{ straight: 20 }];
    const at = laidAlong(pieces, dptOf(s));

    await clicks(s, at[0]);
    expect(s.history.size).toBe(0);
    for (const [i, p] of at.slice(1).entries()) {
      await clicks(s, p);
      expect(s.history.size).toBe(i + 1);
      expect(line(s).clicks).toEqual(at.slice(0, i + 2));
    }
    expect(s.history.undoLabel).toBe('extend track');

    const nodes = line(s).nodes;
    expect(nodes).toEqual(nodesOf(s, at));
    expect(nodes[0]).toMatchObject(at[0]);
    expect(nodes[nodes.length - 1]).toMatchObject({ x: expect.closeTo(at[2].x, 6), y: expect.closeTo(at[2].y, 6) });
    const end = trueAt(s, pieces, 20);
    for (const n of nodes) {
      // Within a pixel of the true straight: the clicks are whole pixels.
      const across = (n.x - end.x) * Math.sin(0.3) - (n.y - end.y) * Math.cos(0.3);
      expect(Math.abs(across)).toBeLessThan(1);
      expect(n.heading).toBeCloseTo(0.3, 2);
    }
  });

  it('writes the nodes of the line of its clicks along an arc, and adds no entry on finishing', async () => {
    const s = await session({ tool: 'track', rows: false });
    const at = laidAlong([{ radius: 30, turn: 120 }], dptOf(s));
    await clicks(s, ...at);

    const nodes = line(s).nodes;
    expect(nodes).toEqual(nodesOf(s, at));

    const entries = s.history.size;
    s.endChain();
    expect(trackChain(s)).toBeNull();
    expect(s.history.size).toBe(entries);
    expect(line(s).nodes).toEqual(nodes);
  });

  it('takes undo click by click while tracing, and draws the line as it was', async () => {
    const s = await session({ tool: 'track', rows: false });
    const at = laidAlong([{ straight: 20 }, { radius: 30, turn: 90 }, { straight: 20 }], dptOf(s));
    const after: { line: Track; trace: unknown }[] = [];
    for (const p of at) {
      await clicks(s, p);
      const chain = s.chain;
      if (chain?.tool !== 'track') throw new Error('no track chain');
      if (chain.line !== null) after.push(structuredClone({ line: line(s), trace: chain.trace }));
    }
    for (let n = after.length - 2; n >= 0; n--) {
      await s.undo();
      const chain = s.chain;
      expect(chain?.tool === 'track' && structuredClone({ line: line(s), trace: chain.trace })).toEqual(after[n]);
    }
    await s.undo();
    expect(trackChain(s)).toEqual({ line: null, clicks: [at[0]] });
    expect(s.tracks).toEqual([]);
    await s.undo();
    expect(trackChain(s)).toBeNull();
    expect(s.history.canUndo).toBe(false);
  });

  it('ends the chain on redo, then redoes', async () => {
    const s = await session({ tool: 'track', rows: false });
    const at = laidAlong([{ straight: 20 }], dptOf(s));
    await clicks(s, ...at);
    await s.undo();
    expect(trackChain(s)?.clicks).toEqual(at.slice(0, -1));
    await s.redo();
    expect(trackChain(s)).toBeNull();
    expect(line(s).clicks).toEqual(at);
  });

  it('ignores a click within the grab radius of the last click, scaled to the screen', async () => {
    const s = await session({ tool: 'track', rows: false });
    await clicks(s, { x: 100, y: 100 }, { x: 300, y: 100 });
    expect(await s.click({ x: 310, y: 100 }, SCALE)).toEqual({ kind: 'none' });
    expect(s.history.size).toBe(1);
    expect(line(s).clicks).toHaveLength(2);
    await s.click({ x: 310, y: 100 }, 0.5);
    expect(line(s).clicks).toHaveLength(3);
  });

  it('refuses a click behind its last click: writes nothing, keeps the chain and says why', async () => {
    const s = await session({ tool: 'track', rows: false });
    const at = laidAlong([{ straight: 20 }], dptOf(s));
    const [first, last] = [at[0], at[at.length - 1]];
    const between = { x: Math.round((first.x + last.x) / 2), y: Math.round((first.y + last.y) / 2) };
    await clicks(s, first, last);

    expect(await s.click(between, SCALE)).toEqual({ kind: 'none' });
    expect(s.refusal).toBe('behind');
    expect(line(s).clicks).toEqual([first, last]);
    expect(s.history.size).toBe(1);
    expect(trackChain(s)?.clicks).toEqual([first, last]);
  });

  it('refuses a click that needs an arc tighter than the minimum: writes nothing, keeps the chain and says why', async () => {
    const s = await session({ tool: 'track', rows: false });
    const dpt = getDPT(s.archive.getManifest())!;
    await clicks(s, { x: 100, y: 100 }, { x: 100 + Math.round(10 * dpt), y: 100 });
    // Ahead of the straight, at a right angle to it within 11 G: a radius of 7.5 G.
    const tight = { x: 100 + Math.round(11 * dpt), y: 100 + Math.round(10 * dpt) };
    expect(await s.click(tight, SCALE)).toEqual({ kind: 'none' });
    expect(s.refusal).toBe('tight');
    expect(line(s).clicks).toHaveLength(2);
    expect(s.history.size).toBe(1);
    expect(trackChain(s)?.clicks).toHaveLength(2);
  });

  it('saves a valid line mid-trace, and loads it as written with no refit', async () => {
    const s = await session({ tool: 'track', rows: false });
    await clicks(s, ...laidAlong([{ straight: 10 }, { radius: 30, turn: 45 }], dptOf(s)));
    const written = structuredClone(line(s));
    // Nodes no fit of these clicks would give: what is stored is what loads.
    s.archive.getManifest().layout.tracks![0] = {
      ...written,
      nodes: [written.nodes[0], { x: 1, y: 2, heading: 3 }],
    };

    const reopened = new EditSession(await reopen(s.archive));

    expect(reopened.tracks).toEqual([{ ...written, nodes: [written.nodes[0], { x: 1, y: 2, heading: 3 }] }]);
    expect(trackChain(s)).not.toBeNull();
  });

  it('opens a file with straight marks and saves them kept beside a line traced after', async () => {
    const s = await session({ rows: false });
    const marked = {
      nodes: [
        { x: 100, y: 100, heading: 0 },
        { x: 900, y: 100, heading: 0 },
      ],
      clicks: [{ x: 100, y: 100, straight: true }, { x: 500, y: 100 }, { x: 900, y: 100 }],
    };
    s.archive.getManifest().layout.tracks = [structuredClone(marked)];
    const opened = new EditSession(await reopen(s.archive));
    opened.selectTool('track');

    await clicks(opened, { x: 100, y: 600 }, { x: 300, y: 600 });
    opened.endChain();
    const saved = await reopen(opened.archive);

    expect(saved.getManifest().layout.tracks).toHaveLength(2);
    expect(saved.getManifest().layout.tracks![0]).toEqual(marked);
  });

  it('refuses a layout holding centerlines', async () => {
    const m = manifest('frame1.jpg', true, false);
    const old = { ...m, layout: { ...m.layout, centerlines: structuredClone([...ROWS]) } };
    expect(() => new R49Archive(memoryFiles()).setManifest(old as ManifestData)).toThrow(
      expect.objectContaining({ rule: 'manifest/unknown-key' }),
    );
  });

  it('is gated on DPT', async () => {
    const s = await session({ calibrated: false, rows: false });
    s.selectTool('track');
    expect(s.tool).toBe('calibration');
    await clicks(s, { x: 10, y: 10 });
    expect(trackChain(s)).toBeNull();
  });

  it('starts a trace on a sensor rather than opening its name', async () => {
    const s = await session({ tool: 'track', rows: false });
    sensors(s).push({ id: 'S1abcdefghi', x: 100, y: 100 });
    expect(await s.click({ x: 100, y: 100 }, SCALE)).toEqual({ kind: 'none' });
    expect(trackChain(s)).toEqual({ line: null, clicks: [{ x: 100, y: 100 }] });
  });

  it('writes a second line beside the first', async () => {
    const s = await session({ tool: 'track', rows: false });
    await clicks(s, { x: 100, y: 100 }, { x: 300, y: 100 });
    s.endChain();
    await clicks(s, { x: 100, y: 500 }, { x: 300, y: 500 });
    expect(trackChain(s)?.line).toBe(1);
    expect(s.tracks.map(t => t.clicks![0].y)).toEqual([100, 500]);
  });

  it('writes nothing for a trace that never got past its start', async () => {
    const s = await session({ tool: 'track', rows: false });
    await clicks(s, { x: 100, y: 100 });
    s.endChain();
    expect(s.tracks).toHaveLength(0);
    expect('tracks' in s.archive.getManifest().layout).toBe(false);
  });

  it('starts the line again after undoing back to the start', async () => {
    const s = await session({ tool: 'track', rows: false });
    await clicks(s, { x: 100, y: 100 }, { x: 300, y: 100 });
    await s.undo();
    await clicks(s, { x: 100, y: 300 });
    expect(s.tracks).toHaveLength(1);
    expect(line(s).clicks).toEqual([
      { x: 100, y: 100 },
      { x: 100, y: 300 },
    ]);
  });

  it('ends a trace on right-click, opening no menu', async () => {
    const s = await session({ tool: 'track', rows: false });
    await clicks(s, { x: 100, y: 100 }, { x: 300, y: 100 });
    expect(s.rightClick({ x: 300, y: 100 }, SCALE)).toBeNull();
    expect(trackChain(s)).toBeNull();
    expect(s.tracks).toHaveLength(1);
  });

  it('ends a trace on a tool change, keeping the line', async () => {
    const s = await session({ tool: 'track', rows: false });
    await clicks(s, { x: 100, y: 100 }, { x: 300, y: 100 });
    s.selectTool('ruler');
    expect(trackChain(s)).toBeNull();
    expect(s.tracks).toHaveLength(1);
  });

  it('keeps a trace across an image change', async () => {
    const s = await session({ images: ['a.jpg', 'images/b.jpg'], tool: 'track', rows: false });
    await clicks(s, { x: 100, y: 100 }, { x: 300, y: 100 });
    s.selectImage('images/b.jpg');
    expect(trackChain(s)?.clicks).toHaveLength(2);
  });

  it('grabs nothing while a trace is live, so a sensor on the track stays put', async () => {
    const s = await session({ tool: 'track', rows: false });
    sensors(s).push({ id: 'S1abcdefghi', x: 300, y: 100 });
    await clicks(s, { x: 100, y: 100 });
    expect(s.beginDrag({ x: 300, y: 100 }, SCALE)).toBeNull();
    s.endChain();
    expect(s.beginDrag({ x: 300, y: 100 }, SCALE)).not.toBeNull();
  });

  it('ends a chain on redo, then redoes an entry of another tool', async () => {
    const s = await session({ tool: 'sensor' });
    await clicks(s, { x: 50, y: 100 });
    await s.undo();
    s.selectTool('track');
    await clicks(s, { x: 100, y: 1000 });
    expect(trackChain(s)).not.toBeNull();
    await s.redo();
    expect(trackChain(s)).toBeNull();
    expect(sensors(s)).toHaveLength(1);
  });

  it('ends a chain when DPT stops resolving', async () => {
    const s = await session({ tool: 'track', rows: false });
    await clicks(s, { x: 100, y: 100 }, { x: 300, y: 100 });
    await s.delete({ kind: 'calibration', index: 0, px: { x: 0, y: 0 } });
    expect(s.tool).toBe('calibration');
    expect(trackChain(s)).toBeNull();
    expect(s.tracks).toHaveLength(1);
  });
});

describe('EditSession track lines without clicks (#284, #298, #302)', () => {
  /** A calibrated session with the track tool and one straight line of three nodes, no clicks. */
  async function withLine(): Promise<EditSession> {
    const s = await session({ tool: 'track', rows: false });
    s.archive.getManifest().layout.tracks = [
      {
        nodes: [
          { x: 100, y: 100, heading: 0 },
          { x: 300, y: 100, heading: 0 },
          { x: 500, y: 100, heading: 0 },
        ],
      },
    ];
    return s;
  }

  it('does nothing for a click on the line or on its nodes', async () => {
    const s = await withLine();
    await clicks(s, { x: 200, y: 104 }, { x: 300, y: 100 }, { x: 500, y: 100 });
    expect(trackChain(s)).toBeNull();
    expect(s.history.canUndo).toBe(false);
  });

  it('grabs no node', async () => {
    const s = await withLine();
    expect(s.beginDrag({ x: 300, y: 100 }, SCALE)).toBeNull();
  });

  it('names the line as the subject of a right-click, on a node too', async () => {
    const s = await withLine();
    for (const at of [{ x: 200, y: 104 }, { x: 300, y: 100 }]) {
      expect(s.rightClick(at, SCALE)).toEqual({ kind: 'track', line: 0, px: { x: 100, y: 100 } });
    }
  });

  it('deletes a whole line', async () => {
    const s = await withLine();
    await s.delete({ kind: 'track', line: 0, px: { x: 100, y: 100 } });
    expect(s.tracks).toHaveLength(0);
    expect(s.history.undoLabel).toBe('delete track');
  });

  it('lands a sensor', async () => {
    const s = await withLine();
    s.selectTool('sensor');
    await clicks(s, { x: 250, y: 130 });
    expect(sensors(s)).toMatchObject([{ x: 250, y: 100 }]);
  });

  it('leaves track alone under another tool', async () => {
    const s = await withLine();
    s.selectTool('sensor');
    await clicks(s, { x: 200, y: 100 });
    expect(s.tracks[0].nodes.map(n => n.x)).toEqual([100, 300, 500]);
    expect(sensors(s)).toHaveLength(1);
  });
});


/** Expects `nodes` to be the nodes of the line of `at`. */
function expectFitOf(s: EditSession, nodes: readonly Track['nodes'][number][], at: readonly Click[]) {
  expect(nodes).toEqual(nodesOf(s, at));
}

describe('EditSession finished track lines (#302)', () => {
  function line(s: EditSession, index = 0): Track {
    return s.archive.getManifest().layout.tracks![index];
  }

  const fitOf = nodesOf;

  /** A traced and finished line along a straight and an arc, and its clicks. */
  async function finished(): Promise<{ s: EditSession; at: Point[] }> {
    const s = await session({ tool: 'track', rows: false });
    const at = laidAlong([{ straight: 20 }, { radius: 30, turn: 60 }], dptOf(s));
    await clicks(s, ...at);
    s.endChain();
    return { s, at };
  }

  it('refits the whole line when a click is dragged, as one entry on release', async () => {
    const { s, at } = await finished();
    const entries = s.history.size;
    const from = at[3];
    const to = { x: from.x + 3, y: from.y - 10 };

    const d = s.beginDrag(from, SCALE)!;
    expect(d).not.toBeNull();
    d.move({ x: from.x + 1, y: from.y - 5 });
    d.move(to);
    expect(s.history.size).toBe(entries);
    await d.end();

    const moved = at.map((p, i) => (i === 3 ? to : p));
    expect(s.history.size).toBe(entries + 1);
    expect(s.history.undoLabel).toBe('move click');
    expect(line(s).clicks).toEqual(moved);
    expect(line(s).nodes).toEqual(fitOf(s, moved));
    expect(trackChain(s)).toBeNull();
  });
  it('keeps a trace still at its first click when a click of another line is pressed, and extends it there', async () => {
    const { s, at } = await finished();
    const start = { x: at[3].x - 400, y: at[3].y + 300 };
    await clicks(s, start);
    expect(trackChain(s)).toEqual({ line: null, clicks: [start] });

    expect(s.beginDrag(at[3], SCALE)).toBeNull();
    expect(trackChain(s)).toEqual({ line: null, clicks: [start] });
    await clicks(s, at[3]);

    expect(s.tracks).toHaveLength(2);
    expect(line(s, 1).clicks).toEqual([start, at[3]]);
    expect(line(s, 0).clicks).toEqual(at);
  });

  it('names a click as the subject of a right-click, and the line between clicks', async () => {
    const { s, at } = await finished();
    expect(s.rightClick(at[3], SCALE)).toEqual({ kind: 'track-click', line: 0, index: 3, px: at[3] });
    const between = { x: Math.round((at[1].x + at[2].x) / 2), y: Math.round((at[1].y + at[2].y) / 2) };
    expect(s.rightClick(between, SCALE)).toMatchObject({ kind: 'track', line: 0 });
  });

  it('deletes a click and refits the whole line, as one entry', async () => {
    const { s, at } = await finished();
    const entries = s.history.size;
    await s.delete({ kind: 'track-click', line: 0, index: 3, px: at[3] });
    const left = at.filter((_, i) => i !== 3);
    expect(s.history.size).toBe(entries + 1);
    expect(s.history.undoLabel).toBe('delete click');
    expect(line(s).clicks).toEqual(left);
    expect(line(s).nodes).toEqual(fitOf(s, left));
  });

  it('does nothing for a delete of a click that has moved since the menu opened', async () => {
    const { s, at } = await finished();
    const entries = s.history.size;
    await s.delete({ kind: 'track-click', line: 0, index: 3, px: at[4] });
    expect(s.history.size).toBe(entries);
  });

  it('deletes the line with one of its last two clicks', async () => {
    const s = await session({ tool: 'track', rows: false });
    await clicks(s, { x: 100, y: 100 }, { x: 400, y: 100 });
    s.endChain();
    await s.delete({ kind: 'track-click', line: 0, index: 1, px: { x: 400, y: 100 } });
    expect(s.tracks).toHaveLength(0);
    expect(s.history.undoLabel).toBe('delete track');
  });
  it('does nothing for a click on a click between the ends', async () => {
    const { s, at } = await finished();
    const entries = s.history.size;
    await clicks(s, at[3]);
    expect(trackChain(s)).toBeNull();
    expect(s.history.size).toBe(entries);
  });
  it('continues the line from its last click, appending', async () => {
    const { s, at } = await finished();
    // On along the line's end heading, 0.3 rad plus 60°.
    const end = at[at.length - 1];
    const next = [1, 2].map(k => ({
      x: Math.round(end.x + k * 150 * Math.cos(0.3 + Math.PI / 3)),
      y: Math.round(end.y + k * 150 * Math.sin(0.3 + Math.PI / 3)),
    }));
    const entries = s.history.size;

    await clicks(s, at[at.length - 1]);
    expect(trackChain(s)).toEqual({ line: 0, clicks: at });
    expect(s.history.size).toBe(entries);
    await clicks(s, ...next);

    expect(s.history.size).toBe(entries + next.length);
    expect(s.history.undoLabel).toBe('extend track');
    expect(s.tracks).toHaveLength(1);
    expect(line(s).clicks).toEqual([...at, ...next]);
    expectFitOf(s, line(s).nodes, [...at, ...next]);
  });

  it('continues the line from its first click, giving the line of the clicks in stored order', async () => {
    const { s, at } = await finished();
    // Back along the line's start heading, 0.3 rad.
    const before = [1, 2].map(k => ({
      x: Math.round(at[0].x - k * 300 * Math.cos(0.3)),
      y: Math.round(at[0].y - k * 300 * Math.sin(0.3)),
    }));

    await clicks(s, at[0]);
    // Drawn in the order traced, from the line's last click to its first.
    expect(trackChain(s)).toEqual({ line: 0, clicks: [...at].reverse() });
    expect(s.chain?.end).toEqual(at[0]);
    await clicks(s, ...before);

    const stored = [...[...before].reverse(), ...at];
    expect(trackChain(s)?.clicks).toEqual([...stored].reverse());
    expect(line(s).clicks).toEqual(stored);
    expect(line(s).nodes).toEqual(fitOf(s, stored));
    expect(s.chain?.end).toEqual(before[1]);
    expect(s.history.undoLabel).toBe('extend track');
  });

  it('ends a continued chain on undo at its start, undoing nothing', async () => {
    const { s, at } = await finished();
    const entries = s.history.size;
    await clicks(s, at[0], { x: Math.round(at[0].x - 300 * Math.cos(0.3)), y: Math.round(at[0].y - 300 * Math.sin(0.3)) });
    expect(line(s).clicks).toHaveLength(at.length + 1);
    await s.undo();
    expect(trackChain(s)).toEqual({ line: 0, clicks: [...at].reverse() });
    await s.undo();
    expect(trackChain(s)).toBeNull();
    expect(s.history.size).toBe(entries + 1);
    expect(line(s).clicks).toEqual(at);
  });
  it('refits a loaded line everywhere the first time one of its clicks is touched', async () => {
    const { s, at } = await finished();
    // Stored nodes no fit of these clicks gives: an older fit, or a hand edit.
    const stale = line(s).nodes.map(n => ({ ...n, y: n.y + 30 }));
    s.archive.getManifest().layout.tracks![0] = { nodes: stale, clicks: at };
    const reopened = new EditSession(await reopen(s.archive));
    reopened.selectTool('track');
    expect(reopened.tracks[0].nodes).toEqual(stale);

    const to = { x: at[3].x, y: at[3].y + 2 };
    expect(await drag(reopened, [at[3], to])).toBe(true);

    const moved = at.map((p, i) => (i === 3 ? to : p));
    expect(reopened.tracks[0].nodes).toEqual(fitOf(reopened, moved));
    expect(reopened.tracks[0].nodes.every((n, i) => n.y !== stale[i]?.y)).toBe(true);
  });

  it('leaves sensors and car ends where they are when the line refits', async () => {
    const { s, at } = await finished();
    const sensor = { id: 'S1abcdefghi', x: at[2].x, y: at[2].y + 3 };
    sensors(s).push({ ...sensor });
    const car = seedCar(s, { p0: { x: at[3].x, y: at[3].y }, p1: { x: at[5].x, y: at[5].y } });
    const nodes = line(s).nodes;

    expect(await drag(s, [at[4], { x: at[4].x + 3, y: at[4].y + 10 }])).toBe(true);

    expect(line(s).nodes).not.toEqual(nodes);
    expect(sensors(s)).toEqual([sensor]);
    expect(cars(s)).toEqual([car]);
  });

  it('grabs a click rather than a sensor on it', async () => {
    const { s, at } = await finished();
    sensors(s).push({ id: 'S1abcdefghi', x: at[3].x, y: at[3].y });
    expect(await drag(s, [at[3], { x: at[3].x, y: at[3].y + 20 }])).toBe(true);
    expect(sensors(s)[0]).toMatchObject({ x: at[3].x, y: at[3].y });
    expect(line(s).clicks![3]).toEqual({ x: at[3].x, y: at[3].y + 20 });
  });

  it('puts a dragged click back and writes nothing when the drag is cancelled', async () => {
    const { s, at } = await finished();
    const before = structuredClone(line(s));
    const entries = s.history.size;
    const d = s.beginDrag(at[3], SCALE)!;
    d.move({ x: at[3].x, y: at[3].y + 40 });
    await d.cancel();
    expect(line(s)).toEqual(before);
    expect(s.history.size).toBe(entries);
  });

  it('leaves the clicks alone under another tool', async () => {
    const { s, at } = await finished();
    s.selectTool('sensor');
    expect(s.rightClick(at[3], SCALE)).toBeNull();
    expect(await drag(s, [at[3], { x: at[3].x, y: at[3].y + 20 }])).toBe(false);
  });
});

describe('EditSession straight marks through edits (#319)', () => {
  function line(s: EditSession): Track {
    return s.archive.getManifest().layout.tracks![0];
  }

  /** Each stored click's mark: whether the gap from it to the next is straight. */
  function marks(s: EditSession): boolean[] {
    return line(s).clicks!.map(p => p.straight === true);
  }

  /** A finished line of six clicks along y = 100 whose gaps from the second and third clicks are marked straight. */
  async function marked(): Promise<EditSession> {
    const s = await session({ tool: 'track', rows: false });
    const at: Click[] = [100, 300, 500, 700, 900, 1100].map(x => ({ x, y: 100 }));
    at[1] = { ...at[1], straight: true };
    at[2] = { ...at[2], straight: true };
    s.archive.getManifest().layout.tracks = [{ nodes: nodesOf(s, at), clicks: at }];
    return s;
  }

  it('keeps every mark when a click is dragged, the dragged click\'s own too', async () => {
    const s = await marked();
    expect(await drag(s, [{ x: 500, y: 100 }, { x: 500, y: 104 }])).toBe(true);
    expect(line(s).clicks![2]).toEqual({ x: 500, y: 104, straight: true });
    expect(marks(s)).toEqual([false, true, true, false, false, false]);
    expect(await drag(s, [{ x: 900, y: 100 }, { x: 900, y: 104 }])).toBe(true);
    expect(marks(s)).toEqual([false, true, true, false, false, false]);
  });

  it('merges the two gaps of a click deleted from its menu into one, straight only if both were, as one entry', async () => {
    const cases: [number, boolean[]][] = [
      [2, [false, true, false, false, false]],
      [3, [false, true, false, false, false]],
      [1, [false, true, false, false, false]],
      [0, [true, true, false, false, false]],
      [5, [false, true, true, false, false]],
    ];
    for (const [index, expected] of cases) {
      const s = await marked();
      const px = line(s).clicks![index];
      const entries = s.history.size;
      await s.delete(s.rightClick({ x: px.x, y: px.y }, SCALE)!);
      expect(marks(s), `delete click ${index}`).toEqual(expected);
      expect(s.history.size).toBe(entries + 1);
      expect(s.history.undoLabel).toBe('delete click');
      expect(line(s).nodes).toEqual(nodesOf(s, line(s).clicks!));
    }
  });

  it('marks both gaps straight when a click is inserted into a straight gap, and neither into a free one (#321)', async () => {
    const s = await marked();
    const entries = s.history.size;
    await clicks(s, { x: 400, y: 103 });
    expect(line(s).clicks![2]).toEqual({ x: 400, y: 103, straight: true });
    expect(marks(s)).toEqual([false, true, true, true, false, false, false]);
    expect(s.history.size).toBe(entries + 1);
    expect(s.history.undoLabel).toBe('insert click');

    await clicks(s, { x: 1000, y: 97 });
    expect(line(s).clicks![6]).toEqual({ x: 1000, y: 97 });
    expect(marks(s)).toEqual([false, true, true, true, false, false, false, false]);
  });

  it('names the gap under a right-click and its mark, on a line with clicks (#322)', async () => {
    const s = await marked();
    const px = { x: line(s).nodes[0].x, y: line(s).nodes[0].y };
    expect(s.rightClick({ x: 200, y: 101 }, SCALE)).toEqual({
      kind: 'track',
      line: 0,
      px,
      gap: { index: 0, straight: false },
    });
    expect(s.rightClick({ x: 600, y: 99 }, SCALE)).toEqual({
      kind: 'track',
      line: 0,
      px,
      gap: { index: 2, straight: true },
    });
  });

  it('makes a free gap straight and a straight gap free, one entry each (#322)', async () => {
    const s = await marked();
    const entries = s.history.size;
    await s.markGap(s.rightClick({ x: 800, y: 100 }, SCALE) as MenuSubject & { kind: 'track' }, true);
    expect(marks(s)).toEqual([false, true, true, true, false, false]);
    expect(line(s).nodes).toEqual(nodesOf(s, line(s).clicks!));
    expect(s.history.size).toBe(entries + 1);
    expect(s.history.undoLabel).toBe('make straight');

    await s.markGap(s.rightClick({ x: 400, y: 100 }, SCALE) as MenuSubject & { kind: 'track' }, false);
    expect(marks(s)).toEqual([false, false, true, true, false, false]);
    expect(line(s).nodes).toEqual(nodesOf(s, line(s).clicks!));
    expect(s.history.size).toBe(entries + 2);
    expect(s.history.undoLabel).toBe('make free');

    await s.undo();
    expect(marks(s)).toEqual([false, true, true, true, false, false]);
    await s.undo();
    expect(marks(s)).toEqual([false, true, true, false, false, false]);
  });

  it('refuses a mark change whose line the rule refuses, and writes nothing (#322)', async () => {
    const s = await session({ tool: 'track', rows: false });
    // Along a curve of radius 20 G: the first three clicks are within the tolerance of a straight, the first four are not.
    const at: Click[] = [
      { x: 100, y: 170, straight: true },
      { x: 300, y: 125, straight: true },
      { x: 500, y: 103 },
      { x: 700, y: 103 },
      { x: 900, y: 125 },
      { x: 1100, y: 170 },
    ];
    s.archive.getManifest().layout.tracks = [{ nodes: nodesOf(s, at), clicks: at }];
    const before = structuredClone(line(s));
    const entries = s.history.size;

    await s.markGap(s.rightClick({ x: 600, y: 101 }, SCALE) as MenuSubject & { kind: 'track' }, true);
    expect(s.refusal).toBe('off-straight');
    expect(line(s)).toEqual(before);
    expect(s.history.size).toBe(entries);
  });

  it('marks both gaps straight when a click is pressed into a straight gap and dragged, as one entry (#322)', async () => {
    const s = await marked();
    const entries = s.history.size;
    expect(await drag(s, [{ x: 600, y: 100 }, { x: 610, y: 102 }, { x: 620, y: 103 }])).toBe(true);
    expect(line(s).clicks![3]).toEqual({ x: 620, y: 103, straight: true });
    expect(marks(s)).toEqual([false, true, true, true, false, false, false]);
    expect(s.history.size).toBe(entries + 1);
    expect(s.history.undoLabel).toBe('insert click');
  });

  it('keeps the marks when the line goes on from its last click or its first, and through an edit while tracing', async () => {
    const s = await marked();
    await clicks(s, { x: 1100, y: 100 }, { x: 1300, y: 100 });
    expect(marks(s)).toEqual([false, true, true, false, false, false, false]);
    s.endChain();

    await clicks(s, { x: 100, y: 100 }, { x: -100, y: 100 });
    expect(line(s).clicks![0]).toEqual({ x: -100, y: 100 });
    expect(marks(s)).toEqual([false, false, true, true, false, false, false, false]);

    expect(await drag(s, [{ x: 300, y: 100 }, { x: 300, y: 104 }])).toBe(true);
    expect(trackChain(s)).not.toBeNull();
    expect(marks(s)).toEqual([false, false, true, true, false, false, false, false]);
    await s.delete(s.rightClick({ x: 500, y: 100 }, SCALE)!);
    expect(marks(s)).toEqual([false, false, true, false, false, false, false]);
  });
});

describe('EditSession track edits while tracing (#303)', () => {
  function line(s: EditSession): Track {
    return s.archive.getManifest().layout.tracks![0];
  }

  function traceOf(s: EditSession): Track {
    const chain = s.chain;
    if (chain?.tool !== 'track') throw new Error('no track chain');
    return structuredClone(chain.trace);
  }

  /** `p` moved `gauges` across the line its neighbours give, in whole pixels. */
  function across(s: EditSession, at: readonly Point[], i: number, gauges: number): Point {
    const k = getDPT(s.archive.getManifest())! / G;
    const p = offLine(at[i], at[i - 1], at[i + 1], gauges * k);
    return { x: Math.round(p.x), y: Math.round(p.y) };
  }

  const fitOf = nodesOf;

  /**
   * A live trace along five pieces, and the middle click of the second
   * straight: more than three gaps from the start, so the start and the
   * first gap are out of an edit's reach.
   */
  async function tracing(): Promise<{ s: EditSession; at: Point[]; onPart2: number }> {
    const s = await session({ tool: 'track', rows: false });
    const at = laidAlong(
      [
        { straight: 20 },
        { radius: 30, turn: 90 },
        { straight: 30 },
        { radius: 30, turn: -90 },
        { straight: 20 },
      ],
      dptOf(s)
    );
    await clicks(s, ...at);
    // Three clicks on the first straight, five on the arc, three on the second straight.
    return { s, at, onPart2: 9 };
  }

  it('builds the line again from the moved clicks when a click is dragged, as one entry on release', async () => {
    const { s, at, onPart2 } = await tracing();
    const before = traceOf(s);
    const entries = s.history.size;
    const to = across(s, at, onPart2, 0.2);

    const d = s.beginDrag(at[onPart2], SCALE)!;
    expect(d).not.toBeNull();
    d.move(to);
    expect(traceOf(s).clicks![onPart2]).toEqual(to);
    expect(s.history.size).toBe(entries);
    await d.end();

    const moved = at.map((p, i) => (i === onPart2 ? to : p));
    const after = traceOf(s);
    expect(after.clicks).toEqual(moved);
    expect(after.nodes).toEqual(fitOf(s, moved));
    // The straight before the edit stays; the edited straight moves.
    expect(after.nodes.slice(0, 2)).toEqual(before.nodes.slice(0, 2));
    expect(after.nodes).not.toEqual(before.nodes);
    expect(s.history.size).toBe(entries + 1);
    expect(s.history.undoLabel).toBe('move click');
    expect(line(s).clicks).toEqual(moved);
    expectFitOf(s, line(s).nodes, moved);
  });

  it('opens Delete click on a traced click, which builds the line again from the rest and keeps the chain', async () => {
    const { s, at, onPart2 } = await tracing();
    const before = traceOf(s);
    const entries = s.history.size;

    const subject = s.rightClick(at[onPart2], SCALE);
    expect(subject).toEqual({ kind: 'track-click', line: 0, index: onPart2, px: at[onPart2] });
    expect(trackChain(s)).not.toBeNull();
    await s.delete(subject!);

    const left = at.filter((_, i) => i !== onPart2);
    const after = traceOf(s);
    expect(after.clicks).toEqual(left);
    expect(after.nodes).toEqual(fitOf(s, left));
    expect(after.nodes.slice(0, 2)).toEqual(before.nodes.slice(0, 2));
    expect(s.history.size).toBe(entries + 1);
    expect(s.history.undoLabel).toBe('delete click');
    expect(line(s).clicks).toEqual(left);
    expectFitOf(s, line(s).nodes, left);
  });

  it('still ends the chain on a right-click off its clicks, or on its last click', async () => {
    const { s, at } = await tracing();
    const between = { x: Math.round((at[1].x + at[2].x) / 2), y: Math.round((at[1].y + at[2].y) / 2) };
    expect(s.rightClick(between, SCALE)).toBeNull();
    expect(trackChain(s)).toBeNull();
    await clicks(s, at[at.length - 1]);
    expect(trackChain(s)).not.toBeNull();
    expect(s.rightClick(at[at.length - 1], SCALE)).toBeNull();
    expect(trackChain(s)).toBeNull();
  });

  it('takes an edit back on undo, clicks and trace as they were, and goes on undoing clicks', async () => {
    const { s, at, onPart2 } = await tracing();
    const before = { line: structuredClone(line(s)), trace: traceOf(s) };
    expect(await drag(s, [at[onPart2], across(s, at, onPart2, 0.2)])).toBe(true);
    await s.delete(s.rightClick(at[onPart2 + 1], SCALE)!);

    await s.undo();
    await s.undo();
    expect({ line: line(s), trace: traceOf(s) }).toEqual(before);
    await s.undo();
    expect(traceOf(s).clicks).toEqual(at.slice(0, -1));
    expect(line(s).clicks).toEqual(at.slice(0, -1));
  });

  it('appends the next click after an edit, moving nothing near the start', async () => {
    const { s, at, onPart2 } = await tracing();
    await s.delete(s.rightClick(at[onPart2], SCALE)!);
    const left = at.filter((_, i) => i !== onPart2);
    const end = at[at.length - 1];
    // On along the last straight, heading 0.3 rad.
    const next = [1, 2, 3, 4].map(k => ({
      x: Math.round(end.x + k * 100 * Math.cos(0.3)),
      y: Math.round(end.y + k * 100 * Math.sin(0.3)),
    }));

    let shown = traceOf(s);
    for (const [k, p] of next.entries()) {
      await clicks(s, p);
      const now = traceOf(s);
      expect(now.clicks).toEqual([...left, ...next.slice(0, k + 1)]);
      expect(now.nodes.slice(0, 2)).toEqual(shown.nodes.slice(0, 2));
      shown = now;
    }
    expect(s.history.undoLabel).toBe('extend track');
    expect(line(s).clicks).toEqual([...left, ...next]);
  });

  it('undoes a delete on a line continued from its end, then ends the chain at its start', async () => {
    const { s, at } = await tracing();
    s.endChain();
    await clicks(s, at[at.length - 1]);
    const entries = s.history.size;
    await s.delete(s.rightClick(at[3], SCALE)!);
    expect(line(s).clicks).toHaveLength(at.length - 1);

    await s.undo();
    expect(line(s).clicks).toEqual(at);
    expect(trackChain(s)).toEqual({ line: 0, clicks: at });
    await s.undo();
    expect(trackChain(s)).toBeNull();
    expect(s.history.size).toBe(entries + 1);
  });

  it('deletes the line and ends the chain with one of its last two clicks', async () => {
    const s = await session({ tool: 'track', rows: false });
    await clicks(s, { x: 100, y: 100 }, { x: 400, y: 100 });
    await s.delete(s.rightClick({ x: 100, y: 100 }, SCALE)!);
    expect(s.tracks).toHaveLength(0);
    expect(trackChain(s)).toBeNull();
    expect(s.history.undoLabel).toBe('delete track');
  });

  it('puts a dragged click back and writes nothing when the drag is cancelled', async () => {
    const { s, at, onPart2 } = await tracing();
    const before = { line: structuredClone(line(s)), trace: traceOf(s) };
    const entries = s.history.size;
    const d = s.beginDrag(at[onPart2], SCALE)!;
    d.move(across(s, at, onPart2, 0.5));
    await d.cancel();
    expect({ line: line(s), trace: traceOf(s) }).toEqual(before);
    expect(s.history.size).toBe(entries);
    expect(trackChain(s)).not.toBeNull();
  });

  it('moves the stored click on a line continued from its first click', async () => {
    const s = await session({ tool: 'track', rows: false });
    const at = laidAlong([{ straight: 20 }, { radius: 30, turn: 60 }], dptOf(s));
    await clicks(s, ...at);
    s.endChain();
    await clicks(s, at[0]);
    const to = across(s, at, 3, 0.2);
    expect(await drag(s, [at[3], to])).toBe(true);

    const moved = at.map((p, i) => (i === 3 ? to : p));
    expect(line(s).clicks).toEqual(moved);
    // Drawn in the order traced.
    expect(trackChain(s)).toEqual({ line: 0, clicks: [...moved].reverse() });
  });
});

describe('EditSession track tool starts and refusals (#313, #319)', () => {
  function line(s: EditSession, index = 0): Track {
    return s.archive.getManifest().layout.tracks![index];
  }

  /** `p` moved `gauges` across the line its neighbours give, in whole pixels. */
  function across(s: EditSession, at: readonly Point[], i: number, gauges: number): Point {
    const k = getDPT(s.archive.getManifest())! / G;
    const p = offLine(at[i], at[i - 1], at[i + 1], gauges * k);
    return { x: Math.round(p.x), y: Math.round(p.y) };
  }

  /** A traced and finished line along a straight and an arc, and its clicks. */
  async function finished(): Promise<{ s: EditSession; at: Point[] }> {
    const s = await session({ tool: 'track', rows: false });
    const at = laidAlong([{ straight: 20 }, { radius: 30, turn: 60 }], dptOf(s));
    await clicks(s, ...at);
    s.endChain();
    return { s, at };
  }

  describe('starting a line', () => {
    it('starts no line within a gauge of a line, off its clicks, and starts one farther away', async () => {
      const { s, at } = await finished();

      // Half a gauge off the straight, at its second click: 45 px, past the grab radius.
      await clicks(s, across(s, at, 1, 0.5));
      expect(trackChain(s)).toBeNull();

      const far = across(s, at, 1, 1.5);
      await clicks(s, far);
      expect(trackChain(s)).toEqual({ line: null, clicks: [far] });
    });

    it('continues a finished line from either end, drawn at once', async () => {
      const { s, at } = await finished();
      const last = at[at.length - 1];
      const entries = s.history.size;

      await clicks(s, last);
      expect(s.chain?.end).toEqual(last);
      expect(pendingTrack(s)?.nodes.length).toBeGreaterThan(1);
      s.endChain();

      await clicks(s, at[0]);
      expect(s.chain?.end).toEqual(at[0]);
      expect(pendingTrack(s)?.nodes.length).toBeGreaterThan(1);
      expect(s.history.size).toBe(entries);
    });
  });

  describe('a refused click', () => {
    it('writes no entry, and the hint says why until the next click', async () => {
      const s = await session({ tool: 'track', rows: false });
      const dpt = getDPT(s.archive.getManifest())!;
      await clicks(s, { x: 100, y: 100 }, { x: 100 + Math.round(10 * dpt), y: 100 });
      expect(s.refusal).toBeNull();
      const heard: (Refusal | null)[] = [];
      s.subscribe(() => heard.push(s.refusal));

      // Ahead of the straight, at a right angle to it within 11 G: a radius of 7.5 G.
      await clicks(s, { x: 100 + Math.round(11 * dpt), y: 100 + Math.round(10 * dpt) });
      expect(s.refusal).toBe('tight');
      expect(heard).toEqual(['tight']);
      expect(s.history.size).toBe(1);
      expect(trackChain(s)?.clicks).toHaveLength(2);

      await clicks(s, { x: 100 + Math.round(20 * dpt), y: 100 });
      expect(s.refusal).toBeNull();
      expect(heard.at(-1)).toBeNull();
      expect(s.history.size).toBe(2);

      await s.undo();
      expect(trackChain(s)?.clicks).toHaveLength(2);
      expect(s.history.canUndo).toBe(true);
    });

    it('is over once the line is ended', async () => {
      const s = await session({ tool: 'track', rows: false });
      const dpt = getDPT(s.archive.getManifest())!;
      await clicks(s, { x: 100, y: 100 }, { x: 100 + Math.round(10 * dpt), y: 100 });
      await clicks(s, { x: 100 + Math.round(11 * dpt), y: 100 + Math.round(10 * dpt) });
      expect(s.refusal).toBe('tight');

      s.endChain();

      expect(s.refusal).toBeNull();
    });
  });

  describe('a refused edit', () => {
    const PIECES: readonly Piece[] = [{ straight: 20 }, { radius: 30, turn: 90 }, { straight: 20 }];
    it('leaves a dragged click of a finished line where it was, writes nothing, and the hint says why', async () => {
      const s = await session({ tool: 'track', rows: false });
      const at = laidAlong(PIECES, dptOf(s));
      await clicks(s, ...at);
      s.endChain();
      const before = structuredClone(line(s));
      const entries = s.history.size;

      expect(await drag(s, [at[3], tooTight(dptOf(s))])).toBe(true);

      expect(line(s)).toEqual(before);
      expect(s.history.size).toBe(entries);
      expect(s.refusal).toBe('tight');
    });

    it('leaves a dragged click of the line being traced where it was, and keeps the chain', async () => {
      const s = await session({ tool: 'track', rows: false });
      const at = laidAlong(PIECES, dptOf(s));
      await clicks(s, ...at);
      const before = { line: structuredClone(line(s)), trace: structuredClone(s.chain) };
      const entries = s.history.size;

      expect(await drag(s, [at[3], tooTight(dptOf(s))])).toBe(true);

      expect({ line: line(s), trace: s.chain }).toEqual(before);
      expect(s.history.size).toBe(entries);
      expect(s.refusal).toBe('tight');
    });

    it('keeps a click of a finished line whose delete is refused, writes nothing, and the hint says why', async () => {
      const s = await session({ tool: 'track', rows: false });
      const at = tightClicks(dptOf(s));
      await clicks(s, ...at);
      s.endChain();
      expect(line(s).clicks).toHaveLength(7);
      const before = structuredClone(line(s));
      const entries = s.history.size;

      await s.delete(s.rightClick(at[2], SCALE)!);

      expect(line(s)).toEqual(before);
      expect(s.history.size).toBe(entries);
      expect(s.refusal).toBe('tight');
    });

    it('keeps a click of the line being traced whose delete is refused, and the chain', async () => {
      const s = await session({ tool: 'track', rows: false });
      const at = tightClicks(dptOf(s));
      await clicks(s, ...at);
      const before = { line: structuredClone(line(s)), trace: structuredClone(s.chain) };
      const entries = s.history.size;

      await s.delete(s.rightClick(at[2], SCALE)!);

      expect({ line: line(s), trace: s.chain }).toEqual(before);
      expect(s.history.size).toBe(entries);
      expect(s.refusal).toBe('tight');
    });
  });

  describe('Delete line on a click', () => {
    it('deletes the line the click is on, as one entry undo restores', async () => {
      const { s, at } = await finished();
      await clicks(s, { x: 3000, y: 100 }, { x: 3500, y: 100 });
      s.endChain();
      const before = structuredClone(s.tracks);
      const entries = s.history.size;

      await s.deleteLine(s.rightClick(at[3], SCALE) as MenuSubject & { kind: 'track-click' });

      expect(s.tracks).toEqual([before[1]]);
      expect(s.history.size).toBe(entries + 1);
      expect(s.history.undoLabel).toBe('delete track');
      await s.undo();
      expect(s.tracks).toEqual(before);
    });

    it('deletes the line being traced and ends the chain', async () => {
      const s = await session({ tool: 'track', rows: false });
      const at = laidAlong([{ straight: 20 }, { radius: 30, turn: 60 }], dptOf(s));
      await clicks(s, ...at);

      await s.deleteLine(s.rightClick(at[3], SCALE) as MenuSubject & { kind: 'track-click' });

      expect(s.tracks).toHaveLength(0);
      expect(trackChain(s)).toBeNull();
      await clicks(s, at[0]);
      expect(trackChain(s)).toEqual({ line: null, clicks: [at[0]] });
    });

    it('does nothing for a click that has moved since the menu opened', async () => {
      const { s, at } = await finished();
      const entries = s.history.size;
      await s.deleteLine({ kind: 'track-click', line: 0, index: 3, px: at[4] });
      expect(s.tracks).toHaveLength(1);
      expect(s.history.size).toBe(entries);
    });
  });
});

describe('EditSession inserting and dragging clicks (#321)', () => {
  const PIECES: readonly Piece[] = [
    { straight: 20 },
    { radius: 30, turn: 90 },
    { straight: 30 },
    { radius: 30, turn: -90 },
    { straight: 20 },
  ];

  function line(s: EditSession, index = 0): Track {
    return s.archive.getManifest().layout.tracks![index];
  }

  /** A finished line of 18 clicks along `PIECES`. */
  async function finished(): Promise<{ s: EditSession; at: Point[] }> {
    const s = await session({ tool: 'track', rows: false });
    const at = laidAlong(PIECES, dptOf(s));
    await clicks(s, ...at);
    s.endChain();
    return { s, at };
  }

  /** A point on the true track halfway along gap `gap`, moved `px` pixels across it, in whole pixels. */
  function inGap(s: EditSession, gap: number, px = 0): Point {
    const k = dptOf(s) / G;
    const where = positionsAlong(PIECES);
    const s0 = (where[gap] + where[gap + 1]) / 2;
    const p = along(PIECES, s0);
    const q = along(PIECES, s0 + 0.01);
    const len = Math.hypot(q.x - p.x, q.y - p.y);
    return {
      x: Math.round(p.x * k - ((q.y - p.y) / len) * px),
      y: Math.round(p.y * k + ((q.x - p.x) / len) * px),
    };
  }

  /** The index of the node at `p`. */
  function nodeAt(nodes: Track['nodes'], p: Point): number {
    const i = nodes.findIndex(n => Math.hypot(n.x - p.x, n.y - p.y) < 1e-6);
    if (i < 0) throw new Error('no node at the click');
    return i;
  }

  /**
   * Expects the line to have changed only within three gaps on each side of
   * new click `j`: the nodes up to click j - 3 and from click j + 3 on are as
   * they were.
   */
  function expectOnlyNear(before: Track['nodes'], after: Track, j: number) {
    const clicks = after.clicks!;
    const head = nodeAt(after.nodes, clicks[j - 3]);
    expect(after.nodes.slice(0, head + 1)).toEqual(before.slice(0, head + 1));
    const from = nodeAt(after.nodes, clicks[j + 3]);
    const tail = after.nodes.slice(from);
    const was = before.slice(nodeAt(before, clicks[j + 3]));
    expect(tail).toHaveLength(was.length);
    tail.forEach((n, i) => {
      expect(n.x).toBeCloseTo(was[i].x, 6);
      expect(n.y).toBeCloseTo(was[i].y, 6);
    });
  }

  describe('a click on a line', () => {
    it('inserts a click at the pointer into the gap nearest it, as one entry, changing the line only nearby', async () => {
      const { s, at } = await finished();
      const before = structuredClone(line(s));
      const entries = s.history.size;
      const p = inGap(s, 8, 20);

      expect(await s.click(p, SCALE)).toEqual({ kind: 'none' });

      const inserted = [...at.slice(0, 9), p, ...at.slice(9)];
      expect(trackChain(s)).toBeNull();
      expect(s.history.size).toBe(entries + 1);
      expect(s.history.undoLabel).toBe('insert click');
      expect(line(s).clicks).toEqual(inserted);
      expect(line(s).nodes).toEqual(nodesOf(s, inserted));
      expectOnlyNear(before.nodes, line(s), 9);

      await s.undo();
      expect(line(s)).toEqual(before);
    });

    it('writes nothing for an insert the rule refuses, and the hint says why', async () => {
      const { s, at } = await finished();
      const before = structuredClone(line(s));
      const entries = s.history.size;
      // 20 px past the grab radius of the second click, half a gauge across: a turn tighter than 10 G.
      const p = { x: Math.round(at[1].x + 30 * Math.cos(0.3) - 45 * Math.sin(0.3)), y: Math.round(at[1].y + 30 * Math.sin(0.3) + 45 * Math.cos(0.3)) };

      await clicks(s, p);

      expect(line(s)).toEqual(before);
      expect(s.history.size).toBe(entries);
      expect(trackChain(s)).toBeNull();
      expect(s.refusal).toBe('tight');
    });
  });

  describe('a press and drag on a line', () => {
    it('inserts a click into the gap nearest the press and places it where the drag ends, as one entry', async () => {
      const { s, at } = await finished();
      const before = structuredClone(line(s));
      const entries = s.history.size;
      const press = inGap(s, 8, 20);
      const to = inGap(s, 8, -10);

      expect(await drag(s, [press, inGap(s, 8, 5), to])).toBe(true);

      const inserted = [...at.slice(0, 9), to, ...at.slice(9)];
      expect(trackChain(s)).toBeNull();
      expect(s.history.size).toBe(entries + 1);
      expect(s.history.undoLabel).toBe('insert click');
      expect(line(s).clicks).toEqual(inserted);
      expect(line(s).nodes).toEqual(nodesOf(s, inserted));

      await s.undo();
      expect(line(s)).toEqual(before);
    });

    it('writes nothing when the drag is cancelled', async () => {
      const { s } = await finished();
      const before = structuredClone(line(s));
      const entries = s.history.size;
      const d = s.beginDrag(inGap(s, 8, 20), SCALE)!;
      d.move(inGap(s, 8, -10));
      await d.cancel();
      expect(line(s)).toEqual(before);
      expect(s.history.size).toBe(entries);
    });

    it('grabs nothing on a line under another tool', async () => {
      const { s } = await finished();
      s.selectTool('sensor');
      expect(s.beginDrag(inGap(s, 8, 20), SCALE)).toBeNull();
    });
  });

  describe('a drag', () => {
    /** `at` with click `i` at `to`. */
    const movedTo = (at: readonly Point[], i: number, to: Point) => at.map((p, k) => (k === i ? to : p));

    it('draws the line of the moved clicks on every move, for a finished line', async () => {
      const { s, at } = await finished();
      const d = s.beginDrag(at[9], SCALE)!;
      for (const dy of [5, 12, 20]) {
        const to = { x: at[9].x + 3, y: at[9].y + dy };
        d.move(to);
        expect(line(s).clicks).toEqual(movedTo(at, 9, to));
        expect(line(s).nodes).toEqual(nodesOf(s, movedTo(at, 9, to)));
      }
      await d.end();
      expect(s.history.undoLabel).toBe('move click');
    });

    it('draws the line of the moved clicks on every move, for the line being traced', async () => {
      const s = await session({ tool: 'track', rows: false });
      const at = laidAlong(PIECES, dptOf(s));
      await clicks(s, ...at);
      const entries = s.history.size;
      const d = s.beginDrag(at[9], SCALE)!;
      for (const dy of [5, 12, 20]) {
        const to = { x: at[9].x + 3, y: at[9].y + dy };
        d.move(to);
        expect(pendingTrack(s)!.clicks).toEqual(movedTo(at, 9, to));
        expect(pendingTrack(s)!.nodes).toEqual(nodesOf(s, movedTo(at, 9, to)));
      }
      expect(s.history.size).toBe(entries);
      await d.end();
      expect(s.history.size).toBe(entries + 1);
      expect(line(s).clicks).toEqual(movedTo(at, 9, { x: at[9].x + 3, y: at[9].y + 20 }));
    });

    it('draws the line with the inserted click on every move of a press and drag', async () => {
      const { s, at } = await finished();
      const d = s.beginDrag(inGap(s, 8, 20), SCALE)!;
      for (const px of [10, 0, -10]) {
        const to = inGap(s, 8, px);
        d.move(to);
        const inserted = [...at.slice(0, 9), to, ...at.slice(9)];
        expect(line(s).clicks).toEqual(inserted);
        expect(line(s).nodes).toEqual(nodesOf(s, inserted));
      }
      await d.end();
    });
  });

  describe('a drag at a refused position', () => {
    const BEND: readonly Piece[] = [{ straight: 20 }, { radius: 30, turn: 90 }, { straight: 20 }];

    it('keeps the last line the rule took and says why, and a release there writes nothing and puts the click back', async () => {
      const s = await session({ tool: 'track', rows: false });
      const at = laidAlong(BEND, dptOf(s));
      await clicks(s, ...at);
      s.endChain();
      const before = structuredClone(line(s));
      const entries = s.history.size;
      const valid = { x: at[3].x + 2, y: at[3].y + 3 };
      const refused = tooTight(dptOf(s));

      const d = s.beginDrag(at[3], SCALE)!;
      d.move(valid);
      const taken = structuredClone(line(s).nodes);
      expect(s.refusal).toBeNull();
      d.move(refused);
      expect(line(s).nodes).toEqual(taken);
      expect(line(s).clicks![3]).toEqual(refused);
      expect(s.refusal).toBe('tight');
      d.move(valid);
      expect(s.refusal).toBeNull();
      d.move(refused);
      await d.end();

      expect(line(s)).toEqual(before);
      expect(s.history.size).toBe(entries);
      expect(s.refusal).toBe('tight');
    });

    it('does the same for the line being traced, and keeps the chain', async () => {
      const s = await session({ tool: 'track', rows: false });
      const at = laidAlong(BEND, dptOf(s));
      await clicks(s, ...at);
      const before = { line: structuredClone(line(s)), trace: structuredClone(pendingTrack(s)) };
      const entries = s.history.size;
      const valid = { x: at[3].x + 2, y: at[3].y + 3 };
      const refused = tooTight(dptOf(s));

      const d = s.beginDrag(at[3], SCALE)!;
      d.move(valid);
      const taken = structuredClone(pendingTrack(s)!.nodes);
      d.move(refused);
      expect(pendingTrack(s)!.nodes).toEqual(taken);
      expect(pendingTrack(s)!.clicks![3]).toEqual(refused);
      expect(s.refusal).toBe('tight');
      d.move(valid);
      expect(s.refusal).toBeNull();
      d.move(refused);
      await d.end();

      expect({ line: line(s), trace: pendingTrack(s) }).toEqual(before);
      expect(s.history.size).toBe(entries);
      expect(s.refusal).toBe('tight');
    });

    it('inserts nothing for a press and drag released there', async () => {
      const s = await session({ tool: 'track', rows: false });
      const at = laidAlong(BEND, dptOf(s));
      await clicks(s, ...at);
      s.endChain();
      const before = structuredClone(line(s));
      const entries = s.history.size;
      const press = { x: Math.round((at[2].x + at[3].x) / 2), y: Math.round((at[2].y + at[3].y) / 2) };

      const d = s.beginDrag(press, SCALE)!;
      d.move({ x: press.x, y: press.y + 2 });
      const taken = structuredClone(line(s).nodes);
      d.move(tooTight(dptOf(s)));
      expect(line(s).nodes).toEqual(taken);
      expect(s.refusal).not.toBeNull();
      await d.end();

      expect(line(s)).toEqual(before);
      expect(s.history.size).toBe(entries);
    });
  });

  it('extends the line being traced with a click within a gauge of another line', async () => {
    const { s, at } = await finished();
    // A new line crossing the finished one at its ninth click, square to the second straight.
    const k = dptOf(s) / G;
    const a = { x: at[9].x - Math.round(15 * G * k), y: at[9].y };
    const b = { x: at[9].x + 30, y: at[9].y + 40 };
    await clicks(s, a, { x: a.x + Math.round(10 * G * k), y: a.y }, b);

    expect(s.tracks).toHaveLength(2);
    expect(line(s, 1).clicks).toEqual([a, { x: a.x + Math.round(10 * G * k), y: a.y }, b]);
    expect(line(s, 0).clicks).toEqual(at);
  });
});

describe('EditSession straight gaps while tracing (#320)', () => {
  function line(s: EditSession): Track {
    return s.archive.getManifest().layout.tracks![0];
  }

  /** A double-click at `at` as the browser sends it: click, click, double-click. */
  async function doubleClick(s: EditSession, at: Point) {
    await s.click(at, SCALE);
    await s.click(at, SCALE);
    await s.doubleClick(at, SCALE);
  }

  /** The clicks drawn as squares in the line being traced, by index in the order traced. */
  function squares(s: EditSession): number[] {
    const clicks = pendingTrack(s)!.clicks!;
    return clicks.flatMap((p, i) => (p.straight || clicks[i - 1]?.straight ? [i] : []));
  }

  /** A finished line of four clicks along y = 100, 300 px apart. */
  async function finished(): Promise<EditSession> {
    const s = await session({ tool: 'track', rows: false });
    await clicks(s, ...[100, 400, 700, 1000].map(x => ({ x, y: 100 })));
    s.endChain();
    return s;
  }

  it('places a click on a double-click, and writes the mark with the next click as one entry', async () => {
    const s = await session({ tool: 'track', rows: false });
    await clicks(s, { x: 100, y: 100 }, { x: 400, y: 100 });
    const entries = s.history.size;

    await doubleClick(s, { x: 700, y: 100 });
    expect(s.history.size).toBe(entries + 1);
    expect(line(s).clicks).toEqual([{ x: 100, y: 100 }, { x: 400, y: 100 }, { x: 700, y: 100 }]);
    expect(squares(s)).toEqual([2]);

    await clicks(s, { x: 1000, y: 100 });
    expect(s.history.size).toBe(entries + 2);
    expect(line(s).clicks).toEqual([{ x: 100, y: 100 }, { x: 400, y: 100 }, { x: 700, y: 100, straight: true }, { x: 1000, y: 100 }]);
    expect(line(s).nodes).toEqual(nodesOf(s, line(s).clicks!));
    expect(squares(s)).toEqual([2, 3]);

    // Only the one gap is straight.
    await clicks(s, { x: 1300, y: 120 });
    expect(line(s).clicks!.map(p => p.straight === true)).toEqual([false, false, true, false, false]);

    await s.undo();
    await s.undo();
    expect(line(s).clicks).toEqual([{ x: 100, y: 100 }, { x: 400, y: 100 }, { x: 700, y: 100 }]);
    expect(squares(s)).toEqual([]);
  });

  it('marks the first gap straight on a double-click that starts a line', async () => {
    const s = await session({ tool: 'track', rows: false });
    await doubleClick(s, { x: 100, y: 100 });
    expect(s.history.size).toBe(0);
    expect(squares(s)).toEqual([0]);
    await clicks(s, { x: 400, y: 100 });
    expect(line(s).clicks).toEqual([{ x: 100, y: 100, straight: true }, { x: 400, y: 100 }]);
    expect(s.history.size).toBe(1);
  });

  it('continues a line from its last click with a straight on a double-click there', async () => {
    const s = await finished();
    const entries = s.history.size;
    await doubleClick(s, { x: 1000, y: 100 });
    expect(s.history.size).toBe(entries);
    expect(trackChain(s)?.line).toBe(0);
    expect(squares(s)).toEqual([3]);

    await clicks(s, { x: 1300, y: 100 });
    expect(s.history.size).toBe(entries + 1);
    expect(line(s).clicks!.slice(-2)).toEqual([{ x: 1000, y: 100, straight: true }, { x: 1300, y: 100 }]);
    await s.undo();
    expect(line(s).clicks!.at(-1)).toEqual({ x: 1000, y: 100 });
  });

  it('continues a line from its first click with a straight on a double-click there', async () => {
    const s = await finished();
    const entries = s.history.size;
    await doubleClick(s, { x: 100, y: 100 });
    expect(s.chain?.end).toEqual({ x: 100, y: 100 });
    // The square is at the click the chain goes on from, the last as traced.
    expect(pendingTrack(s)!.clicks!.at(-1)).toMatchObject({ x: 100, y: 100 });
    expect(squares(s)).toEqual([3]);

    await clicks(s, { x: -200, y: 100 });
    expect(s.history.size).toBe(entries + 1);
    expect(line(s).clicks!.slice(0, 2)).toEqual([{ x: -200, y: 100, straight: true }, { x: 100, y: 100 }]);
    expect(squares(s)).toEqual([3, 4]);
  });

  it('marks nothing on a double-click away from the click the chain goes on from', async () => {
    const s = await finished();
    await doubleClick(s, { x: 400, y: 100 });
    expect(s.chain).toBeNull();
    await clicks(s, { x: 1000, y: 100 });
    await s.doubleClick({ x: 700, y: 100 }, SCALE);
    expect(squares(s)).toEqual([]);
  });

  it('keeps the pending straight drawn while a traced click is dragged, and after', async () => {
    const s = await session({ tool: 'track', rows: false });
    await clicks(s, { x: 100, y: 100 }, { x: 400, y: 100 });
    await doubleClick(s, { x: 700, y: 100 });

    const d = s.beginDrag({ x: 400, y: 100 }, SCALE)!;
    expect(d).not.toBeNull();
    d.move({ x: 400, y: 110 });
    expect(pendingTrack(s)!.clicks![1]).toEqual({ x: 400, y: 110 });
    expect(squares(s)).toEqual([2]);
    await d.end();
    expect(squares(s)).toEqual([2]);

    await clicks(s, { x: 1000, y: 100 });
    expect(line(s).clicks![2]).toEqual({ x: 700, y: 100, straight: true });
  });

  it('refuses a click that puts a straight run more than 0.1 G off one of its clicks, and keeps the line', async () => {
    const s = await session({ tool: 'track', rows: false });
    const dpt = dptOf(s);
    await doubleClick(s, { x: 100, y: 100 });
    await clicks(s, { x: 400, y: 100 });
    await doubleClick(s, { x: 400, y: 100 });
    const before = structuredClone(line(s));
    const entries = s.history.size;

    // A third of the way off a run of three clicks: 0.2 G off its line.
    await clicks(s, { x: 700, y: 100 + Math.round(0.6 * dpt) });
    expect(s.refusal).toBe('off-straight');
    expect(s.history.size).toBe(entries);
    expect(line(s)).toEqual(before);
    expect(squares(s)).toEqual([0, 1]);

    await clicks(s, { x: 700, y: 100 });
    expect(s.refusal).toBeNull();
    expect(line(s).clicks!.map(p => p.straight === true)).toEqual([true, true, false]);
  });
});

describe('EditSession track cues (#324)', () => {
  function line(s: EditSession): Track {
    return s.archive.getManifest().layout.tracks![0];
  }

  /** Every notice the session sends, in order. */
  function noticesOf(s: EditSession): string[] {
    const heard: string[] = [];
    s.subscribeNotices(message => heard.push(message));
    return heard;
  }

  /** A session tracing a line along y = 100 from x = 100 to 400. */
  async function tracing(): Promise<EditSession> {
    const s = await session({ tool: 'track', rows: false });
    await clicks(s, { x: 100, y: 100 }, { x: 400, y: 100 });
    return s;
  }

  /** A finished line of four clicks along y = 100, 300 px apart. */
  async function finished(): Promise<EditSession> {
    const s = await session({ tool: 'track', rows: false });
    await clicks(s, ...[100, 400, 700, 1000].map(x => ({ x, y: 100 })));
    s.endChain();
    return s;
  }

  describe('the preview', () => {
    it('is the next gap as a click at the pointer would build it, from the end the chain goes on from', async () => {
      const s = await tracing();
      const at = { x: 700, y: 160 };
      const nodes = nodesOf(s, [{ x: 100, y: 100 }, { x: 400, y: 100 }, at]);
      const from = nodes.findIndex(n => n.x === 400 && n.y === 100);

      expect(s.previewTrack(at, SCALE)).toEqual({ nodes: nodes.slice(from), refusal: null });
    });

    it('writes nothing, and changes neither the hint nor the history', async () => {
      const s = await tracing();
      const heard = noticesOf(s);
      const entries = s.history.size;
      s.previewTrack({ x: 100 + Math.round(5 * dptOf(s)), y: 100 + Math.round(10 * dptOf(s)) }, SCALE);
      expect(s.history.size).toBe(entries);
      expect(s.refusal).toBeNull();
      expect(heard).toEqual([]);
      expect(line(s).clicks).toHaveLength(2);
    });

    it('is a straight to the pointer, with the reason, where the rule refuses a click', async () => {
      const s = await tracing();
      // Ahead of the straight, at a right angle to it within 5 G: tighter than 10 G.
      const at = { x: 400 + Math.round(5 * dptOf(s)), y: 100 + Math.round(5 * dptOf(s)) };
      const preview = s.previewTrack(at, SCALE)!;
      expect(preview.refusal).toBe('tight');
      expect(preview.nodes.map(n => ({ x: n.x, y: n.y }))).toEqual([{ x: 400, y: 100 }, at]);
      expect(preview.nodes[0].heading).toBeCloseTo(Math.PI / 4, 9);
    });

    it('is a straight while a straight is pending', async () => {
      const s = await tracing();
      await s.click({ x: 400, y: 100 }, SCALE);
      s.doubleClick({ x: 400, y: 100 }, SCALE);
      const preview = s.previewTrack({ x: 700, y: 130 }, SCALE)!;
      expect(preview.refusal).toBeNull();
      expect(preview.nodes.length).toBeGreaterThan(1);
      for (const n of preview.nodes) expect(n.heading).toBeCloseTo(Math.atan2(30, 300), 9);
    });

    it('runs from the first click of a line continued from there', async () => {
      const s = await finished();
      await s.click({ x: 100, y: 100 }, SCALE);
      const preview = s.previewTrack({ x: -200, y: 100 }, SCALE)!;
      expect(preview.nodes[0]).toMatchObject({ x: 100, y: 100 });
      expect(preview.nodes.at(-1)).toMatchObject({ x: -200, y: 100 });
      expect(Math.abs(preview.nodes[0].heading)).toBeCloseTo(Math.PI, 9);
    });

    it('is null within the grab radius of the end, and with no line traced', async () => {
      const s = await tracing();
      expect(s.previewTrack({ x: 405, y: 100 }, SCALE)).toBeNull();
      s.endChain();
      expect(s.previewTrack({ x: 700, y: 100 }, SCALE)).toBeNull();
    });
  });

  describe('the hover', () => {
    it('is an end dot under the pointer, and nothing on a middle dot', async () => {
      const s = await finished();
      expect(s.hoverTrack({ x: 1003, y: 102 }, SCALE)).toEqual({ kind: 'end', at: { x: 1000, y: 100 }, square: false });
      expect(s.hoverTrack({ x: 100, y: 100 }, SCALE)).toEqual({ kind: 'end', at: { x: 100, y: 100 }, square: false });
      expect(s.hoverTrack({ x: 400, y: 100 }, SCALE)).toBeNull();
    });

    it('is a square end dot where a straight gap ends', async () => {
      const s = await finished();
      await s.markGap(s.rightClick({ x: 850, y: 100 }, SCALE) as MenuSubject & { kind: 'track' }, true);
      expect(s.hoverTrack({ x: 1000, y: 100 }, SCALE)).toEqual({ kind: 'end', at: { x: 1000, y: 100 }, square: true });
    });

    it('is where a click would insert, within a gauge of a line, and nothing farther', async () => {
      const s = await finished();
      const near = { x: 550.4, y: 100 + 0.5 * dptOf(s) };
      expect(s.hoverTrack(near, SCALE)).toEqual({ kind: 'insert', at: { x: 550, y: Math.round(near.y) } });
      expect(s.hoverTrack({ x: 550, y: 100 + 1.5 * dptOf(s) }, SCALE)).toBeNull();
    });

    it('is null while a line is traced, under another tool, and on a line with no clicks', async () => {
      const s = await tracing();
      expect(s.hoverTrack({ x: 100, y: 100 }, SCALE)).toBeNull();
      s.endChain();
      s.selectTool('sensor');
      expect(s.hoverTrack({ x: 100, y: 100 }, SCALE)).toBeNull();

      const bare = await session({ tool: 'track', rows: false });
      bare.archive.getManifest().layout.tracks = [{ nodes: [{ x: 100, y: 100, heading: 0 }, { x: 500, y: 100, heading: 0 }] }];
      expect(bare.hoverTrack({ x: 300, y: 100 }, SCALE)).toBeNull();
    });
  });

  describe('the line a drag holds', () => {
    it('is the line whose click is dragged, until the release', async () => {
      const s = await finished();
      expect(s.heldLine).toBeNull();
      const d = s.beginDrag({ x: 400, y: 100 }, SCALE)!;
      d.move({ x: 400, y: 110 });
      expect(s.heldLine).toBe(0);
      await d.end();
      expect(s.heldLine).toBeNull();
    });

    it('is the line a press and drag inserts into', async () => {
      const s = await finished();
      const d = s.beginDrag({ x: 550, y: 110 }, SCALE)!;
      expect(s.heldLine).toBe(0);
      await d.cancel();
      expect(s.heldLine).toBeNull();
    });
  });

  describe('notices', () => {
    it('says why a click was refused, once', async () => {
      const s = await tracing();
      const heard = noticesOf(s);
      await clicks(s, { x: 400 + Math.round(5 * dptOf(s)), y: 100 + Math.round(5 * dptOf(s)) });
      expect(heard).toEqual([refusalText('tight')]);
    });

    it('says nothing for a click on the end the chain goes on from', async () => {
      const s = await tracing();
      const heard = noticesOf(s);
      await clicks(s, { x: 402, y: 100 });
      expect(heard).toEqual([]);
    });

    it('says why a drag was released at a refused position, and nothing while it moves', async () => {
      const s = await finished();
      const heard = noticesOf(s);
      const d = s.beginDrag({ x: 700, y: 100 }, SCALE)!;
      d.move({ x: 1300, y: 100 });
      expect(s.refusal).toBe('behind');
      expect(heard).toEqual([]);
      await d.end();
      expect(heard).toEqual([refusalText('behind')]);
    });

    it('says why a dragged click of the traced line was released at a refused position', async () => {
      const s = await session({ tool: 'track', rows: false });
      await clicks(s, ...[100, 400, 700, 1000].map(x => ({ x, y: 100 })));
      const heard = noticesOf(s);
      expect(await drag(s, [{ x: 700, y: 100 }, { x: 1300, y: 100 }])).toBe(true);
      expect(heard).toEqual([refusalText('behind')]);
    });

    it('says why a gap cannot be made straight', async () => {
      const s = await session({ tool: 'track', rows: false });
      // Along a curve of radius 20 G: the first three clicks are within the tolerance of a straight, the first four are not.
      await clicks(s, { x: 100, y: 170 }, { x: 300, y: 125 }, { x: 500, y: 103 }, { x: 700, y: 103 }, { x: 900, y: 125 });
      s.endChain();
      const gap = (at: Point) => s.rightClick(at, SCALE) as MenuSubject & { kind: 'track' };
      await s.markGap(gap({ x: 200, y: 145 }), true);
      await s.markGap(gap({ x: 400, y: 111 }), true);
      const heard = noticesOf(s);
      await s.markGap(gap({ x: 600, y: 100 }), true);
      expect(heard).toEqual([refusalText('off-straight')]);
    });

    it('says what to do for a click on a middle dot, and starts nothing', async () => {
      const s = await finished();
      const heard = noticesOf(s);
      const entries = s.history.size;
      await clicks(s, { x: 400, y: 100 });
      expect(heard).toEqual([MIDDLE_CLICK]);
      expect(s.chain).toBeNull();
      expect(s.history.size).toBe(entries);
    });

    it('says what to do for a click near a line with no clicks', async () => {
      const s = await session({ tool: 'track', rows: false });
      s.archive.getManifest().layout.tracks = [{ nodes: [{ x: 100, y: 100, heading: 0 }, { x: 500, y: 100, heading: 0 }] }];
      const heard = noticesOf(s);
      await clicks(s, { x: 300, y: 104 });
      expect(heard).toEqual([NO_CLICKS]);
    });

    describe('for a double-click with no line traced', () => {
      /** A double-click at `at` as the viewer sends it: click, click, double-click. */
      async function doubleClick(s: EditSession, at: Point) {
        await s.click(at, SCALE);
        await s.click(at, SCALE);
        s.doubleClick(at, SCALE);
      }

      it('inserts one click near a line, and says nothing', async () => {
        const s = await finished();
        const heard = noticesOf(s);
        const entries = s.history.size;
        const at = { x: 550, y: 100 };
        await doubleClick(s, at);
        expect(heard).toEqual([]);
        expect(s.history.size).toBe(entries + 1);
        expect(line(s).clicks).toEqual([{ x: 100, y: 100 }, { x: 400, y: 100 }, at, { x: 700, y: 100 }, { x: 1000, y: 100 }]);
        expect(s.chain).toBeNull();
      });

      it('says what to do once on a middle dot', async () => {
        const s = await finished();
        const heard = noticesOf(s);
        const entries = s.history.size;
        await doubleClick(s, { x: 400, y: 100 });
        expect(heard).toEqual([MIDDLE_CLICK]);
        expect(s.history.size).toBe(entries);
        expect(s.chain).toBeNull();
      });

      it('continues the line from an end dot with the next gap straight', async () => {
        const s = await finished();
        const heard = noticesOf(s);
        await doubleClick(s, { x: 1000, y: 100 });
        await clicks(s, { x: 1300, y: 100 });
        expect(heard).toEqual([]);
        expect(line(s).clicks!.slice(-2)).toEqual([{ x: 1000, y: 100, straight: true }, { x: 1300, y: 100 }]);
      });

      it('inserts again for a click at the same place after an undo', async () => {
        const s = await finished();
        await clicks(s, { x: 550, y: 100 });
        await s.undo();
        await clicks(s, { x: 550, y: 100 });
        expect(s.history.canRedo).toBe(false);
        expect(line(s).clicks).toHaveLength(5);
      });
    });

    it('stops when unsubscribed', async () => {
      const s = await finished();
      const heard: string[] = [];
      s.subscribeNotices(m => heard.push(m))();
      await clicks(s, { x: 400, y: 100 });
      expect(heard).toEqual([]);
    });
  });
});

describe('EditSession ruler (#415)', () => {
  /** The camera height the ruler tests run under, in mm. */
  const H = 1000;

  /**
   * A session with the ruler selected, on {@link CALIBRATION} (100 px is 10 mm
   * at z = 0, so 10 px per mm at the reference height) under a camera at {@link H}.
   * Without `rows` there is no track for a mark to land on.
   */
  async function ruler({ calibrated = true, rows = false }: { calibrated?: boolean; rows?: boolean } = {}): Promise<EditSession> {
    const s = await session({ calibrated, rows });
    s.archive.getManifest().layout.calibration.camera_height_mm = H;
    s.selectTool('ruler');
    return s;
  }

  async function marks(s: EditSession, ...at: readonly Point[]) {
    for (const p of at) await s.click(p, SCALE);
  }

  describe('the gate', () => {
    it('is a tool that needs DPT', async () => {
      expect(TOOLS.find(spec => spec.tool === 'ruler')).toMatchObject({ needsDpt: true });
    });

    it('stays on calibration without DPT, and places no mark', async () => {
      const s = await ruler({ calibrated: false });
      expect(s.tool).toBe('calibration');
      expect(await s.click({ x: 10, y: 10 }, SCALE)).toMatchObject({ kind: 'place-reference-point' });
      expect(s.ruler.marks).toEqual([]);
    });

    it('is selected with DPT', async () => {
      expect((await ruler()).tool).toBe('ruler');
    });
  });

  describe('straight legs', () => {
    it('places each mark where it is clicked, and joins neighbours with a leg', async () => {
      const s = await ruler();
      await marks(s, { x: 0, y: 0 }, { x: 300, y: 400 }, { x: 300, y: 1000 });
      expect(s.ruler.marks).toEqual([{ x: 0, y: 0 }, { x: 300, y: 400 }, { x: 300, y: 1000 }]);
      expect(s.ruler.legs).toEqual([
        [{ x: 0, y: 0 }, { x: 300, y: 400 }],
        [{ x: 300, y: 400 }, { x: 300, y: 1000 }],
      ]);
    });

    it('places a mark on a sensor or a reference point rather than editing it', async () => {
      const s = await ruler();
      s.archive.setSensors([{ id: 's1', x: 500, y: 100 }]);
      expect(await s.click({ x: 500, y: 100 }, SCALE)).toEqual({ kind: 'none' });
      expect(await s.click({ x: 100, y: 0 }, SCALE)).toEqual({ kind: 'none' });
      expect(s.ruler.marks).toEqual([{ x: 500, y: 100 }, { x: 100, y: 0 }]);
    });

    it('shows no total below two marks', async () => {
      const s = await ruler();
      expect(s.ruler.totalMm).toBeNull();
      await marks(s, { x: 0, y: 0 });
      expect(s.ruler.totalMm).toBeNull();
    });

    it('totals the legs in mm at the reference height', async () => {
      const s = await ruler();
      // 500 px + 600 px at 10 px per mm.
      await marks(s, { x: 0, y: 0 }, { x: 300, y: 400 }, { x: 300, y: 1000 });
      expect(s.ruler.heightMm).toBe(0);
      expect(s.ruler.totalMm).toBe(110);
    });

    it('rounds once, at the end', async () => {
      const s = await ruler();
      // Three legs of 0.4 mm: 1 mm in all, where rounding each leg gives 0.
      await marks(s, { x: 0, y: 0 }, { x: 4, y: 0 }, { x: 8, y: 0 }, { x: 12, y: 0 });
      expect(s.ruler.totalMm).toBe(1);
    });
  });

  describe('snapping (#416)', () => {
    it('lands a mark near a track on its nearest point', async () => {
      const s = await ruler({ rows: true });
      // 120 px off the row at y = 100, inside the 134 px reach.
      await s.click({ x: 500, y: -20 }, SCALE);
      expect(s.ruler.marks).toEqual([{ x: expect.closeTo(500, 6), y: expect.closeTo(100, 6) }]);
    });

    it("lands a mark near a sensor on the sensor's position on its track", async () => {
      const s = await ruler({ rows: true });
      // 5 px off the row at y = 200; a click near it lands under the sensor, not under the pointer.
      s.archive.setSensors([{ id: 's1', x: 900, y: 205 }]);
      await s.click({ x: 910, y: 215 }, SCALE);
      expect(s.ruler.marks).toEqual([{ x: expect.closeTo(900, 6), y: expect.closeTo(200, 6) }]);
    });

    it('lands a mark near a sensor with no track under it on the sensor', async () => {
      const s = await ruler();
      s.archive.setSensors([{ id: 's1', x: 900, y: 500 }]);
      await s.click({ x: 908, y: 495 }, SCALE);
      expect(s.ruler.marks).toEqual([{ x: 900, y: 500 }]);
    });

    it('keeps a mark clicked with Alt where it is clicked, on a track or a sensor too', async () => {
      const s = await ruler({ rows: true });
      s.archive.setSensors([{ id: 's1', x: 900, y: 200 }]);
      await s.click({ x: 500, y: -20 }, SCALE, true);
      await s.click({ x: 500, y: 103 }, SCALE, true);
      await s.click({ x: 905, y: 202 }, SCALE, true);
      expect(s.ruler.marks).toEqual([{ x: 500, y: -20 }, { x: 500, y: 103 }, { x: 905, y: 202 }]);
    });

    it('keeps a mark farther than the reach from every track where it is clicked', async () => {
      const s = await ruler({ rows: true });
      await s.click({ x: 500, y: -40 }, SCALE);
      expect(s.ruler.marks).toEqual([{ x: 500, y: -40 }]);
    });
  });

  describe('legs along a track (#416)', () => {
    /** Radius of {@link QUARTER}, in image pixels: 80 mm at 10 px per mm. */
    const R = 800;
    /** A quarter circle from (100, 100) heading east to (900, 900) heading south, centred on (100, 900). */
    const QUARTER: Track = {
      nodes: [
        { x: 100, y: 100, heading: 0 },
        { x: 900, y: 900, heading: Math.PI / 2 },
      ],
    };

    async function onQuarter(): Promise<EditSession> {
      const s = await ruler();
      s.archive.getManifest().layout.tracks = [structuredClone(QUARTER)];
      return s;
    }

    it('measures a leg between two marks on one track along its curve, not its chord', async () => {
      const along = await onQuarter();
      await marks(along, { x: 100, y: 100 }, { x: 900, y: 900 });
      // A quarter of 2π · 80 mm is 125.7 mm.
      expect(along.ruler.totalMm).toBe(126);

      const straight = await onQuarter();
      await straight.click({ x: 100, y: 100 }, SCALE, true);
      await straight.click({ x: 900, y: 900 }, SCALE, true);
      // The chord, 80 mm · √2.
      expect(straight.ruler.totalMm).toBe(113);
    });

    it('draws the leg along the curve', async () => {
      const s = await onQuarter();
      await marks(s, { x: 100, y: 100 }, { x: 900, y: 900 });
      const [leg] = s.ruler.legs;
      expect(leg.length).toBeGreaterThan(10);
      expect(leg[0]).toEqual({ x: expect.closeTo(100, 6), y: expect.closeTo(100, 6) });
      expect(leg.at(-1)).toEqual({ x: expect.closeTo(900, 6), y: expect.closeTo(900, 6) });
      for (const p of leg) expect(Math.abs(Math.hypot(p.x - 100, p.y - 900) - R)).toBeLessThan(0.5);
    });

    it('runs either way along the track', async () => {
      const s = await onQuarter();
      await marks(s, { x: 900, y: 900 }, { x: 100, y: 100 });
      expect(s.ruler.totalMm).toBe(126);
      expect(s.ruler.legs[0][0]).toEqual({ x: expect.closeTo(900, 6), y: expect.closeTo(900, 6) });
    });

    describe('on a closed track', () => {
      /** The point at `deg` degrees clockwise from the top of a circle of radius {@link R} centred on (1000, 1000). */
      const at = (deg: number) => {
        const a = (deg * Math.PI) / 180;
        return { x: 1000 + R * Math.sin(a), y: 1000 - R * Math.cos(a) };
      };

      /** A session on that circle, traced clockwise from the top in four quarters. */
      async function onCircle(): Promise<EditSession> {
        const s = await ruler();
        s.archive.getManifest().layout.tracks = [
          { nodes: [0, 90, 180, 270, 360].map(deg => ({ ...at(deg), heading: (deg * Math.PI) / 180 })) },
        ];
        return s;
      }

      it('runs the shorter way round, across where the trace starts and ends', async () => {
        const s = await onCircle();
        await marks(s, at(330), at(30));
        // 60° of 80 mm radius is 83.8 mm; the chord is 80 mm and the long way 418.9 mm.
        expect(s.ruler.totalMm).toBe(84);
        const [first, last] = s.ruler.marks;
        const [leg] = s.ruler.legs;
        expect(leg[0]).toEqual({ x: expect.closeTo(first.x, 6), y: expect.closeTo(first.y, 6) });
        expect(leg.at(-1)).toEqual({ x: expect.closeTo(last.x, 6), y: expect.closeTo(last.y, 6) });
        for (const p of leg) expect(Math.abs(Math.hypot(p.x - 1000, p.y - 1000) - R)).toBeLessThan(0.5);
        expect(Math.min(...leg.map(p => p.y))).toBeLessThan(201);
      });

      it('measures the long way round with a mark partway', async () => {
        const s = await onCircle();
        await marks(s, at(330), at(180), at(30));
        // 150° and 150°: 300° of 80 mm radius is 418.9 mm.
        expect(s.ruler.totalMm).toBe(419);
      });
    });

    it('keeps a leg between two tracks, or with a free mark at an end, straight', async () => {
      const s = await ruler({ rows: true });
      // On the rows at y = 100 and y = 200: 316.2 px.
      await marks(s, { x: 0, y: 100 }, { x: 300, y: 200 });
      expect(s.ruler.legs[0]).toEqual([
        { x: expect.closeTo(0, 6), y: expect.closeTo(100, 6) },
        { x: expect.closeTo(300, 6), y: expect.closeTo(200, 6) },
      ]);
      expect(s.ruler.totalMm).toBe(32);
      // From the row at y = 200 to a free mark: 400 px more.
      await s.click({ x: 300, y: 600 }, SCALE, true);
      expect(s.ruler.legs[1]).toHaveLength(2);
      expect(s.ruler.totalMm).toBe(72);
    });
  });

  describe('the height', () => {
    it('corrects the total by the camera height', async () => {
      const s = await ruler();
      await marks(s, { x: 0, y: 0 }, { x: 300, y: 400 }, { x: 300, y: 1000 });
      // 1100 px at 10 px per mm is 110 mm at z = 0; at 100 mm under a 1000 mm
      // camera a length images 1000/900 as large, so it is 110 · 0.9 = 99 mm.
      s.setRulerHeight(100);
      expect(s.ruler.heightMm).toBe(100);
      expect(s.ruler.totalMm).toBe(99);
    });

    it('starts at the reference height', async () => {
      const m = manifest('frame1.jpg', true, false);
      m.layout.calibration.camera_height_mm = H;
      m.layout.calibration.reference_height_mm = 50;
      const archive = await archiveOf({ manifest: m, images: ['frame1.jpg'] });
      const s = new EditSession(archive);
      s.selectTool('ruler');
      await marks(s, { x: 0, y: 0 }, { x: 600, y: 800 });
      // 1000 px at 10 px per mm at z = 0 is 100 mm; at 50 mm it is 100 · 950/1000.
      expect(s.ruler.heightMm).toBe(50);
      expect(s.ruler.totalMm).toBe(95);
      s.setRulerHeight(0);
      expect(s.ruler.totalMm).toBe(100);
    });

    it('refuses a height at or above the camera, and shows no total while it stands', async () => {
      const s = await ruler();
      await marks(s, { x: 0, y: 0 }, { x: 300, y: 400 });
      s.setRulerHeight(H);
      expect(s.ruler.heightRefusal).toBe('Must be below the camera height of 1000 mm.');
      expect(s.ruler.totalMm).toBeNull();
      s.setRulerHeight(H + 1);
      expect(s.ruler.totalMm).toBeNull();
      s.setRulerHeight(0);
      expect(s.ruler.heightRefusal).toBeNull();
      expect(s.ruler.totalMm).toBe(50);
    });

    it('keeps the typed height across tools and images', async () => {
      const s = await session({ images: ['a.jpg', 'images/b.jpg'] });
      s.selectTool('ruler');
      s.setRulerHeight(30);
      s.selectTool('track');
      s.selectImage('images/b.jpg');
      s.selectTool('ruler');
      expect(s.ruler.heightMm).toBe(30);
    });

    it('tells the listeners when it changes', async () => {
      const s = await ruler();
      const heard = vi.fn();
      s.subscribe(heard);
      s.setRulerHeight(10);
      expect(heard).toHaveBeenCalledTimes(1);
    });
  });

  describe('removing and keeping marks', () => {
    it('removes the last mark on Backspace', async () => {
      const s = await ruler();
      await marks(s, { x: 0, y: 0 }, { x: 300, y: 400 }, { x: 300, y: 1000 });
      s.removeLastMark();
      expect(s.ruler.marks).toEqual([{ x: 0, y: 0 }, { x: 300, y: 400 }]);
      expect(s.ruler.totalMm).toBe(50);
      s.removeLastMark();
      s.removeLastMark();
      s.removeLastMark();
      expect(s.ruler.marks).toEqual([]);
    });

    it('clears every mark on Escape', async () => {
      const s = await ruler();
      await marks(s, { x: 0, y: 0 }, { x: 300, y: 400 });
      s.clearMarks();
      expect(s.ruler.marks).toEqual([]);
      expect(s.ruler.totalMm).toBeNull();
    });

    it('acts on neither key under another tool', async () => {
      const s = await ruler();
      await marks(s, { x: 0, y: 0 }, { x: 300, y: 400 });
      const heard = vi.fn();
      s.subscribe(heard);
      s.selectTool('track');
      heard.mockClear();
      s.removeLastMark();
      s.clearMarks();
      expect(heard).not.toHaveBeenCalled();
    });

    it('clears the marks when another tool is selected', async () => {
      const s = await ruler();
      await marks(s, { x: 0, y: 0 }, { x: 300, y: 400 });
      s.selectTool('sensor');
      s.selectTool('ruler');
      expect(s.ruler.marks).toEqual([]);
    });

    it('keeps the marks on another image of the archive', async () => {
      const s = await session({ images: ['a.jpg', 'images/b.jpg'], rows: false });
      s.selectTool('ruler');
      await marks(s, { x: 0, y: 0 }, { x: 300, y: 400 });
      s.selectImage('images/b.jpg');
      expect(s.ruler.marks).toEqual([{ x: 0, y: 0 }, { x: 300, y: 400 }]);
      expect(s.ruler.totalMm).toBe(50);
    });
  });

  describe('the archive and the history', () => {
    it('leaves the archive unedited and the undo history as it was', async () => {
      const s = await ruler();
      await s.placeReferencePoint({ x: 500, y: 500 }, { x: 50, y: 50, z: 0 });
      s.selectTool('ruler');
      s.history.markSaved();
      const before = structuredClone(s.archive.getManifest());
      const entries = s.history.size;

      await marks(s, { x: 0, y: 0 }, { x: 300, y: 400 }, { x: 300, y: 1000 });
      s.setRulerHeight(20);
      s.removeLastMark();
      s.clearMarks();
      await marks(s, { x: 10, y: 10 }, { x: 20, y: 20 });

      expect(s.archive.getManifest()).toEqual(before);
      expect(s.history.size).toBe(entries);
      expect(s.history.isDirty).toBe(false);
      expect(s.history.undoLabel).toBe('place calibration point');

      await s.undo();
      expect(points(s)).toHaveLength(2);
      await s.redo();
      expect(points(s)).toHaveLength(3);
    });

    it('clears the marks on undo and redo, which can change the tracks they landed on', async () => {
      const s = await ruler();
      s.selectTool('track');
      await s.click({ x: 100, y: 1000 }, SCALE);
      await s.click({ x: 900, y: 1000 }, SCALE);
      s.endChain();
      s.selectTool('ruler');
      await marks(s, { x: 100, y: 1000 }, { x: 900, y: 1000 });
      expect(s.ruler.totalMm).toBe(80);

      await s.undo();
      expect(s.tracks).toEqual([]);
      expect(s.tool).toBe('ruler');
      expect(s.ruler.marks).toEqual([]);

      await marks(s, { x: 100, y: 1000 }, { x: 900, y: 1000 });
      await s.redo();
      expect(s.tracks).toHaveLength(1);
      expect(s.ruler.marks).toEqual([]);
    });
  });
});

describe('EditSession checked points (#438)', () => {
  /** The checked points of an image, by filename; the first image by default. */
  function checked(s: EditSession, filename?: string): Point[] | undefined {
    const images = s.archive.getImages();
    return (filename ? images.find(image => image.filename === filename) : images[0])!.checked;
  }

  it('adds a checked point to the image on screen as one entry, which undo and redo take back and restore', async () => {
    const s = await session({ images: ['frame1.jpg', 'images/img2.jpg'], view: 'label' });
    s.selectImage('images/img2.jpg');

    await s.addCheckedPoint({ x: 250, y: 300 });
    await s.addCheckedPoint({ x: 700, y: 500 });

    expect(checked(s, 'images/img2.jpg')).toEqual([
      { x: 250, y: 300 },
      { x: 700, y: 500 },
    ]);
    expect(checked(s, 'frame1.jpg')).toBeUndefined();
    expect(s.history.size).toBe(2);
    expect(s.history.undoEntry!.target).toEqual({ kind: 'image', filename: 'images/img2.jpg' });

    await s.undo();
    expect(checked(s, 'images/img2.jpg')).toEqual([{ x: 250, y: 300 }]);
    await s.undo();
    expect(checked(s, 'images/img2.jpg')).toBeUndefined();
    await s.redo();
    await s.redo();
    expect(checked(s, 'images/img2.jpg')).toEqual([
      { x: 250, y: 300 },
      { x: 700, y: 500 },
    ]);
  });

  it('moves a point outside the image to the nearest point of the image', async () => {
    // The image is 2000 by 2000.
    const s = await session();

    await s.addCheckedPoint({ x: -5, y: 2100 });
    await s.addCheckedPoint({ x: 2000.5, y: 700 });

    expect(checked(s)).toEqual([
      { x: 0, y: 2000 },
      { x: 2000, y: 700 },
    ]);
  });

  it('removes the checked point at a pixel as one entry, which undo restores', async () => {
    const s = await session();
    await s.addCheckedPoint({ x: 250, y: 300 });
    await s.addCheckedPoint({ x: 700, y: 500 });

    await s.removeCheckedPoint({ x: 250, y: 300 });
    expect(checked(s)).toEqual([{ x: 700, y: 500 }]);
    await s.removeCheckedPoint({ x: 700, y: 500 });
    expect(checked(s)).toBeUndefined();
    expect(s.history.size).toBe(4);

    await s.undo();
    expect(checked(s)).toEqual([{ x: 700, y: 500 }]);
    await s.undo();
    expect(checked(s)).toEqual([
      { x: 250, y: 300 },
      { x: 700, y: 500 },
    ]);
    await s.redo();
    expect(checked(s)).toEqual([{ x: 700, y: 500 }]);
  });

  it('writes nothing for a pixel with no checked point', async () => {
    const s = await session();
    await s.addCheckedPoint({ x: 250, y: 300 });

    await s.removeCheckedPoint({ x: 251, y: 300 });

    expect(checked(s)).toEqual([{ x: 250, y: 300 }]);
    expect(s.history.size).toBe(1);
  });

  it('names a checked point under the pointer for the menu while they are shown, and delete removes it', async () => {
    const s = await session();
    await s.addCheckedPoint({ x: 250, y: 300 });

    expect(s.rightClick({ x: 260, y: 300 }, SCALE, true)).toEqual({
      kind: 'checked',
      px: { x: 250, y: 300 },
    });
    expect(s.rightClick({ x: 280, y: 300 }, SCALE, true)).toBeNull();
    expect(s.rightClick({ x: 260, y: 300 }, SCALE)).toBeNull();

    await s.delete(s.rightClick({ x: 260, y: 300 }, SCALE, true)!);
    expect(checked(s)).toBeUndefined();
    expect(s.history.size).toBe(2);
  });

  describe('a car label edit removes the checked points in its box', () => {
    /** On the car from (100, 100) to (400, 100), and off every car. */
    const ON = { x: 250, y: 100 };
    const OFF = { x: 250, y: 300 };

    async function withPoints(...at: Point[]): Promise<EditSession> {
      const s = await session({ tool: 'car' });
      for (const p of at) await s.addCheckedPoint(p);
      return s;
    }

    it('adding a car over a point removes it in the same entry, and one undo restores both', async () => {
      const s = await withPoints(ON, OFF);

      await train(s, [100, 400]);

      expect(cars(s)).toHaveLength(1);
      expect(checked(s)).toEqual([OFF]);
      expect(s.history.size).toBe(3);

      await s.undo();
      expect(cars(s)).toEqual([]);
      expect(checked(s)).toEqual([ON, OFF]);
    });

    it('deleting a car over a point removes it in the same entry, and one undo restores both', async () => {
      const s = await withPoints(ON, OFF);
      seedCar(s);

      await s.delete({ kind: 'car', id: 'C1abcdefghi' });

      expect(cars(s)).toEqual([]);
      expect(checked(s)).toEqual([OFF]);

      await s.undo();
      expect(cars(s)).toHaveLength(1);
      expect(checked(s)).toEqual([ON, OFF]);
    });

    it('moving a car onto a point removes it in the same entry, and one undo restores both', async () => {
      const beyond = { x: 500, y: 100 };
      const s = await withPoints(beyond, OFF);
      seedCar(s);

      await drag(s, [
        { x: 400, y: 100 },
        { x: 600, y: 100 },
      ]);

      expect(cars(s)[0].p1).toEqual({ x: 600, y: 100 });
      expect(checked(s)).toEqual([OFF]);
      expect(s.history.size).toBe(3);

      await s.undo();
      expect(cars(s)[0].p1).toEqual({ x: 400, y: 100 });
      expect(checked(s)).toEqual([beyond, OFF]);
    });

    it('moving a car off a point removes it in the same entry, and one undo restores both', async () => {
      const s = await withPoints(ON, OFF);
      seedCar(s);

      await drag(s, [
        { x: 100, y: 100 },
        { x: 300, y: 100 },
      ]);

      expect(cars(s)[0].p0).toEqual({ x: 300, y: 100 });
      expect(checked(s)).toEqual([OFF]);

      await s.undo();
      expect(cars(s)[0].p0).toEqual({ x: 100, y: 100 });
      expect(checked(s)).toEqual([ON, OFF]);
    });

    it('keeps a point a drag only passed over, and one a cancelled drag covered', async () => {
      const beyond = { x: 500, y: 100 };
      const s = await withPoints(beyond);
      seedCar(s);

      await drag(s, [
        { x: 400, y: 100 },
        { x: 700, y: 100 },
        { x: 450, y: 100 },
      ]);
      expect(cars(s)[0].p1).toEqual({ x: 450, y: 100 });
      expect(checked(s)).toEqual([beyond]);

      const d = s.beginDrag({ x: 450, y: 100 }, SCALE)!;
      d.move({ x: 700, y: 100 });
      await d.cancel();
      expect(cars(s)[0].p1).toEqual({ x: 450, y: 100 });
      expect(checked(s)).toEqual([beyond]);
    });

    it('keeps the points when a car is reclassified', async () => {
      const s = await withPoints(ON);
      seedCar(s);

      await s.reclassifyCar('C1abcdefghi', 'stock.loco');

      expect(checked(s)).toEqual([ON]);
    });
  });

  it('keeps every point through a track edit', async () => {
    const s = await session({ tool: 'track' });
    const onTrack = { x: 250, y: 100 };
    const onNewTrack = { x: 500, y: 1000 };
    await s.addCheckedPoint(onTrack);
    await s.addCheckedPoint(onNewTrack);

    await s.delete({ kind: 'track', line: 0, px: { x: -1000, y: 100 } });
    await s.click({ x: 100, y: 1000 }, SCALE);
    await s.click({ x: 900, y: 1000 }, SCALE);
    s.endChain();

    expect(s.tracks).toHaveLength(8);
    expect(checked(s)).toEqual([onTrack, onNewTrack]);
  });

  describe('a reason (#462)', () => {
    it('adds a point with a reason and one with none; the label file holds the reason or no reason key', async () => {
      const s = await session({ images: ['frame1.jpg', 'images/img2.jpg'], view: 'label' });
      s.selectImage('images/img2.jpg');

      await s.addCheckedPoint({ x: 250, y: 300 }, 'car end');
      await s.addCheckedPoint({ x: 700, y: 500 });

      const saved = (await savedJson(s.archive, 'images/img2.jpg.json')) as { checked: unknown[] };
      expect(saved.checked).toEqual([{ x: 250, y: 300, reason: 'car end' }, { x: 700, y: 500 }]);
      expect('reason' in (saved.checked[1] as object)).toBe(false);
      expect(s.history.size).toBe(2);

      await s.undo();
      await s.undo();
      expect(checked(s, 'images/img2.jpg')).toBeUndefined();
    });

    it('returns the point it wrote, moved into the image', async () => {
      const s = await session();

      expect(await s.addCheckedPoint({ x: -5, y: 300 })).toEqual({ x: 0, y: 300 });
    });

    it('changes and removes the reason of a point on any image, each one entry that undo takes back', async () => {
      const s = await session({ images: ['frame1.jpg', 'images/img2.jpg'], view: 'label' });
      s.selectImage('images/img2.jpg');
      await s.addCheckedPoint({ x: 250, y: 300 }, 'scenery');
      s.selectImage('frame1.jpg');

      await s.setCheckedReason('images/img2.jpg', { x: 250, y: 300 }, 'hand or object');
      expect(checked(s, 'images/img2.jpg')).toEqual([{ x: 250, y: 300, reason: 'hand or object' }]);
      await s.setCheckedReason('images/img2.jpg', { x: 250, y: 300 }, null);
      expect(checked(s, 'images/img2.jpg')).toEqual([{ x: 250, y: 300 }]);
      expect('reason' in checked(s, 'images/img2.jpg')![0]).toBe(false);
      expect(s.history.size).toBe(3);

      await s.undo();
      expect(checked(s, 'images/img2.jpg')).toEqual([{ x: 250, y: 300, reason: 'hand or object' }]);
      await s.undo();
      expect(checked(s, 'images/img2.jpg')).toEqual([{ x: 250, y: 300, reason: 'scenery' }]);
    });

    it('writes nothing for a pixel with no checked point or a reason it already has', async () => {
      const s = await session();
      await s.addCheckedPoint({ x: 250, y: 300 }, 'other');

      await s.setCheckedReason('frame1.jpg', { x: 251, y: 300 }, 'scenery');
      await s.setCheckedReason('frame1.jpg', { x: 250, y: 300 }, 'other');

      expect(checked(s)).toEqual([{ x: 250, y: 300, reason: 'other' }]);
      expect(s.history.size).toBe(1);
    });

    it('keeps the reason of a point a car label edit leaves', async () => {
      const s = await session({ tool: 'car' });
      await s.addCheckedPoint({ x: 250, y: 100 });
      await s.addCheckedPoint({ x: 250, y: 300 }, 'shadow or light');
      await train(s, [100, 400]);

      expect(checked(s)).toEqual([{ x: 250, y: 300, reason: 'shadow or light' }]);
    });

    it('opens and saves an archive whose checked points have no reason unchanged', async () => {
      const label = { labeled_complete: false, labels: [], checked: [{ x: 10, y: 20 }] };
      const archive = await archiveOf({
        manifest: manifest('frame1.jpg', true, true),
        images: ['frame1.jpg'],
        labels: { 'frame1.jpg': label },
      });
      const s = new EditSession(archive);

      expect(checked(s)).toEqual([{ x: 10, y: 20 }]);
      expect(await savedJson(s.archive, 'frame1.jpg.json')).toEqual(label);
    });
  });

  it('round-trips through a save and reopen, and writes an image with none without the key', async () => {
    const s = await session({ images: ['frame1.jpg', 'images/img2.jpg', 'images/img3.jpg'] });
    await s.addCheckedPoint({ x: 250, y: 300 });
    await s.addCheckedPoint({ x: 700.5, y: 500.25 });
    s.selectImage('images/img3.jpg');
    await s.addCheckedPoint({ x: 10, y: 10 });
    await s.removeCheckedPoint({ x: 10, y: 10 });

    const images = (await reopen(s.archive)).getImages();

    expect(images[0].checked).toEqual([
      { x: 250, y: 300 },
      { x: 700.5, y: 500.25 },
    ]);
    expect('checked' in images[1]).toBe(false);
    expect('checked' in images[2]).toBe(false);
  });
});

describe('EditSession zone tool (#1889)', () => {
  /** A calibrated session in Setup with the zone tool, on the {@link ROWS} of track. */
  async function zoneTool(): Promise<EditSession> {
    return await session({ tool: 'zone' });
  }

  function zones(s: EditSession) {
    return s.archive.getManifest().layout.exclusion_zones;
  }

  /** A live zone chain's points and the zone it writes, or null when none is live. */
  function zoneChain(s: EditSession) {
    const chain = s.chain;
    return chain?.tool === 'zone' ? { zone: chain.zone, points: chain.points } : null;
  }

  const A = { x: 100, y: 150 };
  const B = { x: 500, y: 150 };
  const C = { x: 500, y: 450 };
  const D = { x: 100, y: 450 };

  it('comes after the ruler in Setup, and is offered nowhere else', async () => {
    expect(toolsFor('setup').map(spec => spec.tool)).toEqual(['calibration', 'track', 'sensor', 'block', 'ruler', 'zone']);
    expect(TOOLS.find(spec => spec.tool === 'zone')).toMatchObject({ icon: 'pentagon', label: 'Exclusion zone' });
    for (const view of ['label', 'review'] as const) {
      const s = await session({ view });
      s.selectTool('zone');
      expect(s.tool, view).toBe('car');
    }
  });

  it('writes nothing for the first two clicks, then the zone with the third, one layout entry per click', async () => {
    const s = await zoneTool();
    await clicks(s, A, B);
    expect(zones(s)).toBeUndefined();
    expect(s.history.size).toBe(0);
    expect(zoneChain(s)).toEqual({ zone: null, points: [A, B] });

    await clicks(s, C);
    expect(zones(s)).toEqual([{ points: [A, B, C] }]);
    expect(s.history.undoLabel).toBe('place zone');
    await clicks(s, D);
    expect(zones(s)).toEqual([{ points: [A, B, C, D] }]);
    expect(s.history.undoLabel).toBe('extend zone');
    expect(s.history.size).toBe(2);
    expect(zoneChain(s)).toEqual({ zone: 0, points: [A, B, C, D] });
  });

  it('ignores a click within the grab radius of the last point', async () => {
    const s = await zoneTool();
    await clicks(s, A, B, C, { x: C.x + 5, y: C.y });
    expect(zones(s)).toEqual([{ points: [A, B, C] }]);
  });

  it('closes the zone on right-click, opening no menu, and the next click starts another', async () => {
    const s = await zoneTool();
    await clicks(s, A, B, C);
    expect(s.rightClick({ x: 900, y: 900 }, SCALE)).toBeNull();
    expect(zoneChain(s)).toBeNull();

    const E = { x: 1000, y: 1000 };
    await clicks(s, E, { x: 1200, y: 1000 }, { x: 1200, y: 1200 });
    expect(zones(s)).toEqual([{ points: [A, B, C] }, { points: [E, { x: 1200, y: 1000 }, { x: 1200, y: 1200 }] }]);
  });

  it('writes nothing for a zone closed before its third point', async () => {
    const s = await zoneTool();
    await clicks(s, A, B);
    s.endChain();
    expect(zones(s)).toBeUndefined();
    expect(s.history.size).toBe(0);
  });

  it('takes undo point by point while drawing, back to its first two points, then ends', async () => {
    const s = await zoneTool();
    await clicks(s, A, B, C, D);
    await s.undo();
    expect(zones(s)).toEqual([{ points: [A, B, C] }]);
    expect(zoneChain(s)).toEqual({ zone: 0, points: [A, B, C] });
    await s.undo();
    expect(zones(s)).toBeUndefined();
    expect(zoneChain(s)).toEqual({ zone: null, points: [A, B] });
    await s.undo();
    expect(zoneChain(s)).toBeNull();
    expect(s.history.canUndo).toBe(false);
  });

  it('ends the chain on redo, then redoes', async () => {
    const s = await zoneTool();
    await clicks(s, A, B, C, D);
    await s.undo();
    await s.redo();
    expect(zoneChain(s)).toBeNull();
    expect(zones(s)).toEqual([{ points: [A, B, C, D] }]);
  });

  it('starts a zone on a sensor rather than opening it', async () => {
    const s = await zoneTool();
    sensors(s).push({ id: 'S1abcdefghi', x: 300, y: 300 });
    expect(await s.click({ x: 300, y: 300 }, SCALE)).toEqual({ kind: 'none' });
    expect(zoneChain(s)).toEqual({ zone: null, points: [{ x: 300, y: 300 }] });
  });

  it('leaves a traced track through the zone as it is', async () => {
    const s = await zoneTool();
    const before = structuredClone(s.tracks);
    await clicks(s, A, B, C, D);
    s.endChain();
    expect(s.tracks).toEqual(before);
  });

  it('needs no DPT', async () => {
    const s = await session({ calibrated: false, rows: false });
    s.selectTool('zone');
    expect(s.tool).toBe('zone');
    await clicks(s, A, B, C);
    expect(zones(s)).toEqual([{ points: [A, B, C] }]);
  });

  describe('a drawn zone', () => {
    async function drawn(): Promise<EditSession> {
      const s = await zoneTool();
      await clicks(s, A, B, C, D);
      s.endChain();
      return s;
    }

    it('moves a point by a drag, as one entry, which undo takes back', async () => {
      const s = await drawn();
      const entries = s.history.size;
      expect(await drag(s, [{ x: C.x + 3, y: C.y }, { x: 520, y: 470 }, { x: 600, y: 500 }])).toBe(true);
      expect(zones(s)).toEqual([{ points: [A, B, { x: 597, y: 500 }, D] }]);
      expect(s.history.size).toBe(entries + 1);
      expect(s.history.undoLabel).toBe('move zone point');

      await s.undo();
      expect(zones(s)).toEqual([{ points: [A, B, C, D] }]);
    });

    it('puts a dragged point back and writes nothing when the drag is cancelled', async () => {
      const s = await drawn();
      const entries = s.history.size;
      const d = s.beginDrag(C, SCALE)!;
      d.move({ x: 700, y: 700 });
      await d.cancel();
      expect(zones(s)).toEqual([{ points: [A, B, C, D] }]);
      expect(s.history.size).toBe(entries);
    });

    it('names the zone as the subject of a right-click inside it or on a point, and deletes it as one entry, which undo restores', async () => {
      const s = await drawn();
      const subject = { kind: 'zone', index: 0, px: A };
      expect(s.rightClick({ x: 300, y: 300 }, SCALE)).toEqual(subject);
      expect(s.rightClick({ x: C.x + 5, y: C.y + 5 }, SCALE)).toEqual(subject);
      expect(s.rightClick({ x: 900, y: 900 }, SCALE)).toBeNull();

      await s.delete(subject as MenuSubject);
      expect(zones(s)).toBeUndefined();
      expect(s.history.undoLabel).toBe('delete zone');

      await s.undo();
      expect(zones(s)).toEqual([{ points: [A, B, C, D] }]);
    });

    it('does nothing for a delete of a zone that has changed since the menu opened', async () => {
      const s = await drawn();
      await s.delete({ kind: 'zone', index: 0, px: B });
      expect(zones(s)).toHaveLength(1);
    });

    it('grabs nothing while a zone is being drawn', async () => {
      const s = await drawn();
      await clicks(s, { x: 1000, y: 1000 });
      expect(s.beginDrag(C, SCALE)).toBeNull();
    });

    it('is reached by no other tool, so a sensor in it is placed and moved as anywhere', async () => {
      const s = await drawn();
      s.selectTool('sensor');
      await clicks(s, { x: 300, y: 210 });
      expect(sensors(s)).toMatchObject([{ x: 300, y: 200 }]);
      expect(s.rightClick({ x: 400, y: 400 }, SCALE)).toBeNull();
      expect(s.beginDrag(C, SCALE)).toBeNull();
    });

    it('is reached in neither Label nor Review', async () => {
      const s = await drawn();
      for (const view of ['label', 'review'] as const) {
        s.setView(view);
        expect(s.rightClick({ x: 300, y: 300 }, SCALE), view).toBeNull();
        expect(s.beginDrag(C, SCALE), view).toBeNull();
        await clicks(s, { x: 300, y: 300 });
        expect(zones(s), view).toEqual([{ points: [A, B, C, D] }]);
      }
    });

    it('is saved in the archive, and opening it again gives the zone back', async () => {
      const s = await drawn();
      const reopened = new EditSession(await reopen(s.archive));
      expect(reopened.zones).toEqual([{ points: [A, B, C, D] }]);
    });

    it('keeps the archive id: a zone is not part of the layout an id names', async () => {
      const s = await zoneTool();
      const sent = s.prepareSave();
      s.layoutSaved(sent);
      await clicks(s, A, B, C);
      expect(s.prepareSave().id).toBe(sent.id);
    });
  });
});

describe('EditSession block tool (#1897)', () => {
  /** A session in Setup with the block tool, on the {@link ROWS} at 10 px per mm. */
  async function blockTool({ calibrated = true }: { calibrated?: boolean } = {}): Promise<EditSession> {
    return await session({ tool: 'block', calibrated });
  }

  /** The two clicks of a block. Returns what the second asks for. */
  async function ends(s: EditSession, a: Point, b: Point): Promise<ClickResult> {
    expect(await s.click(a, SCALE)).toEqual({ kind: 'none' });
    return await s.click(b, SCALE);
  }

  /** The two clicks of a block and its name. */
  async function block(s: EditSession, a: Point, b: Point, name: string) {
    const asked = await ends(s, a, b);
    if (asked.kind !== 'name-block') throw new Error(`no name asked: ${JSON.stringify(asked)}`);
    await s.makeBlock(asked.ends, name);
  }

  it('comes after the sensor tool in Setup, needs no DPT to be chosen, and is offered nowhere else', async () => {
    expect(toolsFor('setup').map(spec => spec.tool)).toEqual(['calibration', 'track', 'sensor', 'block', 'ruler', 'zone']);
    expect(TOOLS.find(spec => spec.tool === 'block')).toMatchObject({ label: 'Block', needsDpt: false });
    expect((await blockTool({ calibrated: false })).tool).toBe('block');
    for (const view of ['label', 'review'] as const) {
      const s = await session({ view });
      s.selectTool('block');
      expect(s.tool, view).toBe('car');
    }
  });

  describe('making a block', () => {
    it('makes both sensors on the track and the block from two clicks and a name, as one entry', async () => {
      const s = await blockTool();
      expect(await ends(s, { x: 300, y: 210 }, { x: 900, y: 190 })).toMatchObject({ kind: 'name-block', name: null });

      await block(s, { x: 300, y: 210 }, { x: 900, y: 190 }, 'c3');

      expect(sensors(s)).toEqual([
        { id: 'c3.A', x: 300, y: 200 },
        { id: 'c3.B', x: 900, y: 200 },
      ]);
      expect(s.archive.getBlocks()).toEqual([{ name: 'c3' }]);
      expect(s.history.size).toBe(1);
      expect(s.history.undoEntry!.target).toEqual({ kind: 'layout' });
    });

    it('is taken back by one undo, and brought back by one redo', async () => {
      const s = await blockTool();
      await block(s, { x: 300, y: 210 }, { x: 900, y: 190 }, 'c3');

      await s.undo();
      expect(sensors(s)).toEqual([]);
      expect(s.archive.getBlocks()).toEqual([]);

      await s.redo();
      expect(sensors(s).map(sensor => sensor.id)).toEqual(['c3.A', 'c3.B']);
      expect(s.archive.getBlocks()).toEqual([{ name: 'c3' }]);
    });

    it('makes two existing sensors a block where they are, with their ids set to the pair', async () => {
      const s = await blockTool();
      s.archive.setSensors([
        { id: 'west', x: 300, y: 200, name: 'Yard' },
        { id: 'east', x: 900, y: 200 },
      ]);

      await block(s, { x: 905, y: 203 }, { x: 302, y: 198 }, 'c3');

      expect(sensors(s)).toEqual([
        { id: 'c3.B', x: 300, y: 200, name: 'Yard' },
        { id: 'c3.A', x: 900, y: 200 },
      ]);
      expect(s.archive.getBlocks()).toEqual([{ name: 'c3' }]);
    });

    it('takes a sensor at one end and a place on the track at the other', async () => {
      const s = await blockTool();
      s.archive.setSensors([{ id: 'west', x: 300, y: 200 }]);

      await block(s, { x: 300, y: 200 }, { x: 700, y: 230 }, 'c3');

      expect(sensors(s)).toEqual([
        { id: 'c3.A', x: 300, y: 200 },
        { id: 'c3.B', x: 700, y: 200 },
      ]);
    });

    it('offers x as the name of two sensors named x.A and x.B', async () => {
      const s = await blockTool();
      s.archive.setSensors([
        { id: 'c3.A', x: 300, y: 200 },
        { id: 'c3.B', x: 900, y: 200 },
      ]);
      expect(await ends(s, { x: 300, y: 200 }, { x: 900, y: 200 })).toMatchObject({ name: 'c3' });
      expect(await ends(s, { x: 900, y: 200 }, { x: 300, y: 200 })).toMatchObject({ name: null });
    });

    it('does nothing for a second click on the first end', async () => {
      const s = await blockTool();
      expect(await ends(s, { x: 300, y: 200 }, { x: 301, y: 201 })).toEqual({ kind: 'none' });
      expect(s.blockStart).toEqual({ x: 300, y: 200 });
    });

    it('holds the first end until the second click, a right-click or another tool', async () => {
      const s = await blockTool();
      await s.click({ x: 300, y: 210 }, SCALE);
      expect(s.blockStart).toEqual({ x: 300, y: 200 });
      expect(s.rightClick({ x: 500, y: 500 }, SCALE)).toBeNull();
      expect(s.blockStart).toBeNull();

      await s.click({ x: 300, y: 210 }, SCALE);
      s.selectTool('sensor');
      expect(s.blockStart).toBeNull();
    });

    it('says so for a click near no track or sensor, and keeps the first end', async () => {
      const s = await blockTool();
      await s.click({ x: 300, y: 200 }, SCALE);
      expect(await s.click({ x: 300, y: 1500 }, SCALE)).toEqual({ kind: 'notice', message: NO_TRACK });
      expect(s.blockStart).toEqual({ x: 300, y: 200 });
    });
  });

  describe('refusing a block', () => {
    /** The archive as a save would write it. */
    async function written(s: EditSession) {
      return [structuredClone(s.archive.getManifest()), structuredClone(s.archive.getSensors()), s.archive.getBlocks().length];
    }

    it('refuses two ends on different tracks, with the reason, and changes nothing', async () => {
      const s = await blockTool();
      const before = await written(s);

      expect(await ends(s, { x: 300, y: 200 }, { x: 900, y: 300 })).toEqual({
        kind: 'notice',
        message: BLOCK_REFUSALS['not-on-one-track'],
      });

      expect(await written(s)).toEqual(before);
      expect(s.history.size).toBe(0);
      expect(s.blockStart).toBeNull();
    });

    it('refuses in an archive with no calibration, with the reason, and changes nothing', async () => {
      const s = await blockTool({ calibrated: false });
      expect(s.tool).toBe('block');
      const before = await written(s);

      expect(await s.click({ x: 300, y: 200 }, SCALE)).toEqual({
        kind: 'notice',
        message: BLOCK_REFUSALS['not-calibrated'],
      });

      expect(await written(s)).toEqual(before);
      expect(s.history.size).toBe(0);
      expect(s.blockStart).toBeNull();
    });

    it('makes nothing when the ends no longer lie on one track', async () => {
      const s = await blockTool();
      const asked = await ends(s, { x: 300, y: 200 }, { x: 900, y: 200 });
      if (asked.kind !== 'name-block') throw new Error('no name asked');
      s.archive.getManifest().layout.tracks = [];

      await s.makeBlock(asked.ends, 'c3');

      expect(sensors(s)).toEqual([]);
      expect(s.history.size).toBe(0);
    });

    it('makes nothing for a name the rule refuses: blank, a bad character, or an id another sensor has', async () => {
      const s = await blockTool();
      s.archive.setSensors([{ id: 'c3.B', x: 2000, y: 800 }]);
      const asked = await ends(s, { x: 300, y: 200 }, { x: 900, y: 200 });
      if (asked.kind !== 'name-block') throw new Error('no name asked');

      for (const name of ['', '  ', 'c/3', 'c+3', 'c#3', 'c3']) {
        await s.makeBlock(asked.ends, name);
        expect(sensors(s), name).toEqual([{ id: 'c3.B', x: 2000, y: 800 }]);
        expect(s.history.size, name).toBe(0);
      }
    });

    it('trims the name it writes', async () => {
      const s = await blockTool();
      await block(s, { x: 300, y: 200 }, { x: 900, y: 200 }, '  c3  ');
      expect(s.archive.getBlocks()).toEqual([{ name: 'c3' }]);
    });
  });

  describe('editing a block', () => {
    /** A session with block c3 from (300, 200) to (900, 200), and a sensor `other` on the row at y = 400. */
    async function withBlock(): Promise<EditSession> {
      const s = await blockTool();
      s.archive.setSensors([{ id: 'other', x: 500, y: 400 }]);
      await block(s, { x: 300, y: 200 }, { x: 900, y: 200 }, 'c3');
      return s;
    }

    it('names the block a sensor is an end of', async () => {
      const s = await withBlock();
      expect(s.blockOf('c3.A')).toBe('c3');
      expect(s.blockOf('c3.B')).toBe('c3');
      expect(s.blockOf('other')).toBeNull();
    });

    it('renames both sensors when the block is renamed, as one entry that undo takes back', async () => {
      const s = await withBlock();
      const size = s.history.size;

      await s.renameBlock('c3', 'c4');

      expect(sensors(s).map(sensor => sensor.id)).toEqual(['other', 'c4.A', 'c4.B']);
      expect(s.archive.getBlocks()).toEqual([{ name: 'c4' }]);
      expect(s.history.size).toBe(size + 1);
      expect(s.history.undoLabel).toBe('rename block');

      await s.undo();
      expect(sensors(s).map(sensor => sensor.id)).toEqual(['other', 'c3.A', 'c3.B']);
      expect(s.archive.getBlocks()).toEqual([{ name: 'c3' }]);
    });

    it('renames a block that has lost its length', async () => {
      const s = await withBlock();
      s.archive.getManifest().layout.tracks = [];
      await s.renameBlock('c3', 'c4');
      expect(s.archive.getBlocks()).toEqual([{ name: 'c4' }]);
    });

    it('renames nothing for a name the rule refuses', async () => {
      const s = await withBlock();
      s.archive.setSensors([...sensors(s), { id: 'c4.A', x: 700, y: 400 }]);
      const size = s.history.size;

      for (const name of ['', 'c/4', 'c4']) await s.renameBlock('c3', name);

      expect(s.archive.getBlocks()).toEqual([{ name: 'c3' }]);
      expect(s.history.size).toBe(size);
    });

    it('removes the block and leaves the other sensor when one of its sensors is deleted', async () => {
      const s = await withBlock();

      await s.delete({ kind: 'sensor', id: 'c3.A' });

      expect(sensors(s).map(sensor => sensor.id)).toEqual(['other', 'c3.B']);
      expect(s.archive.getBlocks()).toEqual([]);

      await s.undo();
      expect(sensors(s).map(sensor => sensor.id)).toEqual(['other', 'c3.A', 'c3.B']);
      expect(s.archive.getBlocks()).toEqual([{ name: 'c3' }]);
    });

    it('leaves both sensors when the block is removed from the list', async () => {
      const s = await withBlock();

      await s.removeBlock('c3');

      expect(sensors(s).map(sensor => sensor.id)).toEqual(['other', 'c3.A', 'c3.B']);
      expect(s.archive.getBlocks()).toEqual([]);
      expect(s.history.undoLabel).toBe('remove block');
    });

    it('removes the block when one of its sensors gets another id, and keeps it for a new sensor name', async () => {
      const s = await withBlock();

      await s.editSensor('c3.A', { id: 'c3.A', name: 'Yard' });
      expect(s.archive.getBlocks()).toEqual([{ name: 'c3' }]);

      await s.editSensor('c3.A', { id: 'west', name: null });
      expect(sensors(s).map(sensor => sensor.id)).toEqual(['other', 'west', 'c3.B']);
      expect(s.archive.getBlocks()).toEqual([]);
    });

    it('takes a sensor of another block away from it, and that block leaves the list', async () => {
      const s = await withBlock();
      await block(s, { x: 900, y: 200 }, { x: 1500, y: 200 }, 'c4');

      expect(sensors(s).map(sensor => sensor.id)).toEqual(['other', 'c3.A', 'c4.A', 'c4.B']);
      expect(s.archive.getBlocks()).toEqual([{ name: 'c4' }]);
    });

    describe('a block that leaves the list (#1930)', () => {
      const LEFT_C3 = 'Block c3 is off the list: a block needs both its sensors, c3.A and c3.B.';

      /** A session from {@link withBlock}, and the notices it sends from then on. */
      async function listened(): Promise<[EditSession, string[]]> {
        const s = await withBlock();
        const heard: string[] = [];
        s.subscribeNotices(message => heard.push(message));
        return [s, heard];
      }

      it.each<[string, (s: EditSession) => Promise<void>]>([
        ['one of its sensors gets another id', s => s.editSensor('c3.A', { id: 'west', name: null })],
        ['one of its sensors is deleted', s => s.delete({ kind: 'sensor', id: 'c3.B' })],
        ['one of its sensors is an end of a new block', s => block(s, { x: 900, y: 200 }, { x: 1500, y: 200 }, 'c4')],
      ])('says so, naming the block, when %s, and one undo brings it back', async (_, edit) => {
        const [s, heard] = await listened();

        await edit(s);
        expect(s.archive.getBlocks().map(b => b.name)).not.toContain('c3');
        expect(heard).toEqual([LEFT_C3]);

        await s.undo();
        expect(s.archive.getBlocks().map(b => b.name)).toContain('c3');
        await s.redo();
        expect(heard).toEqual([LEFT_C3]);
      });

      it('says so once for each block, in list order, when a new block takes a sensor of each of two', async () => {
        const [s, heard] = await listened();
        await block(s, { x: 1200, y: 200 }, { x: 1800, y: 200 }, 'c5');

        await block(s, { x: 300, y: 200 }, { x: 1800, y: 200 }, 'c4');

        expect(s.archive.getBlocks()).toEqual([{ name: 'c4' }]);
        expect(heard).toEqual([LEFT_C3, 'Block c5 is off the list: a block needs both its sensors, c5.A and c5.B.']);
      });

      it('says nothing for Remove block, Rename block, a new sensor name, or their undo and redo', async () => {
        const [s, heard] = await listened();

        await s.editSensor('c3.A', { id: 'c3.A', name: 'Yard' });
        await s.renameBlock('c3', 'c4');
        await s.undo();
        await s.redo();
        await s.removeBlock('c4');
        await s.undo();
        await s.redo();

        expect(s.archive.getBlocks()).toEqual([]);
        expect(heard).toEqual([]);
      });
    });

    it('keeps one entry for a block made again from its own two sensors under its own name', async () => {
      const s = await withBlock();
      await block(s, { x: 300, y: 200 }, { x: 900, y: 200 }, 'c3');
      expect(s.archive.getBlocks()).toEqual([{ name: 'c3' }]);
    });

    it('keeps two sensors placed with the sensor tool two sensors, and no block, whatever their ids', async () => {
      const s = await session({ tool: 'sensor' });
      await clicks(s, { x: 300, y: 200 }, { x: 900, y: 200 });
      const [a, b] = sensors(s).map(sensor => sensor.id);

      await s.editSensor(a, { id: 'c3.A', name: null });
      await s.editSensor(b, { id: 'c3.B', name: null });

      expect(sensors(s).map(sensor => sensor.id)).toEqual(['c3.A', 'c3.B']);
      expect(s.archive.getBlocks()).toEqual([]);
    });
  });

  describe('what Setup draws of a block', () => {
    /** Radius of {@link QUARTER}, in image pixels: 80 mm at 10 px per mm. */
    const R = 800;
    /** A quarter circle from (100, 100) heading east to (900, 900) heading south, centred on (100, 900). */
    const QUARTER: Track = {
      nodes: [
        { x: 100, y: 100, heading: 0 },
        { x: 900, y: 900, heading: Math.PI / 2 },
      ],
    };

    /** A session with the block tool on `track` alone. */
    async function on(track: Track): Promise<EditSession> {
      const s = await session({ tool: 'block', rows: false });
      s.archive.getManifest().layout.tracks = [structuredClone(track)];
      return s;
    }

    it('draws a block along its track, with its length in mm', async () => {
      const s = await on(QUARTER);
      await block(s, { x: 100, y: 100 }, { x: 900, y: 900 }, 'c3');

      const [drawn] = s.blocks;
      // A quarter of 2π · 80 mm is 125.7 mm.
      expect(drawn).toMatchObject({ name: 'c3', lengthMm: 126, reason: null });
      expect(drawn.points.length).toBeGreaterThan(10);
      expect(drawn.points[0]).toEqual({ x: expect.closeTo(100, 0), y: expect.closeTo(100, 0) });
      expect(drawn.points.at(-1)).toEqual({ x: expect.closeTo(900, 0), y: expect.closeTo(900, 0) });
      for (const p of drawn.points) expect(Math.abs(Math.hypot(p.x - 100, p.y - 900) - R)).toBeLessThan(1);
    });

    it("gives the length the ruler totals for the same two points at the reference height", async () => {
      const s = await on(QUARTER);
      await block(s, { x: 230, y: 115 }, { x: 870, y: 700 }, 'c3');

      s.selectTool('ruler');
      for (const id of ['c3.A', 'c3.B']) await s.click(s.sensor(id)!, SCALE);

      expect(s.ruler.totalMm).not.toBeNull();
      expect(s.blocks[0].lengthMm).toBe(s.ruler.totalMm);
    });

    it('runs the shorter way round on a closed track', async () => {
      /** The point at `deg` degrees clockwise from the top of a circle of radius R centred on (1000, 1000). */
      const at = (deg: number) => {
        const a = (deg * Math.PI) / 180;
        return { x: 1000 + R * Math.sin(a), y: 1000 - R * Math.cos(a) };
      };
      const s = await on({ nodes: [0, 90, 180, 270, 360].map(deg => ({ ...at(deg), heading: (deg * Math.PI) / 180 })) });
      await block(s, at(330), at(30), 'c3');

      const [drawn] = s.blocks;
      // 60° of 80 mm radius is 83.8 mm; the long way is 418.9 mm.
      expect(drawn.lengthMm).toBe(84);
      expect(Math.min(...drawn.points.map(p => p.y))).toBeLessThan(201);
      expect(Math.max(...drawn.points.map(p => p.y))).toBeLessThan(700);
    });

    it('marks a block whose track was deleted with the reason, drawn straight between its sensors', async () => {
      const s = await on(QUARTER);
      await block(s, { x: 100, y: 100 }, { x: 900, y: 900 }, 'c3');

      await s.delete({ kind: 'track', line: 0, px: { x: 100, y: 100 } });

      expect(s.archive.getBlocks()).toEqual([{ name: 'c3' }]);
      expect(s.blocks).toEqual([
        { name: 'c3', points: [{ x: 100, y: 100 }, { x: 900, y: 900 }], lengthMm: null, reason: 'not-on-one-track' },
      ]);
    });

    it('marks a block in an archive whose calibration was removed', async () => {
      const s = await on(QUARTER);
      await block(s, { x: 100, y: 100 }, { x: 900, y: 900 }, 'c3');

      await s.delete({ kind: 'calibration', index: 1, px: { x: 100, y: 0 } });

      expect(s.blocks[0]).toMatchObject({ lengthMm: null, reason: 'not-calibrated' });
    });
  });
});

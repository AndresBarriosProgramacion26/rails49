import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { fixture, fixtureCleanup, html } from '@open-wc/testing';
import { MANIFEST_VERSION, R49Archive, memoryFiles } from '@rails49/r49';
import type { LookAbout, LookBand, LookGear, LookReading } from '@rails49/look';
import { press } from '@rails49/look/testing';
import '../src/rr-app.js';
import { RRApp } from '../src/rr-app.js';
import { ServiceFiles } from '../src/serviceArchive.js';
import { multipartAnswer, useNodeFileGlobals } from './liveFixture.js';

/**
 * The band, as `rr-app` declares it on look's elements: the UI name, the
 * layout's name and scale, its DPT, where a save goes, and the gear.
 */

let archive: R49Archive;

beforeEach(() => {
  // The service check at page start never answers, so the archive each test
  // opens is the page's.
  vi.stubGlobal('fetch', vi.fn(() => new Promise<Response>(() => {})));
  archive = new R49Archive(memoryFiles());
  archive.setManifest({
    version: MANIFEST_VERSION,
    id: 'archive',
    layout: {
      name: 'Test',
      scale: 'N',
      calibration: { points: [], camera_height_mm: 1150 },
    },
    camera: { resolution: { width: 1920, height: 1080 } },
    reference: 'ref.jpg',
  });
});

afterEach(() => {
  fixtureCleanup();
  vi.unstubAllGlobals();
});

async function mount(open: R49Archive | null = archive) {
  const el = await fixture<RRApp>(html`<rr-app></rr-app>`);
  if (open) (el as any)._open(open);
  await el.updateComplete;
  return el;
}

const band = (el: RRApp) => el.renderRoot.querySelector<LookBand>('look-band')!;
const about = (el: RRApp) => el.renderRoot.querySelector<LookAbout>('look-about')!;
const readings = (el: RRApp) => [...el.renderRoot.querySelectorAll<LookReading>('look-reading')];
const texts = (el: RRApp) => readings(el).map(r => r.textContent!.trim());
const dpt = (el: RRApp) => readings(el)[0];

describe('the band', () => {
  // look draws the mark and the UI name (org ADR-0019).
  it('names the UI', async () => {
    expect(band(await mount(null)).ui).toBe('occupancy');
    expect(band(await mount()).ui).toBe('occupancy');
  });

  it('has no about before an archive is loaded', async () => {
    // "occupancy" here would repeat the UI name. The `N` the settings dialog
    // renders against is a placeholder, not an answer any archive gave.
    const el = await mount(null);
    expect(el.renderRoot.querySelector('look-about')).toBeNull();
  });

  // The scale is what the layout's geometry means — a span two pixels long is a
  // different car in N than in HO (#52).
  it('names the layout and its scale', async () => {
    const el = await mount();
    expect(about(el).name).toBe('Test');
    expect(about(el).detail).toBe('N');
  });

  it('states the scale alone for a layout with no name', async () => {
    delete archive.getManifest().layout.name;
    const el = await mount();
    expect(about(el).name).toBe('');
    expect(about(el).detail).toBe('N');
  });

  it('follows a scale changed in the settings dialog', async () => {
    const el = await mount();

    await (el as any)._onLayoutChange(
      new CustomEvent('rr-layout-change', { detail: { layout: { scale: 'HO' } } })
    );
    await el.updateComplete;

    expect(about(el).detail).toBe('HO');
  });

  it('names the occupancy service only where it takes writes', async () => {
    const el = await mount();
    (el as any)._files = new ServiceFiles('/live', null);
    await el.updateComplete;
    expect(texts(el)).toEqual(['Not calibrated']);

    (el as any)._files = new ServiceFiles('/live', '"v1"');
    await el.updateComplete;
    expect(texts(el)).toEqual(['Not calibrated', 'occupancy service']);
  });

  describe('DPT (#1857)', () => {
    function calibrate(points: [number, number][]) {
      archive.getManifest().layout.calibration.points = points.map(([px, mm]) => ({
        px: { x: px, y: 0 },
        world: { x: mm, y: 0, z: 0 },
      }));
    }

    it('has no reading before an archive is loaded', async () => {
      expect(readings(await mount(null))).toEqual([]);
    });

    it('shows the DPT of a calibrated archive, and no minimum', async () => {
      // 2560 px over 1435 mm in N scale (gauge 1435/160 mm) => DPT 16.0.
      calibrate([
        [0, 0],
        [2560, 1435],
      ]);
      const el = await mount();

      expect(dpt(el).textContent!.trim()).toBe('DPT 16.0');
      expect(dpt(el).label).toBe('');
      expect(band(el).textContent).not.toContain('minimum');
    });

    it('says "Not calibrated", and how to calibrate in its tooltip', async () => {
      const el = await mount();

      expect(dpt(el).textContent!.trim()).toBe('Not calibrated');
      // The fit pairs points of equal height only; "two points" alone misleads.
      expect(dpt(el).label).toContain('Click the image to place calibration points');
      expect(dpt(el).label).toContain('the same height');
    });

    it('puts the fit residual in its tooltip once the fit is over-determined', async () => {
      calibrate([
        [0, 0],
        [100, 10],
        [210, 20],
      ]);
      const el = await mount();

      expect(dpt(el).label).toMatch(/^fit residual \d+\.\d px$/);
    });

    it('follows a calibration point placed in the editor', async () => {
      calibrate([[0, 0]]);
      const el = await mount();
      expect(dpt(el).textContent!.trim()).toBe('Not calibrated');

      await (el as any)._session.placeReferencePoint({ x: 100, y: 0 }, { x: 10, y: 0, z: 0 });
      await el.updateComplete;

      expect(dpt(el).textContent!.trim()).toBe('DPT 89.7');
    });

    // The band fits the calibration once for each layout (#1911): these edits
    // each bring another.
    it('follows a scale changed in the settings dialog', async () => {
      calibrate([
        [0, 0],
        [2560, 1435],
      ]);
      const el = await mount();

      await (el as any)._onLayoutChange(
        new CustomEvent('rr-layout-change', { detail: { layout: { scale: 'HO' } } })
      );
      await el.updateComplete;

      // 2560 px over 1435 mm in HO (gauge 1435/87 mm) => DPT 29.4.
      expect(dpt(el).textContent!.trim()).toBe('DPT 29.4');
    });

    it('follows an undo and a redo of a calibration point', async () => {
      calibrate([[0, 0]]);
      const el = await mount();
      await (el as any)._session.placeReferencePoint({ x: 100, y: 0 }, { x: 10, y: 0, z: 0 });
      await el.updateComplete;

      await (el as any)._undo();
      await el.updateComplete;
      expect(dpt(el).textContent!.trim()).toBe('Not calibrated');

      await (el as any)._redo();
      await el.updateComplete;
      expect(dpt(el).textContent!.trim()).toBe('DPT 89.7');
    });
  });

  // The band never compares DPT to the DPT a model was trained at (#1879).
  describe("a service whose models were trained at a higher DPT", () => {
    const fileGlobals = useNodeFileGlobals();
    beforeEach(() => fileGlobals.install());
    afterEach(() => fileGlobals.restore());

    it('reads "DPT x.y" alone', async () => {
      const latest = {
        version: 1,
        frame_id: null,
        captured_at: null,
        l1: {},
        detector: { state: 'ok', engine: 'openvino', device: 'CPU', dpt: 16 },
        classifier: { engine: 'openvino', device: 'CPU', version: '0.1.0', dpt: 16 },
      };
      vi.stubGlobal(
        'fetch',
        vi.fn((url: string) =>
          String(url).includes('/latest')
            ? Promise.resolve(multipartAnswer(latest, null))
            : new Promise<Response>(() => {})
        )
      );
      // 2272 px over 1435 mm in N scale => DPT 14.2.
      archive.getManifest().layout.calibration.points = [
        { px: { x: 0, y: 0 }, world: { x: 0, y: 0, z: 0 } },
        { px: { x: 2272, y: 0 }, world: { x: 1435, y: 0, z: 0 } },
      ];
      const el = await mount();
      await new Promise(resolve => setTimeout(resolve, 50));
      await el.updateComplete;

      expect(dpt(el).textContent!.trim()).toBe('DPT 14.2');
      expect(dpt(el).label).toBe('');
    });
  });

  it('opens the settings dialog from the gear', async () => {
    const el = await mount();
    const show = vi.spyOn(el.renderRoot.querySelector('rr-settings-dialog')!, 'show');

    press(el.renderRoot.querySelector<LookGear>('look-gear')!);

    expect(show).toHaveBeenCalled();
  });

  it('links nowhere: the source link is gone', async () => {
    const el = await mount();
    expect(el.renderRoot.querySelector('[name="github"], a[href]')).toBeNull();
  });
});

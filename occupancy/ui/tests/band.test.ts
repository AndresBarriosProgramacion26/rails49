import { describe, it, expect, vi, beforeEach, afterEach, type Mock } from 'vitest';
import { fixture, fixtureCleanup, html } from '@open-wc/testing';
import { MANIFEST_VERSION, R49Archive, memoryFiles } from '@rails49/r49';
import type { LookAbout, LookBand, LookGear, LookReading } from '@rails49/look';
import { press } from '@rails49/look/testing';
import '../src/rr-app.js';
import { RRApp } from '../src/rr-app.js';
import { ServiceFiles } from '../src/serviceArchive.js';
import { errorAnswer, multipartAnswer, useNodeFileGlobals } from './liveFixture.js';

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
  });

  describe('the target DPT of each model (#1858)', () => {
    const fileGlobals = useNodeFileGlobals();
    beforeEach(() => fileGlobals.install());
    afterEach(() => fileGlobals.restore());

    const BARE = { version: 1, frame_id: null, captured_at: null, l1: {} };
    const OK = { state: 'ok', engine: 'openvino', device: 'CPU' };
    const CLASSIFIER = { engine: 'openvino', device: 'CPU', version: '0.1.0' };

    let latest: Mock<() => Response>;

    /** The service answers `latest` with `fields`, or with `answer`; nothing else answers. */
    function serve(fields: Record<string, unknown>, answer?: () => Response) {
      latest = vi.fn(answer ?? (() => multipartAnswer({ ...BARE, ...fields }, null)));
      vi.stubGlobal(
        'fetch',
        vi.fn((url: string) =>
          String(url).includes('/latest') ? Promise.resolve(latest()) : new Promise<Response>(() => {})
        )
      );
    }

    /** An N-scale archive at DPT `dpt`, mounted once the read of `latest` has landed. */
    async function mountAt(dpt: number, points = 2) {
      archive.getManifest().layout.calibration.points = Array.from({ length: points }, (_, i) => ({
        px: { x: (dpt * 160 * i) / (points - 1), y: 0 },
        world: { x: (1435 * i) / (points - 1), y: 0, z: 0 },
      }));
      const el = await mount();
      await vi.waitFor(() => expect(latest).toHaveBeenCalled());
      await new Promise(resolve => setTimeout(resolve, 0));
      await el.updateComplete;
      return el;
    }

    it('names each model trained at a higher DPT, and blocks nothing', async () => {
      serve({ detector: { ...OK, dpt: 16 }, classifier: { ...CLASSIFIER, dpt: 16 } });
      const el = await mountAt(14.2);

      expect(dpt(el).textContent!.trim()).toBe(
        "DPT 14.2: below the DPT the classifier was trained at (16) and the detector's (16). Editing is not blocked."
      );
      expect(dpt(el).label).toBe('');
      expect(latest).toHaveBeenCalledOnce();
    });

    it('puts the whole sentence and the fit residual in its tooltip', async () => {
      serve({ detector: { ...OK, dpt: 16 } });
      const el = await mountAt(14.2, 3);

      expect(dpt(el).label).toMatch(
        /^DPT 14\.2: below the DPT the detector was trained at \(16\)\. Editing is not blocked\. The fit residual \d+\.\d px\.$/
      );
    });

    it('names only the model whose target DPT is above the archive\'s', async () => {
      serve({ detector: { ...OK, dpt: 16 }, classifier: { ...CLASSIFIER, dpt: 12 } });
      const el = await mountAt(14.2);

      expect(dpt(el).textContent!.trim()).toBe(
        'DPT 14.2: below the DPT the detector was trained at (16). Editing is not blocked.'
      );
    });

    it('says nothing at or above both', async () => {
      serve({ detector: { ...OK, dpt: 16 }, classifier: { ...CLASSIFIER, dpt: 14.5 } });
      expect(dpt(await mountAt(16)).textContent!.trim()).toBe('DPT 16.0');
    });

    it('says nothing with no models, or a detector that failed', async () => {
      serve({});
      expect(dpt(await mountAt(14.2)).textContent!.trim()).toBe('DPT 14.2');
      fixtureCleanup();

      serve({ detector: { state: 'failed', reason: 'no model file' } });
      expect(dpt(await mountAt(14.2)).textContent!.trim()).toBe('DPT 14.2');
    });

    it('says nothing when the read failed', async () => {
      const error = vi.spyOn(console, 'error').mockImplementation(() => {});
      serve({}, () => errorAnswer(500));
      expect(dpt(await mountAt(14.2)).textContent!.trim()).toBe('DPT 14.2');
      expect(error).toHaveBeenCalled();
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

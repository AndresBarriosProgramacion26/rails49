import { describe, it, expect, vi, beforeEach, afterEach, onTestFinished } from 'vitest';
import { fixture, fixtureCleanup, html } from '@open-wc/testing';
import { R49Archive } from '@rails49/r49';
import type { LookAbout, LookBand, LookGear } from '@rails49/look';
import { press } from '@rails49/look/testing';
import '../src/rr-app.js';
import { RRApp } from '../src/rr-app.js';
import * as persistence from '../src/persistence.js';

/**
 * The band, as `rr-app` declares it on look's elements: the UI name, the
 * layout's name and scale, the file a save would land in, and the gear.
 */

vi.mock('../src/persistence.js', async importOriginal => ({
  ...(await importOriginal<typeof import('../src/persistence.js')>()),
  openArchive: vi.fn(),
}));

let archive: R49Archive;

beforeEach(() => {
  archive = new R49Archive();
  archive.setManifest({
    version: 4,
    id: 'archive',
    layout: {
      name: 'Test',
      scale: 'N',
      calibration: { points: [], camera_height_mm: 1150 },
      sensors: [],
    },
    camera: { resolution: { width: 1920, height: 1080 } },
    images: [],
  });
});

afterEach(fixtureCleanup);

async function mount(open: R49Archive | null = archive) {
  const el = await fixture<RRApp>(html`<rr-app></rr-app>`);
  if (open) (el as any)._open(open);
  await el.updateComplete;
  return el;
}

const band = (el: RRApp) => el.renderRoot.querySelector<LookBand>('look-band')!;
const about = (el: RRApp) => el.renderRoot.querySelector<LookAbout>('look-about')!;
const reading = (el: RRApp) => el.renderRoot.querySelector('look-reading');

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

  it('shows the bound file only once a save can overwrite it', async () => {
    const el = await mount();
    (el as any)._binding = { stem: 'west-yard' };
    await el.updateComplete;
    expect(reading(el)).toBeNull();

    (el as any)._binding = { stem: 'west-yard', handle: {} as FileSystemFileHandle };
    await el.updateComplete;
    expect(reading(el)?.textContent).toBe('west-yard.r49');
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

  it('toasts loading rather than writing it on the band', async () => {
    const file = new File([], 'west-yard.r49');
    vi.mocked(persistence.openArchive).mockResolvedValue({ file, binding: { stem: 'west-yard' } });
    const load = vi.spyOn(R49Archive, 'load').mockResolvedValue(archive);
    onTestFinished(() => load.mockRestore());
    const el = await mount(null);
    const notify = vi.spyOn(el as any, '_notify');

    await (el as any)._onFileOpen();
    await el.updateComplete;

    expect(notify).toHaveBeenCalledWith('Loading west-yard.r49…', 'primary', 'hourglass-split');
    expect(about(el).name).toBe('Test');
  });
});

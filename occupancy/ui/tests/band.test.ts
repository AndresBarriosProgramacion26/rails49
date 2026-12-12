import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { fixture, fixtureCleanup, html } from '@open-wc/testing';
import { MANIFEST_VERSION, R49Archive, memoryFiles } from '@rails49/r49';
import type { LookAbout, LookBand, LookGear } from '@rails49/look';
import { press } from '@rails49/look/testing';
import '../src/rr-app.js';
import { RRApp } from '../src/rr-app.js';
import { ServiceFiles } from '../src/serviceArchive.js';

/**
 * The band, as `rr-app` declares it on look's elements: the UI name, the
 * layout's name and scale, where a save goes, and the gear.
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

  it('names the occupancy service only where it takes writes', async () => {
    const el = await mount();
    (el as any)._files = new ServiceFiles('/live', null);
    await el.updateComplete;
    expect(reading(el)).toBeNull();

    (el as any)._files = new ServiceFiles('/live', '"v1"');
    await el.updateComplete;
    expect(reading(el)?.textContent).toBe('occupancy service');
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

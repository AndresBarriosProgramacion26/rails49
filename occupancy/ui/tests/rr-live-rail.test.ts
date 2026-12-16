import { describe, it, expect, vi, afterEach, beforeEach } from 'vitest';
import { fixture, html } from '@open-wc/testing';
import type { SlInput, SlSwitch } from '@shoelace-style/shoelace';
import type { LookCommand } from '@rails49/look';
import { press } from '@rails49/look/testing';
import '../src/rr-live-rail.js';
import type { RRLiveRail } from '../src/rr-live-rail.js';
import type { ServiceDetails } from '../src/liveSources.js';
import { jsonAnswer } from './liveFixture.js';

// The live view's controls on the rail (#1878), handed what the service last
// sent as `details`, with `fetch` stubbed for the writes.

const detector = (every_s?: number, paused = false): ServiceDetails => ({
  detector: every_s === undefined ? { state: 'ok' } : { state: 'ok', every_s, paused },
});

/** The rail's switch with this label, or `undefined`. */
const toggle = (el: RRLiveRail, label: string) =>
  [...el.shadowRoot!.querySelectorAll<SlSwitch>('sl-switch')].find(c => c.textContent!.trim() === label);
/** The interval field, by the name a screen reader reads for it: its label slot. */
const interval = (el: RRLiveRail) =>
  [...el.shadowRoot!.querySelectorAll<SlInput>('sl-input')].find(
    c => c.querySelector(':scope > [slot="label"]')?.textContent!.trim() === 'Detector interval in seconds'
  ) ?? null;
const reset = (el: RRLiveRail) => el.shadowRoot!.querySelector<LookCommand>('look-command[label="Reset delays"]');

let written: { url: string; init: RequestInit }[];
let answer: () => Response;

beforeEach(() => {
  written = [];
  answer = () => new Response(null, { status: 204 });
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init: RequestInit) => {
      written.push({ url, init });
      return answer();
    })
  );
});

afterEach(() => vi.unstubAllGlobals());

const mount = (details: ServiceDetails | null, detailsOpen = false) =>
  fixture<RRLiveRail>(html`<rr-live-rail .details=${details} .detailsOpen=${detailsOpen}></rr-live-rail>`);

/** Resolves once the write in flight has been answered and the rail drawn again. */
async function settle(el: RRLiveRail) {
  for (let i = 0; i < 5; i++) {
    await new Promise(resolve => setTimeout(resolve, 0));
    await el.updateComplete;
  }
}

/** Each `rr-refusal-change` the rail fires, in order. */
function refusals(el: RRLiveRail) {
  const seen: (string | null)[] = [];
  el.addEventListener('rr-refusal-change', e => seen.push((e as CustomEvent<{ refusal: string | null }>).detail.refusal));
  return seen;
}

/** Type `value` into the interval field, as a person does: focus first, then the field's own input. */
function type(el: RRLiveRail, value: string) {
  const input = interval(el)!;
  input.focus();
  const typed = input.shadowRoot!.querySelector('input')!;
  typed.value = value;
  typed.dispatchEvent(new Event('input', { bubbles: true, composed: true }));
  return input;
}

describe('rr-live-rail', () => {
  it('holds Details, Classifier, Detector, the interval, then Reset delays, in one group', async () => {
    const el = await mount({ ...detector(10), classifier: { paused: false } });

    const group = el.shadowRoot!.querySelector('look-group')!;
    expect(group.getAttribute('label')).toBe('Live');
    const children = [...group.children];
    expect(children.map(c => c.tagName.toLowerCase())).toEqual([
      'sl-switch',
      'sl-switch',
      'sl-switch',
      'sl-input',
      'look-command',
    ]);
    expect(children.slice(0, 3).map(c => c.textContent!.trim())).toEqual(['Details', 'Classifier', 'Detector']);
    expect(children[3]).toBe(interval(el));
    expect(children[4]).toBe(reset(el));
  });

  describe('Details', () => {
    it('shows whether the panel is open, and asks for the other state', async () => {
      for (const open of [false, true]) {
        const el = await mount(null, open);
        const asked: boolean[] = [];
        el.addEventListener('rr-details-toggle', e => asked.push((e as CustomEvent<{ open: boolean }>).detail.open));

        expect(toggle(el, 'Details')!.checked).toBe(open);
        toggle(el, 'Details')!.click();
        expect(asked).toEqual([!open]);
      }
    });

    it('stays as `detailsOpen` says until it changes', async () => {
      const el = await mount(null);
      toggle(el, 'Details')!.click();
      await settle(el);
      el.detailsOpen = false;
      el.details = {};
      await settle(el);

      expect(toggle(el, 'Details')!.checked).toBe(false);
    });
  });

  describe('Reset delays', () => {
    it('sends the reset request', async () => {
      const el = await mount(null);

      press(reset(el)!);
      await settle(el);

      expect(written).toHaveLength(1);
      expect(written[0].url).toBe('/live/delays/reset');
      expect(written[0].init.method).toBe('POST');
    });

    it('stands whatever the service sends', async () => {
      for (const details of [null, {}, { detector: { state: 'failed' } } as ServiceDetails, detector(10)]) {
        const el = await mount(details);
        expect(reset(el), JSON.stringify(details)).not.toBeNull();
      }
    });

    it("says the service's reason for a refusal, and nothing once a write takes", async () => {
      answer = () => new Response(null, { status: 403 });
      const el = await mount(null);
      const seen = refusals(el);

      press(reset(el)!);
      await settle(el);
      answer = () => new Response(null, { status: 204 });
      press(reset(el)!);
      await settle(el);

      expect(seen).toEqual([
        null,
        'The occupancy service refused to reset the service delays (it answered 403).',
        null,
      ]);
    });

    it('says a write the network failed cannot reach the service', async () => {
      answer = () => {
        throw new TypeError('Failed to fetch');
      };
      const el = await mount(null);
      const seen = refusals(el);

      press(reset(el)!);
      await settle(el);

      expect(seen.at(-1)).toBe('Cannot reach the occupancy service to reset the service delays (Failed to fetch).');
    });
  });

  describe('the detector interval', () => {
    it('shows the interval the service is using now', async () => {
      const el = await mount(detector(10));
      expect(interval(el)!.value).toBe('10');

      el.details = detector(2.5);
      await settle(el);
      expect(interval(el)!.value).toBe('2.5');
    });

    it('sends the entered seconds on Enter', async () => {
      const el = await mount(detector(10));

      type(el, '2').dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }));
      await settle(el);

      // Enter takes the focus off the field, and that blur sends nothing more.
      expect(written).toHaveLength(1);
      expect(written[0].url).toBe('/live/detect-every');
      expect(written[0].init.method).toBe('PUT');
      expect(JSON.parse(written[0].init.body as string)).toEqual({ seconds: 2 });
    });

    it('sends the entered seconds on blur', async () => {
      const el = await mount(detector(10));

      type(el, '0.5').blur();
      await settle(el);

      expect(written.map(w => w.url)).toEqual(['/live/detect-every']);
      expect(JSON.parse(written[0].init.body as string)).toEqual({ seconds: 0.5 });
    });

    it('sends nothing when the field leaves with the interval in use', async () => {
      const el = await mount(detector(10));

      type(el, '10').blur();
      await settle(el);

      expect(written).toEqual([]);
    });

    it('sends nothing for an empty or non-numeric entry, and puts the interval in use back', async () => {
      const el = await mount(detector(10));

      for (const entry of ['', 'abc']) {
        const input = type(el, entry);
        input.blur();
        await settle(el);
        expect(input.value).toBe('10');
      }
      expect(written).toEqual([]);
    });

    it("says the service's reason for a refused interval, and puts the interval in use back", async () => {
      answer = () => jsonAnswer({ error: 'detector/none' }, 409);
      const el = await mount(detector(10));
      const seen = refusals(el);

      type(el, '2').blur();
      await settle(el);

      expect(seen.at(-1)).toContain('detector/none');
      expect(seen.at(-1)).toContain('set the detector interval');
      expect(interval(el)!.value).toBe('10');
    });
  });

  describe('the Detector switch', () => {
    it('shows with its interval only for a detector that is ok with `every_s`', async () => {
      for (const details of [null, {}, { detector: { state: 'failed' } } as ServiceDetails, detector()]) {
        const el = await mount(details);

        expect(interval(el), JSON.stringify(details)).toBeNull();
        expect(toggle(el, 'Detector'), JSON.stringify(details)).toBeUndefined();
      }
    });

    it('is on while the detector runs, just before the interval, which stays editable while paused', async () => {
      const el = await mount(detector(10));

      expect(toggle(el, 'Detector')!.checked).toBe(true);
      expect(toggle(el, 'Detector')!.nextElementSibling).toBe(interval(el));

      el.details = detector(10, true);
      await settle(el);
      expect(toggle(el, 'Detector')!.checked).toBe(false);
      expect(interval(el)!.disabled).toBe(false);
    });

    it('sends a pause for a running detector, and a resume for a paused one', async () => {
      for (const [paused, sent] of [
        [false, true],
        [true, false],
      ]) {
        written = [];
        const el = await mount(detector(10, paused));

        toggle(el, 'Detector')!.click();
        await settle(el);

        expect(written).toHaveLength(1);
        expect(written[0].url).toBe('/live/detect-paused');
        expect(written[0].init.method).toBe('PUT');
        expect(JSON.parse(written[0].init.body as string)).toEqual({ paused: sent });
      }
    });

    it("says the service's reason for a refused pause, and puts the switch back", async () => {
      answer = () => jsonAnswer({ error: 'detector/none' }, 409);
      const el = await mount(detector(10));
      const seen = refusals(el);

      toggle(el, 'Detector')!.click();
      await settle(el);

      expect(seen.at(-1)).toContain('pause the detector');
      expect(seen.at(-1)).toContain('detector/none');
      expect(toggle(el, 'Detector')!.checked).toBe(true);
    });

    it('stays moved once the service takes the change', async () => {
      const el = await mount(detector(10));

      toggle(el, 'Detector')!.click();
      await settle(el);

      expect(toggle(el, 'Detector')!.checked).toBe(false);
    });
  });

  describe('the Classifier switch', () => {
    it('is on while the classifier runs, between Details and Detector', async () => {
      const el = await mount({ ...detector(10), classifier: { paused: false } });

      expect(toggle(el, 'Classifier')!.checked).toBe(true);
      expect(toggle(el, 'Classifier')!.previousElementSibling).toBe(toggle(el, 'Details'));
      expect(toggle(el, 'Classifier')!.nextElementSibling).toBe(toggle(el, 'Detector'));

      el.details = { ...detector(10), classifier: { paused: true } };
      await settle(el);
      expect(toggle(el, 'Classifier')!.checked).toBe(false);
    });

    it('shows only where the service sends a classifier with a paused boolean', async () => {
      for (const details of [null, detector(10), { classifier: {} }, { classifier: { dpt: 16 } }]) {
        const el = await mount(details);
        expect(toggle(el, 'Classifier'), JSON.stringify(details)).toBeUndefined();
      }
      const el = await mount({ classifier: { paused: false } });
      expect(toggle(el, 'Classifier')).not.toBeUndefined();
      expect(toggle(el, 'Detector')).toBeUndefined();
    });

    it('sends a pause for a running classifier, and a resume for a paused one', async () => {
      for (const [paused, sent] of [
        [false, true],
        [true, false],
      ]) {
        written = [];
        const el = await mount({ classifier: { paused } });

        toggle(el, 'Classifier')!.click();
        await settle(el);

        expect(written).toHaveLength(1);
        expect(written[0].url).toBe('/live/classify-paused');
        expect(written[0].init.method).toBe('PUT');
        expect(JSON.parse(written[0].init.body as string)).toEqual({ paused: sent });
      }
    });

    it("says the service's reason for a refused pause, and puts the switch back", async () => {
      answer = () => jsonAnswer({ error: 'paused/boolean' }, 422);
      const el = await mount({ classifier: { paused: false } });
      const seen = refusals(el);

      toggle(el, 'Classifier')!.click();
      await settle(el);

      expect(seen.at(-1)).toContain('pause the classifier');
      expect(seen.at(-1)).toContain('paused/boolean');
      expect(toggle(el, 'Classifier')!.checked).toBe(true);
    });

    it('stays moved once the service takes the change', async () => {
      const el = await mount({ classifier: { paused: false } });

      toggle(el, 'Classifier')!.click();
      await settle(el);

      expect(toggle(el, 'Classifier')!.checked).toBe(false);
    });
  });
});

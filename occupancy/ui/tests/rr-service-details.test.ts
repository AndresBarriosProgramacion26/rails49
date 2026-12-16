import { describe, it, expect } from 'vitest';
import { fixture, html } from '@open-wc/testing';
import '../src/rr-service-details.js';
import type { RRServiceDetails } from '../src/rr-service-details.js';
import type { ServiceDetails } from '../src/liveSources.js';
import type { SensorState } from '../src/occupancy.js';
import { readLatest } from '../src/liveContract.js';
import { latestAnswer, useNodeFileGlobals } from './liveFixture.js';

// The panel is a function of what it is handed (#332): every field the service
// sent has its line or column, and every field it did not has none. What it is
// handed is what the page reads from an answer of the live contract's files.

const SENSORS = [
  { id: 'C3.A', name: 'West', x: 10, y: 10 },
  { id: 'say "hi"', x: 20, y: 10 },
];

const STATES = new Map<string, SensorState>([
  ['C3.A', { state: 'occupied', confidence: 0.93 }],
  ['say "hi"', { state: 'clear' }],
]);

const SENT_AT = '2026-11-05T10:15:30.125Z';

const fileGlobals = useNodeFileGlobals();

/** What the page reads from the conforming answer `name`, each patch at a made-up object URL. */
async function detailsOf(name: string): Promise<ServiceDetails> {
  fileGlobals.install();
  try {
    const { details } = await readLatest(latestAnswer(name));
    const { patches, ...rest } = details;
    return patches ? { ...rest, patches: new Map([...patches.keys()].map(id => [id, `blob:${id}`])) } : rest;
  } finally {
    fileGlobals.restore();
  }
}

const FULL = 'every optional field';

async function mount(details: ServiceDetails | null) {
  return fixture<RRServiceDetails>(html`
    <rr-service-details
      .details=${details}
      .sensors=${SENSORS}
      .states=${STATES}
    ></rr-service-details>
  `);
}

const headers = (el: RRServiceDetails, table = '.sensors') =>
  [...el.shadowRoot!.querySelectorAll(`${table} th`)].map(th => th.textContent!.trim());

/** Each row's cells, by column header. */
function rows(el: RRServiceDetails, table = '.sensors'): Record<string, HTMLTableCellElement>[] {
  const names = headers(el, table);
  return [...el.shadowRoot!.querySelectorAll(`${table} tbody tr`)].map(tr =>
    Object.fromEntries([...tr.querySelectorAll('td')].map((td, i) => [names[i], td]))
  );
}

/** Each row of the Slowest table as text, by column header. */
const slowest = (el: RRServiceDetails) =>
  rows(el, '.slowest').map(row =>
    Object.fromEntries(Object.entries(row).map(([name, td]) => [name, td.textContent!.trim()]))
  );

/** The summary's lines, by label. */
function lines(el: RRServiceDetails): Record<string, string> {
  return Object.fromEntries(
    [...el.shadowRoot!.querySelectorAll('.line')].map(line => [
      line.querySelector('.label')!.textContent!.trim(),
      line.querySelector('.value')!.textContent!.replace(/\s+/g, ' ').trim(),
    ])
  );
}

describe('rr-service-details', () => {
  it('shows every field the service sent', async () => {
    const el = await mount(await detailsOf(FULL));

    expect(headers(el)).toEqual(['Sensor', 'Patch', 'Score', 'Changes', 'State', 'Last messages']);
    const [a, b] = rows(el);

    // One row per sensor in manifest order, the name beside the id.
    expect(a.Sensor.textContent).to.contain('C3.A');
    expect(a.Sensor.textContent).to.contain('West');
    expect(b.Sensor.textContent!.trim()).toBe('say "hi"');

    expect(a.Patch.querySelector('img')!.getAttribute('src')).toBe('blob:C3.A');
    expect(b.Patch.querySelector('img')).to.be.null;
    expect(a.Score.textContent!.trim()).toBe('0.93');
    expect(a.Changes.textContent!.trim()).toBe('4');
    expect(a.State.textContent!.trim()).toBe('occupied — 93% confidence');

    const time = a['Last messages'].querySelector('time')!;
    expect(time.getAttribute('datetime')).toBe(SENT_AT);
    expect(time.textContent).toBe(new Date(SENT_AT).toLocaleString());
    expect(a['Last messages'].textContent).to.contain('occupancy');
    expect(a['Last messages'].textContent).to.contain('{"state":"occupied","confidence":0.93}');
    expect(b['Last messages'].textContent!.trim()).toBe('');

    expect(lines(el)).toEqual({
      Camera: 'ok',
      Rate: 'service 14.5 fps · camera 15.0 fps · detector 0.6 fps',
      'Time per stage': 'capture 2.5 ms · decode 11.0 ms · cut 1.3 ms · classify 30.0 ms · detect 640.0 ms',
      'Frame age': '20 ms',
      'L0 age': '1200 ms',
      Threshold: '0.50',
      Drift: 'moved 2.0 px, error 0.5 px within 8.3 px',
      'Neither ran': '8000 frames · max 88.0 ms · median 44.0 ms',
      'Detector ran': '900 frames · max 212.5 ms · median 61.5 ms',
      'Drift check ran': '100 frames · max 96.0 ms · median 52.0 ms',
    });
    expect(slowest(el)).toHaveLength(2);
  });

  it('shows id and state only, and no line, where the service sent nothing optional', async () => {
    for (const details of [await detailsOf('no optional field'), null]) {
      const el = await mount(details);

      expect(headers(el)).toEqual(['Sensor', 'State']);
      expect(rows(el)[1].State.textContent!.trim()).toBe('clear');
      expect(lines(el)).toEqual({});
      expect(el.shadowRoot!.querySelector('.slowest')).to.be.null;
    }
  });

  it('has no page rate to be given', async () => {
    const el = await mount(await detailsOf(FULL));
    expect('rate' in el).toBe(false);
    expect(el.shadowRoot!.textContent).to.not.contain('page');
  });

  it('gives a clear sensor\'s score its own column, and no confidence in its state', async () => {
    const b = rows(await mount(await detailsOf(FULL)))[1];

    expect(b.Score.textContent!.trim()).toBe('0.02');
    expect(b.State.textContent!.trim()).toBe('clear');
  });

  it('shows an error past the tolerance, a failed fit and an unmeasured drift, each with its reason', async () => {
    const past = await mount(await detailsOf('drift past its tolerance'));
    expect(lines(past).Drift).toBe('moved 2.5 px, error 3.0 px past 2.0 px');

    const failed = await mount(await detailsOf('a failed fit'));
    expect(lines(failed).Drift).toBe('no fit: too few usable blocks');

    const unmeasured = await mount(await detailsOf('drift not measured'));
    expect(lines(unmeasured).Drift).toBe('not measured: no reference image');
  });

  it('lists the slowest frames, slowest first, with the time of day in local time', async () => {
    const at = ['2026-11-05T10:12:03.250Z', '2026-11-05T10:13:07.310Z'];
    const el = await mount(await detailsOf(FULL));

    expect(el.shadowRoot!.querySelector('.slowest caption')!.textContent!.trim()).toBe('Slowest');
    expect(headers(el, '.slowest')).toEqual([
      'Time', 'Service delay', 'Capture', 'Decode', 'Cut', 'Classify', 'Sensors', 'Detector', 'Drift check',
    ]);
    expect(slowest(el)).toEqual([
      {
        Time: new Date(at[0]).toLocaleTimeString(), 'Service delay': '212.5 ms', Capture: '160.0 ms',
        Decode: '11.0 ms', Cut: '1.5 ms', Classify: '40.0 ms', Sensors: '2', Detector: 'yes', 'Drift check': 'no',
      },
      {
        Time: new Date(at[1]).toLocaleTimeString(), 'Service delay': '96.0 ms', Capture: '40.0 ms',
        Decode: '11.0 ms', Cut: '1.3 ms', Classify: '43.8 ms', Sensors: '3', Detector: 'no', 'Drift check': 'yes',
      },
    ]);
    expect(rows(el, '.slowest')[0].Time.querySelector('time')!.getAttribute('datetime')).toBe(at[0]);
  });

  it('shows the service delay split by load, and no line for a row the service did not send', async () => {
    const el = await mount(await detailsOf('delays with no slowest frame and two rows'));

    expect(lines(el)).toEqual({
      'Neither ran': '8000 frames · max 88.0 ms · median 44.0 ms',
      'Detector ran': '900 frames · max 212.5 ms · median 61.5 ms',
    });
    expect(el.shadowRoot!.querySelector('.slowest')).to.be.null;
  });
});

import { describe, it, expect } from 'vitest';
import { fixture, html } from '@open-wc/testing';
import '../src/rr-service-details.js';
import type { RRServiceDetails } from '../src/rr-service-details.js';
import type { ServiceDetails } from '../src/liveSources.js';
import type { SensorState } from '../src/occupancy.js';

// The panel is a function of what it is handed (#332): every field the service
// sent has its line or column, and every field it did not has none.

const SENSORS = [
  { id: 'C3.A', name: 'West', x: 10, y: 10 },
  { id: 'C3.B', x: 20, y: 10 },
];

const STATES = new Map<string, SensorState>([
  ['C3.A', { state: 'occupied', confidence: 0.93 }],
  ['C3.B', { state: 'clear' }],
]);

const SENT_AT = '2026-11-05T10:15:30.140Z';

const FULL: ServiceDetails = {
  scores: new Map([
    ['C3.A', 0.93],
    ['C3.B', 0.02],
  ]),
  threshold: 0.5,
  patches: new Map([['C3.A', 'blob:patch-a']]),
  changes: new Map([
    ['C3.A', 4],
    ['C3.B', 3],
  ]),
  timings: { capture_ms: 2.5, decode_ms: 11, cut_ms: 1.25, classify_ms: 30, rate_fps: 14.5, detect_ms: 80 },
  camera: { state: 'ok', rate_fps: 15, frame_age_ms: 20 },
  drift: { px: 2, alignment: [1, 0, 2, 0, 1, 0, 0, 0, 1], error_px: 0.4, tolerance_px: 9.75, past: false },
  last_messages: new Map([
    ['C3.A', new Map([['occupancy', { message: { state: 'occupied' }, time: SENT_AT }]])],
  ]),
  delays: {
    since: '2026-11-05T09:58:12.500Z', count: 1716, max_ms: 212, median_ms: 45, mean_ms: 47.5,
    slowest: [
      { at: SENT_AT, service_delay_ms: 212, capture_ms: 150, decode_ms: 12, cut_ms: 1.5, classify_ms: 48.5, sensors: 2, detector: true, drift: true },
    ],
    by_load: { drift: { count: 95, max_ms: 96, median_ms: 52 } },
  },
};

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
    const el = await mount(FULL);

    expect(headers(el)).toEqual(['Sensor', 'Patch', 'Score', 'Changes', 'State', 'Last messages']);
    const [a, b] = rows(el);

    // One row per sensor in manifest order, the name beside the id.
    expect(a.Sensor.textContent).to.contain('C3.A');
    expect(a.Sensor.textContent).to.contain('West');
    expect(b.Sensor.textContent!.trim()).toBe('C3.B');

    expect(a.Patch.querySelector('img')!.getAttribute('src')).toBe('blob:patch-a');
    expect(b.Patch.querySelector('img')).to.be.null;
    expect(a.Score.textContent!.trim()).toBe('0.93');
    expect(a.Changes.textContent!.trim()).toBe('4');
    expect(a.State.textContent!.trim()).toBe('occupied — 93% confidence');

    const time = a['Last messages'].querySelector('time')!;
    expect(time.getAttribute('datetime')).toBe(SENT_AT);
    expect(time.textContent).toBe(new Date(SENT_AT).toLocaleString());
    expect(a['Last messages'].textContent).to.contain('occupancy');
    expect(a['Last messages'].textContent).to.contain('{"state":"occupied"}');
    expect(b['Last messages'].textContent!.trim()).toBe('');

    expect(lines(el)).toEqual({
      Camera: 'ok',
      Rate: 'service 14.5 fps · camera 15.0 fps',
      'Time per stage': 'capture 2.5 ms · decode 11.0 ms · cut 1.3 ms · classify 30.0 ms · detect 80.0 ms',
      'Frame age': '20 ms',
      Threshold: '0.50',
      Drift: 'moved 2.0 px, error 0.4 px within 9.8 px',
      'Drift check ran': '95 frames · max 96.0 ms · median 52.0 ms',
    });
    expect(slowest(el)).toHaveLength(1);
  });

  it('shows id and state only, and no line, where the service sent nothing optional', async () => {
    for (const details of [{}, null]) {
      const el = await mount(details);

      expect(headers(el)).toEqual(['Sensor', 'State']);
      expect(rows(el)[1].State.textContent!.trim()).toBe('clear');
      expect(lines(el)).toEqual({});
      expect(el.shadowRoot!.querySelector('.slowest')).to.be.null;
    }
  });

  it('has no page rate to be given', async () => {
    const el = await mount(FULL);
    expect('rate' in el).toBe(false);
    expect(el.shadowRoot!.textContent).to.not.contain('page');
  });

  it('gives a clear sensor\'s score its own column, and no confidence in its state', async () => {
    const el = await mount({ scores: new Map([['C3.B', 0.02]]) });
    const b = rows(el)[1];

    expect(b.Score.textContent!.trim()).toBe('0.02');
    expect(b.State.textContent!.trim()).toBe('clear');
  });

  it('shows a detector\'s rate and L0 age', async () => {
    const el = await mount({ timings: { l0_rate_fps: 3, l0_age_ms: 250 } });
    expect(lines(el)).toEqual({ Rate: 'detector 3.0 fps', 'L0 age': '250 ms' });
  });

  it('shows an error past the tolerance, a failed fit and an unmeasured drift, each with its reason', async () => {
    const alignment = [1, 0, 12, 0, 1, 0, 0, 0, 1];
    const past = await mount({ drift: { px: 12, alignment, error_px: 11, tolerance_px: 9.75, past: true } });
    expect(lines(past).Drift).toBe('moved 12.0 px, error 11.0 px past 9.8 px');

    const failed = await mount({ drift: { failed: 'too few usable blocks', tolerance_px: 9.75, past: true } });
    expect(lines(failed).Drift).toBe('no fit: too few usable blocks');

    const unmeasured = await mount({ drift: { unmeasured: 'no reference image' } });
    expect(lines(unmeasured).Drift).toBe('not measured: no reference image');
  });

  it('lists the slowest frames, slowest first, with the time of day in local time', async () => {
    const at = ['2026-11-05T10:03:41.882Z', '2026-11-05T10:11:07.310Z'];
    const el = await mount({
      delays: {
        since: '2026-11-05T09:58:12.500Z', count: 1716, max_ms: 212, median_ms: 45, mean_ms: 47.5,
        slowest: [
          { at: at[0], service_delay_ms: 212, capture_ms: 150, decode_ms: 12, cut_ms: 1.5, classify_ms: 48.5, sensors: 2, detector: true, drift: false },
          { at: at[1], service_delay_ms: 96, capture_ms: 40, decode_ms: 11, cut_ms: 1.25, classify_ms: 43.75, sensors: 3, detector: false, drift: true },
        ],
        by_load: {},
      },
    });

    expect(el.shadowRoot!.querySelector('.slowest caption')!.textContent!.trim()).toBe('Slowest');
    expect(headers(el, '.slowest')).toEqual([
      'Time', 'Service delay', 'Capture', 'Decode', 'Cut', 'Classify', 'Sensors', 'Detector', 'Drift check',
    ]);
    expect(slowest(el)).toEqual([
      {
        Time: new Date(at[0]).toLocaleTimeString(), 'Service delay': '212.0 ms', Capture: '150.0 ms',
        Decode: '12.0 ms', Cut: '1.5 ms', Classify: '48.5 ms', Sensors: '2', Detector: 'yes', 'Drift check': 'no',
      },
      {
        Time: new Date(at[1]).toLocaleTimeString(), 'Service delay': '96.0 ms', Capture: '40.0 ms',
        Decode: '11.0 ms', Cut: '1.3 ms', Classify: '43.8 ms', Sensors: '3', Detector: 'no', 'Drift check': 'yes',
      },
    ]);
    expect(rows(el, '.slowest')[0].Time.querySelector('time')!.getAttribute('datetime')).toBe(at[0]);
  });

  it('shows the service delay split by load, and no line for a row the service did not send', async () => {
    const el = await mount({
      delays: {
        since: '2026-11-05T09:58:12.500Z', count: 1623, max_ms: 212, median_ms: 45, mean_ms: 47.5,
        slowest: [],
        by_load: {
          neither: { count: 1452, max_ms: 88, median_ms: 44 },
          detector: { count: 171, max_ms: 212, median_ms: 61.5 },
        },
      },
    });

    expect(lines(el)).toEqual({
      'Neither ran': '1452 frames · max 88.0 ms · median 44.0 ms',
      'Detector ran': '171 frames · max 212.0 ms · median 61.5 ms',
    });
    expect(el.shadowRoot!.querySelector('.slowest')).to.be.null;
  });

  it('shows a message sent as text as it was sent', async () => {
    const el = await mount({
      last_messages: new Map([['C3.A', new Map([['jmri', { message: 'ACTIVE', time: SENT_AT }]])]]),
    });
    expect(rows(el)[0]['Last messages'].textContent).to.contain('ACTIVE');
    expect(rows(el)[0]['Last messages'].textContent).to.not.contain('"ACTIVE"');
  });

  it('shows a time it cannot read as sent', async () => {
    const el = await mount({
      last_messages: new Map([['C3.A', new Map([['jmri', { message: 'ACTIVE', time: 'soon' }]])]]),
    });
    expect(rows(el)[0]['Last messages'].querySelector('time')!.textContent).toBe('soon');
  });
});

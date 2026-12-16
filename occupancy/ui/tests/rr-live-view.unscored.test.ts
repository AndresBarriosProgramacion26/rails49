import { describe, it, expect, vi, afterAll, afterEach, beforeAll, beforeEach } from 'vitest';
import { fixture, html } from '@open-wc/testing';
import '../src/rr-live-view.js';
import type { RRLiveView } from '../src/rr-live-view.js';
import { occupancyService } from '../src/occupancyService.js';
import { jsonAnswer, multipartAnswer, useNodeFileGlobals } from './liveFixture.js';

// The live view over the real `occupancyService` while the service scores
// nothing (#1877): each answer carries a new frame and no scores, with every
// sensor `unknown` for the pause.

const SENSORS = [
  { id: 'S1', x: 10, y: 20 },
  { id: 'S2', x: 60, y: 20 },
];
const MANIFEST = {
  version: 5,
  id: 'archive',
  layout: { name: 'Served', scale: 'N' },
  camera: { resolution: { width: 640, height: 480 } },
  reference: 'ref.jpg',
};

class QuietEventSource {
  onopen = null;
  onerror = null;
  close() {}
}

async function waitFor(el: RRLiveView, done: () => boolean, budgetMs = 1000) {
  for (let waited = 0; waited < budgetMs && !done(); waited += 10) {
    await new Promise(resolve => setTimeout(resolve, 10));
    await el.updateComplete;
  }
  await el.updateComplete;
}

describe('rr-live-view while nothing is scored', () => {
  const fileGlobals = useNodeFileGlobals();
  beforeAll(() => fileGlobals.install());
  afterAll(() => fileGlobals.restore());

  let reason: string;
  let spies: { mockRestore(): void }[];

  beforeEach(() => {
    let frame = 0;
    let made = 0;
    vi.stubGlobal('EventSource', QuietEventSource);
    spies = [
      vi.spyOn(URL, 'createObjectURL').mockImplementation(() => `blob:made-${made++}`),
      vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {}),
    ];
    HTMLImageElement.prototype.decode = () => Promise.resolve();
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string) => {
        if (url.endsWith('manifest.json')) return jsonAnswer(MANIFEST);
        if (url.endsWith('sensors.json')) return jsonAnswer({ sensors: SENSORS });
        // Paced like `after` at a service, so the loop does not spin.
        await new Promise(resolve => setTimeout(resolve, 5));
        return multipartAnswer({
          version: 1,
          frame_id: `f-${++frame}`,
          captured_at: '2026-11-05T10:00:01.500Z',
          l1: Object.fromEntries(SENSORS.map(({ id }) => [id, { state: 'unknown', reason }])),
          camera: { state: 'ok', frame_age_ms: 20 },
        });
      })
    );
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    for (const spy of spies) spy.mockRestore();
  });

  it.each(['track power off', 'classifier paused'])(
    'shows each new frame with every sensor unknown, %s',
    async paused => {
      reason = paused;
      const service = occupancyService('/live');
      const el = await fixture<RRLiveView>(
        html`<rr-live-view .sources=${{ frames: service, results: service }}></rr-live-view>`
      );
      const viewer = el.shadowRoot!.querySelector('rr-viewer')!;
      const shown = new Set<string>();
      await waitFor(el, () => {
        if (viewer.src !== null) shown.add(viewer.src);
        return shown.size >= 3;
      });

      expect(shown.size).toBeGreaterThanOrEqual(3);
      expect([...viewer.sensorStates!.values()]).toEqual([
        { state: 'unknown', serviceReason: paused },
        { state: 'unknown', serviceReason: paused },
      ]);
      expect(el.shadowRoot!.querySelector('.notice')).toBeNull();
    }
  );
});

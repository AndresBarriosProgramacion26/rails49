import { describe, it, expect, vi, afterAll, afterEach, beforeAll, beforeEach } from 'vitest';
import { fixture, html } from '@open-wc/testing';
import type { Detection } from '../src/detection.js';
import '../src/rr-live-view.js';
import { RRLiveView } from '../src/rr-live-view.js';
import type { FrameAddDetail } from '../src/rr-live-view.js';
import type { FrameSource, ResultSource, ServiceDetails, SourceFrame } from '../src/liveSources.js';
import type { SensorState } from '../src/occupancy.js';
import { occupancyService } from '../src/occupancyService.js';
import { jsonAnswer, multipartAnswer, useNodeFileGlobals } from './liveFixture.js';

// The live view against stand-ins for the occupancy service (#330, #331), and
// against the real `occupancyService` over a stubbed `fetch`.

const detections: Detection[] = [
  { centre: { x: 50, y: 50 }, length: 60, width: 42, angle: 0, class: 'stock', confidence: 0.9 },
];

const sensorStates = new Map<string, SensorState>([
  ['S1abcdefghi', { state: 'occupied', confidence: 0.9, detection: detections[0] }],
]);

/** A frame source that hands over a frame per `next()`, and counts its lifetime. */
function fakeFrames({ held = false } = {}) {
  let running = false;
  const source = {
    starts: 0,
    stops: 0,
    delivered: 0,
    /** Let a `start()` that was held finish, as a granted permission does. */
    grant: () => {},
    async start() {
      source.starts++;
      if (held) await new Promise<void>(resolve => (source.grant = resolve));
      running = true;
    },
    stop() {
      running = false;
      source.stops++;
    },
    async next(): Promise<SourceFrame | null> {
      // A macrotask per frame, as one animation frame is for the camera: a
      // source that resolved synchronously would starve the test's timers.
      await new Promise(resolve => setTimeout(resolve, 0));
      if (!running) return null;
      source.delivered++;
      return { source: {} as CanvasImageSource, width: 640, height: 480 };
    },
  };
  return source satisfies FrameSource;
}

/** A result source that answers every frame the same way, and records what it was asked. */
function fakeResults() {
  const source = {
    opens: 0,
    closes: 0,
    asked: 0,
    async open() {
      source.opens++;
      return null;
    },
    close() {
      source.closes++;
    },
    /** Set to make the next `resultFor` reject, which the contract forbids. */
    failNext: false,
    async resultFor() {
      source.asked++;
      if (source.failNext) {
        source.failNext = false;
        throw new Error('the source broke its contract');
      }
      return { detections, sensorStates };
    },
  };
  return source satisfies ResultSource;
}

async function waitFor(el: RRLiveView, done: () => boolean, budgetMs = 1000) {
  for (let waited = 0; waited < budgetMs && !done(); waited += 10) {
    await new Promise(resolve => setTimeout(resolve, 10));
    await el.updateComplete;
  }
  await el.updateComplete;
}

describe('rr-live-view', () => {
  const mountPair = (frames: FrameSource, results: ResultSource) =>
    fixture<RRLiveView>(html`<rr-live-view .sources=${{ frames, results }}></rr-live-view>`);

  it('draws what the result source answers', async () => {
    const frames = fakeFrames();
    const results = fakeResults();

    const el = await mountPair(frames, results);
    const viewer = el.shadowRoot!.querySelector('rr-viewer')!;
    await waitFor(el, () => results.asked > 1);

    expect(results.opens).toBe(1);
    expect(viewer.detections).toEqual(detections);
    expect(viewer.sensorStates).toBe(sensorStates);
  });

  it('runs nothing and shows no service bar without sources', async () => {
    const el = await fixture<RRLiveView>(html`<rr-live-view></rr-live-view>`);

    expect(el.shadowRoot!.querySelector('.details-bar')).to.be.null;
    expect(el.shadowRoot!.querySelector('rr-viewer')!.src).to.be.null;
  });

  it('stops the frames and closes the results when the view is left, ending the loop', async () => {
    const frames = fakeFrames();
    const results = fakeResults();

    const el = await mountPair(frames, results);
    await waitFor(el, () => results.asked > 0);

    el.remove();
    const asked = results.asked;
    await new Promise(resolve => setTimeout(resolve, 50));

    expect(frames.stops).toBe(1);
    expect(results.closes).toBe(1);
    // The loop ends on the `null` the stopped source gives, so nothing goes on
    // asking for results against a detached view.
    expect(results.asked).toBe(asked);
  });

  it('opens nothing when the view is left while the frames are being acquired', async () => {
    // Opening the connection for a detached element would leave a loop
    // running on nothing.
    const frames = fakeFrames({ held: true });
    const results = fakeResults();

    const el = await mountPair(frames, results);
    el.remove();
    frames.grant();
    await new Promise(resolve => setTimeout(resolve, 50));

    expect(results.opens).toBe(0);
    expect(results.asked).toBe(0);
  });

  it('survives a result source that rejects, rather than freezing the screen', async () => {
    // `resultFor` is contracted never to reject; a loop that died on one would
    // leave the last answers on screen for the rest of the session, which is
    // the one outcome worse than saying nothing.
    const frames = fakeFrames();
    const results = fakeResults();
    results.failNext = true;

    const el = await mountPair(frames, results);
    await waitFor(el, () => results.asked > 1);

    expect(results.asked).toBeGreaterThan(1);
    const viewer = el.shadowRoot!.querySelector('rr-viewer')!;
    expect(viewer.sensorStates).toBe(sensorStates);
  });

  describe('a source that brings its own frames and its own layout (#331)', () => {
    const SENSORS = [{ id: 'Sservice001', x: 10, y: 20 }];
    const TRACKS = [
      {
        nodes: [
          { x: 0, y: 20, heading: 0 },
          { x: 100, y: 20, heading: 0 },
        ],
      },
    ];
    const LAYOUT = {
      sensors: SENSORS,
      resolution: { width: 640, height: 480 },
      dpt: 20,
      tracks: TRACKS,
      calibrationPoints: [{ px: { x: 30, y: 40 }, world: { x: 0, y: 0, z: 0 } }],
    };

    /**
     * A source that is both, as an occupancy service is: it hands over a
     * picture through `src`, answers it, and declares the layout the answers
     * are keyed on.
     */
    interface Answer {
      src?: string;
      fresh?: boolean;
      detections?: Detection[];
      notice?: string;
      states?: ReadonlyMap<string, SensorState>;
      details?: ServiceDetails;
      /** The frame this answer carried, which Freeze offers (#334). */
      frame?: { id: string; bytes: Blob };
      /** Make `resultFor` reject for this answer, which the contract forbids. */
      fail?: boolean;
    }

    function fakeService(
      answers: Answer[],
      { openError = null as string | null, layoutLate = false } = {}
    ) {
      let turn = -1;
      // `layoutLate` stands in for a manifest that would not read at `open()`
      // and read on the next reconnect.
      let layout: typeof LAYOUT | null = layoutLate ? null : LAYOUT;
      const source = {
        asked: 0,
        /** Each `setPatches` call, in order. */
        patches: [] as boolean[],
        setPatches(on: boolean) {
          source.patches.push(on);
        },
        get layout() {
          return layout;
        },
        /** Stand in for a reconnect that re-read the manifest with a sensor moved. */
        moveSensor(x: number) {
          layout = { ...LAYOUT, sensors: [{ id: 'Sservice001', x, y: 20 }] };
        },
        /** Stand in for a reconnect that read the manifest `open()` could not. */
        readLayout() {
          layout = LAYOUT;
        },
        async start() {},
        stop() {},
        async open() {
          return openError;
        },
        /**
         * Say something new from the next turn on. The last answer queued
         * repeats, so this is what makes a state the test can wait for.
         */
        say(answer: Answer) {
          answers.push(answer);
        },
        // The frame the current answer carried, as the service holds it (#334).
        get shownFrame() {
          return answers[Math.max(turn, 0)]?.frame ?? null;
        },
        close() {},
        async next(): Promise<SourceFrame | null> {
          await new Promise(resolve => setTimeout(resolve, 0));
          // The last answer repeats for the rest of the session, as a service
          // with nothing new to send would.
          turn = Math.min(turn + 1, answers.length - 1);
          const answer = answers[turn];
          return {
            source: {} as CanvasImageSource,
            width: 640,
            height: 480,
            ...(answer.src !== undefined ? { src: answer.src } : {}),
            ...(answer.fresh !== undefined ? { fresh: answer.fresh } : {}),
          };
        },
        async resultFor() {
          const answer = answers[Math.max(turn, 0)];
          source.asked++;
          if (answer.fail) throw new Error('the source broke its contract');
          return {
            ...(answer.detections !== undefined ? { detections: answer.detections } : {}),
            ...(answer.notice !== undefined ? { notice: answer.notice } : {}),
            ...(answer.details !== undefined ? { details: answer.details } : {}),
            sensorStates: answer.states ?? new Map<string, SensorState>(),
          };
        },
      };
      return source satisfies FrameSource & ResultSource;
    }

    const mount = (source: FrameSource & ResultSource) =>
      fixture<RRLiveView>(
        html`<rr-live-view .sources=${{ frames: source, results: source }}></rr-live-view>`
      );

    it('shows the frame through src and draws the layout the source declares', async () => {
      const states = new Map<string, SensorState>([
        ['Sservice001', { state: 'occupied', confidence: 0.8 }],
        ['Sclear00001', { state: 'clear' }],
        ['Sunreported', { state: 'unknown', reason: 'not-reported' }],
        ['Srefused001', { state: 'unknown', serviceReason: 'camera cannot see this sensor' }],
      ]);
      const source = fakeService([{ src: 'blob:one', detections, states }]);

      const el = await mount(source);
      const viewer = el.shadowRoot!.querySelector('rr-viewer')!;
      await waitFor(el, () => viewer.src !== null);

      expect(viewer.src).toBe('blob:one');
      expect(viewer.sensors.map(s => s.id)).toEqual(['Sservice001']);
      expect(viewer.resolution).toEqual({ width: 640, height: 480 });
      expect(viewer.dpt).toBe(20);
      // Each L1 state and reason reaches the viewer as the source gave it.
      expect(viewer.sensorStates).toEqual(states);
      expect(viewer.detections).toEqual(detections);
    });

    it('draws no boxes where the source published no L0', async () => {
      const source = fakeService([{ src: 'blob:one' }]);

      const el = await mount(source);
      const viewer = el.shadowRoot!.querySelector('rr-viewer')!;
      await waitFor(el, () => viewer.src !== null);

      expect(viewer.detections).toEqual([]);
    });

    it('hands the stats bar the service delays the service sent', async () => {
      const delays = {
        since: '2026-11-05T09:58:12.500Z', count: 3, max_ms: 212, median_ms: 45, mean_ms: 47.5, slowest: [], by_load: {},
      };
      const source = fakeService([{ src: 'blob:one', details: { delays } }]);

      const el = await mount(source);
      const stats = el.shadowRoot!.querySelector('rr-stats-bar')!;
      await waitFor(el, () => stats.delays !== null);

      expect(stats.delays).toEqual(delays);
    });

    it('keeps the last picture and shows the notice on a turn with no frame', async () => {
      const shown = new Map<string, SensorState>([['Sservice001', { state: 'clear' }]]);
      const blind = new Map<string, SensorState>([
        ['Sservice001', { state: 'unknown', serviceReason: 'no frames' }],
      ]);
      const source = fakeService([
        { src: 'blob:one', detections, states: shown },
        { fresh: false, notice: 'No picture from the camera', states: blind },
      ]);

      const el = await mount(source);
      const viewer = el.shadowRoot!.querySelector('rr-viewer')!;
      await waitFor(el, () => viewer.src === 'blob:one');
      await waitFor(el, () => source.asked > 1);

      // The picture stays up — it is still the last thing the service sent.
      expect(viewer.src).toBe('blob:one');
      // And nothing else does: no boxes, every sensor unknown with the
      // service's own reason, and the reason on screen.
      expect(viewer.detections).toEqual([]);
      expect(viewer.sensorStates!.get('Sservice001')).toEqual({
        state: 'unknown',
        serviceReason: 'no frames',
      });
      expect(el.shadowRoot!.textContent).to.contain('No picture from the camera');
    });

    it('re-reads the layout every frame, so a sensor that moved reaches the viewer', async () => {
      const source = fakeService([{ src: 'blob:one' }]);

      const el = await mount(source);
      const viewer = el.shadowRoot!.querySelector('rr-viewer')!;
      await waitFor(el, () => viewer.sensors.length > 0);
      expect(viewer.sensors[0].x).toBe(10);

      source.moveSensor(99);
      await waitFor(el, () => viewer.sensors[0]?.x === 99);
      expect(viewer.sensors[0].x).toBe(99);
    });

    it("shows the source's own error", async () => {
      const source = fakeService([{ src: 'blob:one' }], {
        openError: 'the manifest answered 503',
        layoutLate: true,
      });

      const el = await mount(source);
      await waitFor(el, () => (el.shadowRoot!.textContent ?? '').includes('503'));

      const text = el.shadowRoot!.textContent ?? '';
      expect(text).to.contain('503');
    });

    it('drops that error once the source answers from a layout after all', async () => {
      // A service whose manifest failed at `open()` and read on the next
      // reconnect was prepared after all, and must not keep the notice saying
      // it could not be read.
      const source = fakeService([{ src: 'blob:one' }], {
        openError: 'the manifest answered 503',
        layoutLate: true,
      });

      const el = await mount(source);
      await waitFor(el, () => (el.shadowRoot!.textContent ?? '').includes('503'));

      source.readLayout();
      await waitFor(el, () => !(el.shadowRoot!.textContent ?? '').includes('503'));

      expect(el.shadowRoot!.textContent).to.not.contain('503');
      expect(el.shadowRoot!.querySelector('rr-viewer')!.sensors).toHaveLength(1);
    });

    it('shows no notice while the service answers', async () => {
      const source = fakeService([{ src: 'blob:one' }]);

      const el = await mount(source);
      await waitFor(el, () => el.shadowRoot!.querySelector('rr-viewer')!.src !== null);

      expect(el.shadowRoot!.querySelector('.notice')).to.be.null;
    });

    // Nothing stands in for the service's layout before it arrives (#353).
    describe('with no layout from the service yet (#353)', () => {
      it('draws no sensors and no DPT, then draws the layout once it arrives', async () => {
        const source = fakeService([{ src: 'blob:one' }], { layoutLate: true });

        const el = await mount(source);
        const viewer = el.shadowRoot!.querySelector('rr-viewer')!;
        await waitFor(el, () => viewer.src !== null);

        expect(viewer.sensors).toEqual([]);
        expect(viewer.dpt).to.be.null;
        expect(viewer.resolution).toEqual({ width: 1920, height: 1080 });

        source.readLayout();
        await waitFor(el, () => viewer.sensors.length > 0);

        expect(viewer.sensors).toEqual(SENSORS);
        expect(viewer.dpt).toBe(20);
        expect(viewer.resolution).toEqual({ width: 640, height: 480 });
      });

      it('draws no sensors while the manifest read keeps failing', async () => {
        const source = fakeService([{ src: 'blob:one' }], {
          openError: 'the manifest answered 503',
          layoutLate: true,
        });

        const el = await mount(source);
        const viewer = el.shadowRoot!.querySelector('rr-viewer')!;

        for (let turn = 0; turn < 4; turn++) {
          const asked = source.asked;
          await waitFor(el, () => source.asked > asked);
          expect(viewer.sensors).toEqual([]);
          expect(viewer.dpt).to.be.null;
        }
      });

      it('gives the Details panel no sensors either', async () => {
        const source = fakeService([{ src: 'blob:one' }], { layoutLate: true });

        const el = await mount(source);
        await waitFor(el, () => source.asked > 0);
        [...el.shadowRoot!.querySelectorAll('button')]
          .find(b => b.textContent!.trim() === 'Details')!
          .click();
        await el.updateComplete;

        expect(el.shadowRoot!.querySelector('rr-service-details')!.sensors).toEqual([]);
      });
    });

    describe('Freeze (#334)', () => {
      const button = (el: RRLiveView, label: string) =>
        [...el.shadowRoot!.querySelectorAll('button')].find(b => b.textContent!.trim() === label);
      const freeze = (el: RRLiveView) => button(el, 'Freeze');

      /** Every `rr-frame-add` the view sent, in order. */
      function adds(el: RRLiveView) {
        const seen: FrameAddDetail[] = [];
        el.addEventListener('rr-frame-add', e => seen.push((e as CustomEvent<FrameAddDetail>).detail));
        return seen;
      }

      const frame = (id: string, text: string) => ({ id, bytes: new Blob([text]) });

      it('stands beside Details and sends the frame on screen, with the feed running', async () => {
        const onScreen = frame('f-1', 'first frame');
        const source = fakeService([{ src: 'blob:one', frame: onScreen }]);

        const el = await mount(source);
        const sent = adds(el);
        await waitFor(el, () => freeze(el)?.disabled === false);

        // Details first, as #332 put it there; Freeze is the second button of
        // the same bar.
        const bar = [...el.shadowRoot!.querySelectorAll('.details-bar button')];
        expect(bar.map(b => b.textContent!.trim())).toEqual(['Details', 'Freeze', 'Reset']);

        const turns = source.asked;
        freeze(el)!.click();
        await el.updateComplete;

        expect(sent).toHaveLength(1);
        // The bytes as the source holds them, and the id of the answer they
        // came in — the view reads neither.
        expect(sent[0].bytes).toBe(onScreen.bytes);
        expect(sent[0].frameId).toBe('f-1');

        // The picture does not stop: the loop goes on asking and the viewer
        // goes on being handed frames.
        await waitFor(el, () => source.asked > turns + 1);
        expect(source.asked).toBeGreaterThan(turns + 1);
        expect(el.shadowRoot!.querySelector('rr-viewer')!.src).toBe('blob:one');
      });

      it('is disabled before the first frame, on an answer with none, and enabled by the next', async () => {
        const source = fakeService([{ src: 'blob:one', frame: frame('f-1', 'first') }]);

        const el = await mount(source);
        // The first answer is a macrotask away, so this is the state before
        // any frame has arrived.
        expect(freeze(el)!.disabled).toBe(true);

        await waitFor(el, () => freeze(el)!.disabled === false);
        expect(freeze(el)!.disabled).toBe(false);

        // An answer with only the `json` part: the picture stays on screen and
        // it is out of date, so there is nothing to add.
        source.say({ fresh: false, notice: 'No picture from the camera' });
        await waitFor(el, () => freeze(el)!.disabled);
        expect(freeze(el)!.disabled).toBe(true);
        expect(el.shadowRoot!.querySelector('rr-viewer')!.src).toBe('blob:one');

        // A failed request is the same answer from the view's side.
        source.say({ fresh: false, notice: 'Cannot reach the occupancy service' });
        await waitFor(el, () => source.asked > 2);
        expect(freeze(el)!.disabled).toBe(true);

        source.say({ src: 'blob:two', frame: frame('f-2', 'second') });
        await waitFor(el, () => freeze(el)!.disabled === false);
        expect(freeze(el)!.disabled).toBe(false);
      });

      it('offers the picture on screen even while the answers are being skipped', async () => {
        // `resultFor` is contracted never to reject and the loop skips a frame
        // that does: the frame on offer therefore goes with the **picture**,
        // not with the answers, or Freeze could add a frame nobody is looking
        // at.
        vi.spyOn(console, 'error').mockImplementation(() => {});
        const second = frame('f-2', 'second frame');
        const source = fakeService([{ src: 'blob:one', frame: frame('f-1', 'first frame') }]);

        const el = await mount(source);
        const sent = adds(el);
        await waitFor(el, () => freeze(el)?.disabled === false);

        source.say({ src: 'blob:two', frame: second, fail: true });
        const viewer = el.shadowRoot!.querySelector('rr-viewer')!;
        await waitFor(el, () => viewer.src === 'blob:two');

        freeze(el)!.click();
        await el.updateComplete;

        expect(sent).toHaveLength(1);
        expect(sent[0].frameId).toBe('f-2');
        expect(sent[0].bytes).toBe(second.bytes);
      });

      it('sends nothing while there is no frame to send', async () => {
        const source = fakeService([{ fresh: false, notice: 'No picture from the camera' }]);

        const el = await mount(source);
        const sent = adds(el);
        await waitFor(el, () => source.asked > 1);

        freeze(el)!.click();
        await el.updateComplete;

        expect(sent).toEqual([]);
      });
    });

    describe('Reset and the detector interval (rails49/occupancy-service#188)', () => {
      const button = (el: RRLiveView, label: string) =>
        [...el.shadowRoot!.querySelectorAll('button')].find(b => b.textContent!.trim() === label);
      const interval = (el: RRLiveView) =>
        el.shadowRoot!.querySelector<HTMLInputElement>('.details-bar input');
      const notices = (el: RRLiveView) =>
        [...el.shadowRoot!.querySelectorAll('.notice')].map(n => n.textContent!.replace(/\s+/g, ' ').trim());
      const detector = (every_s?: number, paused = false): ServiceDetails => ({
        detector: every_s === undefined ? { state: 'ok' } : { state: 'ok', every_s, paused },
      });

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

      /** Type `value` into the interval field, as a person does: focus first. */
      function type(el: RRLiveView, value: string) {
        const input = interval(el)!;
        input.focus();
        input.value = value;
        return input;
      }

      it('Reset sends the reset request', async () => {
        const source = fakeService([{ src: 'blob:one', details: detector(10) }]);
        const el = await mount(source);
        await waitFor(el, () => source.asked > 0);

        button(el, 'Reset')!.click();
        await waitFor(el, () => written.length > 0);

        expect(written).toHaveLength(1);
        expect(written[0].url).toBe('/live/delays/reset');
        expect(written[0].init.method).toBe('POST');
      });

      it('shows the interval the service is using now', async () => {
        const source = fakeService([{ src: 'blob:one', details: detector(10) }]);
        const el = await mount(source);
        await waitFor(el, () => interval(el) !== null);

        expect(interval(el)!.value).toBe('10');

        source.say({ src: 'blob:two', details: detector(2.5) });
        await waitFor(el, () => interval(el)!.value === '2.5');
        expect(interval(el)!.value).toBe('2.5');
      });

      it('sends the entered seconds on Enter', async () => {
        const source = fakeService([{ src: 'blob:one', details: detector(10) }]);
        const el = await mount(source);
        await waitFor(el, () => interval(el) !== null);

        type(el, '2').dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }));
        await waitFor(el, () => written.length > 0);

        // Enter takes the focus off the field, and that blur sends nothing more.
        expect(written).toHaveLength(1);
        expect(written[0].url).toBe('/live/detect-every');
        expect(written[0].init.method).toBe('PUT');
        expect(JSON.parse(written[0].init.body as string)).toEqual({ seconds: 2 });
      });

      it('sends the entered seconds on blur', async () => {
        const source = fakeService([{ src: 'blob:one', details: detector(10) }]);
        const el = await mount(source);
        await waitFor(el, () => interval(el) !== null);

        type(el, '0.5').blur();
        await waitFor(el, () => written.length > 0);

        expect(written.map(w => w.url)).toEqual(['/live/detect-every']);
        expect(JSON.parse(written[0].init.body as string)).toEqual({ seconds: 0.5 });
      });

      it('sends nothing when the field leaves with the interval in use', async () => {
        const source = fakeService([{ src: 'blob:one', details: detector(10) }]);
        const el = await mount(source);
        await waitFor(el, () => interval(el) !== null);

        type(el, '10').blur();
        await waitFor(el, () => source.asked > 3);

        expect(written).toEqual([]);
      });

      it('sends nothing for an empty or non-numeric entry, and puts the interval in use back', async () => {
        const source = fakeService([{ src: 'blob:one', details: detector(10) }]);
        const el = await mount(source);
        await waitFor(el, () => interval(el) !== null);

        for (const entry of ['', 'abc']) {
          const input = type(el, entry);
          input.blur();
          await waitFor(el, () => input.value === '10');
          expect(input.value).toBe('10');
        }
        const turns = source.asked;
        await waitFor(el, () => source.asked > turns + 2);
        expect(written).toEqual([]);
      });

      it('is hidden without a detector, with one that failed, and without `every_s`', async () => {
        const cases: (ServiceDetails | undefined)[] = [
          undefined,
          {},
          { detector: { state: 'failed' } },
          detector(),
        ];
        for (const details of cases) {
          const source = fakeService([{ src: 'blob:one', ...(details ? { details } : {}) }]);
          const el = await mount(source);
          await waitFor(el, () => source.asked > 1);

          expect(interval(el), JSON.stringify(details)).to.be.null;
          expect(button(el, 'Detector'), JSON.stringify(details)).to.be.undefined;
          // Reset stands whatever the detector is.
          expect(button(el, 'Reset')).to.not.be.undefined;
        }
      });

      it("shows the service's reason for a refused interval, and keeps it over the next answers", async () => {
        answer = () => jsonAnswer({ error: 'detector/none' }, 409);
        const source = fakeService([{ src: 'blob:one', details: detector(10) }]);
        const el = await mount(source);
        await waitFor(el, () => interval(el) !== null);

        type(el, '2').blur();
        await waitFor(el, () => notices(el).some(n => n.includes('detector/none')));
        const turns = source.asked;
        await waitFor(el, () => source.asked > turns + 2);

        expect(notices(el).filter(n => n.includes('detector/none'))).toHaveLength(1);
        // The field goes back to the interval in use.
        expect(interval(el)!.value).toBe('10');
      });

      it('shows the Detector button just before the interval, pressed while the detector runs', async () => {
        const source = fakeService([{ src: 'blob:one', details: detector(10) }]);
        const el = await mount(source);
        await waitFor(el, () => button(el, 'Detector') !== undefined);

        const toggle = button(el, 'Detector')!;
        expect(toggle.getAttribute('aria-pressed')).toBe('true');
        expect(toggle.nextElementSibling).toBe(interval(el)!.closest('label'));

        source.say({ src: 'blob:two', details: detector(10, true) });
        await waitFor(el, () => button(el, 'Detector')!.getAttribute('aria-pressed') === 'false');
        expect(button(el, 'Detector')!.getAttribute('aria-pressed')).toBe('false');
        // The interval stays editable while paused.
        expect(interval(el)!.disabled).toBe(false);
      });

      it('sends a pause for a running detector, and a resume for a paused one', async () => {
        for (const [paused, sent] of [
          [false, true],
          [true, false],
        ]) {
          written = [];
          const source = fakeService([{ src: 'blob:one', details: detector(10, paused) }]);
          const el = await mount(source);
          await waitFor(el, () => button(el, 'Detector') !== undefined);

          button(el, 'Detector')!.click();
          await waitFor(el, () => written.length > 0);

          expect(written).toHaveLength(1);
          expect(written[0].url).toBe('/live/detect-paused');
          expect(written[0].init.method).toBe('PUT');
          expect(JSON.parse(written[0].init.body as string)).toEqual({ paused: sent });
        }
      });

      it("shows the service's reason for a refused pause, and the state in use", async () => {
        answer = () => jsonAnswer({ error: 'detector/none' }, 409);
        const source = fakeService([{ src: 'blob:one', details: detector(10) }]);
        const el = await mount(source);
        await waitFor(el, () => button(el, 'Detector') !== undefined);

        button(el, 'Detector')!.click();
        await waitFor(el, () => notices(el).some(n => n.includes('detector/none')));
        const turns = source.asked;
        await waitFor(el, () => source.asked > turns + 2);

        expect(notices(el).filter(n => n.includes('detector/none'))).toHaveLength(1);
        expect(el.shadowRoot!.querySelector('.notice.refusing')!.textContent).to.contain('pause the detector');
        expect(button(el, 'Detector')!.getAttribute('aria-pressed')).toBe('true');
      });

      it('shows a write the network failed as a refusal', async () => {
        answer = () => {
          throw new TypeError('Failed to fetch');
        };
        const source = fakeService([{ src: 'blob:one', details: detector(10) }]);
        const el = await mount(source);
        await waitFor(el, () => source.asked > 0);

        button(el, 'Reset')!.click();
        await waitFor(el, () => notices(el).some(n => n.includes('Failed to fetch')));

        expect(el.shadowRoot!.querySelector('.notice.refusing')!.textContent).to.contain('Cannot reach');
      });

      it("shows the service's reason for a refused reset, and clears it when a write takes", async () => {
        answer = () => new Response(null, { status: 403 });
        const source = fakeService([{ src: 'blob:one', details: detector(10) }]);
        const el = await mount(source);
        await waitFor(el, () => source.asked > 0);

        button(el, 'Reset')!.click();
        await waitFor(el, () => notices(el).some(n => n.includes('403')));
        expect(notices(el).filter(n => n.includes('403'))).toHaveLength(1);
        // A refusal, in the danger colours.
        expect(el.shadowRoot!.querySelector('.notice.refusing')!.textContent).to.contain('403');

        answer = () => new Response(null, { status: 204 });
        button(el, 'Reset')!.click();
        await waitFor(el, () => !notices(el).some(n => n.includes('403')));
        expect(notices(el)).toEqual([]);
      });
    });

    describe('Details (#332)', () => {
      const detailsButton = (el: RRLiveView) =>
        [...el.shadowRoot!.querySelectorAll('button')].find(b => b.textContent!.trim() === 'Details');
      const panel = (el: RRLiveView) => el.shadowRoot!.querySelector('rr-service-details');

      it('opens a panel with what the service sent, asking for patches while it is open', async () => {
        const states = new Map<string, SensorState>([['Sservice001', { state: 'clear' }]]);
        const details: ServiceDetails = { scores: new Map([['Sservice001', 0.1]]) };
        const source = fakeService([{ src: 'blob:one', states, details }]);

        const el = await mount(source);
        await waitFor(el, () => source.asked > 0);
        expect(panel(el)).to.be.null;
        expect(detailsButton(el)!.getAttribute('aria-pressed')).toBe('false');

        detailsButton(el)!.click();
        await el.updateComplete;
        expect(source.patches).toEqual([false, true]);
        expect(detailsButton(el)!.getAttribute('aria-pressed')).toBe('true');
        expect(panel(el)!.details).toBe(details);
        expect(panel(el)!.sensors).toEqual(SENSORS);
        expect(panel(el)!.states).toBe(states);

        detailsButton(el)!.click();
        await el.updateComplete;
        expect(source.patches).toEqual([false, true, false]);
        expect(panel(el)).to.be.null;
      });

      it('draws the tracks and calibration points only while the panel is open', async () => {
        const source = fakeService([{ src: 'blob:one' }]);

        const el = await mount(source);
        const viewer = el.shadowRoot!.querySelector('rr-viewer')!;
        await waitFor(el, () => source.asked > 0);
        expect(viewer.tracks).toEqual([]);
        expect(viewer.calibrationPoints).toEqual([]);

        detailsButton(el)!.click();
        await el.updateComplete;
        expect(viewer.tracks).toEqual(TRACKS);
        expect(viewer.calibrationPoints).toEqual(LAYOUT.calibrationPoints);

        detailsButton(el)!.click();
        await el.updateComplete;
        expect(viewer.tracks).toEqual([]);
        expect(viewer.calibrationPoints).toEqual([]);
      });

      it('is closed each time the view opens', async () => {
        const source = fakeService([{ src: 'blob:one' }]);

        const first = await mount(source);
        await waitFor(first, () => source.asked > 0);
        detailsButton(first)!.click();
        first.remove();

        const second = await mount(source);
        await waitFor(second, () => source.asked > 1);
        expect(panel(second)).to.be.null;
        // The same object, so it is told to stop asking for patches.
        expect(source.patches.at(-1)).toBe(false);
      });
    });

    describe('the divider above the Details panel (#398)', () => {
      /** The view's box: 700 px tall, with its bottom edge at 740. */
      const BOX = { top: 40, bottom: 740, height: 700 } as DOMRect;

      const panel = (el: RRLiveView) => el.shadowRoot!.querySelector('rr-service-details');
      const divider = (el: RRLiveView) => el.shadowRoot!.querySelector('look-gap');
      const height = (el: RRLiveView) => panel(el)!.style.getPropertyValue('--details-height');

      async function pressDetails(el: RRLiveView) {
        [...el.shadowRoot!.querySelectorAll('button')]
          .find(b => b.textContent!.trim() === 'Details')!
          .click();
        await el.updateComplete;
      }

      /** The view with the panel showing. */
      async function open() {
        const source = fakeService([{ src: 'blob:one' }]);
        const el = await mount(source);
        await waitFor(el, () => source.asked > 0);
        el.getBoundingClientRect = () => BOX;
        await pressDetails(el);
        return el;
      }

      /**
       * A drag of the divider to a client height. jsdom has no `PointerEvent`:
       * a `MouseEvent` carries what `look-gap` reads.
       */
      async function drag(el: RRLiveView, y: number) {
        for (const type of ['pointerdown', 'pointermove', 'pointerup']) {
          divider(el)!.dispatchEvent(new MouseEvent(type, { button: 0, clientX: 300, clientY: y }));
        }
        await el.updateComplete;
      }

      afterEach(() => localStorage.clear());

      it('sits between the picture and the panel while the panel shows', async () => {
        const el = await open();

        expect(divider(el)!.getAttribute('axis')).toBe('y');
        const strip = divider(el)!.parentElement!;
        expect(strip.previousElementSibling).toBe(el.shadowRoot!.querySelector('rr-viewer'));
        expect(strip.nextElementSibling).toBe(panel(el));

        await pressDetails(el);
        expect(divider(el)).toBeNull();
      });

      it("sets the panel's height from the view's bottom edge when dragged", async () => {
        const el = await open();
        expect(height(el)).toBe('');
        expect(panel(el)!.classList.contains('dragged')).toBe(false);

        await drag(el, 440);

        expect(height(el)).toBe('300px');
        expect(panel(el)!.classList.contains('dragged')).toBe(true);
      });

      it('holds the height to a least of 96 px and leaves the rest of the view 192 px', async () => {
        const el = await open();

        await drag(el, 735);
        expect(height(el)).toBe('96px');

        await drag(el, 45);
        expect(height(el)).toBe('508px');
      });

      it('keeps the dragged height while the panel is hidden', async () => {
        const el = await open();
        await drag(el, 440);

        await pressDetails(el);
        await pressDetails(el);

        expect(height(el)).toBe('300px');
      });

      it('opens the panel at the dragged height after a reload', async () => {
        const first = await open();
        await drag(first, 440);
        expect(localStorage.getItem('occupancy.details')).toBe('300');
        first.remove();

        const second = await open();

        expect(height(second)).toBe('300px');
      });
    });
  });

  describe('Details over a service\'s multipart answers (#332)', () => {
    // The real `occupancyService` under the view, with `fetch` stubbed by
    // multipart bodies built byte by byte, so each field travels the whole
    // way: `readLatest`, the source's object URLs, the view, the panel.
    const fileGlobals = useNodeFileGlobals();
    beforeAll(() => fileGlobals.install());
    afterAll(() => fileGlobals.restore());

    const ID = 'C3"A';
    const TRACK = { nodes: [{ x: 0, y: 20, heading: 0 }, { x: 100, y: 20, heading: 0 }] };
    const SENSORS = [
      { id: ID, x: 10, y: 20 },
      { id: 'C3.B', x: 60, y: 20 },
    ];
    const MANIFEST = {
      version: 5,
      id: 'archive',
      layout: {
        name: 'Served',
        scale: 'N',
        calibration: {
          points: [
            { px: { x: 0, y: 0 }, world: { x: 0, y: 0, z: 0 } },
            { px: { x: 100, y: 0 }, world: { x: 10, y: 0, z: 0 } },
          ],
        },
        tracks: [TRACK],
      },
      camera: { resolution: { width: 640, height: 480 } },
      reference: 'ref.jpg',
    };

    class QuietEventSource {
      onopen = null;
      onerror = null;
      close() {}
    }

    let asked: string[];
    let extra: Record<string, unknown>;
    /** The spies this block makes, restored one by one: `vi.restoreAllMocks` would also strip `setup.ts`'s `ResizeObserver` and `toast()` stubs. */
    let spies: { mockRestore(): void }[];

    beforeEach(() => {
      asked = [];
      extra = {};
      let frame = 0;
      vi.stubGlobal('EventSource', QuietEventSource);
      let made = 0;
      spies = [
        vi.spyOn(URL, 'createObjectURL').mockImplementation(() => `blob:made-${made++}`),
        vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {}),
        vi.spyOn(console, 'warn').mockImplementation(() => {}),
      ];
      HTMLImageElement.prototype.decode = () => Promise.resolve();
      vi.stubGlobal(
        'fetch',
        vi.fn(async (url: string) => {
          asked.push(url);
          if (url.endsWith('manifest.json')) return jsonAnswer(MANIFEST);
          if (url.endsWith('sensors.json')) return jsonAnswer({ sensors: SENSORS });
          // Paced like `after` at a service, so the loop does not spin.
          await new Promise(resolve => setTimeout(resolve, 5));
          const patches = url.includes('patches=1');
          const payload = {
            version: 1,
            frame_id: `f-${++frame}`,
            captured_at: '2026-11-05T10:00:01.500Z',
            l1: { [ID]: { state: 'clear' }, 'C3.B': { state: 'clear' } },
            scores: { [ID]: 0.02 },
            threshold: 0.45,
            changes: { [ID]: 7 },
            timings: { classify_ms: 31, rate_fps: 14.5 },
            camera: { state: 'ok', frame_age_ms: 20 },
            drift: { px: 0, alignment: [1, 0, 0, 0, 1, 0, 0, 0, 1], error_px: 0.4, tolerance_px: 9.75, past: false },
            last_messages: { [ID]: { occupancy: { message: 'ON', time: '2026-11-05T10:15:30Z' } } },
            // `C3.B` names a part the answer lacks, so its cell is empty.
            ...(patches ? { patches: { [ID]: 'patch-0', 'C3.B': 'patch-9' } } : {}),
            ...extra,
          };
          const parts = patches ? [{ name: 'patch-0', bytes: new Uint8Array([1, 2, 3]) }] : [];
          return multipartAnswer(payload, undefined, parts);
        })
      );
    });

    afterEach(() => {
      vi.unstubAllGlobals();
      for (const spy of spies) spy.mockRestore();
    });

    const mountService = () => {
      const service = occupancyService('/live');
      return fixture<RRLiveView>(
        html`<rr-live-view
          .sources=${{ frames: service, results: service }}
        ></rr-live-view>`
      );
    };
    const latest = () => asked.filter(url => url.includes('/latest'));
    const patchImg = (el: RRLiveView) =>
      el.shadowRoot!.querySelector('rr-service-details')?.shadowRoot!.querySelector('img') ?? null;

    it('shows each sensor\'s patch and fields while open, and asks for patches only then', async () => {
      const el = await mountService();
      await waitFor(el, () => latest().length > 1);
      expect(latest().some(url => url.includes('patches=1'))).toBe(false);

      el.shadowRoot!.querySelector<HTMLButtonElement>('.details-bar button')!.click();
      await waitFor(el, () => patchImg(el) !== null);

      const panel = el.shadowRoot!.querySelector('rr-service-details')!.shadowRoot!;
      expect(patchImg(el)!.getAttribute('src')).to.match(/^blob:made-/);
      // One patch: `C3.B`'s part is missing.
      expect(panel.querySelectorAll('img')).toHaveLength(1);
      const text = panel.textContent!.replace(/\s+/g, ' ');
      for (const sent of [
        '0.02', // scores
        '0.45', // threshold
        '7', // changes
        'classify 31.0 ms',
        'service 14.5 fps',
        'ok', // camera
        '20 ms', // frame age
        'moved 0.0 px, error 0.4 px within 9.8 px',
        'occupancy: ON',
      ]) {
        expect(text).to.contain(sent);
      }
      expect(el.shadowRoot!.querySelector('rr-viewer')!.tracks).toEqual([TRACK]);

      el.shadowRoot!.querySelector<HTMLButtonElement>('.details-bar button')!.click();
      await el.updateComplete;
      const closedAt = latest().length;
      await waitFor(el, () => latest().length > closedAt + 1);
      // One request may have left before the click; none after it asks.
      expect(latest().slice(closedAt + 1).some(url => url.includes('patches=1'))).toBe(false);
    });

    describe('drawn through `drift.alignment` (#409)', () => {
      const SHIFT = [1, 0, 5, 0, 1, -3, 0, 0, 1];
      const BOX = { centre: { x: 30, y: 20 }, length: 40, width: 19, angle: 0, class: 'boxcar', confidence: 0.9 };
      const l0 = { frame_id: 'f-0', captured_at: '2026-11-05T10:00:01.400Z', detections: [BOX] };

      /** The view with Details open, once the viewer has a box to draw. */
      const opened = async () => {
        const el = await mountService();
        const viewer = el.shadowRoot!.querySelector('rr-viewer')!;
        el.shadowRoot!.querySelector<HTMLButtonElement>('.details-bar button')!.click();
        await waitFor(el, () => viewer.detections.length > 0 && viewer.tracks.length > 0);
        return viewer;
      };
      const POINTS = MANIFEST.layout.calibration.points;

      it('draws sensors, tracks, calibration points and L0 boxes where the alignment puts them', async () => {
        extra = { l0, drift: { px: 5.8, alignment: SHIFT, error_px: 0.4, tolerance_px: 9.75, past: false } };
        const viewer = await opened();

        expect(viewer.sensors).toEqual([
          { id: ID, x: 15, y: 17 },
          { id: 'C3.B', x: 65, y: 17 },
        ]);
        expect(viewer.tracks).toEqual([
          { nodes: [{ x: 5, y: 17, heading: 0 }, { x: 105, y: 17, heading: 0 }] },
        ]);
        expect(viewer.detections).toEqual([{ ...BOX, centre: { x: 35, y: 17 } }]);
        expect(viewer.calibrationPoints).toEqual([
          { ...POINTS[0], px: { x: 5, y: -3 } },
          { ...POINTS[1], px: { x: 105, y: -3 } },
        ]);
      });

      it('draws them through a tilted alignment', async () => {
        // w = 0.001·x + 1: (10, 20) has w = 1.01, and the box's centre (30, 20)
        // has w = 1.03, where a heading of 0 turns to −atan(0.02).
        const tilt = [1, 0, 0, 0, 1, 0, 0.001, 0, 1];
        extra = { l0, drift: { px: 0.6, alignment: tilt, error_px: 0.4, tolerance_px: 9.75, past: false } };
        const viewer = await opened();

        expect(viewer.sensors[0].x).toBeCloseTo(9.901, 3);
        expect(viewer.sensors[0].y).toBeCloseTo(19.802, 3);
        expect(viewer.detections[0].centre.x).toBeCloseTo(29.126, 3);
        expect(viewer.detections[0].angle).toBeCloseTo(-0.019997, 5);
      });

      it('draws them through an alignment past the tolerance too', async () => {
        extra = { l0, drift: { px: 5.8, alignment: SHIFT, error_px: 11, tolerance_px: 9.75, past: true } };
        const viewer = await opened();
        expect(viewer.sensors[0]).toEqual({ id: ID, x: 15, y: 17 });
      });

      for (const [name, drift] of [
        ['a failed fit', { failed: 'too few usable blocks', tolerance_px: 9.75, past: true }],
        ['an unmeasured drift', { unmeasured: 'no reference image' }],
        ['no drift', undefined],
      ] as const) {
        it(`draws them as the manifest has them with ${name}`, async () => {
          extra = { l0, drift };
          const viewer = await opened();

          expect(viewer.sensors).toEqual(SENSORS);
          expect(viewer.tracks).toEqual([TRACK]);
          expect(viewer.calibrationPoints).toEqual(POINTS);
          expect(viewer.detections).toEqual([BOX]);
        });
      }
    });

    it('keeps L1 on the viewer when an optional field has the wrong shape', async () => {
      extra = { scores: 'all of them' };
      const el = await mountService();
      const viewer = el.shadowRoot!.querySelector('rr-viewer')!;
      await waitFor(el, () => viewer.sensorStates!.size > 0);

      expect(viewer.sensorStates!.get(ID)).toEqual({ state: 'clear' });
      el.shadowRoot!.querySelector<HTMLButtonElement>('.details-bar button')!.click();
      await waitFor(el, () => patchImg(el) !== null);
      const text = el.shadowRoot!.querySelector('rr-service-details')!.shadowRoot!.textContent!;
      expect(text).to.not.contain('Score');
    });
  });
});

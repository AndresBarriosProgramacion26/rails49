import { describe, it, expect, vi, afterAll, afterEach, beforeAll, beforeEach } from 'vitest';
import type { ManifestData } from '@rails49/r49';
import { occupancyService } from '../src/occupancyService.js';
import { LATEST_TIMEOUT_MS } from '../src/liveContract.js';
import type { SourceFrame } from '../src/liveSources.js';
import {
  FRAME_BYTES,
  errorAnswer,
  htmlAnswer,
  jsonAnswer,
  multipartAnswer,
  useNodeFileGlobals,
} from './liveFixture.js';
import { jpeg, xmpApp1 } from './jpegFixture.js';

// The service as a source (#331): a stubbed `fetch` over real multipart bodies,
// a fake `EventSource` — jsdom has none — and a stubbed `decode`, which jsdom
// does not implement either. What is real here is the whole of the object's
// own behaviour: which URL it asks, what it does with each answer, which
// sensors it keys on, and what it releases when the view is left.

const fileGlobals = useNodeFileGlobals();
beforeAll(() => fileGlobals.install());
afterAll(() => fileGlobals.restore());

const BASE = '/live';

const SENSOR_A = 'Sserviceaaa';
const SENSOR_B = 'Sservicebbb';

const DETECTION = {
  centre: { x: 100, y: 200 },
  length: 180,
  width: 42,
  angle: 0,
  class: 'stock',
  confidence: 0.84,
};

/** An archive the service would serve: its manifest, and its sensors with `x` for the first. */
function served(x = 10) {
  return { manifest: manifest(), sensors: [
    { id: SENSOR_A, x, y: 20 },
    { id: SENSOR_B, x: 60, y: 70 },
  ] };
}

/** A version 5 manifest the service would answer with. */
function manifest(): ManifestData {
  return {
    version: 5,
    id: 'archive',
    layout: {
      name: 'Served Layout',
      scale: 'N',
      // 100 px over 10 model mm in N scale: DPT 89.6875.
      calibration: {
        points: [
          { px: { x: 0, y: 0 }, world: { x: 0, y: 0, z: 0 } },
          { px: { x: 100, y: 0 }, world: { x: 10, y: 0, z: 0 } },
        ],
      },
    },
    camera: { resolution: { width: 640, height: 480 } },
    reference: 'ref.jpg',
  };
}

const DPT = 89.6875;

/** A full `latest` payload, with every L1 state and an `l0`. */
function payload(id = 'f-1') {
  return {
    version: 1,
    frame_id: id,
    captured_at: '2026-11-05T10:00:01.500Z',
    l1: {
      [SENSOR_A]: { state: 'occupied', confidence: 0.66 },
      [SENSOR_B]: { state: 'clear' },
      // A sensor the service reported and the manifest does not have. Nothing
      // draws it, so nothing may key on it.
      Sstranger001: { state: 'occupied', confidence: 0.99 },
    },
    l0: {
      frame_id: 'f-0',
      captured_at: '2026-11-05T10:00:01.200Z',
      detections: [DETECTION],
    },
  };
}

/** The json part with no frame: every sensor `unknown` with the service's reason. */
function noFrame() {
  return {
    version: 1,
    frame_id: null,
    captured_at: null,
    l1: {
      [SENSOR_A]: { state: 'unknown', reason: 'no frames' },
      [SENSOR_B]: { state: 'unknown', reason: 'no frames' },
    },
    l0: { frame_id: 'f-0', captured_at: '2026-11-05T10:00:01.200Z', detections: [DETECTION] },
  };
}

/** Every `EventSource` the module opened, with the hooks a test fires by hand. */
class FakeEventSource {
  static opened: FakeEventSource[] = [];
  readyState = 0;
  closed = false;
  onopen: (() => void) | null = null;
  onerror: (() => void) | null = null;
  onmessage: ((event: MessageEvent) => void) | null = null;
  readonly listened: string[] = [];
  readonly url: string;

  constructor(url: string) {
    this.url = url;
    FakeEventSource.opened.push(this);
  }

  addEventListener(type: string) {
    this.listened.push(type);
  }

  close() {
    this.closed = true;
    this.readyState = 2;
  }

  /** The server accepted the connection. */
  connect() {
    this.readyState = 1;
    this.onopen?.();
  }

  /** A failure, either the kind EventSource retries or the kind it does not. */
  fail({ permanent }: { permanent: boolean }) {
    this.readyState = permanent ? 2 : 0;
    this.onerror?.();
  }
}

describe('occupancyService', () => {
  let answers: Response[];
  let asked: string[];
  /** What each read of the manifest answers: an archive {@link served}, or a `Response`. */
  let manifests: (ReturnType<typeof served> | Response)[];
  /** The archive the last read of the manifest served, whose sensors the sensors file answers. */
  let last: ReturnType<typeof served>;
  let created: string[];
  let revoked: string[];
  let decodes: { resolve: () => void }[];

  /**
   * Hand out the queued answers for `latest`, repeating the last one.
   *
   * **Each is handed over as a `clone()`.** A body can be read once, and the
   * last answer queued is meant to repeat for the rest of the session — handing
   * back the same `Response` twice would make the second read fail and send the
   * object down its failure path, which is a different test than the one being
   * written.
   */
  function stubFetch() {
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string, init?: { signal?: AbortSignal }) => {
        asked.push(url);
        if (url === `${BASE}/archive/sensors.json`) return jsonAnswer({ sensors: last.sensors });
        if (url.startsWith(`${BASE}/archive/`)) {
          if (manifests.length === 0) manifests.push(served());
          // The last one queued repeats, as a service answering the same
          // manifest over and over would.
          const next = manifests.length > 1 ? manifests.shift()! : manifests[0];
          if (next instanceof Response) return next.clone();
          last = next;
          return jsonAnswer(next.manifest);
        }
        const answer = answers.length > 1 ? answers.shift()! : answers[0];
        if (answer === undefined) {
          // Nothing queued: hang until aborted, which is what long-polling a
          // service that never answers looks like.
          return new Promise<Response>((_, reject) => {
            init?.signal?.addEventListener('abort', () =>
              reject(new DOMException('Aborted', 'AbortError'))
            );
          });
        }
        return answer.clone();
      })
    );
  }

  beforeEach(() => {
    answers = [];
    asked = [];
    manifests = [];
    created = [];
    revoked = [];
    decodes = [];
    FakeEventSource.opened = [];
    vi.stubGlobal('EventSource', FakeEventSource);
    // Per test, so a test can tell one handle from another: the global in
    // `setup.ts` returns `undefined` for every call.
    vi.spyOn(URL, 'createObjectURL').mockImplementation(() => {
      const url = `blob:frame-${created.length}`;
      created.push(url);
      return url;
    });
    vi.spyOn(URL, 'revokeObjectURL').mockImplementation(url => revoked.push(url));
    // jsdom implements neither `decode` nor layout, so the decoded size is 0
    // here — nothing reads it.
    HTMLImageElement.prototype.decode = () => Promise.resolve();
    stubFetch();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
    vi.useRealTimers();
  });

  /** Open a service with `answers` queued, and the stream connected. */
  async function opened(queued: Response[] = []) {
    answers = queued;
    const source = occupancyService(BASE);
    const error = await source.open();
    FakeEventSource.opened[0]?.connect();
    return { source, error };
  }

  const latestAsks = () => asked.filter(url => url.startsWith(`${BASE}/latest`));

  describe('a full answer', () => {
    it('shows the frame, keys L1 on the held manifest, and draws the L0 it was sent', async () => {
      const { source, error } = await opened([multipartAnswer(payload())]);

      expect(error).to.be.null;
      expect(asked[0]).toBe('/live/archive/manifest.json');
      expect(source.layout).toEqual({
        sensors: served().sensors,
        resolution: { width: 640, height: 480 },
        dpt: DPT,
        tracks: [],
        calibrationPoints: manifest().layout.calibration.points,
      });

      const frame = (await source.next())!;
      const result = await source.resultFor(frame);

      expect(frame.src).toBe('blob:frame-0');
      expect(frame.fresh).to.not.equal(false);
      // The first ask carries no `after`; the id is only known afterwards.
      expect(latestAsks()[0]).toBe('/live/latest');

      // Each state as sent, and no `detection` on the occupied one: the
      // service's classifier reports a probability and no box.
      expect(result.sensorStates.get(SENSOR_A)).toEqual({ state: 'occupied', confidence: 0.66 });
      expect(result.sensorStates.get(SENSOR_B)).toEqual({ state: 'clear' });
      // A sensor the manifest does not have is not drawn, so it is not answered.
      expect(result.sensorStates.has('Sstranger001')).toBe(false);
      expect(result.sensorStates.size).toBe(2);

      expect(result.detections).toEqual([DETECTION]);
      expect(result.notice).toBeUndefined();

      source.close();
    });

    it('reads a sensor the service did not report as unknown, and says so', async () => {
      const quiet = { ...payload(), l1: { [SENSOR_A]: { state: 'occupied', confidence: 0.5 } } };
      const { source } = await opened([multipartAnswer(quiet)]);

      const frame = (await source.next())!;
      const result = await source.resultFor(frame);

      expect(result.sensorStates.get(SENSOR_B)).toEqual({ state: 'unknown', reason: 'not-reported' });
      source.close();
    });

    it("shows a service's own unknown reason as sent", async () => {
      const refused = {
        ...payload(),
        l1: { [SENSOR_A]: { state: 'unknown', reason: 'drift' } },
      };
      const { source } = await opened([multipartAnswer(refused)]);

      const frame = (await source.next())!;
      const result = await source.resultFor(frame);

      expect(result.sensorStates.get(SENSOR_A)).toEqual({ state: 'unknown', serviceReason: 'drift' });
      source.close();
    });

    it('sends the id back unchanged on the next ask', async () => {
      const { source } = await opened([
        multipartAnswer(payload('f-1')),
        multipartAnswer(payload('f-2')),
      ]);

      await source.next();
      await source.next();

      expect(latestAsks()).toEqual(['/live/latest', '/live/latest?after=f-1']);
      source.close();
    });
  });

  describe('L0', () => {
    it('reports no L0 at all where the answer carries none', async () => {
      // Which is a service with no DPT: no boxes to draw and no car count.
      const bare = { version: 1, frame_id: 'f-1', captured_at: '2026-11-05T10:00:01.500Z', l1: {} };
      const { source } = await opened([multipartAnswer(bare)]);

      const frame = (await source.next())!;
      const result = await source.resultFor(frame);

      expect(result.detections).toBeUndefined();
      source.close();
    });

    it('reports an L0 with no detections as no boxes', async () => {
      // `LIVE.md` leaves the rest of `l0` to occupancy-service#8.
      const ids = { ...payload(), l0: { frame_id: 'f-0', captured_at: '2026-11-05T10:00:01.200Z' } };
      const { source } = await opened([multipartAnswer(ids)]);

      const frame = (await source.next())!;
      const result = await source.resultFor(frame);

      expect(result.detections).toBeUndefined();
      source.close();
    });

    it('reports an empty L0 as an empty list, which is 0 cars', async () => {
      const empty = {
        ...payload(),
        l0: { frame_id: 'f-0', captured_at: '2026-11-05T10:00:01.200Z', detections: [] },
      };
      const { source } = await opened([multipartAnswer(empty)]);

      const frame = (await source.next())!;
      const result = await source.resultFor(frame);

      expect(result.detections).toEqual([]);
      source.close();
    });
  });

  describe('which frames count as new', () => {
    it('asks again when the answer repeats the last id', async () => {
      const { source } = await opened([
        multipartAnswer(payload('f-1')),
        multipartAnswer(payload('f-1')),
        multipartAnswer(payload('f-2')),
      ]);

      await source.next();
      const second = (await source.next())!;

      // Three asks for two frames: the repeat was not a frame.
      expect(latestAsks()).toHaveLength(3);
      expect(second.src).toBe('blob:frame-1');
      source.close();
    });

    it('counts a different, lower id as a new frame', async () => {
      // The id is the service's token and this page never orders it, so a
      // service that restarted and numbered from scratch recovers on its next
      // answer rather than being ignored for the rest of the session.
      const { source } = await opened([
        multipartAnswer(payload('f-900')),
        multipartAnswer(payload('f-1')),
      ]);

      const first = (await source.next())!;
      const second = (await source.next())!;

      expect(first.src).toBe('blob:frame-0');
      expect(second.src).toBe('blob:frame-1');
      expect(second.fresh).to.not.equal(false);
      expect(latestAsks()[1]).toBe('/live/latest?after=f-900');
      source.close();
    });

    it('resolves only once the frame has decoded, so asks cannot outrun the device', async () => {
      HTMLImageElement.prototype.decode = () =>
        new Promise<void>(resolve => decodes.push({ resolve }));
      const { source } = await opened([multipartAnswer(payload())]);

      let frame: SourceFrame | null | undefined;
      void source.next().then(answer => (frame = answer));
      await new Promise(resolve => setTimeout(resolve, 10));

      expect(frame).toBeUndefined();
      expect(latestAsks()).toHaveLength(1);

      decodes[0].resolve();
      await new Promise(resolve => setTimeout(resolve, 10));
      expect(frame?.src).toBe('blob:frame-0');
      source.close();
    });
  });

  describe('no frames, and a failed request', () => {
    it('shows each sensor with the service\'s reason on an answer with no frame, and no boxes', async () => {
      const { source } = await opened([multipartAnswer(noFrame(), null), multipartAnswer(payload('f-9'))]);

      const first = (await source.next())!;
      const blind = await source.resultFor(first);

      // No new picture, so the one on screen stays and the turn does not count
      // toward the rate. `after` is not advanced past it.
      expect(first.fresh).toBe(false);
      expect(first.src).toBeUndefined();
      expect(blind.detections).toBeUndefined();
      expect(blind.notice).toBe('No picture from the camera');
      expect(blind.sensorStates).toEqual(
        new Map([
          [SENSOR_A, { state: 'unknown', serviceReason: 'no frames' }],
          [SENSOR_B, { state: 'unknown', serviceReason: 'no frames' }],
        ])
      );

      const next = (await source.next())!;
      const good = await source.resultFor(next);
      expect(next.src).toBe('blob:frame-0');
      expect(good.notice).toBeUndefined();
      expect(latestAsks()).toEqual(['/live/latest', '/live/latest']);
      source.close();
    });

    /** Every answer that is a failed request. */
    const broken: [string, () => Response][] = [
      ['this page\'s own HTML', () => htmlAnswer()],
      ['a plain JSON answer', () => jsonAnswer(noFrame())],
      ['a 500', () => errorAnswer(500)],
      ['a malformed body', () => multipartAnswer('{')],
      ['a version it does not read', () => multipartAnswer({ ...payload(), version: 7 })],
    ];

    for (const [what, answer] of broken) {
      it(`gives unknown for every sensor on ${what}, and recovers on the next answer`, async () => {
        const logged = vi.spyOn(console, 'error').mockImplementation(() => {});
        const { source } = await opened([answer(), multipartAnswer(payload('f-9'))]);

        const first = (await source.next())!;
        const blind = await source.resultFor(first);

        // No new picture, so the one on screen stays and the turn does not
        // count toward the rate.
        expect(first.fresh).toBe(false);
        expect(first.src).toBeUndefined();
        expect(blind.detections).toBeUndefined();
        expect(blind.notice).toBe('Cannot reach the occupancy service');
        expect([...blind.sensorStates.keys()]).toEqual([SENSOR_A, SENSOR_B]);
        for (const state of blind.sensorStates.values()) {
          expect(state).toEqual({ state: 'unknown', reason: 'no-service' });
        }
        expect(logged).toHaveBeenCalledOnce();

        // And the next answer recovers: the id was never advanced past a
        // failure, so nothing is skipped.
        const next = (await source.next())!;
        const good = await source.resultFor(next);
        expect(next.src).toBe('blob:frame-0');
        expect(good.sensorStates.get(SENSOR_A)).toEqual({ state: 'occupied', confidence: 0.66 });
        expect(good.notice).toBeUndefined();

        source.close();
      });
    }

    it('calls a request with no answer a failure, and asks again', async () => {
      const logged = vi.spyOn(console, 'error').mockImplementation(() => {});
      vi.useFakeTimers();
      const source = occupancyService(BASE);
      // `open()` and the first ask both need the stubbed clock advanced.
      const opening = source.open();
      await vi.advanceTimersByTimeAsync(0);
      await opening;

      let frame: SourceFrame | null | undefined;
      void source.next().then(answer => (frame = answer));
      await vi.advanceTimersByTimeAsync(LATEST_TIMEOUT_MS - 1);
      expect(frame).toBeUndefined();

      await vi.advanceTimersByTimeAsync(2);
      expect(frame?.fresh).toBe(false);
      const blind = await source.resultFor(frame!);
      expect(blind.notice).toBe('Cannot reach the occupancy service');
      expect(logged.mock.calls[0][0]).toMatch(/no answer in 5 s/);

      source.close();
    });

    it('keeps the picture it has while it cannot be read', async () => {
      const { source } = await opened([
        multipartAnswer(payload('f-1')),
        multipartAnswer(noFrame(), null),
      ]);

      const shown = (await source.next())!;
      const quiet = (await source.next())!;

      expect(shown.src).toBe('blob:frame-0');
      // The same pixels, marked not fresh, and no `src` — the view keeps
      // showing what it already has.
      expect(quiet.source).toBe(shown.source);
      expect(quiet.fresh).toBe(false);
      // And the handle is still live: nothing released it.
      expect(revoked).toEqual([]);
      source.close();
    });
  });

  describe('the frame on screen, for Freeze (#334)', () => {
    /** The bytes of a second frame, told apart from `FRAME_BYTES` by its XMP block. */
    const OTHER_BYTES = jpeg(xmpApp1());

    const bytesOf = async (frame: { bytes: Blob }) =>
      new Uint8Array(await frame.bytes.arrayBuffer());

    it("holds the frame part's bytes and the id its answer came in", async () => {
      const { source } = await opened([multipartAnswer(payload('f-7'))]);

      // Before the first frame there is nothing to add, which is what disables
      // the button.
      expect(source.shownFrame).to.be.null;

      await source.next();

      expect(source.shownFrame!.id).toBe('f-7');
      // The `frame` part as it arrived: nothing here re-encodes or decodes it.
      expect(await bytesOf(source.shownFrame!)).toEqual(FRAME_BYTES);
      source.close();
    });

    it('keeps the picture on screen while a newer answer is still decoding', async () => {
      // What Freeze adds is the frame the person is looking at. The answer
      // after it is not on screen until it decodes, and this object does not
      // hand over its bytes before then.
      let decoded = 0;
      HTMLImageElement.prototype.decode = () => {
        if (++decoded === 1) return Promise.resolve();
        return new Promise<void>(resolve => decodes.push({ resolve }));
      };
      const { source } = await opened([
        multipartAnswer(payload('f-1')),
        multipartAnswer(payload('f-2'), OTHER_BYTES),
      ]);

      await source.next();
      const onScreen = source.shownFrame!;
      void source.next();
      await new Promise(resolve => setTimeout(resolve, 10));

      expect(source.shownFrame).toBe(onScreen);
      expect(await bytesOf(source.shownFrame!)).toEqual(FRAME_BYTES);

      decodes[0].resolve();
      await new Promise(resolve => setTimeout(resolve, 10));

      // The second frame is on screen now, so it is the one on offer — and the
      // first frame's object URL went with it, which is why the bytes are held
      // beside the URL rather than read back out of it.
      expect(source.shownFrame!.id).toBe('f-2');
      expect(await bytesOf(source.shownFrame!)).toEqual(OTHER_BYTES);
      expect(revoked).toContain('blob:frame-0');
      source.close();
    });

    it('offers nothing on an answer with no frame, and the next frame again', async () => {
      const { source } = await opened([
        multipartAnswer(payload('f-1')),
        multipartAnswer(noFrame(), null),
        multipartAnswer(payload('f-3')),
      ]);

      await source.next();
      expect(source.shownFrame!.id).toBe('f-1');

      await source.next();
      // The picture stays up, but it is out of date: the service has just said
      // it cannot see the camera.
      expect(source.shownFrame).to.be.null;

      await source.next();
      expect(source.shownFrame!.id).toBe('f-3');
      source.close();
    });

    it('offers nothing after a request that failed', async () => {
      vi.spyOn(console, 'error').mockImplementation(() => {});
      const { source } = await opened([multipartAnswer(payload('f-1')), errorAnswer(500)]);

      await source.next();
      expect(source.shownFrame).to.not.be.null;

      await source.next();
      expect(source.shownFrame).to.be.null;
      source.close();
    });

    it('offers nothing once the view has been left', async () => {
      const { source } = await opened([multipartAnswer(payload('f-1'))]);
      await source.next();

      source.close();

      expect(source.shownFrame).to.be.null;
    });
  });

  describe('the event stream', () => {
    it('holds one connection, and reads no L1 from it', async () => {
      // L1 on screen comes only from `latest`, so it always belongs to the
      // frame shown. L1 arriving here would be about another frame.
      const { source } = await opened([multipartAnswer(payload())]);

      expect(FakeEventSource.opened).toHaveLength(1);
      expect(FakeEventSource.opened[0].url).toBe('/live/events');
      expect(FakeEventSource.opened[0].onmessage).to.be.null;
      expect(FakeEventSource.opened[0].listened).toEqual([]);
      source.close();
    });

    it('re-reads the manifest on every connect after the first', async () => {
      // occupancy-service#7 drops every event client after a save, so a
      // connect is the full list of sensors.
      manifests = [served(10), served(77)];
      const { source } = await opened([multipartAnswer(payload())]);

      expect(source.layout!.sensors[0].x).toBe(10);
      // The first connect followed the read in `open()` and must not read again.
      expect(asked.filter(url => url.includes('manifest.json'))).toHaveLength(1);

      FakeEventSource.opened[0].fail({ permanent: false });
      FakeEventSource.opened[0].connect();
      await new Promise(resolve => setTimeout(resolve, 0));

      expect(asked.filter(url => url.includes('manifest.json'))).toHaveLength(2);
      expect(source.layout!.sensors[0].x).toBe(77);
      source.close();
    });

    it('reads the manifest on the first connect when opening could not', async () => {
      // A service that was still starting up answers `open()`'s read with a
      // 503. Skipping the first connect's read would leave the session holding
      // no manifest at all — answering no sensor, drawing none, and keeping the
      // notice — for the whole of its life, even once frames resumed.
      manifests = [errorAnswer(503), served(42)];
      answers = [multipartAnswer(payload())];
      const source = occupancyService(BASE);

      expect(await source.open()).to.be.a('string');
      expect(source.layout).to.be.null;

      FakeEventSource.opened[0].connect();
      await new Promise(resolve => setTimeout(resolve, 0));

      expect(source.layout!.sensors[0].x).toBe(42);
      const frame = (await source.next())!;
      const result = await source.resultFor(frame);
      expect(result.sensorStates.size).toBe(2);
      source.close();
    });

    it('keeps the manifest it holds when a re-read fails', async () => {
      manifests = [served(10), errorAnswer(503)];
      const { source } = await opened([multipartAnswer(payload())]);

      FakeEventSource.opened[0].connect();
      await new Promise(resolve => setTimeout(resolve, 0));

      // It was true a moment ago, where dropping it leaves every sensor
      // unanswerable over a request that may succeed on the next connect.
      expect(source.layout!.sensors[0].x).toBe(10);
      source.close();
    });

    it('reopens a connection that closed for good', async () => {
      // EventSource retries a dropped connection itself but not a non-200
      // answer, which is what a restarting service gives.
      vi.useFakeTimers();
      const source = occupancyService(BASE);
      const opening = source.open();
      await vi.advanceTimersByTimeAsync(0);
      await opening;
      FakeEventSource.opened[0].connect();

      FakeEventSource.opened[0].fail({ permanent: true });
      expect(FakeEventSource.opened[0].closed).toBe(true);
      expect(FakeEventSource.opened).toHaveLength(1);

      await vi.advanceTimersByTimeAsync(5000);
      expect(FakeEventSource.opened).toHaveLength(2);

      source.close();
    });

    it('does not reopen after the view was left', async () => {
      vi.useFakeTimers();
      const source = occupancyService(BASE);
      const opening = source.open();
      await vi.advanceTimersByTimeAsync(0);
      await opening;

      source.close();
      FakeEventSource.opened[0].fail({ permanent: true });
      await vi.advanceTimersByTimeAsync(10_000);

      expect(FakeEventSource.opened).toHaveLength(1);
    });
  });

  describe('leaving the view', () => {
    it('aborts the request in flight, closes the stream, ends the loop and releases every handle', async () => {
      const { source } = await opened([
        multipartAnswer(payload('f-1')),
        multipartAnswer(payload('f-2')),
      ]);

      await source.next();
      await source.next();
      // The first handle went when the second frame replaced it on screen.
      expect(created).toEqual(['blob:frame-0', 'blob:frame-1']);
      expect(revoked).toEqual(['blob:frame-0']);

      // A third ask is in flight with nothing queued behind it, so it hangs
      // until the abort.
      answers = [];
      const pending = source.next();
      source.stop();
      source.close();

      // `null` is the loop's one way out.
      expect(await pending).to.be.null;
      expect(FakeEventSource.opened[0].closed).toBe(true);
      expect(revoked).toEqual(['blob:frame-0', 'blob:frame-1']);
      // And it stays ended: nothing asks again.
      const asksAtClose = latestAsks().length;
      expect(await source.next()).to.be.null;
      expect(latestAsks()).toHaveLength(asksAtClose);
    });

    it('releases a handle for a frame that was still decoding', async () => {
      // `shutdown()` releases what it knows about, and a frame decoding when
      // the view was left is not among it yet — so the decode releases its own
      // handle rather than pinning a blob for the page's lifetime.
      let finish!: () => void;
      HTMLImageElement.prototype.decode = () => new Promise<void>(resolve => (finish = resolve));
      const { source } = await opened([multipartAnswer(payload())]);

      const pending = source.next();
      await new Promise(resolve => setTimeout(resolve, 10));
      expect(created).toEqual(['blob:frame-0']);

      source.close();
      finish();

      expect(await pending).to.be.null;
      expect(revoked).toEqual(['blob:frame-0']);
    });

    it('tolerates a close with no open, which is leaving during a camera prompt', async () => {
      // The view closes the result source on disconnect whatever happened
      // before it (#341).
      const source = occupancyService(BASE);
      expect(() => source.close()).to.not.throw();
      expect(() => source.close()).to.not.throw();
      expect(asked).toEqual([]);
    });
  });

  describe('details (#332)', () => {
    const PATCH_PARTS = [
      { name: 'patch-0', bytes: new Uint8Array([0x89, 0x50, 0x4e, 0x47, 0]) },
      { name: 'patch-1', bytes: new Uint8Array([0x89, 0x50, 0x4e, 0x47, 1]) },
    ];

    /** A full answer with patches and a camera line. */
    function detailed(id = 'f-1') {
      return {
        ...payload(id),
        scores: { [SENSOR_A]: 0.66, [SENSOR_B]: 0.1 },
        patches: { [SENSOR_A]: 'patch-0', [SENSOR_B]: 'patch-1' },
        camera: { state: 'ok', rate_fps: 15 },
      };
    }

    const withPatches = (id = 'f-1') => multipartAnswer(detailed(id), undefined, PATCH_PARTS);

    it('asks for patches only while told to, from its next request on', async () => {
      const { source } = await opened([
        multipartAnswer(payload('f-1')),
        multipartAnswer(payload('f-2')),
        multipartAnswer(payload('f-3')),
      ]);

      await source.next();
      source.setPatches!(true);
      await source.next();
      source.setPatches!(false);
      await source.next();

      expect(latestAsks()).toEqual([
        '/live/latest',
        '/live/latest?after=f-1&patches=1',
        '/live/latest?after=f-2',
      ]);
      source.close();
    });

    it('hands over the optional fields, and each patch as an object URL', async () => {
      const { source } = await opened([withPatches()]);

      const frame = (await source.next())!;
      const { details } = await source.resultFor(frame);

      // The frame's URL first, then one per patch.
      expect(created).toEqual(['blob:frame-0', 'blob:frame-1', 'blob:frame-2']);
      expect(details!.patches).toEqual(
        new Map([
          [SENSOR_A, 'blob:frame-1'],
          [SENSOR_B, 'blob:frame-2'],
        ])
      );
      expect(details!.scores!.get(SENSOR_B)).toBe(0.1);
      expect(details!.camera).toEqual({ state: 'ok', rate_fps: 15 });
      source.close();
    });

    it('releases each patch URL when the next answer arrives, and on leaving', async () => {
      const { source } = await opened([withPatches('f-1'), withPatches('f-2')]);

      await source.next();
      await source.next();
      // The first frame (0) and its patches (1, 2) went when the second answer arrived.
      expect(revoked.sort()).toEqual(['blob:frame-0', 'blob:frame-1', 'blob:frame-2']);

      source.close();
      expect(revoked.sort()).toEqual(created.sort());
    });

    it('drops the patches and keeps `camera` on an answer with no frame', async () => {
      const blind = { ...noFrame(), camera: { state: 'lost' } };
      const { source } = await opened([withPatches(), multipartAnswer(blind, null)]);

      await source.next();
      const frame = (await source.next())!;
      const { details } = await source.resultFor(frame);

      expect(details).toEqual({ camera: { state: 'lost' } });
      expect(revoked).toEqual(expect.arrayContaining(['blob:frame-1', 'blob:frame-2']));
      source.close();
    });

    it('carries no details, and no patches, on a failed answer', async () => {
      vi.spyOn(console, 'error').mockImplementation(() => {});
      const { source } = await opened([withPatches(), errorAnswer(500)]);

      await source.next();
      const frame = (await source.next())!;
      const result = await source.resultFor(frame);

      expect(result.details).toBeUndefined();
      expect(revoked).toEqual(expect.arrayContaining(['blob:frame-1', 'blob:frame-2']));
      source.close();
    });

    it('holds no sensors where the sensors file answers 404', async () => {
      vi.mocked(fetch).mockImplementation(async (url: string | URL | Request) => {
        asked.push(String(url));
        if (String(url) === `${BASE}/archive/sensors.json`) return new Response(null, { status: 404 });
        if (String(url).startsWith(`${BASE}/archive/`)) return jsonAnswer(manifest());
        return multipartAnswer(payload());
      });
      const source = occupancyService(BASE);

      expect(await source.open()).to.be.null;
      expect(asked).toContain(`${BASE}/archive/sensors.json`);
      expect(source.layout!.sensors).toEqual([]);
      source.close();
    });

    it('holds the manifest\'s tracks in its layout', async () => {
      const track = { nodes: [{ x: 0, y: 0, heading: 0 }, { x: 50, y: 0, heading: 0 }] };
      manifests = [{ ...served(), manifest: { ...manifest(), layout: { ...manifest().layout, tracks: [track] } } }];
      const { source } = await opened();

      expect(source.layout!.tracks).toEqual([track]);
      source.close();
    });
  });

  describe('a manifest that will not read', () => {
    it('reports it as the source\'s error, and still answers every frame', async () => {
      manifests = [errorAnswer(500)];
      answers = [multipartAnswer(payload())];
      const source = occupancyService(BASE);

      const error = await source.open();

      expect(error).to.match(/500/);
      expect(source.layout).to.be.null;
      // No sensors to answer, and no rejection either.
      const frame = (await source.next())!;
      const result = await source.resultFor(frame);
      expect(result.sensorStates.size).toBe(0);
      source.close();
    });

    it('refuses a manifest the format does not accept', async () => {
      manifests = [jsonAnswer({ version: 3, layout: {} })];
      const source = occupancyService(BASE);

      expect(await source.open()).to.be.a('string');
      expect(source.layout).to.be.null;
      source.close();
    });
  });
});

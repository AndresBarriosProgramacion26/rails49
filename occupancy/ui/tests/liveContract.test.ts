import { describe, it, expect, vi, afterAll, afterEach, beforeAll } from 'vitest';
import {
  LIVE_BASE,
  LiveError,
  archiveFileUrl,
  corpusArchiveFolder,
  eventsUrl,
  findService,
  latestUrl,
  manifestUrl,
  parsePayload,
  readEtag,
  readLatest,
  saveRefusalRule,
} from '../src/liveContract.js';
import type { LiveAnswer } from '../src/liveContract.js';
import {
  EVENTS,
  LATEST,
  brokenJson,
  conforming,
  errorAnswer,
  htmlAnswer,
  jsonAnswer,
  latestAnswer,
  MULTIPART_TYPE,
  multipartAnswer,
  patchBytes,
  useNodeFileGlobals,
} from './liveFixture.js';

// The wire, read in one place (#331). The bodies are real multipart bodies
// built byte by byte in `liveFixture.ts`, so `response.formData()` — the
// browser parser this reader leans on, and the one the human step checks on an
// iPhone — is what runs here. The answers are the occupancy service's
// `conformance/live/`, which `live_check`'s tests read too.

const fileGlobals = useNodeFileGlobals();
beforeAll(() => fileGlobals.install());
afterAll(() => fileGlobals.restore());

const EVERY = 'every optional field';
/** The fields `LIVE.md` requires, and nothing else. */
const BARE = conforming('no optional field');
/** The json part with no frame. */
const NO_FRAME = conforming('no frame');
/** Every optional field. */
const DETAILED = conforming(EVERY);

describe('the live contract, as URLs', () => {
  it('asks the page\'s own origin, under one constant base', () => {
    expect(LIVE_BASE).toBe('/live');
    expect(manifestUrl()).toBe('/live/archive/manifest.json');
    expect(latestUrl()).toBe('/live/latest');
    expect(eventsUrl()).toBe('/live/events');
  });

  it('sends the previous id back unchanged, escaped for the query', () => {
    // The id is the service's token: this page never parses, orders or compares
    // it, which is what lets a restarted service recover.
    expect(latestUrl(LIVE_BASE, 'f-7')).toBe('/live/latest?after=f-7');
    expect(latestUrl(LIVE_BASE, 'a b&c')).toBe('/live/latest?after=a%20b%26c');
  });
});

describe('the archive on a service (#333)', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('percent-encodes each path segment of a file name', () => {
    expect(archiveFileUrl('/live', 'manifest.json')).toBe('/live/archive/manifest.json');
    expect(archiveFileUrl('/live', 'IMG 0001.jpg')).toBe('/live/archive/IMG%200001.jpg');
    expect(archiveFileUrl('/live', 'a#b?c.jpg')).toBe('/live/archive/a%23b%3Fc.jpg');
    // A relative path keeps its separators: the segments are encoded, not the
    // slashes between them.
    expect(archiveFileUrl('/live', 'raw/a b.jpg')).toBe('/live/archive/raw/a%20b.jpg');
  });

  it('names a file of a corpus archive under its folder (#463)', () => {
    expect(archiveFileUrl('/live', 'images/a b.jpg', corpusArchiveFolder('alice/my yard.r49'))).toBe(
      '/live/corpus/alice/my%20yard.r49/images/a%20b.jpg'
    );
    expect(archiveFileUrl('/live', '', corpusArchiveFolder('alice/yard.r49'))).toBe('/live/corpus/alice/yard.r49/');
  });

  it('reads the ETag an answer carries, and none where it carries none', () => {
    expect(readEtag(jsonAnswer({ version: 4 }, 200, '"v1"'))).toBe('"v1"');
    expect(readEtag(jsonAnswer({ version: 4 }))).to.be.null;
  });

  it('quotes the rule a refusal names, and nothing from a body that has none', async () => {
    expect(await saveRefusalRule(jsonAnswer({ error: 'images/orphan: img_9.jpg' }, 422))).toBe(
      'images/orphan: img_9.jpg'
    );
    expect(await saveRefusalRule(jsonAnswer({ error: '' }, 422))).to.be.null;
    expect(await saveRefusalRule(jsonAnswer({}, 422))).to.be.null;
    expect(await saveRefusalRule(errorAnswer(405))).to.be.null;
  });
});

describe('findService', () => {
  afterEach(() => vi.unstubAllGlobals());

  const stubFetch = (answer: Response | Error) => {
    const fetchMock = vi.fn(async () => {
      if (answer instanceof Error) throw answer;
      return answer;
    });
    vi.stubGlobal('fetch', fetchMock);
    return fetchMock;
  };

  it('finds a service in a JSON manifest, and hands back the answer', async () => {
    // The answer and not a boolean, so #333 can read its `ETag` before it loads
    // the manifest — a save landing between the two leaves the page holding the
    // older one, and its own save is refused.
    const fetchMock = stubFetch(jsonAnswer({ version: 4 }));

    const found = await findService();

    expect(fetchMock).toHaveBeenCalledWith('/live/archive/manifest.json');
    expect(found!.kind).toBe('archive');
    expect(await (found as { manifest: Response }).manifest.json()).toEqual({ version: 4 });
  });

  // `LIVE.md` § No archive (#382).
  const noArchive = (body: unknown) => jsonAnswer(body, 404);

  it('finds a service with no archive, and the railroad it names', async () => {
    stubFetch(noArchive({ error: 'archive/none', railroad: 'Riverton' }));
    expect(await findService()).toEqual({ kind: 'no-archive', railroad: 'Riverton' });
  });

  it('finds a service with no archive whose path names no railroad', async () => {
    stubFetch(noArchive({ error: 'archive/none' }));
    expect(await findService()).toEqual({ kind: 'no-archive' });
  });

  it('finds a service with no archive and no railroad loaded', async () => {
    stubFetch(noArchive({ error: 'archive/none', railroad: null }));
    expect(await findService()).toEqual({ kind: 'no-railroad' });
  });

  it('finds none in a 200 text/html answer', async () => {
    // A static host answers every unknown path with its own HTML, so
    // `response.ok` alone would find a service there.
    stubFetch(htmlAnswer());
    expect(await findService()).to.be.null;
  });

  it('finds none in a 404', async () => {
    stubFetch(new Response('nope', { status: 404, headers: { 'content-type': 'application/json' } }));
    expect(await findService()).to.be.null;
  });

  it('finds none in a JSON 404 that is not archive/none', async () => {
    stubFetch(noArchive({ error: 'something/else', railroad: 'Riverton' }));
    expect(await findService()).to.be.null;
  });

  it('finds none when the request fails outright', async () => {
    stubFetch(new TypeError('Failed to fetch'));
    expect(await findService()).to.be.null;
  });
});


describe('readLatest', () => {
  it('reads a full answer: the json part, and the frame part', async () => {
    const { payload, frame } = await readLatest(latestAnswer(EVERY));

    expect(payload.frame_id).toBe('f-41');
    expect(payload.l1['C3.A']).toEqual({ state: 'occupied', confidence: 0.93 });
    expect(payload.l1['say "hi"']).toEqual({ state: 'clear' });
    expect(payload.l0).toEqual(DETAILED.l0);
    expect(frame).to.not.be.null;
    expect(frame!.size).toBeGreaterThan(0);
  });

  it('reads an answer with only the json part as no frame', async () => {
    // Which is how the service says it has none. Each sensor carries its reason.
    const { payload, frame } = await readLatest(latestAnswer('no frame'));

    expect(frame).to.be.null;
    expect(payload.frame_id).to.be.null;
    expect(payload.captured_at).to.be.null;
    expect(payload.l1['C3.A']).toEqual({ state: 'unknown', reason: 'no frames' });
  });

  it('refuses a plain JSON answer, which is not the multipart form', async () => {
    await expect(readLatest(jsonAnswer(NO_FRAME))).rejects.toThrow(/application\/json/);
  });

  it('refuses the page\'s own HTML, which is what the door answers when the service is down', async () => {
    await expect(readLatest(htmlAnswer())).rejects.toThrow(LiveError);
    await expect(readLatest(htmlAnswer())).rejects.toThrow(/text\/html/);
  });

  it('refuses a non-2xx answer, naming the status', async () => {
    await expect(readLatest(errorAnswer(500))).rejects.toThrow(/500/);
  });

  it('refuses a malformed body', async () => {
    const broken = new Response('--r49LiveBoundary\r\nnot a part', {
      headers: { 'content-type': MULTIPART_TYPE },
    });
    await expect(readLatest(broken)).rejects.toThrow(LiveError);
    await expect(readLatest(multipartAnswer('{ not json'))).rejects.toThrow(LiveError);
    await expect(readLatest(multipartAnswer([]))).rejects.toThrow(/not an object/);
  });
});

describe('the answers of the live contract\'s files', () => {
  afterEach(() => vi.restoreAllMocks());

  for (const { name } of LATEST.conforming) {
    it(`reads "${name}", and leaves no field out`, async () => {
      const warned = vi.spyOn(console, 'warn').mockImplementation(() => {});
      await readLatest(latestAnswer(name));
      expect(warned).not.toHaveBeenCalled();
    });
  }

  LATEST.broken.forEach((entry, index) => {
    it(`refuses broken answer ${index}, ${entry.rule}, or leaves out each field it changes`, async () => {
      vi.spyOn(console, 'warn').mockImplementation(() => {});
      let read: LiveAnswer;
      try {
        read = await readLatest(latestAnswer(entry.answer, brokenJson(entry)));
      } catch (err) {
        // A refusal names the field it refuses, so it is not one thrown for another reason.
        expect(err).toBeInstanceOf(LiveError);
        const { message } = err as LiveError;
        const changed = [...Object.keys(entry.fields ?? {}), ...(entry.removed ?? [])];
        expect(changed.some(field => message.includes(`\`${field}`)), message).toBe(true);
        return;
      }
      for (const field of [...Object.keys(entry.fields ?? {}), ...(entry.removed ?? [])]) {
        expect(field in read.payload || field in read.details, field).toBe(false);
      }
    });
  });

  // The page reads no event, but each event is an L1 entry with its id in
  // `sensor`, and breaks the `l1/` rules as an entry of `latest` does.
  const asL1 = (events: readonly unknown[]) =>
    Object.fromEntries(events.map(event => {
      const { sensor, ...entry } = event as { sensor: string };
      return [sensor, entry];
    }));

  it('reads the L1 entry of each conforming event', () => {
    for (const { events } of EVENTS.conforming) expect(() => parsePayload({ ...BARE, l1: asL1(events) })).not.toThrow();
  });

  it('refuses each event that breaks an `l1/` rule', () => {
    for (const { events, rule } of EVENTS.broken.filter(entry => entry.rule.startsWith('l1/'))) {
      expect(() => parsePayload({ ...BARE, l1: asL1(events) }), rule).toThrow(LiveError);
    }
  });
});

describe('parsePayload', () => {
  it('drops every key but the required fields and `l0`', () => {
    expect(parsePayload(conforming('keys a reader does not know'))).toEqual(BARE);
  });
});

describe('the optional fields (#332)', () => {
  afterEach(() => vi.restoreAllMocks());

  /** Bytes standing in for a patch image. Never decoded here. */
  const bytes = (n: number) => new Uint8Array([0x89, 0x50, 0x4e, 0x47, n]);

  const PATCHES = [
    { name: 'patch-0', bytes: bytes(0) },
    { name: 'patch-1', bytes: bytes(1) },
  ];

  const sent = DETAILED as Record<string, Record<string, unknown>>;

  it('reads each field, and each sensor\'s patch from the part `patches` names', async () => {
    const { details } = await readLatest(latestAnswer(EVERY));

    expect(details.scores).toEqual(new Map(Object.entries(sent.scores)));
    expect(details.threshold).toBe(DETAILED.threshold);
    expect(details.changes).toEqual(new Map(Object.entries(sent.changes)));
    expect(details.timings).toEqual(DETAILED.timings);
    expect(details.camera).toEqual({ state: 'ok', rate_fps: 15, frame_age_ms: 20 });
    expect(details.drift).toEqual(DETAILED.drift);
    expect(details.delays).toEqual(DETAILED.delays);
    expect(details.detector).toEqual({ state: 'ok', every_s: 2.5, paused: false });
    expect(details.classifier).toEqual({ paused: false });
    expect(details.last_messages!.get('C3.A')).toEqual(
      new Map(Object.entries(sent.last_messages['C3.A'] as Record<string, unknown>))
    );
    expect(new TextDecoder().decode(await details.patches!.get('C3.A')!.arrayBuffer())).toEqual(
      new TextDecoder().decode(patchBytes('patch-0'))
    );
    expect(details.patches!.size).toBe(1);
  });

  it('gives a sensor whose id holds a `"` its own patch', async () => {
    // A part name cannot carry the id: a browser returns `"` as `%22`.
    const quoted = { ...BARE, patches: { 'C3"A': 'patch-0', 'C3%22A': 'patch-1' } };
    const { details } = await readLatest(multipartAnswer(quoted, undefined, PATCHES));

    expect(new Uint8Array(await details.patches!.get('C3"A')!.arrayBuffer())).toEqual(bytes(0));
    expect(new Uint8Array(await details.patches!.get('C3%22A')!.arrayBuffer())).toEqual(bytes(1));
  });

  it('gives no patch to a sensor with no entry, or to an entry naming a missing part', async () => {
    const partial = { ...BARE, patches: { 'C3.A': 'patch-0', 'say "hi"': 'patch-9' } };
    const { details } = await readLatest(multipartAnswer(partial, undefined, PATCHES.slice(0, 1)));

    expect([...details.patches!.keys()]).toEqual(['C3.A']);
  });

  it('reads an answer with no optional fields as none', async () => {
    const { details } = await readLatest(latestAnswer('no optional field'));
    expect(details).toEqual({});
  });

  it('reads each form of drift', async () => {
    for (const name of ['drift not measured', 'drift at its tolerance', 'drift past its tolerance', 'a failed fit']) {
      const { details } = await readLatest(latestAnswer(name));
      expect(details.drift, name).toEqual(conforming(name).drift);
    }
  });

  it('counts a field of the wrong shape as absent, logs it, and keeps L1 and the frame', async () => {
    const entry = LATEST.broken.find(broken => broken.rule === 'optional/scores')!;
    const warned = vi.spyOn(console, 'warn').mockImplementation(() => {});
    const { payload, frame, details } = await readLatest(latestAnswer(entry.answer, brokenJson(entry)));

    expect(details.scores).toBeUndefined();
    expect(details.threshold).toBe(DETAILED.threshold);
    expect(warned).toHaveBeenCalledOnce();
    expect(String(warned.mock.calls[0][0])).toContain('scores');
    expect(payload.l1['C3.A']).toEqual({ state: 'occupied', confidence: 0.93 });
    expect(frame).to.not.be.null;
  });

  it('reads the rows of `by_load` that were sent, and an empty `slowest`', async () => {
    const name = 'delays with no slowest frame and two rows';
    const { details } = await readLatest(latestAnswer(name));
    expect(details.delays!.slowest).toEqual([]);
    expect(Object.keys(details.delays!.by_load)).toEqual(['neither', 'detector']);
  });

  it('reads a detector with no `every_s`, and one that failed', async () => {
    const ok = await readLatest(latestAnswer('a detector with no interval'));
    const failed = await readLatest(latestAnswer('an l0 with no detections, and a detector that failed'));
    expect(ok.details.detector).toEqual({ state: 'ok' });
    expect(failed.details.detector).toEqual({ state: 'failed' });
  });

  it('asks for patches only when told to', () => {
    expect(latestUrl(LIVE_BASE, null, true)).toBe('/live/latest?patches=1');
    expect(latestUrl(LIVE_BASE, 'f-7', true)).toBe('/live/latest?after=f-7&patches=1');
    expect(latestUrl(LIVE_BASE, 'f-7', false)).toBe('/live/latest?after=f-7');
  });
});

import { describe, it, expect, vi, afterEach } from 'vitest';
import { alignFrame } from '../src/serviceAlign.js';
import { FRAME_BYTES } from './liveFixture.js';

// A frame through the service's `POST <base>/align` (#410), with a stubbed
// `fetch`. Both buttons' aligned answer and drift refusal are in
// `rr-app.test.ts`; these are the other answers.

const originalFetch = global.fetch;
afterEach(() => {
  global.fetch = originalFetch;
  vi.restoreAllMocks();
});

/** Answer every request with `answer`, and keep each request's URL and method. */
function serve(answer: () => Response): string[] {
  const asked: string[] = [];
  global.fetch = vi.fn(async (url: string, init?: RequestInit) => {
    asked.push(`${init?.method ?? 'GET'} ${String(url)}`);
    return answer();
  }) as unknown as typeof fetch;
  return asked;
}

const json = (body: unknown, status: number) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });

const frame = () => new Blob([FRAME_BYTES as BlobPart]);

describe('alignFrame', () => {
  it('posts the frame to the base, and answers the JPEG the service sends', async () => {
    const asked = serve(
      () => new Response(FRAME_BYTES as BodyInit, { headers: { 'content-type': 'image/jpeg' } })
    );

    const aligned = await alignFrame(frame(), '/svc');

    expect(asked).toEqual(['POST /svc/align']);
    expect(aligned).toEqual({ kind: 'aligned', bytes: FRAME_BYTES });
  });

  it('names the reason of a drift refusal', async () => {
    serve(() => json({ error: 'drift', reason: 'alignment error past the drift tolerance' }, 422));

    expect(await alignFrame(frame())).toEqual({
      kind: 'refused',
      message:
        'The occupancy service could not line the frame up with the reference image ' +
        '(alignment error past the drift tolerance), so it was not added.',
    });
  });

  it('names the rule of any other refusal', async () => {
    serve(() => json({ error: 'frame/size' }, 422));

    expect(await alignFrame(frame())).toEqual({
      kind: 'refused',
      message: 'The occupancy service refused the frame (frame/size), so it was not added.',
    });
  });

  it('names the status of an answer that carries no rule', async () => {
    serve(() => new Response('', { status: 500 }));

    expect(await alignFrame(frame())).toEqual({
      kind: 'refused',
      message: 'The occupancy service answered 500 to the frame, so it was not added.',
    });
  });
});

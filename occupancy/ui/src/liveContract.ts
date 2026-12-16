/**
 * This page's reader for the live contract, which `occupancy-service`'s
 * `LIVE.md` states (#331). It is the only file here that names a path, a part,
 * a field, a method or a header of the contract. `occupancyService.ts` runs the
 * loop over it, `serviceArchive.ts` opens and saves the archive over it (#333),
 * `serviceCorpus.ts` reads the box's copy of the corpus over it (#463),
 * `serviceAlign.ts` aligns a frame over it (#410), `rr-live-view` resets the
 * service delays and sets the detector's interval over it, and `rr-app` runs
 * {@link findService}.
 *
 * {@link readLatest} throws a {@link LiveError} naming what was wrong with an
 * answer, and the caller turns that into `unknown` for every sensor.
 */

import type { Detection } from './detection.js';
import type { Homography } from './alignment.js';

/** Where a service answers, on the page's own origin (ADR 0006). One constant, not a setting. */
export const LIVE_BASE = '/live';

/** The only `version` of the contract this page reads. Any other is a failed request. */
export const LIVE_VERSION = 1;

/**
 * How long to wait for a complete `latest` answer before calling the request
 * failed. `latest` with `after` waits up to about 1 s at the service.
 */
export const LATEST_TIMEOUT_MS = 5000;

/** One sensor's state as the service publishes it. */
export type LiveSensorState =
  | { readonly state: 'occupied'; readonly confidence: number }
  | { readonly state: 'clear' }
  | { readonly state: 'unknown'; readonly reason: string };

/**
 * L0 for the newest frame the service inferred, which may be earlier than the
 * frame served. Both times are the service's clock. `detections` is
 * `Detection`, in `camera.resolution` pixels.
 */
export interface LiveL0 {
  readonly frame_id: string;
  readonly captured_at: string;
  readonly detections: readonly Detection[];
}

/**
 * The JSON part of a `latest` answer, as `LIVE.md` § The JSON part states it.
 *
 * With no frame, `frame_id` and `captured_at` are `null` and every sensor is
 * `unknown` with the service's reason. `l0` is optional: a service with no DPT
 * publishes none. Optional fields this page does not read are ignored.
 */
export interface LivePayload {
  readonly version: number;
  /** The served frame's id, sent back unchanged as `after`. `null` with no frame. */
  readonly frame_id: string | null;
  /** When the served frame reached the service, RFC 3339 on its own clock. `null` with no frame. */
  readonly captured_at: string | null;
  /** L1, keyed by sensor id, as the service answered it. */
  readonly l1: Readonly<Record<string, LiveSensorState>>;
  /** L0 for the newest frame inferred, absent where the service publishes none. */
  readonly l0?: LiveL0;
}

/**
 * `timings`: milliseconds per stage, delays, rates and the sensors scored, any
 * of them. The `detect_ms` group comes with a detector.
 */
export interface LiveTimings {
  readonly capture_ms?: number;
  readonly decode_ms?: number;
  readonly cut_ms?: number;
  readonly classify_ms?: number;
  readonly sensors?: number;
  readonly service_delay_ms?: number;
  readonly service_spread_ms?: number;
  readonly report_delay_ms?: number;
  readonly spread_ms?: number;
  readonly predicted_delay_ms?: number;
  readonly rate_fps?: number;
  readonly detect_ms?: number;
  readonly l0_rate_fps?: number;
  readonly l0_age_ms?: number;
}

/** `camera`: the service's camera, any of these. */
export interface LiveCamera {
  readonly state?: 'ok' | 'lost';
  readonly rate_fps?: number;
  readonly frame_age_ms?: number;
}

/**
 * `drift`: an alignment, a failed fit with its reason, or why there is no
 * reading. Every pixel value is in the reference image's pixels.
 */
export type LiveDrift =
  | {
      readonly px: number;
      readonly alignment: Homography;
      readonly error_px: number;
      readonly tolerance_px: number;
      readonly past: boolean;
    }
  | { readonly failed: string; readonly tolerance_px: number; readonly past: true }
  | { readonly unmeasured: string };

/**
 * One of the slowest frames of the period: when its L1 was ready (the
 * service's clock), its service delay and stage times, the sensors scored, and
 * whether a detector run or a drift fit overlapped it.
 */
export interface LiveSlowFrame {
  readonly at: string;
  readonly service_delay_ms: number;
  readonly capture_ms: number;
  readonly decode_ms: number;
  readonly cut_ms: number;
  readonly classify_ms: number;
  readonly sensors: number;
  readonly detector: boolean;
  readonly drift: boolean;
}

/** One row of `by_load`: the frames scored while that load ran. */
export interface LiveLoadRow {
  readonly count: number;
  readonly max_ms: number;
  readonly median_ms: number;
}

/** What ran during a frame's span, as `by_load` names it. */
export const LOADS = ['neither', 'detector', 'drift'] as const;
export type LiveLoad = (typeof LOADS)[number];

/**
 * `delays`: the service delays of every frame scored in the period, which runs
 * from the service's start, its last reset or its last change of the detector's
 * interval. `since` is the service's clock.
 * `slowest` is slowest first. A `by_load` row the service did not send is absent.
 */
export interface LiveDelays {
  readonly since: string;
  readonly count: number;
  readonly max_ms: number;
  readonly median_ms: number;
  readonly mean_ms: number;
  readonly slowest: readonly LiveSlowFrame[];
  readonly by_load: Readonly<Partial<Record<LiveLoad, LiveLoadRow>>>;
}

/**
 * `detector`: whether the detector loaded, and while it did, `every_s`, the
 * seconds it waits after each run, and `paused`, whether it is paused, where
 * the service sends them.
 */
export type LiveDetector =
  | { readonly state: 'ok'; readonly every_s?: number; readonly paused?: boolean }
  | { readonly state: 'failed' };

/** `classifier`: `paused`, whether it is paused, where the service sends it. */
export interface LiveClassifier {
  readonly paused?: boolean;
}

/** One message a profile last published for a sensor, the payload as sent in JSON. `time` is the service's clock. */
export interface LiveMessage {
  readonly message: Readonly<Record<string, unknown>>;
  readonly time: string;
}

/**
 * The optional fields of the JSON part other than `l0` (#332), as `LIVE.md` §
 * Optional fields states them. A field the service did not send is absent, and
 * so is one of the wrong shape. Maps are keyed by sensor id.
 *
 * `patches` holds each sensor's patch part itself, not its name. A sensor with
 * no entry, or whose entry names a part the answer lacks, has none.
 */
export interface LiveDetails {
  readonly scores?: ReadonlyMap<string, number>;
  readonly threshold?: number;
  readonly patches?: ReadonlyMap<string, Blob>;
  readonly changes?: ReadonlyMap<string, number>;
  readonly timings?: LiveTimings;
  readonly camera?: LiveCamera;
  readonly drift?: LiveDrift;
  /** Sensor id to profile name to its last message. */
  readonly last_messages?: ReadonlyMap<string, ReadonlyMap<string, LiveMessage>>;
  readonly delays?: LiveDelays;
  readonly detector?: LiveDetector;
  readonly classifier?: LiveClassifier;
}

/** A `latest` answer: the JSON part, and the frame where there was one. */
export interface LiveAnswer {
  readonly payload: LivePayload;
  /**
   * The `frame` part, or `null` for an answer with only the `json` part —
   * which is how the service says it has no frame to send.
   */
  readonly frame: Blob | null;
  /** The optional fields, each absent where not sent or of the wrong shape. */
  readonly details: LiveDetails;
}

/** An answer this page refuses to read, with what was wrong with it. */
export class LiveError extends Error {
  constructor(message: string) {
    super(message);
    this.name = 'LiveError';
  }
}

/** Whether a response's content type is JSON, whatever parameters follow it. */
function isJson(response: Response): boolean {
  const type = mimeType(response);
  return type === 'application/json' || type.endsWith('+json');
}

/** Whether a response's content type is the multipart form `latest` answers with. */
function isMultipart(response: Response): boolean {
  return mimeType(response) === 'multipart/form-data';
}

/** The content type's essence: lower-cased, with the boundary and charset dropped. */
function mimeType(response: Response): string {
  return (response.headers.get('content-type') ?? '').split(';')[0].trim().toLowerCase();
}

/** The `error` of a service's 404 for the manifest when it has no archive (#382). */
export const NO_ARCHIVE = 'archive/none';

/** What the manifest's answer says of a service on this origin. */
export type FoundService =
  /** An archive. `manifest` is the answer, whose `ETag` #333 reads before it opens it. */
  | { readonly kind: 'archive'; readonly manifest: Response }
  /**
   * No archive (#382). `railroad` is the loaded railroad's name, absent where
   * the archive's path does not depend on the railroad.
   */
  | { readonly kind: 'no-archive'; readonly railroad?: string }
  /** No archive, and the archive's path depends on a railroad, but none is loaded (#382). */
  | { readonly kind: 'no-railroad' };

/**
 * What this origin's occupancy service has, or `null` where there is none.
 *
 * A 2xx with a JSON content type is an archive: a static host answers every
 * unknown path with 200 `text/html`. A 404 with a JSON body whose
 * `error` is {@link NO_ARCHIVE} is a service with no archive, and its
 * `railroad` says which kind (`LIVE.md` § No archive): a name, `null` for none
 * loaded, or absent. Any other answer, and any network failure, is no service,
 * with no toast.
 */
export async function findService(base: string = LIVE_BASE): Promise<FoundService | null> {
  let response: Response;
  try {
    response = await fetch(manifestUrl(base));
  } catch {
    return null;
  }
  if (response.ok) return isJson(response) ? { kind: 'archive', manifest: response } : null;
  if (response.status !== 404 || !isJson(response)) return null;
  let data: unknown;
  try {
    data = await response.json();
  } catch {
    return null;
  }
  if (!isRecord(data) || data.error !== NO_ARCHIVE) return null;
  if (data.railroad === null) return { kind: 'no-railroad' };
  return typeof data.railroad === 'string' && data.railroad !== ''
    ? { kind: 'no-archive', railroad: data.railroad }
    : { kind: 'no-archive' };
}

/** The name the manifest is stored under inside an archive. */
export const MANIFEST_NAME = 'manifest.json';

/** The name the sensors file is stored under inside an archive. */
export const SENSORS_NAME = 'sensors.json';

/** Where the service's manifest lives. */
export function manifestUrl(base: string = LIVE_BASE): string {
  return archiveFileUrl(base, MANIFEST_NAME);
}

/** The folder under `<base>/` the service's own archive is served from. */
export const BOX_ARCHIVE = 'archive';

/** The folder under `<base>/` a corpus archive at `path`, `<handle>/<slug>.r49`, is served from (#463). */
export function corpusArchiveFolder(path: string): string {
  return `corpus/${path}`;
}

/** A path with each segment percent-encoded and its separators kept. */
function encodePath(path: string): string {
  return path.split('/').map(encodeURIComponent).join('/');
}

/**
 * Where one file of an archive lives (#333): of the service's own archive, or
 * of the archive in `folder` (#463). `name` `''` is the archive's list of files.
 *
 * Each path segment is percent-encoded, so an image whose name carries a space
 * or a `#` addresses the file it names rather than a different one. A name
 * holding a `/` keeps its separators: the archive's own paths are relative, and
 * encoding those would ask for a file whose name contains a slash.
 *
 * `serviceArchive.ts` reads and writes the archive's files here.
 */
export function archiveFileUrl(base: string, name: string, folder: string = BOX_ARCHIVE): string {
  return `${base}/${encodePath(folder)}/${encodePath(name)}`;
}

/** The `error` of a 404 under `<base>/corpus/` from a service with no copy of the corpus (#463). */
export const NO_CORPUS = 'corpus/none';

/** One archive of the box's copy of the corpus, as `GET <base>/corpus/` names it. */
export interface CorpusArchive {
  /** Its folder under the copy's `archives/`, `<handle>/<slug>.r49`. */
  readonly path: string;
  /** Its manifest's `id`. */
  readonly id: string;
  /** Its railroad's name, or `null` where the manifest has none. */
  readonly name: string | null;
}

/** The box's copy of the corpus: the commit it is at, and its archives in order of path. */
export interface Corpus {
  readonly commit: string;
  readonly archives: readonly CorpusArchive[];
}

/**
 * `GET <base>/corpus/` (#463): the box's copy of the corpus, or `null` where
 * the service has none.
 *
 * @throws on any other answer that is not a 2xx, and on a network failure.
 */
export async function readCorpus(base: string = LIVE_BASE): Promise<Corpus | null> {
  const answer = await fetch(`${base}/corpus/`);
  if (answer.status === 404) return null;
  if (!answer.ok) throw new Error(`the occupancy service answered ${answer.status} to the copy of the corpus`);
  const data = (await answer.json()) as { commit: string; archives: CorpusArchive[] };
  return {
    commit: data.commit,
    archives: data.archives.map(({ path, id, name }) => ({ path, id, name })),
  };
}

/** A checked point of a corpus archive, as `GET <base>/corpus/statistics` gives it (#464). */
export interface CorpusCheckedPoint {
  /** The image's path in the archive. */
  readonly image: string;
  readonly x: number;
  readonly y: number;
  /** Its reason, or `null` where it has none. */
  readonly reason: string | null;
}

/** What the statistics table needs of one corpus archive (#464). */
export interface ArchiveStatistics {
  /** Its folder under the copy's `archives/`, as `GET <base>/corpus/` names it. */
  readonly path: string;
  /** The DPT its calibration gives, or `null` where it gives none. */
  readonly dpt: number | null;
  /** The SHA-256 of its reference image, or `null` where it holds none. */
  readonly referenceSha256: string | null;
  /** The checked points of every image. */
  readonly checked: readonly CorpusCheckedPoint[];
}

/** The answer of `GET <base>/corpus/statistics`, read. */
export function corpusStatistics(data: unknown): ArchiveStatistics[] {
  const { archives } = data as {
    archives: { path: string; dpt: number | null; reference_sha256: string | null; checked: CorpusCheckedPoint[] }[];
  };
  return archives.map(archive => ({
    path: archive.path,
    dpt: archive.dpt,
    referenceSha256: archive.reference_sha256,
    checked: archive.checked.map(({ image, x, y, reason }) => ({ image, x, y, reason })),
  }));
}

/**
 * `GET <base>/corpus/statistics` (#464): what the statistics table needs of
 * every archive of the box's copy of the corpus.
 *
 * @throws on an answer that is not a 2xx, and on a network failure.
 */
export async function readCorpusStatistics(base: string = LIVE_BASE): Promise<ArchiveStatistics[]> {
  const answer = await fetch(`${base}/corpus/statistics`);
  if (!answer.ok) throw new Error(`the occupancy service answered ${answer.status} to the corpus statistics`);
  return corpusStatistics(await answer.json());
}

/** The two findings files a service with a copy of the corpus serves (#463). */
export type FindingsFileName = 'predictions.json' | 'scored-positions.json';

/** A findings file as the service served it: its text, and the model tag of the release it came from. */
export interface ServedFindingsFile {
  readonly text: string;
  readonly modelTag: string | null;
}

/**
 * `GET <base>/corpus/<name>` (#463): the findings file of the newest model tag,
 * or `null` where the service serves none, as with a 404 `findings/none`, any
 * other answer that is not a 2xx, or a network failure.
 */
export async function readFindingsFile(
  name: FindingsFileName,
  base: string = LIVE_BASE
): Promise<ServedFindingsFile | null> {
  try {
    const answer = await fetch(`${base}/corpus/${name}`);
    if (!answer.ok) return null;
    return { text: await answer.text(), modelTag: answer.headers.get('Model-Tag') };
  } catch {
    return null;
  }
}

/** What `POST <base>/corpus/main` did (#463). */
export type CorpusMain =
  /** The copy is at `main`, at `commit`. */
  | { readonly kind: 'moved'; readonly commit: string }
  /** The copy holds changes `main` does not: `files`, paths under `archives/`. The copy is unchanged. */
  | { readonly kind: 'unsent'; readonly files: readonly string[] }
  /** Any other refusal or failure, in words the caller shows as they are. */
  | { readonly kind: 'failed'; readonly message: string };

/**
 * `POST <base>/corpus/main` (#463): the service brings its copy of the corpus
 * to the remote's `main`. A network failure is a `failed`.
 */
export async function postCorpusMain(base: string = LIVE_BASE): Promise<CorpusMain> {
  const what = 'The occupancy service did not bring its copy of the corpus to main';
  let answer: Response;
  try {
    answer = await fetch(`${base}/corpus/main`, { method: 'POST' });
  } catch (err) {
    return { kind: 'failed', message: `${what}: ${errorText(err)}` };
  }
  let data: unknown = null;
  try {
    data = await answer.json();
  } catch {
    // A body that is not JSON names nothing.
  }
  const record = isRecord(data) ? data : {};
  if (answer.ok && typeof record.commit === 'string') return { kind: 'moved', commit: record.commit };
  if (answer.status === 409 && Array.isArray(record.files)) {
    return { kind: 'unsent', files: record.files.filter((file): file is string => typeof file === 'string') };
  }
  const error = typeof record.error === 'string' ? record.error : String(answer.status);
  const reason = typeof record.reason === 'string' ? ` (${record.reason})` : '';
  return { kind: 'failed', message: `${what}: ${error}${reason}` };
}

/** Where a new reference image is sent: `POST <base>/reference` (#461). */
export function referenceUrl(base: string = LIVE_BASE): string {
  return `${base}/reference`;
}

/** The `ETag` an answer carries, or `null` where it carries none. */
export function readEtag(response: Response): string | null {
  return response.headers.get('ETag');
}

/**
 * The copy on the service is not the one this page opened. The save is refused
 * whole: `LIVE.md` gives nobody a merge.
 */
export const SAVE_STALE = 412;

/** The service refused the save on a rule of its own, which it states in `error`. */
export const SAVE_REFUSED = 422;

/**
 * The rule a refusal names, from the answer's `error` field, or `null` where
 * the body is not JSON or carries no such field. Read for a refused save and
 * for the live view's refused writes.
 *
 * The field is the service's own words, quoted rather than interpreted: this
 * page cannot know which rules a service holds its archive to.
 */
export async function saveRefusalRule(response: Response): Promise<string | null> {
  let data: unknown;
  try {
    data = await response.json();
  } catch {
    return null;
  }
  if (!isRecord(data)) return null;
  return typeof data.error === 'string' && data.error !== '' ? data.error : null;
}

/**
 * `POST <base>/align` (#410): the service answers the frame in the reference
 * image's pose, or unchanged where it has nothing to measure against. The body
 * is a `Blob`, so the request carries a `Content-Length`.
 */
export function postAlign(base: string, frame: Blob): Promise<Response> {
  return fetch(`${base}/align`, {
    method: 'POST',
    headers: { 'Content-Type': 'image/jpeg' },
    body: frame,
  });
}

/** `POST <base>/delays/reset`: a new period of `delays` starts. A 204 is success. */
export function resetDelays(base: string = LIVE_BASE): Promise<Response> {
  return fetch(`${base}/delays/reset`, { method: 'POST' });
}

/**
 * `PUT <base>/detect-every`: the detector waits `seconds` after each run, until
 * the service restarts. A 204 is success. The body is a string, so the request
 * carries a `Content-Length`.
 */
export function putDetectEvery(seconds: number, base: string = LIVE_BASE): Promise<Response> {
  return fetch(`${base}/detect-every`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ seconds }),
  });
}

/**
 * `PUT <base>/detect-paused`: the detector is paused, or runs again, until the
 * service restarts. A 204 is success. The body is a string, so the request
 * carries a `Content-Length`.
 */
export function putDetectPaused(paused: boolean, base: string = LIVE_BASE): Promise<Response> {
  return fetch(`${base}/detect-paused`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ paused }),
  });
}

/**
 * `PUT <base>/classify-paused`: the classifier is paused, or runs again, until
 * the service restarts. A 204 is success. The body is a string, so the request
 * carries a `Content-Length`.
 */
export function putClassifyPaused(paused: boolean, base: string = LIVE_BASE): Promise<Response> {
  return fetch(`${base}/classify-paused`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ paused }),
  });
}

/** The `error` an align refuses with when the fit failed or is past the drift tolerance. */
export const ALIGN_DRIFT = 'drift';

/**
 * What a refused align names: the rule in `error`, and in `reason` why a fit
 * was refused. Each is `null` where the body is not JSON or does not carry it.
 */
export async function alignRefusal(
  response: Response
): Promise<{ error: string | null; reason: string | null }> {
  let data: unknown;
  try {
    data = await response.json();
  } catch {
    return { error: null, reason: null };
  }
  const text = (value: unknown) => (typeof value === 'string' && value !== '' ? value : null);
  return isRecord(data) ? { error: text(data.error), reason: text(data.reason) } : { error: null, reason: null };
}

/**
 * Where to ask for the next frame. `after` is the previous answer's
 * `frame_id`, sent back unchanged; `patches` asks for the patch parts.
 */
export function latestUrl(
  base: string = LIVE_BASE,
  after: string | null = null,
  patches = false
): string {
  const query = [
    ...(after === null ? [] : [`after=${encodeURIComponent(after)}`]),
    ...(patches ? ['patches=1'] : []),
  ];
  return query.length === 0 ? `${base}/latest` : `${base}/latest?${query.join('&')}`;
}

/** Where the service's event stream lives. */
export function eventsUrl(base: string = LIVE_BASE): string {
  return `${base}/events`;
}

/**
 * Read one `latest` answer with `response.formData()`. If that fails on a real
 * iPhone (#331's device check), this function parses the body itself, as
 * rails49/control#950 does.
 *
 * @throws {LiveError} a non-2xx answer, a content type other than the
 *         multipart form (a proxy answers with this page's HTML when the
 *         service behind it is down), a body that will not parse, a missing
 *         `json` part, a `version` this page does not read, or an answer whose
 *         frame and fields disagree with `LIVE.md`.
 */
export async function readLatest(response: Response): Promise<LiveAnswer> {
  if (!response.ok) throw new LiveError(`the service answered ${response.status}`);

  if (!isMultipart(response)) {
    throw new LiveError(
      `the service answered ${mimeType(response) || 'no content type'}, not a multipart frame`
    );
  }

  let form: FormData;
  try {
    form = await response.formData();
  } catch (err) {
    throw new LiveError(`the multipart answer could not be read: ${errorText(err)}`);
  }

  // The part names are `LIVE.md`'s. With no frame the answer is only `json`.
  const json = form.get('json');
  const frame = form.get('frame');
  if (json === null) throw new LiveError('the multipart answer carried no `json` part');
  if (frame !== null && !(frame instanceof Blob)) {
    throw new LiveError('the `frame` part is not a file');
  }

  // `LIVE.md` sends `json` with no filename, so it arrives as a string; a part
  // with one would arrive as a `File`.
  const text = typeof json === 'string' ? json : await json.text();
  const data = parseJson(text);
  const payload = parsePayload(data);
  // `LIVE.md`: `frame_id` and `captured_at` are null when there is no frame
  // and only then, and with no frame every sensor is `unknown`.
  if ((frame === null) !== (payload.frame_id === null)) {
    throw new LiveError(
      frame === null ? 'an answer with no frame names a `frame_id`' : 'a frame came with no `frame_id`'
    );
  }
  if ((frame === null) !== (payload.captured_at === null)) {
    throw new LiveError(
      frame === null ? 'an answer with no frame has a `captured_at`' : 'a frame came with no `captured_at`'
    );
  }
  if (frame === null && Object.values(payload.l1).some(entry => entry.state !== 'unknown')) {
    throw new LiveError('an answer with no frame has a sensor in `l1` that is not `unknown`');
  }
  return { payload, frame, details: parseDetails(data as Record<string, unknown>, form, payload, frame !== null) };
}

/**
 * Each optional field `parse` accepts, by name. A parser returns `undefined`
 * for a value of the wrong shape.
 */
const OPTIONAL_FIELDS: {
  readonly [K in Exclude<keyof LiveDetails, 'patches'>]: (value: unknown) => LiveDetails[K];
} = {
  scores: value => mapOf(value, fraction),
  threshold: fraction,
  changes: value => mapOf(value, count),
  // `sensors` is an integer.
  timings: value =>
    isRecord(value) && (value.sensors === undefined || count(value.sensors) !== undefined)
      ? knownNumbers<LiveTimings>(value, [
          'capture_ms',
          'decode_ms',
          'cut_ms',
          'classify_ms',
          'sensors',
          'service_delay_ms',
          'service_spread_ms',
          'report_delay_ms',
          'spread_ms',
          'predicted_delay_ms',
          'rate_fps',
          'detect_ms',
          'l0_rate_fps',
          'l0_age_ms',
        ])
      : undefined,
  camera: parseCamera,
  drift: parseDrift,
  last_messages: value => mapOf(value, profiles => mapOf(profiles, parseMessage)),
  delays: parseDelays,
  detector: parseDetector,
  classifier: parseClassifier,
};

/** The reasons of a sensor that reads `unknown` because nothing was scored (`LIVE.md` § A frame that was not scored). */
const UNSCORED = ['track power off', 'classifier paused'];

/**
 * The optional fields of a JSON part `parsePayload` accepted as `payload`.
 * Each field of the wrong shape is left out and logged; the rest of the answer
 * stands. `scores` or `patches` naming a sensor that was not scored is of the
 * wrong shape, and so is `timings` with a frame while a sensor was not scored.
 * `patches` names parts of `form`, and each sensor gets the part named.
 */
function parseDetails(data: Record<string, unknown>, form: FormData, payload: LivePayload, framed: boolean): LiveDetails {
  const unscored = new Set(
    Object.entries(payload.l1)
      .filter(([, entry]) => entry.state === 'unknown' && UNSCORED.includes(entry.reason))
      .map(([id]) => id)
  );
  /** Whether `field` names a sensor that was not scored, or is `timings` with a frame while one was not. */
  const notScored = (field: string) => {
    if (field === 'timings') return framed && unscored.size > 0;
    const value = data[field];
    return ['scores', 'patches'].includes(field) && isRecord(value) && Object.keys(value).some(id => unscored.has(id));
  };
  const details: Record<string, unknown> = {};
  const take = (field: string, parse: (value: unknown) => unknown) => {
    if (data[field] === undefined) return;
    const parsed = notScored(field) ? undefined : parse(data[field]);
    if (parsed === undefined) {
      console.warn(`The occupancy service sent \`${field}\` in the wrong shape; it is ignored.`);
      return;
    }
    details[field] = parsed;
  };
  for (const [field, parse] of Object.entries(OPTIONAL_FIELDS)) take(field, parse);
  take('patches', value => parsePatches(value, form));
  return details as LiveDetails;
}

/**
 * Sensor id to its patch part, or `undefined` for a `patches` of the wrong
 * shape: a name not of the form `patch-<n>`, or one part named twice.
 */
function parsePatches(value: unknown, form: FormData): ReadonlyMap<string, Blob> | undefined {
  const names = mapOf(value, name => (typeof name === 'string' && /^patch-\d+$/.test(name) ? name : undefined));
  if (names === undefined || new Set(names.values()).size !== names.size) return undefined;
  const patches = new Map<string, Blob>();
  for (const [id, name] of names) {
    const part = form.get(name);
    if (part instanceof Blob) patches.set(id, part);
  }
  return patches;
}

/** An object's entries as a map, or `undefined` where it is not an object or any value fails `parse`. */
function mapOf<T>(value: unknown, parse: (entry: unknown) => T | undefined): Map<string, T> | undefined {
  if (!isRecord(value)) return undefined;
  const map = new Map<string, T>();
  for (const [key, entry] of Object.entries(value)) {
    const parsed = parse(entry);
    if (parsed === undefined) return undefined;
    map.set(key, parsed);
  }
  return map;
}

/** An object holding any of `keys`, each a number from 0. Other keys are dropped. */
function knownNumbers<T>(value: unknown, keys: readonly string[]): T | undefined {
  if (!isRecord(value)) return undefined;
  const out: Record<string, number> = {};
  for (const key of keys) {
    if (value[key] === undefined) continue;
    if (!nonNegative(value[key])) return undefined;
    out[key] = value[key];
  }
  return out as T;
}

/**
 * Only `state`, `rate_fps` and `frame_age_ms` are read. Any `model` and
 * `usb_id` are non-empty, and any `mode_asked` and `mode_got` a mode.
 */
function parseCamera(value: unknown): LiveCamera | undefined {
  if (!isRecord(value)) return undefined;
  if (['model', 'usb_id'].some(key => key in value && !isText(value[key]))) return undefined;
  if ('mode_asked' in value && !isMode(value.mode_asked, true)) return undefined;
  if ('mode_got' in value && !isMode(value.mode_got, false)) return undefined;
  const numbers = knownNumbers<LiveCamera>(value, ['rate_fps', 'frame_age_ms']);
  if (numbers === undefined) return undefined;
  if (value.state === undefined) return numbers;
  if (value.state !== 'ok' && value.state !== 'lost') return undefined;
  return { state: value.state, ...numbers };
}

/** A `width` and `height` in whole pixels, and with `withRate` a `rate_fps` from 0. */
function isMode(value: unknown, withRate: boolean): boolean {
  if (!isRecord(value)) return false;
  const size = (n: unknown) => Number.isInteger(n) && (n as number) > 0;
  return size(value.width) && size(value.height) && (!withRate || nonNegative(value.rate_fps));
}

function parseDrift(value: unknown): LiveDrift | undefined {
  if (!isRecord(value)) return undefined;
  if (value.unmeasured !== undefined) {
    return typeof value.unmeasured === 'string' && value.unmeasured !== ''
      ? { unmeasured: value.unmeasured }
      : undefined;
  }
  const { tolerance_px: tolerance } = value;
  if (!nonNegative(tolerance)) return undefined;
  if (value.failed !== undefined) {
    const { failed, past } = value;
    if (typeof failed !== 'string' || failed === '' || past !== true) return undefined;
    if (['px', 'alignment', 'error_px'].some(key => key in value)) return undefined;
    return { failed, tolerance_px: tolerance, past };
  }
  // `past` is whether `error_px` is above `tolerance_px`; one that disagrees is the wrong shape.
  const { px, alignment, error_px: error, past } = value;
  if (!nonNegative(px) || !isHomography(alignment)) return undefined;
  if (!nonNegative(error) || past !== error > tolerance) return undefined;
  return { px, alignment, error_px: error, tolerance_px: tolerance, past };
}

/** Nine finite numbers, the last 1. */
function isHomography(value: unknown): value is Homography {
  return Array.isArray(value) && value.length === 9 && value.every(finite) && value[8] === 1;
}

/** The most frames `delays` lists in `slowest`. */
const SLOWEST = 10;

/**
 * Every field of `delays` is required, and each time must read as one.
 * `slowest` holds at most {@link SLOWEST} frames, slowest first. `by_load`
 * has no row other than `LOADS`, and each row has a frame.
 */
function parseDelays(value: unknown): LiveDelays | undefined {
  if (!isRecord(value)) return undefined;
  // `count`, `max_ms` and `median_ms` are checked as a `by_load` row's are.
  const all = parseLoadRow(value);
  const { since, mean_ms: mean } = value;
  if (all === undefined || !isTime(since) || !nonNegative(mean)) return undefined;
  if (!Array.isArray(value.slowest) || value.slowest.length > SLOWEST) return undefined;
  const slowest = value.slowest.map(parseSlowFrame);
  if (!slowest.every(frame => frame !== undefined)) return undefined;
  if (slowest.some((frame, i) => i > 0 && frame.service_delay_ms > slowest[i - 1].service_delay_ms)) return undefined;
  if (!isRecord(value.by_load)) return undefined;
  const byLoad: Partial<Record<LiveLoad, LiveLoadRow>> = {};
  for (const [load, sent] of Object.entries(value.by_load)) {
    const row = parseLoadRow(sent);
    if (!LOADS.includes(load as LiveLoad) || row === undefined || row.count < 1) return undefined;
    byLoad[load as LiveLoad] = row;
  }
  return { since, ...all, mean_ms: mean, slowest, by_load: byLoad };
}

/**
 * Only `state`, `every_s` and `paused` are read. A failed detector has a
 * reason, and an `ok` one what {@link isEngine} checks and any `model` non-empty.
 * `every_s` is a number above 0, and comes with `paused`, a boolean.
 */
function parseDetector(value: unknown): LiveDetector | undefined {
  if (!isRecord(value)) return undefined;
  if (value.state === 'failed') return isText(value.reason) ? { state: 'failed' } : undefined;
  if (value.state !== 'ok' || !isEngine(value)) return undefined;
  if ('model' in value && !isText(value.model)) return undefined;
  const { every_s: every, paused } = value;
  if (!('every_s' in value)) return typeof paused === 'boolean' ? undefined : { state: 'ok' };
  return positive(every) && typeof paused === 'boolean' ? { state: 'ok', every_s: every, paused } : undefined;
}

/** Only `paused` is read, of a classifier that has what {@link isEngine} checks. */
function parseClassifier(value: unknown): LiveClassifier | undefined {
  if (!isRecord(value) || !isEngine(value)) return undefined;
  const { paused } = value;
  if (paused === undefined) return {};
  return typeof paused === 'boolean' ? { paused } : undefined;
}

/**
 * Non-empty `engine` and `device`, any `version` non-empty and any `dpt` a
 * number above 0, as `classifier` and an `ok` detector give them.
 */
function isEngine(value: Record<string, unknown>): boolean {
  if (!isText(value.engine) || !isText(value.device)) return false;
  return (!('version' in value) || isText(value.version)) && (!('dpt' in value) || positive(value.dpt));
}

/** A non-empty string. */
function isText(value: unknown): value is string {
  return typeof value === 'string' && value !== '';
}

const SLOW_FRAME_TIMES = ['service_delay_ms', 'capture_ms', 'decode_ms', 'cut_ms', 'classify_ms'] as const;

function parseSlowFrame(value: unknown): LiveSlowFrame | undefined {
  if (!isRecord(value) || !isTime(value.at)) return undefined;
  if (!SLOW_FRAME_TIMES.every(key => nonNegative(value[key]))) return undefined;
  const sensors = count(value.sensors);
  const { detector, drift } = value;
  if (sensors === undefined || typeof detector !== 'boolean' || typeof drift !== 'boolean') return undefined;
  const times = Object.fromEntries(SLOW_FRAME_TIMES.map(key => [key, value[key]])) as Record<
    (typeof SLOW_FRAME_TIMES)[number],
    number
  >;
  return { at: value.at, ...times, sensors, detector, drift };
}

function parseLoadRow(value: unknown): LiveLoadRow | undefined {
  if (!isRecord(value)) return undefined;
  const frames = count(value.count);
  const { max_ms: max, median_ms: median } = value;
  if (frames === undefined || !nonNegative(max) || !nonNegative(median)) return undefined;
  return { count: frames, max_ms: max, median_ms: median };
}

/** An RFC 3339 time with an offset, as `LIVE.md` gives every time. */
const TIME = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})$/;

/** A string that reads as a time, in the form of {@link TIME}. */
function isTime(value: unknown): value is string {
  return typeof value === 'string' && TIME.test(value) && !Number.isNaN(Date.parse(value));
}

function parseMessage(value: unknown): LiveMessage | undefined {
  if (!isRecord(value) || !isTime(value.time)) return undefined;
  const { message } = value;
  if (!isRecord(message)) return undefined;
  return { message, time: value.time };
}

/** A number from 0 to 1, or `undefined`. */
function fraction(value: unknown): number | undefined {
  return nonNegative(value) && value <= 1 ? value : undefined;
}

/** An integer from 0, or `undefined`. */
function count(value: unknown): number | undefined {
  return nonNegative(value) && Number.isInteger(value) ? value : undefined;
}

function nonNegative(value: unknown): value is number {
  return finite(value) && value >= 0;
}

function positive(value: unknown): value is number {
  return finite(value) && value > 0;
}

function parseJson(text: string): unknown {
  try {
    return JSON.parse(text) as unknown;
  } catch (err) {
    throw new LiveError(`the answer is not JSON: ${errorText(err)}`);
  }
}

/** An error's message, or the value as text where it is not an `Error`. */
export function errorText(err: unknown): string {
  return err instanceof Error ? err.message : String(err);
}

/** Whether a value is an object with string keys. */
function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

/** Validate the JSON part, field by field. Keys this page does not read are dropped. */
export function parsePayload(data: unknown): LivePayload {
  if (!isRecord(data)) throw new LiveError('the answer is not an object');
  if (data.version !== LIVE_VERSION) {
    throw new LiveError(
      `the service speaks \`version\` ${JSON.stringify(data.version)}, and this page reads ${LIVE_VERSION}`
    );
  }

  const frameId = nullableString(data, 'frame_id');
  const capturedAt = nullableString(data, 'captured_at');
  if (capturedAt !== null && !isTime(capturedAt)) throw new LiveError('`captured_at` is not a time');

  if (!isRecord(data.l1)) throw new LiveError('`l1` is not an object');
  const l1: Record<string, LiveSensorState> = {};
  for (const [id, entry] of Object.entries(data.l1)) {
    l1[id] = parseSensorState(id, entry);
  }

  return {
    version: LIVE_VERSION,
    frame_id: frameId,
    captured_at: capturedAt,
    l1,
    ...(data.l0 === undefined ? {} : { l0: parseL0(data.l0) }),
  };
}

function nullableString(data: Record<string, unknown>, field: string): string | null {
  const value = data[field];
  if (value === null) return null;
  if (typeof value !== 'string' || value === '') {
    throw new LiveError(`\`${field}\` is neither a string nor null`);
  }
  return value;
}

function parseSensorState(id: string, entry: unknown): LiveSensorState {
  if (!isRecord(entry)) throw new LiveError(`\`l1\` sensor \`${id}\` is not an object`);
  if (entry.state !== 'occupied' && 'confidence' in entry) {
    throw new LiveError(`\`l1\` sensor \`${id}\` is ${JSON.stringify(entry.state)} with a confidence`);
  }
  switch (entry.state) {
    case 'occupied':
      if (fraction(entry.confidence) === undefined) {
        throw new LiveError(`\`l1\` sensor \`${id}\` is occupied with no confidence from 0 to 1`);
      }
      return { state: 'occupied', confidence: entry.confidence as number };
    case 'clear':
      return { state: 'clear' };
    case 'unknown':
      if (typeof entry.reason !== 'string' || entry.reason === '') {
        throw new LiveError(`\`l1\` sensor \`${id}\` is unknown with no reason`);
      }
      return { state: 'unknown', reason: entry.reason };
    default:
      throw new LiveError(`\`l1\` sensor \`${id}\` reads ${JSON.stringify(entry.state)}`);
  }
}

function parseL0(data: unknown): LiveL0 {
  if (!isRecord(data)) throw new LiveError('`l0` is not an object');
  if (typeof data.frame_id !== 'string') throw new LiveError('`l0.frame_id` is not a string');
  if (!isTime(data.captured_at)) throw new LiveError('`l0.captured_at` is not a time');
  if (!Array.isArray(data.detections)) throw new LiveError('`l0.detections` is not a list');
  return {
    frame_id: data.frame_id,
    captured_at: data.captured_at,
    detections: data.detections.map((entry, index) => parseDetection(entry, index)),
  };
}

function parseDetection(data: unknown, index: number): Detection {
  if (!isRecord(data)) throw new LiveError(`\`l0\` detection ${index} is not an object`);
  const centre = data.centre;
  if (!isRecord(centre) || !finite(centre.x) || !finite(centre.y)) {
    throw new LiveError(`\`l0\` detection ${index} has no centre`);
  }
  if (!finite(data.angle)) throw new LiveError(`\`l0\` detection ${index}'s \`angle\` is not a number`);
  for (const field of ['length', 'width'] as const) {
    if (!nonNegative(data[field])) throw new LiveError(`\`l0\` detection ${index}'s \`${field}\` is not a number from 0`);
  }
  if (fraction(data.confidence) === undefined) {
    throw new LiveError(`\`l0\` detection ${index}'s \`confidence\` is not a number from 0 to 1`);
  }
  if (!isText(data.class)) throw new LiveError(`\`l0\` detection ${index} has no class`);
  return {
    centre: { x: centre.x as number, y: centre.y as number },
    length: data.length as number,
    width: data.width as number,
    angle: data.angle as number,
    class: data.class,
    confidence: data.confidence as number,
  };
}

function finite(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value);
}

/**
 * The app the DOM suites stand up, and the parts of it they reach for,
 * written once (#131).
 *
 * Five suites each forged their own `globalThis.fetch`, and four of those
 * respelled the same microtask wait with a hand-tuned loop count — `< 5`,
 * `< 8`, `< 5`, `< 10`. The counts were the flake surface: each was tuned to
 * the render depth its own suite happened to need, so a component gaining one
 * await turn broke whichever suite had guessed lowest. Nothing here counts
 * turns for a caller: `quiet` turns the queue until the store has been left
 * alone, under one bound generous enough for every suite. It is private to
 * `settled`, the wait being a DOM suite's alone (#149): a suite driving a
 * model against a fake dependency has the call itself to await, and watching
 * this counter would be waiting on a store nothing put behind `fetch`.
 *
 * Tests only — nothing under `src` imports this, and it defines no element
 * either. A suite's own `import "../src/ui/tc-app.js"` is what registers
 * `tc-app`, and that import is what makes it a DOM suite.
 */

import type { LookBand, LookCommand, LookPower, LookRail, LookView } from "@rails49/look";
import { press } from "@rails49/look/testing";

import type { Drawing } from "../../src/model/drawing.js";
import type { Editor } from "../../src/model/editor.js";
import type {
  BackupDoc,
  DecoderDoc,
  ModelDoc,
  Review,
  RosterDoc,
  TrainDoc,
} from "../../src/model/store.js";
import type { ViewId } from "../../src/model/views.js";
import type { TcApp } from "../../src/ui/tc-app.js";
import type { TcEditor } from "../../src/ui/tc-editor.js";
import type { TcPanel } from "../../src/ui/tc-panel.js";
import type { TcSettings } from "../../src/ui/tc-settings.js";
import type { TcStock } from "../../src/ui/tc-stock.js";
import type { TcThrottle } from "../../src/ui/tc-throttle.js";

/** A store nobody has run `git init` in, which is what a fresh installation
 *  is and what every suite that never opens the backup dialog runs against
 *  (ADR-0053). */
export const UNBACKED: BackupDoc = {
  root: "/home/somebody/tc49",
  repository: false,
  inside: null,
  remote: null,
  key: "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIFakeKeyForTheSuite tc49 backup",
  automatic: false,
  needs: [],
  outstanding: [],
  oversize: [],
  backups: [],
  copy: { waiting: 0, since: null, stale: false, ok: null, said: "", refused: false },
};

/** A drawing the store is happy with: nothing to report. */
export const CLEAN: Review = {
  red_pins: [],
  unpaired_portals: [],
  junctions: [],
  joints: [],
  motor_faults: [],
  layout: null,
  explain: null,
  refused: null,
  offending: [],
};

/** What the store answers on each of the routes the editor asks. A suite
 *  hands `serving` the ones it cares about and leaves the rest, and swaps any
 *  of them mid-test on the handle it gets back. */
export interface Answers {
  /** The names `/drawings` lists. */
  drawings: string[];
  /** The trains a railroad owns, each with its length and what a person
   *  driving it can switch, which is what `/rosters/<name>/trains` answers
   *  (ADR-0039, ADR-0045). */
  rosterOf: (railroad: string) => Record<string, TrainDoc>;
  /** The roster **as the document it is**, which is what `/rosters/<name>`
   *  answers and what the stock screen edits: the two are different shapes on
   *  two routes, one derived and one as written (#388). */
  documentOf: (railroad: string) => RosterDoc;
  /** A railroad's timetables by name, each the document
   *  `/timetables/<railroad>/<name>` answers; `/timetables/<railroad>` lists
   *  the names. A name it does not have is a 404 in the store's words, and
   *  `refuses` gives a document the store has and will not read (#1349). */
  timetables: (railroad: string) => Record<string, unknown>;
  /** The file's text `/timetables/<railroad>/<name>` answers to
   *  `Accept: application/yaml`, under `application/yaml`, for a name
   *  `timetables` has. A name it does not have, and one `refuses` gives, is
   *  the JSON refusal the document's read is (#1380). By default the document
   *  written as JSON, which YAML reads. */
  timetableText: (railroad: string, name: string) => string;
  /** Every model the installation knows, which `/catalogue` answers. An
   *  installation that has written none answers an empty map — a fresh box,
   *  and not a fault (#392). */
  catalogue: Record<string, ModelDoc>;
  /** The installation's decoders by address, each the record
   *  `/decoders/<addr>` answers. An address it does not have is a 404 in the
   *  store's words (#1481). */
  decoders: Record<string, DecoderDoc>;
  /** Every write the store has been given, in the order they arrived: what a
   *  suite about a screen that writes reads to see what was written. Each
   *  `PUT`, and the `POST` that copies a railroad (#729), which writes
   *  documents of its own and is a write for the same reason. A photo's body
   *  is the bytes it arrived as, that route being the only one whose body is
   *  not JSON (`sent`, docs/SYSTEM.md). */
  saved: { path: string; body: unknown }[];
  /** Every `DELETE` the store has taken, by path, in the order they arrived
   *  (#976). One it refuses (`refuses`) is not recorded: it deleted nothing. */
  deleted: string[];
  /** What `/drawings/<name>` answers with. */
  read: (name: string) => Drawing;
  /** What `/review` answers with. */
  review: () => Promise<Review>;
  /** What the backup routes answer: where backup stands, and what git said
   *  where a press asked it to do something. */
  backup: BackupDoc;
  /** A failure every route rejects with instead of answering, which is what a
   *  store that is not running looks like from here. */
  broken: Error | null;
  /** Which calls something in front of the store answers instead of it, and
   *  with what: a status, and a page that does not parse as JSON. What a
   *  proxy whose route table is stale does to a store that is up and
   *  answering, which is how #405 reached a person as the JSON parser's own
   *  words. `null` for a path the store itself answers, which is every path
   *  by default. */
  intercepted: (path: string) => { status: number; statusText: string } | null;
  /** What the camera answers `GET /camera/snapshot` with. **Not the store**: a
   *  camera app answers that route and no app of this repository does, so it is
   *  its own answer here (docs/SYSTEM.md, #629). A **200** carries the picture
   *  it took and any other status is no picture, there being nothing else to
   *  read out of it. A promise for a suite that wants to look at the screen
   *  while the camera is being waited on. */
  camera: () => Take | Promise<Take>;
  /** What the `camera` app answers `GET /picture/<railroad>/<train>` with,
   *  given the path and the signal that aborts the page's read: a status, and
   *  for a 200 the stream of parts. Not the store either (ADR-0082). By
   *  default a 502, which is the app with no frame to give. */
  picture: (path: string, signal: AbortSignal) => Stream;
  /** What the installation answers `GET /box` with. **Not the store** either:
   *  the installation answers it, on the page's origin, and only on a box it
   *  runs on (#745). By default what `localhost` answers, vite's own page
   *  under a 200, which reads as no, so no suite sees the Box part unless it
   *  asks for one. */
  box: () => Reply;
  /** What the installation answers `POST /box/off` with. A promise for a
   *  suite that wants to look at the dialog while the request is out. */
  off: () => Reply | Promise<Reply>;
  /** A write held in flight: the promise a `PUT` on that path waits on before
   *  it is answered, which is what a suite that wants to look at the screen
   *  while a write is still outstanding holds it with — the way a promise from
   *  `camera` holds a picture. `null` for a write answered at once, which is
   *  every write by default. What the answer then **is** stays `intercepted`'s,
   *  so a held write the store refuses is the two of them together. */
  held: (path: string) => Promise<void> | null;
  /** What the store refuses a write with, in its own words under its own
   *  status: a JSON body carrying `error`, which is the store answering and not
   *  something in front of it (`intercepted`). Nothing is recorded in `saved`
   *  for it — a refusal writes nothing. `null` for a write the store takes,
   *  which is every write by default. The read of one timetable is refused
   *  through it too. */
  refuses: (path: string) => { status: number; error: string } | null;
}

/** One answer from the camera: the status, the words the browser puts on it,
 *  and the JPEG where the status is 200. */
export interface Take {
  status: number;
  statusText?: string;
  jpeg?: Uint8Array;
}

/** One answer from the camera app: the status, and the body where it is 200. */
export interface Stream {
  status: number;
  body?: ReadableStream<Uint8Array>;
}

/** One answer from the installation: the status and the body as text, which
 *  is JSON from `GET /box` and a line of plain text from `POST /box/off`. */
export interface Reply {
  status: number;
  body: string;
}

/** What vite answers at `localhost` for a path it has no route for: its own
 *  page under a 200. */
const FALLBACK: Reply = { status: 200, body: "<!doctype html><html></html>" };

/** The routes the installation answers (#745). */
const BOX = "/box";
const OFF = "/box/off";

/** The route the camera answers, which the page fetches on its own origin as
 *  it fetches the store's (docs/DEPLOY.md). */
const SNAPSHOT = "/camera/snapshot";

/** The store's routes for one railroad's timetables (#1349). */
const TIMETABLES = "/timetables/";

/** The store's route for one decoder's record (#1476). */
const DECODERS = "/decoders/";

/** The camera app's route, a camera car's live picture (ADR-0082). */
const PICTURE = "/picture/";

/** How often the store has been asked anything. `quiet` watches this instead
 *  of counting turns, so what it waits for is the shell falling silent. */
let asked = 0;

/** Put a store behind `fetch` for the suite, answering `answers` and its own
 *  defaults for the rest. */
export function serving(answers: Partial<Answers> = {}): Answers {
  const store: Answers = {
    drawings: [],
    rosterOf: () => ({}),
    documentOf: (railroad) => ({ roster: railroad, trains: {} }),
    timetables: () => ({}),
    timetableText: (railroad, name) => JSON.stringify(store.timetables(railroad)[name], null, 2),
    catalogue: {},
    decoders: {},
    saved: [],
    deleted: [],
    read: (name) => {
      throw new Error(`no drawing '${name}'`);
    },
    review: () => Promise.resolve(CLEAN),
    backup: UNBACKED,
    broken: null,
    intercepted: () => null,
    // A box with no camera, which is most of them: the press that asks for a
    // picture has to answer in words whatever comes back (#629).
    camera: () => ({ status: 502, statusText: "Bad Gateway" }),
    picture: () => ({ status: 502 }),
    box: () => FALLBACK,
    off: () => FALLBACK,
    held: () => null,
    refuses: () => null,
    ...answers,
  };
  globalThis.fetch = ((path: string, init?: RequestInit) => {
    asked += 1;
    // Before `broken`, which is the store not running: the camera and the
    // installation are other apps, and a store that is down says nothing
    // about them.
    if (path === SNAPSHOT) return Promise.resolve(store.camera()).then(pictured);
    if (path.startsWith(PICTURE)) {
      const { status, body } = store.picture(path, init!.signal!);
      return Promise.resolve({
        ok: status === 200,
        status,
        body: body ?? null,
      } as unknown as Response);
    }
    if (path === BOX) return Promise.resolve(store.box()).then(replied);
    if (path === OFF) return Promise.resolve(store.off()).then(replied);
    if (store.broken !== null) return Promise.reject(store.broken);
    // Read on the call rather than on the answer: what is in front of the
    // store is in front of it when the call arrives, whenever it is answered.
    const between = store.intercepted(path);
    const method = init?.method ?? "GET";
    if (method === "PUT" || (method === "POST" && path.startsWith("/railroads/"))) {
      const written = (): Response => {
        if (between !== null) return interposed(between);
        const refusal = store.refuses(path);
        if (refusal !== null) return refused(refusal);
        store.saved.push({ path, body: sent(init?.body) });
        return {
          ok: true,
          json: () => Promise.resolve({ saved: path }),
        } as unknown as Response;
      };
      const holding = store.held(path);
      return holding === null ? Promise.resolve(written()) : holding.then(written);
    }
    if (method === "DELETE") {
      if (between !== null) return Promise.resolve(interposed(between));
      const refusal = store.refuses(path);
      if (refusal !== null) return Promise.resolve(refused(refusal));
      store.deleted.push(path);
      return Promise.resolve({
        ok: true,
        json: () => Promise.resolve({ deleted: path }),
      } as unknown as Response);
    }
    if (between !== null) return Promise.resolve(interposed(between));
    const unread = path.startsWith(TIMETABLES)
      ? unreadable(store, path)
      : path.startsWith(DECODERS)
        ? undecoded(store, path)
        : null;
    if (unread !== null) return Promise.resolve(refused(unread));
    const [railroad, name] = path.startsWith(TIMETABLES) ? timetableAt(path) : [];
    if (name !== undefined && asksForYaml(init)) {
      return Promise.resolve(
        new Response(store.timetableText(railroad!, name), {
          headers: { "content-type": "application/yaml" },
        }),
      );
    }
    return answered(store, path).then(
      (body) =>
        ({ ok: true, json: () => Promise.resolve(body) }) as unknown as Response,
    );
  }) as unknown as typeof fetch;
  return store;
}

/** Whether a call asks for YAML in its `Accept`. */
function asksForYaml(init: RequestInit | undefined): boolean {
  return (new Headers(init?.headers).get("accept") ?? "").includes("application/yaml");
}

/** What a `PUT` carried, as the route takes it: a photo's own bytes, which is
 *  the one body this app sends that is not a document, and the document
 *  everywhere else. */
function sent(body: BodyInit | null | undefined): unknown {
  if (body === undefined || body === null) return undefined;
  if (body instanceof Uint8Array) return body;
  return JSON.parse(String(body));
}

/** What the installation answers, as `fetch` hands it over. */
function replied(reply: Reply): Response {
  return new Response(reply.body, { status: reply.status });
}

/** What the camera answers: the picture it took under `image/jpeg`, or a status
 *  that is not 200 and no picture at all. Its body is read with
 *  `arrayBuffer`, the picture being bytes and not a document. */
function pictured(took: Take): Response {
  const jpeg = took.jpeg ?? new Uint8Array();
  return {
    ok: took.status < 400,
    status: took.status,
    statusText: took.statusText ?? "",
    headers: new Headers({ "content-type": "image/jpeg" }),
    arrayBuffer: () => Promise.resolve(jpeg.buffer),
    json: () => Promise.reject(new SyntaxError("Unexpected token 'ÿ'")),
  } as unknown as Response;
}

/** What something in front of the store answers with: the status it chose and
 *  a page of its own, which the helper reads as an answer that is not the
 *  store's (model/store.ts). The write is not recorded — nothing reached the
 *  store to write it. */
function interposed(what: { status: number; statusText: string }): Response {
  return {
    ok: what.status < 400,
    status: what.status,
    statusText: what.statusText,
    headers: new Headers({ "content-type": "text/html; charset=utf-8" }),
    json: () => Promise.reject(new SyntaxError("Unexpected token '<'")),
  } as unknown as Response;
}

/** What the store answers a write it refuses with: its status, and its own
 *  words under `error` in a JSON body, which is how `model/store.ts` tells a
 *  refusal from an answer that is not the store's. */
function refused(what: { status: number; error: string }): Response {
  return {
    ok: false,
    status: what.status,
    statusText: "",
    headers: new Headers({ "content-type": "application/json" }),
    json: () => Promise.resolve({ error: what.error }),
  } as unknown as Response;
}

/** The railroad and the timetable a `/timetables` path names, each decoded;
 *  no name on the path that lists them. */
function timetableAt(path: string): [string, string | undefined] {
  const [railroad, name] = path.slice(TIMETABLES.length).split("/").map(decodeURIComponent);
  return [railroad!, name];
}

/** What the store refuses the read of one timetable with: what a suite says
 *  it does (`refuses`), or a 404 for a name the railroad has none of. `null`
 *  for a read it answers. */
function unreadable(store: Answers, path: string): { status: number; error: string } | null {
  const [railroad, name] = timetableAt(path);
  if (name === undefined) return null;
  const refusal = store.refuses(path);
  if (refusal !== null || name in store.timetables(railroad)) return refusal;
  return { status: 404, error: `no timetable '${railroad}/${name}'` };
}

/** The 404 the store answers for an address it has no decoder for, or
 *  `null` for one it has. */
function undecoded(store: Answers, path: string): { status: number; error: string } | null {
  const addr = decodeURIComponent(path.slice(DECODERS.length));
  return addr in store.decoders ? null : { status: 404, error: `no decoder '${addr}'` };
}

/** The store's side of one call, over the routes the editor asks
 *  (EDITOR.md#implementation). */
function answered(store: Answers, path: string): Promise<unknown> {
  if (path === "/review") return store.review();
  if (path.startsWith(TIMETABLES)) {
    const [railroad, name] = timetableAt(path);
    const held = store.timetables(railroad);
    return Promise.resolve(
      name === undefined ? { timetables: Object.keys(held).sort() } : held[name],
    );
  }
  if (path === "/backup" || path.startsWith("/backup/")) {
    return Promise.resolve(store.backup);
  }
  if (path === "/drawings") return Promise.resolve({ drawings: [...store.drawings] });
  if (path === "/catalogue") return Promise.resolve({ models: store.catalogue });
  if (path.startsWith(DECODERS)) {
    return Promise.resolve(store.decoders[decodeURIComponent(path.slice(DECODERS.length))]);
  }
  if (path.startsWith("/rosters/")) {
    const rest = path.slice("/rosters/".length);
    // The document and the derived answer are two routes, and the suffix is
    // what tells them apart the same way the store's own face does.
    const railroad = decodeURIComponent(rest.replace(/\/trains$/, ""));
    return rest.endsWith("/trains")
      ? Promise.resolve({ roster: railroad, trains: store.rosterOf(railroad) })
      : Promise.resolve(store.documentOf(railroad));
  }
  const name = decodeURIComponent(path.slice("/drawings/".length));
  return Promise.resolve(store.read(name));
}

/** Turns to keep the queue moving after the last ask: enough for the longest
 *  chain an answer is delivered down, and generous because a microtask costs
 *  nothing. */
const QUIET = 20;

/** The one bound there is: a shell that never stops asking gives the wait up
 *  and fails on its assertion, rather than hanging the run. */
const BOUND = 500;

/** Turn the microtask queue until the store has been left alone: every answer
 *  in flight delivered, and every ask an answer set off answered in turn. */
async function quiet(): Promise<void> {
  let idle = 0;
  for (let turn = 0; idle < QUIET && turn < BOUND; turn++) {
    const was = asked;
    await Promise.resolve();
    idle = asked === was ? idle + 1 : 0;
  }
}

/** Let the store answers in flight settle, then let Lit paint what they said —
 *  the app, the views inside it and what those drew, the band included, or
 *  one component mounted alone and what it drew. */
export async function settled(shell: Element): Promise<void> {
  await quiet();
  await painted(shell);
}

/** One element and everything inside its shadow root, painted. The views nest
 *  a level deeper than the band and the bar, so this walks rather than reading
 *  one level. */
async function painted(part: Element): Promise<void> {
  const painting = (part as Element & { updateComplete?: Promise<boolean> })
    .updateComplete;
  if (painting !== undefined) await painting;
  const inside = (part as Element & { renderRoot?: ParentNode }).renderRoot;
  if (inside === undefined) return;
  for (const child of inside.querySelectorAll("*")) await painted(child);
}

/** A mounted app, settled, showing `view`: what every DOM suite starts from.
 *  The view is set the way an operator sets it, in the hash. */
export async function mounted(view: ViewId = "edit"): Promise<TcApp> {
  location.hash = `#${view}`;
  const shell = document.createElement("tc-app");
  document.body.append(shell);
  await settled(shell);
  return shell;
}

/** Press the rail's view for one view, which is the one control that switches:
 *  one per view, the current one marked (ADR-0038). */
export async function shows(shell: TcApp, view: ViewId): Promise<void> {
  press(rail(shell).querySelector<LookView>(`look-view[name="${view}"]`)!);
  await settled(shell);
}

/** The editing session the app is holding. It is the component's own, and
 *  reaching through for it is how a DOM suite drives the document. */
export function session(shell: TcApp): Editor {
  return (shell as unknown as { editor: Editor }).editor;
}

/** The band across the top, where what is true of the whole system reads.
 *  What it shows are the app's own children of it. */
export function band(shell: TcApp): LookBand {
  return shell.renderRoot.querySelector("look-band")!;
}

/** The railroad the band names. */
export function named(shell: TcApp): string {
  return band(shell).querySelector("look-about")!.name;
}

/** The faults the band shows, in the order it shows them. */
export function chips(shell: TcApp): string[] {
  return [...band(shell).querySelectorAll("look-chip")].map((one) => one.textContent!.trim());
}

/** Track power on the band. */
export function power(shell: TcApp): LookPower {
  return band(shell).querySelector("look-power")!;
}

/** The settings dialog the app holds, open or shut (ADR-0072). */
export function settings(shell: TcApp): TcSettings {
  return shell.renderRoot.querySelector("tc-settings")!;
}

/** Press the band's gear, the way a pointer does, and let the dialog and the
 *  store's list it asks for again settle. */
export async function settingsOpened(shell: TcApp): Promise<TcSettings> {
  press(band(shell).querySelector("look-gear")!);
  await settled(shell);
  return settings(shell);
}

/** The Settings dialog hidden, as a person's Escape hides it: no longer
 *  open, and its `sl-after-hide` sent. happy-dom has no Web Animations,
 *  which the dialog runs on hiding, so each finishes at once. */
export async function settingsHidden(shell: TcApp): Promise<void> {
  Element.prototype.getAnimations = () => [];
  Element.prototype.animate = function () {
    const animation = new EventTarget();
    queueMicrotask(() => animation.dispatchEvent(new Event("finish")));
    return animation as Animation;
  };
  await settings(shell).renderRoot.querySelector("look-dialog")!.hide();
}

/** The names of the settings dialog's sections on `tab`, each a box, in
 *  order (#1238, #1246). */
export function sections(dialog: TcSettings, tab: string): string[] {
  const legends = `sl-tab-panel[name="${tab}"] > fieldset > legend`;
  return [...dialog.renderRoot.querySelectorAll(legends)].map((heading) =>
    heading.textContent!.trim(),
  );
}

/** The rail down the left, which carries the views and the current view's
 *  commands. */
export function rail(shell: TcApp): LookRail {
  return shell.renderRoot.querySelector("look-rail")!;
}

/** One of the rail's commands, by the command it sends, or `null` where the
 *  current view does not offer it. */
export function railButton(shell: TcApp, id: string): LookCommand | null {
  return rail(shell).querySelector<LookCommand>(`look-command[data-command="${id}"]`);
}

/** Press one of the rail's commands, the way a pointer does. */
export async function pressed(shell: TcApp, id: string): Promise<void> {
  press(railButton(shell, id)!);
  await settled(shell);
}

/** The editing view, and whatever it has drawn inside itself. */
export function editing(shell: TcApp): TcEditor {
  return shell.renderRoot.querySelector("tc-editor")!;
}

/** The run view, and whatever it has drawn inside itself. */
export function running(shell: TcApp): TcPanel {
  return shell.renderRoot.querySelector("tc-panel")!;
}

/** The stock view, and whatever it has drawn inside itself. */
export function stocking(shell: TcApp): TcStock {
  return shell.renderRoot.querySelector("tc-stock")!;
}

/** A tab of an `sl-tab-group` pressed. happy-dom carries no click from a
 *  slotted tab into the group's shadow root, where the group listens, so the
 *  press is the group's own `show`, which a click calls. */
export async function tabbed(shell: TcApp, tab: Element): Promise<void> {
  const group = tab.closest("sl-tab-group") as Element & { show(panel: string): void };
  group.show(tab.getAttribute("panel")!);
  await settled(shell);
}

/** The throttle view, and whatever it has drawn inside itself. */
export function throttling(shell: TcApp): TcThrottle {
  return shell.renderRoot.querySelector("tc-throttle")!;
}

/** The drawing surface the run view is painting on: the SVG a press over the
 *  railroad lands on, and the box a drag is let go inside or outside of. */
export function surface(shell: TcApp): SVGSVGElement {
  return running(shell)
    .renderRoot.querySelector("tc-canvas")!
    .renderRoot.querySelector("svg")!;
}

/** The item chosen from the run view's menu, the way a pointer chooses one. */
export async function chose(shell: TcApp, label: string): Promise<void> {
  const menu = running(shell).renderRoot.querySelector("tc-menu")!;
  const row = [...menu.renderRoot.querySelectorAll("sl-menu-item")].find(
    (one) => one.querySelector("span")!.textContent!.trim() === label,
  )!;
  row.click();
  await settled(shell);
}

/** One of the editing view's own parts, by tag. The views nest inside the app,
 *  so a suite reaching for a canvas or a dialog says which view's it is. */
export function inside(shell: TcApp, tag: string): Element {
  return editing(shell).renderRoot.querySelector(tag)!;
}

/** An edit, as the canvas reports one. */
export function edited(shell: TcApp): void {
  inside(shell, "tc-canvas").dispatchEvent(
    new CustomEvent("edit", { bubbles: true, composed: true }),
  );
}

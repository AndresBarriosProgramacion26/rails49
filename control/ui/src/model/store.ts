/**
 * The store's routes (EDITOR.md, PANEL.md), the shapes they answer with, and
 * nothing else.
 *
 * A railroad's documents — its drawing, its roster — and the installation's
 * catalogue beside them: a model is shared between railroads, so reading one
 * takes no railroad's name (ADR-0045). A document's route answers the document
 * as written and takes it back the same way, so `GET` and `PUT` on one path
 * are inverses; what a run view reads instead is *derived* and hangs below it,
 * `/rosters/<railroad>/trains` being the one there is (#388).
 *
 * `review` is the whole of the editor's view of topology: red pins, the portal
 * labels that pair with nothing, the junctions as symbol groups, the derived
 * layout, its explanation, the refusal where there is one, and the way that
 * refusal is about where it is about one. A drawing with a red pin is the
 * normal state mid-edit, so a refusal arrives inside a 200 and is read rather
 * than caught.
 */

import type { TrainColour } from "../colour.generated.js";
import type { Position } from "../symbols.generated.js";
import type { Drawing } from "./drawing.js";

/** How long the page waits before asking again.
 *
 *  The loaded railroad's wait before a store read is made again
 *  (`model/railroad.ts`), and the session's reconnect period to the broker
 *  (`model/session.ts`). Neither view retries anything: the wait is one number
 *  and lives beside the routes rather than in either model.
 *
 *  The loaded railroad **is** the run (#171), so a page with a railroad on it
 *  wants to be on that railroad and there is no choice left for a person to
 *  make: a store that went away is not a reason to make somebody reload.
 *  Three seconds is long enough not to hammer a port nothing is listening on,
 *  and short enough that restarting the store under an open tab reconnects
 *  while the operator is still looking at it. */
export const RETRY_MS = 3000;

export interface Junction {
  /** `null` where the drawing has not settled one. */
  name: string | null;
  /** What its symbols write as `connection`: nothing is a junction to be
   *  minted, several is a disagreement someone typed. */
  names: string[];
  symbols: string[];
}

/** A way from one block end to another crossing no connection symbol. It is a
 *  connection in itself, and one of its own wires carries the name. */
export interface Joint {
  ends: [string, string];
  wires: [string, string][];
  name: string | null;
  names: string[];
}

export interface Transit {
  ends: [string, string];
  /** The symbols and legs the way took, in order. */
  way: [string, string][];
}

export interface Exclusive {
  transits: [string, string];
  /** The symbols the two ways share that stop them running together. */
  shared: string[];
}

export interface Explained {
  layout: string;
  connections: Record<
    string,
    { transits: Record<string, Transit>; exclusive: Exclusive[] }
  >;
}

export interface Layout {
  layout: string;
  units?: string;
  blocks: Record<
    string,
    {
      length: number;
      /** The address the signal at each end answers to, keyed by the end. An
       *  end no signal stands at is absent, and a block with none says
       *  nothing at all
       *  ([ADR-0022](../../../docs/adr/0022-a-symbol-carries-its-hardware-address.md)). */
      signals?: Record<string, string>;
      /** The block's passing speed in scale km/h; absent is no limit. */
      passing_speed?: number;
      /** The block's stopping speed in scale km/h; absent is 30. */
      stopping_speed?: number;
      /** Where a train stopping in the block comes to rest; absent is `far`. */
      stop_position?: "far" | "centered";
    }
  >;
  connections: Record<
    string,
    {
      transits: Record<string, [string, string]>;
      concurrent?: [string, string][];
      /** The points a way needs thrown, keyed by transit name: one pair per
       *  accessory address, sorted by address, and a point wearing no address
       *  omitted. A transit needing none is absent, and a connection where no
       *  way needs any says nothing at all
       *  ([ADR-0031](../../../docs/adr/0031-the-layout-carries-the-points-a-transit-needs.md)).
       *  A point at an address the drawing lists as reported carries
       *  `reported: true`, and every other leaves it out
       *  ([ADR-0097](../../../docs/adr/0097-a-reported-point-lies-where-device-point-says-and-a-train-waits-for-it.md)). */
      points?: Record<string, { addr: string; position: Position; reported?: true }[]>;
    }
  >;
}

/**
 * The pair of block ends a transit resource joins, or `undefined` where this
 * layout has no such connection or no such transit within it.
 *
 * A resource is written `<connection>.<transit>` on the bus, and what that
 * means is the layout's: a view that split the string and walked the two
 * levels itself would be a second party deciding it. `undefined` is not a
 * fault — a page can be showing another railroad than the picture is about
 * (#175).
 */
export function transitEnds(
  layout: Layout,
  resource: string,
): [string, string] | undefined {
  const [connection, transit] = resource.split(".");
  return layout.connections[connection]?.transits[transit];
}

/** A portal label not worn by exactly two portals — worn once, or worn three
 *  times and more — with the portals wearing it. A label pairs exactly two, so
 *  both are one fault. The refusal names one label and stops, which is why
 *  this is a list. */
export interface UnpairedPortal {
  label: string;
  portals: string[];
}

/** One address wanted in both positions at once. Points sharing an `addr`
 *  answer to one accessory output and move together, so a way needing two of
 *  them set differently cannot be thrown, and two ways declared concurrent
 *  cannot be thrown at once. `transits` is one way for the first and the two
 *  for the second. */
export interface MotorFault {
  connection: string;
  addr: string;
  transits: string[];
  positions: Record<string, string[]>;
}

export interface Review {
  red_pins: string[];
  unpaired_portals: UnpairedPortal[];
  junctions: Junction[];
  joints: Joint[];
  motor_faults: MotorFault[];
  layout: Layout | null;
  explain: Explained | null;
  refused: string | null;
  /** The way or ways a refusal is about, walked where derivation refused. A
   *  refusal about anything else offends no way and this is empty. */
  offending: Transit[];
}

/** What a drawing the store has not answered for yet reads as: nothing red,
 *  nothing unpaired, nothing derived. A surface painting before the first
 *  answer has arrived reads this rather than branching on a null. */
export const UNREVIEWED: Review = {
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

export async function listDrawings(): Promise<string[]> {
  return (await ask<{ drawings: string[] }>("GET", "/drawings")).drawings;
}

export async function readDrawing(name: string): Promise<Drawing> {
  return await ask<Drawing>("GET", `/drawings/${encodeURIComponent(name)}`);
}

/** The drawing written under its name. `leaving` is a page being hidden or
 *  closed: the write goes with `keepalive`, so it outlives the page (ADR-0085,
 *  decision 1). */
export async function saveDrawing(drawing: Drawing, leaving = false): Promise<void> {
  await ask("PUT", `/drawings/${encodeURIComponent(drawing.drawing)}`, drawing, leaving);
}

/**
 * Every document of railroad `from` — drawing, roster, script and clock, those
 * that exist — written again under `to`: what the settings dialog's Copy loaded
 * as… asks for, so the copy has stock to place and a script to run from the
 * start (#729, #737,
 * [ADR-0072](../../../docs/adr/0072-the-railroad-is-loaded-from-a-settings-dialog-and-the-store-records-which.md)).
 * The store refuses a `to` that is already a railroad (409) and a `from` it
 * has no drawing for (404), in its own words, and then writes nothing.
 */
export async function copyRailroad(from: string, to: string): Promise<void> {
  await ask("POST", `/railroads/${encodeURIComponent(from)}/copy`, { to });
}

/** Delete a railroad whole — its drawing, roster, script, clock and
 *  scenarios — which is what the settings dialog's Delete asks for (#1074).
 *  The store backs up first, and refuses the loaded railroad and a backup that failed (409) in
 *  its own words, and a name it has no railroad for (404). */
export async function deleteRailroad(name: string): Promise<void> {
  await ask("DELETE", `/railroads/${encodeURIComponent(name)}`);
}

export async function review(drawing: Drawing): Promise<Review> {
  return await ask<Review>("POST", "/review", drawing);
}

/**
 * A railroad's trains: every one it owns, whether on the layout or off it
 * ([ADR-0039](../../../docs/adr/0039-a-train-may-be-off-the-layout.md)).
 *
 * An asset of the railroad rather than a fact about the run, which is the line
 * [ADR-0010](../../../docs/adr/0010-asset-store-serves-coarse-read-only-documents.md)
 * draws: the store says what stock there is and how long each train is, the
 * bus says where it stands.
 *
 * **Derived, which is why it is a path below the roster**: what the run views
 * read is worked out from the cars a train is made of, and the document those
 * cars are written in is `/rosters/<railroad>` itself
 * ([#388](https://github.com/rails49/control/issues/388)).
 */
export interface TrainsDoc {
  roster: string;
  trains: Record<string, TrainDoc>;
}

/** One train on the roster: how long it is, what a person driving it can
 *  switch, whether it carries a camera, the model of its first locomotive,
 *  its cars' addresses and its colour. The first five are **derived from the
 *  cars it is made of**
 *  ([ADR-0045](../../../docs/adr/0045-the-railroad-owns-cars-and-a-train-is-an-ordered-list-of-them.md));
 *  the colour is written with the train.
 *  The cars themselves and which DCC number each function sits on are not
 *  here: a decoder detail is no view's (ui/THROTTLE.md). */
export interface TrainDoc {
  length: number;
  functions: Fn[];
  /** Whether a car in the train carries a camera — never where it answers,
   *  which is the `camera` app's (ADR-0082). */
  camera: boolean;
  /** The `model` of the train's first locomotive, head first, which the
   *  throttle draws the train as; `null` where the train has none. A model
   *  name is not a decoder detail. */
  locomotive: string | null;
  /** The address of every car that has one, head first, which the throttle
   *  shows for a person to drive the train from another throttle and never
   *  writes (#1033). */
  addresses: string[];
  /** The colour the run view draws the train's route and marks in. */
  colour: TrainColour;
}

/** One thing a person can switch on a train, by the name the catalogue gives
 *  it: `headlights`, `vacuum`. The name is the whole of it — a function is one
 *  bit, so there is no value list to carry (`tc49.lib.roster.Function`,
 *  ADR-0063). */
export interface Fn {
  name: string;
  /** `latching` or `momentary`, as the catalogue says the function answers
   *  its button. The trains route leaves out a function that is `off`. */
  mode: string;
}

export async function readTrains(railroad: string): Promise<TrainsDoc> {
  return await ask<TrainsDoc>(
    "GET",
    `/rosters/${encodeURIComponent(railroad)}/trains`,
  );
}

/**
 * A railroad's roster **as the document it is**: the cars it owns, and the
 * trains made up from them
 * ([ADR-0045](../../../docs/adr/0045-the-railroad-owns-cars-and-a-train-is-an-ordered-list-of-them.md)).
 *
 * What the stock screen edits, which is why it is this and not `TrainsDoc`:
 * the derived answer withholds the cars, the addresses and the function
 * numbers on purpose, and those are exactly what there is to edit. `GET` and
 * `PUT` on the same path are inverses, and a `PUT` is the whole document — a
 * roster saved without a car is that car removed
 * ([#388](https://github.com/rails49/control/issues/388)).
 */
export interface RosterDoc {
  /** The railroad that owns it, which is the name in the path. */
  roster: string;
  /** The **identified stock**: an item with an address, or with a field
   *  corrected on that item. A railroad that owns nothing yet has none, which
   *  is a drawing saved this morning and not a fault. */
  cars?: Record<string, CarDoc>;
  trains: Record<string, RosterTrain>;
}

/** One item the railroad owns: its model, with anything true of this item and
 *  not of the product said over the top of it. Every field but `model` is
 *  optional, and stating none is legal — a name is worth having wherever a
 *  person wants one. */
export interface CarDoc {
  model: string;
  /** The number programmed into its decoder, **as a string**, naming no
   *  system as a point's address does not. Absent where it has no decoder,
   *  and no two cars on one railroad may wear the same one. */
  addr?: string;
  kind?: string;
  length?: number;
  functions?: Record<string, ModelFn>;
  /** Where the camera this car carries answers on the LAN: a host name or an
   *  IPv4 address, with no scheme, port, path or login. Absent where it
   *  carries none, and no two cars may name the same one (ADR-0082). */
  camera?: string;
  /** Free text about this item rather than the product: the car's own, kept
   *  beside its model's notes rather than replacing them (#975). */
  notes?: string;
  /** Overrides of the model's, absent where the car reads its model's. */
  acceleration?: number;
  deceleration?: number;
  max_speed?: number;
  full_power?: number;
}

/** A train the railroad has made up: an ordered list, head first. Its length
 *  and its kind are derived from those cars and are never written down, which
 *  is what `/rosters/<railroad>/trains` answers with. */
export interface RosterTrain {
  /** Absent from a hand-edited file that leaves it out, which the store
   *  refuses on a save as a train with nothing in it (#447). */
  cars?: Coupled[];
  /** Lowest number highest, and absent is lowest of all. No default number is
   *  written into a document. */
  priority?: number;
  /** What its route and marks wear on the panel (GLOSSARY.md, **Train
   *  colour**). */
  colour: TrainColour;
}

/** One place in a train: what stands there, and which way round it is
 *  coupled. It names **either a car or a model** — a car where the railroad
 *  has something to say about that item, and otherwise the model, ten
 *  identical hoppers having nothing to tell one from another
 *  ([ADR-0061](../../../docs/adr/0061-stock-with-nothing-of-its-own-is-named-by-its-model.md)). */
export interface Coupled {
  car?: string;
  model?: string;
  /** `forward` or `reverse`, and `forward` where unstated: `reverse` says the
   *  car's nose points toward the tail. */
  orientation?: string;
}

/** The roster document, whole. A railroad with no roster file answers the
 *  empty one — owning nothing is an ordinary state, and it is what the screen
 *  writing the first car draws itself from. */
export async function readRoster(railroad: string): Promise<RosterDoc> {
  return await ask<RosterDoc>("GET", `/rosters/${encodeURIComponent(railroad)}`);
}

/** Create or replace one railroad's roster. Strict, unlike a drawing: the
 *  store validates it against the installation's catalogue and writes nothing
 *  where it does not validate, so a refusal arrives as a thrown error carrying
 *  the validator's words. `leaving` is a page being hidden or closed: the
 *  write goes with `keepalive`, as `saveDrawing`'s does (#1233). */
export async function saveRoster(roster: RosterDoc, leaving = false): Promise<void> {
  await ask("PUT", `/rosters/${encodeURIComponent(roster.roster)}`, roster, leaving);
}

/** The names of a railroad's timetables, sorted, none for a railroad with
 *  none (docs/SYSTEM.md, #1349). */
export async function listTimetables(railroad: string): Promise<string[]> {
  const listed = await ask<{ timetables: string[] }>(
    "GET",
    `/timetables/${encodeURIComponent(railroad)}`,
  );
  return listed.timetables;
}

/** One timetable's document, whole. Refused where the railroad has none of
 *  that name and where the file does not pass the store's checks. */
export async function readTimetable(railroad: string, name: string): Promise<unknown> {
  return await ask<unknown>("GET", timetablePath(railroad, name));
}

/** One timetable's file as the store keeps it: the same path as
 *  `readTimetable`, asked for under `Accept: application/yaml`, and the
 *  answer read as text. Refused as `readTimetable` is, in the store's JSON
 *  words; an answer that is not YAML is not the store's (#1380). */
export async function readTimetableText(railroad: string, name: string): Promise<string> {
  const path = timetablePath(railroad, name);
  const response = await reached("GET", path, { headers: { Accept: "application/yaml" } });
  if (!response.ok) throw await failed("GET", path, response);
  const kind = response.headers?.get("content-type") ?? "";
  if (!kind.includes("yaml")) throw new Unanswered(answered("GET", path, response));
  return await response.text();
}

/** Delete one timetable. Refused where the railroad has none of that name. */
export async function deleteTimetable(railroad: string, name: string): Promise<void> {
  await ask("DELETE", timetablePath(railroad, name));
}

function timetablePath(railroad: string, name: string): string {
  return `/timetables/${encodeURIComponent(railroad)}/${encodeURIComponent(name)}`;
}

/**
 * One model: what a product *is*, independent of any railroad that owns one
 * ([ADR-0045](../../../docs/adr/0045-the-railroad-owns-cars-and-a-train-is-an-ordered-list-of-them.md)).
 *
 * The **document as written**, and not the merged model a car reads: this is
 * what the catalogue screen edits, so every field comes back as it is on disk
 * — including the ones nothing branches on, the shelf a locomotive lives on
 * among them. `model` is the name it is filed under and the key every car
 * refers to it by, so it is what the path says. It is never shown: what a
 * person reads is `name`, which may hold any character (#975).
 */
export interface ModelDoc {
  model: string;
  /** What a person reads, `Ae 6/6` among them: any characters, and the key
   *  where the document states none. No two models share one. */
  name?: string;
  /** `locomotive`, `passenger`, `freight` or `special`. A train's kind is
   *  derived and is never one a document states (GLOSSARY.md, **Kind**). */
  kind: string;
  /** Millimetres of actual model track, measured over buffers on the item,
   *  whatever the scale (`catalogue/README.md`). */
  length: number;
  manufacturer?: string;
  scale?: string;
  description?: string;
  /** Free text, the longer kind the stock view edits. */
  notes?: string;
  /** A locomotive's momentum, in scale km/h per second, and the fastest its
   *  prototype may run, in scale km/h, and its full-power speed, as a
   *  percentage of that. Absent reads as the default
   *  (`model/stock.ts`, `MOTION_DEFAULTS`). */
  acceleration?: number;
  deceleration?: number;
  max_speed?: number;
  full_power?: number;
  /** Whether the product has a decoder. Absent reads as whether it lists
   *  functions: a function is a bit on a decoder, so a product with none has
   *  nothing for a number to name, and the store refuses functions on one. */
  decoder?: boolean;
  /** What each DCC function does on this product, keyed by the function
   *  number **written as a string**: YAML integer keys and JSON object keys
   *  do not agree, so the number is quoted at both ends. */
  functions?: Record<string, ModelFn>;
}

/** One function on a model: what it is called, and how its button answers.
 *  A function is one bit, so a value list would be describing something no
 *  throttle can ask for; a `values` is ignored at both ends (ADR-0063). */
export interface ModelFn {
  name: string;
  /** `latching`, on at one press and off at the next, `momentary`, on only
   *  while the button is held, or `off`, kept off by control and shown on no
   *  throttle; absent reads as `latching` (#975). */
  mode?: string;
}

/**
 * The installation's catalogue: every model it knows, by name.
 *
 * One catalogue for the box rather than one per railroad — a product does not
 * become a different product on another layout (GLOSSARY.md, **Catalogue**) —
 * so this takes no railroad. An installation that has written no model yet
 * answers an empty map, which is what a fresh box is and not a fault.
 */
export async function readCatalogue(): Promise<Record<string, ModelDoc>> {
  return (await ask<{ models: Record<string, ModelDoc> }>("GET", "/catalogue"))
    .models;
}

export async function readModel(name: string): Promise<ModelDoc> {
  return await ask<ModelDoc>("GET", `/catalogue/${encodeURIComponent(name)}`);
}

/** Create or replace one model. The store validates it and writes nothing
 *  where it does not validate, so a refusal arrives as a thrown error
 *  carrying the validator's words. `leaving` is as `saveRoster`'s. */
export async function saveModel(model: ModelDoc, leaving = false): Promise<void> {
  await ask("PUT", `/catalogue/${encodeURIComponent(model.model)}`, model, leaving);
}

/** Delete one model, its photo going with it. The store refuses a model a
 *  roster uses, on any railroad, naming each place in its own words (#976). */
export async function deleteModel(model: string): Promise<void> {
  await ask("DELETE", `/catalogue/${encodeURIComponent(model)}`);
}

/** One decoder's record, as `GET /decoders/<addr>` answers it (#1476): the
 *  timed passes its speed curve is fitted from. The page reads their number
 *  and nothing in them. `make`, `cvs` and `set_at` are there all three or
 *  none, written by decoder setup (rails49/.github#116): `make` is a shipped
 *  make's name, and `cvs` is keyed by the CV number as a decimal string. The
 *  page reads whether `cvs` is there and the `make`, and nothing in `cvs` or
 *  `set_at`. */
export interface DecoderDoc {
  addr: string;
  make?: string;
  cvs?: Record<string, number>;
  set_at?: string;
  measurements: unknown[];
}

/** The decoder at `addr`, or `null` where the store has none: its 404 in its
 *  own words. Any other failure is thrown as `ask` throws it, a 404 page from
 *  something in front of the store among them. */
export async function readDecoder(addr: string): Promise<DecoderDoc | null> {
  const path = `/decoders/${encodeURIComponent(addr)}`;
  const response = await reached("GET", path, {});
  if (!response.ok) {
    const failure = await failed("GET", path, response);
    if (response.status === 404 && !(failure instanceof Unanswered)) return null;
    throw failure;
  }
  const payload = await parsed<DecoderDoc>(response);
  if (payload === null) throw new Unanswered(answered("GET", path, response));
  return payload;
}

/**
 * Where one model's photo is, which is what an `<img>` on a row is pointed at.
 *
 * The picture hangs below the model's document and nothing on that document
 * says whether there is one: a model with no photo answers **404**, and that
 * is the whole of how a screen learns there is none to draw
 * ([#630](https://github.com/rails49/control/issues/630)).
 *
 * `version` is a cache-buster and no part of the route — the store drops a
 * query string — so asking for `?v=1` after a save is what makes the browser
 * fetch the picture it has just been given instead of the one it is holding.
 * `0` is the photo as it stands and asks for nothing.
 */
export function photoUrl(model: string, version = 0): string {
  const path = `/catalogue/${encodeURIComponent(model)}/photo`;
  return version === 0 ? path : `${path}?v=${version}`;
}

/**
 * The route the camera car's live picture comes from: the `camera` app's
 * `GET /picture/<railroad>/<train>` on this page's origin (ADR-0082,
 * [#851](https://github.com/rails49/control/issues/851)), the loaded
 * railroad's name and the train's each URL-encoded.
 *
 * `attempt` is no part of the route — the app ignores a query string — so
 * `?try=1` after a stream failed is what makes the browser open a new
 * connection instead of keeping the failed one. `0` asks for nothing.
 */
export function pictureUrl(railroad: string, train: string, attempt = 0): string {
  const path = `/picture/${encodeURIComponent(railroad)}/${encodeURIComponent(train)}`;
  return attempt === 0 ? path : `${path}?try=${attempt}`;
}

/** Create or replace one model's photo: the picture's own bytes under
 *  `image/jpeg`, the one body this app sends that is not a document. The store
 *  refuses a photo for a model it has not got — a file beside a document that
 *  is not there is a photo of nothing — so this follows the model's own save
 *  rather than going with it (#630). */
export async function savePhoto(
  model: string,
  jpeg: Uint8Array<ArrayBuffer>,
): Promise<void> {
  await called("PUT", photoUrl(model), {
    headers: { "Content-Type": "image/jpeg" },
    body: jpeg,
  });
}

/** A picture the camera has taken and nothing has been told to keep: the bytes
 *  to send, and somewhere to show them from while they are unsaved. */
export interface Picture {
  /** The buffer is a plain `ArrayBuffer` and not a shared one, which is what
   *  `fetch` takes as a body. */
  jpeg: Uint8Array<ArrayBuffer>;
  /** A `data:` URL rather than an object URL: an object URL is a handle that
   *  has to be given back, and a dialog where three pictures are taken and one
   *  is kept would leak the other two. */
  shown: string;
}

/** The route a picture comes from. A **camera app** answers it and no app of
 *  this repository does, on the page's own origin as the store's routes are —
 *  in development vite proxies it to the port a camera listens on
 *  (docs/SYSTEM.md, [#629](https://github.com/rails49/control/issues/629)). */
const SNAPSHOT = "/camera/snapshot";

/**
 * One picture, taken now.
 *
 * Not a store call, so the three ways one of those fails are not these: a
 * **200** carries the JPEG and **any other status means no picture**, there
 * being nothing else for a caller to read out of it (docs/SYSTEM.md). The
 * words are still the words a store call that came back without a document
 * gets — what was asked and what came back — so a screen shows `said(failure)`
 * here as it does everywhere else. Where `fetch` itself rejects it is the
 * fetch's own words and not `NOT_ANSWERING`: the store is up and has nothing
 * to do with the picture.
 */
export async function takePicture(): Promise<Picture> {
  let response: Response;
  try {
    response = await fetch(SNAPSHOT);
  } catch (failure) {
    throw new Unanswered(said(failure));
  }
  if (response.status !== 200) {
    throw new Unanswered(answered("GET", SNAPSHOT, response));
  }
  const jpeg = new Uint8Array(await response.arrayBuffer());
  return { jpeg, shown: shows(jpeg) };
}

/** The bytes as something an `<img>` can be pointed at, which is a `data:`
 *  URL (`Picture`). Written in chunks because `String.fromCharCode` takes one
 *  argument per byte and a photo's worth of them at once overflows the
 *  stack. */
export function shows(jpeg: Uint8Array): string {
  let text = "";
  for (let at = 0; at < jpeg.length; at += 8192) {
    text += String.fromCharCode(...jpeg.subarray(at, at + 8192));
  }
  return `data:image/jpeg;base64,${btoa(text)}`;
}

/**
 * One backup: what to name to come back to it, the message naming the
 * documents that moved, and when it was made. Straight off `git log`, which is
 * where the app's knowledge of history begins and ends
 * ([ADR-0053](../../../docs/adr/0053-backup-drives-git-and-does-not-own-it.md)).
 */
export interface Backup {
  commit: string;
  said: string;
  when: string;
  /** The railroads this backup holds, by their drawings: what a restore is
   *  checked against while one is loaded (#688). */
  railroads: string[];
}

/**
 * Where backup stands over the store the server has open: whether it can back
 * up at all, whether it is doing so, what is waiting and what there is to come
 * back to.
 *
 * `ok` and `said` are on the answer to a **press** — backing up now, or
 * restoring — and absent from a plain read. `said` is git's own words, passed
 * through: this app knows nothing about a rejected push or a missing remote
 * beyond being able to show what git called it.
 */
export interface BackupDoc {
  root: string;
  repository: boolean;
  /** The repository the store is inside where that is not the store itself —
   *  a checkout's bench store — and `null` otherwise (#688). */
  inside: string | null;
  /** Where the copy off this machine goes, `null` where nowhere. */
  remote: string | null;
  /** The public half of the store's own deploy key, for the person to paste
   *  into the repository's deploy keys; `null` where the store has none
   *  (#355), and where the private half beside it cannot be read, which is a
   *  key nothing can push with rather than a key. `needs` is where those two
   *  are told apart (#443). */
  key: string | null;
  automatic: boolean;
  /** What backup has not got, in the words of the command that would give it
   *  — no repository, no remote, or a key this store cannot push with. Empty
   *  where nothing is missing. */
  needs: string[];
  /** The documents that have moved since the last backup, by the names the
   *  store gives them. */
  outstanding: string[];
  /** The files under the store over 50 MiB, which backup leaves out, named
   *  as `outstanding` names them and sorted (#1545). */
  oversize: string[];
  backups: Backup[];
  /** How the copy on the other machine stands (#321). */
  copy: Copy;
  ok?: boolean;
  said?: string;
}

/**
 * The copy off this machine: what the remote has not been given, and how the
 * last attempt to give it went.
 *
 * The commit is the backup and this is the copy of it, so a failure here never
 * interrupts anybody at the moment it happens. What it does instead is
 * accumulate: `stale` is the store saying it has been carrying a backup nobody
 * else has for longer than a day.
 */
export interface Copy {
  /** Backups made here that the remote has not been given. */
  waiting: number;
  /** Seconds since the oldest of them was made, `null` where none is waiting
   *  or there is no remote to measure against. */
  since: number | null;
  /** Whether that is longer than the store is willing to stay quiet about. */
  stale: boolean;
  /** How the last attempt went, `null` where there has not been one this
   *  session. */
  ok: boolean | null;
  /** What git said about it, in git's words. */
  said: string;
  /** Whether the remote answered the last push with a refusal. False before
   *  any push, after one that worked, and after one that got no answer
   *  (#1545). */
  refused: boolean;
}

export async function readBackup(): Promise<BackupDoc> {
  return await ask<BackupDoc>("GET", "/backup");
}

export async function switchBackup(automatic: boolean): Promise<BackupDoc> {
  return await ask<BackupDoc>("PUT", "/backup", { automatic });
}

export async function backUpNow(): Promise<BackupDoc> {
  return await ask<BackupDoc>("POST", "/backup/commit", {});
}

export async function restoreBackup(commit: string): Promise<BackupDoc> {
  return await ask<BackupDoc>("POST", "/backup/restore", { commit });
}

export async function adoptRepository(url: string): Promise<BackupDoc> {
  return await ask<BackupDoc>("POST", "/backup/repository", { url });
}

export async function newKey(): Promise<BackupDoc> {
  return await ask<BackupDoc>("POST", "/backup/key", {});
}

/**
 * A call that got no document back: `fetch` rejected, or what came back is
 * not the store's.
 *
 * The store's own refusal is not one of these — it arrives as a plain `Error`
 * carrying the store's words, and there is nothing to wait for. A view reads
 * again after this one and never after a refusal, which is the whole reason
 * the two are told apart here rather than at each catch block.
 */
export class Unanswered extends Error {}

/** What a failed call said: the words `ask` decided on, whichever of the three
 *  it was. Every catch block over a route shows this and nothing of its own,
 *  which is what keeps the three sets of words in one place (#411). */
export function said(failure: unknown): string {
  return failure instanceof Error ? failure.message : String(failure);
}

/** What a page says when `fetch` itself rejects: connection refused, the
 *  network down, the server gone. Nothing answered, so there is nothing to
 *  report but the fix. */
const NOT_ANSWERING = "the store is not answering — run `tc49 serve`";

/**
 * One call to the store, and which of the three ways it can fail.
 *
 * 1. Nothing answered — `fetch` rejects. `NOT_ANSWERING`: the store is what
 *    is missing, and starting it is the fix.
 * 2. Something answered and it is not the store — a status with a body that
 *    is not JSON, which is what a proxy's own 404 page or a 502 from one
 *    whose upstream is down looks like from here. The words say what was
 *    asked and what came back and guess at no cause: this side does not know
 *    there is a proxy, and it was told to run `tc49 serve` for a store that
 *    was up and answering (#405, #411).
 * 3. The store refused — a JSON body carrying `error`. Its words, unchanged.
 *
 * The status carries the words for the second whatever the status is: a 200
 * whose body will not parse came from something other than the store just as
 * a 404 page did.
 */
async function ask<T>(
  method: string,
  path: string,
  body?: unknown,
  keepalive = false,
): Promise<T> {
  return await called<T>(method, path, {
    ...(body === undefined
      ? {}
      : { headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }),
    ...(keepalive ? { keepalive } : {}),
  });
}

/** The same call with the body already made up, for the one route whose body
 *  is not a document: a photo's bytes go out under `image/jpeg` and come back
 *  answered for in JSON like anything else, so the three failures above are
 *  read once and `savePhoto` is not a second reading of them. */
async function called<T>(
  method: string,
  path: string,
  sent: Pick<RequestInit, "headers" | "body" | "keepalive">,
): Promise<T> {
  const response = await reached(method, path, sent);
  if (!response.ok) throw await failed(method, path, response);
  const payload = await parsed<T>(response);
  if (payload === null) throw new Unanswered(answered(method, path, response));
  return payload;
}

/** The call made, or `NOT_ANSWERING` where `fetch` itself rejects. */
async function reached(
  method: string,
  path: string,
  sent: Pick<RequestInit, "headers" | "body" | "keepalive">,
): Promise<Response> {
  try {
    return await fetch(path, { method, ...sent });
  } catch {
    throw new Unanswered(NOT_ANSWERING);
  }
}

/** What a status that is not ok says: the store's words where its JSON body
 *  carries `error`, and what was asked and what came back otherwise. A status
 *  without the store's own words is no more the store's answer than an
 *  unparseable body is: an empty 500 names the request instead. */
async function failed(method: string, path: string, response: Response): Promise<Error> {
  const payload = await parsed<unknown>(response);
  if (payload === null || payload.error === undefined) {
    return new Unanswered(answered(method, path, response));
  }
  return new Error(payload.error);
}

/** The answer read as the store's, or `null` where it is not one: a content
 *  type that says it never will be, or a body that does not parse. Both are
 *  read rather than the content type alone, a proxy being free to label
 *  anything anything. */
async function parsed<T>(
  response: Response,
): Promise<(T & { error?: string }) | null> {
  const kind = response.headers?.get("content-type") ?? "";
  if (kind !== "" && !kind.includes("json")) return null;
  try {
    return (await response.json()) as T & { error?: string };
  } catch {
    return null;
  }
}

/** What was asked and what came back: `GET /catalogue answered 404`, with the
 *  status text where the browser gives one. */
function answered(method: string, path: string, response: Response): string {
  const said = response.statusText ?? "";
  return `${method} ${path} answered ${response.status}${said === "" ? "" : ` ${said}`}`;
}

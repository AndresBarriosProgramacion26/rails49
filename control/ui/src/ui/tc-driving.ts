/**
 * One train's driving controls on the throttle view (ui/THROTTLE.md), laid
 * out as `docs/ui/images/throttle-mockup.html` draws a held panel
 * ([#968](https://github.com/rails49/control/issues/968)): the train's
 * picture across the top, and below it two columns — the clock, the blocks
 * the train is at and heading for, the signal it reads and its functions on
 * the left, and the train's speed, the slider and the two buttons under it on
 * the right, where a right thumb is. The same layout at every width a panel is
 * drawn at, 360–440 px (ADR-0089).
 *
 * `tc-throttle` draws one in each panel whose throttle holds a train
 * (ADR-0089), and each owns its own train's slider and reverser: they are the
 * person's and not the bus's, so they live with the pointer that moves them.
 * Every press names this panel's train and its throttle id and no other, and
 * goes to the app as an event, exactly as the band's power presses do. The
 * picture is the press that opens the panel's train selector
 * (`tc-train-picker`), which gives the train back and takes another:
 * `selector-wanted`, to the panel and not the app (#967).
 *
 * **The speed is in the train's frame.** The slider runs in whole scale km/h
 * from 0 to the train's top speed (`Cab.top`, #1480) and the reverser gives
 * it its sign: Forward nose first, `+`, Reverse tail first,
 * `−` (GLOSSARY.md, **Reverser**). `layout` composes the sign each locomotive
 * is given from the train's facing, its leading end and the way round its car
 * is coupled — so
 * one slider drives a top-and-tail set and this sends one number and never a
 * direction for a locomotive (GLOSSARY.md, **Throttle**). `layout` turns the
 * km/h into each locomotive's own fraction through its speed curve.
 */

import { LitElement, html, nothing, svg } from "lit";
import { customElement, property, query, state } from "lit/decorators.js";

import { watchPicture, type Watching } from "../model/picture.js";
import type { Ahead } from "../model/panel.js";
import { photoUrl, pictureUrl, RETRY_MS } from "../model/store.js";
import { driveRefusal, type Cab, type CabFunction } from "../model/throttle.js";
import type { Aspect } from "../render/artwork.js";
import type { Power } from "../model/trace.js";
import "./tc-clock.js";
import { drivingStyles, TRACK_PAD_PX } from "./tc-driving.styles.js";

/** The slider moved, the brake pressed or let go of, or shunting pressed:
 *  the train it is about, the speed the slider asks for, signed by the reverser, and the
 *  panel's throttle id; `atOnce` true for the stop button, whose `0` is
 *  written without momentum (#1851); `braking` true while the brake is held
 *  and false on the frame that ends the hold (#1916); `shunting` true while
 *  the train's row says it shunts, and on a press of the shunting button
 *  what that asks for (#1917). The view writes nothing itself — the session is the app's, and the app
 *  carries the press there as it carries the band's (ADR-0074's path, ui/THROTTLE.md). */
export interface ThrottleWanted {
  train: string;
  speed: number;
  throttle: string;
  atOnce?: boolean;
  braking?: boolean;
  shunting?: boolean;
}

/** A function button pressed: the train, the panel's throttle id, the
 *  function by its catalogue name, and `on` the opposite of what the button
 *  shows — the one the app carries to `Session.pressFunction`. */
export interface FunctionWanted {
  train: string;
  throttle: string;
  function: string;
  on: boolean;
}

/** What an arrow key moves it by, in km/h: one step, the whole km/h a person
 *  reads, so the number on screen is what goes on the bus. */
const STEP = 1;

/** What PageUp and PageDown move it by, in km/h. */
const PAGE = 10;

/** The tick marks up the track, one every 5 % of its travel: 0 through 20. */
const TICKS = Array.from({ length: 21 }, (_, at) => at);

/** The signal's lamps, as SBB system L draws them (ADR-0094): a main
 *  signal of two, green above red, and under it its distant signal of four
 *  on a square head, amber top left and top right, green middle right and
 *  bottom left. Each has its head, its colour, its centre and its radius.
 *  The colours are a lamp's and not the page's, so they are the same in
 *  either theme. */
const LAMPS = [
  { head: "main", lamp: "green", x: 26, y: 23, r: 11 },
  { head: "main", lamp: "red", x: 26, y: 53, r: 11 },
  { head: "distant", lamp: "amber", x: 14, y: 93, r: 6 },
  { head: "distant", lamp: "amber", x: 38, y: 93, r: 6 },
  { head: "distant", lamp: "green", x: 38, y: 105, r: 6 },
  { head: "distant", lamp: "green", x: 14, y: 117, r: 6 },
] as const;

/** What a lit lamp of each colour is painted in. */
const COLOUR = { green: "#22c55e", red: "#ef4444", amber: "#f59e0b" } as const;

/** Which lamps each aspect lights, by head and colour: Halt is red with the
 *  distant signal dark, Warnung green over two ambers, Fahrt green over two
 *  greens (ADR-0094). */
const LIT: Record<Aspect, readonly string[]> = {
  stop: ["main red"],
  caution: ["main green", "distant amber"],
  clear: ["main green", "distant green"],
};

/** A train seen from the front, drawn where it has no photo. */
const TRAIN = svg`<svg class="icon" viewBox="0 0 64 64" aria-hidden="true" fill="none"
    stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round">
  <rect x="15" y="6" width="34" height="40" rx="9" />
  <rect x="21" y="12" width="22" height="13" rx="3" />
  <circle cx="24" cy="36" r="2.4" fill="currentColor" />
  <circle cx="40" cy="36" r="2.4" fill="currentColor" />
  <path d="M22 46 13 58M42 46l9 12M17 53h30" />
</svg>`;

/** ▶, ◀ and the stop square, each 24 units, drawn in the text's colour. */
const FORWARD = svg`<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 4.5 20 12 7 19.5Z" fill="currentColor" /></svg>`;
const REVERSE = svg`<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M17 4.5 4 12l13 7.5Z" fill="currentColor" /></svg>`;
const SQUARE = svg`<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="5" y="5" width="14" height="14" rx="2.5" fill="currentColor" /></svg>`;

/** Two arrows, one each way: the picture changes the train. */
const SWAP = svg`<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M3 7h12l-3-3M17 13H5l3 3" fill="none"
    stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" /></svg>`;

/** The keys that hold the focused brake or a focused momentary button, as
 *  they press any button. */
const HOLD_KEYS: ReadonlySet<string> = new Set([" ", "Enter"]);

/** A drag on the track under way: where the pointer went down, the km/h
 *  the thumb was drawn at then, and the pixels the whole of its travel
 *  spans. */
interface Drag {
  pointer: number;
  y: number;
  from: number;
  span: number;
}

@customElement("tc-driving")
export class TcDriving extends LitElement {
  static override styles = drivingStyles;

  /** The train this panel drives, as the session last answered for it:
   *  one `state/taken` names this panel's throttle for. Read afresh on every
   *  frame — the bus moves under a person holding a slider. */
  @property({ attribute: false }) cab: Cab | null = null;

  /** The id of the panel's throttle (`Session.throttleFor`), which every
   *  speed and function press names. */
  @property() throttle = "";

  /** Whether a train may move at all, `null` while no session is joined or
   *  before the layout has said (ADR-0041). The controls are dead while it
   *  is anything but `on`, and say which. */
  @property() power: Power | null = null;

  /** Whether a session is joined and answering. A gesture into a socket that
   *  is not there is swallowed, so the controls say so instead. */
  @property({ type: Boolean }) linked = false;

  /** Whether the throttle is the view on screen. The camera car's picture is
   *  drawn only while it is: a view switched away holds no connection to the
   *  camera app. */
  @property({ type: Boolean }) current = false;

  /** The fast clock's time of day, fast seconds since midnight, as
   *  `state/clock` last said it; `null` with no railroad loaded or the
   *  broker not answering (ADR-0090). The station clock draws it. */
  @property({ attribute: false }) clock: number | null = null;

  /** The loaded railroad's name, which the camera app's route is under;
   *  `null` or `""` while none is loaded. */
  @property() railroad: string | null = null;

  /** Where the slider stands, as the person left it: whole km/h from 0. It
   *  is the panel's own and not the bus's — nothing publishes a throttle's
   *  position back — so it is what this shows and, signed, what it last
   *  sent. A top speed lowered under it leaves it where it is until the next
   *  input. */
  @state() private slider = 0;

  /** The reverser: Reverse where `true`, Forward where not. Like the slider
   *  it is the person's, and it sends nothing when it moves. */
  @state() private reverse = false;

  /** The models whose photo did not load, drawn by the train's name. */
  @state() private unseen: ReadonlySet<string> = new Set();

  /** How many times the camera car's picture has been asked for again since
   *  it was first drawn: the `try` that makes each a new request. */
  @state() private attempt = 0;

  /** Whether the picture failed and is waiting `RETRY_MS` to be asked for
   *  again, the thumbnail showing meanwhile. */
  @state() private failed = false;

  /** The timer that asks for it again, `null` while none is set. */
  private retry: ReturnType<typeof setTimeout> | null = null;

  /** The newest frame of the picture, as an object URL; `null` until one
   *  has come, and while the picture is not drawn. */
  @state() private frame: string | null = null;

  /** The stream being read, `null` while none is. */
  private reading: Watching | null = null;

  /** The drag on the track under way, `null` while there is none. */
  private drag: Drag | null = null;

  /** The momentary functions whose button is held now: the train of each,
   *  by the function's name. */
  private held = new Map<string, string>();

  /** The train whose brake is held now, `null` while it is not. */
  @state() private braked: string | null = null;

  /** The root this panel was drawn in, where an off it says as it is removed
   *  still reaches the page: the panel itself is no longer in it then. */
  private home: Node | null = null;

  @query(".track") private track!: HTMLElement | null;

  override willUpdate(changed: Map<string, unknown>): void {
    // The picture no longer wanted: no retry waits, and the next time it is
    // wanted it is asked for afresh.
    if (this.watched === null) this.unwatch();
    // The track is off: nothing is moving, so neither is the slider.
    if (changed.has("power") && this.power === "off") this.slider = 0;
    // The button is dead now, and hears no pointer or key come up.
    if (!this.live || this.cab?.shunting) this.unbraking();
    if (!changed.has("cab")) return;
    const cab = this.cab;
    const was = changed.get("cab") as Cab | null | undefined;
    // A panel draws these afresh for each take, so its train does not change
    // under it; were it to, the slider starts at rest and the reverser at
    // Forward, a position carried over being a speed this one was never
    // driven at.
    if (was?.train !== cab?.train) {
      this.unwatch();
      this.unbraking();
      this.slider = 0;
      this.reverse = false;
      return;
    }
    // Braked to a stand: `layout` asks 0 of the train now, and so does the
    // slider, a finger still on it having let go.
    if (this.braked !== null && was?.speed !== 0 && cab?.speed === 0) {
      this.slider = 0;
      this.drag = null;
    }
  }

  /** Read the stream the picture is wanted from, and stop reading any
   *  other. In `update` rather than `willUpdate`, so it sees the `attempt`
   *  and `failed` that `willUpdate` has just set. */
  override update(changed: Map<string, unknown>): void {
    this.follow(this.failed ? null : this.watched);
    super.update(changed);
  }

  override connectedCallback(): void {
    super.connectedCallback();
    this.home = this.getRootNode();
    document.addEventListener("visibilitychange", this.hiding);
  }

  override disconnectedCallback(): void {
    super.disconnectedCallback();
    document.removeEventListener("visibilitychange", this.hiding);
    this.unwatch();
    this.follow(null);
    this.lettingAll();
    this.home = null;
  }

  /** The page hidden: no key or pointer coming up reaches it, so every hold
   *  ends now. */
  private readonly hiding = (): void => {
    if (document.visibilityState === "hidden") this.lettingAll();
  };

  override render() {
    const cab = this.cab;
    return cab === null ? nothing : this.cabinet(cab);
  }

  /** Whether a gesture can be sent at all: a session that is answering, over
   *  rails a train may move on. The view says which is missing, and every
   *  control that would write is dead while it is (ui/THROTTLE.md). */
  private get live(): boolean {
    return this.still === null;
  }

  /** Why nothing can be driven, or `null` where something can
   *  (`model/throttle.ts`). */
  private get still(): string | null {
    return driveRefusal(this.linked, this.power);
  }

  private cabinet(cab: Cab) {
    const still = this.still;
    return html`
      <!-- // own control: the train picture, which opens the train picker -->
      <button
        class="view"
        aria-label="Choose a train"
        @click=${() => this.say<null>("selector-wanted", null)}
      >
        ${this.frame === null ? this.thumbnail(cab) : this.picture()}
        ${this.frame === null
          ? nothing
          : html`<span class="chip live"><i></i>LIVE</span>`}
        ${this.frame === null && this.drawnAsName(cab)
          ? nothing
          : html`<span class="chip title">${cab.train}</span>`}
        <span class="chip trains">${SWAP}Trains</span>
        ${cab.addresses.length === 0
          ? nothing
          : html`<span class="chip addresses"
              >${cab.addresses.map((one) => `#${one}`).join(" ")}</span
            >`}
      </button>
      <section class=${still === null ? "lower" : "lower dead"}>
        <div class="left">
          <div class="readout">
            <tc-clock .time=${this.clock}></tc-clock>
            ${this.blocks(cab)} ${this.signal(cab)}
          </div>
          ${this.functions(cab)}
        </div>
        <div class="right">${this.driving(cab)}</div>
        ${still === null ? nothing : html`<p class="still">${still}</p>`}
      </section>
    `;
  }

  /** Whether the train is drawn as its icon and name rather than a photo:
   *  the name is under the icon then, and not laid over it a second time. */
  private drawnAsName(cab: Cab): boolean {
    return cab.locomotive === null || this.unseen.has(cab.locomotive);
  }

  /** The model photo of the train's first locomotive, or a train and its
   *  name where it has none, the roster does not have it, or the photo does
   *  not load — a model with no photo filed answers 404, as the stock screen
   *  finds. */
  private thumbnail(cab: Cab) {
    const model = cab.locomotive;
    if (model === null || this.unseen.has(model)) {
      return html`<span class="thumbnail name">${TRAIN}<span>${cab.train}</span></span>`;
    }
    return html`<img
      class="thumbnail"
      src=${photoUrl(model)}
      alt=${cab.train}
      @error=${() => (this.unseen = new Set([...this.unseen, model]))}
    />`;
  }

  /**
   * The camera car's live picture, in the thumbnail's place, while all three
   * hold: this view is current, `state/taken` names this panel's throttle
   * for the train, and the train
   * carries a camera. Otherwise the page holds no connection to the camera
   * app (ui/THROTTLE.md). A stream that fails, ends or stalls takes it away
   * (`model/picture.ts`), and the thumbnail shows until it is asked for again
   * `RETRY_MS` later under a new `try`. Called once a frame has come.
   */
  private picture() {
    return html`<img class="picture" src=${this.frame} alt="" />`;
  }

  /** Read the stream at `url`, or none where it is `null`, dropping the
   *  frame of any other. */
  private follow(url: string | null): void {
    if (url === (this.reading?.url ?? null)) return;
    this.reading?.stop();
    this.show(null);
    this.reading =
      url === null
        ? null
        : watchPicture(
            url,
            (jpeg) => this.show(URL.createObjectURL(jpeg)),
            () => this.lost(),
          );
  }

  /** Draw `frame`, letting go of the one before it. */
  private show(frame: string | null): void {
    if (this.frame !== null) URL.revokeObjectURL(this.frame);
    this.frame = frame;
  }

  /** The camera app's route for the train held, `null` where the picture is
   *  not to be drawn. Track power does not matter: a train standing dark is
   *  still worth seeing. Controls taken out of the page still update, so
   *  they ask for nothing. */
  private get watched(): string | null {
    const cab = this.cab;
    if (
      !this.isConnected ||
      !this.current ||
      cab === null ||
      cab.holder !== this.throttle ||
      !cab.camera ||
      !this.railroad
    ) {
      return null;
    }
    return pictureUrl(this.railroad, cab.train, this.attempt);
  }

  /** The stream failed, ended or stalled: the thumbnail shows, and the
   *  picture is asked for again after `RETRY_MS`, while it is still wanted. */
  private lost(): void {
    this.failed = true;
    if (this.retry !== null) clearTimeout(this.retry);
    this.retry = setTimeout(() => {
      this.retry = null;
      this.attempt += 1;
      this.failed = false;
    }, RETRY_MS);
  }

  /** Stop watching: no retry pending, and the next picture starts afresh. */
  private unwatch(): void {
    if (this.retry !== null) clearTimeout(this.retry);
    this.retry = null;
    this.failed = false;
    this.attempt = 0;
  }

  /**
   * Where the train is and where it is going: *at* the block it stands in,
   * *next* the first block of the road ahead and *to* the last, the two
   * outlined as the run view outlines a block — solid where the lock is held,
   * dashed where the route is chosen, the claim's word in the block's
   * `aria-label`. A train crossing a transit stands in no block, and says so;
   * with no road ahead, *next* and *to* read *—*.
   */
  private blocks(cab: Cab) {
    const next = cab.ahead[0];
    const to = cab.ahead.at(-1);
    const road = (label: string, block: Ahead | undefined) => html`
      <span class="label">${label}</span>
      ${block === undefined
        ? html`<span class=${`block ${label} none`}>—</span>`
        : html`<span
            class=${`block ${label} ${block.claim}`}
            aria-label=${`${block.block}, ${block.claim}`}
            >${block.block}</span
          >`}
    `;
    return html`<div class="blocks">
      ${cab.block === null
        ? html`<span class="label"></span
            ><span class="block at none">crossing a transit</span>`
        : html`<span class="label">at</span><span class="block at">${cab.block}</span>`}
      ${road("next", next)} ${road("to", to)}
    </div>`;
  }

  /**
   * The signal the train reads, as an SBB system L main signal over its
   * distant signal (ADR-0094, FDV R 300.2 figs 519, 524 and 528). Stop
   * lights the main red and leaves the distant dark, caution the main green
   * and both ambers (Warnung), clear the main green and both greens, and no
   * aspect lights nothing. It is the aspect at the end the reverser points
   * the train to: the end its facing names for Forward, the block's other end
   * for Reverse (ADR-0025). Like the clock it is a picture of a thing on the
   * railroad, so the heads and their lamps keep their colours in either
   * theme; the rims follow the page.
   */
  private signal(cab: Cab) {
    const aspect = this.reverse ? cab.tailAspect : cab.aspect;
    const lit = aspect === null ? [] : LIT[aspect];
    return html`<svg
      class="signal"
      viewBox="0 0 52 160"
      role="img"
      aria-label=${aspect === null ? "no signal ahead" : `signal ahead: ${aspect}`}
    >
      <rect class="mast" x="22" y="128" width="8" height="32" />
      <rect class="head main" x="7" y="4" width="38" height="68" rx="17" fill="#0d0f12" />
      <rect class="head distant" x="3" y="80" width="46" height="50" rx="5" fill="#0d0f12" />
      ${LAMPS.map(({ head, lamp, x, y, r }) =>
        lit.includes(`${head} ${lamp}`)
          ? svg`<circle class=${`lamp ${head} ${lamp} lit`} cx=${x} cy=${y} r=${r} fill=${COLOUR[lamp]} />`
          : svg`<circle class=${`lamp ${head} ${lamp}`} cx=${x} cy=${y} r=${r} fill="#22262d" />`,
      )}
    </svg>`;
  }

  /**
   * What a person can switch on this train, by the names the catalogue gives
   * them (ADR-0045), in the order the roster lists them, down the left column
   * and then down the right, the left taking the odd one (#1031), every one
   * of them: where they do not fit, they scroll and nothing else does. The
   * shunting button comes before them on every train (#1917), and a train
   * whose cars declare none shows it alone, which is most of the stock a
   * railroad owns.
   *
   * A latching one asks, at a press, for the opposite of what the button
   * shows. A momentary one asks for on as the pointer goes down and for off
   * as it comes up, is cancelled or is lost — the button captures it, so a
   * finger sliding off still ends the hold — and Space or Enter held on it
   * does the same, the key's repeat ignored
   * ([#981](https://github.com/rails49/control/issues/981)). A hold also
   * ends as the button loses focus, the page is hidden or the panel is
   * removed, and its end asks for off over dead rails too
   * ([#994](https://github.com/rails49/control/issues/994)). Either way the
   * button shows what `state/functions` says, `aria-pressed` where it is on
   * — it changes when `layout` says it switched it and not when it was
   * pressed ([#856](https://github.com/rails49/control/issues/856)). Live
   * whenever this throttle holds the train over live rails, granted move or
   * not, and otherwise drawn with their state and dead.
   */
  private functions(cab: Cab) {
    const buttons = [
      this.shunting(cab),
      ...cab.functions.map((one) => this.function(cab, one)),
    ];
    const half = Math.ceil(buttons.length / 2);
    return html`<div class="functions">
      <div class="column">${buttons.slice(0, half)}</div>
      <div class="column">${buttons.slice(half)}</div>
    </div>`;
  }

  /** The shunting switch (GLOSSARY.md, **Shunting**, #1917), drawn as a
   *  latching function and no function: `aria-pressed` is what the train's
   *  row on `state/speeds` says, and a press sends a `throttle_wanted`. */
  private shunting(cab: Cab) {
    return html`
      <!-- // own control: the shunting switch -->
      <button
        class="function shunting"
        aria-pressed=${cab.shunting}
        ?disabled=${!this.shuntable(cab)}
        @click=${() => this.shunt(cab)}
      >
        Shunting
      </button>
    `;
  }

  private function(cab: Cab, one: CabFunction) {
    return one.mode === "momentary"
      ? html`
          <!-- // own control: throttle function button, momentary -->
          <button
            class="function"
            aria-pressed=${one.on}
            ?disabled=${!this.live}
            @pointerdown=${(event: PointerEvent) => {
              (event.currentTarget as Element).setPointerCapture?.(event.pointerId);
              this.holding(cab.train, one.name);
            }}
            @pointerup=${() => this.letting(cab.train, one.name)}
            @pointercancel=${() => this.letting(cab.train, one.name)}
            @lostpointercapture=${() => this.letting(cab.train, one.name)}
            @keydown=${(event: KeyboardEvent) => {
              if (!HOLD_KEYS.has(event.key)) return;
              event.preventDefault();
              if (!event.repeat) this.holding(cab.train, one.name);
            }}
            @keyup=${(event: KeyboardEvent) => {
              if (!HOLD_KEYS.has(event.key)) return;
              event.preventDefault();
              this.letting(cab.train, one.name);
            }}
            @blur=${() => this.letting(cab.train, one.name)}
          >
            ${one.name}
          </button>
        `
      : html`
          <!-- // own control: throttle function button, latching -->
          <button
            class="function"
            aria-pressed=${one.on}
            ?disabled=${!this.live}
            @click=${() => this.switching(cab.train, one.name, !one.on)}
          >
            ${one.name}
          </button>
        `;
  }

  /**
   * The speed, the slider and the two buttons under it.
   *
   * The large reading is the train's speed (`Cab.speed`) in whole scale
   * km/h, with no sign, in amber while the train runs above its speed limit.
   * Under it are `asked <n>`, the slider's value, and beside that `max <n>`,
   * the speed limit to a whole km/h where the train's row on `state/speeds`
   * gives one (#1915), then *assumed* while no curve row of the train's
   * addresses says its top speed was measured (#1569), and under that which
   * way the reverser is set. The limit is a line across the
   * slider, at the top where it is at or above the top speed; nothing holds
   * the slider or the train to it (#1661). A short mark at each edge of the
   * track marks the train's maximum speed, at the top where it is at or
   * above the top speed, and none where the train has no row (#1852). The
   * slider runs from 0 at the bottom
   * to the train's top speed at the top in steps of 1 km/h (#1480) and is
   * live whenever this throttle holds the train over live rails, granted
   * move or not (ADR-0081). A drag on the thumb moves it by the distance the
   * pointer travels over the track's usable height, so a touch on the thumb
   * does not move it; a press anywhere else on the track puts it under the
   * pointer, and a drag from there follows the pointer (#996). The arrow
   * keys move it 1 km/h and PageUp and PageDown 10 km/h. A top that falls
   * below where it stands moves nothing and sends nothing: `asked`
   * keeps the km/h last sent and the thumb is drawn at the top of its
   * travel.
   *
   * The brake is held and not latched (#1916), as a momentary function is:
   * one frame with `braking` true as the pointer or the key goes down, the
   * same on every slider input while it is held, and one with `braking`
   * false as the hold ends. It ends as a momentary function's does, and as
   * the rails go dead or the train starts to shunt, the brake being dead
   * while it shunts (#1917). Where the braked train comes to a stand the
   * slider goes to 0 and sends nothing.
   *
   * The other button is the reverser where the train stands and the slider is at
   * 0, and the stop everywhere else (#1915). The stop puts the slider to 0
   * in one press, what a person reaches for when something is wrong, the
   * reverser left as it is. Its `0` goes with `at_once`, so the train stops
   * at once rather than under momentum (#1851), and a train `layout` stopped
   * with the slider left up gets the `0` it waits for. The reverser is
   * ▶ Forward or ◀ Reverse, and a press flips it and sends nothing; the next
   * slider move carries the new sign.
   */
  private driving(cab: Cab) {
    const way = this.reverse ? "Reverse" : "Forward";
    const stops = this.slider > 0 || cab.speed > 0;
    const { limit, maximum } = cab;
    const above = limit !== null && cab.speed > limit;
    return html`
      <div class=${above ? "reading above" : "reading"}>
        ${Math.round(cab.speed)}<span class="unit">km/h</span>
      </div>
      <div class="under">
        <span class="asked">asked ${this.slider}</span>
        ${limit === null ? nothing : html`<span class="limit">max ${Math.round(limit)}</span>`}
      </div>
      ${cab.assumed ? html`<div class="assumed">assumed</div>` : nothing}
      <div class="motion">${this.reverse ? REVERSE : FORWARD}<span>${way}</span></div>
      <!-- // own control: the throttle slider -->
      <div role="slider"
        class="track"
        tabindex=${this.live ? 0 : -1}
        aria-label="speed"
        aria-orientation="vertical"
        aria-valuemin="0"
        aria-valuemax=${String(cab.top)}
        aria-valuenow=${String(this.slider)}
        aria-valuetext=${`${this.slider} km/h ${way}`}
        aria-disabled=${String(!this.live)}
        style=${`--value: ${Math.min(1, this.slider / cab.top)}`}
        @pointerdown=${(event: PointerEvent) => this.grab(cab, event)}
        @pointermove=${(event: PointerEvent) => this.dragging(cab, event)}
        @pointerup=${() => (this.drag = null)}
        @pointercancel=${() => (this.drag = null)}
        @keydown=${(event: KeyboardEvent) => this.keyed(cab, event)}
      >
        <span class="fill"></span>
        ${limit === null
          ? nothing
          : html`<span
              class="limit-line"
              style=${`--limit: ${Math.min(1, limit / cab.top)}`}
            ></span>`}
        ${maximum === null
          ? nothing
          : html`<span
              class="maximum-mark"
              style=${`--maximum: ${Math.min(1, maximum / cab.top)}`}
            ></span>`}
        ${TICKS.map(
          (at) =>
            html`<b class=${(at / 20) * cab.top <= this.slider + 1e-9 ? "tick lit" : "tick"}
              style=${`--at: ${at}`}></b>`,
        )}
        <span class="thumb"><i></i><i></i><i></i></span>
      </div>
      <div class="foot">
        <!-- // own control: the brake, held -->
        <button
          class="brake"
          aria-pressed=${this.braked !== null}
          ?disabled=${!this.live || cab.shunting}
          @pointerdown=${(event: PointerEvent) => {
            (event.currentTarget as Element).setPointerCapture?.(event.pointerId);
            this.braking(cab.train);
          }}
          @pointerup=${this.unbraking}
          @pointercancel=${this.unbraking}
          @lostpointercapture=${this.unbraking}
          @keydown=${(event: KeyboardEvent) => {
            if (!HOLD_KEYS.has(event.key)) return;
            event.preventDefault();
            if (!event.repeat) this.braking(cab.train);
          }}
          @keyup=${(event: KeyboardEvent) => {
            if (!HOLD_KEYS.has(event.key)) return;
            event.preventDefault();
            this.unbraking();
          }}
          @blur=${this.unbraking}
        >
          Brake
        </button>
        <!-- // own control: the go/stop/reverse button -->
        <button
          class=${stops ? "go stop" : "go reverser"}
          aria-label=${stops
            ? "Stop"
            : `${way}: press for ${this.reverse ? "Forward" : "Reverse"}`}
          ?disabled=${!this.live}
          @click=${() => (stops ? this.drive(cab.train, 0, true) : this.flip())}
        >
          ${stops ? SQUARE : this.reverse ? REVERSE : FORWARD}
        </button>
      </div>
    `;
  }

  // --- what goes on the bus -------------------------------------------------

  /** A pointer down on the track. On the thumb, the drag starts from where
   *  the thumb is drawn and nothing moves until the pointer does; anywhere
   *  else, the slider goes to the pointer first, 0 below its travel and the
   *  top speed above it, and the drag starts from there. */
  private grab(cab: Cab, event: PointerEvent): void {
    const track = this.track;
    if (!this.live || track === null) return;
    track.setPointerCapture?.(event.pointerId);
    const box = track.getBoundingClientRect();
    const span = box.height - 2 * TRACK_PAD_PX;
    if (span > 0 && !(event.target as Element).closest(".thumb")) {
      this.slide(cab, ((box.bottom - TRACK_PAD_PX - event.clientY) / span) * cab.top);
    }
    const from = Math.min(cab.top, this.slider);
    this.drag = { pointer: event.pointerId, y: event.clientY, from, span };
  }

  /** The pointer moved over the track: the slider to the km/h it was
   *  grabbed at, plus the distance the pointer went up over the track's
   *  usable height times the top speed as it now stands. A top that changes
   *  during the drag moves nothing until the pointer moves. */
  private dragging(cab: Cab, event: PointerEvent): void {
    const drag = this.drag;
    if (drag === null || drag.pointer !== event.pointerId || drag.span <= 0) return;
    this.slide(cab, drag.from + ((drag.y - event.clientY) / drag.span) * cab.top);
  }

  /** A key on the track: the arrows 1 km/h, PageUp and PageDown 10 km/h. */
  private keyed(cab: Cab, event: KeyboardEvent): void {
    const by: Record<string, number> = {
      ArrowUp: STEP,
      ArrowRight: STEP,
      ArrowDown: -STEP,
      ArrowLeft: -STEP,
      PageUp: PAGE,
      PageDown: -PAGE,
    };
    const step = by[event.key];
    if (step === undefined) return;
    event.preventDefault();
    this.slide(cab, this.slider + step);
  }

  /** Move the slider to `to` km/h, held to 0 and the top speed and rounded
   *  to the whole km/h, and drive the train there where that is a value it
   *  is not at already. */
  private slide(cab: Cab, to: number): void {
    const value = Math.round(Math.min(cab.top, Math.max(0, to)));
    if (value !== this.slider) this.drive(cab.train, value);
  }

  /** The reverser pressed: it changes way and sends nothing. */
  private flip(): void {
    if (this.live) this.reverse = !this.reverse;
  }

  /** The slider moved: one `throttle_wanted` carrying the number now shown,
   *  signed by the reverser. What is on screen and what went on the bus are
   *  the same value, which is the whole of the contract with a person's
   *  hand. `atOnce` is the stop button's; the slider never sends it. While
   *  the brake is held the slider's frames say so, and the stop's does not. */
  private drive(train: string, speed: number, atOnce = false): void {
    if (!this.live) return;
    this.slider = speed;
    this.ask(train, atOnce ? { atOnce } : this.braked !== null ? { braking: true } : {});
  }

  /** One `throttle_wanted` with the slider's value, signed by the reverser,
   *  and `shunting` while the train's row says it shunts. */
  private ask(
    train: string,
    rest: Pick<ThrottleWanted, "atOnce" | "braking" | "shunting">,
  ): void {
    this.say<ThrottleWanted>("throttle-wanted", {
      train,
      speed: this.reverse && this.slider !== 0 ? -this.slider : this.slider,
      throttle: this.throttle,
      ...(this.cab?.shunting ? { shunting: true } : {}),
      ...rest,
    });
  }

  /** Whether shunting can be pressed: off at any speed, on only at or below
   *  the shunting speed. */
  private shuntable(cab: Cab): boolean {
    return (
      this.live &&
      (cab.shunting || cab.shuntingSpeed === null || cab.speed <= cab.shuntingSpeed)
    );
  }

  /** Shunting pressed: one `throttle_wanted` asking for the opposite of what
   *  the train's row says. Asking for it holds the slider to the shunting
   *  speed. A brake held stays held until the row says the train shunts. */
  private shunt(cab: Cab): void {
    if (!this.shuntable(cab)) return;
    const shunting = !cab.shunting;
    if (shunting && cab.shuntingSpeed !== null) {
      this.slider = Math.min(this.slider, cab.shuntingSpeed);
    }
    this.ask(cab.train, this.braked !== null ? { braking: true, shunting } : { shunting });
  }

  /** The brake held: one frame with `braking` true, and the hold remembered
   *  so that only its end sends the false. */
  private braking(train: string): void {
    if (!this.live || this.cab?.shunting || this.braked !== null) return;
    this.braked = train;
    this.ask(train, { braking: true });
  }

  /** The brake let go of: one frame with `braking` false, once for each hold
   *  however many of its ends arrive. Unguarded, as `letting` is. */
  private unbraking(): void {
    const train = this.braked;
    if (train === null) return;
    this.braked = null;
    this.ask(train, { braking: false });
  }

  /** A function pressed: one `function_wanted` asking for the opposite of
   *  what the button shows. The button waits for `state/functions`. */
  private switching(train: string, name: string, on: boolean): void {
    if (!this.live || this.cab?.train !== train) return;
    this.say<FunctionWanted>("function-wanted", {
      train,
      throttle: this.throttle,
      function: name,
      on,
    });
  }

  /** A momentary function's button held: one `function_wanted` for on, and
   *  the hold remembered so that only its end asks for off. */
  private holding(train: string, name: string): void {
    if (!this.live || this.cab?.train !== train || this.held.has(name)) return;
    this.held.set(name, train);
    this.switching(train, name, true);
  }

  /** A momentary function's button let go of: one `function_wanted` for off,
   *  once for each hold however many of its ends arrive — a pointer up is
   *  followed by the capture's loss, a blur by the key coming up. Unguarded,
   *  where the start is guarded: over dead rails, or for a train this
   *  throttle no longer holds, the off still goes, and `layout` takes it at
   *  any power and drops it where the train is not this throttle's (#994). */
  private letting(train: string, name: string): void {
    if (this.held.get(name) !== train) return;
    this.held.delete(name);
    this.say<FunctionWanted>("function-wanted", {
      train,
      throttle: this.throttle,
      function: name,
      on: false,
    });
  }

  /** Every hold on the panel let go of, the brake's too, as `letting` lets
   *  go of one. */
  private lettingAll(): void {
    this.unbraking();
    for (const [name, train] of [...this.held]) this.letting(train, name);
  }

  /** An event for the page. A panel being removed is out of the page
   *  already, so what it says then is said from the root it was drawn in. */
  private say<T>(name: string, detail: T): void {
    const from = this.isConnected ? this : this.home;
    from?.dispatchEvent(
      new CustomEvent<T>(name, { detail, bubbles: true, composed: true }),
    );
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "tc-driving": TcDriving;
  }
}

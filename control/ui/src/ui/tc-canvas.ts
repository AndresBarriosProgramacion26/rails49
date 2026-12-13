/**
 * The drawing surface, in either of its two modes: SVG in the DOM, one user
 * unit to one grid square
 * ([ADR-0038](../../../docs/adr/0038-the-ui-is-one-app-with-views-of-one-railroad.md)).
 *
 * There is one railroad and two views of it, so there is one canvas. The
 * viewport — zoom, the wheel, the middle-button pan, the two-finger pinch and
 * fit — is the same for both and is this component's, and so are the artwork, the wires and where
 * every symbol sits. `mode` decides what only one of them draws: **edit**
 * has the pins, the face marks a wire in flight asks for, the ghost and the
 * rubber band, and **run** has what the run has painted over the drawing,
 * which arrives as data in `live` and is worked out in `model/panel.ts`.
 *
 * What a press means is neither mode's business here. The view hands over a
 * gesture machine (model/machine.ts) — the editor's `Gesture`, the run view's
 * `Drag` — and this converts pixels into squares, feeds it one call per event,
 * and maps each outcome onto rendering and events. It holds a pointer position
 * for the wireline and the ghost, and none of it survives the gesture.
 */

import { LitElement, html, svg, nothing, type SVGTemplateResult } from "lit";
import { customElement, property, state } from "lit/decorators.js";

import { HELD_FOR, strayed } from "../model/drag.js";
import {
  emptyDrawing,
  symbolOf,
  type Drawing,
  type PinRef,
  type SymbolSpec,
} from "../model/drawing.js";
import type { Editor } from "../model/editor.js";
import { GESTURING, TRANSIENT, svgFile } from "../model/export.js";
import {
  centreOf,
  facePoint,
  gridPointOf,
  labelAnchor,
  labelTurn,
  placed,
  transformOf,
  type Point,
} from "../model/geometry.js";
import {
  chosenWay,
  dark,
  lit,
  litLast,
  litWires,
  unpaired,
  type Chosen,
} from "../model/inspect.js";
import type { Machine, Outcome } from "../model/machine.js";
import {
  strength,
  type Aspect,
  type Held,
  type Marker,
  type Overlay,
} from "../model/panel.js";
import { pinched, type Pair } from "../model/pinch.js";
import { anchorAt, arrowPose, fitBox, headPlace, type Box } from "../model/scene.js";
import { photoUrl, UNREVIEWED, type Review } from "../model/store.js";
import { pointOf, under, type Under } from "../model/under.js";
import { isWidgetKind, selectionKey, widgetTopic } from "../model/widgets.js";
import {
  artwork,
  detectors,
  DEFS,
  n,
  widgetFace,
  widgetSample,
  type Lighting,
} from "../render/artwork.js";
import { wiring, type Stroke, type Wiring } from "../render/wires.js";
import { BLOCK, FACE, PIN, PORTAL, RING, fitted, trainStyle } from "../render/units.js";
import type { Position } from "../symbols.generated.js";
import { canvasStyles, exportStyles } from "./tc-canvas.styles.js";

/** Which of the two surfaces this is. */
export type Mode = "edit" | "run";

/** How long a tap on a block shows its train's name in place of the photo,
 *  in milliseconds (#1018). */
const NAMED_FOR = 3000;

/**
 * What the canvas lights, worked out once a render: the legs of the symbols on
 * a way and the wires under it, and how each is drawn.
 *
 * Both modes light a way, and one rule emits it. The editor lights the transit
 * chosen in the netlist pane, or the way a refusal is about, in the red that
 * means derivation stopped (ADR-0024); the run view lights a committed route
 * in its train's colour, at the width the dispatcher's claim on it reads in
 * (ui/PANEL.md).
 *
 * A **way** and not a **route** (GLOSSARY.md): what is drawn is the path
 * through a connection, symbol by symbol and leg by leg, whoever asked for it.
 * `model/panel.ts`'s `LitRoute` is the request-level answer, and it is a
 * separate type that this one is built from in run mode — it carries claims
 * and trains the editor never has, and this one carries a whole-way refusal
 * flag the panel never fills.
 */
interface LitWay {
  /** symbol → leg → how it is drawn. */
  legs: Map<string, ReadonlyMap<string, Lighting>>;
  /** Wire, as `wireKey` names it → how it is drawn. A wire that is not lit
   *  is absent. */
  wires: Map<string, Lighting>;
  /** Whether the way is one a refusal is about rather than one chosen. */
  refused: boolean;
}

@customElement("tc-canvas")
export class TcCanvas extends LitElement {
  static override styles = canvasStyles;

  /** Which surface this is. Reflected, so the stylesheet can say what only one
   *  of the two wears without a class the template has to remember. */
  @property({ reflect: true }) mode: Mode = "edit";

  /** The document painted, in run mode. Edit mode has an `editor` and the
   *  document is that session's, so there is one of it either way. */
  @property({ attribute: false }) drawing: Drawing = emptyDrawing("untitled");

  /** The editing session over the document, which only edit mode has. A run
   *  view hands over none, and nothing that only editing draws is on the
   *  sheet. */
  @property({ attribute: false }) editor: Editor | null = null;

  /** What the store says the drawing means, `null` before it has been asked. */
  @property({ attribute: false }) review: Review | null = null;

  /** The transit whose way is lit, chosen in the netlist pane. */
  @property({ attribute: false }) chosen: Chosen | null = null;

  /** What a run has painted over the drawing, which only run mode has. Data
   *  and nothing else: occupancy, aspects, markers, the lit route, point
   *  positions and a train between two blocks all arrive worked out. */
  @property({ attribute: false }) live: Overlay | null = null;

  /** What a press means, which is the view's and never this component's. */
  @property({ attribute: false }) machine!: Machine;

  @state() private view: Box = { x: -1, y: -1, w: 16, h: 11 };
  @state() private pointer: Point | null = null;
  /** The models whose photo did not load, drawn as the train's name. */
  @state() private unseen: ReadonlySet<string> = new Set();
  /** The blocks a tap has asked to show their train's name in rather than its
   *  photo, each until its timer in `timers` runs out (#1018). */
  @state() private naming: ReadonlySet<string> = new Set();
  private timers = new Map<string, ReturnType<typeof setTimeout>>();
  /** Where the middle button was pressed, while it is down. The anchor stays
   *  put: the view moves under the pointer, so the same screen position reads
   *  as the anchor again on the next event. */
  private panning: Point | null = null;
  /** Where each finger on the sheet is, in client pixels, by pointer id. */
  private fingers = new Map<number, Point>();
  /** Two fingers holding the view, from the second landing until the last
   *  one lifts: none of their moves is a gesture (#894). `screen` reads
   *  client pixels in the squares of `view`, which is the view the pinch
   *  began in, so a move answers the same however far the view has moved. */
  private pinch: {
    ids: readonly [number, number];
    view: Box;
    screen: DOMMatrix;
    from: Pair;
  } | null = null;
  /** A finger or a pen pressed and not yet moved past the slop: when the timer
   *  runs out the press opens the menu (#1275). */
  private holding: {
    id: number;
    point: Point;
    screen: Point;
    timer: ReturnType<typeof setTimeout>;
  } | null = null;
  /** The pointer whose long press opened the menu, until it lifts. */
  private menuOpenedBy: number | null = null;

  private watch = new ResizeObserver(() => this.square());

  override connectedCallback(): void {
    super.connectedCallback();
    this.watch.observe(this);
  }

  override disconnectedCallback(): void {
    this.watch.disconnect();
    for (const timer of this.timers.values()) clearTimeout(timer);
    this.timers.clear();
    this.naming = new Set();
    this.stopHolding();
    this.menuOpenedBy = null;
    super.disconnectedCallback();
  }

  /** The editing session, where the mode has one: the one place `mode` and
   *  `editor` are tied together, so no drawing method has to check both. */
  private get editing(): Editor | null {
    return this.mode === "edit" ? this.editor : null;
  }

  /** What the run has painted, where the mode has a run. */
  private get running(): Overlay | null {
    return this.mode === "run" ? this.live : null;
  }

  /** The document on the sheet: the editing session's where there is one, and
   *  the one handed over otherwise. Asked here rather than read off two
   *  properties that would then have to agree. */
  private get document(): Drawing {
    return this.editing?.drawing ?? this.drawing;
  }

  override render() {
    const { x, y, w, h } = this.view;
    const lighting = this.lighting();
    const { strokes, cuts } = wiring(this.document, lighting.wires, (name) =>
      this.shift(name),
    );
    return html`
      <svg
        viewBox=${`${x} ${y} ${w} ${h}`}
        @pointerdown=${this.down}
        @pointermove=${this.moved}
        @pointerup=${this.up}
        @pointerleave=${this.left}
        @pointercancel=${this.left}
        @wheel=${this.wheel}
        @contextmenu=${this.menu}
      >
        <defs>
          <!-- Where a wire can land, marked rather than ruled: a dot on every
               face centre, which is every point faceAt can return and every
               point a pin sits at. Two to a square is the whole lattice, but
               each of the two sits on the tile's own edge and is clipped in
               half by it, so the tile draws all four and each dot is the half
               from this tile beside the half from the one next to it. -->
          <pattern id="faces" width="1" height="1" patternUnits="userSpaceOnUse">
            <circle class="face" cx="0" cy="0.5" r=${FACE} />
            <circle class="face" cx="1" cy="0.5" r=${FACE} />
            <circle class="face" cx="0.5" cy="0" r=${FACE} />
            <circle class="face" cx="0.5" cy="1" r=${FACE} />
          </pattern>
          ${DEFS}
        </defs>
        <rect class="sheet" x=${x} y=${y} width=${w} height=${h} />
        ${this.faces()} ${this.wires(strokes, lighting.refused)} ${this.symbols(lighting, cuts)}
        ${this.widgets()} ${this.pins()} ${this.stacked()} ${this.arrows()} ${this.heads()}
        ${this.disputes()} ${this.overdue()} ${this.stuck()} ${this.markers()} ${this.wireline()} ${this.reach()}
        ${this.rubberBand()} ${this.ghost()}
      </svg>
    `;
  }

  // --- the viewport -------------------------------------------------------

  /** Fit the whole drawing, with a margin. Placement is the document's, so
   *  there is nothing to lay out — only somewhere to look. The frame is
   *  `fitBox`, which is also what an export is drawn in, so a view fitted and
   *  a file written frame the same thing. */
  fit(): void {
    const pane = this.getBoundingClientRect();
    const shape = pane.width > 0 ? pane.height / pane.width : 0.7;
    const frame = fitBox(this.document, this.marks());
    const w = Math.max(frame.w, frame.h / shape);
    const h = w * shape;
    this.view = {
      x: frame.x - (w - frame.w) / 2,
      y: frame.y - (h - frame.h) / 2,
      w,
      h,
    };
  }

  /** Zoom about the middle of the view, which is what a button can mean —
   *  the wheel zooms about the pointer, having one. */
  zoom(scale: number): void {
    const { x, y, w, h } = this.view;
    this.view = {
      x: x + (w * (1 - scale)) / 2,
      y: y + (h * (1 - scale)) / 2,
      w: w * scale,
      h: h * scale,
    };
  }

  /** Keep a grid square square: the viewBox takes the element's own shape, so
   *  the sheet fills it and a wheel zoom scales both ways at once. */
  private square(): void {
    const box = this.getBoundingClientRect();
    if (box.width === 0 || box.height === 0) return;
    const wanted = (this.view.w * box.height) / box.width;
    if (Math.abs(wanted - this.view.h) > 1e-6) {
      this.view = { ...this.view, h: wanted };
    }
  }

  /** Where the labels of the portals pairing with nothing are drawn, which
   *  `fit` has to keep on screen. A portal's one pin is on the side away from
   *  its mouth, so the outermost thing in the drawing can be the very mark that
   *  wants looking at, a whole square outside the pin the margin is measured
   *  from. */
  private marks(): Point[] {
    return [...unpaired(this.review ?? UNREVIEWED).keys()].flatMap((name) => {
      const spec = this.document.symbols[name];
      return spec === undefined ? [] : [gridPointOf(spec, PORTAL.mark)];
    });
  }

  /**
   * The drawing as a standalone SVG file (model/export.ts).
   *
   * The picture is this component's own markup, cloned. What is on the sheet
   * is composed here and nowhere else, so re-rendering it from the document
   * would be a second composition free to disagree with the screen — the
   * failure mode EDITOR.md#implementation rules out for the netlist.
   *
   * Three things change on the way out. The frame is the whole drawing
   * (`fitBox`) rather than wherever the canvas happens to be looking, so the
   * file does not depend on the view; the sheet, which is drawn to the view,
   * is redrawn to that frame; and the parts that are a gesture in progress go,
   * so the same drawing gives the same bytes whatever is under way.
   */
  exported(): string {
    const box = fitBox(this.document, this.marks());
    const clone = this.renderRoot
      .querySelector("svg")!
      .cloneNode(true) as SVGSVGElement;
    for (const part of TRANSIENT) {
      for (const node of clone.querySelectorAll(part)) node.remove();
    }
    for (const gesturing of GESTURING) {
      for (const node of clone.querySelectorAll(`.${gesturing}`)) {
        node.classList.remove(gesturing);
      }
    }
    // `classList.remove` above rewrites only the attributes it touched, and
    // Lit writes the rest as its template composed them. Every class is
    // written back as its tokens so the same drawing gives the same bytes
    // whichever nodes a gesture happened to be on.
    for (const node of clone.querySelectorAll("[class]")) {
      node.setAttribute("class", [...node.classList].join(" "));
    }
    uncomment(clone);
    const sheet = clone.querySelector(".sheet")!;
    sheet.setAttribute("x", String(box.x));
    sheet.setAttribute("y", String(box.y));
    sheet.setAttribute("width", String(box.w));
    sheet.setAttribute("height", String(box.h));
    return svgFile({ box, styles: exportStyles.cssText, body: clone.innerHTML });
  }

  // --- what both modes draw -----------------------------------------------

  /**
   * The way lit on the drawing, as the legs of the symbols it crosses and the
   * wires under it.
   *
   * In edit mode it is the transit chosen in the netlist pane, or the way a
   * refusal is about. Naming the frog that makes two transits exclusive is a
   * claim about the drawing, and this is where it is checked by looking; a
   * refusal is the same kind of claim, so it lights the same way, in the red
   * that means derivation stopped (ADR-0024). The two never arrive together: a
   * drawing that refuses has no netlist to choose from.
   *
   * In run mode it is the committed routes, already walked by the panel
   * model, each leg and wire with its claim and its train's colour — the same
   * claim, made by the dispatcher instead of the pointer.
   */
  private lighting(): LitWay {
    const live = this.running;
    if (live !== null) {
      const lightingOf = ({ claim, train }: Held): Lighting => {
        const colour = live.colours.get(train);
        return colour === undefined ? { claim } : { claim, colour };
      };
      return {
        legs: new Map(
          [...live.lit.legs].map(([symbol, legs]) => [
            symbol,
            new Map([...legs].map(([leg, held]) => [leg, lightingOf(held)])),
          ]),
        ),
        wires: new Map([...live.lit.wires].map(([key, held]) => [key, lightingOf(held)])),
        refused: false,
      };
    }
    const review = this.review ?? UNREVIEWED;
    const refused = review.offending.length > 0;
    const ways = refused ? review.offending : chosenWay(review, this.chosen);
    return {
      legs: new Map(
        [...lit(ways)].map(([symbol, legs]) => [
          symbol,
          new Map([...legs].map((leg) => [leg, {}])),
        ]),
      ),
      wires: new Map(
        [...litWires(ways, this.document.wires)].map((key) => [key, {}]),
      ),
      refused,
    };
  }

  /** Every stroke of the wires — a line for each wire's straight part, a
   *  curve for each corner (`wiring`) — in the order `inspect.litLast` puts
   *  them in: the unlit, then the lit, and on a run from the weakest claim to
   *  the strongest, so a wider line is always over a thinner one. A committed
   *  stroke is a thin line along the middle of the wire, so it is also drawn
   *  plain among the unlit ones, where no plain end can cover a thin line. A
   *  wire sits outside every symbol's group, so a lit wire on a way a refusal
   *  is about wears `offending` itself. */
  private wires(strokes: readonly Stroke[], refused: boolean): unknown {
    const layer = ({ lit }: Stroke) => (lit === undefined ? 0 : 1 + strength(lit.claim));
    const drawn = strokes.flatMap((stroke) =>
      stroke.lit?.claim === "committed" ? [{ ...stroke, lit: undefined }, stroke] : [stroke],
    );
    return litLast(drawn, layer).map(({ from, to, round, lit }) => {
      const wears =
        lit === undefined
          ? "wire"
          : ["wire lit", lit.claim, refused ? "offending" : undefined]
              .filter((one) => one !== undefined)
              .join(" ");
      const style = lit?.claim === undefined ? nothing : trainStyle(lit.colour);
      return round === undefined
        ? svg`<line class=${wears} style=${style} x1=${n(from.x)} y1=${n(from.y)}
                    x2=${n(to.x)} y2=${n(to.y)} />`
        : svg`<path class=${wears} style=${style} d=${`M${n(from.x)} ${n(from.y)} Q${n(round.x)} ${n(round.y)} ${n(to.x)} ${n(to.y)}`} />`;
    });
  }

  private symbols(lighting: LitWay, cuts: Wiring["cuts"]): unknown {
    const review = this.review ?? UNREVIEWED;
    const blind = dark(review);
    const lone = unpaired(review);
    const unset = new Set(this.editing?.unaddressed() ?? []);
    // Asked once rather than per symbol: the machine works its marks out
    // afresh on every read, and a drop names one block.
    const target = this.machine.marks?.target;
    return Object.entries(this.document.symbols).map(([name, spec]) => {
      const shifted = this.shift(name);
      return svg`
        <g
          class=${this.worn(name, lighting, target?.block)}
          style=${this.blockColour(name)}
          data-symbol=${name}
          transform=${`translate(${shifted.x} ${shifted.y})`}
        >
          <g transform=${transformOf(spec)}>
            ${artwork(
              spec,
              lighting.legs.get(name),
              blind.get(name),
              this.showing(name),
              this.lying(name, lighting),
              cuts.get(name),
            )}
            ${spec.kind === "block" ? this.detecting(name) : nothing}
            ${target?.block === name ? arriving(target.ends) : nothing}
          </g>
          ${this.label(name, spec, lone.get(name))}
          ${unset.has(name) ? this.ring("unaddressed", spec) : nothing}
          ${this.running?.blocks.get(name)?.unknownSensor === true
            ? this.ring("unknown-sensor", spec)
            : nothing}
        </g>
      `;
    });
  }

  /**
   * What a symbol's group wears beyond `symbol`.
   *
   * Edit mode marks what is selected and what a refusal is about. Run mode
   * marks a block with its own state; a junction symbol's legs carry their
   * own claims (`lighting`), so its group wears none (ui/PANEL.md). A point
   * a click would throw wears `offered`, which is the click cursor
   * (ADR-0068), and a reported point holding a train wears `stuck`
   * (ADR-0097).
   */
  private worn(
    name: string,
    lighting: LitWay,
    target: string | undefined,
  ): string {
    const live = this.running;
    const marked =
      live === null
        ? [
            this.editing?.selection.has(name) === true ? "selected" : "",
            lighting.refused && lighting.legs.has(name) ? "offending" : "",
          ]
        : [
            live.blocks.get(name)?.state ?? "",
            live.blocks.get(name)?.dispute === undefined ? "" : "disputed",
            live.stuck.has(name) ? "stuck" : "",
            name === target ? "target" : "",
            live.offered.has(name) ? "offered" : "",
          ];
    return ["symbol", ...marked]
      .filter((one) => one !== "" && one !== "free")
      .join(" ");
  }

  /** The colour a block's outline and wash are drawn in, set on its group by
   *  `trainStyle`: the colour of the train standing, holding or heading
   *  there. None where the block is free. */
  private blockColour(name: string): string | typeof nothing {
    const block = this.running?.blocks.get(name);
    if (block === undefined || block.state === "free") return nothing;
    const { train } = block;
    return trainStyle(train === undefined ? undefined : this.running!.colours.get(train));
  }

  /** Where a point is drawn lying, `undefined` for a symbol drawn with every
   *  road plain. A point on a lit road is one: the road says how it lies, and
   *  a lit leg the `align` has not reached yet is the route chosen rather than
   *  a road not on offer (ADR-0068). Edit mode has no positions at all. */
  private lying(name: string, lighting: LitWay): Position | undefined {
    if (lighting.legs.has(name)) return undefined;
    return this.running?.positions.get(name);
  }

  /** The aspects a block's two signals show, keyed by end letter, which is what
   *  the artwork puts on each signal's group. An end the dispatcher never named
   *  simply has no aspect, and edit mode names none at all. */
  private showing(name: string): ReadonlyMap<string, Aspect> | undefined {
    const live = this.running;
    if (live === null) return undefined;
    return new Map(
      (["A", "B"] as const).flatMap((end) => {
        const shown = live.aspects.get(`${name}.${end}`);
        return shown === undefined ? [] : [[end, shown] as const];
      }),
    );
  }

  /** What a block's two detectors read, keyed by end letter, drawn as a
   *  square at each end on a run (#898). An end no row has named is drawn
   *  `unknown` by the artwork, and edit mode draws none at all. */
  private detecting(name: string): unknown {
    const live = this.running;
    if (live === null) return nothing;
    return detectors(
      new Map(
        (["A", "B"] as const).flatMap((end) => {
          const read = live.detected.get(`${name}.${end}`);
          return read === undefined ? [] : [[end, read] as const];
        }),
      ),
    );
  }

  /**
   * The mark a turnout or a slip with no address wears: a ring round the
   * squares it covers, in the quieter of the two weights (ADR-0024).
   *
   * Such a drawing derives and cannot be driven, which is what the quiet
   * weight says and why the band stays clean. A ring rather than a wash over
   * the squares: that mark is already an overlap's, and a wash would cover the
   * artwork the ring is about. It sits in the symbol's own group, so it moves
   * with a drag as the label does.
   *
   * Which symbols wear one is `Editor.unaddressed`, read off the open drawing:
   * no review is asked, so the mark clears as soon as the drawing has the
   * address, which is when the properties dialog applies its draft.
   *
   * A block with a sensor not reporting wears one on a run (#1153): a ring
   * rides beside the outline a dispute wears and whatever state the block is
   * in, and takes nothing from either.
   */
  private ring(mark: "unaddressed" | "unknown-sensor", spec: SymbolSpec): unknown {
    const [c, r] = spec.at ?? [0, 0];
    const { w, h } = placed(spec).footprint;
    return svg`<rect class=${mark}
      x=${c + RING.inset} y=${r + RING.inset}
      width=${w - 2 * RING.inset} height=${h - 2 * RING.inset}
      rx=${RING.radius} />`;
  }

  /**
   * The text a symbol carries: a block's name or, on a run, the train standing
   * in it, and the label of a portal that pairs with nothing.
   *
   * A block's label and the A marking its A side are the only text a
   * *correct* drawing carries (EDITOR.md#symbol-geometry) — every other name is read in the properties
   * dialog and in the netlist pane, portals included. The unpaired portal's
   * label is a fault mark rather than a name the symbol wears: it is drawn in
   * red and it goes away when the label pairs.
   *
   * On a run the name is the train's where the block carries one and the
   * block's own dimly otherwise, a train's name being the thing worth reading.
   * A block carries it whatever its colour — the train's own block lit by its
   * route still has the train in it — and two blocks carry it while the train
   * passes from one to the next (`Panel.blocks`, #897). A train's name is the
   * longer of the two, so this is where the fit usually does work. Where the
   * train's first locomotive has a photo the block shows that instead, and
   * the name again for a while after a tap (#1018). The photo or the train's
   * name is faded where a throttle holds the train (#1442).
   */
  private label(
    name: string,
    spec: SymbolSpec,
    lone: string | undefined,
  ): unknown {
    if (spec.kind === "portal") return this.portalLabel(spec, lone);
    if (spec.kind !== "block") return nothing;
    const live = this.running;
    const view = live?.blocks.get(name);
    const train = view?.named;
    const taken = view?.taken === true;
    const model = train === undefined ? undefined : live?.locomotives.get(train);
    if (model !== undefined && !this.unseen.has(model) && !this.naming.has(name)) {
      return this.blockPhoto(model, spec, taken);
    }
    const worn =
      train === undefined
        ? live === null
          ? "name"
          : "name dim"
        : taken
          ? "name train taken"
          : "name train";
    return this.blockName(train ?? name, worn, spec);
  }

  /**
   * The photo of the train's first locomotive in place of its name, the one
   * the roster pane shows (#1018): centred in the rectangle and fitted inside
   * it whole, and turned as the name is, outside the artwork's own group, so
   * it is never mirrored. A photo that does not load is drawn as the name
   * from then on.
   */
  private blockPhoto(model: string, spec: SymbolSpec, taken: boolean): unknown {
    const { x, y } = centreOf(spec);
    const { w, h, border } = BLOCK.body;
    return svg`<image class=${taken ? "photo taken" : "photo"}
      href=${photoUrl(model)}
      x=${x - w / 2 + border} y=${y - h / 2 + border}
      width=${w - 2 * border} height=${h - 2 * border}
      preserveAspectRatio="xMidYMid meet"
      transform=${`rotate(${labelTurn(spec)} ${x} ${y})`}
      @error=${() => (this.unseen = new Set([...this.unseen, model]))} />`;
  }

  /**
   * Show the train's name in a block in place of its photo for three seconds:
   * what a tap on the block asks for (#1018). A second tap starts the three
   * seconds again.
   */
  showName(block: string): void {
    clearTimeout(this.timers.get(block));
    this.timers.set(
      block,
      setTimeout(() => {
        this.timers.delete(block);
        this.naming = new Set([...this.naming].filter((one) => one !== block));
      }, NAMED_FOR),
    );
    this.naming = new Set([...this.naming, block]);
  }

  /**
   * A block's label, centred in its rectangle and turned outside the artwork's
   * own group: upright on a horizontal block and read bottom to top on a
   * vertical one (`labelTurn`).
   *
   * The label turns with the block, so the rectangle's long side is the width
   * it has to fit whichever way the block stands.
   */
  private blockName(text: string, worn: string, spec: SymbolSpec): unknown {
    const { x, y } = centreOf(spec);
    return svg`<text class=${worn} x=${x} y=${y}
      font-size=${fitted(text, BLOCK.body.w)}
      transform=${`rotate(${labelTurn(spec)} ${x} ${y})`}>${text}</text>`;
  }

  /**
   * The label a portal that pairs with nothing wears, beside its mouth in red.
   *
   * A lone portal is otherwise invisible twice over: nothing says it pairs
   * with nothing, and nothing says which label it wears, so two of them at
   * opposite ends of the canvas cannot be told from a pair by looking. The
   * mark is therefore the label itself — it names the string to type at the
   * other end, which is what a mark of any other shape would still cost a
   * dialog visit to learn (ADR-0020).
   *
   * Which portals wear one is `/review`'s answer keyed by symbol (inspect.ts);
   * no pairing is worked out here. `gridPointOf` takes the point through the
   * symbol's own flip and quarter turns, so the label sits past the mouth
   * whichever way the portal points and is still drawn upright, and
   * `labelAnchor` starts it at the end nearest the mouth, so a long label runs
   * away from the artwork rather than back across it.
   */
  private portalLabel(spec: SymbolSpec, lone: string | undefined): unknown {
    if (lone === undefined) return nothing;
    const { x, y } = gridPointOf(spec, PORTAL.mark);
    return svg`<text class="unpaired" x=${x} y=${y}
      text-anchor=${labelAnchor(spec, PORTAL.mark)}
      font-size=${PORTAL.mark.size}>${lone}</text>`;
  }

  // --- what only the editor draws -----------------------------------------

  /**
   * The drawing's widgets, each its face alone (`widgetFace`, #939). Drawn
   * over the symbols, nothing keeping one off them, and under the pins, a
   * press on a pin still starting a wire.
   *
   * On a run each shows what its row says (#929): a text widget the row and a
   * toggle its position, read off the rows the run hands over. A drawing drawn
   * grey has no run to hand any, so each shows what it would with no row.
   */
  private widgets(): unknown {
    const editor = this.editing;
    if (editor === null) {
      const rows = this.running?.widgets;
      return Object.entries(this.document.widgets ?? {}).map(
        ([name, spec]) => svg`
          <g class=${`widget ${spec.kind}`} data-widget=${name}>
            ${widgetFace(name, spec, true, rows?.get(widgetTopic(spec.kind, name)))}
          </g>
        `,
      );
    }
    return Object.entries(editor.widgets).map(([name, spec]) => {
      const key = selectionKey(name);
      const shifted = this.shift(key);
      const worn = editor.selection.has(key) ? " selected" : "";
      return svg`
        <g class=${`widget ${spec.kind}${worn}`} data-widget=${name}
           transform=${`translate(${shifted.x} ${shifted.y})`}>
          ${widgetFace(name, spec, false)}
        </g>
      `;
    });
  }

  /**
   * Where a wire can land, drawn only while one is in flight.
   *
   * A dot sits on every face centre, which is every point `faceAt` can return
   * and every point a pin occupies, so the marks and the landing sites are the
   * same set. They answer a question that is only asked between the click that
   * starts a wire and the one that ends it, so the sheet is bare otherwise.
   */
  private faces(): unknown {
    if ((this.editing?.pendingFrom ?? null) === null) return nothing;
    const { x, y, w, h } = this.view;
    return svg`<rect class="faces" x=${x} y=${y} width=${w} height=${h}
                     fill="url(#faces)" />`;
  }

  /** Every pin, green where `/review` is satisfied with it and red where it is
   *  not. The front end computes no topology, so which are red is the store's
   *  answer and not this component's. */
  private pins(): unknown {
    const editor = this.editing;
    if (editor === null) return nothing;
    const red = new Set(this.review?.red_pins ?? []);
    return editor.allPins().map(({ pin, x, y }) => {
      const shifted = this.shift(symbolOf(pin));
      const worn = ["pin", red.has(pin) ? "red" : ""];
      if (editor.pendingFrom === pin) worn.push("pending");
      return svg`<circle
        class=${worn.filter((one) => one !== "").join(" ")}
        data-pin=${pin}
        cx=${x + shifted.x}
        cy=${y + shifted.y}
        r=${PIN}
      />`;
    });
  }

  /** The squares more than one symbol covers, marked over the artwork.
   *  Placing and dragging cannot make one; rotate and flip can, and this is
   *  where they say so (EDITOR.md#canvas). */
  private stacked(): unknown {
    return (this.editing?.overlaps() ?? []).map(
      ({ cell: [c, r] }) =>
        svg`<rect class="stacked" x=${c} y=${r} width="1" height="1" />`,
    );
  }

  /**
   * The wire following the pointer, ending where the click would land it: on
   * the pin under the pointer, or on the face centre a bend would take.
   *
   * It ends on a mark the sheet already draws rather than under the cursor, so
   * the line is a statement about the drop and not about the mouse. It used to
   * be pulled onto multiples of 15 degrees, which was an aid for laying
   * parallel track — but the drop has always used the raw pointer, so the
   * angle shown could be off by as much as half a square from the one the
   * wire got.
   */
  private wireline(): unknown {
    const from = this.editing?.pendingFrom ?? null;
    if (from === null || this.pointer === null) return nothing;
    const start = this.point(from);
    if (start === null) return nothing;
    const near = this.at(this.pointer).pin;
    const end =
      near === null
        ? facePoint(this.pointer.x, this.pointer.y)
        : this.point(near);
    if (end === null) return nothing;
    return svg`<line class="wireline" x1=${start.x} y1=${start.y}
                     x2=${end.x} y2=${end.y} />`;
  }

  /**
   * The symbol being dragged out of the palette, drawn where it would land.
   *
   * It is the artwork the placed symbol will have, on the grid it will sit on,
   * so what a drop does is visible before the drop: the ghost snaps cell by
   * cell, a widget's by half squares, `r` and `f` turn it under the pointer, and the squares another
   * symbol already has are tinted — those squares and not the whole footprint,
   * so the one in the way is the one the eye goes to, rather than the drop
   * failing silently (EDITOR.md#canvas). Off the canvas there is no pointer
   * and nothing is drawn, there being nowhere to place it there.
   */
  private ghost(): unknown {
    const editor = this.editing;
    const pending = editor?.pending ?? null;
    if (editor === null || pending === null || this.pointer === null) {
      return nothing;
    }
    const landing = editor.placementAt(this.pointer.x, this.pointer.y);
    if (landing === null) return nothing;
    if (isWidgetKind(pending.kind)) {
      return svg`<g class=${`ghost widget ${pending.kind}`}>
        ${widgetSample(pending.kind, landing.at)}
      </g>`;
    }
    const spec = { ...(pending as SymbolSpec), at: landing.at };
    const blocked = landing.blocked.length > 0;
    return svg`
      <g class=${`ghost ${blocked ? "blocked" : ""}`}>
        ${landing.blocked.map(
          ([c, r]) => svg`<rect class="stacked" x=${c} y=${r}
                                width="1" height="1" />`,
        )}
        <g transform=${transformOf(spec)}>${artwork(spec)}</g>
      </g>
    `;
  }

  private rubberBand(): SVGTemplateResult | typeof nothing {
    const band = this.machine.marks?.band;
    if (band === undefined) return nothing;
    const { from, to } = band;
    return svg`<rect class="band"
      x=${Math.min(from.x, to.x)} y=${Math.min(from.y, to.y)}
      width=${Math.abs(to.x - from.x)} height=${Math.abs(to.y - from.y)} />`;
  }

  // --- what only a run draws ----------------------------------------------

  /** The direction arrow: on the track, ahead of the block's centre, pointing
   *  at the end the train faces. Unknown until the scheduler has said. */
  private arrows(): unknown {
    return [...(this.running?.blocks ?? [])].map(([name, view]) => {
      const spec = this.document.symbols[name];
      if (spec === undefined || view.toward === undefined) return nothing;
      const { x, y, angle } = arrowPose(spec, view.toward);
      return svg`<path class="arrow" d="M0.28 0 L-0.14 0.17 L-0.14 -0.17 Z"
        transform=${`translate(${x} ${y}) rotate(${angle})`} />`;
    });
  }

  /** The head's dot: for each train with an arrow, a dot in the train's
   *  colour at the end of its block its head stands at, smaller than the
   *  arrow (GLOSSARY.md, **Leading end**). */
  private heads(): unknown {
    return [...(this.running?.blocks ?? [])].map(([name, view]) => {
      const spec = this.document.symbols[name];
      if (spec === undefined || view.toward === undefined || view.head === undefined) {
        return nothing;
      }
      const { x, y } = headPlace(spec, view.head);
      const colour = view.train === undefined ? undefined : this.running!.colours.get(view.train);
      return svg`<circle class="head" cx=${x} cy=${y} r="0.1" style=${trainStyle(colour)} />`;
    });
  }

  /** What the detectors dispute, in words under the block it is about: the
   *  reading that contradicts the picture, since the picture itself is already
   *  on screen (#153). These are where a person is sent first, so they say
   *  what the reading is rather than only that something is wrong. */
  private disputes(): unknown {
    return [...(this.running?.blocks ?? [])].map(([name, view]) => {
      const spec = this.document.symbols[name];
      if (spec === undefined || view.dispute === undefined) return nothing;
      const { x, y } = centreOf(spec);
      return svg`<text class="note disputed" x=${x} y=${y + 1}>
        sensor ${view.dispute}
      </text>`;
    });
  }

  /** Each train `layout` stopped for not arriving, in words under each block
   *  that names it (#1192), where a dispute's note goes. A block naming a
   *  train can be disputed too (#1492), and the two notes are then drawn in
   *  the same place. */
  private overdue(): unknown {
    return [...(this.running?.blocks ?? [])].map(([name, view]) => {
      const spec = this.document.symbols[name];
      if (spec === undefined || view.overdue === undefined) return nothing;
      const { x, y } = centreOf(spec);
      return svg`<text class="note overdue" x=${x} y=${y + 1}>no arrival</text>`;
    });
  }

  /** What a reported point holding a train reports, in words under it
   *  (ADR-0097): the position it says it lies in, which is not the one asked
   *  for, or that it has said nothing. The amber outline says something is
   *  wrong; this says which. */
  private stuck(): unknown {
    return [...(this.running?.stuck ?? [])].map(([name, reports]) => {
      const spec = this.document.symbols[name];
      if (spec === undefined) return nothing;
      const { x, y } = centreOf(spec);
      return svg`<text class="note stuck" x=${x} y=${y + 1}>
        ${reports === null ? "no report" : `reports ${reports}`}
      </text>`;
    });
  }

  /** Request endpoints, ring by ring, with the reasons the model worded. */
  private markers(): unknown {
    return (this.running?.markers ?? []).map((marker) => this.marked(marker));
  }

  private marked(marker: Marker): unknown {
    const at = anchorAt(this.document, marker.at);
    if (at === null) return nothing;
    const { x, y } = at;
    const style = trainStyle(this.running!.colours.get(marker.train));
    return svg`
      <circle
        class=${`marker ${marker.role}`}
        cx=${x}
        cy=${y}
        r="0.3"
        style=${style}
      />
      ${
        marker.note === undefined
          ? nothing
          : svg`<text class=${`note ${marker.role}`} x=${x} y=${y + 0.7}>
              ${marker.note}
            </text>`
      }
    `;
  }

  /** The drag in flight: a line from where the train was taken hold of. The
   *  arrival ends a drop here would ask for are a shade on the target block
   *  itself (`arriving`), so the gesture's meaning is on screen before the
   *  release (ui/PANEL.md). Both are the machine's answer, never a guess about
   *  feasibility. */
  private reach(): unknown {
    const reach = this.machine.marks?.reach;
    if (reach === undefined) return nothing;
    const { from, to } = reach;
    return svg`<line class="reach" x1=${from.x} y1=${from.y} x2=${to.x} y2=${to.y} />`;
  }

  // --- gestures -----------------------------------------------------------

  /** What the machine said back, mapped onto rendering and events. After any
   *  outcome that drew something, a wire in progress wants the pointer: the
   *  wireline starts at the press before the first move arrives. */
  private apply(outcome: Outcome, point: Point): void {
    if (outcome === "quiet") return;
    if ((this.editing?.pendingFrom ?? null) !== null) this.pointer = point;
    if (outcome === "picked") this.picked();
    else if (outcome === "changed") this.changed();
    else this.requestUpdate();
  }

  private down(event: PointerEvent): void {
    if (this.fingered(event)) return;
    const point = this.squareAt(event);
    // On the sheet rather than on whatever node is under the pointer: run mode
    // redraws on every frame off the bus, and a symbol whose markup changed
    // shape mid-drag would take the capture with it.
    (event.currentTarget as Element).setPointerCapture?.(event.pointerId);
    if (event.button === 1) {
      this.panning = point;
      return;
    }
    this.apply(
      this.machine.down(point, {
        button: event.button,
        shift: event.shiftKey,
        touch: event.pointerType === "touch",
        screen: { x: event.clientX, y: event.clientY },
      }),
      point,
    );
    if (
      event.button === 0 &&
      this.pinch === null &&
      (event.pointerType === "touch" || event.pointerType === "pen")
    ) {
      this.hold(event.pointerId, point, { x: event.clientX, y: event.clientY });
    }
  }

  private moved(event: PointerEvent): void {
    if (this.fingered(event)) return;
    const holding = this.holding;
    if (
      holding?.id === event.pointerId &&
      strayed({ screen: holding.screen, touch: true }, { x: event.clientX, y: event.clientY })
    ) {
      this.stopHolding();
    }
    const point = this.squareAt(event);
    if (this.panning !== null) {
      this.view = {
        ...this.view,
        x: this.view.x + this.panning.x - point.x,
        y: this.view.y + this.panning.y - point.y,
      };
      return;
    }
    // Only the wireline and the ghost read the pointer, and `pointer` is state:
    // assigning it on every move would re-render the whole sheet to draw
    // nothing.
    const editor = this.editing;
    if (editor !== null && (editor.pendingFrom !== null || editor.pending !== null)) {
      this.pointer = point;
    }
    this.apply(
      this.machine.moved(point, { x: event.clientX, y: event.clientY }),
      point,
    );
  }

  private up(event: PointerEvent): void {
    this.release(event.pointerId);
    if (this.lifted(event)) return;
    const point = this.squareAt(event);
    this.panning = null;
    this.apply(
      this.machine.up(point, { x: event.clientX, y: event.clientY }),
      point,
    );
  }

  /** The pointer left the sheet, or the gesture under it was cancelled. */
  private left(event: PointerEvent): void {
    this.release(event.pointerId);
    if (this.lifted(event)) return;
    this.pointer = null;
    this.panning = null;
    if (this.machine.left() !== "quiet") this.requestUpdate();
  }

  /**
   * A finger pressed or moved: `true` where two fingers have the view, and
   * the event is theirs rather than the machine's.
   *
   * The second finger landing abandons whatever the first began — a drag, a
   * throw, an edit — as a cancel, and from then until the last finger lifts
   * the fingers only pinch (EDITOR.md#canvas, ui/PANEL.md). A third finger
   * changes nothing.
   */
  private fingered(event: PointerEvent): boolean {
    if (event.pointerType !== "touch") return false;
    const at = { x: event.clientX, y: event.clientY };
    if (event.type === "pointerdown" || this.fingers.has(event.pointerId)) {
      this.fingers.set(event.pointerId, at);
    }
    if (this.pinch === null && this.fingers.size >= 2) {
      const screen = this.renderRoot.querySelector("svg")?.getScreenCTM() ?? null;
      const [a, b] = [...this.fingers.keys()] as [number, number];
      this.pointer = null;
      this.panning = null;
      this.stopHolding();
      const outcome = this.machine.abandon();
      if (outcome !== "quiet") this.requestUpdate();
      if (screen === null) return true;
      const inverse = screen.inverse();
      this.pinch = {
        ids: [a, b],
        view: this.view,
        screen: inverse,
        from: [this.through(inverse, a), this.through(inverse, b)],
      };
      return true;
    }
    const pinch = this.pinch;
    if (pinch === null) return this.fingers.size >= 2;
    const [a, b] = pinch.ids;
    if (this.fingers.has(a) && this.fingers.has(b)) {
      this.view = pinched(pinch.view, pinch.from, [
        this.through(pinch.screen, a),
        this.through(pinch.screen, b),
      ]);
    }
    return true;
  }

  /** A finger lifted or was cancelled: `true` where it was one of a pinch,
   *  which is over once the last finger is off the sheet. */
  private lifted(event: PointerEvent): boolean {
    if (event.pointerType !== "touch") return false;
    this.fingers.delete(event.pointerId);
    if (this.pinch === null) return false;
    if (this.fingers.size === 0) this.pinch = null;
    return true;
  }

  /** Where a finger is, in the squares of the view a pinch began in. */
  private through(screen: DOMMatrix, id: number): Point {
    const { x, y } = this.fingers.get(id)!;
    const grid = new DOMPoint(x, y).matrixTransform(screen);
    return { x: grid.x, y: grid.y };
  }

  /**
   * A finger or a pen pressed: the right-click menu opens if it rests within
   * a finger's slop for `HELD_FOR` (#1275). When the timer runs out, whatever
   * the press began — a train taken hold of, a throw, a symbol dragged — is
   * abandoned before the menu opens, and its release means nothing.
   */
  private hold(id: number, point: Point, screen: Point): void {
    this.stopHolding();
    const timer = setTimeout(() => {
      this.holding = null;
      this.menuOpenedBy = id;
      if (this.machine.abandon() !== "quiet") this.requestUpdate();
      this.open(point, screen);
    }, HELD_FOR);
    this.holding = { id, point, screen, timer };
  }

  /** The long press waiting on its timer, dropped. */
  private stopHolding(): void {
    if (this.holding === null) return;
    clearTimeout(this.holding.timer);
    this.holding = null;
  }

  /** A pointer lifted or left: its long press, waiting or done, is over. */
  private release(id: number): void {
    if (this.holding?.id === id) this.stopHolding();
    if (this.menuOpenedBy === id) this.menuOpenedBy = null;
  }

  /** The right-click, ignored from a long press opening the menu until its
   *  pointer lifts: a browser that raises `contextmenu` on a long press too
   *  (Chrome on Android) opens one menu. */
  private menu(event: MouseEvent): void {
    event.preventDefault();
    if (this.menuOpenedBy !== null) return;
    this.stopHolding();
    this.open(this.squareAt(event), { x: event.clientX, y: event.clientY });
  }

  /**
   * The menu asked for at a point, by a right-click or a long press: the
   * machine's ruling, passed on to the view with where the pointer was. What
   * is in it is the machine's — the symbol and the joint in the editor, the
   * train standing there on a run — and a null `found` opens no menu.
   */
  private open(point: Point, screen: Point): void {
    const { outcome, found } = this.machine.menu(point);
    this.apply(outcome, point);
    if (found === null) return;
    this.dispatchEvent(
      new CustomEvent("canvas-menu", {
        detail: { ...screen, ...found },
        bubbles: true,
        composed: true,
      }),
    );
  }

  private wheel(event: WheelEvent): void {
    event.preventDefault();
    const point = this.squareAt(event);
    const scale = Math.exp(event.deltaY / 400);
    this.view = {
      x: point.x - (point.x - this.view.x) * scale,
      y: point.y - (point.y - this.view.y) * scale,
      w: this.view.w * scale,
      h: this.view.h * scale,
    };
  }

  // --- reading the drawing under the pointer ------------------------------

  /**
   * The grid point a client pixel position falls on, `null` where the sheet
   * has no transform yet.
   *
   * Public because a drag that began somewhere else ends here: a row dragged
   * out of the roster pane is let go over this surface, and where a pixel
   * lands on the drawing is the surface's answer and nobody else's (#170).
   */
  gridAt(x: number, y: number): Point | null {
    const matrix = this.renderRoot.querySelector("svg")?.getScreenCTM() ?? null;
    if (matrix === null) return null;
    const grid = new DOMPoint(x, y).matrixTransform(matrix.inverse());
    return { x: grid.x, y: grid.y };
  }

  /** Where a pointer event is on the drawing, which is what every gesture
   *  call is given. */
  private squareAt(event: MouseEvent): Point {
    return this.gridAt(event.clientX, event.clientY) ?? { x: 0, y: 0 };
  }

  /**
   * What the drawing has under a grid point.
   *
   * The rules live in `under` (model/under.ts): a pin beats the symbol
   * carrying it, a wire is offered only where no symbol is. The drag offset
   * goes in as a function, so a click lands on what is drawn rather than on
   * what the document says.
   */
  private at(point: Point): Under {
    return under(this.document, this.review ?? UNREVIEWED, point, (name) =>
      this.shift(name),
    );
  }

  /** Where a pin is drawn, which is where a wire has to end. */
  private point(pin: PinRef): Point | null {
    return pointOf(this.document, pin, (name) => this.shift(name));
  }

  /** How far a symbol is drawn from where the document puts it, which the
   *  machine knows: nothing except while a drag of the selection is in
   *  progress. */
  private shift(name: string): Point {
    return this.machine.shift(name);
  }

  private changed(): void {
    this.requestUpdate();
    this.dispatchEvent(new CustomEvent("edit", { bubbles: true, composed: true }));
  }

  /** The selection changed, the document not. The netlist pane inspects the
   *  one selected symbol, so the editor has to hear about it: the canvas holds
   *  the same `Editor` across the change, and Lit sees no changed property. */
  private picked(): void {
    this.requestUpdate();
    this.dispatchEvent(
      new CustomEvent("picked", { bubbles: true, composed: true }),
    );
  }
}

/**
 * The arrival ends a drop would ask for, as a shade over the target block's
 * body (#896): the A half for `A`, the B half for `B`, the whole body for
 * both. Drawn in the block's own frame, where A is always on the left, so a
 * turned or flipped block shades the half its pins say. A ring at the pin sat
 * outside the block, and among blocks near each other it could read as
 * another one's.
 */
function arriving(ends: readonly ("A" | "B")[]): SVGTemplateResult {
  const { x, y, w, h } = BLOCK.body;
  const half = ends.length === 1 ? w / 2 : w;
  const left = ends.length === 1 && ends[0] === "B" ? x + w / 2 : x;
  return svg`<rect class="arriving" x=${left} y=${y} width=${half} height=${h} />`;
}

/** Lit's bookkeeping, out of the exported clone: the markers it leaves between
 *  the parts of a template mean nothing in a file, and each carries a number
 *  minted per page load, which would make the same drawing export differently
 *  every session. */
function uncomment(node: Node): void {
  for (const child of [...node.childNodes]) {
    if (child.nodeType === Node.COMMENT_NODE) child.remove();
    else uncomment(child);
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "tc-canvas": TcCanvas;
  }
}

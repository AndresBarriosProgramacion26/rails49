import { css } from "lit";

import { BLOCK, NOTE, RING, W } from "../render/units.js";
import { palette, symbols } from "./shared.styles.js";

/**
 * What the drawing surface wears whichever mode it is in: the sheet, the
 * symbols, the wires and a way lit over them.
 *
 * There is one surface that paints a whole drawing (ADR-0038), so what used to
 * be shared between the editor's canvas and the panel is simply the canvas's
 * own. The two modes' rules are declared apart below, so that neither mode's
 * marks can bleed into the other by a selector that happens to match — and so
 * that an exported file carries the edit mode's rules alone.
 */
const sheet = css`
  :host {
    display: block;
    overflow: hidden;
  }

  svg {
    width: 100%;
    height: 100%;
    touch-action: none;
    /* Safari selects text under the unprefixed rule alone, and a long press
       there puts up its own Copy / Look Up menu (#1310). */
    -webkit-user-select: none;
    user-select: none;
    -webkit-touch-callout: none;
  }

  .sheet {
    fill: var(--paper);
  }

  ${symbols}

  /* A wire is track: same width, same round cap, so its straight part, the
     curve at a corner and a symbol's leg join seamlessly. A corner is a path,
     which is filled unless told not to be. */
  .wire {
    fill: none;
    stroke: var(--track);
    stroke-width: ${W};
    stroke-linecap: round;
  }

  /* A lit way, leg by leg: the legs of the symbols on it. In edit mode it is
     the transit chosen in the netlist pane; in run mode it is a committed
     route — the same claim, made by the dispatcher instead of the pointer. */
  .symbol .track.lit {
    stroke: var(--lit);
    stroke-width: ${1.6 * W};
  }

  /* The wires between those legs, at the same weight, so a way reads as one
     continuous run rather than as scattered lit frogs — and so a way across a
     joint, which crosses no symbol declaring a transit, lights at all. Which
     wires those are is model/inspect.ts, per way. */
  .wire.lit {
    stroke: var(--lit);
    stroke-width: ${1.6 * W};
  }

  .symbol .bend.lit {
    fill: var(--lit);
  }

  /* A block's body covers all but the stubs of its track, so the end of a lit
     transit would otherwise be two orange flecks. */
  .symbol .block-body.lit {
    fill: var(--lit-body);
    stroke: var(--lit);
  }

  /* A block's label, the only name on a symbol: centred in its rectangle rather
     than sitting on a point. The size is set per label rather than here, being
     the size that name fits the rectangle at (render/units.ts). */
  .name {
    font-family: system-ui, sans-serif;
    fill: var(--ink);
    text-anchor: middle;
    dominant-baseline: middle;
    pointer-events: none;
  }
`;

/** What only the editing surface wears: the marks that answer a question about
 *  the drawing, and the parts of a gesture in flight. */
const editing = css`
  .widget.selected .widget-text,
  .widget.selected .widget-disc,
  .widget.selected .widget-track {
    fill: var(--chosen);
  }

  .widget.selected .widget-ring {
    stroke: var(--chosen);
  }

  .faces {
    pointer-events: none;
  }

  /* A face centre. Ruled lines would have marked the cell corners, which are
     the one class of point a wire can never land on. */
  .face {
    fill: var(--face);
  }

  /* A square two symbols both cover, marked over the artwork so the overlap a
     rotate or a flip made is visible where it is. In the quieter weight: an
     overlap is cosmetic and the drawing derives regardless, so marking it in
     the red a pin short of a wire wears would overstate it (ADR-0024). Heavier
     than the red mark to make up for the slate, which reads fainter over paper
     at the same opacity. */
  .stacked {
    fill: var(--unfinished);
    opacity: 0.3;
    pointer-events: none;
  }

  /* A turnout or a slip carrying no address, ringed on the squares it covers.
     The drawing derives without one and cannot be driven, which is what the
     quieter of the two weights says (ADR-0024); it is the same slate an
     overlap wears, since there are two weights and not three.

     A ring rather than a wash: a tinted square is already what an overlap
     looks like, and a wash over the symbol would hide the very artwork the
     mark is about. Drawn under the pins the way the artwork is. */
  .unaddressed {
    fill: none;
    stroke: var(--unfinished);
    stroke-width: ${RING.weight};
    stroke-dasharray: ${RING.dash} ${RING.gap};
    pointer-events: none;
  }

  /* The wire following the pointer is an affordance rather than track, so it
     keeps its width as the canvas is zoomed. */
  .wireline {
    stroke: var(--chosen);
    stroke-width: 2;
    stroke-dasharray: 6 4;
    vector-effect: non-scaling-stroke;
    pointer-events: none;
  }

  .symbol.selected .track,
  .symbol.selected .wire {
    stroke: var(--chosen);
  }

  .symbol.selected .block-body {
    stroke: var(--chosen);
  }

  /* The way a refusal is about, lit in the red that means derivation stopped
     rather than in the colour a chosen transit wears (ADR-0024). It reads as
     one run for the same reason a chosen transit does — every leg of it and
     both its block ends — and the rules ride on the lit classes so that what
     is lit stays one answer with one shape. The selection rules come first: a
     symbol both selected and on the way shows the way, which is the answer to
     the question selecting it asked. */
  .symbol.offending .track.lit {
    stroke: var(--wrong);
  }

  .symbol.offending .bend.lit {
    fill: var(--wrong);
  }

  .symbol.offending .block-body.lit {
    fill: var(--wrong-body);
    stroke: var(--wrong);
  }

  /* A wire is not inside a symbol's group, so it carries the mark itself
     rather than inheriting it from one. Same rule, same red: a refusal about
     a route points at the whole route, wires included. */
  .wire.lit.offending {
    stroke: var(--wrong);
  }

  /* The label a portal pairing with nothing wears, beside its mouth: the only
     text a symbol other than a block carries, and there only while the drawing
     is wrong, so colour on the canvas still means trouble
     (EDITOR.md#symbol-geometry).

     It is not a name rule, though it is drawn like one: a name is what a symbol
     carries and this is a fault mark, and which end of it sits on the point is
     the mark's own direction speaking, through the attribute a rule here would
     beat. */
  .unpaired {
    font-family: system-ui, sans-serif;
    fill: var(--wrong);
    dominant-baseline: middle;
    pointer-events: none;
  }

  /* Every pin is drawn while editing, green where it has the wire it wants and
     red where it does not. The verdict is the store's, not the canvas's. */
  .pin {
    fill: var(--good);
  }

  .pin.red {
    fill: var(--wrong);
  }

  .pin.pending {
    fill: var(--chosen);
  }

  /* The symbol on its way out of the palette, drawn where a drop would put it.
     Faint, so what is already on the sheet reads through it and the ghost is
     plainly not placed yet; the squares it cannot have are marked where they
     are, as an overlap is. */
  .ghost {
    opacity: 0.45;
    pointer-events: none;
  }

  .ghost.blocked {
    opacity: 0.3;
  }

  /* Under the ghost the same square is a refusal rather than an overlap: the
     drop places nothing (EDITOR.md#canvas), and what stops something is red.
     The rule sits on the ancestor rather than on a class of its own, so the
     mark cannot be renamed on one side and left on the other. */
  .ghost.blocked .stacked {
    fill: var(--wrong);
    opacity: 0.22;
  }

  .band {
    fill: var(--chosen);
    fill-opacity: 0.08;
    stroke: var(--chosen);
    stroke-width: 1;
    stroke-dasharray: 4 3;
    vector-effect: non-scaling-stroke;
  }
`;

/** What only the running surface wears: a live session painted over the
 *  drawing (ui/PANEL.md). */
const running = css`
  /* A route in its train's colour, the claim read in the line's width
     (ui/PANEL.md): widest on the track a train is on, 1.6 W where the
     dispatcher holds the lock, and a thin line along the middle of the plain
     track where the route is chosen and the claim has not been made yet. The
     claim is a class on each leg and wire, and the colour is the element's
     --train (render/units.ts, trainStyle). The artwork and the canvas draw
     the weaker claims first, so a wider line is over a thinner one. Track and
     wires are never dashed. */
  .symbol .track.lit.occupied,
  .wire.lit.occupied {
    stroke: var(--train);
    stroke-width: ${2.2 * W};
  }

  .symbol .track.lit.locked,
  .wire.lit.locked {
    stroke: var(--train);
    stroke-width: ${1.6 * W};
  }

  .symbol .track.lit.committed,
  .wire.lit.committed {
    stroke: var(--train);
    stroke-width: ${0.5 * W};
  }

  /* A symbol is drawn over the wires, so a round end on its plain track would
     cover the end of a thin committed line on the wire beyond. On a run every
     pin has a wire, whose own round end fills the joint. */
  :host([mode="run"]) .symbol .track:not(.lit) {
    stroke-linecap: butt;
  }

  /* A bend's dot fills the corner, so it is as wide as the line. */
  .symbol .bend.lit.occupied {
    fill: var(--train);
    r: ${1.1 * W};
  }

  .symbol .bend.lit.locked {
    fill: var(--train);
  }

  .symbol .bend.lit.committed {
    fill: var(--train);
    r: ${0.25 * W};
  }

  /* Block state, strongest first: a train standing there, a lock holding the
     empty block ahead of it, a committed route not yet locked this far. The
     colour is the train's, set on the block's group. An occupied block's pale
     ground is its stroke mixed 18% into --body. A committed block's outline is
     thin and dashed, a locked one's solid. */
  .symbol.occupied .block-body {
    fill: color-mix(in srgb, var(--train) 18%, var(--body));
    stroke: var(--train);
  }

  .symbol.locked .block-body {
    fill: var(--body);
    stroke: var(--train);
  }

  .symbol.committed .block-body {
    fill: var(--body);
    stroke: var(--train);
    stroke-width: ${0.5 * BLOCK.body.border};
    stroke-dasharray: ${2 * W} ${W};
  }

  /* Where a point lies (GLOSSARY.md): the road its position does not offer is
     drawn faint, so a turnout on a run shows which way it is set and the
     editor's plain drawing keeps saying only what a point is. Fading rather
     than recolouring, because this is not a fault and not a way lit: the road
     is simply not on offer. A point on a lit road is drawn with no fade at
     all: the lit road is the position it is being set to (ADR-0068). */
  .symbol .track.against {
    opacity: 0.25;
  }

  /* A point a click throws (ADR-0068). The cursor alone, so a lit point, or
     one sharing an address with a lit one, says before the click that it
     throws nothing; nothing else about the point changes until layout's
     wanted/point row does. */
  .symbol.offered {
    cursor: pointer;
  }

  /* Signal aspects, as SBB system N sets them (ADR-0094): one lamp each,
     red for stop (Halt), amber for caution (Warnung), green for clear
     (Fahrt). The artwork draws
     every lamp and the aspect lights a set of them, so the aspect is a class
     on the signal's group and never on a lamp (ui/PANEL.md). Every end rests
     at stop, which is what an end no train may leave by keeps showing.

     The only rules here that name the mode. Both modes draw a signal and
     neither of these carries a class only a run emits, so unscoped they would
     dim the editor's lamps too — and the editor shows every one lit, an aspect
     being a run's answer and not a drawing's
     (EDITOR.md#symbol-geometry). Everything else in this block hangs off a
     class only run mode puts on. */
  :host([mode="run"]) .signal .lamp {
    opacity: 0.18;
  }

  :host([mode="run"]) .signal.stop .lamp.red,
  :host([mode="run"]) .signal.caution .lamp.amber,
  :host([mode="run"]) .signal.clear .lamp.green {
    opacity: 1;
  }

  /* What each block end's detector reads (#898): filled for occupied, hollow
     for clear, grey for unknown and for an end nothing has reported on. Ink
     and grey and never a lamp colour, and square where a lamp is round: the
     signals at the same ends are red and green lamps. Only run mode draws
     one. */
  .detector {
    stroke: var(--ink);
    stroke-width: ${0.2 * W};
    pointer-events: none;
  }

  .detector.occupied {
    fill: var(--ink);
  }

  .detector.clear {
    fill: none;
  }

  .detector.unknown {
    fill: var(--hint);
    stroke: var(--hint);
  }

  /* A block showing its own name rather than a train's: the name is what is
     left when there is nothing to read, so it stands back. */
  .name.dim {
    fill: var(--hint);
  }

  .name.train {
    font-weight: 600;
  }

  /* The photo a block shows in place of its train's name (#1018). A press
     goes through it to the block, as it goes through the name. */
  .photo {
    pointer-events: none;
  }

  /* A train a throttle holds: its photo or name faded (#1442). */
  .photo.taken,
  .name.taken {
    opacity: 0.45;
  }

  /* The direction arrow: where the occupying train's nose points. */
  .arrow {
    fill: var(--ink);
  }

  /* The dot at the end of the block the train's head stands at, in the
     train's colour (#1519). */
  .head {
    fill: var(--train);
  }

  /* Request endpoints (ui/PANEL.md): a pending request is endpoints only,
     never a predicted path. Departure end filled and candidate arrival ends
     open, in the train's colour (#1581); pruned ends dimmed, a rejection in
     red with its reason in words. */
  .marker {
    fill: none;
    stroke: var(--train);
    stroke-width: ${0.6 * W};
  }

  .marker.depart {
    fill: var(--train);
  }

  .marker.pruned {
    stroke: var(--hint);
    stroke-dasharray: ${W} ${0.6 * W};
  }

  .marker.rejected {
    stroke: var(--wrong);
  }

  .note {
    font: ${NOTE}px system-ui, sans-serif;
    fill: var(--hint);
    text-anchor: middle;
  }

  .note.rejected {
    fill: var(--wrong);
  }

  /* What the detectors dispute (#153). The outline rides over whatever state
     the block is in rather than replacing its colour: the dispute is that the
     block is other than the picture says, and the picture is the half a
     person is checking. Amber, not the red a rejection wears — nothing is
     broken, and the railroad is as likely to be right as the software. It is
     the last stroke declared for a block body, so it wins on specificity ties
     without a rule of its own for each state. */
  .symbol.disputed .block-body {
    stroke: var(--amber);
    stroke-width: ${2 * W};
  }

  .note.disputed {
    fill: var(--amber);
  }

  /* A train layout stopped for not arriving (#1192): amber, as a dispute's
     note is, for the same reason. */
  .note.overdue {
    fill: var(--amber);
  }

  /* A sensor not reporting (#1153), stopped or never heard alike. A dashed ring
     beside the outline rather than a stroke on it, so a disputed block wears
     both. The grey hint rather than amber: a railroad with no sensors wired yet
     wears it on every block, and that is no fault to be shouted. */
  .unknown-sensor {
    fill: none;
    stroke: var(--hint);
    stroke-width: ${RING.weight};
    stroke-dasharray: ${RING.dash} ${RING.gap};
    pointer-events: none;
  }

  /* A reported point holding a train (ADR-0097): its report has differed from
     what was asked for more than two seconds on a transit locked to a train.
     Amber, as a dispute is, and over the lit road too, since the lit road is
     what the point is failing to give. */
  .symbol.stuck .track,
  .symbol.stuck .track.lit {
    stroke: var(--amber);
  }

  .note.stuck {
    fill: var(--amber);
  }

  /* A button and a toggle are pressed, with or without track power. A press
     is not kept, so a button shows one only while it is held (#939). */
  :host(.scheduling) .widget.button,
  :host(.scheduling) .widget.toggle {
    cursor: pointer;
  }

  :host(.scheduling) .widget.button:active .widget-disc {
    fill: var(--hint);
  }

  /* Scheduling by drag (#72). Only a joined session can submit, so only when
     the view says so does a train look like something to pick up. */
  :host(.scheduling) .symbol.occupied {
    cursor: grab;
  }

  /* The gesture in flight: the reach from where the train was taken hold of,
     and a shade over the half of the target block a drop here would arrive
     at, or the whole body for both ends. Both are drawn from the drag model's
     answer, never from a guess about feasibility. */
  .reach {
    stroke: var(--chosen);
    stroke-width: ${W};
    stroke-dasharray: ${3 * W} ${2 * W};
    opacity: 0.7;
    pointer-events: none;
  }

  .arriving {
    fill: var(--chosen);
    opacity: 0.35;
    pointer-events: none;
  }

  .symbol.target .block-body {
    stroke: var(--chosen);
  }
`;

/** The drawing surface (`tc-canvas`), both modes. Which one is drawing decides
 *  which marks are on the sheet, so the rules can all be declared: run mode
 *  emits no `.pin` and edit mode emits no `.occupied`. */
export const canvasStyles = css`
  ${sheet}
  ${editing}
  ${running}
`;

/**
 * What an exported file carries: the rules the drawing on it was painted with,
 * and the palette they read (#86).
 *
 * On screen the custom properties come off `tc-app`'s host and the canvas
 * inherits them; a file has no host above it, so they are written onto the svg
 * itself. Both sides read the same `COLOURS`, and the rules are the very
 * blocks the canvas renders with rather than a copy of them, so the file
 * cannot drift from the screen. An export is of the edit mode's sheet, so a
 * run's rules are no part of it.
 */
export const exportStyles = css`
  svg {
    ${palette}
  }

  ${sheet}
  ${editing}
`;

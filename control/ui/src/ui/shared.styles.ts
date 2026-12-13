/**
 * What more than one component wears: the palette and the symbol rules.
 *
 * What a menu is made of — its box, its rows, the overlay a press outside
 * lands on, and the row under the pointer — was here while the band's railroad
 * picker wore it beside the right-click menu (`tc-menu`). The picker went with
 * #733, and those rules moved into `tc-menu.styles.ts`.
 *
 * The page is not here. There is one page, and `tc-app.styles.ts` is it
 * (ADR-0038).
 *
 * Nothing lives here that fewer than two component stylesheets wear. Without
 * that limit *what more than one component wears* admits every duplication
 * ever written, and this module grows back into the thousand-line `styles.ts`
 * it came out of by another road; `test/styles.test.ts` asserts it of every
 * export.
 *
 * The exports come in two kinds, and the module is sectioned by them because
 * their types cannot tell them apart. A **declaration body** is interpolated
 * inside a selector the caller writes; a **whole rule set** brings its own
 * selectors and is interpolated at the top level of a sheet. A body put where
 * a rule set was meant nests silently and paints nothing at all, so each doc
 * comment below says which kind it is.
 *
 * The styles are kept out of the components so that what a component has is
 * behaviour; each component's own rules sit in a module beside it, and read
 * from here what it shares with another.
 *
 * Every dimension and every colour comes from `render/units.ts`: the colours
 * are declared here as the custom properties the rules read, and the widths
 * are interpolated straight in, so a stroke is W wide because W says so and
 * not because two files agree.
 */

import { css, unsafeCSS } from "lit";

import {
  BLOCK,
  COLOURS,
  HAIRLINE,
  TERMINAL,
  W,
} from "../render/units.js";

// --- Declaration bodies ---------------------------------------------------
// Interpolated inside a selector the caller writes: `:host { ${palette} }`.

/** Declaration body. The palette, as the custom properties every rule
 *  reads. */
export const palette = unsafeCSS(
  Object.entries(COLOURS)
    .map(([name, value]) => `${name}: ${value};`)
    .join("\n    "),
);

/**
 * Declaration body. A column heading of a list in the run view's pane, in
 * `tc-roster` and `tc-requests` (#1392, #1393): small, bold and in the hint
 * colour, one line of 1rem with 0.2rem above and below it, so the two lists'
 * heading rows are one height. It is on the paper colour, which covers the
 * rows scrolled under it. Each list makes its heading row stay at the top of
 * what scrolls, and gives it the space at its sides its rows have.
 */
export const columnHeading = css`
  padding-block: 0.2rem;
  background: var(--paper);
  font-size: 0.7rem;
  font-weight: bold;
  line-height: 1rem;
  text-align: left;
  white-space: nowrap;
  color: var(--hint);
`;

/**
 * Declaration body. A button of the car editor, in `tc-stock` and in the
 * decoder section's CV section (`tc-cv`) and decoder setup
 * (`tc-decoder-setup`): 44 px high, as a field's control is, on the paper
 * colour.
 */
export const pressButton = css`
  display: inline-flex;
  align-items: center;
  height: 44px;
  padding: 0 14px;
  border: 1px solid var(--rule);
  border-radius: 10px;
  background: var(--paper);
  font-size: 15px;
  font-weight: 600;
  cursor: pointer;
`;

// --- Whole rule sets ------------------------------------------------------
// Interpolated at the top level of a sheet, selectors and all: `${symbols}`.

/**
 * Whole rule set. A section of the settings dialog, in `tc-settings` and
 * `tc-backup`: a `fieldset` on a tinted background with no border, its
 * `legend` the section's name inside the tint, above what it names (#1248),
 * bold and a step larger than the labels beneath it (#1253).
 * A legend floated full width is drawn inside the box rather than on its top
 * edge.
 */
export const sections = css`
  fieldset {
    min-width: 0;
    margin: 0.75rem 0 0;
    padding: 0.6rem 0.8rem 0.7rem;
    border: none;
    border-radius: 6px;
    background: color-mix(in srgb, var(--ink) 7%, transparent);
  }

  fieldset:first-child {
    margin-top: 0;
  }

  legend {
    float: left;
    width: 100%;
    margin-bottom: 0.5rem;
    padding: 0;
    font-size: var(--sl-font-size-large);
    font-weight: var(--sl-font-weight-bold);
  }

  legend + * {
    clear: left;
  }
`;

/**
 * Whole rule set. The heading bar of a list in the run view's pane, in
 * `tc-roster` and `tc-requests` (#1390): one height for both, so the two
 * headings line up side by side. The heading is bold and in the ink colour.
 * What follows it in the bar wraps under it, and the first line keeps the
 * height.
 */
export const heading = css`
  header {
    flex: none;
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    column-gap: 0.5rem;
    min-height: 2rem;
    margin: 0 0.2rem;
  }

  h2 {
    margin: 0;
    line-height: 2rem;
    font-size: 0.75rem;
    font-weight: bold;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    color: var(--ink);
  }
`;

/**
 * Whole rule set. The dot in a train's colour, before its name in `tc-roster`,
 * `tc-requests` and a `tc-stock` card and beside each name in the stock
 * view's Colour field (#1410, #1411): round, a little smaller than the text,
 * and in the colour its element sets as `--train` (`train-dot.ts`).
 */
export const dot = css`
  .dot {
    display: inline-block;
    width: 0.6em;
    height: 0.6em;
    margin-inline-end: 0.35em;
    border-radius: 50%;
    background: var(--train);
    vertical-align: 0.05em;
  }
`;

/**
 * Whole rule set. A labelled field of an editor in the stock view, in
 * `tc-stock` and in the Decoder section it shows (`tc-decoder`, `tc-cv` and
 * `tc-decoder-setup`): the label small and upper-case in the hint colour, as
 * a section's heading and eyebrow are, the control 44 px high under it, the
 * hint and what was refused under that. `.wide` spans the editor's grid.
 */
export const fields = css`
  .eyebrow,
  .label,
  h3 {
    margin: 0;
    color: var(--hint);
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.08em;
    text-transform: uppercase;
  }

  .wide {
    grid-column: 1 / -1;
  }

  .field {
    display: flex;
    flex-direction: column;
    gap: 6px;
    min-width: 0;
  }

  .field input,
  .field select,
  .field textarea,
  li.function input {
    width: 100%;
    box-sizing: border-box;
    height: 44px;
    padding: 0 12px;
    border: 1px solid var(--rule);
    border-radius: 10px;
    background: var(--paper);
    font-size: 15px;
  }

  input:disabled {
    color: var(--hint);
    border-style: dashed;
    cursor: not-allowed;
  }

  .hint {
    margin: 0;
    color: var(--hint);
    font-size: 12.5px;
    line-height: 1.4;
  }

  /* What the store refused, or what this refused before the store had to. */
  .trouble {
    margin: 0;
    color: var(--wrong);
    font-size: 13px;
    font-weight: 600;
  }
`;

/**
 * Whole rule set. A disabled button of the stock view, in `tc-stock`, `tc-cv`
 * and `tc-decoder-setup`: dimmed, and refusing the pointer.
 */
export const disabledButton = css`
  button:disabled {
    opacity: 0.5;
    cursor: not-allowed;
  }
`;

/**
 * Whole rule set. Why a control is dead, said where the control is, in
 * `tc-stock`, `tc-cv` and `tc-decoder-setup`.
 */
export const why = css`
  .why {
    color: var(--hint);
    font-size: 12px;
  }
`;

/**
 * Whole rule set. A part's subheading (`h4`) in the car editor's Decoder
 * section, in `tc-decoder` (CV) and `tc-decoder-setup` (Setup, Top speed):
 * in ink, between the section's heading and a field's label in size.
 */
export const subheading = css`
  h4 {
    margin: 0;
    color: var(--ink);
    font-size: var(--sl-font-size-small);
    font-weight: var(--sl-font-weight-bold);
  }
`;

/**
 * Whole rule sets. The symbols themselves, drawn the same on the canvas and
 * on a palette tile: both are the symbol's own coordinates, one grid square to
 * one user unit, so one set of rules serves both and a tile shows what will be
 * placed. Track is solid and round-capped, never patterned — wires run at any
 * angle, and a pattern's spacing would vary with direction.
 */
export const symbols = css`
  .track {
    fill: none;
    stroke: var(--track);
    stroke-width: ${W};
    stroke-linecap: round;
  }

  /* White in edit mode; run mode recolours it by occupancy through the same
     class, in the canvas's own sheet. */
  .block-body {
    fill: var(--body);
    stroke: var(--track);
    stroke-width: ${BLOCK.body.border};
  }

  /* A stroke ending inside another shape is cut square, so that a round cap
     cannot bulge past a buffer bar. */
  .track.cut {
    stroke-linecap: butt;
  }

  .plaque {
    fill: var(--track);
  }

  /* Every lamp is drawn, and edit mode shows every one lit. Run mode dims the
     lamps the aspect does not light; a lamp is named for its colour, an
     aspect being a set of lamps rather than one. */
  .lamp.green {
    fill: var(--green);
  }

  .lamp.red {
    fill: var(--red);
  }

  .lamp.amber {
    fill: var(--amber);
  }

  /* Named buffer and not stop: stop is an aspect a signal shows (GLOSSARY.md),
     and a class of that name here would be inherited by the lamps of every
     signal at stop, which sit inside a group carrying the aspect's name. */
  .buffer,
  .portal-mouth {
    fill: none;
    stroke: var(--track);
    stroke-linecap: butt;
  }

  /* The A marking a block's A side, in the track's colour and smaller than the
     label, so it does not read as part of the name. Centred by the em box,
     whose middle is a capital's in system-ui: centred by the x-height, the A
     rose toward its top and all but touched an edge it faced (#985). */
  .end-a {
    font-family: system-ui, sans-serif;
    fill: var(--track);
    text-anchor: middle;
    dominant-baseline: central;
    pointer-events: none;
  }

  .buffer {
    stroke-width: ${TERMINAL.bar.w};
  }

  .portal-mouth {
    stroke: var(--hint);
    stroke-width: ${HAIRLINE};
  }

  /* A widget is its face alone (#939): a text widget's words and a button in
     the track's colour, a toggle grey with a light knob and green when on.
     The editor's words for a text widget with no default are the hint's. The
     palette's tiles wear the same. */
  .widget-text {
    font-family: system-ui, sans-serif;
    fill: var(--track);
  }

  .widget-text.placeholder {
    fill: var(--hint);
  }

  .widget-ring {
    fill: none;
    stroke: var(--track);
  }

  .widget-disc {
    fill: var(--track);
  }

  .widget-track {
    fill: var(--hint);
  }

  .widget-track.on {
    fill: var(--green);
  }

  .widget-knob {
    fill: var(--paper);
    stroke: var(--hint);
    stroke-width: ${HAIRLINE};
  }

  /* A text row's ANSI bold and colours on a run (#929), in look's own red,
     amber and green. */
  .widget-text .bold {
    font-weight: 700;
  }

  .widget-text .red {
    fill: var(--red);
  }

  .widget-text .amber {
    fill: var(--amber);
  }

  .widget-text .green {
    fill: var(--green);
  }
`;

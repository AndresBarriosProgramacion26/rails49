/**
 * What the split stylesheets share (#104).
 *
 * Each component's rules sit in a module beside it, so what more than one of
 * them wears is now an import rather than a line further down the same file.
 * Half of that the compiler already holds: an interpolation whose import went
 * missing does not resolve, and an import nothing interpolates is unused, so
 * either edit on its own is a type error.
 *
 * What compiles is a sheet that lost both — the block and the import for it —
 * which is what tidying a stylesheet does, and what a sheet written fresh for
 * a new component does by omission. Nothing fails then until a browser paints
 * the pane in its own defaults. So each sheet is checked to carry the shared
 * blocks it reads, against the blocks themselves rather than a copy of a rule
 * out of one.
 *
 * The palette is the other thing a rule reads from outside itself, and a mark
 * saying the wrong thing about a drawing is as silent a fault as a sheet
 * painted in the browser's defaults, so which weight each fault is marked in
 * is checked here too.
 *
 * The shared module's limit is checked here as well, and in the other
 * direction: nothing lives in it that fewer than two component stylesheets
 * wear (#132). That one is mechanical, over every export the module has, so
 * that a block added there for a single component fails rather than passing
 * unnoticed until the module has grown back into the file it came out of.
 */

import { readFileSync } from "node:fs";

import { GAP_PX } from "@rails49/look";
import type { CSSResult } from "lit";
import { describe, expect, it } from "vitest";

import { TRAIN_COLOURS } from "../src/colour.generated.js";
import { DRAWING, LEAST, LIST, UPRIGHT } from "../src/model/pane.js";
import { COLOURS, DARK, W } from "../src/render/units.js";
import * as shared from "../src/ui/shared.styles.js";
import { palette, symbols } from "../src/ui/shared.styles.js";
import { appStyles } from "../src/ui/tc-app.styles.js";
import { backupStyles } from "../src/ui/tc-backup.styles.js";
import { canvasStyles, exportStyles } from "../src/ui/tc-canvas.styles.js";
import { cvStyles } from "../src/ui/tc-cv.styles.js";
import { decoderStyles } from "../src/ui/tc-decoder.styles.js";
import { decoderSetupStyles } from "../src/ui/tc-decoder-setup.styles.js";
import { drivingStyles } from "../src/ui/tc-driving.styles.js";
import { editorStyles } from "../src/ui/tc-editor.styles.js";
import { menuStyles } from "../src/ui/tc-menu.styles.js";
import { paletteStyles } from "../src/ui/tc-palette.styles.js";
import { panelStyles } from "../src/ui/tc-panel.styles.js";
import { requestsStyles } from "../src/ui/tc-requests.styles.js";
import { rosterStyles } from "../src/ui/tc-roster.styles.js";
import { settingsStyles } from "../src/ui/tc-settings.styles.js";
import { stockStyles } from "../src/ui/tc-stock.styles.js";
import { throttleStyles } from "../src/ui/tc-throttle.styles.js";
import { pickerStyles } from "../src/ui/tc-train-picker.styles.js";

/**
 * The component stylesheets, hand-listed: the imports above, named, so that a
 * sheet is counted as a wearer only once someone has said it is one.
 */
const sheets: Record<string, CSSResult> = {
  appStyles,
  backupStyles,
  canvasStyles,
  decoderStyles,
  decoderSetupStyles,
  cvStyles,
  drivingStyles,
  editorStyles,
  exportStyles,
  menuStyles,
  paletteStyles,
  panelStyles,
  requestsStyles,
  rosterStyles,
  settingsStyles,
  throttleStyles,
};

/** The block of a rule, by its selector, out of a sheet's text. */
function rule(sheet: string, selector: string): string {
  const escaped = selector.replace(/[.()[\]]/g, "\\$&");
  const found = sheet.match(new RegExp(`${escaped}\\s*\\{([^}]*)\\}`));
  expect(found, `no rule for ${selector}`).not.toBeNull();
  return found![1]!;
}

/**
 * The limit, executable (#132): a block only one component wears is that
 * component's own and does not belong in the shared module. Mechanical and
 * over every export, because the point is to catch the block nobody thought
 * to write an assertion for. The stock view's sheet is counted here beside
 * `sheets`.
 */
describe("everything the shared module holds", () => {
  it.each(Object.entries(shared))(
    "%s is worn by at least two component stylesheets",
    (name, block) => {
      const wearers = Object.entries({ ...sheets, stockStyles })
        .filter(([, sheet]) => sheet.cssText.includes(block.cssText))
        .map(([sheet]) => sheet);
      expect(
        wearers.length,
        `${name} is worn by ${wearers.join(", ") || "nothing"}`,
      ).toBeGreaterThanOrEqual(2);
    },
  );
});

describe("the palette", () => {
  /** The app's host, from which every component in the page inherits it.
   *  There is one page and one host to declare it on (ADR-0038), so the
   *  views do not declare it and must not: a second declaration is a second
   *  place for a colour to be changed in. */
  it("is declared on the one page every view is laid out in", () => {
    expect(appStyles.cssText).toContain(palette.cssText);
    expect(editorStyles.cssText).not.toContain(palette.cssText);
    expect(panelStyles.cssText).not.toContain(palette.cssText);
    expect(throttleStyles.cssText).not.toContain(palette.cssText);
    expect(drivingStyles.cssText).not.toContain(palette.cssText);
  });

  /** An exported file has no host above the svg to inherit from (#86). */
  it("is written onto the svg an export carries", () => {
    expect(exportStyles.cssText).toContain(palette.cssText);
  });
});

/**
 * The left pane's width is declared on the page: the palette in edit and the
 * roster in run each have it until a person drags its divider (#169, #291,
 * #1344, #1401). The throttle has no pane: its picker and its cab are full width
 * (#853).
 */
describe("the left pane's width", () => {
  it("is declared on the page and read by every view that fills it", () => {
    expect(appStyles.cssText).toContain("--pane:");
    for (const sheet of [editorStyles, panelStyles]) {
      expect(sheet.cssText).toContain("var(--pane)");
      expect(sheet.cssText).not.toContain("--pane:");
    }
    expect(throttleStyles.cssText).not.toContain("--pane");
    expect(drivingStyles.cssText).not.toContain("--pane");
  });
});

/** The dot in a train's colour: before its name in the roster, the request
 *  list and a stock card, and beside each name in the stock view's Colour
 *  field (#1410, #1411). One rule, painted in the `--train` its element
 *  carries. */
describe("a train's dot", () => {
  it("is one round rule in --train, worn by the roster, the request list and the stock view", () => {
    for (const sheet of [rosterStyles, requestsStyles, stockStyles]) {
      const dot = rule(sheet.cssText, ".dot");
      expect(dot).toBe(rule(shared.dot.cssText, ".dot"));
      expect(dot).toMatch(/background:\s*var\(--train\)/);
      expect(dot).toMatch(/border-radius:\s*50%/);
      expect(sheet.cssText).not.toContain("--train-");
      expect(sheet.cssText).not.toContain(".swatch");
    }
  });

  /** On the drawing, the dot at the end of a block a train's head stands
   *  at (#1519). */
  it("is filled in --train where it marks a train's head on the drawing", () => {
    expect(rule(canvasStyles.cssText, ".head")).toMatch(/fill:\s*var\(--train\)/);
  });
});

/** The car editor's buttons, in the stock view and in the decoder section's
 *  CV section and decoder setup (#1614, #1623): one rule, one look when
 *  disabled, and one line saying why a control is dead. The stock view's
 *  presses are Shoelace buttons, which draw themselves (#1869). */
describe("the car editor's buttons", () => {
  it("are one rule worn by the CV section and the decoder setup", () => {
    for (const sheet of [cvStyles, decoderSetupStyles]) {
      expect(sheet.cssText).toContain(shared.pressButton.cssText);
    }
  });

  it("look one way when disabled, with one line saying why, in all three", () => {
    for (const sheet of [stockStyles, cvStyles, decoderSetupStyles]) {
      expect(sheet.cssText).toContain(shared.disabledButton.cssText);
      expect(sheet.cssText).toContain(shared.why.cssText);
    }
  });

  it("are dimmed when disabled, not drawn in the hint colour", () => {
    const disabled = rule(shared.disabledButton.cssText, "button:disabled");
    expect(disabled).toMatch(/opacity:\s*0\.5/);
    expect(disabled).not.toContain("color");
  });
});

describe("the drawing's own rules", () => {
  it("are worn by everything that draws a symbol", () => {
    expect(paletteStyles.cssText).toContain(symbols.cssText);
    expect(canvasStyles.cssText).toContain(symbols.cssText);
  });

  /** There is one surface that paints a whole drawing (#168), so the wires and
   *  the lit way are its own rules rather than something shared. The run view
   *  is that surface in run mode and declares none of it; the tiles show one
   *  symbol each and have no wire or lit way on them. */
  /** A wire's corner is a path (#1297), and an SVG path is filled black
   *  unless told otherwise. */
  it("leave a wire's corner unfilled", () => {
    expect(rule(canvasStyles.cssText, ".wire")).toContain("fill: none");
    expect(rule(exportStyles.cssText, ".wire")).toContain("fill: none");
  });

  it("keep the wires and the lit way on the one surface that paints them", () => {
    for (const selector of [".wire", ".symbol .track.lit", ".wire.lit"]) {
      expect(canvasStyles.cssText).toContain(selector);
      expect(panelStyles.cssText).not.toContain(selector);
      expect(paletteStyles.cssText).not.toContain(selector);
    }
  });
});

/**
 * Both themes, with the operating system deciding (#547).
 *
 * The work pane follows the theme; the chrome is look's (ADR-0073). A sheet
 * breaks that by accident — a ground written as a hex is invisible in the
 * light theme and unreadable in the dark one, where the text over it has
 * moved and the ground has not.
 */
describe("what a pane paints its ground with", () => {
  it.each(Object.entries(sheets))("%s asks the palette rather than naming a colour", (_, sheet) => {
    const written = sheet.cssText
      .replace(/\/\*[\s\S]*?\*\//g, "")
      .replace(palette.cssText, "");
    const named = [
      ...written.matchAll(/(?:background|fill)\s*:[^;}]*#[0-9a-fA-F]{3,8}/g),
    ].map(([rule]) => rule.trim());
    expect(named).toEqual([]);
  });

  /** The dark half of the palette, on the one host the light half is declared
   *  on (ADR-0038). A view redeclaring it would be a second place for a colour
   *  to be changed in, and a view that only redeclared half of it would paint
   *  a dark pane inside a light page. */
  it("is redeclared for a dark page on the page itself", () => {
    expect(appStyles.cssText).toContain("prefers-color-scheme: dark");
    expect(appStyles.cssText).toContain(`--paper: ${DARK["--paper"]}`);
    for (const sheet of [editorStyles, panelStyles, throttleStyles, drivingStyles]) {
      expect(sheet.cssText).not.toContain("prefers-color-scheme");
    }
  });

  /** A colour added to the palette without a dark value would paint in its
   *  light value on a dark page. */
  it("has a dark value for every colour in the palette", () => {
    expect(Object.keys(DARK).sort()).toEqual(Object.keys(COLOURS).sort());
  });

  /** An export is a file that leaves here: it carries the light palette
   *  whichever theme drew it, so what it looks like does not depend on the
   *  settings of the machine it was saved from (#86). */
  it("leaves an exported file in the light palette it was written in", () => {
    expect(exportStyles.cssText).not.toContain("prefers-color-scheme");
  });

  /** The page under the app, which is a plain stylesheet and cannot read the
   *  palette. It shows while the module loads and nowhere else, and the two
   *  values it names are the two the app would paint. */
  it("is the app's own paper on the page underneath it", () => {
    const page = readFileSync(
      new URL("../src/page.css", import.meta.url),
      "utf8",
    );
    const grounds = [...page.matchAll(/background:\s*([^;]+);/g)].map(
      ([, value]) => value!.trim(),
    );
    expect(grounds).toEqual([COLOURS["--paper"], DARK["--paper"]]);
  });

  /** Two quick presses on the throttle's stop button zoomed the page on an
   *  iPhone and put the button off the screen (#1099). The rule is on the
   *  buttons: on `html` it stopped at the panel, a scroll container. */
  it("lets no double tap on a driving button zoom the page", () => {
    expect(drivingStyles.cssText).toMatch(
      /button\s*\{\s*font:\s*inherit;\s*touch-action:\s*manipulation;\s*\}/,
    );
  });
});

/**
 * A route on the run view (#1409): drawn in its train's colour, the claim on
 * each part of it read in the line's width. The colour arrives on the element
 * as `--train`, so there is one rule per claim and none per colour.
 */
describe("the widths a route's claim is read in", () => {
  /** Each rule of the canvas, by the selectors it lists. */
  const rules = [
    ...canvasStyles.cssText
      .replace(/\/\*[\s\S]*?\*\//g, "")
      .matchAll(/([^{}]*)\{([^{}]*)\}/g),
  ].map(([, selectors, declared]) => ({
    selectors: selectors!.split(",").map((one) => one.trim()),
    declared: declared!,
  }));
  const declared = (selector: string): string => {
    const found = rules.find(({ selectors }) => selectors.includes(selector));
    expect(found, `no rule for ${selector}`).toBeDefined();
    return found!.declared;
  };
  const train = "var(--train)";

  it("are 2.2 W occupied, 1.6 W locked and 0.5 W committed, in the train's colour", () => {
    for (const [claim, width] of [
      ["occupied", 2.2 * W],
      ["locked", 1.6 * W],
      ["committed", 0.5 * W],
    ] as const) {
      for (const selector of [`.symbol .track.lit.${claim}`, `.wire.lit.${claim}`]) {
        const rule = declared(selector);
        expect(rule, selector).toContain(`stroke-width: ${width};`);
        expect(rule, selector).toContain(`stroke: ${train};`);
      }
      expect(declared(`.symbol .bend.lit.${claim}`)).toContain(`fill: ${train};`);
    }
  });

  it("leave the plain track W wide", () => {
    expect(declared(".track")).toContain(`stroke-width: ${W};`);
    expect(declared(".wire")).toContain(`stroke-width: ${W};`);
  });

  /** A symbol is drawn over the wires, so a round end on its plain track
   *  would cover the end of a thin committed line on the wire beyond. On a
   *  run the wire's own round end fills the joint; in the editor a pin may
   *  have no wire, and its track keeps the round end. */
  it("stop a symbol's plain track square at its pins on a run", () => {
    expect(declared(`:host([mode="run"]) .symbol .track:not(.lit)`)).toContain(
      "stroke-linecap: butt;",
    );
  });

  it("never dash track or a wire", () => {
    const strokes = rules.filter(({ selectors }) =>
      selectors.some((one) => /\.(track|wire)(?![\w-])/.test(one)),
    );
    expect(strokes.length).toBeGreaterThan(0);
    for (const { selectors, declared } of strokes) {
      expect(declared, selectors.join(", ")).not.toContain("dasharray");
    }
  });

  /** The channel that is not hue, which is what survives red-green colour
   *  deficiency: whether the train may move here. */
  it("wash an occupied block, outline a locked one and dash a committed one", () => {
    const occupied = declared(".symbol.occupied .block-body");
    expect(occupied).toContain(`fill: color-mix(in srgb, ${train} 18%, var(--body));`);
    expect(occupied).toContain(`stroke: ${train};`);
    expect(occupied).not.toContain("var(--wrong)");
    const locked = declared(".symbol.locked .block-body");
    expect(locked).toContain("fill: var(--body);");
    expect(locked).toContain(`stroke: ${train};`);
    expect(locked).not.toContain("dasharray");
    const committed = declared(".symbol.committed .block-body");
    expect(committed).toContain("fill: var(--body);");
    expect(committed).toContain(`stroke: ${train};`);
    expect(committed).toContain("dasharray");
  });

  it("leave no colour a claim alone is drawn in", () => {
    for (const colours of [COLOURS, DARK]) {
      expect(colours["--locked"]).toBeUndefined();
      expect(colours["--committed"]).toBeUndefined();
    }
    for (const [name, sheet] of Object.entries(sheets)) {
      expect(sheet.cssText, name).not.toMatch(/var\(--(locked|committed)\)/);
    }
  });

  /** Edit mode is not in this: a way chosen in the netlist pane keeps the
   *  colour it has. An exported file is of the edit mode's sheet, so what a
   *  run paints is the one place to look for it. */
  it("leave the editor's chosen way and refused way as they were", () => {
    expect(exportStyles.cssText).not.toContain("var(--train");
  });
});

/**
 * The two weights a fault is marked in (#92).
 *
 * Red is what stops derivation; the quieter mark is what derives but is
 * unfinished (ADR-0024). Both are palette entries, so a rule asks for the
 * weight it means rather than for a colour that happens to match, and the
 * canvas keeps discriminating when the next unfinished thing — a turnout
 * without an address — takes the same mark.
 */
describe("the two weights a fault is marked in", () => {
  it("are two colours, not one used twice", () => {
    expect(COLOURS["--unfinished"]).toBeDefined();
    expect(COLOURS["--unfinished"]).not.toBe(COLOURS["--wrong"]);
  });

  it("marks a square two symbols cover in the quieter one", () => {
    expect(rule(canvasStyles.cssText, ".stacked")).toContain(
      "var(--unfinished)",
    );
  });

  it("marks a symbol with no address in the quieter one as well", () => {
    // The second thing that derives and is unfinished, and so the same
    // weight rather than a third (#96).
    expect(rule(canvasStyles.cssText, ".unaddressed")).toContain(
      "var(--unfinished)",
    );
  });

  it("leaves a pin short of a wire and a lone portal label red", () => {
    expect(rule(canvasStyles.cssText, ".pin.red")).toContain("var(--wrong)");
    expect(rule(canvasStyles.cssText, ".unpaired")).toContain("var(--wrong)");
  });

  /** A way is lit in one colour when a transit is chosen and in another when
   *  derivation refused over it, and the second is a refusal (#93). Every
   *  stroke a way lights has to change, or a red run reads as a chosen one
   *  wherever it crosses a frog. */
  it("lights the way a refusal is about red, leg by leg", () => {
    for (const stroke of [".track.lit", ".bend.lit"]) {
      expect(
        rule(canvasStyles.cssText, `.symbol.offending ${stroke}`),
      ).toContain("var(--wrong)");
    }
  });

  /** And the wires between those legs (#142). A wire sits outside every
   *  symbol's group, so it wears the mark itself and would have been the one
   *  stroke of a red run left in the chosen colour. */
  it("lights the wires of a refused way red as well", () => {
    expect(rule(canvasStyles.cssText, ".wire.lit.offending")).toContain(
      "var(--wrong)",
    );
  });

  /** The ghost draws the same mark on the squares a drop cannot have, and that
   *  drop places nothing at all: a refusal, so it stays red. */
  it("leaves the squares a blocked drop wants red", () => {
    expect(rule(canvasStyles.cssText, ".ghost.blocked .stacked")).toContain(
      "var(--wrong)",
    );
  });
});

/**
 * What one mode's rules must not reach (#168).
 *
 * The two modes share a stylesheet now, and nearly every rule in the run's
 * half hangs off a class only a run emits — a block is `occupied`, a route is
 * `locked`, a name is `dim` — so it cannot match anything the editor draws.
 * The signal is the exception: both modes draw one, lamps and all, so a rule
 * that dims them has to say whose it is or the editor's signals go dark.
 */
describe("a signal's lamps", () => {
  it("are dimmed only on a run, the editor showing every one lit", () => {
    const rules = [
      ...canvasStyles.cssText
        .replace(/\/\*[\s\S]*?\*\//g, "")
        .matchAll(/([^{}]*)\{([^{}]*)\}/g),
    ].filter(
      ([, selector, declared]) =>
        selector!.includes(".lamp") && declared!.includes("opacity"),
    );
    expect(rules.length).toBeGreaterThan(0);
    for (const [, selector] of rules) {
      expect(selector, `${selector!.trim()} reaches both modes`).toContain(
        '[mode="run"]',
      );
    }
  });

  it("are lit by every aspect the dispatcher publishes, one lamp each", () => {
    // The aspect arrives as a class name, so a sheet that misses one leaves
    // those signals wrongly lit and nothing red: the classes are correct and
    // only the paint is wrong, which is what the rename of `approach` to
    // `caution` could have left behind (#235). The panel draws SBB system N
    // (ADR-0094): one lamp per aspect, and `caution` is Warnung, amber alone.
    // A `caution` that also lit green would be Fb 2, a speed, on an L main
    // signal.
    for (const lit of [
      ".signal.stop .lamp.red",
      ".signal.caution .lamp.amber",
      ".signal.clear .lamp.green",
    ]) {
      expect(canvasStyles.cssText).toContain(lit);
    }
    expect(canvasStyles.cssText).not.toContain(".signal.caution .lamp.green");
  });
});

/**
 * The train colours (#1408): one palette entry `--train-<name>` per name in
 * `TRAIN_COLOURS`, in each theme.
 *
 * Contrast is WCAG's ratio of relative luminance, and 3:1 is its floor for a
 * line or a shape. Each train colour is held to it against the paper and
 * against the track, which a committed route's thin line is drawn on. The step between two colours is their distance in OKLab. Each train colour
 * is at least 0.1 from the other nine, since a person watching tells the
 * trains apart by colour, and from every colour that already means something
 * on the panel.
 */
describe("the train colours", () => {
  const linear = (channel: number): number => {
    const c = channel / 255;
    return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  };
  const rgb = (hex: string): number[] =>
    [1, 3, 5].map((at) => linear(parseInt(hex.slice(at, at + 2), 16)));
  const luminance = (hex: string): number => {
    const [r, g, b] = rgb(hex) as [number, number, number];
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  };
  const contrast = (a: string, b: string): number => {
    const [high, low] = [luminance(a), luminance(b)].sort((x, y) => y - x);
    return (high! + 0.05) / (low! + 0.05);
  };
  const oklab = (hex: string): number[] => {
    const [r, g, b] = rgb(hex) as [number, number, number];
    const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b);
    const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b);
    const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b);
    return [
      0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s,
      1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s,
      0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s,
    ];
  };
  const step = (a: string, b: string): number => {
    const [p, q] = [oklab(a), oklab(b)];
    return Math.hypot(...p.map((v, i) => v - q[i]!));
  };
  const reserved = [
    "--wrong",
    "--green",
    "--chosen",
    "--unfinished",
    "--hint",
    "--track",
    "--amber",
  ];
  const themes = [
    ["light", COLOURS],
    ["dark", DARK],
  ] as const;

  it("are one entry per name in either theme", () => {
    for (const [, colours] of themes) {
      for (const name of TRAIN_COLOURS) {
        expect(colours[`--train-${name}`]).toMatch(/^#[0-9a-f]{6}$/);
      }
    }
  });

  it.each(themes)("show against the paper in the %s palette", (_, colours) => {
    for (const name of TRAIN_COLOURS) {
      const ratio = contrast(colours[`--train-${name}`]!, colours["--paper"]!);
      expect(ratio, name).toBeGreaterThanOrEqual(3);
    }
  });

  it.each(themes)("show against the track in the %s palette", (_, colours) => {
    for (const name of TRAIN_COLOURS) {
      const ratio = contrast(colours[`--train-${name}`]!, colours["--track"]!);
      expect(ratio, name).toBeGreaterThanOrEqual(3);
    }
  });

  it.each(themes)(
    "are a clear step from every colour that already means something in the %s palette",
    (_, colours) => {
      for (const name of TRAIN_COLOURS) {
        for (const other of reserved) {
          const apart = step(colours[`--train-${name}`]!, colours[other]!);
          expect(apart, `${name} against ${other}`).toBeGreaterThanOrEqual(0.1);
        }
      }
    },
  );

  it.each(themes)("are a clear step from each other in the %s palette", (_, colours) => {
    for (const name of TRAIN_COLOURS) {
      for (const other of TRAIN_COLOURS.filter((o) => o !== name)) {
        const apart = step(colours[`--train-${name}`]!, colours[`--train-${other}`]!);
        expect(apart, `${name} against ${other}`).toBeGreaterThanOrEqual(0.1);
      }
    }
  });
});

/**
 * What the detectors dispute (#153). A block wearing the mark is one a person
 * is being sent to, so the two ways it can go wrong silently are worth
 * pinning: the mark written in a hex nobody can move from the palette, and
 * the mark declared where a block's own state outranks it.
 */
describe("the mark on a disputed block", () => {
  const panel = canvasStyles.cssText.replace(palette.cssText, "");

  it("is the amber entry rather than a hex", () => {
    const body = panel.slice(panel.indexOf(".symbol.disputed .block-body"));
    expect(body.slice(0, body.indexOf("}"))).toContain("var(--amber)");
    expect(panel).not.toContain(COLOURS["--amber"]!);
  });

  it("is declared after the states it rides over", () => {
    // Equal specificity, so source order is the whole of what decides it: a
    // disputed block is nearly always an occupied or a free one as well, and
    // a rule moved above these would take the mark off the blocks that carry
    // it most.
    const disputed = panel.indexOf(".symbol.disputed .block-body");
    for (const state of ["occupied", "locked", "committed"]) {
      expect(disputed).toBeGreaterThan(
        panel.indexOf(`.symbol.${state} .block-body`),
      );
    }
  });
});

/**
 * The mark on a block with a sensor not reporting (#1153). It rides beside a
 * dispute on the same block, so it cannot be the outline's colour or the
 * outline itself, and it reads off the palette, which is what makes it work in
 * both themes.
 */
describe("the mark on a block with a sensor not reporting", () => {
  const mark = rule(canvasStyles.cssText, ".unknown-sensor");

  it("is a palette entry defined in both themes", () => {
    expect(mark).toContain("var(--hint)");
    expect(COLOURS["--hint"]).toBeDefined();
    expect(DARK["--hint"]).toBeDefined();
  });

  it("is a dashed ring, where a dispute is a solid amber outline", () => {
    expect(mark).toContain("stroke-dasharray");
    expect(mark).toContain("fill: none");
    expect(mark).not.toContain("var(--amber)");
  });

  it("takes no presses from the block it is on", () => {
    expect(mark).toContain("pointer-events: none");
  });
});

/**
 * The note under a block naming a train `layout` stopped for not arriving
 * (#1192): amber, as a dispute's note is, off the palette in both themes.
 */
describe("the note on a block naming a train overdue", () => {
  const note = rule(canvasStyles.cssText, ".note.overdue");

  it("is a palette entry defined in both themes", () => {
    expect(note).toContain("var(--amber)");
    expect(COLOURS["--amber"]).toBeDefined();
    expect(DARK["--amber"]).toBeDefined();
  });
});

/**
 * The run view's pane (#895): the trains, then the requests directly
 * under them. Each takes its content's height up to half the pane and scrolls
 * on its own past that, so what is left over is below the requests rather
 * than between the two lists. On a page taller than it is wide the pane is
 * above the drawing and the two lists are side by side (#1344, #1390).
 *
 * The lists and the drawing are panels on the paper colour, on a background
 * of the gap colour, and the divider between the pane and the drawing is a 6px
 * gap (#1390).
 */
describe("the run view's pane", () => {
  it("is above the drawing on a page taller than it is wide, its lists side by side", () => {
    const upright = panelStyles.cssText.split(`@media ${UPRIGHT}`)[1]!;
    expect(upright).toMatch(/"roster"\s*"divider"\s*"notice"\s*"sheet"/);
    expect(rule(upright, "aside")).toMatch(/flex-direction:\s*row/);
  });

  it("is panels on the paper colour on a background of the gap colour", () => {
    const sheet = panelStyles.cssText;
    expect(rule(sheet, ":host")).toMatch(/background:\s*var\(--gap\)/);
    for (const panel of ["tc-roster", "tc-requests", "main"]) {
      expect(rule(sheet, panel)).toMatch(/background:\s*var\(--paper\)/);
    }
    expect(sheet).not.toMatch(/border-(top|left):\s*1px solid var\(--rule\)/);
  });

  /** The limits a drag is held to also hold when the window changes size,
   *  the stylesheet reading the same two numbers. */
  it("is held to the divider's least and greatest by the stylesheet", () => {
    const [left, upright] = panelStyles.cssText.split(`@media ${UPRIGHT}`);
    expect(rule(left!, ":host")).toContain(
      `clamp(${LEAST}px, var(--pane-size, var(--pane)), 100% - ${DRAWING.left}px)`,
    );
    expect(rule(upright!, ":host")).toContain(
      `clamp(${LEAST}px, var(--pane-size, 14rem), 100% - ${DRAWING.above}px)`,
    );
  });

  /** Until the gap between the lists is dragged the trains list is as tall
   *  as its rows up to half the pane, or half the pane's width side by side.
   *  Once dragged it is the size the view hands over, `--lists-size`, and the
   *  timetable keeps its least when the window changes size (#1391). */
  it("sizes the trains list by the gap between the lists", () => {
    const [left, upright] = panelStyles.cssText.split(`@media ${UPRIGHT}`);
    const trains = rule(left!, "tc-roster");
    expect(trains).toMatch(/flex:\s*0 1 var\(--lists-size, auto\)/);
    expect(trains).toContain(`max-height: min(var(--lists-size, 50%), 100% - ${LIST.left + GAP_PX}px)`);
    const beside = rule(upright!, "tc-roster");
    expect(beside).toMatch(/flex:\s*0 1 var\(--lists-size, calc\(50% - 3px\)\)/);
    expect(beside).toContain(`max-width: calc(100% - ${LIST.above + GAP_PX}px)`);
    expect(rule(left!, "aside")).not.toMatch(/\bgap:/);
  });

  /** The gap is a solid grey darker than the rule, and the stripe the lists'
   *  rows take (#1392, #1393) a faint shade of ink on the paper, in either
   *  theme. */
  it.each([
    ["light", COLOURS],
    ["dark", DARK],
  ])("has a gap colour and a stripe shade in the %s palette", (_, colours) => {
    const grey = (hex: string): number[] =>
      [1, 3, 5].map((at) => parseInt(hex.slice(at, at + 2), 16));
    const darkness = (hex: string): number => grey(hex).reduce((sum, c) => sum + c, 0);
    expect(colours["--gap"]).toMatch(/^#[0-9a-f]{6}$/);
    expect(darkness(colours["--gap"]!)).toBeLessThan(darkness(colours["--rule"]!));
    expect(colours["--stripe"]).toMatch(/^#[0-9a-f]{6}$/);
    const [paper, stripe, ink] = ["--paper", "--stripe", "--ink"].map((name) => grey(colours[name]!));
    for (const c of [0, 1, 2]) {
      const towards = (stripe![c]! - paper![c]!) / (ink![c]! - paper![c]!);
      expect(towards).toBeGreaterThan(0);
      expect(towards).toBeLessThan(0.1);
    }
  });

  /** "Trains" and "Timetable" head bars of one height, so the two line up
   *  side by side, and read as headings: bold and in the ink colour. The
   *  timetable's controls wrap under its first line, which keeps that
   *  height. */
  it("heads both lists with bars of one height", () => {
    for (const sheet of [rosterStyles, requestsStyles]) {
      expect(sheet.cssText).toContain(shared.heading.cssText);
    }
    const bar = rule(shared.heading.cssText, "header");
    const title = rule(shared.heading.cssText, "h2");
    const height = /min-height:\s*([^;]+);/.exec(bar)![1]!;
    expect(title).toContain(`line-height: ${height}`);
    expect(bar).toMatch(/flex-wrap:\s*wrap/);
    expect(title).toMatch(/font-weight:\s*bold/);
    expect(title).toMatch(/color:\s*var\(--ink\)/);
    expect(title).toMatch(/text-transform:\s*uppercase/);
    expect(title).toMatch(/letter-spacing:/);
  });

  /** The two lists' column heading rows are one look and one height, so
   *  they line up side by side. */
  it("heads both lists' columns with one rule", () => {
    expect(rule(rosterStyles.cssText, "th")).toContain(shared.columnHeading.cssText);
    expect(rule(requestsStyles.cssText, ".columns")).toContain(shared.columnHeading.cssText);
  });

  /** Each list's rows scroll in a box of their own under the heading bar, so
   *  nothing scrolled shows above the bar or between it and the column
   *  headings. */
  it("scrolls each list's rows under its heading bar, not the bar with them", () => {
    expect(rule(rosterStyles.cssText, ".rows")).toMatch(/overflow-y:\s*auto/);
    expect(rule(requestsStyles.cssText, ".table")).toMatch(/overflow-y:\s*auto/);
    // The roster's heading row is sticky as a whole and not cell by cell:
    // WebKit draws the rows' text over a sticky cell.
    expect(rule(rosterStyles.cssText, "thead")).toMatch(/position:\s*sticky/);
    expect(rule(rosterStyles.cssText, "th")).not.toMatch(/position:\s*sticky/);
    expect(rule(requestsStyles.cssText, ".columns")).toMatch(/position:\s*sticky/);
    for (const sheet of [rosterStyles, requestsStyles]) {
      expect(rule(sheet.cssText, ":host")).toMatch(/flex-direction:\s*column/);
    }
  });

  /** In the pane left of the drawing the list ends at the page's bottom
   *  edge, where a tablet with no home button draws its home bar (#1669). */
  it("leaves space under the timetable's last row", () => {
    expect(rule(requestsStyles.cssText, ".table")).toMatch(
      /padding-bottom:\s*calc\(2rem \+ env\(safe-area-inset-bottom, 0px\)\)/,
    );
  });

  it("gives the timetable what the trains leave, each list scrolling on its own", () => {
    const trains = rule(panelStyles.cssText, "tc-roster");
    expect(trains).toMatch(/overflow-y:\s*auto/);
    const timetable = rule(panelStyles.cssText, "tc-requests");
    expect(timetable).toMatch(/flex:\s*1 1 0/);
    expect(timetable).toMatch(/overflow-y:\s*auto/);
  });
});

/**
 * The edit view's palette, drawing and netlist (#1401): panels on the paper
 * colour on a background of the gap colour, as the run view's are. A divider
 * right of the palette sets its width and one left of the netlist sets the
 * netlist's, and the view hands the two over as `--palette-size` and
 * `--netlist-size`.
 */
describe("the edit view's dividers", () => {
  it("show the gap colour between panels on the paper colour", () => {
    const sheet = editorStyles.cssText;
    expect(rule(sheet, ":host")).toMatch(/background:\s*var\(--gap\)/);
    for (const panel of [":host::before", "tc-canvas", "tc-netlist"]) {
      expect(rule(sheet, panel)).toMatch(/background:\s*var\(--paper\)/);
    }
  });

  /** A frozen drawing fades the palette to 0.4. The paper is behind the
   *  palette and not its own, so the fade does not blend the paper into the
   *  view's gap colour. */
  it("leave the frozen palette its paper colour", () => {
    const sheet = editorStyles.cssText;
    expect(rule(sheet, ":host([frozen]) tc-palette")).toMatch(/opacity:\s*0\.4/);
    expect(rule(sheet, "tc-palette")).not.toMatch(/background/);
    expect(rule(sheet, ":host::before")).toMatch(/grid-area:\s*palette;/);
  });

  /** The menu and the dialogs are in rows after the panels'. Those rows are
   *  empty and take none of the view's height, so no strip of the gap colour
   *  shows under the panels. */
  it("leave the panels the view's whole height", () => {
    expect(rule(editorStyles.cssText, ":host")).toMatch(/grid-template-rows:\s*1fr;/);
  });

  it("stand where the lines beside the palette and the netlist were", () => {
    const sheet = editorStyles.cssText;
    expect(sheet).not.toMatch(/border-(left|right)/);
    expect(rule(sheet, ":host")).toMatch(/"palette palette-divider canvas"/);
    expect(rule(sheet, ":host([netlist])")).toMatch(
      /"palette palette-divider canvas netlist-divider side"/,
    );
    expect(rule(sheet, ".palette")).toMatch(/grid-area:\s*palette-divider/);
    expect(rule(sheet, ".netlist")).toMatch(/grid-area:\s*netlist-divider/);
  });

  /** The palette is the shell's `--pane` wide until its divider is dragged,
   *  and the limits a drag is held to hold when the window changes size. */
  it("size the palette, held to its least and greatest by the stylesheet", () => {
    expect(rule(editorStyles.cssText, ":host")).toContain(
      "clamp(144px, var(--palette-size, var(--pane)), 100% - 256px)",
    );
  });

  /**
   * With the netlist open the drawing keeps 256px. The palette's greatest
   * leaves the drawing that, the netlist its least of 192px and the two
   * dividers, each look's `GAP_PX` wide. The netlist is 22rem wide until its
   * divider is dragged, and its greatest leaves the drawing's 256px, the
   * dividers and the palette as wide as it then is. So the netlist gives way
   * first, then the palette, and in a view too small for all three the
   * leasts hold.
   */
  it("leave the drawing its least width with the netlist open", () => {
    const dividers = 2 * GAP_PX;
    const palette = `clamp(144px, var(--palette-size, var(--pane)), 100% - ${256 + 192 + dividers}px)`;
    const columns = rule(editorStyles.cssText, ":host([netlist])");
    expect(columns).toContain(`${palette} auto 1fr auto`);
    expect(columns).toContain(
      `clamp(192px, var(--netlist-size, 22rem), 100% - ${256 + dividers}px - ${palette})`,
    );
  });
});

/**
 * The stock view's divider (#1401): the 16px space between the list box and
 * the editor box. It sets the list box's width, which the view hands over as
 * `--list-size`.
 */
describe("the stock view's divider", () => {
  const [wide, narrow] = stockStyles.cssText.split("@container (max-width: 759px)");

  /** The list is `minmax(300px, 380px)` until the divider is dragged. The
   *  greatest leaves the editor box 320px beside the space. */
  it("sizes the list box, held to its least and greatest by the stylesheet", () => {
    const cols = rule(wide!, ".cols");
    expect(cols).toContain("minmax(300px, min(var(--list-size, 380px), 100% - 336px))");
    expect(cols).toMatch(/\)\)\s+16px minmax\(0, 1fr\)/);
    expect(cols).toMatch(/padding:\s*16px/);
    expect(cols).not.toMatch(/\bgap:/);
  });

  it("leaves the two boxes their borders and rounded corners", () => {
    const boxes = rule(wide!, "section.editor");
    expect(boxes).toMatch(/border:\s*1px solid var\(--rule\)/);
    expect(boxes).toMatch(/border-radius:\s*20px/);
  });

  it("is not there where the view is one column", () => {
    expect(rule(narrow!, ".divider")).toMatch(/display:\s*none/);
  });
});

/**
 * The driving view's *next* and *to* (#1409): outlined solid where the
 * dispatcher holds the lock and dashed where the route is only chosen, as the
 * run view outlines a block, and in ink, the train colour being the run
 * view's alone.
 */
describe("the blocks ahead in the driving view", () => {
  it("are outlined solid where locked and dashed where committed, in ink", () => {
    const locked = rule(drivingStyles.cssText, ".block.locked");
    expect(locked).toContain("border-color: var(--ink);");
    expect(locked).not.toContain("dashed");
    const committed = rule(drivingStyles.cssText, ".block.committed");
    expect(committed).toContain("border-color: var(--ink);");
    expect(committed).toContain("border-style: dashed;");
  });
});

/**
 * The roster's rows (#1392): striped in the stripe shade, with no rule line
 * between them, and the held row's mark over the stripe.
 */
describe("the roster's rows", () => {
  it("are striped, unruled, with the held mark winning", () => {
    const sheet = rosterStyles.cssText;
    expect(rule(sheet, "tbody tr:nth-child(even)")).toMatch(/background:\s*var\(--stripe\)/);
    expect(rule(sheet, "tbody tr.held")).toMatch(/background:\s*var\(--rule\)/);
    expect(sheet.indexOf("tbody tr.held {")).toBeGreaterThan(
      sheet.indexOf("tbody tr:nth-child(even) {"),
    );
    expect(sheet).not.toMatch(/border-top:/);
  });
});

/**
 * No double-tap zoom in the Run view or the throttle (#1443). WebKit starts
 * the computed `touch-action` afresh at every element that scrolls, so the
 * rule on the view does not reach into a scrolling pane: each one carries it.
 */
describe("a scrolling pane in the Run view or the throttle", () => {
  const unzoomed = {
    drivingStyles,
    panelStyles,
    pickerStyles,
    requestsStyles,
    rosterStyles,
    throttleStyles,
  };

  it("carries touch-action: manipulation", () => {
    for (const [name, sheet] of Object.entries(unzoomed)) {
      const blocks = sheet.cssText.match(/[^{}]*\{[^{}]*\}/g) ?? [];
      for (const block of blocks.filter((one) => /overflow(-[xy])?:\s*(auto|scroll)/.test(one))) {
        expect(block, `${name}: ${block.split("{")[0]!.trim()}`).toMatch(
          /touch-action:\s*(manipulation|none)/,
        );
      }
    }
  });

  it("and so do the views", () => {
    expect(appStyles.cssText).toMatch(
      /tc-panel,\s*tc-throttle\s*\{\s*touch-action:\s*manipulation;/,
    );
  });
});

/**
 * A block's A (#985). `middle` centres the x-height on the A's point, and a
 * capital rises above it: wherever the A's top faced the edge beside it — a
 * horizontal block's A along the top, a vertical one's on the left — it all
 * but touched that edge, while the other placements left a clear gap.
 */
describe("a block's A", () => {
  it("is centred on its point by the em box, not the x-height", () => {
    expect(rule(symbols.cssText, ".end-a")).toMatch(/dominant-baseline:\s*central/);
  });
});

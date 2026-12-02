import { svg, css } from 'lit';
import type { SVGTemplateResult, CSSResult } from 'lit';
import type { Point } from '@rails49/r49';
import { placeLabel } from './geometry.js';
import type { FrameSize } from './geometry.js';

/**
 * Ruler rendering for SVG (#415): a dot at each mark, a leg between
 * neighbouring marks, along the track where it follows one (#416), and the
 * total beside the last mark.
 *
 * A module rather than a custom element, like the other markers. Its exports
 * must be used together: `rulerMarkerStyles` in the host's `static styles`,
 * `renderRuler` once for the ruler.
 *
 * Violet, against the crosshair's cyan, the sensor's amber, the car's
 * magenta and the track's green and blue.
 */

export const rulerMarkerStyles: CSSResult = css`
  .ruler {
    --ruler-ink: #c084fc;
    pointer-events: none;
  }

  .ruler .leg {
    fill: none;
    stroke: var(--ruler-ink);
    stroke-linecap: round;
  }

  .ruler .mark {
    fill: var(--ruler-ink);
    stroke: rgba(0, 0, 0, 0.75);
  }

  .ruler text {
    fill: var(--ruler-ink);
    stroke: rgba(0, 0, 0, 0.75);
    stroke-width: 3;
    paint-order: stroke;
    font-family: var(--sl-font-mono, monospace);
  }
`;

/** What the ruler draws: its marks, its legs as the points each runs through, and the total's label or null when none is shown. */
export interface RulerDrawing {
  readonly marks: readonly Point[];
  readonly legs: readonly (readonly Point[])[];
  readonly label: string | null;
}

/** The screen-constant sizes the ruler is drawn at, in image pixels. */
export interface RulerSymbolSize {
  readonly strokePx: number;
  /** Diameter of a mark's dot. */
  readonly dotPx: number;
  readonly labelPx: number;
}

/** The ruler's legs and marks, and its label beside the last mark, flipped inwards at a frame edge. */
export function renderRuler(ruler: RulerDrawing, size: RulerSymbolSize, frame: FrameSize): SVGTemplateResult {
  const { marks, legs, label } = ruler;
  const last = marks.at(-1);
  const placement = last && label !== null ? placeLabel(last, label, size.labelPx, size.dotPx, frame) : null;
  return svg`
    <g class="ruler">
      ${legs.map(
        leg => svg`<polyline
          class="leg"
          points=${leg.map(p => `${p.x},${p.y}`).join(' ')}
          stroke-width=${size.strokePx}
        />`
      )}
      ${marks.map(
        p => svg`<circle class="mark" cx=${p.x} cy=${p.y} r=${size.dotPx / 2} stroke-width=${size.strokePx / 2} />`
      )}
      ${placement
        ? svg`<text
            x=${placement.x}
            y=${placement.y}
            text-anchor=${placement.textAnchor}
            dominant-baseline=${placement.dominantBaseline}
            font-size=${size.labelPx}
          >${label}</text>`
        : ''}
    </g>
  `;
}

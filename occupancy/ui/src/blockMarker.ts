import { svg, css } from 'lit';
import type { SVGTemplateResult, CSSResult } from 'lit';
import type { Point } from '@rails49/r49';
import { placeLabel } from './geometry.js';
import type { FrameSize } from './geometry.js';
import { HIGHLIGHT_CLASS } from './highlight.js';

/**
 * Block rendering for SVG (#1897): a wide band along the track from end `A`
 * to end `B`, and its label at the middle of the band. A block with no
 * length is marked: red and dashed. The block tool's first end is a dot.
 *
 * A module rather than a custom element, like the other markers. Its exports
 * must be used together: `blockMarkerStyles` in the host's `static styles`,
 * `renderBlock` once per block and `renderPendingBlock` for the first end.
 *
 * Orange, against the crosshair's cyan, the sensor's amber, the car's
 * magenta, the track's green, the ruler's violet and the zone's grey.
 */

export const blockMarkerStyles: CSSResult = css`
  .block,
  .block-pending {
    --block-ink: #fb923c;
    pointer-events: none;
  }

  .block.marked {
    --block-ink: #ef4444;
  }

  .block polyline {
    fill: none;
    stroke: var(--block-ink);
    stroke-opacity: 0.6;
    stroke-linecap: round;
    stroke-linejoin: round;
  }

  .block-pending circle {
    fill: var(--block-ink);
    stroke: rgba(0, 0, 0, 0.75);
  }

  .block text {
    fill: var(--block-ink);
    stroke: rgba(0, 0, 0, 0.75);
    stroke-width: 3;
    paint-order: stroke;
    font-family: var(--sl-font-mono, monospace);
  }
`;

/** What Setup draws of a block: its name, the points it runs through, its label, and whether it is marked. */
export interface BlockDrawing {
  readonly name: string;
  readonly points: readonly Point[];
  readonly label: string;
  readonly marked: boolean;
}

/** The screen-constant sizes a block is drawn at, in image pixels. */
export interface BlockSymbolSize {
  readonly strokePx: number;
  /** Diameter of the first end's dot. */
  readonly dotPx: number;
  readonly labelPx: number;
}

/**
 * A block's band, three strokes wide and, where marked, dashed, and its label
 * at its middle point. `highlighted` is whether a reveal points at the block
 * (#1948).
 */
export function renderBlock(
  block: BlockDrawing,
  size: BlockSymbolSize,
  frame: FrameSize,
  highlighted = false
): SVGTemplateResult {
  const width = size.strokePx * 3;
  const middle = block.points[Math.floor(block.points.length / 2)];
  const placement = placeLabel(middle, block.label, size.labelPx, size.dotPx, frame);
  return svg`
    <g class="block ${block.marked ? 'marked' : ''} ${highlighted ? HIGHLIGHT_CLASS : ''}">
      <polyline
        points=${block.points.map(p => `${p.x},${p.y}`).join(' ')}
        stroke-width=${width}
        stroke-dasharray=${block.marked ? `${width * 2} ${width}` : 'none'}
      />
      <text
        x=${placement.x}
        y=${placement.y}
        text-anchor=${placement.textAnchor}
        dominant-baseline=${placement.dominantBaseline}
        font-size=${size.labelPx}
      >${block.label}</text>
    </g>
  `;
}

/** The block tool's first end. */
export function renderPendingBlock(at: Point, size: BlockSymbolSize): SVGTemplateResult {
  return svg`<g class="block-pending">
    <circle cx=${at.x} cy=${at.y} r=${size.dotPx / 2} stroke-width=${size.strokePx / 2} />
  </g>`;
}

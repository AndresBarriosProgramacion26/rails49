import { svg, css } from 'lit';
import type { SVGTemplateResult, CSSResult } from 'lit';
import type { Point } from '@rails49/r49';

/**
 * Checked-point rendering for SVG (#441): a white tick on a dark disc, at the
 * pixel the point names.
 *
 * A module rather than a custom element, like the other markers. Its two
 * exports must be used together: `checkedMarkerStyles` in the host's
 * `static styles`, the renderer once per point.
 *
 * White on a dark disc, against the crosshair's cyan, the sensor's amber, the
 * car's magenta, the track's green and the findings' colours, and a tick, a
 * shape nothing else draws.
 */

export const checkedMarkerStyles: CSSResult = css`
  .checked-point {
    pointer-events: none;
  }

  .checked-point circle {
    fill: rgba(0, 0, 0, 0.6);
    stroke: #ffffff;
    stroke-width: 1.5;
    vector-effect: non-scaling-stroke;
  }

  .checked-point path {
    fill: none;
    stroke: #ffffff;
    stroke-width: 2.5;
    stroke-linecap: round;
    stroke-linejoin: round;
    vector-effect: non-scaling-stroke;
  }
`;

/**
 * A checked point as a tick in a disc centred on `at`.
 *
 * @param at The point, in image pixels.
 * @param size Symbol size in image pixels, `rr-viewer`'s `symbolSize`, so the
 *   symbol stays a constant size on screen. The disc is half of it across.
 */
export function renderCheckedPoint(at: Point, size: number): SVGTemplateResult {
  const r = size / 4;
  const { x, y } = at;
  const tick = [
    `M ${x - r * 0.5} ${y}`,
    `L ${x - r * 0.1} ${y + r * 0.4}`,
    `L ${x + r * 0.55} ${y - r * 0.4}`,
  ].join(' ');
  return svg`<g class="checked-point" data-x="${x}" data-y="${y}">
    <circle cx="${x}" cy="${y}" r="${r}" />
    <path d="${tick}" />
  </g>`;
}

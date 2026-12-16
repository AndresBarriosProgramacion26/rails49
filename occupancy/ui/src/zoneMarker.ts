import { svg, css } from 'lit';
import type { SVGTemplateResult, CSSResult } from 'lit';
import type { Point } from '@rails49/r49';

/**
 * Exclusion zone rendering for SVG (#1889): a closed polygon with a dark
 * wash, and under the zone tool a dot at each point. The zone being drawn
 * is blue, like the line a track chain traces.
 *
 * A module rather than a custom element, like the other markers. Its exports
 * must be used together: `zoneMarkerStyles` in the host's `static styles`,
 * `renderZone` once per zone and `renderPendingZone` for the zone being drawn.
 *
 * Slate grey, against the crosshair's cyan, the sensor's amber, the car's
 * magenta, the track's green and the ruler's violet.
 */

export const zoneMarkerStyles: CSSResult = css`
  .zone,
  .zone-pending {
    --zone-ink: #94a3b8;
    pointer-events: none;
  }

  .zone-pending {
    --zone-ink: #60a5fa;
  }

  .zone polygon,
  .zone-pending polygon {
    fill: rgba(15, 23, 42, 0.4);
    stroke: var(--zone-ink);
    stroke-linejoin: round;
  }

  .zone .point,
  .zone-pending .point {
    fill: var(--zone-ink);
    stroke: rgba(0, 0, 0, 0.75);
  }
`;

/** The screen-constant sizes a zone is drawn at, in image pixels. */
export interface ZoneSymbolSize {
  readonly strokePx: number;
  /** Diameter of a point's dot. */
  readonly dotPx: number;
}

/** One zone, and with `points` a dot at each of its points. */
export function renderZone(zone: readonly Point[], size: ZoneSymbolSize, points: boolean): SVGTemplateResult {
  return svg`<g class="zone">${polygon(zone, size, points)}</g>`;
}

/** The zone being drawn, with a dot at each of its points. */
export function renderPendingZone(zone: readonly Point[], size: ZoneSymbolSize): SVGTemplateResult {
  return svg`<g class="zone-pending">${polygon(zone, size, true)}</g>`;
}

function polygon(zone: readonly Point[], size: ZoneSymbolSize, points: boolean): SVGTemplateResult {
  return svg`
    <polygon points=${zone.map(p => `${p.x},${p.y}`).join(' ')} stroke-width=${size.strokePx} />
    ${points
      ? zone.map(
          p => svg`<circle class="point" cx=${p.x} cy=${p.y} r=${size.dotPx / 2} stroke-width=${size.strokePx / 2} />`
        )
      : ''}
  `;
}

import { css } from "lit";

/**
 * The speed graph (`tc-speed-graph`): above it the axis choice, drawn as
 * Stock's own choices are (`.seg` in `tc-stock.styles.ts`), and the reason
 * beside a dead one. The drawing the width of its box, and under it the
 * two times or distances and a key: a short stroke in each line's colour.
 * The colours are the Shoelace theme's that look links: the speed in the
 * primary blue, the speed asked in grey.
 */
export const speedGraphStyles = css`
  :host {
    display: block;
    --speed: var(--sl-color-primary-600);
    --asked: var(--sl-color-neutral-400);
  }

  .choice {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px 12px;
    margin-bottom: 8px;
  }

  .seg {
    display: flex;
    padding: 3px;
    border-radius: 11px;
    background: var(--rule);
  }

  .seg button {
    height: 32px;
    padding: 0 12px;
    border: 0;
    border-radius: 8px;
    background: transparent;
    color: var(--hint);
    font: inherit;
    font-size: 12.5px;
    font-weight: 650;
    cursor: pointer;
  }

  .seg button[aria-pressed="true"] {
    background: var(--body);
    color: var(--ink);
  }

  .seg button:disabled {
    color: var(--sl-color-neutral-400);
    cursor: default;
  }

  .why {
    color: var(--hint);
    font-size: 12.5px;
  }

  svg {
    display: block;
    width: 100%;
    height: auto;
  }

  polyline {
    fill: none;
    stroke-linejoin: round;
  }

  polyline.speed {
    stroke: var(--speed);
    stroke-width: 3;
  }

  polyline.asked {
    stroke: var(--asked);
    stroke-width: 1.5;
  }

  line.grid {
    stroke: var(--sl-color-neutral-200);
    stroke-width: 1;
  }

  text {
    fill: var(--sl-color-neutral-600);
    font-size: 12px;
  }

  text.speed {
    text-anchor: end;
  }

  text.along {
    text-anchor: middle;
  }

  dl {
    display: flex;
    flex-wrap: wrap;
    gap: 6px 24px;
    margin: 8px 0 0;
  }

  dl div {
    display: flex;
    align-items: baseline;
    gap: 6px;
  }

  .key dt::before {
    content: "";
    display: inline-block;
    width: 16px;
    margin-right: 6px;
    vertical-align: middle;
    border-top: 3px solid var(--line);
  }

  dd {
    margin: 0;
    font-weight: var(--sl-font-weight-semibold);
    font-variant-numeric: tabular-nums;
  }

  .key.speed {
    --line: var(--speed);
  }

  .key.asked {
    --line: var(--asked);
  }
`;

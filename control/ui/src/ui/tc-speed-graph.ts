/**
 * A locomotive's speed on the throttle's test (`model/momentum.ts`), drawn
 * from its four motion numbers and the speed asked (#1636, #1646): the
 * speed and the speed asked. Under it, how long or how far to reach the
 * speed asked, and to stop.
 *
 * Its horizontal axis is time, or the distance gone from standing in the
 * model or at full size. It opens on time. The speed axis is scale km/h in all three.
 *
 * It reads no bus and no store.
 */

import "@shoelace-style/shoelace/dist/components/radio-button/radio-button.js";
import "@shoelace-style/shoelace/dist/components/radio-group/radio-group.js";
import type SlRadioGroup from "@shoelace-style/shoelace/dist/components/radio-group/radio-group.js";
import "@shoelace-style/shoelace/dist/components/visually-hidden/visually-hidden.js";
import { lookTheme } from "@rails49/look";
import { LitElement, html, nothing, svg } from "lit";
import { customElement, property, state } from "lit/decorators.js";

import { STEP_S, travelled, trial } from "../model/momentum.js";
import { MOTION_DEFAULTS, type Motion } from "../model/stock.js";
import { speedGraphStyles } from "./tc-speed-graph.styles.js";

/** The drawing's size in its own units, and the margins the axes' numbers
 *  stand in. */
const WIDTH = 600;
const HEIGHT = 280;
const LEFT = 44;
const BOTTOM = 26;
const TOP = 10;
const RIGHT = 10;

/** How far the speed axis goes above the maximum speed, as a factor of it. */
const HEADROOM = 1.1;

/** Roughly how many gridlines each axis has. */
const LINES = 6;

/** The three horizontal axes, each by its choice's words and its unit. */
type Axis = "time" | "model" | "prototype";
const AXES: Record<Axis, { name: string; unit: string }> = {
  time: { name: "Time, s", unit: "s" },
  model: { name: "Model, mm", unit: "mm" },
  prototype: { name: "Prototype, m", unit: "m" },
};

@customElement("tc-speed-graph")
export class TcSpeedGraph extends LitElement {
  static override styles = [lookTheme, speedGraphStyles];

  /** The four numbers the graph is drawn from. */
  @property({ attribute: false }) motion: Record<Motion, number> = MOTION_DEFAULTS;

  /** The speed the test asks, in scale km/h; the maximum speed where `null`. */
  @property({ attribute: false }) asked: number | null = null;

  /** The `n` of the model's scale 1:n, `null` where it has none. */
  @property({ attribute: false }) ratio: number | null = null;

  @state() private axis: Axis = "time";

  override render() {
    const top = this.asked ?? this.motion.max_speed;
    const run = trial(this.motion, top);
    const asks = run.samples.map((one) => one.asked);
    const speed = run.samples.map((one) => one.speed);
    const zero = asks.indexOf(0);
    const stood = speed.findIndex((one, at) => at > zero && one === 0);
    // Where the locomotive is at each step, in the axis's unit.
    const along = (values: number[]): number[] => {
      if (this.axis === "time") return values.map((_, at) => at * STEP_S);
      const metres = travelled(values);
      return this.axis === "prototype"
        ? metres
        : metres.map((one) => (one / this.ratio!) * 1000);
    };
    const runAt = along(speed);
    const end = runAt.at(-1)!;
    const unit = AXES[this.axis].unit;
    const x = (at: number) => LEFT + (at / end) * (WIDTH - LEFT - RIGHT);
    const y = (value: number) =>
      HEIGHT -
      BOTTOM -
      (value / (this.motion.max_speed * HEADROOM)) * (HEIGHT - BOTTOM - TOP);
    const line = (points: [number, number][], kind: string) =>
      svg`<polyline class=${kind} points=${points
        .map(([at, value]) => `${x(at).toFixed(1)},${y(value).toFixed(1)}`)
        .join(" ")}></polyline>`;
    // A speed asked holds until the next is asked, so its line is a stair,
    // drawn where the locomotive was when it was asked.
    const stair = asks.flatMap((one, at): [number, number][] => [
      [runAt[at]!, one],
      [runAt[Math.min(at + 1, asks.length - 1)]!, one],
    ]);
    const curve = (values: number[], at: number[]) =>
      values.map((one, step): [number, number] => [at[step]!, one]);
    const amount = (value: number) =>
      `${value.toFixed(unit === "mm" ? 0 : 1)} ${unit}`;
    return html`
      <div class="choice">
        <sl-radio-group
          size="small"
          value=${this.axis}
          @sl-change=${(event: Event) => {
            this.axis = (event.target as SlRadioGroup).value as Axis;
          }}
        >
          <sl-visually-hidden slot="label">Horizontal axis</sl-visually-hidden>
          ${(Object.keys(AXES) as Axis[]).map(
            (axis) => html`
              <sl-radio-button
                data-axis=${axis}
                value=${axis}
                ?disabled=${axis === "model" && this.ratio === null}
              >
                ${AXES[axis].name}
              </sl-radio-button>
            `,
          )}
        </sl-radio-group>
        ${
          this.ratio === null
            ? html`<span class="why">The model has no scale.</span>`
            : nothing
        }
      </div>
      <svg
        viewBox="0 0 ${WIDTH} ${HEIGHT}"
        role="img"
        aria-label=${this.axis === "time" ? "Speed against time" : "Speed against distance"}
      >
        ${ticks(this.motion.max_speed).map(
          (value) => svg`
            <line class="grid" x1=${LEFT} x2=${WIDTH - RIGHT} y1=${y(value)} y2=${y(value)}></line>
            <text class="speed" x=${LEFT - 6} y=${y(value) + 4}>${value}</text>
          `,
        )}
        ${ticks(end).map(
          (at) => svg`
            <line class="grid" x1=${x(at)} x2=${x(at)} y1=${TOP} y2=${HEIGHT - BOTTOM}></line>
            <text class="along" x=${x(at)} y=${HEIGHT - 8}>${at} ${unit}</text>
          `,
        )}
        <text class="unit" x=${LEFT + 4} y=${TOP + 12}>km/h</text>
        ${line(stair, "asked")}
        ${line(curve(speed, runAt), "speed")}
      </svg>
      <dl>
        <div class="key speed">
          <dt>Speed reaches ${top} km/h in</dt>
          <dd class="up">${amount(runAt[speed.indexOf(top)]!)}</dd>
        </div>
        <div>
          <dt>Stops in</dt>
          <dd class="stop">${amount(runAt[stood]! - runAt[zero]!)}</dd>
        </div>
        <div class="key asked">
          <dt>Speed asked</dt>
        </div>
      </dl>
    `;
  }
}

/** Round numbers from 0 to `most`, about `LINES` of them: steps of 1, 2 or
 *  5 times a power of ten. */
function ticks(most: number): number[] {
  const rough = most / LINES;
  const power = 10 ** Math.floor(Math.log10(rough));
  const step = [1, 2, 5, 10].map((one) => one * power).find((one) => one >= rough)!;
  const out: number[] = [];
  for (let at = 0; at <= most + 1e-9; at += step) out.push(Number(at.toPrecision(6)));
  return out;
}

declare global {
  interface HTMLElementTagNameMap {
    "tc-speed-graph": TcSpeedGraph;
  }
}

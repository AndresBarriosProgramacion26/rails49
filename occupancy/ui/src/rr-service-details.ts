import { LitElement, html, css, nothing } from 'lit';
import type { TemplateResult } from 'lit';
import { lookTheme } from '@rails49/look';
import { customElement, property } from 'lit/decorators.js';
import type { Sensor } from '@rails49/r49';
import { LOADS } from './liveContract.js';
import type { LiveDrift, LiveLoad, LiveMessage, LiveSlowFrame } from './liveContract.js';
import type { ServiceDetails } from './liveSources.js';
import type { SensorState } from './occupancy.js';
import { stateText } from './sensorMarker.js';

/** The time stages, in the order a frame passes through them, with their labels. */
const STAGES = [
  ['capture_ms', 'capture'],
  ['decode_ms', 'decode'],
  ['cut_ms', 'cut'],
  ['classify_ms', 'classify'],
  ['detect_ms', 'detect'],
] as const;

/** A number to one decimal, with its unit. */
const unit = (value: number, name: string) => `${value.toFixed(1)} ${name}`;

/** Each `by_load` row's line label. */
const LOAD_LABELS: Record<LiveLoad, string> = {
  neither: 'Neither ran',
  detector: 'Detector ran',
  drift: 'Drift check ran',
};

/** The Slowest table's columns: each header, and a frame's cell. */
const SLOWEST_COLUMNS: [string, (frame: LiveSlowFrame) => unknown][] = [
  ['Time', ({ at }) => html`<time datetime=${at}>${new Date(at).toLocaleTimeString()}</time>`],
  ['Service delay', frame => unit(frame.service_delay_ms, 'ms')],
  ['Capture', frame => unit(frame.capture_ms, 'ms')],
  ['Decode', frame => unit(frame.decode_ms, 'ms')],
  ['Cut', frame => unit(frame.cut_ms, 'ms')],
  ['Classify', frame => unit(frame.classify_ms, 'ms')],
  ['Sensors', frame => frame.sensors],
  ['Detector', frame => (frame.detector ? 'yes' : 'no')],
  ['Drift check', frame => (frame.drift ? 'yes' : 'no')],
];

/**
 * What an occupancy service sent beyond L1 (#332): a few lines about the
 * camera, the rates, the time per stage, the frame age, the threshold, drift
 * and the service delay split by load; the slowest frames of the period
 * (rails49/occupancy-service#188); then one row per sensor with its patch,
 * score, L1 changes, state and last MQTT messages.
 *
 * Only what the service sent is shown: a field it did not send has no line or
 * column. Times from the service show in local time and are never compared
 * with this page's clock.
 *
 * **Properties:** `details` (`null` before the first answer and after a failed
 * one), `sensors` (the held manifest's, in order), `states` (L1 by sensor id).
 * **Events:** none.
 */
@customElement('rr-service-details')
export class RRServiceDetails extends LitElement {
  @property({ attribute: false }) details: ServiceDetails | null = null;
  @property({ attribute: false }) sensors: readonly Sensor[] = [];
  @property({ attribute: false }) states: ReadonlyMap<string, SensorState> = new Map();

  static styles = [
    lookTheme,
    css`
      :host {
        display: block;
        overflow: auto;
        padding: 0.5rem 1rem;
        background: var(--sl-color-neutral-0);
        color: var(--sl-color-neutral-900);
        font-size: 0.85rem;
      }

      .lines {
        margin: 0 0 0.5rem;
      }

      .line {
        display: flex;
        gap: 0.5rem;
      }

      .label {
        color: var(--sl-color-neutral-600);
        min-width: 7rem;
      }

      table {
        border-collapse: collapse;
      }

      caption {
        text-align: left;
        color: var(--sl-color-neutral-600);
      }

      .slowest {
        margin-bottom: 0.5rem;
      }

      th,
      td {
        padding: 0.25rem 0.5rem;
        text-align: left;
        vertical-align: top;
        border-bottom: 1px solid var(--sl-color-neutral-200);
        white-space: nowrap;
      }

      th {
        color: var(--sl-color-neutral-600);
        font-weight: normal;
      }

      .name {
        color: var(--sl-color-neutral-600);
        margin-left: 0.25rem;
      }

      img {
        display: block;
        max-height: 3rem;
        max-width: 6rem;
      }
    `,
  ];

  /** The lines above the table, each `[label, value]`, leaving out what was not sent. */
  private _lines(): [string, string][] {
    const { camera, timings, threshold, drift, delays } = this.details ?? {};
    const lines: [string, string][] = [];
    if (camera?.state !== undefined) lines.push(['Camera', camera.state]);

    const rates: string[] = [];
    if (timings?.rate_fps !== undefined) rates.push(`service ${unit(timings.rate_fps, 'fps')}`);
    if (camera?.rate_fps !== undefined) rates.push(`camera ${unit(camera.rate_fps, 'fps')}`);
    if (timings?.l0_rate_fps !== undefined) rates.push(`detector ${unit(timings.l0_rate_fps, 'fps')}`);
    if (rates.length > 0) lines.push(['Rate', rates.join(' · ')]);

    const stages = STAGES.flatMap(([key, label]) =>
      timings?.[key] === undefined ? [] : [`${label} ${unit(timings[key], 'ms')}`]
    );
    if (stages.length > 0) lines.push(['Time per stage', stages.join(' · ')]);

    if (camera?.frame_age_ms !== undefined) {
      lines.push(['Frame age', `${Math.round(camera.frame_age_ms)} ms`]);
    }
    if (timings?.l0_age_ms !== undefined) lines.push(['L0 age', `${Math.round(timings.l0_age_ms)} ms`]);
    if (threshold !== undefined) lines.push(['Threshold', threshold.toFixed(2)]);
    if (drift !== undefined) lines.push(['Drift', driftText(drift)]);
    for (const load of LOADS) {
      const row = delays?.by_load[load];
      if (row === undefined) continue;
      const value = `${row.count} frames · max ${unit(row.max_ms, 'ms')} · median ${unit(row.median_ms, 'ms')}`;
      lines.push([LOAD_LABELS[load], value]);
    }
    return lines;
  }

  /** The slowest frames of the period, or nothing where the service sent none. */
  private _slowest() {
    const frames = this.details?.delays?.slowest ?? [];
    if (frames.length === 0) return nothing;
    return html`<table class="slowest">
      <caption>Slowest</caption>
      <thead>
        <tr>${SLOWEST_COLUMNS.map(([header]) => html`<th>${header}</th>`)}</tr>
      </thead>
      <tbody>
        ${frames.map(frame => html`<tr>${SLOWEST_COLUMNS.map(([, cell]) => html`<td>${cell(frame)}</td>`)}</tr>`)}
      </tbody>
    </table>`;
  }

  render() {
    const { patches, scores, changes, last_messages: messages } = this.details ?? {};
    // Each optional column: its header, and a sensor's cell.
    const columns: [string, (id: string) => unknown][] = [];
    if (patches) {
      columns.push(['Patch', id => {
        const src = patches.get(id);
        return src === undefined ? nothing : html`<img src=${src} alt="Patch of ${id}" />`;
      }]);
    }
    if (scores) columns.push(['Score', id => scores.get(id)?.toFixed(2) ?? nothing]);
    if (changes) columns.push(['Changes', id => changes.get(id) ?? nothing]);
    const state = (id: string) => {
      const entry = this.states.get(id);
      return entry ? stateText(entry) : nothing;
    };

    return html`
      <div class="lines">
        ${this._lines().map(
          ([label, value]) =>
            html`<div class="line"><span class="label">${label}</span><span class="value">${value}</span></div>`
        )}
      </div>
      ${this._slowest()}
      <table class="sensors">
        <thead>
          <tr>
            <th>Sensor</th>
            ${columns.map(([header]) => html`<th>${header}</th>`)}
            <th>State</th>
            ${messages ? html`<th>Last messages</th>` : nothing}
          </tr>
        </thead>
        <tbody>
          ${this.sensors.map(
            sensor => html`<tr>
              <td>
                <code>${sensor.id}</code>${sensor.name ? html`<span class="name">${sensor.name}</span>` : nothing}
              </td>
              ${columns.map(([, cell]) => html`<td>${cell(sensor.id)}</td>`)}
              <td>${state(sensor.id)}</td>
              ${messages ? html`<td>${messagesCell(messages.get(sensor.id))}</td>` : nothing}
            </tr>`
          )}
        </tbody>
      </table>
    `;
  }
}

/** Drift as a line: how far the alignment moved a sensor and its error against the tolerance, or why there is none. */
function driftText(drift: LiveDrift): string {
  if ('unmeasured' in drift) return `not measured: ${drift.unmeasured}`;
  if ('failed' in drift) return `no fit: ${drift.failed}`;
  const against = `${drift.past ? 'past' : 'within'} ${unit(drift.tolerance_px, 'px')}`;
  return `moved ${unit(drift.px, 'px')}, error ${unit(drift.error_px, 'px')} ${against}`;
}

/** One sensor's last message per profile, each with its time. */
function messagesCell(profiles: ReadonlyMap<string, LiveMessage> | undefined): TemplateResult[] {
  return [...(profiles ?? [])].map(([profile, { message, time }]) => {
    const text = typeof message === 'string' ? message : JSON.stringify(message);
    return html`<div>${profile}: <code>${text}</code> <time datetime=${time}>${localTime(time)}</time></div>`;
  });
}

/** A time from the service in local time, or as sent where it does not read. */
function localTime(time: string): string {
  const at = new Date(time);
  return Number.isNaN(at.getTime()) ? time : at.toLocaleString();
}

declare global {
  interface HTMLElementTagNameMap {
    'rr-service-details': RRServiceDetails;
  }
}

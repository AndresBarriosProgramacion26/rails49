/**
 * A locomotive's Decoder section in the car editor (ui/STOCK.md, #1481,
 * #1537, rails49/.github#116, #1638), under the heading the car editor
 * gives it: the Setup and Top speed parts, and the CV part.
 *
 * The one concern of a decoder's record (GLOSSARY.md, **Decoder**): the stock
 * view reads no document, and this reads the one it shows,
 * `GET /decoders/<addr>` (#1476). It reads the record when it is shown, when
 * the address changes, and when the status's count of record writes changes
 * (`model/decoders.ts`). While the record of a new address is being read it
 * shows none, and where it cannot be read it shows the store's words. It
 * hands the record and the status to the Setup and Top speed parts
 * (`tc-decoder-setup`), and the record's make and the CV answer to the CV
 * part (`tc-cv`).
 */

import { LitElement, html, nothing, type PropertyValues } from "lit";
import { customElement, property, state } from "lit/decorators.js";
import { lookTheme } from "@rails49/look";

import { listed } from "../model/decoder-setup.js";
import { NO_DECODERS, type DecoderStatus } from "../model/decoders.js";
import type { Scale } from "../model/settings.js";
import { MAX_SPEED } from "../model/stock.js";
import { readDecoder, said, type DecoderDoc } from "../model/store.js";
import "./tc-cv.js";
import "./tc-decoder-setup.js";
import { decoderStyles } from "./tc-decoder.styles.js";

@customElement("tc-decoder")
export class TcDecoder extends LitElement {
  static override styles = [lookTheme, decoderStyles];

  /** The decoder's address: the car's. */
  @property({ attribute: false }) addr = "";

  /** What `curves` says of the decoder at the address
   *  (`DecoderSnapshot.of`). */
  @property({ attribute: false }) status: DecoderStatus = NO_DECODERS.of("");

  /** The installation's scale, as the settings row says it, `null` while it
   *  has not been said. */
  @property({ attribute: false }) scale: Scale | null = null;

  /** The car's maximum speed in scale km/h. */
  @property({ attribute: false }) maxSpeed = MAX_SPEED;

  /** The record as last read, `null` where the store has none. */
  @state() private record: DecoderDoc | null = null;

  /** Whether the record of this address has been read, a 404 counting as
   *  read with none. */
  @state() private known = false;

  /** What the store said where the record could not be read, `null` where it
   *  was. */
  @state() private unread: string | null = null;

  /** How many reads have been asked: an answer to one that is not the last
   *  is dropped, as the address may have changed since. */
  private reads = 0;

  override willUpdate(changed: PropertyValues<this>): void {
    if (!changed.has("addr")) return;
    this.record = null;
    this.unread = null;
    this.known = false;
  }

  override updated(changed: PropertyValues<this>): void {
    const was = changed.get("status") as DecoderStatus | undefined;
    if (changed.has("addr") || (was !== undefined && was.writes !== this.status.writes)) {
      void this.read();
    }
  }

  override render() {
    const { status } = this;
    return html`
      ${this.unread === null ? nothing : html`<p class="trouble">${this.unread}</p>`}
      ${this.known
        ? html`<tc-decoder-setup
            .addr=${this.addr}
            .record=${this.record}
            .measured=${status.measured}
            .estimated=${status.estimated}
            .maxSpeed=${this.maxSpeed}
            .scale=${this.scale}
            .hasCurve=${status.top !== null}
            .setup=${status.setup}
            .makes=${status.makes}
            .busy=${status.busy}
          ></tc-decoder-setup>`
        : nothing}
      <h4>CV</h4>
      <tc-cv
        .addr=${this.addr}
        .answer=${status.cvAnswer}
        .make=${listed(status.makes, this.record?.make)}
      ></tc-cv>
    `;
  }

  /** The record read again. */
  private async read(): Promise<void> {
    const asked = ++this.reads;
    try {
      const record = await readDecoder(this.addr);
      if (asked !== this.reads) return;
      this.record = record;
      this.unread = null;
      this.known = true;
    } catch (failure) {
      if (asked !== this.reads) return;
      this.record = null;
      this.unread = said(failure);
      this.known = false;
    }
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "tc-decoder": TcDecoder;
  }
}

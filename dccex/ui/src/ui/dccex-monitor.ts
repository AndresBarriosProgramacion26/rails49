/**
 * The monitor: the station's conversation as it arrives, each line stamped
 * with the time it arrived, newest at the bottom.
 *
 * It is the page's and not the mirror's — the mirror carries the **stream**
 * and reads nothing on it (docs/dccex_usb/README.md) — and what makes it a
 * monitor rather than another client of the port is that a person is reading
 * it (ADR-0007).
 *
 * **A line the decoder knows carries its gloss** (#5): one plain sentence
 * beside the bytes, drawn quieter and smaller than them, and nothing at all
 * beside a line it does not know. A line this page sent carries none (#327).
 * The reading is the decoder's — a pure function this component asks and
 * holds no part of (ADR-0009 d.1) — and the drawing is this component's.
 *
 * **And there is a box at the foot** (#6). What is typed in it goes up the
 * stream as one whole `<…>` message and is shown in the lines above, marked
 * differently from what the station said, so a reader can tell their own
 * traffic from the railroad's. Everything the station understands is typed
 * here, `<0>` included — that is what a raw monitor is, and none of it is a
 * named control on the page (ADR-0026 d.2). What is sent for what was typed is
 * `message.js`'s, writing it is the stream's, and holding the conversation is
 * the page's (`dccex-app.ts`); this component holds the box and draws lines.
 *
 * **Alerts a track cleared are one row** (#358). An ack pulse on PROG is an
 * `ALERT`, a `CURRENT` and a `NORMAL` for the track, and a CV read is nine of
 * them. Cleared alerts on one track with no other station line between them
 * are drawn as one row, `track B: 9 alerts cleared, peak 396 mA`, stamped with
 * its first line. Clicking it shows the lines it holds, each stamped as any
 * line is; clicking again folds them. An alert that has not cleared is shown
 * line by line until its `NORMAL`, and one that ends in an overload or a fault
 * is never folded. A line this page sent and the page's own note do not break
 * a run. Which lines fold is `folded`'s (`monitor.js`); which folds are open
 * is this component's.
 *
 * **A loco's speed changes are one row** (#359). The station says `<l cab slot
 * speed functions>` after every speed change, so a throttle ramping a loco is
 * one line per step. A cab's `<l>` lines with the same slot, direction and
 * functions are drawn as one row that updates in place, stamped with its first
 * line: `loco 3 forward: step 9 → 53 (23 lines)`. Stop and emergency stop
 * read as the gloss says them. A run of one line is the line. A change of
 * direction, functions or slot starts a new run for the cab. `<l>` lines for
 * other cabs do not end a run, so two locos ramping at once are two rows; any
 * other station line ends every run. It opens and folds as the alert row does.
 *
 * **The box takes a list** (#357). Text that opens with `<`, closes with `>`
 * and has `>` then `<` inside is a list of messages, sent in order, each its
 * own `»` line. After a PROG command (`<W>`, `<V>`, `<B>`, `<R>`, `<r>`) the
 * next waits for the station's `<r…>`, `<v …>`, `<w …>` or `<X>`, and after
 * 10 s with no reply goes with a page note. A reply ending in `-1`, an `<X>`
 * or the stream closing stops the list, and a page note says how many
 * commands were not sent and why. What is typed while a list runs waits
 * behind it. The rules are `paced.js`'s.
 *
 * **The box remembers what was sent.** ↑ and ↓, as keys or as the two
 * buttons beside the send, step through the last commands as a shell does, and
 * what was being typed comes back past the newest one. Tapping a sent line puts
 * it in the box. ↑ recalls a list as the whole typed text, one entry. The
 * history is what `sends` handed back, not the page's polls,
 * and it is kept in `localStorage` for this device.
 *
 * **The lines are handed to it and the sending is handed to it**, because what
 * is made of the conversation is the whole page and not this pane: the band
 * and the tiles read the same bytes (ADR-0008 d.2), and a monitor that owned
 * the stream would be the one pane of the page the rest had to ask.
 *
 * **Every row is keyed** (#74). The page keeps the last two thousand lines and
 * drops the oldest, so at capacity every arriving line shifts the whole
 * conversation up by one — and an unkeyed list, which Lit matches by
 * position, re-commits every binding on all two thousand rows for it. Keyed,
 * the shift moves the rows it already drew. The key is assigned where the
 * conversation is kept, which is the rules' (`Line`, `monitor.js`).
 *
 * **And one row is the page's own note.** A resume that dropped lines
 * puts one in where the gap is, saying how many went; it is drawn as the page
 * speaking and not as anything the station said — no stamp, no mark and no
 * **gloss**, because none of those would be true of it. What it says is the
 * rules' and this draws it, as the count beside the controls is.
 *
 * **And it can be paused and cleared** (stories 12 and 13). The two controls
 * are drawn as icons — a pause that becomes a play while the view is held,
 * and the lines going — each carrying its word as a tooltip and as a label,
 * so the word is there for a reader who is not reading the shape (issue 167).
 * What they do is the page's, handed down the way the sending is: **pause**
 * holds the view, so that nothing on screen is trimmed while a reader reads it
 * — which is what scrolling up cannot do, since at capacity the oldest lines
 * go on being dropped — and what arrives behind it is queued out of sight
 * with a count on the monitor, the cap it is dropped past said rather than
 * hidden. **Clear** empties the conversation and any queue and nothing else.
 * Neither stops the stream, the polling or the tiles: they are the view and not
 * the conversation, and a line typed at the box while the view is held goes up
 * the stream and waits behind the pause with the rest. The queue and the
 * counting are `monitor.js`'s, run rather than read; the drawing is this
 * component's.
 *
 * **And a burst of arrivals is one drawing of it** (#74). Lit batches what
 * changes within a task, and the frames a busy line arrives in are each their
 * own task, so a station talking steadily is one update per frame it sends. The
 * monitor waits for the frame the browser is going to paint instead: what
 * arrived in between is drawn once, which is as often as anybody can read it. A
 * page nobody is looking at — another tab, a window behind one — is
 * painting nothing, so it draws nothing until it is looked at again, and what
 * it draws then is the conversation as it stands.
 *
 * **The view follows the newest line while the reader is at the bottom and
 * stays where it is once they have scrolled up**, so reading back does not
 * fight the stream. Where they were is measured before the lines change,
 * because afterwards every view is at the bottom of what it was.
 *
 * **And staying where they were survives a trim** (#75). At capacity the page
 * drops the oldest lines, so the pixels that go are the ones above the view: a
 * reader holding a scroll position is holding a distance from the top of a list
 * that just got shorter, and what they were reading comes up under them by the
 * height of whatever went. So the place held across an update is a row and
 * where in the view that row sat, and the view is put back to wherever that row
 * has got to. Browsers have scroll anchoring that may do this and may not —
 * it is best-effort and off in cases of its own — and the one thing the
 * monitor promises a reader who has scrolled up (#4) does not rest on it.
 *
 * **What it works out without drawing is run rather than read** (#78). Whether
 * the reader is at the bottom, the time a line arrived and what waits behind a
 * pause are `monitor.js`'s, which is JavaScript so that a bare node can put the
 * pairs that matter through them. What is left here needs a browser — the
 * rows, the box at the foot, the controls, the rectangles a held row is
 * measured with — and a gate with no browser in it can read that and cannot
 * scroll it.
 */

import { lookTheme } from "@rails49/look";
import "@shoelace-style/shoelace/dist/components/button/button.js";
import "@shoelace-style/shoelace/dist/components/icon/icon.js";
import "@shoelace-style/shoelace/dist/components/input/input.js";
import type SlInput from "@shoelace-style/shoelace/dist/components/input/input.js";
import "@shoelace-style/shoelace/dist/components/visually-hidden/visually-hidden.js";
import { LitElement, html, nothing, type TemplateResult } from "lit";
import { repeat } from "lit/directives/repeat.js";

import { gloss } from "../decoder.js";
import {
  EMPTIED,
  type Behind,
  type Fold,
  type Line,
  type Row,
  type Shown,
  atBottom,
  folded,
  stamped,
  waiting,
} from "../monitor.js";
import { monitorStyles } from "./dccex-monitor.styles.js";

/** What marks a line this page sent, in the column the station's lines leave
 *  empty. A mark and a colour rather than a colour alone, because a reader who
 *  does not see the colour is still owed the distinction — and because the
 *  one thing this page must never be ambiguous about is which of these lines it
 *  put on the railroad. */
const SENT_MARK = "»";

/** What marks a folded row, closed and open. */
const FOLD_MARK = "▸";
const OPEN_MARK = "▾";

/** What the box says before anything is typed into it: the command an
 *  operator types most, with and without its brackets. */
const PLACEHOLDER = "s or <s>";

/** How many sent commands the box remembers, and where it keeps them. */
const RECALLED = 50;
const RECALL_KEY = "dccex.sent";

/** The commands kept from an earlier visit, or none where storage is empty,
 *  blocked or unreadable. */
function recalled(): string[] {
  try {
    return JSON.parse(localStorage.getItem(RECALL_KEY) ?? "[]") as string[];
  } catch {
    return [];
  }
}

/** Keeps a press on a step button from taking focus off the box, so an open
 *  on-screen keyboard stays open. */
function staysInBox(pressing: Event): void {
  pressing.preventDefault();
}

/** What the control that holds the view says, and what it says while it is
 *  holding. One control and not two, named for what pressing it will do, so a
 *  reader on a busy station is never working out which state they are in.
 *
 *  The word is the tooltip and the label rather than the face of the button,
 *  which is the icon below (issue 167). Both, because a tooltip is for a
 *  pointer and there is no pointer on the phone at the layout. */
const PAUSES = "pause";
const RESUMES = "resume";

/** What the control that empties the conversation says. It empties what is on
 *  screen and any queue behind it, and nothing else — the station is not
 *  spoken to and the readings are not touched. */
const EMPTIES = "clear";

/** Where the commands the box takes are listed, and what the link says. */
const REFERENCE =
  "https://github.com/rails49/CommandStation-EX/blob/HEAD/docs/commands.md";
const REFERS = "commands ↗";

/** Where a reader who has scrolled up is, kept across an update: a row, and
 *  where in the view that row sat.
 *
 *  Not a number of pixels from the top of the conversation. The oldest lines
 *  are dropped at capacity (`KEPT`, `monitor.js`), so what a trim takes is the
 *  top of that list, and a view left at the same `scrollTop` is looking at a
 *  different line afterwards. A row is not moved out from under a reader by
 *  that — it is carried up along with everything below what went — so
 *  putting the view back on the row puts the reader back on what they were
 *  reading, whether a thousand lines were dropped or none (#75).
 *
 *  The row is the newest one drawn. Lines arrive below it, so nothing arriving
 *  moves it, and it is the last row a trim could reach. */
interface Held {
  /** The row the place is measured against. */
  readonly row: Element;

  /** How far below the top of the view its top sat, in CSS pixels. Negative
   *  where the row begins above the view. */
  readonly below: number;
}

/** How far below the top of `scroller` the top of `row` sits.
 *
 *  Off the rectangles, which carry the fraction: `offsetTop` is rounded to
 *  whole pixels, and a fraction lost on every trim is a view that creeps away
 *  from the line the reader is on over an evening. */
function sits(scroller: Element, row: Element): number {
  return row.getBoundingClientRect().top - scroller.getBoundingClientRect().top;
}

/** Where the reader of `scroller` is, or `null` where there is no row to hold
 *  them by — a conversation nothing has been said in yet. */
function holding(scroller: Element): Held | null {
  const row = scroller.querySelector(".line:last-of-type");
  return row === null ? null : { row, below: sits(scroller, row) };
}

export class DccexMonitor extends LitElement {
  static override readonly styles = [lookTheme, monitorStyles];

  static override readonly properties = {
    said: { attribute: false },
    sends: { attribute: false },
    paused: { attribute: false },
    behind: { attribute: false },
    pauses: { attribute: false },
    clears: { attribute: false },
  };

  /** The conversation to draw, oldest first, as the page hands it down: the
   *  lines, and the page's own notes among them. */
  said: readonly Shown[] = [];

  /** What sends a typed command, as the page hands it down: what ↑ recalls
   *  for it, or `null` where nothing was taken.
   *
   *  A monitor nobody handed one to sends nothing, rather than reaching for a
   *  stream of its own. The box still takes typing — it is a raw monitor and
   *  the typing is not this component's to refuse — and nothing leaves the
   *  page, which is what a line drawn for it would have claimed. */
  sends: (typed: string) => string | null = () => null;

  /** Whether the view is held, as the page hands it down. */
  paused = false;

  /** What is waiting behind the pause, as the page hands it down: the count
   *  this draws is read off it and the lines in it are not this pane's to
   *  draw — they are out of sight until the reader resumes, which is what
   *  being paused means. */
  behind: Behind<Shown> = EMPTIED;

  /** What holds the view and lets it go, as the page hands it down.
   *
   *  A monitor nobody handed one to holds nothing, for the reason `sends`
   *  gives: the conversation is the page's, and a pane that queued for itself
   *  would be keeping part of it where the band and the tiles cannot see
   *  it. */
  pauses: () => void = () => {};

  /** What empties the conversation and any queue, as the page hands it
   *  down. */
  clears: () => void = () => {};

  /** The folds a reader has opened, by key. */
  #opened = new Set<number>();

  /** Whether the reader was at the bottom when the lines last changed. */
  #following = true;

  /** Where a reader who was not at the bottom was when the lines last changed.
   *  `null` where nobody has to be put back: a reader following the tail, or a
   *  conversation with no rows in it. */
  #held: Held | null = null;

  /** What was sent, oldest first. */
  #sent: string[] = recalled();

  /** Which of `#sent` the box shows. `#sent.length` is what was being typed
   *  before stepping back, kept in `#draft`. */
  #at = this.#sent.length;
  #draft = "";

  /** Whether the next update follows the newest line whatever the scroller
   *  reads, because a keyboard resized the view since it was measured. */
  #refollow = false;

  override connectedCallback(): void {
    super.connectedCallback();
    window.visualViewport?.addEventListener("resize", this.#resized);
  }

  override disconnectedCallback(): void {
    window.visualViewport?.removeEventListener("resize", this.#resized);
    super.disconnectedCallback();
  }

  override render(): TemplateResult {
    const waits = waiting(this.behind);
    return html`
      <div class="controls">
        <sl-button
          size="large"
          class="hold"
          title=${this.paused ? RESUMES : PAUSES}
          @click=${this.pauses}
        >
          <sl-icon
            name=${this.paused ? "play-fill" : "pause-fill"}
            label=${this.paused ? RESUMES : PAUSES}
          ></sl-icon>
        </sl-button>
        <sl-button
          size="large"
          class="empty"
          title=${EMPTIES}
          @click=${this.clears}
        >
          <sl-icon name="eraser" label=${EMPTIES}></sl-icon>
        </sl-button>
        ${waits === null
          ? nothing
          : html`<span class="waiting">${waits}</span>`}
        <a class="reference" href=${REFERENCE} target="_blank" rel="noopener">
          ${REFERS}
        </a>
      </div>
      <div class="lines">
        ${this.said.length === 0
          ? html`<div class="quiet">nothing said yet</div>`
          : repeat(
              folded(this.said),
              (row: Row) => row.key,
              (row: Row) => {
                if ("note" in row) {
                  return html`<div class="note">${row.note}</div>`;
                }
                return "says" in row ? this.#fold(row) : this.#line(row);
              },
            )}
      </div>
      <form class="box" @submit=${this.#send}>
        <sl-input
          size="large"
          class="typed"
          placeholder=${PLACEHOLDER}
          enterkeyhint="send"
          autocomplete="off"
          autocapitalize="off"
          autocorrect="off"
          .spellcheck=${false}
          @keydown=${this.#keys}
          @sl-focus=${this.#focused}
        >
          <sl-visually-hidden slot="label"
            >a command for the station</sl-visually-hidden
          >
        </sl-input>
        <sl-button
          size="large"
          class="step older"
          ?disabled=${this.#at === 0}
          @mousedown=${staysInBox}
          @click=${() => this.#step(-1)}
        >
          <sl-icon name="arrow-up" label="older command"></sl-icon>
        </sl-button>
        <sl-button
          size="large"
          class="step newer"
          ?disabled=${this.#at === this.#sent.length}
          @mousedown=${staysInBox}
          @click=${() => this.#step(1)}
        >
          <sl-icon name="arrow-down" label="newer command"></sl-icon>
        </sl-button>
        <sl-button size="large" class="send" type="submit" variant="primary"
          >send</sl-button
        >
      </form>
    `;
  }

  /** A line, stamped, marked if this page sent it, and glossed if the station
   *  said it and the decoder knows it. */
  #line(said: Line): TemplateResult {
    const read = said.sent ? null : gloss(said.line);
    return html`
      <div
        class=${said.sent ? "line sent" : "line"}
        @click=${said.sent ? () => this.#recall(said.line) : nothing}
      >
        <time datetime=${said.at.toISOString()}>${stamped(said.at)}</time>
        <span class="mark">${said.sent ? SENT_MARK : nothing}</span>
        <span class="said">${said.line}</span>
        ${read === null ? nothing : html`<span class="gloss">${read}</span>`}
      </div>
    `;
  }

  /** Folded lines, as one row stamped with its first line. Clicked, the lines
   *  it holds are drawn below it; clicked again, they fold. */
  #fold(fold: Fold): TemplateResult {
    const open = this.#opened.has(fold.key);
    const first = fold.lines[0];
    return html`
      <div class="fold">
        <!-- // own control: a folded row of lines, pressed to open or fold -->
        <div role="button"
          class="line folded"
          aria-expanded=${open ? "true" : "false"}
          @click=${() => this.#unfold(fold.key)}
        >
          <time datetime=${first?.at.toISOString() ?? nothing}>
            ${first === undefined ? nothing : stamped(first.at)}
          </time>
          <span class="mark">${open ? OPEN_MARK : FOLD_MARK}</span>
          <span class="says">${fold.says}</span>
        </div>
        ${open ? fold.lines.map((line) => this.#line(line)) : nothing}
      </div>
    `;
  }

  /** Show the lines a fold holds, or fold them again. */
  #unfold(key: number): void {
    if (!this.#opened.delete(key)) {
      this.#opened.add(key);
    }
    this.requestUpdate();
  }

  /** Wait for the next animation frame, and draw once for everything that
   *  arrived before it.
   *
   * A line arrives in a frame of its own and Lit schedules an update per task,
   * so a busy station is a drawing per frame the station sent; a reader sees
   * the one the browser paints. Waiting for that paint coalesces the burst
   * into it, and every line that arrived in the meantime is in the one
   * drawing — none of them is dropped, because what is drawn is the
   * conversation the page holds and not the frame that woke it.
   *
   * Where the reader is is still measured before the lines change: the
   * measuring is `willUpdate`'s and the update is what this defers.
   */
  protected override async scheduleUpdate(): Promise<void> {
    await new Promise((painted) => requestAnimationFrame(painted));
    await super.scheduleUpdate();
  }

  /** Where the reader is, read before the lines change.
   *
   * Afterwards is too late: once a line has been appended, a reader who was at
   * the bottom and a reader who had scrolled up are the same distance from the
   * end of a longer page, and the scrolled-up one is who the rule is for.
   *
   * Two readings, because a reader is doing one of two things. One at the
   * bottom is following the tail and is put back on the tail. One who has
   * scrolled up is on a row, and it is the row that is remembered rather than
   * the position, because the position is what a trim takes away (`Held`).
   */
  override willUpdate(): void {
    const scroller = this.#scroller();
    this.#following = this.#refollow || scroller === null || atBottom(scroller);
    this.#refollow = false;
    this.#held =
      scroller === null || this.#following ? null : holding(scroller);
  }

  /** Put the view back where the reading was: on the newest line for a reader
   *  who was at the bottom, on their own row for one who had scrolled up.
   *
   * The view is set in one place, so there is one answer to where it goes.
   */
  override updated(): void {
    const scroller = this.#scroller();
    if (scroller === null) {
      return;
    }
    const where = this.#following
      ? scroller.scrollHeight
      : this.#back(scroller);
    if (where !== null) {
      scroller.scrollTop = where;
    }
  }

  /** Where the view has to be for the held row to be where the reader had it.
   *
   * The correction is what that row moved by, which is the height of whatever
   * the page trimmed off the front of the conversation — measured rather than
   * counted, so it is right for rows of any height and is exactly zero on an
   * update that only appended, where nothing above the view changed. It is
   * arithmetic on the scroll position as it stands, and the browser is told to
   * do none of its own (`overflow-anchor`, `dccex-monitor.styles.ts`): scroll
   * anchoring is best-effort and off in cases of its own, and the criterion
   * that the view does not move under a reader who has scrolled up cannot rest
   * on it (#75, #4).
   *
   * `null` where there is nobody to put back: no row was held, or the row that
   * was held is gone — one update that dropped the whole conversation, after
   * which there is nothing left of what they were looking at to hold them to.
   */
  #back(scroller: HTMLElement): number | null {
    const held = this.#held;
    if (held === null || !held.row.isConnected) {
      return null;
    }
    return scroller.scrollTop + sits(scroller, held.row) - held.below;
  }

  /** Send what is in the box, and clear it once something went.
   *
   * The box is emptied for what `sends` handed back, which is what left the
   * page: a command that was not sent — nothing typed, or no stream open to
   * send it on — leaves the typing where it is and draws no line, because a
   * line claiming the station was asked something it was never asked is the
   * observation nobody made (ADR-0009 d.2). The line for what did go is the
   * page's to keep, and it comes back down as one of `said`.
   */
  #send(sending: Event): void {
    sending.preventDefault();
    const box = this.#box();
    if (box === null) {
      return;
    }
    const sent = this.sends(box.value);
    if (sent === null) {
      return;
    }
    box.value = "";
    if (this.#sent.at(-1) !== sent) {
      this.#sent = [...this.#sent, sent].slice(-RECALLED);
      try {
        localStorage.setItem(RECALL_KEY, JSON.stringify(this.#sent));
      } catch {
        // Not kept past this visit.
      }
    }
    this.#at = this.#sent.length;
    this.#draft = "";
    this.requestUpdate();
  }

  /** ↑ and ↓ in the box step through what was sent. */
  #keys(pressed: KeyboardEvent): void {
    const by =
      pressed.key === "ArrowUp" ? -1 : pressed.key === "ArrowDown" ? 1 : 0;
    if (by !== 0) {
      pressed.preventDefault();
      this.#step(by);
    }
  }

  /** Show the command `by` steps from the one in the box. Leaving the end
   *  keeps what was being typed; coming back to it restores that. */
  #step(by: number): void {
    const box = this.#box();
    const to = this.#at + by;
    if (box === null || to < 0 || to > this.#sent.length) {
      return;
    }
    if (this.#at === this.#sent.length) {
      this.#draft = box.value;
    }
    this.#at = to;
    box.value = this.#sent[to] ?? this.#draft;
    this.requestUpdate();
  }

  /** Put a sent line in the box, to edit or send again. */
  #recall(line: string): void {
    const box = this.#box();
    if (box === null) {
      return;
    }
    box.value = line;
    this.#at = this.#sent.length;
    this.#draft = "";
    box.focus();
    this.requestUpdate();
  }

  /** Where the reader is as the box takes focus, which is before an
   *  on-screen keyboard opens. */
  #focused(): void {
    const scroller = this.#scroller();
    this.#following = scroller === null || atBottom(scroller);
  }

  /** The on-screen keyboard opened or closed. A reader who was at the bottom
   *  when the box took focus is put back on the newest line; one who had
   *  scrolled up is left where they are (#4). */
  readonly #resized = (): void => {
    if (this.#following && this.shadowRoot?.activeElement === this.#box()) {
      this.#refollow = true;
      this.requestUpdate();
    }
  };

  #scroller(): HTMLElement | null {
    return this.renderRoot.querySelector<HTMLElement>(".lines");
  }

  /** The box at the foot. What is being typed lives in the element and not in
   *  a property of this component: a monitor that held every keystroke as
   *  state would redraw two thousand lines on each one, and nothing above the
   *  box is about what has not been sent yet. */
  #box(): SlInput | null {
    return this.renderRoot.querySelector<SlInput>(".typed");
  }
}

customElements.define("dccex-monitor", DccexMonitor);

declare global {
  interface HTMLElementTagNameMap {
    "dccex-monitor": DccexMonitor;
  }
}

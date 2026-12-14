// @vitest-environment happy-dom

/**
 * A locomotive's CV section in the car editor (ui/STOCK.md, #1614): one CV
 * read or written by number, on the programming track or the main.
 *
 * A DOM test because a request leaves the stock view as an event, the app
 * publishes it on the session, and its answer comes back off the bus.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import "../src/ui/tc-app.js";
import type { TcApp } from "../src/ui/tc-app.js";
import type { TcCv } from "../src/ui/tc-cv.js";
import type { TcDecoder } from "../src/ui/tc-decoder.js";
import { mounted, serving, settled, stocking, tabbed, type Answers } from "./support/shell.js";
import {
  brokering,
  DERIVES,
  loads,
  said,
  stored,
  unbrokered,
  written,
} from "./support/session.js";

const CV_WANTED = "tc49/layout/cv_wanted";
const CV_ANSWERED = "tc49/layout/cv_answered";
const ID = /^[0-9a-f]{8}-[1-9][0-9]*$/;

let store: Answers;

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
  brokering();
  store = serving({
    drawings: ["toy"],
    read: stored,
    review: () => Promise.resolve(DERIVES),
    rosterOf: () => ({}),
    catalogue: {
      re460: {
        model: "re460",
        name: "Re 460",
        kind: "locomotive",
        length: 189,
        decoder: true,
      },
      coach: { model: "coach", name: "EW IV B", kind: "passenger", length: 300 },
    },
    documentOf: () => ({
      roster: "toy",
      cars: {
        "Re 460 001": { model: "re460", addr: "460" },
        "Re 460 002": { model: "re460" },
        "Re 460 003": { model: "re460", addr: "461" },
        "EW IV B 1": { model: "coach" },
      },
      trains: {},
    }),
  });
});

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
  unbrokered();
});

/** The app with the toy railroad loaded, showing the car editor of the
 *  Re 460 at address 460. */
async function opened(): Promise<TcApp> {
  const shell = await mounted("stock");
  await loads(shell, "toy");
  await chosen(shell, "Re 460 001");
  return shell;
}

/** One car chosen in the Cars list, by the name its card shows. */
async function chosen(shell: TcApp, car: string): Promise<void> {
  const root = stocking(shell).renderRoot;
  await tabbed(shell, root.querySelector('sl-tab[panel="cars"]')!);
  const cards = [...root.querySelectorAll<HTMLElement>("button.card.car")];
  cards.find((one) => one.querySelector(".name")!.textContent!.trim() === car)!.click();
  await settled(shell);
}

/** The car editor's CV section, in its decoder section, `null` where it
 *  shows none. */
function section(shell: TcApp): TcCv | null {
  const decoder = stocking(shell).renderRoot.querySelector<TcDecoder>("tc-decoder");
  return decoder?.renderRoot.querySelector("tc-cv") ?? null;
}

/** One part of the CV section. */
function part<T extends Element>(shell: TcApp, selector: string): T | null {
  return section(shell)!.renderRoot.querySelector<T>(selector);
}

/** The words of one part of the CV section, `null` where it shows none. */
function text(shell: TcApp, selector: string): string | null {
  return part(shell, selector)?.textContent!.trim() ?? null;
}

/** A field set as a person sets it. */
async function typed(shell: TcApp, selector: string, value: string): Promise<void> {
  const field = part<HTMLInputElement | HTMLSelectElement>(shell, selector)!;
  field.value = value;
  field.dispatchEvent(new Event("sl-change"));
  await settled(shell);
}

async function pressed(shell: TcApp, button: "read" | "write"): Promise<void> {
  part<HTMLButtonElement>(shell, `sl-button.${button}`)!.click();
  await settled(shell);
}

/** The CV requests the page has published, their payloads. */
function requests(): Record<string, unknown>[] {
  return (written() as { topic: string; payload: Record<string, unknown> }[])
    .filter(({ topic }) => topic === CV_WANTED)
    .map(({ payload }) => payload);
}

/** The id of the last request published. */
function lastId(): string {
  return requests().at(-1)!["id"] as string;
}

/** Whether each button is disabled, Read first. */
function disabled(shell: TcApp): [boolean, boolean] {
  return [
    part<HTMLButtonElement>(shell, "sl-button.read")!.disabled,
    part<HTMLButtonElement>(shell, "sl-button.write")!.disabled,
  ];
}

/** The line under the buttons: its class and its words, `null` for none. */
function line(shell: TcApp): [string, string] | null {
  for (const kind of ["waiting", "answer", "trouble"]) {
    const words = text(shell, `p.${kind}`);
    if (words !== null) return [kind, words];
  }
  return null;
}

describe("the CV section", () => {
  it("stands in the car editor of a locomotive with an address, and no other", async () => {
    const shell = await opened();
    expect(section(shell)).not.toBeNull();
    expect(section(shell)!.addr).toBe("460");

    await chosen(shell, "Re 460 002");
    expect(section(shell)).toBeNull();

    await chosen(shell, "EW IV B 1");
    expect(section(shell)).toBeNull();
  });

  it("reads a CV on the programming track", async () => {
    const shell = await opened();
    await typed(shell, "sl-input.cv", "8");
    await pressed(shell, "read");

    expect(requests()).toEqual([{ id: expect.stringMatching(ID), track: "programming", cv: 8 }]);
    expect(disabled(shell)).toEqual([true, true]);
    expect(line(shell)).toEqual(["waiting", "Reading CV 8 on the programming track…"]);

    await said(shell, CV_ANSWERED, { id: lastId(), cv: 8, value: 151 });
    expect(line(shell)).toEqual(["answer", "CV 8 is 151."]);
    expect(disabled(shell)).toEqual([false, false]);
  });

  it("writes a CV on the programming track", async () => {
    const shell = await opened();
    await typed(shell, "sl-input.cv", "5");
    await typed(shell, "sl-input.value", "84");
    await pressed(shell, "write");

    expect(requests()).toEqual([
      { id: expect.stringMatching(ID), track: "programming", cv: 5, value: 84 },
    ]);
    await said(shell, CV_ANSWERED, { id: lastId(), cv: 5, value: 84 });
    expect(line(shell)).toEqual(["answer", "CV 5 is 84. The decoder confirmed the write."]);
  });

  it("writes a CV on the main, and reads none there", async () => {
    const shell = await opened();
    await typed(shell, "sl-select.track", "main");
    expect(disabled(shell)).toEqual([true, false]);
    expect(text(shell, ".why")).toBe("Read works on the programming track only.");

    await typed(shell, "sl-input.cv", "5");
    await typed(shell, "sl-input.value", "84");
    await pressed(shell, "write");
    expect(requests()).toEqual([
      { id: expect.stringMatching(ID), track: "main", addr: "460", cv: 5, value: 84 },
    ]);
    expect(line(shell)).toEqual(["waiting", "Sending 84 to CV 5 at address 460…"]);

    await said(shell, CV_ANSWERED, { id: lastId(), cv: 5, value: 84 });
    expect(line(shell)).toEqual([
      "answer",
      "Sent 84 to CV 5 at address 460. A decoder on the main does not confirm a write.",
    ]);
  });

  it("says why a write failed", async () => {
    const shell = await opened();
    await typed(shell, "sl-select.track", "main");
    await typed(shell, "sl-input.cv", "5");
    await typed(shell, "sl-input.value", "84");
    await pressed(shell, "write");

    await said(shell, CV_ANSWERED, { id: lastId(), cv: 5, failed: "track power is not on" });
    expect(line(shell)).toEqual(["trouble", "Writing 84 to CV 5 failed: track power is not on"]);
  });

  it("ignores an answer to another request", async () => {
    const shell = await opened();
    await typed(shell, "sl-input.cv", "8");
    await pressed(shell, "read");

    await said(shell, CV_ANSWERED, { id: "00000000-1", cv: 8, value: 151 });
    expect(line(shell)).toEqual(["waiting", "Reading CV 8 on the programming track…"]);
    expect(disabled(shell)).toEqual([true, true]);
  });

  it("counts a request with no answer within 15 s failed, and ignores a late answer", async () => {
    const shell = await opened();
    await typed(shell, "sl-input.cv", "8");
    await pressed(shell, "read");
    const id = lastId();

    vi.advanceTimersByTime(14_999);
    await settled(shell);
    expect(line(shell)).toEqual(["waiting", "Reading CV 8 on the programming track…"]);

    vi.advanceTimersByTime(1);
    await settled(shell);
    expect(line(shell)).toEqual(["trouble", "Reading CV 8 failed: no answer within 15 s"]);
    expect(disabled(shell)).toEqual([false, false]);

    await said(shell, CV_ANSWERED, { id, cv: 8, value: 151 });
    expect(line(shell)).toEqual(["trouble", "Reading CV 8 failed: no answer within 15 s"]);
  });

  it.each(["0", "1025", "5.5", ""])("refuses CV %j and sends nothing", async (cv) => {
    const shell = await opened();
    await typed(shell, "sl-input.cv", cv);
    await pressed(shell, "read");
    expect(line(shell)).toEqual(["trouble", "A CV number is a whole number from 1 to 1024."]);
    expect(requests()).toEqual([]);
  });

  it.each(["256", "-1", ""])("refuses value %j on a write and sends nothing", async (value) => {
    const shell = await opened();
    await typed(shell, "sl-input.cv", "5");
    await typed(shell, "sl-input.value", value);
    await pressed(shell, "write");
    expect(line(shell)).toEqual(["trouble", "A value is a whole number from 0 to 255."]);
    expect(requests()).toEqual([]);
  });

  it("reads whatever the value field holds", async () => {
    const shell = await opened();
    await typed(shell, "sl-input.cv", "8");
    await typed(shell, "sl-input.value", "999");
    await pressed(shell, "read");
    expect(requests()).toEqual([{ id: expect.stringMatching(ID), track: "programming", cv: 8 }]);
  });

  it("empties when another car is chosen", async () => {
    const shell = await opened();
    await typed(shell, "sl-input.cv", "8");
    await typed(shell, "sl-input.value", "84");
    await pressed(shell, "read");
    const id = lastId();

    await chosen(shell, "Re 460 003");
    expect(section(shell)!.addr).toBe("461");
    expect(part<HTMLInputElement>(shell, "sl-input.cv")!.value).toBe("");
    expect(part<HTMLInputElement>(shell, "sl-input.value")!.value).toBe("");
    expect(part<HTMLSelectElement>(shell, "sl-select.track")!.value).toBe("programming");
    expect(line(shell)).toBeNull();
    expect(disabled(shell)).toEqual([false, false]);

    await said(shell, CV_ANSWERED, { id, cv: 8, value: 151 });
    expect(line(shell)).toBeNull();
  });
});

/** A write the decoder's make lists under `never` (rails49/.github#116). */
describe("a write the make refuses", () => {
  const ESU = "esu-lokpilot-5-micro-dcc";
  const MAKES = {
    makes: [
      {
        make: ESU,
        name: "ESU LokPilot 5 micro DCC",
        never: [{ cv: 8 }, { cv: 54, value: 0 }],
      },
    ],
  };

  /** The app with a set record of `make` at 460, and the makes row said. */
  async function made(make?: string): Promise<TcApp> {
    store.decoders = {
      "460": {
        addr: "460",
        ...(make === undefined ? {} : { make }),
        cvs: { "5": 84 },
        set_at: "2026-12-01T19:02:11Z",
        measurements: [],
      },
    };
    const shell = await opened();
    await said(shell, "tc49/curves/state/makes", MAKES);
    return shell;
  }

  async function wrote(shell: TcApp, cv: string, value: string): Promise<void> {
    await typed(shell, "sl-input.cv", cv);
    await typed(shell, "sl-input.value", value);
    await pressed(shell, "write");
  }

  it("is not sent on either track", async () => {
    const shell = await made(ESU);
    await wrote(shell, "8", "3");
    expect(line(shell)).toEqual([
      "trouble",
      "Not sent: ESU LokPilot 5 micro DCC refuses any write of CV 8.",
    ]);
    await typed(shell, "sl-select.track", "main");
    await wrote(shell, "8", "3");
    expect(line(shell)).toEqual([
      "trouble",
      "Not sent: ESU LokPilot 5 micro DCC refuses any write of CV 8.",
    ]);
    expect(requests()).toEqual([]);
  });

  it("is the one value listed, and another value is sent", async () => {
    const shell = await made(ESU);
    await wrote(shell, "54", "0");
    expect(line(shell)).toEqual([
      "trouble",
      "Not sent: ESU LokPilot 5 micro DCC refuses the value 0 in CV 54.",
    ]);
    expect(requests()).toEqual([]);

    await wrote(shell, "54", "1");
    expect(requests()).toEqual([
      { id: expect.stringMatching(ID), track: "programming", cv: 54, value: 1 },
    ]);
  });

  it("leaves a read of that CV alone", async () => {
    const shell = await made(ESU);
    await typed(shell, "sl-input.cv", "8");
    await pressed(shell, "read");
    expect(requests()).toEqual([{ id: expect.stringMatching(ID), track: "programming", cv: 8 }]);
  });

  it("is sent with no makes row", async () => {
    store.decoders = {
      "460": { addr: "460", make: ESU, cvs: { "5": 84 }, set_at: "x", measurements: [] },
    };
    const shell = await opened();
    await wrote(shell, "8", "3");
    expect(requests()).toEqual([
      { id: expect.stringMatching(ID), track: "programming", cv: 8, value: 3 },
    ]);
  });

  it("is sent for a record with no make", async () => {
    const shell = await made();
    await wrote(shell, "8", "3");
    expect(requests()).toEqual([
      { id: expect.stringMatching(ID), track: "programming", cv: 8, value: 3 },
    ]);
  });
});

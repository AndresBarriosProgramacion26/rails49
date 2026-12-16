// @vitest-environment happy-dom

/**
 * A locomotive's CV section in the car editor (ui/STOCK.md, #1614): one CV
 * read or written by number, on the programming track or the main.
 *
 * A DOM test because a request leaves the section as a `cv-wanted` event and
 * its answer comes back in the decoder's status. The decoder section is
 * mounted alone with a status (#1777); the request reaching the bus and its
 * answer coming back off it are `decoder-wires.test.ts`'s.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import "../src/ui/tc-decoder.js";
import { cvAnswer, type CvRequest } from "../src/model/cv.js";
import { listedMakes } from "../src/model/decoder-setup.js";
import type { TcCv } from "../src/ui/tc-cv.js";
import type { TcDecoder } from "../src/ui/tc-decoder.js";
import { handed, mountedDecoder, readdressed } from "./support/decoder.js";
import { serving, settled, type Answers } from "./support/shell.js";

const ID = /^[0-9a-f]{8}-[1-9][0-9]*$/;

let store: Answers;
/** The requests the section sent up. */
let sent: CvRequest[] = [];

const request = (event: Event): void => {
  sent.push((event as CustomEvent<CvRequest>).detail);
};

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
  store = serving();
  sent = [];
  document.body.addEventListener("cv-wanted", request);
});

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
  document.body.removeEventListener("cv-wanted", request);
  document.body.replaceChildren();
});

/** The decoder section of the Re 460 at address 460. */
function opened(): Promise<TcDecoder> {
  return mountedDecoder("460");
}

/** The section's CV part. */
function section(decoder: TcDecoder): TcCv {
  return decoder.renderRoot.querySelector("tc-cv")!;
}

/** One part of the CV section. */
function part<T extends Element>(decoder: TcDecoder, selector: string): T | null {
  return section(decoder).renderRoot.querySelector<T>(selector);
}

/** The words of one part of the CV section, `null` where it shows none. */
function text(decoder: TcDecoder, selector: string): string | null {
  return part(decoder, selector)?.textContent!.trim() ?? null;
}

/** A field set as a person sets it. */
async function typed(decoder: TcDecoder, selector: string, value: string): Promise<void> {
  const field = part<HTMLInputElement | HTMLSelectElement>(decoder, selector)!;
  field.value = value;
  field.dispatchEvent(new Event("sl-change"));
  await settled(decoder);
}

async function pressed(decoder: TcDecoder, button: "read" | "write"): Promise<void> {
  part<HTMLButtonElement>(decoder, `sl-button.${button}`)!.click();
  await settled(decoder);
}

/** The CV requests the section has sent up. */
function requests(): CvRequest[] {
  return sent;
}

/** The id of the last request sent. */
function lastId(): string {
  return sent.at(-1)!.id;
}

/** A `cv_answered` payload read, and handed down in the decoder's status. */
async function answered(decoder: TcDecoder, payload: Record<string, unknown>): Promise<void> {
  await handed(decoder, { cvAnswer: cvAnswer({ event: "cv_answered", ...payload }) });
}

/** Whether each button is disabled, Read first. */
function disabled(decoder: TcDecoder): [boolean, boolean] {
  return [
    part<HTMLButtonElement>(decoder, "sl-button.read")!.disabled,
    part<HTMLButtonElement>(decoder, "sl-button.write")!.disabled,
  ];
}

/** The line under the buttons: its class and its words, `null` for none. */
function line(decoder: TcDecoder): [string, string] | null {
  for (const kind of ["waiting", "answer", "trouble"]) {
    const words = text(decoder, `p.${kind}`);
    if (words !== null) return [kind, words];
  }
  return null;
}

describe("the CV section", () => {
  it("reads a CV on the programming track", async () => {
    const decoder = await opened();
    await typed(decoder, "sl-input.cv", "8");
    await pressed(decoder, "read");

    expect(requests()).toEqual([{ id: expect.stringMatching(ID), track: "programming", cv: 8 }]);
    expect(disabled(decoder)).toEqual([true, true]);
    expect(line(decoder)).toEqual(["waiting", "Reading CV 8 on the programming track…"]);

    await answered(decoder, { id: lastId(), cv: 8, value: 151 });
    expect(line(decoder)).toEqual(["answer", "CV 8 is 151."]);
    expect(disabled(decoder)).toEqual([false, false]);
  });

  it("writes a CV on the programming track", async () => {
    const decoder = await opened();
    await typed(decoder, "sl-input.cv", "5");
    await typed(decoder, "sl-input.value", "84");
    await pressed(decoder, "write");

    expect(requests()).toEqual([
      { id: expect.stringMatching(ID), track: "programming", cv: 5, value: 84 },
    ]);
    await answered(decoder, { id: lastId(), cv: 5, value: 84 });
    expect(line(decoder)).toEqual(["answer", "CV 5 is 84. The decoder confirmed the write."]);
  });

  it("writes a CV on the main, and reads none there", async () => {
    const decoder = await opened();
    await typed(decoder, "sl-select.track", "main");
    expect(disabled(decoder)).toEqual([true, false]);
    expect(text(decoder, ".why")).toBe("Read works on the programming track only.");

    await typed(decoder, "sl-input.cv", "5");
    await typed(decoder, "sl-input.value", "84");
    await pressed(decoder, "write");
    expect(requests()).toEqual([
      { id: expect.stringMatching(ID), track: "main", addr: "460", cv: 5, value: 84 },
    ]);
    expect(line(decoder)).toEqual(["waiting", "Sending 84 to CV 5 at address 460…"]);

    await answered(decoder, { id: lastId(), cv: 5, value: 84 });
    expect(line(decoder)).toEqual([
      "answer",
      "Sent 84 to CV 5 at address 460. A decoder on the main does not confirm a write.",
    ]);
  });

  it("says why a write failed", async () => {
    const decoder = await opened();
    await typed(decoder, "sl-select.track", "main");
    await typed(decoder, "sl-input.cv", "5");
    await typed(decoder, "sl-input.value", "84");
    await pressed(decoder, "write");

    await answered(decoder, { id: lastId(), cv: 5, failed: "track power is not on" });
    expect(line(decoder)).toEqual(["trouble", "Writing 84 to CV 5 failed: track power is not on"]);
  });

  it("ignores an answer to another request", async () => {
    const decoder = await opened();
    await typed(decoder, "sl-input.cv", "8");
    await pressed(decoder, "read");

    await answered(decoder, { id: "00000000-1", cv: 8, value: 151 });
    expect(line(decoder)).toEqual(["waiting", "Reading CV 8 on the programming track…"]);
    expect(disabled(decoder)).toEqual([true, true]);
  });

  it("counts a request with no answer within 15 s failed, and ignores a late answer", async () => {
    const decoder = await opened();
    await typed(decoder, "sl-input.cv", "8");
    await pressed(decoder, "read");
    const id = lastId();

    vi.advanceTimersByTime(14_999);
    await settled(decoder);
    expect(line(decoder)).toEqual(["waiting", "Reading CV 8 on the programming track…"]);

    vi.advanceTimersByTime(1);
    await settled(decoder);
    expect(line(decoder)).toEqual(["trouble", "Reading CV 8 failed: no answer within 15 s"]);
    expect(disabled(decoder)).toEqual([false, false]);

    await answered(decoder, { id, cv: 8, value: 151 });
    expect(line(decoder)).toEqual(["trouble", "Reading CV 8 failed: no answer within 15 s"]);
  });

  it.each(["0", "1025", "5.5", ""])("refuses CV %j and sends nothing", async (cv) => {
    const decoder = await opened();
    await typed(decoder, "sl-input.cv", cv);
    await pressed(decoder, "read");
    expect(line(decoder)).toEqual(["trouble", "A CV number is a whole number from 1 to 1024."]);
    expect(requests()).toEqual([]);
  });

  it.each(["256", "-1", ""])("refuses value %j on a write and sends nothing", async (value) => {
    const decoder = await opened();
    await typed(decoder, "sl-input.cv", "5");
    await typed(decoder, "sl-input.value", value);
    await pressed(decoder, "write");
    expect(line(decoder)).toEqual(["trouble", "A value is a whole number from 0 to 255."]);
    expect(requests()).toEqual([]);
  });

  it("reads whatever the value field holds", async () => {
    const decoder = await opened();
    await typed(decoder, "sl-input.cv", "8");
    await typed(decoder, "sl-input.value", "999");
    await pressed(decoder, "read");
    expect(requests()).toEqual([{ id: expect.stringMatching(ID), track: "programming", cv: 8 }]);
  });

  it("empties when another car is chosen", async () => {
    const decoder = await opened();
    await typed(decoder, "sl-input.cv", "8");
    await typed(decoder, "sl-input.value", "84");
    await pressed(decoder, "read");
    const id = lastId();

    await readdressed(decoder, "461");
    expect(section(decoder).addr).toBe("461");
    expect(part<HTMLInputElement>(decoder, "sl-input.cv")!.value).toBe("");
    expect(part<HTMLInputElement>(decoder, "sl-input.value")!.value).toBe("");
    expect(part<HTMLSelectElement>(decoder, "sl-select.track")!.value).toBe("programming");
    expect(line(decoder)).toBeNull();
    expect(disabled(decoder)).toEqual([false, false]);

    await answered(decoder, { id, cv: 8, value: 151 });
    expect(line(decoder)).toBeNull();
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

  /** The section with a set record of `make` at 460, and the makes row's
   *  list in its status. */
  async function made(make?: string): Promise<TcDecoder> {
    store.decoders = {
      "460": {
        addr: "460",
        ...(make === undefined ? {} : { make }),
        cvs: { "5": 84 },
        set_at: "2026-12-01T19:02:11Z",
        measurements: [],
      },
    };
    return mountedDecoder("460", { makes: listedMakes({ event: "makes", ...MAKES }) });
  }

  async function wrote(decoder: TcDecoder, cv: string, value: string): Promise<void> {
    await typed(decoder, "sl-input.cv", cv);
    await typed(decoder, "sl-input.value", value);
    await pressed(decoder, "write");
  }

  it("is not sent on either track", async () => {
    const decoder = await made(ESU);
    await wrote(decoder, "8", "3");
    expect(line(decoder)).toEqual([
      "trouble",
      "Not sent: ESU LokPilot 5 micro DCC refuses any write of CV 8.",
    ]);
    await typed(decoder, "sl-select.track", "main");
    await wrote(decoder, "8", "3");
    expect(line(decoder)).toEqual([
      "trouble",
      "Not sent: ESU LokPilot 5 micro DCC refuses any write of CV 8.",
    ]);
    expect(requests()).toEqual([]);
  });

  it("is the one value listed, and another value is sent", async () => {
    const decoder = await made(ESU);
    await wrote(decoder, "54", "0");
    expect(line(decoder)).toEqual([
      "trouble",
      "Not sent: ESU LokPilot 5 micro DCC refuses the value 0 in CV 54.",
    ]);
    expect(requests()).toEqual([]);

    await wrote(decoder, "54", "1");
    expect(requests()).toEqual([
      { id: expect.stringMatching(ID), track: "programming", cv: 54, value: 1 },
    ]);
  });

  it("leaves a read of that CV alone", async () => {
    const decoder = await made(ESU);
    await typed(decoder, "sl-input.cv", "8");
    await pressed(decoder, "read");
    expect(requests()).toEqual([{ id: expect.stringMatching(ID), track: "programming", cv: 8 }]);
  });

  it("is sent with no makes row", async () => {
    store.decoders = {
      "460": { addr: "460", make: ESU, cvs: { "5": 84 }, set_at: "x", measurements: [] },
    };
    const decoder = await opened();
    await wrote(decoder, "8", "3");
    expect(requests()).toEqual([
      { id: expect.stringMatching(ID), track: "programming", cv: 8, value: 3 },
    ]);
  });

  it("is sent for a record with no make", async () => {
    const decoder = await made();
    await wrote(decoder, "8", "3");
    expect(requests()).toEqual([
      { id: expect.stringMatching(ID), track: "programming", cv: 8, value: 3 },
    ]);
  });
});

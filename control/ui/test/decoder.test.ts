// @vitest-environment happy-dom

/**
 * A locomotive's Decoder section (ui/STOCK.md, #1481, #1537, #1638): the
 * record read, and up to which speed it is measured and from how many passes
 * in the Top speed part's numbers.
 *
 * A DOM test because it crosses the store's decoder route. The section is
 * mounted alone with a decoder's status (#1777); where the stock view puts
 * it, and the status the session hands down, are `decoder-wires.test.ts`'s.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import "../src/ui/tc-decoder.js";
import type { DecoderDoc } from "../src/model/store.js";
import type { TcDecoder } from "../src/ui/tc-decoder.js";
import type { TcDecoderSetup } from "../src/ui/tc-decoder-setup.js";
import { handed, mountedDecoder, readdressed } from "./support/decoder.js";
import { serving, settled, type Answers } from "./support/shell.js";

let store: Answers;

beforeEach(() => {
  store = serving();
});

afterEach(() => {
  vi.restoreAllMocks();
  document.body.replaceChildren();
});

/** 120 km/h in N as mm/s, as `tc49.lib.settings.mm_per_s` gives it. */
const TOP_120 = 208.33333333333334;

/** A record with `count` measurements, whose fields the page does not read. */
function measured(count: number): DecoderDoc {
  return {
    addr: "460",
    measurements: Array.from({ length: count }, () => ({})),
  };
}

/** The Top speed part's numbers, `null` while the part is not shown. */
function numbers(decoder: TcDecoder): string | null {
  const part = decoder.renderRoot.querySelector<TcDecoderSetup>("tc-decoder-setup");
  return part?.renderRoot.querySelector(".numbers")!.textContent!.trim() ?? null;
}

/** What the section says went wrong, `null` for nothing. */
function trouble(decoder: TcDecoder): string | null {
  return decoder.renderRoot.querySelector(".trouble")?.textContent!.trim() ?? null;
}

describe("the decoder section", () => {
  it("says not measured yet where the record has no measurement", async () => {
    store.decoders = { "460": measured(0) };
    const decoder = await mountedDecoder(
      "460",
      { top: TOP_120, measured: 100, count: 0 },
      { scale: "N" },
    );

    expect(numbers(decoder)).toBe("Not measured yet. Maximum speed 60 km/h.");
  });

  it("says not measured yet where the store has no record", async () => {
    const decoder = await mountedDecoder("460", {}, { scale: "N" });

    expect(numbers(decoder)).toBe("Not measured yet. Maximum speed 60 km/h.");
  });

  it("says not measured yet where the row has no highest speed measured", async () => {
    store.decoders = { "460": measured(34) };
    const decoder = await mountedDecoder("460", { top: TOP_120, count: 34 }, { scale: "N" });

    expect(numbers(decoder)).toBe("Not measured yet. Maximum speed 60 km/h.");
  });

  it("says not measured yet with no settings row", async () => {
    store.decoders = { "460": measured(34) };
    const decoder = await mountedDecoder("460", { top: 434, measured: TOP_120, count: 34 });

    expect(numbers(decoder)).toBe("Not measured yet. Maximum speed 60 km/h.");
  });

  it("says up to the highest speed measured and 1 pass", async () => {
    store.decoders = { "460": measured(1) };
    const decoder = await mountedDecoder(
      "460",
      { top: 434, measured: TOP_120, count: 1 },
      { scale: "N" },
    );

    expect(numbers(decoder)).toBe("Up to 120 km/h measured, 1 pass. Maximum speed 60 km/h.");
  });

  it("says up to the highest speed measured and the record's count of passes", async () => {
    store.decoders = { "460": measured(34) };
    const decoder = await mountedDecoder(
      "460",
      { top: 434, measured: TOP_120, count: 34 },
      { scale: "N" },
    );

    expect(numbers(decoder)).toBe("Up to 120 km/h measured, 34 passes. Maximum speed 60 km/h.");
  });

  /** 208.3 mm/s in N is 119.98 km/h: the throttle's lever says 119. */
  it("rounds the highest speed measured down as the throttle's lever does", async () => {
    store.decoders = { "460": measured(2) };
    const decoder = await mountedDecoder(
      "460",
      { top: 434, measured: 208.3, count: 2 },
      { scale: "N" },
    );

    expect(numbers(decoder)).toBe("Up to 119 km/h measured, 2 passes. Maximum speed 60 km/h.");
  });
});

describe("reading the record", () => {
  it("reads it again when the count of record writes changes", async () => {
    store.decoders = { "460": measured(34) };
    const decoder = await mountedDecoder(
      "460",
      { top: 434, measured: TOP_120, writes: 1 },
      { scale: "N" },
    );
    expect(numbers(decoder)).toBe("Up to 120 km/h measured, 34 passes. Maximum speed 60 km/h.");

    store.decoders = { "460": measured(35) };
    await handed(decoder, { top: 400, measured: 200, writes: 2 });

    expect(numbers(decoder)).toBe("Up to 115 km/h measured, 35 passes. Maximum speed 60 km/h.");
  });

  it("does not read it again for a status whose count of record writes is the same", async () => {
    store.decoders = { "460": measured(34) };
    const decoder = await mountedDecoder(
      "460",
      { top: 434, measured: TOP_120, writes: 1 },
      { scale: "N" },
    );

    store.decoders = { "460": measured(35) };
    await handed(decoder, { measured: 200, busy: true });

    expect(numbers(decoder)).toBe("Up to 115 km/h measured, 34 passes. Maximum speed 60 km/h.");
  });

  it("shows nothing of the last locomotive's record while the next one's is read", async () => {
    store.decoders = { "460": measured(34), "461": { ...measured(2), addr: "461" } };
    const status = { top: 434, measured: TOP_120 };
    const decoder = await mountedDecoder("460", status, { scale: "N" });
    expect(numbers(decoder)).toBe("Up to 120 km/h measured, 34 passes. Maximum speed 60 km/h.");
    const served = globalThis.fetch;
    let answer!: () => void;
    const held = new Promise<void>((resolve) => (answer = resolve));
    globalThis.fetch = ((path: string, init?: RequestInit) =>
      path === "/decoders/461"
        ? held.then(() => served(path, init))
        : served(path, init)) as typeof fetch;

    await readdressed(decoder, "461", status);
    expect(numbers(decoder)).toBeNull();

    answer();
    await settled(decoder);
    expect(numbers(decoder)).toBe("Up to 120 km/h measured, 2 passes. Maximum speed 60 km/h.");
  });

  it("shows the store's words, and no numbers, where the record cannot be read", async () => {
    store.intercepted = (path) =>
      path === "/decoders/460" ? { status: 502, statusText: "Bad Gateway" } : null;
    const decoder = await mountedDecoder("460");

    expect(trouble(decoder)).toBe("GET /decoders/460 answered 502 Bad Gateway");
    expect(numbers(decoder)).toBeNull();
  });
});

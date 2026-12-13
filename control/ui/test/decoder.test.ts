// @vitest-environment happy-dom

/**
 * A locomotive's Decoder section in the car editor (ui/STOCK.md, #1481,
 * #1537, #1638): the record read, and up to which speed it is measured and
 * from how many passes in the Top speed part's numbers.
 *
 * A DOM test because it crosses the store's decoder route, the curve row and
 * the settings row on the bus, and the stock view the section stands in.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import "../src/ui/tc-app.js";
import type { DecoderDoc } from "../src/model/store.js";
import type { TcApp } from "../src/ui/tc-app.js";
import type { TcDecoder } from "../src/ui/tc-decoder.js";
import type { TcDecoderSetup } from "../src/ui/tc-decoder-setup.js";
import { mounted, serving, settled, stocking, type Answers } from "./support/shell.js";
import { brokering, DERIVES, loads, said, stored, unbrokered } from "./support/session.js";

let store: Answers;

beforeEach(() => {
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
  vi.restoreAllMocks();
  unbrokered();
});

/** The settings row, saying the railroad is in N. */
const SETTINGS = "tc49/layout/state/settings";
const IN_N = {
  at: 1,
  point_gap: 0.5,
  throttle_silence: 5,
  sensor_silence: 3,
  arrival_allowance: 60,
  confirm_time: 0.3,
  clear_hold: 1,
  short_blocks: false,
  without_sensors: false,
  scale: "N",
};

/** The speed curve row of the locomotive at `addr` (#1469). */
function curve(addr: string): string {
  return `tc49/curves/state/curve/${addr}`;
}

/** 120 km/h in N as mm/s, as `tc49.lib.settings.mm_per_s` gives it. */
const TOP_120 = 208.33333333333334;

/** A record with `count` measurements, whose fields the page does not read. */
function measured(count: number): DecoderDoc {
  return {
    addr: "460",
    measurements: Array.from({ length: count }, () => ({})),
  };
}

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
  root.querySelector<HTMLElement>('button.tab[data-tab="cars"]')!.click();
  await settled(shell);
  const cards = [...root.querySelectorAll<HTMLElement>("button.card.car")];
  cards.find((one) => one.querySelector(".name")!.textContent!.trim() === car)!.click();
  await settled(shell);
}

/** The car editor's decoder section, `null` where it shows none. */
function decoder(shell: TcApp): TcDecoder | null {
  return stocking(shell).renderRoot.querySelector("tc-decoder");
}

/** The Top speed part's numbers, `null` while the part is not shown. */
function numbers(shell: TcApp): string | null {
  const part = decoder(shell)!.renderRoot.querySelector<TcDecoderSetup>("tc-decoder-setup");
  return part?.renderRoot.querySelector(".numbers")!.textContent!.trim() ?? null;
}

/** What the section says went wrong, `null` for nothing. */
function trouble(shell: TcApp): string | null {
  return decoder(shell)!.renderRoot.querySelector(".trouble")?.textContent!.trim() ?? null;
}

describe("the decoder section", () => {
  it("stands in the car editor of a locomotive with an address, and no other", async () => {
    const shell = await opened();
    expect(decoder(shell)).not.toBeNull();
    expect(decoder(shell)!.addr).toBe("460");

    await chosen(shell, "Re 460 002");
    expect(decoder(shell)).toBeNull();

    await chosen(shell, "EW IV B 1");
    expect(decoder(shell)).toBeNull();
  });

  it("says not measured yet where the record has no measurement", async () => {
    store.decoders = { "460": measured(0) };
    const shell = await opened();
    await said(shell, SETTINGS, IN_N);
    await said(shell, curve("460"), { addr: "460", top: TOP_120, measured: 100, measurements: 0 });

    expect(numbers(shell)).toBe("Not measured yet. Maximum speed 60 km/h.");
  });

  it("says not measured yet where the store has no record", async () => {
    const shell = await opened();
    await said(shell, SETTINGS, IN_N);

    expect(numbers(shell)).toBe("Not measured yet. Maximum speed 60 km/h.");
  });

  it("says not measured yet where the row has no highest speed measured", async () => {
    store.decoders = { "460": measured(34) };
    const shell = await opened();
    await said(shell, SETTINGS, IN_N);
    await said(shell, curve("460"), { addr: "460", top: TOP_120, measurements: 34 });

    expect(numbers(shell)).toBe("Not measured yet. Maximum speed 60 km/h.");
  });

  it("says not measured yet with no settings row", async () => {
    store.decoders = { "460": measured(34) };
    const shell = await opened();
    await said(shell, curve("460"), { addr: "460", top: 434, measured: TOP_120, measurements: 34 });

    expect(numbers(shell)).toBe("Not measured yet. Maximum speed 60 km/h.");
  });

  it("says up to the highest speed measured and 1 pass", async () => {
    store.decoders = { "460": measured(1) };
    const shell = await opened();
    await said(shell, SETTINGS, IN_N);
    await said(shell, curve("460"), { addr: "460", top: 434, measured: TOP_120, measurements: 1 });

    expect(numbers(shell)).toBe("Up to 120 km/h measured, 1 pass. Maximum speed 60 km/h.");
  });

  it("says up to the highest speed measured and the record's count of passes", async () => {
    store.decoders = { "460": measured(34) };
    const shell = await opened();
    await said(shell, SETTINGS, IN_N);
    await said(shell, curve("460"), { addr: "460", top: 434, measured: TOP_120, measurements: 34 });

    expect(numbers(shell)).toBe("Up to 120 km/h measured, 34 passes. Maximum speed 60 km/h.");
  });

  /** 208.3 mm/s in N is 119.98 km/h: the throttle's lever says 119. */
  it("rounds the highest speed measured down as the throttle's lever does", async () => {
    store.decoders = { "460": measured(2) };
    const shell = await opened();
    await said(shell, SETTINGS, IN_N);
    await said(shell, curve("460"), { addr: "460", top: 434, measured: 208.3, measurements: 2 });

    expect(numbers(shell)).toBe("Up to 119 km/h measured, 2 passes. Maximum speed 60 km/h.");
  });
});

describe("reading the record", () => {
  it("reads it again when a new curve row for the address arrives", async () => {
    store.decoders = { "460": measured(34) };
    const shell = await opened();
    await said(shell, SETTINGS, IN_N);
    await said(shell, curve("460"), { addr: "460", top: 434, measured: TOP_120 });
    expect(numbers(shell)).toBe("Up to 120 km/h measured, 34 passes. Maximum speed 60 km/h.");

    store.decoders = { "460": measured(35) };
    await said(shell, curve("460"), { addr: "460", top: 400, measured: 200 });

    expect(numbers(shell)).toBe("Up to 115 km/h measured, 35 passes. Maximum speed 60 km/h.");
  });

  /** A pass at a fraction below the highest measured: the row's top and
   *  highest speed measured stay and its count goes up. */
  it("reads it again when the row's count of measurements changes and nothing else", async () => {
    store.decoders = { "460": measured(34) };
    const shell = await opened();
    await said(shell, SETTINGS, IN_N);
    await said(shell, curve("460"), { addr: "460", top: 434, measured: TOP_120, measurements: 34 });
    expect(numbers(shell)).toBe("Up to 120 km/h measured, 34 passes. Maximum speed 60 km/h.");

    store.decoders = { "460": measured(35) };
    await said(shell, curve("460"), { addr: "460", top: 434, measured: TOP_120, measurements: 35 });

    expect(numbers(shell)).toBe("Up to 120 km/h measured, 35 passes. Maximum speed 60 km/h.");
  });

  /** A pass above the highest measured that the assumed top speed still
   *  lies above: the row's top stays, and its count is not given. */
  it("reads it again when the row's highest speed measured changes and nothing else", async () => {
    store.decoders = { "460": measured(1) };
    const shell = await opened();
    await said(shell, SETTINGS, IN_N);
    await said(shell, curve("460"), { addr: "460", top: 434, measured: 100 });
    expect(numbers(shell)).toBe("Up to 57 km/h measured, 1 pass. Maximum speed 60 km/h.");

    store.decoders = { "460": measured(2) };
    await said(shell, curve("460"), { addr: "460", top: 434, measured: TOP_120 });

    expect(numbers(shell)).toBe("Up to 120 km/h measured, 2 passes. Maximum speed 60 km/h.");
  });

  it("shows nothing of the last locomotive's record while the next one's is read", async () => {
    store.decoders = { "460": measured(34), "461": { ...measured(2), addr: "461" } };
    const shell = await opened();
    await said(shell, SETTINGS, IN_N);
    await said(shell, curve("460"), { addr: "460", top: 434, measured: TOP_120 });
    await said(shell, curve("461"), { addr: "461", top: 434, measured: TOP_120 });
    expect(numbers(shell)).toBe("Up to 120 km/h measured, 34 passes. Maximum speed 60 km/h.");
    const served = globalThis.fetch;
    let answer!: () => void;
    const held = new Promise<void>((resolve) => (answer = resolve));
    globalThis.fetch = ((path: string, init?: RequestInit) =>
      path === "/decoders/461"
        ? held.then(() => served(path, init))
        : served(path, init)) as typeof fetch;

    await chosen(shell, "Re 460 003");
    expect(numbers(shell)).toBeNull();

    answer();
    await settled(shell);
    expect(numbers(shell)).toBe("Up to 120 km/h measured, 2 passes. Maximum speed 60 km/h.");
  });

  it("shows the store's words, and no numbers, where the record cannot be read", async () => {
    store.intercepted = (path) =>
      path === "/decoders/460" ? { status: 502, statusText: "Bad Gateway" } : null;
    const shell = await opened();

    expect(trouble(shell)).toBe("GET /decoders/460 answered 502 Bad Gateway");
    expect(numbers(shell)).toBeNull();
  });
});

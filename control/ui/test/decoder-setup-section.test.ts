// @vitest-environment happy-dom

/**
 * The car editor's Decoder section: its Setup, Top speed and CV parts, and
 * the presses that set a decoder up and adjust its top speed (ui/STOCK.md,
 * rails49/.github#116, #1638).
 *
 * A DOM test because it crosses the store's decoder route. The section is
 * mounted alone with a decoder's status (#1777), and a press is the
 * `decoder-wanted` event it sends up; where the stock view puts it, and the
 * press reaching the bus, are `decoder-wires.test.ts`'s.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import "../src/ui/tc-decoder.js";
import type { DecoderStatus } from "../src/model/decoders.js";
import { listedMakes, MAKE_HINT, MAKES_UNSAID, type SetupRow } from "../src/model/decoder-setup.js";
import type { DecoderDoc } from "../src/model/store.js";
import type { TcDecoder } from "../src/ui/tc-decoder.js";
import type { DecoderWanted, TcDecoderSetup } from "../src/ui/tc-decoder-setup.js";
import { handed, mountedDecoder, readdressed, type Car } from "./support/decoder.js";
import { serving, settled, type Answers } from "./support/shell.js";

let store: Answers;
/** The presses the section sent up. */
let presses: DecoderWanted[] = [];

const press = (event: Event): void => {
  presses.push((event as CustomEvent<DecoderWanted>).detail);
};

beforeEach(() => {
  store = serving();
  presses = [];
  document.body.addEventListener("decoder-wanted", press);
});

afterEach(() => {
  vi.restoreAllMocks();
  document.body.removeEventListener("decoder-wanted", press);
  document.body.replaceChildren();
});

/** The Re 460's model's maximum speed, km/h. */
const MAX_SPEED = 75;

const SET: DecoderDoc = {
  addr: "460",
  make: "lenz-silver-plus-mini",
  cvs: { "5": 84 },
  set_at: "2026-12-01T19:02:11Z",
  measurements: [],
};
const UNSET: DecoderDoc = { addr: "460", measurements: [] };

/** `record` with `count` measurements, the last `since` of them later than
 *  `SET`'s `set_at` and the others earlier. The page reads only their
 *  `at`. */
function passes(record: DecoderDoc, count: number, since = 0): DecoderDoc {
  const at = (i: number) => (i < count - since ? "2026-11-30T10:00:00Z" : "2026-12-02T10:00:00Z");
  return { ...record, measurements: Array.from({ length: count }, (_, i) => ({ at: at(i) })) };
}

/** The status of `460` with its curve row, with the estimate `estimated` in
 *  mm/s, or with none. */
function CURVE(estimated?: number): Partial<DecoderStatus> {
  return { top: 434, measured: 100, count: 7, estimated: estimated ?? null };
}

const MAKES = listedMakes({
  event: "makes",
  makes: [
    { make: "esu-lokpilot-5-micro-dcc", name: "ESU LokPilot 5 micro DCC", never: [{ cv: 8 }] },
    { make: "lenz-silver-plus-mini", name: "Lenz Silver+ mini", never: [{ cv: 8 }] },
    { make: "nmra", name: "NMRA standard CVs", never: [{ cv: 8 }] },
  ],
});

/** A setup row of `460`. */
function row(action: "setup" | "adjust", state: SetupRow["state"], detail?: string): SetupRow {
  return { addr: "460", action, state, detail: detail ?? null };
}

/** The section of the Re 460 at address 460. */
function opened(status: Partial<DecoderStatus> = {}, car: Car = {}): Promise<TcDecoder> {
  return mountedDecoder("460", status, { maxSpeed: MAX_SPEED, ...car });
}

/** Every element of the section that `wanted` picks, in the order a person
 *  reads them, through the components it is made of. */
function reading(
  decoder: TcDecoder,
  wanted: (element: Element) => boolean,
  said: (element: Element) => string = (one) => one.textContent!.trim(),
): string[] {
  const read: string[] = [];
  const walk = (node: Node): void => {
    if (node instanceof Element && wanted(node)) read.push(said(node));
    const shadow = node instanceof Element ? node.shadowRoot : null;
    for (const child of (shadow ?? node).childNodes) walk(child);
  };
  walk(decoder);
  return read;
}

/** The subheadings of the section, in order. */
function headings(decoder: TcDecoder): string[] {
  return reading(decoder, (one) => one.tagName === "H4");
}

/** The field labels of the section, in order: each Shoelace field's
 *  `label`. */
function labels(decoder: TcDecoder): string[] {
  return reading(
    decoder,
    (one) => one.tagName.startsWith("SL-") && one.hasAttribute("label"),
    (one) => one.getAttribute("label")!,
  );
}

/** The section's setup and top speed parts, `null` where it shows none. */
function part(decoder: TcDecoder): TcDecoderSetup | null {
  return decoder.renderRoot.querySelector("tc-decoder-setup");
}

function found<T extends Element>(decoder: TcDecoder, selector: string): T | null {
  return part(decoder)!.renderRoot.querySelector<T>(selector);
}

/** The words of one element of the part, `null` where it shows none. */
function text(decoder: TcDecoder, selector: string): string | null {
  return found(decoder, selector)?.textContent!.trim() ?? null;
}

function texts(decoder: TcDecoder, selector: string): string[] {
  return [...part(decoder)!.renderRoot.querySelectorAll(selector)].map((one) =>
    one.textContent!.trim(),
  );
}

function buttons(decoder: TcDecoder): HTMLButtonElement[] {
  return [...part(decoder)!.renderRoot.querySelectorAll<HTMLButtonElement>("sl-button")];
}

async function pressed(decoder: TcDecoder, button: string): Promise<void> {
  found<HTMLButtonElement>(decoder, `sl-button.${button}`)!.click();
  await settled(decoder);
}

/** A make chosen for the next setup, as a person chooses it. */
async function picked(decoder: TcDecoder, make: string): Promise<void> {
  const select = found<HTMLSelectElement>(decoder, "sl-select.next-make")!;
  select.value = make;
  select.dispatchEvent(new Event("sl-change"));
  await settled(decoder);
}

describe("the Decoder section", () => {
  it("has the subheadings Setup, Top speed and CV", async () => {
    store.decoders = { "460": SET };
    const decoder = await opened();
    expect(headings(decoder)).toEqual(["Setup", "Top speed", "CV"]);
  });

  it("has no Measured field, and the CV part no label of its own", async () => {
    store.decoders = { "460": SET };
    const decoder = await opened();
    expect(labels(decoder)).toEqual(["Make", "Number", "Value", "Track"]);
  });
});

describe("the setup and top speed parts", () => {
  it("stand in the decoder section once the record is read", async () => {
    store.decoders = { "460": SET };
    const decoder = await opened();
    expect(part(decoder)).not.toBeNull();
  });

  it("stand there where the store has no record", async () => {
    const decoder = await opened();
    expect(part(decoder)).not.toBeNull();
  });

  it("are not there where the record cannot be read, and the store's words are", async () => {
    store.intercepted = (path) =>
      path === "/decoders/460" ? { status: 502, statusText: "Bad Gateway" } : null;
    const decoder = await opened();
    expect(part(decoder)).toBeNull();
    expect(decoder.renderRoot.querySelector(".trouble")!.textContent!.trim()).toBe(
      "GET /decoders/460 answered 502 Bad Gateway",
    );
    expect(headings(decoder)).toEqual(["CV"]);
  });

  it("are not there while the next locomotive's record is read", async () => {
    store.decoders = { "460": SET, "461": { ...SET, addr: "461" } };
    const decoder = await opened();
    const served = globalThis.fetch;
    let answer!: () => void;
    const held = new Promise<void>((resolve) => (answer = resolve));
    globalThis.fetch = ((path: string, init?: RequestInit) =>
      path === "/decoders/461"
        ? held.then(() => served(path, init))
        : served(path, init)) as typeof fetch;

    await readdressed(decoder, "461");
    expect(part(decoder)).toBeNull();

    answer();
    await settled(decoder);
    expect(part(decoder)).not.toBeNull();
  });
});

describe("Setup", () => {
  it("reads Not set up with no record, and offers Set up decoder", async () => {
    const decoder = await opened();
    expect(text(decoder, ".setup .line")).toBe("Not set up");
    expect(texts(decoder, ".setup sl-button")).toEqual(["Set up decoder"]);
    expect(texts(decoder, ".setup .hint")).toEqual([
      MAKES_UNSAID,
      "The locomotive stands on the programming track, and nothing else does.",
    ]);
  });

  it("reads Not set up with a record that has no CVs", async () => {
    store.decoders = { "460": UNSET };
    const decoder = await opened();
    expect(text(decoder, ".setup .line")).toBe("Not set up");
    expect(texts(decoder, ".setup sl-button")).toEqual(["Set up decoder"]);
  });

  it("reads Set up with the make by its name, and offers Set up again", async () => {
    store.decoders = { "460": SET };
    const decoder = await opened();
    expect(text(decoder, ".setup .line")).toBe("Set up, lenz-silver-plus-mini");

    await handed(decoder, { makes: MAKES });
    expect(text(decoder, ".setup .line")).toBe("Set up, Lenz Silver+ mini");
    expect(texts(decoder, ".setup sl-button")).toEqual(["Set up again"]);
    expect(texts(decoder, ".setup .hint")).toEqual([
      MAKE_HINT,
      "The locomotive stands on the programming track, and nothing else does.",
      "Set up again starts the measurements again.",
    ]);
  });

  it("reads Set up alone where the record names no make", async () => {
    store.decoders = { "460": { addr: "460", cvs: { "5": 84 }, measurements: [] } };
    const decoder = await opened();
    expect(text(decoder, ".setup .line")).toBe("Set up");
  });

  it("offers the makes, Recognise it first, under the label Make", async () => {
    const decoder = await opened();
    expect(texts(decoder, "sl-select.next-make sl-option")).toEqual(["Recognise it"]);

    await handed(decoder, { makes: MAKES });
    expect(found(decoder, "sl-select.next-make")!.getAttribute("label")).toBe("Make");
    expect(texts(decoder, "sl-select.next-make sl-option")).toEqual([
      "Recognise it",
      "ESU LokPilot 5 micro DCC",
      "Lenz Silver+ mini",
      "NMRA standard CVs",
    ]);
  });
});

describe("Top speed", () => {
  it("is not measured yet with no record, and gives the maximum speed", async () => {
    const decoder = await opened({}, { scale: "N" });
    expect(text(decoder, ".numbers")).toBe("Not measured yet. Maximum speed 75 km/h.");
  });

  it("gives the estimate where nothing is measured", async () => {
    store.decoders = { "460": UNSET };
    const decoder = await opened(CURVE(250), { scale: "N" });
    expect(text(decoder, ".numbers")).toBe(
      "Not measured yet. Estimated top speed 144 km/h. Maximum speed 75 km/h.",
    );
  });

  it("gives up to which speed it is measured, the passes and the estimate", async () => {
    store.decoders = { "460": passes(SET, 7, 3) };
    const decoder = await opened(CURVE(142), { scale: "N" });
    expect(text(decoder, ".numbers")).toBe(
      "Up to 57 km/h measured, 7 passes, 3 since the top speed was last written." +
        " Estimated top speed 81 km/h. Maximum speed 75 km/h.",
    );
  });

  it("says 1 pass, and leaves the estimate out where there is none", async () => {
    store.decoders = { "460": passes(SET, 1) };
    const decoder = await opened(CURVE(), { scale: "N" });
    expect(text(decoder, ".numbers")).toBe(
      "Up to 57 km/h measured, 1 pass, 0 since the top speed was last written." +
        " Maximum speed 75 km/h.",
    );
  });

  it("counts no pass since on a decoder not set up", async () => {
    store.decoders = { "460": passes(UNSET, 7) };
    const decoder = await opened(CURVE(142), { scale: "N" });
    expect(text(decoder, ".numbers")).toBe(
      "Up to 57 km/h measured, 7 passes. Estimated top speed 81 km/h. Maximum speed 75 km/h.",
    );
  });

  it("is not measured yet with no settings row", async () => {
    store.decoders = { "460": passes(SET, 7) };
    const decoder = await opened(CURVE(142));
    expect(text(decoder, ".numbers")).toBe("Not measured yet. Maximum speed 75 km/h.");
  });

  it("gives the car's own maximum speed", async () => {
    store.decoders = { "460": SET };
    const decoder = await opened({}, { scale: "N", maxSpeed: 160 });
    expect(text(decoder, ".numbers")).toBe("Not measured yet. Maximum speed 160 km/h.");
  });

  it("gives no verdict on a decoder not set up, and no Adjust top speed", async () => {
    store.decoders = { "460": UNSET };
    const decoder = await opened(CURVE(250), { scale: "N" });
    expect(found(decoder, ".verdict")).toBeNull();
    expect(texts(decoder, ".top-speed sl-button")).toEqual([]);
    expect(texts(decoder, ".top-speed .hint")).toEqual(["Set up the decoder first."]);
  });

  it("offers Adjust top speed on a decoder set up", async () => {
    store.decoders = { "460": SET };
    const decoder = await opened();
    expect(texts(decoder, ".top-speed sl-button")).toEqual(["Adjust top speed"]);
    expect(texts(decoder, ".top-speed .hint")).toEqual([
      "The locomotive stands anywhere on the railroad, power on.",
    ]);
  });
});

describe("the verdict", () => {
  // `adjust` brings a 75 km/h car to 90 km/h; the band runs 10% above it.
  const WITHIN = "Within 75 to 99 km/h.";
  const OUTSIDE = "Outside 75 to 99 km/h. Press Adjust top speed.";
  const NO_PASS = "No pass since the top speed was last written. Run the locomotive.";

  // In N, 1 mm/s is 0.576 km/h: 130.20833333333334 mm/s is 75 km/h, and
  // 171.875 mm/s is 99 km/h.
  it.each([130.20833333333334, 156.25, 171.875])(
    "is within from the maximum speed to 10%% above the target, edges included: %s mm/s",
    async (estimated) => {
      store.decoders = { "460": SET };
      const decoder = await opened(CURVE(estimated), { scale: "N" });
      expect(text(decoder, ".verdict")).toBe(WITHIN);
    },
  );

  it.each([130.2, 171.88, 250])("is outside that band: %s mm/s", async (estimated) => {
    store.decoders = { "460": SET };
    const decoder = await opened(CURVE(estimated), { scale: "N" });
    expect(text(decoder, ".verdict")).toBe(OUTSIDE);
  });

  it("asks for a pass with no estimate", async () => {
    store.decoders = { "460": SET };
    const decoder = await opened(CURVE(), { scale: "N" });
    expect(text(decoder, ".verdict")).toBe(NO_PASS);
  });

  it("asks for a pass with no settings row", async () => {
    store.decoders = { "460": SET };
    const decoder = await opened(CURVE(142));
    expect(text(decoder, ".verdict")).toBe(NO_PASS);
  });

  /** 160 km/h: the band runs to 10% above 195 km/h, 214.5 km/h. */
  it("is judged by the car's own maximum speed", async () => {
    store.decoders = { "460": SET };
    const decoder = await opened(CURVE(250), { scale: "N", maxSpeed: 160 });
    expect(text(decoder, ".verdict")).toBe("Outside 160 to 214.5 km/h. Press Adjust top speed.");

    await handed(decoder, CURVE(300));
    expect(text(decoder, ".verdict")).toBe("Within 160 to 214.5 km/h.");
  });
});

describe("the presses", () => {
  it("asks a decoder not set up for a setup", async () => {
    const decoder = await opened(CURVE());
    await pressed(decoder, "set-up");
    expect(presses).toEqual([{ addr: "460", action: "setup" }]);
  });

  it("sends the make chosen with a setup", async () => {
    const decoder = await opened({ ...CURVE(), makes: MAKES });
    await picked(decoder, "nmra");
    await pressed(decoder, "set-up");
    expect(presses).toEqual([{ addr: "460", action: "setup", make: "nmra" }]);
  });

  it("asks for a setup again, with and without the make chosen", async () => {
    store.decoders = { "460": SET };
    const decoder = await opened({ ...CURVE(), makes: MAKES });
    await pressed(decoder, "set-up");
    await picked(decoder, "nmra");
    await pressed(decoder, "set-up");
    expect(presses).toEqual([
      { addr: "460", action: "setup" },
      { addr: "460", action: "setup", make: "nmra" },
    ]);
  });

  it("asks for an adjustment, with no make", async () => {
    store.decoders = { "460": SET };
    const decoder = await opened({ ...CURVE(), makes: MAKES });
    await handed(decoder, CURVE(142));
    await picked(decoder, "nmra");
    await pressed(decoder, "adjust");
    expect(presses).toEqual([{ addr: "460", action: "adjust" }]);
  });

  it("offers no Set decoder, Reset decoder or Read decoder", async () => {
    store.decoders = { "460": SET };
    const decoder = await opened(CURVE(142));
    expect(texts(decoder, "sl-button")).toEqual(["Set up again", "Adjust top speed"]);

    for (const button of buttons(decoder)) button.click();
    await settled(decoder);
    expect(presses).toEqual([
      { addr: "460", action: "setup" },
      { addr: "460", action: "adjust" },
    ]);
  });
});

describe("the buttons disabled", () => {
  const NOT_RUNNING = "The running railroad has no locomotive at address 460.";

  it("where curves has no curve row for the address, beside each button", async () => {
    store.decoders = { "460": SET };
    const decoder = await opened();
    expect(buttons(decoder)).toHaveLength(2);
    expect(buttons(decoder).every((one) => one.disabled)).toBe(true);
    expect(texts(decoder, ".why")).toEqual([NOT_RUNNING, NOT_RUNNING]);
  });

  it("Adjust top speed alone where the curve row gives no estimate", async () => {
    store.decoders = { "460": SET };
    const decoder = await opened(CURVE());
    const [setUp, adjust] = buttons(decoder);
    expect(setUp!.disabled).toBe(false);
    expect(adjust!.disabled).toBe(true);
    expect(texts(decoder, ".why")).toEqual(["Run the locomotive first."]);

    await handed(decoder, CURVE(142));
    expect(adjust!.disabled).toBe(false);
    expect(found(decoder, ".why")).toBeNull();
  });

  it("beside Set up decoder alone before setup", async () => {
    const decoder = await opened();
    expect(texts(decoder, ".why")).toEqual([NOT_RUNNING]);
  });

  it("while any decoder's action runs", async () => {
    store.decoders = { "460": SET };
    const decoder = await opened({ ...CURVE(142), busy: true });
    expect(buttons(decoder).every((one) => one.disabled)).toBe(true);
    expect(texts(decoder, ".why")).toEqual([
      "A decoder action is running.",
      "A decoder action is running.",
    ]);

    await handed(decoder, { busy: false });
    expect(buttons(decoder).some((one) => one.disabled)).toBe(false);
    expect(found(decoder, ".why")).toBeNull();
  });
});

describe("the setup row", () => {
  it("says a setup running under the Setup button", async () => {
    const decoder = await opened({ setup: row("setup", "running") });
    expect(text(decoder, ".setup .state")).toBe("Setup on the programming track: running");
    expect(found(decoder, ".setup .state")!.classList.contains("trouble")).toBe(false);
    expect(found(decoder, ".setup .detail")).toBeNull();
    expect(found(decoder, ".top-speed .state")).toBeNull();
  });

  it("says an adjustment done, and its detail, under the Top speed button", async () => {
    store.decoders = { "460": SET };
    const decoder = await opened({ setup: row("adjust", "done", "CV 5 from 255 to 84") });
    expect(text(decoder, ".top-speed .state")).toBe("Adjustment on the main: done");
    expect(text(decoder, ".top-speed .detail")).toBe("CV 5 from 255 to 84");
    expect(found(decoder, ".setup .state")).toBeNull();
  });

  it("says a setup failed, and why", async () => {
    const decoder = await opened({
      setup: row("setup", "failed", "reading CV 29: no acknowledgement"),
    });
    expect(text(decoder, ".setup .state.trouble")).toBe("Setup on the programming track: failed");
    expect(text(decoder, ".setup .detail")).toBe("reading CV 29: no acknowledgement");
  });

  it("goes when the row is cleared", async () => {
    const decoder = await opened({ setup: row("setup", "running") });
    await handed(decoder, { setup: null });
    expect(found(decoder, ".state")).toBeNull();
  });
});

describe("the record read again", () => {
  it("when an action ends done", async () => {
    store.decoders = { "460": UNSET };
    const decoder = await opened(CURVE());
    expect(text(decoder, ".setup .line")).toBe("Not set up");

    store.decoders = { "460": SET };
    await handed(decoder, { setup: row("setup", "done"), writes: 1 });
    expect(text(decoder, ".setup .line")).toBe("Set up, lenz-silver-plus-mini");
    expect(texts(decoder, "sl-button")).toEqual(["Set up again", "Adjust top speed"]);
  });
});

describe("the make chosen", () => {
  it("stays after a failed setup, and goes when another car is chosen", async () => {
    const decoder = await opened({ ...CURVE(), makes: MAKES });
    await picked(decoder, "nmra");
    await pressed(decoder, "set-up");
    await handed(decoder, { setup: row("setup", "failed") });
    expect(found<HTMLSelectElement>(decoder, "sl-select.next-make")!.value).toBe("nmra");

    await readdressed(decoder, "461", { makes: MAKES });
    expect(found<HTMLSelectElement>(decoder, "sl-select.next-make")!.value).toBe("recognise");
  });
});

// @vitest-environment happy-dom

/**
 * The car editor's Decoder section: its Setup, Top speed and CV parts, and
 * the presses that set a decoder up and adjust its top speed (ui/STOCK.md,
 * rails49/.github#116, #1638).
 *
 * A DOM test because it crosses the store's decoder route, the curve row,
 * the setup and makes rows and the settings row on the bus, and the press
 * leaves the stock view as an event the app publishes on the session.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import "../src/ui/tc-app.js";
import { MAKE_HINT, MAKES_UNSAID } from "../src/model/decoder-setup.js";
import type { DecoderDoc } from "../src/model/store.js";
import { Broker } from "./support/broker.js";
import type { TcApp } from "../src/ui/tc-app.js";
import type { TcDecoder } from "../src/ui/tc-decoder.js";
import type { TcDecoderSetup } from "../src/ui/tc-decoder-setup.js";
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
        max_speed: 75,
      },
      coach: { model: "coach", name: "EW IV B", kind: "passenger", length: 300 },
    },
    documentOf: () => ({
      roster: "toy",
      cars: {
        "Re 460 001": { model: "re460", addr: "460" },
        "Re 460 002": { model: "re460" },
        "Re 460 003": { model: "re460", addr: "461", max_speed: 160 },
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

/** The curve row of `460`, with the estimate `estimated` in mm/s, or with
 *  none. */
function CURVE(estimated?: number): Record<string, unknown> {
  return {
    addr: "460",
    top: 434,
    measured: 100,
    measurements: 7,
    ...(estimated === undefined ? {} : { estimated }),
  };
}

const MAKES = {
  makes: [
    { make: "esu-lokpilot-5-micro-dcc", name: "ESU LokPilot 5 micro DCC", never: [{ cv: 8 }] },
    { make: "lenz-silver-plus-mini", name: "Lenz Silver+ mini", never: [{ cv: 8 }] },
    { make: "nmra", name: "NMRA standard CVs", never: [{ cv: 8 }] },
  ],
};

const DECODER_WANTED = "tc49/curves/decoder_wanted";

function curve(addr: string): string {
  return `tc49/curves/state/curve/${addr}`;
}

function setup(addr: string): string {
  return `tc49/curves/state/setup/${addr}`;
}

const MAKES_ROW = "tc49/curves/state/makes";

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

/** The car editor's Decoder section, `null` where it shows none. */
function section(shell: TcApp): HTMLElement | null {
  return stocking(shell).renderRoot.querySelector<HTMLElement>("section.car-decoder");
}

/** Every element of the Decoder section that `wanted` picks, in the order a
 *  person reads them, through the components it is made of. */
function reading(
  shell: TcApp,
  wanted: (element: Element) => boolean,
  said: (element: Element) => string = (one) => one.textContent!.trim(),
): string[] {
  const read: string[] = [];
  const walk = (node: Node): void => {
    if (node instanceof Element && wanted(node)) read.push(said(node));
    const shadow = node instanceof Element ? node.shadowRoot : null;
    for (const child of (shadow ?? node).childNodes) walk(child);
  };
  walk(section(shell)!);
  return read;
}

/** The headings of the Decoder section, in order. */
function headings(shell: TcApp): string[] {
  return reading(shell, (one) => one.tagName === "H3" || one.tagName === "H4");
}

/** The field labels of the Decoder section, in order: each Shoelace field's
 *  `label`. */
function labels(shell: TcApp): string[] {
  return reading(
    shell,
    (one) => one.tagName.startsWith("SL-") && one.hasAttribute("label"),
    (one) => one.getAttribute("label")!,
  );
}

/** The decoder section's setup and top speed parts, `null` where it shows
 *  none. */
function part(shell: TcApp): TcDecoderSetup | null {
  const decoder = stocking(shell).renderRoot.querySelector<TcDecoder>("tc-decoder");
  return decoder?.renderRoot.querySelector("tc-decoder-setup") ?? null;
}

function found<T extends Element>(shell: TcApp, selector: string): T | null {
  return part(shell)!.renderRoot.querySelector<T>(selector);
}

/** The words of one element of the part, `null` where it shows none. */
function text(shell: TcApp, selector: string): string | null {
  return found(shell, selector)?.textContent!.trim() ?? null;
}

function texts(shell: TcApp, selector: string): string[] {
  return [...part(shell)!.renderRoot.querySelectorAll(selector)].map((one) =>
    one.textContent!.trim(),
  );
}

function buttons(shell: TcApp): HTMLButtonElement[] {
  return [...part(shell)!.renderRoot.querySelectorAll<HTMLButtonElement>("sl-button")];
}

async function pressed(shell: TcApp, button: string): Promise<void> {
  found<HTMLButtonElement>(shell, `sl-button.${button}`)!.click();
  await settled(shell);
}

/** A make chosen for the next setup, as a person chooses it. */
async function picked(shell: TcApp, make: string): Promise<void> {
  const select = found<HTMLSelectElement>(shell, "sl-select.next-make")!;
  select.value = make;
  select.dispatchEvent(new Event("sl-change"));
  await settled(shell);
}

/** The decoder presses the page has published. */
function presses(): unknown[] {
  return (written() as { topic: string }[]).filter(({ topic }) => topic === DECODER_WANTED);
}

describe("the Decoder section", () => {
  it("stands after the car editor's fields and before Different from the model", async () => {
    store.decoders = { "460": SET };
    const shell = await opened();
    const editor = stocking(shell).renderRoot.querySelector(".car-editor")!;
    const order = [...editor.children].map((one) => one.className);
    const at = order.indexOf("sec car-decoder");
    expect(order[at - 1]).toBe("grid");
    expect(order[at + 1]).toBe("sec different");
  });

  it("has the heading Decoder, then Setup, Top speed and CV", async () => {
    store.decoders = { "460": SET };
    const shell = await opened();
    expect(headings(shell)).toEqual(["Decoder", "Setup", "Top speed", "CV"]);
  });

  it("has no Measured field, and the CV part no label of its own", async () => {
    store.decoders = { "460": SET };
    const shell = await opened();
    expect(labels(shell)).toEqual(["Make", "Number", "Value", "Track"]);
  });

  it("is not there for a locomotive with no address, or a car that is none", async () => {
    const shell = await opened();
    await chosen(shell, "Re 460 002");
    expect(section(shell)).toBeNull();
    await chosen(shell, "EW IV B 1");
    expect(section(shell)).toBeNull();
  });
});

describe("the setup and top speed parts", () => {
  it("stand in the decoder section once the record is read", async () => {
    store.decoders = { "460": SET };
    const shell = await opened();
    expect(part(shell)).not.toBeNull();
  });

  it("stand there where the store has no record", async () => {
    const shell = await opened();
    expect(part(shell)).not.toBeNull();
  });

  it("are not there where the record cannot be read, and the store's words are", async () => {
    store.intercepted = (path) =>
      path === "/decoders/460" ? { status: 502, statusText: "Bad Gateway" } : null;
    const shell = await opened();
    const decoder = stocking(shell).renderRoot.querySelector<TcDecoder>("tc-decoder")!;
    expect(part(shell)).toBeNull();
    expect(decoder.renderRoot.querySelector(".trouble")!.textContent!.trim()).toBe(
      "GET /decoders/460 answered 502 Bad Gateway",
    );
    expect(headings(shell)).toEqual(["Decoder", "CV"]);
  });

  it("are not there while the next locomotive's record is read", async () => {
    store.decoders = { "460": SET, "461": { ...SET, addr: "461" } };
    const shell = await opened();
    const served = globalThis.fetch;
    let answer!: () => void;
    const held = new Promise<void>((resolve) => (answer = resolve));
    globalThis.fetch = ((path: string, init?: RequestInit) =>
      path === "/decoders/461"
        ? held.then(() => served(path, init))
        : served(path, init)) as typeof fetch;

    await chosen(shell, "Re 460 003");
    expect(part(shell)).toBeNull();

    answer();
    await settled(shell);
    expect(part(shell)).not.toBeNull();
  });
});

describe("Setup", () => {
  it("reads Not set up with no record, and offers Set up decoder", async () => {
    const shell = await opened();
    expect(text(shell, ".setup .line")).toBe("Not set up");
    expect(texts(shell, ".setup sl-button")).toEqual(["Set up decoder"]);
    expect(texts(shell, ".setup .hint")).toEqual([
      MAKES_UNSAID,
      "The locomotive stands on the programming track, and nothing else does.",
    ]);
  });

  it("reads Not set up with a record that has no CVs", async () => {
    store.decoders = { "460": UNSET };
    const shell = await opened();
    expect(text(shell, ".setup .line")).toBe("Not set up");
    expect(texts(shell, ".setup sl-button")).toEqual(["Set up decoder"]);
  });

  it("reads Set up with the make by its name, and offers Set up again", async () => {
    store.decoders = { "460": SET };
    const shell = await opened();
    expect(text(shell, ".setup .line")).toBe("Set up, lenz-silver-plus-mini");

    await said(shell, MAKES_ROW, MAKES);
    expect(text(shell, ".setup .line")).toBe("Set up, Lenz Silver+ mini");
    expect(texts(shell, ".setup sl-button")).toEqual(["Set up again"]);
    expect(texts(shell, ".setup .hint")).toEqual([
      MAKE_HINT,
      "The locomotive stands on the programming track, and nothing else does.",
      "Set up again starts the measurements again.",
    ]);
  });

  it("reads Set up alone where the record names no make", async () => {
    store.decoders = { "460": { addr: "460", cvs: { "5": 84 }, measurements: [] } };
    const shell = await opened();
    expect(text(shell, ".setup .line")).toBe("Set up");
  });

  it("offers the makes, Recognise it first, under the label Make", async () => {
    const shell = await opened();
    expect(texts(shell, "sl-select.next-make sl-option")).toEqual(["Recognise it"]);

    await said(shell, MAKES_ROW, MAKES);
    expect(found(shell, "sl-select.next-make")!.getAttribute("label")).toBe("Make");
    expect(texts(shell, "sl-select.next-make sl-option")).toEqual([
      "Recognise it",
      "ESU LokPilot 5 micro DCC",
      "Lenz Silver+ mini",
      "NMRA standard CVs",
    ]);
  });
});

describe("Top speed", () => {
  it("is not measured yet with no record, and gives the maximum speed", async () => {
    const shell = await opened();
    await said(shell, SETTINGS, IN_N);
    expect(text(shell, ".numbers")).toBe("Not measured yet. Maximum speed 75 km/h.");
  });

  it("gives the estimate where nothing is measured", async () => {
    store.decoders = { "460": UNSET };
    const shell = await opened();
    await said(shell, SETTINGS, IN_N);
    await said(shell, curve("460"), CURVE(250));
    expect(text(shell, ".numbers")).toBe(
      "Not measured yet. Estimated top speed 144 km/h. Maximum speed 75 km/h.",
    );
  });

  it("gives up to which speed it is measured, the passes and the estimate", async () => {
    store.decoders = { "460": passes(SET, 7, 3) };
    const shell = await opened();
    await said(shell, SETTINGS, IN_N);
    await said(shell, curve("460"), CURVE(142));
    expect(text(shell, ".numbers")).toBe(
      "Up to 57 km/h measured, 7 passes, 3 since the top speed was last written." +
        " Estimated top speed 81 km/h. Maximum speed 75 km/h.",
    );
  });

  it("says 1 pass, and leaves the estimate out where there is none", async () => {
    store.decoders = { "460": passes(SET, 1) };
    const shell = await opened();
    await said(shell, SETTINGS, IN_N);
    await said(shell, curve("460"), CURVE());
    expect(text(shell, ".numbers")).toBe(
      "Up to 57 km/h measured, 1 pass, 0 since the top speed was last written." +
        " Maximum speed 75 km/h.",
    );
  });

  it("counts no pass since on a decoder not set up", async () => {
    store.decoders = { "460": passes(UNSET, 7) };
    const shell = await opened();
    await said(shell, SETTINGS, IN_N);
    await said(shell, curve("460"), CURVE(142));
    expect(text(shell, ".numbers")).toBe(
      "Up to 57 km/h measured, 7 passes. Estimated top speed 81 km/h. Maximum speed 75 km/h.",
    );
  });

  it("is not measured yet with no settings row", async () => {
    store.decoders = { "460": passes(SET, 7) };
    const shell = await opened();
    await said(shell, curve("460"), CURVE(142));
    expect(text(shell, ".numbers")).toBe("Not measured yet. Maximum speed 75 km/h.");
  });

  it("gives the car's own maximum speed", async () => {
    store.decoders = { "461": { ...SET, addr: "461" } };
    const shell = await opened();
    await said(shell, SETTINGS, IN_N);
    await chosen(shell, "Re 460 003");
    expect(text(shell, ".numbers")).toBe("Not measured yet. Maximum speed 160 km/h.");
  });

  it("gives no verdict on a decoder not set up, and no Adjust top speed", async () => {
    store.decoders = { "460": UNSET };
    const shell = await opened();
    await said(shell, SETTINGS, IN_N);
    await said(shell, curve("460"), CURVE(250));
    expect(found(shell, ".verdict")).toBeNull();
    expect(texts(shell, ".top-speed sl-button")).toEqual([]);
    expect(texts(shell, ".top-speed .hint")).toEqual(["Set up the decoder first."]);
  });

  it("offers Adjust top speed on a decoder set up", async () => {
    store.decoders = { "460": SET };
    const shell = await opened();
    expect(texts(shell, ".top-speed sl-button")).toEqual(["Adjust top speed"]);
    expect(texts(shell, ".top-speed .hint")).toEqual([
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
      const shell = await opened();
      await said(shell, SETTINGS, IN_N);
      await said(shell, curve("460"), CURVE(estimated));
      expect(text(shell, ".verdict")).toBe(WITHIN);
    },
  );

  it.each([130.2, 171.88, 250])("is outside that band: %s mm/s", async (estimated) => {
    store.decoders = { "460": SET };
    const shell = await opened();
    await said(shell, SETTINGS, IN_N);
    await said(shell, curve("460"), CURVE(estimated));
    expect(text(shell, ".verdict")).toBe(OUTSIDE);
  });

  it("asks for a pass with no estimate", async () => {
    store.decoders = { "460": SET };
    const shell = await opened();
    await said(shell, SETTINGS, IN_N);
    await said(shell, curve("460"), CURVE());
    expect(text(shell, ".verdict")).toBe(NO_PASS);
  });

  it("asks for a pass with no settings row", async () => {
    store.decoders = { "460": SET };
    const shell = await opened();
    await said(shell, curve("460"), CURVE(142));
    expect(text(shell, ".verdict")).toBe(NO_PASS);
  });

  /** 160 km/h: the band runs to 10% above 195 km/h, 214.5 km/h. */
  it("is judged by the car's own maximum speed", async () => {
    store.decoders = { "461": { ...SET, addr: "461" } };
    const shell = await opened();
    await said(shell, SETTINGS, IN_N);
    await said(shell, curve("461"), { ...CURVE(250), addr: "461" });
    await chosen(shell, "Re 460 003");
    expect(text(shell, ".verdict")).toBe("Outside 160 to 214.5 km/h. Press Adjust top speed.");

    await said(shell, curve("461"), { ...CURVE(300), addr: "461" });
    expect(text(shell, ".verdict")).toBe("Within 160 to 214.5 km/h.");
  });
});

describe("the presses", () => {
  it("asks a decoder not set up for a setup", async () => {
    const shell = await opened();
    await said(shell, curve("460"), CURVE());
    await pressed(shell, "set-up");
    expect(presses()).toEqual([
      { topic: DECODER_WANTED, payload: { addr: "460", action: "setup" } },
    ]);
  });

  it("sends the make chosen with a setup", async () => {
    const shell = await opened();
    await said(shell, MAKES_ROW, MAKES);
    await said(shell, curve("460"), CURVE());
    await picked(shell, "nmra");
    await pressed(shell, "set-up");
    expect(presses()).toEqual([
      { topic: DECODER_WANTED, payload: { addr: "460", action: "setup", make: "nmra" } },
    ]);
  });

  it("asks for a setup again, with and without the make chosen", async () => {
    store.decoders = { "460": SET };
    const shell = await opened();
    await said(shell, MAKES_ROW, MAKES);
    await said(shell, curve("460"), CURVE());
    await pressed(shell, "set-up");
    await picked(shell, "nmra");
    await pressed(shell, "set-up");
    expect(presses()).toEqual([
      { topic: DECODER_WANTED, payload: { addr: "460", action: "setup" } },
      { topic: DECODER_WANTED, payload: { addr: "460", action: "setup", make: "nmra" } },
    ]);
  });

  it("asks for an adjustment, with no make", async () => {
    store.decoders = { "460": SET };
    const shell = await opened();
    await said(shell, MAKES_ROW, MAKES);
    await said(shell, curve("460"), CURVE());
    await said(shell, curve("460"), CURVE(142));
    await picked(shell, "nmra");
    await pressed(shell, "adjust");
    expect(presses()).toEqual([
      { topic: DECODER_WANTED, payload: { addr: "460", action: "adjust" } },
    ]);
  });

  it("offers no Set decoder, Reset decoder or Read decoder", async () => {
    store.decoders = { "460": SET };
    const shell = await opened();
    await said(shell, curve("460"), CURVE(142));
    expect(texts(shell, "sl-button")).toEqual(["Set up again", "Adjust top speed"]);

    for (const button of buttons(shell)) button.click();
    await settled(shell);
    expect(presses()).toEqual([
      { topic: DECODER_WANTED, payload: { addr: "460", action: "setup" } },
      { topic: DECODER_WANTED, payload: { addr: "460", action: "adjust" } },
    ]);
  });
});

describe("the buttons disabled", () => {
  const NOT_RUNNING = "The running railroad has no locomotive at address 460.";

  it("where curves has no curve row for the address, beside each button", async () => {
    store.decoders = { "460": SET };
    const shell = await opened();
    expect(buttons(shell)).toHaveLength(2);
    expect(buttons(shell).every((one) => one.disabled)).toBe(true);
    expect(texts(shell, ".why")).toEqual([NOT_RUNNING, NOT_RUNNING]);
  });

  it("Adjust top speed alone where the curve row gives no estimate", async () => {
    store.decoders = { "460": SET };
    const shell = await opened();
    await said(shell, curve("460"), CURVE());
    const [setUp, adjust] = buttons(shell);
    expect(setUp!.disabled).toBe(false);
    expect(adjust!.disabled).toBe(true);
    expect(texts(shell, ".why")).toEqual(["Run the locomotive first."]);

    await said(shell, curve("460"), CURVE(142));
    expect(adjust!.disabled).toBe(false);
    expect(found(shell, ".why")).toBeNull();
  });

  it("beside Set up decoder alone before setup", async () => {
    const shell = await opened();
    expect(texts(shell, ".why")).toEqual([NOT_RUNNING]);
  });

  it("while any decoder's action runs", async () => {
    store.decoders = { "460": SET };
    const shell = await opened();
    await said(shell, curve("460"), CURVE(142));
    await said(shell, setup("461"), { addr: "461", action: "adjust", state: "running" });
    expect(buttons(shell).every((one) => one.disabled)).toBe(true);
    expect(texts(shell, ".why")).toEqual([
      "A decoder action is running.",
      "A decoder action is running.",
    ]);

    await said(shell, setup("461"), { addr: "461", action: "adjust", state: "done" });
    expect(buttons(shell).some((one) => one.disabled)).toBe(false);
    expect(found(shell, ".why")).toBeNull();
  });
});

describe("the setup row", () => {
  it("says a setup running under the Setup button", async () => {
    const shell = await opened();
    await said(shell, setup("460"), { addr: "460", action: "setup", state: "running" });
    expect(text(shell, ".setup .state")).toBe("Setup on the programming track: running");
    expect(found(shell, ".setup .state")!.classList.contains("trouble")).toBe(false);
    expect(found(shell, ".setup .detail")).toBeNull();
    expect(found(shell, ".top-speed .state")).toBeNull();
  });

  it("says an adjustment done, and its detail, under the Top speed button", async () => {
    store.decoders = { "460": SET };
    const shell = await opened();
    await said(shell, setup("460"), {
      addr: "460",
      action: "adjust",
      state: "done",
      detail: "CV 5 from 255 to 84",
    });
    expect(text(shell, ".top-speed .state")).toBe("Adjustment on the main: done");
    expect(text(shell, ".top-speed .detail")).toBe("CV 5 from 255 to 84");
    expect(found(shell, ".setup .state")).toBeNull();
  });

  it("says a setup failed, and why", async () => {
    const shell = await opened();
    await said(shell, setup("460"), {
      addr: "460",
      action: "setup",
      state: "failed",
      detail: "reading CV 29: no acknowledgement",
    });
    expect(text(shell, ".setup .state.trouble")).toBe("Setup on the programming track: failed");
    expect(text(shell, ".setup .detail")).toBe("reading CV 29: no acknowledgement");
  });

  it("shows another address's row nowhere here", async () => {
    const shell = await opened();
    await said(shell, setup("461"), { addr: "461", action: "setup", state: "running" });
    expect(found(shell, ".state")).toBeNull();
  });

  it("goes when the row is cleared", async () => {
    const shell = await opened();
    await said(shell, setup("460"), { addr: "460", action: "setup", state: "running" });
    Broker.last!.saysRaw(setup("460"), "");
    await settled(shell);
    expect(found(shell, ".state")).toBeNull();
  });
});

describe("the record read again", () => {
  it("when an action ends done", async () => {
    store.decoders = { "460": UNSET };
    const shell = await opened();
    await said(shell, curve("460"), CURVE());
    expect(text(shell, ".setup .line")).toBe("Not set up");

    store.decoders = { "460": SET };
    await said(shell, setup("460"), { addr: "460", action: "setup", state: "done" });
    expect(text(shell, ".setup .line")).toBe("Set up, lenz-silver-plus-mini");
    expect(texts(shell, "sl-button")).toEqual(["Set up again", "Adjust top speed"]);
  });
});

describe("the make chosen", () => {
  it("stays after a failed setup, and goes when another car is chosen", async () => {
    const shell = await opened();
    await said(shell, MAKES_ROW, MAKES);
    await said(shell, curve("460"), CURVE());
    await picked(shell, "nmra");
    await pressed(shell, "set-up");
    await said(shell, setup("460"), { addr: "460", action: "setup", state: "failed" });
    expect(found<HTMLSelectElement>(shell, "sl-select.next-make")!.value).toBe("nmra");

    await chosen(shell, "Re 460 003");
    expect(found<HTMLSelectElement>(shell, "sl-select.next-make")!.value).toBe("recognise");
  });
});

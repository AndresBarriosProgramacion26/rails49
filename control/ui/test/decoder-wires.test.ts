// @vitest-environment happy-dom

/**
 * The car editor's Decoder section in the whole app (ui/STOCK.md, #1777):
 * one test for each wire between the section and the session. The stock view
 * shows what `Decoders` answers for the car's address, a CV press reaches the
 * bus and its answer comes back, and a decoder press reaches the bus.
 *
 * What the section shows for a status is `decoder.test.ts`'s,
 * `decoder-setup-section.test.ts`'s and `cv-section.test.ts`'s, each with the
 * section mounted alone.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import "../src/ui/tc-app.js";
import type { TcApp } from "../src/ui/tc-app.js";
import type { TcCv } from "../src/ui/tc-cv.js";
import type { TcDecoder } from "../src/ui/tc-decoder.js";
import type { TcDecoderSetup } from "../src/ui/tc-decoder-setup.js";
import { mounted, serving, settled, stocking, tabbed } from "./support/shell.js";
import {
  brokering,
  DERIVES,
  loads,
  said,
  stored,
  unbrokered,
  written,
} from "./support/session.js";

beforeEach(() => {
  brokering();
  serving({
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

const CURVE = "tc49/curves/state/curve/460";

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

/** The car editor's decoder section, `null` where it shows none. */
function decoder(shell: TcApp): TcDecoder | null {
  return stocking(shell).renderRoot.querySelector("tc-decoder");
}

describe("the decoder section's wires", () => {
  it("show the status of the car's address, between the car's fields and Different from the model", async () => {
    const shell = await opened();
    await said(shell, CURVE, { addr: "460", top: 434, measured: 100, measurements: 7 });

    const editor = stocking(shell).renderRoot.querySelector(".car-editor")!;
    const order = [...editor.children].map((one) => one.className);
    const at = order.indexOf("sec car-decoder");
    expect(order[at - 1]).toBe("grid");
    expect(order[at + 1]).toBe("sec different");
    expect(editor.querySelector(".car-decoder h3")!.textContent).toBe("Decoder");
    expect(decoder(shell)!.addr).toBe("460");
    expect(decoder(shell)!.status).toMatchObject({ top: 434, measured: 100, count: 7, writes: 1 });
    expect(decoder(shell)!.maxSpeed).toBe(75);

    await chosen(shell, "Re 460 003");
    expect(decoder(shell)!.addr).toBe("461");
    expect(decoder(shell)!.status.top).toBeNull();
    expect(decoder(shell)!.maxSpeed).toBe(160);

    await chosen(shell, "Re 460 002");
    expect(decoder(shell)).toBeNull();
    await chosen(shell, "EW IV B 1");
    expect(decoder(shell)).toBeNull();
  });

  it("take a CV press to the bus, and its answer back", async () => {
    const shell = await opened();
    const cv = decoder(shell)!.renderRoot.querySelector<TcCv>("tc-cv")!;
    const number = cv.renderRoot.querySelector<HTMLInputElement>("sl-input.cv")!;
    number.value = "8";
    number.dispatchEvent(new Event("sl-change"));
    await settled(shell);
    cv.renderRoot.querySelector<HTMLButtonElement>("sl-button.read")!.click();
    await settled(shell);

    const [request] = written() as { topic: string; payload: { id: string } }[];
    expect(request).toEqual({
      topic: "tc49/layout/cv_wanted",
      payload: { id: expect.any(String), track: "programming", cv: 8 },
    });

    await said(shell, "tc49/layout/cv_answered", { id: request!.payload.id, cv: 8, value: 151 });
    expect(cv.renderRoot.querySelector("p.answer")!.textContent!.trim()).toBe("CV 8 is 151.");
  });

  it("take a decoder press to the bus", async () => {
    const shell = await opened();
    await said(shell, CURVE, { addr: "460", top: 434 });
    const part = decoder(shell)!.renderRoot.querySelector<TcDecoderSetup>("tc-decoder-setup")!;
    part.renderRoot.querySelector<HTMLButtonElement>("sl-button.set-up")!.click();
    await settled(shell);

    expect(written()).toEqual([
      { topic: "tc49/curves/decoder_wanted", payload: { addr: "460", action: "setup" } },
    ]);
  });
});

// @vitest-environment happy-dom

/**
 * Turning the box off from the settings dialog (#745).
 *
 * Two parts. The model against a fake `fetch`, because what it reads out of
 * the installation's answers — a yes only on `200` with `can_turn_off: true`,
 * a refusal's words as written — has nothing to do with the dialog. Then the
 * dialog through the app, which draws a **Shutdown** section only where the
 * installation says yes and sends only once the track is dead, draining it
 * first where it has power (#899, ADR-0085 decision 5).
 *
 * And the release the box offers an update to (#1259): the model reads it off
 * the same `GET /box`, and the band shows a press for it while there is one.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { LookBandPress } from "@rails49/look";
import { press as pressOn } from "@rails49/look/testing";

import "../src/ui/tc-app.js";
import { canTurnOff, turnOff, update, UPDATE_MS } from "../src/model/box.js";
import type { TcApp } from "../src/ui/tc-app.js";
import type { TcSettings } from "../src/ui/tc-settings.js";
import {
  band,
  mounted,
  type Reply,
  sections,
  serving,
  settingsOpened,
  settled,
} from "./support/shell.js";
import {
  brokering,
  DERIVES,
  joined,
  said,
  STOCK,
  stored,
  unbrokered,
  written,
} from "./support/session.js";

const POWER = "tc49/layout/state/power";
const POWER_WANTED = "tc49/layout/power_wanted";

/** A `fetch` that answers every call with `status` and `body`, and the calls
 *  it was given. */
function answering(status: number, body: string): { path: string; method: string }[] {
  const calls: { path: string; method: string }[] = [];
  globalThis.fetch = ((path: string, init?: RequestInit) => {
    calls.push({ path, method: init?.method ?? "GET" });
    return Promise.resolve(new Response(body, { status }));
  }) as typeof fetch;
  return calls;
}

/** A `fetch` that rejects, which is what nothing answering looks like. */
function rejecting(): void {
  globalThis.fetch = (() =>
    Promise.reject(new TypeError("Failed to fetch"))) as unknown as typeof fetch;
}

describe("whether the box can be turned off", () => {
  it("is yes on a 200 saying it can", async () => {
    const calls = answering(200, '{"can_turn_off": true}');

    expect(await canTurnOff()).toBe(true);
    expect(calls).toEqual([{ path: "/box", method: "GET" }]);
  });

  it("is no on a 200 saying it cannot", async () => {
    answering(200, '{"can_turn_off": false}');

    expect(await canTurnOff()).toBe(false);
  });

  it("is no on a status that is not ok", async () => {
    answering(404, '{"can_turn_off": true}');

    expect(await canTurnOff()).toBe(false);
  });

  /** What vite answers at `localhost`: its own page, under a 200. */
  it("is no on a 200 that is not JSON", async () => {
    answering(200, "<!doctype html><html></html>");

    expect(await canTurnOff()).toBe(false);
  });

  it("is no on JSON of another shape", async () => {
    answering(200, '{"can_turn_off": "yes"}');
    expect(await canTurnOff()).toBe(false);

    answering(200, "true");
    expect(await canTurnOff()).toBe(false);
  });

  it("is no where nothing answers", async () => {
    rejecting();

    expect(await canTurnOff()).toBe(false);
  });
});

describe("the release the box offers an update to (#1259)", () => {
  it("is the release on a 200 naming one", async () => {
    const calls = answering(200, '{"can_turn_off": true, "update": "2026.11.2"}');

    expect(await update()).toBe("2026.11.2");
    expect(calls).toEqual([{ path: "/box", method: "GET" }]);
  });

  it("is null on a 200 naming none", async () => {
    answering(200, '{"can_turn_off": true, "update": null}');

    expect(await update()).toBeNull();
  });

  it("is null on a status that is not ok", async () => {
    answering(404, '{"update": "2026.11.2"}');

    expect(await update()).toBeNull();
  });

  it("is null on a body with no update", async () => {
    answering(200, '{"can_turn_off": true}');

    expect(await update()).toBeNull();
  });

  /** What vite answers at `localhost`: its own page, under a 200. */
  it("is null on a 200 that is not JSON", async () => {
    answering(200, "<!doctype html><html></html>");

    expect(await update()).toBeNull();
  });

  it("is null where nothing answers", async () => {
    rejecting();

    expect(await update()).toBeNull();
  });
});

describe("asking for the box to be turned off", () => {
  it("is nothing to say on a 202", async () => {
    const calls = answering(202, "");

    expect(await turnOff()).toBeNull();
    expect(calls).toEqual([{ path: "/box/off", method: "POST" }]);
  });

  it("is the refusal's words as written", async () => {
    answering(409, "the box is already turning off");

    expect(await turnOff()).toBe("the box is already turning off");
  });

  it("is the rejection's own words where nothing answers", async () => {
    rejecting();

    expect(await turnOff()).toBe("Failed to fetch");
  });
});

/** The installation's yes, which is what a box it runs on answers. */
const CAN = { status: 200, body: '{"can_turn_off": true}' };

/** How often the dialog asked for the box to be turned off. */
let asked: number;

beforeEach(() => {
  brokering();
  asked = 0;
});

afterEach(unbrokered);

/** The toy railroad behind the store, as `brokering` has it, and beside it the
 *  installation answering `box` and counting each `POST /box/off` it answers
 *  with `off`. */
function installed(box: Reply, off: Reply | Promise<Reply> = { status: 202, body: "" }): void {
  serving({
    drawings: ["toy"],
    rosterOf: () => STOCK,
    read: stored,
    review: () => Promise.resolve(DERIVES),
    box: () => box,
    off: () => {
      asked += 1;
      return off;
    },
  });
}

/** An app joined to the broker, with the track reading `power`. */
async function powered(power: "on" | "draining" | "off"): Promise<TcApp> {
  const shell = await joined();
  await said(shell, POWER, { power });
  return shell;
}

function part(dialog: TcSettings): HTMLElement | null {
  return dialog.renderRoot.querySelector<HTMLElement>("div.shutdown");
}

/** One of the Shutdown section's presses, by its class. */
function press(dialog: TcSettings, which: string): HTMLButtonElement | null {
  return dialog.renderRoot.querySelector<HTMLButtonElement>(`div.shutdown sl-button.${which}`);
}

/** What the Shutdown section says beneath its press, `null` where it says nothing. */
function hint(dialog: TcSettings): string | null {
  return dialog.renderRoot.querySelector("div.shutdown .hint")?.textContent?.trim() ?? null;
}

async function pressed(shell: TcApp, dialog: TcSettings, which: string): Promise<void> {
  press(dialog, which)!.click();
  await settled(shell);
}

/** The dialog's tabs as they read, in order. */
function tabs(dialog: TcSettings): string[] {
  return [...dialog.renderRoot.querySelectorAll("sl-tab")].map((tab) => tab.textContent!.trim());
}

/** The tab the dialog shows. */
function shown(dialog: TcSettings): string | null {
  return dialog.renderRoot.querySelector("sl-tab[active]")?.textContent?.trim() ?? null;
}

describe("the dialog's tabs", () => {
  it("are in look's large dialog, which grows with the window (#1250)", async () => {
    const dialog = await settingsOpened(await powered("off"));
    expect(dialog.renderRoot.querySelector("look-dialog")!.getAttribute("size")).toBe("large");
  });

  it("are Railroad, Installation and Backup, with no Shutdown where the box cannot turn off", async () => {
    const shell = await powered("off");

    const dialog = await settingsOpened(shell);

    expect(tabs(dialog)).toEqual(["Railroad", "Installation", "Backup"]);
    expect(sections(dialog, "railroad")).toEqual([
      "Load a railroad",
      "Points (turnouts and slips)",
      "Automatic driving",
    ]);
    expect(sections(dialog, "installation")).toEqual(["Throttles", "Sensors", "Scale"]);
  });

  it("end Installation with Shutdown where the box can turn off (#1238)", async () => {
    installed(CAN);
    const shell = await powered("off");

    const dialog = await settingsOpened(shell);

    expect(tabs(dialog)).toEqual(["Railroad", "Installation", "Backup"]);
    expect(sections(dialog, "installation")).toEqual(["Throttles", "Sensors", "Scale", "Shutdown"]);
  });

  it("say once at the top of Installation that it holds whatever railroad is loaded", async () => {
    const dialog = await settingsOpened(await powered("off"));

    const said = [
      ...dialog.renderRoot.querySelectorAll('sl-tab-panel[name="installation"] .hint'),
    ].filter((hint) => hint.textContent!.includes("whatever railroad is loaded"));

    expect(said).toHaveLength(1);
    expect(said[0]).toBe(
      dialog.renderRoot.querySelector('sl-tab-panel[name="installation"]')!.firstElementChild,
    );
  });

  it("open on Railroad, whichever was shown when the dialog closed", async () => {
    installed(CAN);
    const shell = await powered("off");
    const first = await settingsOpened(shell);
    first.renderRoot.querySelector("sl-tab-group")!.show("installation");
    await settled(shell);
    expect(shown(first)).toBe("Installation");
    first.dispatchEvent(new CustomEvent("settings-closed", { bubbles: true, composed: true }));
    await settled(shell);

    const dialog = await settingsOpened(shell);

    expect(shown(dialog)).toBe("Railroad");
  });

  /** Box was the old name of the Shutdown part (#899), and the throttle
   *  silence's section is Throttles (#1142): no tab or heading is called Box. */
  it("call nothing Box", async () => {
    installed(CAN);
    const shell = await powered("off");

    const dialog = await settingsOpened(shell);

    expect(dialog.renderRoot.textContent).not.toMatch(/\bBox\b/);
  });
});

describe("the dialog's Shutdown section", () => {
  it("is not there where the box answers as localhost does", async () => {
    const shell = await powered("off");

    const dialog = await settingsOpened(shell);

    expect(part(dialog)).toBeNull();
  });

  it("is not there where the installation says no", async () => {
    installed({ status: 200, body: '{"can_turn_off": false}' });
    const shell = await powered("off");

    const dialog = await settingsOpened(shell);

    expect(part(dialog)).toBeNull();
  });

  it("offers the press where the installation says yes", async () => {
    installed(CAN);
    const shell = await powered("off");

    const dialog = await settingsOpened(shell);

    expect(press(dialog, "turn")!.textContent!.trim()).toBe("Turn the server off…");
    expect(press(dialog, "turn")!.hasAttribute("disabled")).toBe(false);
    expect(hint(dialog)).toBeNull();
  });

  it.each(["on", "draining"] as const)("is live while the track reads %s", async (power) => {
    installed(CAN);
    const shell = await powered(power);

    const dialog = await settingsOpened(shell);

    expect(press(dialog, "turn")!.hasAttribute("disabled")).toBe(false);
    expect(hint(dialog)).toBeNull();
  });

  /** Turn off with the track live drains it, and the request goes once the
   *  row reads off (ADR-0085, decision 5). */
  it("drains the track, and sends no request until it reads off", async () => {
    installed(CAN);
    const shell = await powered("on");
    const dialog = await settingsOpened(shell);

    await pressed(shell, dialog, "turn");
    await pressed(shell, dialog, "off");

    expect(written()).toEqual([{ topic: POWER_WANTED, payload: { power: "draining" } }]);
    expect(asked).toBe(0);
    expect(hint(dialog)).toBe("stopping trains…");
    expect(press(dialog, "stop")).not.toBeNull();

    await said(shell, POWER, { power: "draining" });
    expect(asked).toBe(0);
    await said(shell, POWER, { power: "off" });
    await settled(shell);

    expect(asked).toBe(1);
    expect(hint(dialog)).toBe("The server is turning off. Unplug it once its lights go out.");
  });

  it("asks for off at once on the stop sign", async () => {
    installed(CAN);
    const shell = await powered("on");
    const dialog = await settingsOpened(shell);
    await pressed(shell, dialog, "turn");
    await pressed(shell, dialog, "off");

    await pressed(shell, dialog, "stop");

    expect(written()).toEqual([
      { topic: POWER_WANTED, payload: { power: "draining" } },
      { topic: POWER_WANTED, payload: { power: "off" } },
    ]);
  });

  /** Closing the dialog abandons the wait; power stays as it is. */
  it("sends nothing once the dialog is closed while it waits", async () => {
    installed(CAN);
    const shell = await powered("on");
    const dialog = await settingsOpened(shell);
    await pressed(shell, dialog, "turn");
    await pressed(shell, dialog, "off");

    dialog.dispatchEvent(new CustomEvent("settings-closed", { bubbles: true, composed: true }));
    await settled(shell);
    await said(shell, POWER, { power: "off" });
    await settled(shell);

    expect(asked).toBe(0);
    expect(written()).toEqual([{ topic: POWER_WANTED, payload: { power: "draining" } }]);
  });

  it("is dead and says why while the layout has not said", async () => {
    installed(CAN);
    const shell = await mounted();

    const dialog = await settingsOpened(shell);

    expect(press(dialog, "turn")!.hasAttribute("disabled")).toBe(true);
    expect(hint(dialog)).toBe("the layout has not said whether the track has power");
  });

  it("asks again each time the dialog opens", async () => {
    const shell = await powered("off");
    const shut = await settingsOpened(shell);
    expect(part(shut)).toBeNull();
    shut.dispatchEvent(new CustomEvent("settings-closed", { bubbles: true, composed: true }));
    await settled(shell);
    installed(CAN);

    const dialog = await settingsOpened(shell);

    expect(part(dialog)).not.toBeNull();
  });

  it("asks once more, and Cancel sends nothing", async () => {
    installed(CAN);
    const shell = await powered("off");
    const dialog = await settingsOpened(shell);

    await pressed(shell, dialog, "turn");
    expect(part(dialog)!.querySelector(".asking")!.textContent!.trim()).toBe(
      "Every app on this server stops, and starting it again takes a person at the server.",
    );
    await pressed(shell, dialog, "cancel");

    expect(asked).toBe(0);
    expect(press(dialog, "turn")).not.toBeNull();
  });

  it("sends one request on Turn off, and says to unplug once the lights go out", async () => {
    installed(CAN);
    const shell = await powered("off");
    const dialog = await settingsOpened(shell);

    await pressed(shell, dialog, "turn");
    await pressed(shell, dialog, "off");

    expect(asked).toBe(1);
    expect(hint(dialog)).toBe("The server is turning off. Unplug it once its lights go out.");
    expect(press(dialog, "turn")).toBeNull();
  });

  it("drains first where the track got power after the first press", async () => {
    installed(CAN);
    const shell = await powered("off");
    const dialog = await settingsOpened(shell);
    await pressed(shell, dialog, "turn");

    await said(shell, POWER, { power: "on" });
    await pressed(shell, dialog, "off");

    expect(asked).toBe(0);
    expect(written()).toEqual([{ topic: POWER_WANTED, payload: { power: "draining" } }]);
  });

  it("shows a refusal's words and gives the press back", async () => {
    installed(CAN, { status: 409, body: "the box is already turning off" });
    const shell = await powered("off");
    const dialog = await settingsOpened(shell);

    await pressed(shell, dialog, "turn");
    await pressed(shell, dialog, "off");

    expect(part(dialog)!.querySelector(".hint.wrong")!.textContent!.trim()).toBe(
      "the box is already turning off",
    );
    expect(press(dialog, "turn")!.hasAttribute("disabled")).toBe(false);
  });

  it("is dead while the request is out", async () => {
    let answer!: (reply: Reply) => void;
    installed(CAN, new Promise((resolve) => (answer = resolve)));
    const shell = await powered("off");
    const dialog = await settingsOpened(shell);

    await pressed(shell, dialog, "turn");
    await pressed(shell, dialog, "off");

    expect(press(dialog, "turn")!.hasAttribute("disabled")).toBe(true);
    expect(press(dialog, "off")).toBeNull();
    answer({ status: 202, body: "" });
    await settled(shell);
    expect(asked).toBe(1);
  });

  it("keeps the press dead when the dialog is opened again while the request is out", async () => {
    installed(CAN, new Promise(() => {}));
    const shell = await powered("off");
    const shut = await settingsOpened(shell);
    await pressed(shell, shut, "turn");
    await pressed(shell, shut, "off");
    shut.dispatchEvent(new CustomEvent("settings-closed", { bubbles: true, composed: true }));
    await settled(shell);

    const dialog = await settingsOpened(shell);

    expect(press(dialog, "turn")!.hasAttribute("disabled")).toBe(true);
  });
});

/** The band's press for an installation update, `null` where it shows none. */
function offer(shell: TcApp): LookBandPress | null {
  return band(shell).querySelector<LookBandPress>("look-band-press[data-update]");
}

describe("the band's update press (#1259)", () => {
  it("shows with the release in its tooltip while the box offers one", async () => {
    installed({ status: 200, body: '{"can_turn_off": true, "update": "2026.11.2"}' });

    const shell = await mounted("run");

    expect(offer(shell)!.word).toBe("Update");
    expect(offer(shell)!.label).toBe("Update to 2026.11.2 is available");
  });

  it("is not there where the box offers none", async () => {
    installed({ status: 200, body: '{"can_turn_off": true, "update": null}' });

    expect(offer(await mounted("run"))).toBeNull();
  });

  it("is not there where the box answers as localhost does", async () => {
    expect(offer(await mounted("run"))).toBeNull();
  });

  /** A page left open: an hour after it loaded the app asks again, and the
   *  press follows the answer. */
  it("follows the box's answer an hour after load", async () => {
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
    try {
      installed({ status: 200, body: '{"update": null}' });
      const shell = await mounted("run");
      expect(offer(shell)).toBeNull();

      installed({ status: 200, body: '{"update": "2026.11.2"}' });
      await vi.advanceTimersByTimeAsync(UPDATE_MS);
      await settled(shell);

      expect(offer(shell)!.label).toBe("Update to 2026.11.2 is available");
    } finally {
      vi.useRealTimers();
    }
  });

  it("opens the box's status page in a new tab", async () => {
    installed({ status: 200, body: '{"update": "2026.11.2"}' });
    const shell = await mounted("run");
    const opened: unknown[][] = [];
    const was = window.open;
    window.open = ((...args: unknown[]) => {
      opened.push(args);
      return null;
    }) as typeof window.open;

    try {
      pressOn(offer(shell)!);
    } finally {
      window.open = was;
    }

    expect(opened).toEqual([["/box/", "_blank"]]);
  });
});

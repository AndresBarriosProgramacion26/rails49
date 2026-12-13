// @vitest-environment happy-dom

/**
 * The Settings dialog's Scale section sets the installation's scale (#1479):
 * its select shows `scale` off `tc49/layout/state/settings` (#1467), and a
 * choice publishes `tc49/layout/settings_wanted` carrying the scale alone.
 * What a choice sends is `scaleChange`'s (`settings.test.ts`); this is the
 * dialog through the app.
 */

import { afterEach, beforeEach, describe, expect, it } from "vitest";

import "../src/ui/tc-app.js";
import type { TcApp } from "../src/ui/tc-app.js";
import type { TcSettings } from "../src/ui/tc-settings.js";
import { sections, settingsOpened, settled } from "./support/shell.js";
import { brokering, joined, said, unbrokered, written } from "./support/session.js";

beforeEach(brokering);

afterEach(unbrokered);

const STATE_SETTINGS = "tc49/layout/state/settings";
const SETTINGS_WANTED = "tc49/layout/settings_wanted";

const ROW: Record<string, unknown> = {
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

function select(dialog: TcSettings): HTMLSelectElement {
  return dialog.renderRoot.querySelector<HTMLSelectElement>("div.scale sl-select.scale")!;
}

/** The app joined, the layout saying `row`, the dialog up. */
async function heard(row = ROW): Promise<{ shell: TcApp; dialog: TcSettings }> {
  const shell = await joined();
  await said(shell, STATE_SETTINGS, row);
  return { shell, dialog: await settingsOpened(shell) };
}

/** `scale` chosen in the select, as a change. */
async function chosen(shell: TcApp, dialog: TcSettings, scale: string): Promise<void> {
  const one = select(dialog);
  one.value = scale;
  one.dispatchEvent(new Event("sl-change"));
  await settled(shell);
}

/** The hint beneath the select saying the row is unheard, or `null`. */
function unheard(dialog: TcSettings): string | null {
  return dialog.renderRoot.querySelector("div.scale p.hint.unheard")?.textContent ?? null;
}

describe("the Scale section", () => {
  it("comes after Sensors in Installation", async () => {
    const { dialog } = await heard();
    expect(sections(dialog, "installation")).toEqual(["Throttles", "Sensors", "Scale"]);
  });

  it("shows the row's scale and offers the eight in order", async () => {
    const { dialog } = await heard();
    expect(select(dialog).value).toBe("N");
    expect(select(dialog).disabled).toBe(false);
    const options = [...select(dialog).querySelectorAll("sl-option")];
    const scales = ["Z", "N", "TT", "H0", "S", "0", "1", "G"];
    expect(options.map((one) => one.getAttribute("value"))).toEqual(scales);
    expect(options.map((one) => one.textContent!.trim())).toEqual(scales);
    expect(unheard(dialog)).toBeNull();
  });

  it("publishes a choice as the scale alone", async () => {
    const { shell, dialog } = await heard();
    await chosen(shell, dialog, "H0");
    expect(written()).toEqual([{ topic: SETTINGS_WANTED, payload: { scale: "H0" } }]);
  });

  it("publishes nothing for the scale it shows", async () => {
    const { shell, dialog } = await heard();
    await chosen(shell, dialog, "N");
    expect(written()).toEqual([]);
  });

  it("leaves the dialog open when its list closes", async () => {
    const { shell, dialog } = await heard();
    select(dialog).dispatchEvent(new Event("sl-after-hide", { bubbles: true, composed: true }));
    await settled(shell);
    expect(dialog.open).toBe(true);
    expect(select(dialog)).not.toBeNull();
  });

  it("is dead with a hint while the row carries no scale it can read", async () => {
    const { scale: _, ...missing } = ROW;
    for (const row of [missing, { ...ROW, scale: "HO" }]) {
      const { dialog } = await heard(row);
      expect(select(dialog).disabled).toBe(true);
      expect(unheard(dialog)).toBe("the layout has not said its settings");
      unbrokered();
      brokering();
    }
  });
});

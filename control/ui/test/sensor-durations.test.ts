// @vitest-environment happy-dom

/**
 * The Settings dialog's Sensors section sets the confirm time and the clear
 * hold (#1455): each field shows its value off `tc49/layout/state/settings`,
 * and a commit publishes `tc49/layout/settings_wanted` carrying that field
 * alone. What a commit sends and refuses is `settingChange`'s
 * (`settings.test.ts`); this is the dialog through the app.
 */

import { afterEach, beforeEach, describe, expect, it } from "vitest";

import "../src/ui/tc-app.js";
import type { TcApp } from "../src/ui/tc-app.js";
import type { TcSettings } from "../src/ui/tc-settings.js";
import { settingsOpened, settled } from "./support/shell.js";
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
};

function field(dialog: TcSettings, kind: string): HTMLInputElement {
  return dialog.renderRoot.querySelector<HTMLInputElement>(`div.sensors sl-input.${kind}`)!;
}

async function committed(
  shell: TcApp,
  dialog: TcSettings,
  kind: string,
  typed: string,
): Promise<void> {
  const input = field(dialog, kind);
  input.value = typed;
  input.dispatchEvent(new Event("sl-change"));
  await settled(shell);
}

/** The app joined, the layout saying `row`, the dialog up. */
async function heard(row = ROW): Promise<{ shell: TcApp; dialog: TcSettings }> {
  const shell = await joined();
  await said(shell, STATE_SETTINGS, row);
  return { shell, dialog: await settingsOpened(shell) };
}

describe("the confirm time and the clear hold", () => {
  it("come between the sensor silence and the arrival allowance", async () => {
    const { dialog } = await heard();
    const inputs = [...dialog.renderRoot.querySelectorAll("div.sensors sl-input")];
    expect(inputs.map((input) => input.className)).toEqual([
      "silence",
      "confirm",
      "hold",
      "allowance",
    ]);
  });

  it("show the values state/settings says", async () => {
    const { dialog } = await heard();
    expect(field(dialog, "confirm").value).toBe("0.3");
    expect(field(dialog, "confirm").disabled).toBe(false);
    expect(field(dialog, "hold").value).toBe("1");
    expect(field(dialog, "hold").disabled).toBe(false);
  });

  it("publishes a commit in the confirm time as one confirm_time field", async () => {
    const { shell, dialog } = await heard();
    await committed(shell, dialog, "confirm", "0.5");
    expect(written()).toEqual([{ topic: SETTINGS_WANTED, payload: { confirm_time: 0.5 } }]);
  });

  it("publishes a commit in the clear hold as one clear_hold field", async () => {
    const { shell, dialog } = await heard();
    await committed(shell, dialog, "hold", "0");
    expect(written()).toEqual([{ topic: SETTINGS_WANTED, payload: { clear_hold: 0 } }]);
  });

  it("disables only the input whose field state/settings does not carry", async () => {
    const { confirm_time: _, ...row } = ROW;
    const { dialog } = await heard(row);
    expect(field(dialog, "confirm").disabled).toBe(true);
    expect(field(dialog, "hold").disabled).toBe(false);
    expect(field(dialog, "silence").disabled).toBe(false);
    expect(field(dialog, "allowance").disabled).toBe(false);
  });

  it("disables only the clear hold where state/settings carries no clear_hold", async () => {
    const { clear_hold: _, ...row } = ROW;
    const { dialog } = await heard(row);
    expect(field(dialog, "hold").disabled).toBe(true);
    expect(field(dialog, "confirm").disabled).toBe(false);
    expect(field(dialog, "silence").disabled).toBe(false);
    expect(field(dialog, "allowance").disabled).toBe(false);
  });
});

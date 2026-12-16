// @vitest-environment happy-dom

/**
 * A block's length that occupancy measures, from `state/block_lengths` off
 * the bus to the Length field of the block's properties (#1900). The dialog
 * alone is `properties.test.ts` and the row alone `session.test.ts`; this is
 * the path between them, which is why it is a DOM suite.
 */

import { afterEach, beforeEach, describe, expect, it } from "vitest";

import "../src/ui/tc-app.js";
import type { TcApp } from "../src/ui/tc-app.js";
import type { TcProperties } from "../src/ui/tc-properties.js";
import type SlInput from "@shoelace-style/shoelace/dist/components/input/input.js";
import { editing, inside, session, settled, shows } from "./support/shell.js";
import { brokering, joined, said, unbrokered } from "./support/session.js";

const BLOCK_LENGTHS = "tc49/layout/state/block_lengths";

beforeEach(brokering);

afterEach(unbrokered);

/** The Length field of block `a`'s properties, opened the way the
 *  `Properties…` command opens them. */
async function length(shell: TcApp): Promise<SlInput> {
  session(shell).select(["a"]);
  editing(shell).editSelected();
  await settled(shell);
  const dialog = inside(shell, "tc-properties") as TcProperties;
  return [...dialog.renderRoot.querySelectorAll<SlInput>("sl-input")].find(
    (input) => input.label === "Length",
  )!;
}

/** An app joined to the toy railroad, showing the Edit view. */
async function editor(): Promise<TcApp> {
  const shell = await joined();
  await shows(shell, "edit");
  return shell;
}

describe("a published block length", () => {
  it("is shown read-only in the block's properties", async () => {
    const shell = await editor();
    await said(shell, BLOCK_LENGTHS, { at: 1, lengths: { a: 1240 } });

    const field = await length(shell);

    expect(field.value).toBe("1240");
    expect(field.readonly).toBe(true);
    expect(field.helpText).toBe("Occupancy measures this block.");
  });

  it("leaves a block the row does not name its typed field", async () => {
    const shell = await editor();
    await said(shell, BLOCK_LENGTHS, { at: 1, lengths: { b: 2380 } });

    const field = await length(shell);

    expect(field.readonly).toBe(false);
    expect(field.value).toBe("0");
  });

  it("goes when a new row leaves the block out, and the field is typed again", async () => {
    const shell = await editor();
    await said(shell, BLOCK_LENGTHS, { at: 1, lengths: { a: 1240 } });
    await length(shell);

    await said(shell, BLOCK_LENGTHS, { at: 2, lengths: {} });

    const dialog = inside(shell, "tc-properties") as TcProperties;
    const field = [...dialog.renderRoot.querySelectorAll<SlInput>("sl-input")].find(
      (input) => input.label === "Length",
    )!;
    expect(field.readonly).toBe(false);
    expect(field.value).toBe("0");
  });
});

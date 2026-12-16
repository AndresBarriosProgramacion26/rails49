// @vitest-environment happy-dom

/**
 * A `state/block_lengths` row said on the bus, and the Length field of a
 * block's properties in the Edit view (#1900): a block the row names, one it
 * does not name, and a block a new row leaves out.
 */

import { afterEach, beforeEach, describe, expect, it } from "vitest";

import "../src/ui/tc-app.js";
import type { TcApp } from "../src/ui/tc-app.js";
import type { TcProperties } from "../src/ui/tc-properties.js";
import type SlInput from "@shoelace-style/shoelace/dist/components/input/input.js";
import { editing, inside, session, settled, shows } from "./support/shell.js";
import { brokering, joined, loads, said, unbrokered } from "./support/session.js";

const BLOCK_LENGTHS = "tc49/occupancy/state/block_lengths";

beforeEach(brokering);

afterEach(unbrokered);

/** Block `a`'s properties, opened the way the `Properties…` command opens
 *  them. */
async function open(shell: TcApp): Promise<void> {
  session(shell).select(["a"]);
  editing(shell).editSelected();
  await settled(shell);
}

/** The Length field of the open properties dialog. */
function length(shell: TcApp): SlInput {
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

    await open(shell);
    const field = length(shell);

    expect(field.value).toBe("1240");
    expect(field.readonly).toBe(true);
    expect(field.helpText).toBe("Occupancy measures this block.");
  });

  it("leaves a block the row does not name its typed field", async () => {
    const shell = await editor();
    await said(shell, BLOCK_LENGTHS, { at: 1, lengths: { b: 2380 } });

    await open(shell);
    const field = length(shell);

    expect(field.readonly).toBe(false);
    expect(field.value).toBe("0");
  });

  it("goes when a new row leaves the block out, and the field is typed again", async () => {
    const shell = await editor();
    await said(shell, BLOCK_LENGTHS, { at: 1, lengths: { a: 1240 } });
    await open(shell);

    await said(shell, BLOCK_LENGTHS, { at: 2, lengths: {} });

    const field = length(shell);
    expect(field.readonly).toBe(false);
    expect(field.value).toBe("0");
  });

  it("is not shown on a drawing open while no railroad is loaded", async () => {
    const shell = await editor();
    await loads(shell, "");
    session(shell).reset({
      drawing: "unsaved",
      symbols: { a: { kind: "block", at: [0, 0], length: 900 } },
      wires: [],
    });
    await said(shell, BLOCK_LENGTHS, { at: 1, lengths: { a: 1240 } });

    await open(shell);

    expect(length(shell).readonly).toBe(false);
    expect(length(shell).value).toBe("900");
  });
});

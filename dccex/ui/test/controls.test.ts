/**
 * The journal view's controls, mounted: what each one offers and what pressing
 * it hands up.
 *
 * The words and the periods are the reading module's and are run through it
 * (`tests/ui/test_incidents.py`); what is asserted here is that a press hands
 * its answer up and keeps none of its own, and that the download points at
 * the face's own address.
 */

import type SlOption from "@shoelace-style/shoelace/dist/components/option/option.js";
import type SlSelect from "@shoelace-style/shoelace/dist/components/select/select.js";
import type SlSwitch from "@shoelace-style/shoelace/dist/components/switch/switch.js";
import { expect, test } from "vitest";

import { JOURNAL_PATH } from "../src/face.js";
import { DccexControls } from "../src/ui/dccex-controls.js";
import { all, mounted, part, press, reads } from "./mounted.js";

/** The periods one journal offers: the three spans, and the two builds in
 * it. */
const CHOICES = [
  "all",
  "last day",
  "last 7 days",
  "v5.6.4-rails49.6",
  "v5.6.4-rails49.1",
];

/** The period chooser, drawn. */
async function chooser(drawn: DccexControls): Promise<SlSelect> {
  const select = part(drawn, ".choices") as SlSelect;
  // The select reads its options when they reach its slot, a turn after it
  // drew.
  await new Promise((later) => setTimeout(later));
  await select.updateComplete;
  return select;
}

/** The option in the chooser that reads `choice`. */
function option(drawn: DccexControls, choice: string): SlOption {
  const found = [
    ...drawn.renderRoot.querySelectorAll<SlOption>(".choices sl-option"),
  ].find((drawnOption) => drawnOption.textContent?.trim() === choice);
  if (found === undefined) {
    throw new Error(`no option reads ${choice}`);
  }
  return found;
}

/** The controls, and everything a press of them handed up. */
async function controls(
  given: Partial<DccexControls> = {},
): Promise<{
  drawn: DccexControls;
  picked: string[];
  toggled: boolean[];
  reloaded: number;
}> {
  const picked: string[] = [];
  const toggled: boolean[] = [];
  let reloaded = 0;
  const drawn = new DccexControls();
  drawn.choices = CHOICES;
  drawn.choice = "all";
  drawn.picks = (choice: string) => {
    picked.push(choice);
  };
  drawn.toggles = (routine: boolean) => {
    toggled.push(routine);
  };
  drawn.reloads = () => {
    reloaded += 1;
  };
  Object.assign(drawn, given);
  await mounted(drawn);
  return {
    drawn,
    picked,
    toggled,
    // The count is read after the presses below rather than before them, so
    // it is read off the helper rather than copied out of it.
    get reloaded(): number {
      return reloaded;
    },
  };
}

test("the periods are one chooser: the spans and the builds in the file", async () => {
  const { drawn } = await controls();
  expect(all(drawn, ".choices sl-option")).toStrictEqual(CHOICES);
});

test("the period being read is the one the chooser shows", async () => {
  const { drawn } = await controls({ choice: "last day" });
  const shown = (await chooser(drawn)).selectedOptions;
  expect(shown.map((chosen) => chosen.textContent?.trim())).toStrictEqual([
    "last day",
  ]);
});

test("choosing a period hands it up and keeps none of its own", async () => {
  const { drawn, picked } = await controls();
  const select = await chooser(drawn);
  select.value = option(drawn, "v5.6.4-rails49.6").value;
  select.dispatchEvent(new CustomEvent("sl-change"));
  expect(picked).toStrictEqual(["v5.6.4-rails49.6"]);
  expect(drawn.choice).toBe("all");
});

test("the toggle hands up whether the routine lines are wanted", async () => {
  const { drawn, toggled } = await controls();
  const toggle = part(drawn, ".toggle") as SlSwitch;
  await toggle.updateComplete;
  expect(toggle.checked).toBe(false);
  toggle.click();
  expect(toggled).toStrictEqual([true]);
});

test("a toggle the view says is on is drawn on", async () => {
  const { drawn } = await controls({ routine: true });
  expect((part(drawn, ".toggle") as SlSwitch).checked).toBe(true);
});

test("the reload asks the view for the journal again", async () => {
  const asked = await controls();
  press(asked.drawn, ".reloads");
  press(asked.drawn, ".reloads");
  expect(asked.reloaded).toBe(2);
});

test("the size is the file's, and blank where none was served", async () => {
  expect(reads((await controls({ bytes: 1500 })).drawn, ".size")).toBe("1.5 kB");
  expect(reads((await controls()).drawn, ".size")).toBe("");
});

test("the download is a link to the face's own address", async () => {
  const link = part((await controls()).drawn, ".downloads");
  expect(link.getAttribute("href")).toBe(JOURNAL_PATH);
  expect(link.hasAttribute("download")).toBe(true);
});

test("controls nobody handed anything to press nothing", async () => {
  // Which period is read and when the journal is asked for are the view's: a
  // control that answered for itself would draw one period while the table
  // counted another.
  const drawn = await mounted(new DccexControls());
  press(drawn, ".reloads");
  expect(all(drawn, ".choices sl-option")).toStrictEqual([]);
});

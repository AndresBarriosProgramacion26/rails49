// @vitest-environment happy-dom

/**
 * The speed graph's horizontal axis (#1646): time, model mm or prototype m,
 * and the lines under the graph in the same unit. *Model, mm* is dead for a
 * model with no scale.
 */

import type SlRadioButton from "@shoelace-style/shoelace/dist/components/radio-button/radio-button.js";
import type SlRadioGroup from "@shoelace-style/shoelace/dist/components/radio-group/radio-group.js";
import { afterEach, describe, expect, it } from "vitest";

import "../src/ui/tc-speed-graph.js";
import type { TcSpeedGraph } from "../src/ui/tc-speed-graph.js";
import { named } from "./support/named.js";

const MOTION = { acceleration: 30, deceleration: 45, max_speed: 120, full_power: 50 };

afterEach(() => {
  document.body.replaceChildren();
});

async function drawn(ratio: number | null): Promise<TcSpeedGraph> {
  const graph = document.createElement("tc-speed-graph");
  graph.motion = MOTION;
  graph.asked = 80;
  graph.ratio = ratio;
  document.body.append(graph);
  await graph.updateComplete;
  return graph;
}

/** An axis chosen, as the radio group says a person chose it. */
async function chosen(graph: TcSpeedGraph, axis: string): Promise<void> {
  const group = part<SlRadioGroup>(graph, "sl-radio-group");
  group.value = axis;
  group.dispatchEvent(new CustomEvent("sl-change"));
  await graph.updateComplete;
}

function part<T extends HTMLElement = HTMLElement>(
  graph: TcSpeedGraph,
  selector: string,
): T {
  return graph.shadowRoot!.querySelector<T>(selector)!;
}

/** The horizontal axis's numbers and the three lines' amounts. */
function said(graph: TcSpeedGraph): string[] {
  const along = [...graph.shadowRoot!.querySelectorAll("text.along")];
  return [
    along.at(-1)!.textContent!,
    ...[".up", ".stop"].map((one) => part(graph, one).textContent!),
  ];
}

describe("the speed graph's lines", () => {
  it("are the speed and the speed asked, and no other (#1648)", async () => {
    const graph = await drawn(87);
    const lines = [...graph.shadowRoot!.querySelectorAll("polyline")];
    expect(lines.map((one) => one.getAttribute("class"))).toEqual(["asked", "speed"]);
  });
});

describe("the speed graph's axis", () => {
  it("is a choice named Horizontal axis", async () => {
    const graph = await drawn(87);
    expect(named<SlRadioGroup>(graph.shadowRoot!, "Horizontal axis")?.value).toBe("time");
  });

  it("opens on time, in s", async () => {
    const graph = await drawn(87);
    expect(part<SlRadioGroup>(graph, "sl-radio-group").value).toBe("time");
    for (const one of said(graph)) expect(one).toMatch(/^[\d.]+ s$/);
  });

  it("reads mm for the model and m for the prototype", async () => {
    const graph = await drawn(87);
    for (const [axis, unit] of [
      ["model", "mm"],
      ["prototype", "m"],
    ]) {
      await chosen(graph, axis);
      for (const one of said(graph)) expect(one).toMatch(new RegExp(`^[\\d.]+ ${unit}$`));
    }
  });

  it("says a model distance as the prototype's ÷ the ratio, in mm", async () => {
    const graph = await drawn(87);
    await chosen(graph, "prototype");
    const metres = parseFloat(part(graph, ".stop").textContent!);
    await chosen(graph, "model");
    const mm = parseFloat(part(graph, ".stop").textContent!);
    expect(Math.abs(mm - (metres / 87) * 1000)).toBeLessThanOrEqual(1);
  });

  it("asks the speed it is given", async () => {
    const graph = await drawn(87);
    expect(part(graph, ".key.speed dt").textContent).toContain("80 km/h");
  });

  it("has Model, mm dead for a model with no scale, and says why", async () => {
    const graph = await drawn(null);
    expect(part<SlRadioButton>(graph, 'sl-radio-button[data-axis="model"]').disabled).toBe(true);
    expect(part(graph, ".why").textContent).toContain("no scale");
    expect((await drawn(87)).shadowRoot!.querySelector(".why")).toBeNull();
  });
});

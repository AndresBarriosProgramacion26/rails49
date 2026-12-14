/**
 * A Shoelace control found by the name a screen reader reads for it: its
 * `label`, the text in its label slot, or, for a switch or a button, its own
 * text without what is `aria-hidden`. An `aria-label` on the host is not read:
 * it does not name the control inside the host's shadow root.
 */

const CONTROLS =
  "sl-input, sl-textarea, sl-select, sl-switch, sl-radio-group, sl-range, sl-button, sl-icon-button";

/** The name a screen reader reads for a Shoelace control. */
export function nameOf(control: Element): string {
  const label = control.getAttribute("label");
  if (label !== null) return label;
  const slotted = control.querySelector(':scope > [slot="label"]');
  if (slotted !== null) return slotted.textContent!.trim();
  if (control.localName === "sl-switch" || control.localName === "sl-button") {
    return spoken(control).replace(/\s+/g, " ").trim();
  }
  return "";
}

/** The control under `within` whose name is `name`, `undefined` for none. */
export function named<T extends HTMLElement = HTMLElement>(
  within: Element | DocumentFragment,
  name: string,
): T | undefined {
  return [...within.querySelectorAll<T>(CONTROLS)].find((one) => nameOf(one) === name);
}

function spoken(node: Node): string {
  if (node instanceof Element && node.getAttribute("aria-hidden") === "true") return "";
  if (node.nodeType === Node.TEXT_NODE) return node.textContent ?? "";
  return [...node.childNodes].map(spoken).join("");
}

// @vitest-environment happy-dom

/**
 * The app: one railroad and two views of it (#167, ADR-0038).
 *
 * A DOM test, because what is under test is the frame — which view is on
 * screen, what the two rows of chrome say about it, and that the railroad
 * survives the switch. What each view then does with the railroad is that
 * view's own suite.
 */

import { afterEach, beforeEach, describe, expect, it } from "vitest";

import "../src/ui/tc-app.js";
import type { Drawing } from "../src/model/drawing.js";
import { hashOf, shut, viewOf, VIEWS } from "../src/model/views.js";
import type { TcApp } from "../src/ui/tc-app.js";
import {
  band,
  editing,
  mounted,
  rail,
  serving,
  session,
  settled,
  shows,
} from "./support/shell.js";
import { loads } from "./support/session.js";

/** A drawing a red pin short of nothing, one per name the store has. */
function stored(name: string): Drawing {
  return {
    drawing: name,
    symbols: { e1: { kind: "terminal", at: [0, 0] } },
    wires: [],
  };
}

beforeEach(() => {
  serving({ drawings: ["reversing-loops", "otira"], read: stored });
});

// An app listens on the window for as long as it is in the page, so one left
// behind would answer the next test's keystrokes and hash changes too.
afterEach(() => {
  document.body.replaceChildren();
});

/** Load a railroad, the way the broker does: the retained row that says which
 *  railroad it runs (#371). */
async function load(shell: TcApp, name: string): Promise<void> {
  await loads(shell, name);
}

/** Which view is on screen: the one that is not hidden. */
function showing(shell: TcApp): string {
  const on = [...shell.renderRoot.querySelectorAll("tc-editor, tc-panel")].filter(
    (view) => !view.classList.contains("off"),
  );
  expect(on).toHaveLength(1);
  return on[0]!.tagName.toLowerCase();
}

/** What the band names as the loaded railroad. */
function loaded(shell: TcApp): string {
  return band(shell).querySelector("look-about")!.name;
}

/** The groups the rail carries under the views, which are the current
 *  view's. */
function groups(shell: TcApp): string[] {
  return [...rail(shell).querySelectorAll("look-group")].map((one) => one.label);
}

/** The hash, as a view name and no `#`. */
function named(): string {
  return viewOf(location.hash);
}

describe("which view the app opens in", () => {
  /** It is a control surface; the editor is the setup tool you go to
   *  deliberately. */
  it("opens in the run view with nothing said", async () => {
    location.hash = "";
    const shell = document.createElement("tc-app");
    document.body.append(shell);
    await settled(shell);
    expect(showing(shell)).toBe("tc-panel");
  });

  /** A link that has gone stale opens on the control surface rather than on
   *  nothing. */
  it("opens in the run view on a hash naming no view", async () => {
    location.hash = "#schedule";
    const shell = document.createElement("tc-app");
    document.body.append(shell);
    await settled(shell);
    expect(showing(shell)).toBe("tc-panel");
  });

  it("opens in the view the hash names", async () => {
    expect(showing(await mounted("edit"))).toBe("tc-editor");
    document.body.replaceChildren();
    expect(showing(await mounted("run"))).toBe("tc-panel");
  });
});

/** The Edit view does not open while track power is on or draining
 *  (ADR-0085, decision 3); every other view opens whatever the supply. */
describe("which view does not open", () => {
  it("shuts the Edit view with power on or draining", () => {
    expect(shut("edit", "on")).toBe("track power is on");
    expect(shut("edit", "draining")).toBe("track power is on");
  });

  it("opens the Edit view with power off or not yet heard", () => {
    expect(shut("edit", "off")).toBe("");
    expect(shut("edit", null)).toBe("");
  });

  it("opens every other view with power on", () => {
    for (const view of VIEWS.filter((one) => one.id !== "edit")) {
      expect(shut(view.id, "on")).toBe("");
    }
  });
});

describe("the hash the view is bookmarked by", () => {
  it("round trips a view", () => {
    for (const view of ["run", "edit"] as const) {
      expect(viewOf(hashOf(view))).toBe(view);
    }
  });

  it("says which view the selector chose, so a reload keeps it", async () => {
    const shell = await mounted("run");

    await shows(shell, "edit");

    expect(showing(shell)).toBe("tc-editor");
    expect(named()).toBe("edit");
  });

  /** A bookmark opened and a back button pressed are the same choice by
   *  another route. */
  it("switches the view when the hash moves under the app", async () => {
    const shell = await mounted("run");

    location.hash = hashOf("edit");
    window.dispatchEvent(new HashChangeEvent("hashchange"));
    await settled(shell);

    expect(showing(shell)).toBe("tc-editor");
  });
});

describe("switching view", () => {
  /** The app holds the railroad and the views are of it, which is the whole
   *  of ADR-0038: a toggle is not a reload. */
  it("keeps the loaded railroad, and the editor's document with it", async () => {
    const shell = await mounted("edit");
    await load(shell, "reversing-loops");
    expect(loaded(shell)).toBe("reversing-loops");

    await shows(shell, "run");
    await shows(shell, "edit");

    expect(loaded(shell)).toBe("reversing-loops");
    expect(session(shell).drawing.drawing).toBe("reversing-loops");
    expect(editing(shell).editor).toBe(session(shell));
  });

  /** The views are hidden rather than taken away: an operator toggling to
   *  look at the netlist must not lose the session, and a canvas fitted while
   *  hidden has to fit to the shape it will be seen at. */
  it("keeps both views on the page, and shows one", async () => {
    const shell = await mounted("edit");
    expect(shell.renderRoot.querySelector("tc-panel")).not.toBeNull();
    expect(showing(shell)).toBe("tc-editor");

    await shows(shell, "run");

    expect(shell.renderRoot.querySelector("tc-editor")).not.toBeNull();
    expect(showing(shell)).toBe("tc-panel");
  });

  /** The bar is the current view's document's, so its menus follow the
   *  switch. */
  it("hands the rail the groups of the view it switched to", async () => {
    const shell = await mounted("edit");
    expect(groups(shell)).toEqual(["View", "File", "Edit"]);

    await shows(shell, "run");

    expect(groups(shell)).toEqual(["View"]);
  });

  /** The views are the rail's top group and are every view's, so switching
   *  view leaves the way to the others exactly where it was. */
  it("keeps the view selector across a switch", async () => {
    const shell = await mounted("edit");
    await shows(shell, "run");
    expect(rail(shell).querySelectorAll("look-view")).toHaveLength(VIEWS.length);
  });
});

/** Safari's pinch zooms the page from its `gesturestart` unless that is
 *  cancelled (#1443). */
describe("Safari's page zoom", () => {
  function pinched(): boolean {
    const event = new Event("gesturestart", { bubbles: true, cancelable: true });
    document.body.dispatchEvent(event);
    return event.defaultPrevented;
  }

  it("is cancelled in the Run view and the throttle", async () => {
    const shell = await mounted("run");
    expect(pinched()).toBe(true);
    await shows(shell, "throttle");
    expect(pinched()).toBe(true);
  });

  it("is left alone in the stock view and the editor", async () => {
    const shell = await mounted("run");
    await shows(shell, "stock");
    expect(pinched()).toBe(false);
    await shows(shell, "edit");
    expect(pinched()).toBe(false);
  });

  it("is left alone when the page is zoomed, so a pinch can zoom it back out (#1486)", async () => {
    await mounted("run");
    Object.defineProperty(window, "visualViewport", { value: { scale: 2 }, configurable: true });
    try {
      expect(pinched()).toBe(false);
    } finally {
      Object.defineProperty(window, "visualViewport", { value: { scale: 1 }, configurable: true });
    }
    expect(pinched()).toBe(true);
  });
});

describe("Safari's double-tap zoom (#1486)", () => {
  /** Whether a lifted finger at (x, y) is cancelled, which stops Safari's
   *  double-tap zoom. */
  function lifted(x: number, y: number): boolean {
    const touch = new Touch({ identifier: 0, target: document.body, clientX: x, clientY: y });
    const event = new TouchEvent("touchend", {
      bubbles: true,
      cancelable: true,
      changedTouches: [touch],
    });
    document.body.dispatchEvent(event);
    return event.defaultPrevented;
  }

  it("is cancelled in the Run view and the throttle", async () => {
    const shell = await mounted("run");
    expect(lifted(100, 100)).toBe(false);
    expect(lifted(105, 100)).toBe(true);
    await shows(shell, "throttle");
    expect(lifted(300, 300)).toBe(false);
    expect(lifted(300, 305)).toBe(true);
  });

  it("leaves two taps far apart alone", async () => {
    await mounted("run");
    expect(lifted(100, 100)).toBe(false);
    expect(lifted(400, 100)).toBe(false);
  });

  it("is left alone in the stock view and the editor", async () => {
    const shell = await mounted("run");
    await shows(shell, "stock");
    expect(lifted(100, 100)).toBe(false);
    expect(lifted(100, 100)).toBe(false);
    await shows(shell, "edit");
    expect(lifted(200, 200)).toBe(false);
    expect(lifted(200, 200)).toBe(false);
  });
});

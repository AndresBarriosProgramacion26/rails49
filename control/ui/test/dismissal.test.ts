// @vitest-environment happy-dom

/**
 * The right-click that lands on a menu's dismissal overlay
 * ([#180](https://github.com/rails49/control/issues/180)).
 *
 * An open menu covers the page with the overlay a press outside is dismissed
 * by, and that overlay is then the topmost thing over the drawing. A second
 * right-click landed on it: the menu came down, `contextmenu` never reached
 * the canvas, nothing called `preventDefault`, and Chrome put its own menu up
 * over the railroad. Every menu wears the one overlay, so the band's railroad
 * picker did it too while there was one.
 *
 * **No vitest suite can see #180's bug.** happy-dom does not render, so it has
 * no hit testing: `document.elementFromPoint` returns null there whatever is
 * on top, and the browser's own hit test is the whole of what put the press on
 * the overlay rather than on the drawing. What the suite does hold is
 * everything the overlay does once the press is on it — dismiss, forward to
 * what is underneath, and answer for the native menu as that forwarding
 * answered — with the one thing it cannot do, the hit test, standing in as a
 * stub. That bug itself is checked in a browser, and #180 records the reading.
 *
 * What #180's fix then left behind *is* visible here
 * ([#186](https://github.com/rails49/control/issues/186)): the overlay it took
 * out of the hit test and never put back is a mark on a node, and a mark reads
 * without rendering. So the tests below assert the mark and leave what a press
 * does with it to Chrome, and the one stub that models `pointer-events` says
 * so where it stands.
 */

import { render, type LitElement } from "lit";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import "../src/ui/tc-app.js";
import type { Point } from "../src/model/geometry.js";
import type { TcApp } from "../src/ui/tc-app.js";
import { dismissal } from "../src/ui/dismissal.js";
import { chose, running, settled, surface } from "./support/shell.js";
import {
  brokering,
  joined,
  MIDDLE,
  PAPER,
  said,
  unbrokered,
  written,
} from "./support/session.js";

const ALLOCATION = "tc49/dispatch/state/allocation";

/** happy-dom's own answer, put back after each test: the stub below is what
 *  stands in for the browser's hit test. */
const NOWHERE = document.elementFromPoint;

beforeEach(brokering);

afterEach(() => {
  document.elementFromPoint = NOWHERE;
  unbrokered();
});

/** A joined session with a train standing in each block and the run held. Two
 *  trains, because a second right-click is about the one the first menu was
 *  not opened over. */
async function standing(): Promise<TcApp> {
  const shell = await joined();
  await said(shell, ALLOCATION, {
    trains: { goods: "a", shunter: "b" },
    occupied: { goods: ["a"], shunter: ["b"] },
    locks: { a: "goods", b: "shunter" },
    requests: [],
  });
  return shell;
}

/** The overlay a menu has dropped over the page, in whichever component's
 *  shadow root it was rendered. */
function overlay(part: LitElement): HTMLElement {
  return part.renderRoot.querySelector<HTMLElement>(".dismiss")!;
}

/** A right-click on `on`, and whether the browser was left to put its own menu
 *  up. Cancellable, so `defaultPrevented` means the app suppressed it rather
 *  than the event never having been suppressible. The press goes first: it is
 *  what the overlay dismisses on, and the order is the browser's. */
async function rightClicked(
  shell: TcApp,
  on: Element,
  at: Point,
): Promise<{ native: boolean }> {
  const where = { bubbles: true, cancelable: true, clientX: at.x, clientY: at.y };
  on.dispatchEvent(new MouseEvent("pointerdown", { ...where, button: 2 }));
  const event = new MouseEvent("contextmenu", where);
  on.dispatchEvent(event);
  await settled(shell);
  return { native: !event.defaultPrevented };
}

/** What the run view's menu is offering. */
function offered(shell: TcApp): string[] {
  const menu = running(shell).renderRoot.querySelector("tc-menu")!;
  return [...menu.renderRoot.querySelectorAll("sl-menu-item")].map((row) =>
    row.querySelector("span")!.textContent!.trim(),
  );
}

/**
 * The browser's hit test, stood in for: with a menu open the press lands on
 * the overlay, and what is under the overlay at that point is the drawing.
 * The overlay takes itself out of the way and asks, so the stub answers what
 * the drawing would.
 */
function underneath(shell: TcApp): void {
  const drawing = surface(shell);
  document.elementFromPoint = () => drawing;
}

describe("a right-click while a canvas menu is open", () => {
  it("dismisses that menu and opens one for the train under the pointer", async () => {
    const shell = await standing();
    expect(await rightClicked(shell, surface(shell), MIDDLE.a)).toEqual({
      native: false,
    });
    expect(offered(shell)).toEqual(["Turn around", "Front at other end", "Cancel request"]);

    underneath(shell);
    const menu = running(shell).renderRoot.querySelector("tc-menu")!;
    expect(await rightClicked(shell, overlay(menu), MIDDLE.b)).toEqual({
      native: false,
    });

    // The second train's menu, not the first's still standing there: choosing
    // it turns around the train that was clicked second.
    expect(offered(shell)).toEqual(["Turn around", "Front at other end", "Cancel request"]);
    await chose(shell, "Turn around");
    expect(written()).toEqual([
      { topic: "tc49/schedule/reversal_wanted", payload: { train: "shunter" } },
    ]);
  });

  /**
   * The overlay's own job, unchanged — in the state a *forwarded* right-click
   * leaves behind, which is where it was lost
   * ([#186](https://github.com/rails49/control/issues/186)). Dismissing the
   * first menu and opening the second happen in one task, lit batches them
   * into a single update, and lit-html reuses the same `div.dismiss`: the
   * second menu wears the first one's overlay, marks and all.
   *
   * The mark is what this suite can see, and the first assertion is it. That
   * the left press then takes the menu down is asserted too, but happy-dom
   * has no hit test and fires the listener whatever `pointer-events` says, so
   * that half is a model — Chrome is where it is read, and the commit records
   * the reading.
   */
  it("takes the menu down on a left press and opens nothing", async () => {
    const shell = await standing();
    await rightClicked(shell, surface(shell), MIDDLE.a);
    const menu = running(shell).renderRoot.querySelector("tc-menu")!;

    underneath(shell);
    await rightClicked(shell, overlay(menu), MIDDLE.b);
    expect(offered(shell)).toEqual(["Turn around", "Front at other end", "Cancel request"]);
    expect(overlay(menu).style.pointerEvents).toBe("");

    overlay(menu).dispatchEvent(
      new MouseEvent("pointerdown", {
        bubbles: true,
        cancelable: true,
        clientX: MIDDLE.a.x,
        clientY: MIDDLE.a.y,
      }),
    );
    await settled(shell);

    expect(offered(shell)).toEqual([]);
  });
});

/**
 * Stands the browser's hit test in for the length of a test, with two overlays
 * stacked over the drawing and `pointer-events` honoured: the press meets the
 * topmost overlay still in the test, and the drawing once neither is. The one
 * place this suite models more than `underneath` above, because the ping-pong
 * a restore must not reintroduce is a question about exactly that rule
 * ([#186](https://github.com/rails49/control/issues/186)).
 *
 * The stub gives up once it has been asked more times than there are things to
 * answer with, and says nothing is there. A press handed back and forth would
 * otherwise recur until the stack gave out, which is not a reading; the counts
 * are.
 */
function stubHitTest(
  drawing: SVGSVGElement,
  overlays: readonly HTMLElement[],
): void {
  let asked = 0;
  document.elementFromPoint = () => {
    asked += 1;
    if (asked > overlays.length + 1) return null;
    return overlays.find((one) => one.style.pointerEvents !== "none") ?? drawing;
  };
}

/** Every `contextmenu` each node is handed, counted as it is handed one. */
function pressesOn(nodes: readonly Element[]): number[] {
  const seen = nodes.map(() => 0);
  nodes.forEach((node, index) =>
    node.addEventListener("contextmenu", () => {
      seen[index] += 1;
    }),
  );
  return seen;
}

/** A second overlay over the page, rendered by `dismissal` alone, and
 *  whether it has been dismissed. The press and the right-click each dismiss,
 *  as they do a menu, so this says whether and not how often. */
function stacked(): { overlay: HTMLElement; dismissed: () => boolean } {
  let times = 0;
  const host = document.createElement("div");
  document.body.append(host);
  render(
    dismissal(() => {
      times += 1;
    }),
    host,
  );
  return {
    overlay: host.querySelector<HTMLElement>(".dismiss")!,
    dismissed: () => times > 0,
  };
}

describe("a right-click while two menus are open", () => {
  /**
   * The case `82f2abc` records fixing, and the risk in putting back anything
   * the forwarding took away. The band's picker was the menu that could be
   * down over another one, and it went with #733: no two of the app's menus
   * are down at once now. The walk is `dismissal.ts`'s and not a menu's,
   * though, so it is held here for whatever menu next can be, with the
   * topmost overlay rendered by `dismissal` alone over the canvas menu's.
   *
   * The press has to pass each of them once and reach the drawing once, never
   * returning to one it has already passed.
   */
  it("passes each overlay once, reaches the drawing once, and does not recur", async () => {
    const shell = await standing();
    const drawing = surface(shell);
    await rightClicked(shell, drawing, MIDDLE.a);
    const menu = running(shell).renderRoot.querySelector("tc-menu")!;
    const top = stacked();
    expect(offered(shell)).toEqual(["Turn around", "Front at other end", "Cancel request"]);

    // Topmost first, which is the order the hit test answers in.
    const overlays = [top.overlay, overlay(menu)];
    stubHitTest(drawing, overlays);
    const seen = pressesOn([...overlays, drawing]);
    const outcome = await rightClicked(shell, overlays[0], PAPER);

    // The counts first: a press handed back and forth shows up here as the
    // thing it is, where the answers below only come out wrong.
    expect(seen).toEqual([1, 1, 1]);
    expect(outcome).toEqual({ native: false });
    expect(top.dismissed()).toBe(true);
    expect(offered(shell)).toEqual([]);
    expect(overlays.map((one) => one.style.pointerEvents)).toEqual(["", ""]);
  });
});

/**
 * The long press that lands on a menu's overlay (#1310). A finger has no
 * `contextmenu` to forward on an iPad, and the canvas never sees the press, so
 * the second long press took the menu down and opened nothing.
 *
 * The overlay goes with its menu while the finger is down, so the rest of the
 * pointer's events are dispatched on the drawing here, which is where Chrome
 * sends them. Safari's routing, and that Safari puts no menu of its own up,
 * are read in a browser.
 */
describe("a long press while a canvas menu is open", () => {
  afterEach(() => vi.useRealTimers());

  /** One event of a finger, on `on`. */
  function finger(on: Element, name: string, at: Point, pointerId: number): void {
    on.dispatchEvent(
      new PointerEvent(name, {
        bubbles: true,
        composed: true,
        cancelable: true,
        clientX: at.x,
        clientY: at.y,
        pointerType: "touch",
        pointerId,
      }),
    );
  }

  /** A finger on `on`, held still for the half second a long press takes,
   *  then lifted. */
  async function held(shell: TcApp, on: Element, at: Point, pointerId: number) {
    finger(on, "pointerdown", at, pointerId);
    await settled(shell);
    vi.advanceTimersByTime(500);
    await settled(shell);
    finger(surface(shell), "pointerup", at, pointerId);
    await settled(shell);
  }

  /** A joined session with the first train's menu opened by a long press, and
   *  the overlay that menu dropped. */
  async function opened(): Promise<{ shell: TcApp; over: HTMLElement }> {
    const shell = await standing();
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    await held(shell, surface(shell), MIDDLE.a, 1);
    expect(offered(shell)).toEqual(["Turn around", "Front at other end", "Cancel request"]);
    underneath(shell);
    const menu = running(shell).renderRoot.querySelector("tc-menu")!;
    return { shell, over: overlay(menu) };
  }

  it("dismisses that menu and opens one for the train under the finger", async () => {
    const { shell, over } = await opened();
    await held(shell, over, MIDDLE.b, 2);

    expect(offered(shell)).toEqual(["Turn around", "Front at other end", "Cancel request"]);
    await chose(shell, "Turn around");
    expect(written()).toEqual([
      { topic: "tc49/schedule/reversal_wanted", payload: { train: "shunter" } },
    ]);
  });

  it("opens nothing after a tap", async () => {
    const { shell, over } = await opened();
    finger(over, "pointerdown", MIDDLE.b, 2);
    await settled(shell);
    finger(surface(shell), "pointerup", MIDDLE.b, 2);
    vi.advanceTimersByTime(5000);
    await settled(shell);
    expect(offered(shell)).toEqual([]);
  });

  it("opens nothing for a finger that moved past the slop", async () => {
    const { shell, over } = await opened();
    finger(over, "pointerdown", MIDDLE.b, 2);
    await settled(shell);
    finger(surface(shell), "pointermove", { x: MIDDLE.b.x + 13, y: MIDDLE.b.y }, 2);
    vi.advanceTimersByTime(5000);
    await settled(shell);
    expect(offered(shell)).toEqual([]);
  });

  it("opens nothing once a second finger lands", async () => {
    const { shell, over } = await opened();
    finger(over, "pointerdown", MIDDLE.b, 2);
    await settled(shell);
    // Lifted at once, so the drawing makes no long press of the second
    // finger either.
    finger(surface(shell), "pointerdown", MIDDLE.a, 3);
    finger(surface(shell), "pointerup", MIDDLE.a, 3);
    vi.advanceTimersByTime(5000);
    await settled(shell);
    expect(offered(shell)).toEqual([]);
  });

  it("opens nothing for a mouse held still", async () => {
    const { shell, over } = await opened();
    over.dispatchEvent(
      new PointerEvent("pointerdown", {
        bubbles: true,
        composed: true,
        clientX: MIDDLE.b.x,
        clientY: MIDDLE.b.y,
        pointerType: "mouse",
      }),
    );
    vi.advanceTimersByTime(5000);
    await settled(shell);
    expect(offered(shell)).toEqual([]);
  });
});

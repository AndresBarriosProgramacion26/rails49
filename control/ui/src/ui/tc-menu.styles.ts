import { css } from "lit";

/**
 * Whole rule set. The overlay the menu drops over the page: a press anywhere
 * outside the menu lands here and dismisses it, and nothing under it is
 * clicked by the same press. Its z-index has to agree with the menu's below
 * and with everything `tc-app.styles.ts` lifts above it.
 *
 * What the overlay does with a press is `dismissal.ts`, which is the element
 * that wears this. A right-click is the one it hands on rather than swallows
 * (#180).
 */
const dismiss = css`
  .dismiss {
    position: fixed;
    inset: 0;
    z-index: 10;
  }
`;

/** The right-click menu (tc-menu). */
export const menuStyles = css`
  ${dismiss}

  sl-menu {
    position: fixed;
    z-index: 11;
    min-width: 12rem;
  }

  kbd {
    /* The key that does the same thing, set apart from the words rather than
       competing with them. */
    color: var(--hint);
    font: inherit;
  }
`;

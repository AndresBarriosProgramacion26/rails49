import { css } from "lit";

/**
 * The journal view's controls: one row of them above the table.
 *
 * They are the work pane's rather than the chrome's, so their colours are
 * Shoelace's theme tokens and they follow the system's light or dark setting
 * (`look.css`). The chrome's colours stay on the chrome.
 *
 * **They wrap rather than running off the side, and each is sized for a
 * thumb.** The chooser and the reload are Shoelace's `large`, taller than the
 * look rules' minimum for a thumb, `--rail-button`. The switch and the
 * download link are held to that minimum (`dccex-monitor.styles.ts`).
 */
export const controlsStyles = css`
  :host {
    display: block;
    box-sizing: border-box;
    padding: 0.5rem;
    border-bottom: 1px solid var(--sl-color-neutral-200);
  }

  .controls {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.5rem;
    font-family: var(--sl-font-sans);
    font-size: var(--sl-font-size-small);
  }

  /* The switch's base takes the press, and Shoelace's large switch is under
     a thumb. */
  sl-switch::part(base) {
    min-height: var(--rail-button);
  }

  /* The chooser, kept from running across the row with a long build tag. */
  .choices {
    max-width: 14rem;
  }

  /* How big the file is, and the link that keeps a copy of it. Both are
     quieter than the presses: they say what is there rather than doing
     something to it. */
  .size {
    color: var(--sl-color-neutral-500);
    font-size: var(--sl-font-size-x-small);
    font-variant-numeric: tabular-nums;
  }

  .downloads {
    display: flex;
    align-items: center;
    box-sizing: border-box;
    min-height: var(--rail-button);
    color: var(--sl-color-primary-700);
  }
`;

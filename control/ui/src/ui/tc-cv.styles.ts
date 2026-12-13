import { css } from "lit";

import { disabledButton, fields, pressButton, why } from "./shared.styles.js";

/**
 * A locomotive's CV part in the car editor (`tc-cv`): it stands under its
 * subheading in the Decoder section, the section (`tc-decoder`) adding no
 * box of its own, and is the stock view's field (`fields`). Its buttons are
 * the car editor's.
 */
export const cvStyles = css`
  :host {
    display: block;
  }

  ${fields}

  .fields {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(120px, 1fr));
    gap: 14px 16px;
  }

  .presses {
    display: flex;
    align-items: center;
    gap: 10px;
  }

  button.read,
  button.write {
    ${pressButton}
  }

  ${disabledButton}

  ${why}

  p.answer {
    margin: 0;
    font-size: 15px;
    font-variant-numeric: tabular-nums;
  }
`;

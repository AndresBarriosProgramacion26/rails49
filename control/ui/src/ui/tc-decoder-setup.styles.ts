import { css } from "lit";

import { disabledButton, fields, pressButton, subheading, why } from "./shared.styles.js";

/**
 * The Setup and Top speed parts of a locomotive's Decoder section
 * (`tc-decoder-setup`): each a column under its subheading, in the car
 * editor's section, and the stock view's field (`fields`). The Make picker
 * and the setup button share a row. Its buttons are the car editor's.
 */
export const decoderSetupStyles = css`
  :host {
    display: flex;
    flex-direction: column;
    gap: 18px;
  }

  ${fields}

  ${subheading}

  .part {
    display: flex;
    flex-direction: column;
    gap: 10px;
  }

  p.line,
  p.numbers,
  p.verdict {
    margin: 0;
    font-size: 15px;
    font-variant-numeric: tabular-nums;
  }

  .pick {
    display: flex;
    flex-wrap: wrap;
    align-items: flex-end;
    gap: 10px;
  }

  .pick .field {
    flex: 0 1 240px;
  }

  .buttons {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 10px;
  }

  .buttons button {
    ${pressButton}
  }

  ${disabledButton}

  ${why}

  .state,
  .detail {
    margin: 0;
  }
`;

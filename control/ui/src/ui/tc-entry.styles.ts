import { css } from "lit";

/**
 * An entry's open row (`tc-entry`): its time, its arrival ends, its dwell
 * and its description, and Delete under them at the right (#1358, #1386).
 * Why typed words were refused is a line under their field, in red as a
 * refused placement is in the roster.
 *
 * It is drawn inside the row of `tc-requests`, across the row's width. Each
 * field is under its name, its label. The time and the dwell are as wide as
 * what they hold, the arrival ends and the description as wide as the row,
 * so they have room in the pane at its least width.
 *
 * The row round it is something to drag and lets no text be selected
 * (`tc-requests.styles.ts`). Here text is typed and selected, and the cursor
 * is the field's own.
 *
 * The fields are Shoelace's medium size, whose text is 16px: Safari zooms
 * the page into a field whose text is smaller when it takes the focus.
 */
export const entryStyles = css`
  :host {
    display: flex;
    flex-direction: column;
    gap: 0.3rem;
    padding-top: 0.3rem;
    cursor: auto;
    -webkit-user-select: text;
    user-select: text;
  }

  sl-input {
    min-width: 0;
  }

  .at {
    width: 6.5rem;
  }

  .dwell {
    width: 6.5rem;
  }

  .at,
  .dwell {
    font-variant-numeric: tabular-nums;
  }

  .refused {
    margin: 0;
    font-size: 0.7rem;
    color: var(--red);
  }

  sl-button.delete {
    align-self: flex-end;
  }
`;

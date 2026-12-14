import { css } from "lit";

/**
 * An entry's open row (`tc-entry`): its time, its arrival ends, its dwell
 * and its description, and Delete under them at the right (#1358, #1386).
 * Why typed words were refused is a line under their field, in red as a
 * refused placement is in the roster.
 *
 * It is drawn inside the row of `tc-requests`, across the row's width. The
 * time, the arrival ends and the dwell are a line each, the field's name and
 * then the field. The time and the dwell are as wide as what they hold, the
 * arrival ends as wide as the rest of the line. The description's field is
 * under its name and as wide as the row, so it has room in the pane at its
 * least width.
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

  /* The time, the arrival ends and the dwell: the name, then the field. */
  sl-input::part(form-control) {
    display: flex;
    align-items: baseline;
    gap: 0.5rem;
  }

  sl-input::part(form-control-label) {
    flex: none;
    width: 3.5em;
    margin: 0;
    font-size: 0.7rem;
    color: var(--hint);
  }

  sl-input::part(form-control-input) {
    flex: 1;
    min-width: 0;
  }

  /* The description: the name above the field. */
  .description::part(form-control) {
    flex-direction: column;
    align-items: stretch;
    gap: 0.1rem;
  }

  .description::part(form-control-label) {
    width: auto;
  }

  .at::part(form-control-input) {
    flex: none;
    width: 6.5rem;
  }

  .at,
  .dwell {
    font-variant-numeric: tabular-nums;
  }

  .dwell::part(form-control-input) {
    flex: none;
    width: 6.5rem;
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

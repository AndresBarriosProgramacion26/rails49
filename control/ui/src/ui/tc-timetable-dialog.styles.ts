import { css } from "lit";

/**
 * The timetable menu's dialogs (`tc-timetable-dialog`, #1357).
 *
 * Load and Delete list the store's names one under the other, each a button
 * as wide as the dialog. What the store refused
 * with, and why a name will not do, is a red line under the list or the
 * field.
 */
export const timetableDialogStyles = css`
  ul {
    display: flex;
    flex-direction: column;
    gap: var(--sl-spacing-2x-small);
    margin: 0;
    padding: 0;
    list-style: none;
  }

  .pick {
    width: 100%;
  }

  .hint {
    margin: 0;
    color: var(--hint);
  }

  .trouble {
    margin: 0.75rem 0 0;
    color: var(--red);
  }
`;

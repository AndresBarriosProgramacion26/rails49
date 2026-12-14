import { css } from "lit";

/**
 * The controls in the list's heading (`tc-timetable-controls`, #1357): the
 * menu, the Record switch and Start, on one line.
 *
 * The element is a flex item of the heading it is put in and keeps to the
 * right of it. Where the heading is too narrow for the name and the controls
 * the heading wraps and the controls are a line of their own. The pane can be
 * 144px wide, so the controls wrap among themselves too.
 */
export const timetableControlsStyles = css`
  :host {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.2rem 0.5rem;
    margin-left: auto;
    font-size: 0.75rem;
  }

  /* The menu and the dialog lie over the page and are no items of the line. */
  tc-menu,
  tc-timetable-dialog {
    display: contents;
  }

  sl-icon-button.menu {
    font-size: 1.1rem;
  }
`;

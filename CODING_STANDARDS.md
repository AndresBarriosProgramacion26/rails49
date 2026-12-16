# Coding standards

These hold in every folder. The review holds a change to them. A folder's
own `CODING_STANDARDS.md` or `AGENTS.md` adds to them, and wins where it
asks for a specific comment.

## Comments

- Default to none. First try a better name, type or test.
- A docstring says what a caller must know and the signature does not show.
  Usually one to three lines.
- An inline comment states a constraint or trap the code cannot show.
- No history, rejected alternatives or design reasons. Those go in the
  commit, issue or ADR.
- Cite an issue or ADR only where the code looks wrong without it.
- Behaviour that spans modules goes in the folder's docs.
- These rules win over the style of the surrounding code. Trim the comments
  on code you change, and leave the rest.

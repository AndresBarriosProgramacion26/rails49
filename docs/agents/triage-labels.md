# Triage labels

The skills speak in terms of five canonical triage roles. Every folder uses the role's own name as the label string, beside the label that names the folder. A folder with rules of its own keeps them in its `AGENTS.md` or its `docs/agents/`.

| Label in mattpocock/skills | Label in our trackers | Meaning                                  |
| -------------------------- | --------------------- | ---------------------------------------- |
| `needs-triage`             | `needs-triage`        | Maintainer needs to evaluate this issue  |
| `needs-info`               | `needs-info`          | Waiting on reporter for more information |
| `ready-for-agent`          | `ready-for-agent`     | Fully specified, ready for an AFK agent  |
| `ready-for-human`          | `ready-for-human`     | Requires human implementation            |
| `wontfix`                  | `wontfix`             | Will not be actioned                     |

Two more state labels are ours and stand in place of `needs-triage`:

| Label             | Meaning                                                              |
| ----------------- | -------------------------------------------------------------------- |
| `needs-grilling`  | Evaluated; its open decisions wait for a grilling session            |
| `needs-hardware`  | Waits on a box, a layout or other hardware before anything can be done |

When a skill mentions a role (e.g. "apply the AFK-ready triage label"), use the corresponding label string from this table.

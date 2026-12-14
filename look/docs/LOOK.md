# The look

What every rails49 UI's chrome means, and who draws it
([ADR-0016](../../docs/adr/0016-the-chrome-comes-from-look.md)).
This page says what each token means; the values are in
[`src/tokens.ts`](../src/tokens.ts), and neither restates the other. A change
to either reaches every UI at its next install or build.

## Who is bound

| UI | Takes |
|---|---|
| `control` | everything |
| `occupancy` | everything |
| dcc-ex UI | everything |
| installation page (`installation`) | the band; no rail |
| JMRI | nothing |

## Tokens

The chrome keeps these values in both themes.

| Token | What it is |
|---|---|
| `--band` | the band across the top |
| `--band-ink` | text and glyphs on the band |
| `--rail` | the rail down the left |
| `--rail-group` | a run of buttons that belong together on the rail |
| `--power-on` | track power on, or a connection up |
| `--stop` | the stop sign, track power stopped, a fault, or a connection down |

Red on the chrome means stop or a fault and nothing else.

## Sizes

| Value | What it is |
|---|---|
| `--rail-button` | every button on the rail; the minimum a thumb needs |
| `TURN_HEIGHT_PX` | window height at or below which the rail becomes a horizontal strip |
| `GAP_PX` | a `look-gap`'s thickness: its width on axis `x`, its height on axis `y` |
| `NARROW_WIDTH_PX` | window width at or below which the band draws the square mark and the rail becomes a horizontal strip ([ADR-0002](adr/0002-narrow-window-rail-becomes-a-strip.md)) |

## Theme

Both Shoelace themes are linked and `prefers-color-scheme` decides. No toggle
in the page. The work pane follows the theme; the chrome does not.

Typeface and type scale are Shoelace's theme's.

## Convention

- The chrome is a band across the top and a rail down the left. The band is
  about the whole of the system the UI is about. The rail carries what the
  current view offers, and exists wherever a UI has commands.
- The work pane shows the view. Information goes on the band, and presses go
  on the rail. No message is drawn across or over the work pane.
- The band's left starts with the mark, then the UI name, then what the UI
  is about: the box or the loaded railroad. It may be pressed to change
  which. What the UI is about is left out where it would repeat the UI name
  or the mark
  ([ADR-0020](../../docs/adr/0020-the-bands-right-ends-with-the-gear-and-help.md)).
  The UI name and what the UI is about are set in one bold type. A thin
  vertical rule separates them; it shows only where both are shown.
- The mark links to the page one level up, in a new tab. Its tooltip names
  the host it links to. look works out the address from the page's address
  and the UI name:

  | Page | Mark links to | Example |
  |---|---|---|
  | a UI over HTTP | the page's host name or address, port 80 | `http://box.local:8081/` → `http://box.local/` |
  | a UI over HTTPS at `<UI name>.<rest>` | `https://<rest>/` | `https://control.example.org/` → `https://example.org/` |
  | a UI over HTTPS at any other host | the root of the same host and port | `https://example.org/box/` → `https://example.org/` |
  | no UI name: the installation page | `https://rails49.org` | |
- The band's right is, from left to right, the UI's items, the gear, then Help
  at the far right. The UI's items are what is true of the whole system the UI
  is about, pressable or not, in the order the UI chooses; track power and the
  stop sign are the rightmost of them. A press that acts on the current view
  goes on the rail. A UI with nothing to show there draws nothing, and a UI
  without settings shows no gear.
- Help links to the user docs of the UI that is showing, in a new tab. It is
  on every band. `look-band`'s `help` gives the address; without it Help
  links to `https://github.com/rails49/<UI name>`, or to
  `https://github.com/rails49` where there is no UI name.
- look places track power, the gear and Help, and nothing else on the right.
- Where the band does not fit, status text is cut short with "…" first. Then
  the band drops the UI name with the rule, then Help, then the gear, only as
  far as it must. What the UI is about is cut short last. The mark, the UI's
  presses and track power keep their size.
- A tap, a hover or keyboard focus shows a reading's, a chip's or a dot's
  whole text in a tooltip, or its `label` where there is more to say: a chip
  *invalid drawing* with the store's refusal as its `label`. A chip's `label`
  keeps its line breaks, one line each in the tooltip.
- A press with two states shows each by its glyph and tooltip, not by a
  colour.
- Switching views is the rail's first group.
- A colour says the same thing in every UI.
- A UI may name any Bootstrap icon. A drawn glyph is added to look.
- A generic control that Shoelace has (button, switch, text or number field,
  select, checkbox, tabs, dialog) is that Shoelace component. No UI builds
  its own. An on/off setting is an `sl-switch`, a one-shot action an
  `sl-button`.
- A control made for one purpose in one UI stays in that UI, styled for that
  purpose. The line directly above the line that opens it carries
  `// own control: <what it is>`: a comment of its own in code, or
  `<!-- // own control: <what it is> -->` inside an `html` template.
- A control of our own that more than one UI uses goes in look.
- The root gate holds the UIs of control, occupancy, dccex and look to this:
  `scripts/controls.py` fails on a plain `<button`, `<input`, `<select` or
  `<textarea`, or a widget `role`, that is not marked. It names the file and
  line.

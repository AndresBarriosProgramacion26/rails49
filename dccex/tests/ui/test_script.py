"""What the page edits a railroad's **script** in, held against the sources.

The rules the view is made of — the text a railroad with no script opens with,
whether the editor holds unapplied edits — are run through the real functions,
the gesture is made on a mounted pane, and what the keys in the editor do is
made of keystrokes on one, all three in the UI's own toolchain
(`ui/test/script.test.ts`, `ui/test/editor.test.ts`, #126). They run in the
workflow's `node` job and not in the gate (`scripts/check.sh`).

**So what is here is what that toolchain cannot say and the gate must.** The
sample the page offers is the translator's own text, copied because the mirror
imports nothing but the standard library and itself and so cannot serve it
(`tests/test_nothing_reaches_in.py`): a copy nothing holds to its original is
a second recommendation about what a railroad's districts may draw, and this
is what holds it. The rest is the shape of the view: that the pane holds no
counterparty, that the page asks the **face** and hands the answers down, that
the railroad it edits is the one the bus says is loaded, that the addresses are
built from the one prefix, and that the pane is hidden rather than taken away —
because unapplied edits are held in it and nowhere else (ADR-0015 d.5).

Read off the sources, for the reason `tests/ui/test_page.py` gives: there is no
browser in a Python gate to hold an editor, a listener or an address bar.
"""

import json
import re

from dccex.sample import TEXT
from tests.ui.paths import HEX, UI
from tests.ui.test_monitor import rule
from tests.ui.test_stream import code

#: The rules the view is made of, and the page's copy of the sample.
SCRIPT = UI / "src" / "script.ts"

#: The pane the script view is.
PANE = UI / "src" / "ui" / "dccex-script.ts"

#: What it is drawn with.
STYLES = UI / "src" / "ui" / "dccex-script.styles.ts"

#: What the editor in it is made of.
EDITOR = UI / "src" / "ui" / "editor.ts"

#: Where the page says what it depends on, and in which half.
MANIFEST = UI / "package.json"

#: The page that hands it the loaded railroad and the two hands.
APP = UI / "src" / "ui" / "dccex-app.ts"

#: Where the page asks the mirror about the mirror.
FACE = UI / "src" / "face.ts"

#: The views, and the hash the current one is kept in.
VIEW = UI / "src" / "view.ts"


#: What a reader of Python is owed told apart, by the tag the editor gives it.
COLOURED = ("keyword", "string", "comment", "number", "decorator", "function")


def sample() -> str:
    """The sample as `script.ts` carries it.

    The one difference from the translator's text is the back quotes in its
    prose: a template literal cannot carry one unescaped, so the copy escapes
    the four that are in it and this reads them back. Everything else is the
    text character for character, which is the whole claim below.
    """
    written = SCRIPT.read_text()
    opened = written.index("export const SAMPLE = `") + len("export const SAMPLE = `")
    closed = written.index("`;", opened)
    return written[opened:closed].replace("\\`", "`")


def test_the_samples_the_page_offers_is_the_translators_own() -> None:
    """Character for character (#185, ADR-0015 d.5).

    The values in it are this installation's — what a district can take is
    what is wired to it — so a copy that drifted would be the page
    recommending current limits for a railroad nobody measured
    (`dccex/sample.py`). The mirror cannot serve the text, because it imports
    nothing but the standard library and itself, so the copy is the page's and
    this is what keeps it one text.
    """
    assert sample() == TEXT


def test_a_railroad_with_no_script_opens_on_the_sample_commented_out() -> None:
    """Commented, so that applying it unchanged is a railroad whose script
    does nothing rather than one running values a page suggested (ADR-0013
    d.2). What `commented` does to a line is run rather than read
    (`ui/test/script.test.ts`)."""
    rules = code(SCRIPT.read_text())
    opening = rules[rules.index("export function opened(") :]
    opening = opening[: opening.index("\n}")]
    assert "commented(SAMPLE)" in opening, "a railroad with none opens on nothing"
    assert "stored: false" in opening, "the sample reads as the store's text"


def test_the_pane_holds_no_counterparty() -> None:
    """The page asks the face and hands the answers down (the organisation's
    ADR-0002, `dccex-app.ts`).

    A pane holding one of its own would be a second answer to what the page
    talks to, which is the rule the releases pane is held to for the same
    reason (`tests/ui/test_releases.py`).
    """
    drawn = code(PANE.read_text())
    assert '"../face.js"' not in drawn, "the pane holds the face"
    assert "fetch(" not in drawn, "the pane asks somebody itself"
    assert "http" not in drawn, "the pane names an address"


def test_the_pane_compiles_nothing() -> None:
    """The face compiles an applied script and refuses one that does not, with
    the line and the message (ADR-0015 d.5, `face.py`).

    There is no Python in a browser, and a second opinion here about what
    compiles is exactly the disagreement that would put a text in the store
    that the translator cannot load.
    """
    drawn = code(PANE.read_text())
    assert "compile" not in drawn, "the pane judges a script itself"


def test_the_pane_works_no_reading_out_of_its_own() -> None:
    """No clock, no socket and no protocol: what it draws is a function of what
    the page handed it and what somebody typed (ADR-0009 d.1).

    `window` is the one thing it reaches, and it reaches it for one question:
    the page being closed with unapplied edits in the editor, which is a thing
    only the browser can tell it (ADR-0015 d.5).
    """
    drawn = code(PANE.read_text())
    for held in ("Date", "setInterval", "setTimeout", "WebSocket", "decoder.js"):
        assert held not in drawn, f"the pane reaches {held}"
    assert drawn.count("window.") == 2, "the pane reaches the window for something else"
    assert 'addEventListener("beforeunload"' in drawn
    assert 'removeEventListener("beforeunload"' in drawn, "a listener outlives the pane"


def test_the_page_asks_the_face_and_the_pane_edits() -> None:
    """The two asks are the page's, as the flash's is: what the pane does is
    edit and press (#185, #238, `tests/ui/test_page.py`)."""
    page = code(APP.read_text())
    named = re.search(r"""import \{([^}]*)\} from "\.\./face\.js";""", page)
    assert named is not None, "the page asks nobody"
    asked = {name.strip() for name in named.group(1).split(",")}
    assert {"applies", "script"} <= asked, f"the page asks the face for {asked}"
    pane = page[page.index("#script(): TemplateResult {") :]
    pane = pane[: pane.index("\n  }")]
    assert ".opens=${this.#opens}" in pane, "the pane is handed no way to open one"
    assert ".applies=${this.#applies}" in pane, "the pane is handed no way to apply"


def test_the_pane_edits_the_railroad_the_bus_says_is_loaded() -> None:
    """The view edits the loaded railroad's script and no other (#238, org
    ADR-0014, ADR-0015 d.5 as amended).

    One reading for the whole page: the name is the one the band says, off
    `tc49/layout/state/railroad` as `bus.ts` subscribes to it and `named`
    reads it (#239, `tests/ui/test_band.py`). So the pane is handed
    `layout.railroad` and nothing asks the face which railroads there are —
    there is no list, nothing to pick, and no route to ask it at.
    """
    page = code(APP.read_text())
    pane = page[page.index("#script(): TemplateResult {") :]
    pane = pane[: pane.index("\n  }")]
    assert ".loaded=${this.layout.railroad}" in pane, "the pane is handed no railroad"
    assert "railroads" not in page, "the page still asks which railroads there are"
    assert "railroads" not in code(
        FACE.read_text()
    ), "the page still has an address for the railroads"


def test_the_pane_is_hidden_and_not_taken_away() -> None:
    """Unapplied edits are held in the pane and nowhere else until Apply
    (ADR-0015 d.5), so a pane built again on the way back from the monitor
    would have discarded somebody's typing without asking — which is the one
    thing this view promises not to do."""
    assert '?hidden=${this.view !== "script"}' in code(
        APP.read_text()
    ), "the pane is taken away"
    assert (
        ":host([hidden])" in STYLES.read_text()
    ), "a host with a display of its own is drawn whatever hidden says"


def test_the_addresses_are_built_from_the_one_prefix() -> None:
    """The prefix is written once and everything is built from it: a second
    spelling would be a second answer to where the app is, and the day the
    door's route moves only one of them would follow (ADR-0004 d.2,
    `face.ts`)."""
    asking = code(FACE.read_text())
    assert (
        "`${FACE}/scripts/${encodeURIComponent(railroad)}`" in asking
    ), "the railroad is not escaped into one level of the address"


def test_a_railroad_with_no_script_is_told_apart_from_one_that_is_away() -> None:
    """A `404` is a railroad nobody has written a script for and opens on the
    sample; anything else is a page that has not been told what the store
    holds and must not offer to overwrite it (ADR-0009 d.2, ADR-0015 d.5)."""
    asking = code(FACE.read_text())
    reading = asking[asking.index("export async function script(") :]
    reading = reading[: reading.index("\n}")]
    assert "answered.status === NOT_FOUND" in reading, "the two read alike"
    assert "return opened(null)" in reading, "a railroad with none opens on nothing"
    assert "} catch {" in reading, "a face that is away takes the page with it"


def test_the_editor_is_monospace() -> None:
    """A script is Python, where the indentation is the structure, and a
    proportional font hides which lines line up (#185). The rule is the
    scroller's: that is the element CodeMirror puts the text in."""
    text = rule(STYLES.read_text(), ".script .cm-scroller")
    assert "font-family: var(--sl-font-mono)" in text, "the editor is not monospace"


def test_the_editor_is_codemirrors_modules_and_not_basic_setup() -> None:
    """Five of them, named (ADR-0019 d.1).

    `basicSetup` is the bundle that would decide this instead, and what it
    carries is bracket closing, quote closing and a search panel — three
    things ADR-0019 d.2 says the editor does not have. What it offers is
    written out, so a module nobody asked for cannot arrive with a version
    bump.
    """
    built = code(EDITOR.read_text())
    for module in (
        "@codemirror/commands",
        "@codemirror/lang-python",
        "@codemirror/language",
        "@codemirror/state",
        "@codemirror/view",
    ):
        assert f'from "{module}"' in built, f"the editor is built without {module}"
    for refused in ("basicSetup", "closeBrackets", "@codemirror/search", "search("):
        assert refused not in built, f"the editor brings {refused}"


def test_the_editor_numbers_its_lines_and_matches_brackets() -> None:
    """Two of ADR-0019 d.2's, and this is where the second one is held.

    A compile error comes back from the face naming a line, so the numbers are
    what a reader matches it against. That they are drawn is asserted on a
    mounted editor (`ui/test/editor.test.ts`); the matching bracket is not,
    because CodeMirror marks it only while the editor has the keyboard and
    focusing one in happy-dom is not a thing that machine can do.
    """
    built = code(EDITOR.read_text())
    assert "lineNumbers()" in built, "the lines are not numbered"
    assert "bracketMatching()" in built, "the brackets are not matched"


def test_the_editor_is_in_the_main_bundle() -> None:
    """A dependency and not a development one (ADR-0019 d.5).

    Loading it on the script view alone was considered and left out: the view
    would need a loading state. So it rides on every load, and what keeps it
    there is which half of the manifest it is in — `vite` builds one chunk
    from `dependencies` and nothing from the other half.
    """
    manifest = json.loads(MANIFEST.read_text())
    named = {
        module
        for module in manifest["dependencies"]
        if module.startswith(("@codemirror/", "@lezer/"))
    }
    assert named, "the page does not depend on CodeMirror"
    held = set(manifest["devDependencies"]) & named
    assert not held, f"{sorted(held)} is a development dependency"


def test_the_indent_unit_is_four_spaces() -> None:
    """Spaces and not a tab: a script is Python, where a mixed indentation is a
    document that does not compile, and four is what the sample and every
    module of the package are written with (PEP 8).

    What a key does with it is run (`ui/test/editor.test.ts`); what is here is
    that the number the editor is configured with is the one number.
    """
    built = code(EDITOR.read_text())
    assert "export const INDENT = 4;" in built, "the indent unit is not four"
    assert (
        'indentUnit.of(" ".repeat(INDENT))' in built
    ), "the editor indents by something else"


def test_the_editors_colours_are_the_themes_and_are_in_the_sheet() -> None:
    """Six of them — a keyword, a string, a comment, a number, a decorator and
    the name of a function — each a Shoelace token, so both halves of the
    highlighting follow the system's light or dark setting (ADR-0019 d.3).

    The classes are the editor's and the colours are the sheet's. That is what
    keeps the view's colours in one file and in the file the scan for a written
    colour already reads (`HEX`, `tests/ui/paths.py`), and it is why the module
    that builds the editor asks for no colour at all.
    """
    built = code(EDITOR.read_text())
    assert "color:" not in built, "the editor writes a colour of its own"
    assert "--sl-" not in built, "the editor asks for a colour itself"
    styles = STYLES.read_text()
    for drawn in COLOURED:
        assert f'class: "tok-{drawn}"' in built, f"no {drawn} is told apart"
        painted = rule(styles, f".tok-{drawn}")
        assert re.search(
            r"color: var\(--sl-color-[a-z0-9-]+\)", painted
        ), f"the {drawn} is not drawn in a theme token"


def test_the_editors_inks_are_the_step_that_holds_in_both_themes() -> None:
    """The six token colours and the line numbers, each the -700 step (#218).

    Shoelace inverts its scale for the dark theme, so a step is read against
    the editor's background twice over, and -600 cleared 4.5:1 in one theme
    and not the other: a string was 3.3:1 in light and a keyword 3.9:1 in
    dark.

    The ratios themselves are computed from the palette, in the UI's own
    toolchain (`ui/test/editor.test.ts`): the palette arrives with the
    dependency and this repository holds no copy of it, so what the gate can
    read off the sheet is the step the sheet asks for.
    """
    styles = STYLES.read_text()
    inked = [f".tok-{drawn}" for drawn in COLOURED]
    inked.append(".script.cm-editor .cm-gutters")
    for selector in inked:
        assert re.search(
            r"color: var\(--sl-color-[a-z]+-700\)", rule(styles, selector)
        ), f"{selector} is not drawn in the -700 step"


def test_both_brackets_under_the_caret_are_washed_in_the_sheets_tokens() -> None:
    """The bracket under the caret and the one that closes it, and the bracket
    with no pair — which is every bracket while a line is being typed (#219).

    `@codemirror/language` washes both from its own base rules, in one colour
    for both themes. The sheet is where the view's colours are written, so both
    rules are here and both name a theme token (ADR-0019 d.3). That the text
    over a wash is still readable is computed from the palette
    (`ui/test/editor.test.ts`).
    """
    styles = STYLES.read_text()
    for bracket in ("matchingBracket", "nonmatchingBracket"):
        washed = rule(styles, f".script.cm-editor.cm-focused .cm-{bracket}")
        assert re.search(
            r"background: var\(--sl-color-[a-z]+-[0-9]+\)", washed
        ), f"the {bracket} is not washed in a theme token"


def test_a_failed_apply_is_marked_on_the_line_in_the_sheets_ink() -> None:
    """Two classes, the text under a rule and the number in the gutter, and the
    colours are the sheet's (ADR-0019 d.3, d.4).

    What marks a line and what clears it is run on an editor
    (`ui/test/editor.test.ts`). The ink is what that machine cannot see —
    happy-dom draws no boxes — so it is held here, and it is the one the
    refusal under the editor is drawn in: a mark in some other colour would be
    a second answer to which of them is the fault.
    """
    built = code(EDITOR.read_text())
    assert 'const MARK = "refused";' in built, "the marked text has no class"
    assert (
        'const MARK_GUTTER = "refused-line";' in built
    ), "the marked line's number has no class"
    styles = STYLES.read_text()
    underlined = rule(styles, ".script.cm-editor .refused")
    assert "text-decoration: underline" in underlined, "the line is not underlined"
    numbered = rule(styles, ".script.cm-editor .refused-line")
    for marked, drawn in (("text", underlined), ("number", numbered)):
        assert re.search(
            r"var\(--sl-color-danger-[0-9]+\)", drawn
        ), f"the marked {marked} is not drawn in the refusal's ink"


def test_the_pane_is_the_work_panes_and_not_the_chromes() -> None:
    """The chrome's values say *this is the same project* across rails49's UIs
    and stay on the chrome; a pane follows the system's theme, which is
    Shoelace's tokens (`look.css`). Its presses are Shoelace buttons and ask
    look for nothing.
    """
    styles = STYLES.read_text()
    assert not HEX.findall(styles), "the pane writes a colour out"
    asked = set(re.findall(r"var\((--[a-z0-9-]+)\)", styles))
    borrowed = {token for token in asked if not token.startswith("--sl-")}
    assert not borrowed, f"the pane takes the chrome's {borrowed}"


def test_the_presses_are_sized_for_a_thumb() -> None:
    """The pane is pressed on a phone held at the layout. Shoelace's `large`
    is taller than look's minimum for a thumb (`--rail-button`)."""
    presses = re.findall(r"<sl-button\b[^>]*", PANE.read_text())
    assert presses, "the pane draws no press"
    for control in presses:
        assert 'size="large"' in control, f"under a thumb: {control}"


def test_the_script_is_a_view_the_rail_offers() -> None:
    """One entry in the list both ends of the page read, and one shape on the
    rail (`view.ts`, `tests/ui/test_rail.py`). Which view a hash names is run
    rather than read (`ui/test/view.test.ts`)."""
    assert '"script"' in VIEW.read_text(), "the hash names no script view"
    assert "script: { label:" in VIEW.read_text(), "the rail draws it with no glyph"

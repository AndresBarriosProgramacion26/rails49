"""The control check on small example trees."""

import subprocess
from pathlib import Path

from controls import check


def tree(root: Path, files: dict[str, str]) -> Path:
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    for path, text in files.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(text)
    return root


def test_a_plain_button_split_over_lines_fails(tmp_path: Path) -> None:
    root = tree(
        tmp_path,
        {"control/ui/src/ui/x.ts": "html`\n  <button\n    @click=${go}\n  >Go</button>`;\n"},
    )
    assert check(root) == ["control/ui/src/ui/x.ts:2: <button"]


def test_a_widget_role_fails(tmp_path: Path) -> None:
    root = tree(
        tmp_path,
        {
            "occupancy/ui/src/a.ts": 'const a = 1;\nhtml`<div role="switch" aria-checked="true"></div>`;\n'
        },
    )
    assert check(root) == ['occupancy/ui/src/a.ts:2: role="switch"']


def test_a_role_that_is_not_a_widget_passes(tmp_path: Path) -> None:
    root = tree(
        tmp_path, {"look/src/a.ts": 'html`<div role="group"><p role="status"></p></div>`;\n'}
    )
    assert check(root) == []


def test_a_marked_control_passes(tmp_path: Path) -> None:
    root = tree(
        tmp_path,
        {
            "dccex/ui/src/a.ts": "// own control: the monitor row\n"
            "const row = '<button class=\"row\">';\n",
            "control/ui/src/ui/b.ts": "html`\n"
            "  <!-- // own control: the throttle slider -->\n"
            '  <div class="slider" role="slider"\n'
            "    aria-valuenow=${v}></div>`;\n",
        },
    )
    assert check(root) == []


def test_a_mark_two_lines_up_does_not_count(tmp_path: Path) -> None:
    root = tree(tmp_path, {"look/src/a.ts": "// own control: the about piece\n\n<button>\n"})
    assert check(root) == ["look/src/a.ts:3: <button"]


def test_shoelace_components_pass(tmp_path: Path) -> None:
    root = tree(
        tmp_path,
        {
            "control/ui/src/ui/a.ts": "html`<sl-button>Go</sl-button>\n"
            '<sl-input type="number"></sl-input><sl-select></sl-select>\n'
            "<sl-switch></sl-switch><sl-textarea></sl-textarea>`;\n"
            "// a <buttonbar> is no button\n",
        },
    )
    assert check(root) == []


def test_test_files_and_other_folders_are_skipped(tmp_path: Path) -> None:
    root = tree(
        tmp_path,
        {
            "control/ui/src/ui/a.test.ts": "html`<button>`;\n",
            "occupancy/ui/src/b.spec.ts": "html`<input>`;\n",
            "occupancy/ui/test/c.ts": "html`<input>`;\n",
            "jmri/src/d.ts": "html`<select>`;\n",
            "look/src/e.css": "button { }\n<button>\n",
        },
    )
    assert check(root) == []


def test_each_failure_names_file_and_line(tmp_path: Path) -> None:
    root = tree(
        tmp_path,
        {
            "look/src/a.ts": "\n" * 9 + "<input type=text>\n<textarea>\n",
            "dccex/ui/src/b.js": "<select\n>\n",
        },
    )
    assert check(root) == [
        "dccex/ui/src/b.js:1: <select",
        "look/src/a.ts:10: <input",
        "look/src/a.ts:11: <textarea",
    ]

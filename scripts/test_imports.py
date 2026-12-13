"""The import check on small example trees."""

import subprocess
from pathlib import Path

from imports import check

ALLOWED = """
[control]
takes = ["look"]

[dccex]
takes = ["control", "look"]
modules.control = ["tc49.lib.bus", "tc49.lib.mqtt"]

[look]

[page]
image_from = ["look"]
"""


def tree(root: Path, files: dict[str, str]) -> Path:
    """An example checkout: the allowed list, a manifest per folder, and files."""
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    base = {
        "allowed-imports.toml": ALLOWED,
        "control/pyproject.toml": '[project]\nname = "tc49"\n'
        '[tool.hatch.build.targets.wheel]\npackages = ["src/tc49"]\n',
        "control/src/tc49/lib/bus.py": "",
        "control/src/tc49/store/app.py": "",
        "dccex/pyproject.toml": '[project]\nname = "dccex"\n'
        '[tool.hatch.build.targets.wheel]\npackages = ["src/dccex_usb", "src/dccex"]\n',
        "look/package.json": '{"name": "@rails49/look"}',
    }
    for path, text in {**base, **files}.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(text)
    return root


def test_allowed_imports_pass(tmp_path: Path) -> None:
    root = tree(
        tmp_path,
        {
            "dccex/src/dccex/app.py": "from tc49.lib.bus import Bus\nfrom tc49.lib import mqtt\n",
            "dccex/ui/src/page.ts": "import { lookTheme } from '@rails49/look';\n",
            "control/ui/main.js": "import '@rails49/look/dist/look.css';\n",
            "control/src/tc49/store/run.py": "from tc49.store import app\nimport dccexample\n",
        },
    )
    assert check(root) == []


def test_control_importing_a_translator_fails(tmp_path: Path) -> None:
    root = tree(tmp_path, {"control/src/tc49/store/cs.py": "from dccex.protocol import encode\n"})
    assert check(root) == ["control/src/tc49/store/cs.py imports dccex.protocol.encode"]


def test_translator_importing_control_outside_the_bus_modules_fails(tmp_path: Path) -> None:
    root = tree(
        tmp_path,
        {"dccex/tests/test_x.py": "import tc49.store.app\nfrom tc49.lib import clock, bus\n"},
    )
    assert check(root) == [
        "dccex/tests/test_x.py imports tc49.lib.clock",
        "dccex/tests/test_x.py imports tc49.store.app",
    ]


def test_typescript_package_and_relative_path_out_of_the_folder_fail(tmp_path: Path) -> None:
    root = tree(
        tmp_path,
        {
            "look/src/a.ts": "export { x } from '../../dccex/ui/src/x';\n",
            "look/src/b.ts": "const m = await import('tc49-ui');\n",
            "control/ui/package.json": '{"name": "tc49-ui"}',
        },
    )
    assert check(root) == [
        "look/src/a.ts imports ../../dccex/ui/src/x",
        "look/src/b.ts imports tc49-ui",
    ]


def test_an_import_from_a_folder_an_image_is_only_built_from_fails(tmp_path: Path) -> None:
    root = tree(tmp_path, {"page/src/main.ts": "import { lookTheme } from '@rails49/look';\n"})
    assert check(root) == ["page/src/main.ts imports @rails49/look"]

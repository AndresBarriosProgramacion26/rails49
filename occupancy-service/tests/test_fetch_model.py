"""``deploy/fetch-model.sh``, which the service image's build runs for each model pin."""

import functools
import http.server
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest
from pins import fetch, model_pins

CONTENT = b"a model"
SHA256 = "97ff8a35544dcf40ad84047074439dd6aa3a0be469ea578a1b1c017d939ec61c"  # sha256sum of CONTENT.


@pytest.fixture
def served(tmp_path: Path) -> Iterator[str]:
    """The URL of a folder that holds ``model.onnx``, served over HTTP on this host."""
    folder = tmp_path / "served"
    folder.mkdir()
    (folder / "model.onnx").write_bytes(CONTENT)
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(folder))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()


def test_a_pin_puts_its_file_in_the_folder_under_its_own_name(served: str, tmp_path: Path) -> None:
    done = fetch(f"{served}/model.onnx#sha256={SHA256}", tmp_path / "models")
    assert done.returncode == 0, done.stderr
    assert [p.name for p in (tmp_path / "models").iterdir()] == ["model.onnx"]
    assert (tmp_path / "models" / "model.onnx").read_bytes() == CONTENT


def test_a_sha256_that_does_not_match_fails_and_leaves_no_file(served: str, tmp_path: Path) -> None:
    done = fetch(f"{served}/model.onnx#sha256={'0' * 64}", tmp_path / "models")
    assert done.returncode != 0
    assert "model.onnx" in done.stderr
    assert list((tmp_path / "models").iterdir()) == []


def test_a_file_that_is_not_there_fails(served: str, tmp_path: Path) -> None:
    done = fetch(f"{served}/missing.onnx#sha256={SHA256}", tmp_path / "models")
    assert done.returncode != 0
    assert not (tmp_path / "models" / "missing.onnx").exists()


def test_a_pin_with_no_sha256_fails(served: str, tmp_path: Path) -> None:
    done = fetch(f"{served}/model.onnx", tmp_path / "models")
    assert done.returncode != 0
    assert not (tmp_path / "models" / "model.onnx").exists()


def test_an_empty_pin_fetches_nothing(tmp_path: Path) -> None:
    done = fetch("", tmp_path / "models")
    assert done.returncode == 0, done.stderr
    assert not (tmp_path / "models").exists()


def test_each_pin_the_dockerfile_sets_fetches_with_its_sha256(pinned_models: Path) -> None:
    """A model pin in ``deploy/service.Dockerfile`` that does not fetch, or whose file does not
    match its sha256, fails the gate before the image is built."""
    assert sorted(p.name for p in pinned_models.iterdir()) == sorted(p.file for p in model_pins())

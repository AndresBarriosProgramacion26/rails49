"""``deploy/fetch-model.sh``, and the step of the service image's build that runs it for each model
pin."""

import contextlib
import functools
import http.server
import re
import subprocess
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest
from pins import DOCKERFILE, MODEL_PINS, fetch, model_pins
from rails49_testing.ports import free_port

CONTENT = b"a model"
SHA256 = "97ff8a35544dcf40ad84047074439dd6aa3a0be469ea578a1b1c017d939ec61c"  # sha256sum of CONTENT.
TRIES = 4  # fetch-model.sh's.
DROPPED = 0  # In place of a status: the connection closes with no answer.


@pytest.fixture(autouse=True)
def short_retry_delay(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FETCH_MODEL_RETRY_DELAY", "0.05")


@contextlib.contextmanager
def serving(handler: type[http.server.BaseHTTPRequestHandler] | functools.partial) -> Iterator[str]:
    """The URL of an HTTP server on this host."""
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()


@pytest.fixture
def served(tmp_path: Path) -> Iterator[str]:
    """The URL of a folder that holds ``model.onnx``, served over HTTP on this host."""
    folder = tmp_path / "served"
    folder.mkdir()
    (folder / "model.onnx").write_bytes(CONTENT)
    with serving(
        functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(folder))
    ) as url:
        yield url


@contextlib.contextmanager
def answering(*statuses: int) -> Iterator[tuple[str, list[str]]]:
    """The URL of a server that gives these answers in turn, the last one to every later request
    too, and the paths asked of it. A 200 carries ``CONTENT``."""
    asked: list[str] = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            status = statuses[min(len(asked), len(statuses) - 1)]
            asked.append(self.path)
            if status == DROPPED:
                return
            body = CONTENT if status == 200 else b"an error page"
            self.send_response(status)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    with serving(Handler) as url:
        yield url, asked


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


def test_a_file_that_is_not_there_fails_at_once_and_leaves_no_file(tmp_path: Path) -> None:
    with answering(404) as (url, asked):
        done = fetch(f"{url}/missing.onnx#sha256={SHA256}", tmp_path / "models")
    assert done.returncode != 0
    assert asked == ["/missing.onnx"]
    assert list((tmp_path / "models").iterdir()) == []


@pytest.mark.parametrize("failure", [504, 429, DROPPED])
def test_a_fetch_that_fails_is_tried_again_except_after_most_4xx_answers(
    failure: int, tmp_path: Path
) -> None:
    with answering(failure, 200) as (url, asked):
        done = fetch(f"{url}/model.onnx#sha256={SHA256}", tmp_path / "models")
    assert done.returncode == 0, done.stderr
    assert len(asked) == 2
    assert [p.name for p in (tmp_path / "models").iterdir()] == ["model.onnx"]
    assert (tmp_path / "models" / "model.onnx").read_bytes() == CONTENT


def test_a_fetch_that_keeps_failing_ends_and_leaves_no_file(tmp_path: Path) -> None:
    with answering(504) as (url, asked):
        done = fetch(f"{url}/model.onnx#sha256={SHA256}", tmp_path / "models")
    assert done.returncode != 0
    assert len(asked) == TRIES
    assert list((tmp_path / "models").iterdir()) == []


def test_a_refused_connection_is_tried_again(tmp_path: Path) -> None:
    url = f"http://127.0.0.1:{free_port()}/model.onnx"
    done = fetch(f"{url}#sha256={SHA256}", tmp_path / "models")
    assert done.returncode != 0
    assert done.stderr.count("curl: (7)") == TRIES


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


@pytest.mark.parametrize("failing", [None, *MODEL_PINS])
def test_the_dockerfiles_model_step_ends_at_the_first_fetch_that_fails(
    failing: str | None, tmp_path: Path
) -> None:
    """The step's own shell text, run here with a stand-in for ``fetch-model.sh`` that fails on one
    pin. Each pin's value is its name."""
    steps = re.findall(r"^RUN ((?:.*\\\n)*.*)$", DOCKERFILE.read_text(), re.MULTILINE)
    (step,) = [step for step in steps if "sh /fetch-model.sh" in step]
    command = re.sub(r"--mount=\S+ \\\n", "", step)
    fetched = tmp_path / "fetched"
    stand_in = tmp_path / "fetch-model.sh"
    stand_in.write_text(f'echo "$1" >> "{fetched}"\n[ "$1" != "{failing}" ]\n')
    done = subprocess.run(
        ["sh", "-c", command.replace("/fetch-model.sh", str(stand_in))],
        env={"PATH": "/usr/bin:/bin", **{name: name for name in MODEL_PINS}},
    )
    names: list[str] = list(MODEL_PINS)
    assert (done.returncode == 0) == (failing is None)
    assert fetched.read_text().split() == names[: names.index(failing) + 1 if failing else None]

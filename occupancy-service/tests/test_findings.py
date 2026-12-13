"""The findings files of the newest model tags, over real HTTP, with a local HTTP server in place
of GitHub and a local bare repository in place of r49."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fake_corpus import bare_r49, git
from fake_github import FakeGitHub
from fake_l1 import wait_for, write_archive
from test_corpus import serving
from test_saving import Service

from occupancy_service.corpus import Corpus

REPO = "rails49/rails49"
# Each findings file, by the model whose model tags publish it.
ROUTES = {
    "scored-positions.json": ("classifier", "/live/corpus/scored-positions.json"),
    "predictions.json": ("detector", "/live/corpus/predictions.json"),
}


def tag(model: str, day: str) -> str:
    return f"{model}-model-2026-12-{day}"


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def github() -> Iterator[FakeGitHub]:
    fake = FakeGitHub()
    yield fake
    fake.stop()


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def copy(tmp_path: Path, github: FakeGitHub, clock: Clock) -> Corpus:
    remote, _ = bare_r49(tmp_path)
    corpus = Corpus(tmp_path / "corpus", str(remote), api=github.url, clock=clock)
    corpus.start()
    wait_for(corpus.ready, 30)
    return corpus


@pytest.fixture
def box(tmp_path: Path) -> Path:
    folder = write_archive(tmp_path / "box.r49", {"s1": (160.0, 120.0)})
    (folder / "first.png").write_bytes(b"box reference")
    return folder


@pytest.fixture
def service(box: Path, copy: Corpus) -> Iterator[Service]:
    with serving(box, copy) as running_service:
        yield running_service


def none_answer(service: Service, route: str) -> tuple[int, bytes]:
    status, _, body = service.send("GET", route)
    return status, body


NONE = (404, b'{"error": "findings/none"}')


@pytest.mark.parametrize("file", ROUTES)
def test_the_route_serves_the_newest_release_file_and_names_its_tag(
    service: Service, github: FakeGitHub, file: str
) -> None:
    model, route = ROUTES[file]
    # Published in the other order than created, so the newest is by publish time.
    github.publish(REPO, tag(model, "11"), "2026-12-11T10:00:00Z", {file: b"new findings"})
    github.publish(REPO, tag(model, "10"), "2026-12-10T10:00:00Z", {file: b"old findings"})
    status, headers, body = service.send("GET", route)
    assert (status, body, headers["Model-Tag"]) == (200, b"new findings", tag(model, "11"))
    assert headers["Cache-Control"] == "no-store"


@pytest.mark.parametrize("file", ROUTES)
def test_a_release_with_no_such_file_is_passed_over(
    service: Service, github: FakeGitHub, file: str
) -> None:
    model, route = ROUTES[file]
    github.publish(REPO, tag(model, "10"), "2026-12-10T10:00:00Z", {file: b"findings"})
    github.publish(REPO, tag(model, "11"), "2026-12-11T10:00:00Z", {"model.onnx": b"model"})
    status, headers, body = service.send("GET", route)
    assert (status, body, headers["Model-Tag"]) == (200, b"findings", tag(model, "10"))


@pytest.mark.parametrize("file", ROUTES)
def test_a_release_of_the_other_model_or_an_installation_release_is_passed_over(
    service: Service, github: FakeGitHub, file: str
) -> None:
    model, route = ROUTES[file]
    other = "detector" if model == "classifier" else "classifier"
    github.publish(REPO, tag(model, "10"), "2026-12-10T10:00:00Z", {file: b"findings"})
    github.publish(REPO, tag(other, "11"), "2026-12-11T10:00:00Z", {file: b"other model"})
    github.publish(REPO, "2026.12.1", "2026-12-12T10:00:00Z", {file: b"installation"})
    github.publish(REPO, "model-2026-12-13", "2026-12-13T10:00:00Z", {file: b"former"})
    status, headers, body = service.send("GET", route)
    assert (status, body, headers["Model-Tag"]) == (200, b"findings", tag(model, "10"))


def releases_asked(github: FakeGitHub) -> list[str]:
    return [path for path in github.requests if "/releases?" in path]


def publish_others(github: FakeGitHub, file: str, count: int) -> None:
    """``count`` installation releases, published after the model releases, that hold ``file``."""
    for n in range(count):
        github.publish(REPO, f"2026.12.{n}", "2026-12-12T10:00:00Z", {file: b"installation"})


@pytest.mark.parametrize("file", ROUTES)
def test_the_newest_model_tag_on_the_second_page_of_the_list_is_found(
    service: Service, github: FakeGitHub, file: str
) -> None:
    model, route = ROUTES[file]
    github.publish(REPO, tag(model, "10"), "2026-12-10T10:00:00Z", {file: b"findings"})
    publish_others(github, file, 100)
    status, headers, body = service.send("GET", route)
    assert (status, body, headers["Model-Tag"]) == (200, b"findings", tag(model, "10"))
    assert len(releases_asked(github)) == 2


@pytest.mark.parametrize("file", ROUTES)
def test_no_second_page_is_asked_for_when_the_first_holds_a_model_tag(
    service: Service, github: FakeGitHub, file: str
) -> None:
    model, route = ROUTES[file]
    github.publish(REPO, tag(model, "09"), "2026-12-09T10:00:00Z", {file: b"old findings"})
    publish_others(github, file, 100)
    github.publish(REPO, tag(model, "10"), "2026-12-10T10:00:00Z", {file: b"findings"})
    status, headers, body = service.send("GET", route)
    assert (status, body, headers["Model-Tag"]) == (200, b"findings", tag(model, "10"))
    assert len(releases_asked(github)) == 1


@pytest.mark.parametrize("file", ROUTES)
def test_a_list_of_two_pages_with_no_such_release_answers_there_is_none(
    service: Service, github: FakeGitHub, file: str
) -> None:
    _, route = ROUTES[file]
    publish_others(github, file, 101)
    assert none_answer(service, route) == NONE
    assert len(releases_asked(github)) == 2


@pytest.mark.parametrize("file", ROUTES)
def test_with_no_such_release_the_route_answers_there_is_none(
    service: Service, github: FakeGitHub, file: str
) -> None:
    model, route = ROUTES[file]
    github.publish(REPO, tag(model, "11"), "2026-12-11T10:00:00Z", {"model.onnx": b"model"})
    assert none_answer(service, route) == NONE


@pytest.mark.parametrize("file", ROUTES)
def test_with_github_unreachable_the_kept_file_is_served(
    service: Service, github: FakeGitHub, clock: Clock, file: str
) -> None:
    model, route = ROUTES[file]
    github.publish(REPO, tag(model, "10"), "2026-12-10T10:00:00Z", {file: b"findings"})
    assert service.send("GET", route)[0] == 200
    github.stop()
    clock.now += 601
    status, headers, body = service.send("GET", route)
    assert (status, body, headers["Model-Tag"]) == (200, b"findings", tag(model, "10"))


def test_with_nothing_kept_and_github_unreachable_the_routes_answer_there_is_none(
    service: Service, github: FakeGitHub
) -> None:
    github.stop()
    for _, route in ROUTES.values():
        assert none_answer(service, route) == NONE


def test_the_kept_files_are_served_after_a_restart_with_github_unreachable(
    box: Path, copy: Corpus, github: FakeGitHub, clock: Clock
) -> None:
    for file, (model, _) in ROUTES.items():
        github.publish(REPO, tag(model, "10"), "2026-12-10T10:00:00Z", {file: file.encode()})
    with serving(box, copy) as service:
        for _, route in ROUTES.values():
            assert service.send("GET", route)[0] == 200
    github.stop()
    again = Corpus(copy.folder, copy.remote, api=github.url, clock=clock)
    again.start()
    wait_for(again.ready, 30)
    with serving(box, again) as service:
        for file, (model, route) in ROUTES.items():
            status, headers, body = service.send("GET", route)
            assert (status, body, headers["Model-Tag"]) == (200, file.encode(), tag(model, "10"))


def test_with_no_copy_both_routes_answer_there_is_none_and_ask_github_nothing(
    box: Path, github: FakeGitHub
) -> None:
    for file, (model, _) in ROUTES.items():
        github.publish(REPO, tag(model, "10"), "2026-12-10T10:00:00Z", {file: b"findings"})
    with serving(box, None) as service:
        for _, route in ROUTES.values():
            assert none_answer(service, route) == NONE
    assert github.requests == []


def test_with_a_copy_still_cloning_both_routes_answer_there_is_none_and_ask_github_nothing(
    box: Path, github: FakeGitHub, tmp_path: Path
) -> None:
    for file, (model, _) in ROUTES.items():
        github.publish(REPO, tag(model, "10"), "2026-12-10T10:00:00Z", {file: b"findings"})
    not_started = Corpus(tmp_path / "corpus", str(tmp_path / "none.git"), api=github.url)
    with serving(box, not_started) as service:
        for _, route in ROUTES.values():
            assert none_answer(service, route) == NONE
    assert github.requests == []


@pytest.mark.parametrize("file", ROUTES)
def test_github_is_asked_at_most_once_in_ten_minutes_and_then_a_newer_tag_is_served(
    service: Service, github: FakeGitHub, clock: Clock, file: str
) -> None:
    model, route = ROUTES[file]
    github.publish(REPO, tag(model, "10"), "2026-12-10T10:00:00Z", {file: b"first"})
    assert service.send("GET", route)[2] == b"first"
    asked = len(github.requests)
    github.publish(REPO, tag(model, "11"), "2026-12-11T10:00:00Z", {file: b"second"})
    clock.now += 599
    status, headers, body = service.send("GET", route)
    assert (status, body, headers["Model-Tag"]) == (200, b"first", tag(model, "10"))
    assert len(github.requests) == asked
    clock.now += 2
    status, headers, body = service.send("GET", route)
    assert (status, body, headers["Model-Tag"]) == (200, b"second", tag(model, "11"))


def test_the_kept_files_are_outside_the_clone_and_leave_it_unchanged(
    service: Service, github: FakeGitHub, copy: Corpus
) -> None:
    for file, (model, route) in ROUTES.items():
        github.publish(REPO, tag(model, "10"), "2026-12-10T10:00:00Z", {file: b"findings"})
        assert service.send("GET", route)[0] == 200
    assert git("status", "--porcelain", "--ignored", cwd=copy.folder) == ""
    kept = copy.folder.parent / "corpus-findings"
    assert {p.name for p in kept.iterdir()} >= set(ROUTES)

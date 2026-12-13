"""The box's copy of the corpus, over real HTTP, on the real L1 loop with a fake source, with a
local bare repository in place of r49 on GitHub."""

import hashlib
import json
import shutil
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
from fake_corpus import SHED, YARD, bare_r49, git
from fake_l1 import FakeScorer, FakeSource, running, wait_for, write_archive
from test_saving import Service, files_in

from occupancy_service.archive_writer import temp_beside
from occupancy_service.corpus import Corpus
from occupancy_service.l1 import L1Loop, L1Settings
from occupancy_service.server import LiveServer, ServerSettings

ONE_SENSOR = {"s1": (160.0, 120.0)}


@contextmanager
def serving(archive: Path, corpus: Corpus | None) -> Iterator[Service]:
    source = FakeSource()
    with running(L1Loop(L1Settings(archive), source, FakeScorer({"s1": 0.9}))) as loop:
        server = LiveServer(ServerSettings(port=0), loop, corpus=corpus)
        server.start()
        try:
            yield Service(server, loop, source, archive)
        finally:
            server.stop()


@pytest.fixture
def remote(tmp_path: Path) -> tuple[Path, str]:
    return bare_r49(tmp_path)


@pytest.fixture
def box(tmp_path: Path) -> Path:
    folder = write_archive(tmp_path / "box.r49", ONE_SENSOR)
    (folder / "first.png").write_bytes(b"box reference")
    return folder


@pytest.fixture
def copy(tmp_path: Path, remote: tuple[Path, str]) -> Corpus:
    corpus = Corpus(tmp_path / "corpus", str(remote[0]))
    corpus.start()
    wait_for(corpus.ready, 30)
    return corpus


@pytest.fixture
def service(box: Path, copy: Corpus) -> Iterator[Service]:
    with serving(box, copy) as running_service:
        yield running_service


def get_json(service: Service, path: str) -> tuple[int, Any]:
    status, _, body = service.send("GET", path)
    return status, json.loads(body)


def test_the_corpus_names_its_commit_and_each_archive_in_order_of_path(
    service: Service, remote: tuple[Path, str]
) -> None:
    assert get_json(service, "/live/corpus/") == (
        200,
        {
            "commit": remote[1],
            "archives": [
                {"path": YARD, "id": "yard-1", "name": "Alice's Yard"},
                {"path": SHED, "id": "shed-1", "name": "Bob's Shed"},
            ],
        },
    )


def test_with_no_copy_the_corpus_is_404_with_its_error_and_the_boxs_archive_is_as_before(
    box: Path,
) -> None:
    with serving(box, None) as service:
        assert get_json(service, "/live/corpus/") == (404, {"error": "corpus/none"})
        assert service.send("GET", f"/live/corpus/{YARD}/manifest.json")[0] == 404
        assert service.send("GET", "/live/archive/first.png")[2] == b"box reference"
        assert (
            service.send("PUT", "/live/archive/images/new.jpg", b"new", If_Match=service.etag())[0]
            == 204
        )
        assert set(service.served().l1) == {"s1"}


LABELS = json.dumps({"labeled_complete": True, "labels": []}).encode()


def corpus_etag(service: Service, archive: str) -> str:
    status, headers, _ = service.send("GET", f"/live/corpus/{archive}/manifest.json")
    assert status == 200
    return headers["ETag"]


def test_a_label_file_saved_on_a_corpus_archive_lands_in_its_folder_alone_and_is_listed(
    service: Service, copy: Corpus, box: Path
) -> None:
    others = {folder: files_in(folder) for folder in (box, copy.folder / "archives" / SHED)}
    path = f"/live/corpus/{YARD}/images/photo.jpg.json"
    assert service.send("PUT", path, LABELS, If_Match=corpus_etag(service, YARD))[0] == 204
    assert (copy.folder / "archives" / YARD / "images/photo.jpg.json").read_bytes() == LABELS
    assert {folder: files_in(folder) for folder in others} == others
    status, files = get_json(service, f"/live/corpus/{YARD}/")
    assert status == 200
    listed = {f["path"]: f["sha256"] for f in files["files"]}
    assert listed["images/photo.jpg.json"] == hashlib.sha256(LABELS).hexdigest()
    assert set(listed) == {
        "manifest.json",
        "first.png",
        "images/photo.jpg",
        "images/photo.jpg.json",
    }


def test_a_corpus_archives_file_is_served_at_its_path_under_the_corpus(service: Service) -> None:
    status, _, body = service.send("GET", f"/live/corpus/{SHED}/images/photo.jpg")
    assert (status, body) == (200, b"shed-1 photo")


def moved_track(manifest: dict[str, Any]) -> dict[str, Any]:
    manifest["layout"]["tracks"][0]["nodes"][0]["y"] = 130
    return manifest


def test_a_track_changed_under_the_same_id_is_accepted_on_a_corpus_archive_and_not_on_the_boxs(
    service: Service, copy: Corpus
) -> None:
    corpus_manifest = copy.folder / "archives" / YARD / "manifest.json"
    manifest = moved_track(json.loads(corpus_manifest.read_bytes()))
    body = json.dumps(manifest).encode()
    path = f"/live/corpus/{YARD}/manifest.json"
    assert service.send("PUT", path, body, If_Match=corpus_etag(service, YARD))[0] == 204
    assert json.loads(corpus_manifest.read_bytes()) == manifest

    assert service.refusal(moved_track(service.manifest())) == (422, "layout/same-id")


def test_a_save_on_a_corpus_archive_with_a_stale_if_match_is_refused(
    service: Service, copy: Corpus
) -> None:
    path = f"/live/corpus/{YARD}/images/photo.jpg.json"
    before = (copy.folder / "archives" / YARD / "images/photo.jpg.json").read_bytes()
    for stale in ('"stale"', corpus_etag(service, SHED), service.etag()):
        assert service.send("PUT", path, LABELS, If_Match=stale)[0] == 412
        assert service.send("DELETE", path, If_Match=stale)[0] == 412
    assert (copy.folder / "archives" / YARD / "images/photo.jpg.json").read_bytes() == before


def test_an_image_on_a_corpus_archive_is_deleted(service: Service, copy: Corpus) -> None:
    path = f"/live/corpus/{SHED}/images/photo.jpg"
    assert service.send("DELETE", path, If_Match=corpus_etag(service, SHED))[0] == 204
    assert not (copy.folder / "archives" / SHED / "images/photo.jpg").exists()


@pytest.mark.parametrize(
    "path",
    [
        "/live/corpus/alice/",
        "/live/corpus/alice/none.r49/manifest.json",
        "/live/corpus/alice/yard/manifest.json",
        "/live/corpus/../r49-work/archives/alice/yard.r49/manifest.json",
        "/live/corpus/%2e%2e/alice/yard.r49/manifest.json",
        "/live/corpus/.git/x.r49/config",
    ],
)
def test_a_path_that_is_no_corpus_archive_is_404(service: Service, path: str) -> None:
    assert service.send("GET", path)[0] == 404
    assert service.send("PUT", path, b"x", If_Match='"any"')[0] == 404


def test_a_second_start_leaves_a_change_in_the_copy(
    tmp_path: Path, copy: Corpus, remote: tuple[Path, str]
) -> None:
    labels = copy.folder / "archives" / YARD / "images/photo.jpg.json"
    labels.write_bytes(LABELS)
    again = Corpus(copy.folder, str(remote[0]))
    again.start()
    wait_for(again.ready, 30)
    assert labels.read_bytes() == LABELS


def test_a_clone_that_fails_leaves_no_copy_and_says_why(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    corpus = Corpus(tmp_path / "corpus", str(tmp_path / "no-such-remote"))
    corpus.start()
    wait_for(lambda: "cloning" in caplog.text and "failed" in caplog.text, 30)
    assert not corpus.ready()


def test_a_clone_that_fails_is_tried_again_and_gives_a_copy_once_the_remote_answers(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    corpus = Corpus(tmp_path / "corpus", str(tmp_path / "r49.git"), retry_s=0.1)
    corpus.start()
    wait_for(lambda: "cloning" in caplog.text and "failed" in caplog.text, 30)
    # Built aside and moved into place in one step, so no retry clones it half written.
    built, commit = bare_r49(tmp_path / "aside")
    built.rename(tmp_path / "r49.git")
    wait_for(corpus.ready, 30)
    assert corpus.commit() == commit


def test_a_folder_with_files_and_no_clone_leaves_no_copy_and_says_why(
    tmp_path: Path, remote: tuple[Path, str], caplog: pytest.LogCaptureFixture
) -> None:
    folder = tmp_path / "corpus"
    folder.mkdir()
    (folder / "stray.txt").write_text("x")
    corpus = Corpus(folder, str(remote[0]))
    corpus.start()
    wait_for(lambda: "holds files and no clone" in caplog.text, 30)
    assert not corpus.ready()
    assert files_in(folder) == {"stray.txt"}


def statistics(service: Service) -> dict[str, Any]:
    status, answer = get_json(service, "/live/corpus/statistics")
    assert status == 200
    return {archive.pop("path"): archive for archive in answer["archives"]}


def test_archives_that_share_a_reference_image_give_the_same_hash_and_a_third_another(
    service: Service, copy: Corpus
) -> None:
    again = copy.folder / "archives" / "alice/yard-b.r49"
    write_archive(again, None, id="yard-2")
    (again / "first.png").write_bytes(b"yard-1 reference")
    hashes = {path: archive["reference_sha256"] for path, archive in statistics(service).items()}
    assert hashes == {
        "alice/yard-b.r49": hashlib.sha256(b"yard-1 reference").hexdigest(),
        YARD: hashlib.sha256(b"yard-1 reference").hexdigest(),
        SHED: hashlib.sha256(b"shed-1 reference").hexdigest(),
    }


def test_an_archives_dpt_is_the_one_its_calibration_fits_and_none_with_no_calibration(
    service: Service, copy: Corpus
) -> None:
    bare = copy.folder / "archives" / "carol/bare.r49"
    bare.parent.mkdir()
    write_archive(bare, None, id="bare-1", calibration={})
    (bare / "first.png").write_bytes(b"bare reference")
    dpts = {path: archive["dpt"] for path, archive in statistics(service).items()}
    # 100 pixels to 100 mm at HO, whose gauge is 1435 / 87 mm.
    assert dpts == {
        YARD: pytest.approx(1435 / 87),
        SHED: pytest.approx(1435 / 87),
        "carol/bare.r49": None,
    }


def test_checked_points_with_and_without_a_reason_are_given_under_their_images_path(
    service: Service, copy: Corpus
) -> None:
    labels = {
        "labeled_complete": True,
        "checked": [{"x": 10, "y": 20, "reason": "car end"}, {"x": 30.5, "y": 40}],
    }
    folder = copy.folder / "archives" / SHED
    (folder / "first.png.json").write_text(json.dumps({"checked": [{"x": 1, "y": 2}]}))
    (folder / "images/photo.jpg.json").write_text(json.dumps(labels))
    answer = statistics(service)
    assert answer[SHED]["checked"] == [
        {"image": "first.png", "x": 1, "y": 2, "reason": None},
        {"image": "images/photo.jpg", "x": 10, "y": 20, "reason": "car end"},
        {"image": "images/photo.jpg", "x": 30.5, "y": 40, "reason": None},
    ]
    assert answer[YARD]["checked"] == []


def test_a_checked_point_saved_on_a_corpus_archive_is_in_the_next_answer(
    service: Service,
) -> None:
    labels = {"labeled_complete": True, "checked": [{"x": 5, "y": 6, "reason": "scenery"}]}
    path = f"/live/corpus/{YARD}/images/photo.jpg.json"
    body = json.dumps(labels).encode()
    assert service.send("PUT", path, body, If_Match=corpus_etag(service, YARD))[0] == 204
    assert statistics(service)[YARD]["checked"] == [
        {"image": "images/photo.jpg", "x": 5, "y": 6, "reason": "scenery"}
    ]


def test_with_no_copy_the_statistics_are_404_with_its_error(box: Path) -> None:
    with serving(box, None) as service:
        assert get_json(service, "/live/corpus/statistics") == (404, {"error": "corpus/none"})


def review(service: Service) -> None:
    """One label file changed, one image deleted and one image added, through the routes."""
    yard, shed = corpus_etag(service, YARD), corpus_etag(service, SHED)
    assert (
        service.send("PUT", f"/live/corpus/{YARD}/images/photo.jpg.json", LABELS, If_Match=yard)[0]
        == 204
    )
    assert service.send("DELETE", f"/live/corpus/{SHED}/images/photo.jpg", If_Match=shed)[0] == 204
    assert (
        service.send("PUT", f"/live/corpus/{YARD}/images/new.jpg", b"new", If_Match=yard)[0] == 204
    )


REVIEWED = {
    "changed": [f"{YARD}/images/new.jpg", f"{YARD}/images/photo.jpg.json"],
    "deleted": [f"{SHED}/images/photo.jpg"],
}


def test_changes_names_the_files_changed_and_deleted_since_the_copys_commit(
    service: Service, remote: tuple[Path, str]
) -> None:
    assert get_json(service, "/live/corpus/changes") == (
        200,
        {"commit": remote[1], "changed": [], "deleted": []},
    )
    review(service)
    assert get_json(service, "/live/corpus/changes") == (200, {"commit": remote[1], **REVIEWED})


def test_with_no_copy_changes_and_main_are_404(box: Path) -> None:
    with serving(box, None) as service:
        assert get_json(service, "/live/corpus/changes") == (404, {"error": "corpus/none"})
        status, _, body = service.send("POST", "/live/corpus/main", b"")
        assert (status, json.loads(body)) == (404, {"error": "corpus/none"})


def merge(tmp_path: Path, remote: tuple[Path, str], changes: dict[str, bytes | None]) -> str:
    """Commit ``changes`` to the remote's ``main``: bytes for a file under ``archives/``, None to
    remove it. The new commit."""
    work = tmp_path / "merge"
    git("clone", "-q", str(remote[0]), str(work))
    for path, data in changes.items():
        if data is None:
            (work / "archives" / path).unlink()
        else:
            (work / "archives" / path).write_bytes(data)
    git("add", "-A", cwd=work)
    git("commit", "-q", "-m", "fixes", cwd=work)
    git("push", "-q", "origin", "main", cwd=work)
    return git("rev-parse", "HEAD", cwd=work)


MERGED = {
    f"{YARD}/images/photo.jpg.json": LABELS,
    f"{SHED}/images/photo.jpg": None,
    f"{YARD}/images/new.jpg": b"new",
}


def post_main(service: Service, query: str = "", **headers: str) -> tuple[int, Any]:
    status, _, body = service.send("POST", f"/live/corpus/main{query}", b"", **headers)
    return status, json.loads(body)


def test_main_brings_a_copy_whose_fixes_have_merged_to_main_and_its_changes_are_then_empty(
    tmp_path: Path, service: Service, remote: tuple[Path, str]
) -> None:
    review(service)
    main = merge(tmp_path, remote, MERGED)
    assert post_main(service) == (200, {"commit": main})
    assert get_json(service, "/live/corpus/changes") == (
        200,
        {"commit": main, "changed": [], "deleted": []},
    )


def worktree(corpus: Corpus) -> dict[str, bytes]:
    """Every file of the copy outside ``.git``, with its bytes."""
    root = corpus.folder
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in root.rglob("*")
        if path.is_file() and ".git" not in path.relative_to(root).parts
    }


def test_main_refuses_a_change_main_does_not_hold_and_names_it_and_discard_drops_it(
    tmp_path: Path, service: Service, copy: Corpus, remote: tuple[Path, str]
) -> None:
    review(service)
    main = merge(tmp_path, remote, {**MERGED, f"{YARD}/images/photo.jpg.json": b"{}"})
    before = worktree(copy)
    assert post_main(service) == (
        409,
        {"error": "corpus/unsent", "files": [f"{YARD}/images/photo.jpg.json"]},
    )
    assert worktree(copy) == before
    assert get_json(service, "/live/corpus/changes") == (200, {"commit": remote[1], **REVIEWED})

    assert post_main(service, "?discard") == (200, {"commit": main})
    assert (copy.folder / "archives" / YARD / "images/photo.jpg.json").read_bytes() == b"{}"
    assert get_json(service, "/live/corpus/changes")[1]["changed"] == []


def test_discard_drops_an_added_image_and_brings_back_a_deleted_one(
    service: Service, copy: Corpus, remote: tuple[Path, str]
) -> None:
    review(service)
    assert post_main(service)[0] == 409
    assert post_main(service, "?discard") == (200, {"commit": remote[1]})
    assert get_json(service, "/live/corpus/changes") == (
        200,
        {"commit": remote[1], "changed": [], "deleted": []},
    )
    assert not (copy.folder / "archives" / YARD / "images/new.jpg").exists()
    assert (copy.folder / "archives" / SHED / "images/photo.jpg").read_bytes() == b"shed-1 photo"


def test_a_fetch_that_fails_answers_its_error_and_leaves_the_copy(
    service: Service, copy: Corpus, remote: tuple[Path, str]
) -> None:
    review(service)
    before = worktree(copy)
    shutil.rmtree(remote[0])
    for query in ("", "?discard"):
        status, answer = post_main(service, query)
        assert (status, answer["error"]) == (502, "corpus/fetch")
        assert answer["reason"]
    assert worktree(copy) == before
    assert get_json(service, "/live/corpus/changes") == (200, {"commit": remote[1], **REVIEWED})


def test_with_no_origin_the_changes_a_changed_file_and_main_are_answered(
    tmp_path: Path, service: Service, remote: tuple[Path, str]
) -> None:
    review(service)
    status, changes = get_json(service, "/live/corpus/changes")
    assert status == 200
    path = changes["changed"][1]
    assert service.send("GET", f"/live/corpus/{path}")[:3:2] == (200, LABELS)
    main = merge(tmp_path, remote, MERGED)
    assert post_main(service) == (200, {"commit": main})


def test_main_from_another_page_is_refused_and_from_the_own_page_is_answered(
    tmp_path: Path, service: Service, remote: tuple[Path, str]
) -> None:
    assert service.send("POST", "/live/corpus/main", b"", Origin="http://example.org")[0] == 403
    port = service.server.port
    origin = f"http://box:{port}"
    assert post_main(service, Origin=origin, Host=f"box:{port}") == (200, {"commit": remote[1]})


def test_a_save_still_being_written_is_no_change_and_does_not_stop_main(
    service: Service, copy: Corpus, remote: tuple[Path, str]
) -> None:
    target = copy.folder / "archives" / YARD / "images/photo.jpg.json"
    with temp_beside(target, [LABELS]):
        assert get_json(service, "/live/corpus/changes") == (
            200,
            {"commit": remote[1], "changed": [], "deleted": []},
        )
        assert post_main(service) == (200, {"commit": remote[1]})


def test_a_save_that_arrives_while_the_copy_is_brought_to_main_is_kept(
    service: Service, copy: Corpus, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = f"/live/corpus/{YARD}/images/photo.jpg.json"
    etag = corpus_etag(service, YARD)
    answers: list[int] = []
    unsent = copy._unsent

    def unsent_then_save(main: str) -> list[str]:
        found = unsent(main)
        saving = threading.Thread(
            target=lambda: answers.append(service.send("PUT", path, LABELS, If_Match=etag)[0])
        )
        saving.start()
        saving.join(1)
        return found

    monkeypatch.setattr(copy, "_unsent", unsent_then_save)
    assert post_main(service)[0] == 200
    wait_for(lambda: answers, 10)
    assert answers == [204]
    assert (copy.folder / "archives" / YARD / "images/photo.jpg.json").read_bytes() == LABELS

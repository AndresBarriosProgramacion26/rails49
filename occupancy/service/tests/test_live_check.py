"""The checker against a stub server: LIVE.md's rules, one broken at a time."""

import io
import json
import re
from pathlib import Path
from typing import Any

import pytest
from PIL import Image
from stub import (
    EVENTS,
    HEIGHT,
    LATEST,
    SENSORS,
    WIDTH,
    Part,
    Stub,
    answer,
    conforming,
    events,
    jpeg,
    manifest,
    no_frame_answer,
    sensors_file,
    serving,
)

from occupancy_service.live_check import check, main

LIVE_MD = (Path(__file__).parent.parent / "LIVE.md").read_text()


def failures(stub: Stub) -> list[str]:
    """The rules ``stub`` breaks. Each one must be a rule LIVE.md lists."""
    with serving(stub) as base:
        rules = rules_at(base, timeout=2)
    for rule in rules:
        assert f"`{rule}`" in LIVE_MD
    return rules


def rules_at(base: str, timeout: float) -> list[str]:
    return [failure.rule for failure in check(base, timeout=timeout)]


def latest_with(**changes: Any) -> dict[str, Any]:
    return answer() | changes


def l1_with(entry: Any) -> dict[str, Any]:
    return latest_with(l1=answer()["l1"] | {"C3.A": entry})


def serving_answer(
    name: str, fields: dict[str, Any] | None = None, removed: list[str] | None = None
) -> Stub:
    """A service with the conforming answer ``name`` of ``latest.json``, with ``fields`` in place
    of its own and ``removed`` left out. It has the answer's frame, patch parts and sensors."""
    base = conforming(name)
    latest = base | (fields or {})
    for key in removed or []:
        del latest[key]
    return Stub(
        latest=latest,
        frame=None if base["frame_id"] is None else jpeg(),
        patch_parts=[
            Part(part, jpeg(), f"{part}.jpg") for part in base.get("patches", {}).values()
        ],
        sensors=sensors_file(list(base["l1"])),
    )


@pytest.mark.parametrize("case", LATEST["conforming"], ids=lambda case: case["name"])
def test_accepts_each_conforming_answer_of_the_files(case: dict[str, Any]) -> None:
    assert failures(serving_answer(case["name"])) == []


@pytest.mark.parametrize(
    "case", LATEST["broken"], ids=[f"{case['rule']}-{i}" for i, case in enumerate(LATEST["broken"])]
)
def test_refuses_each_broken_answer_of_the_files_with_its_rule(case: dict[str, Any]) -> None:
    stub = serving_answer(case["answer"], case.get("fields"), case.get("removed"))
    assert failures(stub) == [case["rule"]]


@pytest.mark.parametrize("case", EVENTS["conforming"], ids=lambda case: case["name"])
def test_accepts_each_conforming_list_of_events(case: dict[str, Any]) -> None:
    assert failures(Stub(events=case["events"])) == []


@pytest.mark.parametrize(
    "case", EVENTS["broken"], ids=[f"{case['rule']}-{i}" for i, case in enumerate(EVENTS["broken"])]
)
def test_refuses_each_broken_list_of_events_with_its_rule(case: dict[str, Any]) -> None:
    assert failures(Stub(events=case["events"])) == [case["rule"]]


def test_refuses_a_missing_sensor() -> None:
    assert failures(Stub(latest=latest_with(l1={"C3.A": {"state": "clear"}}))) == [
        "l1/missing-sensor"
    ]


def test_refuses_a_sensor_not_in_the_manifest() -> None:
    l1 = answer()["l1"] | {"ghost": {"state": "clear"}}
    assert failures(Stub(latest=latest_with(l1=l1))) == ["l1/extra-sensor"]


def test_the_sensors_come_from_the_sensors_file() -> None:
    assert failures(Stub(sensors=sensors_file(["C3.A"]))) == ["l1/extra-sensor"]


def test_an_archive_with_no_sensors_file_has_no_sensors() -> None:
    stub = Stub(not_found={"/base/archive/sensors.json"})
    assert set(failures(stub)) == {"l1/extra-sensor", "events/extra-sensor"}


def test_refuses_a_sensors_file_the_published_reader_refuses() -> None:
    assert failures(Stub(sensors=b'{"sensors": "many"}')) == ["archive/sensors"]


def paused_l1(reason: str) -> dict[str, Any]:
    return {sensor: {"state": "unknown", "reason": reason} for sensor in SENSORS}


@pytest.mark.parametrize("reason", ["track power off", "classifier paused"])
def test_accepts_a_frame_not_scored_while_paused(reason: str) -> None:
    assert failures(Stub(latest=latest_with(l1=paused_l1(reason), scores={}))) == []


@pytest.mark.parametrize("reason", ["track power off", "classifier paused"])
def test_refuses_a_score_for_a_sensor_not_scored_while_paused(reason: str) -> None:
    latest = latest_with(l1=paused_l1(reason), scores={"C3.A": 0.9})
    assert failures(Stub(latest=latest)) == ["latest/unscored"]


@pytest.mark.parametrize("reason", ["track power off", "classifier paused"])
def test_refuses_timings_with_a_frame_not_scored_while_paused(reason: str) -> None:
    latest = latest_with(l1=paused_l1(reason), timings={"rate_fps": 14.5})
    assert failures(Stub(latest=latest)) == ["latest/unscored"]


def test_accepts_timings_with_no_frame_while_paused() -> None:
    latest = no_frame_answer() | {"l1": paused_l1("track power off"), "timings": {"rate_fps": 1}}
    assert failures(Stub(latest=latest, frame=None)) == []


def test_refuses_a_patch_for_a_sensor_not_scored_while_paused() -> None:
    latest = latest_with(l1=paused_l1("classifier paused"), patches={"C3.A": "patch-0"})
    stub = Stub(latest=latest, patch_parts=[Part("patch-0", jpeg(), "patch-0.jpg")])
    assert failures(stub) == ["latest/unscored"]


def test_refuses_a_frame_part_with_no_filename() -> None:
    assert failures(Stub(frame_filename=None)) == ["frame/no-filename"]


def test_refuses_a_frame_part_with_an_empty_filename() -> None:
    assert failures(Stub(frame_filename="")) == ["frame/no-filename"]


def test_refuses_a_wrong_frame_size() -> None:
    assert failures(Stub(frame=jpeg(WIDTH + 1, HEIGHT))) == ["frame/size"]


def test_refuses_a_frame_that_does_not_decode() -> None:
    assert failures(Stub(frame=b"not a jpeg")) == ["frame/jpeg"]


def test_refuses_a_frame_that_is_not_a_jpeg() -> None:
    out = io.BytesIO()
    Image.new("RGB", (WIDTH, HEIGHT)).save(out, "PNG")
    assert failures(Stub(frame=out.getvalue())) == ["frame/jpeg"]


def test_refuses_a_truncated_jpeg() -> None:
    assert failures(Stub(frame=jpeg()[:200])) == ["frame/jpeg"]


def test_refuses_a_missing_json_part() -> None:
    assert failures(Stub(json_name="other")) == ["latest/json-part"]


def test_refuses_a_json_part_with_a_filename() -> None:
    assert failures(Stub(json_filename="latest.json")) == ["latest/json-part"]


def test_refuses_a_json_part_that_is_not_an_object() -> None:
    assert failures(Stub(latest=[])) == ["latest/json-part"]


def test_refuses_nan_in_the_json_part() -> None:
    assert failures(Stub(raw_json=b'{"version": NaN}')) == ["latest/json-part"]


def test_refuses_an_answer_that_is_not_multipart() -> None:
    assert failures(Stub(latest_type="application/json")) == ["latest/content-type"]


def test_refuses_multipart_with_no_closing_delimiter() -> None:
    assert failures(Stub(truncate_latest=True)) == ["latest/multipart"]


def patched() -> Stub:
    """A conforming service offering patches."""
    return serving_answer("every optional field")


def test_refuses_a_patches_entry_naming_a_missing_part() -> None:
    stub = patched()
    stub.patch_parts.pop()
    assert failures(stub) == ["patches/missing-part"]


def test_refuses_a_patch_part_with_no_filename() -> None:
    stub = patched()
    stub.patch_parts[0] = Part("patch-0", jpeg())
    assert failures(stub) == ["patches/no-filename"]


def test_asks_for_patches_alongside_after() -> None:
    stub = patched()
    with serving(stub) as base:
        assert check(base, timeout=2) == []
    assert "/base/latest?after=f-41&patches=1&times=1" in stub.requests


def test_asks_for_times() -> None:
    stub = patched()
    with serving(stub) as base:
        check(base, timeout=2)
    assert "/base/latest?patches=1&times=1" in stub.requests


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("scores", {"ghost": 0.5}),
        ("patches", {"ghost": "patch-0"}),
        ("changes", {"ghost": 1}),
        ("last_messages", {"ghost": {}}),
    ],
)
def test_refuses_an_optional_field_naming_a_sensor_not_in_the_manifest(
    field: str, value: Any
) -> None:
    assert failures(serving_answer("every optional field", {field: value})) == [f"optional/{field}"]


@pytest.mark.parametrize(
    "stream",
    [
        b'data: {"sensor": "C3.A", "state": "clear"}\r\n\r\n'
        b'data: {"sensor": "say \\"hi\\"", "state": "clear"}\r\n\r\n',
        b': keep-alive\n\ndata:{"sensor": "C3.A", "state": "clear"}\n\n'
        b'data: {"sensor": "say \\"hi\\"",\ndata: "state": "clear"}\n\n',
    ],
)
def test_accepts_the_forms_of_a_server_sent_event(stream: bytes) -> None:
    assert failures(Stub(raw_events=stream)) == []


def test_refuses_events_missing_a_sensor_when_the_stream_closes() -> None:
    assert failures(Stub(events=events()[:1])) == ["events/missing-sensor"]


def test_refuses_events_missing_a_sensor_when_the_stream_stays_open() -> None:
    stub = Stub(events=events()[:1], hold_events=5)
    with serving(stub) as base:
        assert rules_at(base, timeout=0.2) == ["events/missing-sensor"]


def test_refuses_a_stream_of_only_keep_alives_by_the_deadline() -> None:
    stub = Stub(raw_events=b": keep-alive\n\n", repeat_events=True)
    with serving(stub) as base:
        assert rules_at(base, timeout=0.2) == ["events/missing-sensor"] * len(SENSORS)


def test_refuses_named_events_which_onmessage_does_not_see() -> None:
    stream = b"".join(f"event: l1\ndata: {json.dumps(event)}\n\n".encode() for event in events())
    assert failures(Stub(raw_events=stream)) == ["events/missing-sensor"] * len(SENSORS)


def test_the_worked_examples_in_live_md_conform() -> None:
    latest, stream = re.findall(r"```http\n(.*?)```", LIVE_MD, re.DOTALL)
    head, _, body = latest.partition("\n\n")
    no_frame = re.findall(r"```json\n(.*?)```", LIVE_MD, re.DOTALL)[0]
    archive = json.dumps(manifest(1920, 1080)).encode()
    sensors = sensors_file(["C3.A", "C3.B"])
    raw_events = stream.partition("\n\n")[2].encode()
    raw_latest = body.replace("\n", "\r\n").encode().replace(b"<JPEG bytes>", jpeg(1920, 1080))
    latest_type = head.splitlines()[1].removeprefix("Content-Type: ")
    with_frame = Stub(
        manifest=archive,
        sensors=sensors,
        raw_latest=raw_latest,
        latest_type=latest_type,
        raw_events=raw_events,
    )
    without_frame = Stub(
        manifest=archive,
        sensors=sensors,
        latest=json.loads(no_frame),
        frame=None,
        raw_events=raw_events,
    )
    assert failures(with_frame) == []
    assert failures(without_frame) == []


def test_refuses_an_event_for_a_sensor_not_in_the_manifest() -> None:
    assert failures(Stub(events=[{"sensor": "ghost", "state": "clear"}, *events()])) == [
        "events/extra-sensor"
    ]


def test_refuses_event_data_that_is_not_json() -> None:
    stream = b"data: not json\n\n" + b"".join(
        f"data: {json.dumps(event)}\n\n".encode() for event in events()
    )
    assert failures(Stub(raw_events=stream)) == ["events/data"]


def test_refuses_events_with_the_wrong_content_type() -> None:
    assert failures(Stub(events_type="application/json")) == ["events/content-type"]


def test_refuses_a_manifest_with_the_wrong_content_type() -> None:
    assert failures(Stub(manifest_type="text/plain")) == ["archive/content-type"]


def test_accepts_a_manifest_content_type_with_a_charset() -> None:
    assert failures(Stub(manifest_type="application/json; charset=utf-8")) == []


def test_refuses_a_manifest_the_published_reader_refuses() -> None:
    assert failures(Stub(manifest=b'{"version": 4}')) == ["archive/manifest"]


@pytest.mark.parametrize(
    ("path", "rule"),
    [
        ("/base/archive/manifest.json", "archive/status"),
        ("/base/latest", "latest/status"),
        ("/base/events", "events/status"),
    ],
)
def test_refuses_a_required_url_that_is_not_there(path: str, rule: str) -> None:
    assert failures(Stub(not_found={path})) == [rule]


def test_names_an_unreachable_service() -> None:
    with serving(Stub()) as base:
        pass
    assert rules_at(base, timeout=0.2) == ["http/unreachable"]


def test_accepts_a_base_url_with_a_trailing_slash() -> None:
    with serving(Stub()) as base:
        assert check(f"{base}/", timeout=2) == []


def test_the_command_exits_zero_on_a_conforming_service(capsys: pytest.CaptureFixture[str]) -> None:
    with serving(Stub()) as base:
        main([base])
    assert "conforms" in capsys.readouterr().out


def test_the_command_exits_non_zero_and_names_each_failure(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with serving(Stub(frame_filename=None, frame=jpeg(WIDTH + 1, HEIGHT))) as base:
        with pytest.raises(SystemExit) as exit_info:
            main([base])
    assert exit_info.value.code == 1
    out = capsys.readouterr().out
    assert "frame/no-filename" in out
    assert "frame/size" in out


def test_refuses_a_stray_part_on_the_json_only_answer() -> None:
    stub = Stub(
        latest=no_frame_answer(), frame=None, patch_parts=[Part("patch-0", jpeg(), "patch-0.jpg")]
    )
    assert failures(stub) == ["latest/no-frame-parts"]


def test_refuses_patches_dropped_when_asked_alongside_after() -> None:
    stub = patched()
    stub.patches_with_after = False
    assert failures(stub) == ["patches/after"]


def test_names_a_number_too_large_for_a_float() -> None:
    assert failures(Stub(latest=l1_with({"state": "occupied", "confidence": 10**400}))) == [
        "l1/occupied-confidence"
    ]
    assert failures(Stub(latest=latest_with(timings={"cut_ms": 10**400}))) == ["optional/timings"]


def test_names_an_infinite_number() -> None:
    raw = json.dumps(latest_with(threshold=0)).replace('"threshold": 0', '"threshold": 1e999')
    assert failures(Stub(raw_json=raw.encode())) == ["optional/threshold"]


def test_names_json_nested_too_deep_to_read() -> None:
    assert failures(Stub(raw_json=b"[" * 200_000)) == ["latest/json-part"]


def test_names_a_frame_too_large_to_decode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 10)
    assert failures(Stub()) == ["frame/jpeg"]


def save_rules(stub: Stub) -> list[str]:
    """The rules ``stub`` breaks with ``--save``. Each one must be a rule LIVE.md lists."""
    with serving(stub) as base:
        rules = [failure.rule for failure in check(base, timeout=2, save=True)]
    for rule in rules:
        assert f"`{rule}`" in LIVE_MD
    return rules


def test_without_the_flag_the_checker_writes_nothing() -> None:
    stub = Stub(offers_saving=True, checks_if_match=False)
    before = stub.manifest
    with serving(stub) as base:
        assert check(base, timeout=2) == []
    assert stub.writes == []
    assert stub.manifest == before


def test_save_accepts_a_service_that_saves_and_leaves_the_manifest_as_it_was() -> None:
    stub = Stub(offers_saving=True)
    before = stub.manifest
    assert save_rules(stub) == []
    assert stub.writes == [before]
    assert stub.manifest == before


def test_save_accepts_a_service_with_no_etag_that_answers_405() -> None:
    assert save_rules(Stub()) == []


@pytest.mark.parametrize(
    "stub",
    [Stub(not_offered_status=204), Stub(not_offered_status=501), Stub(not_offered_allow=None)],
)
def test_save_refuses_a_service_with_no_etag_that_does_not_answer_405(stub: Stub) -> None:
    assert save_rules(stub) == ["save/not-offered"] * 2  # One for PUT, and one for DELETE.


def test_save_refuses_a_stub_that_skips_if_match() -> None:
    assert save_rules(Stub(offers_saving=True, checks_if_match=False)) == [
        "save/if-match-missing",
        "save/if-match-stale",
    ]


def test_save_refuses_a_stub_that_skips_the_origin_check() -> None:
    assert save_rules(Stub(offers_saving=True, checks_origin=False)) == ["save/origin"]


def test_save_refuses_a_stub_that_takes_a_bad_manifest_and_puts_the_old_one_back() -> None:
    stub = Stub(offers_saving=True, checks_manifest=False)
    before = stub.manifest
    assert save_rules(stub) == ["save/manifest-refused"]
    assert stub.manifest == before


def test_save_refuses_a_422_with_no_error_field() -> None:
    assert save_rules(Stub(offers_saving=True, no_error_field=True)) == ["save/manifest-refused"]


def test_save_refuses_an_etag_that_is_not_the_sha_256_of_the_bytes() -> None:
    rules = save_rules(Stub(offers_saving=True, wrong_etag='"not-the-digest"'))
    assert rules == ["save/etag"]


def test_save_refuses_a_rewrite_that_fails() -> None:
    assert save_rules(Stub(offers_saving=True, rewrite_fails=True)) == ["save/rewrite"]


def test_the_command_takes_the_save_flag(capsys: pytest.CaptureFixture[str]) -> None:
    stub = Stub(offers_saving=True, checks_origin=False)
    with serving(stub) as base:
        with pytest.raises(SystemExit):
            main([base, "--save"])
    assert "save/origin" in capsys.readouterr().out


UNNAMED = object()
"""A ``railroad`` left out of the answer, as a path that does not depend on it has."""


def no_archive(railroad: Any) -> Stub:
    """A service with no archive, serving a frame at a size of the camera's own."""
    body: dict[str, Any] = {"error": "archive/none"}
    if railroad is not UNNAMED:
        body["railroad"] = railroad
    return Stub(
        manifest=json.dumps(body).encode(),
        manifest_status=404,
        latest=latest_with(l1={}, scores={}),
        frame=jpeg(WIDTH * 2, HEIGHT * 2),
        events=[],
    )


@pytest.mark.parametrize("railroad", ["Riverton", None, UNNAMED])
def test_accepts_a_service_with_no_archive(railroad: Any) -> None:
    assert failures(no_archive(railroad)) == []


@pytest.mark.parametrize("railroad", ["", 49])
def test_with_no_archive_a_railroad_that_is_no_name_is_refused(railroad: Any) -> None:
    assert failures(no_archive(railroad)) == ["archive/none"]


def test_with_no_archive_the_sensors_of_l1_are_extra() -> None:
    stub = no_archive(None)
    stub.latest = answer()
    assert "l1/extra-sensor" in failures(stub)


def test_save_accepts_a_service_with_an_archive_that_refuses_a_create_with_412() -> None:
    stub = Stub(offers_saving=True, offers_create=True)
    assert save_rules(stub) == []
    assert stub.creates == []


@pytest.mark.parametrize("railroad", ["Riverton", None])
def test_save_with_no_archive_checks_the_create_and_creates_nothing(railroad: Any) -> None:
    stub = no_archive(railroad)
    stub.offers_create = True
    assert save_rules(stub) == []
    assert stub.creates == []


def test_save_with_no_archive_accepts_a_service_that_offers_no_create() -> None:
    assert save_rules(no_archive(None)) == []


def test_save_refuses_a_create_not_offered_with_no_allow() -> None:
    stub = no_archive(None)
    stub.create_allow = None
    assert save_rules(stub) == ["create/not-offered"]


def test_save_refuses_a_create_that_skips_if_none_match() -> None:
    stub = no_archive("Riverton")
    stub.offers_create, stub.checks_if_none_match = True, False
    assert save_rules(stub) == ["create/if-none-match-missing"]


def test_save_refuses_a_create_that_skips_the_origin_check() -> None:
    stub = no_archive(None)
    stub.offers_create, stub.checks_origin = True, False
    assert save_rules(stub) == ["create/origin"]


def test_save_refuses_a_create_over_an_archive_it_read() -> None:
    stub = Stub(offers_saving=True, offers_create=True, checks_exists=False)
    assert save_rules(stub) == ["create/exists"]


def test_save_refuses_a_create_that_takes_a_body_that_is_no_manifest() -> None:
    stub = no_archive("Riverton")
    stub.offers_create, stub.checks_created_manifest = True, False
    assert save_rules(stub) == ["create/refused"]


def test_save_refuses_a_create_refused_with_no_error_field() -> None:
    stub = no_archive("Riverton")
    stub.offers_create, stub.no_error_field = True, True
    assert save_rules(stub) == ["create/refused"]


def test_save_makes_no_save_from_a_create() -> None:
    stub = Stub(offers_saving=True, offers_create=True, checks_if_match=False)
    stub.checks_manifest = False
    save_rules(stub)
    assert all(write.startswith(b"{") for write in stub.writes)


@pytest.mark.parametrize(
    ("railroad", "rules"),
    [(None, []), ("Riverton", ["create/refused"]), (UNNAMED, ["create/refused"])],
)
def test_save_accepts_409_on_a_create_only_with_no_railroad(
    railroad: Any, rules: list[str]
) -> None:
    stub = no_archive(railroad)
    stub.offers_create, stub.no_railroad_409 = True, True
    assert save_rules(stub) == rules

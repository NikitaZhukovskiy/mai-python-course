from copy import deepcopy
from dataclasses import FrozenInstanceError, asdict

import pytest

from school_lab.errors import SubmissionError
from school_lab.hashing import submission_hash
from school_lab.parsing import decode_json, parse_submission


@pytest.mark.parametrize(
    ("updates", "code", "field"),
    [
        ({"schema_version": True}, "schema_error", "schema_version"),
        ({"schema_version": 2}, "unsupported_version", "schema_version"),
        ({"student_id": " "}, "schema_error", "student_id"),
        ({"student_id": 1}, "schema_error", "student_id"),
        ({"submitted_at": "yesterday"}, "schema_error", "submitted_at"),
        ({"submitted_at": "2026-09-01T10:00:00"}, "schema_error", "submitted_at"),
        ({"template_id": " "}, "schema_error", "template_id"),
        ({"text": "", "code": " \n"}, "schema_error", "text/code"),
        ({"code": 42}, "schema_error", "code"),
        ({"extra": None}, "schema_error", "extra"),
    ],
)
def test_bad_input(raw, service, updates, code, field):
    raw.update(updates)
    before = deepcopy(raw)
    with pytest.raises(SubmissionError) as err:
        service.accept(raw)
    assert (err.value.code, err.value.field) == (code, field)
    assert raw == before
    assert len(service.repository) == 0


@pytest.mark.parametrize(
    ("change", "field"),
    [
        (lambda d: d.pop("purpose"), "ai_declaration.purpose"),
        (lambda d: d.update(used="false"), "ai_declaration.used"),
        (lambda d: d.update(used=True), "ai_declaration"),
        (lambda d: d.update(extra=1), "ai_declaration.extra"),
    ],
)
def test_invalid_declaration(raw, change, field):
    change(raw["ai_declaration"])
    before = deepcopy(raw)
    with pytest.raises(SubmissionError) as err:
        parse_submission(raw)
    assert (err.value.code, err.value.field) == ("schema_error", field)
    assert raw == before


def test_snapshot_and_identity(raw, service):
    before = deepcopy(raw)
    first = service.accept(raw)
    original = service.repository.get(first.submission_id)
    assert asdict(original) == raw == before
    assert first.status == "accepted"
    duplicate = service.accept(dict(reversed(list(raw.items()))))
    assert duplicate.submission is first.submission is original
    assert (
        duplicate.status == "duplicate" and duplicate.content_hash == first.content_hash
    )
    raw["code"] += "\n"
    raw["ai_declaration"]["verified_by_student"] = False
    with pytest.raises(SubmissionError) as err:
        service.accept(raw)
    assert err.value.code == "conflict"
    assert asdict(original) == before
    assert len(service.repository) == 1
    raw["submission_id"] = "new-version"
    new = service.accept(raw)
    assert new.status == "accepted" and new.content_hash != first.content_hash
    assert asdict(service.repository.get("new-version")) == raw
    assert service.repository.get(first.submission_id) is original
    with pytest.raises(FrozenInstanceError):
        original.ai_declaration.used = True


def test_hash_preserves_source(raw):
    digest = submission_hash(parse_submission(raw))
    assert len(digest) == 64
    for changes in (
        {"code": raw["code"] + "\n"},
        {"submitted_at": "2026-09-01T07:01:00Z"},
    ):
        assert submission_hash(parse_submission(raw | changes)) != digest


@pytest.mark.parametrize(
    "line", ['{"x":{"a":1,"a":2}}', "NaN", "Infinity", "", "{broken"]
)
def test_invalid_json(line):
    with pytest.raises(SubmissionError) as err:
        decode_json(line)
    assert err.value.code == "invalid_json"

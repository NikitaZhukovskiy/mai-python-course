import json
from copy import deepcopy
from io import BytesIO, StringIO
from pathlib import Path

import pytest

from school_lab.cli import main
from school_lab.importer import import_source
from school_lab.sources import InMemorySource, JSONLSource, StringIOSource

DATA = Path(__file__).resolve().parents[1] / "data"


@pytest.mark.parametrize("kind", ["file", "memory", "stream"])
def test_source_contract(kind, corpus):
    stream = StringIO((DATA / "submissions.jsonl").read_text(encoding="utf-8"))
    stream.seek(5)
    source = {
        "file": JSONLSource(DATA / "submissions.jsonl"),
        "memory": InMemorySource(corpus),
        "stream": StringIOSource(stream),
    }[kind]
    before = deepcopy(corpus)
    for _ in range(2):
        with source.open() as records:
            for n, expected in enumerate(before, 1):
                row = next(records)
                assert (row.line_no, row.raw, row.error) == (n, expected, None)
                row.raw["ai_declaration"].clear()
            assert next(records, None) is None
    assert corpus == before
    assert not stream.closed and stream.tell() == 5


@pytest.mark.parametrize("exit_mode", ["normal", "break", "exception"])
def test_file_closes(monkeypatch, exit_mode):
    handle = BytesIO(b"1\n2\n")
    monkeypatch.setattr(Path, "open", lambda *args: handle)

    def consume():
        with JSONLSource(Path("example")).open() as records:
            for _ in records:
                if exit_mode == "break":
                    break
                if exit_mode == "exception":
                    raise RuntimeError("consumer")

    if exit_mode == "exception":
        with pytest.raises(RuntimeError, match="consumer"):
            consume()
    else:
        consume()
    assert handle.closed


def test_bad_lines_do_not_consume_next_record(tmp_path):
    path = tmp_path / "input"
    path.write_bytes(b"123456789012345\n\xff\n\n1\n")
    with JSONLSource(path, max_line_bytes=4).open() as rows:
        result = list(rows)
    assert [(r.line_no, r.error.code) for r in result[:3]] == [
        (1, "invalid_json"),
        (2, "invalid_json"),
        (3, "invalid_json"),
    ]
    assert result[3].raw == 1


def test_mixed_import(service):
    summary = import_source(JSONLSource(DATA / "invalid_submissions.jsonl"), service)
    assert summary.accepted == ["sub-001", "sub-002"]
    assert summary.duplicate == ["sub-001"]
    assert [(r["line_no"], r["code"]) for r in summary.errors] == [
        (2, "invalid_json"),
        (4, "conflict"),
        (5, "schema_error"),
    ]
    assert len(service.repository) == 2


@pytest.mark.parametrize(
    ("filename", "status"),
    [("submissions.jsonl", 0), ("invalid_submissions.jsonl", 1), ("missing.jsonl", 2)],
)
def test_cli(filename, status, capsys):
    assert main(["import", str(DATA / filename)]) == status
    stdout, stderr = capsys.readouterr()
    if status == 2:
        assert stdout == "" and json.loads(stderr)["code"] == "source_unavailable"
    else:
        assert stderr == ""
        summary = json.loads(stdout)
        assert len(summary["accepted"]) == (2 if status else 12)
        assert bool(summary["errors"]) == bool(status)

from dataclasses import asdict, replace
from importlib.metadata import EntryPoint

import pytest

from school_lab.analyzers import LengthAnalyzer
from school_lab.errors import AnalysisFailure
from school_lab.importer import import_source
from school_lab.models import Assignment
from school_lab.reports import AnalysisContext
from school_lab.services import AnalysisService, build_registry
from school_lab.sources import InMemorySource
from school_lab.timing import timed
from school_lab.validation import validate_report


@pytest.fixture
def context():
    return AnalysisContext(Assignment("assignment-01", "a\nb", ("Наличие solve",)))


@pytest.fixture
def analysis(service, raw):
    service.accept(raw)
    return AnalysisService(service.repository, build_registry())


@pytest.mark.parametrize(
    "name", ["length", "template", "missing-explanation", "declaration"]
)
def test_analyzer_contract(name, analysis, raw, context):
    first = analysis.run(raw["submission_id"], name, context)
    second = analysis.run(raw["submission_id"], name, context)
    assert first.analyzer_id == name and first.analyzer_version
    assert first.findings == second.findings
    assert first.submission_hash == second.submission_hash
    assert first.config_hash == second.config_hash
    assert first.report_id != second.report_id
    original = analysis.repository.get(first.submission_id)
    validate_report(first, original, context)
    assert asdict(original) == raw


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("\na\nb\n", [(2, 3)]),
        ("x = 'a\u2028b'\r\na\r\nb\r\n", [(2, 3)]),
        ("a \nb", []),
        ("a\nb\na\nb", [(1, 2), (3, 4)]),
        ("x", []),
    ],
)
def test_exact_template(service, raw, context, code, expected):
    value = service.accept(raw | {"code": code})
    report = AnalysisService(service.repository, build_registry()).run(
        value.submission_id, "template", context
    )
    (finding,) = report.findings
    assert finding.kind == "similarity" and finding.score is None
    assert [(e.start_line, e.end_line) for e in finding.evidence] == expected


def test_length_and_missing_explanation(service, raw, context):
    accepted = service.accept(
        raw | {"text": " \n", "code": "\nraise Exception()\n \n# comment\n"}
    )
    analysis = AnalysisService(service.repository, build_registry())
    (finding,) = analysis.run(accepted.submission_id, "length", context).findings
    assert "text=0, code=2" in finding.explanation and finding.score is None
    assert [(e.field, e.start_line, e.end_line) for e in finding.evidence] == [
        ("code", 2, 2),
        ("code", 4, 4),
    ]
    report = analysis.run(accepted.submission_id, "missing-explanation", context)
    assert report.review_required and report.findings[0].score is None


def test_config_binding(analysis, raw, context):
    first = analysis.run(raw["submission_id"], "template", context)
    for updated in (
        replace(context, config_version="2"),
        replace(context, assignment=replace(context.assignment, allowed_template="x")),
    ):
        second = analysis.run(raw["submission_id"], "template", updated)
        assert second.config_hash != first.config_hash
        with pytest.raises(AnalysisFailure):
            validate_report(
                first, analysis.repository.get(raw["submission_id"]), updated
            )


@pytest.mark.parametrize(
    "damage",
    [
        lambda r: None,
        lambda r: replace(r, submission_hash="x"),
        lambda r: replace(r, analyzer_version="0"),
        lambda r: replace(r, findings=None),
        lambda r: replace(r, review_required=1),
        lambda r: replace(r, created_at="2026-01-01"),
        *[
            lambda r, score=s: replace(
                r, findings=(replace(r.findings[0], score=score),)
            )
            for s in (True, float("nan"), 1.5)
        ],
        *[
            lambda r, change=kw: replace(
                r,
                findings=(
                    replace(
                        r.findings[0],
                        evidence=(replace(r.findings[0].evidence[0], **change),),
                    ),
                ),
            )
            for kw in (
                {"start_line": 0},
                {"end_line": 999},
                {"field": "absent"},
                {"submission_id": "another"},
            )
        ],
    ],
)
def test_invalid_report_rejected(analysis, raw, context, damage):
    class Faulty(LengthAnalyzer):
        analyzer_id = "faulty"

        def analyze(self, submission, context):
            return damage(super().analyze(submission, context))

    analysis.registry.register("faulty", Faulty)
    with pytest.raises(AnalysisFailure):
        analysis.run(raw["submission_id"], "faulty", context)
    assert asdict(analysis.repository.get(raw["submission_id"])) == raw


def test_plugin_failure(analysis, raw, context):
    class Failing(LengthAnalyzer):
        analyzer_id = "fail"

        def analyze(self, *args):
            raise RuntimeError("plugin failure")

    analysis.registry.register("fail", Failing)
    with pytest.raises(AnalysisFailure) as exc:
        analysis.run(raw["submission_id"], "fail", context)
    assert isinstance(exc.value.__cause__, RuntimeError)
    assert asdict(analysis.repository.get(raw["submission_id"])) == raw


@pytest.mark.parametrize(
    "entry",
    [
        EntryPoint(
            name="length",
            value="school_lab.analyzers:LengthAnalyzer",
            group="school_lab.analyzers",
        ),
        EntryPoint(
            name="bad",
            value="nonexistent_school_lab_module:Factory",
            group="school_lab.analyzers",
        ),
    ],
)
def test_broken_entry_points(monkeypatch, entry):
    monkeypatch.setattr("school_lab.services.entry_points", lambda **kwargs: [entry])
    with pytest.raises(AnalysisFailure):
        build_registry()


def test_declaration_plugin(service, raw, context):
    decl = {
        "used": True,
        "tool": "Ассистент",
        "purpose": "Тесты",
        "verified_by_student": False,
    }
    accepted = service.accept(raw | {"ai_declaration": decl})
    report = AnalysisService(service.repository, build_registry()).run(
        accepted.submission_id, "declaration", context
    )
    assert report.review_required
    assert all(
        value in report.findings[0].explanation for value in ("Ассистент", "Тесты")
    )


def test_timing_contract(caplog):
    @timed
    def divide(a: int, b: int) -> float:
        """Деление двух чисел."""
        return a / b

    with caplog.at_level("DEBUG", "school_lab.timing"):
        assert divide(6, b=2) == 3
        with pytest.raises(ZeroDivisionError):
            divide(1, 0)
    assert divide.__name__ == "divide" and divide.__doc__ == divide.__wrapped__.__doc__
    assert len(caplog.records) == 2


def test_full_corpus(service, corpus, context):
    source = InMemorySource(corpus)
    first, second = (import_source(source, service) for _ in range(2))
    identifiers = [v["submission_id"] for v in corpus]
    assert len(identifiers) == 12
    assert first.accepted == second.duplicate == identifiers
    assert not (first.errors or second.errors or first.duplicate or second.accepted)
    analysis = AnalysisService(service.repository, build_registry())
    reports = [
        analysis.run(i, name, context)
        for i in identifiers
        for name in ("length", "template")
    ]
    assert len({r.report_id for r in reports}) == 24
    assert [asdict(service.repository.get(i)) for i in identifiers] == corpus

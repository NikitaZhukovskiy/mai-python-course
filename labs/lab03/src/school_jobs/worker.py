import json
import sys
from dataclasses import asdict

from school_analysis.features import extract
from school_lab.models import Assignment, Submission
from school_lab.parsing import parse_submission
from school_lab.reports import AnalysisContext, Evidence, Finding, make_report
from school_lab.services import build_registry
from school_lab.validation import validate_report


def context(item: Submission, template: str) -> AnalysisContext:
    return AnalysisContext(
        Assignment(item.assignment_id, template, ()), config_version="jobs-v1"
    )


def analyze(item: Submission, name: str, template: str) -> dict:
    ctx = context(item, template)
    if name in ("token", "ast"):
        features = extract(item.code, (template,) if template.strip() else (), name, 3)
        if features.reason:
            raise ValueError(features.reason)
        spans = sorted(set(features.locations.values()))[:3]
        evidence = tuple(Evidence(item.submission_id, "code", a, b) for a, b in spans)
        finding = Finding(
            "rubric_feedback",
            None,
            evidence,
            f"Уникальных признаков: {len(features.locations)}",
        )
        report = make_report(item, ctx, name, "2.0", (finding,))
    else:
        report = build_registry(plugins=False).create(name).analyze(item, ctx)
    validate_report(report, item, ctx)
    return asdict(report)


if __name__ == "__main__":
    data = json.load(sys.stdin.buffer)
    try:
        result = analyze(parse_submission(data["item"]), data["name"], data["template"])
    except ValueError as exc:
        print(json.dumps({"error": str(exc)}))
    else:
        print(json.dumps(result))

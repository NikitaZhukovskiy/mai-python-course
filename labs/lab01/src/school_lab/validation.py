from datetime import datetime

from .analyzers import physical_lines
from .errors import AnalysisFailure
from .hashing import stable_hash, submission_hash
from .models import Submission
from .reports import AnalysisContext, AnalysisReport, Evidence, Finding


def validate_report(
    report: object, submission: Submission, context: AnalysisContext
) -> None:
    if not isinstance(report, AnalysisReport):
        raise AnalysisFailure("Плагин должен вернуть AnalysisReport")
    if (report.submission_id, report.submission_hash) != (
        submission.submission_id,
        submission_hash(submission),
    ):
        raise AnalysisFailure("Неверная ссылка на версию сдачи")
    if report.config_hash != stable_hash(context.config_payload()):
        raise AnalysisFailure("Неверный хеш конфигурации")
    labels = (report.report_id, report.analyzer_id, report.analyzer_version)
    if not all(isinstance(s, str) and s.strip() for s in labels):
        raise AnalysisFailure("Отсутствует идентификатор или версия")
    try:
        created = datetime.fromisoformat(report.created_at)
    except (ValueError, TypeError) as exc:
        raise AnalysisFailure("Неверная дата отчёта") from exc
    if created.utcoffset() is None or type(report.review_required) is not bool:
        raise AnalysisFailure("Неверные метаданные отчёта")
    if not isinstance(report.findings, tuple):
        raise AnalysisFailure("Ожидается кортеж наблюдений")
    line_counts = {
        "text": len(physical_lines(submission.text)),
        "code": len(physical_lines(submission.code)),
    }
    for finding in report.findings:
        if not isinstance(finding, Finding) or finding.kind not in (
            "similarity",
            "rubric_feedback",
            "processing_error",
        ):
            raise AnalysisFailure("Неизвестный тип наблюдения")
        score = finding.score
        if score is not None and (
            type(score) not in (int, float) or not 0 <= score <= 1
        ):
            raise AnalysisFailure(
                "score должен быть конечным числом от 0 до 1 либо None"
            )
        if not isinstance(finding.explanation, str) or not finding.explanation.strip():
            raise AnalysisFailure("Ожидается пояснение")
        if not isinstance(finding.evidence, tuple):
            raise AnalysisFailure("Ожидается кортеж ссылок на оригинал")
        for item in finding.evidence:
            if (
                not isinstance(item, Evidence)
                or item.submission_id != submission.submission_id
                or item.field not in ("text", "code")
            ):
                raise AnalysisFailure("Неверный источник evidence")
            if (
                type(item.start_line) is not int
                or type(item.end_line) is not int
                or not 1 <= item.start_line <= item.end_line <= line_counts[item.field]
            ):
                raise AnalysisFailure("Диапазон evidence выходит за границы оригинала")

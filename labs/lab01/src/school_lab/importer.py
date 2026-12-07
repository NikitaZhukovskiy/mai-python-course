from dataclasses import asdict, dataclass, field

from .acceptance import SubmissionService
from .errors import SubmissionError
from .sources import SubmissionSource


@dataclass
class ImportSummary:
    accepted: list[str] = field(default_factory=list)
    duplicate: list[str] = field(default_factory=list)
    errors: list[dict[str, object]] = field(default_factory=list)

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def import_source(
    source: SubmissionSource, service: SubmissionService
) -> ImportSummary:
    summary = ImportSummary()
    with source.open() as records:
        for record in records:
            if record.error is not None:
                summary.errors.append(
                    {"line_no": record.line_no, **record.error.to_dict()}
                )
                continue
            try:
                result = service.accept(record.raw)
            except SubmissionError as exc:
                summary.errors.append({"line_no": record.line_no, **exc.to_dict()})
            else:
                target = (
                    summary.accepted
                    if result.status == "accepted"
                    else summary.duplicate
                )
                target.append(result.submission_id)
    return summary

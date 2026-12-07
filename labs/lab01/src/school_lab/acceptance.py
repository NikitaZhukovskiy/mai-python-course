from dataclasses import dataclass
from typing import Literal

from .errors import SubmissionError
from .hashing import submission_hash
from .models import Submission
from .parsing import parse_submission
from .repositories import SubmissionRepository


@dataclass(frozen=True, slots=True)
class Acceptance:
    status: Literal["accepted", "duplicate"]
    submission: Submission
    content_hash: str

    @property
    def submission_id(self) -> str:
        return self.submission.submission_id


class SubmissionService:
    def __init__(self, repository: SubmissionRepository) -> None:
        self.repository = repository

    def accept(self, raw: object) -> Acceptance:
        value = parse_submission(raw)
        digest = submission_hash(value)
        previous = self.repository.get(value.submission_id)
        if previous is not None:
            if submission_hash(previous) != digest:
                raise SubmissionError(
                    "conflict", "submission_id", "Для новой версии требуется новый ID"
                )
            return Acceptance("duplicate", previous, digest)
        self.repository.add(value)
        return Acceptance("accepted", value, digest)

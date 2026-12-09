from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Protocol
from uuid import uuid4

from school_lab.hashing import submission_hash
from school_lab.models import Submission

TERMINAL = {"succeeded", "failed", "cancelled", "timed_out"}


class JobError(ValueError):
    pass


def now() -> str:
    return datetime.now(UTC).isoformat()


@dataclass(frozen=True)
class AnalysisJob:
    job_id: str
    submission_id: str
    submission_hash: str
    analyzer_id: str
    config_hash: str
    idempotency_key: str
    attempt_no: int
    created_at: str
    status: str = "pending"
    started_at: str | None = None
    finished_at: str | None = None
    error: str | None = None

    def advance(
        self, status: str, error: str | None, report: dict | None
    ) -> "AnalysisJob":
        if self.status == "pending" and status == "running":
            return replace(self, status=status, started_at=now())
        if self.status in TERMINAL or status not in TERMINAL:
            raise JobError("invalid_transition")
        if self.status == "pending" and status not in {"cancelled", "failed"}:
            raise JobError("invalid_transition")
        if (status == "succeeded") != (report is not None):
            raise JobError("invalid_report")
        if report is not None and any(
            report.get(k) != getattr(self, k)
            for k in ("submission_id", "submission_hash", "analyzer_id", "config_hash")
        ):
            raise JobError("invalid_report")
        return replace(self, status=status, finished_at=now(), error=error)


def create_job(
    item: Submission, analyzer: str, config_hash: str, key: str, attempt: int
) -> AnalysisJob:
    if not key.strip():
        raise JobError("empty_key")
    return AnalysisJob(
        uuid4().hex,
        item.submission_id,
        submission_hash(item),
        analyzer,
        config_hash,
        key,
        attempt,
        now(),
    )


def replay(
    job: AnalysisJob, item: Submission, analyzer: str, config_hash: str
) -> AnalysisJob:
    if (job.submission_hash, job.analyzer_id, job.config_hash) != (
        submission_hash(item),
        analyzer,
        config_hash,
    ):
        raise JobError("conflict")
    return job


class Repository(Protocol):
    def submit(self, item: Submission) -> str: ...
    def get(self, sid: str) -> Submission: ...
    def reserve(
        self, sid: str, analyzer: str, config_hash: str, key: str, full: bool
    ) -> tuple[AnalysisJob, bool]: ...
    def job(self, jid: str) -> AnalysisJob: ...
    def change(
        self,
        jid: str,
        status: str,
        error: str | None = None,
        report: dict | None = None,
    ) -> None: ...
    def report(self, jid: str) -> dict | None: ...


class MemoryStore:
    def __init__(self) -> None:
        self.items: dict[str, Submission] = {}
        self.jobs: dict[str, AnalysisJob] = {}
        self.reports: dict[str, dict] = {}

    def submit(self, item: Submission) -> str:
        if item.submission_id in self.items:
            if self.items[item.submission_id] != item:
                raise JobError("conflict")
            return "duplicate"
        self.items[item.submission_id] = item
        return "accepted"

    def get(self, sid: str) -> Submission:
        return self.items[sid]

    def reserve(
        self, sid: str, analyzer: str, config_hash: str, key: str, full: bool = False
    ) -> tuple[AnalysisJob, bool]:
        item = self.get(sid)
        attempt = 1
        for job in self.jobs.values():
            if job.idempotency_key == key:
                return replay(job, item, analyzer, config_hash), False
            if (job.submission_id, job.analyzer_id) == (sid, analyzer):
                attempt += 1
        if full:
            raise JobError("queue_full")
        job = create_job(item, analyzer, config_hash, key, attempt)
        self.jobs[job.job_id] = job
        return job, True

    def job(self, jid: str) -> AnalysisJob:
        return self.jobs[jid]

    def change(
        self,
        jid: str,
        status: str,
        error: str | None = None,
        report: dict | None = None,
    ) -> None:
        self.jobs[jid] = self.job(jid).advance(status, error, report)
        if report is not None:
            self.reports[jid] = report

    def report(self, jid: str) -> dict | None:
        return self.reports.get(self.job(jid).job_id)

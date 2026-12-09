import json
import sqlite3
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path

from school_lab.hashing import canonical_json
from school_lab.models import Submission
from school_lab.parsing import parse_submission

from .store import AnalysisJob, JobError, create_job, replay


@contextmanager
def owner(path: Path) -> Iterator[None]:
    # Only an exclusive CLI runner can recover jobs from a previous invocation.
    with Path(str(path.resolve()) + ".lock").open("a+b") as lock:
        try:
            if sys.platform == "win32":
                import msvcrt

                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise JobError("runner_busy") from exc
        yield


class SQLiteStore:
    def __init__(self, path: Path) -> None:
        self.db = sqlite3.connect(path, timeout=0.25, isolation_level=None)
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS submissions(
            sid TEXT PRIMARY KEY, payload TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS jobs(
            jid TEXT PRIMARY KEY, sid TEXT NOT NULL REFERENCES submissions(sid),
            analyzer TEXT NOT NULL, request_key TEXT UNIQUE NOT NULL,
            payload TEXT NOT NULL, report TEXT, cancel_requested INTEGER NOT NULL DEFAULT 0,
            CHECK ((json_extract(payload,'$.status')='succeeded') = (report IS NOT NULL)));
        CREATE INDEX IF NOT EXISTS attempts ON jobs(sid,analyzer);
        """)

    def close(self) -> None:
        self.db.close()

    @contextmanager
    def write(self) -> Iterator[None]:
        for attempt in range(4):
            try:
                self.db.execute("BEGIN IMMEDIATE")
                break
            except sqlite3.OperationalError as exc:
                if exc.sqlite_errorcode != sqlite3.SQLITE_BUSY or attempt == 3:
                    raise
                time.sleep(0.01 * 2**attempt)
        try:
            yield
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise

    def submit(self, item: Submission) -> str:
        with self.write():
            result = self.db.execute(
                "INSERT INTO submissions VALUES(?,?) ON CONFLICT(sid) DO NOTHING",
                (item.submission_id, canonical_json(asdict(item))),
            )
            if result.rowcount:
                return "accepted"
            if self.get(item.submission_id) != item:
                raise JobError("conflict")
            return "duplicate"

    def get(self, sid: str) -> Submission:
        row = self.db.execute(
            "SELECT payload FROM submissions WHERE sid=?", (sid,)
        ).fetchone()
        if row is None:
            raise JobError("submission_not_found")
        return parse_submission(json.loads(row[0]))

    def reserve(
        self, sid: str, analyzer: str, config_hash: str, key: str, full: bool = False
    ) -> tuple[AnalysisJob, bool]:
        with self.write():
            item = self.get(sid)
            row = self.db.execute(
                "SELECT payload FROM jobs WHERE request_key=?", (key,)
            ).fetchone()
            if row:
                return replay(
                    AnalysisJob(**json.loads(row[0])), item, analyzer, config_hash
                ), False
            if full:
                raise JobError("queue_full")
            count = self.db.execute(
                "SELECT COUNT(*) FROM jobs WHERE sid=? AND analyzer=?", (sid, analyzer)
            ).fetchone()[0]
            job = create_job(item, analyzer, config_hash, key, count + 1)
            self.db.execute(
                "INSERT INTO jobs(jid,sid,analyzer,request_key,payload) VALUES(?,?,?,?,?)",
                (job.job_id, sid, analyzer, key, canonical_json(asdict(job))),
            )
            return job, True

    def job(self, jid: str) -> AnalysisJob:
        row = self.db.execute("SELECT payload FROM jobs WHERE jid=?", (jid,)).fetchone()
        if not row:
            raise JobError("job_not_found")
        return AnalysisJob(**json.loads(row[0]))

    def history(self) -> list[AnalysisJob]:
        return [
            AnalysisJob(**json.loads(row[0]))
            for row in self.db.execute("SELECT payload FROM jobs ORDER BY rowid")
        ]

    def change(
        self,
        jid: str,
        status: str,
        error: str | None = None,
        report: dict | None = None,
    ) -> None:
        with self.write():
            current = self.job(jid)
            if (
                status in ("running", "succeeded")
                and self.db.execute(
                    "SELECT cancel_requested FROM jobs WHERE jid=?", (jid,)
                ).fetchone()[0]
            ):
                status, error, report = "cancelled", None, None
            job = current.advance(status, error, report)
            self.db.execute(
                "UPDATE jobs SET payload=?,report=?,cancel_requested=0 WHERE jid=?",
                (
                    canonical_json(asdict(job)),
                    canonical_json(report) if report is not None else None,
                    jid,
                ),
            )

    def report(self, jid: str) -> dict | None:
        row = self.db.execute("SELECT report FROM jobs WHERE jid=?", (jid,)).fetchone()
        if not row:
            raise JobError("job_not_found")
        return json.loads(row[0]) if row[0] else None

    def recover(self) -> list[str]:
        recovered = []
        with self.write():
            for job in self.history():
                if job.status in ("pending", "running"):
                    failed = job.advance("failed", "interrupted", None)
                    self.db.execute(
                        "UPDATE jobs SET payload=?,cancel_requested=0 WHERE jid=?",
                        (canonical_json(asdict(failed)), job.job_id),
                    )
                    recovered.append(job.job_id)
        return recovered

    def request_cancel(self, jid: str) -> bool:
        with self.write():
            if self.job(jid).status not in ("pending", "running"):
                return False
            self.db.execute("UPDATE jobs SET cancel_requested=1 WHERE jid=?", (jid,))
            return True

    def cancellations(self) -> list[str]:
        return [
            row[0]
            for row in self.db.execute("SELECT jid FROM jobs WHERE cancel_requested=1")
        ]

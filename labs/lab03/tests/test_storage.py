import asyncio
import json
import sqlite3
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from threading import Barrier

import pytest
from school_lab.hashing import stable_hash
from school_lab.parsing import parse_submission

from school_jobs.cli import main
from school_jobs.runner import Runner
from school_jobs.sqlite_store import SQLiteStore, owner
from school_jobs.store import JobError, MemoryStore
from school_jobs.worker import analyze, context

DATA = Path(__file__).resolve().parents[2] / "lab01/data/submissions.jsonl"
ITEM = parse_submission(json.loads(DATA.read_text(encoding="utf-8").splitlines()[0]))
SID = ITEM.submission_id
DIGEST = stable_hash(context(ITEM, "").config_payload())


@pytest.fixture(params=["memory", "sqlite"])
def repo(request, tmp_path):
    if request.param == "memory":
        yield MemoryStore()
    else:
        with closing(SQLiteStore(tmp_path / "data.db")) as store:
            yield store


def test_contract(repo):
    assert repo.submit(ITEM) == "accepted"
    assert repo.submit(ITEM) == "duplicate"
    with pytest.raises(JobError, match="conflict"):
        repo.submit(replace(ITEM, text="different"))
    assert repo.get(SID) == ITEM
    job, new = repo.reserve(SID, "length", DIGEST, "key")
    assert new and job.attempt_no == 1
    assert repo.reserve(SID, "length", DIGEST, "key") == (job, False)
    with pytest.raises(JobError, match="conflict"):
        repo.reserve(SID, "length", "changed", "key")
    with pytest.raises(JobError, match="conflict"):
        repo.reserve(SID, "template", DIGEST, "key")
    repo.change(job.job_id, "running")
    repo.change(job.job_id, "failed", "injected")
    assert repo.reserve(SID, "length", DIGEST, "key")[0].status == "failed"
    retry, _ = repo.reserve(SID, "length", DIGEST, "retry")
    assert retry.attempt_no == 2
    repo.change(retry.job_id, "running")
    with pytest.raises(JobError, match="invalid_report"):
        repo.change(retry.job_id, "succeeded")
    report = analyze(ITEM, "length", "")
    repo.change(retry.job_id, "succeeded", report=report)
    assert repo.report(retry.job_id)["report_id"] == report["report_id"]
    assert repo.job(job.job_id).status == "failed"
    with pytest.raises(JobError):
        repo.change(retry.job_id, "cancelled")


def test_rollback_and_recovery(tmp_path):
    path = tmp_path / "state.db"
    with closing(SQLiteStore(path)) as db:
        db.submit(ITEM)
        a, b = [db.reserve(SID, "length", DIGEST, k)[0] for k in ("a", "b")]
        db.change(a.job_id, "running")
        db.db.execute("""CREATE TRIGGER stop_write AFTER UPDATE OF report ON jobs
                        WHEN NEW.report IS NOT NULL BEGIN SELECT RAISE(FAIL,'injected'); END""")
        with pytest.raises(sqlite3.IntegrityError, match="injected"):
            db.change(a.job_id, "succeeded", report=analyze(ITEM, "length", ""))
        assert db.job(a.job_id).status == "running" and db.report(a.job_id) is None
    with closing(SQLiteStore(path)) as db, owner(path):
        with pytest.raises(JobError, match="runner_busy"), owner(path):
            pytest.fail("second runner")
        assert set(db.recover()) == {a.job_id, b.job_id}
        assert db.recover() == []
        assert all(
            j.status == "failed" and j.error == "interrupted" for j in db.history()
        )
        assert db.get(SID) == ITEM


def test_key_race(tmp_path):
    path = tmp_path / "race.db"
    with closing(SQLiteStore(path)) as db:
        db.submit(ITEM)
    barrier = Barrier(4, timeout=10)

    def submit(_):
        with closing(SQLiteStore(path)) as db:
            barrier.wait()
            return db.reserve(SID, "length", DIGEST, "same")

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(submit, range(4)))
    assert sum(new for _, new in results) == 1
    assert len({j.job_id for j, _ in results}) == 1


def test_independent_results(repo):
    async def run():
        repo.submit(ITEM)
        async with Runner(repo) as runner:
            failed = runner.enqueue(SID, "bad", "ast")
            good = runner.enqueue(SID, "ok", "token")
            await runner.wait()
        assert repo.job(failed.job_id).status == "failed"
        assert repo.job(good.job_id).status == "succeeded"
        assert repo.report(good.job_id)["analyzer_id"] == "token"

    asyncio.run(run())


def test_invalid_batch_preserves_pending_history(tmp_path):
    path = tmp_path / "history.db"
    with closing(SQLiteStore(path)) as db:
        db.submit(ITEM)
        job, _ = db.reserve(SID, "length", DIGEST, "old")
        for options in (
            ["--key", " "],
            ["--key", "x", "--delay", "nan"],
            ["--key", "x", "--limit", "0"],
        ):
            assert main(["--db", str(path), "analyze", SID, SID, *options]) == 2
            assert db.history() == [job]


def test_cli_restart(tmp_path):
    def command(*args):
        return json.loads(
            subprocess.check_output(
                [
                    sys.executable,
                    "-m",
                    "school_jobs",
                    "--db",
                    str(tmp_path / "cli.db"),
                    *args,
                ]
            )
        )

    assert len(command("submit", str(DATA))) == 12
    a, b = command("analyze", SID, "sub-002", "--key", "batch")
    assert a["status"] == b["status"] == "succeeded"
    assert command("status", a["job_id"]) == a
    assert command("report", a["job_id"])["submission_hash"] == a["submission_hash"]
    assert command("analyze", SID, "sub-002", "--key", "batch") == [a, b]


def test_cross_connection_cancel(tmp_path):
    path = tmp_path / "cancel.db"
    with closing(SQLiteStore(path)) as writer, closing(SQLiteStore(path)) as client:
        writer.submit(ITEM)
        job, _ = writer.reserve(SID, "length", DIGEST, "cancel")
        writer.change(job.job_id, "running")
        assert client.request_cancel(job.job_id)
        assert writer.cancellations() == [job.job_id]
        writer.change(job.job_id, "succeeded", report=analyze(ITEM, "length", ""))
        assert client.job(job.job_id).status == "cancelled"
        assert client.report(job.job_id) is None


def test_busy_writer_is_bounded(tmp_path):
    path = tmp_path / "lock.db"
    with closing(SQLiteStore(path)) as first, closing(SQLiteStore(path)) as second:
        second.db.execute("PRAGMA busy_timeout=1")
        statements = []
        second.db.set_trace_callback(statements.append)
        with first.write(), pytest.raises(sqlite3.OperationalError, match="locked"):
            second.submit(ITEM)
        assert statements.count("BEGIN IMMEDIATE") == 4
        assert second.submit(ITEM) == "accepted"


def test_cli_cancel_running(tmp_path):
    path = tmp_path / "live.db"
    base = [sys.executable, "-m", "school_jobs", "--db", str(path)]
    with closing(SQLiteStore(path)) as client:
        client.submit(ITEM)
        with subprocess.Popen(
            [
                *base,
                "analyze",
                SID,
                "--key",
                "live",
                "--mode",
                "hang",
                "--timeout",
                "12",
            ],
            stdout=subprocess.PIPE,
        ) as process:
            deadline = time.monotonic() + 8
            while time.monotonic() < deadline:
                jobs = client.history()
                if jobs and jobs[0].status == "running":
                    break
                time.sleep(0.02)
            else:
                pytest.fail("worker did not start")
            reply = subprocess.check_output([*base, "cancel", jobs[0].job_id])
            assert json.loads(reply)["cancel_requested"]
            output, _ = process.communicate(timeout=5)
            assert json.loads(output)[0]["status"] == "cancelled"
            assert process.returncode == 1

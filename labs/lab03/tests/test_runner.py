import asyncio
import json
from pathlib import Path

import pytest
from school_lab.parsing import parse_submission

from school_jobs.runner import Runner, SlowAdapter
from school_jobs.store import JobError, MemoryStore

DATA = Path(__file__).resolve().parents[2] / "lab01/data/submissions.jsonl"
ITEM = parse_submission(json.loads(DATA.read_text(encoding="utf-8").splitlines()[0]))


def test_twenty_and_backpressure():
    async def run():
        store = MemoryStore()
        store.submit(ITEM)
        gate = asyncio.Event()
        adapter = SlowAdapter(gate=gate)
        async with Runner(store, 3, 17, adapter=adapter) as runner:
            jobs = [runner.enqueue(ITEM.submission_id, str(i)) for i in range(20)]
            with pytest.raises(JobError, match="queue_full"):
                runner.enqueue(ITEM.submission_id, "extra")
            assert store.get(ITEM.submission_id) == ITEM
            assert runner.enqueue(ITEM.submission_id, "0") == jobs[0]
            await adapter.started.wait()
            assert adapter.active == 3
            gate.set()
            await runner.wait()
            assert all(store.job(j.job_id).status == "succeeded" for j in jobs)
        assert adapter.peak == 3 and adapter.active == 0 and not runner.tasks

    asyncio.run(run())


def test_cancel_both():
    async def run():
        store = MemoryStore()
        store.submit(ITEM)
        adapter = SlowAdapter(mode="hang")
        async with Runner(store, 1, 1, adapter=adapter) as runner:
            a, b = [runner.enqueue(ITEM.submission_id, key) for key in ("a", "b")]
            await adapter.started.wait()
            assert runner.cancel(b.job_id) and runner.cancel(a.job_id)
            await runner.wait()
            assert store.job(b.job_id).started_at is None
            assert all(store.job(j.job_id).status == "cancelled" for j in (a, b))
        assert not adapter.active

    asyncio.run(run())


@pytest.mark.parametrize(
    ("mode", "expected"), [("error", "failed"), ("hang", "timed_out")]
)
def test_failure(mode, expected):
    async def run():
        store = MemoryStore()
        store.submit(ITEM)
        async with Runner(
            store, timeout=0.05, adapter=SlowAdapter(mode=mode)
        ) as runner:
            job = runner.enqueue(ITEM.submission_id, "first")
            await runner.wait()
        assert store.job(job.job_id).status == expected
        assert store.report(job.job_id) is None

    asyncio.run(run())

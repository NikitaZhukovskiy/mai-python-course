import asyncio
import json
import math
import sys
from collections.abc import Awaitable, Callable
from dataclasses import asdict
from typing import Self

from school_lab.hashing import stable_hash
from school_lab.models import Submission

from .store import AnalysisJob, JobError, Repository
from .worker import context

type Adapter = Callable[[Submission, str, str], Awaitable[dict]]


async def process(item: Submission, name: str, template: str) -> dict:
    payload = json.dumps(
        {"item": asdict(item), "name": name, "template": template}
    ).encode()
    child = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "school_jobs.worker",
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        output, _ = await child.communicate(payload)
    finally:
        if child.returncode is None:
            try:
                child.kill()
            except ProcessLookupError:
                pass
            await child.wait()
    if child.returncode:
        raise JobError("worker_error")
    report = json.loads(output)
    if "error" in report:
        raise JobError(report["error"])
    return report


class SlowAdapter:
    def __init__(
        self, delay: float = 0, mode: str = "ok", gate: asyncio.Event | None = None
    ) -> None:
        if not math.isfinite(delay) or delay < 0:
            raise JobError("invalid_delay")
        self.delay = delay
        self.mode = mode
        self.gate = gate
        self.started = asyncio.Event()
        self.active = self.peak = 0

    async def __call__(self, item: Submission, name: str, template: str) -> dict:
        self.active += 1
        self.peak = max(self.active, self.peak)
        self.started.set()
        try:
            if self.gate:
                await self.gate.wait()
            if self.mode == "hang":
                await asyncio.Event().wait()
            if self.delay:
                await asyncio.sleep(self.delay)
            if self.mode == "error":
                raise JobError("adapter_error")
            return await process(item, name, template)
        finally:
            self.active -= 1


class Runner:
    def __init__(
        self,
        store: Repository,
        concurrency_limit: int = 3,
        queue_limit: int = 20,
        timeout: float = 10,
        adapter: Adapter = process,
    ) -> None:
        if (
            concurrency_limit < 1
            or queue_limit < 0
            or timeout <= 0
            or not math.isfinite(timeout)
        ):
            raise JobError("invalid_limits")
        self.store = store
        self.slots = asyncio.Semaphore(concurrency_limit)
        self.capacity = concurrency_limit + queue_limit
        self.timeout = timeout
        self.adapter = adapter
        self.tasks: dict[str, asyncio.Task[None]] = {}
        self.closed = False
        self.failure: BaseException | None = None

    def _finished(self, task: asyncio.Task[None]) -> None:
        self.tasks.pop(task.get_name(), None)
        if not task.cancelled():
            error = task.exception()
            if error is not None:
                self.failure = error

    def enqueue(
        self,
        sid: str,
        key: str,
        name: str = "length",
        template: str = "from typing import Iterable",
    ) -> AnalysisJob:
        if self.closed:
            raise JobError("closed")
        loop = asyncio.get_running_loop()
        digest = stable_hash(context(self.store.get(sid), template).config_payload())
        full = sum(not task.done() for task in self.tasks.values()) >= self.capacity
        job, new = self.store.reserve(sid, name, digest, key, full)
        if new:
            task = loop.create_task(self._run(job, template), name=job.job_id)
            self.tasks[job.job_id] = task
            task.add_done_callback(self._finished)
        return job

    def cancel(self, jid: str) -> bool:
        task = self.tasks.get(jid)
        if task is None or task.done() or task.cancelling():
            return False
        if self.store.job(jid).status == "pending":
            self.store.change(jid, "cancelled")
        return task.cancel()

    async def _run(self, job: AnalysisJob, template: str) -> None:
        jid = job.job_id
        async with self.slots:
            self.store.change(jid, "running")
            if self.store.job(jid).status == "cancelled":
                return
            try:
                async with asyncio.timeout(self.timeout):
                    report = await self.adapter(
                        self.store.get(job.submission_id), job.analyzer_id, template
                    )
                self.store.change(jid, "succeeded", report=report)
            except asyncio.CancelledError:
                self.store.change(jid, "cancelled")
                raise
            except TimeoutError:
                self.store.change(jid, "timed_out", "timeout")
            except Exception as exc:  # noqa: BLE001 - isolate adapter failures per job
                self.store.change(
                    jid,
                    "failed",
                    str(exc) if isinstance(exc, JobError) else type(exc).__name__,
                )

    async def wait(self) -> None:
        while self.tasks:
            await asyncio.wait(list(self.tasks.values()))
        if self.failure:
            error, self.failure = self.failure, None
            raise error

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *args: object) -> None:
        self.closed = True
        for jid in list(self.tasks):
            self.cancel(jid)
        await self.wait()

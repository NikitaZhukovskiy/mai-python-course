import argparse
import asyncio
import json
from dataclasses import asdict
from pathlib import Path

from school_lab.parsing import parse_submission
from school_lab.sources import JSONLSource

from .runner import Runner
from .store import MemoryStore


async def batch(path: Path) -> None:
    store = MemoryStore()
    async with Runner(store) as runner:
        with JSONLSource(path).open() as records:
            for record in records:
                if record.error:
                    raise record.error
                item = parse_submission(record.raw)
                store.submit(item)
                runner.enqueue(item.submission_id, item.submission_id)
        await runner.wait()
    print(json.dumps([asdict(j) for j in store.jobs.values()]))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("path", type=Path)
    asyncio.run(batch(parser.parse_args().path))

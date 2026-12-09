"""Сравнить последовательную обработку с пулами потоков и процессов."""

import json
import platform
import sys
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path
from statistics import median

from school_analysis.features import extract

ROOT = Path(__file__).parent
REPEATS = 3
WORKERS = 3
CPU_ROUNDS = 200


def delayed(code: str) -> int:
    time.sleep(0.02)
    return len(code)


def cpu(code: str) -> int:
    total = 0
    for _ in range(CPU_ROUNDS):
        features = extract(code, ("from typing import Iterable",), "token", 3)
        if features.reason:
            raise ValueError(features.reason)
        total += len(features.locations)
    return total


def measure(action, pool, codes):
    start = time.perf_counter()
    if pool is None:
        values = [action(code) for code in codes]
    else:
        with pool(max_workers=WORKERS) as executor:
            values = list(executor.map(action, codes))
    return time.perf_counter() - start, values


def main() -> None:
    with (ROOT.parent / "lab02/data/submissions.jsonl").open(encoding="utf-8") as file:
        codes = [json.loads(line)["code"] for line in file]
    result = {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "workers": WORKERS,
        "records": len(codes),
        "delay_seconds": 0.02,
        "cpu_rounds": CPU_ROUNDS,
        "runs": {},
    }
    for action, pool in ((delayed, ThreadPoolExecutor), (cpu, ProcessPoolExecutor)):
        reference = None
        for mode in (None, pool):
            times = []
            for _ in range(REPEATS):
                duration, values = measure(action, mode, codes)
                if reference is None:
                    reference = values
                if reference != values:
                    raise RuntimeError("Результаты режимов расходятся")
                times.append(duration)
            label = action.__name__ + "_" + (mode.__name__ if mode else "sequential")
            result["runs"][label] = {
                "seconds": times,
                "median_seconds": median(times),
                "jobs_per_second": len(codes) / median(times),
                "errors": 0,
            }
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

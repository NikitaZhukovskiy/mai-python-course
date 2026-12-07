import json
from pathlib import Path

import pytest

from school_lab.acceptance import SubmissionService
from school_lab.repositories import InMemorySubmissionRepository

DATA = Path(__file__).resolve().parents[1] / "data"


@pytest.fixture
def corpus():
    return [
        json.loads(row)
        for row in (DATA / "submissions.jsonl").read_text(encoding="utf-8").splitlines()
    ]


@pytest.fixture
def raw(corpus):
    return corpus[0]


@pytest.fixture
def service():
    return SubmissionService(InMemorySubmissionRepository())

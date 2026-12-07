import logging
from collections.abc import Callable
from functools import wraps
from time import perf_counter_ns

logger = logging.getLogger(__name__)


def timed[**P, R](function: Callable[P, R]) -> Callable[P, R]:
    """Записывает длительность вызова в DEBUG, включая вызовы с исключением."""

    @wraps(function)
    def measured(*args: P.args, **kwargs: P.kwargs) -> R:
        start = perf_counter_ns()
        try:
            return function(*args, **kwargs)
        finally:
            logger.debug("%s: %d ns", function.__qualname__, perf_counter_ns() - start)

    return measured

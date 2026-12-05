"""Run tasks on a thread pool and stop waiting when a time budget runs out."""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor, wait
from typing import Any, Callable, Hashable, Iterable


def run_within_budget(
    task: Callable[[Any], Any],
    keys: Iterable[Hashable],
    *,
    max_workers: int,
    budget_seconds: float,
) -> tuple[dict[Hashable, Any], bool]:
    """Call ``task(key)`` for every key and return ``({key: result}, timed_out)``.

    A key whose task had not finished when the budget ran out is absent from
    the result. A thread cannot be killed, so a task already running is left to
    end on its own and its result is dropped: the caller's request timeout is
    what bounds that remainder, and the interpreter still joins those threads
    at exit. ``task`` must not raise; an exception is treated as no result.
    """
    keys = list(keys)
    started = time.monotonic()
    pool = ThreadPoolExecutor(max_workers=max(1, int(max_workers)))
    try:
        futures = {pool.submit(task, key): key for key in keys}
        done, pending = wait(futures, timeout=max(0.0, float(budget_seconds) - (time.monotonic() - started)))
        results: dict[Hashable, Any] = {}
        for future in done:
            if future.exception() is None:
                results[futures[future]] = future.result()
        return results, bool(pending)
    finally:
        pool.shutdown(wait=False, cancel_futures=True)

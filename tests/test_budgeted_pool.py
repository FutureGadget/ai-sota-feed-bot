from __future__ import annotations

import sys
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipeline"))

import budgeted_pool  # noqa: E402


class RunWithinBudgetTest(unittest.TestCase):
    def test_every_task_that_finishes_in_time_is_returned(self):
        results, timed_out = budgeted_pool.run_within_budget(lambda n: n * 2, [1, 2, 3], max_workers=2, budget_seconds=5)
        self.assertEqual(results, {1: 2, 2: 4, 3: 6})
        self.assertFalse(timed_out)

    def test_it_stops_waiting_at_the_budget_and_never_starts_the_queued_tasks(self):
        started: list[int] = []
        release = threading.Event()

        def task(n):
            started.append(n)
            release.wait(2)
            return n

        begun = time.monotonic()
        results, timed_out = budgeted_pool.run_within_budget(task, range(6), max_workers=2, budget_seconds=0.1)
        elapsed = time.monotonic() - begun
        release.set()
        self.assertEqual(results, {})
        self.assertTrue(timed_out)
        self.assertLess(elapsed, 1.0)
        time.sleep(0.1)
        self.assertEqual(len(started), 2, "the four queued tasks were cancelled, not run later")

    def test_a_task_that_raises_has_no_result(self):
        def task(n):
            if n == 2:
                raise ValueError("boom")
            return n

        results, timed_out = budgeted_pool.run_within_budget(task, [1, 2, 3], max_workers=1, budget_seconds=5)
        self.assertEqual(results, {1: 1, 3: 3})
        self.assertFalse(timed_out)


if __name__ == "__main__":
    unittest.main()

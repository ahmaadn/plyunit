from __future__ import annotations

import sys
import time
from pathlib import Path

EDITOR_ROOT = Path(__file__).resolve().parent.parent.parent
if str(EDITOR_ROOT) not in sys.path:
    sys.path.insert(0, str(EDITOR_ROOT))

from scripts.services.job_service import JobService  # noqa: E402


def test_job_service_runs_work_and_pumps_result_and_error() -> None:
    jobs = JobService(max_workers=2)
    try:
        results: list[int] = []
        errors: list[str] = []

        jobs.submit(
            lambda: 21 * 2,
            on_done=results.append,
            on_error=lambda err: errors.append(str(err)),
        )

        def _fail() -> int:
            raise RuntimeError("boom")

        jobs.submit(
            _fail,
            on_done=results.append,
            on_error=lambda err: errors.append(str(err)),
        )

        deadline = time.monotonic() + 5.0
        while (not results or not errors) and time.monotonic() < deadline:
            jobs.pump()
            time.sleep(0.01)

        assert results == [42]
        assert errors == ["boom"]
    finally:
        jobs.shutdown(wait=True)

from __future__ import annotations

import logging
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

EDITOR_ROOT = Path(__file__).resolve().parent.parent.parent
if str(EDITOR_ROOT) not in sys.path:
    sys.path.insert(0, str(EDITOR_ROOT))

from scripts.services.log_service import LogService  # noqa: E402
from scripts.services.play_service import PlayService  # noqa: E402


def test_play_service_missing_script_logs_warning(tmp_path: Path) -> None:
    logs = LogService()
    play = PlayService(log_service=logs)
    assert play.start(tmp_path / "missing_main.py") is False
    assert not play.is_running
    entries = logs.entries(min_level=logging.WARNING)
    assert len(entries) == 1
    assert "not found" in entries[0].message


def test_play_service_start_poll_and_stop_uses_sys_executable(tmp_path: Path) -> None:
    entry = tmp_path / "main.py"
    entry.write_text("print('hi')\n", encoding="utf-8")

    logs = LogService()
    play = PlayService(log_service=logs)

    fake_proc = MagicMock()
    fake_proc.pid = 4242
    fake_proc.stdout = None
    fake_proc.stderr = None
    fake_proc.poll.return_value = None

    with patch(
        "scripts.services.play_service.subprocess.Popen", return_value=fake_proc
    ) as mock_popen:
        assert play.start(entry, cwd=tmp_path) is True
        assert mock_popen.call_args.args[0] == [sys.executable, str(entry)]
        assert play.is_running
        assert play.poll_status() is None

        fake_proc.poll.return_value = 0
        assert play.poll_status() == 0
        assert not play.is_running

        fake_proc.poll.return_value = None
        assert play.toggle(entry, cwd=tmp_path) is True
        assert play.is_running
        assert play.toggle(entry, cwd=tmp_path) is False
        fake_proc.terminate.assert_called_once()


def test_play_service_stop_waits_after_kill_on_timeout(tmp_path: Path) -> None:
    import subprocess

    entry = tmp_path / "main.py"
    entry.write_text("import time; time.sleep(10)\n", encoding="utf-8")

    logs = LogService()
    play = PlayService(log_service=logs)

    fake_proc = MagicMock()
    fake_proc.pid = 7777
    fake_proc.stdout = None
    fake_proc.stderr = None
    fake_proc.poll.side_effect = [None, -9]
    fake_proc.wait.side_effect = [subprocess.TimeoutExpired("cmd", 2.0), -9]

    with patch(
        "scripts.services.play_service.subprocess.Popen", return_value=fake_proc
    ):
        assert play.start(entry, cwd=tmp_path) is True
        play.stop()

    fake_proc.terminate.assert_called_once()
    fake_proc.kill.assert_called_once()
    assert fake_proc.wait.call_count == 2
    assert play.last_exit_code == -9


def test_play_service_real_subprocess_captures_stdout_and_stderr(tmp_path: Path) -> None:
    import time

    entry = tmp_path / "main.py"
    entry.write_text(
        "import sys\n"
        "print('hello-out', flush=True)\n"
        "print('hello-err', file=sys.stderr, flush=True)\n",
        encoding="utf-8",
    )
    logs = LogService()
    play = PlayService(log_service=logs)
    assert play.start(entry, cwd=tmp_path) is True

    deadline = time.monotonic() + 5.0
    code = None
    while time.monotonic() < deadline:
        code = play.poll_status()
        if code is not None:
            break
        time.sleep(0.05)

    assert code == 0
    messages = [entry.message for entry in logs.entries()]
    assert any("hello-out" in m for m in messages)
    assert any("hello-err" in m for m in messages)

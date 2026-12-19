from __future__ import annotations

import logging
import sys
from pathlib import Path

EDITOR_ROOT = Path(__file__).resolve().parent.parent.parent
if str(EDITOR_ROOT) not in sys.path:
    sys.path.insert(0, str(EDITOR_ROOT))

from scripts.services.log_service import LogService  # noqa: E402


def test_log_service_ring_buffer_filter_and_clear() -> None:
    service = LogService(max_entries=16)
    for i in range(20):
        service.append(
            levelno=logging.INFO if i % 2 == 0 else logging.ERROR,
            level="INFO" if i % 2 == 0 else "ERROR",
            logger_name="test",
            message=f"msg {i}",
        )
    assert len(service) == 16
    assert len(service.entries(min_level=logging.ERROR)) == 8
    assert len(service.entries(query="msg 19")) == 1
    service.clear()
    assert len(service) == 0


def test_log_service_root_logger_attach_detach() -> None:
    service = LogService()
    service.attach_root_logger(level=logging.WARNING)
    try:
        logging.getLogger("ply_editor_test_logger").warning("hello from logger")
    finally:
        service.detach_logger()
    matches = service.entries(query="hello from logger")
    assert len(matches) == 1

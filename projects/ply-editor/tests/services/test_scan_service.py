from __future__ import annotations

import json
import sys
import threading
import time
from pathlib import Path
from unittest.mock import patch

EDITOR_ROOT = Path(__file__).resolve().parent.parent.parent
if str(EDITOR_ROOT) not in sys.path:
    sys.path.insert(0, str(EDITOR_ROOT))

from scripts.core.exclude import ExcludeRules  # noqa: E402
from scripts.core.models.workspace import ProjectLoadPhase  # noqa: E402
from scripts.services.project import ProjectService  # noqa: E402
from scripts.services.scan import (  # noqa: E402
    JSON_KIND_ANIMATION,
    JSON_KIND_IMAGE_CONFIG,
    JSON_KIND_MAP,
    JSON_KIND_OTHER,
    ScanJob,
    ScanProgress,
    ScanState,
    ScanWorker,
    classify_json,
    iter_files,
    scan_project,
)


def test_classify_json_all_kinds_and_missing(tmp_path: Path) -> None:
    assert classify_json(tmp_path / "missing.json") == JSON_KIND_OTHER

    map_by_tiles = tmp_path / "m1.json"
    map_by_tiles.write_text('{"tile_size": [16, 16], "chunk_size": 16}', encoding="utf-8")
    assert classify_json(map_by_tiles) == JSON_KIND_MAP

    map_by_ts = tmp_path / "m2.json"
    map_by_ts.write_text('{"tilesets": [], "chunks": {}}', encoding="utf-8")
    assert classify_json(map_by_ts) == JSON_KIND_MAP

    anim = tmp_path / "anim.json"
    anim.write_text('{"animations": {}}', encoding="utf-8")
    assert classify_json(anim) == JSON_KIND_ANIMATION

    img_cfg = tmp_path / "img.json"
    img_cfg.write_text(json.dumps({"image_path": "a.png"}), encoding="utf-8")
    assert classify_json(img_cfg) == JSON_KIND_IMAGE_CONFIG

    other = tmp_path / "other.json"
    other.write_text('{"foo": "bar"}', encoding="utf-8")
    assert classify_json(other) == JSON_KIND_OTHER


def test_iter_files_prunes_cancels_and_handles_bad_root(tmp_path: Path) -> None:
    rules = ExcludeRules.build(["ignored", "skip.txt"])

    # Non-directory / missing root returns empty
    assert list(iter_files(tmp_path / "nope", rules)) == []
    f = tmp_path / "file.txt"
    f.write_text("hi", encoding="utf-8")
    assert list(iter_files(f, rules)) == []

    # Real tree with excluded folder and excluded file
    (tmp_path / "ignored").mkdir()
    (tmp_path / "ignored" / "secret.png").write_bytes(b"x")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "ok.png").write_bytes(b"x")
    (tmp_path / "skip.txt").write_text("no", encoding="utf-8")

    dirs: list[str] = []
    pruned: list[str] = []
    entries = list(
        iter_files(tmp_path, rules, on_directory=dirs.append, on_pruned=pruned.append)
    )
    rels = sorted(e.relative for e in entries)
    assert rels == ["file.txt", "sub/ok.png"]
    assert "ignored" in pruned
    assert "skip.txt" in pruned
    assert "sub" in dirs

    # Immediate cancellation yields nothing
    assert list(iter_files(tmp_path, rules, should_cancel=lambda: True)) == []


def test_scan_project_classifies_sorts_and_reports_progress(tmp_path: Path) -> None:
    rules = ExcludeRules()
    (tmp_path / "b.png").write_bytes(b"1")
    (tmp_path / "a.png").write_bytes(b"1")
    (tmp_path / "map.json").write_text('{"map_type": "orthogonal"}', encoding="utf-8")
    (tmp_path / "anim.json").write_text('{"group": "walk"}', encoding="utf-8")
    (tmp_path / "sprite.json").write_text('{"image_path": "a.png"}', encoding="utf-8")
    (tmp_path / "sfx.wav").write_bytes(b"1")
    (tmp_path / "font.ttf").write_bytes(b"1")
    (tmp_path / "readme.txt").write_text("hi", encoding="utf-8")

    progress: list[tuple[int, str]] = []
    result = scan_project(
        tmp_path, rules, on_progress=lambda c, rel: progress.append((c, rel))
    )
    assert [e.relative for e in result.images] == ["a.png", "b.png"]
    assert len(result.maps) == 1
    assert len(result.animations) == 1
    assert len(result.image_configs) == 1
    assert len(result.audio) == 1
    assert len(result.fonts) == 1
    assert len(result.other) == 1
    assert len(result.json_files) == 3
    assert progress[-1] == (8, "")
    assert result.cancelled is False

    # Cancellation flag propagated
    cancelled = scan_project(tmp_path, rules, should_cancel=lambda: True)
    assert cancelled.cancelled is True

    # detect_maps=False and collect_other=False
    minimal = scan_project(
        tmp_path, rules, detect_maps=False, collect_other=False
    )
    assert minimal.maps == []
    assert minimal.audio == []
    assert minimal.fonts == []
    assert minimal.other == []


def test_scan_job_lifecycle_cancel_and_error(tmp_path: Path) -> None:
    (tmp_path / "a.png").write_bytes(b"x")
    done_event = threading.Event()
    received: list[int] = []

    def _on_done(res: object) -> None:
        received.append(1)
        done_event.set()
        raise RuntimeError("callback error should be caught")

    job = ScanJob(tmp_path, ExcludeRules(), on_done=_on_done)
    assert job.state is ScanState.IDLE
    assert job.running is False
    assert job.progress().running is False
    assert ScanProgress(state=ScanState.RUNNING).running is True
    assert job.take_result() is None

    assert job.start() is True
    # Starting while running returns False
    assert done_event.wait(timeout=3.0)
    job.shutdown(timeout=2.0)

    assert job.state is ScanState.DONE
    assert received == [1]
    result = job.take_result()
    assert result is not None
    # Single-consume
    assert job.take_result() is None

    # Failing scan transitions to FAILED
    err_job = ScanJob(tmp_path, ExcludeRules())
    with patch(
        "scripts.services.scan.service.scan_project",
        side_effect=RuntimeError("scan boom"),
    ):
        err_job.start()
        deadline = time.monotonic() + 3.0
        while err_job.running and time.monotonic() < deadline:
            time.sleep(0.01)
        err_job.shutdown(timeout=2.0)
    assert err_job.state is ScanState.FAILED
    assert isinstance(err_job.error, RuntimeError)


def test_scan_worker_start_poll_cancel_and_failure(tmp_path: Path) -> None:
    (tmp_path / "hero.png").write_bytes(b"x")
    project = ProjectService(global_config_path=tmp_path / "settings.json")
    project.open_project(tmp_path)
    worker = ScanWorker(project)

    assert worker.poll() is None
    worker.start(tmp_path, ExcludeRules(), reason="refresh")
    assert worker.last_reason == "refresh"
    assert project.workspace.scanning is True
    assert project.workspace.load_phase is ProjectLoadPhase.SCANNING

    result = None
    deadline = time.monotonic() + 3.0
    while result is None and time.monotonic() < deadline:
        result = worker.poll()
        time.sleep(0.01)
    assert result is not None
    assert project.workspace.scanning is False
    assert worker.active_job is None

    # Cancel cleans up active job without blocking
    worker.start(tmp_path, ExcludeRules(), reason="cancel_test")
    worker.cancel(wait=False)
    assert project.workspace.scanning is False
    assert project.workspace.load_phase is ProjectLoadPhase.IDLE
    assert worker.active_job is None

    # Failure sets error status and FAILED phase
    with patch(
        "scripts.services.scan.service.scan_project",
        side_effect=RuntimeError("boom"),
    ):
        worker.start(tmp_path, ExcludeRules(), reason="fail_test")
        deadline = time.monotonic() + 3.0
        while worker.active_job is not None and time.monotonic() < deadline:
            worker.poll()
            time.sleep(0.01)
    assert project.workspace.scanning is False
    assert project.workspace.load_phase is ProjectLoadPhase.FAILED
    assert project.workspace.load_error is not None
    assert worker.active_job is None

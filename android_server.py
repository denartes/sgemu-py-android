"""Android lifecycle bridge for the asyncio server."""

from __future__ import annotations

import asyncio
import logging
import os
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Optional

_lock = threading.RLock()
_thread: Optional[threading.Thread] = None
_stop_event: Optional[threading.Event] = None
_status = "Stopped"
_log_path: Optional[Path] = None


def _run(config_path: str, bin_dir: str, database_path: str, faction_blob: str) -> None:
    global _status
    runtime = None
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    os.environ["SGEMU_FACTION_BLOB"] = faction_blob
    try:
        from core.runtime import start_runtime

        runtime = loop.run_until_complete(
            start_runtime(
                config_path,
                bin_dir,
                sqlite_path=database_path,
                loopback_only=True,
            )
        )
        with _lock:
            _status = "Running"
        assert _stop_event is not None
        loop.run_until_complete(asyncio.to_thread(_stop_event.wait))
    except Exception as exc:
        logging.getLogger("android_server").exception("Server lifecycle failed")
        with _lock:
            _status = f"Failed: {exc}"
    finally:
        if runtime is not None:
            try:
                loop.run_until_complete(runtime.close())
            except Exception as exc:
                logging.getLogger("android_server").exception("Server shutdown failed")
                with _lock:
                    _status = f"Failed during shutdown: {exc}"
        loop.run_until_complete(loop.shutdown_asyncgens())
        loop.run_until_complete(loop.shutdown_default_executor())
        loop.close()
        with _lock:
            if not _status.startswith("Failed"):
                _status = "Stopped"


def start_server(data_dir: str, database_path: str) -> str:
    global _thread, _stop_event, _status, _log_path
    root = Path(data_dir)
    with _lock:
        if _thread is not None and _thread.is_alive():
            return _status
        try:
            _log_path = root / "server.log"
            root.mkdir(parents=True, exist_ok=True)
            handler = RotatingFileHandler(_log_path, maxBytes=1_000_000, backupCount=2)
            handler.setFormatter(
                logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
            )
            logging.basicConfig(level=logging.INFO, handlers=[handler], force=True)
        except Exception as exc:
            _status = f"Failed: {exc}"
            return _status
        _stop_event = threading.Event()
        _status = "Starting"
        _thread = threading.Thread(
            target=_run,
            args=(
                str(root / "config.xml"),
                str(root / "bin"),
                database_path,
                str(root / "faction_blob.bin"),
            ),
            name="sgemu-server",
            daemon=True,
        )
        _thread.start()
        return _status


def stop_server() -> str:
    global _status
    with _lock:
        thread = _thread
        stop_event = _stop_event
        if thread is None or not thread.is_alive():
            _status = "Stopped"
            return _status
        _status = "Stopping"
        if stop_event is not None:
            stop_event.set()
    thread.join(timeout=15)
    with _lock:
        return _status


def get_status() -> str:
    with _lock:
        return _status


def get_logs() -> str:
    with _lock:
        path = _log_path
    if path is None or not path.is_file():
        return "No diagnostic logs yet."
    try:
        with path.open("rb") as stream:
            stream.seek(0, os.SEEK_END)
            size = stream.tell()
            stream.seek(max(0, size - 24_000))
            return stream.read().decode("utf-8", errors="replace")
    except OSError as exc:
        return f"Unable to read diagnostic logs: {exc}"


def start_capture(verbosity: str = "metadata") -> str:
    from core import diagnostics

    return diagnostics.start(verbosity)


def stop_capture() -> None:
    from core import diagnostics

    diagnostics.stop()


def capture_active() -> bool:
    from core import diagnostics

    return diagnostics.active()


def annotate_capture(text: str) -> bool:
    from core import diagnostics

    try:
        return diagnostics.annotate(text)
    except (RuntimeError, ValueError):
        return False


def export_capture() -> str:
    from core import diagnostics

    return diagnostics.export()

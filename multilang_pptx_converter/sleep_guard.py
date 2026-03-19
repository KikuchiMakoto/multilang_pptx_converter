from __future__ import annotations

import ctypes
import logging
import platform
import subprocess
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Iterator


LOGGER = logging.getLogger(__name__)


_ES_CONTINUOUS = 0x80000000
_ES_SYSTEM_REQUIRED = 0x00000001


@dataclass
class _GuardState:
    count: int = 0
    linux_proc: subprocess.Popen[bytes] | None = None


_STATE = _GuardState()
_LOCK = threading.Lock()


def _acquire_windows_guard() -> None:
    result = ctypes.windll.kernel32.SetThreadExecutionState(  # type: ignore[attr-defined]
        _ES_CONTINUOUS | _ES_SYSTEM_REQUIRED
    )
    if result == 0:
        LOGGER.warning("Failed to enable Windows sleep inhibition.")
        return
    LOGGER.info("Windows sleep inhibition enabled.")


def _release_windows_guard() -> None:
    result = ctypes.windll.kernel32.SetThreadExecutionState(_ES_CONTINUOUS)  # type: ignore[attr-defined]
    if result == 0:
        LOGGER.warning("Failed to release Windows sleep inhibition.")
        return
    LOGGER.info("Windows sleep inhibition released.")


def _acquire_linux_guard(reason: str) -> subprocess.Popen[bytes] | None:
    cmd = [
        "systemd-inhibit",
        "--what=sleep",
        "--why",
        reason,
        "--mode",
        "block",
        "sh",
        "-c",
        "while :; do sleep 3600; done",
    ]
    try:
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except FileNotFoundError:
        LOGGER.warning(
            "systemd-inhibit is not available. Sleep inhibition is disabled on this Linux host."
        )
        return None
    LOGGER.info("Linux sleep inhibition enabled via systemd-inhibit.")
    return proc


def _release_linux_guard(proc: subprocess.Popen[bytes] | None) -> None:
    if proc is None:
        return
    if proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=2)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=2)
    LOGGER.info("Linux sleep inhibition released.")


def _acquire_sleep_guard(reason: str) -> None:
    system_name = platform.system()
    if system_name == "Windows":
        _acquire_windows_guard()
    elif system_name == "Linux":
        _STATE.linux_proc = _acquire_linux_guard(reason)
    else:
        LOGGER.info("Sleep inhibition is not implemented for platform=%s", system_name)


def _release_sleep_guard() -> None:
    system_name = platform.system()
    if system_name == "Windows":
        _release_windows_guard()
    elif system_name == "Linux":
        _release_linux_guard(_STATE.linux_proc)
        _STATE.linux_proc = None


@contextmanager
def prevent_system_sleep(reason: str) -> Iterator[None]:
    should_acquire = False
    with _LOCK:
        if _STATE.count == 0:
            should_acquire = True
        _STATE.count += 1

    if should_acquire:
        _acquire_sleep_guard(reason)

    try:
        yield
    finally:
        should_release = False
        with _LOCK:
            _STATE.count -= 1
            if _STATE.count == 0:
                should_release = True
        if should_release:
            _release_sleep_guard()

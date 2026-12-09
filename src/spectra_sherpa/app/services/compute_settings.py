"""Local settings for the scientific process pool."""

import json
import logging
import os
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile

from spectra_sherpa.app.core.config import settings
from spectra_sherpa.app.core.mode_policy import is_local

logger = logging.getLogger(__name__)
WORKER_ENV = "DAG_WORKER_POOL_SIZE"
MIN_WORKER_MIB = 512

try:
    import psutil
except ImportError:
    psutil = None


@dataclass(frozen=True)
class ComputeLimits:
    workers: int
    memory_mib: int | None = None
    parallel_pls_cv: bool = False


def logical_cpus() -> int:
    available = getattr(os, "process_cpu_count", os.cpu_count)
    return available() or 1


def worker_selection_maximum() -> int:
    return min(logical_cpus(), 32)


def user_controls_workers() -> bool:
    return is_local() and not os.getenv(WORKER_ENV)


def _worker_file() -> Path:
    return settings.data_dir / "compute-workers"


def physical_memory_mib() -> int | None:
    if psutil is None:
        return None
    try:
        return int(psutil.virtual_memory().total // (1024 * 1024))
    except OSError:
        return None


def worker_rss_mib(pid: int) -> float | None:
    if psutil is None:
        return None
    try:
        return psutil.Process(pid).memory_info().rss / (1024 * 1024)
    except (OSError, psutil.Error):
        return None


def _valid_memory(value: object, maximum: int | None) -> bool:
    return value is None or (type(value) is int and maximum is not None and MIN_WORKER_MIB <= value <= maximum)


def configured_limits() -> ComputeLimits:
    default = ComputeLimits(settings.dag_worker_pool_size)
    if not is_local():
        return default
    path = _worker_file()
    try:
        if path.is_symlink() or not path.is_file():
            return default
        with path.open("r", encoding="utf-8") as stream:
            value = json.loads(stream.read(256))
        if type(value) is int:
            value = {"workers": value}
        if not isinstance(value, dict):
            return default
        workers, memory = value.get("workers"), value.get("memory_mib")
        if not user_controls_workers() or type(workers) is not int or not 1 <= workers <= worker_selection_maximum():
            workers = default.workers
        return ComputeLimits(
            workers,
            memory if _valid_memory(memory, physical_memory_mib()) else None,
            value.get("parallel_pls_cv") is True,
        )
    except (OSError, ValueError):
        logger.warning("Could not read the local compute limits, using the defaults")
        return default


def save_compute_limits(limits: ComputeLimits) -> None:
    if user_controls_workers() and not 1 <= limits.workers <= worker_selection_maximum():
        raise ValueError("Worker count is outside this computer's supported range.")
    if not _valid_memory(limits.memory_mib, physical_memory_mib()):
        raise ValueError("The memory threshold is outside this computer's supported range.")
    if not user_controls_workers() and limits.workers != settings.dag_worker_pool_size:
        raise ValueError("The worker count is managed by DAG_WORKER_POOL_SIZE.")
    path = _worker_file()
    temporary = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(
                {"workers": limits.workers, "memory_mib": limits.memory_mib, "parallel_pls_cv": limits.parallel_pls_cv},
                stream,
            )
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)

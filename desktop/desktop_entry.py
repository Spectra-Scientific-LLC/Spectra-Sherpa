"""PyInstaller entry script for the local desktop workbench."""

import argparse
import multiprocessing
import os
import sys
import tempfile
import traceback
from pathlib import Path

from spectra_sherpa.desktop_launcher import _resolve_data_dir, main


def _acquire_windows_mutex() -> None:
    if sys.platform != "win32":
        return
    import ctypes

    # Create a mutex in the Global namespace so the installer can detect the application.
    # Inno Setup will check for 'Global\SpectraSherpaAppMutex'.
    mutex_name = "Global\\SpectraSherpaAppMutex"
    # CreateMutexW(lpMutexAttributes, bInitialOwner, lpName)
    ctypes.windll.kernel32.CreateMutexW(None, False, mutex_name)


def _ensure_streams() -> None:
    """Give a windowed build usable stdio.

    PyInstaller builds this entry point with ``console=False``, so on Windows
    ``sys.stdout``/``sys.stderr`` are ``None``. ``--version`` and any ordinary
    ``print`` then raise ``AttributeError`` on ``None.write``, which surfaces
    as a fatal startup dialog instead of the output the caller asked for.
    """
    for name in ("stdout", "stderr"):
        if getattr(sys, name, None) is None:
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))


def _dialogs_allowed() -> bool:
    """A modal dialog blocks until someone clicks it.

    Headless callers (CI, the packaged smoke test, any ``--no-browser`` run)
    have nobody to click, so a crash there must fail fast on the log rather
    than hang the process until a job timeout.
    """
    if sys.argv[1:2] == ["mcp"] or os.environ.get("CI") or os.environ.get("SPECTRA_DESKTOP_NO_DIALOG"):
        return False
    return "--no-browser" not in sys.argv and "--desktop-ipc" not in sys.argv


def _application_root(executable: Path) -> Path:
    """Cover the full Electron package, including siblings of the bundled backend."""
    backend = executable.resolve().parent
    resources = backend.parent
    if backend.name.casefold() != "backend" or resources.name.casefold() != "resources":
        return backend
    root = resources.parent
    if root.name == "Contents" and root.parent.suffix.casefold() == ".app":
        return root.parent
    return root


def _write_crash_log(error_text: str) -> Path | None:
    # The launcher restores its environment before propagating an exception.
    # Honor the native shell's explicit profile even on an early startup failure.
    try:
        parser = argparse.ArgumentParser(add_help=False, allow_abbrev=False, exit_on_error=False)
        parser.add_argument("--data-dir")
        args, _ = parser.parse_known_args()
        profile = _resolve_data_dir(args).resolve()
        logs = (profile / "logs").resolve()
        if logs.parent != profile or logs.is_relative_to(_application_root(Path(sys.executable))):
            return None
        logs.mkdir(mode=0o700, parents=True, exist_ok=True)
        target = logs / "spectra-fatal-crash.log"
        # Replace atomically with a private file. Never write through an existing link.
        with tempfile.NamedTemporaryFile(dir=logs, mode="w", encoding="utf-8", delete=False) as stream:
            temporary = Path(stream.name)
            try:
                stream.write(error_text)
                stream.close()
                temporary.replace(target)
            finally:
                temporary.unlink(missing_ok=True)
        return target
    except Exception:
        # A diagnostic failure must not hide the original exception.
        return None


def _handle_fatal_exception(e: Exception) -> None:
    error_text = traceback.format_exc()
    log_path = _write_crash_log(error_text)

    print(error_text, file=sys.stderr)

    if sys.platform == "win32" and _dialogs_allowed():
        import ctypes

        # MB_OK | MB_ICONERROR = 0x10
        details = f" See {log_path} for details." if log_path else ""
        ctypes.windll.user32.MessageBoxW(
            0,
            f"A fatal error occurred during startup.{details}\n\n{str(e)}",
            "Spectra Sherpa Fatal Error",
            0x10,
        )
    sys.exit(1)


if __name__ == "__main__":
    # The local workbench starts a process pool. In a frozen application this
    # intercepts multiprocessing's worker/resource-tracker invocations before
    # they reach the desktop argument parser.
    multiprocessing.freeze_support()
    # Some JIT-enabled clients ship real source. Never create __pycache__
    # inside the signed application; compilation caches belong to user data.
    sys.dont_write_bytecode = True
    _ensure_streams()
    if sys.argv[1:2] != ["mcp"]:
        _acquire_windows_mutex()
    # Opt-in CI diagnostics: stack frames only, never locals or launch credentials.
    if os.environ.get("SPECTRA_DESKTOP_STARTUP_TRACE") == "1":
        import faulthandler

        faulthandler.dump_traceback_later(45, file=sys.stderr)
    try:
        if len(sys.argv) == 3 and sys.argv[1] == "--verify-hitran-clients":
            from hitran_runtime_check import check

            check(Path(sys.argv[2]))
        elif sys.argv[1:] == ["--verify-runtime-attestation"]:
            from verify_runtime_attestation import main as verify_runtime

            raise SystemExit(verify_runtime())
        else:
            main()
    except Exception as e:
        _handle_fatal_exception(e)

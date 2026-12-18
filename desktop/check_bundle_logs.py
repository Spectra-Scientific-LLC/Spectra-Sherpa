"""Reject runtime logs left in the application tree after desktop smoke tests."""

import os
import re
import sys
from pathlib import Path


def reject_logs(root: Path) -> None:
    if not root.is_dir():
        raise NotADirectoryError(root)

    def fail(error: OSError) -> None:
        raise error

    for directory, _, files in os.walk(root, onerror=fail):
        for name in files:
            if re.search(r"\.log(?:\.\d+)?(?:\.gz)?$", name, re.IGNORECASE):
                relative = (Path(directory) / name).relative_to(root)
                raise ValueError(f"Runtime log in desktop bundle: {relative}")


if __name__ == "__main__":
    reject_logs(Path(sys.argv[1]))

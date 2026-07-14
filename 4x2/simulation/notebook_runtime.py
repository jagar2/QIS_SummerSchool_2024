"""Shared setup for simulated notebooks with optional Dataerai provenance."""

from __future__ import annotations

import os
from pathlib import Path
import sys
from typing import Any


def _repository_root(start: Path) -> Path:
    for candidate in (start, *start.parents):
        if (candidate / "dataerai_notebook.py").is_file():
            return candidate
    raise RuntimeError("Could not find the QIS_SummerSchool_2024 repository root")


def _capture_enabled() -> bool:
    value = os.getenv("DATAERAI_CAPTURE", "1").strip().lower()
    return value not in {"0", "false", "no", "off"}


def _register_passthrough_magic() -> None:
    """Let the same cells run without network capture during regeneration."""

    shell = get_ipython()  # type: ignore[name-defined]
    if shell is None:
        raise RuntimeError("The simulated tutorials must run in IPython/Jupyter")

    def dataerai_passthrough(line: str, cell: str) -> None:
        del line
        exec(compile(cell, "<simulated-dataerai-cell>", "exec"), shell.user_ns, shell.user_ns)

    shell.register_magic_function(dataerai_passthrough, "cell", "dataerai")


def configure_notebook(notebook_relative_path: str) -> Any:
    """Enable real Dataerai capture or deterministic offline passthrough mode.

    Real capture is the default so the simulated experiments exercise the same
    provenance path as the board notebooks.  Set ``DATAERAI_CAPTURE=0`` before
    launching Jupyter for a completely offline run.
    """

    root = _repository_root(Path.cwd().resolve())
    simulation_dir = root / "4x2" / "simulation"
    for path in (root, simulation_dir):
        if str(path) not in sys.path:
            sys.path.insert(0, str(path))

    if not _capture_enabled():
        _register_passthrough_magic()
        status = {
            "mode": "simulation-only",
            "dataerai_capture": False,
            "notebook": notebook_relative_path,
        }
        print("Simulation mode active; Dataerai capture is disabled for this run.")
        return status

    from dataerai_notebook import start_dataerai_notebook

    provenance = start_dataerai_notebook(
        root / notebook_relative_path,
        owner_type=os.getenv("DATAERAI_OWNER_TYPE", "auto"),
        owner_id=os.getenv("DATAERAI_OWNER_ID") or None,
        collection_id=os.getenv("DATAERAI_COLLECTION_ID") or None,
        binary_path=os.getenv("DATAERAI_BINARY") or None,
        on_error=os.getenv("DATAERAI_ON_ERROR", "fail_fast"),
    )
    print("Simulation mode active; Dataerai provenance capture is enabled.")
    return provenance


__all__ = ["configure_notebook"]

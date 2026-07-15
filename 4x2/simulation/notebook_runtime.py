"""Shared setup for simulated notebooks with optional Dataerai provenance."""

from __future__ import annotations

from datetime import datetime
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


def _create_run_project(
    notebook_relative_path: str,
    *,
    binary_path: str | None,
) -> tuple[Any, str]:
    """Create a fresh project and return it with its dated collection title.

    Dataerai creates every project's root collection atomically with the
    project. Naming the project with the notebook stem and local timestamp
    therefore gives the run collection the same identifying information.
    """

    from dataerai import DataeraiClient

    notebook_name = Path(notebook_relative_path).stem
    started_at = datetime.now().astimezone()
    run_stamp = started_at.strftime("%Y-%m-%d %H%M%S %Z")
    project_name = f"QIS simulation — {notebook_name} — {run_stamp}"

    client = DataeraiClient(binary_path=binary_path)
    try:
        client.connect()
        auth = client.auth_status()
        project = client.create_project(
            project_name,
            description=(
                f"Fresh provenance project for {notebook_name}, started "
                f"{started_at.isoformat()}, by {auth.user_email}."
            ),
        )
    finally:
        client.close()

    if not project.root_collection_id:
        raise RuntimeError(
            "Dataerai created the run project without returning its root "
            "collection UUID."
        )
    return project, f"{project.name} root"


def configure_notebook(
    notebook_relative_path: str,
    *,
    create_run_project: bool = False,
) -> Any:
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

    binary_path = os.getenv("DATAERAI_BINARY") or None
    run_project = None
    run_collection_title = None
    if create_run_project:
        run_project, run_collection_title = _create_run_project(
            notebook_relative_path,
            binary_path=binary_path,
        )
        owner_type = "project"
        owner_id = run_project.project_id
        collection_id = run_project.root_collection_id
    else:
        owner_type = os.getenv("DATAERAI_OWNER_TYPE", "auto")
        owner_id = os.getenv("DATAERAI_OWNER_ID") or None
        collection_id = os.getenv("DATAERAI_COLLECTION_ID") or None

    provenance = start_dataerai_notebook(
        root / notebook_relative_path,
        owner_type=owner_type,
        owner_id=owner_id,
        collection_id=collection_id,
        binary_path=binary_path,
        on_error=os.getenv("DATAERAI_ON_ERROR", "fail_fast"),
    )
    print("Simulation mode active; Dataerai provenance capture is enabled.")
    if run_project is not None:
        provenance.run_project_id = run_project.project_id
        provenance.run_project_name = run_project.name
        provenance.run_collection_id = run_project.root_collection_id
        provenance.run_collection_title = run_collection_title
        print(f"Created project: {run_project.name} ({run_project.project_id})")
        print(
            "Created collection: "
            f"{run_collection_title} ({run_project.root_collection_id})"
        )
    return provenance


__all__ = ["configure_notebook"]

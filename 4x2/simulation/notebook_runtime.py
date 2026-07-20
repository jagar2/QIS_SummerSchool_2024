"""Shared setup for simulated notebooks with optional Dataerai provenance."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import os
from pathlib import Path
import subprocess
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


class _DisabledCapture(dict):
    """Offline capture status with the same finalization surface as a live run."""

    def finish(self) -> None:
        return None


@dataclass(frozen=True)
class _RunDestination:
    project_id: str
    project_name: str
    root_collection_id: str
    collection_id: str
    collection_title: str
    project_created: bool


def _repository_identity(root: Path) -> tuple[str, str]:
    completed = subprocess.run(
        ["git", "remote", "get-url", "origin"],
        cwd=root,
        check=False,
        capture_output=True,
        text=True,
    )
    remote = completed.stdout.strip()
    if not remote:
        return str(root.resolve()), root.name.removesuffix("-sim")
    tail = remote.rstrip("/").rsplit("/", 1)[-1].rsplit(":", 1)[-1]
    return remote, tail.removesuffix(".git")


def _create_run_collection(
    notebook_relative_path: str,
    *,
    root: Path,
    binary_path: str | None,
) -> _RunDestination:
    """Reuse one repository project and create a collection for this run.

    The project is named after the Git repository. Each notebook execution gets
    a dated child collection beneath the project's root collection.
    """

    from dataerai import DataeraiClient
    from dataerai_console_api import DataeraiConsoleAPI

    notebook_name = Path(notebook_relative_path).stem
    started_at = datetime.now().astimezone()
    run_stamp = started_at.strftime("%Y-%m-%d %H%M%S %Z")
    repository, project_name = _repository_identity(root)
    project_description = (
        "Notebook provenance for Git repository "
        f"{repository}. Managed by the QIS simulation notebooks."
    )
    collection_title = f"{run_stamp} — {notebook_name}"

    client = DataeraiClient(binary_path=binary_path)
    try:
        client.connect()
        auth = client.auth_status()
        console = DataeraiConsoleAPI()
        project = console.find_owned_project(
            project_name,
            owner_id=auth.user_id,
            description=project_description,
        )
        project_created = project is None
        if project is None:
            created = client.create_project(
                project_name,
                description=project_description,
            )
            project_id = created.project_id
            root_collection_id = created.root_collection_id
        else:
            project_id = str(project["id"])
            root_collection_id = str(project.get("root_collection_id") or "")

        if not root_collection_id:
            raise RuntimeError(
                "Dataerai repository project does not expose its root collection UUID."
            )
        collection = console.create_collection(
            project_id=project_id,
            parent_id=root_collection_id,
            title=collection_title,
            description=(
                f"Provenance artifacts for {notebook_name}, started "
                f"{started_at.isoformat()}, by {auth.user_email}."
            ),
            tags=[
                "qis-summer-school-2024",
                "qick",
                "jupyter",
                "simulation",
                "notebook-run",
            ],
        )
    finally:
        client.close()

    return _RunDestination(
        project_id=project_id,
        project_name=project_name,
        root_collection_id=root_collection_id,
        collection_id=str(collection["id"]),
        collection_title=collection_title,
        project_created=project_created,
    )


def configure_notebook(
    notebook_relative_path: str,
    *,
    create_run_collection: bool = False,
    create_run_project: bool | None = None,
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
        status = _DisabledCapture(
            mode="simulation-only",
            dataerai_capture=False,
            notebook=notebook_relative_path,
        )
        print("Simulation mode active; Dataerai capture is disabled for this run.")
        return status

    from dataerai_notebook import start_dataerai_notebook

    binary_path = os.getenv("DATAERAI_BINARY") or None
    destination = None
    if create_run_project:
        # Backward-compatible with notebooks generated before the repository
        # project + per-run collection hierarchy was introduced.
        create_run_collection = True
    if create_run_collection:
        destination = _create_run_collection(
            notebook_relative_path,
            root=root,
            binary_path=binary_path,
        )
        owner_type = "project"
        owner_id = destination.project_id
        collection_id = destination.collection_id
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
    if destination is not None:
        provenance.run_project_id = destination.project_id
        provenance.run_project_name = destination.project_name
        provenance.run_collection_id = destination.collection_id
        provenance.run_collection_title = destination.collection_title
        project_action = "Created" if destination.project_created else "Using"
        print(
            f"{project_action} repository project: {destination.project_name} "
            f"({destination.project_id})"
        )
        print(
            "Created collection: "
            f"{destination.collection_title} ({destination.collection_id})"
        )
    return provenance


__all__ = ["configure_notebook"]

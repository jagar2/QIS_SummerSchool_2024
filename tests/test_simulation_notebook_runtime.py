from __future__ import annotations

from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch


ROOT = Path(__file__).resolve().parents[1]
SIMULATION_DIR = ROOT / "4x2" / "simulation"
if str(SIMULATION_DIR) not in sys.path:
    sys.path.insert(0, str(SIMULATION_DIR))

import notebook_runtime  # noqa: E402


class _FixedLocalDateTime:
    def astimezone(self):
        return self

    def strftime(self, date_format: str) -> str:
        if date_format != "%Y-%m-%d %H%M%S %Z":
            raise AssertionError(f"Unexpected date format: {date_format}")
        return "2026-07-15 094512 UTC"

    def isoformat(self) -> str:
        return "2026-07-15T09:45:12+00:00"


class _FixedDateTime:
    @classmethod
    def now(cls):
        return _FixedLocalDateTime()


class SimulationNotebookRuntimeTests(unittest.TestCase):
    def test_create_run_project_names_dated_root_collection(self) -> None:
        project = SimpleNamespace(
            project_id="11111111-1111-1111-1111-111111111111",
            name="QIS simulation — 01_qubit_control — 2026-07-15 094512 UTC",
            root_collection_id="22222222-2222-2222-2222-222222222222",
        )
        client = Mock()
        client.auth_status.return_value = SimpleNamespace(user_email="learner@example.com")
        client.create_project.return_value = project
        dataerai_module = ModuleType("dataerai")
        dataerai_module.DataeraiClient = Mock(return_value=client)

        with (
            patch.dict(sys.modules, {"dataerai": dataerai_module}),
            patch.object(notebook_runtime, "datetime", _FixedDateTime),
        ):
            created, collection_title = notebook_runtime._create_run_project(
                "4x2/simulation/notebooks/01_qubit_control.ipynb",
                binary_path="/tmp/dataerai",
            )

        self.assertIs(created, project)
        self.assertEqual(
            collection_title,
            "QIS simulation — 01_qubit_control — 2026-07-15 094512 UTC root",
        )
        client.create_project.assert_called_once()
        project_name, = client.create_project.call_args.args
        self.assertIn("2026-07-15", project_name)
        self.assertIn("01_qubit_control", project_name)
        client.close.assert_called_once_with()

    def test_configure_uses_new_project_and_its_collection(self) -> None:
        project = SimpleNamespace(
            project_id="11111111-1111-1111-1111-111111111111",
            name="dated project",
            root_collection_id="22222222-2222-2222-2222-222222222222",
        )
        provenance = SimpleNamespace()
        start = Mock(return_value=provenance)
        notebook_module = ModuleType("dataerai_notebook")
        notebook_module.start_dataerai_notebook = start

        with (
            patch.dict(sys.modules, {"dataerai_notebook": notebook_module}),
            patch.object(notebook_runtime, "_capture_enabled", return_value=True),
            patch.object(notebook_runtime, "_repository_root", return_value=ROOT),
            patch.object(
                notebook_runtime,
                "_create_run_project",
                return_value=(project, "dated project root"),
            ),
            patch.dict(
                notebook_runtime.os.environ,
                {
                    "DATAERAI_OWNER_TYPE": "user",
                    "DATAERAI_OWNER_ID": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
                },
                clear=False,
            ),
        ):
            result = notebook_runtime.configure_notebook(
                "4x2/simulation/notebooks/01_qubit_control.ipynb",
                create_run_project=True,
            )

        self.assertIs(result, provenance)
        self.assertEqual(start.call_args.kwargs["owner_type"], "project")
        self.assertEqual(start.call_args.kwargs["owner_id"], project.project_id)
        self.assertEqual(
            start.call_args.kwargs["collection_id"],
            project.root_collection_id,
        )
        self.assertEqual(provenance.run_project_id, project.project_id)
        self.assertEqual(
            provenance.run_collection_id,
            project.root_collection_id,
        )


if __name__ == "__main__":
    unittest.main()

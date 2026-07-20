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
    def _modules(self, *, project):
        client = Mock()
        client.auth_status.return_value = SimpleNamespace(
            user_email="learner@example.com",
            user_id="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
        )
        client.create_project.return_value = SimpleNamespace(
            project_id="11111111-1111-4111-8111-111111111111",
            name="QIS_SummerSchool_2024",
            root_collection_id="22222222-2222-4222-8222-222222222222",
        )
        console = Mock()
        console.find_owned_project.return_value = project
        console.create_collection.return_value = {
            "id": "33333333-3333-4333-8333-333333333333",
        }
        dataerai_module = ModuleType("dataerai")
        dataerai_module.DataeraiClient = Mock(return_value=client)
        console_module = ModuleType("dataerai_console_api")
        console_module.DataeraiConsoleAPI = Mock(return_value=console)
        return client, console, dataerai_module, console_module

    def test_offline_capture_can_be_finalized(self) -> None:
        with (
            patch.object(notebook_runtime, "_capture_enabled", return_value=False),
            patch.object(notebook_runtime, "_repository_root", return_value=ROOT),
            patch.object(notebook_runtime, "_register_passthrough_magic"),
        ):
            result = notebook_runtime.configure_notebook(
                "4x2/simulation/notebooks/01_qubit_control.ipynb",
            )

        self.assertEqual(result["mode"], "simulation-only")
        self.assertFalse(result["dataerai_capture"])
        self.assertIsNone(result.finish())

    def test_reuses_repository_project_and_creates_dated_collection(self) -> None:
        existing = {
            "id": "11111111-1111-4111-8111-111111111111",
            "name": "QIS_SummerSchool_2024",
            "root_collection_id": "22222222-2222-4222-8222-222222222222",
        }
        client, console, dataerai_module, console_module = self._modules(
            project=existing
        )

        with (
            patch.dict(
                sys.modules,
                {
                    "dataerai": dataerai_module,
                    "dataerai_console_api": console_module,
                },
            ),
            patch.object(notebook_runtime, "datetime", _FixedDateTime),
            patch.object(
                notebook_runtime,
                "_repository_identity",
                return_value=(
                    "https://github.com/jagar2/QIS_SummerSchool_2024.git",
                    "QIS_SummerSchool_2024",
                ),
            ),
        ):
            destination = notebook_runtime._create_run_collection(
                "4x2/simulation/notebooks/01_qubit_control.ipynb",
                root=ROOT,
                binary_path="/tmp/dataerai",
            )

        self.assertFalse(destination.project_created)
        self.assertEqual(destination.project_name, "QIS_SummerSchool_2024")
        self.assertEqual(
            destination.collection_title,
            "2026-07-15 094512 UTC — 01_qubit_control",
        )
        self.assertEqual(
            destination.collection_id,
            "33333333-3333-4333-8333-333333333333",
        )
        client.create_project.assert_not_called()
        console.create_collection.assert_called_once()
        client.close.assert_called_once_with()

    def test_creates_repository_project_only_when_missing(self) -> None:
        client, _, dataerai_module, console_module = self._modules(project=None)

        with (
            patch.dict(
                sys.modules,
                {
                    "dataerai": dataerai_module,
                    "dataerai_console_api": console_module,
                },
            ),
            patch.object(notebook_runtime, "datetime", _FixedDateTime),
            patch.object(
                notebook_runtime,
                "_repository_identity",
                return_value=("git@example/repo.git", "repo"),
            ),
        ):
            destination = notebook_runtime._create_run_collection(
                "4x2/simulation/notebooks/01_qubit_control.ipynb",
                root=ROOT,
                binary_path="/tmp/dataerai",
            )

        self.assertTrue(destination.project_created)
        client.create_project.assert_called_once()
        self.assertEqual(client.create_project.call_args.args[0], "repo")

    def test_configure_routes_every_upload_to_new_run_collection(self) -> None:
        destination = notebook_runtime._RunDestination(
            project_id="11111111-1111-4111-8111-111111111111",
            project_name="QIS_SummerSchool_2024",
            root_collection_id="22222222-2222-4222-8222-222222222222",
            collection_id="33333333-3333-4333-8333-333333333333",
            collection_title="2026-07-15 094512 UTC — 01_qubit_control",
            project_created=False,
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
                "_create_run_collection",
                return_value=destination,
            ),
        ):
            result = notebook_runtime.configure_notebook(
                "4x2/simulation/notebooks/01_qubit_control.ipynb",
                create_run_collection=True,
            )

        self.assertIs(result, provenance)
        self.assertEqual(start.call_args.kwargs["owner_type"], "project")
        self.assertEqual(start.call_args.kwargs["owner_id"], destination.project_id)
        self.assertEqual(
            start.call_args.kwargs["collection_id"],
            destination.collection_id,
        )
        self.assertEqual(provenance.run_project_id, destination.project_id)
        self.assertEqual(provenance.run_collection_id, destination.collection_id)


if __name__ == "__main__":
    unittest.main()

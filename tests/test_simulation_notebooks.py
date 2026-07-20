from __future__ import annotations

from pathlib import Path
import unittest

import nbformat


ROOT = Path(__file__).resolve().parents[1]
NOTEBOOK_DIR = ROOT / "4x2" / "simulation" / "notebooks"
EXPECTED_NOTEBOOKS = {
    "01_qubit_control.ipynb",
    "02_resonator_spectroscopy.ipynb",
    "03_qubit_readout.ipynb",
}


class SimulationNotebookTests(unittest.TestCase):
    def test_complete_executed_notebook_set_is_committed(self) -> None:
        self.assertEqual({path.name for path in NOTEBOOK_DIR.glob("*.ipynb")}, EXPECTED_NOTEBOOKS)
        for filename in sorted(EXPECTED_NOTEBOOKS):
            notebook = nbformat.read(NOTEBOOK_DIR / filename, as_version=4)
            code_cells = [cell for cell in notebook.cells if cell.cell_type == "code"]
            self.assertTrue(code_cells, filename)
            self.assertTrue(all(cell.execution_count is not None for cell in code_cells), filename)
            self.assertEqual(len({cell.id for cell in notebook.cells}), len(notebook.cells), filename)
            self.assertTrue(all("execution" not in cell.metadata for cell in code_cells), filename)
            self.assertFalse(
                any(output.output_type == "error" for cell in code_cells for output in cell.get("outputs", [])),
                filename,
            )
            self.assertTrue(notebook.metadata["qick_simulation"]["simulated"])

        for filename in EXPECTED_NOTEBOOKS:
            notebook = nbformat.read(NOTEBOOK_DIR / filename, as_version=4)
            self.assertIn("create_run_collection=True", notebook.cells[1].source)
            self.assertEqual(notebook.cells[-1].source, "dataerai.finish()\n")
            self.assertEqual(notebook.cells[-1].cell_type, "code")

    def test_notebook_code_has_no_board_runtime_imports(self) -> None:
        forbidden = (
            "import pynq",
            "from pynq",
            "import xrfclk",
            "import xrfdc",
            "from qick import",
            "from qick.",
        )
        for filename in sorted(EXPECTED_NOTEBOOKS):
            notebook = nbformat.read(NOTEBOOK_DIR / filename, as_version=4)
            code = "\n".join(
                "".join(cell.source) if isinstance(cell.source, list) else cell.source
                for cell in notebook.cells
                if cell.cell_type == "code"
            )
            for pattern in forbidden:
                self.assertNotIn(pattern, code, f"{pattern!r} found in {filename}")


if __name__ == "__main__":
    unittest.main()

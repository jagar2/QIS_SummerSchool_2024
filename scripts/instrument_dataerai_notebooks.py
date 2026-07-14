#!/usr/bin/env python3
"""Idempotently add continuous Dataerai capture to every tutorial notebook."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
NOTEBOOK_GLOBS = ("4x2/labs/*.ipynb", "4x2/labs_solns/*.ipynb")
MAGIC = "%%dataerai\n"


def _source(value: object) -> str:
    if isinstance(value, list):
        return "".join(str(item) for item in value)
    return str(value or "")


def _lines(value: str) -> list[str]:
    return value.splitlines(keepends=True) or [""]


def _markdown_cell(source: str, tag: str) -> dict:
    return {
        "cell_type": "markdown",
        "metadata": {"tags": [tag]},
        "source": _lines(source),
    }


def _code_cell(source: str, tag: str) -> dict:
    return {
        "cell_type": "code",
        "execution_count": None,
        "metadata": {"tags": [tag]},
        "outputs": [],
        "source": _lines(source),
    }


def _ensure_cell_ids(path: Path, cells: list[dict]) -> None:
    """Add stable nbformat 4.5 cell IDs without changing existing IDs."""

    relative = path.relative_to(REPO_ROOT).as_posix()
    for index, cell in enumerate(cells):
        if cell.get("id"):
            continue
        seed = "\0".join(
            (relative, str(index), cell.get("cell_type", ""), _source(cell.get("source")))
        )
        cell["id"] = "qis-" + hashlib.sha256(seed.encode("utf-8")).hexdigest()[:20]


def instrument(path: Path) -> bool:
    notebook = json.loads(path.read_text(encoding="utf-8"))
    cells = notebook["cells"]
    managed_tags = {
        "dataerai-login-notes",
        "dataerai-setup",
        "dataerai-finish-notes",
        "dataerai-finish",
    }
    original_cells = []
    for cell in cells:
        tags = set(cell.get("metadata", {}).get("tags", []))
        if tags & managed_tags:
            continue
        if cell.get("cell_type") == "code":
            source = _source(cell.get("source"))
            if source.startswith(MAGIC):
                source = source[len(MAGIC) :]
            cell["source"] = _lines(MAGIC + source)
            metadata = cell.setdefault("metadata", {})
            metadata["dataerai"] = {
                "capture": "source-streams-rich-outputs-assigned-values",
                "continuous_provenance": True,
            }
        original_cells.append(cell)

    insertion = next(
        (
            index
            for index, cell in enumerate(original_cells)
            if cell.get("cell_type") == "code"
        ),
        len(original_cells),
    )
    relative = path.relative_to(REPO_ROOT).as_posix()
    setup_markdown = """## Dataerai data-notebook provenance

This notebook saves every executed code cell and every captured output as
metadata-rich Dataerai records. The records form one continuous lineage from
the notebook source to the run, each cell, the QICK configuration and acquired
data, and the resulting analyses and figures.

Before running this notebook, use a terminal to install and sign in:

```bash
python -m pip install -r requirements-dataerai.txt
dataerai auth login                         # browser login
# or, on a remote/headless notebook server:
dataerai auth login --device
dataerai auth status
```

The next cell verifies the login before any experiment code runs. By default,
the recorder uses the authenticated user UUID when the installed SDK exposes
it. With the pinned beta SDK, it creates or reuses one project named **QIS
Summer School 2024 notebook records** and stores that project UUID only in the
gitignored local `.dataerai/` directory. An email is never used as an owner ID.

Capture is **fail-fast**: a Dataerai write failure stops the cell so provenance
cannot silently develop a gap. See [DATAERAI.md](../../DATAERAI.md) for explicit
project ownership, collections, record identity, local spool files, and how to
inspect the relationship tree in the Dataerai interface.
"""
    setup_code = f"""from pathlib import Path
import os
import sys

# Find the repository root whether Jupyter was launched here or in 4x2/labs*.
REPO_ROOT = next(
    candidate
    for candidate in (Path.cwd(), *Path.cwd().parents)
    if (candidate / "dataerai_notebook.py").is_file()
)
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from dataerai_notebook import start_dataerai_notebook

dataerai = start_dataerai_notebook(
    REPO_ROOT / {relative!r},
    owner_type=os.getenv("DATAERAI_OWNER_TYPE", "auto"),
    owner_id=os.getenv("DATAERAI_OWNER_ID") or None,
    collection_id=os.getenv("DATAERAI_COLLECTION_ID") or None,
    binary_path=os.getenv("DATAERAI_BINARY") or None,
    on_error=os.getenv("DATAERAI_ON_ERROR", "fail_fast"),
)
dataerai
"""
    finish_markdown = """## Finalize this provenance run

Run the following cell after completing the lesson. It uploads the terminal
run summary, links it to the last cell, updates the run metadata, and closes
the local Dataerai client.
"""
    finish_code = "dataerai.finish()\n"

    new_cells = [
        *original_cells[:insertion],
        _markdown_cell(setup_markdown, "dataerai-login-notes"),
        _code_cell(setup_code, "dataerai-setup"),
        *original_cells[insertion:],
        _markdown_cell(finish_markdown, "dataerai-finish-notes"),
        _code_cell(finish_code, "dataerai-finish"),
    ]
    _ensure_cell_ids(path, new_cells)
    notebook["cells"] = new_cells
    notebook["nbformat_minor"] = max(5, int(notebook.get("nbformat_minor", 0)))
    notebook.setdefault("metadata", {})["dataerai"] = {
        "schema": "org.dataerai.qis-notebook-provenance/v2",
        "capture": "all-code-cells",
        "relationship_chain": (
            "notebook -> run -> ordered cells -> scientific outputs -> run summary"
        ),
        "record_identity": (
            "content-addressed notebook/dependency origins; run-scoped cells/outputs"
        ),
    }
    rendered = json.dumps(notebook, indent=1, ensure_ascii=False) + "\n"
    previous = path.read_text(encoding="utf-8")
    if rendered == previous:
        return False
    path.write_text(rendered, encoding="utf-8")
    return True


def main() -> int:
    paths = sorted(
        path for pattern in NOTEBOOK_GLOBS for path in REPO_ROOT.glob(pattern)
    )
    changed = [path for path in paths if instrument(path)]
    print(f"Instrumented {len(changed)} of {len(paths)} notebooks")
    for path in changed:
        print(path.relative_to(REPO_ROOT))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

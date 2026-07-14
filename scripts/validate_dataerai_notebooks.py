#!/usr/bin/env python3
"""Validate complete, gap-free Dataerai instrumentation in all notebooks."""

from __future__ import annotations

import json
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
NOTEBOOK_GLOBS = ("4x2/labs/*.ipynb", "4x2/labs_solns/*.ipynb")
SCHEMA = "org.dataerai.qis-notebook-provenance/v2"


def _source(cell: dict) -> str:
    value = cell.get("source", "")
    return "".join(value) if isinstance(value, list) else str(value)


def validate(path: Path) -> list[str]:
    notebook = json.loads(path.read_text(encoding="utf-8"))
    errors: list[str] = []
    metadata = notebook.get("metadata", {}).get("dataerai", {})
    if metadata.get("capture") != "all-code-cells":
        errors.append("missing notebook-level Dataerai metadata")
    if metadata.get("schema") != SCHEMA:
        errors.append(f"expected Dataerai schema {SCHEMA!r}")
    if "run-scoped" not in metadata.get("record_identity", ""):
        errors.append("missing collision-resistant record identity metadata")
    if notebook.get("nbformat") != 4 or notebook.get("nbformat_minor", 0) < 5:
        errors.append("notebook must use nbformat 4.5 or newer for stable cell IDs")

    cell_ids = [cell.get("id") for cell in notebook.get("cells", [])]
    if any(not cell_id for cell_id in cell_ids):
        errors.append("one or more cells lack a stable cell ID")
    if len(set(cell_ids)) != len(cell_ids):
        errors.append("cell IDs are not unique")

    tags_seen: dict[str, int] = {}
    for cell in notebook.get("cells", []):
        for tag in cell.get("metadata", {}).get("tags", []):
            tags_seen[tag] = tags_seen.get(tag, 0) + 1
    for tag in (
        "dataerai-login-notes",
        "dataerai-setup",
        "dataerai-finish-notes",
        "dataerai-finish",
    ):
        if tags_seen.get(tag) != 1:
            errors.append(f"expected exactly one {tag!r} cell")

    for index, cell in enumerate(notebook.get("cells", [])):
        if cell.get("cell_type") != "code":
            continue
        tags = set(cell.get("metadata", {}).get("tags", []))
        if tags & {"dataerai-setup", "dataerai-finish"}:
            continue
        if not _source(cell).startswith("%%dataerai\n"):
            errors.append(f"code cell {index} is not wrapped with %%dataerai")
        capture = cell.get("metadata", {}).get("dataerai", {})
        if not capture.get("continuous_provenance"):
            errors.append(f"code cell {index} lacks capture metadata")

    setup_cells = [
        cell
        for cell in notebook.get("cells", [])
        if "dataerai-setup" in cell.get("metadata", {}).get("tags", [])
    ]
    if setup_cells:
        setup_source = _source(setup_cells[0])
        if 'DATAERAI_OWNER_TYPE", "auto"' not in setup_source:
            errors.append("setup does not use safe automatic UUID owner resolution")
        if "auth.user_email" in setup_source:
            errors.append("setup must never use an email as owner_id")
    return errors


def main() -> int:
    failed = False
    paths = sorted(
        path for pattern in NOTEBOOK_GLOBS for path in REPO_ROOT.glob(pattern)
    )
    if not paths:
        print("No tutorial notebooks found")
        return 1
    for path in paths:
        errors = validate(path)
        if errors:
            failed = True
            for error in errors:
                print(f"{path.relative_to(REPO_ROOT)}: {error}")
    if not failed:
        print(f"Validated continuous Dataerai capture in {len(paths)} notebooks")
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())

"""Tests for reusing the recorder outside the summer-school labs.

Four keyword arguments let another course use this recorder without being
described, tagged, or typed as if it were this one. Every test here is paired
with an assertion that the default is unchanged, because these labs depend on
those defaults.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from dataerai_notebook import COURSE, NotebookProvenance


NOTEBOOK = Path(__file__).resolve().parents[1] / "4x2" / "labs" / "LabDay1_Resonator.ipynb"

OTHER_COURSE = {
    "name": "QICK emulator tutorial",
    "repository": "https://gitlab.com/jagar222/qick",
    "instrument": "QICK emulator (Verilator)",
    "slug": "qick-emulator-tutorial",
    "tag_prefix": "qick-emu",
    "record_prefix": "QICK emulator notebook",
    "project_name": "QICK emulator tutorial notebook records",
}


class FakeShell:
    def __init__(self) -> None:
        self.user_ns: dict = {}
        self.kernel = None

    def register_magic_function(self, function, *, magic_kind, magic_name):
        self.registered = (function, magic_kind, magic_name)


def _provenance(notebook_path: Path = None, **kwargs) -> NotebookProvenance:
    kwargs.setdefault("shell", FakeShell())
    provenance = NotebookProvenance(notebook_path or NOTEBOOK, **kwargs)
    provenance.run_id = "TEST-RUN"
    return provenance


# ─── run_type ─────────────────────────────────────────────────────────────────


def test_run_type_defaults_to_the_path_heuristic():
    """These labs read a board, and 4x2/simulation/ notebooks do not."""
    assert _provenance()._record_type_for_upload(
        Path("run.json"), {"record_kind": "notebook_run"}
    ) == "measurement"


def test_run_type_can_be_stated_explicitly():
    """A simulation notebook outside 4x2/simulation/ must still say so."""
    assert _provenance(run_type="simulation")._record_type_for_upload(
        Path("run.json"), {"record_kind": "notebook_run"}
    ) == "simulation"


def test_run_type_rejects_an_unknown_value():
    with pytest.raises(ValueError):
        NotebookProvenance(NOTEBOOK, run_type="guessed", shell=FakeShell())


# ─── course ───────────────────────────────────────────────────────────────────


def test_course_defaults_are_unchanged():
    provenance = _provenance()
    assert provenance.course["name"] == "QIS Summer School 2024"
    assert provenance._tags("notebook_run")[:6] == [
        "data-notebook",
        "qis-summer-school-2024",
        "qick",
        "jupyter",
        "continuous-provenance",
        "qis-run:TEST-RUN",
    ]


def test_course_override_changes_tags_and_project():
    provenance = _provenance(course=OTHER_COURSE)
    tags = provenance._tags("notebook_run")
    assert "qick-emulator-tutorial" in tags
    assert "qick-emu-run:TEST-RUN" in tags
    assert "qis-summer-school-2024" not in tags
    assert provenance.course["project_name"] == "QICK emulator tutorial notebook records"


def test_course_override_is_partial():
    provenance = _provenance(course={"name": "Something else"})
    assert provenance.course["name"] == "Something else"
    assert provenance.course["instrument"] == COURSE["instrument"]


# ─── tutorial_metadata ────────────────────────────────────────────────────────


def test_tutorial_metadata_overlays_rather_than_replaces():
    """`_tags()` indexes ['track'], so a partial override must not drop it."""
    provenance = _provenance(tutorial_metadata={"topic": "emulator setup"})
    metadata = provenance._tutorial_metadata()
    assert metadata["topic"] == "emulator setup"
    assert metadata["track"] == "student"
    assert provenance._tags("notebook_run")  # must not raise


def test_tutorial_metadata_default_is_unchanged():
    metadata = _provenance()._tutorial_metadata()
    assert metadata["track"] == "student"
    assert metadata["topic"] == "resonator characterization"


# ─── require ──────────────────────────────────────────────────────────────────


class _UnreachableClient:
    def connect(self):
        raise RuntimeError("daemon unavailable (test stub)")


def test_require_true_is_the_default_and_still_raises():
    """The labs' guarantee: no login must not become a silent provenance gap."""
    provenance = NotebookProvenance(
        NOTEBOOK, shell=FakeShell(), client=_UnreachableClient()
    )
    assert provenance.require is True
    with pytest.raises(RuntimeError):
        provenance.start()


def test_require_false_degrades_and_registers_a_pass_through_magic(capsys):
    shell = FakeShell()
    provenance = NotebookProvenance(
        NOTEBOOK, shell=shell, client=_UnreachableClient(), require=False
    ).start()

    assert provenance.running is False
    assert provenance.disabled_reason is not None
    message = capsys.readouterr().err
    assert "provenance is OFF" in message
    assert "dataerai auth login" in message
    # The magic must still exist, or every wrapped cell would fail.
    assert shell.registered[1:] == ("cell", "dataerai")


def test_finish_reports_and_no_ops_when_disabled(capsys):
    provenance = _provenance(require=False)
    provenance.disabled_reason = "no login"
    assert provenance.finish() is None
    assert "provenance was off" in capsys.readouterr().err


# ─── per-notebook collections ─────────────────────────────────────────────────


OTHER_NOTEBOOK = NOTEBOOK.parent / "LabDay2_QubitReadout.ipynb"
OWNER = "55555555-5555-4555-8555-555555555555"


class FakeConsole:
    """Records the calls the recorder makes instead of reaching the Console API."""

    def __init__(self, existing: dict | None = None) -> None:
        self.existing = existing
        self.created: list[dict] = []
        self.lookups: list[tuple[str, str]] = []

    def find_collection(self, title, *, owner_id):
        self.lookups.append((title, owner_id))
        return self.existing

    def create_collection(self, **kwargs):
        self.created.append(kwargs)
        return {"id": "44444444-4444-4444-8444-444444444444"}


def _ready(console: FakeConsole, state_root: Path, notebook: Path = NOTEBOOK, **kwargs):
    provenance = _provenance(notebook_path=notebook, collection_per_notebook=True, **kwargs)
    provenance.owner_type = "user"
    provenance.owner_id = OWNER
    provenance._console_api = console
    provenance.repo_root = state_root  # keep the state file out of the repo
    return provenance


def test_collection_is_off_by_default(tmp_path):
    """Default behaviour is unchanged: no lookup, no creation, no collection."""
    console = FakeConsole()
    provenance = _provenance()
    provenance.owner_type, provenance.owner_id = "user", OWNER
    provenance._console_api = console
    provenance.repo_root = tmp_path

    assert provenance.collection_per_notebook is False
    assert provenance.collection_id is None
    assert console.lookups == [] and console.created == []


def test_collection_is_created_per_notebook_under_the_run_owner(tmp_path):
    console = FakeConsole()
    provenance = _ready(console, tmp_path, run_type="measurement")
    provenance._resolve_notebook_collection()

    assert provenance.collection_resolution == "created"
    created = console.created[0]
    assert created["title"] == f"QIS notebook: {NOTEBOOK.stem}"
    # A user-owned, parentless collection is a valid top-level grouping root.
    assert created["owner_type"] == "user"
    assert created["owner_id"] == OWNER
    assert created.get("parent_id") is None
    assert created["types"] == ["notebook-run", "measurement"]


def test_each_notebook_gets_a_distinct_collection(tmp_path):
    first, second = FakeConsole(), FakeConsole()
    _ready(first, tmp_path / "a")._resolve_notebook_collection()
    _ready(second, tmp_path / "b", notebook=OTHER_NOTEBOOK)._resolve_notebook_collection()
    assert first.created[0]["title"] != second.created[0]["title"]


def test_an_existing_collection_is_reused_not_duplicated(tmp_path):
    """A fresh checkout has no cache; the title lookup must still find it."""
    console = FakeConsole(existing={"id": "66666666-6666-4666-8666-666666666666"})
    provenance = _ready(console, tmp_path)
    provenance._resolve_notebook_collection()

    assert provenance.collection_resolution == "reused_existing"
    assert provenance.collection_id == "66666666-6666-4666-8666-666666666666"
    assert console.created == []


def test_the_second_run_reuses_the_cached_collection(tmp_path):
    first = FakeConsole()
    provenance = _ready(first, tmp_path)
    provenance._resolve_notebook_collection()

    second = FakeConsole()
    again = _ready(second, tmp_path)
    again._resolve_notebook_collection()

    assert again.collection_resolution == "reused_cached"
    assert again.collection_id == provenance.collection_id
    assert second.lookups == [] and second.created == []


def test_collection_title_can_be_set_explicitly(tmp_path):
    console = FakeConsole()
    provenance = _ready(console, tmp_path, collection_title="Bespoke name")
    provenance._resolve_notebook_collection()
    assert console.created[0]["title"] == "Bespoke name"


def test_console_create_collection_keeps_the_project_signature():
    """Existing callers pass project_id + parent_id; that must keep working."""
    import dataerai_console_api as api

    captured: dict = {}

    class Recording(api.DataeraiConsoleAPI):
        def __init__(self):  # skip credential loading
            pass

        def _request(self, method, path, *, payload=None, query=None):
            captured.update({"method": method, "path": path, "payload": payload})
            return {"id": "88888888-8888-4888-8888-888888888888"}

    Recording().create_collection(
        project_id="99999999-9999-4999-8999-999999999999",
        parent_id="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
        title="t",
        description="d",
        tags=[],
    )
    assert captured["payload"]["owner_type"] == "project"
    assert captured["payload"]["owner_id"] == "99999999-9999-4999-8999-999999999999"
    assert captured["payload"]["parent_id"] == "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
    assert captured["payload"]["type"] == ["notebook-run", "simulation"]


def test_console_create_collection_requires_an_owner():
    import dataerai_console_api as api

    class Bare(api.DataeraiConsoleAPI):
        def __init__(self):
            pass

    with pytest.raises(ValueError):
        Bare().create_collection(title="t", description="d", tags=[])

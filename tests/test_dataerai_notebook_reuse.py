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


def _provenance(**kwargs) -> NotebookProvenance:
    kwargs.setdefault("shell", FakeShell())
    provenance = NotebookProvenance(NOTEBOOK, **kwargs)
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

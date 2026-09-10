# Dataerai data notebooks and continuous provenance

Every code cell in every notebook under `4x2/labs/` and `4x2/labs_solns/` is
wrapped with `%%dataerai`. The wrapper leaves the lesson code and its live
Jupyter output visible, while making Dataerai the durable research record for
the execution.

The resulting graph is continuous:

```text
local code / calibration / firmware manifest
  <-- uses_dependency ---- notebook run
notebook source
  <- executes_notebook -- notebook run
  <- part_of_run ------- cell 0001
  <- continues_from ---- cell 0002
  <- continues_from ---- ...
  <- generated_by ------ configuration / IQ arrays / tables / figures
  <- continues_from ---- run summary
```

Relationship arrows point from the derived record to its origin, matching the
Dataerai provenance model. The recorder also adds scientific edges where it can
identify the role of an output:

```text
raw IQ data -- acquired_with --> QICK configuration
analysis or figure -- analysis_of --> latest raw data
new configuration -- revises_configuration --> prior configuration
```

## 1. Install and log in

Install the CLI and Python SDK in the same environment as the Jupyter kernel:

```bash
python -m pip install -r requirements-dataerai.txt
```

The requirements intentionally pin the provenance-capable beta channel
(`dataerai-cli-beta==0.1.12`, `dataerai-sdk==0.2.0b10`). The stable 0.1 SDK can
upload data but does not expose `create_relationship()`, so it cannot satisfy
the continuous-lineage guarantee. Use a clean environment, or remove another
`dataerai-cli*` channel before installing this one, because the channel packages
all provide the same `dataerai` command.

For a machine with a browser:

```bash
dataerai auth login
dataerai auth status
```

For a remote lab computer, JupyterHub, or any machine without a usable browser:

```bash
dataerai auth login --device --client-id dataerai-mobile
```

The command prints a verification URL. Open it on any device, approve the
request, and return to the terminal. Credentials stay in the Dataerai CLI's
credential store; no token or password is written into a notebook.

If you use a non-default deployment, include its URL:

```bash
dataerai auth login --device --client-id dataerai-mobile \
  --server https://your-dataerai-server.example
```

## 2. Choose where the records belong

The default is `DATAERAI_OWNER_TYPE=auto`; no environment variables are
required. The recorder calls `auth_status()` first and resolves a UUID owner:

- A newer SDK that returns `auth_status().user_id` stores records in the
  signed-in user's space.
- If an older SDK returns only `user_email`, the recorder calls
  `create_project()` once to make **QIS Summer School 2024 notebook records**.
  It reuses that project on later runs using `.dataerai/owner-projects.json`,
  which is local and ignored by Git.

The setup cell prints the resolved owner type, UUID, and resolution method. To
save into an existing project or a particular collection instead, set these
before starting Jupyter:

```bash
export DATAERAI_OWNER_TYPE=project
export DATAERAI_OWNER_ID=<project-uuid>
export DATAERAI_COLLECTION_ID=<collection-uuid>   # optional
```

`DATAERAI_OWNER_ID` must always be a UUID. The recorder deliberately rejects an
email or display name. To force user ownership, use `DATAERAI_OWNER_TYPE=user`
with a user UUID, or use a newer SDK whose `auth_status()` includes `user_id`.

Advanced settings:

| Variable | Purpose |
| --- | --- |
| `DATAERAI_BINARY` | Explicit path to the `dataerai` binary if it is not on `PATH`. |
| `DATAERAI_ON_ERROR` | `fail_fast` (default) or `warn`. `fail_fast` prevents silent provenance gaps. |
| `DATAERAI_OWNER_TYPE` | `auto` (default), `user`, or `project`. |
| `DATAERAI_OWNER_ID` | Required UUID for an explicitly selected user or project owner. Never an email. |
| `DATAERAI_COLLECTION_ID` | Optional destination collection UUID. |

## 3. Run a notebook

Run the notebook from the top. Its **Dataerai data-notebook provenance** setup
cell does six things before any instrument or simulator code executes:

1. Connects the Python SDK to the local Dataerai daemon.
2. Verifies the existing CLI login with `auth_status()`.
3. Resolves a valid UUID owner using the SDK interface described above.
4. Uploads the notebook source and a run manifest with Git, Python, package,
   course, track, topic, and ownership metadata.
5. Uploads the local helper modules and calibration inputs, and creates a
   checksum/Git-pinned dependency manifest for large firmware bitstreams.
6. Links the run to those origins and registers the `%%dataerai` cell interface.

Every following code cell is explicitly wrapped. The wrapper streams stdout and
stderr to Jupyter normally, captures them at the same time, records rich display
data, and serializes assigned scientific values:

The owner and collection resolved by the setup cell are sealed for the lifetime
of the run. Every upload—including generated arrays, tables, figures, rich
displays, cell records, and the final summary—uses that same destination, even
if environment variables or runtime attributes change later. Each asset also
stores the destination owner type, owner UUID, and collection UUID in its
metadata so the routing is auditable.

| Output | Dataerai content |
| --- | --- |
| NumPy arrays and tuples of arrays | Compressed `.npz`, with shape and dtype metadata. |
| pandas tables | `.csv`, with shape and column metadata. |
| matplotlib figures and notebook image displays | `.png` (or original SVG/JPEG). |
| QICK programs | JSON containing `cfg` and `dump_prog()` output when available. |
| Configuration dictionaries | JSON with keys and semantic `configuration` role. |
| Scalars and other assigned values | A per-cell `assigned-values.json` record. |
| stdout, stderr, tracebacks, text/HTML/JSON displays | The cell-execution JSON record. |

### Research-object types

The recorder sets Dataerai's real `record_type` field; it does not rely on tags
or leave every upload at the Dataset default.

| Provenance artifact | Dataerai type |
| --- | --- |
| `.ipynb` notebook source | Jupyter Notebook |
| Python modules and firmware descriptions | Software / Code |
| Notebook run manifest | Simulation for simulation notebooks; Measurement for board notebooks |
| PNG/JPEG/SVG plots and rich displays | Figure |
| Simulated raw arrays and traces | Simulation |
| Board-acquired raw arrays and traces | Measurement |
| Fits, derived arrays, and result tables | Analysis |
| Configuration dictionaries | Protocol / Workflow |
| Calibration inputs | Calibration |
| Cell execution and final summary records | Log |

Secret-looking assignment names such as `password`, `token`, `api_key`, and
`credential` are redacted. Imported modules, functions, and classes are not
serialized as outputs; their definitions/import statements remain in the cell
source record.

Run the final **Finalize this provenance run** cell. It creates a terminal run
summary, connects it to the last executed cell, and updates the run record with
final counts and status.

## 4. See the provenance in the Dataerai interface

In Dataerai, search for either:

- tag `qis-summer-school-2024` to see all course records;
- tag `qis-run:<run-id>` to isolate one notebook execution; or
- the notebook name, such as `LabDay1_Resonator`.

Open any asset and select **General → Relationships**. List view shows direct
links. Tree view lets you walk the complete notebook/run/cell/output lineage.
Each record's metadata contains the run UUID, notebook path, student/solution
track, topic, Git commit, exact source or dependency hash, timestamps, execution
status, output role, file format, checksum, and scientific shape/dtype details
where applicable. Local `.py` helpers, small calibration inputs, and the QICK
`.hwh` hardware description paired with a referenced bitstream are uploaded as
dependency records. Large 21 MB FPGA bitstreams are not duplicated for every
run; the dependency manifest pins their repository path, SHA-256, size, and Git
commit.

The run ID and run asset ID are printed by the setup cell, so you can paste
either into your lab notes immediately.

## Record identity across tracks and repeated runs

Dataerai's upload API treats an existing title in the same collection as the
same asset. The recorder therefore assigns titles intentionally:

- Notebook source and dependency titles include their repository path and a
  SHA-256 prefix. Identical immutable origins can be reused safely; changed
  content or student/solution paths become distinct assets.
- Run manifests, dependency manifests, cell executions, scientific outputs,
  and summaries include the complete run UUID. Re-running a notebook always
  creates a separate run graph instead of adding content to an older run.

Every record also carries the full notebook path, student/solution track, run
UUID where applicable, record kind, checksums, and scientific metadata. This
keeps the visible interface readable while making record identity explicit.

## Reliability and local evidence

Each JSON/NPZ/CSV/image file is written locally before upload under:

```text
.dataerai/runs/<run-id>/
```

The directory is ignored by Git. With the tutorial default
`DATAERAI_ON_ERROR=fail_fast`, an upload or relationship failure makes the cell
fail after its computation and local serialization, rather than allowing the
next cell to create a disconnected history. Fix the login/network issue and
rerun that cell. `warn` mode is available for fragile live experiments, but it
can leave local-only records and should be used deliberately.

## Reusing the recorder in another course

`dataerai_notebook.py` is not specific to these labs. Four keyword arguments to
`start_dataerai_notebook()` let another course use it without its records being
tagged, titled, or typed as if they belonged to the summer school. Pass none of
them and behaviour is unchanged.

| Argument | Default | Purpose |
| --- | --- | --- |
| `run_type` | inferred from a `/simulation/` path segment | State `"simulation"` or `"measurement"` directly, for notebooks whose path does not encode it. |
| `course` | the `COURSE` constant | Overlay `name`, `repository`, `instrument`, `slug`, `tag_prefix`, `record_prefix` and `project_name`. Partial overrides keep the rest. |
| `tutorial_metadata` | derived from the lab layout | Overlay course-specific metadata. It is an overlay, not a replacement, because `_tags()` reads `['track']`. |
| `require` | `True` | With `False`, a missing CLI/SDK/login prints how to enable capture and lets the notebook run un-instrumented instead of raising. Use it for public tutorials that must run without an account; keep the default anywhere a provenance gap matters. |
| `collection_per_notebook` | `False` | Give each notebook its own collection instead of sharing one destination. |
| `collection_title` | derived | Override the per-notebook collection's title. |

### Per-notebook collections

By default every record from every notebook lands in whatever
`DATAERAI_COLLECTION_ID` names (or in no collection at all). With
`collection_per_notebook=True` each notebook gets a collection of its own,
titled `<record_prefix>: <notebook stem>`.

Resolution is stable across runs, cheapest first:

1. a local cache in `.dataerai/notebook-collections.json`, keyed by owner and
   notebook path;
2. an exact-title lookup under the same owner — so a fresh checkout, which has
   no cache, finds the collection earlier runs created rather than making a
   near-duplicate beside it;
3. creation.

The collection is owned by whoever owns the run. A `Collection` is owned by
exactly one of a user or a project (the `collection_owner_xor` constraint) and
`parent_id` is optional, so a user-owned parentless collection is a valid
top-level grouping root — this needs no project and does not move where records
are owned. An explicit `collection_id` always wins.

`DataeraiConsoleAPI.create_collection()` was project-only, with `parent_id`
required. It now accepts either owner and an optional parent, and the original
`project_id=` signature still works unchanged. `find_collection()` is new.

```python
dataerai = start_dataerai_notebook(
    NOTEBOOK,
    run_type="simulation",
    course={"name": "QICK emulator tutorial", "slug": "qick-emulator-tutorial",
            "tag_prefix": "qick-emu", "record_prefix": "QICK emulator notebook",
            "project_name": "QICK emulator tutorial notebook records",
            "repository": "https://gitlab.com/jagar222/qick"},
    require=False,
)
```

The first consumer is the QICK emulator tutorial at
[jagar222/qick @ `feature/dataerai-provenance`](https://gitlab.com/jagar222/qick/-/tree/feature/dataerai-provenance).

## Maintaining the notebooks

After adding notebooks or cells, regenerate and validate the wrappers:

```bash
python scripts/instrument_dataerai_notebooks.py
python scripts/validate_dataerai_notebooks.py
```

The instrumentation script is idempotent. The validator fails if any executable
tutorial cell lacks `%%dataerai`, or if setup/finalization cells are missing.

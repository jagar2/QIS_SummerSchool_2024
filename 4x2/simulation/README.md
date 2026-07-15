# Hardware-free QICK simulation labs

These notebooks reproduce the experiment-facing behavior of the RFSoC 4x2
summer-school labs on a normal macOS, Linux, or Windows computer. They do not
import `pynq`, load a bitstream, or require an RFSoC board.

## Notebooks

1. [`01_qubit_control.ipynb`](notebooks/01_qubit_control.ipynb) — sampled
   Gaussian pulses, two-qubit gates, decimated I/Q traces, and Ramsey fringes.
2. [`02_resonator_spectroscopy.ipynb`](notebooks/02_resonator_spectroscopy.ipynb)
   — coarse/fine frequency sweeps, notch fitting, power broadening, ring-up and
   ring-down, and the dispersive qubit-state shift.
3. [`03_qubit_readout.ipynb`](notebooks/03_qubit_readout.ipynb) — single-shot
   IQ clouds, discriminator calibration, integration-time optimization, T1
   fitting, and a two-dimensional readout-parameter sweep.

The simulator models finite sample clocks, DAC/ADC quantization, Gaussian
control envelopes, state-vector gate evolution, T1/T2 decay, a complex notch
resonator, dispersive shifts, thermal population, preparation error, correlated
amplifier noise, and binomial projection noise. Random data is derived from the
experiment inputs and a fixed seed, so rerunning a cell is deterministic.

## Install and run

From the repository root:

```bash
python3 -m venv .venv-simulation
source .venv-simulation/bin/activate
python -m pip install -r requirements-simulation.txt
dataerai auth login
jupyter lab 4x2/simulation/notebooks
```

The notebooks enable Dataerai provenance by default and honor the same
`DATAERAI_OWNER_TYPE`, `DATAERAI_OWNER_ID`, `DATAERAI_COLLECTION_ID`,
`DATAERAI_BINARY`, and `DATAERAI_ON_ERROR` environment variables as the board
notebooks.

The first captured run creates one project named after the Git repository
(`QIS_SummerSchool_2024` for this repository); later runs reuse it. Every
notebook run creates a child collection named
`YYYY-MM-DD HHMMSS TZ — <notebook_name>` beneath that project's root. All
notebook source, dependencies, cell records, arrays, figures, analyses, and
run summaries go into that dated collection. This destination intentionally
takes precedence over owner or collection variables inherited by the Jupyter
server.

Dataerai research-object types are assigned from artifact semantics instead of
falling back to Dataset: notebooks are Jupyter Notebook, Python/firmware inputs
are Software / Code, figures are Figure, simulated measurements are Simulation,
derived results are Analysis, configurations are Protocol / Workflow,
calibration inputs are Calibration, and execution records are Log.

For a completely offline simulation without Dataerai writes:

```bash
DATAERAI_CAPTURE=0 jupyter lab 4x2/simulation/notebooks
```

## Regenerate and verify

Notebook JSON and executed outputs are generated from one source file. Never
hand-edit the generated notebooks; update the simulator or generator and run:

```bash
python 4x2/simulation/regenerate_notebooks.py
python -m unittest tests.test_qick_simulator tests.test_simulation_notebooks \
  tests.test_simulation_notebook_runtime
```

Regeneration always disables Dataerai capture so it cannot create remote records
as a build side effect. Interactive notebook runs still capture by default.

## Model boundary

This is an experiment-level simulator, not an FPGA emulator. It does not compile
tProcessor instructions, validate register maps, reproduce board-specific
trigger latency, model mixer spurs or clock jitter, or emulate the RFSoC DSP
pipeline tap-by-tap. Use the original `4x2/labs` notebooks on the board for
firmware, timing, and real-hardware calibration work.

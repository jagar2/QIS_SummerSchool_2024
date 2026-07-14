# QIS_SummerSchool_2024
Labs for the [QICK class](https://www.qscience.org/summer-school-2024/program/july-22a/) at [US QIS Summer School 2024](https://www.qscience.org/us-quantum-information-science-summer-school/)

Lecture slides are [here:](https://docs.google.com/presentation/d/1lh6hraVZdDcX7aj4yBdrkdFynVKsNiJjMmd-JtD_XPk/edit?usp=sharing), video [here](https://youtu.be/HiThCGKpE8I)
TA intro slides are [here:](https://docs.google.com/presentation/d/1Si4PKYfh1Hx7-CIaLyVd-Q1pLLHOyJN0KILfUJlmi1E/edit?usp=sharing)

We will be using the resonator and qubit emulator functionality of the QICK (for more detail see slides and repo [here](https://github.com/openquantumhardware/QCE2023_public)). 
![Screenshot from 2024-07-15 19-16-44](https://github.com/user-attachments/assets/76f4692a-263b-483b-bee4-9bad367e2239)

## Run without an RFSoC board

The [`4x2/simulation`](4x2/simulation/README.md) tutorial set reproduces the
experiment-facing behavior of the three main labs on an ordinary computer. It
includes deterministic, physics-informed models for qubit control, resonator
spectroscopy, and single-shot qubit readout, with optional Dataerai provenance.
These notebooks do not require `pynq` or FPGA hardware.

## Dataerai data notebooks

All student and solution notebooks capture their code-cell executions, QICK
configurations, acquired data, analysis values, figures, and terminal run
summary as Dataerai records with continuous provenance. Install and sign in
before starting Jupyter:

```bash
python -m pip install -r requirements-dataerai.txt
dataerai auth login                 # browser flow
# dataerai auth login --device      # remote/headless flow
dataerai auth status
```

The setup cell in each notebook verifies the login and resolves a valid UUID
owner before experiment code runs. With the pinned beta SDK it creates or
reuses one personal QIS tutorial project; it never substitutes an email for an
owner UUID. The requirements pin the provenance-capable Dataerai beta CLI/SDK;
the stable 0.1 SDK does not yet provide relationship creation.
See [DATAERAI.md](DATAERAI.md) for project/collection settings, the metadata and
relationship model, local spool behavior, and how to follow a run in the
Dataerai interface.

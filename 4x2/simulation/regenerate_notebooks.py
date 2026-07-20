#!/usr/bin/env python3
"""Generate and execute the hardware-free QICK tutorial notebooks."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
from typing import Iterable

import nbformat
from nbclient import NotebookClient
from nbformat.v4 import new_code_cell, new_markdown_cell, new_notebook


HERE = Path(__file__).resolve().parent
NOTEBOOK_DIR = HERE / "notebooks"


def _setup_cell(filename: str, *, create_run_collection: bool = False) -> str:
    relative = f"4x2/simulation/notebooks/{filename}"
    collection_option = ", create_run_collection=True" if create_run_collection else ""
    owner_reset = ""
    if create_run_collection:
        owner_reset = '''import os

# The repository project and dated run collection own this run.
os.environ["DATAERAI_OWNER_TYPE"] = "auto"
os.environ.pop("DATAERAI_OWNER_ID", None)
os.environ.pop("DATAERAI_COLLECTION_ID", None)

'''
    return owner_reset + f'''from pathlib import Path
import sys

REPO_ROOT = next(
    candidate
    for candidate in (Path.cwd(), *Path.cwd().parents)
    if (candidate / "dataerai_notebook.py").is_file()
)
SIMULATION_DIR = REPO_ROOT / "4x2" / "simulation"
if str(SIMULATION_DIR) not in sys.path:
    sys.path.insert(0, str(SIMULATION_DIR))

from notebook_runtime import configure_notebook

dataerai = configure_notebook("{relative}"{collection_option})
dataerai'''


def _code(source: str):
    return new_code_cell("%%dataerai\n" + source.strip() + "\n")


def _notebook(
    title: str,
    filename: str,
    cells: Iterable,
    *,
    create_run_collection: bool = False,
):
    notebook = new_notebook(
        cells=[
            new_markdown_cell(
                f"# {title}\n\n"
                "These experiments use a deterministic, physics-informed model of the RFSoC 4x2/QICK "
                "setup. The public interfaces, configuration vocabulary, array shapes, calibration flow, "
                "noise, decoherence, and resonator dynamics mirror the board labs, but **no waveform is sent "
                "to hardware**.\n\n"
                "Dataerai provenance capture is enabled by default. For a completely offline run, launch "
                "Jupyter with `DATAERAI_CAPTURE=0`."
            ),
            new_code_cell(
                _setup_cell(filename, create_run_collection=create_run_collection)
            ),
            *cells,
            new_markdown_cell(
                "## Finalize this provenance run\n\n"
                "This uploads the terminal run summary, links it to the last captured cell, "
                "updates the run metadata, and closes the local Dataerai client."
            ),
            new_code_cell("dataerai.finish()\n"),
        ],
        metadata={
            "kernelspec": {
                "display_name": "Python 3 (ipykernel)",
                "language": "python",
                "name": "python3",
            },
            "language_info": {"name": "python", "version": "3.12"},
            "qick_simulation": {
                "simulated": True,
                "hardware_required": False,
                "regenerator": "../regenerate_notebooks.py",
            },
        },
    )
    cell_prefix = Path(filename).stem.replace("_", "-")
    for index, cell in enumerate(notebook.cells):
        cell["id"] = f"{cell_prefix}-{index:02d}"
    return notebook


def qubit_control_notebook():
    filename = "01_qubit_control.ipynb"
    cells = [
        new_markdown_cell(
            "## 1. Create the simulated QICK system\n\n"
            "`SimulatedQickSoc` is dict-like, as a real `QickSoc` is. Timing conversions use separate "
            "generator and readout clocks, and every acquisition records the device-model parameters."
        ),
        _code(
            '''import numpy as np
import matplotlib.pyplot as plt

from qick_simulator import (
    QubitControlProgram,
    SimulatedQickSoc,
    gaussian_pulse,
)

plt.style.use("seaborn-v0_8-whitegrid")
soc = SimulatedQickSoc(seed=2024)
soccfg = soc
print(soc)
print(f"Generator clock: {soc.model.generator_clock_mhz:.0f} MHz")
print(f"Readout clock: {soc.model.readout_clock_mhz:.0f} MHz")
print(f"Firmware model: simulator v{soccfg['simulator_version']}")'''
        ),
        new_markdown_cell(
            "## 2. Sample a Gaussian control envelope\n\n"
            "The board stores integer DAC samples. Here we construct the same normalized envelope before "
            "amplitude scaling and quantization."
        ),
        _code(
            '''pulse_time_us, pulse_envelope = gaussian_pulse(
    duration_us=0.080,
    sigma_us=0.012,
    amplitude=0.92,
    sample_rate_mhz=1000.0,
)

fig, ax = plt.subplots(figsize=(7, 3))
ax.plot(1e3 * pulse_time_us, pulse_envelope, lw=2)
ax.fill_between(1e3 * pulse_time_us, pulse_envelope, alpha=0.2)
ax.set(xlabel="Time (ns)", ylabel="Normalized DAC amplitude", title="Gaussian X/2 control envelope")
plt.show()

print(f"Samples: {pulse_envelope.size}; peak: {pulse_envelope.max():.3f}")'''
        ),
        new_markdown_cell(
            "## 3. Run a two-qubit pulse sequence\n\n"
            "The program accepts the same gate-moment representation used in the summer-school notebook. "
            "It evolves a two-qubit state vector, then generates noisy, decimated I/Q readout traces with "
            "finite resonator ring-up."
        ),
        _code(
            '''config = {
    "q1_ch": 0,
    "q2_ch": 1,
    "q1_ro_ch": 0,
    "q2_ro_ch": 1,
    "ro_chs": [0, 1],
    "q1_pulse_freq": 2000.0,
    "q2_pulse_freq": 1800.0,
    "pi_sigma": soc.us2cycles(0.012, gen_ch=0),
    "readout_length": soc.us2cycles(1.0, ro_ch=0),
    "soft_avgs": 32,
    "gate_seq": [
        {"Q1": "X/2", "Q2": "Y/2"},
        {"Q1": "X/2", "Q2": "-Y/2"},
    ],
}

program = QubitControlProgram(soccfg, config)
soc.reset_gens()
iq_list = program.acquire_decimated(soc, load_pulses=True, progress=False)
acquisition = program.last_acquisition

time_ns = 1e3 * acquisition.axes["time_us"]
fig, axes = plt.subplots(2, 1, figsize=(8, 5), sharex=True)
for qubit, (axis, iq) in enumerate(zip(axes, iq_list), start=1):
    axis.plot(time_ns, iq[0], label="I")
    axis.plot(time_ns, iq[1], label="Q")
    axis.plot(time_ns, np.hypot(iq[0], iq[1]), label="magnitude", alpha=0.8)
    axis.set_ylabel(f"Q{qubit} (a.u.)")
    axis.legend(ncol=3, fontsize=8)
axes[-1].set_xlabel("Readout time (ns)")
fig.suptitle("Simulated decimated ADC traces")
fig.tight_layout()
plt.show()

print("Excited-state probabilities:", acquisition.metadata["qubit_excited_probabilities"])
print("Basis populations |00>, |01>, |10>, |11>:", np.round(acquisition.metadata["basis_populations"], 4))'''
        ),
        new_markdown_cell(
            "## 4. Compare gate outcomes\n\n"
            "Averaged readout separates populations, while phase information becomes visible only after a "
            "second analysis pulse. The bars below show the population predicted after representative gates."
        ),
        _code(
            '''sequences = {
    "I": [{"Q1": "I"}],
    "X/2": [{"Q1": "X/2"}],
    "X": [{"Q1": "X"}],
    "Y/2, X/2": [{"Q1": "Y/2"}, {"Q1": "X/2"}],
    "X/2, X/2": [{"Q1": "X/2"}, {"Q1": "X/2"}],
}

q1_population = []
for label, sequence in sequences.items():
    candidate = QubitControlProgram(soccfg, {**config, "gate_seq": sequence})
    candidate.acquire_decimated(soc)
    q1_population.append(candidate.last_acquisition.metadata["qubit_excited_probabilities"][0])

fig, ax = plt.subplots(figsize=(8, 3.5))
ax.bar(sequences.keys(), q1_population, color="#4C78A8")
ax.set(ylim=(0, 1.05), ylabel="Q1 excited probability", title="Gate-sequence outcomes")
ax.tick_params(axis="x", rotation=20)
plt.show()'''
        ),
        new_markdown_cell(
            "## 5. Ramsey experiment: detuning and dephasing\n\n"
            "Two X/2 pulses separated by a delay convert phase accumulation into population oscillations. "
            "The envelope decays with T2, while binomial projection noise scales with the shot count."
        ),
        _code(
            '''ramsey_delays_us = np.linspace(0.0, 20.0, 121)
ramsey = soc.ramsey_experiment(ramsey_delays_us, qubit=0, detuning_mhz=0.38, shots=1500)
ramsey_probability = ramsey.data["measured_excited_probability"]

sample_spacing = ramsey_delays_us[1] - ramsey_delays_us[0]
spectrum = np.abs(np.fft.rfft(ramsey_probability - ramsey_probability.mean()))
frequencies = np.fft.rfftfreq(ramsey_probability.size, d=sample_spacing)
estimated_detuning = frequencies[1:][np.argmax(spectrum[1:])]

fig, ax = plt.subplots(figsize=(8, 3.5))
ax.plot(ramsey_delays_us, ramsey.data["expected_excited_probability"], label="device model", lw=2)
ax.scatter(ramsey_delays_us, ramsey_probability, label="1500-shot measurement", s=14, alpha=0.75)
ax.set(xlabel="Pulse separation (µs)", ylabel="Excited probability", title="Ramsey fringes")
ax.legend()
plt.show()

print(f"Injected detuning: {ramsey.metadata['detuning_mhz']:.3f} MHz")
print(f"FFT estimate:      {estimated_detuning:.3f} MHz")
print(f"Injected T2:       {ramsey.metadata['t2_us']:.2f} µs")'''
        ),
        new_markdown_cell(
            "## What is simulated—and what is not\n\n"
            "This notebook preserves pulse sampling, gate unitaries, averaged I/Q shapes, detuning, noise, "
            "and T2 decay. It does not compile tProcessor instructions, validate FPGA register maps, model "
            "analog cabling beyond a compact response model, or communicate with DAC/ADC hardware. Move to "
            "the board notebook when register timing and real calibration are the learning objective."
        ),
    ]
    return filename, _notebook(
        "Simulated QICK Lab 1 — Qubit control",
        filename,
        cells,
        create_run_collection=True,
    )


def resonator_notebook():
    filename = "02_resonator_spectroscopy.ipynb"
    cells = [
        new_markdown_cell(
            "## 1. Start the simulated RFSoC 4x2\n\n"
            "The resonator model is a complex notch response with loaded Q, power broadening, cable delay, "
            "dispersive state shift, Gaussian amplifier noise, and time-domain ring-up/ring-down."
        ),
        _code(
            '''import numpy as np
import matplotlib.pyplot as plt

from qick_simulator import ResonatorSweepProgram, SimulatedQickSoc, estimate_resonator

plt.style.use("seaborn-v0_8-whitegrid")
soc = SimulatedQickSoc(seed=2024)
soccfg = soc
print(soc)
print(f"Nominal resonator: {soc.model.resonator_frequency_mhz:.3f} MHz")'''
        ),
        new_markdown_cell(
            "## 2. Coarse frequency sweep\n\n"
            "As on hardware, begin with a sparse sweep to locate the notch before spending acquisition time "
            "on a fine scan. The returned array has one row per sweep point and I/Q columns."
        ),
        _code(
            '''coarse_config = {
    "start_mhz": 496.0,
    "stop_mhz": 504.0,
    "steps": 41,
    "pulse_gain": 0.55,
    "noise": 0.010,
}
coarse_program = ResonatorSweepProgram(soccfg, coarse_config)
coarse_iq = coarse_program.acquire(soc, soft_avgs=4, progress=False)[0]
coarse_freqs = coarse_program.get_pulse_param("readout", "freq", as_array=True)
coarse_complex = coarse_iq[:, 0] + 1j * coarse_iq[:, 1]

fig, axes = plt.subplots(1, 2, figsize=(10, 3.5))
axes[0].plot(coarse_freqs, np.abs(coarse_complex), "o-")
axes[0].set(xlabel="Frequency (MHz)", ylabel="|S21|", title="Coarse magnitude sweep")
axes[1].plot(coarse_iq[:, 0], coarse_iq[:, 1], "o-")
axes[1].set(xlabel="I", ylabel="Q", title="Complex-plane response")
axes[1].axis("equal")
fig.tight_layout()
plt.show()

print(f"Coarse minimum: {coarse_freqs[np.argmin(np.abs(coarse_complex))]:.3f} MHz")'''
        ),
        new_markdown_cell(
            "## 3. Fine sweep and resonator fit\n\n"
            "Averaging lowers uncorrelated noise. We fit the notch magnitude to recover resonance frequency, "
            "loaded quality factor, linewidth, and coupling depth."
        ),
        _code(
            '''fine_config = {
    "start_mhz": 497.5,
    "stop_mhz": 502.5,
    "steps": 801,
    "pulse_gain": 0.55,
    "noise": 0.012,
}
fine_program = ResonatorSweepProgram(soccfg, fine_config)
fine_iq = fine_program.acquire(soc, soft_avgs=16, progress=False)[0]
fine_freqs = fine_program.get_pulse_param("readout", "freq", as_array=True)
fine_complex = fine_iq[:, 0] + 1j * fine_iq[:, 1]
fit = estimate_resonator(fine_freqs, fine_iq)

fig, axes = plt.subplots(2, 1, figsize=(8, 6), sharex=True)
axes[0].plot(fine_freqs, np.abs(fine_complex), lw=1.5)
axes[0].axvline(fit["resonance_mhz"], color="tab:red", ls="--", label="fit")
axes[0].set(ylabel="|S21|", title="Fine resonator sweep")
axes[0].legend()
axes[1].plot(fine_freqs, np.unwrap(np.angle(fine_complex)))
axes[1].set(xlabel="Frequency (MHz)", ylabel="Unwrapped phase (rad)")
fig.tight_layout()
plt.show()

for name, value in fit.items():
    print(f"{name:>16}: {value:.5g}")'''
        ),
        new_markdown_cell(
            "## 4. Readout-power broadening\n\n"
            "Increasing readout gain improves signal size but broadens and slightly shallows the resonator "
            "notch in this compact nonlinear model. This is why readout power is calibrated rather than "
            "simply maximized."
        ),
        _code(
            '''power_freqs = np.linspace(497.5, 502.5, 501)
fig, ax = plt.subplots(figsize=(8, 4))
for gain in [0.20, 0.45, 0.70, 0.95]:
    response = soc.resonator_response(power_freqs, power=gain)
    ax.plot(power_freqs, np.abs(response), label=f"gain={gain:.2f}")
ax.set(xlabel="Frequency (MHz)", ylabel="|S21|", title="Power-dependent resonator response")
ax.legend(ncol=2)
plt.show()'''
        ),
        new_markdown_cell(
            "## 5. Time-domain ring-up and ring-down\n\n"
            "The resonator cannot change amplitude instantaneously. At resonance the field builds and decays "
            "with the cavity time constant; detuning also rotates the I/Q vector. The dashed line marks when "
            "the drive turns off."
        ),
        _code(
            '''on_resonance = soc.resonator_trace(500.0, pulse_length_us=3.0, total_length_us=6.0)
detuned = soc.resonator_trace(500.8, pulse_length_us=3.0, total_length_us=6.0)

fig, axes = plt.subplots(2, 1, figsize=(9, 6), sharex=True)
for acquisition, label in [(on_resonance, "on resonance"), (detuned, "+0.8 MHz detuned")]:
    time_us = acquisition.axes["time_us"]
    axes[0].plot(time_us, np.abs(acquisition.data), label=label)
    axes[1].plot(time_us, np.unwrap(np.angle(acquisition.data)), label=label)
for axis in axes:
    axis.axvline(3.0, color="black", ls="--", lw=1)
    axis.legend()
axes[0].set(ylabel="Magnitude", title="Resonator transient")
axes[1].set(xlabel="Time (µs)", ylabel="Phase (rad)")
fig.tight_layout()
plt.show()

print(f"Simulated cavity time constant: {on_resonance.metadata['tau_us']:.3f} µs")'''
        ),
        new_markdown_cell(
            "## 6. Dispersive qubit-state shift\n\n"
            "In dispersive readout the resonator frequency depends on qubit state. The two complex responses "
            "below become the centers of the ground- and excited-state IQ clouds in the readout notebook."
        ),
        _code(
            '''state_freqs = np.linspace(497.5, 502.0, 601)
ground_response = soc.resonator_response(state_freqs, power=0.65, prepared_state="g")
excited_response = soc.resonator_response(state_freqs, power=0.65, prepared_state="e")

fig, ax = plt.subplots(figsize=(8, 4))
ax.plot(state_freqs, np.abs(ground_response), label="qubit |g>")
ax.plot(state_freqs, np.abs(excited_response), label="qubit |e>")
ax.axvline(499.5, color="black", ls=":", label="midpoint readout")
ax.set(xlabel="Frequency (MHz)", ylabel="|S21|", title="Dispersive resonator shift")
ax.legend()
plt.show()

print(f"Injected dispersive shift: {soc.model.dispersive_shift_mhz:+.3f} MHz")'''
        ),
        new_markdown_cell(
            "## Model boundary\n\n"
            "The simulator captures the experiment-level resonator transfer function and transient response. "
            "It does not model electromagnetic modes, RFSoC mixer spurs, clock jitter, impedance mismatches, "
            "or the FPGA decimation filters tap-by-tap."
        ),
    ]
    return filename, _notebook(
        "Simulated QICK Lab 2 — Resonator spectroscopy",
        filename,
        cells,
        create_run_collection=True,
    )


def qubit_readout_notebook():
    filename = "03_qubit_readout.ipynb"
    cells = [
        new_markdown_cell(
            "## 1. Configure the measurement model\n\n"
            "Readout shots include the state-dependent resonator response, finite ring-up, correlated amplifier "
            "noise, ADC quantization, thermal excitation, preparation error, and T1 decay before and during "
            "the integration window."
        ),
        _code(
            '''import numpy as np
import matplotlib.pyplot as plt

from qick_simulator import (
    SimulatedQickSoc,
    SingleShotReadoutProgram,
    fidelity_map,
    fit_t1,
    optimal_iq_discriminator,
)

plt.style.use("seaborn-v0_8-whitegrid")
soc = SimulatedQickSoc(seed=2024)
soccfg = soc

readout_config = {
    "frequency_mhz": 499.5,
    "pulse_gain": 0.72,
    "readout_length_us": 2.4,
    "reps": 4000,
}
print(soc)
print(readout_config)'''
        ),
        new_markdown_cell(
            "## 2. Acquire labelled ground and excited shots\n\n"
            "Calibration starts with known preparations. `SingleShotReadoutProgram.acquire()` returns the "
            "same fundamental object used on hardware: one integrated I/Q point per repetition."
        ),
        _code(
            '''ground_program = SingleShotReadoutProgram(
    soccfg, {**readout_config, "prepared_state": "g"}
)
excited_program = SingleShotReadoutProgram(
    soccfg, {**readout_config, "prepared_state": "e"}
)
ground_iq = ground_program.acquire(soc, soft_avgs=1, progress=False)[0]
excited_iq = excited_program.acquire(soc, soft_avgs=1, progress=False)[0]

fig, ax = plt.subplots(figsize=(6, 6))
ax.scatter(ground_iq[:, 0], ground_iq[:, 1], s=5, alpha=0.22, label="prepared |g>")
ax.scatter(excited_iq[:, 0], excited_iq[:, 1], s=5, alpha=0.22, label="prepared |e>")
ax.set(xlabel="Integrated I", ylabel="Integrated Q", title="Single-shot IQ clouds")
ax.axis("equal")
ax.legend(markerscale=3)
plt.show()

print("Ground actual excited fraction:", ground_program.last_acquisition.metadata["actual_excited_fraction"])
print("Excited actual excited fraction:", excited_program.last_acquisition.metadata["actual_excited_fraction"])'''
        ),
        new_markdown_cell(
            "## 3. Calibrate the rotation and threshold\n\n"
            "A linear discriminator rotates the IQ plane onto the line joining the two centroids, then places "
            "a threshold halfway between projected means. Its confusion matrix includes physical preparation "
            "and decay errors as well as overlap noise."
        ),
        _code(
            '''discriminator = optimal_iq_discriminator(ground_iq, excited_iq)

fig, ax = plt.subplots(figsize=(8, 4))
ax.hist(discriminator["ground_projected"], bins=90, density=True, alpha=0.55, label="|g>")
ax.hist(discriminator["excited_projected"], bins=90, density=True, alpha=0.55, label="|e>")
ax.axvline(discriminator["threshold"], color="black", ls="--", label="threshold")
ax.set(xlabel="Rotated I/Q projection", ylabel="Density", title="Readout discriminator calibration")
ax.legend()
plt.show()

print(f"Rotation angle: {np.degrees(discriminator['angle_rad']):.2f}°")
print(f"Threshold:      {discriminator['threshold']:.4f}")
print(f"Fidelity:       {100 * discriminator['fidelity']:.2f}%")
print("Confusion matrix [prepared rows, assigned columns]:")
print(np.round(discriminator["confusion_matrix"], 4))'''
        ),
        new_markdown_cell(
            "## 4. Integration-time trade-off\n\n"
            "Longer integration initially improves SNR, but eventually excited-state decay during measurement "
            "reduces assignment fidelity. This reproduces the main readout-window compromise from the board lab."
        ),
        _code(
            '''integration_lengths = np.linspace(0.25, 8.0, 24)
integration_fidelity = []
for length_us in integration_lengths:
    ground = soc.single_shot_readout(
        "g", shots=2200, frequency_mhz=499.5, pulse_gain=0.72, readout_length_us=float(length_us)
    ).data
    excited = soc.single_shot_readout(
        "e", shots=2200, frequency_mhz=499.5, pulse_gain=0.72, readout_length_us=float(length_us)
    ).data
    integration_fidelity.append(optimal_iq_discriminator(ground, excited)["fidelity"])

best_index = int(np.argmax(integration_fidelity))
fig, ax = plt.subplots(figsize=(8, 3.5))
ax.plot(integration_lengths, integration_fidelity, "o-")
ax.axvline(integration_lengths[best_index], color="tab:red", ls="--")
ax.set(xlabel="Integration length (µs)", ylabel="Assignment fidelity", title="Readout-window optimization")
plt.show()

print(f"Best sampled integration length: {integration_lengths[best_index]:.2f} µs")
print(f"Best sampled fidelity: {100 * integration_fidelity[best_index]:.2f}%")'''
        ),
        new_markdown_cell(
            "## 5. Measure and fit qubit T1\n\n"
            "Prepare |e>, wait for a variable delay, and classify repeated shots. The fit uses the same "
            "offset-plus-exponential model normally applied to hardware populations."
        ),
        _code(
            '''t1_delays_us = np.linspace(0.0, 60.0, 31)
t1_acquisition = soc.t1_experiment(
    t1_delays_us,
    shots=3000,
    qubit=0,
    frequency_mhz=499.5,
    pulse_gain=0.72,
    readout_length_us=2.0,
)
t1_probability = t1_acquisition.data["measured_excited_probability"]
t1_fit = fit_t1(t1_delays_us, t1_probability)
fit_curve = t1_fit["offset"] + t1_fit["amplitude"] * np.exp(-t1_delays_us / t1_fit["t1_us"])

fig, ax = plt.subplots(figsize=(8, 4))
ax.scatter(t1_delays_us, t1_probability, label="3000-shot measurement")
ax.plot(t1_delays_us, fit_curve, color="tab:red", label="exponential fit")
ax.set(xlabel="Delay after X pulse (µs)", ylabel="Excited probability", title="T1 relaxation")
ax.legend()
plt.show()

print(f"Injected T1: {t1_acquisition.metadata['true_t1_us']:.3f} µs")
print(f"Fitted T1:   {t1_fit['t1_us']:.3f} ± {t1_fit['t1_stderr_us']:.3f} µs")'''
        ),
        new_markdown_cell(
            "## 6. Joint frequency/gain optimization\n\n"
            "Readout calibration is multidimensional. A compact sweep reveals where dispersive separation is "
            "large enough without excessive broadening or excited-state decay. Each pixel is calculated from "
            "new labelled single-shot acquisitions."
        ),
        _code(
            '''readout_frequencies = np.linspace(496.5, 502.5, 13)
readout_gains = np.linspace(0.10, 1.10, 12)
fidelities = fidelity_map(
    soc,
    readout_frequencies,
    readout_gains,
    shots=650,
    readout_length_us=2.0,
)
best_gain_index, best_frequency_index = np.unravel_index(np.argmax(fidelities), fidelities.shape)

fig, ax = plt.subplots(figsize=(8, 4.8))
image = ax.imshow(
    fidelities,
    origin="lower",
    aspect="auto",
    extent=[readout_frequencies[0], readout_frequencies[-1], readout_gains[0], readout_gains[-1]],
    vmin=0.5,
    vmax=1.0,
    cmap="viridis",
)
ax.scatter(
    readout_frequencies[best_frequency_index],
    readout_gains[best_gain_index],
    marker="x",
    s=90,
    color="white",
)
ax.annotate(
    "best sampled point",
    (readout_frequencies[best_frequency_index], readout_gains[best_gain_index]),
    xytext=(8, 8),
    textcoords="offset points",
    color="white",
)
ax.set(xlabel="Readout frequency (MHz)", ylabel="Pulse gain", title="Simulated assignment fidelity")
fig.colorbar(image, ax=ax, label="Fidelity")
plt.show()

print(f"Best frequency: {readout_frequencies[best_frequency_index]:.3f} MHz")
print(f"Best gain:      {readout_gains[best_gain_index]:.3f}")
print(f"Best fidelity:  {100 * fidelities[best_gain_index, best_frequency_index]:.2f}%")'''
        ),
        new_markdown_cell(
            "## Model boundary\n\n"
            "The notebook reproduces calibration logic, raw shot structure, finite SNR, SPAM error, readout "
            "optimization, and T1 decay. It does not reproduce nonstationary laboratory drift, leakage to "
            "higher transmon levels, mixer images, board-specific trigger latency, or true measurement backaction."
        ),
    ]
    return filename, _notebook(
        "Simulated QICK Lab 3 — Qubit readout",
        filename,
        cells,
        create_run_collection=True,
    )


def build_notebooks() -> list[Path]:
    NOTEBOOK_DIR.mkdir(parents=True, exist_ok=True)
    paths = []
    for filename, notebook in (
        qubit_control_notebook(),
        resonator_notebook(),
        qubit_readout_notebook(),
    ):
        path = NOTEBOOK_DIR / filename
        nbformat.write(notebook, path)
        paths.append(path)
    return paths


def execute_notebooks(paths: Iterable[Path], *, timeout: int = 180) -> None:
    previous_capture = os.environ.get("DATAERAI_CAPTURE")
    os.environ["DATAERAI_CAPTURE"] = "0"
    try:
        for path in paths:
            notebook = nbformat.read(path, as_version=4)
            client = NotebookClient(
                notebook,
                timeout=timeout,
                kernel_name="python3",
                resources={"metadata": {"path": str(NOTEBOOK_DIR)}},
                allow_errors=False,
                record_timing=False,
            )
            client.execute()
            nbformat.write(notebook, path)
            print(f"executed {path.relative_to(HERE.parent.parent)}")
    finally:
        if previous_capture is None:
            os.environ.pop("DATAERAI_CAPTURE", None)
        else:
            os.environ["DATAERAI_CAPTURE"] = previous_capture


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--generate-only", action="store_true", help="write clean notebooks without executing them")
    parser.add_argument("--timeout", type=int, default=180, help="per-cell execution timeout in seconds")
    args = parser.parse_args()

    paths = build_notebooks()
    if not args.generate_only:
        execute_notebooks(paths, timeout=args.timeout)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

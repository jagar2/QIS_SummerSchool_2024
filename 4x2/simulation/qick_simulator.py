"""Deterministic, physics-informed simulator for the QICK summer-school labs.

The module intentionally mirrors the *shape* of the small QICK API surface used
by the accompanying notebooks.  It is not an FPGA or gate-level emulator.  It
models the phenomena that students observe at the experiment boundary:

* finite DAC/ADC sample clocks and Gaussian control envelopes;
* one- and two-qubit state-vector evolution with T1/T2 decoherence;
* a complex notch-resonator response, dispersive shift, ring-up and ring-down;
* correlated amplifier noise, thermal population, preparation error and decay;
* averaged traces, single-shot IQ clouds, discrimination and T1 fitting.

Every random draw is derived from the simulator seed and experiment inputs, so
rerunning a cell with the same configuration produces the same result.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
import json
from typing import Any, Iterable, Mapping, Sequence

import numpy as np
from numpy.typing import ArrayLike, NDArray


SIMULATOR_VERSION = "1.0"


def _jsonable(value: Any) -> Any:
    """Convert experiment inputs to a stable JSON-compatible representation."""

    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, (np.floating, np.integer, np.bool_)):
        return value.item()
    if isinstance(value, Mapping):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    if isinstance(value, complex):
        return {"real": value.real, "imag": value.imag}
    return value


def _stable_seed(seed: int, label: str, payload: Any) -> int:
    encoded = json.dumps(
        {"seed": seed, "label": label, "payload": _jsonable(payload)},
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return int.from_bytes(hashlib.blake2b(encoded, digest_size=8).digest(), "big")


@dataclass(frozen=True)
class DeviceModel:
    """Nominal parameters for the simulated RFSoC 4x2 experiment."""

    board: str = "RFSoC 4x2 (simulated)"
    generator_clock_mhz: float = 500.0
    readout_clock_mhz: float = 250.0
    qubit_frequencies_mhz: tuple[float, float] = (2000.0, 1800.0)
    qubit_t1_us: tuple[float, float] = (15.0, 19.0)
    qubit_t2_us: tuple[float, float] = (10.5, 13.0)
    resonator_frequency_mhz: float = 500.0
    resonator_q_loaded: float = 720.0
    resonator_depth: float = 0.70
    resonator_cable_delay_us: float = 0.045
    dispersive_shift_mhz: float = -1.0
    thermal_population: float = 0.035
    preparation_error: float = 0.018
    amplifier_noise: float = 0.095
    adc_bits: int = 14
    dac_bits: int = 16


@dataclass
class Acquisition:
    """A provenance-friendly experiment result."""

    data: Any
    axes: dict[str, NDArray[np.floating[Any]]]
    metadata: dict[str, Any]

    def summary(self) -> dict[str, Any]:
        summary = dict(self.metadata)
        summary["axes"] = {
            name: {
                "points": int(np.asarray(axis).size),
                "min": float(np.min(axis)),
                "max": float(np.max(axis)),
            }
            for name, axis in self.axes.items()
        }
        return summary


def gaussian_pulse(
    duration_us: float,
    sigma_us: float,
    *,
    amplitude: float = 1.0,
    sample_rate_mhz: float = 1000.0,
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """Return a sampled, peak-normalized Gaussian control envelope."""

    if duration_us <= 0 or sigma_us <= 0 or sample_rate_mhz <= 0:
        raise ValueError("duration, sigma, and sample rate must be positive")
    points = max(3, int(round(duration_us * sample_rate_mhz)))
    time_us = np.arange(points, dtype=float) / sample_rate_mhz
    center = 0.5 * (time_us[0] + time_us[-1])
    envelope = amplitude * np.exp(-0.5 * ((time_us - center) / sigma_us) ** 2)
    return time_us, envelope


def _rotation(axis: str, angle: float) -> NDArray[np.complex128]:
    identity = np.eye(2, dtype=complex)
    pauli = {
        "X": np.array([[0, 1], [1, 0]], dtype=complex),
        "Y": np.array([[0, -1j], [1j, 0]], dtype=complex),
        "Z": np.array([[1, 0], [0, -1]], dtype=complex),
    }[axis]
    return np.cos(angle / 2) * identity - 1j * np.sin(angle / 2) * pauli


def gate_matrix(name: str) -> NDArray[np.complex128]:
    """Return the unitary for the gate labels used in the original lab."""

    normalized = name.strip().upper().replace("PI", "X").replace(" ", "")
    gates = {
        "I": np.eye(2, dtype=complex),
        "ID": np.eye(2, dtype=complex),
        "X": _rotation("X", np.pi),
        "-X": _rotation("X", -np.pi),
        "X/2": _rotation("X", np.pi / 2),
        "-X/2": _rotation("X", -np.pi / 2),
        "Y": _rotation("Y", np.pi),
        "-Y": _rotation("Y", -np.pi),
        "Y/2": _rotation("Y", np.pi / 2),
        "-Y/2": _rotation("Y", -np.pi / 2),
        "Z": _rotation("Z", np.pi),
        "-Z": _rotation("Z", -np.pi),
        "Z/2": _rotation("Z", np.pi / 2),
        "-Z/2": _rotation("Z", -np.pi / 2),
    }
    if normalized not in gates:
        raise ValueError(f"unsupported simulated gate: {name!r}")
    return gates[normalized]


def _two_qubit_gate(gate: NDArray[np.complex128], qubit: int) -> NDArray[np.complex128]:
    identity = np.eye(2, dtype=complex)
    if qubit == 0:
        return np.kron(gate, identity)
    if qubit == 1:
        return np.kron(identity, gate)
    raise ValueError("qubit must be 0 or 1")


def simulate_gate_sequence(
    sequence: Sequence[Mapping[str, str] | str],
    *,
    initial_state: str = "00",
) -> NDArray[np.complex128]:
    """Apply a QICK-lab-style two-qubit gate sequence to a state vector."""

    if initial_state not in {"00", "01", "10", "11"}:
        raise ValueError("initial_state must be one of 00, 01, 10, 11")
    state = np.zeros(4, dtype=complex)
    state[int(initial_state, 2)] = 1.0
    cz = np.diag([1, 1, 1, -1]).astype(complex)
    cnot = np.array(
        [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 0, 1], [0, 0, 1, 0]],
        dtype=complex,
    )

    for moment in sequence:
        if isinstance(moment, str):
            entangler = moment.strip().upper()
            if entangler == "CZ":
                state = cz @ state
            elif entangler in {"CX", "CNOT"}:
                state = cnot @ state
            else:
                raise ValueError(f"unsupported two-qubit gate: {moment!r}")
            continue
        operation = np.eye(4, dtype=complex)
        for key, name in moment.items():
            key_upper = key.upper()
            if key_upper in {"2Q", "BOTH"} and name.upper() in {"CZ", "CX", "CNOT"}:
                operation = (cz if name.upper() == "CZ" else cnot) @ operation
            elif key_upper in {"Q1", "0"}:
                operation = _two_qubit_gate(gate_matrix(name), 0) @ operation
            elif key_upper in {"Q2", "1"}:
                operation = _two_qubit_gate(gate_matrix(name), 1) @ operation
            else:
                raise ValueError(f"unsupported sequence target: {key!r}")
        state = operation @ state
    return state


def qubit_excited_probabilities(state: ArrayLike) -> tuple[float, float]:
    probabilities = np.abs(np.asarray(state, dtype=complex)) ** 2
    if probabilities.shape != (4,):
        raise ValueError("two-qubit state vector must have four amplitudes")
    return float(probabilities[2] + probabilities[3]), float(probabilities[1] + probabilities[3])


class SimulatedQickSoc(dict[str, Any]):
    """Small, dict-like stand-in for the QICK ``QickSoc`` configuration."""

    def __init__(self, *, seed: int = 2024, model: DeviceModel | None = None):
        self.seed = int(seed)
        self.model = model or DeviceModel()
        config = {
            "board": self.model.board,
            "simulation": True,
            "simulator_version": SIMULATOR_VERSION,
            "refclk_freq": 245.76,
            "gens": [
                {"ch": 0, "type": "axis_signal_gen_v6", "maxv": 32767},
                {"ch": 1, "type": "axis_signal_gen_v6", "maxv": 32767},
            ],
            "readouts": [
                {"ch": 0, "type": "axis_readout_v3", "avg_maxlen": 16384},
                {"ch": 1, "type": "axis_readout_v3", "avg_maxlen": 16384},
            ],
            "tprocs": [{"type": "qick_processor", "dmem_size": 16384, "f_time": 250.0}],
            "model": asdict(self.model),
        }
        super().__init__(config)
        self._resonator_overrides: dict[str, Any] = {}

    def __repr__(self) -> str:
        return (
            f"SimulatedQickSoc(board={self.model.board!r}, seed={self.seed}, "
            f"simulator_version={SIMULATOR_VERSION!r})"
        )

    def describe(self) -> str:
        return json.dumps(dict(self), indent=2, sort_keys=True)

    def rng(self, label: str, payload: Any) -> np.random.Generator:
        return np.random.default_rng(_stable_seed(self.seed, label, payload))

    def us2cycles(
        self,
        microseconds: ArrayLike,
        *,
        gen_ch: int | None = None,
        ro_ch: int | None = None,
    ) -> int | NDArray[np.int64]:
        clock_mhz = self.model.readout_clock_mhz if ro_ch is not None else self.model.generator_clock_mhz
        cycles = np.rint(np.asarray(microseconds) * clock_mhz).astype(np.int64)
        return int(cycles) if cycles.ndim == 0 else cycles

    def cycles2us(
        self,
        cycles: ArrayLike,
        *,
        gen_ch: int | None = None,
        ro_ch: int | None = None,
    ) -> float | NDArray[np.float64]:
        clock_mhz = self.model.readout_clock_mhz if ro_ch is not None else self.model.generator_clock_mhz
        value = np.asarray(cycles, dtype=float) / clock_mhz
        return float(value) if value.ndim == 0 else value

    def reset_gens(self) -> None:
        """Match the hardware method; the simulator has no persistent DAC state."""

    def config_resonator(self, **kwargs: Any) -> dict[str, Any]:
        self._resonator_overrides.update(kwargs)
        return dict(self._resonator_overrides)

    def resonator_response(
        self,
        frequencies_mhz: ArrayLike,
        *,
        power: float = 0.65,
        prepared_state: str = "g",
        noise: float = 0.0,
        averages: int = 1,
    ) -> NDArray[np.complex128]:
        frequencies = np.asarray(frequencies_mhz, dtype=float)
        if prepared_state not in {"g", "e"}:
            raise ValueError("prepared_state must be 'g' or 'e'")
        if averages < 1:
            raise ValueError("averages must be positive")
        power = float(power)
        f0 = self.model.resonator_frequency_mhz
        if prepared_state == "e":
            f0 += self.model.dispersive_shift_mhz
        q_loaded = self.model.resonator_q_loaded / (1.0 + 0.38 * max(power, 0.0) ** 2)
        depth = np.clip(self.model.resonator_depth * (1.0 - 0.08 * max(power - 0.5, 0.0)), 0.1, 0.95)
        detuning = (frequencies - f0) / f0
        notch = 1.0 - depth / (1.0 + 2j * q_loaded * detuning)
        cable_phase = np.exp(-2j * np.pi * (frequencies - f0) * self.model.resonator_cable_delay_us)
        response = notch * cable_phase
        if noise:
            rng = self.rng(
                "resonator_response",
                {
                    "frequencies": frequencies,
                    "power": power,
                    "state": prepared_state,
                    "noise": noise,
                    "averages": averages,
                },
            )
            sigma = float(noise) / np.sqrt(2.0 * averages)
            response = response + sigma * (
                rng.normal(size=frequencies.shape) + 1j * rng.normal(size=frequencies.shape)
            )
        return response.astype(complex)

    def resonator_trace(
        self,
        frequency_mhz: float,
        *,
        pulse_length_us: float = 3.0,
        total_length_us: float = 6.0,
        sample_rate_mhz: float = 250.0,
        power: float = 0.65,
        noise: float = 0.003,
    ) -> Acquisition:
        if not 0 < pulse_length_us < total_length_us:
            raise ValueError("pulse length must be between zero and total length")
        points = max(4, int(round(total_length_us * sample_rate_mhz)))
        time_us = np.arange(points, dtype=float) / sample_rate_mhz
        f0 = self.model.resonator_frequency_mhz
        q_loaded = self.model.resonator_q_loaded / (1.0 + 0.38 * power**2)
        tau_us = q_loaded / (np.pi * f0)
        pole = 1.0 / tau_us + 2j * np.pi * (frequency_mhz - f0)
        steady_state = self.resonator_response([frequency_mhz], power=power)[0]
        during = steady_state * (1.0 - np.exp(-pole * time_us))
        off_index = int(np.searchsorted(time_us, pulse_length_us, side="left"))
        at_off = steady_state * (1.0 - np.exp(-pole * pulse_length_us))
        after = at_off * np.exp(-pole * np.maximum(time_us - pulse_length_us, 0.0))
        iq = np.where(time_us < pulse_length_us, during, after)
        if noise:
            rng = self.rng(
                "resonator_trace",
                {
                    "frequency": frequency_mhz,
                    "pulse_length": pulse_length_us,
                    "total_length": total_length_us,
                    "power": power,
                },
            )
            iq = iq + noise * (rng.normal(size=points) + 1j * rng.normal(size=points))
        return Acquisition(
            data=iq,
            axes={"time_us": time_us},
            metadata={
                "kind": "resonator_ring_up_down",
                "simulated": True,
                "simulator_version": SIMULATOR_VERSION,
                "frequency_mhz": float(frequency_mhz),
                "pulse_length_us": float(pulse_length_us),
                "tau_us": float(tau_us),
                "drive_off_index": off_index,
            },
        )

    def qubit_control_trace(
        self,
        sequence: Sequence[Mapping[str, str] | str],
        *,
        readout_length_us: float = 1.0,
        soft_avgs: int = 32,
        detuning_mhz: tuple[float, float] = (0.35, -0.22),
    ) -> Acquisition:
        state = simulate_gate_sequence(sequence)
        p_excited = qubit_excited_probabilities(state)
        points = max(8, int(round(readout_length_us * self.model.readout_clock_mhz)))
        time_us = np.arange(points, dtype=float) / self.model.readout_clock_mhz
        traces: list[NDArray[np.float64]] = []
        for qubit, population in enumerate(p_excited):
            ground_center = (-0.56 + 0.18j) * np.exp(1j * 0.42 * qubit)
            excited_center = (0.62 - 0.12j) * np.exp(1j * 0.42 * qubit)
            center = (1.0 - population) * ground_center + population * excited_center
            ring_up = 1.0 - np.exp(-time_us / (0.10 + 0.025 * qubit))
            phase = np.exp(2j * np.pi * detuning_mhz[qubit] * time_us)
            transient = 0.09 * np.exp(-time_us / 0.035) * np.exp(1j * (1.1 + 0.2 * qubit))
            complex_trace = center * ring_up * phase + transient
            rng = self.rng(
                "qubit_control_trace",
                {
                    "sequence": sequence,
                    "qubit": qubit,
                    "readout_length_us": readout_length_us,
                    "soft_avgs": soft_avgs,
                },
            )
            sigma = self.model.amplifier_noise / np.sqrt(max(soft_avgs, 1))
            complex_trace += sigma * (
                rng.normal(size=points) + 1j * 0.85 * rng.normal(size=points)
            )
            traces.append(np.stack([complex_trace.real, complex_trace.imag]))
        return Acquisition(
            data=traces,
            axes={"time_us": time_us},
            metadata={
                "kind": "averaged_qubit_control_readout",
                "simulated": True,
                "simulator_version": SIMULATOR_VERSION,
                "gate_sequence": _jsonable(sequence),
                "statevector_real": state.real.tolist(),
                "statevector_imag": state.imag.tolist(),
                "basis_populations": (np.abs(state) ** 2).tolist(),
                "qubit_excited_probabilities": list(p_excited),
                "soft_avgs": int(soft_avgs),
            },
        )

    def ramsey_experiment(
        self,
        delays_us: ArrayLike,
        *,
        qubit: int = 0,
        detuning_mhz: float = 0.38,
        shots: int = 1500,
    ) -> Acquisition:
        delays = np.asarray(delays_us, dtype=float)
        t2 = self.model.qubit_t2_us[qubit]
        expected = 0.5 * (1.0 + np.exp(-delays / t2) * np.cos(2 * np.pi * detuning_mhz * delays))
        expected = np.clip(expected, 0.0, 1.0)
        rng = self.rng(
            "ramsey",
            {"delays": delays, "qubit": qubit, "detuning": detuning_mhz, "shots": shots},
        )
        measured = rng.binomial(shots, expected) / shots
        return Acquisition(
            data={"expected_excited_probability": expected, "measured_excited_probability": measured},
            axes={"delay_us": delays},
            metadata={
                "kind": "ramsey",
                "simulated": True,
                "simulator_version": SIMULATOR_VERSION,
                "qubit": qubit,
                "detuning_mhz": float(detuning_mhz),
                "t2_us": float(t2),
                "shots": int(shots),
            },
        )

    def single_shot_readout(
        self,
        prepared_state: str,
        *,
        shots: int = 2000,
        frequency_mhz: float | None = None,
        pulse_gain: float = 0.72,
        readout_length_us: float = 2.4,
        delay_us: float = 0.0,
        qubit: int = 0,
    ) -> Acquisition:
        if prepared_state not in {"g", "e"}:
            raise ValueError("prepared_state must be 'g' or 'e'")
        if shots < 1 or readout_length_us <= 0 or pulse_gain <= 0:
            raise ValueError("shots, readout length, and pulse gain must be positive")
        if frequency_mhz is None:
            frequency_mhz = self.model.resonator_frequency_mhz + 0.5 * self.model.dispersive_shift_mhz
        payload = {
            "state": prepared_state,
            "shots": shots,
            "frequency": frequency_mhz,
            "pulse_gain": pulse_gain,
            "readout_length": readout_length_us,
            "delay": delay_us,
            "qubit": qubit,
        }
        rng = self.rng("single_shot", payload)
        ground_response = self.resonator_response([frequency_mhz], power=pulse_gain, prepared_state="g")[0]
        excited_response = self.resonator_response([frequency_mhz], power=pulse_gain, prepared_state="e")[0]
        ring_up = 1.0 - np.exp(-readout_length_us / 0.34)
        scale = 2.6 * pulse_gain * ring_up
        centers = np.array([scale * ground_response, scale * excited_response], dtype=complex)

        if prepared_state == "g":
            excited_probability = self.model.thermal_population
        else:
            effective_delay = max(delay_us, 0.0) + 0.45 * readout_length_us
            survival = np.exp(-effective_delay / self.model.qubit_t1_us[qubit])
            excited_probability = (1.0 - self.model.preparation_error) * survival
        is_excited = rng.random(shots) < excited_probability
        shot_centers = centers[is_excited.astype(int)]

        sigma = self.model.amplifier_noise / np.sqrt(max(readout_length_us * pulse_gain, 0.05))
        covariance = sigma**2 * np.array([[1.0, 0.28], [0.28, 0.78]])
        noise = rng.multivariate_normal([0.0, 0.0], covariance, size=shots)
        iq = np.column_stack([shot_centers.real, shot_centers.imag]) + noise
        quantization = 2.0 / (2**self.model.adc_bits)
        iq = np.round(iq / quantization) * quantization
        return Acquisition(
            data=iq,
            axes={"shot": np.arange(shots, dtype=float)},
            metadata={
                "kind": "single_shot_readout",
                "simulated": True,
                "simulator_version": SIMULATOR_VERSION,
                "prepared_state": prepared_state,
                "actual_excited_fraction": float(np.mean(is_excited)),
                "expected_excited_probability": float(excited_probability),
                "frequency_mhz": float(frequency_mhz),
                "pulse_gain": float(pulse_gain),
                "readout_length_us": float(readout_length_us),
                "delay_us": float(delay_us),
                "shots": int(shots),
            },
        )

    def t1_experiment(
        self,
        delays_us: ArrayLike,
        *,
        shots: int = 2500,
        qubit: int = 0,
        frequency_mhz: float | None = None,
        pulse_gain: float = 0.72,
        readout_length_us: float = 2.0,
    ) -> Acquisition:
        delays = np.asarray(delays_us, dtype=float)
        measured = np.empty_like(delays)
        expected = np.empty_like(delays)
        for index, delay in enumerate(delays):
            shots_result = self.single_shot_readout(
                "e",
                shots=shots,
                frequency_mhz=frequency_mhz,
                pulse_gain=pulse_gain,
                readout_length_us=readout_length_us,
                delay_us=float(delay),
                qubit=qubit,
            )
            expected[index] = shots_result.metadata["expected_excited_probability"]
            # Use the latent physical population plus projection noise.  The IQ
            # discriminator is calibrated separately in the notebook.
            rng = self.rng("t1_population", {"delay": float(delay), "shots": shots, "qubit": qubit})
            measured[index] = rng.binomial(shots, expected[index]) / shots
        return Acquisition(
            data={"expected_excited_probability": expected, "measured_excited_probability": measured},
            axes={"delay_us": delays},
            metadata={
                "kind": "t1_decay",
                "simulated": True,
                "simulator_version": SIMULATOR_VERSION,
                "qubit": qubit,
                "true_t1_us": float(self.model.qubit_t1_us[qubit]),
                "shots_per_point": int(shots),
            },
        )


class QubitControlProgram:
    """QICK-shaped wrapper for an averaged two-qubit control acquisition."""

    def __init__(self, soccfg: SimulatedQickSoc, cfg: Mapping[str, Any]):
        self.soccfg = soccfg
        self.cfg = dict(cfg)
        self.last_acquisition: Acquisition | None = None

    def acquire_decimated(
        self,
        soc: SimulatedQickSoc,
        *,
        load_pulses: bool = True,
        progress: bool = False,
        soft_avgs: int | None = None,
    ) -> list[NDArray[np.float64]]:
        del load_pulses, progress
        readout_length = self.cfg.get("readout_length_us")
        if readout_length is None and "readout_length" in self.cfg:
            readout_length = soc.cycles2us(self.cfg["readout_length"], ro_ch=0)
        self.last_acquisition = soc.qubit_control_trace(
            self.cfg.get("gate_seq", [{"Q1": "I", "Q2": "I"}]),
            readout_length_us=float(readout_length or 1.0),
            soft_avgs=int(soft_avgs or self.cfg.get("soft_avgs", 32)),
        )
        return self.last_acquisition.data


class ResonatorSweepProgram:
    """QICK-shaped wrapper for a one-dimensional resonator frequency sweep."""

    def __init__(self, soccfg: SimulatedQickSoc, cfg: Mapping[str, Any]):
        self.soccfg = soccfg
        self.cfg = dict(cfg)
        self.frequencies_mhz = np.linspace(
            float(self.cfg.get("start_mhz", 497.0)),
            float(self.cfg.get("stop_mhz", 503.0)),
            int(self.cfg.get("steps", 401)),
        )
        self.last_acquisition: Acquisition | None = None

    def get_pulse_param(self, name: str, parameter: str, *, as_array: bool = True) -> NDArray[np.float64]:
        del name
        if parameter != "freq" or not as_array:
            raise ValueError("the simulator exposes only the frequency sweep array")
        return self.frequencies_mhz.copy()

    def acquire(
        self,
        soc: SimulatedQickSoc,
        *,
        soft_avgs: int = 1,
        progress: bool = False,
    ) -> list[NDArray[np.float64]]:
        del progress
        response = soc.resonator_response(
            self.frequencies_mhz,
            power=float(self.cfg.get("pulse_gain", 0.65)),
            prepared_state=str(self.cfg.get("prepared_state", "g")),
            noise=float(self.cfg.get("noise", 0.012)),
            averages=int(soft_avgs),
        )
        iq = np.column_stack([response.real, response.imag])
        self.last_acquisition = Acquisition(
            data=iq,
            axes={"frequency_mhz": self.frequencies_mhz},
            metadata={
                "kind": "resonator_frequency_sweep",
                "simulated": True,
                "simulator_version": SIMULATOR_VERSION,
                "pulse_gain": float(self.cfg.get("pulse_gain", 0.65)),
                "soft_avgs": int(soft_avgs),
                "steps": int(self.frequencies_mhz.size),
            },
        )
        return [iq]


class SingleShotReadoutProgram:
    """QICK-shaped wrapper for raw or thresholded single-shot acquisitions."""

    def __init__(self, soccfg: SimulatedQickSoc, cfg: Mapping[str, Any]):
        self.soccfg = soccfg
        self.cfg = dict(cfg)
        self.last_acquisition: Acquisition | None = None

    def acquire(
        self,
        soc: SimulatedQickSoc,
        *,
        threshold: float | None = None,
        angle: float = 0.0,
        soft_avgs: int = 1,
        progress: bool = False,
    ) -> list[NDArray[np.float64]]:
        del soft_avgs, progress
        self.last_acquisition = soc.single_shot_readout(
            str(self.cfg.get("prepared_state", "g")),
            shots=int(self.cfg.get("reps", self.cfg.get("shots", 2000))),
            frequency_mhz=self.cfg.get("frequency_mhz"),
            pulse_gain=float(self.cfg.get("pulse_gain", 0.72)),
            readout_length_us=float(self.cfg.get("readout_length_us", 2.4)),
            delay_us=float(self.cfg.get("delay_us", 0.0)),
            qubit=int(self.cfg.get("qubit", 0)),
        )
        iq = np.asarray(self.last_acquisition.data)
        if threshold is None:
            return [iq]
        rotated = iq[:, 0] * np.cos(angle) - iq[:, 1] * np.sin(angle)
        return [(rotated >= threshold).astype(float)]


def optimal_iq_discriminator(ground_iq: ArrayLike, excited_iq: ArrayLike) -> dict[str, Any]:
    """Calibrate a linear IQ discriminator from labelled calibration shots."""

    ground = np.asarray(ground_iq, dtype=float)
    excited = np.asarray(excited_iq, dtype=float)
    if ground.ndim != 2 or excited.ndim != 2 or ground.shape[1] != 2 or excited.shape[1] != 2:
        raise ValueError("ground_iq and excited_iq must have shape (shots, 2)")
    ground_center = ground.mean(axis=0)
    excited_center = excited.mean(axis=0)
    direction = excited_center - ground_center
    if np.allclose(direction, 0):
        raise ValueError("ground and excited calibration centers overlap")
    angle = float(np.arctan2(direction[1], direction[0]))
    ground_projected = ground[:, 0] * np.cos(angle) + ground[:, 1] * np.sin(angle)
    excited_projected = excited[:, 0] * np.cos(angle) + excited[:, 1] * np.sin(angle)
    threshold = float(0.5 * (ground_projected.mean() + excited_projected.mean()))
    ground_correct = float(np.mean(ground_projected < threshold))
    excited_correct = float(np.mean(excited_projected >= threshold))
    confusion = np.array(
        [[ground_correct, 1.0 - ground_correct], [1.0 - excited_correct, excited_correct]],
        dtype=float,
    )
    return {
        "angle_rad": angle,
        "threshold": threshold,
        "fidelity": 0.5 * (ground_correct + excited_correct),
        "confusion_matrix": confusion,
        "ground_projected": ground_projected,
        "excited_projected": excited_projected,
        "ground_center": ground_center,
        "excited_center": excited_center,
    }


def estimate_resonator(frequencies_mhz: ArrayLike, iq: ArrayLike) -> dict[str, float]:
    """Fit the magnitude of the simulated notch response."""

    from scipy.optimize import curve_fit

    frequencies = np.asarray(frequencies_mhz, dtype=float)
    response = np.asarray(iq)
    if response.ndim == 2 and response.shape[1] == 2:
        response = response[:, 0] + 1j * response[:, 1]
    magnitude = np.abs(response)

    def model(freq: NDArray[np.float64], f0: float, q_loaded: float, depth: float, scale: float) -> NDArray[np.float64]:
        notch = 1.0 - depth / (1.0 + 2j * q_loaded * (freq - f0) / f0)
        return scale * np.abs(notch)

    f0_guess = float(frequencies[np.argmin(magnitude)])
    scale_guess = float(np.median(np.r_[magnitude[:20], magnitude[-20:]]))
    depth_guess = float(np.clip(1.0 - magnitude.min() / scale_guess, 0.05, 0.95))
    parameters, _ = curve_fit(
        model,
        frequencies,
        magnitude,
        p0=[f0_guess, 600.0, depth_guess, scale_guess],
        bounds=(
            [frequencies.min(), 50.0, 0.01, 0.2],
            [frequencies.max(), 50000.0, 0.99, 2.0],
        ),
        maxfev=20000,
    )
    f0, q_loaded, depth, scale = map(float, parameters)
    return {
        "resonance_mhz": f0,
        "q_loaded": q_loaded,
        "linewidth_mhz": f0 / q_loaded,
        "depth": depth,
        "scale": scale,
    }


def fit_t1(delays_us: ArrayLike, excited_probability: ArrayLike) -> dict[str, float]:
    """Fit ``offset + amplitude * exp(-delay / T1)`` to population data."""

    from scipy.optimize import curve_fit

    delays = np.asarray(delays_us, dtype=float)
    probability = np.asarray(excited_probability, dtype=float)

    def model(delay: NDArray[np.float64], offset: float, amplitude: float, t1_us: float) -> NDArray[np.float64]:
        return offset + amplitude * np.exp(-delay / t1_us)

    parameters, covariance = curve_fit(
        model,
        delays,
        probability,
        p0=[max(0.0, float(probability[-1])), max(0.1, float(probability[0] - probability[-1])), 15.0],
        bounds=([0.0, 0.0, 0.1], [0.3, 1.2, 200.0]),
        maxfev=20000,
    )
    errors = np.sqrt(np.diag(covariance))
    return {
        "offset": float(parameters[0]),
        "amplitude": float(parameters[1]),
        "t1_us": float(parameters[2]),
        "t1_stderr_us": float(errors[2]),
    }


def fidelity_map(
    soc: SimulatedQickSoc,
    frequencies_mhz: Iterable[float],
    gains: Iterable[float],
    *,
    shots: int = 700,
    readout_length_us: float = 2.0,
) -> NDArray[np.float64]:
    """Evaluate readout fidelity over frequency and pulse-gain settings."""

    frequencies = np.asarray(list(frequencies_mhz), dtype=float)
    gain_values = np.asarray(list(gains), dtype=float)
    result = np.empty((gain_values.size, frequencies.size), dtype=float)
    for row, gain in enumerate(gain_values):
        for column, frequency in enumerate(frequencies):
            ground = soc.single_shot_readout(
                "g",
                shots=shots,
                frequency_mhz=float(frequency),
                pulse_gain=float(gain),
                readout_length_us=readout_length_us,
            ).data
            excited = soc.single_shot_readout(
                "e",
                shots=shots,
                frequency_mhz=float(frequency),
                pulse_gain=float(gain),
                readout_length_us=readout_length_us,
            ).data
            result[row, column] = optimal_iq_discriminator(ground, excited)["fidelity"]
    return result


__all__ = [
    "Acquisition",
    "DeviceModel",
    "QubitControlProgram",
    "ResonatorSweepProgram",
    "SIMULATOR_VERSION",
    "SimulatedQickSoc",
    "SingleShotReadoutProgram",
    "estimate_resonator",
    "fidelity_map",
    "fit_t1",
    "gate_matrix",
    "gaussian_pulse",
    "optimal_iq_discriminator",
    "qubit_excited_probabilities",
    "simulate_gate_sequence",
]

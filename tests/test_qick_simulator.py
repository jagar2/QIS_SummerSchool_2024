from __future__ import annotations

from pathlib import Path
import sys
import unittest

import numpy as np


ROOT = Path(__file__).resolve().parents[1]
SIMULATION_DIR = ROOT / "4x2" / "simulation"
if str(SIMULATION_DIR) not in sys.path:
    sys.path.insert(0, str(SIMULATION_DIR))

from qick_simulator import (  # noqa: E402
    SimulatedQickSoc,
    estimate_resonator,
    fit_t1,
    optimal_iq_discriminator,
    qubit_excited_probabilities,
    simulate_gate_sequence,
)


class QickSimulatorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.soc = SimulatedQickSoc(seed=2024)

    def test_timing_conversions_match_channel_clocks(self) -> None:
        self.assertEqual(self.soc.us2cycles(1.0, gen_ch=0), 500)
        self.assertEqual(self.soc.us2cycles(1.0, ro_ch=0), 250)
        self.assertAlmostEqual(self.soc.cycles2us(125, ro_ch=0), 0.5)

    def test_gate_sequence_applies_expected_two_qubit_population(self) -> None:
        state = simulate_gate_sequence([{"Q1": "X"}, {"Q2": "X/2"}])
        q1, q2 = qubit_excited_probabilities(state)
        self.assertAlmostEqual(q1, 1.0, places=12)
        self.assertAlmostEqual(q2, 0.5, places=12)
        self.assertAlmostEqual(float(np.sum(np.abs(state) ** 2)), 1.0, places=12)

    def test_random_acquisitions_are_deterministic_for_same_inputs(self) -> None:
        first = self.soc.single_shot_readout("e", shots=500).data
        second = self.soc.single_shot_readout("e", shots=500).data
        np.testing.assert_array_equal(first, second)

    def test_resonator_fit_recovers_model_parameters(self) -> None:
        frequencies = np.linspace(497.5, 502.5, 801)
        response = self.soc.resonator_response(
            frequencies,
            power=0.55,
            noise=0.012,
            averages=16,
        )
        fit = estimate_resonator(frequencies, response)
        expected_q = self.soc.model.resonator_q_loaded / (1.0 + 0.38 * 0.55**2)
        self.assertAlmostEqual(fit["resonance_mhz"], 500.0, delta=0.01)
        self.assertAlmostEqual(fit["q_loaded"], expected_q, delta=15.0)

    def test_single_shot_discriminator_has_realistic_high_fidelity(self) -> None:
        ground = self.soc.single_shot_readout("g", shots=4000).data
        excited = self.soc.single_shot_readout("e", shots=4000).data
        calibration = optimal_iq_discriminator(ground, excited)
        self.assertGreater(calibration["fidelity"], 0.90)
        self.assertLess(calibration["fidelity"], 0.99)
        self.assertEqual(calibration["confusion_matrix"].shape, (2, 2))

    def test_t1_fit_recovers_injected_lifetime(self) -> None:
        delays = np.linspace(0.0, 60.0, 31)
        acquisition = self.soc.t1_experiment(delays, shots=3000)
        fit = fit_t1(delays, acquisition.data["measured_excited_probability"])
        self.assertAlmostEqual(fit["t1_us"], self.soc.model.qubit_t1_us[0], delta=1.0)


if __name__ == "__main__":
    unittest.main()

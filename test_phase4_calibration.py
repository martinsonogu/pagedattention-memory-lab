import unittest
from pathlib import Path

import numpy as np

from phase4_calibrate import grid
from phase4_pilot import COMPUTE, MS_PER_TICK


class CalibrationTests(unittest.TestCase):
    def test_grid_fit_matches_pilot(self):
        rows = np.loadtxt(Path(__file__).with_name("phase4_calibration_grid.csv"),
                          delimiter=",", skiprows=1)
        batches = list(grid())
        self.assertEqual(len(set(batches)), 1600)
        np.testing.assert_array_equal(rows[:, :3], batches)
        self.assertEqual(tuple(rows[:, :3].max(axis=0)), (256, 4096, 500000))
        x = np.column_stack((np.ones(len(rows)), rows[:, :3]))
        y = rows[:, 3]
        self.assertTrue(np.all(y > 0))
        beta, _, rank, _ = np.linalg.lstsq(x, y, rcond=None)
        self.assertEqual(rank, 4)
        cost = COMPUTE["linear"]
        self.assertIsNone(COMPUTE["unit"])
        self.assertEqual(cost.base, round(beta[0] / MS_PER_TICK))
        for name, slope in zip(("decode", "prefill", "context"), beta[1:]):
            den = getattr(cost, name + "_den")
            self.assertEqual(getattr(cost, name + "_num"), round(slope / MS_PER_TICK * den))
        deployed = np.array([cost.duration(*b) for b in batches]) * MS_PER_TICK
        self.assertLess(max(abs(deployed - x @ beta)), 4 * MS_PER_TICK)

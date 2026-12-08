"""Synthetic fixtures for arithmetic, pairing and missing counter handling."""

import copy
import json
from pathlib import Path
import tempfile
import unittest

from analysis.metrics import read_metrics, speedup


class MetricTests(unittest.TestCase):
    def setUp(self):
        self.baseline = {
            "trace_id": "synthetic-test", "sha256": "f" * 64, "source": "synthetic",
            "window": "fixture", "context_tokens": 512, "complete_measured_tokens": "",
            "warmup_instructions": 100, "requested_warmup_instructions": 100,
            "measured_instructions": 1000, "requested_measured_instructions": 1000,
            "simulator_commit": "fixture", "simulator_patch_sha256": "fixture",
            "compiler": "fixture", "cache_level": "LLC",
            "variant": "baseline", "cycles": 1200,
        }
        self.off = dict(self.baseline, variant="off", cycles=1000)
        self.roi = {
            "cores": [{"instructions": 1000, "cycles": 1200}],
            "LLC": {"LOAD": {"hit": [80], "miss": [20]}, "RFO": {"hit": [3], "miss": [2]},
                    "PREFETCH": {"hit": [200], "miss": [30]}},
        }

    def test_expected_speedup(self):
        self.assertAlmostEqual(speedup(self.baseline, self.off), 1.2)

    def test_different_trace_or_actual_window_is_rejected(self):
        for key, value in (("trace_id", "other"), ("warmup_instructions", 101), ("measured_instructions", 1001)):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, key):
                speedup(self.baseline, dict(self.off, **{key: value}))

    def test_zero_cycles_is_rejected(self):
        with self.assertRaises(ValueError):
            speedup(self.baseline, dict(self.off, cycles=0))

    def test_roi_selection_and_missing_counter(self):
        with tempfile.TemporaryDirectory() as folder:
            stats, log = (Path(folder) / name for name in ("stats.json", "stdout.log"))
            log.write_text("Warmup complete CPU 0 instructions: 100 cycles: 200 \n"
                           "Simulation complete CPU 0 instructions: 1000 cycles: 1200 \n")
            for missing in (False, True):
                roi = copy.deepcopy(self.roi)
                if missing:
                    del roi["LLC"]["RFO"]["miss"]
                stats.write_text(json.dumps([{"name": "Warmup", "roi": {}},
                                             {"name": "Simulation", "roi": roi, "sim": {}}]))
                result = read_metrics(stats, log)
                self.assertEqual(result["cycles"], 1200)
                self.assertEqual(result["demand_misses"], None if missing else 22)
                self.assertEqual(result["demand_accesses"], None if missing else 105)

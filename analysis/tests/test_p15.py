"""Check the two analysis rules specific to the bounded P15 study."""

import unittest

from analysis.p15 import bootstrap
from analysis.roofline import arithmetic


class StudyTests(unittest.TestCase):
    def test_bootstrap_keeps_correlated_prompt_samples_together(self):
        groups = {"p01": [2.0, 0.5], "p02": [4.0, 0.25]}
        self.assertEqual(bootstrap(groups, draws=100), (1.0, 1.0, 1.0))

    def test_vector_lane_counts_and_fma(self):
        self.assertEqual(arithmetic("vfmadd231ps", "ymm0,ymm1,ymm2"), (16, 0))
        self.assertEqual(arithmetic("vfmadd231ss", "xmm0,xmm1,xmm2"), (2, 0))
        self.assertEqual(arithmetic("vpmaddubsw", "ymm0,ymm1,ymm2"), (0, 48))
        self.assertEqual(arithmetic("mov", "rdi,rax"), (0, 0))

"""Unit and integration tests for Shreya's M4 analysis module using synthetic fixtures."""

import csv
import json
from pathlib import Path
import tempfile
import unittest

from analysis.m4_contrib.llc_study import run_llc_study
from analysis.m4_contrib.metrics import (
    compute_ipc,
    compute_llc_capacity_speedup,
    compute_miss_rate,
    compute_mpki,
    compute_paired_speedup,
)
from analysis.m4_contrib.parser import parse_champsim_outputs
from analysis.m4_contrib.pipeline import run_pipeline
from configs.m4_llc_capacity.prepare import validate_llc_capacity_pair
from experiments.records import sha256


def _synthetic_config(variant):
    return {
        "executable_name": f"1C.fullBW.{variant}",
        "block_size": 64,
        "L1D": {"prefetcher": "berti" if variant in ("baseline", "llc-large") else "no", "virtual_prefetch": True},
        "L2C": {"prefetcher": "pythia" if variant in ("baseline", "llc-large") else "no"},
        "LLC": {
            "sets": 8192 if variant == "llc-large" else 4096,
            "ways": 12,
            "prefetcher": "no",
        },
    }


def _write_synthetic_attempt(
    raw_root,
    run_id,
    attempt_name,
    *,
    trace_id="synthetic-trace-p01",
    trace_sha="a" * 64,
    context_tokens="512",
    variant="baseline",
    warmup=100,
    measured=1000,
    cycles=1200,
    llc_load_hit=80,
    llc_load_miss=20,
    llc_rfo_hit=3,
    llc_rfo_miss=2,
    status="complete",
    omit_sim_line=False,
    omit_rfo_miss=False,
):
    attempt_dir = Path(raw_root) / run_id / attempt_name
    attempt_dir.mkdir(parents=True, exist_ok=True)

    config_path = attempt_dir / "config.json"
    stats_path = attempt_dir / "stats.json"
    stdout_path = attempt_dir / "stdout.log"
    run_path = attempt_dir / "run.json"

    config_path.write_text(json.dumps(_synthetic_config(variant), indent=2), encoding="utf-8")

    llc_block = {
        "LOAD": {"hit": [llc_load_hit], "miss": [llc_load_miss], "mshr_merge": [0]},
        "RFO": {"hit": [llc_rfo_hit], "miss": [llc_rfo_miss], "mshr_merge": [0]},
        "PREFETCH": {"hit": [200], "miss": [30], "mshr_merge": [0]},
    }
    if omit_rfo_miss:
        del llc_block["RFO"]["miss"]

    stats_payload = [
        {"name": "Warmup", "roi": {"cores": [{"instructions": warmup, "cycles": 200}]}},
        {
            "name": "Simulation",
            "roi": {
                "cores": [{"instructions": measured, "cycles": cycles}],
                "LLC": llc_block,
            },
        },
    ]
    stats_path.write_text(json.dumps(stats_payload), encoding="utf-8")

    lines = [f"Warmup complete CPU 0 instructions: {warmup} cycles: 200 cumulative IPC: 0.5"]
    if not omit_sim_line:
        lines.append(
            f"Simulation complete CPU 0 instructions: {measured} cycles: {cycles} cumulative IPC: {measured / cycles:.4f}"
        )
    stdout_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    run_record = {
        "run_id": run_id,
        "trace_id": trace_id,
        "sha256": trace_sha,
        "source": "real_decode",
        "model_id": "synthetic-fixture-model",
        "prompt_id": "synthetic-p01",
        "context_tokens": context_tokens,
        "window": "synthetic-fixture-window",
        "complete_measured_tokens": "",
        "variant": variant,
        "simulator_commit": "fixture-commit",
        "simulator_patch_sha256": "fixture-patch",
        "compiler": "fixture-gcc",
        "cache_level": "LLC",
        "requested_warmup_instructions": 100,
        "requested_measured_instructions": 1000,
        "warmup_instructions": warmup,
        "measured_instructions": measured,
        "cycles": cycles,
        "status": status,
        "exit_code": 0 if status == "complete" else 1,
        "config_sha256": sha256(config_path),
        "stats_sha256": sha256(stats_path),
        "stdout_sha256": sha256(stdout_path),
    }
    run_path.write_text(json.dumps(run_record, indent=2), encoding="utf-8")
    return attempt_dir


class M4AnalysisTests(unittest.TestCase):
    def setUp(self):
        self.baseline = {
            "trace_id": "synthetic-short-p01",
            "sha256": "f" * 64,
            "source": "real_decode",
            "window": "synthetic-fixture",
            "context_tokens": "512",
            "complete_measured_tokens": "",
            "warmup_instructions": 100,
            "measured_instructions": 1000,
            "requested_warmup_instructions": 100,
            "requested_measured_instructions": 1000,
            "simulator_commit": "fixture",
            "simulator_patch_sha256": "fixture",
            "compiler": "fixture",
            "cache_level": "LLC",
            "variant": "baseline",
            "cycles": 1200,
        }
        self.off = dict(self.baseline, variant="off", cycles=1000)

    def test_synthetic_speedup_and_core_metrics(self):
        # Synthetic fixture: baseline = 1,200 cycles, off = 1,000 cycles -> 1.20x speedup
        self.assertAlmostEqual(compute_paired_speedup(self.baseline, self.off), 1.20)
        ipc = compute_ipc(1000, 1200)
        miss_rate = compute_miss_rate(22, 105)
        mpki = compute_mpki(22, 1000)
        assert ipc is not None
        assert miss_rate is not None
        assert mpki is not None
        self.assertAlmostEqual(ipc, 1000 / 1200)
        self.assertAlmostEqual(miss_rate, 22 / 105)
        self.assertAlmostEqual(mpki, 22.0)

    def test_rejects_different_trace_hash_and_instruction_counts(self):
        with self.assertRaisesRegex(ValueError, "sha256"):
            compute_paired_speedup(self.baseline, dict(self.off, sha256="e" * 64))

        for key, bad_val in (("warmup_instructions", 105), ("measured_instructions", 999)):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, key):
                compute_paired_speedup(self.baseline, dict(self.off, **{key: bad_val}))

    def test_zero_denominators_handled_safely(self):
        self.assertIsNone(compute_ipc(1000, 0))
        self.assertIsNone(compute_ipc(0, 1000))
        self.assertIsNone(compute_miss_rate(0, 0))
        self.assertIsNone(compute_mpki(10, 0))
        with self.assertRaises(ValueError):
            compute_paired_speedup(self.baseline, dict(self.off, cycles=0))

    def test_missing_counters_and_zero_demand_accesses_in_logs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            missing_dir = _write_synthetic_attempt(
                root, "short-baseline-p01", "attempt-001", omit_rfo_miss=True
            )
            parsed_missing = parse_champsim_outputs(
                missing_dir / "stats.json", missing_dir / "stdout.log"
            )
            self.assertEqual(parsed_missing["cycles"], 1200)
            self.assertIsNone(parsed_missing["demand_accesses"])
            self.assertIsNone(parsed_missing["demand_misses"])
            self.assertIn("unavailable LLC LOAD/RFO counter", parsed_missing["counter_note"])

            zero_dir = _write_synthetic_attempt(
                root,
                "short-off-p01",
                "attempt-001",
                variant="off",
                llc_load_hit=0,
                llc_load_miss=0,
                llc_rfo_hit=0,
                llc_rfo_miss=0,
            )
            parsed_zero = parse_champsim_outputs(zero_dir / "stats.json", zero_dir / "stdout.log")
            self.assertEqual(parsed_zero["demand_accesses"], 0)
            self.assertEqual(parsed_zero["demand_misses"], 0)
            self.assertEqual(parsed_zero["counter_note"], "zero LLC demand accesses")

    def test_incomplete_logs_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bad_log = _write_synthetic_attempt(
                root, "short-baseline-p01", "attempt-001", omit_sim_line=True
            )
            with self.assertRaisesRegex(ValueError, "incomplete stdout.log"):
                parse_champsim_outputs(bad_log / "stats.json", bad_log / "stdout.log")

    def test_pipeline_detects_duplicates_incomplete_and_generates_csv_and_plots(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            raw_dir = workspace / "raw"
            out_dir = workspace / "out"
            plots_dir = workspace / "plots"
            manifest_path = workspace / "manifest.csv"

            short_sha = "1" * 64
            long_sha = "2" * 64
            manifest_path.write_text(
                "trace_id,source,sha256,path,retrieval,workload_id,model_id,prompt_id,context_tokens,"
                "window,trace_instructions,warmup_instructions,measured_instructions,complete_measured_tokens,region_labels\n"
                f"short-decode-p01,real_decode,{short_sha},x,y,short-p01,m,p,512,synthetic-fixture-window,1100,100,1000,,unavailable\n"
                f"long-decode-p01,real_decode,{long_sha},x,y,long-p01,m,p,2048,synthetic-fixture-window,1100,100,1000,,unavailable\n",
                encoding="utf-8",
            )

            # Incomplete attempt-001 + valid attempt-002 + duplicate valid attempt-003
            _write_synthetic_attempt(
                raw_dir, "short-baseline-p01", "attempt-001",
                trace_id="short-decode-p01", trace_sha=short_sha, status="failed",
            )
            _write_synthetic_attempt(
                raw_dir, "short-baseline-p01", "attempt-002",
                trace_id="short-decode-p01", trace_sha=short_sha, cycles=1200,
            )
            _write_synthetic_attempt(
                raw_dir, "short-baseline-p01", "attempt-003",
                trace_id="short-decode-p01", trace_sha=short_sha, cycles=1200,
            )
            _write_synthetic_attempt(
                raw_dir, "short-off-p01", "attempt-001",
                trace_id="short-decode-p01", trace_sha=short_sha, variant="off", cycles=1000,
            )
            # Long trace: mismatched sha256 between baseline and off
            _write_synthetic_attempt(
                raw_dir, "long-baseline-p01", "attempt-001",
                trace_id="long-decode-p01", trace_sha=long_sha, context_tokens="2048", cycles=1500,
            )
            _write_synthetic_attempt(
                raw_dir, "long-off-p01", "attempt-001",
                trace_id="long-decode-p01", trace_sha="3" * 64, context_tokens="2048", variant="off", cycles=1600,
            )

            result = run_pipeline(
                raw_dir=raw_dir,
                manifest_path=manifest_path,
                output_dir=out_dir,
                plots_dir=plots_dir,
                run_ids=(
                    "short-baseline-p01",
                    "short-baseline-p01",  # duplicate run ID in list
                    "short-off-p01",
                    "long-baseline-p01",
                    "long-off-p01",
                ),
            )

            # short pair matches (1.20x), long-off-p01 fails manifest sha256 check
            self.assertEqual(len(result["pairs"]), 1)
            self.assertAlmostEqual(result["pairs"][0]["off_speedup"], 1.20)
            issues_text = "\n".join(result["issues"])
            self.assertIn("duplicate run ID", issues_text)
            self.assertIn("duplicate valid attempts", issues_text)
            self.assertIn("disagrees with manifest", issues_text)

            with (out_dir / "pairs.csv").open("r", encoding="utf-8") as stream:
                pair_rows = list(csv.DictReader(stream))
            self.assertEqual(len(pair_rows), 1)
            self.assertAlmostEqual(float(pair_rows[0]["off_speedup"]), 1.20)

            self.assertTrue((plots_dir / "context_vs_llc_mpki.png").exists())
            self.assertTrue((plots_dir / "prefetch_speedup.png").exists())

    def test_llc_capacity_validation_and_study_pipeline(self):
        base_cfg = _synthetic_config("baseline")
        large_cfg = _synthetic_config("llc-large")
        self.assertTrue(validate_llc_capacity_pair(base_cfg, large_cfg))

        bad_large = json.loads(json.dumps(large_cfg))
        bad_large["L1D"]["prefetcher"] = "no"
        with self.assertRaisesRegex(ValueError, "beyond LLC sets"):
            validate_llc_capacity_pair(base_cfg, bad_large)

        large_row = dict(self.baseline, variant="llc-large", cycles=1000)
        self.assertAlmostEqual(
            compute_llc_capacity_speedup(self.baseline, large_row, base_cfg, large_cfg),
            1.20,
        )

        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            raw_dir = workspace / "raw"
            out_dir = workspace / "out"
            plots_dir = workspace / "plots"
            manifest_path = workspace / "manifest.csv"

            trace_sha = "7" * 64
            manifest_path.write_text(
                "trace_id,source,sha256,path,retrieval,workload_id,model_id,prompt_id,context_tokens,"
                "window,trace_instructions,warmup_instructions,measured_instructions,complete_measured_tokens,region_labels\n"
                f"syn-p01,real_decode,{trace_sha},x,y,short-p01,m,p,512,synthetic-fixture-window,1100,100,1000,,unavailable\n",
                encoding="utf-8",
            )
            _write_synthetic_attempt(
                raw_dir, "syn-p01-baseline", "attempt-001",
                trace_id="syn-p01", trace_sha=trace_sha, variant="baseline", cycles=1200,
            )
            _write_synthetic_attempt(
                raw_dir, "syn-p01-llc-large", "attempt-001",
                trace_id="syn-p01", trace_sha=trace_sha, variant="llc-large", cycles=1000,
            )

            res = run_llc_study(
                raw_dir=raw_dir,
                manifest_path=manifest_path,
                output_dir=out_dir,
                plots_dir=plots_dir,
                run_ids=("syn-p01-baseline", "syn-p01-llc-large"),
            )
            self.assertEqual(len(res["pairs"]), 1)
            self.assertAlmostEqual(res["pairs"][0]["llc_large_speedup"], 1.20)
            self.assertTrue((plots_dir / "llc_capacity_comparison.png").exists())

    def test_empty_dataset_and_incomplete_pair_handled_safely(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            raw_dir = workspace / "raw"
            raw_dir.mkdir()
            out_dir = workspace / "out"
            plots_dir = workspace / "plots"

            empty_res = run_pipeline(
                raw_dir=raw_dir,
                manifest_path=workspace / "missing_manifest.csv",
                output_dir=out_dir,
                plots_dir=plots_dir,
            )
            self.assertEqual(len(empty_res["verified_runs"]), 0)
            self.assertEqual(len(empty_res["pairs"]), 0)
            self.assertIsNone(empty_res["mpki_plot"])
            self.assertIsNone(empty_res["speedup_plot"])
            self.assertTrue(empty_res["summary_csv"].exists())
            self.assertTrue(empty_res["pairs_csv"].exists())
            self.assertGreaterEqual(len(empty_res["issues"]), 4)

            # Single-sided incomplete pair: baseline exists without off
            _write_synthetic_attempt(raw_dir, "short-baseline-p01", "attempt-001", variant="baseline")
            one_sided = run_pipeline(
                raw_dir=raw_dir,
                manifest_path=workspace / "missing_manifest.csv",
                output_dir=out_dir,
                plots_dir=plots_dir,
                run_ids=("short-baseline-p01", "short-off-p01"),
            )
            self.assertEqual(len(one_sided["verified_runs"]), 1)
            self.assertEqual(len(one_sided["pairs"]), 0)
            self.assertIsNone(one_sided["speedup_plot"])
            self.assertTrue(any("cannot pair" in msg for msg in one_sided["issues"]))

    def test_malformed_logs_and_invalid_counter_values_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            raw_dir = workspace / "raw"
            out_dir = workspace / "out"
            plots_dir = workspace / "plots"

            bad_json_dir = _write_synthetic_attempt(raw_dir, "short-baseline-p01", "attempt-001")
            (bad_json_dir / "stats.json").write_text("{not valid json", encoding="utf-8")

            invalid_counter_dir = _write_synthetic_attempt(raw_dir, "short-off-p01", "attempt-001", variant="off")
            stats = json.loads((invalid_counter_dir / "stats.json").read_text(encoding="utf-8"))
            stats[1]["roi"]["LLC"]["LOAD"]["hit"] = ["bad_str"]
            (invalid_counter_dir / "stats.json").write_text(json.dumps(stats), encoding="utf-8")

            res = run_pipeline(
                raw_dir=raw_dir,
                manifest_path=workspace / "missing_manifest.csv",
                output_dir=out_dir,
                plots_dir=plots_dir,
                run_ids=("short-baseline-p01", "short-off-p01"),
                verify_checksums=False,
            )
            self.assertEqual(len(res["verified_runs"]), 1)  # short-off-p01 has cycles, missing LLC counter
            self.assertIsNone(res["verified_runs"][0]["demand_accesses"])
            self.assertIsNone(res["verified_runs"][0]["demand_mpki"])
            self.assertIsNone(res["mpki_plot"])
            issues_text = "\n".join(res["issues"])
            self.assertIn("short-baseline-p01", issues_text)
            self.assertIn("unavailable LLC LOAD/RFO counter", issues_text)


if __name__ == "__main__":
    unittest.main()

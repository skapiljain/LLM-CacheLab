"""Tests for the unified live M4 Performance Analysis Dashboard backend."""

from io import BytesIO
import json
from pathlib import Path
import tempfile
import time
import unittest

from analysis.m4_contrib.pdf_report import build_pdf_report_bytes
from analysis.dashboard_server import (
    JobManager,
    build_job_command,
    compute_data_fingerprint,
    discover_dataset_dirs,
    load_dashboard_payload,
    make_handler,
    parse_stdout_checkpoints,
)


def _invoke_handler(handler_cls, method, path):
    """Execute one HTTP request directly against DashboardHandler without opening a TCP socket."""
    raw_request = f"{method} {path} HTTP/1.1\r\nHost: localhost\r\nContent-Length: 0\r\n\r\n".encode("ascii")

    class _FakeSocket:
        def __init__(self, data):
            self._rfile = BytesIO(data)
            self._wfile = BytesIO()

        def makefile(self, mode, *args, **kwargs):
            return self._rfile if "r" in mode else self._wfile

        def sendall(self, data):
            self._wfile.write(data)

        def close(self):
            pass

    sock = _FakeSocket(raw_request)
    handler_cls(sock, ("127.0.0.1", 0), None)
    raw_response = sock._wfile.getvalue()
    head, _, body = raw_response.partition(b"\r\n\r\n")
    status_line = head.decode("latin1").splitlines()[0]
    status_code = int(status_line.split()[1])
    headers = {}
    for line in head.decode("latin1").splitlines()[1:]:
        if ":" in line:
            k, v = line.split(":", 1)
            headers[k.strip().lower()] = v.strip()
    return status_code, headers, body


class DashboardBackendTests(unittest.TestCase):
    def test_loads_and_deduplicates_all_real_m4_experiments(self):
        payload = load_dashboard_payload(Path("."))
        datasets = payload["datasets"]

        self.assertIn("m4_analysis", datasets)
        self.assertIn("extension_1024", datasets)
        self.assertIn("p15_prefetch", datasets)
        self.assertIn("m4_llc_study", datasets)

        # Unique deduplicated counts: 51 unique verified runs, 18 prefetch pairs, 15 LLC pairs
        self.assertEqual(payload["total_verified_runs"], 51)
        self.assertEqual(len(payload["unique_prefetch_pairs"]), 18)
        self.assertEqual(len(payload["unique_llc_pairs"]), 15)
        self.assertEqual(payload["total_rejected_attempts"], 2)
        self.assertEqual(payload["available_filters"]["contexts"], [512, 1024, 2048])
        self.assertIn("Prefetch On (Berti L1D + Pythia L2C)", payload["available_filters"]["prefetchers"])
        self.assertIn("Prefetch Off (Disabled)", payload["available_filters"]["prefetchers"])
        first_pair = payload["unique_prefetch_pairs"][0]
        self.assertAlmostEqual(first_pair["mpki_change"], first_pair["baseline_mpki"] - first_pair["off_mpki"])
        self.assertIn("no_change", first_pair)

    def test_auto_discovers_new_context_length_and_detects_poll_change(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            v1, _ = compute_data_fingerprint(root)

            new_dir = root / "results/m4_future_4096"
            new_dir.mkdir(parents=True)
            (new_dir / "summary.csv").write_text(
                "run_id,trace_id,sha256,context_tokens,variant,measured_instructions,cycles,demand_accesses,demand_misses,demand_miss_rate,ipc,demand_mpki,counter_note,raw_log\n"
                "ultra-baseline-p01,ultra-decode-p01,aaa,4096,baseline,900000,800000,9000,9000,1.0,1.125,10.0,,log1\n"
                "ultra-off-p01,ultra-decode-p01,aaa,4096,off,900000,1600000,27000,27000,1.0,0.5625,30.0,,log2\n",
                encoding="utf-8",
            )
            (new_dir / "pairs.csv").write_text(
                "trace_id,sha256,context_tokens,baseline_run_id,off_run_id,baseline_cycles,off_cycles,off_speedup,baseline_ipc,off_ipc,baseline_mpki,off_mpki\n"
                "ultra-decode-p01,aaa,4096,ultra-baseline-p01,ultra-off-p01,800000,1600000,0.5,1.125,0.5625,10.0,30.0\n",
                encoding="utf-8",
            )
            (new_dir / "validation.txt").write_text("2/2 verified runs, 1 matched pairs\n", encoding="utf-8")

            discovered = discover_dataset_dirs(root)
            self.assertEqual([rel for rel, _ in discovered], ["m4_future_4096"])

            v2, _ = compute_data_fingerprint(root)
            self.assertNotEqual(v1, v2)

            handler_cls = make_handler(root_dir=root)
            status, _, body = _invoke_handler(handler_cls, "GET", f"/api/poll?since={v1}")
            self.assertEqual(status, 200)
            poll = json.loads(body.decode("utf-8"))
            self.assertTrue(poll["changed"])

            payload = load_dashboard_payload(root)
            self.assertEqual(payload["available_filters"]["contexts"], [4096])
            self.assertAlmostEqual(payload["unique_prefetch_pairs"][0]["conventional_speedup"], 2.0)

    def test_missing_files_return_empty_state_without_crashing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            payload = load_dashboard_payload(root)
            self.assertEqual(payload["completed_experiments_count"], 0)
            self.assertEqual(payload["total_verified_runs"], 0)
            self.assertFalse(payload["context_comparison"]["available"])

    def test_http_endpoints_and_csv_export(self):
        handler_cls = make_handler(root_dir=Path("."))

        status, _, body = _invoke_handler(handler_cls, "GET", "/")
        self.assertEqual(status, 200)
        self.assertIn("LLM-CacheLab", body.decode("utf-8"))

        status, _, body = _invoke_handler(handler_cls, "GET", "/api/dashboard")
        self.assertEqual(status, 200)
        data = json.loads(body.decode("utf-8"))
        self.assertEqual(len(data["unique_llc_pairs"]), 15)

        status, headers, body = _invoke_handler(handler_cls, "GET", "/api/export?name=m4_analysis")
        self.assertEqual(status, 200)
        self.assertIn("text/csv", headers["content-type"])
        self.assertIn("short-baseline-p01", body.decode("utf-8"))

        status, headers, body = _invoke_handler(handler_cls, "GET", "/api/report")
        self.assertEqual(status, 200)
        self.assertIn("application/pdf", headers["content-type"])
        self.assertTrue(body.startswith(b"%PDF-"))
        self.assertIn(b"%%EOF", body[-32:])

        status_scoped, headers_scoped, body_scoped = _invoke_handler(
            handler_cls, "GET", "/api/report?dataset=m4_llc_study&context=1024"
        )
        self.assertEqual(status_scoped, 200)
        self.assertIn("application/pdf", headers_scoped["content-type"])
        self.assertTrue(body_scoped.startswith(b"%PDF-"))

        status_md, headers_md, body_md = _invoke_handler(handler_cls, "GET", "/api/report?format=md")
        self.assertEqual(status_md, 200)
        self.assertIn("text/markdown", headers_md["content-type"])
        report_text = body_md.decode("utf-8")
        self.assertIn("Prefetching Improvement Summary", report_text)
        self.assertIn("+35.65%", report_text)
        self.assertIn("1.54x", report_text)
        self.assertIn("Prefetch Off", report_text)
        self.assertIn("Prefetch On", report_text)
        self.assertIn("3 MiB vs. 6 MiB LLC Capacity Comparison", report_text)

        # Dependent filter hierarchy check
        by_ds = data["available_filters"]["by_dataset"]
        self.assertEqual(by_ds["m4_analysis"]["contexts"], [512, 2048])
        self.assertEqual(by_ds["extension_1024"]["contexts"], [1024])
        self.assertEqual(len(by_ds["p15_prefetch"]["prefetchers"]), 2)
        self.assertEqual(by_ds["p15_prefetch"]["contexts"], [512, 1024, 2048])
        self.assertEqual(by_ds["m4_llc_study"]["llc_capacities"], ["3 MiB", "6 MiB"])
        self.assertEqual(len(by_ds["m4_llc_study"]["prefetchers"]), 1)

        status, _, _ = _invoke_handler(handler_cls, "GET", "/api/export?name=unknown")
        self.assertEqual(status, 400)

    def test_stdout_heartbeat_checkpoints_and_job_manager(self):
        checkpoints = parse_stdout_checkpoints(
            Path("results/raw/short-baseline-p01/attempt-002/stdout.log")
        )
        self.assertEqual(len(checkpoints), 3)
        self.assertEqual(checkpoints[2]["cycles"], 752152)

        cmd_sim, _ = build_job_command({"mode": "simulate", "experiment": "llc_capacity"})
        self.assertIn("experiments.m4_llc_capacity", cmd_sim)

        manager = JobManager(root_dir=Path("."))
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            job = manager.start({
                "mode": "analysis",
                "experiment": "prefetch",
                "context": "512",
                "output_dir": str(tmp_path / "out"),
                "plots_dir": str(tmp_path / "plots"),
            })
            assert job is not None
            deadline = time.time() + 15
            while job["status"] in ("Queued", "Running") and time.time() < deadline:
                time.sleep(0.1)
                job = manager.get(job["id"])
                assert job is not None
            self.assertEqual(job["status"], "Completed")
            self.assertEqual(job["exit_code"], 0)
            self.assertIsNotNone(manager.get_by_mode("analysis"))
            self.assertIsNone(manager.get_by_mode("simulate"))

        cmd_ana, _ = build_job_command({"mode": "analysis", "experiment": "m4_llc_study", "context": "all"})
        self.assertIn("analysis/run_analysis.py", cmd_ana)
        self.assertNotIn("experiments.run", cmd_ana)

        llc_job = manager.start({"mode": "analysis", "experiment": "m4_llc_study", "context": "all", "llc": "all"})
        assert llc_job is not None
        deadline = time.time() + 15
        while llc_job["status"] in ("Queued", "Running") and time.time() < deadline:
            time.sleep(0.1)
            llc_job = manager.get(llc_job["id"])
            assert llc_job is not None
        self.assertEqual(llc_job["status"], "Completed")
        self.assertEqual(llc_job["exit_code"], 0)

        cmd_ext, _ = build_job_command({
            "mode": "analysis",
            "experiment": "extension_1024",
            "context": "1024",
            "trace_id": "middle-decode-p01",
            "llc": "3 MiB",
        })
        self.assertIn("middle-baseline-p01", cmd_ext)
        self.assertIn("middle-off-p01", cmd_ext)

        with self.assertRaises(ValueError):
            build_job_command({"mode": "analysis", "experiment": "m4_llc_study", "llc": "3 MiB"})

        with self.assertRaises(ValueError):
            build_job_command({"mode": "analysis", "experiment": "extension_1024", "llc": "6 MiB"})

        empty_pdf = build_pdf_report_bytes(load_dashboard_payload(Path("nonexistent_dir_xyz")))
        self.assertTrue(empty_pdf.startswith(b"%PDF-"))

    def test_live_experiment_lifecycle_idle_running_and_completed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # 1. Empty / Idle state when no experiment is running
            payload_idle = load_dashboard_payload(root)
            self.assertFalse(payload_idle["live_experiment"]["is_running"])
            self.assertIsNone(payload_idle["live_experiment"]["running"])

            # 2. Simulate an in-progress attempt on disk (no run.json yet, Warmup + Heartbeat written)
            att = root / "results/m4_live/raw/live-short-decode-p01-baseline/attempt-001"
            att.mkdir(parents=True)
            (att / "config.json").write_text(
                json.dumps({
                    "L1D": {"prefetcher": "berti"},
                    "L2C": {"prefetcher": "pythia"},
                    "LLC": {"sets": 4096, "ways": 12},
                    "block_size": 64,
                }),
                encoding="utf-8",
            )
            (att / "stdout.log").write_text(
                "Warmup complete CPU 0 instructions: 100000 cycles: 80000 cumulative IPC: 1.25\n"
                "Heartbeat CPU 0 instructions: 500000 cycles: 400000 heartbeat IPC: 1.25 cumulative IPC: 1.25\n",
                encoding="utf-8",
            )

            payload_running = load_dashboard_payload(root)
            live = payload_running["live_experiment"]
            self.assertTrue(live["is_running"])
            self.assertEqual(live["running"]["status"], "Running")
            self.assertEqual(live["running"]["llc_capacity_mib"], "3 MiB")
            self.assertIn("Enabled", live["running"]["prefetch_config"])
            self.assertIn("Heartbeat", live["running"]["stage"])
            # Partial in-progress run must NEVER be mixed into verified aggregates
            self.assertEqual(payload_running["total_verified_runs"], 0)
            self.assertEqual(len(payload_running["unique_prefetch_pairs"]), 0)

            # 3. Experiment finishes -> writes run.json; moves out of running and into latest_completed + new_unanalyzed_runs
            (att / "run.json").write_text(
                json.dumps({
                    "run_id": "live-short-decode-p01-baseline",
                    "trace_id": "short-decode-p01",
                    "context_tokens": "512",
                    "variant": "baseline",
                    "status": "complete",
                    "wall_seconds": 6.4,
                    "cycles": 752152,
                }),
                encoding="utf-8",
            )
            payload_done = load_dashboard_payload(root)
            live_done = payload_done["live_experiment"]
            self.assertFalse(live_done["is_running"])
            self.assertEqual(live_done["latest_completed"]["status"], "Completed")
            self.assertFalse(live_done["latest_completed"]["is_analyzed"])
            self.assertEqual(len(live_done["new_unanalyzed_runs"]), 1)

            # 4. Real repository idle state also reports is_running=False cleanly
            real_payload = load_dashboard_payload(Path("."))
            self.assertFalse(real_payload["live_experiment"]["is_running"])
            self.assertIsNotNone(real_payload["live_experiment"]["latest_completed"])


if __name__ == "__main__":
    unittest.main()

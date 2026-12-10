"""Tests for the unified live M4 Performance Analysis Dashboard backend."""

from io import BytesIO
import json
from pathlib import Path
import tempfile
import time
import unittest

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
        self.assertIn("text/markdown", headers["content-type"])
        report_text = body.decode("utf-8")
        self.assertIn("Prefetching Improvement Summary", report_text)
        self.assertIn("3 MiB vs. 6 MiB LLC Capacity Comparison", report_text)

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


if __name__ == "__main__":
    unittest.main()

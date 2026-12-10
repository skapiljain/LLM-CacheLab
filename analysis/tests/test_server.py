"""Local API checks for the research dashboard."""

import json
import csv
from http.server import ThreadingHTTPServer
from pathlib import Path
import tempfile
from threading import Thread
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import server


class DashboardAPITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.http = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.thread = Thread(target=cls.http.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.http.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown()
        cls.http.server_close()
        cls.thread.join(timeout=2)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.old_registry = server.REGISTRY
        server.REGISTRY = Path(self.temp.name) / "registry.json"

    def tearDown(self):
        server.REGISTRY = self.old_registry
        self.temp.cleanup()

    def get_json(self, path):
        with urlopen(self.base + path) as response:
            return response.status, json.loads(response.read())

    def test_research_endpoints_and_traceable_run(self):
        status, summary = self.get_json("/api/dashboard/summary")
        self.assertEqual(status, 200)
        self.assertEqual(summary["validated_run_count"], 60)
        self.assertEqual(summary["trace_count"], 15)
        _, filtered = self.get_json("/api/experiments?context_tokens=512&variant=baseline")
        self.assertEqual(filtered["count"], 5)
        _, context = self.get_json("/api/analysis/context-length")
        source = [r for r in server.read_csv(server.RUNS_PATH) if r["variant"] == "baseline" and r["context_tokens"] == "512"]
        expected_mpki = sum(float(r["llc_mpki"]) for r in source) / len(source)
        reported = next(r for r in context["series"] if r["context_tokens"] == 512 and r["variant"] == "baseline")
        self.assertAlmostEqual(reported["mean_llc_mpki"], expected_mpki)
        _, page = self.get_json("/api/analysis/page-crossing")
        source_runs = server.experiment_data()[0]
        expected_crossings = sum(r["berti_cross_issued"] for r in source_runs if r["context_tokens"] == 512 and r["variant"] == "baseline")
        reported_page = next(r for r in page["rows"] if r["context_tokens"] == 512)
        self.assertEqual(reported_page["baseline_cross_page_requests"], expected_crossings)
        for path in (
            "/api/analysis/context-length", "/api/analysis/memory-access",
            "/api/analysis/page-crossing", "/api/analysis/cache-configurations",
            "/api/research/findings", "/api/toolchain/status", "/api/experiments",
            "/api/experiments/p15-short-p01-baseline",
            "/api/experiments/p15-short-p01-baseline/results",
            "/api/experiments/p15-short-p01-baseline/logs", "/api/results/export",
            "/", "/demo/app.js", "/README.md",
        ):
            with self.subTest(path=path):
                with urlopen(self.base + path) as response:
                    self.assertEqual(response.status, 200)
                    body = response.read()
                    self.assertGreater(len(body), 0)
                    if path == "/api/results/export":
                        self.assertEqual(len(list(csv.DictReader(body.decode("utf-8-sig").splitlines()))), 60)

    def test_pending_request_cannot_be_marked_validated(self):
        payload = json.dumps({"context_tokens": 512, "prompt_id": "p01", "variant": "baseline"}).encode()
        request = Request(self.base + "/api/experiments", data=payload, headers={"Content-Type": "application/json"})
        with urlopen(request) as response:
            entry = json.loads(response.read())
            self.assertEqual(response.status, 201)
        self.assertEqual(entry["status"], "pending")

        update = Request(self.base + f"/api/experiments/{entry['experiment_id']}",
                         data=b'{"status":"validated"}', method="PATCH",
                         headers={"Content-Type": "application/json"})
        with self.assertRaises(HTTPError) as caught:
            urlopen(update)
        self.assertEqual(caught.exception.code, 400)
        caught.exception.close()

        update = Request(self.base + f"/api/experiments/{entry['experiment_id']}",
                         data=b'{"status":"running"}', method="PATCH",
                         headers={"Content-Type": "application/json"})
        with urlopen(update) as response:
            self.assertEqual(json.loads(response.read())["status"], "running")

    def test_static_files_cannot_escape_their_document_root(self):
        with self.assertRaises(HTTPError) as caught:
            urlopen(self.base + "/docs/%2e%2e/.git/config")
        self.assertEqual(caught.exception.code, 404)
        caught.exception.close()

    def test_external_toolchain_check_is_read_only_and_reports_pin_match(self):
        status, report = self.get_json("/api/toolchain/status")
        self.assertEqual(status, 200)
        self.assertIn("compatible", report)
        self.assertIn("can_run_p15", report)
        if report["available"]:
            self.assertEqual(report["compatible"], all(row["matches"] for row in report["checks"]))
            self.assertEqual(report["can_run_p15"], report["compatible"])


if __name__ == "__main__":
    unittest.main()

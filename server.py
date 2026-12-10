"""Serve the LLM-CacheLab research dashboard and its evidence API.

Run from the repository root with ``py -3 server.py``. The server uses only
the Python standard library and binds to localhost by default.
"""

from __future__ import annotations

import csv
from datetime import datetime, timezone
import io
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import re
import subprocess
from threading import Lock
from urllib.parse import parse_qs, unquote, urlparse
import uuid


ROOT = Path(__file__).resolve().parent
DEMO = ROOT / "demo"
REGISTRY = ROOT / ".cache" / "experiment-registry.json"
REGISTRY_LOCK = Lock()
RUNS_PATH = ROOT / "results/p15/runs.csv"
SAMPLES_PATH = ROOT / "results/p15/preselected.csv"
TRACES_PATH = ROOT / "results/p15/manifest.csv"
VARIANTS = {"baseline", "off", "page-blocked", "llc-large"}


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8-sig") as stream:
        return list(csv.DictReader(stream))


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def number(value: str | int | float | None, cast=float):
    if value in (None, ""):
        return None
    try:
        return cast(value)
    except (TypeError, ValueError):
        return None


def experiment_data() -> tuple[list[dict], dict, dict]:
    samples = {row["trace_id"]: row for row in read_csv(SAMPLES_PATH)}
    traces = {row["trace_id"]: row for row in read_csv(TRACES_PATH)}
    experiments = []
    for row in read_csv(RUNS_PATH):
        trace_id = row["trace_id"]
        sample, trace = samples[trace_id], traces[trace_id]
        experiments.append({
            **row,
            "experiment_id": f"{trace_id}-{row['variant']}",
            "status": "validated",
            "model": "Qwen2.5-0.5B-Instruct-GGUF:q4_k_m",
            "prompt_id": sample["prompt_family"],
            "prompt_path": sample["prompt"],
            "trace_path": trace["path"],
            "trace_sha256": trace["sha256"],
            "context_tokens": int(row["context_tokens"]),
            "warmup_instructions": int(row["warmup_instructions"]),
            "measured_instructions": int(row["measured_instructions"]),
            "cycles": int(row["cycles"]),
            "ipc": number(row["ipc"]),
            "llc_demand_accesses": int(row["llc_demand_accesses"]),
            "llc_demand_misses": int(row["llc_demand_misses"]),
            "llc_mpki": number(row["llc_mpki"]),
            "berti_cross_candidates": int(row["berti_cross_candidates"]),
            "berti_cross_permitted": int(row["berti_cross_permitted"]),
            "berti_cross_issued": int(row["berti_cross_issued"]),
            "dram_bytes": int(row["dram_bytes"]),
            "raw_log": row["raw_log"],
            "config_path": f"results/p15/raw/{trace_id}-{row['variant']}/attempt-001/config.json",
            "stats_path": f"results/p15/raw/{trace_id}-{row['variant']}/attempt-001/stats.json",
            "run_path": f"results/p15/raw/{trace_id}-{row['variant']}/attempt-001/run.json",
        })
    return experiments, samples, traces


def registry_rows() -> list[dict]:
    if not REGISTRY.exists():
        return []
    try:
        payload = read_json(REGISTRY)
        return payload if isinstance(payload, list) else []
    except (OSError, json.JSONDecodeError):
        return []


def save_registry(rows: list[dict]) -> None:
    REGISTRY.parent.mkdir(parents=True, exist_ok=True)
    temporary = REGISTRY.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
    temporary.replace(REGISTRY)


def summary() -> dict:
    experiments, samples, _ = experiment_data()
    demo_source = (DEMO / "data.js").read_text(encoding="utf-8")
    marker = "window.cacheLabData = "
    demo_data = json.loads(demo_source.split(marker, 1)[1].strip().removesuffix(";"))
    by_context = sorted({row["context_tokens"] for row in experiments})
    variants = sorted(VARIANTS)
    return {
        "validated_run_count": len(experiments),
        "trace_count": len(samples),
        "demo_trace_count": len(demo_data.get("samples", [])),
        "contexts_tokens": by_context,
        "variants": variants,
        "pending_requests": sum(row["status"] == "pending" for row in registry_rows()),
        "source": "results/p15/runs.csv and per-attempt raw evidence",
        "data_scope": "Fifteen held-out traces, four matched ChampSim settings, three prompt lengths.",
    }


def context_analysis() -> dict:
    experiments, _, _ = experiment_data()
    series = []
    for context in sorted({row["context_tokens"] for row in experiments}):
        for variant in sorted(VARIANTS):
            rows = [r for r in experiments if r["context_tokens"] == context and r["variant"] == variant]
            series.append({
                "context_tokens": context,
                "variant": variant,
                "sample_count": len(rows),
                "mean_llc_mpki": sum(r["llc_mpki"] for r in rows) / len(rows) if rows else None,
                "mean_ipc": sum(r["ipc"] for r in rows) / len(rows) if rows else None,
                "mean_cycles": sum(r["cycles"] for r in rows) / len(rows) if rows else None,
            })
    return {"series": series, "definition": "Mean across five prompt families; MPKI is LLC LOAD+RFO misses per 1,000 measured instructions."}


def memory_analysis() -> dict:
    rows = read_csv(ROOT / "results/p15/region-totals.csv")
    return {"rows": [
        {"context_tokens": int(r["context_tokens"]), "variant": r["variant"], "region": r["region"],
         "accesses": int(r["accesses"]), "misses": int(r["misses"]),
         "miss_rate": number(r["miss_rate"])} for r in rows
    ], "classification": "Pending validation for universal semantic classification. Current counts use runtime tensor allocation ranges; other includes unmatched or unusable addresses."}


def page_analysis() -> dict:
    experiments, _, _ = experiment_data()
    rows = []

    def average(records, field):
        values = [r[field] for r in records if r.get(field) is not None]
        return sum(values) / len(values) if values else None

    for context in sorted({r["context_tokens"] for r in experiments}):
        base = [r for r in experiments if r["context_tokens"] == context and r["variant"] == "baseline"]
        blocked = {r["trace_id"]: r for r in experiments if r["context_tokens"] == context and r["variant"] == "page-blocked"}
        rows.append({
            "context_tokens": context,
            "sample_count": len(base),
            "baseline_candidates": sum(r["berti_cross_candidates"] for r in base),
            "baseline_permitted": sum(r["berti_cross_permitted"] for r in base),
            "baseline_cross_page_requests": sum(r["berti_cross_issued"] for r in base),
            "same_page_candidates": sum(r["berti_cross_candidates"] for r in blocked.values()),
            "same_page_permitted": sum(r["berti_cross_permitted"] for r in blocked.values()),
            "same_page_cross_page_requests": sum(r["berti_cross_issued"] for r in blocked.values()),
            "baseline_mean_cycles": average(base, "cycles"),
            "same_page_mean_cycles": average(list(blocked.values()), "cycles"),
            "baseline_mean_ipc": average(base, "ipc"),
            "same_page_mean_ipc": average(list(blocked.values()), "ipc"),
            "baseline_mean_llc_mpki": average(base, "llc_mpki"),
            "same_page_mean_llc_mpki": average(list(blocked.values()), "llc_mpki"),
            "baseline_mean_dram_bytes": average(base, "dram_bytes"),
            "same_page_mean_dram_bytes": average(list(blocked.values()), "dram_bytes"),
        })
    return {"rows": rows, "note": "Berti page-boundary control; cycles are from matched partial decode windows."}


def cache_analysis() -> dict:
    rows = read_csv(ROOT / "results/p15/bootstrap.csv")
    return {"rows": [{
        "context_tokens": r["context_tokens"] if r["context_tokens"] == "all" else int(r["context_tokens"]),
        "variant": r["variant"], "pairs": int(r["pairs"]), "independent_prompts": int(r["independent_prompts"]),
        "geomean_speedup": number(r["geomean_speedup"]), "ci95_low": number(r["ci95_low"]),
        "ci95_high": number(r["ci95_high"]),
    } for r in rows], "baseline": "DPC-4 settings: 3 MiB LLC, Berti in L1D and Pythia in L2C."}


def toolchain_status() -> dict:
    """Read-only compatibility check for an optional external tool checkout."""
    configured = os.environ.get("LLMCACHELAB_TOOLCHAIN_ROOT")
    if configured:
        tool_root = Path(configured).expanduser()
    elif os.name == "nt" and Path("E:/LLM-CacheLab").is_dir():
        tool_root = Path("E:/LLM-CacheLab")
    else:
        return {"available": False, "compatible": False,
                "summary": "No external toolchain checkout detected. Set LLMCACHELAB_TOOLCHAIN_ROOT to inspect one.",
                "checks": []}
    tool_root = tool_root.resolve()
    if not tool_root.is_dir():
        return {"available": False, "compatible": False,
                "summary": "The configured external toolchain folder is unavailable.", "checks": []}

    fetch_text = (ROOT / "experiments/fetch.sh").read_text(encoding="utf-8")
    expected_champsim = re.search(r"checkout\s+\S+\s+champsim\s+([0-9a-f]{40})", fetch_text)
    expected_pin = re.search(r"release=pin-external-([0-9.]+)-", fetch_text)
    from workload.run import MODEL_ID, MODEL_SHA

    champsim_source = tool_root / "tools/ChampSim"
    champsim_binary = champsim_source / "bin/champsim"
    actual_revision = None
    if champsim_source.is_dir():
        try:
            result = subprocess.run(
                ["git", "-c", f"safe.directory={champsim_source.as_posix()}", "-C", str(champsim_source), "rev-parse", "HEAD"],
                capture_output=True, text=True, timeout=5, check=False,
            )
            if result.returncode == 0:
                actual_revision = result.stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            pass

    pin_kits = sorted(path for path in (tool_root / "tools/pin").glob("pin-*") if path.is_dir() and (path / "pin").is_file())
    pin_version = None
    if len(pin_kits) == 1:
        match = re.search(r"pin-external-([0-9.]+)-", pin_kits[0].name)
        pin_version = match.group(1) if match else pin_kits[0].name

    model_files = sorted((tool_root / "models").glob("*.gguf")) if (tool_root / "models").is_dir() else []
    readme_path = tool_root / "README.md"
    external_readme = readme_path.read_text(encoding="utf-8", errors="replace") if readme_path.is_file() else ""
    external_model = model_files[0].name if model_files else None
    if external_model is None:
        model_match = re.search(r"Model:\s*\[?([^\]\n,]+)", external_readme, re.IGNORECASE)
        external_model = model_match.group(1).strip() if model_match else "Not identified"
    thread_match = re.search(r"(?:--threads\s+(\d+)|\b(one|two|three|four|five|six|seven|eight|nine|ten)\s+CPU threads\b)", external_readme, re.IGNORECASE)
    thread_words = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
                    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
    if thread_match and thread_match.group(1):
        external_threads = int(thread_match.group(1))
    elif thread_match:
        external_threads = thread_words.get(thread_match.group(2).lower())
    else:
        external_threads = None

    expected_revision = expected_champsim.group(1) if expected_champsim else "Not configured"
    expected_pin_version = expected_pin.group(1) if expected_pin else "Not configured"
    model_manifest = tool_root / "models/SHA256SUMS"
    model_hashes = model_manifest.read_text(encoding="utf-8", errors="ignore") if model_manifest.is_file() else ""
    model_matches = "qwen2.5-0.5b" in external_model.lower() and MODEL_SHA in model_hashes
    checks = [
        {"component": "ChampSim source", "found": actual_revision or ("Binary present; source revision unavailable" if champsim_binary.is_file() else "Not found"),
         "required": expected_revision, "matches": actual_revision == expected_revision},
        {"component": "Intel Pin", "found": pin_version or ("Not uniquely identified" if pin_kits else "Not found"),
         "required": expected_pin_version, "matches": pin_version == expected_pin_version},
        {"component": "Model", "found": external_model, "required": MODEL_ID, "matches": model_matches},
        {"component": "CPU threads", "found": external_threads if external_threads is not None else "Not identified",
         "required": 1, "matches": external_threads == 1},
    ]
    compatible = all(check["matches"] for check in checks)
    return {"available": True, "compatible": compatible, "can_run_p15": compatible,
            "root": str(tool_root),
            "summary": "External setup matches the pinned P15 requirements." if compatible else "External tools are detected, but this checkout does not match the P15 pins. Keep its results separate.",
            "binary_present": champsim_binary.is_file(),
            "pin_tracer_present": (champsim_source / "tracer/pin/obj-intel64/champsim_tracer.so").is_file(),
            "checks": checks}


def findings() -> dict:
    all_rows = {r["variant"]: r for r in cache_analysis()["rows"] if r["context_tokens"] == "all"}
    contexts = [r for r in context_analysis()["series"] if r["variant"] == "baseline"]
    page = page_analysis()["rows"]
    return {
        "comparisons": all_rows,
        "context_baseline_mpki": contexts,
        "page_crossing": page,
        "limitations": [
            "Results are ChampSim simulations of fixed instruction traces, not real hardware latency measurements.",
            "Each trace captures a partial window around the second generated-token decode call.",
            "One model and five prompt families are represented.",
            "Weight and KV categories use captured runtime allocation ranges; unmatched accesses remain other.",
        ],
    }


def safe_project_path(relative: str) -> Path:
    candidate = (ROOT / unquote(relative)).resolve()
    if not candidate.is_relative_to(ROOT):
        raise ValueError("Path is outside the project")
    return candidate


class Handler(BaseHTTPRequestHandler):
    server_version = "LLMCacheLab/1.0"

    def log_message(self, fmt, *args):
        print(f"{self.address_string()} - {fmt % args}")

    def send_bytes(self, payload: bytes, content_type: str, status=200, extra_headers=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        for key, value in (extra_headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(payload)

    def json_response(self, data, status=200):
        self.send_bytes(json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8", status)

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)
        try:
            if path.startswith("/api/"):
                self.api_get(path, query)
                return
            if path == "/":
                target = DEMO / "index.html"
            elif path == "/README.md":
                target = ROOT / "README.md"
            elif path.startswith(("/demo/", "/docs/", "/results/", "/output/")):
                base = ROOT / path.lstrip("/").split("/", 1)[0]
                target = safe_project_path(path.lstrip("/"))
                if not target.is_relative_to(base.resolve()):
                    self.json_response({"error": "Not found"}, 404)
                    return
            else:
                self.json_response({"error": "Not found"}, 404)
                return
            if not target.is_file():
                self.json_response({"error": "Not found"}, 404)
                return
            content_type = {
                ".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
                ".js": "text/javascript; charset=utf-8", ".json": "application/json; charset=utf-8",
                ".csv": "text/csv; charset=utf-8", ".md": "text/markdown; charset=utf-8",
                ".png": "image/png", ".pdf": "application/pdf",
            }.get(target.suffix.lower(), "application/octet-stream")
            self.send_bytes(target.read_bytes(), content_type)
        except (OSError, ValueError, KeyError, json.JSONDecodeError) as error:
            self.json_response({"error": str(error)}, 500)

    def api_get(self, path: str, query: dict):
        experiments, _, _ = experiment_data()
        if path == "/api/dashboard/summary":
            self.json_response(summary())
        elif path == "/api/experiments":
            rows = experiments + registry_rows()
            for key, cast in (("context_tokens", int),):
                if query.get(key):
                    rows = [r for r in rows if r.get(key) == cast(query[key][0])]
            for key in ("variant", "status"):
                if query.get(key):
                    rows = [r for r in rows if r.get(key) == query[key][0]]
            self.json_response({"experiments": rows, "count": len(rows)})
        elif path == "/api/analysis/context-length":
            self.json_response(context_analysis())
        elif path == "/api/analysis/memory-access":
            self.json_response(memory_analysis())
        elif path == "/api/analysis/page-crossing":
            self.json_response(page_analysis())
        elif path == "/api/analysis/cache-configurations":
            self.json_response(cache_analysis())
        elif path == "/api/toolchain/status":
            self.json_response(toolchain_status())
        elif path == "/api/research/findings":
            self.json_response(findings())
        elif path == "/api/results/export":
            output = io.StringIO(newline="")
            fields = list(experiments[0])
            writer = csv.DictWriter(output, fieldnames=fields, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(experiments)
            self.send_bytes(output.getvalue().encode("utf-8-sig"), "text/csv; charset=utf-8",
                            extra_headers={"Content-Disposition": 'attachment; filename="llm-cachelab-results.csv"'})
        elif path.startswith("/api/experiments/"):
            self.experiment_detail(path, experiments)
        else:
            self.json_response({"error": "API endpoint not found"}, 404)

    def experiment_detail(self, path: str, experiments: list[dict]):
        match = re.fullmatch(r"/api/experiments/([^/]+)(?:/(results|logs))?", path)
        if not match:
            self.json_response({"error": "Invalid experiment path"}, 404)
            return
        experiment_id, section = match.groups()
        record = next((r for r in experiments if r["experiment_id"] == experiment_id), None)
        if not record:
            record = next((r for r in registry_rows() if r["experiment_id"] == experiment_id), None)
        if not record:
            self.json_response({"error": "Experiment not found"}, 404)
            return
        if not section:
            detail = dict(record)
            if record.get("status") == "validated":
                detail["configuration"] = read_json(safe_project_path(record["config_path"]))
                detail["run_metadata"] = read_json(safe_project_path(record["run_path"]))
            self.json_response(detail)
        elif section == "results":
            if record.get("status") != "validated":
                self.json_response({"error": "No measured result is available for this request."}, 409)
                return
            self.json_response(read_json(safe_project_path(record["stats_path"])))
        else:
            if record.get("status") != "validated":
                self.json_response({"error": "No simulator log is available for this request."}, 409)
                return
            log_path = safe_project_path(record["raw_log"])
            self.json_response({"experiment_id": experiment_id, "log_path": record["raw_log"],
                                "text": log_path.read_text(encoding="utf-8", errors="replace")})

    def read_body(self):
        size = int(self.headers.get("Content-Length", "0"))
        if size > 16_384:
            raise ValueError("Request body is too large")
        return json.loads(self.rfile.read(size) or b"{}")

    def do_POST(self):
        if urlparse(self.path).path != "/api/experiments":
            self.json_response({"error": "Endpoint not found"}, 404)
            return
        try:
            body = self.read_body()
            context = int(body.get("context_tokens", 0))
            prompt_id = str(body.get("prompt_id", ""))
            variant = str(body.get("variant", ""))
            if context not in {512, 1024, 2048} or prompt_id not in {f"p{i:02}" for i in range(1, 6)} or variant not in VARIANTS:
                self.json_response({"error": "Choose a listed context, prompt family, and cache setting."}, 400)
                return
            entry = {
                "experiment_id": f"request-{uuid.uuid4().hex[:12]}", "status": "pending",
                "model": "Qwen2.5-0.5B-Instruct-GGUF:q4_k_m", "context_tokens": context,
                "prompt_id": prompt_id, "variant": variant, "created_at": datetime.now(timezone.utc).isoformat(),
                "note": "Request registered. Run using the documented Ubuntu/WSL experiment workflow; no simulation was launched by this web form.",
            }
            with REGISTRY_LOCK:
                rows = registry_rows()
                rows.append(entry)
                save_registry(rows)
            self.json_response(entry, 201)
        except (ValueError, json.JSONDecodeError, OSError) as error:
            self.json_response({"error": str(error)}, 400)

    def do_PATCH(self):
        match = re.fullmatch(r"/api/experiments/(request-[a-f0-9]{12})", urlparse(self.path).path)
        if not match:
            self.json_response({"error": "Only registered request statuses can be updated."}, 404)
            return
        try:
            body = self.read_body()
            status = body.get("status")
            if status not in {"running", "failed"}:
                self.json_response({"error": "Requests may be marked running or failed. Validation requires simulator evidence."}, 400)
                return
            with REGISTRY_LOCK:
                rows = registry_rows()
                record = next((r for r in rows if r["experiment_id"] == match.group(1)), None)
                if not record:
                    self.json_response({"error": "Request not found"}, 404)
                    return
                record["status"] = status
                record["updated_at"] = datetime.now(timezone.utc).isoformat()
                save_registry(rows)
            self.json_response(record)
        except (ValueError, json.JSONDecodeError, OSError) as error:
            self.json_response({"error": str(error)}, 400)


def main():
    server = ThreadingHTTPServer(("127.0.0.1", 8000), Handler)
    print("LLM-CacheLab at http://127.0.0.1:8000 (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping LLM-CacheLab")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()

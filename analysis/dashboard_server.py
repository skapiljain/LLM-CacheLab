"""Unified live HTTP + JSON backend for the LLM-CacheLab Performance Analysis Dashboard."""

import argparse
import csv
from datetime import datetime
import hashlib
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
from urllib.parse import parse_qs, urlparse
import uuid

from analysis.m4_contrib import context_study, llc_study
from analysis.m4_contrib.pdf_report import build_pdf_report_bytes
from analysis.m4_contrib.pipeline import DEFAULT_RUN_IDS, run_pipeline

STATIC_DIR = Path(__file__).resolve().parent / "dashboard"

DATASET_METADATA = {
    "m4_analysis": {
        "title": "Baseline vs Prefetching Disabled (Pilot)",
        "category": "Prefetching",
        "config_summary": "L1D=Berti, L2C=Pythia vs. L1D=no, L2C=no (3 MiB LLC, p01 prefix)",
        "expected_runs": 4,
    },
    "extension_1024": {
        "title": "Middle Context Extension (1,024 Tokens)",
        "category": "Context Length",
        "config_summary": "1,024-token prompt prefix: Baseline (Berti+Pythia) vs. Prefetching Disabled",
        "expected_runs": 2,
    },
    "p15_prefetch": {
        "title": "Short vs Long Context Prefetching (P15 Token-2)",
        "category": "Context Length",
        "config_summary": "5 prompts (p01-p05) x multi-depth decode windows, 3 MiB LLC",
        "expected_runs": 30,
    },
    "m4_llc_study": {
        "title": "3 MiB LLC vs 6 MiB LLC Capacity Study",
        "category": "LLC Capacity",
        "config_summary": "4,096 sets (3 MiB) vs. 8,192 sets (6 MiB), 12 ways, 64B line, DRRIP, Berti+Pythia",
        "expected_runs": 30,
    },
}

ATTEMPT_ISSUE_RE = re.compile(r"^(?P<path>[^:]+/attempt-\d+):\s*(?P<reason>.+)$")
WARMUP_RE = re.compile(
    r"^Warmup complete CPU 0 instructions:\s*(\d+)\s+cycles:\s*(\d+)\s+cumulative IPC:\s*([0-9.]+)",
    re.MULTILINE,
)
HEARTBEAT_RE = re.compile(
    r"^Heartbeat CPU 0 instructions:\s*(\d+)\s+cycles:\s*(\d+)\s+heartbeat IPC:\s*([0-9.]+)\s+cumulative IPC:\s*([0-9.]+)",
    re.MULTILINE,
)
SIM_RE = re.compile(
    r"^Simulation complete CPU 0 instructions:\s*(\d+)\s+cycles:\s*(\d+)\s+cumulative IPC:\s*([0-9.]+)",
    re.MULTILINE,
)


def parse_stdout_checkpoints(stdout_path):
    """Extract real Warmup, Heartbeat, and Simulation checkpoints from a ChampSim stdout.log."""
    path = Path(stdout_path)
    if not path.exists():
        return []
    text = path.read_text(encoding="utf-8", errors="replace")
    points = []
    for inst, cyc, ipc in WARMUP_RE.findall(text):
        points.append({
            "phase": "Warmup Complete",
            "instructions": int(inst),
            "cycles": int(cyc),
            "ipc": float(ipc),
        })
    for idx, (inst, cyc, hb_ipc, cum_ipc) in enumerate(HEARTBEAT_RE.findall(text), start=1):
        points.append({
            "phase": f"Heartbeat {idx}",
            "instructions": int(inst),
            "cycles": int(cyc),
            "ipc": float(hb_ipc),
            "cumulative_ipc": float(cum_ipc),
        })
    for inst, cyc, ipc in SIM_RE.findall(text):
        points.append({
            "phase": "Simulation Complete",
            "instructions": int(inst),
            "cycles": int(cyc),
            "ipc": float(ipc),
        })
    return points


def _read_csv(path):
    file_path = Path(path)
    if not file_path.exists():
        return None, f"Missing output file: {file_path.as_posix()}"
    try:
        with file_path.open("r", encoding="utf-8", newline="") as stream:
            rows = list(csv.DictReader(stream))
        return rows, None
    except (OSError, csv.Error, UnicodeDecodeError) as exc:
        return None, f"Failed to read {file_path.as_posix()}: {exc}"


def _read_validation(path):
    file_path = Path(path)
    if not file_path.exists():
        return None, [], f"Missing validation log: {file_path.as_posix()}"
    try:
        lines = [line.strip() for line in file_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    except (OSError, UnicodeDecodeError) as exc:
        return None, [], f"Failed to read validation log {file_path.as_posix()}: {exc}"
    if not lines:
        return None, [], f"Empty validation log: {file_path.as_posix()}"
    return lines[0], lines[1:], None


def _num(value):
    if value in (None, ""):
        return None
    try:
        return float(value)
    except ValueError:
        return None


def discover_dataset_dirs(root=Path(".")):
    """Automatically discover all analysis result directories under results/ without hardcoding."""
    results_root = Path(root) / "results"
    if not results_root.exists():
        return []

    found = []
    for summary_file in sorted(results_root.rglob("summary.csv")):
        parent = summary_file.parent
        # Ignore raw attempt directories if any
        if "raw" in parent.relative_to(results_root).parts:
            continue
        rel = parent.relative_to(results_root).as_posix()
        found.append((rel, parent))

    # Prefer M4-owned outputs when exact teammate duplicates exist (results/ and results/extension-1024/)
    rel_set = {rel for rel, _ in found}
    filtered = []
    for rel, path in found:
        if rel == "." and "m4_analysis" in rel_set:
            continue
        if rel == "extension-1024" and "m4_study/extension_1024" in rel_set:
            continue
        filtered.append((rel, path))
    return filtered


def _read_llc_mib_from_config(config_path, fallback_variant=""):
    path = Path(config_path)
    if path.exists():
        try:
            cfg = json.loads(path.read_text(encoding="utf-8"))
            llc = cfg.get("LLC") or {}
            sets = llc.get("sets")
            ways = llc.get("ways")
            block_size = cfg.get("block_size") or 64
            if isinstance(sets, int) and isinstance(ways, int) and isinstance(block_size, int) and sets > 0:
                mib = (sets * ways * block_size) / (1024 * 1024)
                return f"{mib:.0f} MiB" if mib.is_integer() else f"{mib:.2f} MiB"
        except (OSError, json.JSONDecodeError, TypeError, ValueError):
            pass
    if fallback_variant == "llc-large":
        return "6 MiB"
    if fallback_variant in ("baseline", "off"):
        return "3 MiB"
    return "Unknown"


def _prefetch_status_from_config(config_path, fallback_variant=""):
    path = Path(config_path)
    if path.exists():
        try:
            cfg = json.loads(path.read_text(encoding="utf-8"))
            l1d_pref = str((cfg.get("L1D") or {}).get("prefetcher", "")).strip().lower()
            l2c_pref = str((cfg.get("L2C") or {}).get("prefetcher", "")).strip().lower()
            if l1d_pref == "no" and l2c_pref == "no":
                return "Disabled"
            if l1d_pref or l2c_pref:
                parts = [p for p in (l1d_pref, l2c_pref) if p and p != "no"]
                return f"Enabled ({' + '.join(parts)})" if parts else "Enabled"
        except (OSError, json.JSONDecodeError, TypeError, AttributeError):
            pass
    if fallback_variant == "off":
        return "Disabled"
    if fallback_variant in ("baseline", "llc-large"):
        return "Enabled (berti + pythia)"
    return "Unknown"


def discover_live_experiment(root=Path("."), verified_run_ids=None, trace_catalog=None, job_manager=None):
    """Inspect real running simulation processes, raw attempt logs, and newest completed runs."""
    root_path = Path(root)
    verified_ids = set(verified_run_ids or ())
    trace_map = {t["trace_id"]: t for t in (trace_catalog or ())}

    running_entry = None
    active_sim = job_manager.get_by_mode("simulate") if job_manager and hasattr(job_manager, "get_by_mode") else None
    if active_sim and active_sim.get("status") in ("Queued", "Running"):
        cfg = active_sim.get("config") or {}
        trace_id = cfg.get("trace_id") or ("long-decode-p01" if cfg.get("context") == "2048" else "short-decode-p01")
        ctx_val = trace_map.get(trace_id, {}).get("context_tokens") or (int(cfg["context"]) if str(cfg.get("context", "")).isdigit() else None)
        variant = "llc-large" if (cfg.get("experiment") == "llc_capacity" or cfg.get("llc_capacity") == "compare" or cfg.get("llc_capacity") == "6mib") else ("off" if cfg.get("variant") == "off" else "baseline")
        llc_label = "3 MiB & 6 MiB" if (cfg.get("experiment") == "llc_capacity" or cfg.get("llc_capacity") == "compare") else ("6 MiB" if variant == "llc-large" else "3 MiB")
        pref_label = "Disabled" if variant == "off" else "Enabled (Berti L1D + Pythia L2C)"
        running_entry = {
            "run_id": active_sim.get("run_id") or f"live-{trace_id}-{variant}",
            "status": active_sim["status"],
            "progress_pct": active_sim.get("progress_pct"),
            "trace_id": trace_id,
            "context_tokens": ctx_val,
            "prefetch_config": pref_label,
            "llc_capacity_mib": llc_label,
            "start_time": active_sim.get("started_at_iso"),
            "elapsed_seconds": active_sim.get("elapsed_seconds"),
            "stage": active_sim.get("stage") or active_sim["status"],
            "source": "dashboard_job",
            "can_stop": True,
            "job_id": active_sim["id"],
            "logs": active_sim.get("logs", [])[-12:],
        }

    # Check filesystem raw attempts for externally launched running simulations (attempt-* with config/stdout and no run.json)
    raw_roots = []
    results_root = root_path / "results"
    if results_root.exists():
        raw_roots = sorted(results_root.rglob("attempt-*"))

    completed_records = []
    for attempt_dir in raw_roots:
        if not attempt_dir.is_dir():
            continue
        run_json_path = attempt_dir / "run.json"
        stdout_path = attempt_dir / "stdout.log"
        cfg_path = attempt_dir / "config.json"

        if not run_json_path.exists():
            # Only classify as running if stdout.log or config.json exists AND simulation is not finished
            if (stdout_path.exists() or cfg_path.exists()) and running_entry is None:
                text = stdout_path.read_text(encoding="utf-8", errors="replace") if stdout_path.exists() else ""
                if "Simulation complete" not in text:
                    checkpoints = parse_stdout_checkpoints(stdout_path) if stdout_path.exists() else []
                    stat_target = stdout_path if stdout_path.exists() else cfg_path
                    mtime = stat_target.stat().st_mtime
                    ctime = attempt_dir.stat().st_ctime
                    start_ts = min(ctime, mtime)
                    run_id_guess = attempt_dir.parent.name
                    stage = checkpoints[-1]["phase"] if checkpoints else ("Warmup" if stdout_path.exists() else "Queued / Starting")
                    target_inst = None
                    if trace_map:
                        for tid, info in trace_map.items():
                            if tid in run_id_guess:
                                target_inst = 1_000_000
                                break
                    progress_pct = None
                    if checkpoints and target_inst:
                        last_inst = checkpoints[-1]["instructions"]
                        base_inst = 100_000 if checkpoints[-1]["phase"].startswith("Heartbeat") else 0
                        progress_pct = round(min(99.9, max(0.0, ((base_inst + last_inst) / target_inst) * 100.0)), 1)
                    running_entry = {
                        "run_id": run_id_guess,
                        "status": "Running",
                        "progress_pct": progress_pct,
                        "trace_id": "Detecting from live attempt",
                        "context_tokens": None,
                        "prefetch_config": _prefetch_status_from_config(cfg_path),
                        "llc_capacity_mib": _read_llc_mib_from_config(cfg_path),
                        "start_time": datetime.fromtimestamp(start_ts).strftime("%Y-%m-%d %H:%M:%S"),
                        "elapsed_seconds": round(max(0.0, time.time() - start_ts), 1),
                        "stage": stage,
                        "source": "filesystem_attempt",
                        "can_stop": False,
                        "job_id": None,
                        "logs": text.splitlines()[-10:],
                    }
            continue

        try:
            rec = json.loads(run_json_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue

        status_raw = str(rec.get("status", "")).lower()
        mtime_ns = run_json_path.stat().st_mtime_ns
        run_id = rec.get("run_id") or attempt_dir.parent.name
        variant = rec.get("variant", "")
        trace_id = rec.get("trace_id", "")
        ctx_raw = rec.get("context_tokens")
        ctx_tokens = int(ctx_raw) if str(ctx_raw).isdigit() else None
        raw_root_rel = attempt_dir.parent.parent.relative_to(root_path).as_posix()
        is_m4_scope = (
            raw_root_rel == "results/m4_live/raw"
            or (
                raw_root_rel in ("results/raw", "results/extension-1024/raw", "results/p15/raw")
                and (run_id in verified_ids or variant in ("baseline", "off", "llc-large"))
            )
        )
        raw_log_rel = (attempt_dir / "stdout.log").relative_to(root_path).as_posix() if (attempt_dir / "stdout.log").exists() else ""
        completed_records.append({
            "mtime_ns": mtime_ns,
            "run_id": run_id,
            "status": "Completed" if status_raw == "complete" else "Failed",
            "trace_id": trace_id,
            "context_tokens": ctx_tokens,
            "prefetch_config": _prefetch_status_from_config(cfg_path, fallback_variant=variant),
            "llc_capacity_mib": _read_llc_mib_from_config(cfg_path, fallback_variant=variant),
            "completed_at": datetime.fromtimestamp(mtime_ns / 1e9).strftime("%Y-%m-%d %H:%M:%S"),
            "elapsed_seconds": rec.get("wall_seconds"),
            "cycles": rec.get("cycles"),
            "variant": variant,
            "is_m4_scope": is_m4_scope,
            "is_analyzed": run_id in verified_ids,
            "raw_log": raw_log_rel,
            "raw_root": raw_root_rel,
            "error": rec.get("error", ""),
        })

    # Also surface latest completed or failed simulation job from dashboard JobManager if newer or errored before writing run.json
    latest_completed = None
    m4_completed = [r for r in completed_records if r["is_m4_scope"]]
    pool = m4_completed or completed_records
    if pool:
        pool.sort(key=lambda r: (r["mtime_ns"], r["run_id"]), reverse=True)
        newest = dict(pool[0])
        newest.pop("mtime_ns", None)
        latest_completed = newest

    if active_sim and active_sim.get("status") in ("Completed", "Failed", "Stopped") and active_sim.get("finished_at"):
        sim_ns = int(active_sim["finished_at"] * 1e9)
        disk_ns = pool[0]["mtime_ns"] if pool else 0
        if sim_ns >= disk_ns:
            cfg = active_sim.get("config") or {}
            trace_id = cfg.get("trace_id") or ("long-decode-p01" if cfg.get("context") == "2048" else "short-decode-p01")
            ctx_val = trace_map.get(trace_id, {}).get("context_tokens") or (int(cfg["context"]) if str(cfg.get("context", "")).isdigit() else None)
            variant = "llc-large" if (cfg.get("experiment") == "llc_capacity" or cfg.get("llc_capacity") == "compare" or cfg.get("llc_capacity") == "6mib") else ("off" if cfg.get("variant") == "off" else "baseline")
            latest_completed = {
                "run_id": active_sim.get("run_id") or f"live-{trace_id}-{variant}",
                "status": active_sim["status"],
                "trace_id": trace_id,
                "context_tokens": ctx_val,
                "prefetch_config": "Disabled" if variant == "off" else "Enabled (Berti L1D + Pythia L2C)",
                "llc_capacity_mib": "6 MiB" if variant == "llc-large" else "3 MiB",
                "completed_at": datetime.fromtimestamp(active_sim["finished_at"]).strftime("%Y-%m-%d %H:%M:%S"),
                "elapsed_seconds": active_sim.get("elapsed_seconds"),
                "cycles": None,
                "is_analyzed": False,
                "error": next((ln for ln in reversed(active_sim.get("logs", [])) if "ERROR" in ln or "BLOCKED" in ln or "missing" in ln.lower()), ""),
            }

    new_unanalyzed = [
        {k: v for k, v in r.items() if k != "mtime_ns"}
        for r in m4_completed
        if r["status"] == "Completed" and not r["is_analyzed"] and "attempt-001" not in (r["raw_log"] if f"{r['run_id']}/attempt-002" in "".join(x["raw_log"] for x in m4_completed) else "")
    ]

    sig_src = json.dumps({
        "running": f"{running_entry.get('run_id')}:{running_entry.get('progress_pct')}:{running_entry.get('stage')}" if running_entry else None,
        "latest": f"{latest_completed.get('run_id')}:{latest_completed.get('completed_at')}:{latest_completed.get('status')}" if latest_completed else None,
        "new_count": len(new_unanalyzed),
    }, sort_keys=True)
    live_fingerprint = hashlib.sha256(sig_src.encode("utf-8")).hexdigest()[:12]

    return {
        "is_running": running_entry is not None,
        "running": running_entry,
        "latest_completed": latest_completed,
        "new_unanalyzed_runs": new_unanalyzed,
        "live_fingerprint": live_fingerprint,
    }


def compute_data_fingerprint(root=Path(".")):
    """Compute a deterministic fingerprint and latest timestamp across all discovered outputs."""
    root_path = Path(root)
    digest = hashlib.sha256()
    latest_mtime_ns = 0

    candidates = []
    for _, folder in discover_dataset_dirs(root_path):
        for name in ("summary.csv", "pairs.csv", "capacity_by_context.csv", "validation.txt"):
            candidates.append(folder / name)
    candidates.append(root_path / "results/m4_study/context_comparison.csv")

    for path in sorted(candidates):
        if path.exists():
            stat = path.stat()
            latest_mtime_ns = max(latest_mtime_ns, stat.st_mtime_ns)
            digest.update(f"{path.as_posix()}:{stat.st_mtime_ns}:{stat.st_size}\n".encode("utf-8"))
        else:
            digest.update(f"{path.as_posix()}:missing\n".encode("utf-8"))

    if latest_mtime_ns > 0:
        last_updated = datetime.fromtimestamp(latest_mtime_ns / 1e9).strftime("%Y-%m-%d %H:%M:%S")
    else:
        last_updated = "No outputs yet"
    return digest.hexdigest()[:16], last_updated


def _parse_rejected_rows(issues, dataset_id):
    rejected = []
    for line in issues:
        match = ATTEMPT_ISSUE_RE.match(line)
        if not match:
            continue
        attempt_path = match.group("path")
        reason = match.group("reason")
        parts = Path(attempt_path).parts
        run_id = parts[-2] if len(parts) >= 2 else attempt_path
        rejected.append({
            "run_id": f"{run_id} ({Path(attempt_path).name})",
            "trace_id": "—",
            "sha256": "",
            "dataset_id": dataset_id,
            "context_tokens": "",
            "llc_capacity_mib": "—",
            "variant": "rejected",
            "prefetcher": "—",
            "measured_instructions": "",
            "cycles": "",
            "demand_accesses": "",
            "demand_misses": "",
            "demand_miss_rate": "",
            "ipc": "",
            "demand_mpki": "",
            "validation_status": "Rejected",
            "validation_detail": reason,
            "raw_log": attempt_path,
            "checkpoints": [],
        })
    return rejected


def _normalize_run_row(row, dataset_id, root=Path(".")):
    variant = row.get("variant", "")
    if row.get("llc_capacity_mib"):
        llc_mib = f"{float(row['llc_capacity_mib']):.0f} MiB"
    elif variant == "llc-large":
        llc_mib = "6 MiB"
    else:
        llc_mib = "3 MiB"

    if variant == "off":
        prefetcher = "Prefetch Off (Disabled)"
    elif variant in ("baseline", "llc-large"):
        prefetcher = "Prefetch On (Berti L1D + Pythia L2C)"
    else:
        prefetcher = variant or "Unknown"

    note = (row.get("counter_note") or "").strip()
    cycles = _num(row.get("cycles"))
    inst = _num(row.get("measured_instructions"))
    valid_metrics = cycles is not None and cycles > 0 and inst is not None and inst > 0 and not note
    raw_log = row.get("raw_log", "")
    checkpoints = parse_stdout_checkpoints(Path(root) / raw_log) if raw_log else []

    return {
        "run_id": row.get("run_id", ""),
        "trace_id": row.get("trace_id", ""),
        "sha256": row.get("sha256", ""),
        "dataset_id": dataset_id,
        "context_tokens": row.get("context_tokens", ""),
        "llc_capacity_mib": llc_mib,
        "variant": variant,
        "prefetcher": prefetcher,
        "measured_instructions": row.get("measured_instructions", ""),
        "cycles": row.get("cycles", ""),
        "demand_accesses": row.get("demand_accesses", ""),
        "demand_misses": row.get("demand_misses", ""),
        "demand_miss_rate": row.get("demand_miss_rate", ""),
        "ipc": row.get("ipc", ""),
        "demand_mpki": row.get("demand_mpki", ""),
        "validation_status": "Verified" if valid_metrics else "Incomplete Counter",
        "validation_detail": note or "SHA-256, ROI, and window verified",
        "raw_log": raw_log,
        "checkpoints": checkpoints,
    }


def _load_dataset(rel_path, folder, root=Path(".")):
    dataset_id = Path(rel_path).name if rel_path != "." else "root"
    meta = DATASET_METADATA.get(dataset_id, {})
    title = meta.get("title", f"Discovered Experiment ({rel_path})")
    category = meta.get("category", "Discovered")
    config_summary = meta.get("config_summary", f"Auto-discovered from results/{rel_path}")
    expected_runs = meta.get("expected_runs", 0)

    summary_rows, summary_err = _read_csv(folder / "summary.csv")
    pairs_rows, pairs_err = _read_csv(folder / "pairs.csv")
    coverage_line, issues, val_err = _read_validation(folder / "validation.txt")
    by_ctx_rows = None
    if (folder / "capacity_by_context.csv").exists():
        by_ctx_rows, _ = _read_csv(folder / "capacity_by_context.csv")

    errors = [e for e in (summary_err, pairs_err, val_err) if e]
    available = summary_rows is not None and pairs_rows is not None
    runs = [_normalize_run_row(r, dataset_id, root=root) for r in (summary_rows or [])]
    rejected = _parse_rejected_rows(issues, dataset_id)

    valid_runs = [r for r in runs if r["validation_status"] == "Verified"]
    valid_count = len(valid_runs)
    pair_count = len(pairs_rows or [])
    rejected_count = len(rejected) + (len(runs) - valid_count)

    if not available:
        status = "Missing"
    elif valid_count == 0 or pair_count == 0:
        status = "Incomplete"
    elif rejected_count > 0 or (expected_runs and valid_count < expected_runs):
        status = "Verified (with rejected attempts)"
    else:
        status = "Verified"

    return {
        "id": dataset_id,
        "rel_path": rel_path,
        "title": title,
        "category": category,
        "config_summary": config_summary,
        "available": available,
        "status": status,
        "expected_runs": expected_runs,
        "valid_runs_count": valid_count,
        "matched_pairs_count": pair_count,
        "rejected_count": rejected_count,
        "coverage_line": coverage_line or "",
        "issues": issues,
        "errors": errors,
        "runs": runs,
        "rejected_runs": rejected,
        "pairs": pairs_rows or [],
        "by_context": by_ctx_rows or [],
        "export_available": (folder / "summary.csv").exists(),
        "source_dir": folder.as_posix(),
    }


def _load_trace_catalog(root=Path(".")):
    traces = []
    seen = set()
    for manifest_file in sorted((Path(root)).rglob("manifest.csv")):
        if ".cache" in manifest_file.parts:
            continue
        rows, _ = _read_csv(manifest_file)
        if not rows:
            continue
        rel = manifest_file.relative_to(root).as_posix()
        for row in rows:
            tid = (row.get("trace_id") or "").strip()
            if not tid or tid in seen:
                continue
            seen.add(tid)
            traces.append({
                "trace_id": tid,
                "context_tokens": int(row["context_tokens"]) if row.get("context_tokens") else 0,
                "sha256": row.get("sha256", ""),
                "source": row.get("source", ""),
                "window": row.get("window", ""),
                "manifest": rel,
            })
    traces.sort(key=lambda t: (t["context_tokens"], t["trace_id"]))
    return traces


def load_dashboard_payload(root=Path("."), job_manager=None):
    """Build the unified dashboard JSON payload automatically from all discovered outputs."""
    root_path = Path(root)
    version, last_updated = compute_data_fingerprint(root_path)
    dataset_dirs = discover_dataset_dirs(root_path)
    datasets = {}
    for rel, folder in dataset_dirs:
        ds = _load_dataset(rel, folder, root=root_path)
        datasets[ds["id"]] = ds

    # Deduplicate verified runs and rejected rows across all discovered datasets
    seen_runs = set()
    unique_runs = []
    rejected_runs = []
    seen_rejected = set()
    run_lookup = {}

    for ds in datasets.values():
        for run in ds["runs"]:
            key = (run["run_id"], run["raw_log"])
            if key not in seen_runs:
                seen_runs.add(key)
                unique_runs.append(run)
                if run["validation_status"] == "Verified":
                    run_lookup[run["run_id"]] = run
        for rej in ds["rejected_runs"]:
            rkey = (rej["run_id"], rej["raw_log"])
            if rkey not in seen_rejected:
                seen_rejected.add(rkey)
                rejected_runs.append(rej)

    # Deduplicate prefetch pairs and LLC capacity pairs across all discovered datasets
    unique_prefetch_pairs = []
    seen_pref = set()
    unique_llc_pairs = []
    seen_llc = set()
    freq_hz = 4000 * 1e6

    for ds in datasets.values():
        for p in ds["pairs"]:
            if "off_run_id" in p and p.get("baseline_cycles") and p.get("off_cycles"):
                pkey = (p.get("trace_id"), p.get("sha256"), p.get("baseline_run_id"), p.get("off_run_id"))
                if pkey in seen_pref:
                    continue
                seen_pref.add(pkey)
                base_c = float(p["baseline_cycles"])
                off_c = float(p["off_cycles"])
                base_run = run_lookup.get(p["baseline_run_id"], {})
                off_run = run_lookup.get(p["off_run_id"], {})
                base_misses = _num(base_run.get("demand_misses"))
                off_misses = _num(off_run.get("demand_misses"))
                base_mpki = _num(p.get("baseline_mpki") or base_run.get("demand_mpki"))
                off_mpki = _num(p.get("off_mpki") or off_run.get("demand_mpki"))
                base_ipc = _num(p.get("baseline_ipc") or base_run.get("ipc"))
                off_ipc = _num(p.get("off_ipc") or off_run.get("ipc"))
                conv_speedup = off_c / base_c if base_c > 0 else None
                saved_cycles = off_c - base_c
                mpki_change = (
                    (base_mpki - off_mpki)
                    if (base_mpki is not None and off_mpki is not None)
                    else None
                )
                unique_prefetch_pairs.append({
                    "dataset_id": ds["id"],
                    "trace_id": p["trace_id"],
                    "sha256": p.get("sha256", ""),
                    "context_tokens": int(p["context_tokens"]),
                    "baseline_run_id": p["baseline_run_id"],
                    "off_run_id": p["off_run_id"],
                    "llc_capacity_mib": "3 MiB",
                    "prefetcher_on_label": "Prefetch On (Berti L1D + Pythia L2C)",
                    "prefetcher_off_label": "Prefetch Off (Disabled)",
                    "baseline_cycles": base_c,
                    "off_cycles": off_c,
                    "baseline_misses": base_misses,
                    "off_misses": off_misses,
                    "baseline_mpki": base_mpki,
                    "off_mpki": off_mpki,
                    "mpki_change": mpki_change,
                    "baseline_ipc": base_ipc,
                    "off_ipc": off_ipc,
                    "off_speedup": _num(p.get("off_speedup")),
                    "conventional_speedup": conv_speedup,
                    "cycle_reduction_pct": (saved_cycles / off_c) * 100.0 if off_c > 0 else None,
                    "cycles_saved": saved_cycles,
                    "time_saved_us": (saved_cycles / freq_hz) * 1e6,
                    "helped": base_c < off_c,
                    "hurt": base_c > off_c,
                    "no_change": base_c == off_c,
                })
            elif "llc_large_run_id" in p and p.get("baseline_cycles") and p.get("llc_large_cycles"):
                lkey = (p.get("trace_id"), p.get("sha256"), p.get("baseline_run_id"), p.get("llc_large_run_id"))
                if lkey in seen_llc:
                    continue
                seen_llc.add(lkey)
                base_c = float(p["baseline_cycles"])
                large_c = float(p["llc_large_cycles"])
                unique_llc_pairs.append({
                    "dataset_id": ds["id"],
                    "trace_id": p["trace_id"],
                    "sha256": p.get("sha256", ""),
                    "context_tokens": int(p["context_tokens"]),
                    "baseline_run_id": p["baseline_run_id"],
                    "llc_large_run_id": p["llc_large_run_id"],
                    "baseline_cycles": base_c,
                    "llc_large_cycles": large_c,
                    "llc_large_speedup": _num(p.get("llc_large_speedup")) or (base_c / large_c),
                    "baseline_misses": _num(p.get("baseline_misses")),
                    "llc_large_misses": _num(p.get("llc_large_misses")),
                    "baseline_mpki": _num(p.get("baseline_mpki")),
                    "llc_large_mpki": _num(p.get("llc_large_mpki")),
                    "baseline_ipc": _num(p.get("baseline_ipc")),
                    "llc_large_ipc": _num(p.get("llc_large_ipc")),
                })

    unique_prefetch_pairs.sort(key=lambda r: (r["context_tokens"], r["trace_id"]))
    unique_llc_pairs.sort(key=lambda r: (r["context_tokens"], r["trace_id"]))

    # Dynamic filter discovery across ALL datasets + per-dataset dependency hierarchy (zero hardcoded options)
    discovered_contexts = sorted({
        int(r["context_tokens"]) for r in unique_runs if str(r.get("context_tokens", "")).isdigit()
    })
    discovered_workloads = sorted({r["trace_id"] for r in unique_runs if r.get("trace_id")})
    discovered_prefetchers = sorted({r["prefetcher"] for r in unique_runs if r.get("prefetcher")})
    discovered_llcs = sorted({r["llc_capacity_mib"] for r in unique_runs if r.get("llc_capacity_mib")})

    dataset_order = ["m4_analysis", "extension_1024", "p15_prefetch", "m4_llc_study"]
    ordered_datasets = sorted(
        datasets.values(),
        key=lambda d: (dataset_order.index(d["id"]) if d["id"] in dataset_order else 99, d["title"]),
    )
    by_dataset = {}
    for d in ordered_datasets:
        d_runs = [r for r in d["runs"] if r.get("validation_status") == "Verified"]
        by_dataset[d["id"]] = {
            "contexts": sorted({int(r["context_tokens"]) for r in d_runs if str(r.get("context_tokens", "")).isdigit()}),
            "workloads": sorted({r["trace_id"] for r in d_runs if r.get("trace_id")}),
            "prefetchers": sorted({r["prefetcher"] for r in d_runs if r.get("prefetcher")}),
            "llc_capacities": sorted({r["llc_capacity_mib"] for r in d_runs if r.get("llc_capacity_mib")}),
            "matched_pairs_count": d["matched_pairs_count"],
        }

    context_cmp, context_err = _read_csv(root_path / "results/m4_study/context_comparison.csv")
    champsim_ready = (
        (root_path / ".cache/build/p15-simulator/1C.fullBW.baseline").exists()
        and (root_path / ".cache/build/p15-simulator/1C.fullBW.llc-large").exists()
    )
    active_job = job_manager.get() if job_manager else None
    active_analysis = job_manager.get_by_mode("analysis") if job_manager and hasattr(job_manager, "get_by_mode") else None
    traces = _load_trace_catalog(root=root_path)
    verified_run_ids = {r["run_id"] for r in unique_runs if r["validation_status"] == "Verified"}
    live_experiment = discover_live_experiment(
        root=root_path,
        verified_run_ids=verified_run_ids,
        trace_catalog=traces,
        job_manager=job_manager,
    )
    if live_experiment["is_running"]:
        system_state = "simulation_running"
    elif active_analysis and active_analysis.get("status") in ("Queued", "Running"):
        system_state = "analysis_running"
    else:
        system_state = "historical"

    verified_count = len(verified_run_ids)

    return {
        "version": version,
        "last_updated": last_updated,
        "system_state": system_state,
        "active_job": active_job,
        "active_analysis_job": active_analysis,
        "live_experiment": live_experiment,
        "datasets": datasets,
        "unique_runs": unique_runs,
        "rejected_runs": rejected_runs,
        "all_table_rows": [*unique_runs, *rejected_runs],
        "unique_prefetch_pairs": unique_prefetch_pairs,
        "unique_llc_pairs": unique_llc_pairs,
        "context_comparison": {
            "available": context_cmp is not None and len(context_cmp) > 0,
            "rows": context_cmp or [],
            "error": context_err,
        },
        "available_filters": {
            "datasets": [{"id": d["id"], "title": d["title"]} for d in ordered_datasets],
            "contexts": discovered_contexts,
            "workloads": discovered_workloads,
            "prefetchers": discovered_prefetchers,
            "llc_capacities": discovered_llcs,
            "by_dataset": by_dataset,
        },
        "traces": traces,
        "cpu_frequency_mhz": 4000,
        "champsim_binary_ready": champsim_ready,
        "completed_experiments_count": sum(1 for d in datasets.values() if d["available"] and d["matched_pairs_count"] > 0),
        "total_verified_runs": verified_count,
        "total_matched_pairs": len(unique_prefetch_pairs) + len(unique_llc_pairs),
        "total_rejected_attempts": len(rejected_runs),
    }


def generate_markdown_report(root=Path(".")):
    """Generate a downloadable Markdown report directly from live verified M4 outputs."""
    payload = load_dashboard_payload(root=root)
    pref_pairs = payload["unique_prefetch_pairs"]
    llc_pairs = payload["unique_llc_pairs"]
    lines = [
        "# LLM-CacheLab | M4 Live Performance Analysis Report",
        "",
        f"- **Generated from disk outputs:** `{payload['last_updated']}`",
        f"- **Verified unique runs:** {payload['total_verified_runs']}",
        f"- **Matched pairs:** {payload['total_matched_pairs']} ({len(pref_pairs)} prefetch pairs, {len(llc_pairs)} LLC capacity pairs)",
        f"- **Rejected / incomplete attempts:** {payload['total_rejected_attempts']}",
        "",
        "## 1. Prefetching Improvement Summary (Berti L1D + Pythia L2C vs. Disabled)",
        "",
    ]

    if pref_pairs:
        import math

        sum_base = sum(p["baseline_cycles"] for p in pref_pairs)
        sum_off = sum(p["off_cycles"] for p in pref_pairs)
        agg_red = ((sum_off - sum_base) / sum_off) * 100.0 if sum_off > 0 else 0.0
        gm_overall = math.exp(
            sum(math.log(p["conventional_speedup"]) for p in pref_pairs if p["conventional_speedup"] > 0) / len(pref_pairs)
        )
        mean_base_mpki = sum(p["baseline_mpki"] for p in pref_pairs if p["baseline_mpki"] is not None) / len(pref_pairs)
        mean_off_mpki = sum(p["off_mpki"] for p in pref_pairs if p["off_mpki"] is not None) / len(pref_pairs)
        mpki_diff = mean_base_mpki - mean_off_mpki
        helped = sum(1 for p in pref_pairs if p["helped"])
        hurt = sum(1 for p in pref_pairs if p["hurt"])
        no_chg = sum(1 for p in pref_pairs if p["no_change"])
        lines.extend([
            f"- **Aggregate cycle reduction (paired sum):** {agg_red:+.2f}% (`((Cycles Off - Cycles On) / Cycles Off) * 100`; positive = fewer cycles with prefetching)",
            f"- **Geometric mean simulated speedup (`Cycles Off / Cycles On`):** {gm_overall:.2f}x",
            f"- **Prefetching outcome (by CPU cycles):** {helped} helped / {hurt} hurt / {no_chg} no change (out of {len(pref_pairs)} matched pairs)",
            f"- **Mean MPKI:** {mean_off_mpki:.2f} (Prefetch Off) vs. {mean_base_mpki:.2f} (Prefetch On), change = {mpki_diff:+.2f} misses per 1,000 instructions",
            "",
            "| Context (tokens) | Pairs | Mean Cycles (Prefetch Off) | Mean Cycles (Prefetch On) | Cycles Saved (%) | Mean Speedup (Geomean) | MPKI Change |",
            "| ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ])
        depths = sorted({p["context_tokens"] for p in pref_pairs})
        for d in depths:
            grp = [p for p in pref_pairs if p["context_tokens"] == d]
            m_b = sum(p["baseline_cycles"] for p in grp) / len(grp)
            m_o = sum(p["off_cycles"] for p in grp) / len(grp)
            grp_red = ((sum(p["off_cycles"] for p in grp) - sum(p["baseline_cycles"] for p in grp)) / sum(p["off_cycles"] for p in grp)) * 100.0
            m_spd = math.exp(sum(math.log(p["conventional_speedup"]) for p in grp) / len(grp))
            m_mpki_chg = (sum(p["baseline_mpki"] - p["off_mpki"] for p in grp) / len(grp))
            lines.append(
                f"| {d:,} | {len(grp)} | {round(m_o):,} | {round(m_b):,} | {grp_red:+.2f}% | {m_spd:.2f}x | {m_mpki_chg:+.2f} |"
            )
    else:
        lines.append("No verified prefetching pairs found.")

    lines.extend(["", "## 2. 3 MiB vs. 6 MiB LLC Capacity Comparison", ""])
    if llc_pairs:
        lines.extend([
            "| Trace ID | Context | 3 MiB Cycles | 6 MiB Cycles | 3 MiB Misses | 6 MiB Misses | Speedup (3 MiB / 6 MiB) |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
        ])
        for p in llc_pairs:
            lines.append(
                f"| {p['trace_id']} | {p['context_tokens']:,} | {int(p['baseline_cycles']):,} | {int(p['llc_large_cycles']):,} | "
                f"{int(p['baseline_misses'] or 0):,} | {int(p['llc_large_misses'] or 0):,} | {p['llc_large_speedup']:.4f}x |"
            )
    else:
        lines.append("No verified LLC capacity pairs found.")

    lines.extend(["", "## 3. Validation Outcomes", ""])
    for ds in payload["datasets"].values():
        lines.append(f"- **{ds['title']}** (`{ds['rel_path']}`): {ds['coverage_line'] or ds['status']}")
        for issue in ds["issues"]:
            lines.append(f"  - Warning/Rejected: `{issue}`")

    return "\n".join(lines) + "\n"


def refresh_all_studies(root=Path(".")):
    """Re-run the existing M4 analysis pipelines to regenerate CSVs and plots."""
    root_path = Path(root)
    if root_path.resolve() == Path.cwd().resolve():
        run_pipeline(
            raw_dir=Path("results/raw"),
            manifest_path=Path("traces/manifest.csv"),
            output_dir=Path("results/m4_analysis"),
            plots_dir=Path("plots/m4_analysis"),
            run_ids=DEFAULT_RUN_IDS,
        )
        context_study.main()
        llc_study.run_llc_study()
    else:
        run_pipeline(
            raw_dir=root_path / "results/raw",
            manifest_path=root_path / "traces/manifest.csv",
            output_dir=root_path / "results/m4_analysis",
            plots_dir=root_path / "plots/m4_analysis",
            run_ids=DEFAULT_RUN_IDS,
        )
        llc_study.run_llc_study(
            raw_dir=root_path / "results/p15/raw",
            manifest_path=root_path / "results/p15/manifest.csv",
            output_dir=root_path / "results/m4_llc_study",
            plots_dir=root_path / "plots/m4_llc_study",
        )
    return load_dashboard_payload(root=root_path)


def build_job_command(params, root_path=Path(".")):
    """Map dashboard experiment parameters to a real project command (never faked)."""
    mode = params.get("mode", "analysis")
    experiment = params.get("experiment", "prefetch")
    context = params.get("context", "all")
    llc_cap = params.get("llc_capacity", "3mib")
    trace_id = params.get("trace_id", "")

    if mode == "simulate":
        if experiment == "llc_capacity" or llc_cap == "compare":
            return [sys.executable, "-m", "experiments.m4_llc_capacity", "run"], (
                "Live ChampSim LLC capacity simulation (3 MiB vs 6 MiB)"
            )
        variant = "off" if params.get("variant") == "off" else "baseline"
        chosen_trace = trace_id or ("long-decode-p01" if context == "2048" else "short-decode-p01")
        manifest = (
            "results/p15/manifest.csv"
            if chosen_trace.startswith("p15-")
            else ("results/extension-1024/manifest.csv" if chosen_trace.startswith("middle-") else "traces/manifest.csv")
        )
        cmd = [
            sys.executable,
            "-m",
            "experiments.run",
            chosen_trace,
            variant,
            f"live-{chosen_trace}-{variant}",
            "--manifest",
            manifest,
            "--raw",
            "results/m4_live/raw",
        ]
        return cmd, f"Live ChampSim simulation ({chosen_trace}, {variant})"

    if mode == "analysis":
        llc_filter = str(params.get("llc") or "all")
        if experiment == "m4_llc_study" and llc_filter not in ("all", "compare", ""):
            raise ValueError(
                f"3 MiB vs. 6 MiB LLC capacity analysis requires both LLC sizes (currently filtered to {llc_filter}). "
                'Select "All LLC Capacities (Compare)" in LLC Capacity.'
            )
        if llc_filter == "6 MiB" and experiment != "m4_llc_study":
            raise ValueError(
                "No Prefetch Off runs exist at 6 MiB LLC. Select '3 MiB' for Prefetch On vs. Off comparisons, "
                "or choose '3 MiB LLC vs 6 MiB LLC Capacity Study' with 'All LLC Capacities (Compare)'."
            )

    if experiment in ("llc_capacity", "m4_llc_study") or llc_cap == "compare":
        return [sys.executable, "analysis/run_analysis.py", "--study", "llc"], (
            "M4 LLC Capacity Analysis (3 MiB vs 6 MiB on saved ChampSim logs)"
        )
    if experiment == "m4_live" or params.get("dataset") == "m4_live":
        manifest = (
            "results/p15/manifest.csv"
            if trace_id.startswith("p15-")
            else ("results/extension-1024/manifest.csv" if trace_id.startswith("middle-") else "traces/manifest.csv")
        )
        return [
            sys.executable,
            "analysis/run_analysis.py",
            "--raw",
            "results/m4_live/raw",
            "--manifest",
            manifest,
            "--output",
            "results/m4_live_analysis",
            "--plots",
            "plots/m4_live_analysis",
        ], "M4 Python Analysis for newly captured simulation runs (results/m4_live/raw)"
    if trace_id and trace_id.startswith("middle-"):
        return [
            sys.executable,
            "analysis/run_analysis.py",
            "--raw",
            "results/extension-1024/raw",
            "--manifest",
            "results/extension-1024/manifest.csv",
            "--output",
            "results/m4_study/extension_1024",
            "--plots",
            "plots/m4_study/extension_1024",
            "--run-ids",
            "middle-baseline-p01",
            "middle-off-p01",
        ], "M4 Python Analysis for middle-decode-p01 (1,024 tokens, Prefetch On vs Prefetch Off)"
    if trace_id and trace_id.startswith("p15-") and experiment != "m4_llc_study":
        rids = [f"p15-{d}-{p}-{v}" for d in ("short", "middle", "long") for p in ("p01", "p02", "p03", "p04", "p05") for v in ("baseline", "off")]
        return [
            sys.executable,
            "analysis/run_analysis.py",
            "--raw",
            "results/p15/raw",
            "--manifest",
            "results/p15/manifest.csv",
            "--output",
            "results/m4_study/p15_prefetch",
            "--plots",
            "plots/m4_study/p15_prefetch",
            "--run-ids",
            *rids,
        ], f"M4 Python Analysis for P15 Prefetch ({trace_id})"
    if experiment in ("context_study", "all") or (context == "all" and experiment not in ("m4_analysis", "extension_1024", "p15_prefetch", "prefetch")):
        return [sys.executable, "analysis/run_analysis.py", "--study", "all"], (
            "Full M4 Python Analysis Suite (Pilot + Context Length + LLC Capacity)"
        )
    if experiment == "p15_prefetch":
        rids = [f"p15-{d}-{p}-{v}" for d in ("short", "middle", "long") for p in ("p01", "p02", "p03", "p04", "p05") for v in ("baseline", "off")]
        return [
            sys.executable,
            "analysis/run_analysis.py",
            "--raw",
            "results/p15/raw",
            "--manifest",
            "results/p15/manifest.csv",
            "--output",
            "results/m4_study/p15_prefetch",
            "--plots",
            "plots/m4_study/p15_prefetch",
            "--run-ids",
            *rids,
        ], "M4 Python Analysis for P15 Prefetch (all 30 matched runs)"
    if experiment == "extension_1024" or context == "1024":
        return [
            sys.executable,
            "analysis/run_analysis.py",
            "--raw",
            "results/extension-1024/raw",
            "--manifest",
            "results/extension-1024/manifest.csv",
            "--output",
            "results/m4_study/extension_1024",
            "--plots",
            "plots/m4_study/extension_1024",
            "--run-ids",
            "middle-baseline-p01",
            "middle-off-p01",
        ], "M4 Python Analysis for 1,024-token extension (Prefetch On vs Prefetch Off)"

    if params.get("output_dir"):
        run_ids = (
            ["short-baseline-p01", "short-off-p01"]
            if context == "512"
            else (["long-baseline-p01", "long-off-p01"] if context == "2048" else list(DEFAULT_RUN_IDS))
        )
    else:
        run_ids = list(DEFAULT_RUN_IDS)
    cmd = [sys.executable, "analysis/run_analysis.py", "--run-ids", *run_ids]
    if params.get("output_dir"):
        cmd.extend(["--output", str(params["output_dir"])])
    if params.get("plots_dir"):
        cmd.extend(["--plots", str(params["plots_dir"])])
    return cmd, f"M4 Pilot Analysis ({', '.join(run_ids)})"


class JobManager:
    """Thread-safe subprocess runner separating live simulation execution and dataset analysis."""

    def __init__(self, root_dir=Path(".")):
        self.root_dir = Path(root_dir)
        self._lock = threading.Lock()
        self._jobs = {}
        self._procs = {}
        self._active_id = None
        self._last_by_mode = {"simulate": None, "analysis": None}

    def _serialize(self, job):
        end_ts = job["finished_at"] if job["finished_at"] is not None else time.time()
        return {
            **job,
            "logs": list(job["logs"]),
            "elapsed_seconds": round(max(0.0, end_ts - job["started_at"]), 1),
            "started_at_iso": datetime.fromtimestamp(job["started_at"]).strftime("%Y-%m-%d %H:%M:%S"),
        }

    def start(self, params):
        with self._lock:
            mode = "simulate" if params.get("mode") == "simulate" else "analysis"
            prev_mode_id = self._last_by_mode.get(mode)
            if prev_mode_id and self._jobs[prev_mode_id]["status"] in ("Queued", "Running"):
                raise RuntimeError(f"Another {mode} job ({prev_mode_id}) is already active.")
            job_id = uuid.uuid4().hex[:8]
            cmd, label = build_job_command(params, self.root_dir)
            trace_id = params.get("trace_id") or ("long-decode-p01" if params.get("context") == "2048" else "short-decode-p01")
            variant = "off" if params.get("variant") == "off" else "baseline"
            run_id = (
                "m4-llc-capacity"
                if (mode == "simulate" and (params.get("experiment") == "llc_capacity" or params.get("llc_capacity") == "compare"))
                else (f"live-{trace_id}-{variant}" if mode == "simulate" else f"analysis-{params.get('experiment', 'all')}")
            )
            job = {
                "id": job_id,
                "label": label,
                "run_id": run_id,
                "mode": mode,
                "config": params,
                "command": " ".join(cmd),
                "status": "Queued",
                "stage": "Queued",
                "progress_pct": None,
                "logs": [f"[QUEUED] {label}", f"[CMD] {' '.join(cmd)}"],
                "started_at": time.time(),
                "finished_at": None,
                "exit_code": None,
            }
            self._jobs[job_id] = job
            self._active_id = job_id
            self._last_by_mode[mode] = job_id

        thread = threading.Thread(target=self._run_worker, args=(job_id, cmd), daemon=True)
        thread.start()
        return self.get(job_id)

    def _run_worker(self, job_id, cmd):
        with self._lock:
            job = self._jobs[job_id]
            if job["status"] == "Stopped":
                return
            job["status"] = "Running"
            job["stage"] = "Running subprocess"
            job["logs"].append("[RUNNING] Executing subprocess...")

        try:
            proc = subprocess.Popen(
                cmd,
                cwd=str(self.root_dir),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            with self._lock:
                self._procs[job_id] = proc

            if proc.stdout is not None:
                try:
                    for line in proc.stdout:
                        cleaned = line.rstrip()
                        if cleaned:
                            with self._lock:
                                job = self._jobs[job_id]
                                job["logs"].append(cleaned)
                                if cleaned.startswith("Warmup complete"):
                                    job["stage"] = "Warmup Complete"
                                    job["progress_pct"] = 10.0
                                elif cleaned.startswith("Heartbeat CPU 0 instructions:"):
                                    m_hb = HEARTBEAT_RE.match(cleaned)
                                    if m_hb:
                                        inst = int(m_hb.group(1))
                                        job["stage"] = f"Heartbeat ({inst:,} inst)"
                                        job["progress_pct"] = round(min(99.9, ((100_000 + inst) / 1_000_000) * 100.0), 1)
                                elif cleaned.startswith("Simulation complete"):
                                    job["stage"] = "Simulation Complete"
                                    job["progress_pct"] = 100.0
                finally:
                    proc.stdout.close()

            rc = proc.wait()
            with self._lock:
                job = self._jobs[job_id]
                self._procs.pop(job_id, None)
                job["exit_code"] = rc
                job["finished_at"] = time.time()
                if job["status"] != "Stopped":
                    job["status"] = "Completed" if rc == 0 else "Failed"
                    job["stage"] = job["status"]
                    if rc == 0 and job["mode"] == "simulate":
                        job["progress_pct"] = 100.0
                    job["logs"].append(f"[{job['status'].upper()}] Exit code {rc}")
        except Exception as exc:
            with self._lock:
                job = self._jobs[job_id]
                self._procs.pop(job_id, None)
                job["finished_at"] = time.time()
                if job["status"] != "Stopped":
                    job["status"] = "Failed"
                    job["stage"] = "Failed"
                    job["logs"].append(f"[ERROR] {exc}")

    def stop(self, job_id=None):
        with self._lock:
            target = job_id or self._active_id
            if not target or target not in self._jobs:
                return None
            job = self._jobs[target]
            proc = self._procs.get(target)
            if job["status"] in ("Queued", "Running"):
                job["status"] = "Stopped"
                job["stage"] = "Stopped"
                job["finished_at"] = time.time()
                job["logs"].append("[STOPPED] Terminated by user request.")
                if proc is not None:
                    proc.terminate()
            return self._serialize(job)

    def get(self, job_id=None):
        with self._lock:
            target = job_id or self._active_id
            if not target or target not in self._jobs:
                return None
            return self._serialize(self._jobs[target])

    def get_by_mode(self, mode):
        with self._lock:
            target = self._last_by_mode.get(mode)
            if not target or target not in self._jobs:
                return None
            return self._serialize(self._jobs[target])


def make_handler(root_dir=Path("."), static_dir=STATIC_DIR, job_manager=None):
    """Create an HTTP handler bound to a workspace root and static dashboard folder."""
    root_path = Path(root_dir)
    static_path = Path(static_dir)
    jobs = job_manager or JobManager(root_dir=root_path)

    class DashboardHandler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(static_path), **kwargs)

        def log_message(self, format, *args):
            pass

        def end_headers(self):
            # Prevent stale cached index.html / app.js / style.css mismatches across restarts
            self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
            self.send_header("Pragma", "no-cache")
            super().end_headers()

        def _send_json(self, status, payload):
            body = json.dumps(payload, ensure_ascii=True).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _read_json_body(self):
            length = int(self.headers.get("Content-Length") or 0)
            if length <= 0:
                return {}
            raw = self.rfile.read(length)
            return json.loads(raw.decode("utf-8"))

        def do_GET(self):
            parsed = urlparse(self.path)
            if parsed.path == "/api/dashboard":
                self._send_json(HTTPStatus.OK, load_dashboard_payload(root=root_path, job_manager=jobs))
                return

            if parsed.path == "/api/poll":
                query = parse_qs(parsed.query)
                since = (query.get("since") or [""])[0]
                since_live = (query.get("live_since") or [""])[0]
                version, last_updated = compute_data_fingerprint(root_path)
                active_job = jobs.get()
                active_sim = jobs.get_by_mode("simulate")
                active_analysis = jobs.get_by_mode("analysis")
                traces = _load_trace_catalog(root=root_path)
                verified_ids = set()
                for _, folder in discover_dataset_dirs(root_path):
                    s_rows, _ = _read_csv(folder / "summary.csv")
                    for sr in (s_rows or []):
                        if sr.get("cycles") and sr.get("measured_instructions") and not (sr.get("counter_note") or "").strip():
                            verified_ids.add(sr.get("run_id", ""))
                live_state = discover_live_experiment(
                    root=root_path,
                    verified_run_ids=verified_ids,
                    trace_catalog=traces,
                    job_manager=jobs,
                )
                if live_state["is_running"]:
                    state_label = "Live simulation running"
                elif active_analysis and active_analysis.get("status") in ("Queued", "Running"):
                    state_label = "Analysis job running"
                elif since and since != version:
                    state_label = "New results available"
                else:
                    state_label = "Historical Results"
                self._send_json(HTTPStatus.OK, {
                    "version": version,
                    "changed": bool(since and since != version),
                    "live_fingerprint": live_state["live_fingerprint"],
                    "live_changed": bool(since_live and since_live != live_state["live_fingerprint"]),
                    "last_updated": last_updated,
                    "state_label": state_label,
                    "active_job": active_job,
                    "active_simulation": active_sim,
                    "active_analysis": active_analysis,
                    "live_experiment": live_state,
                })
                return

            if parsed.path == "/api/jobs/status":
                query = parse_qs(parsed.query)
                job_id = (query.get("id") or [None])[0]
                job = jobs.get(job_id)
                if job is None:
                    self._send_json(HTTPStatus.OK, {"status": "Idle", "logs": []})
                    return
                self._send_json(HTTPStatus.OK, job)
                return

            if parsed.path == "/api/report":
                query = parse_qs(parsed.query)
                fmt = (query.get("format") or ["pdf"])[0].lower()
                if fmt == "md":
                    report_md = generate_markdown_report(root=root_path).encode("utf-8")
                    self.send_response(HTTPStatus.OK)
                    self.send_header("Content-Type", "text/markdown; charset=utf-8")
                    self.send_header("Content-Disposition", 'attachment; filename="LLM-CacheLab-M4-Report.md"')
                    self.send_header("Content-Length", str(len(report_md)))
                    self.end_headers()
                    self.wfile.write(report_md)
                    return

                filters = {
                    "dataset": (query.get("dataset") or ["all"])[0],
                    "context": (query.get("context") or ["all"])[0],
                    "workload": (query.get("workload") or ["all"])[0],
                    "prefetch": (query.get("prefetch") or ["all"])[0],
                    "llc": (query.get("llc") or ["all"])[0],
                }
                payload = load_dashboard_payload(root=root_path, job_manager=jobs)
                pdf_bytes = build_pdf_report_bytes(payload, filters=filters)
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "application/pdf")
                self.send_header("Content-Disposition", 'attachment; filename="LLM-CacheLab-Report.pdf"')
                self.send_header("Content-Length", str(len(pdf_bytes)))
                self.end_headers()
                self.wfile.write(pdf_bytes)
                return

            if parsed.path == "/api/export":
                query = parse_qs(parsed.query)
                name = (query.get("name") or ["m4_analysis"])[0]
                dataset_map = {Path(rel).name if rel != "." else "root": folder for rel, folder in discover_dataset_dirs(root_path)}
                if name == "context_comparison":
                    csv_path = root_path / "results/m4_study/context_comparison.csv"
                    download_name = "m4_context_comparison.csv"
                elif name in dataset_map:
                    csv_path = dataset_map[name] / "summary.csv"
                    download_name = f"m4_{name}_summary.csv"
                else:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": f"Unknown export target: {name!r}"})
                    return

                if not csv_path.exists():
                    self._send_json(
                        HTTPStatus.NOT_FOUND,
                        {"error": f"Summary CSV not found: {csv_path.as_posix()}"},
                    )
                    return

                data = csv_path.read_bytes()
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/csv; charset=utf-8")
                self.send_header("Content-Disposition", f'attachment; filename="{download_name}"')
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return

            super().do_GET()

        def do_POST(self):
            parsed = urlparse(self.path)
            if parsed.path == "/api/refresh":
                try:
                    payload = refresh_all_studies(root=root_path)
                    self._send_json(HTTPStatus.OK, payload)
                except Exception as exc:
                    self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(exc)})
                return

            if parsed.path == "/api/jobs/start":
                try:
                    params = self._read_json_body()
                    job = jobs.start(params)
                    self._send_json(HTTPStatus.ACCEPTED, job)
                except RuntimeError as exc:
                    self._send_json(HTTPStatus.CONFLICT, {"error": str(exc)})
                except Exception as exc:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return

            if parsed.path == "/api/jobs/stop":
                try:
                    params = self._read_json_body()
                    job = jobs.stop(params.get("id"))
                    if job is None:
                        self._send_json(HTTPStatus.NOT_FOUND, {"error": "No matching job to stop"})
                        return
                    self._send_json(HTTPStatus.OK, job)
                except Exception as exc:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Endpoint not found"})

    return DashboardHandler


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1", help="Bind address (default 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8050, help="Port to serve dashboard (default 8050)")
    parser.add_argument("--root", type=Path, default=Path("."), help="Repository root containing results/")
    args = parser.parse_args(argv)

    handler = make_handler(root_dir=args.root, static_dir=STATIC_DIR)
    server = ThreadingHTTPServer((args.host, args.port), handler)
    print(f"LLM-CacheLab Live Performance Analysis Dashboard running at http://{args.host}:{args.port}/")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down dashboard server.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())

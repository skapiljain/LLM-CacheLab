# Product Requirements Document (PRD): LLM-CacheLab M4 Performance Analysis & Live Experimental Dashboard

- **Project:** LLM-CacheLab
- **Component:** M4 Cache Performance Analysis Pipeline & Live Experimental Dashboard
- **Branch Scope:** `shreya` (additive M4 contribution; preserves `main`, `v1`, and M1–M3 shared artifacts)
- **Target Audience:** Project evaluators, architecture course instructors, and LLM-CacheLab team members (M1–M4)

---

## 1. Problem Statement

Evaluating CPU cache behavior during Small Language Model (SLM) inference requires parsing raw ChampSim simulator logs, enforcing trace-level fairness checks across experimental configurations, computing microarchitectural metrics deterministically, and presenting verified results clearly. Manually copying numbers from simulator `stdout.log` or `stats.json` files risks reporting incomplete warm-up runs, pairing mismatched traces, or cherry-picking context windows.

The M4 contribution solves this by delivering:
1. A validated, deterministic Python analysis pipeline (`analysis/m4_contrib/` + `analysis/run_analysis.py`) that parses real ChampSim outputs, enforces strict pairing invariants, generates audited CSVs and Matplotlib plots, and supports both prefetching and LLC capacity studies.
2. A local Live Experimental Performance Analysis Dashboard (`analysis/dashboard_server.py` + `analysis/dashboard/`) that auto-discovers verified M4 outputs on disk, renders interactive comparisons across all available context lengths, and provides a downloadable audit report without ever fabricating synthetic data.

---

## 2. Goals & Non-Goals

### 2.1 Primary Goals
- **Deterministic Counter Extraction:** Parse real ChampSim `stats.json` (`Simulation` ROI counters), `stdout.log`, `config.json`, `run.json`, and `manifest.csv` without inventing counters or modifying simulator outputs.
- **Strict Trace & Run Validation:** Enforce unique run IDs, zero-error completion checks, identical trace hashes, matching measured instruction windows, and distinct target configuration variants before computing any paired metric.
- **Multi-Study Evaluation:**
  - Pilot & extension baseline vs. prefetch-disabled runs (`short-baseline-p01`, `short-off-p01`, `middle-baseline-p01`, `middle-off-p01`, `long-baseline-p01`, `long-off-p01`).
  - Context-length sensitivity study (`512`, `1,024`, and `2,048` prompt tokens across setup-prefix and P15 compute windows).
  - LLC capacity sensitivity study (`3 MiB` vs. `6 MiB` LLC across matched P15 token-2 traces).
- **Live Unified Dashboard:** Automatically discover newly generated `results/**/summary.csv` datasets, compute a dataset SHA-256 fingerprint for lightweight polling, visualize CPU cycles, MPKI, IPC, speedup, and LLC capacity across all token lengths, and allow one-click export of the verified CSV and Markdown audit report (`LLM-CacheLab-M4-Report.md`).

### 2.2 Non-Goals / Hard Constraints
- Do NOT modify `main` or `v1` branches, or overwrite teammates' existing files (`demo/`, `analysis/{metrics,report,plot,p15,diagnosis,roofline}.py`, `results/summary.csv`, `results/pairs.csv`, `plots/llc-misses.png`, `plots/prefetch-speedup.png`).
- Do NOT fabricate simulator logs, synthetic experimental findings, or interpolated live progress points.
- Do NOT download large language models or external trace datasets automatically.
- Do NOT hardcode fixed context lengths in the dashboard UI.

---

## 3. Target Users & User Stories

| Persona | Need | How M4 Satisfies It |
| --- | --- | --- |
| **M4 Contributor / Student** | Run one reproducible command to validate simulator runs, compute metrics, and generate viva-ready graphs and reports. | `python analysis/run_analysis.py --study all` runs all three studies and emits audited CSVs, `validation.txt`, and `.png` plots. |
| **Project Evaluator / Reviewer** | Inspect verified metrics, check rejection of invalid runs, compare context lengths and LLC capacities, and download a written audit report. | Live Dashboard (`http://127.0.0.1:8050/`) shows KPI overview, interactive charts across all discovered token lengths, validation logs, CSV export, and Markdown report download. |
| **M3 Simulator Engineer** | Understand why an attempt failed validation and plug in new runs (including new LLC capacity configs). | `validation.txt` lists exact rejection reasons (e.g., warmup overshoot); `configs/m4_llc_capacity/` and `experiments/m4_llc_capacity.py` provide ready-to-run 3 MiB / 6 MiB configs. |

---

## 4. Functional Requirements

### 4.1 ChampSim Parser & Metric Engine (`analysis/m4_contrib/parser.py`, `metrics.py`)
- **FR-1:** Extract `measured_instructions`, `simulated_cycles`, `llc_demand_accesses` (`LLC.LOAD` + `LLC.RFO` hits and misses), and `llc_demand_misses` from ChampSim ROI `stats.json` and cross-verify against `stdout.log`.
- **FR-2:** Detect configuration variants from `config.json` (`baseline` with L1D `berti` + L2C `pythia`, `off` with prefetchers disabled, and `llc-large` with `8192` LLC sets = 6 MiB vs. `4096` sets = 3 MiB).
- **FR-3:** Enforce integer validation (`require_int` rejects booleans, floats, strings, and negative values) and safe zero-denominator handling (`None` rather than division-by-zero crashes).
- **FR-4:** Compute:
  - `IPC = measured_instructions / simulated_cycles`
  - `LLC demand miss rate = llc_demand_misses / llc_demand_accesses`
  - `LLC demand MPKI = (1,000 × llc_demand_misses) / measured_instructions`
  - `Prefetch-off speedup (off_speedup) = baseline_cycles / off_cycles`
  - `Conventional prefetching speedup = off_cycles / baseline_cycles`
  - `LLC capacity speedup = llc_baseline_cycles / llc_large_cycles`

### 4.2 Pairing & Validation (`analysis/m4_contrib/pairing.py`)
- **FR-5:** Reject duplicate run IDs, missing/incomplete `stdout.log` or `stats.json`, missing counters, or non-zero failure states with clear diagnostic reasons.
- **FR-6:** Match pairs (`pair_runs` and `pair_llc_capacity_runs`) ONLY when both runs share the same `trace_hash` and `measured_instructions`, while differing on the studied axis (`baseline` vs. `off`, or `3 MiB` vs. `6 MiB`).
- **FR-7:** Emit human-readable validation summaries in `validation.txt`.

### 4.3 Multi-Study CLI & Static Plots (`analysis/run_analysis.py`, `pipeline.py`, `context_study.py`, `llc_study.py`, `plotting.py`)
- **FR-8:** Provide `python analysis/run_analysis.py --study {pilot,context,llc,all}` supporting custom `--raw`, `--manifest`, `--output`, `--plots`, and `--run-ids` flags.
- **FR-9:** Generate all Matplotlib (`Agg`) PNG plots strictly from saved CSV outputs (never inline hardcoded values).
- **FR-10:** Include `configs/m4_llc_capacity/` (`prepare.py`, `1C.fullBW.llc-3mib.json`, `1C.fullBW.llc-6mib.json`) and `experiments/m4_llc_capacity.py` with a safe `check` command that reports platform blockers on Windows rather than faking ChampSim execution.

### 4.4 Live Experimental Dashboard (`analysis/dashboard_server.py`, `analysis/dashboard/`)
- **FR-11 (Minimal Header):** Display title (`LLM-CacheLab | Live Performance Analysis`), overall status, last refresh timestamp, verified experiment/pair count, and manual refresh trigger—without embedding metric cards or comparisons inside the header.
- **FR-12 (Auto-Discovery & Polling):** Scan `results/**/summary.csv` and paired outputs dynamically, deduplicate runs/pairs across datasets, compute a SHA-256 data fingerprint, and poll `/api/poll?since=<fingerprint>` for live UI updates.
- **FR-13 (5-Dimension Filtering):** Filter all cards, tables, and charts dynamically by dataset/experiment, context length, workload/prompt, prefetcher setting, and LLC capacity.
- **FR-14 (Visualizations A–F):** Render interactive charts across all discovered token lengths: Cycles vs. Token Length, MPKI vs. Token Length, IPC vs. Token Length, Prefetch Speedup vs. Token Length (with `1.00x` reference line), 3 MiB vs. 6 MiB LLC Capacity comparison, and Cross-Run Timeline.
- **FR-15 (Results & Report Delivery):** Present the Prefetching Improvement Summary table (cycle reduction %, miss reduction %, speedup), Execution Time Savings & Theoretical Additional Tokens at the configured 4,000 MHz clock, searchable/sortable Detailed Results Table, CSV export (`/api/export`), and downloadable Markdown report (`/api/report` -> `LLM-CacheLab-M4-Report.md`).
- **FR-16 (Execution Control):** Allow triggering M4 analysis subprocesses (`POST /api/jobs/start`), polling live status (`GET /api/jobs/status`) including ChampSim `stdout.log` heartbeat parsing (`parse_stdout_checkpoints`), and safe stopping (`POST /api/jobs/stop`) while clearly distinguishing completed runs from active execution.

---

## 5. Non-Functional Requirements

- **Reproducibility:** Single CLI entrypoint (`python analysis/run_analysis.py --study all`) regenerates all CSVs, validation logs, and PNG plots on any machine with Python 3.11+ and `matplotlib`.
- **Standard-Library Backend:** `analysis/dashboard_server.py` uses Python standard library modules (`http.server`, `csv`, `json`, `hashlib`, `subprocess`, `threading`) so the dashboard runs cleanly without installing Node packages or heavy web frameworks.
- **Data Integrity:** Zero tolerance for fabricated metrics; missing traces or simulator binaries produce explicit empty states or blocker messages.
- **Testability:** Automated `unittest` suites (`analysis/tests/test_m4_contrib.py`, `analysis/tests/test_m4_dashboard.py`) must verify edge cases (duplicate run IDs, hash mismatches, window mismatches, zero denominators, incomplete logs, API polling, report downloads, and filter behavior) using isolated synthetic fixtures that never mix with real experimental outputs.

---

## 6. Acceptance Criteria

1. `python analysis/run_analysis.py --study all` completes with exit code `0` and produces verified CSVs, `validation.txt`, and `.png` charts in `results/m4_*` and `plots/m4_*`.
2. `python -m unittest discover -s analysis/tests -v` passes all unit tests (`20` tests across core M4 analysis and dashboard tests).
3. `node --check analysis/dashboard/app.js` reports zero JavaScript syntax errors.
4. `python -m analysis.dashboard_server --host 127.0.0.1 --port 8050` serves HTTP `200` on `/`, `/api/dashboard`, `/api/export`, and `/api/report`.
5. `git diff` confirms zero modifications to teammates' existing files and clean isolation on the `shreya` branch.

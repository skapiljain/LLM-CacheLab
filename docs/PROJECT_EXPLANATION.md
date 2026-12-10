# Project Explanation: LLM-CacheLab & M4 Performance Analysis Contribution

## 1. What LLM-CacheLab Studies

**LLM-CacheLab** is a computer architecture project investigating how CPU caches and hardware prefetchers behave during Small Language Model (SLM) inference on CPU.

When an LLM generates text on a CPU, two bottlenecks dominate memory performance:
1. **Prompt / Setup Prefix & KV-Cache Growth:** Longer context lengths (`512`, `1,024`, `2,048` tokens) expand the KV cache and attention working set stored in memory.
2. **Decode Token Generation:** During autoregressive decode, each newly generated token must read model weights and previously cached keys/values across a large memory footprint that exceeds private L1/L2 caches and spills toward the Last-Level Cache (LLC) and DRAM.

### Hardware & Simulation Stack (M1–M4 Team Split)
The team workload traces and simulations were captured using:
- **Model & Runtime (M1 — `workload/`):** `Qwen2.5-0.5B-Instruct` (`Q4_K_M`) running in `llama.cpp` (`b6500`) under Ubuntu 24.04.1 WSL on an Intel Core i9-13900H.
- **Binary Instrumentation (M2 — `traces/`):** Intel Pin (`4.4`, build `99977`) recording 900,000-instruction ROI decode traces with SHA-256 checksums in `manifest.csv`.
- **Cycle-Accurate Cache Simulation (M3 — `configs/`, `experiments/`, `results/`):** ChampSim configured as a 1-core `4,000 MHz` processor:
  - **L1D:** `64` sets × `12` ways (`48 KiB`), **Berti** prefetcher (baseline) or disabled (`off`)
  - **L2C:** `2,048` sets × `16` ways (`2 MiB`), **Pythia** prefetcher (baseline) or disabled (`off`)
  - **LLC:** `4,096` sets × `12` ways × `64 B` = **3 MiB** (`DRRIP` replacement, `35`-cycle hit latency, `no` LLC prefetcher), plus an expanded **6 MiB** (`8,192` sets × `12` ways × `64 B`) configuration
  - **DRAM:** 1 channel, `4,800 MT/s`
- **Cache Performance Analysis & Visualization (M4 — Shreya's Individual Contribution):** Parsing real ChampSim logs, enforcing run/pair validation invariants, computing microarchitectural metrics across context lengths and LLC capacities, writing reproducible analysis scripts and documentation, and building the live interactive dashboard.

---

## 2. How the M4 Analysis Pipeline Works

Every analysis run follows a strict four-stage pipeline implemented in [`analysis/m4_contrib/`](../analysis/m4_contrib/) and invoked through [`analysis/run_analysis.py`](../analysis/run_analysis.py):

1. **Parsing ([`parser.py`](../analysis/m4_contrib/parser.py)):**
   - Reads `manifest.csv` metadata (trace ID, context tokens, trace SHA-256 hash).
   - Inspects ChampSim `stats.json` (specifically the `Simulation` ROI `cores[0]` cycles/instructions and `LLC.LOAD` + `LLC.RFO` demand hit/miss arrays), `stdout.log` completion messages, `config.json` cache/prefetch geometry, and `run.json` trace hashes.
2. **Validation & Fair Pairing ([`pairing.py`](../analysis/m4_contrib/pairing.py)):**
   - Rejects runs with duplicate run IDs, missing or incomplete logs, or invalid integer counters.
   - Pairs two simulator runs ONLY if they replayed the **exact same `trace_hash`** and **exact same `measured_instructions` window** (`900,000` instructions), isolating a single independent variable (either prefetching `baseline` vs. `off`, or LLC capacity `3 MiB` vs. `6 MiB`).
   - For example, `short-baseline-p01/attempt-001` (warmup `100,003` instructions) and `short-off-p01/attempt-001` (warmup `100,005` instructions) are automatically flagged and rejected due to warmup overshoot, while clean `attempt-002` runs pass.
3. **Metric Computation ([`metrics.py`](../analysis/m4_contrib/metrics.py)):**
   - **IPC** = `measured_instructions / simulated_cycles`
   - **LLC Demand Miss Rate** = `llc_demand_misses / llc_demand_accesses`
   - **LLC Demand MPKI** = `(1,000 × llc_demand_misses) / measured_instructions`
   - **Prefetch-off Speedup (`off_speedup`)** = `baseline_cycles / off_cycles` (values `< 1.00×` mean prefetching disabled was slower, i.e., baseline prefetching won)
   - **Conventional Prefetching Speedup** = `off_cycles / baseline_cycles` (values `> 1.00×` mean prefetching enabled finished faster)
   - **LLC Capacity Speedup** = `llc_3mib_cycles / llc_6mib_cycles`
4. **CSV, Plot & Dashboard Delivery ([`plotting.py`](../analysis/m4_contrib/plotting.py), [`dashboard_server.py`](../analysis/dashboard_server.py)):**
   - Saves verified rows and matched pairs into `results/m4_analysis/`, `results/m4_study/`, and `results/m4_llc_study/`.
   - Renders high-DPI Matplotlib PNG charts strictly from saved CSVs (`plots/m4_analysis/`, `plots/m4_study/`, `plots/m4_llc_study/`).
   - Serves the unified Live Performance Analysis Dashboard at `http://127.0.0.1:8050/`, auto-discovering all CSV studies, deduplicating runs (`51` unique runs across `18` prefetch pairs and `15` LLC pairs), rendering interactive multi-token graphs (Graphs A–F), computing cycle/time savings at `4,000 MHz`, and exporting both CSV summaries and a Markdown audit report (`LLM-CacheLab-M4-Report.md`).

---

## 3. Verified Experimental Findings

Across all deduplicated simulator runs currently verified in the repository (`51` unique runs, `2` rejected overshot attempts):

### 3.1 Context Length Study (`512` vs. `1,024` vs. `2,048` Tokens — Baseline vs. Prefetching Disabled)
1. **Pilot + 1,024 Setup-Prefix Windows (`p01`, 3 pairs):**
   - `512` tokens: `752,152` baseline cycles (`IPC 1.1966`, `MPKI 6.2567`) vs. `981,845` off cycles (`IPC 0.9166`, `MPKI 9.4956`) -> `off_speedup = 0.7661×`, baseline speedup **`1.3054×`** (`23.39%` cycle reduction).
   - `1,024` tokens: `754,760` baseline cycles (`IPC 1.1924`, `MPKI 6.5422`) vs. `975,795` off cycles (`IPC 0.9223`, `MPKI 9.4800`) -> `off_speedup = 0.7735×`, baseline speedup **`1.2929×`** (`22.65%` cycle reduction).
   - `2,048` tokens: `772,402` baseline cycles (`IPC 1.1652`, `MPKI 6.3611`) vs. `979,201` off cycles (`IPC 0.9191`, `MPKI 9.5578`) -> `off_speedup = 0.7888×`, baseline speedup **`1.2677×`** (`21.12%` cycle reduction).
2. **P15 Token-2 Compute Windows (`p01`–`p05`, 15 pairs):**
   - `512` tokens (`n=5`): MPKI drops from `13.1944` (off) to `3.8322` (baseline); `off_speedup = 0.6827×`, baseline speedup **`1.4648×`** (`31.73%` cycle reduction).
   - `1,024` tokens (`n=5`): MPKI drops from `19.3002` (off) to `5.6953` (baseline); `off_speedup = 0.6292×`, baseline speedup **`1.5893×`** (`37.08%` cycle reduction).
   - `2,048` tokens (`n=5`): MPKI drops from `30.5631` (off) to `9.3304` (baseline); `off_speedup = 0.5690×`, baseline speedup **`1.7573×`** (`43.09%` cycle reduction).

**Interpretation:** Hardware prefetching (Berti L1D + Pythia L2C) improves performance at every measured context length. Its benefit grows dramatically with context length on active token-2 compute windows (from `1.4648×` at `512` tokens to `1.7573×` at `2,048` tokens), because streaming across larger KV-cache footprints raises off-prefetcher LLC MPKI sharply (`13.19` -> `30.56`), giving prefetchers much more memory latency to hide.

### 3.2 LLC Capacity Study (`3 MiB` vs. `6 MiB` — 15 Matched P15 Pairs)
- `512` tokens (`n=5`): Mean cycles stay flat (`517,825.6 -> 517,825.6`), mean misses stay flat (`3,449.0 -> 3,449.0`), geomean speedup **`1.000000×`**.
- `1,024` tokens (`n=5`): Mean cycles stay flat (`588,697.4 -> 588,697.4`), mean misses `5,125.8 -> 5,125.6`, geomean speedup **`1.000000×`**.
- `2,048` tokens (`n=5`): Mean cycles shift slightly from `721,294.6` to `721,449.0`, mean misses `8,397.4 -> 8,397.6`, geomean speedup **`0.999789×`**.

**Interpretation:** Doubling the LLC from `3 MiB` to `6 MiB` yields virtually **zero performance improvement** (`~1.000×`) across all three context lengths. Why? Because `Qwen2.5-0.5B-Instruct` quantized weights and KV scans stream linearly past `6 MiB` without fitting inside the doubled LLC, so spatial prefetching matters far more than doubling mid-sized LLC capacity in these `900,000`-instruction decode windows.

---

## 4. Key Architecture & File Map (M4 Contribution)

| Area | Files | Purpose |
| --- | --- | --- |
| **Core Analysis Package** | `analysis/m4_contrib/{parser,metrics,pairing,plotting,pipeline,context_study,llc_study}.py` | ChampSim parsing, strict trace/window validation, metric formulas, Matplotlib plot generation, multi-study aggregation. |
| **Unified CLI** | [`analysis/run_analysis.py`](../analysis/run_analysis.py) | Single command to run `--study pilot`, `context`, `llc`, or `all`. |
| **LLC Experiment Runner** | [`configs/m4_llc_capacity/`](../configs/m4_llc_capacity/), [`experiments/m4_llc_capacity.py`](../experiments/m4_llc_capacity.py) | Standalone 3 MiB vs. 6 MiB simulator configs and runner with Windows binary-check guard. |
| **Live Dashboard** | [`analysis/dashboard_server.py`](../analysis/dashboard_server.py), [`analysis/dashboard/{index.html,style.css,app.js}`](../analysis/dashboard/index.html) | Local HTTP API + reactive single-page dashboard with auto-discovery, polling, filtering, charts, CSV export, and Markdown report download. |
| **Outputs & Plots** | `results/m4_analysis/`, `results/m4_study/`, `results/m4_llc_study/`, `plots/m4_*` | Audited CSVs, `validation.txt` reports, and PNG figures. |
| **Tests & Docs** | `analysis/tests/test_m4_{contrib,dashboard}.py`, [`M4_HANDOVER.md`](../M4_HANDOVER.md), `docs/m4-*.md`, `docs/PRD.md`, `docs/PROJECT_EXPLANATION.md` | Unit tests, handover instructions, research notes, demo guide, PRD, and full explanation. |

---

## 5. How to Reproduce & Run

```powershell
# 1. Run the complete M4 Python analysis pipeline (regenerates CSVs, validation logs, and PNG plots)
python analysis/run_analysis.py --study all

# 2. Run all M4 automated unit tests (parser, validation, formulas, plotting, dashboard API/filtering)
python -m unittest discover -s analysis/tests -v

# 3. Check 3 MiB vs. 6 MiB LLC simulation readiness (builds/runs ChampSim under Ubuntu/WSL x86-64)
python -m experiments.m4_llc_capacity check

# 4. Launch the unified Live Performance Analysis Dashboard
python -m analysis.dashboard_server --host 127.0.0.1 --port 8050
# Open http://127.0.0.1:8050/ in a browser
```

---

## 6. Known Limitations

1. **Short 900,000-Instruction Windows:** Each ChampSim trace replays `900,000` decode instructions after a `100,000`-instruction warm-up; steady-state behavior over millions of decode steps is outside this window.
2. **Trace Execution Platform:** Generating new raw ChampSim logs via `experiments/m4_llc_capacity.py` requires the Linux/WSL x86-64 `.cache/build/p15-simulator` binary (on Windows host, the `check` command cleanly reports that blocker while Python analysis runs natively on existing simulator logs).
3. **Model Scale:** Results reflect `Qwen2.5-0.5B-Instruct (Q4_K_M)`; larger multi-billion-parameter models may exhibit different LLC hit sensitivity.

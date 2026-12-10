# M4 Python Cache Performance Analysis (`analysis/m4_contrib`)

This module implements Shreya's M4 contribution for **LLM-CacheLab**: parsing ChampSim CPU cache simulation logs, verifying trace pairs and instruction windows, computing cache and performance metrics, exporting structured CSV tables, and generating Matplotlib plots.

## What This Module Does

1. Reads ChampSim output logs (`stats.json`, `stdout.log`, `config.json`, `run.json`) under `results/raw/<run_id>/attempt-*/` and cross-checks metadata against `traces/manifest.csv`.
2. Targets the team's four agreed pilot run IDs (`short-baseline-p01`, `short-off-p01`, `long-baseline-p01`, `long-off-p01`) without assuming all four exist.
3. Validates SHA-256 checksums, completion status, requested vs. retired instruction windows, and config differences (`configs/resolve.py`).
4. Flags incomplete runs, missing counters, duplicate run IDs / attempts, zero denominators, and mismatched trace pairs.
5. Outputs clean CSV tables and two Matplotlib figures generated directly from those CSV files.

## How to Run

Run the complete pipeline with one command from the repository root (Python 3.11+ with `matplotlib`):

```bash
python analysis/run_analysis.py
```

Or run as a Python module:

```bash
python -m analysis.run_analysis
```

Optional flags:

- `--raw results/raw`: Path to raw ChampSim run directories
- `--manifest traces/manifest.csv`: Path to trace manifest CSV
- `--output results/m4_analysis`: Output directory for CSVs and validation log
- `--plots plots/m4_analysis`: Output directory for PNG figures
- `--run-ids ...`: Override the default run IDs
- `--discover-all`: Scan every run directory under `--raw`

Run the unit and synthetic-fixture tests:

```bash
python -m unittest discover -s analysis/tests -p "test_m4_contrib.py" -v
```

## Required Input Files

- `results/raw/<run_id>/attempt-XXX/run.json` — run status, trace ID, trace SHA-256, context length, requested window, checksums
- `results/raw/<run_id>/attempt-XXX/config.json` — resolved ChampSim configuration (`L1D`, `L2C`, `LLC` prefetchers)
- `results/raw/<run_id>/attempt-XXX/stats.json` — ChampSim JSON phase list (`name == "Simulation"`, `roi.cores[0]`, `roi.LLC.LOAD`, `roi.LLC.RFO`)
- `results/raw/<run_id>/attempt-XXX/stdout.log` — ChampSim console output (`Warmup complete CPU 0 ...`, `Simulation complete CPU 0 ...`)
- `traces/manifest.csv` — M2 trace manifest for metadata and SHA-256 cross-checking

## Output CSV Format

1. **`results/m4_analysis/summary.csv`** (one row per verified simulation run):
   - Identifiers & metadata: `run_id`, `trace_id`, `sha256`, `source`, `model_id`, `prompt_id`, `context_tokens`, `window`, `complete_measured_tokens`, `variant`, `simulator_commit`, `simulator_patch_sha256`
   - Window & raw counters: `requested_warmup_instructions`, `warmup_instructions`, `requested_measured_instructions`, `measured_instructions`, `cycles`, `cache_level`, `demand_accesses`, `demand_misses`
   - Computed metrics: `demand_miss_rate`, `ipc`, `demand_mpki`, `cycles_per_token`, `demand_misses_per_token`
   - Diagnostics & provenance: `counter_note`, `raw_log`, `stats_path`
2. **`results/m4_analysis/pairs.csv`** (one row per matched baseline/off trace pair):
   - `trace_id`, `sha256`, `context_tokens`, `baseline_run_id`, `off_run_id`, `baseline_cycles`, `off_cycles`, `off_speedup`, `baseline_ipc`, `off_ipc`, `baseline_mpki`, `off_mpki`
3. **`results/m4_analysis/validation.txt`**:
   - Summary coverage line plus every detected incomplete attempt, duplicate run/attempt, missing counter, or mismatch.

## Graph Generation

`python analysis/run_analysis.py` automatically generates both Matplotlib figures strictly from `results/m4_analysis/summary.csv` and `results/m4_analysis/pairs.csv`:

- `plots/m4_analysis/context_vs_llc_mpki.png` — Context length (prompt tokens) vs. LLC demand misses per 1,000 instructions (baseline and prefetch-off).
- `plots/m4_analysis/prefetch_speedup.png` — Baseline vs. prefetch-off simulated speedup (`baseline_cycles / off_cycles`) for each matched trace.

## Metric Formulas

- **IPC** $= \dfrac{\text{measured instructions}}{\text{simulated cycles}}$
- **LLC demand accesses** $= \text{LLC.LOAD.hit}[0] + \text{LLC.LOAD.miss}[0] + \text{LLC.RFO.hit}[0] + \text{LLC.RFO.miss}[0]$
- **LLC demand misses** $= \text{LLC.LOAD.miss}[0] + \text{LLC.RFO.miss}[0]$
- **LLC demand miss rate** $= \dfrac{\text{LLC demand misses}}{\text{LLC demand accesses}}$
- **Misses per 1,000 instructions (MPKI)** $= \dfrac{1000 \times \text{LLC demand misses}}{\text{measured instructions}}$
- **Paired speedup** $= \dfrac{\text{baseline cycles}}{\text{prefetch-off cycles}}$ (values $> 1$ mean prefetch-off finished faster; values $< 1$ mean baseline prefetching finished faster)

## Verifying One Graph Value Against the Original Simulator Log

Example using the short context (`512` prompt tokens, `short-decode-p01`):

1. Open `results/raw/short-baseline-p01/attempt-002/stdout.log` and check the measured completion line:
   - `Simulation complete CPU 0 instructions: 900000 cycles: 752152`
2. Open `results/raw/short-baseline-p01/attempt-002/stats.json` inside `"name": "Simulation"` -> `"roi"`:
   - `cores[0]`: `instructions = 900000`, `cycles = 752152`
   - `LLC.LOAD`: `hit = [0]`, `miss = [982]`
   - `LLC.RFO`: `hit = [0]`, `miss = [4649]`
   - Demand accesses $= 0 + 982 + 0 + 4649 = 5631$; demand misses $= 982 + 4649 = 5631$.
   - $\text{MPKI} = 1000 \times 5631 / 900000 = 6.2567$ (matches the `512` baseline point on `context_vs_llc_mpki.png` and `summary.csv`).
3. Open `results/raw/short-off-p01/attempt-002/stdout.log`:
   - `Simulation complete CPU 0 instructions: 900000 cycles: 981845`
4. Compute paired speedup:
   - $\text{Speedup} = 752152 / 981845 \approx 0.7661\times$ (matches the `short-decode-p01 (512 tokens)` bar in `prefetch_speedup.png` and `pairs.csv`).

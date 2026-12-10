# M4 Team Handover — LLM-CacheLab Python Cache Performance Analysis

**Contributor:** Shreya (M4 — Performance Analysis & Experimental Evaluation)  
**Working Branch:** `shreya` (based on `origin/v1`; `main` and `v1` left untouched)  
**Primary Command:** `python analysis/run_analysis.py --study all`

---

## 1. Individual Contribution

As M4, I designed, implemented, tested, and documented an isolated Python analysis and experiment-evaluation module for **LLM-CacheLab**:

1. **Automated ChampSim Log Verification & Parsing (`analysis/m4_contrib`):** Parses ChampSim `stats.json`, `stdout.log`, `config.json`, and `run.json`, verifies SHA-256 evidence checksums and exact warm-up/measured retirement windows, cross-checks trace metadata against `traces/manifest.csv`, and rejects incomplete/overshot/mismatched attempts without silently discarding errors.
2. **Baseline vs. Prefetch-Off Pilot & Context-Length Study:** Compares `L1D=berti, L2C=pythia` (`baseline`) against `L1D=no, L2C=no` (`off`) across **512**, **1,024**, and **2,048** prompt tokens on both the early pilot prefix (`p01`) and 15 active token-2 decode traces (`p01`–`p05`).
3. **3 MiB vs. 6 MiB LLC Capacity Study:** Isolates doubled LLC capacity (`4,096` → `8,192` sets, `3 MiB` → `6 MiB`) with dedicated configs (`configs/m4_llc_capacity/`), an experiment wrapper (`experiments/m4_llc_capacity.py`), and analysis across 30 verified simulator runs (15 pairs).
4. **Synthetic Test Suite, Research Notes, & Demo Guide:** Verifies edge cases (synthetic `1,200 / 1,000 = 1.20×` fixture, mismatched hashes/windows, malformed JSON, invalid/missing counters, empty datasets, duplicate run IDs) and documents full reproduction & viva walkthrough steps.

---

## 2. Files and Modules Created (Zero Existing Teammate Files Modified)

| Category | File / Directory | Purpose |
| --- | --- | --- |
| **CLI Entrypoint** | `analysis/run_analysis.py` | Main command (`--study {pilot,context,llc,all}`) |
| **Core Package** | `analysis/m4_contrib/__init__.py` | Package exports |
| | `analysis/m4_contrib/parser.py` | Parses `stats.json`, `stdout.log`, `config.json`, `run.json`, and `manifest.csv` |
| | `analysis/m4_contrib/metrics.py` | Computes IPC, LLC miss rate, MPKI, paired prefetch speedup, and LLC capacity speedup |
| | `analysis/m4_contrib/pairing.py` | Collects verified attempts, flags duplicates, and pairs baseline vs. `off` / `llc-large` |
| | `analysis/m4_contrib/plotting.py` | Generates Matplotlib graphs strictly from saved CSVs |
| | `analysis/m4_contrib/pipeline.py` | End-to-end pilot orchestration (`summary.csv`, `pairs.csv`, `validation.txt`, PNGs) |
| | `analysis/m4_contrib/context_study.py` | Cross-context (`512`, `1,024`, `2,048`) study runner & comparison plot |
| | `analysis/m4_contrib/llc_study.py` | `3 MiB` vs. `6 MiB` LLC capacity study runner & 3-panel plot |
| **LLC Experiment Setup** | `configs/m4_llc_capacity/prepare.py` | Generates & validates isolated 3 MiB and 6 MiB ChampSim JSON configs |
| | `configs/m4_llc_capacity/1C.fullBW.llc-3mib.json` | 3 MiB LLC config (`4,096` sets × `12` ways × `64 B`) |
| | `configs/m4_llc_capacity/1C.fullBW.llc-6mib.json` | 6 MiB LLC config (`8,192` sets × `12` ways × `64 B`) |
| | `experiments/m4_llc_capacity.py` | Wrapper around `experiments.run.run` for `m4-short-llc*` / `m4-long-llc*` |
| **Tests & Docs** | `analysis/tests/test_m4_contrib.py` | 8 unit/integration tests using isolated synthetic fixtures |
| | `analysis/README.md` | Module guide, schemas, and manual log-to-graph verification |
| | `docs/m4-context-length-study.md` | 9-section research note on context length vs. prefetching |
| | `docs/m4-llc-capacity-study.md` | Research note on 3 MiB vs. 6 MiB LLC capacity |
| | `docs/m4-demo-guide.md` | Step-by-step viva & teammate demonstration guide |
| | `M4_HANDOVER.md` | This handover document |

*(Local IDE files `.vscode/settings.json` and `pyrightconfig.json` are excluded via `.git/info/exclude` and not tracked by Git.)*

---

## 3. How the Analysis Pipeline Works

1. **Manifest & Metadata Loading:** `load_trace_manifest()` reads `traces/manifest.csv` (or `results/p15/manifest.csv`) and checks for duplicate `trace_id` rows.
2. **Attempt Verification (`read_verified_attempt`):** For each run ID (`short-baseline-p01`, `short-off-p01`, `long-baseline-p01`, `long-off-p01`, or study run IDs), every `attempt-*` folder is checked for `status == "complete"`, `exit_code == 0`, matching `run_id`, SHA-256 integrity of `stats.json`, `stdout.log`, and `config.json`, exact agreement between `stats.json` ROI and `stdout.log` completion lines, and exact match between retired and requested instruction counts (`100,000` warm-up, `900,000` measured).
3. **Pairing (`pair_runs` / `pair_llc_capacity_runs`):** Pairs runs only when `trace_id`, trace `sha256`, context length, instruction windows, simulator commit/compiler, and non-experiment config fields all match (`data_prefetch_pair` or `validate_llc_capacity_pair`).
4. **CSV Export & Plotting:** Writes `summary.csv`, `pairs.csv`, and `validation.txt`, then reads the generated CSVs via `csv.DictReader` to render PNG charts with Matplotlib (`Agg` backend).

---

## 4. Input and Output Locations

- **Inputs (read-only):**
  - Pilot logs & manifest: `results/raw/`, `traces/manifest.csv`
  - 1,024-token extension: `results/extension-1024/raw/`, `results/extension-1024/manifest.csv`
  - P15 60-run logs & manifest: `results/p15/raw/`, `results/p15/manifest.csv`
- **Outputs (generated by M4 scripts):**
  - Pilot: `results/m4_analysis/{summary.csv,pairs.csv,validation.txt}` and `plots/m4_analysis/{context_vs_llc_mpki.png,prefetch_speedup.png}`
  - Context-length study: `results/m4_study/context_comparison.csv`, `results/m4_study/{extension_1024,p15_prefetch}/`, and `plots/m4_study/prefetch_benefit_by_context.png`
  - LLC capacity study: `results/m4_llc_study/{summary.csv,pairs.csv,capacity_by_context.csv,validation.txt}` and `plots/m4_llc_study/llc_capacity_comparison.png`

---

## 5. Setup & Reproduction Commands

- **Requirements:** Python **3.11+** (tested on `3.13.7`) and `matplotlib` (`3.11.2` tested). Install Matplotlib if absent: `pip install matplotlib`.
- **Run all M4 unit & synthetic-fixture tests:**
  ```bash
  python -m unittest discover -s analysis/tests -v
  ```
- **Run the complete M4 pipeline (pilot + context-length study + 3 MiB/6 MiB LLC study):**
  ```bash
  python analysis/run_analysis.py --study all
  ```
- **Run individual components:**
  - Pilot only: `python analysis/run_analysis.py`
  - Context-length comparison: `python -m analysis.m4_contrib.context_study`
  - LLC capacity analysis: `python -m analysis.m4_contrib.llc_study`
  - LLC live-run readiness check: `python -m experiments.m4_llc_capacity check`
- **Common Errors & Solutions:**
  - `No module named 'matplotlib'`: Run `pip install matplotlib` in the active Python environment (or select the Python interpreter where `matplotlib` is installed).
  - `No module named 'analysis'` when running sub-scripts directly: Run from the repository root using `-m` (e.g., `python -m analysis.m4_contrib.llc_study`), or use `python analysis/run_analysis.py` which handles `sys.path`.
  - `BLOCKED: P15 ChampSim binaries not found`: Live simulation requires Ubuntu/WSL x86-64 (`bash experiments/fetch.sh sources && bash configs/build_p15.sh`). Saved raw logs in `results/` work on Windows without compiling ChampSim.

---

## 6. Important Metric Formulas

- $\text{IPC} = \dfrac{\text{measured instructions}}{\text{simulated cycles}}$
- $\text{LLC demand accesses} = \text{LLC.LOAD.hit}[0] + \text{LLC.LOAD.miss}[0] + \text{LLC.RFO.hit}[0] + \text{LLC.RFO.miss}[0]$
- $\text{LLC demand misses} = \text{LLC.LOAD.miss}[0] + \text{LLC.RFO.miss}[0]$
- $\text{LLC demand miss rate} = \dfrac{\text{LLC demand misses}}{\text{LLC demand accesses}}$
- $\text{MPKI} = \dfrac{1000 \times \text{LLC demand misses}}{\text{measured instructions}}$
- $\text{Prefetch-off speedup} = \dfrac{\text{baseline cycles}}{\text{off cycles}}$ (values $< 1.00\times$ mean baseline prefetching finished faster; inverse $\frac{\text{off}}{\text{baseline}}$ gives prefetching gain)
- $\text{6 MiB LLC speedup} = \dfrac{\text{3 MiB baseline cycles}}{\text{6 MiB llc-large cycles}}$

---

## 7. Verified Experimental Findings

1. **Pilot 4-run validation (`results/raw/`):** `4/4` verified runs (`short-baseline-p01` `attempt-002`, `short-off-p01` `attempt-002`, `long-baseline-p01` `attempt-001`, `long-off-p01` `attempt-001`), `2/2` matched pairs (`0.7661×` at `512` tokens, `0.7888×` at `2,048` tokens). Both overshot `attempt-001` warm-up runs (`100,003` and `100,005` instructions) were automatically rejected and logged.
2. **Prefetching benefit vs. context length (`p15_token2_decode`, 15 pairs / 30 runs):** In active token-2 compute windows across 5 prompts (`p01`–`p05`), prefetching speedup grows consistently with context length: **1.4648×** (`512` tokens, `-31.73%` cycles) → **1.5893×** (`1,024` tokens, `-37.08%` cycles) → **1.7573×** (`2,048` tokens, `-43.09%` cycles), as prefetch-off LLC MPKI climbs from `13.19` to `30.56`.
3. **LLC capacity `3 MiB` vs. `6 MiB` (`results/m4_llc_study/`, 15 pairs / 30 runs):** Doubling LLC capacity yields virtually zero speedup (**1.000000×** at `512` and `1,024` tokens; **0.999789×** at `2,048` tokens) because almost all LLC misses in the `900,000`-instruction window (`99.7%`–`100%`) are compulsory cold misses (`3,398`–`8,636` unique lines, `< 560 KiB`), fitting well inside `3 MiB`.

---

## 8. Known Limitations

- **Partial-token slices:** Measured windows cover `900,000` retired instructions (`100,000` warm-up), not complete generated tokens (`complete_measured_tokens` is empty, so per-token metrics remain blank).
- **Single model & single simulated core:** Only `Qwen2.5-0.5B-Instruct (Q4_K_M)` on a 1-core `4 GHz` ChampSim model was evaluated.
- **Unchanged LLC access latency:** The `6 MiB` config keeps `35`-cycle LLC latency fixed.
- **Windows simulation blocker:** New live ChampSim runs (`python -m experiments.m4_llc_capacity run` for `m4-short-llc*` / `m4-long-llc*`) cannot run on this Windows host without Ubuntu/WSL x86-64 binaries.

---

## 9. Integration Notes for Teammates

- **Zero shared files overwritten:** All M4 scripts, configs, CSVs, plots, and docs live in dedicated paths (`analysis/m4_contrib/`, `analysis/run_analysis.py`, `analysis/tests/test_m4_contrib.py`, `configs/m4_llc_capacity/`, `experiments/m4_llc_capacity.py`, `results/m4_*`, `plots/m4_*`, `docs/m4-*`, `M4_HANDOVER.md`). Teammates' existing `analysis/metrics.py`, `analysis/report.py`, `analysis/plot.py`, `results/summary.csv`, `plots/`, and `demo/` are untouched.
- **To merge safely into `v1`:** Commit only the tracked M4 paths above from `shreya` (leave `.vscode/` and `pyrightconfig.json` excluded) and verify `python -m unittest discover -s analysis/tests -v` and `python analysis/run_analysis.py --study all` pass after merge.

# M4 Demonstration Guide (Step-by-Step Walkthrough)

Use this guide during the team demo or viva to trace a data point from the LLM prompt all the way to the final graph.

---

## 1. Short and Long Context Workloads

- **Model:** `Qwen/Qwen2.5-0.5B-Instruct-GGUF:q4_k_m` (`llama.cpp` `b6500`, CPU-only, 1 thread)
- **Pilot prompt (`p01`):**
  - Short context: **512 prompt tokens** (`workload/runs/short-p01/attempt-001/run.json`)
  - Middle context (extension): **1,024 prompt tokens** (`results/extension-1024/manifest.csv`)
  - Long context: **2,048 prompt tokens** (`workload/runs/long-p01/attempt-001/run.json`)
- **P15 multi-prompt study:** 5 prompt files (`workload/prompts/p01.txt` through `p05.txt`) evaluated at `512`, `1,024`, and `2,048` tokens (`results/p15/preselected.csv`).

---

## 2. Trace Used for Each Workload

- **Pilot & Extension (`traces/manifest.csv` & `results/extension-1024/manifest.csv`):**
  - Short (`512`): `short-decode-p01` → `traces/captures/short-decode-p01/attempt-001/decode.champsimtrace.xz` (`sha256: 09e1630021c9600c6cfd4d5d90c3b41c5ac14dd46ad275a08c55bf485f2b5ced`)
  - Middle (`1,024`): `middle-decode-p01` → `traces/captures/middle-decode-p01/attempt-001/decode.champsimtrace.xz` (`sha256: 9542d00cf702f217914819cf051dab3154ac8eecf1d98d84ff2588c2d60c72c0`)
  - Long (`2,048`): `long-decode-p01` → `traces/captures/long-decode-p01/attempt-001/decode.champsimtrace.xz` (`sha256: 69382dd5fd6ab5f3d0e4937858471293a4df62d7973b7a6641a389e7cd4493c8`)
- **P15 token-2 compute traces (`results/p15/manifest.csv`):**
  - `p15-short-p01`..`p05`, `p15-middle-p01`..`p05`, `p15-long-p01`..`p05` (`traces/captures/p15-*/attempt-001/decode.champsimtrace.xz`).

---

## 3. Two ChampSim Configurations

Defined and checked by [`configs/resolve.py`](../configs/resolve.py):

| Setting | Baseline (`baseline`) | Prefetch Off (`off`) |
| --- | --- | --- |
| `L1D.prefetcher` | `berti` | `no` |
| `L2C.prefetcher` | `pythia` | `no` |
| `LLC.prefetcher` | `no` | `no` |
| Core, L1/L2/LLC sizes, TLBs, DRAM | Identical | Identical |
| Warm-up / Measured instructions | `100,000` / `900,000` | `100,000` / `900,000` |

---

## 4. Raw Simulator Logs

- **Pilot raw logs (`results/raw/`):**
  - `results/raw/short-baseline-p01/attempt-002/{stdout.log,stats.json,config.json,run.json}`
  - `results/raw/short-off-p01/attempt-002/{stdout.log,stats.json,config.json,run.json}`
  - `results/raw/long-baseline-p01/attempt-001/{stdout.log,stats.json,config.json,run.json}`
  - `results/raw/long-off-p01/attempt-001/{stdout.log,stats.json,config.json,run.json}`
  - *(Note: `attempt-001` under `short-baseline-p01` and `short-off-p01` overshot `100,000` warm-up instructions and is automatically rejected by the parser.)*
- **P15 raw logs (`results/p15/raw/`):**
  - `results/p15/raw/p15-{short,middle,long}-p0{1..5}-{baseline,off}/attempt-001/`

---

## 5. Regenerating the Analysis CSVs & Graphs

Run the pilot M4 pipeline:

```bash
python analysis/run_analysis.py
```

Run the full context-length comparison study (Pilot + 1,024 Extension + 30 P15 baseline/off runs):

```bash
python -m analysis.m4_contrib.context_study
```

Run the unit & synthetic-fixture tests:

```bash
python -m unittest discover -s analysis/tests -v
```

### Output CSVs
- Pilot summary & pairs: [`results/m4_analysis/summary.csv`](../results/m4_analysis/summary.csv), [`results/m4_analysis/pairs.csv`](../results/m4_analysis/pairs.csv)
- P15 baseline/off summary & pairs: [`results/m4_study/p15_prefetch/summary.csv`](../results/m4_study/p15_prefetch/summary.csv), [`results/m4_study/p15_prefetch/pairs.csv`](../results/m4_study/p15_prefetch/pairs.csv)
- Cross-context aggregated comparison: [`results/m4_study/context_comparison.csv`](../results/m4_study/context_comparison.csv)

### Output Graphs
- Pilot graphs: [`plots/m4_analysis/context_vs_llc_mpki.png`](../plots/m4_analysis/context_vs_llc_mpki.png), [`plots/m4_analysis/prefetch_speedup.png`](../plots/m4_analysis/prefetch_speedup.png)
- P15 15-pair graphs: [`plots/m4_study/p15_prefetch/context_vs_llc_mpki.png`](../plots/m4_study/p15_prefetch/context_vs_llc_mpki.png), [`plots/m4_study/p15_prefetch/prefetch_speedup.png`](../plots/m4_study/p15_prefetch/prefetch_speedup.png)
- Context-length benefit summary: [`plots/m4_study/prefetch_benefit_by_context.png`](../plots/m4_study/prefetch_benefit_by_context.png)

---

## 6. Manually Verified Speedup & MPKI Calculation

### Example 1 — Pilot Short Context (`short-decode-p01`, 512 tokens)
1. Open [`results/raw/short-baseline-p01/attempt-002/stdout.log`](../results/raw/short-baseline-p01/attempt-002/stdout.log):
   - `Simulation complete CPU 0 instructions: 900000 cycles: 752152`
2. Open [`results/raw/short-baseline-p01/attempt-002/stats.json`](../results/raw/short-baseline-p01/attempt-002/stats.json) (`"name": "Simulation"` → `"roi"`):
   - `LLC.LOAD`: `hit = [0]`, `miss = [982]`
   - `LLC.RFO`: `hit = [0]`, `miss = [4649]`
   - $\text{Demand misses} = 982 + 4649 = 5631$
   - $\text{MPKI} = \dfrac{1000 \times 5631}{900000} = 6.2567$ (shown as `6.26` on `plots/m4_analysis/context_vs_llc_mpki.png`)
   - $\text{IPC} = \dfrac{900000}{752152} = 1.1966$
3. Open [`results/raw/short-off-p01/attempt-002/stdout.log`](../results/raw/short-off-p01/attempt-002/stdout.log):
   - `Simulation complete CPU 0 instructions: 900000 cycles: 981845`
4. Compute paired speedup:
   - $\text{Off speedup} = \dfrac{752152}{981845} = 0.76606 \approx 0.7661\times$ (matches `plots/m4_analysis/prefetch_speedup.png` and `results/m4_analysis/pairs.csv`)
   - Equivalent baseline gain over prefetch-off: $\dfrac{981845}{752152} = 1.3054\times$ (`23.39%` fewer cycles).

### Example 2 — P15 Long Context (`p15-long-p01`, 2,048 tokens)
1. `results/p15/raw/p15-long-p01-baseline/attempt-001/stdout.log`: `900000` instructions, `729372` cycles.
2. `results/p15/raw/p15-long-p01-off/attempt-001/stdout.log`: `900000` instructions, `1253758` cycles.
3. $\text{Off speedup} = \dfrac{729372}{1253758} = 0.5817\times$ (matches `plots/m4_study/p15_prefetch/prefetch_speedup.png`), meaning baseline prefetching runs $\dfrac{1253758}{729372} = 1.7190\times$ faster (`41.83%` fewer cycles).

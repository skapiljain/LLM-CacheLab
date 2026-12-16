# M4 LLC Cache Capacity Study (3 MiB vs. 6 MiB)

**Author / Role:** Shreya (M4 — Python Performance Analysis & Experimental Evaluation)  
**Branch:** `shreya`  
**Isolated Configs:** `configs/m4_llc_capacity/1C.fullBW.llc-3mib.json` & `configs/m4_llc_capacity/1C.fullBW.llc-6mib.json`  
**Experiment Runner:** `python -m experiments.m4_llc_capacity check` (or `run` on Ubuntu/WSL)  
**Analysis Command:** `python -m analysis.m4_contrib.llc_study`

---

## 1. Research Question

> **"Does increasing the last-level cache capacity improve the simulated performance of an LLM CPU workload?"**

Specifically, if we keep the language-model trace, instruction window, core model, DRAM timing, replacement policy, and prefetchers (`L1D=berti`, `L2C=pythia`) completely fixed, does doubling the Last-Level Cache (LLC) capacity from **3 MiB** (`4,096` sets) to **6 MiB** (`8,192` sets) reduce LLC demand misses and improve simulated IPC/cycles?

---

## 2. Cache Configurations

Inspected directly from [`results/raw/short-baseline-p01/attempt-002/config.json`](../results/raw/short-baseline-p01/attempt-002/config.json) and [`results/p15/raw/p15-short-p01-llc-large/attempt-001/config.json`](../results/p15/raw/p15-short-p01-llc-large/attempt-001/config.json) and reproduced in `configs/m4_llc_capacity/`:

| Parameter | Baseline LLC (`1C.fullBW.llc-3mib.json`) | Doubled LLC (`1C.fullBW.llc-6mib.json`) |
| --- | --- | --- |
| **LLC capacity** | **3 MiB** (`3,145,728 B`) | **6 MiB** (`6,291,456 B`) |
| **LLC sets** | `4,096` | `8,192` |
| **Associativity (`ways`)** | `12` | `12` |
| **Cache line size (`block_size`)** | `64` bytes | `64` bytes |
| **LLC hit latency** | `35` cycles | `35` cycles |
| **Replacement policy** | `drrip` | `drrip` |
| **L1D / L2C / LLC prefetchers** | `berti` / `pythia` / `no` | `berti` / `pythia` / `no` |
| **Core & DRAM** | 1 core @ 4 GHz, 1-ch DDR 4,800 MT/s | Identical |

`configs/m4_llc_capacity/prepare.py` (`validate_llc_capacity_pair`) programmatically checks that **no field other than `executable_name` and `LLC.sets` (`4,096 → 8,192`) changes**.

---

## 3. Experimental Methodology

1. **Same Trace & Window per Pair:** Each `3 MiB` (`baseline`) and `6 MiB` (`llc-large`) run replays the exact same `.champsimtrace.xz` recording (verified by SHA-256), `100,000` warm-up instructions, and `900,000` measured instructions.
2. **Pilot Experiment Setup (`experiments/m4_llc_capacity.py`):**
   - Prepared dedicated run IDs (`m4-short-llc3m-p01`, `m4-short-llc6m-p01`, `m4-long-llc3m-p01`, `m4-long-llc6m-p01`) targeting `short-decode-p01` and `long-decode-p01`.
   - **Execution Blocker on Windows:** Running `python -m experiments.m4_llc_capacity check` verified both isolated configs and both trace SHA-256 checksums, and confirmed that `.cache/build/p15-simulator` is absent on this Windows host (building ChampSim requires Ubuntu/WSL x86-64 via `bash experiments/fetch.sh sources && bash configs/build_p15.sh`). Therefore, **no new `m4-*-llc*` logs were fabricated**.
3. **Analysis of Real Saved LLC Capacity Runs (`results/p15/raw/`):**
   - The repository already contains **30 verified, SHA-256-checked ChampSim runs (15 matched pairs)** comparing `1C.fullBW.baseline` (**3 MiB LLC**) vs. `1C.fullBW.llc-large` (**6 MiB LLC**) across 5 held-out prompts (`p01`–`p05`) and 3 context lengths (`512`, `1,024`, `2,048` tokens).
   - `python -m analysis.m4_contrib.llc_study` parses all 30 raw logs (`stats.json`, `stdout.log`, `config.json`, `run.json`), verifies config pairs, and computes cycles, LLC demand misses, miss rate, MPKI, IPC, and speedup (`3 MiB cycles / 6 MiB cycles`).

---

## 4. Results (Measured from 30 Verified Real Simulator Logs)

Generated tables: [`results/m4_llc_study/capacity_by_context.csv`](../results/m4_llc_study/capacity_by_context.csv), [`results/m4_llc_study/pairs.csv`](../results/m4_llc_study/pairs.csv), and [`results/m4_llc_study/summary.csv`](../results/m4_llc_study/summary.csv).

### Aggregated by Context Length (5 Prompt Families per Depth)

| Context Tokens | Pairs | Mean 3 MiB Cycles | Mean 6 MiB Cycles | Mean 3 MiB Misses | Mean 6 MiB Misses | Mean 3 MiB MPKI | Mean 6 MiB MPKI | Mean 3 MiB IPC | Mean 6 MiB IPC | Geomean Speedup (6 MiB / 3 MiB) |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **512** | 5 | 517,825.6 | 517,825.6 | 3,449.0 | 3,449.0 | 3.8322 | 3.8322 | 1.7381 | 1.7381 | **1.000000×** |
| **1,024** | 5 | 588,697.4 | 588,697.4 | 5,125.8 | 5,125.6 | 5.6953 | 5.6951 | 1.5290 | 1.5290 | **1.000000×** |
| **2,048** | 5 | 721,294.6 | 721,449.0 | 8,397.4 | 8,397.6 | 9.3304 | 9.3307 | 1.2481 | 1.2478 | **0.999789×** |

### Notable Per-Trace Details (`results/m4_llc_study/pairs.csv`)
- **13 of 15 traces** (`5/5` at 512 tokens, `5/5` at 1,024 tokens, and `p01`, `p04`, `p05` at 2,048 tokens) recorded **exact `1.0000×` speedup** (identical cycle counts).
- **`p15-long-p02` (2,048 tokens):** `727,199` cycles (`3 MiB`) vs. `727,566` cycles (`6 MiB`) → `0.9995×` (`8,418 → 8,417` misses).
- **`p15-long-p03` (2,048 tokens):** `733,700` cycles (`3 MiB`) vs. `734,105` cycles (`6 MiB`) → `0.9994×` (`8,124 → 8,126` misses).
- **Pilot traces (`m4-short-llc*`, `m4-long-llc*`):** **Pending** execution on Ubuntu/WSL (blocked locally on Windows without `.cache/build/p15-simulator`).

---

## 5. Graph

Generated directly from `results/m4_llc_study/pairs.csv`:

[`plots/m4_llc_study/llc_capacity_comparison.png`](../plots/m4_llc_study/llc_capacity_comparison.png)

---

## 6. Interpretation

- **Did doubling the LLC from 3 MiB to 6 MiB improve performance?** **No — the effect was negligible (`~1.0000×` across all 15 measured pairs, and `0.9998×` geometric mean at 2,048 tokens).**
- **Why did a 2× larger LLC fail to help?**
  1. **Misses are compulsory (cold), not capacity misses:** Across the `900,000`-instruction decode slice, the baseline LLC only touches `3,398`–`8,636` unique 64-byte cache lines (`~218 KiB`–`553 KiB`), which already fits comfortably inside the `3 MiB` (`49,152`-line) baseline LLC. In fact, the raw run records (`results/p15/raw/*/attempt-001/run.json`) show `llc_repeated_demands = 0` and LLC demand miss rates of `99.7%`–`100.0%` in both `3 MiB` and `6 MiB`.
  2. **Prefetching already dominates streaming latency:** With Berti and Pythia enabled, sequential/strided accesses are prefetched ahead of demand loads, leaving mostly non-repeating cold misses that extra LLC capacity cannot prevent.
  3. **Small 2,048-token timing noise (`~0.05%` on `p02`/`p03`):** Changing set count (`4,096 → 8,192`) alters DRRIP set-indexing / dueling-set behavior slightly (`1–2` misses difference), causing a tiny `367`–`405` cycle (`0.05%`) variation rather than a capacity gain.

---

## 7. Limitations

- **Bounded 900k-instruction slice:** Longer continuous windows (spanning multiple full tokens or much larger models whose active weights/KV exceed `3 MiB`) could exhibit real LLC capacity pressure not visible in a 900k-instruction decode slice.
- **Unchanged 35-cycle latency assumption:** Doubling `LLC.sets` held `latency = 35` cycles fixed; real hardware with a larger LLC typically incurs higher access latency, which would further reduce any potential benefit.
- **Platform blocker for new runs:** Re-running `python -m experiments.m4_llc_capacity run` on `short-decode-p01` and `long-decode-p01` requires an Ubuntu/WSL x86-64 ChampSim build.

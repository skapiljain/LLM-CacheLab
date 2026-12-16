# M4 Context-Length Research Note: Does CPU Cache Prefetching Benefit Scale with LLM Context Length?

**Author / Role:** Shreya (M4 — Python Performance Analysis)  
**Branch:** `shreya`  
**Reproducibility Command:** `python -m analysis.m4_contrib.context_study` (and `python analysis/run_analysis.py` for the 4-run pilot)

---

## 1. Research Question

> **"Does CPU cache prefetching provide the same performance benefit for short and long LLM contexts?"**

Specifically, when Qwen2.5-0.5B-Instruct (4-bit `Q4_K_M`) runs single-threaded decode on CPU and is replayed in ChampSim under identical trace recordings, does enabling hardware prefetching (`L1D=berti`, `L2C=pythia`) yield the same speedup over disabling data prefetching (`L1D=no`, `L2C=no`) at **512**, **1,024**, and **2,048** prompt tokens?

---

## 2. Experimental Methodology

1. **Controlled Pairwise Comparison:** Every baseline and prefetch-off simulation executes the **exact same compressed ChampSim trace** (verified by SHA-256), the **exact same warm-up window** (`100,000` retired instructions), and the **exact same measured window** (`900,000` retired instructions enforced by `configs/exact-retirement.patch`).
2. **Isolated Prefetch Change:** Using `configs/resolve.py` (`data_prefetch_pair`), the baseline and prefetch-off `config.json` files are verified to be identical in every core, cache geometry, TLB, and DRAM parameter except `L1D.prefetcher` (`berti` → `no`) and `L2C.prefetcher` (`pythia` → `no`).
3. **Two Capture Windows Analyzed from Saved Repository Logs:**
   - **Pilot + 1,024-token Extension (`p01`, 3 pairs / 6 verified runs):** Captures the first marked decode evaluation prefix (`"first marked decode evaluation, fixed-instruction prefix"`), which is setup-heavy.
   - **P15 Active-Decode Multi-Prompt Study (`p01`–`p05`, 15 pairs / 30 verified runs):** Captures `900,000` measured instructions inside the second generated token (`"decode index 2, owner-thread skip 2900000"`) across five independent prompt families at `512`, `1,024`, and `2,048` tokens.
4. **Automated Auditing & Metrics (`analysis/m4_contrib`):**
   - $\text{IPC} = \dfrac{\text{measured instructions}}{\text{simulated cycles}}$
   - $\text{LLC demand MPKI} = \dfrac{1000 \times (\text{LLC.LOAD.miss}[0] + \text{LLC.RFO.miss}[0])}{\text{measured instructions}}$
   - $\text{Off speedup vs. baseline} = \dfrac{\text{baseline cycles}}{\text{off cycles}}$ (values $< 1.00\times$ indicate baseline prefetching finished faster)
   - $\text{Baseline gain over prefetch-off} = \dfrac{\text{off cycles}}{\text{baseline cycles}}$ (values $> 1.00\times$ express how many times faster prefetching runs)

---

## 3. Hardware and Simulator Configuration

- **Workload & Trace Capture Environment (already recorded in repository):**
  - Model: `Qwen/Qwen2.5-0.5B-Instruct-GGUF:q4_k_m` via `llama.cpp` (`b6500`), single thread (`threads=1`), CPU-only
  - Host & Tracer: Intel Core i9-13900H running Ubuntu 24.04.1 WSL, Intel Pin 4.4 (build 99977)
- **Simulated Microarchitecture (`results/raw/*/attempt-*/config.json`):**
  - Core: 1 out-of-order core at `4,000 MHz`, 8-wide fetch/decode/dispatch/execute/retire, 576-entry ROB, `perceptron` branch predictor
  - `L1I`: 128 sets, 8 ways, `4`-cycle latency, `prefetcher: "no"`
  - `L1D`: 64 sets, 12 ways, `5`-cycle latency, `virtual_prefetch: true`, `prefetcher: "berti"` (baseline) vs. `"no"` (off)
  - `L2C`: 2,048 sets, 16 ways, `10`-cycle latency, `virtual_prefetch: false`, `prefetcher: "pythia"` (baseline) vs. `"no"` (off)
  - `LLC`: 4,096 sets, 12 ways (3 MiB, 64 B lines), `35`-cycle latency, `replacement: "drrip"`, `prefetcher: "no"`
  - `DRAM`: 1 channel, 8-byte width, `4,800 MT/s` (`tCAS=36, tRCD=36, tRP=36, tRAS=78`)

---

## 4. Trace Details

All analyzed traces have `source = real_decode`, `1,100,000` trace instructions, `100,000` warm-up instructions, and `900,000` measured instructions.

### A. Pilot + 1,024-Token Extension (`traces/manifest.csv` & `results/extension-1024/manifest.csv`)

| Trace ID | Context Tokens | Prompt | Trace SHA-256 (prefix) | Verified Run IDs | Rejected Attempts |
| --- | ---: | --- | --- | --- | --- |
| `short-decode-p01` | 512 | `p01` | `09e1630021c9...` | `short-baseline-p01` (`attempt-002`), `short-off-p01` (`attempt-002`) | `attempt-001` (warmup overshot to 100,003 / 100,005) |
| `middle-decode-p01` | 1,024 | `p01` | `9542d00cf702...` | `middle-baseline-p01` (`attempt-001`), `middle-off-p01` (`attempt-001`) | None |
| `long-decode-p01` | 2,048 | `p01` | `69382dd5fd6a...` | `long-baseline-p01` (`attempt-001`), `long-off-p01` (`attempt-001`) | None |

### B. P15 Token-2 Compute Traces (`results/p15/manifest.csv`)

- **15 traces:** `p15-{short,middle,long}-p0{1..5}` at `512`, `1,024`, and `2,048` tokens (`p01`–`p05`).
- **30 verified runs analyzed:** `p15-{short,middle,long}-p0{1..5}-{baseline,off}` (all 30 attempts passed SHA-256, window, and config-pair checks).

---

## 5. Results Table (Measured from Verified Simulator Logs)

Full machine-generated tables: [`results/m4_study/context_comparison.csv`](../results/m4_study/context_comparison.csv), [`results/m4_analysis/pairs.csv`](../results/m4_analysis/pairs.csv), and [`results/m4_study/p15_prefetch/pairs.csv`](../results/m4_study/p15_prefetch/pairs.csv).

### A. Pilot + 1,024-Token Prefix (`p01`, setup-heavy window)

| Context Tokens | Pairs | Baseline Cycles | Off Cycles | Baseline IPC | Off IPC | Baseline MPKI | Off MPKI | Off Speedup (`base/off`) | Baseline Gain (`off/base`) | Cycles Saved |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 512 | 1 | 752,152 | 981,845 | 1.1966 | 0.9166 | 6.2567 | 9.4956 | 0.7661× | 1.3054× | 23.39% |
| 1,024 | 1 | 754,760 | 975,795 | 1.1924 | 0.9223 | 6.5422 | 9.4800 | 0.7735× | 1.2929× | 22.65% |
| 2,048 | 1 | 772,402 | 979,201 | 1.1652 | 0.9191 | 6.3611 | 9.5578 | 0.7888× | 1.2677× | 21.12% |

### B. P15 Token-2 Compute Windows (5 prompt families `p01`–`p05`)

| Context Tokens | Pairs | Mean Baseline Cycles | Mean Off Cycles | Mean Baseline IPC | Mean Off IPC | Mean Baseline MPKI | Mean Off MPKI | Geomean Off Speedup | Geomean Baseline Gain | Mean Cycles Saved |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 512 | 5 | 517,825.6 | 758,570.0 | 1.7381 | 1.1867 | 3.8322 | 13.1944 | 0.6827× | 1.4648× | 31.73% |
| 1,024 | 5 | 588,697.4 | 935,671.2 | 1.5290 | 0.9621 | 5.6953 | 19.3002 | 0.6292× | 1.5893× | 37.08% |
| 2,048 | 5 | 721,294.6 | 1,267,449.2 | 1.2481 | 0.7102 | 9.3304 | 30.5631 | 0.5690× | 1.7573× | 43.09% |

---

## 6. Graphs

All graphs are generated directly from the audited CSVs:

1. **Cross-study context scaling:** [`plots/m4_study/prefetch_benefit_by_context.png`](../plots/m4_study/prefetch_benefit_by_context.png)
2. **P15 MPKI vs. context length (5 prompts × 3 depths):** [`plots/m4_study/p15_prefetch/context_vs_llc_mpki.png`](../plots/m4_study/p15_prefetch/context_vs_llc_mpki.png)
3. **P15 paired speedup across all 15 matched traces:** [`plots/m4_study/p15_prefetch/prefetch_speedup.png`](../plots/m4_study/p15_prefetch/prefetch_speedup.png)
4. **Pilot 512 vs. 2,048 MPKI & speedup:** [`plots/m4_analysis/context_vs_llc_mpki.png`](../plots/m4_analysis/context_vs_llc_mpki.png) and [`plots/m4_analysis/prefetch_speedup.png`](../plots/m4_analysis/prefetch_speedup.png)

---

## 7. Interpretation

1. **Prefetching always helps across every tested trace**, because every matched pair has `off_speedup < 1.00×` (baseline Berti + Pythia finishes in fewer cycles than prefetch-off).
2. **Does the benefit change with context length?** **Yes — in active token-2 decode windows (`p15_token2_decode`), the prefetching benefit grows substantially as context grows:**
   - As prompt length quadruples from `512` to `2,048` tokens, **prefetch-off LLC demand MPKI more than doubles** (`13.19 → 19.30 → 30.56`), driving prefetch-off IPC down from `1.1867` to `0.7102`.
   - With Berti + Pythia enabled, LLC demand MPKI still increases (`3.83 → 5.70 → 9.33`), but prefetching absorbs most of the additional sequential/strided memory traffic (`1.46×` speedup at `512` tokens → `1.59×` at `1,024` tokens → `1.76×` at `2,048` tokens; cycle reduction grows from `31.73%` to `43.09%`).
   - Region attribution from [`results/p15/region-totals.csv`](../results/p15/region-totals.csv) confirms why: across the 5 prompts, baseline KV demand misses grow from `1,176` (`512`) → `2,124` (`1,024`) → `3,561` (`2,048`), while prefetch-off KV demand misses jump from `10,280` → `20,520` → `35,384` (alongside rising `other` working-set accesses).
3. **Why the early pilot prefix looked flat:** In the `pilot_prefix` (`short-decode-p01`, `middle-decode-p01`, `long-decode-p01`), the capture started immediately at the first decode marker before skipping into the attention/KV-heavy loop, so LLC MPKI stayed nearly flat (`6.26–6.54` baseline, `9.48–9.56` off) and baseline gain stayed nearly constant (`1.31×`, `1.29×`, `1.27×`).

---

## 8. Limitations

- **Partial-token windows:** Each trace measures `900,000` instructions (`100,000` warm-up), not a full generated token (`complete_measured_tokens` is empty). Results characterize fixed-instruction slices rather than end-to-end token throughput.
- **Single model and single core:** Only `Qwen2.5-0.5B-Instruct (Q4_K_M)` on a 1-core ChampSim configuration was simulated. Larger models or multi-threaded execution can behave differently.
- **Host platform constraint for re-running ChampSim:** On this Windows checkout (`.cache/` absent), ChampSim binaries are not compiled locally; re-simulating new traces requires an Ubuntu/WSL x86-64 build (`bash configs/build_sim.sh` / `bash experiments/pilot.sh`). All results reported here come strictly from verified raw simulator logs already saved in the repository.

---

## 9. Conclusion

- **Measured finding (supported by 36 verified runs / 18 matched pairs):** CPU cache prefetching (`L1D=berti`, `L2C=pythia`) reduces cycles across all tested contexts, and in real token-2 decode windows its **relative speedup increases consistently with context length** — from **1.46×** (`512` tokens) to **1.59×** (`1,024` tokens) to **1.76×** (`2,048` tokens) — because longer contexts generate larger KV-cache and working-set demand miss traffic that hardware prefetching hides effectively.
- **Pending / Future work (not yet run):** Re-capturing full-token decode windows (`complete_measured_tokens > 0`), testing contexts beyond `2,048` tokens, or re-running live ChampSim binaries under Ubuntu WSL for new prompts.

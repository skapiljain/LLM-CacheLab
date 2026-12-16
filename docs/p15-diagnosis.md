# P15 decode window diagnosis

## Laptop compatibility

Ubuntu WSL reported an Intel Core i9-13900H with AVX2 and FMA, 7.6 GiB WSL RAM with 4.6 GiB available, and about 5.7 GiB available on the workspace drive before the run. The pinned llama.cpp binary, Qwen GGUF, Pin toolchain and ChampSim binary were already present. The study used the existing Ubuntu installation with low-priority jobs and workspace-local files. The 220-million-instruction target would require 14.08 GB, about 13.1 GiB, at the observed 64 bytes per raw record. The bounded capture used 70.4 MB raw per trial. The three candidate files compressed to 326–352 kB and the observed capture times were 20.8–71.0 seconds including model loading and prefill. The 20M/200M target requires a larger storage and runtime allocation.

## What Pin recorded

The pilot called llama.cpp for each 512-token prefill batch without a marker. The first sampled token comes from prefill. The loop first calls the marked, single-input-token `llama_decode` when evaluating the input for generated token **2**. Its markers surround `llama_batch_get_one` and `llama_decode`, before the next sampling operation. See [workload prefill, threads and marker](../workload/decode.cpp#L54-L87).

The original Pin tool claimed the thread at the first begin marker and invalidated cached instrumentation so previously translated code would be instrumented again. It wrote one 64-byte record per subsequent owner-thread instruction, starting immediately after the translated begin marker and stopping at 1,100,000 records or the end marker. ChampSim's original measured interval, zero-based with an exclusive endpoint, was `[100000, 1000000)`. The old path is in [pilot commit 383e4a9](https://github.com/skapiljain/LLM-CacheLab/blob/383e4a91ba71218f095ca82ee7d99e0d7cd09874/tracing/cachelab_tracer.cpp#L20-L145).

The diagnostic mode counts all application threads in successive 100,000-instruction bins per thread for the full selected marked call. Only Pin thread 0 had instructions in the region. It executed 407,531,824 instructions at 512 tokens, 444,933,092 at 1,024 tokens and 519,742,349 at 2,048 tokens. No application worker thread with executed instructions was observed during these marked calls. Profiling retains the image and Pin routine name. Runtime library symbols can be aliases or approximate symbol boundaries.

The exact historical trace audit aligns two recorded call PCs to `llama_batch_get_one` and `llama_decode` in the SHA-256-matched ELF. It resolves executable PCs using recorded function extents. PCs outside those extents remain unresolved because the archived traces have no shared-library load map. The candidate audit uses the image load bias logged at capture.

| Depth | Original recognized compute/tensor instructions | Original unresolved | Candidate recognized compute/tensor instructions | Candidate unresolved |
| ---: | ---: | ---: | ---: | ---: |
| 512 | 0 | 488,239 | 774,374 (86.04%) | 83,033 |
| 1,024 | 0 | 487,066 | 757,332 (84.15%) | 75,595 |
| 2,048 | 0 | 486,985 | 726,034 (80.67%) | 57,797 |

The old 512-token archive includes 162,381 instructions in `ggml_visit_parents`, 51,774 in a `ggml_new_tensor_impl` clone and 24,446 in `ggml_format_name`. The full profile additionally identifies activity in libc and graph scheduling. The new 512-token window includes 329,327 instructions in `ggml_compute_forward_flash_attn_ext`, 196,158 in `ggml_vec_dot_q5_0_q8_0` and 153,636 in `ggml_vec_dot_f16`. These names describe graph traversal and construction, attention, and x86 dot-product routines in the pinned ggml source. Function presence alone does not classify a particular memory reference as weight or KV traffic. [Complete function table](../results/p15/diagnosis/window-functions.csv) · [Successive per-thread profiles](../results/p15/diagnosis/profiles)

## Candidate rule and boundary tests

Use generated index **2**, skip **2,900,000 owner-thread instructions** after the marked begin event, and capture **1,100,000 records**. ChampSim then warms for **100,000** and measures **900,000** separately. The measured candidate is therefore `[3000000, 3900000)` after the begin marker. The independent Pin profiles show substantial compute at all three depths in this interval, and the exact captured-PC audit confirms it. The tiny-program test verified all 5,000 selected PCs against a known 1,111-record offset and proved that choosing index 3 selects a different loop.

```bash
bash tracing/build.sh
python3 -m tracing.check_windows
python3 -m tracing.profile short --decode 2 --interval 100000
```

The optional tensor map observes the names and allocations of contiguous model tensors and KV-cache tensors before the selected call. It recorded 291 weight or bias tensors and 48 KV tensors in each candidate. The replay uses the map from the same recording and reconciles its region counters with the simulator's LLC demand counters.

## Pilot raw LLC audit

```sh
python -m analysis.diagnosis audit
```

Each of the six pilot runs reported zero LLC hits in the raw measured JSON. The short baseline reports 982 LOAD accesses, 4,649 RFO accesses and 3,934 PREFETCH accesses. All missed. The short prefetch-off run reports 2,322 LOAD and 6,224 RFO accesses, with all of those missing. The analysis sums LOAD and RFO for demand, which matches the raw totals. The raw DRAM write-queue row counters were zero. L1D stores, write allocations and writes serviced by DRAM are different events, and reuse served in L1 or L2 never reaches the LLC. These observations alone cannot prove whether the pilot had too little reuse or too little warm-up. [All raw LLC counters](../results/p15/diagnosis/pilot-llc.csv)

With the corrected short trace, the simulator also recorded zero hits. With 100,000 warm-up instructions, all 3,391 measured LLC demand requests addressed distinct physical cache lines. With the same measured instructions and zero warm-up, all 3,861 measured LLC demand requests also addressed distinct lines and missed. This establishes a lack of **repeated measured demand requests at the LLC** in those checks. It does not rule out reuse served by upper caches. Changing warm-up changed the number of requests reaching the LLC and the cycle count, so the two settings are reported separately. [Raw warm-up checks](../results/p15/diagnosis/raw)

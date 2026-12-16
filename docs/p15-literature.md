# P15 literature and research gap

The eight assigned references below follow the P15 sheet. Banasik is an additional reference and the closest comparison. The source links were checked on 8 December 2026.

| Study | Workload | Method and finding | Relevance to P15 |
| --- | --- | --- | --- |
| Kwon et al. (2023), [PagedAttention](https://arxiv.org/abs/2309.06180) | Batched LLM serving on GPUs | Allocates KV blocks on demand and shares them where possible. Reduced fragmentation and improved serving throughput in vLLM. | Explains why KV layout and growth matter. Serving throughput is a different metric from LLC MPKI. |
| Dao et al. (2022), [FlashAttention](https://arxiv.org/abs/2205.14135) | Transformer attention on GPUs | Tiles exact attention around on-chip SRAM, reducing transfers to high-bandwidth memory. | Explains the attention routine seen in the CPU profile. The device and memory hierarchy differ. |
| Pope et al. (2022), [Efficiently Scaling Transformer Inference](https://arxiv.org/abs/2211.05102) | Large Transformer inference on TPU pods | Models and measures how parallelism, batch size and sequence length affect latency and throughput. | Separates the effect of context from the effect of batching. P15 holds batch strategy and CPU thread count fixed. |
| Yuan et al. (2024), [LLM Inference Unveiled](https://arxiv.org/abs/2402.16363) | LLM inference methods and hardware | Uses a roofline framework to relate arithmetic, bandwidth and memory capacity and explain decode bottlenecks. | Motivates stating the operations counted, memory level, and ceiling assumptions. |
| Williams et al. (2009), [Roofline](https://www2.eecs.berkeley.edu/Pubs/TechRpts/2008/EECS-2008-134.html) | Floating-point workloads on multicore hardware | Relates operational intensity in operations per DRAM byte to bandwidth and compute ceilings. | Provides the model for the bounded interval estimate. The count excludes unmodeled arithmetic and library PCs. |
| Reddi et al. (2020), [MLPerf Inference](https://arxiv.org/abs/1911.02549) | Multiple model classes and benchmark deployment scenarios | Standardizes workloads, scenarios and accuracy constraints so inference systems can be compared. | Motivates a frozen input list and a precise budget. The DPC-4 excerpts are separate workloads. |
| Navarro-Torres et al. (2022), [Berti](https://www.cse.iitb.ac.in/~biswa/MICRO22.pdf) | SPEC CPU2017 and GAP in ChampSim | Learns timely local deltas from demand-load history and uses confidence to select prefetches. | Grounds the L1D policy. P15 holds its algorithm and virtual addressing fixed while blocking cross-page targets in one variant. |
| Gober et al. (2022), [ChampSim](https://arxiv.org/abs/2210.14324) | Trace-driven microarchitecture workloads | Describes the simulator's CPU, cache and memory abstractions and modular prefetch and replacement policies. | Explains reproducible trace replay and why simulated cycles are tied to a hardware model. |
| Banasik (2025), [CPU LLM memory characterization](https://arxiv.org/html/2506.01827v1) | Qwen 0.5B through llama.cpp on a CPU | Uses Pin and ChampSim to study prefetch policies, memory addresses and cache behavior. Section 5.1 identifies context size and source annotations as follow-up work. | Closest precedent for this study. The work here audits the exact compute window, compares the same DPC-4 Berti policy with controlled page crossing, and checks runtime tensor labels against measured LLC counters. |

## Gap statement for the draft

Prior work already studies CPU Qwen decoding with Pin and ChampSim. This project asks a narrower question. Within a reproducibly identified part of token computation, how sensitive are LLC demand traffic and simulated IPC to the DPC-4 baseline, a Berti page-boundary control, and a larger LLC across three prompt lengths? Runtime tensor ranges allow us to test where LLC requests land. Five held-out prompt families and prompt-level resampling quantify variation in this particular workload. Longer decode intervals, other models and multithreaded inference remain outside this evidence.

## Handwritten notes outline

**Page 1. LLM workloads and memory.** Draw prefill, decode, model weights and KV state. Compare Kwon's KV allocation with Dao's attention tiling. Add Pope's observation that sequence length and batching change the resource balance. Describe what each paper measures.

**Page 2. Simulation and prefetching.** Sketch a ChampSim trace record flowing through the hierarchy. Explain the demand versus prefetch counters and Berti's timely delta. Use Reddi to explain why the workload and conditions must be frozen. Work one paired IPC or cycle example using the archived logs.

**Page 3. CPU precedent and roofline.** Summarize Banasik's method and the open questions in section 5.1. Sketch the bandwidth and compute ceilings from Williams and apply Yuan's inference interpretation. State why the window can contain both quantized arithmetic and floating-point instructions.

**Page 4. Research gap.** Describe the closest precedent in your own words. Explain what the controlled page test, exact trace window, and address ranges add. Say which conclusions the bounded samples can support and what test would be required to generalize them.

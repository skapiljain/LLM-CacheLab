# P15 bounded study results

The P15 follow-up uses all 15 preselected traces and four simulator settings per trace. Each pair retires identical instructions. There are five independent prompt families across the three depths. All 60 held-out runs passed validation.

| Variant vs. DPC-4 baseline | Geometric mean speedup | 95% prompt bootstrap interval | Pairs / prompt families |
| --- | ---: | ---: | ---: |
| Prefetch off | 0.6253× | 0.6211–0.6294× | 15 / 5 |
| Berti restricted to the same page | 0.9994× | 0.9913–1.0073× | 15 / 5 |
| 6 MiB LLC | 0.9999× | 0.9999–1.0000× | 15 / 5 |

The stock baseline outperformed prefetch-off in these windows. It issued 18,880 cross-page Berti requests across the 15 recordings, against zero in the same-page runs. The same-page interval spans 1.0. Doubling LLC sets produced no observed speedup at this budget. The base LLC uses 4,096 sets and the larger LLC uses 8,192. Both have 12 ways, 64-byte lines and a 35-cycle modeled latency. [Complete bootstrap table](../results/p15/bootstrap.csv)

| Context tokens | Baseline LLC demand MPKI | Prefetch-off LLC demand MPKI | Baseline weight / KV / other demand requests |
| ---: | ---: | ---: | ---: |
| 512 | 3.832 | 13.194 | 1,801 / 1,176 / 14,268 |
| 1,024 | 5.695 | 19.300 | 1,909 / 2,124 / 21,639 |
| 2,048 | 9.330 | 30.563 | 2,154 / 3,561 / 36,274 |

MPKI means measured LLC LOAD plus RFO misses per 1,000 retired instructions. The regions use actual runtime tensor ranges and match the simulator's demand totals. Other includes requests outside those ranges and requests without a usable virtual address. In the held-out baseline, this bucket recorded 43 hits at 1,024 tokens and two at 2,048 tokens. [Region accesses, misses and miss rates](../results/p15/region-totals.csv)

## Public traces and roofline

The longer SPEC fotonik3d baseline retired 1M warm-up and 5M measured instructions. It reported 3.112 IPC and 0.0558 LLC demand MPKI. With 100k warm-up and 900k measured instructions, the DPC-4 llama2.c prefix reported 1.558 IPC and 5.066 MPKI and the Stable Diffusion prefix reported 3.662 IPC and 0.402 MPKI. Each AI/ML excerpt is the first 1.1M records extracted from a bounded 16 MiB compressed byte range. The workloads and their capture conditions differ. The official competition budget for one core was 50M warm-up and 200M measured instructions. No like-for-like published IPC/MPKI values were identified for these shortened intervals. [Public comparison](../results/p15/public-comparison.csv) · [DPC-4 evaluation rules](https://sites.google.com/view/dpc4-2026/submit-work/rules)

The roofline counts FP arithmetic from instruction PCs in the workload ELF and separately estimates the selected integer dot arithmetic. It estimates bytes from measured DRAM read and write commands at 64 bytes per command. The ceilings are an assumed 128 GFLOP/s for a modeled 4 GHz core with two 256-bit FP32 FMAs per cycle, and 38.4 GB/s for the configured 4,800 MT/s eight-byte channel. Unresolved PCs have no assigned operation count. [Roofline table](../results/p15/roofline.csv) · [Roofline figure](../results/p15/plots/roofline.png)

## Original pilot comparison

| Context | IPC on | IPC off | On divided by off | LLC MPKI on / off |
| ---: | ---: | ---: | ---: | ---: |
| 512 | 1.197 | 0.917 | 1.31× | 6.26 / 9.50 |
| 1,024 | 1.192 | 0.922 | 1.29× | 6.54 / 9.48 |
| 2,048 | 1.165 | 0.919 | 1.27× | 6.36 / 9.56 |

The pilot used one prompt and mostly setup-heavy windows. The current results show increasing baseline MPKI across the three tested contexts for the later windows. That pattern characterizes these samples. The comparisons use partial-token windows, a single model and a single simulated core.

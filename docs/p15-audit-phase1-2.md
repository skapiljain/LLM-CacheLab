# P15 project audit and evidence finalisation

This record covers development phases 1 and 2 on the `version2` branch. It was prepared from the checked-in source, manifests, raw run directories, analysis outputs, and offline dashboard. No raw traces, logs, or measured result files were changed.

## Phase 1 — project inventory

### Existing components

- **Workload:** `workload/` pins a Qwen2.5-0.5B-Instruct GGUF model, five prompt files, deterministic decode settings, and markers around the second generated-token decode call.
- **Trace capture:** `tracing/` contains the Intel Pin tracer, capture and profiling scripts, diagnostic modes, region-map capture, and trace-window checks. `traces/manifest.csv` maps registered traces to SHA-256 hashes and capture evidence.
- **Simulation:** `experiments/` has the pilot and P15 runners, preselection/replay workflow, and public-trace workflow. `configs/` contains the ChampSim build scripts, P15 instrumentation, and cache/prefetch controls.
- **Evidence:** `results/` contains the original pilot and 1,024-token extension, 60 P15 runs with per-attempt configs and raw logs, derived tables, diagnostics, figures, and public-trace comparisons. `checks/` contains tracer and public-tool diagnostics; these are not P15 research runs.
- **Analysis and documents:** `analysis/` calculates metrics, checks run consistency, produces figures and the roofline estimate. `docs/` includes results, diagnosis, literature notes, pilot evidence, team plan, and submission checklist. Draft report, slides, and a project walkthrough PDF are in the repository.
- **Website:** `demo/index.html`, `demo/style.css`, and `demo/demo.js` implement a local, offline dashboard. `demo/data.js` is generated from saved P15 records by `demo/build.py`; the guide uses preset local content. There is no application backend or API.

### Incomplete or out of scope for these phases

- The dashboard is a single offline demo, not the eight-page, backend-connected application in the master prompt. Experiment CRUD/launch APIs, server-side filtering, and API-backed exports are absent.
- The current work finalises the evidence inventory and audit only. Backend and UI expansion belong to later phases.
- The report and slide deck are drafts. Team details, approvals, and submission ownership remain team-provided inputs and are not inferred here.
- Trace simulation reports modeled cache behavior for partial decode windows. It does not measure real-hardware decoding latency. The study uses one model and five prompt families.

### Evidence classes

| Class | Evidence | Treatment |
| --- | --- | --- |
| Validated P15 | 15 held-out traces × 4 matched simulator settings = 60 runs | Included in `results/p15/runs.csv`; run status is validated by raw-log/config checks and the verifier. |
| Website export | 15 trace cards derived from the same 15 P15 traces; each card exposes baseline, prefetch-off, and page-blocked log evidence | Demo presentation subset/export, not an independent 15-run research dataset. It does not include the LLC-large comparison in the card-level log bundle. |
| Original pilot and 1,024-token pilot extension | Earlier real-decode traces and saved simulator attempts under `results/raw/` and `results/extension-1024/raw/` | Kept separate from the 60-run held-out study; historical exploratory evidence, not added to its denominator. |
| Diagnostics and tool checks | Pin profiles/window checks, zero-warmup checks, public traces, tiny program, tracer/public checks | Diagnostic or tool-validation evidence only. Excluded from held-out P15 counts and conclusions. |
| Pending/failed | No failed or pending entry is represented as a validated P15 run in the verified table | Individual failed attempts, if present in attempt history, are not promoted as results. |

### Canonical inventories

- `docs/experiment-inventory.csv` is the row-level inventory of the 60 validated simulator runs, with trace, prompt, context, variant, config, result and evidence paths.
- `results/p15/preselected.csv` is the frozen 15-trace sample design; `results/p15/manifest.csv` records the captured traces and hashes.
- `results/p15/runs.csv`, `pairs.csv`, `bootstrap.csv`, `regions.csv`, and `region-totals.csv` contain run-level and derived results. Raw source logs and configs remain under `results/p15/raw/`.
- `demo/data.js` is a generated dashboard payload. Its 15 cards map back to the above P15 trace IDs and logs; it is not separate experimental evidence.

## Phase 2 — evidence verification and extension coverage

The checked-in analysis verifier independently opened each selected attempt, parsed the simulator output, checked P15 counters against the raw logs, and checked matched pairs for trace hash, context, measured window, simulator build and assigned configuration change. The local verification completed with **60 verified run rows**, **15 trace IDs**, **four variants**, and contexts **512, 1,024 and 2,048 tokens**. Six analysis unit tests passed.

| Extension | Evidence present | Current classification and limit |
| --- | --- | --- |
| Context length | Five prompt families at 512, 1,024 and 2,048 tokens, each replayed under four settings | Evidence complete for the stated bounded contexts. Metrics describe fixed, partial decode windows, not full-sequence execution. |
| Weight vs. KV-cache accesses | Runtime tensor-region maps and per-region LLC counters accompany P15 runs | Region totals are measured and reconcile with demand totals. Classification depends on captured tensor allocation ranges; `other` includes out-of-range and unusable-address accesses. This does not establish a universal per-access semantic classifier. |
| Page-crossing prefetch | Matched baseline and same-page Berti runs; counters record candidates, permitted requests, and issued cross-page requests | Evidence exists for the implemented Berti page-boundary control. It is a targeted simulator configuration comparison, not a broad survey of page-crossing prefetch designs. |
| Cache/prefetch configurations | Baseline, both prefetchers off, Berti same-page, and 6 MiB LLC compared to baseline on identical traces/windows | Four settings are validated. Only the assigned factor changes in each paired comparison. |

The checked-in findings report prefetch-off geomean speedup of 0.6253× (prompt-bootstrap 95% interval 0.6211–0.6294), same-page Berti 0.9994× (0.9913–1.0073), and 6 MiB LLC 0.9999× (0.9999–1.0000) across 15 pairs per comparison. These are simulator results for the recorded windows. They are not direct hardware speedups or evidence that all LLM decode workloads behave the same way.

The baseline LLC demand MPKI rises across the three recorded context groups in the saved samples (3.832, 5.695, 9.330). The region table reports weight/KV/other counts; this data supports exploratory region analysis while retaining the classification limits above. These observations remain bounded to this model, prompt sample, capture point, and simulator setup.

### Experiment inventory field meanings

The CSV classifies the 60 P15 rows as validated because the analysis verifier succeeded for each selected run. `trace` points to the registered trace file; `cache_configuration` points to the effective per-attempt config; `result_location` and `evidence_location` point to simulator statistics and raw stdout/config/metadata. `prefetcher` names the assigned P15 variant. Prompt text is identified by its repository path and prompt-family ID; exact trace provenance is retained via the trace ID and SHA-256 in the canonical run and trace manifests.

## Phase 1/2 verification record

- Branch: `version2` in the nested `LLM-CacheLab` Git repository.
- Evidence verifier: `py -3 -c "from analysis.p15 import measured; runs, summary = measured(write=False); ..."` — 60 rows verified without regenerating outputs.
- Unit tests: `py -3 -m unittest discover -s analysis/tests -v` — 6 passed.
- Data mutation: none to raw experiment evidence. This audit and its CSV inventory are new documentation artifacts.

## Remaining manual inputs

No additional run is required to reproduce the checked-in 60-row inventory. New or broader scientific claims would need a separately scoped experiment. Team names/contributions and approvals require the project team’s factual input before submission documents can be finalised.

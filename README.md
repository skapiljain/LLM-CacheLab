# LLM-CacheLab

When a language model generates text, the CPU needs data from memory. Can it finish sooner if it brings some of that data into its cache ahead of time? This P15 project tests that question by recording short pieces of Qwen’s next-token calculation and replaying the same CPU instructions with different cache settings. [Three-page illustrated guide to the problem, method and results](output/pdf/P15-project-explained.pdf)

Standard prefetching finished sooner than switching prefetching off in all 15 recordings. Restricting the Berti prefetcher to its current memory page reduced its cross-page requests from **18,880 to zero**, with no clear overall change in simulated speed. Doubling the last-level cache from 3 to 6 MiB also made little difference in these samples. [Results and limits](docs/p15-results.md) · [Performance plot](results/p15/plots/speedup.png)

## Run the research dashboard

Use Python 3.11 or newer. The API and UI use only the Python standard library and serve on localhost.

```powershell
py -3 server.py
```

Open <http://127.0.0.1:8000>. Stop the server with `Ctrl+C`. The eight dashboard sections read the saved CSVs, raw simulator logs, and effective configs from this checkout. The original single-page offline demonstration remains at <http://127.0.0.1:8000/demo/offline.html> and requires its generated `demo/data.js` file.

### Local API

- `GET /api/dashboard/summary`
- `GET /api/experiments` (optional `status`, `variant`, or `context_tokens` query filters)
- `GET /api/experiments/{experiment_id}`
- `GET /api/experiments/{experiment_id}/results`
- `GET /api/experiments/{experiment_id}/logs`
- `GET /api/analysis/context-length`
- `GET /api/analysis/memory-access`
- `GET /api/analysis/page-crossing`
- `GET /api/analysis/cache-configurations`
- `GET /api/toolchain/status` performs a read-only comparison between an optional external toolchain and the P15 pins.
- `GET /api/research/findings`
- `GET /api/results/export`
- `POST /api/experiments` registers a pending request; it does not launch a simulator.
- `PATCH /api/experiments/{request_id}` can mark a registered request `running` or `failed`. Validation requires evidence and cannot be set through this endpoint.

The API binds to `127.0.0.1` and is intended for local research review. On Windows, the toolchain check looks for `E:\LLM-CacheLab`; set `LLMCACHELAB_TOOLCHAIN_ROOT` before starting the server to inspect a different checkout. This check never launches tools. New experiment execution still uses the documented Ubuntu/WSL workflow below, which requires the exact Intel Pin and ChampSim pins for P15.

Run the dashboard and backend checks from the repository root:

```powershell
py -3 -m unittest discover -s analysis/tests -v
node analysis/tests/test_dashboard.js
node --check demo/app.js
```

See the [Phase 6 final testing record](docs/phase6-final-testing.md) for checked evidence counts and verification limits.

The dashboard shows the 60 validated P15 runs. The offline example contains 15 trace cards derived from the same 15 held-out traces, and is not a separate evidence set.

## P15 follow-up study

We used five held-out prompt families at 512, 1,024 and 2,048 tokens. Intel Pin recorded a slice of the calculation for the second generated token. ChampSim replayed each recording under four settings, giving 60 runs. Each replay warmed up for 100,000 instructions and measured the next 900,000. The original pilot files below remain available for comparison.

- [Trace diagnosis and zero-hit checks](docs/p15-diagnosis.md) and [results and limitations](docs/p15-results.md)
- [Project audit and evidence inventory](docs/p15-audit-phase1-2.md), [dashboard integration/toolchain compatibility](docs/phase5-integration.md), and [final testing record](docs/phase6-final-testing.md)
- [Held-out samples](results/p15/preselected.csv), [raw P15 runs](results/p15/raw), and the [bootstrap table](results/p15/bootstrap.csv)
- [Region totals](results/p15/region-totals.csv), [public trace comparison](results/p15/public-comparison.csv), and [roofline estimate](results/p15/roofline.csv)
- [Literature and handwritten notes outline](docs/p15-literature.md), [checklist and learning log](docs/p15-submission-checklist.md), [report draft](docs/submission/P15-report-draft.pdf), and [slides](docs/submission/P15-slides-draft.pptx)

To verify the saved evidence and regenerate the tables, figures and dashboard data, use Python 3.11 or newer with Matplotlib from the repository root.

```sh
python -m unittest discover -s analysis/tests -v
python -m analysis.p15
python -m demo.build
```

The expected output includes `Verified 60 P15 runs` and `Exported 15 verified recordings`. Open the generated [context-length plot](results/p15/plots/llc-mpki.png) or [roofline plot](results/p15/plots/roofline.png) directly.

To replay the archived P15 traces in Ubuntu, install the prerequisites below, then run:

```bash
bash experiments/fetch.sh sources
bash configs/build_p15.sh
nice -n 12 python3 -m experiments.study run --raw .cache/p15-replay/raw
python3 -m analysis.p15 --verify-replay .cache/p15-replay/raw
```

The archive contains the bounded study recordings and checksums. GGUF weights, tool builds and official public trace downloads are cache inputs. The P15 build adds demand counters for three memory regions and a Berti page-crossing control. It preserves virtual addressing in both page variants. The capacity change is 4,096 to 8,192 LLC sets at 12 ways, 64 bytes per line and 35-cycle latency, or 3 MiB to 6 MiB.

To record new traces with the same preselection after the workload and tracer builds, run `python3 -m experiments.study capture --manifest .cache/recaptured-p15.csv`. Use that manifest to replay the new recordings into a scratch `--raw` directory. Keep the original archive for identical replay because recapturing can change virtual addresses. To prepare the two official AI/ML excerpts and the longer public baseline, run `bash experiments/fetch.sh public` and `python3 -m experiments.public_p15 public` in Ubuntu. The AI/ML excerpts are built from bounded 16 MiB compressed byte ranges.

## Original pilot

This pilot compares two CPU-only language-model decode traces. Each trace is replayed with the same ChampSim configuration twice, once with baseline prefetching and once with data prefetching disabled. See the [team plan](docs/team-plan.md) for the experiment design and the [pilot evidence](docs/pilot-evidence.md) for verified checks and results.

## Handoff files

| Producer | Handoff | Consumer |
| --- | --- | --- |
| Workload | A run directory with the invocation, model revision and SHA-256, prompt ID, actual token IDs and count, decode settings and boundary events | Trace capture |
| Trace capture | `traces/manifest.csv` and the compressed recordings it identifies | Simulation |
| Simulation | One run directory per run ID, containing numbered attempts with the command, effective config, metadata, stdout, stderr and measured output | Analysis |
| Analysis | `results/summary.csv`, the table of pairs and the two plots | Demo and reproduction |

The manifest's `source` is `real_decode`, `public`, or `tool_test`. `window` identifies the capture interval. `trace_instructions` counts available records and may be unknown for an external trace. `warmup_instructions` and `measured_instructions` are the requested replay counts. Give `complete_measured_tokens` only when the simulation interval matches complete generated-token boundaries. Empty CSV fields denote unavailable or inapplicable data.

The short and long target lengths are 512 and 2,048 prompt tokens. The run IDs are `short-baseline-p01`, `short-off-p01`, `long-baseline-p01`, and `long-off-p01`. Only runs sourced from real decode enter the pilot results. Keep public and tool tests in separate directories.

Faculty approval, GitHub ownership, visibility and collaborator assignments belong to the team. The pilot evidence is available in the local checkout.

## Review the saved pilot

Run these commands from the repository root with Python 3.11 or newer and Matplotlib. This works from PowerShell or Ubuntu. The saved simulator logs contain the data needed to regenerate both figures.

```sh
python -m unittest discover -s analysis/tests -v
python -m analysis.report
python -m analysis.plot
```

Open `results/validation.txt` to see which attempts passed. `results/summary.csv` links each verified run to its original completion and cache counters. `results/pairs.csv` gives the two cycle counts behind each speedup. The plot command saves two PNGs and prints their paths.

Open the images from PowerShell with these commands:

```powershell
Invoke-Item .\plots\llc-misses.png
Invoke-Item .\plots\prefetch-speedup.png
```

The parser verifies that each run's measured `Simulation` JSON and completion line agree. At the LLC, the demand counters are the sum of CPU 0's `LOAD` and `RFO` counters, using hits plus misses for accesses. The rate uses that access count. Writebacks, translations and prefetch requests are distinct ChampSim counters. The fixed-instruction capture yields misses per 1,000 instructions and IPC. The speedup is baseline cycles divided by prefetch-off cycles for an identical recording, warm-up and measured interval.

## Build and rerun in Ubuntu WSL or x86-64 Linux

Use a CPU with AVX2 and an Ubuntu 24.04 environment with GCC, GNU Make, Git, Python 3, curl, and xz. These are the additional system packages used in the verified build:

```bash
sudo apt-get install cmake ninja-build liblzma-dev zlib1g-dev libbz2-dev \
  nlohmann-json3-dev libfmt-dev libcli11-dev
bash experiments/fetch.sh sources
bash experiments/fetch.sh model
bash experiments/fetch.sh pin
bash experiments/fetch.sh public
bash workload/build.sh
bash tracing/build.sh
bash configs/build_sim.sh
```

The largest single download is the 491,400,032-byte official Qwen2.5-0.5B-Instruct Q4_K_M GGUF. The repository pins both tool source revisions and checks the model, Pin kit and public trace hashes. The simulator uses DPC-4's one-core full-bandwidth baseline, with Berti in L1D and Pythia in L2C. The off config changes those two modules to `no` while preserving the baseline's L1D address mode. Both builds use [the same retirement-boundary patch](configs/exact-retirement.patch) so a retirement batch cannot overshoot the requested window.

Run the independent tool checks:

```bash
python3 -m workload.run short
python3 -m workload.run long
python3 -m tracing.capture tiny tiny-test --count 25000 --warmup 2000 --measured 10000 \
  --manifest .cache/tiny-check.csv
python3 -m experiments.run tiny-test baseline tiny-test --manifest .cache/tiny-check.csv
python3 -m tracing.capture public dpc4-fotonik3d --warmup 10000 --measured 50000 \
  --manifest .cache/public-check.csv
python3 -m experiments.run dpc4-fotonik3d baseline public-baseline --manifest .cache/public-check.csv
```

To replay the original pilot, keep both archived compressed recordings at the paths in `traces/manifest.csv`. The runner verifies each SHA-256 before replay. Direct new logs to a scratch result directory for an independent reproduction:

```bash
bash experiments/pilot.sh traces/manifest.csv .cache/pilot-replay/raw
python3 -m analysis.report --raw .cache/pilot-replay/raw --output .cache/pilot-replay
```

To reproduce the workflow with new recordings instead, capture both contexts with a separate manifest and then pass that manifest to the runner:

```bash
python3 -m tracing.capture short short-decode-p01 --manifest .cache/new-pilot.csv
python3 -m tracing.capture long long-decode-p01 --manifest .cache/new-pilot.csv
bash experiments/pilot.sh .cache/new-pilot.csv .cache/new-pilot/raw
python3 -m analysis.report --raw .cache/new-pilot/raw --output .cache/new-pilot
python3 -m analysis.plot --results .cache/new-pilot --output .cache/new-pilot/plots
```

Each capture and replay allocates a new numbered attempt. To re-register a capture, use a fresh manifest path or a new trace ID. The branch includes the archived pilot traces referenced by its manifest. A new capture can produce a different trace hash. Saved raw logs suffice for chart reproduction.

## 1,024-token extension

The extension has a separate [pair table](results/extension-1024/pairs.csv) and uses the same two configurations and instruction counts. Verify its saved logs with:

```sh
python -m analysis.report --raw results/extension-1024/raw --output results/extension-1024 --depths middle
```

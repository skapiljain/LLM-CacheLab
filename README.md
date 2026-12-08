# LLM-CacheLab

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

Each capture and replay allocates a new numbered attempt. To re-register a capture, use a fresh manifest path or a new trace ID. When sharing the pilot, send the archived traces separately if teammates need to replay the original recordings. A new capture produces a new trace hash. Saved raw logs suffice for chart reproduction.

## 1,024-token extension

The extension has a separate [pair table](results/extension-1024/pairs.csv) and uses the same two configurations and instruction counts. Verify its saved logs with:

```sh
python -m analysis.report --raw results/extension-1024/raw --output results/extension-1024 --depths middle
```

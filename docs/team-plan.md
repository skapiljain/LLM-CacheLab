# LLM-CacheLab | Two-day implementation plan for four contributors

**Contributor status for P15.** This document preserves the original four-role pilot plan. The course brief describes individual work and permits a pair only with faculty permission. The permitted team size and final contributor credits require instructor confirmation. Use this plan as an implementation record until those details are confirmed.

**Goal.** Measure how the amount of prior text and the CPU's prefetch setting affect the work needed to generate the next tokens of a small language model. The result is a repeatable experiment, a table of measured runs and two graphs. This is a compressed pilot of the P15 study. Scope, team size and any substitution of public or synthetic traces need faculty agreement.

## 1. What the solution does

**Starting with an AI coding assistant?** Read the flowchart below once. Then open section 7, “Build with AI, stage by stage”. Use its first-session prompt in your project checkout. The stage numbers describe dependencies; members can run the three Day 1 checks in parallel.

### Follow one recording through the project

```mermaid
flowchart TD
    S["Short conversation"] --> T["M1 runs llama.cpp on the CPU"]
    L["Long conversation"] --> T
    T --> R["M2 records one decode trace per conversation with Intel Pin"]
    R --> A["M3 replays each trace in ChampSim with standard prefetching"]
    R --> B["M3 replays each trace in ChampSim with prefetching off"]
    A --> P["M4 pairs the logs by trace and analyses them in Python"]
    B --> P
    P --> G["Two graphs showing cache misses and simulated speedup"]
```

**Read the split in the middle.** A trace is a recording of the instructions and memory accesses made while the model writes its answer. Take the short conversation first. M2 records its decoding once. M3 gives that exact recording to both simulator settings. When both finish the same instructions, their cycle counts show how fetching data early affected that recording. Repeat with the long conversation. Two recordings therefore produce four simulation logs.

**Read the two graphs.** The first graph asks whether the CPU misses more often as the history grows, using the same setting at both lengths. The second asks which setting finishes each recording faster. The public trace used to check ChampSim is a separate setup test. The four pilot logs come from the two model recordings.

| Stage | Input and operation | Output and verification |
|---|---|---|
| Workload | Run one approved 0.5–1B parameter 4-bit model in llama.cpp on one CPU thread, CPU only. Use actual token counts for short and long prompts. | Record model checksum, revision, seed, thread settings, prompt IDs, input depth, generated tokens and token boundaries. Confirm the requested tokens really ran. |
| Capture | Use Intel Pin and a compatible ChampSim instruction tracer. Capture only a short decode window after prompt processing. Compress the trace. | Trace manifest with checksum, source, window and number of complete measured tokens. Replay a tiny sample before recording more. |
| Simulate | Replay each context's trace twice on one pinned DPC-4 ChampSim version, first with the baseline and then with data prefetching off. | Four raw outputs for two contexts. Record the resolved configs, warm-up and measured instruction counts. Paired runs must finish the same measured window. |
| Analyse | Parse demand counters and simulated cycles from the saved outputs using Python. | A CSV row per run, a table of paired speedups and two plots. Another member can regenerate the plots from the raw outputs. |

**Worked design.** Pilot targets of 512 and 2,048 prior tokens illustrate the short/long comparison. Tokenise the prompts first and keep the short input a prefix of the long one where practical. Record the same count of complete generated tokens in each context. Use 1,024 as the optional middle depth. The pilot determines a feasible decode window. Capture and simulation can be expensive even for one token. If needed, label a fixed-instruction slice as a partial-token sample and report IPC and misses per thousand instructions. Use the complete-token metrics only when the denominator matches the measured interval.

**Four questions, one dataset.** Compare contexts at fixed configuration to answer extension 1. For extension 2, attach a weight, KV or other/unknown tag to each original demand request using the allocation map from the same run. Count tags when a miss occurs at the chosen level; a count of traced accesses alone cannot identify which missed. For extension 3, replay the same trace with the same prefetcher and change only permission to predict across pages. For extension 4, compare the baseline with prefetch-off, then optionally compare the baseline with a larger LLC. Never interpret a change of prefetch algorithm as proof of a page-crossing effect.

## 2. GitHub setup and handoffs

Create one repository named LLM-CacheLab under the agreed owner and invite the other three collaborators. Start with one README commit on main, then branch from it. Use GitHub Issues with Todo, Doing, Review and Done. Keep the repo public or private according to faculty guidance. Each issue below names an owner and reviewer. Merge through a short pull request with the command run, output path, and verification performed. Sync main before starting the next dependent issue.

| Issue / branch | Owner and reviewer | Definition of done |
|---|---|---|
| #1 Workload / workload-pilot | Member 1; M2 reviews | A second person can reproduce one CPU-only run and identify where prompt processing ends. Config, prompts and token boundaries are available to M2. |
| #2 Trace / trace-pilot | Member 2; M3 reviews | Tiny decode trace replays. Manifest matches checksum, context and window. Share full trace via a permitted download link or local handoff. Region-label status is explicit. |
| #3 Simulator / sim-baseline | Member 3; M4 reviews | Baseline on one small public trace has raw logs and counters. Second config disables the intended data prefetchers. Same commands accept M2's trace. |
| #4 Analysis / analyse-results | Member 4; M1 reviews | Parser reads M3's actual outputs. CSV, graphs and reproduction instructions pass review against at least one raw counter. M4 coordinates merges and demo. |

**Directory ownership.** M1 owns workload/ and its configuration and prompts. M2 owns tracing/ for the capture procedure and traces/manifest.csv. M3 owns configs/, experiments/ and results/raw/. M4 owns analysis/, results/summary.csv, plots/ and the main README. Each member writes their own evidence note under docs/. Add scripts as they become runnable. Ignore downloaded models, full traces, build directories and virtual environments. Commit small logs, pinned versions, checksums and permitted retrieval instructions.

**Shared record agreed before the first run.** Use a run ID such as short-baseline-p01. Record trace ID and hash, trace source (real decode, public or synthetic), model and prompt IDs if known, context tokens, measured generated tokens if known, variant, simulator commit, warm-up instructions, measured instructions, cycles, cache level, demand accesses, demand misses and raw log path. Keep unsupported counters empty with a reason. Save this row or an error record even for failed runs. A missing counter is different from a measured zero.

## 3. Two-day clock

Times are suggested hands-on work blocks, assuming about six coordinated hours per day. A simulator run can continue unattended. Agree on a common WSL/Linux environment for trace capture and record hardware and tool versions. The first half-hour is for planning and approvals if still pending.

| Time | Parallel actions | Checkpoint |
|---|---|---|
| Day 1, first 30 minutes | All four agree on the two contexts, model, compute host, repo access, pilot window, run IDs and roles. M4 records decisions. | One shared experiment plan and four assigned issues. |
| Day 1, next 2 hours | M1 runs the model. M2 tests Pin and the format-compatible tracer on a tiny program. M3 builds the pinned simulator and runs one public trace. M4 prepares the schema and README and checks counter definitions with M3. | First raw baseline log; traced tiny program; one model run. Record blockers immediately. |
| Day 1, next 2 hours | M1 hands token boundaries to M2. M2 captures the shortest feasible real decode trace. M3 replays it and starts a prefetch-off pair. M4 validates parsing on M3's public log. | Confirm that one real trace replays; estimate capture time, trace size and simulation time from this pilot. |
| Day 1, final block | All decide how many paired runs fit. Start longer approved jobs. If real tracing is blocked, obtain faculty agreement for the guide's fallback and keep the public-trace demonstration moving. | Post trace IDs, commands, logs, timings and next owner in issues. |
| Day 2, first half | M1 and M2 produce the second context if feasible. M3 runs baseline/off for both contexts. M4 validates paired windows, computes metrics and checks the raw counters. | Target four valid runs. With one real trace pair, report only the configuration comparison. |
| Day 2, second half | M4 generates figures. M1 independently reproduces them. M2 documents attribution limits. M3 verifies the resolved configs and readme replay command. Each member records their work and prepares a viva explanation. | Tag the reviewed commit as pilot-v1. Show a trace manifest, raw run, CSV row, graph and limitations. |

### Testing phase — prove each handoff works

Run these checks as the components become available. M4 records the command, observed outcome, and evidence path in the relevant GitHub issue. A teammate can then inspect the same evidence.

| Owner | Test | What counts as a pass |
|---|---|---|
| M1 | Run the short prompt on the selected model. Inspect the settings and generation log. | CPU-only execution, one thread, actual input length and a known start of decoding. Save the model revision and log. |
| M2 + M3 | Trace a tiny program to test the format, then replay a short trace from real decoding. | ChampSim reads the real trace and completes the requested window. Its checksum matches the manifest. Save start/end boundaries and mark any partial-token window. |
| M3 | Replay one public trace under the standard configuration. Inspect the resolved baseline and prefetch-off configs before the paired runs. | The baseline produces measured cycles, instructions and cache counters. The config diff shows only the intended change in data prefetching. |
| M4 | Test the parser and speedup calculation on a **synthetic test fixture**. Use equal instruction counts, 1,200 baseline cycles and 1,000 off cycles. Then change one trace ID or remove a required counter. | The valid fixture gives 1.20× for off relative to baseline. The mismatched pair is flagged, and a missing counter stays missing. Keep fixtures outside the measured results. |
| M4 + M1 | Check one real CSV row against the measured section of its raw log and regenerate the graphs from the documented inputs. | Cycles, instructions and demand misses agree with the log. The plotted point matches the CSV and the chart shows its unit. |

### Execution phase — produce the four pilot runs

1. **Freeze the inputs (M1 + M2).** Enter both real trace IDs, hashes, actual context lengths and decode windows in the manifest. If only the short trace is ready, execute its pair first. Register the long trace before running its pair.
2. **Replay each row (M3).** Use the pinned ChampSim build and the tested commands. Save one raw log per run under `results/raw/`. These are suggested IDs for one prompt pair.

| Run ID | Input recording | Simulator setting |
|---|---|---|
| `short-baseline-p01` | Short trace | Standard prefetching |
| `short-off-p01` | Same short trace | Data prefetching off |
| `long-baseline-p01` | Long trace | Standard prefetching |
| `long-off-p01` | Same long trace | Data prefetching off |

3. **Validate the pairs (M3 + M4).** Within each pair, match trace hashes, warm-up, measured instruction counts and all settings outside the prefetch change. If one run stops early, keep its log, flag the pair as incomplete and rerun the failed row before computing speedup.
4. **Generate the evidence (M4).** Write one row per completed run to `results/summary.csv`. Generate the two graphs in section 5. Use per-token units only for a known whole-token window. Keep public-trace checks and synthetic fixtures in separately labelled folders.
5. **Demonstrate (M1–M4).** Pick one point on the speedup graph. Show the two real logs, divide baseline cycles by off cycles, and point to the matching value on the graph. If only one context finished, present that pair and mark the context comparison pending.

## 4. If a third day is available

Finish missing core runs and reproduce them first. Choose the next extension by evidence and available machine time:

1. Add the 1,024-token context or an independent second prompt pair to check whether the initial observation persists.
2. If the baseline build is stable, change only LLC capacity, record both sizes and rerun an existing trace. This is a cache-size sensitivity test.
3. If page-crossing behaviour is understood in the pinned prefetcher, verify the difference on an access pattern that crosses a page and log actual cross-page requests before comparing decode runs. Verify useful-prefetch and memory-traffic counter definitions in this version.
4. If weight and KV buffers are identified, validate demand-miss attribution on a tiny labelled run. Weight + KV + other must equal total comparable demand misses. Report unknown coverage. A real allocation map alone is an intermediate milestone.

For the full P15 study, retain the held-out prompt comparisons, geometric-mean speedup with uncertainty across independent traces, roofline estimate and DPC-4 AI/ML comparison as follow-up work. The two-day pilot supports observations about its tested traces. Preserve a dated list of pending requirements for faculty review.

## 5. Analysis and demo

- Demand miss rate = demand misses / demand accesses at the same cache level. Keep read/write and request definitions consistent. Report the access count alongside the rate.
- IPC = measured instructions / simulated cycles. Matched-trace speedup = baseline cycles / variant cycles. A ratio greater than 1 means the variant completed the same work faster in simulation.
- Misses per 1,000 instructions = 1,000 × demand misses / measured instructions. Cycles per token = measured cycles / complete tokens in the measured window.
- Plot 1: context length on the horizontal axis, LLC demand misses per token (or per 1,000 instructions) on the vertical axis; label the unit. Plot 2: paired speedup for each context, with baseline at 1.0. Report results even when a variant is slower.
- If only public traces run, demonstrate trace replay and configuration sensitivity. Public traces without known prompt lengths or labels cannot establish context-length or weight-versus-KV findings. Label synthetic observations as synthetic.
- Demo order: M1 shows two inputs; M2 shows how the trace was obtained; M3 shows two resolved configs and one raw output; M4 traces one graph value back to its CSV row and raw counters. Declare AI assistance and retain individual evidence required by faculty.

## 6. AI prompt for each contributor

Paste the following into your coding assistant on your assigned branch. Fill in the role, issue and paths from section 2.

“I am Member [number] of LLM-CacheLab, working on [issue] in [owned paths]. Read the team plan, inspect the actual repository, and check the pinned upstream tool documentation before proposing commands. My input is [handoff], and my output must satisfy [definition of done]. Start with the smallest real run that verifies my component. Reuse existing scripts. Do not invent flags, counters, labels, timings or results. Keep large downloads out of Git and tell me their size before fetching. Do not change another member's interface without flagging the dependency. Run the checks you can. Return changed files, exact command, observed output, one simple explanation for viva, unresolved blockers and the next member's handoff. If you cannot execute a command, mark it unverified.”

### Copy-paste prompt for the testing and execution phases

```text
I am Member [1/2/3/4] of LLM-CacheLab. Read this team plan and my assigned GitHub issue. Explain my part of the flow in three sentences: what I receive, what I do and who uses my output. Inspect the repository, my branch and the actual tool versions.

Start with my row in the testing phase. Use a small input, give the exact command for this checkout, and run it if you have access. Record the expected outcome, observed outcome, evidence path and pass/fail status. Label synthetic fixtures separately. If a check fails, help me fix the smallest failing step and repeat it.

Once my inputs pass, carry out my part of the execution phase. Use the trace manifest and four run IDs in this plan. Record commands, versions, config IDs and raw log paths. Form a speedup pair only after verifying the same trace and measured window. For graphs, explain one measured point from its raw counters. If my teammate's input is missing, name the needed file and complete any independent test I can run now.

End with a short GitHub handoff: what I verified, the files to review, any unfinished runs, and the next owner. Report only work actually executed as measured.
```

### Copy-paste prompt for Eraser or another diagram tool

```text
Draw a top-down flowchart for the planned LLM-CacheLab pilot on one presentation slide. Begin with two boxes, Short conversation and Long conversation. Connect both to Member 1 running the same small language model on one CPU thread. Member 2 uses Intel Pin to record one decoding trace for each conversation. Split here: Member 3 replays EACH trace in ChampSim twice, once with standard prefetching and once with data prefetching off. Merge the branches at Member 4, who checks the four logs and compares matching pairs in Python. End with two labelled outputs: cache misses by conversation length and simulated speedup by setting. Under the split write “Same recording, two settings.” Use short labels and readable arrows. Keep all results unfilled since the experiments are planned.
```

**Reference entry points:** [P15 closest prior study, section 5.1](https://arxiv.org/html/2506.01827v1), [llama.cpp](https://github.com/ggml-org/llama.cpp), [DPC-4 simulator, traces and evaluation](https://github.com/CMU-SAFARI/DPC4).

## 7. Build with AI, stage by stage

### Before you type the first prompt

1. **Team lead:** Once the four-person pilot is approved, create or open the shared GitHub repository. Put this document at `docs/team-plan.md` and commit it on the starting branch. Use the four issues in section 2; write the actual issue numbers beside the names if GitHub assigns different numbers.
2. **Each member:** Clone that same repository into Ubuntu under WSL, or open your existing clone. In VS Code, Cursor, Claude Code or Codex, open the repository root. Open a WSL terminal there. A chat that cannot see your checkout can explain commands, but only local output confirms that they ran.
3. **Check your location before edits.** Run the commands below. The first prints the repository root, the second shows the branch and any uncommitted work, and the third identifies the exact starting revision. Confirm the folder is LLM-CacheLab. Keep existing edits intact. Switch to your assigned branch from section 2, creating it from the team's agreed starting revision if necessary.

```bash
git rev-parse --show-toplevel
git status --short --branch
git rev-parse --short HEAD
```

### First-session prompt — paste this once per member

```text
I am Member [1, 2, 3 or 4] on branch [branch], assigned to issue [issue].
Read docs/team-plan.md and the existing README. Our two-day goal is a short and a long CPU decode trace, each replayed under baseline and prefetch-off, with real logs and two reproducible graphs.

First inspect my checkout, current branch, existing changes, available tools and input files. Tell me in three lines what I receive, what I implement and which teammate needs the result. Identify my earliest runnable stage in section 7. Show a small file-by-file change list, then implement that stage within my owned paths. Reuse existing files if they serve the same purpose. Preserve the folder names, agreed CSV fields, run IDs and teammates' edits.

Check commands and flags against the pinned version's README, source or local help. Record the exact working command after testing. Start with a tiny input. If you encounter an error, keep the failing log and investigate the first failing operation. Protect existing successful outputs. If you lack terminal access, give me one WSL command batch and tell me which output to paste back.

End with the acceptance check, observed result, files changed, evidence path and next owner. Label unexecuted work as planned. Stop at the handoff so I can understand what just ran.
```

### Stage 0 — Agree on the files the four parts exchange

**Owner:** M4 coordinates a 15-minute kickoff with all four members. Do this before anyone writes a parser or experiment runner.

| Producer | File or folder the next member reads | Agreement |
|---|---|---|
| M1 | `workload/` | One recorded invocation and prompt metadata per workload. Include model revision, actual context tokens, requested output tokens, thread count and decode-boundary method. |
| M2 | `traces/manifest.csv` | One row per recording. Include trace ID, source, checksum, retrieval location, workload ID and measured window. Record complete measured tokens when known. |
| M3 | `results/raw/` | One directory per run ID. Keep the original simulator output, command, trace hash, resolved config and completion status together. Keep attempts distinguishable on retry. |
| M4 | `results/summary.csv` and `plots/` | One measured row per completed run. Link back to its raw log. Graphs read the summary and use the units from section 5. |

Agree on column names once in the README. Each owner updates their producer and its consumer together if a field changes. **Done when** all four can point to the file they read and the file they produce.

### Stage 1 — Establish three independent starting points on Day 1

| Owner | Implementation order | First proof to save |
|---|---|---|
| M1 · Model | Check CPU mode, RAM and free disk. Select an approved small 4-bit model. Build or locate the pinned llama.cpp runner. Use its actual help to run a short prompt on one CPU thread. Save a repeatable invocation under `workload/`. | Log showing model identity, CPU execution, actual prompt depth and generated token count. Tell M2 where the prompt phase ends. |
| M2 · Tracer | Identify the trace format required by M3's fork. Check Pin compatibility on the chosen machine. Build the matching instruction tracer. Capture a tiny program and pass the recording to M3 for replay. | A nonempty trace with a checksum, provenance and successful replay. Label it as a tool test. |
| M3 · Simulator | Follow the official DPC-4 link to the simulator, pin its revision and inspect its build instructions. Download one small compatible public trace. Build the baseline, inspect the effective prefetchers and run a short warm-up plus a measured window. | First real simulator log with completed instructions, cycles and accessible cache counters. Send this file to M4 immediately. |

**Meanwhile, M4** prepares the run schema and implements the metric tests in section 3. Build the log parser against M3's first real output. This prevents four AI sessions from independently guessing a simulator output format.

### Stage 2 — Connect the model, tracer and simulator

1. M1 identifies a decode boundary in the pinned model runner. M2 uses that boundary to start a short capture after prompt processing. If using an instruction-limited window, record how it was selected and whether it spans complete tokens.
2. M2 compresses the recording, records its checksum and adds a manifest row. M3 replays it with the same simulator that passed the public-trace test. Compare the measured instruction count with the expected window and save the completion log.
3. Measure the wall-clock time and disk use of this first replay. Use those observations to decide how much of the second context fits before submission. Capture the second context using the same sampling rule.

**Done when:** M3 can take a real decode trace ID from the manifest, locate the corresponding file and replay it. A successful public replay proves simulator setup; this stage proves the LLM-to-simulator connection.

### Stage 3 — Implement one repeatable experiment runner

**Owner:** M3, reviewed by M4. Keep the runner in `experiments/` and the two configuration definitions in `configs/`. Reuse equivalent existing files.

1. Make the runner accept a trace ID and a configuration ID. Look up the trace, validate its checksum and select the resolved baseline or prefetch-off configuration. Use the known-good invocation from stage 1.
2. For each run, write the command, versions and measured-window settings to its output directory. Capture stdout, stderr and exit status. Mark completion only after a successful exit and the expected measured instruction count.
3. Test the short baseline/off pair first. Confirm that the trace hash and window match and that the intended prefetch setting changed. Then execute the long pair. Use the four run IDs from section 3.
4. On retry, retain the original failure log and give the attempt a distinct location. Select one verified attempt per run ID for analysis so repeated attempts do not duplicate data.

**Done when:** Each completed pair has two inspectable logs and a reproducible command. If only one pair finishes, M4 can still compare the two configurations for that context.

### Stage 4 — Turn the logs into two explainable graphs

**Owner:** M4, reviewed by M1. Implement a parser in `analysis/` that reads completed measured intervals and writes the agreed summary. Pair by trace checksum and window; use the config ID to identify the baseline and variant. Flag missing counters, duplicate run IDs, incomplete runs and zero denominators before plotting.

Test the parser on one genuine log by checking its cycle count and demand misses manually. Test the speedup calculation separately with the labelled fixture in section 3. Then implement the two plots in section 5 and record the exact regeneration command in the README.

**Done when:** M1 can take one point on a graph, find the CSV row or pair of rows behind it, and calculate the same value from the original logs. Per-token labels require verified complete-token boundaries.

### Stage 5 — Integrate and demonstrate by the end of Day 2

Each member opens a small pull request with the input used, exact command, observed outcome and evidence path. M4 integrates the reviewed stages. From a separate checkout of the integrated revision, M1 follows the README to regenerate the figures from the saved logs. This checks that the demo does not depend on a teammate's private file path. List separately the inputs needed to replay a simulation from scratch.

**Demo sequence:** M1 opens the two prompt records. M2 locates one trace by its ID. M3 opens that trace's two raw logs. M4 uses their cycle counts to explain the matching speedup point. Report how many of the four planned runs actually passed.

### Stage 6 — Choose a Day 3 extension after the core demo works

Choose one feasible item from section 4. For a larger LLC, change only capacity and rerun a known trace. For page crossing, first demonstrate a real change in cross-page predictions. For weight/KV attribution, validate address labels and miss accounting before plotting results. Give the extension its own config or evidence path so the four pilot runs remain reproducible.

### If the AI hits an error or a new chat loses context

| Symptom | Check first | Productive next action |
|---|---|---|
| A command or flag is unknown | Executable path, pinned revision and its local help | Fix the invocation for that version. Rerun the smallest smoke test and update the README with the verified command. |
| Public trace works but the model trace fails | Trace format, compression, integrity and capture boundary | Retry the tiny-program trace with the same tracer/simulator pair. Preserve the failed model trace metadata. Continue public-trace analysis separately. |
| Baseline/off instruction counts differ | Completion status, hash and warm-up/measured windows | Identify the bad row and rerun only that attempt. Form the pair after it matches. |
| Script returns a blank counter or graph | Exact measured section in the raw log, counter names and units | Compare one raw entry manually. Record an unavailable value explicitly and regenerate only supported metrics. |
| AI proposes renaming folders or rebuilding the project after an error | Current branch, working diff, issue scope and last passing command | Keep successful components. Reproduce the failure in the smallest affected component before changing shared interfaces. |

**Resume prompt.** Copy the actual error and fill in the brackets. This also works when another member takes over.

```text
Read docs/team-plan.md section 7. I am M[number] on [branch] at [commit]. Stage [number] last passed using [command]; the evidence is [path]. The next command [command] produced [exact error]. Inspect the current diff and the relevant log. Explain the likely cause in simple words, test the smallest correction and rerun the failed acceptance check. Preserve other members' files and earlier results. Report what changed, what passed, and the exact next handoff.
```

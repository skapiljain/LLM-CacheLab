# Phase 5 — dashboard and evidence integration

Phase 5 connects the dashboard pages to the checked-in P15 evidence tables and raw run files. All work is in the nested `LLM-CacheLab` repository on `version2`.

## Integrated data flow

- `server.py` reads the canonical P15 run, preselection, trace, region-total, and bootstrap CSVs on each request.
- The browser dashboard requests summary, context-length, memory-region, page-crossing, configuration, and findings data from the local API.
- Experiment records link to the effective ChampSim config, run metadata, stats JSON, trace file/hash, and raw stdout log. The server only serves project files from the documented evidence directories.
- Filters apply to status, prompt length, and configuration. Comparisons use the matched tables generated from the saved runs. The CSV download exports the same run-level records served by the API.
- New requests are stored under `.cache/experiment-registry.json`, which is ignored by Git. A request may be marked running or failed; only the evidence verifier determines whether a measured row is validated.
- The original offline demo remains available separately and is still sourced from its generated 15-trace payload.

## E: toolchain compatibility check

The offered E: setup was inspected without changing its files. `Ubuntu-LLMCacheLab` is a WSL 2 distro. Its ChampSim binary returned success for `--help`, its Pin tracer shared library is present, and the installed Pin kit is `pin-external-4.0-99633-g5ca9893f2-gcc-linux`. The E: ChampSim source is revision `5f0be14a12f81baec35583dd4721afa654e93981`.

That environment belongs to a separate Extension 1 checkout: its README specifies Qwen3-0.6B, four CPU threads, and a 100-million-instruction sample. This P15 study instead pins Qwen2.5-0.5B-Instruct Q4_K_M, one thread, ChampSim revision `6513c5c45212ca677a9f046a51f278a70b0360f0` plus the P15 instrumentation patches, and Intel Pin 4.4 with a pinned archive checksum. The source revisions and runtime configurations do not match, so using the E: binary for P15 replay would not be a reliable reproduction.

No P15 replay was started with the mismatched E: binary, and no saved experiment evidence was modified. To reproduce the archived study, build the pinned P15 simulator and Pin 4.4 using the commands in `README.md` from this checkout, in Ubuntu/WSL. The web form records a pending request and does not launch an incompatible toolchain.

The local dashboard now exposes `GET /api/toolchain/status` and shows the result in Project Information. It checks the detected ChampSim source revision, Pin kit version, model identity/checksum, and thread count against this P15 checkout. This read-only compatibility gate makes the E: tools visible to the project without mixing their separate workload or results into P15. Set `LLMCACHELAB_TOOLCHAIN_ROOT` before starting the server to inspect a different checkout.

## Verification

- Python compilation passed for the API and its tests.
- Eight tests passed: six existing analysis checks plus two API integration checks.
- API tests exercise summary, all analysis routes, experiment list/detail, saved results, raw logs, CSV export, static dashboard files, pending-request registration, and the rule preventing a request from being marked validated without evidence.
- JavaScript syntax check passed with `node --check demo/app.js`.
- A browser smoke review confirmed the dashboard loads the saved summary and context-length analysis. Windows browser automation could not reliably click the resized Chrome navigation targets; the API and route code are covered by the integration checks.
- The dashboard server binds only to `127.0.0.1`. The local server used for the smoke check was stopped after verification.

## Phase 5 outcome

The overview and evidence-analysis screens consume the local API; the project-information screen links to the source documents. Experiment filters, run details, log/result access, comparison views, CSV export, and request-status tracking are integrated. The backend does not execute arbitrary commands or label a run validated without simulator evidence. New P15 simulation runs still require the exact pinned Ubuntu/WSL toolchain described above.

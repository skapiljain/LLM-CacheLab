# Phase 6 — final testing record

Testing was performed on the nested `LLM-CacheLab` repository's `version2` branch. The checked-in 60-run evidence was read and validated; analysis outputs and raw experiment files were not regenerated or modified.

## Checks run

- Python compilation passed for `server.py` and `analysis/tests/test_server.py`.
- `py -3 -m unittest discover -s analysis/tests -v`: **9 tests passed**. This includes the six existing analysis tests and API tests for endpoint responses, filters, context metric consistency against `runs.csv`, page-crossing counter consistency, result/log retrieval, CSV export row count, pending-request validation rules, and static path containment.
- The non-writing P15 verifier `measured(write=False)` checked **60 simulator rows**, **15 trace IDs**, and **12 bootstrap summary rows** against saved raw logs and configurations.
- `node analysis/tests/test_dashboard.js`: rendered all **8 dashboard sections** with API-shaped records, checked displayed status/evidence fields, and verified the eight navigation links and hash navigation handler.
- `node --check demo/app.js` passed.
- `git diff --check` reported no whitespace errors.
- The README startup command `py -3 server.py` started successfully. Local HTTP requests returned 200 for the home page, analysis API, CSV export, and preserved offline demo. The server was stopped after the check.
- A browser smoke review displayed the overview and context analysis. Chrome's resized window made automated navigation clicks return out-of-bounds coordinates, so the remaining page-template/navigation check was performed by the dependency-free Node smoke test.

## Evidence and toolchain limits

- No fresh ChampSim replay was run. The E: toolchain is a separate experiment setup and does not match P15's pinned model, thread count, ChampSim revision, or Pin version. The incompatibility is documented in [phase5-integration.md](phase5-integration.md).
- No clean Git checkout was created. The local startup was tested from the current working tree, and the dashboard has no third-party Python dependencies. Full trace recapture/replay remains an Ubuntu/WSL operation using the exact pinned P15 sources and Pin 4.4.
- Browser navigation was not fully driven by mouse automation; all eight page render functions, navigation link count, and hash handler were checked programmatically.

## Outcome

The local dashboard/API integration passes the available data, route, rendering, and startup checks. The checked-in study evidence still validates as 60 matched simulator runs. Broader hardware claims, additional models/workloads, and an exact-toolchain replay remain outside this verification record.

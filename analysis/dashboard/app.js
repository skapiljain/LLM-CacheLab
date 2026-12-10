(() => {
    const state = {
        data: null,
        version: null,
        liveFingerprint: null,
        filters: {
            dataset: "all",
            context: "all",
            workload: "all",
            llc: "all",
        },
        hasAnalysed: false,
        analysisFailed: false,
        analysedScope: null,
        lastRunMeta: null,
        activeAnalysisId: null,
        activeSimId: null,
        pollTimer: null,
        jobPollTimer: null,
    };

    const el = {
        stateIndicator: document.getElementById("state-indicator"),
        lastUpdated: document.getElementById("last-updated"),
        error: document.getElementById("error-banner"),
        liveStrip: document.getElementById("live-status-strip"),
        newResultsAlert: document.getElementById("new-results-alert"),
        filterDataset: document.getElementById("filter-dataset"),
        filterContext: document.getElementById("filter-context"),
        filterWorkload: document.getElementById("filter-workload"),
        filterLlc: document.getElementById("filter-llc"),
        runBtn: document.getElementById("run-analysis-btn"),
        analysisStatusLine: document.getElementById("analysis-status-line"),
        analysisStatusBox: document.getElementById("analysis-status-box"),
        analysisErrorBox: document.getElementById("analysis-error-box"),
        preRunMsg: document.getElementById("pre-run-message"),
        resultsArea: document.getElementById("results-area"),
        prefetchResultsBlock: document.getElementById("prefetch-results-block"),
        essentialGrid: document.getElementById("essential-grid"),
        cmpTbody: document.getElementById("cmp-tbody"),
        graphsGrid: document.getElementById("graphs-grid"),
        llcBlock: document.getElementById("llc-block"),
        llcEmpty: document.getElementById("llc-empty"),
        llcSummary: document.getElementById("llc-summary"),
        llcTableWrap: document.getElementById("llc-table-wrap"),
        llcTbody: document.getElementById("llc-tbody"),
        exportCsvBtn: document.getElementById("export-csv-btn"),
        exportPdfBtn: document.getElementById("export-pdf-btn"),
        validationBrief: document.getElementById("validation-brief"),
        analysisLogSection: document.getElementById("analysis-log-section"),
        analysisLogBox: document.getElementById("analysis-log-box"),
        validationOutcomes: document.getElementById("validation-outcomes"),
        simTrace: document.getElementById("sim-trace"),
        simVariant: document.getElementById("sim-variant"),
        startSimBtn: document.getElementById("start-sim-btn"),
        stopSimBtn: document.getElementById("stop-sim-btn"),
        simNote: document.getElementById("sim-note"),
        simLogBox: document.getElementById("sim-log-box"),
    };

    const fmtInt = (v) => (v === null || v === undefined || v === "" || !Number.isFinite(Number(v)) ? "N/A" : Math.round(Number(v)).toLocaleString("en-US"));
    const fmtFloat = (v, d = 2) => (v === null || v === undefined || v === "" || !Number.isFinite(Number(v)) ? "N/A" : Number(v).toFixed(d));
    const fmtSignedPct = (v) => {
        if (v === null || v === undefined || !Number.isFinite(Number(v))) return "N/A";
        const n = Number(v);
        if (Math.abs(n) < 0.005) return "0.00%";
        return `${n > 0 ? "+" : ""}${n.toFixed(2)}%`;
    };
    const fmtSignedDec = (v, d = 2) => {
        if (v === null || v === undefined || !Number.isFinite(Number(v))) return "N/A";
        const n = Number(v);
        if (Math.abs(n) < 0.5 * Math.pow(10, -d)) return (0).toFixed(d);
        return `${n > 0 ? "+" : ""}${n.toFixed(d)}`;
    };
    const fmtDuration = (secs) => {
        if (secs === null || secs === undefined || !Number.isFinite(Number(secs))) return "Unavailable";
        const s = Math.max(0, Number(secs));
        return s < 60 ? `${s.toFixed(1)}s` : `${Math.floor(s / 60)}m ${Math.floor(s % 60)}s`;
    };
    const esc = (s) => String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

    function badgeClass(status) {
        if (["Verified", "Completed", "Analysed", "Helped"].includes(status)) return "badge-ok";
        if (["Running", "Queued"].includes(status) || status.includes("Running")) return "badge-info";
        if (["Missing", "Failed", "Hurt"].includes(status)) return "badge-err";
        if (["Idle", "No change", "No meaningful change", "Stopped", "Historical"].includes(status)) return "badge-neutral";
        return "badge-warn";
    }

    function geomean(nums) {
        const valid = nums.filter((v) => Number.isFinite(v) && v > 0);
        return valid.length ? Math.exp(valid.reduce((s, v) => s + Math.log(v), 0) / valid.length) : null;
    }

    function mean(nums) {
        const valid = nums.filter((v) => Number.isFinite(v));
        return valid.length ? valid.reduce((a, b) => a + b, 0) / valid.length : null;
    }

    function classifyByCycles(cyclesOn, cyclesOff) {
        if (!Number.isFinite(cyclesOn) || !Number.isFinite(cyclesOff)) return "Missing";
        if (cyclesOn < cyclesOff) return "Helped";
        if (cyclesOn > cyclesOff) return "Hurt";
        return "No change";
    }

    // ------------------------------------------------------------------
    // CASCADED 4-DROPDOWN DISCOVERY (Prefetch On/Off is automatic!)
    // ------------------------------------------------------------------
    function getScopedRuns() {
        if (!state.data) return [];
        const datasets = state.data.datasets || {};
        if (state.filters.dataset !== "all" && datasets[state.filters.dataset]) {
            return (datasets[state.filters.dataset].runs || []).filter((r) => r.validation_status === "Verified");
        }
        return (state.data.unique_runs || []).filter((r) => r.validation_status === "Verified");
    }

    function setSelectOptions(node, items, allValue, allLabel, emptyLabel, currentVal) {
        if (!node) return "";
        if (!items.length) {
            node.innerHTML = `<option value="">${esc(emptyLabel)}</option>`;
            return "";
        }
        const opts = [];
        if (allLabel !== null) opts.push(`<option value="${esc(allValue)}">${esc(allLabel)}</option>`);
        items.forEach((it) => opts.push(`<option value="${esc(it.val)}">${esc(it.label)}</option>`));
        node.innerHTML = opts.join("");
        const validVals = [...node.options].map((o) => o.value);
        node.value = validVals.includes(currentVal) ? currentVal : (allLabel !== null ? allValue : items[0].val);
        return node.value;
    }

    function populateDependentDropdowns() {
        const avail = state.data?.available_filters;
        if (!avail) return;

        // 1. Experiment / Dataset
        const dsList = (avail.datasets || []).map((d) => ({ val: d.id, label: d.title }));
        state.filters.dataset = setSelectOptions(
            el.filterDataset,
            dsList,
            "all",
            dsList.length ? "All Experiments" : null,
            "No available experiments found",
            state.filters.dataset
        );

        const baseRuns = getScopedRuns();

        // 2. Context Length
        const ctxNums = [...new Set(baseRuns.map((r) => Number(r.context_tokens)).filter((n) => Number.isFinite(n) && n > 0))].sort((a, b) => a - b);
        const ctxItems = ctxNums.map((c) => ({ val: String(c), label: `${c.toLocaleString()} tokens` }));
        state.filters.context = setSelectOptions(
            el.filterContext,
            ctxItems,
            "all",
            ctxItems.length > 1 ? "All Context Lengths" : null,
            "No context lengths available",
            state.filters.context
        );

        const afterCtx = state.filters.context === "all" ? baseRuns : baseRuns.filter((r) => String(r.context_tokens) === state.filters.context);

        // 3. Workload / Trace
        const workloads = [...new Set(afterCtx.map((r) => r.trace_id).filter(Boolean))].sort();
        const wlItems = workloads.map((w) => ({ val: w, label: w }));
        state.filters.workload = setSelectOptions(
            el.filterWorkload,
            wlItems,
            "all",
            wlItems.length > 1 ? "All Workloads" : null,
            "No workloads available",
            state.filters.workload
        );

        const afterWl = state.filters.workload === "all" ? afterCtx : afterCtx.filter((r) => r.trace_id === state.filters.workload);

        // 4. LLC Capacity
        const llcs = [...new Set(afterWl.map((r) => r.llc_capacity_mib).filter(Boolean))].sort();
        const llcItems = llcs.map((c) => ({ val: c, label: c }));
        state.filters.llc = setSelectOptions(
            el.filterLlc,
            llcItems,
            "all",
            llcItems.length > 1 ? "3 MiB & 6 MiB (Compare)" : null,
            "No LLC capacities available",
            state.filters.llc
        );

        if (el.simTrace) {
            const traces = state.data.traces || [];
            const prev = el.simTrace.value;
            el.simTrace.innerHTML = traces.length
                ? traces.map((t) => `<option value="${esc(t.trace_id)}">${esc(t.trace_id)} (${t.context_tokens} tok)</option>`).join("")
                : `<option value="">No traces available</option>`;
            if ([...el.simTrace.options].some((o) => o.value === prev)) el.simTrace.value = prev;
        }
    }

    // Match verified pairs strictly inside the chosen scope
    function getMatchedDataForScope(scope) {
        const f = scope || state.filters;
        const singleLlcInLlcStudy = f.llc !== "all" && f.dataset === "m4_llc_study";
        const only6MibSelected = f.llc === "6 MiB" && f.dataset !== "m4_llc_study";

        const prefPairs = (state.data.unique_prefetch_pairs || []).filter((p) => {
            if (f.dataset !== "all" && p.dataset_id !== f.dataset) return false;
            if (f.context !== "all" && String(p.context_tokens) !== f.context) return false;
            if (f.workload !== "all" && p.trace_id !== f.workload) return false;
            if (f.llc !== "all" && p.llc_capacity_mib !== f.llc) return false;
            return true;
        });

        const llcPairs = (state.data.unique_llc_pairs || []).filter((p) => {
            if (f.dataset !== "all" && f.dataset !== "m4_llc_study" && p.dataset_id !== f.dataset) return false;
            if (f.context !== "all" && String(p.context_tokens) !== f.context) return false;
            if (f.workload !== "all" && p.trace_id !== f.workload) return false;
            if (f.llc !== "all") return false;
            return true;
        });

        return { prefPairs, llcPairs, singleLlcInLlcStudy, only6MibSelected };
    }

    function validateScopeBeforeRun(scope) {
        const { prefPairs, llcPairs, singleLlcInLlcStudy, only6MibSelected } = getMatchedDataForScope(scope);
        if (singleLlcInLlcStudy) {
            return `The 3 MiB vs. 6 MiB LLC Capacity Study compares both sizes together. Change LLC Capacity to "3 MiB & 6 MiB (Compare)" and click Run Analysis.`;
        }
        if (only6MibSelected) {
            return `No matched Prefetch Off runs exist at 6 MiB LLC. Choose "3 MiB" for Prefetch On vs. Off analysis, or choose "3 MiB LLC vs 6 MiB LLC Capacity Study" with "3 MiB & 6 MiB (Compare)".`;
        }
        if (prefPairs.length === 0 && llcPairs.length === 0) {
            return "No valid matched trace pairs exist for this filter selection. Change Experiment or Context Length to select a completed pair.";
        }
        return null;
    }

    // ------------------------------------------------------------------
    // LIVE STRIP (Visible ONLY when a simulation actually runs)
    // ------------------------------------------------------------------
    function renderLiveStrip(live) {
        const isRunning = Boolean(live?.is_running && live?.running);
        if (!isRunning) {
            el.liveStrip.hidden = true;
            el.liveStrip.innerHTML = "";
        } else {
            const r = live.running;
            el.liveStrip.hidden = false;
            const prog = r.progress_pct !== null && r.progress_pct !== undefined ? `<span>Progress: <strong>${Number(r.progress_pct).toFixed(1)}%</strong></span>` : "";
            const stopBtn = r.can_stop ? `<button id="strip-stop-btn" type="button" class="btn btn-danger btn-sm">Stop</button>` : "";
            el.liveStrip.innerHTML = `
                <div class="live-strip-info">
                    <span class="badge ${badgeClass(r.status)}">${esc(r.status)}</span>
                    <span>Run: <strong>${esc(r.run_id)}</strong></span>
                    <span>Trace: <strong>${esc(r.trace_id)}</strong></span>
                    <span>Context: <strong>${r.context_tokens ? `${r.context_tokens} tok` : "N/A"}</strong></span>
                    <span>Prefetch: <strong>${esc(r.prefetch_config)}</strong></span>
                    <span>LLC: <strong>${esc(r.llc_capacity_mib)}</strong></span>
                    <span>Elapsed: <strong>${esc(fmtDuration(r.elapsed_seconds))}</strong></span>
                    ${prog}
                </div>
                ${stopBtn}
            `;
            const stripStop = document.getElementById("strip-stop-btn");
            if (stripStop) stripStop.addEventListener("click", triggerStopSimulation);
        }

        const newRuns = live?.new_unanalyzed_runs || [];
        if (newRuns.length > 0) {
            el.newResultsAlert.hidden = false;
            el.newResultsAlert.innerHTML = `<strong>New Completed Simulation Detected:</strong> ${esc(newRuns.map((x) => x.run_id).join(", "))}. Click <strong>Run Analysis</strong> to analyse.`;
        } else {
            el.newResultsAlert.hidden = true;
        }

        const simBusy = isRunning && live.running?.source === "dashboard_job";
        el.startSimBtn.disabled = simBusy;
        el.stopSimBtn.disabled = !simBusy;
        el.simNote.textContent = state.data?.champsim_binary_ready
            ? "ChampSim binary ready. Simulation runs separately from Python dataset analysis."
            : "ChampSim binaries are not compiled on this Windows host (requires Ubuntu/WSL x86-64).";
    }

    function updateStatusHeader() {
        const d = state.data;
        const st = d.system_state;
        const badgeText = state.analysisFailed ? "Failed" : st === "simulation_running" ? "Running" : st === "analysis_running" ? "Running" : (state.hasAnalysed ? "Analysed" : "Historical");
        el.stateIndicator.textContent = badgeText;
        el.stateIndicator.className = `status-badge ${badgeClass(badgeText)}`;
        el.lastUpdated.textContent = d.last_updated || "—";

        if (state.activeAnalysisId) {
            el.analysisStatusLine.textContent = "Running Python analysis pipeline on selected simulation logs...";
        } else if (state.analysisFailed) {
            el.analysisStatusLine.textContent = "Last analysis failed — stale results cleared.";
        } else if (state.hasAnalysed && state.lastRunMeta) {
            const { prefPairs, llcPairs } = getMatchedDataForScope(state.analysedScope);
            el.analysisStatusLine.textContent = `Analysed (${state.lastRunMeta.at}) — ${prefPairs.length} Prefetch On/Off pair(s), ${llcPairs.length} LLC pair(s).`;
        } else {
            el.analysisStatusLine.textContent = `Historical results available (${d.total_verified_runs} verified runs across ${d.completed_experiments_count} experiments).`;
        }
    }

    function renderPrefetchResults(prefPairs) {
        const n = prefPairs.length;
        const sumOff = prefPairs.reduce((s, p) => s + p.off_cycles, 0);
        const sumOn = prefPairs.reduce((s, p) => s + p.baseline_cycles, 0);
        const saved = sumOff - sumOn;
        const cycRedPct = sumOff > 0 ? (saved / sumOff) * 100 : null;
        const gmSpd = geomean(prefPairs.map((p) => p.conventional_speedup));

        const mOff = mean(prefPairs.map((p) => p.off_mpki));
        const mOn = mean(prefPairs.map((p) => p.baseline_mpki));
        const mDiff = mOn !== null && mOff !== null ? mOn - mOff : null;
        const mPct = mDiff !== null && mOff > 0 ? (mDiff / mOff) * 100 : null;

        const helped = prefPairs.filter((p) => p.baseline_cycles < p.off_cycles).length;
        const hurt = prefPairs.filter((p) => p.baseline_cycles > p.off_cycles).length;
        const same = prefPairs.filter((p) => p.baseline_cycles === p.off_cycles).length;

        el.essentialGrid.innerHTML = `
            <article class="kpi-card">
                <span class="kpi-title">1. CPU Cycles Saved</span>
                <div><span class="kpi-value ${cycRedPct > 0 ? "pos" : cycRedPct < 0 ? "neg" : ""}">${esc(fmtSignedPct(cycRedPct))}</span><span class="kpi-sub">${cycRedPct >= 0 ? "reduction" : "increase"}</span></div>
                <div class="kpi-rows">
                    <div class="kpi-row"><span>Prefetch Off cycles</span><strong>${esc(fmtInt(sumOff))}</strong></div>
                    <div class="kpi-row"><span>Prefetch On cycles</span><strong>${esc(fmtInt(sumOn))}</strong></div>
                    <div class="kpi-row"><span>Cycles saved</span><strong>${esc(fmtInt(saved))}</strong></div>
                </div>
                <p class="kpi-foot">${n} matched pair${n === 1 ? "" : "s"}. Positive = fewer cycles with prefetching.</p>
            </article>

            <article class="kpi-card">
                <span class="kpi-title">2. Mean Speedup</span>
                <div><span class="kpi-value ${gmSpd > 1 ? "pos" : gmSpd < 1 ? "neg" : ""}">${gmSpd !== null ? `${gmSpd.toFixed(2)}x` : "N/A"}</span><span class="kpi-sub">(${n} pair${n === 1 ? "" : "s"})</span></div>
                <div class="kpi-rows">
                    <div class="kpi-row"><span>Aggregation</span><strong>Geomean(Off / On)</strong></div>
                </div>
                <p class="kpi-foot">${gmSpd > 1 ? "Above 1.00x indicates simulated speedup." : "Below 1.00x indicates slowdown."} Simulated cycles only.</p>
            </article>

            <article class="kpi-card">
                <span class="kpi-title">3. MPKI Change</span>
                <div><span class="kpi-value ${mDiff < 0 ? "pos" : mDiff > 0 ? "neg" : ""}">${esc(fmtSignedDec(mDiff, 2))}</span><span class="kpi-sub">${mPct !== null ? `${esc(fmtSignedPct(mPct))}` : ""}</span></div>
                <div class="kpi-rows">
                    <div class="kpi-row"><span>Prefetch Off MPKI</span><strong>${esc(fmtFloat(mOff, 2))}</strong></div>
                    <div class="kpi-row"><span>Prefetch On MPKI</span><strong>${esc(fmtFloat(mOn, 2))}</strong></div>
                </div>
                <p class="kpi-foot">${mDiff < 0 ? "Misses decreased with prefetching" : mDiff > 0 ? "Misses increased" : "No miss change"} (per 1k instructions).</p>
            </article>

            <article class="kpi-card">
                <span class="kpi-title">4. Prefetching Impact</span>
                <div><span class="kpi-value ${helped > hurt ? "pos" : hurt > helped ? "neg" : ""}">${helped} Helped</span><span class="kpi-sub">of ${n} pairs</span></div>
                <div class="outcome-bar">
                    <div class="seg-helped" style="width:${((helped / n) * 100).toFixed(1)}%"></div>
                    <div class="seg-same" style="width:${((same / n) * 100).toFixed(1)}%"></div>
                    <div class="seg-hurt" style="width:${((hurt / n) * 100).toFixed(1)}%"></div>
                </div>
                <div class="outcome-pills">
                    <span style="color:var(--green)">Helped: <strong>${helped}</strong></span>
                    <span style="color:var(--red)">Hurt: <strong>${hurt}</strong></span>
                    <span style="color:var(--muted)">No change: <strong>${same}</strong></span>
                </div>
                <p class="kpi-foot">Based on CPU cycles across ${n} valid matched pair${n === 1 ? "" : "s"}.</p>
            </article>
        `;

        // Comparison Table
        const groups = new Map();
        prefPairs.forEach((p) => {
            const key = `${p.context_tokens}__${p.llc_capacity_mib}`;
            if (!groups.has(key)) groups.set(key, []);
            groups.get(key).push(p);
        });
        const sorted = [...groups.values()].sort((a, b) => a[0].context_tokens - b[0].context_tokens);
        el.cmpTbody.innerHTML = sorted
            .map((grp) => {
                const ctx = grp[0].context_tokens;
                const llc = grp[0].llc_capacity_mib;
                const sOff = grp.reduce((s, p) => s + p.off_cycles, 0);
                const sOn = grp.reduce((s, p) => s + p.baseline_cycles, 0);
                const savedPct = sOff > 0 ? ((sOff - sOn) / sOff) * 100 : null;
                const spd = geomean(grp.map((p) => p.conventional_speedup));
                const dMpki = mean(grp.map((p) => p.mpki_change));
                const outcome = classifyByCycles(sOn, sOff);
                return `<tr>
                    <td><strong>${ctx.toLocaleString()} tokens</strong> (${grp.length} pair${grp.length === 1 ? "" : "s"})</td>
                    <td>${esc(llc)}</td>
                    <td class="num">${esc(fmtInt(sOff / grp.length))}</td>
                    <td class="num">${esc(fmtInt(sOn / grp.length))}</td>
                    <td class="num ${savedPct > 0 ? "val-pos" : savedPct < 0 ? "val-neg" : ""}">${esc(fmtSignedPct(savedPct))}</td>
                    <td class="num"><strong>${spd !== null ? `${spd.toFixed(2)}x` : "N/A"}</strong></td>
                    <td class="num ${dMpki < 0 ? "val-pos" : dMpki > 0 ? "val-neg" : ""}">${esc(fmtSignedDec(dMpki, 2))}</td>
                    <td><span class="badge ${badgeClass(outcome)}">${esc(outcome)}</span></td>
                </tr>`;
            })
            .join("");

        // Two Graphs
        const depths = sorted.map((grp) => grp[0].context_tokens);
        const labels = depths.map((d) => `${d.toLocaleString()} tok`);
        const s1 = [
            { label: "Prefetch Off (Disabled)", color: "#b45309", values: sorted.map((g) => mean(g.map((p) => p.off_cycles))) },
            { label: "Prefetch On (Berti + Pythia)", color: "#165c80", values: sorted.map((g) => mean(g.map((p) => p.baseline_cycles))) },
        ];
        const s2 = [
            { label: "Prefetch Off MPKI", color: "#b45309", values: sorted.map((g) => mean(g.map((p) => p.off_mpki))) },
            { label: "Prefetch On MPKI", color: "#165c80", values: sorted.map((g) => mean(g.map((p) => p.baseline_mpki))) },
        ];

        const makeCard = (title, sub, series, svg) => `
            <article class="chart-card">
                <div class="chart-title">${esc(title)}</div>
                <div class="chart-sub">${esc(sub)}</div>
                <div class="chart-legend">${series.map((s) => `<span class="legend-item"><span class="legend-swatch" style="background:${s.color}"></span>${esc(s.label)}</span>`).join("")}</div>
                <div class="svg-wrap">${svg}</div>
            </article>`;

        el.graphsGrid.innerHTML =
            makeCard("CPU Cycles Comparison", "Lower cycles = faster simulated execution.", s1, buildGroupedBarChartSvg({ categories: labels, series: s1, unitLabel: "CPU Cycles", formatValue: fmtInt })) +
            makeCard("MPKI Comparison", "LLC misses per 1,000 instructions (lower = fewer misses).", s2, buildGroupedBarChartSvg({ categories: labels, series: s2, unitLabel: "MPKI", formatValue: (v) => v.toFixed(2) }));
    }

    function buildGroupedBarChartSvg({ categories, series, unitLabel, formatValue }) {
        const width = 540;
        const height = 220;
        const m = { top: 20, right: 16, bottom: 36, left: 58 };
        const pw = width - m.left - m.right;
        const ph = height - m.top - m.bottom;

        const allVals = series.flatMap((s) => s.values).filter((v) => Number.isFinite(v));
        const maxVal = allVals.length ? Math.max(...allVals) * 1.2 : 1;
        const yScale = (v) => m.top + ph - (v / (maxVal || 1)) * ph;

        let gridSvg = "";
        for (let i = 0; i <= 4; i++) {
            const val = (maxVal * i) / 4;
            const y = yScale(val);
            gridSvg += `<line x1="${m.left}" y1="${y.toFixed(1)}" x2="${width - m.right}" y2="${y.toFixed(1)}" stroke="#e2e8f0" />`;
            gridSvg += `<text x="${m.left - 7}" y="${(y + 4).toFixed(1)}" text-anchor="end" font-size="9.5" fill="#475569">${esc(formatValue(val))}</text>`;
        }

        const groupW = pw / Math.max(1, categories.length);
        const barW = Math.min(44, (groupW * 0.68) / Math.max(1, series.length));
        let barsSvg = "";
        categories.forEach((cat, ci) => {
            const cx = m.left + groupW * (ci + 0.5);
            const startX = cx - (barW * series.length + (series.length - 1) * 6) / 2;
            series.forEach((s, si) => {
                const v = s.values[ci];
                if (!Number.isFinite(v)) return;
                const bx = startX + si * (barW + 6);
                const yTop = yScale(v);
                const bh = Math.max(1.5, yScale(0) - yTop);
                barsSvg += `<rect x="${bx.toFixed(1)}" y="${yTop.toFixed(1)}" width="${barW.toFixed(1)}" height="${bh.toFixed(1)}" rx="2" fill="${s.color}"><title>${esc(cat)} | ${esc(s.label)}: ${esc(formatValue(v))}</title></rect>`;
                barsSvg += `<text x="${(bx + barW / 2).toFixed(1)}" y="${(yTop - 4).toFixed(1)}" text-anchor="middle" font-size="9.2" font-weight="700" fill="${s.color}">${esc(formatValue(v))}</text>`;
            });
            barsSvg += `<text x="${cx.toFixed(1)}" y="${height - m.bottom + 15}" text-anchor="middle" font-size="10" fill="#1e293b">${esc(cat)}</text>`;
        });

        const axesSvg = `<line x1="${m.left}" y1="${m.top}" x2="${m.left}" y2="${height - m.bottom}" stroke="#cbd5e1" />
            <line x1="${m.left}" y1="${height - m.bottom}" x2="${width - m.right}" y2="${height - m.bottom}" stroke="#cbd5e1" />
            <text x="${m.left}" y="12" font-size="9.5" fill="#64748b">${esc(unitLabel)}</text>`;
        return `<svg viewBox="0 0 ${width} ${height}" role="img" aria-label="${esc(unitLabel)}">${gridSvg}${axesSvg}${barsSvg}</svg>`;
    }

    function renderLlcTable(llcPairs) {
        const n = llcPairs.length;
        const m3C = mean(llcPairs.map((p) => p.baseline_cycles));
        const m6C = mean(llcPairs.map((p) => p.llc_large_cycles));
        const m3M = mean(llcPairs.map((p) => p.baseline_mpki));
        const m6M = mean(llcPairs.map((p) => p.llc_large_mpki));
        const gm = geomean(llcPairs.map((p) => p.llc_large_speedup));
        el.llcSummary.hidden = false;
        el.llcSummary.innerHTML = `
            <article class="kpi-card"><span class="kpi-title">3 MiB LLC Cycles</span><div><span class="kpi-value">${esc(fmtInt(m3C))}</span><span class="kpi-sub">mean</span></div><p class="kpi-foot">Prefetch On baseline (${n} pairs).</p></article>
            <article class="kpi-card"><span class="kpi-title">6 MiB LLC Cycles</span><div><span class="kpi-value">${esc(fmtInt(m6C))}</span><span class="kpi-sub">mean</span></div><p class="kpi-foot">Doubled LLC sets (8,192 sets).</p></article>
            <article class="kpi-card"><span class="kpi-title">MPKI (3 MiB &rarr; 6 MiB)</span><div><span class="kpi-value">${esc(fmtFloat(m3M, 2))} &rarr; ${esc(fmtFloat(m6M, 2))}</span></div><p class="kpi-foot">Misses per 1,000 instructions.</p></article>
            <article class="kpi-card"><span class="kpi-title">LLC Capacity Speedup</span><div><span class="kpi-value">${gm !== null ? `${gm.toFixed(2)}x` : "N/A"}</span><span class="kpi-sub">(${n} pairs)</span></div><p class="kpi-foot">Geomean (3 MiB Cycles / 6 MiB Cycles).</p></article>
        `;

        const depths = [...new Set(llcPairs.map((p) => p.context_tokens))].sort((a, b) => a - b);
        el.llcTbody.innerHTML = depths
            .map((d) => {
                const grp = llcPairs.filter((p) => p.context_tokens === d);
                const c3 = mean(grp.map((p) => p.baseline_cycles));
                const c6 = mean(grp.map((p) => p.llc_large_cycles));
                const m3 = mean(grp.map((p) => p.baseline_mpki));
                const m6 = mean(grp.map((p) => p.llc_large_mpki));
                const spd = geomean(grp.map((p) => p.llc_large_speedup));
                const diffPct = Math.abs(c3 - c6) / (c3 || 1);
                const outcome = diffPct < 0.001 ? "No meaningful change" : c6 < c3 ? "Faster (6 MiB)" : "Slower (6 MiB)";
                return `<tr>
                    <td><strong>${d.toLocaleString()} tokens</strong></td>
                    <td class="num">${grp.length}</td>
                    <td>Prefetch On (Berti + Pythia)</td>
                    <td class="num">${esc(fmtInt(c3))}</td>
                    <td class="num">${esc(fmtInt(c6))}</td>
                    <td class="num">${esc(fmtFloat(m3, 2))}</td>
                    <td class="num">${esc(fmtFloat(m6, 2))}</td>
                    <td class="num"><strong>${spd !== null ? `${spd.toFixed(2)}x` : "N/A"}</strong></td>
                    <td><span class="badge ${badgeClass(outcome)}">${esc(outcome)}</span></td>
                </tr>`;
            })
            .join("");
    }

    function renderAnalysedResults() {
        if (!state.hasAnalysed || !state.analysedScope) {
            el.preRunMsg.hidden = state.analysisFailed;
            el.resultsArea.hidden = true;
            return;
        }

        const { prefPairs, llcPairs } = getMatchedDataForScope(state.analysedScope);
        el.preRunMsg.hidden = true;
        el.resultsArea.hidden = false;

        if (prefPairs.length > 0) {
            el.prefetchResultsBlock.hidden = false;
            renderPrefetchResults(prefPairs);
        } else {
            el.prefetchResultsBlock.hidden = true;
        }

        if (llcPairs.length > 0) {
            el.llcEmpty.hidden = true;
            el.llcTableWrap.hidden = false;
            renderLlcTable(llcPairs);
        } else {
            el.llcSummary.hidden = true;
            el.llcTableWrap.hidden = true;
            el.llcEmpty.hidden = false;
            el.llcEmpty.textContent = "No valid LLC capacity comparison available";
        }

        // Update PDF & CSV links cleanly for exact analysed scope
        const sc = state.analysedScope;
        const qs = new URLSearchParams({
            dataset: sc.dataset || "all",
            context: sc.context || "all",
            workload: sc.workload || "all",
            llc: sc.llc || "all",
        });
        el.exportPdfBtn.href = `/api/report?${qs.toString()}`;

        const d = state.data;
        const exportTarget = sc.dataset !== "all" && d.datasets[sc.dataset] ? sc.dataset : "m4_analysis";
        el.exportCsvBtn.href = `/api/export?name=${encodeURIComponent(exportTarget)}`;
        el.validationBrief.textContent = `${d.total_verified_runs} verified runs · ${d.total_rejected_attempts} incomplete/overshot excluded`;
    }

    function renderValidationOutcomes() {
        const list = Object.values(state.data?.datasets || {});
        el.validationOutcomes.innerHTML = list
            .map((ds) => {
                const warns = ds.issues?.length
                    ? `<ul class="warn-list">${ds.issues.map((i) => `<li>${esc(i)}</li>`).join("")}</ul>`
                    : `<div class="helper-note">No rejected attempts recorded.</div>`;
                return `<div class="validation-item"><strong>${esc(ds.title)}</strong> (${esc(ds.coverage_line || ds.status)})${warns}</div>`;
            })
            .join("");
    }

    function renderAll() {
        populateDependentDropdowns();
        renderLiveStrip(state.data.live_experiment);
        renderValidationOutcomes();
        updateStatusHeader();
        renderAnalysedResults();
    }

    // ------------------------------------------------------------------
    // RUN ANALYSIS WORKFLOW
    // ------------------------------------------------------------------
    function showAnalysisError(msg, logs = null) {
        state.hasAnalysed = false;
        state.analysisFailed = true;
        state.analysedScope = null;
        state.lastRunMeta = null;
        el.analysisErrorBox.hidden = false;
        el.analysisErrorBox.textContent = msg;
        el.analysisStatusBox.hidden = true;
        el.runBtn.disabled = false;
        if (logs && logs.length && el.analysisLogBox) {
            el.analysisLogSection.hidden = false;
            el.analysisLogBox.textContent = logs.join("\n");
        }
        renderAnalysedResults();
        updateStatusHeader();
    }

    function showAnalysisJobBox(job) {
        if (!job) {
            el.analysisStatusBox.hidden = true;
            el.runBtn.disabled = false;
            return;
        }
        el.analysisErrorBox.hidden = true;
        el.analysisStatusBox.hidden = false;
        const st = job.status || "Idle";
        el.runBtn.disabled = st === "Queued" || st === "Running";
        el.analysisStatusBox.innerHTML = `<span><strong>${esc(job.label)}</strong></span><span class="badge ${badgeClass(st)}">${esc(st)} (${esc(fmtDuration(job.elapsed_seconds))})</span>`;
        if (job.logs?.length && el.analysisLogBox) {
            el.analysisLogSection.hidden = false;
            el.analysisLogBox.textContent = job.logs.join("\n");
        }
    }

    async function triggerRunAnalysis() {
        el.error.hidden = true;
        el.analysisErrorBox.hidden = true;
        state.analysisFailed = false;

        const scopeSnapshot = { ...state.filters };
        const validationMsg = validateScopeBeforeRun(scopeSnapshot);
        if (validationMsg) {
            showAnalysisError(validationMsg);
            return;
        }

        const payload = {
            mode: "analysis",
            experiment: scopeSnapshot.dataset,
            context: scopeSnapshot.context,
            workload: scopeSnapshot.workload,
            trace_id: scopeSnapshot.workload !== "all" ? scopeSnapshot.workload : "",
            llc: scopeSnapshot.llc,
            llc_capacity: scopeSnapshot.dataset === "m4_llc_study" ? "compare" : scopeSnapshot.llc,
        };

        try {
            const res = await fetch("/api/jobs/start", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(payload),
            });
            const job = await res.json();
            if (!res.ok) throw new Error(job.error || `HTTP ${res.status}`);
            state.activeAnalysisId = job.id;
            state.pendingScope = scopeSnapshot;
            updateStatusHeader();
            showAnalysisJobBox(job);
            ensureJobPoll();
        } catch (err) {
            showAnalysisError(err.message);
        }
    }

    async function triggerStartSimulation() {
        el.error.hidden = true;
        try {
            const res = await fetch("/api/jobs/start", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    mode: "simulate",
                    trace_id: el.simTrace.value,
                    variant: el.simVariant.value,
                }),
            });
            const job = await res.json();
            if (!res.ok) throw new Error(job.error || `HTTP ${res.status}`);
            state.activeSimId = job.id;
            el.simLogBox.hidden = false;
            el.simLogBox.textContent = (job.logs || []).join("\n");
            await loadDashboard({ auto: true });
            ensureJobPoll();
        } catch (err) {
            el.error.hidden = false;
            el.error.textContent = `Simulation error: ${err.message}`;
        }
    }

    async function triggerStopSimulation() {
        if (!state.activeSimId) return;
        await fetch("/api/jobs/stop", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ id: state.activeSimId }),
        });
        await loadDashboard({ auto: true });
    }

    function ensureJobPoll() {
        if (!state.jobPollTimer) state.jobPollTimer = setInterval(pollActiveJobs, 450);
    }

    async function pollActiveJobs() {
        let keep = false;
        if (state.activeAnalysisId) {
            try {
                const res = await fetch(`/api/jobs/status?id=${encodeURIComponent(state.activeAnalysisId)}`, { cache: "no-store" });
                const job = await res.json();
                showAnalysisJobBox(job);
                if (job.status === "Queued" || job.status === "Running") {
                    keep = true;
                } else {
                    state.activeAnalysisId = null;
                    if (job.status === "Completed") {
                        state.hasAnalysed = true;
                        state.analysisFailed = false;
                        state.analysedScope = state.pendingScope || { ...state.filters };
                        state.lastRunMeta = { label: job.label, at: new Date().toLocaleTimeString() };
                        await loadDashboard({ auto: true });
                    } else {
                        const tailErr = (job.logs || []).slice(-3).join(" | ");
                        showAnalysisError(`Analysis failed (exit code ${job.exit_code}). ${tailErr || "Check Advanced Validation Details for logs."}`, job.logs || []);
                    }
                }
            } catch {
                state.activeAnalysisId = null;
            }
        }
        if (state.activeSimId) {
            try {
                const res = await fetch(`/api/jobs/status?id=${encodeURIComponent(state.activeSimId)}`, { cache: "no-store" });
                const simJob = await res.json();
                if (el.simLogBox && simJob.logs?.length) {
                    el.simLogBox.hidden = false;
                    el.simLogBox.textContent = simJob.logs.join("\n");
                }
                if (simJob.status === "Queued" || simJob.status === "Running") {
                    keep = true;
                } else {
                    state.activeSimId = null;
                    await loadDashboard({ auto: true });
                }
            } catch {
                state.activeSimId = null;
            }
        }
        if (!keep && state.jobPollTimer) {
            clearInterval(state.jobPollTimer);
            state.jobPollTimer = null;
        }
    }

    async function pollUpdates() {
        if (!state.version) return;
        try {
            const url = `/api/poll?since=${encodeURIComponent(state.version)}&live_since=${encodeURIComponent(state.liveFingerprint || "")}`;
            const res = await fetch(url, { cache: "no-store" });
            if (!res.ok) return;
            const info = await res.json();
            if (info.active_simulation && ["Queued", "Running"].includes(info.active_simulation.status)) {
                state.activeSimId = info.active_simulation.id;
                ensureJobPoll();
            }
            if (info.live_changed || info.live_experiment?.is_running) {
                state.liveFingerprint = info.live_fingerprint;
                renderLiveStrip(info.live_experiment);
            }
            if (info.changed && !state.activeAnalysisId) {
                await loadDashboard({ auto: true });
            }
        } catch {
            // Silent retry on next interval
        }
    }

    async function loadDashboard({ auto = false } = {}) {
        el.error.hidden = true;
        try {
            const res = await fetch("/api/dashboard", { cache: "no-store" });
            if (!res.ok) throw new Error(`HTTP ${res.status}`);
            state.data = await res.json();
            state.version = state.data.version;
            state.liveFingerprint = state.data.live_experiment?.live_fingerprint || null;
            renderAll();
        } catch (err) {
            el.error.hidden = false;
            el.error.textContent = `Could not load experiment catalog: ${err.message}`;
            if (!state.data) setSelectOptions(el.filterDataset, [], "", null, "Error loading experiments", "");
        }
    }

    function invalidateStaleResultsOnFilterChange() {
        state.hasAnalysed = false;
        state.analysisFailed = false;
        state.analysedScope = null;
        state.lastRunMeta = null;
        el.analysisErrorBox.hidden = true;
        el.analysisStatusBox.hidden = true;
        renderAnalysedResults();
        updateStatusHeader();
    }

    // Dependent dropdown handlers (reset child defaults cleanly on parent change & clear stale previous results)
    el.filterDataset.addEventListener("change", () => {
        state.filters.dataset = el.filterDataset.value;
        state.filters.context = "all";
        state.filters.workload = "all";
        state.filters.llc = "all";
        populateDependentDropdowns();
        invalidateStaleResultsOnFilterChange();
    });
    el.filterContext.addEventListener("change", () => {
        state.filters.context = el.filterContext.value;
        state.filters.workload = "all";
        state.filters.llc = "all";
        populateDependentDropdowns();
        invalidateStaleResultsOnFilterChange();
    });
    el.filterWorkload.addEventListener("change", () => {
        state.filters.workload = el.filterWorkload.value;
        state.filters.llc = "all";
        populateDependentDropdowns();
        invalidateStaleResultsOnFilterChange();
    });
    el.filterLlc.addEventListener("change", () => {
        state.filters.llc = el.filterLlc.value;
        invalidateStaleResultsOnFilterChange();
    });

    el.runBtn.addEventListener("click", triggerRunAnalysis);
    el.startSimBtn.addEventListener("click", triggerStartSimulation);
    el.stopSimBtn.addEventListener("click", triggerStopSimulation);

    loadDashboard();
    state.pollTimer = setInterval(pollUpdates, 2500);
})();
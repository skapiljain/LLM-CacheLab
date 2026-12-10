(() => {
    const state = {
        data: null,
        version: null,
        filters: {
            dataset: "all",
            context: "all",
            workload: "all",
            prefetch: "all",
            llc: "all",
        },
        tableSearch: "",
        tableStatus: "all",
        tableSort: "default",
        activeJobId: null,
        jobPollTimer: null,
        dataPollTimer: null,
    };

    const el = {
        stateIndicator: document.getElementById("state-indicator"),
        lastUpdated: document.getElementById("last-updated"),
        completedCount: document.getElementById("completed-count"),
        refreshBtn: document.getElementById("refresh-btn"),
        filterDataset: document.getElementById("filter-dataset"),
        filterContext: document.getElementById("filter-context"),
        filterWorkload: document.getElementById("filter-workload"),
        filterPrefetch: document.getElementById("filter-prefetch"),
        filterLlc: document.getElementById("filter-llc"),
        resetFiltersBtn: document.getElementById("reset-filters-btn"),
        exportBtn: document.getElementById("export-btn"),
        loading: document.getElementById("loading-banner"),
        updating: document.getElementById("updating-banner"),
        error: document.getElementById("error-banner"),
        essentialGrid: document.getElementById("essential-grid"),
        graphsEmpty: document.getElementById("graphs-empty"),
        graphsGrid: document.getElementById("graphs-grid"),
        llcFull: document.getElementById("llc-capacity-full"),
        resultsSummaryBlocks: document.getElementById("results-summary-blocks"),
        prefetchVerdict: document.getElementById("prefetch-verdict"),
        prefetchTbody: document.getElementById("prefetch-summary-tbody"),
        timeTbody: document.getElementById("time-savings-tbody"),
        liveMode: document.getElementById("live-mode"),
        liveExp: document.getElementById("live-experiment"),
        liveCtx: document.getElementById("live-context"),
        liveLlc: document.getElementById("live-llc"),
        liveTrace: document.getElementById("live-trace"),
        startJobBtn: document.getElementById("start-job-btn"),
        recomputeBtn: document.getElementById("recompute-btn"),
        stopJobBtn: document.getElementById("stop-job-btn"),
        modeNote: document.getElementById("mode-honesty-note"),
        jobConfig: document.getElementById("job-config-summary"),
        jobBadge: document.getElementById("job-status-badge"),
        jobCmd: document.getElementById("job-command"),
        jobLogs: document.getElementById("job-logs"),
        overviewGrid: document.getElementById("overview-grid"),
        tableSearch: document.getElementById("table-search"),
        tableStatus: document.getElementById("table-status-filter"),
        tableSort: document.getElementById("table-sort"),
        tableCount: document.getElementById("table-count"),
        tableBody: document.getElementById("results-tbody"),
        tableEmpty: document.getElementById("table-empty"),
        validationOutcomes: document.getElementById("validation-outcomes"),
    };

    const fmtInt = (v) => (v === null || v === undefined || v === "" ? "N/A" : Math.round(Number(v)).toLocaleString("en-US"));
    const fmtFloat = (v, d = 4) => (v === null || v === undefined || v === "" ? "N/A" : Number(v).toFixed(d));
    const esc = (s) =>
        String(s ?? "")
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;");

    function badgeClass(status) {
        if (status === "Verified" || status === "Completed" || status === "Historical Results") return "badge-ok";
        if (status === "Running" || status === "Queued" || status.includes("Running") || status.includes("Refreshing")) return "badge-info";
        if (status === "Missing" || status === "Failed") return "badge-err";
        if (status === "Idle") return "badge-neutral";
        return "badge-warn";
    }

    function geomean(nums) {
        const valid = nums.filter((v) => Number.isFinite(v) && v > 0);
        if (!valid.length) return null;
        return Math.exp(valid.reduce((s, v) => s + Math.log(v), 0) / valid.length);
    }

    function populateFilterControls() {
        const avail = state.data.available_filters;
        const setOpts = (select, items, allLabel) => {
            const prev = select.value || "all";
            const options = [`<option value="all">${esc(allLabel)}</option>`, ...items.map((it) => `<option value="${esc(it.val)}">${esc(it.label)}</option>`)];
            select.innerHTML = options.join("");
            if ([...select.options].some((o) => o.value === prev)) select.value = prev;
        };

        setOpts(el.filterDataset, avail.datasets.map((d) => ({ val: d.id, label: d.title })), "All Experiments");
        setOpts(el.filterContext, avail.contexts.map((c) => ({ val: String(c), label: `${c.toLocaleString()} tokens` })), "All Context Lengths");
        setOpts(el.filterWorkload, avail.workloads.map((w) => ({ val: w, label: w })), "All Workloads");
        setOpts(el.filterPrefetch, avail.prefetchers.map((p) => ({ val: p, label: p })), "All Prefetch Configs");
        setOpts(el.filterLlc, avail.llc_capacities.map((c) => ({ val: c, label: c })), "All LLC Capacities");

        const traces = state.data.traces || [];
        const ctxVal = el.liveCtx.value;
        const filteredTraces = ctxVal === "all" ? traces : traces.filter((t) => String(t.context_tokens) === ctxVal);
        const prevTrace = el.liveTrace.value;
        el.liveTrace.innerHTML = [
            `<option value="">All matching traces</option>`,
            ...filteredTraces.map((t) => `<option value="${esc(t.trace_id)}">${esc(t.trace_id)} (${t.context_tokens} tok)</option>`),
        ].join("");
        if ([...el.liveTrace.options].some((o) => o.value === prevTrace)) el.liveTrace.value = prevTrace;
    }

    function getFilteredData() {
        const f = state.filters;
        const runs = (state.data.unique_runs || []).filter((r) => {
            if (f.dataset !== "all" && r.dataset_id !== f.dataset) return false;
            if (f.context !== "all" && String(r.context_tokens) !== f.context) return false;
            if (f.workload !== "all" && r.trace_id !== f.workload) return false;
            if (f.prefetch !== "all" && r.prefetcher !== f.prefetch) return false;
            if (f.llc !== "all" && r.llc_capacity_mib !== f.llc) return false;
            return true;
        });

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
            if (f.prefetch !== "all" && !f.prefetch.includes("Berti")) return false;
            return true;
        });

        return { runs, prefPairs, llcPairs };
    }

    function updateHeaderAndExport() {
        const d = state.data;
        const sysState = d.system_state;
        const label =
            sysState === "simulation_running"
                ? "Live Simulation Running"
                : sysState === "analysis_running"
                ? "Analysis Job Running"
                : "Historical Results";
        el.stateIndicator.textContent = label;
        el.stateIndicator.className = `status-badge ${badgeClass(label)}`;
        el.lastUpdated.textContent = d.last_updated || "—";
        el.completedCount.textContent = `${d.completed_experiments_count} studies (${d.total_matched_pairs} pairs)`;

        const exportTarget = state.filters.dataset !== "all" ? state.filters.dataset : "m4_analysis";
        const ds = d.datasets[exportTarget];
        if (ds && ds.export_available) {
            el.exportBtn.href = `/api/export?name=${encodeURIComponent(exportTarget)}`;
            el.exportBtn.setAttribute("aria-disabled", "false");
        } else {
            el.exportBtn.href = "#";
            el.exportBtn.setAttribute("aria-disabled", "true");
        }
    }

    function renderEssentialOverview(filtered) {
        const { prefPairs, llcPairs, runs } = filtered;
        const totalPairs = prefPairs.length + llcPairs.length;

        if (totalPairs === 0 && runs.length === 0) {
            el.essentialGrid.innerHTML = `<div class="empty-state" style="grid-column: 1 / -1;">No verified runs match the active filters. Click <strong>Reset Filters</strong> to show all experiments.</div>`;
            return;
        }

        let aggCycleRed = "N/A";
        let gmeanSpeedup = "N/A";
        let mpkiDelta = "N/A";
        let helpedCount = 0;
        let hurtCount = 0;

        if (prefPairs.length > 0) {
            const sumBaseCyc = prefPairs.reduce((s, p) => s + p.baseline_cycles, 0);
            const sumOffCyc = prefPairs.reduce((s, p) => s + p.off_cycles, 0);
            const cycleRedPct = sumOffCyc > 0 ? ((sumOffCyc - sumBaseCyc) / sumOffCyc) * 100 : null;
            const gm = geomean(prefPairs.map((p) => p.conventional_speedup));
            const baseMpkis = prefPairs.map((p) => p.baseline_mpki).filter((v) => v !== null);
            const offMpkis = prefPairs.map((p) => p.off_mpki).filter((v) => v !== null);
            const meanBaseMpki = baseMpkis.length ? baseMpkis.reduce((a, b) => a + b, 0) / baseMpkis.length : null;
            const meanOffMpki = offMpkis.length ? offMpkis.reduce((a, b) => a + b, 0) / offMpkis.length : null;
            const diffMpki = meanBaseMpki !== null && meanOffMpki !== null ? meanBaseMpki - meanOffMpki : null;

            aggCycleRed = cycleRedPct !== null ? `-${cycleRedPct.toFixed(2)}%` : "N/A";
            gmeanSpeedup = gm !== null ? `${gm.toFixed(4)}x` : "N/A";
            mpkiDelta = diffMpki !== null ? `${diffMpki.toFixed(2)}` : "N/A";
            helpedCount = prefPairs.filter((p) => p.helped).length;
            hurtCount = prefPairs.length - helpedCount;
        }

        const llcGm = geomean(llcPairs.map((p) => p.llc_large_speedup));

        const cards = [
            { label: "Verified Pairs", value: `${totalPairs}`, unit: `(${prefPairs.length} prefetch, ${llcPairs.length} LLC)`, desc: "Unique verified pairs matching active filters." },
            { label: "Aggregate Cycle Reduction", value: aggCycleRed, unit: "paired sum", desc: "((Sum Off Cycles - Sum Baseline Cycles) / Sum Off Cycles) x 100." },
            { label: "Mean Speedup (Geomean)", value: gmeanSpeedup, unit: "Off / Baseline", desc: "Geometric mean conventional speedup (> 1.00x = prefetching faster)." },
            { label: "Mean MPKI Change", value: mpkiDelta, unit: "misses / 1k", desc: "Mean (Baseline MPKI - Off MPKI); negative means fewer misses." },
            { label: "Prefetching Helped / Hurt", value: `${helpedCount} / ${hurtCount}`, unit: `of ${prefPairs.length} pairs`, desc: "Pairs where prefetching reduced vs. increased cycles." },
            { label: "6 MiB vs 3 MiB LLC Speedup", value: llcGm !== null ? `${llcGm.toFixed(4)}x` : "N/A", unit: `${llcPairs.length} pairs`, desc: "Geometric mean of (3 MiB cycles / 6 MiB cycles)." },
        ];

        el.essentialGrid.innerHTML = cards
            .map((c) => `<article class="metric-card"><div class="metric-label">${esc(c.label)}</div><div class="metric-value">${esc(c.value)}<span class="metric-unit">${esc(c.unit)}</span></div><p class="metric-desc">${esc(c.desc)}</p></article>`)
            .join("");
    }

    function buildLineChartSvg({ xLabels, series, unitLabel, formatValue, zeroBase = true, referenceLine = null }) {
        const width = 560;
        const height = 250;
        const m = { top: 20, right: 24, bottom: 44, left: 60 };
        const pw = width - m.left - m.right;
        const ph = height - m.top - m.bottom;

        const allVals = series.flatMap((s) => s.values).filter((v) => Number.isFinite(v));
        let minVal = zeroBase ? 0 : Math.min(...allVals, referenceLine ?? Infinity);
        let maxVal = allVals.length ? Math.max(...allVals, referenceLine ?? -Infinity) : 1;
        if (!zeroBase) {
            const span = Math.max(maxVal - minVal, 0.08);
            minVal -= span * 0.22;
            maxVal += span * 0.22;
        } else {
            maxVal = maxVal > 0 ? maxVal * 1.2 : 1;
        }

        const yScale = (v) => m.top + ph - ((v - minVal) / (maxVal - minVal || 1)) * ph;
        const xScale = (i) => m.left + (xLabels.length <= 1 ? pw / 2 : (pw * i) / (xLabels.length - 1));

        let gridSvg = "";
        for (let i = 0; i <= 4; i++) {
            const val = minVal + ((maxVal - minVal) * i) / 4;
            const y = yScale(val);
            gridSvg += `<line x1="${m.left}" y1="${y.toFixed(1)}" x2="${width - m.right}" y2="${y.toFixed(1)}" stroke="#e2e8f0" />`;
            gridSvg += `<text x="${m.left - 8}" y="${(y + 4).toFixed(1)}" text-anchor="end" font-size="10.5" fill="#475569">${esc(formatValue(val))}</text>`;
        }

        let refSvg = "";
        if (referenceLine !== null) {
            const ry = yScale(referenceLine);
            refSvg = `<line x1="${m.left}" y1="${ry.toFixed(1)}" x2="${width - m.right}" y2="${ry.toFixed(1)}" stroke="#475569" stroke-dasharray="4 4" stroke-width="1.3" />
                <text x="${width - m.right - 4}" y="${(ry - 5).toFixed(1)}" text-anchor="end" font-size="9.5" fill="#475569">1.00x Parity</text>`;
        }

        let linesSvg = "";
        series.forEach((s, si) => {
            const pts = s.values.map((v, i) => (v === null ? null : `${xScale(i).toFixed(1)},${yScale(v).toFixed(1)}`)).filter(Boolean).join(" ");
            if (pts) linesSvg += `<polyline fill="none" stroke="${s.color}" stroke-width="2.2" points="${pts}" />`;
            s.values.forEach((v, i) => {
                if (!Number.isFinite(v)) return;
                const x = xScale(i);
                const y = yScale(v);
                const yOff = si === 0 ? -9 : 14;
                linesSvg += `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="4.2" fill="${s.color}"><title>${esc(s.label)} @ ${esc(xLabels[i])}: ${esc(formatValue(v))}</title></circle>`;
                if (xLabels.length <= 6) {
                    linesSvg += `<text x="${x.toFixed(1)}" y="${(y + yOff).toFixed(1)}" text-anchor="middle" font-size="9.5" font-weight="700" fill="${s.color}">${esc(formatValue(v))}</text>`;
                }
            });
        });

        let xSvg = "";
        const step = Math.max(1, Math.ceil(xLabels.length / 8));
        xLabels.forEach((lbl, i) => {
            if (i % step === 0 || i === xLabels.length - 1) {
                xSvg += `<text x="${xScale(i).toFixed(1)}" y="${height - m.bottom + 17}" text-anchor="middle" font-size="10" fill="#1e293b">${esc(lbl)}</text>`;
            }
        });

        const axesSvg = `<line x1="${m.left}" y1="${m.top}" x2="${m.left}" y2="${height - m.bottom}" stroke="#cbd5e1" />
            <line x1="${m.left}" y1="${height - m.bottom}" x2="${width - m.right}" y2="${height - m.bottom}" stroke="#cbd5e1" />
            <text x="${m.left}" y="12" font-size="10" fill="#64748b">${esc(unitLabel)}</text>`;

        return `<svg viewBox="0 0 ${width} ${height}" role="img" aria-label="${esc(unitLabel)} chart">${gridSvg}${axesSvg}${refSvg}${linesSvg}${xSvg}</svg>`;
    }

    function buildGroupedBarChartSvg({ categories, series, unitLabel, formatValue, zeroBase = true, referenceLine = null }) {
        const width = 560;
        const height = 250;
        const m = { top: 20, right: 20, bottom: 44, left: 62 };
        const pw = width - m.left - m.right;
        const ph = height - m.top - m.bottom;

        const allValues = series.flatMap((s) => s.values).filter((v) => Number.isFinite(v));
        let minVal = zeroBase ? 0 : Math.min(...allValues, referenceLine ?? Infinity);
        let maxVal = allValues.length ? Math.max(...allValues, referenceLine ?? -Infinity) : 1;
        if (!zeroBase) {
            const span = Math.max(maxVal - minVal, 0.004);
            minVal -= span * 0.25;
            maxVal += span * 0.25;
        } else {
            maxVal = maxVal > 0 ? maxVal * 1.2 : 1;
        }
        const yScale = (v) => m.top + ph - ((v - minVal) / (maxVal - minVal || 1)) * ph;

        let gridSvg = "";
        for (let i = 0; i <= 4; i++) {
            const val = minVal + ((maxVal - minVal) * i) / 4;
            const y = yScale(val);
            gridSvg += `<line x1="${m.left}" y1="${y.toFixed(1)}" x2="${width - m.right}" y2="${y.toFixed(1)}" stroke="#e2e8f0" />`;
            gridSvg += `<text x="${m.left - 8}" y="${(y + 4).toFixed(1)}" text-anchor="end" font-size="10.5" fill="#475569">${esc(formatValue(val))}</text>`;
        }

        const groupW = pw / Math.max(1, categories.length);
        const barW = Math.min(34, (groupW * 0.72) / Math.max(1, series.length));
        let barsSvg = "";

        categories.forEach((cat, ci) => {
            const cx = m.left + groupW * (ci + 0.5);
            const totalW = barW * series.length + (series.length - 1) * 4;
            const startX = cx - totalW / 2;

            series.forEach((s, si) => {
                const v = s.values[ci];
                if (!Number.isFinite(v)) return;
                const bx = startX + si * (barW + 4);
                const yTop = yScale(v);
                const yBot = yScale(minVal);
                const bh = Math.max(1.5, yBot - yTop);
                barsSvg += `<rect x="${bx.toFixed(1)}" y="${yTop.toFixed(1)}" width="${barW.toFixed(1)}" height="${bh.toFixed(1)}" rx="2" fill="${s.color}">
                    <title>${esc(cat)} | ${esc(s.label)}: ${esc(formatValue(v))} ${esc(unitLabel)}</title>
                </rect>`;
                if (categories.length <= 6) {
                    barsSvg += `<text x="${(bx + barW / 2).toFixed(1)}" y="${(yTop - 5).toFixed(1)}" text-anchor="middle" font-size="9.2" font-weight="700" fill="${s.color}">${esc(formatValue(v))}</text>`;
                }
            });

            barsSvg += `<text x="${cx.toFixed(1)}" y="${height - m.bottom + 16}" text-anchor="middle" font-size="10" fill="#1e293b">${esc(cat)}</text>`;
        });

        let refSvg = "";
        if (referenceLine !== null) {
            const ry = yScale(referenceLine);
            refSvg = `<line x1="${m.left}" y1="${ry.toFixed(1)}" x2="${width - m.right}" y2="${ry.toFixed(1)}" stroke="#475569" stroke-dasharray="4 4" stroke-width="1.3" />`;
        }

        const axesSvg = `<line x1="${m.left}" y1="${m.top}" x2="${m.left}" y2="${height - m.bottom}" stroke="#cbd5e1" />
            <line x1="${m.left}" y1="${height - m.bottom}" x2="${width - m.right}" y2="${height - m.bottom}" stroke="#cbd5e1" />
            <text x="${m.left}" y="12" font-size="10" fill="#64748b">${esc(unitLabel)}</text>`;

        return `<svg viewBox="0 0 ${width} ${height}" role="img" aria-label="${esc(unitLabel)} chart">${gridSvg}${axesSvg}${refSvg}${barsSvg}</svg>`;
    }

    function renderChartCard({ title, subtitle, series, chartHtml }) {
        const legendHtml = series
            .map((s) => `<span class="legend-item"><span class="legend-swatch" style="background:${s.color}"></span>${esc(s.label)}</span>`)
            .join("");
        return `<article class="chart-card"><div class="chart-title">${esc(title)}</div><div class="chart-sub">${esc(subtitle)}</div><div class="chart-legend">${legendHtml}</div><div class="svg-wrap">${chartHtml}</div></article>`;
    }

    function renderAllTokenLengthGraphs(filtered) {
        const { prefPairs, llcPairs, runs } = filtered;
        if (prefPairs.length === 0 && llcPairs.length === 0) {
            el.graphsEmpty.hidden = false;
            el.graphsEmpty.textContent = "No matched pairs match the active filters. Reset filters or select another experiment to view Graphs A-F.";
            el.graphsGrid.innerHTML = "";
            el.llcFull.innerHTML = "";
            return;
        }
        el.graphsEmpty.hidden = true;

        const depths = [...new Set([...prefPairs.map((p) => p.context_tokens), ...llcPairs.map((p) => p.context_tokens)])].sort((a, b) => a - b);
        const depthLabels = depths.map((d) => `${d.toLocaleString()} tok`);

        const meanField = (arr, field) => {
            const vals = arr.map((x) => x[field]).filter((v) => Number.isFinite(v));
            return vals.length ? vals.reduce((a, b) => a + b, 0) / vals.length : null;
        };
        const prefByDepth = depths.map((d) => prefPairs.filter((p) => p.context_tokens === d));
        const llcByDepth = depths.map((d) => llcPairs.filter((p) => p.context_tokens === d));

        const cBase = "#165c80";
        const cOff = "#b45309";
        const cLlc = "#1e7356";
        const cards = [];

        if (prefPairs.length > 0) {
            const sA = [
                { label: "Prefetch Enabled (Berti + Pythia)", color: cBase, values: prefByDepth.map((g) => meanField(g, "baseline_cycles")) },
                { label: "Prefetch Disabled (no)", color: cOff, values: prefByDepth.map((g) => meanField(g, "off_cycles")) },
            ];
            cards.push(renderChartCard({
                title: "Graph A: CPU Cycles vs Token Length",
                subtitle: "Mean simulated CPU cycles across all discovered prompt depths (lower = faster)",
                series: sA,
                chartHtml: buildLineChartSvg({ xLabels: depthLabels, series: sA, unitLabel: "Simulated Cycles", formatValue: (v) => `${(v / 1000).toFixed(0)}k` }),
            }));

            const sB = [
                { label: "Prefetch Enabled MPKI", color: cBase, values: prefByDepth.map((g) => meanField(g, "baseline_mpki")) },
                { label: "Prefetch Disabled MPKI", color: cOff, values: prefByDepth.map((g) => meanField(g, "off_mpki")) },
            ];
            cards.push(renderChartCard({
                title: "Graph B: MPKI vs Token Length",
                subtitle: "LLC demand misses per 1,000 instructions across all token lengths",
                series: sB,
                chartHtml: buildLineChartSvg({ xLabels: depthLabels, series: sB, unitLabel: "MPKI", formatValue: (v) => v.toFixed(2) }),
            }));

            const sC = [
                { label: "Prefetch Enabled IPC", color: cBase, values: prefByDepth.map((g) => meanField(g, "baseline_ipc")) },
                { label: "Prefetch Disabled IPC", color: cOff, values: prefByDepth.map((g) => meanField(g, "off_ipc")) },
            ];
            if (llcPairs.length > 0) {
                sC.push({ label: "6 MiB LLC IPC (Berti + Pythia)", color: cLlc, values: llcByDepth.map((g) => meanField(g, "llc_large_ipc")) });
            }
            cards.push(renderChartCard({
                title: "Graph C: IPC vs Token Length",
                subtitle: "Instructions Per Cycle across all configurations and token lengths",
                series: sC,
                chartHtml: buildLineChartSvg({ xLabels: depthLabels, series: sC, unitLabel: "IPC", formatValue: (v) => v.toFixed(3) }),
            }));

            const sD = [
                { label: "Prefetching Speedup (Off / Baseline Cycles)", color: cBase, values: prefByDepth.map((g) => geomean(g.map((p) => p.conventional_speedup))) },
            ];
            if (llcPairs.length > 0) {
                sD.push({ label: "6 MiB vs 3 MiB LLC Speedup (3 MiB / 6 MiB)", color: cLlc, values: llcByDepth.map((g) => geomean(g.map((p) => p.llc_large_speedup))) });
            }
            cards.push(renderChartCard({
                title: "Graph D: Conventional Speedup vs Token Length",
                subtitle: "Above 1.00x = improvement; below 1.00x = slowdown",
                series: sD,
                chartHtml: buildLineChartSvg({ xLabels: depthLabels, series: sD, unitLabel: "Speedup (x)", formatValue: (v) => `${v.toFixed(3)}x`, zeroBase: false, referenceLine: 1.0 }),
            }));
        }

        if (llcPairs.length > 0) {
            const sE = [
                { label: "3 MiB LLC Misses (4,096 sets)", color: cBase, values: llcByDepth.map((g) => meanField(g, "baseline_misses")) },
                { label: "6 MiB LLC Misses (8,192 sets)", color: cLlc, values: llcByDepth.map((g) => meanField(g, "llc_large_misses")) },
            ];
            cards.push(renderChartCard({
                title: "Graph E: 3 MiB vs 6 MiB LLC Demand Misses",
                subtitle: "Doubling LLC capacity across all context lengths yields negligible miss change",
                series: sE,
                chartHtml: buildGroupedBarChartSvg({ categories: depthLabels, series: sE, unitLabel: "Misses", formatValue: (v) => Math.round(v).toLocaleString() }),
            }));
        }

        const hbBase = runs.find((r) => r.variant === "baseline" && r.checkpoints && r.checkpoints.length >= 3);
        const hbOff = runs.find((r) => r.variant === "off" && r.trace_id === hbBase?.trace_id && r.checkpoints && r.checkpoints.length >= 3);
        if (hbBase && hbOff) {
            const xLbls = hbBase.checkpoints.map((cp) => `${cp.phase} (${(cp.instructions / 1000).toFixed(0)}k)`);
            const sF = [
                { label: `${hbBase.run_id} (IPC)`, color: cBase, values: hbBase.checkpoints.map((cp) => cp.ipc) },
                { label: `${hbOff.run_id} (IPC)`, color: cOff, values: hbOff.checkpoints.map((cp) => cp.ipc) },
            ];
            cards.push(renderChartCard({
                title: "Graph F: Real ChampSim Heartbeat Trajectory",
                subtitle: `Actual Warmup, Heartbeat, and Completion IPCs parsed from ${hbBase.trace_id} stdout.log`,
                series: sF,
                chartHtml: buildLineChartSvg({ xLabels: xLbls, series: sF, unitLabel: "IPC", formatValue: (v) => v.toFixed(3) }),
            }));
        }

        el.graphsGrid.innerHTML = cards.join("");

        if (llcPairs.length > 0) {
            const sSpd = [{ label: "6 MiB LLC Speedup (3 MiB cycles / 6 MiB cycles)", color: cLlc, values: llcByDepth.map((g) => geomean(g.map((p) => p.llc_large_speedup))) }];
            el.llcFull.innerHTML = renderChartCard({
                title: "3 MiB vs 6 MiB LLC Capacity Speedup by Context Length",
                subtitle: "Measured geometric mean speedup vs. 1.0000x parity (dashed line)",
                series: [...sSpd, { label: "3 MiB Parity (1.0000x)", color: "#475569", values: [] }],
                chartHtml: buildGroupedBarChartSvg({ categories: depthLabels, series: sSpd, unitLabel: "Speedup (x)", formatValue: (v) => `${v.toFixed(4)}x`, zeroBase: false, referenceLine: 1.0 }),
            });
        } else {
            el.llcFull.innerHTML = "";
        }
    }

    function renderResultsSummaryBlocks(filtered) {
        const { prefPairs } = filtered;
        if (prefPairs.length === 0) {
            el.resultsSummaryBlocks.hidden = true;
            return;
        }
        el.resultsSummaryBlocks.hidden = false;

        const avg = (field) => {
            const vals = prefPairs.map((p) => p[field]).filter((v) => Number.isFinite(v));
            return vals.length ? vals.reduce((a, b) => a + b, 0) / vals.length : null;
        };
        const baseCyc = avg("baseline_cycles");
        const offCyc = avg("off_cycles");
        const baseMiss = avg("baseline_misses");
        const offMiss = avg("off_misses");
        const baseMpki = avg("baseline_mpki");
        const offMpki = avg("off_mpki");
        const baseIpc = avg("baseline_ipc");
        const offIpc = avg("off_ipc");

        const cycRedPct = offCyc && baseCyc !== null ? ((offCyc - baseCyc) / offCyc) * 100 : null;
        const missRedPct = offMiss && baseMiss !== null ? ((offMiss - baseMiss) / offMiss) * 100 : null;
        const mpkiRedPct = offMpki && baseMpki !== null ? ((offMpki - baseMpki) / offMpki) * 100 : null;
        const ipcGainPct = offIpc && baseIpc !== null ? ((baseIpc - offIpc) / offIpc) * 100 : null;
        const gmSpd = geomean(prefPairs.map((p) => p.conventional_speedup));

        el.prefetchVerdict.innerHTML =
            gmSpd !== null && gmSpd > 1.0
                ? `<strong>Prefetching Improved Performance:</strong> Across ${prefPairs.length} matched pairs, enabling Berti + Pythia reduced mean cycles by <strong>${cycRedPct.toFixed(2)}%</strong> (geometric mean speedup <strong>${gmSpd.toFixed(4)}x</strong>).`
                : `<strong>Prefetching Did Not Improve Cycles:</strong> Geometric mean speedup was <strong>${gmSpd ? gmSpd.toFixed(4) : "N/A"}x</strong>.`;

        const rows = [
            { metric: "Simulated Cycles", pref: fmtInt(baseCyc), off: fmtInt(offCyc), imp: `-${cycRedPct.toFixed(2)}% (${gmSpd.toFixed(4)}x)` },
            { metric: "LLC Demand Misses", pref: fmtInt(baseMiss), off: fmtInt(offMiss), imp: missRedPct !== null ? `-${missRedPct.toFixed(2)}%` : "N/A" },
            { metric: "LLC Demand MPKI", pref: fmtFloat(baseMpki, 4), off: fmtFloat(offMpki, 4), imp: mpkiRedPct !== null ? `-${mpkiRedPct.toFixed(2)}%` : "N/A" },
            { metric: "IPC", pref: fmtFloat(baseIpc, 4), off: fmtFloat(offIpc, 4), imp: ipcGainPct !== null ? `+${ipcGainPct.toFixed(2)}%` : "N/A" },
        ];
        el.prefetchTbody.innerHTML = rows
            .map((r) => `<tr><td><strong>${esc(r.metric)}</strong></td><td class="num">${esc(r.pref)}</td><td class="num">${esc(r.off)}</td><td class="num"><strong>${esc(r.imp)}</strong></td></tr>`)
            .join("");

        const depths = [...new Set(prefPairs.map((p) => p.context_tokens))].sort((a, b) => a - b);
        el.timeTbody.innerHTML = depths
            .map((d) => {
                const group = prefPairs.filter((p) => p.context_tokens === d);
                const meanSavedC = group.reduce((s, p) => s + p.cycles_saved, 0) / group.length;
                const meanSavedUs = group.reduce((s, p) => s + p.time_saved_us, 0) / group.length;
                const spd = geomean(group.map((p) => p.conventional_speedup));
                const extraTokens = (spd - 1) * 100;
                return `<tr><td><strong>${d.toLocaleString()} tok</strong></td><td class="num">${group.length}</td><td class="num">${fmtInt(meanSavedC)}</td><td class="num">${meanSavedUs.toFixed(2)} us</td><td class="num"><strong>${spd.toFixed(4)}x</strong></td><td class="num"><strong>+${extraTokens.toFixed(1)}</strong></td></tr>`;
            })
            .join("");
    }

    function renderDiscoveredDatasets() {
        const list = Object.values(state.data.datasets);
        el.overviewGrid.innerHTML = list
            .map((ds) => {
                const err = ds.errors && ds.errors.length ? `<p class="validation-reason">${esc(ds.errors[0])}</p>` : "";
                return `<article class="overview-card"><div class="overview-top"><h3>${esc(ds.title)}</h3><span class="badge ${badgeClass(ds.status)}">${esc(ds.status)}</span></div><p class="overview-config">${esc(ds.config_summary)}</p>${err}<div class="overview-stats"><div><span>Verified Runs</span><strong>${ds.valid_runs_count}</strong></div><div><span>Matched Pairs</span><strong>${ds.matched_pairs_count}</strong></div><div><span>Rejected</span><strong>${ds.rejected_count}</strong></div></div></article>`;
            })
            .join("");
    }

    function renderResultsTable(filtered) {
        const q = state.tableSearch.trim().toLowerCase();
        let rows = [...filtered.runs];
        if (state.tableStatus !== "verified") {
            const rej = (state.data.rejected_runs || []).filter(
                (r) => state.filters.dataset === "all" || r.dataset_id === state.filters.dataset
            );
            rows = state.tableStatus === "rejected" ? rej : [...rows, ...rej];
        }

        if (q) {
            rows = rows.filter((r) =>
                [r.run_id, r.trace_id, r.sha256, r.context_tokens, r.dataset_id, r.validation_status, r.validation_detail]
                    .join(" ")
                    .toLowerCase()
                    .includes(q)
            );
        }

        const numOrNeg = (v) => (v === "" || v === null || v === undefined ? -1 : Number(v));
        const numOrInf = (v) => (v === "" || v === null || v === undefined ? Infinity : Number(v));
        if (state.tableSort === "context_asc") rows.sort((a, b) => numOrInf(a.context_tokens) - numOrInf(b.context_tokens));
        else if (state.tableSort === "run_id_asc") rows.sort((a, b) => a.run_id.localeCompare(b.run_id));
        else if (state.tableSort === "cycles_asc") rows.sort((a, b) => numOrInf(a.cycles) - numOrInf(b.cycles));
        else if (state.tableSort === "cycles_desc") rows.sort((a, b) => numOrNeg(b.cycles) - numOrNeg(a.cycles));
        else if (state.tableSort === "ipc_desc") rows.sort((a, b) => numOrNeg(b.ipc) - numOrNeg(a.ipc));
        else if (state.tableSort === "mpki_desc") rows.sort((a, b) => numOrNeg(b.demand_mpki) - numOrNeg(a.demand_mpki));

        el.tableCount.textContent = `Showing ${rows.length} unique run record(s)`;
        if (rows.length === 0) {
            el.tableBody.innerHTML = "";
            el.tableEmpty.hidden = false;
            el.tableEmpty.textContent = "No runs match the current filters.";
            return;
        }
        el.tableEmpty.hidden = true;
        el.tableBody.innerHTML = rows
            .map((r) => {
                const isRej = r.validation_status !== "Verified";
                const badge = isRej ? `<span class="badge badge-err">${esc(r.validation_status)}</span>` : `<span class="badge badge-ok">Verified</span>`;
                const shaShort = r.sha256 ? `${r.sha256.slice(0, 12)}...` : "unavailable";
                const ctx = r.context_tokens ? `${r.context_tokens} tok` : "—";
                return `<tr class="${isRej ? "row-rejected" : ""}"><td><strong>${esc(r.run_id)}</strong></td><td><div>${esc(r.trace_id)} (${esc(ctx)})</div><div class="mono" title="${esc(r.sha256)}">${esc(shaShort)}</div></td><td>${esc(r.dataset_id)}</td><td>${esc(r.llc_capacity_mib)}</td><td>${esc(r.prefetcher)}</td><td class="num">${fmtInt(r.measured_instructions)}</td><td class="num">${fmtInt(r.cycles)}</td><td class="num">${fmtInt(r.demand_misses)}</td><td class="num">${fmtFloat(r.ipc, 4)}</td><td class="num">${fmtFloat(r.demand_mpki, 3)}</td><td>${badge}<span class="validation-reason">${esc(r.validation_detail)}</span></td></tr>`;
            })
            .join("");
    }

    function renderValidationOutcomes() {
        const items = Object.values(state.data.datasets)
            .map((ds) => {
                const warns = ds.issues && ds.issues.length
                    ? `<ul class="warn-list">${ds.issues.map((i) => `<li>${esc(i)}</li>`).join("")}</ul>`
                    : `<div class="validation-reason">No warnings or rejected attempts recorded.</div>`;
                return `<div class="validation-item"><strong>${esc(ds.title)}</strong> (${esc(ds.rel_path)}) — <span>${esc(ds.coverage_line || ds.status)}</span>${warns}</div>`;
            })
            .join("");
        el.validationOutcomes.innerHTML = items;
    }

    function renderFilteredView() {
        if (!state.data) return;
        const filtered = getFilteredData();
        updateHeaderAndExport();
        renderEssentialOverview(filtered);
        renderAllTokenLengthGraphs(filtered);
        renderResultsSummaryBlocks(filtered);
        renderResultsTable(filtered);
    }

    function renderAll() {
        populateFilterControls();
        renderDiscoveredDatasets();
        renderValidationOutcomes();
        updateModeNote();
        renderFilteredView();
        if (state.data.active_job) renderJobState(state.data.active_job);
    }

    function updateModeNote() {
        const mode = el.liveMode.value;
        const ready = Boolean(state.data?.champsim_binary_ready);
        if (mode === "simulate") {
            el.modeNote.textContent = ready
                ? "Live ChampSim Simulation mode: executes ChampSim binaries on the selected trace."
                : "Live ChampSim Simulation mode: ChampSim binaries are not compiled on this Windows host; starting will execute the runner and report the exact blocker.";
            el.startJobBtn.textContent = "Start Simulation";
        } else {
            el.modeNote.textContent = "M4 Analysis Pipeline mode: runs Python log audit & CSV regeneration; completed outputs auto-refresh the dashboard.";
            el.startJobBtn.textContent = "Start Analysis";
        }
    }

    function renderJobState(job) {
        const st = job?.status || "Idle";
        el.jobBadge.textContent = st;
        el.jobBadge.className = `badge ${badgeClass(st)}`;
        el.jobConfig.textContent = job?.label || "Idle — auto-polling results/ every 3 seconds for new completions.";
        el.jobCmd.textContent = job?.command ? `Command: ${job.command}` : "Command: (none)";
        if (job?.logs && job.logs.length) {
            el.jobLogs.textContent = job.logs.join("\n");
            el.jobLogs.scrollTop = el.jobLogs.scrollHeight;
        }
        const active = st === "Queued" || st === "Running";
        el.startJobBtn.disabled = active;
        el.recomputeBtn.disabled = active;
        el.stopJobBtn.disabled = !active;
    }

    async function pollJobStatus() {
        if (!state.activeJobId) return;
        try {
            const res = await fetch(`/api/jobs/status?id=${encodeURIComponent(state.activeJobId)}`, { cache: "no-store" });
            const job = await res.json();
            renderJobState(job);
            if (job.status !== "Queued" && job.status !== "Running") {
                clearInterval(state.jobPollTimer);
                state.jobPollTimer = null;
                state.activeJobId = null;
                if (job.status === "Completed") await loadDashboard({ auto: true });
            }
        } catch {
            clearInterval(state.jobPollTimer);
            state.jobPollTimer = null;
        }
    }

    async function pollForDataUpdates() {
        if (!state.version) return;
        try {
            const res = await fetch(`/api/poll?since=${encodeURIComponent(state.version)}`, { cache: "no-store" });
            if (!res.ok) return;
            const info = await res.json();
            if (info.active_job && !state.activeJobId && (info.active_job.status === "Queued" || info.active_job.status === "Running")) {
                state.activeJobId = info.active_job.id;
                renderJobState(info.active_job);
                if (!state.jobPollTimer) state.jobPollTimer = setInterval(pollJobStatus, 400);
            }
            if (info.state_label) {
                el.stateIndicator.textContent = info.state_label;
                el.stateIndicator.className = `status-badge ${badgeClass(info.state_label)}`;
            }
            if (info.changed) {
                el.updating.hidden = false;
                await loadDashboard({ auto: true });
                el.updating.hidden = true;
            }
        } catch {
            // Retry on next interval
        }
    }

    async function startJob(overrideParams = null) {
        el.error.hidden = true;
        const payload = overrideParams || {
            mode: el.liveMode.value,
            experiment: el.liveExp.value,
            context: el.liveCtx.value,
            llc_capacity: el.liveLlc.value,
            trace_id: el.liveTrace.value,
        };
        try {
            const res = await fetch("/api/jobs/start", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(payload),
            });
            const job = await res.json();
            if (!res.ok) throw new Error(job.error || `HTTP ${res.status}`);
            state.activeJobId = job.id;
            renderJobState(job);
            if (state.jobPollTimer) clearInterval(state.jobPollTimer);
            state.jobPollTimer = setInterval(pollJobStatus, 400);
        } catch (err) {
            el.error.hidden = false;
            el.error.textContent = `Could not start job: ${err.message}`;
        }
    }

    async function stopJob() {
        if (!state.activeJobId) return;
        await fetch("/api/jobs/stop", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ id: state.activeJobId }),
        });
    }

    async function loadDashboard({ auto = false } = {}) {
        if (!auto) el.loading.hidden = false;
        el.error.hidden = true;
        try {
            const res = await fetch("/api/dashboard", { cache: "no-store" });
            if (!res.ok) throw new Error(`HTTP ${res.status}`);
            state.data = await res.json();
            state.version = state.data.version;
            renderAll();
        } catch (err) {
            el.error.hidden = false;
            el.error.textContent = `Could not load dashboard data: ${err.message}`;
            el.stateIndicator.textContent = "Error";
            el.stateIndicator.className = "status-badge badge-err";
        } finally {
            el.loading.hidden = true;
        }
    }

    [
        [el.filterDataset, "dataset"],
        [el.filterContext, "context"],
        [el.filterWorkload, "workload"],
        [el.filterPrefetch, "prefetch"],
        [el.filterLlc, "llc"],
    ].forEach(([node, key]) => {
        node.addEventListener("change", () => {
            state.filters[key] = node.value;
            renderFilteredView();
        });
    });

    el.resetFiltersBtn.addEventListener("click", () => {
        state.filters = { dataset: "all", context: "all", workload: "all", prefetch: "all", llc: "all" };
        el.filterDataset.value = "all";
        el.filterContext.value = "all";
        el.filterWorkload.value = "all";
        el.filterPrefetch.value = "all";
        el.filterLlc.value = "all";
        renderFilteredView();
    });

    el.refreshBtn.addEventListener("click", () => loadDashboard());
    el.liveMode.addEventListener("change", updateModeNote);
    el.liveCtx.addEventListener("change", populateFilterControls);
    el.startJobBtn.addEventListener("click", () => startJob());
    el.recomputeBtn.addEventListener("click", () => startJob({ mode: "analysis", experiment: "context_study", context: "all" }));
    el.stopJobBtn.addEventListener("click", stopJob);

    el.tableSearch.addEventListener("input", () => {
        state.tableSearch = el.tableSearch.value;
        renderResultsTable(getFilteredData());
    });
    el.tableStatus.addEventListener("change", () => {
        state.tableStatus = el.tableStatus.value;
        renderResultsTable(getFilteredData());
    });
    el.tableSort.addEventListener("change", () => {
        state.tableSort = el.tableSort.value;
        renderResultsTable(getFilteredData());
    });

    loadDashboard();
    state.dataPollTimer = setInterval(pollForDataUpdates, 3000);
})();

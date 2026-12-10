"use strict";

const $ = (selector, root = document) => root.querySelector(selector);
const pageRoot = $("#page");
const number = new Intl.NumberFormat("en-US");
const decimal = new Intl.NumberFormat("en-US", { maximumFractionDigits: 3 });
const percent = new Intl.NumberFormat("en-US", { style: "percent", maximumFractionDigits: 2 });
const variants = ["baseline", "off", "page-blocked", "llc-large"];
const labels = {
  baseline: "Standard settings", off: "Prefetching off",
  "page-blocked": "Berti stays on page", "llc-large": "6 MiB LLC",
};
let api = {};
let experiments = [];

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, char => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[char]);
}
function n(value, digits = 0) {
  if (value == null || (typeof value === "number" && !Number.isFinite(value))) return "Not available";
  return digits ? decimal.format(value) : number.format(value);
}
function badge(text) { return `<span class="badge">${esc(text)}</span>`; }
function card(title, value, note = "") { return `<article class="card metric"><span class="eyebrow">${esc(title)}</span><strong>${esc(value)}</strong><span class="muted">${esc(note)}</span></article>`; }
function sectionTitle(kicker, title, copy) { return `<div class="page-heading"><p class="eyebrow">${esc(kicker)}</p><h1>${esc(title)}</h1><p>${esc(copy)}</p></div>`; }
function table(headers, rows, className = "") {
  return `<div class="table-wrap"><table class="${className}"><thead><tr>${headers.map(h => `<th scope="col">${esc(h)}</th>`).join("")}</tr></thead><tbody>${rows.map(row => `<tr>${row.map(cell => `<td>${cell}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
}
function empty(message) { return `<div class="empty">${esc(message)}</div>`; }
async function get(path) { const res = await fetch(path); if (!res.ok) throw new Error(`Request failed: ${path}`); return res.json(); }
function variantSelect(selected = "") { return variants.map(v => `<option value="${v}" ${v === selected ? "selected" : ""}>${esc(labels[v])}</option>`).join(""); }

function lineChart(rows) {
  const depths = [...new Set(rows.map(r => r.context_tokens))].sort((a, b) => a - b);
  const values = rows.map(r => r.mean_llc_mpki).filter(Number.isFinite);
  if (!values.length) return empty("No LLC measurements are available.");
  const low = Math.min(0, ...values), high = Math.max(...values) * 1.12 || 1;
  const x = i => 56 + i * (544 / Math.max(1, depths.length - 1));
  const y = v => 194 - (v - low) / (high - low || 1) * 154;
  const series = variants.map((variant, index) => {
    const points = depths.map((depth, i) => {
      const row = rows.find(r => r.context_tokens === depth && r.variant === variant);
      return row ? { x: x(i), y: y(row.mean_llc_mpki), v: row.mean_llc_mpki, depth } : null;
    }).filter(Boolean);
    const color = ["#216b63", "#bc602d", "#446f9a", "#78629a"][index];
    return `<polyline fill="none" stroke="${color}" stroke-width="3" points="${points.map(p => `${p.x},${p.y}`).join(" ")}"/>${points.map(p => `<circle cx="${p.x}" cy="${p.y}" r="4" fill="${color}"><title>${labels[variant]} · ${number.format(p.depth)} tokens: ${decimal.format(p.v)} MPKI</title></circle>`).join("")}`;
  }).join("");
  const axis = depths.map((d, i) => `<text x="${x(i)}" y="224" text-anchor="middle">${number.format(d)}</text>`).join("");
  const grid = [0, 1, 2, 3].map(i => { const v = high * i / 3; return `<line x1="54" y1="${y(v)}" x2="610" y2="${y(v)}" stroke="#e2e9e9"/><text x="46" y="${y(v) + 4}" text-anchor="end">${decimal.format(v)}</text>`; }).join("");
  return `<div class="chart-scroll"><svg class="line-chart" viewBox="0 0 650 250" role="img" aria-label="Average LLC demand misses per thousand instructions across context lengths">${grid}<line x1="54" y1="40" x2="54" y2="194" stroke="#83979c"/><line x1="54" y1="194" x2="610" y2="194" stroke="#83979c"/>${series}${axis}<text x="330" y="246" text-anchor="middle">Input context (tokens)</text><text transform="translate(13 132) rotate(-90)" text-anchor="middle">LLC misses / 1,000 instructions</text></svg></div><div class="legend">${variants.map((v, i) => `<span><i class="swatch swatch-${i}"></i>${esc(labels[v])}</span>`).join("")}</div>`;
}

function groupedColumnChart(categories, series, yLabel, format = value => n(value)) {
  const values = series.flatMap(item => item.values.filter(Number.isFinite));
  if (!values.length) return empty("No measured values are available for this comparison.");
  const maximum = Math.max(1, ...values) * 1.12;
  const left = 74, top = 24, plotWidth = 672, plotHeight = 218, bottom = top + plotHeight;
  const groupWidth = plotWidth / Math.max(categories.length, 1);
  const barWidth = Math.min(34, groupWidth * .68 / Math.max(series.length, 1));
  const y = value => bottom - (value / maximum) * plotHeight;
  const grid = Array.from({ length: 5 }, (_, i) => {
    const value = maximum * i / 4;
    const position = y(value);
    return `<line x1="${left}" y1="${position}" x2="${left + plotWidth}" y2="${position}" stroke="#e2e9e9"/><text x="${left - 9}" y="${position + 4}" text-anchor="end">${esc(format(value))}</text>`;
  }).join("");
  const bars = categories.map((category, categoryIndex) => {
    const groupCenter = left + groupWidth * (categoryIndex + .5);
    const setWidth = barWidth * series.length;
    const x0 = groupCenter - setWidth / 2;
    const group = series.map((item, seriesIndex) => {
      const value = item.values[categoryIndex];
      if (!Number.isFinite(value)) return "";
      const x = x0 + seriesIndex * barWidth;
      const topY = y(value);
      const tooltip = `${category} · ${item.label}: ${format(value)}`;
      const range = Number.isFinite(item.low?.[categoryIndex]) && Number.isFinite(item.high?.[categoryIndex])
        ? `<line x1="${x + barWidth / 2}" y1="${y(item.high[categoryIndex])}" x2="${x + barWidth / 2}" y2="${y(item.low[categoryIndex])}" stroke="#263c42" stroke-width="1.5"/><line x1="${x + 5}" y1="${y(item.high[categoryIndex])}" x2="${x + barWidth - 5}" y2="${y(item.high[categoryIndex])}" stroke="#263c42"/><line x1="${x + 5}" y1="${y(item.low[categoryIndex])}" x2="${x + barWidth - 5}" y2="${y(item.low[categoryIndex])}" stroke="#263c42"/>` : "";
      return `<rect x="${x + 2}" y="${topY}" width="${Math.max(2, barWidth - 4)}" height="${Math.max(0, bottom - topY)}" rx="3" fill="${item.color}"><title>${esc(tooltip)}</title></rect>${range}`;
    }).join("");
    return `${group}<text x="${groupCenter}" y="${bottom + 22}" text-anchor="middle">${esc(category)}</text>`;
  }).join("");
  const legend = series.map(item => `<span><i class="legend-square" style="background:${item.color}"></i>${esc(item.label)}</span>`).join("");
  const aria = series.flatMap(item => item.values.map((value, index) => `${categories[index]} ${item.label} ${format(value)}`).filter(Boolean)).join("; ");
  return `<div class="chart-scroll"><svg class="comparison-chart" viewBox="0 0 780 305" role="img" aria-label="${esc(`${yLabel}: ${aria}`)}">${grid}<line x1="${left}" y1="${top}" x2="${left}" y2="${bottom}" stroke="#83979c"/><line x1="${left}" y1="${bottom}" x2="${left + plotWidth}" y2="${bottom}" stroke="#83979c"/>${bars}<text transform="translate(17 ${top + plotHeight / 2}) rotate(-90)" text-anchor="middle">${esc(yLabel)}</text></svg></div><div class="legend">${legend}</div>`;
}

function layout(body) { pageRoot.innerHTML = body; pageRoot.hidden = false; $("#loading").hidden = true; }

function overview() {
  const s = api.summary;
  const base = api.findings.context_baseline_mpki;
  const overall = api.findings.comparisons;
  const cards = [card("Validated simulator runs", n(s.validated_run_count), "Raw evidence and configs checked"), card("Held-out traces", n(s.trace_count), "Five prompt families at each length"), card("Context lengths", n(s.contexts_tokens.length), s.contexts_tokens.map(n).join(" · ") + " tokens")];
  const findings = [
    `Prefetching off: ${decimal.format(overall.off.geomean_speedup)}× the baseline speed, with a prompt-bootstrap interval of ${decimal.format(overall.off.ci95_low)}–${decimal.format(overall.off.ci95_high)}×.`,
    `Berti kept to the same page: ${decimal.format(overall["page-blocked"].geomean_speedup)}× baseline. Its interval includes 1.`,
    `6 MiB LLC: ${decimal.format(overall["llc-large"].geomean_speedup)}× baseline across these recorded windows.`,
  ];
  layout(`${sectionTitle("RESEARCH DASHBOARD", "Cache behavior during LLM decoding", "Explore saved simulator evidence from short decode windows, compare cache settings, and see how each result was checked.")}
    <div class="grid metrics">${cards.join("")}</div>
    <section class="card content-card"><div class="section-head"><div><p class="eyebrow">KEY RESULTS</p><h2>What the saved runs show</h2></div>${badge("60 validated runs")}</div><ul class="finding-list">${findings.map(f => `<li>${esc(f)}</li>`).join("")}</ul><p class="small muted">These are ChampSim simulation results for partial decode windows. They are not real-hardware timing measurements.</p></section>
    <section class="card content-card"><div class="section-head"><div><p class="eyebrow">CONTEXT LENGTH</p><h2>LLC misses across the tested inputs</h2></div><a href="#context">Explore context analysis →</a></div>${lineChart(api.context.series)}<p class="small muted">Average LLC demand misses per 1,000 instructions. Values are calculated from five prompts at each length.</p></section>
    <section><h2 class="subheading">Choose an analysis</h2><div class="grid quick-links">${[["context","Context length","Compare LLC demand behavior at 512, 1,024 and 2,048 tokens."],["memory","Memory access","Inspect captured weight, KV and other address-region counters."],["page-crossing","Page crossing","Compare Berti requests and simulated cycles."],["configurations","Cache settings","Review matched configuration comparisons and intervals."]].map(([id,t,d])=>`<a class="card quick-link" href="#${id}"><strong>${t}</strong><span>${d}</span><em>Open analysis →</em></a>`).join("")}</div></section>
    <section class="note"><strong>How the website data relates to the study</strong><p>The original offline demo shows 15 trace cards derived from the same held-out traces. It is a presentation subset, not a separate experimental dataset.</p></section>`);
}

function contextPage() {
  const rows = api.context.series;
  const baseline = rows.filter(r => r.variant === "baseline");
  const lengths = [512, 1024, 2048];
  const cards = lengths.map(context => {
    const r = baseline.find(x => x.context_tokens === context);
    const count = experiments.filter(x => x.context_tokens === context && x.status === "validated").length;
    return card(`${number.format(context)} tokens`, r ? decimal.format(r.mean_llc_mpki) : "Not available", `${n(count)} validated runs · mean LLC MPKI · 5 prompts`);
  });
  const tableRows = rows.map(r => [number.format(r.context_tokens), esc(labels[r.variant]), n(r.sample_count), n(r.mean_llc_mpki, 3), n(r.mean_ipc, 3), n(r.mean_cycles)]);
  layout(`${sectionTitle("EXTENSION 1", "Context length analysis", "See how recorded input length relates to cache misses during the measured decode window.")}
    <div class="grid metrics">${cards.join("")}</div>
    <section class="card content-card"><h2>LLC demand misses by context</h2><p class="muted">Mean across five prompt families for each cache setting.</p>${lineChart(rows)}<p class="chart-foot">X axis: input context in tokens. Y axis: LLC LOAD + RFO misses per 1,000 measured instructions.</p></section>
    <section class="card content-card"><h2>Comparison table</h2>${table(["Context (tokens)","Setting","Prompts","LLC MPKI","IPC","Simulated cycles"], tableRows)}</section>
    <section class="card content-card"><h2>What is available</h2><div class="grid two"><div><strong>Measured</strong><p>LLC demand misses, IPC and simulated cycles are recorded for the fixed instruction window.</p></div><div><strong>Not available in this study</strong><p>L1 and L2 miss-rate values are not present in the validated P15 summary. They are shown as unavailable rather than inferred.</p></div></div><p class="note">Interpretation is limited to one model, five prompt families, and partial windows from the second generated-token decode call.</p></section>`);
}

function memoryPage() {
  const contexts = [512, 1024, 2048];
  const selected = $("#memory-setting")?.value || "baseline";
  const rows = api.memory.rows.filter(r => r.variant === selected);
  const categories = contexts.map(String);
  const regionDefinitions = [
    { key: "weight", label: "Model weights", color: "#216b63" },
    { key: "kv", label: "KV cache", color: "#bc602d" },
    { key: "other", label: "Other / unmatched", color: "#59749a" },
  ];
  const chartSeries = regionDefinitions.map(region => ({
    label: region.label, color: region.color,
    values: contexts.map(context => rows.find(r => r.context_tokens === context && r.region === region.key)?.accesses ?? NaN),
  }));
  const body = contexts.map(context => {
    const group = rows.filter(r => r.context_tokens === context);
    return `<div class="region-group"><h3>${number.format(context)} tokens</h3>${table(["Region","Accesses","Hits","Misses","Miss rate"], group.map(r => [esc(regionDefinitions.find(region => region.key === r.region)?.label || r.region), n(r.accesses), r.misses == null ? "Not available" : n(r.accesses - r.misses), n(r.misses), r.miss_rate == null ? "Not available" : percent.format(r.miss_rate)]))}</div>`;
  }).join("");
  layout(`${sectionTitle("EXTENSION 2", "Memory access analysis", "Compare LLC demand requests that fell inside captured model-weight and KV-cache allocation ranges.")}
    <section class="card content-card"><div class="section-head"><div><h2>Region access comparison</h2><p class="muted">Compare captured weight, KV and other LLC requests by prompt length.</p></div><label for="memory-setting">Cache setting<select id="memory-setting">${variantSelect("baseline")}</select></label></div>${groupedColumnChart(categories, chartSeries, "LLC demand accesses")}</section>
    <section class="card content-card"><h2>Hits and misses by region</h2><p class="muted">Hits are accesses minus misses in the stored region totals. Missing counters stay unavailable.</p>${body}</section>
    <section class="note warning-note"><strong>Classification limitation</strong><p>${esc(api.memory.classification)} The region labels describe address-range membership; they do not prove the semantic purpose of every memory instruction.</p></section>`);
  $("#memory-setting").value = selected;
  $("#memory-setting").addEventListener("change", memoryPage);
}

function pageCrossingPage() {
  const rows = api.page.rows;
  const all = rows.reduce((a, r) => ({ base: a.base + r.baseline_cross_page_requests, blocked: a.blocked + r.same_page_cross_page_requests }), { base: 0, blocked: 0 });
  const categories = rows.map(r => number.format(r.context_tokens));
  const chartSeries = [
    { label: "Standard Berti", color: "#216b63", values: rows.map(r => r.baseline_cross_page_requests) },
    { label: "Berti same-page", color: "#bc602d", values: rows.map(r => r.same_page_cross_page_requests) },
  ];
  layout(`${sectionTitle("EXTENSION 3", "Page-crossing prefetch analysis", "Check whether restricting Berti’s requests to the current memory page changes its cross-page traffic or simulated cycles.")}
    <div class="grid metrics">${card("Cross-page requests · standard", n(all.base), "Summed across 15 matched traces")}${card("Cross-page requests · same-page", n(all.blocked), "Summed across the same traces")}${card("Traces per context", "5", "Matched baseline and page control")}</div>
    <section class="card content-card"><h2>Cross-page requests issued</h2><p class="muted">Matched comparison by prompt length. Unit: Berti requests issued in the measured window.</p>${groupedColumnChart(categories, chartSeries, "Requests issued")}</section>
    <section class="card content-card"><h2>Request counters</h2><p class="muted">Candidates are possible cross-page requests, permitted are allowed by the setting, and issued are requests sent.</p>${table(["Context","Prompts","Standard candidates","Standard permitted","Standard issued","Same-page issued"], rows.map(r => [number.format(r.context_tokens), n(r.sample_count), n(r.baseline_candidates), n(r.baseline_permitted), n(r.baseline_cross_page_requests), n(r.same_page_cross_page_requests)]))}</section>
    <section class="card content-card"><h2>Matched performance and traffic</h2><p class="muted">Means across the same five prompts at each context length.</p>${table(["Context","Cycles · standard / same page","LLC MPKI · standard / same page","IPC · standard / same page","DRAM bytes · standard / same page"], rows.map(r => [number.format(r.context_tokens), `${n(r.baseline_mean_cycles)} / ${n(r.same_page_mean_cycles)}`, `${n(r.baseline_mean_llc_mpki, 3)} / ${n(r.same_page_mean_llc_mpki, 3)}`, `${n(r.baseline_mean_ipc, 3)} / ${n(r.same_page_mean_ipc, 3)}`, `${n(r.baseline_mean_dram_bytes)} / ${n(r.same_page_mean_dram_bytes)}`]))}<p class="small muted">Cycles and IPC are simulator metrics. DRAM bytes are calculated from the saved simulator row counters.</p></section>
    <section class="note"><strong>What this comparison tests</strong><p>The P15 control blocks Berti cross-page requests while leaving the core workload and other settings matched. It does not compare every page-crossing prefetch design.</p></section>`);
}

function configurationPage() {
  const overall = api.cache.rows.filter(r => r.context_tokens === "all");
  const contexts = [...new Set(api.cache.rows.filter(r => r.context_tokens !== "all").map(r => r.context_tokens))].sort((a, b) => a - b);
  const tableRows = overall.map(r => [esc(labels[r.variant]), `${decimal.format(r.geomean_speedup)}×`, `${decimal.format(r.ci95_low)}–${decimal.format(r.ci95_high)}×`, n(r.pairs), n(r.independent_prompts)]);
  const chartSeries = [{ label: labels.baseline, color: "#216b63", values: contexts.map(() => 1), low: contexts.map(() => 1), high: contexts.map(() => 1) },
    ...["off", "page-blocked", "llc-large"].map((variant, index) => {
      const data = contexts.map(context => api.cache.rows.find(r => r.context_tokens === context && r.variant === variant));
      return { label: labels[variant], color: ["#bc602d", "#446f9a", "#78629a"][index],
        values: data.map(r => r?.geomean_speedup ?? NaN), low: data.map(r => r?.ci95_low ?? NaN), high: data.map(r => r?.ci95_high ?? NaN) };
    })];
  layout(`${sectionTitle("EXTENSION 4", "Cache and prefetch settings", "Matched comparisons change one assigned setting at a time and replay the same trace and instruction window.")}
    <section class="card content-card"><h2>IPC ratio by context length</h2><p class="muted">Geometric mean relative to the standard setting; whiskers show the prompt-bootstrap 95% interval.</p>${groupedColumnChart(contexts.map(n), chartSeries, "Geometric mean IPC ratio", value => `${decimal.format(value)}×`)}<p class="chart-foot">A value of 1× means equal simulated IPC to baseline. The baseline is normalized to 1×.</p></section>
    <section class="card content-card"><h2>Overall comparison</h2>${table(["Setting","Geomean speedup","95% prompt-bootstrap interval","Matched pairs","Prompt families"], tableRows)}<p class="chart-foot">Intervals resample the five independent prompt families and retain paired context samples together.</p></section>
    <section class="card content-card"><h2>What changed</h2><div class="grid two">${overall.map(r => `<div class="setting-card"><strong>${esc(labels[r.variant])}</strong><p>${r.variant === "off" ? "Both L1D and L2C data prefetchers are disabled." : r.variant === "page-blocked" ? "Berti is kept to the current page; other settings match baseline." : r.variant === "llc-large" ? "LLC sets are doubled from 4,096 to 8,192 (3 MiB to 6 MiB)." : "DPC-4 single-core baseline with Berti in L1D and Pythia in L2C."}</p></div>`).join("")}</div><p class="note">These intervals describe the saved trace sample and simulator configuration. They are not hardware timing estimates.</p></section>`);
}

function experimentsPage() {
  const rows = experiments;
  const selectedStatus = $("#status-filter")?.value || "";
  const selectedVariant = $("#variant-filter")?.value || "";
  const selectedContext = $("#context-filter")?.value || "";
  const filtered = rows.filter(r => (!selectedStatus || r.status === selectedStatus) && (!selectedVariant || r.variant === selectedVariant) && (!selectedContext || String(r.context_tokens) === selectedContext));
  const tableRows = filtered.map(r => [
    `<button class="text-button" data-detail="${esc(r.experiment_id)}">${esc(r.experiment_id)}</button>`,
    `${number.format(r.context_tokens)} · ${esc(r.prompt_id)}`, esc(labels[r.variant] || r.variant), badge(r.status),
    `<a href="/api/experiments/${encodeURIComponent(r.experiment_id)}/logs" target="_blank" rel="noopener">View log</a>`,
  ]);
  layout(`${sectionTitle("EXPERIMENT MANAGEMENT", "Experiment records", "Browse validated runs or register a pending request. Validation is reserved for runs with checkable simulator evidence.")}
    <section class="card content-card"><div class="section-head"><h2>Filters</h2><a href="/api/experiments">Open API data</a></div><div class="filters"><label>Status<select id="status-filter"><option value="">All statuses</option><option value="validated">Validated</option><option value="pending">Pending</option><option value="running">Running</option><option value="failed">Failed</option></select></label><label>Context<select id="context-filter"><option value="">All lengths</option><option>512</option><option>1024</option><option>2048</option></select></label><label>Cache setting<select id="variant-filter"><option value="">All settings</option>${variantSelect()}</select></label></div><p class="small muted">Showing ${number.format(filtered.length)} records. Existing validated entries are checked against their saved logs and configurations.</p>${table(["Experiment ID","Input","Setting","Status","Evidence"], tableRows)}</section>
    <section class="grid two"><article class="card content-card"><h2>Register a planned run</h2><p class="muted">This creates a pending record only; it does not start ChampSim.</p><form id="request-form"><label>Context length<select name="context_tokens"><option value="512">512 tokens</option><option value="1024">1,024 tokens</option><option value="2048">2,048 tokens</option></select></label><label>Prompt family<select name="prompt_id">${[1,2,3,4,5].map(i=>`<option value="p${String(i).padStart(2,"0")}">Prompt ${i}</option>`).join("")}</select></label><label>Cache setting<select name="variant">${variantSelect("baseline")}</select></label><button class="primary" type="submit">Add pending request</button><p id="form-message" class="small" aria-live="polite"></p></form></article><article class="card content-card"><h2>Execution status</h2><p>The replay workflow requires the project’s Ubuntu/WSL toolchain, Intel Pin and ChampSim builds. Follow the commands in the README to run a supported experiment. Marking a request as running or failed does not create or validate a result.</p><a href="/README.md">Open run instructions →</a></article></section>
    <dialog id="detail-dialog"><div class="dialog-head"><h2>Experiment details</h2><button type="button" class="close-button" aria-label="Close">×</button></div><pre id="detail-body"></pre></dialog>`);
  $("#status-filter").value = selectedStatus;
  $("#context-filter").value = selectedContext;
  $("#variant-filter").value = selectedVariant;
  ["status-filter", "context-filter", "variant-filter"].forEach(id => $("#" + id).addEventListener("change", experimentsPage));
  document.querySelectorAll("[data-detail]").forEach(button => button.addEventListener("click", async () => {
    const detail = await get(`/api/experiments/${encodeURIComponent(button.dataset.detail)}`);
    $("#detail-body").textContent = JSON.stringify(detail, null, 2);
    $("#detail-dialog").showModal();
  }));
  $(".close-button").addEventListener("click", () => $("#detail-dialog").close());
  $("#request-form").addEventListener("submit", async event => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const payload = Object.fromEntries(form.entries());
    payload.context_tokens = Number(payload.context_tokens);
    try {
      const response = await fetch("/api/experiments", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || "Could not register the request");
      $("#form-message").textContent = `Pending request added: ${result.experiment_id}. Refreshing records…`;
      await refreshExperiments();
      renderPage("experiments");
    } catch (error) { $("#form-message").textContent = error.message; }
  });
}

function resultsPage() {
  const rows = experiments.filter(r => r.status === "validated");
  const body = rows.slice(0, 18).map(r => [esc(r.experiment_id), number.format(r.context_tokens), esc(labels[r.variant]), n(r.llc_mpki, 3), n(r.ipc, 3), n(r.cycles)]);
  const overall = api.findings.comparisons;
  const comparisonCards = ["off", "page-blocked", "llc-large"].map(variant => card(`${labels[variant]} · speed`, `${decimal.format(overall[variant].geomean_speedup)}×`, `95% interval ${decimal.format(overall[variant].ci95_low)}–${decimal.format(overall[variant].ci95_high)}×`));
  layout(`${sectionTitle("RESULTS", "Results and findings", "Inspect the validated run summary, compare the main findings, and download the run-level CSV.")}
    <div class="grid metrics">${comparisonCards.join("")}</div>
    <section class="card content-card"><div class="section-head"><div><h2>Study results</h2><p class="muted">${number.format(rows.length)} validated rows · 15 traces · four settings.</p></div><a class="primary-link" href="/api/results/export">Download results CSV</a></div>${table(["Experiment ID","Context","Setting","LLC MPKI","IPC","Cycles"], body)}<p class="small muted">Showing the first 18 rows. Use Experiment records to filter the complete inventory.</p></section>
    <section class="card content-card"><h2>Research findings</h2><ul class="finding-list">${api.findings.limitations.map(x => `<li>${esc(x)}</li>`).join("")}</ul><p class="muted">Performance comparisons and bootstrap intervals are shown on the Cache settings page. Results are traceable to per-run raw logs and effective configs.</p></section>
    <section class="note"><strong>Missing values</strong><p>Metrics absent from a source record remain unavailable. No zero values are substituted for missing measurements.</p></section>`);
}

function projectPage() {
  const toolchain = api.toolchain;
  const toolchainContent = toolchain.available
    ? `<p class="${toolchain.compatible ? "status-good" : "status-warning"}"><strong>${esc(toolchain.summary)}</strong></p>${table(["Component","Detected","Required for P15","Match"], toolchain.checks.map(r => [esc(r.component), esc(r.found), esc(r.required), r.matches ? "Yes" : "No"]))}<p class="small muted">ChampSim binary: ${toolchain.binary_present ? "present" : "not found"} · Pin tracer: ${toolchain.pin_tracer_present ? "present" : "not found"}</p>`
    : `<p class="muted">${esc(toolchain.summary)}</p>`;
  layout(`${sectionTitle("PROJECT", "About LLM-CacheLab", "P15 studies how CPU cache and prefetcher settings affect simulated LLM decode windows.")}
    <section class="card content-card"><h2>Problem and objective</h2><p>During token generation, a CPU repeatedly fetches model data and maintains context-dependent KV-cache data. This study records an instruction window from a CPU-only Qwen decode and replays it in ChampSim to compare cache and prefetch settings.</p><p class="note">Research question: how do context length, address regions, page-crossing prefetch requests, and cache configuration relate to cache behavior during the measured decode slice?</p></section>
    <section class="grid two"><article class="card content-card"><h2>Study setup</h2><ul><li>Model: Qwen2.5-0.5B-Instruct, Q4_K_M GGUF.</li><li>Contexts: 512, 1,024, and 2,048 prompt tokens.</li><li>Workload: five prompt families, one thread, fixed seed.</li><li>Trace: selected window around the second generated-token decode call.</li><li>Simulation: 100,000 warm-up and 900,000 measured instructions.</li><li>Variants: standard, prefetch off, Berti same-page, and 6 MiB LLC.</li></ul></article><article class="card content-card"><h2>Tools and method</h2><p>llama.cpp runs the model; Intel Pin captures instruction/address traces and tensor allocation metadata; ChampSim replays the traces; Python validates results and produces tables and figures.</p><p>The cache behavior is simulated from captured instructions. It does not represent end-to-end model latency on physical hardware.</p></article></section>
    <section class="card content-card"><h2>Research extensions</h2><ol><li>Compare recorded cache misses across context lengths.</li><li>Inspect accesses falling into captured weight and KV allocation ranges; retain unmatched accesses as other.</li><li>Compare Berti with page crossing allowed and blocked.</li><li>Compare matched prefetch and LLC capacity settings.</li></ol><p class="muted">Region-based classification is limited by the captured allocation ranges; universal semantic classification remains pending validation.</p></section>
    <section class="card content-card"><h2>Existing research and gap</h2><p>Prior studies cover GPU KV allocation and attention tiling, inference throughput across sequence lengths, CPU prefetching, and trace-driven simulation. The closest precedent in the project literature is CPU Qwen decoding studied with Pin and ChampSim. This project narrows the question to a checked decode window: how do LLC demand traffic and simulated IPC respond to three contexts, a controlled Berti page boundary, and a larger LLC?</p><p class="muted">The literature review and full reference list are in the linked notes; comparisons remain bounded to this model, prompt sample, and simulator setup.</p></section>
    <section class="card content-card"><h2>Documents and evidence</h2><div class="link-list"><a href="/docs/p15-results.md">Results and limitations</a><a href="/docs/p15-diagnosis.md">Trace-window diagnosis</a><a href="/docs/p15-literature.md">Literature notes</a><a href="/docs/p15-audit-phase1-2.md">Project audit and evidence finalisation</a><a href="/docs/experiment-inventory.csv">60-row experiment inventory</a><a href="/results/p15/manifest.csv">Trace manifest</a><a href="/api/research/findings">Research findings API</a></div></section>
    <section class="card content-card"><h2>External E-drive toolchain check</h2><p class="muted">The dashboard compares detected tools to the exact P15 pins before they can be considered for replay.</p>${toolchainContent}</section>
    <section class="note"><strong>Team information</strong><p>Names, contribution assignments, and approvals are not established in the checked-in evidence. Add them from verified team records before submission. References are maintained in the literature notes; no new citations are inferred by this dashboard.</p></section>`);
}

const pages = { overview, context: contextPage, memory: memoryPage, "page-crossing": pageCrossingPage, configurations: configurationPage, experiments: experimentsPage, results: resultsPage, project: projectPage };
function renderPage(name) {
  const render = pages[name] || overview;
  document.querySelectorAll("#navigation a").forEach(a => a.classList.toggle("active", a.dataset.page === (pages[name] ? name : "overview")));
  render();
  window.scrollTo({ top: 0, behavior: "smooth" });
}
async function refreshExperiments() { const data = await get("/api/experiments"); experiments = data.experiments; }
async function start() {
  try {
    const [summary, context, memory, page, cache, findings, toolchain] = await Promise.all([
      get("/api/dashboard/summary"), get("/api/analysis/context-length"), get("/api/analysis/memory-access"),
      get("/api/analysis/page-crossing"), get("/api/analysis/cache-configurations"), get("/api/research/findings"), get("/api/toolchain/status"),
    ]);
    api = { summary, context, memory, page, cache, findings, toolchain };
    await refreshExperiments();
    $("#loading").hidden = true;
    const route = location.hash.slice(1) || "overview";
    renderPage(route);
    $("#navigation").addEventListener("click", event => {
      const link = event.target.closest("a[data-page]");
      if (!link) return;
      event.preventDefault();
      history.pushState(null, "", link.hash);
      renderPage(link.dataset.page);
    });
    window.addEventListener("popstate", () => renderPage(location.hash.slice(1)));
    window.addEventListener("hashchange", () => renderPage(location.hash.slice(1)));
  } catch (error) {
    console.error(error);
    $("#loading").hidden = true;
    $("#error").hidden = false;
  }
}
start();

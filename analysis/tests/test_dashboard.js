"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

const variants = ["baseline", "off", "page-blocked", "llc-large"];
const contexts = [512, 1024, 2048];
const contextSeries = contexts.flatMap((context, index) => variants.map((variant, j) => ({
  context_tokens: context,
  variant,
  sample_count: 5,
  mean_llc_mpki: 3 + index * 2 + j,
  mean_ipc: 1.7 - index * 0.2 - j * 0.1,
  mean_cycles: 500000 + index * 100000 + j * 10000,
})));
const cacheRows = ["all", ...contexts].flatMap((context) => variants.filter(v => v !== "baseline").map(variant => ({
  context_tokens: context,
  variant,
  pairs: context === "all" ? 15 : 5,
  independent_prompts: 5,
  geomean_speedup: variant === "off" ? 0.625 : 0.999,
  ci95_low: variant === "off" ? 0.621 : 0.991,
  ci95_high: variant === "off" ? 0.629 : 1.007,
})));
const api = {
  "/api/dashboard/summary": { validated_run_count: 60, trace_count: 15, demo_trace_count: 15, contexts_tokens: contexts, variants },
  "/api/analysis/context-length": { series: contextSeries, definition: "Mean LLC MPKI." },
  "/api/analysis/memory-access": { classification: "Pending validation for semantic classification.", rows: contexts.flatMap(context => ["weight", "kv", "other"].map((region, index) => ({ context_tokens: context, variant: "baseline", region, accesses: (index + 1) * 1000, misses: (index + 1) * 990, miss_rate: .99 }))) },
  "/api/analysis/page-crossing": { note: "Matched windows.", rows: contexts.map(context => ({ context_tokens: context, sample_count: 5, baseline_candidates: 1200, baseline_permitted: 1100, baseline_cross_page_requests: 1000, same_page_candidates: 1200, same_page_permitted: 0, same_page_cross_page_requests: 0, baseline_mean_cycles: 500000, same_page_mean_cycles: 500200, baseline_mean_ipc: 1.7, same_page_mean_ipc: 1.69, baseline_mean_llc_mpki: 3.8, same_page_mean_llc_mpki: 3.9, baseline_mean_dram_bytes: 930944, same_page_mean_dram_bytes: 931000 })) },
  "/api/analysis/cache-configurations": { rows: cacheRows, baseline: "Standard" },
  "/api/research/findings": { comparisons: Object.fromEntries(cacheRows.filter(r => r.context_tokens === "all").map(r => [r.variant, r])), context_baseline_mpki: contextSeries.filter(r => r.variant === "baseline"), page_crossing: [], limitations: ["Partial windows." ] },
  "/api/toolchain/status": { available: true, compatible: false, summary: "External toolchain is separate.", checks: [] },
  "/api/experiments": { experiments: [{ experiment_id: "p15-short-p01-baseline", status: "validated", context_tokens: 512, prompt_id: "p01", variant: "baseline", llc_mpki: 3.8, ipc: 1.7, cycles: 500000 }] },
};

function element() {
  return { hidden: false, value: "", innerHTML: "", textContent: "", addEventListener() {},
    classList: { toggle() {} }, showModal() {}, close() {} };
}
const elements = new Map();
const navigation = Array.from({ length: 8 }, () => ({ dataset: {}, classList: { toggle() {} } }));
const document = {
  querySelector(selector) {
    if (!elements.has(selector)) elements.set(selector, element());
    return elements.get(selector);
  },
  querySelectorAll(selector) { return selector === "#navigation a" ? navigation : []; },
};
const window = { scrollTo() {}, addEventListener() {} };
const source = fs.readFileSync("demo/app.js", "utf8").replace(/\nstart\(\);\s*$/, "\nglobalThis.__startup = start();") +
  "\nglobalThis.__pages = pages;";
const index = fs.readFileSync("demo/index.html", "utf8");
assert.equal((index.match(/data-page="/g) || []).length, 8, "dashboard exposes eight navigation links");
assert.ok(source.includes("addEventListener(\"hashchange\""), "in-page links update the active view");
const context = vm.createContext({
  document, window, location: { hash: "#overview" }, history: { pushState() {} }, console,
  fetch: async path => ({ ok: true, json: async () => api[path] }),
});
vm.runInContext(source, context, { filename: "demo/app.js" });

async function main() {
  await context.__startup;
  const checks = [
    ["overview", "Cache behavior during LLM decoding", "line-chart"],
    ["context", "Context length analysis", "line-chart"],
    ["memory", "Memory access analysis", "comparison-chart"],
    ["page-crossing", "Page-crossing prefetch analysis", "comparison-chart"],
    ["configurations", "Cache and prefetch settings", "comparison-chart"],
    ["experiments", "Experiment records", null],
    ["results", "Results and findings", null],
    ["project", "About LLM-CacheLab", null],
  ];
  let experimentHtml = "";
  for (const [route, expected, graph] of checks) {
    context.__pages[route]();
    const html = elements.get("#page").innerHTML;
    assert.ok(html.includes(expected), `${route} page renders its heading`);
    assert.ok(!html.includes("undefined"), `${route} page has no undefined display values`);
    if (graph) assert.ok(html.includes(`class="${graph}"`), `${route} page renders its comparison graph`);
    if (route === "experiments") experimentHtml = html;
  }
  assert.ok(experimentHtml.includes("validated"), "experiment status is displayed");
  context.__pages.memory();
  assert.ok(elements.get("#page").innerHTML.includes("Hits"), "memory page includes measured hits");
  context.__pages["page-crossing"]();
  assert.ok(elements.get("#page").innerHTML.includes("DRAM bytes"), "page-crossing page includes available traffic data");
  console.log(`Rendered ${checks.length} dashboard sections with API-shaped data.`);
}

main().catch(error => { console.error(error); process.exitCode = 1; });

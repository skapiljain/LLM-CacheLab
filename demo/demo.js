"use strict";

const data = window.cacheLabData;
const byId = (id) => document.getElementById(id);
const number = new Intl.NumberFormat("en-US");
const percent = new Intl.NumberFormat("en-US", { style: "percent", maximumFractionDigits: 2 });
const modes = {
    prefetch: {
        variant: "off", metric: "cycles", title: "Simulated cycles",
        hint: "A shorter bar means the simulated CPU finished the same work sooner.",
        unit: "Lower is better",
    },
    crossing: {
        variant: "page-blocked", metric: "crossPageRequests", title: "Berti requests across memory pages",
        hint: "Berti is active in both runs. Only its permission to cross a memory page changes.",
        unit: "Requests issued",
    },
};
const labels = {
    baseline: { label: "Standard prefetching", details: "Berti and Pythia are active.", color: "var(--blue)" },
    off: { label: "Prefetching off", details: "Berti and Pythia are disabled.", color: "var(--orange)" },
    "page-blocked": { label: "Crossing blocked", details: "Berti and Pythia stay active. Berti stays on the same page.", color: "var(--teal)" },
};

let activeMode = "prefetch";
let activeTopic = "graph";

function element(tag, className, content) {
    const item = document.createElement(tag);
    if (className) item.className = className;
    if (content !== undefined) item.textContent = content;
    return item;
}

function bar(variant, value, upper) {
    const setting = labels[variant];
    const row = element("div", "bar-row");
    const track = element("div", "bar-track");
    const fill = element("div", "bar-fill");
    track.setAttribute("aria-hidden", "true");
    fill.style.width = (100 * value / upper) + "%";
    row.style.setProperty("--series", setting.color);
    track.append(fill);
    row.append(element("span", "bar-label", setting.label), track, element("span", "bar-value", number.format(value)));
    return row;
}

function evidence(variant, record) {
    const setting = labels[variant];
    const card = byId("evidence-card").content.firstElementChild.cloneNode(true);
    card.style.setProperty("--series", setting.color);
    card.querySelector("h3").textContent = setting.label;
    card.querySelector(".setting-description").textContent = setting.details;
    card.querySelector(".cycles").textContent = number.format(record.cycles);
    card.querySelector(".crossings").textContent = number.format(record.crossPageRequests);
    card.querySelector("summary").setAttribute("aria-label", "Show raw log for " + setting.label);
    card.querySelector(".log-lines").append(...record.lines.map((line) => element("pre", "", line)));
    card.querySelector(".log-link").href = "../" + record.logPath;
    return card;
}

function studyExplanation() {
    const { study, samples } = data;
    const wins = samples.filter(({ runs }) => runs.baseline.cycles < runs.off.cycles).length;
    const totalCrossings = (variant) => samples.reduce((sum, { runs }) => sum + runs[variant].crossPageRequests, 0);
    const crossing = study.performance["page-blocked"];
    const withinRange = crossing.ci95_low <= 1 && crossing.ci95_high >= 1;
    const cacheSpeed = percent.format(study.performance["llc-large"].geomean_speedup);
    const lengths = study.missesByContext.map(({ tokens, mpki }) =>
        `${number.format(mpki)} at ${number.format(tokens)} tokens`).join(", ");
    return [
        `We recorded part of the model’s next-token calculation for ${crossing.independent_prompts} different prompts at ${study.missesByContext.length} input lengths. We replayed each recording with four cache settings, giving ${study.runCount} simulator runs.`,
        `Fetching data ahead of time used fewer clock ticks in ${wins} of ${samples.length} recordings. Keeping Berti’s requests within one memory page changed its cross-page requests from ${number.format(totalCrossings("baseline"))} to ${number.format(totalCrossings("page-blocked"))}. ` +
            (withinRange ? "The results are consistent with the two page settings being equally fast overall."
                : `The same-page setting was ${crossing.geomean_speedup > 1 ? "faster" : "slower"} overall in these recordings.`),
        `Doubling the last-level cache from 3 to 6 MiB gave ${cacheSpeed} of the standard setup’s speed overall. A miss means the CPU asked that cache for data it didn’t have. Average misses per 1,000 instructions were ${lengths}.`,
        "We also counted requests for model weights and for information saved from earlier tokens, compared our traces with public AI workloads, and estimated how much calculation was done per byte moved from memory. These findings cover the recorded slices of one model on one simulated CPU."
    ];
}

function renderGuide(sample) {
    const base = sample.runs.baseline;
    const variant = modes[activeMode].variant;
    const other = sample.runs[variant];
    const crossing = activeMode === "crossing";
    const setting = crossing ? "Keeping Berti on the same page" : "Turning prefetching off";
    const change = other.cycles - base.cycles;
    const timing = change === 0 ? `${setting} took the same number of ticks.`
        : `${setting} took ${number.format(Math.abs(change))} ${change > 0 ? "more" : "fewer"} ticks (${percent.format(Math.abs(change) / base.cycles)} ${change > 0 ? "more" : "fewer"} than standard).`;
    const scope = `Prompt ${sample.prompt} · ${number.format(sample.context)} tokens`;
    let paragraphs;
    switch (activeTopic) {
        case "method":
            paragraphs = [
                `Qwen read ${number.format(sample.context)} tokens (pieces of text) from Prompt ${sample.prompt}. We moved the start of recording past preparation so Intel Pin could capture the CPU doing the model’s calculations for the second generated token. Saving those steps lets us give both settings exactly the same work.`,
                `ChampSim replayed the recording twice for this comparison. In each replay, the first ${number.format(sample.warmup)} instructions warmed up the simulated CPU and its caches. We then counted clock ticks for the next ${number.format(sample.instructions)} instructions.`,
                crossing ? "We kept prefetching on and changed whether Berti could fetch data across a memory-page boundary. Our added counter recorded each cross-page request it actually issued."
                    : "We compared standard prefetching, which tries to bring data close to the CPU before it asks, with switching both data prefetchers off."
            ];
            break;
        case "logs":
            paragraphs = [
                `Read “instructions” first. Both logs show ${number.format(sample.instructions)} steps of work. Then read “cycles”, the simulated clock ticks for those steps. Standard prefetching used ${number.format(base.cycles)} ticks. The “${labels[variant].label}” run used ${number.format(other.cycles)}. “Simulation time” tells you how long the simulator itself ran on the laptop.`,
                `On the Berti line, “candidates” counts possible requests across memory pages, “permitted” counts those the rule allowed, and “issued” counts those actually sent. The issued count is ${number.format(base.crossPageRequests)} for standard and ${number.format(other.crossPageRequests)} for the “${labels[variant].label}” run.`,
                crossing ? "Here Berti is active in both runs. The issued count tells you whether the page rule worked. The cycle count tells you what happened to speed."
                    : "In the off run Berti is disabled, so it sends no requests. The cycle count measures how the CPU performed with both data prefetchers disabled."
            ];
            break;
        case "study":
            paragraphs = studyExplanation();
            break;
        default:
            paragraphs = crossing ? [
                "Each bar counts requests Berti sent to fetch data ahead of time from a different memory page. A page is a block of memory. Our switch keeps Berti active and limits where it can fetch.",
                `With standard prefetching, ${number.format(base.crossPageRequests)} requests crossed a page boundary. With the restriction, ${number.format(other.crossPageRequests)} crossed. The simulated CPU used ${number.format(base.cycles)} ticks with standard prefetching and ${number.format(other.cycles)} with the restriction. ${timing}`
            ] : [
                `Each bar shows how many ticks the simulated CPU needed for the same ${number.format(sample.instructions)} instructions. With data fetched ahead of time, it took ${number.format(base.cycles)} ticks. With prefetching off, it took ${number.format(other.cycles)}.`,
                `${timing} ` + (change === 0 ? "Both settings finished this piece of work equally fast."
                    : `${change > 0 ? "Standard prefetching" : "The setup with prefetching off"} finished this piece of the model’s calculation sooner.`)
            ];
    }
    const wholeStudy = activeTopic === "study";
    byId("guide-text").replaceChildren(element("h3", "", wholeStudy ? "Across all recordings" : scope),
        ...paragraphs.map((paragraph) => element("p", "", paragraph)));
    byId("guide-log-link").hidden = wholeStudy;
    byId("guide-study-link").hidden = !wholeStudy;
    byId("guide-plot-link").hidden = !wholeStudy;
}

function selectedRecording() {
    return data.samples.find((entry) => entry.id === byId("recording").value);
}

function render() {
    const selected = selectedRecording();
    const mode = modes[activeMode];
    const baseline = selected.runs.baseline;
    const comparison = selected.runs[mode.variant];
    const upper = Math.max(baseline[mode.metric], comparison[mode.metric], 1);
    const shares = data.windowShares[selected.context];

    byId("trace-id").textContent = selected.id;
    byId("trace-id").title = "SHA-256 " + selected.sha256;
    byId("warmup").textContent = number.format(selected.warmup);
    byId("instructions").textContent = number.format(selected.instructions);
    byId("trace-fix").hidden = activeMode !== "crossing";
    byId("pilot-share").textContent = percent.format(shares.pilot);
    byId("candidate-share").textContent = percent.format(shares.candidate);
    byId("chart-heading").textContent = mode.title;
    byId("chart-hint").textContent = mode.hint;
    byId("chart-unit").textContent = mode.unit;
    byId("chart").replaceChildren(bar("baseline", baseline[mode.metric], upper), bar(mode.variant, comparison[mode.metric], upper));
    byId("evidence-cards").replaceChildren(evidence("baseline", baseline), evidence(mode.variant, comparison));
    renderGuide(selected);
}

if (!data?.samples?.length || !data.study) {
    byId("data-error").hidden = false;
} else {
    const recording = byId("recording");
    for (const sample of data.samples) {
        const label = number.format(sample.context) + " tokens · Prompt " + sample.prompt;
        recording.add(new Option(label, sample.id));
    }
    recording.addEventListener("change", render);
    const questions = document.querySelectorAll("[data-topic]");
    questions.forEach((question) => question.addEventListener("click", () => {
        activeTopic = question.dataset.topic;
        questions.forEach((item) => item.setAttribute("aria-pressed", String(item === question)));
        renderGuide(selectedRecording());
    }));
    byId("guide-log-link").addEventListener("click", () => {
        byId("evidence-cards").querySelectorAll("details").forEach((details) => { details.open = true; });
        byId("evidence-heading").focus();
    });
    const buttons = document.querySelectorAll("[data-mode]");
    buttons.forEach((button) => button.addEventListener("click", () => {
        activeMode = button.dataset.mode;
        buttons.forEach((candidate) => candidate.setAttribute("aria-pressed", String(candidate === button)));
        render();
    }));
    render();
    byId("demo").hidden = false;
}

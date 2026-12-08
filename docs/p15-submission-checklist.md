# P15 submission checklist and learning log

## Project selection

**Project P15** examines CPU decode cache behavior with a quantized Qwen model, Intel Pin, and ChampSim. The pipeline isolates changes to prefetch and LLC settings while replaying matched instructions. The main risks are instrumenting graph setup instead of token computation, exhausting workspace storage with long traces, and overgeneralizing from a narrow sample. The first two are addressed by the [diagnosis](p15-diagnosis.md) and staged budgets. Faculty approval for team size and the final trace budget is pending.

## Requirement to evidence mapping

| P15 requirement | Repository evidence |
| --- | --- |
| Verified literature, literature table and gap statement | [Literature and notes outline](p15-literature.md) |
| Pinned compiler, simulator commit, trace list and build logs | [Fetch and build guide](../README.md), [build logs](../results/p15/build), [preselected inputs](../results/p15/preselected.csv) |
| Record a decode window, decide where compute starts, sample consistently | [Trace diagnosis and verification](p15-diagnosis.md) and [trace manifest](../results/p15/manifest.csv) |
| Prefetch, page-control and LLC configurations | [Pinned simulator build](../configs/build_p15.sh), [Berti and LLC audit patch](../configs/p15-runtime.patch), and the run-specific configurations under [raw logs](../results/p15/raw) |
| Weight, KV, and other demand results | Runtime tensor maps next to archived traces and [region results](../results/p15/regions.csv) |
| Public baseline and AI/ML comparison | [Public runs](../results/p15/public) and [public comparison table](../results/p15/public-comparison.csv) |
| IPC, LLC MPKI, confidence intervals and roofline | [P15 outputs and regeneration instructions](../README.md) |
| Individual learning log and handwritten notes | Fill this log with actual sessions. Write and scan the notes using the reading outline. |
| Publication record and faculty verification | Verify access to the [GitHub branch](https://github.com/skapiljain/LLM-CacheLab/tree/v1). The license choice and final submission tag are pending. Leave evaluator fields for faculty. |

## Draft CO PO PSO mapping

The project evidence can support the following proposed mapping. Confirm the official course and programme codes before submission.

| Outcome theme | Proposed course evidence | Candidate programme mapping to verify |
| --- | --- | --- |
| Explain the memory hierarchy and prefetch behavior | Define LLC MPKI and show what reaches LLC using matched traces and the raw LLC counters. | Engineering knowledge and problem analysis |
| Evaluate computer architecture with experimental tools | Use a pinned ChampSim build and compare baseline, page-boundary, and capacity controls. | Investigation and modern tool usage |
| Communicate reproducible and ethical engineering evidence | Present a raw-to-plot example, confidence intervals, limitations and the AI-assistance disclosure. | Communication, ethics and self-directed learning |
| Programme-specific outcome | Explain how the CPU model, trace format and simulation connect to the programme's systems competencies. | Official PSO code and mapping strength pending confirmation |

## Individual learning log

The hours in the second column are planning allocations from the brief. Actual dates, activities, times and signatures remain for the student to enter. Simulation wall-clock time is separate from study time.

| Work component | Planned hours | Date | Activity actually performed | Start and end | Actual hours | Evidence or reflection | Signature |
| --- | ---: | --- | --- | --- | --- | --- | --- |
| Planning and selection | 2 | — | — | — | — | — | — |
| Tool setup and baseline | 5 | — | — | — | — | — | — |
| Papers and gap statement | 4 | — | — | — | — | — | — |
| Experiment work | 7 | — | — | — | — | — | — |
| Analysis and statistics | 2 | — | — | — | — | — | — |
| Report, repository and slides | 3 | — | — | — | — | — | — |
| Verification and submission | 1 | — | — | — | — | — | — |
| Total | 24 | | | | — | | |

## Student completion checklist

- [ ] Confirm individual work or the approved pair and record the agreed scope and credit.
- [ ] Add name, USN, required institutional front page and contents.
- [ ] Complete three handwritten pages of notes and one own-words gap page.
- [ ] Fill and sign the learning log using actual study sessions totaling 24 hours.
- [ ] Verify the course and programme outcome codes with the instructor.
- [ ] Verify one plot against raw data during the viva rehearsal.
- [ ] Confirm the license and verified submission tag.
- [ ] Assemble the final searchable PDF with handwritten scans, slide handout and blank faculty-verification fields.

Faculty verification, signature, remarks and marks: ________________________

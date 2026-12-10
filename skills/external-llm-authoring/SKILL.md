---
name: external-llm-authoring
description: Use SubQ plus Gemini as controlled external draft writers inside the generate flow. Compile writer-safe qgen context, draft and repair bilingual content.yaml, and hand the result back to the ordinary gates, critics, visual checks and flagged publish pipeline.
---

# External-LLM authoring inside generate

Use this only **after** generate steps 1–3b are complete ([T-QG-27](../../docs/traps/authoring.md#t-qg-27) is the trust-boundary case): the lesson is resolved from the corpus, coverage/dedup judgment is done, creative signals are collected, and the plan has passed both plan-stage critics. The external models draft; they do not replace the lead, the plan critics, the batch critics, the gates, or human review.

## Trust boundary

- Run only if the resolved `EXTERNAL_LLMS=Yes` and both plan critics approved the selected questions. The default is No: skip SubQ and Gemini and author locally. If the writer-safe grade/card context cannot be built for the requested scope, stop the external path; never substitute a grade for an exam.

- Never publish raw SubQ or Gemini output. `tools/llm-author.py` writes an untrusted `content.yaml` draft; the normal `run-gates.py build`, batch critics, visual checks, `ship`, SQL proofs and embeddings refresh still decide whether anything is publishable.
- Never inject a full lesson file. The writer receives only `scope-cards.py brief ... --writer`, selected writer-safe `scope-cards.py lesson ... --section ...` output, approved plan/signals, dedup constraints, notes and qgen rule excerpts.
- Never put real question/corpus/UUID content in this public repository. Live context artifacts stay in `wt/`; committed tests use synthetic fixtures.
- `SUBQ_API_KEY` and `OPENROUTER_API_KEY` are inherited environment secrets only. Never write them to `content.yaml`, run artifacts committed to git, logs, or the admin env file. `qgen-setup.py --external-llm` checks presence by name only.
- Diagram output is advisory metadata. A true positive is still routed through `assess-spatial-imagination`, `read-figure-claim-set`, `figure-templates`/`draw-and-verify-question-vdd`, and visual checks before it becomes a figure.

## Command sequence

From the plugin root, with `VIBHAGA_CORPUS` pointing at the corpus checkout, resolve the live lesson id with `python3 tools/playground-publish.py lessons --grade <g> --subject Mathematics` (never guess it), extract the critic-approved plan lines into `plan-approved.md`, and compress dedup evidence into task-chain constraints — do not hand the external writer a sheet of existing stems. Then:

```sh
python3 tools/qgen-setup.py --external-llm
python3 tools/llm-context.py \
  --run /absolute/path/to/wt/<topic>/actor \
  --grade <g> --card L01=<NN> --lesson-id <live-lesson-uuid> \
  --count <N> --difficulty-mix easy=<a>,medium=<b>,hard=<c> \
  --question-description-length <small|medium|large> \
  --sections <N.M,N.M> \
  --plan /absolute/path/to/wt/<topic>/actor/plan-approved.md \
  --signals /absolute/path/to/wt/<topic>/actor/signals.md \
  --dedup /absolute/path/to/wt/<topic>/actor/dedup-constraints.md \
  --notes /absolute/path/to/lesson-short-note.md

python3 tools/llm-author.py \
  --run /absolute/path/to/wt/<topic>/actor \
  --grade <g> --lesson-id <live-lesson-uuid> \
  --count <N> --difficulty-mix easy=<a>,medium=<b>,hard=<c> \
  --external-llms yes --question-description-length <small|medium|large> \
  --batch-difficulty <easy|medium|hard>
```

`llm-context.py` writes `llm-context.md` and `llm-context-manifest.json`. The compiler keeps the selected lesson headings but does not forward lesson bodies or `grounds:` evidence. Supply original, teaching-only summaries for the selected sections via `--notes`; do not paste corpus examples, exercises or activities. Read the manifest before calling the author: check byte size, section list, input files and SHA. `--count` and `--difficulty-mix` must be the exact approved plan split, not a convenience default. If the bundle is missing the approved plan, signals, or dedup constraints, stop; do not draft.

`llm-author.py` writes:

- `llm-generation.json`, `llm-generation-attempt-<n>-validation.log` and `llm-generation-validation.log` — internal English draft and deterministic formation verdicts;
- `llm-diagram-candidates.json` — advisory diagram decisions;
- `llm-initial-sinhala.json` — initial SubQ translation;
- `llm-gemini-audit.md` / `.json` — the linguistic critic table and upstream warnings;
- `llm-term-gate.log` — corpus terminology feedback;
- `llm-final-bilingual.json` — internal merged draft;
- `content.yaml` plus `llm-staged-smoke.log` — the handoff artifact and its structural build-staged smoke verdict;
- `llm-usage.json` — token/cost accounting; summarise with `python3 tools/llm-usage.py /absolute/path/to/run`.

Internal metadata (`imperative_alignment`, `task_chain`, `self_audit`, diagram reasoning) stays in the internal JSON artifacts. It is not valid `content.yaml` content.

## Retry and stop rules

1. Generation validation feedback is passed verbatim to SubQ for a fresh draft. After `--max-generation-attempts` (default 2), stop and inspect the failures as the lead.
2. If Gemini emits `english_stem_warnings`, do **not** accept its corrected Sinhala. The tool automatically regenerates English and Sinhala with those warnings as feedback (default one round); if warnings persist it exits 3 for lead inspection.
3. If `llm-term-gate.log` remains failing after Gemini repair passes, stop and inspect manually; do not hide the failure with broad deterministic rewriting.
4. If a Gemini linguistic edit changes mathematics, units, or part dependencies, reject the batch and rerun. The tools preserve math by contract, but contract is not proof.
5. Cost control: compile one context bundle per batch, use `--reuse-generation`, `--reuse-translation` and `--reuse-audit` when iterating only on tooling, and never make repeated live calls just to satisfy avoidable mechanical feedback. Generation defaults to `--subq-reasoning high`; use `max` only when a batch materially needs deeper reasoning, because reasoning tokens dominate cost.

## After `content.yaml`

Return to generate step 5 exactly as for hand-authored content. In particular:

- run `run-gates.py build` with the requested medium, grade, lesson card and rubric;
- inspect every warning that is material, not only exits;
- create no figure unless the ordinary figure workflow approves one;
- publish only through the normal playground `ship` path;
- run independent content, diagram and terminology-gloss critics after publish;
- record token usage and LLM provenance in the logbook line;
- every row remains flagged until a human clicks Go live.

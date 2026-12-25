---
name: external-llm-authoring
description: Use Gemini as a controlled external draft writer inside the generate flow. Compile writer-safe qgen context, draft bilingual content.yaml, and hand the result back to the ordinary gates, critics, visual checks and flagged publish pipeline.
---

# External-LLM authoring inside generate

For the pre-approval candidate pool, follow [generate's plan step](../generate/SKILL.md#creative-signals-and-plan).
Use the bilingual drafting commands below only **after** generate steps 1–3b passed
([T-QG-27](../../docs/traps/authoring.md#t-qg-27)). Gemini drafts; it does not replace the lead,
independent critics, gates, or human review.

## Trust boundary

- Run only for a single-lesson grade run if the resolved `EXTERNAL_LLMS=Yes` and both plan critics approved the selected questions. The default is No: draft locally. For multi-lesson runs, author by hand and use the [existing workflow fallback](../generate/devin-runtime.md) for plan and batch review. If the writer-safe grade/card context cannot be built for the requested scope, stop the external path; never substitute a grade for an exam.

- Never publish raw Gemini output. `tools/llm-author.py` writes an untrusted `content.yaml` draft; the normal `run-gates.py build`, batch critics, visual checks, `ship`, SQL proofs and embeddings refresh still decide whether anything is publishable.
- Never inject a full lesson file. The writer receives only `scope-cards.py brief ... --writer`, selected writer-safe `scope-cards.py lesson ... --section ...` output, approved plan/signals, dedup constraints, notes and qgen rule excerpts.
- Never put real question/corpus/UUID content in this public repository. Live context artifacts stay in `wt/`; committed tests use synthetic fixtures.
- `OPENROUTER_API_KEY` is an inherited environment secret only. Never write it to `content.yaml`, run artifacts committed to git, logs, or the admin env file. `qgen-setup.py --external-llm` checks presence by name only.
- Compare every explicit diagram decision with the approved plan by signal ID and assess the written stem and parts against the grade's spatial benchmark. For required figures, retain `requires_figure: true` on each marked question or part in `content.yaml`. Attach the VDD there or on an ancestor that the student can see; sibling and answer figures do not count. Follow `figure-templates`/`draw-and-verify-question-vdd`, claim-set verification, visual-check and the independent diagram critic in the ordinary generate flow.

## Command sequence

From the plugin root, with `VIBHAGA_CORPUS` pointing at the corpus checkout, resolve the live lesson id with `python3 tools/playground-publish.py lessons --grade <g> --subject Mathematics` (never guess it), extract the critic-approved plan lines into `plan-approved.md`, and compress dedup evidence into task-chain constraints — do not hand the external writer a sheet of existing stems. The N approved lines must have N distinct signal IDs across all bands; only reserves may reuse a signal. Stop before drafting if the approved set cannot meet both this rule and the band mix. Then:

```sh
python3 tools/qgen-setup.py --external-llm
python3 tools/llm-context.py \
  --run /absolute/path/to/wt/<topic>/actor \
  --grade <g> --card <key>=<NN> --lesson-id <live-lesson-uuid> \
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

`llm-context.py` writes `llm-context.md` and `llm-context-manifest.json`. The compiler keeps the selected lesson headings but does not forward lesson bodies or `grounds:` evidence. Supply original, teaching-only summaries for the selected sections via `--notes`; do not paste corpus examples, exercises or activities. For a lesson whose sections have no numbers, leave out `--sections` to take them all, or repeat `--sections "<whole heading>"`. Read the manifest before calling the author: check byte size, section list, input files and SHA. `--count` and `--difficulty-mix` must be the exact approved plan split, not a convenience default. If the bundle is missing the approved plan, signals, or dedup constraints, stop; do not draft.

`llm-author.py` writes:

- `llm-generation.json`, `llm-generation-attempt-<n>-validation.log` and `llm-generation-validation.log` — internal English draft and deterministic formation verdicts;
- `llm-diagram-candidates.json` — explicit per-question diagram decisions and reasons, keyed by question number and signal;
- `llm-initial-sinhala.json` — Gemini's Sinhala draft;
- `llm-term-gate.log` — corpus terminology feedback;
- `llm-final-bilingual.json` — internal merged draft;
- `content.yaml` plus `llm-staged-smoke.log` — the handoff artifact and either its structural smoke verdict or the list of required figures pending authoring;
- `llm-usage.json` — cumulative author token/cost accounting. Run `python3 tools/llm-usage.py wt/<topic>`
  against the common parent of the actor and critic directories to include plan, author and critic calls.

Internal metadata (`imperative_alignment`, `task_chain`, `self_audit`, diagram reasoning) stays in the internal JSON artifacts. It is not valid `content.yaml` content.

## Retry and stop rules

1. Gemini drafts English and then Sinhala in separate calls. Formation feedback allows one English retry
   by default; inspect failures instead of automatically regenerating a full bilingual batch.
2. Fix terminology, bilingual content or staged smoke failures locally before continuing. Reject any
   changed mathematics, units or part dependencies. The combined independent batch critic supplies the
   Sinhala fluency and technical-gloss judgment; do not buy a separate authoring audit.
3. Use `--reuse-generation` and `--reuse-translation` only when iterating on tooling, never for new approved plans.

## After `content.yaml`

Return to generate step 5 exactly as for hand-authored content. In particular:

- run `run-gates.py build` with the requested medium, grade, lesson card and rubric; it runs `check-si-terms` and `precritic-lint` before the combined batch critic;
- inspect every warning that is material, not only exits;
- create no figure unless the ordinary figure workflow approves one;
- publish only through the normal playground `ship` path;
- run one independent combined content/gloss critic after publish and the usual diagram critic only if figures exist;
- record token usage and LLM provenance in the logbook line;
- every row remains flagged until a human clicks Go live.

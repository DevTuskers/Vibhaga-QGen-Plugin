---
name: generate
description: Generate new maths practice questions for a lesson, topic or grade, fill the least-covered lessons, or run or resume an Agent Question Playground batch. Publishes flagged for human review. Not for onboarding questions from an existing paper.
argument-hint: "[grade] [lesson number or name] [how many questions]"
---

# Generate questions from a lesson — the orchestrator

## Quick run (lean, ~10 questions)

This run is self-contained: read **this section and AGENTS.md**; use its linked rules and steps as needed.
Open an S4–S8 skill only when a step needs a rule you do not know (a figure or a failing gate).
`T=tools/playground-publish.py`, `A=wt/<topic>/actor`. Devin cloud: follow the [Devin runtime](devin-runtime.md).
No figures unless a question needs one. Never re-read a skill or corpus file already read; allow one
`build` + one `ship` per fix round.

**Multi-lesson runs:** Sketch and author by hand, even when `EXTERNAL_LLMS=Yes`. Use the
[existing workflow fallback](devin-runtime.md) for both plan and batch review instead of the
combined API calls below. This applies whether the lessons were supplied or selected by coverage.

1. Resolve [run inputs](#run-inputs) before setup; stop and ask if grade/exam is missing. Bind
   `OPENROUTER_API_KEY` for the lean critic path. Run `python3 tools/qgen-setup.py` (add
   `--external-llm` for the API path) → `export VIBHAGA_ADMIN_ENV=/dev/shm/qgen-admin.env`
   (prints names only).
2. Follow [coverage and lesson selection](#coverage-and-lesson-selection). For each chosen lesson,
   the writer reads `python3 tools/scope-cards.py brief <NN> --grade <g> --writer` and only the sections it plans
   to use via `python3 tools/scope-cards.py lesson <NN> --grade <g> --section <N.M>` (for a section the brief
   lists as `—`, pass its whole heading instead of a number). The writer never opens a lesson
   file directly and never reads card `worked_examples`, `exercises` or `activities`. Apply the [Room left and stop
   rule](#room-left-and-stop-rule).
2a. **Task map** — [see which ways of asking are still free](#task-map-signals-and-plan), then choose tasks before stories.
2b. **Sparks** — [gather signals only for the lines that will use one](#task-map-signals-and-plan).
3. Sketch and filter a reserve pool using the [plan commands](#task-map-signals-and-plan).
   For a single-lesson grade run with `EXTERNAL_LLMS=Yes`, Gemini drafts about 2.5×N signal-anchored candidates.
   Otherwise sketch locally.
3b. Run [one combined plan and accessibility round](#plan-stage-critics). Select N lines OK under both
   that meet the requested lesson/band mix. For external drafting, the N selected lines must have
   distinct signal IDs; reserves may reuse them. If short, report it before authoring or creating a session.
4. Write `$A/content.yaml` (bilingual, readable layout, required `difficulty: easy|medium|hard` from the resolved input; `check:` on every leaf). Follow the [description profile](../creative-signals/SKILL.md#8-question-description-length); build blocks repeated stems and warns on length.
   **External drafting:** use [Gemini drafting](../external-llm-authoring/SKILL.md) after plan approval
   only for a single-lesson grade run with `EXTERNAL_LLMS=Yes`. Otherwise author locally. External
   drafting does not bypass the critics or any gates.
   Write the English stem first, then write `stem_si` in the lesson's natural textbook Sinhala, not word for word.
   Follow [Writing natural Sinhala](../author-question-text/SKILL.md#writing-natural-sinhala) in every `*_si` field:
   look up each maths term for the grade in [the dictionary](../../terms/si-maths-terms.yaml) and put the English
   term in brackets immediately after any translated technical, scientific, engineering, infrastructure, apparatus,
   industrial, or IT term (e.g. `අංශු ත්වරක වළලු (particle accelerator ring sectors)`, `ද්විධ්‍රැව චුම්භක (dipole magnets)`,
   `භූගත නළ මාර්ග (underground conduits)`). In Sinhala, English technical terms are widely used and understood by students;
   pure or coined Sinhala translations alone make questions confusing and hard to decode. Include English glosses
   naturally and proactively across stems, parts, and approaches. Use short sentences,
   one idea each. Add meaningful scenario details for depth, not longer sentences or padding.
   **Assess Cognitive Decoding & Spatial Imagery (CDS Index)** via [`assess-spatial-imagination`](../assess-spatial-imagination/SKILL.md):
   decide for each question at plan time and again against the written stem and parts. Provide a prompt VDD
   for needed visual givens or spatial scaffolding (including geometry, constructions, graphs and angle or shape
   relations); simplify the text when that removes the spatial load without losing any givens. A student drawing
   the answer is not a reason to omit the visual givens. Record why each text-only question is clear at its grade.
   For Gemini drafts, reconcile `llm-diagram-candidates.json` with the approved plans by signal ID; never drop
   a planned figure silently. Attach each required prompt figure before build, then inspect the visual-check
   renders in step 5 and run the independent diagram critic in step 7.
5. `python3 tools/run-gates.py build $A --medium <medium> --grade <g> --card <key>=<NN> --question-description-length <small|medium|large>`
   → exit 0. Rubric defaults from content difficulty (easy→easy, medium→medium, hard→medium-hard); a mixed batch (`difficulty: medium` + per-question `difficulty: hard`) defaults to `--rubric by-band`, which checks each question against its own band (Hard: R only as (a), last leaf H); `--rubric` overrides. Build also runs warning-only `si-style.py` followed by blocking `unit-notation.py`; a figureless run skips figure stages.
6. `session create --lesson-numbers <NN[,NN…]> --qcount <N> --scope "grade=<g>,subject=Mathematics,medium=<medium>" --lessons <ids> --difficulty <content band>
   --ledger $A/ledger.json` → the tool composes `G<g> · L<NN>+… · <Band> · <N>Q · <DD/MM/YY HH:mm>`.
   `--lesson-numbers` takes the site number that `lessons` prints as `L<NN>`, not the scope card's `NN`.
   For an exam scope use `--scope "exam=ol,subject=Mathematics,medium=<medium>"`; the composed name starts `O/L`
   (or `A/L` for `exam=al`) — e.g. `O/L · L12+L23+L26+L31 · Medium · 10Q · 06/12/26 15:05`. Use `--name` only
   for a full manual string. Then `run-gates.py ship …` (takes ~5 min for 10 questions; run in the background, not
   under a short timeout) → `sql-proof.py q2 <sid> --expected <N> --staged $A/staged.json --ids-file $A/ids.json` (`q2: ok`, `q2b: ok`, `q2c: ok`) → record signal consumption (step 11 below) →
   `embeddings-refresh --grade <g> --subject Mathematics`.
7. Run the [batch self-check and one combined content/gloss round](#batch-critique-and-fixes).
   Run a separate diagram critic only when figures exist. Apply MINORs without another API round.
8. Coverage after, logbook line, report in plain English.

### Run inputs

Resolve these from the user's request before choosing scope or drafting. Match enum
values case-insensitively; ask for clarification instead of silently defaulting an invalid value.

| Input | Resolution |
|---|---|
| `GRADE / EXAM` | Required, no default. Accept exactly one grade (6–11) or exam (O/L or A/L). If neither is supplied, stop and ask for the grade or exam; if both are supplied, ask which scope to use. Existing corpus/card refusals still apply. |
| `LESSON_NO` | Use the supplied lesson number(s). A number is the scope card's `NN`, not the position on the site: the live `sort_order` can differ (Grade 6 from 2027), so match card `title_en` to lesson name. If a supplied number means different lessons in the two orders, ask by name. Otherwise use [coverage](#coverage-and-lesson-selection) and choose in-scope lessons with room left and a suitable card. |
| `QUESTION_DESCRIPTION_LENGTH` | Small (default), Medium or Large. Controls stem length and wording only, in both languages. |
| `DIFFICULTY` | Easy (default), Medium or Hard. Drives planning, mathematical R/M/H checks, `content.yaml` and the session's difficulty tag independently of the stem profile. |
| `EXTERNAL_LLMS` | Yes or No (default); also recognize `EXTERNA_LLMS`. No bypasses external drafting; Yes permits Gemini candidate sketches after signals in a single-lesson grade run, and bilingual drafting only after normal plan approval. |

After lesson selection, record all five resolved values in a **Resolved inputs** table in
`$A/RUN.md` (columns: input, resolved value, source — supplied/defaulted). Copy only that table
to `$A/run-inputs.md` for critics. Do not add author notes, rationale, results or hints to this file.

Authoring lessons from earlier runs (see [T143–T154](../../docs/TRAPS.md)):
- Sinhala key terms come from the lesson (T143); a stem must not give away what a part asks (T144).
- Vary part patterns (T145); `check:` must compute from the question (T146).
- Keep names outside maths spans (T147); shared maths-only Sinhala is stored once (T148).
- Keep yes/no answers in their own paragraph (T149); units after numbers are English symbols in both languages
  (T150): `$4$ cm`, never a Sinhala unit word or abbreviation.
- Keep Sinhala words outside maths spans (T151); provide medium-appropriate figure descriptions that do not give answers (T152).
- Count available figure cells before asking for more (T153).

Optional generation history: [docs/MIGRATION.md](../../docs/migration/archive/history.md#generate-skill-history-2026-10-21). Cross-cutting traps:
[`docs/TRAPS.md`](../../docs/TRAPS.md).

> **Decision:** [`0018`](https://github.com/DevTuskers/Vibhaga-Docs/blob/main/decisions/0018-agent-question-generation-playground.md) (paperless playground), on top of
> [`0008`](https://github.com/DevTuskers/Vibhaga-Docs/blob/main/decisions/0008-agent-driven-question-onboarding.md) PD-3, [`0009`](https://github.com/DevTuskers/Vibhaga-Docs/blob/main/decisions/0009-review-flag-write-controls.md),
> [`0013`](https://github.com/DevTuskers/Vibhaga-Docs/blob/main/decisions/0013-student-surface-carries-no-review-status.md) and
> [`0014`](https://github.com/DevTuskers/Vibhaga-Docs/blob/main/decisions/0014-agent-bulk-writes-use-the-admin-api.md). The contract is
> `Vibhaga-API/api/openapi.admin.yaml` § `/v1/admin/playground/*`. If this file and the contract disagree, **the contract
> wins**. Fix this file in the same PR.
>
> ⭐ **The flagged-only truth, said once:** every playground publish writes `needs_human_review = true`, whoever authored
> it, agent or human admin (0018 PD-3 / OD-2). A published playground question is **not served to students** until a human
> clicks **Go live** on the Admin `/generate` page. Nothing in this skill, and nothing the tools can do, lowers that
> flag.

**Tools:** use the existing commands; never fork them. Each authoring step links to its rule skill.

---

## 0. Non-negotiables (read first)

1. **The lesson comes from your own checkout of `Vibhaga-Maths-Corpus`, never from the API.** There is no lesson-content
   endpoint (0018 PD-4), and there must not be one. Resolve the checkout via `VIBHAGA_CORPUS` or the sibling
   `../Vibhaga-Maths-Corpus` of this plugin. Read `maths/grade-NN/README.md` first: only lessons it lists as published
   are sources. **No published README for the grade → REFUSE; do not guess the lesson list. A lesson also needs a scope
   card** in `maths/grade-NN/scope-cards/` ([`scope-cards`](../scope-cards/SKILL.md)) — **a grade or lesson with no
   scope cards is refused.** Never hand-edit the corpus.
2. **Every question stays inside the lesson, the grade and the syllabus** — nothing on the card's `not_taught`, no
   later-grade notation. Two or more lessons tagged ⇒ each is used by at least one part's solution (AGENTS rule 3).
   Tag with the `lesson_id` from the live taxonomy (`lessons` subcommand), never a guessed uuid.
3. **Dedup before you author, against everything.** Apply [Copy check](#copy-check). `questions list --lesson-id <id>
   --all` returns every tagged row, including drafts, flagged, papered or paperless (0018 PD-4). `similar` also
   searches untagged rows and other lessons. Run it before authoring and critic Q4e after publish; scores only rank,
   so the verdict is yours and the critic's. Plans start from free squares on the [task map](../task-map/SKILL.md)
   (§2 step 2a), which makes a collision rarer; the dedup check still runs on every line.
4. **Every staged question carries `ingestion_metadata.needs_human_review: true`, and no `exam` key.** `build-staged`
   writes the flag; `playground-publish` refuses both before a save (0014 PD-1 guard-rail 4; 0018 PD-6).
5. **Record ids before they matter (T9).** The session id goes into the ledger the moment `session create` returns; the
   publish set is written to the ledger before the first publish request (the tool does it). There is no delete for an
   agent: Admin's "Delete permanently" is an owner act. An unrecorded id is recoverable only by `source_batch_id`.
6. **Prove rows by direct SQL, never only through the API.** Hyperdrive's query cache can be ~75 s stale (**T5**).
7. **No tool lowers a flag.** `clear-review` and `unflag-review` refuse by design: sign-off is a human act in the headed
   UI (0014 PD-2, 0009). `unpublish` sets the row back to `draft`. It deletes nothing.
8. **An archived session is read-only.** Every write gets `409 batch_archived` except the re-open
   (`PATCH {status: "active"}`), which the tool does not offer. Re-open on Admin `/generate`, or create a new session.
9. **The critic gets paths, never hints, never actor files (T25).** Keep every actor artefact where the critic is not
   pointed (§2 layout).
10. **Production runs never repair tools.** On tool friction mid-run (a refusal you route around, a flag that is
    missing, a gate that skipped), write ONE line to `wt/<topic>/FRICTION.md` — `symptom · workaround · suspected
    fix` — and continue with the workaround. Tool fixes land in a separate tooling session and their own PR.
11. **A lesson with a kit uses [`question-kit`](../question-kit/SKILL.md)** (Docs decision 0057). This skill is for lessons
    without one and for work that numbers cannot vary: one question at a time, no reusable patterns. The plugin does not
    read or write the old family/`blueprint_id` columns.
## 1. Stable facts — and how to re-verify them

| Fact | Where to re-verify |
|---|---|
| A "session" (API) is a `question_batches` row (DB). Its staged doc is R2 `playground/<id>/questions.json`. Published rows carry `source_batch_id = <id>` and `source_paper_id IS NULL`. | plan §Schema; `Vibhaga-DB/src/vibhaga_db/models.py` `QuestionBatch` |
| Session create: the schema requires only `name` and `medium`. The server also enforces `grade` XOR `exam`, a catalogued `subject` for the scope, and that every `lesson_id` exists in scope. `lesson_ids` is intent only (OD-4). The tool requires at least one lesson. | `openapi.admin.yaml` `PlaygroundSessionMeta` + POST description |
| `PUT …/questions` is a whole-doc replace. A save may **raise** the flag but never lower it. A client `exam` is stripped. | `openapi.admin.yaml` PUT description; `Vibhaga-API/api/src/shared/staged-question.ts` |
| `validate` errors: shape, duplicate `question_number`/ids, `is_multipart` agreement, the 2-level cap, invalid VDD, refused paints, a missing `a11y.title`, nonexistent or out-of-scope lessons. A missing `a11y.description` is only a **warning**. | `openapi.admin.yaml` `/playground/validate`, `ValidateReport` |
| Publish forces the flag on every row and re-validates the chosen questions (`400 validation_failed`). `dry_run` returns `signatures_at_risk`. Omitting `question_ids` publishes **all**, so the tool always sends them. | `openapi.admin.yaml` `/sessions/{id}/publish` |
| `questions list` returns summaries: `stem_excerpt` is the first 240 characters of `question_text`. | `openapi.admin.yaml` `PlaygroundQuestionSummary` |
| `build-staged` ids are uuid5 of `id_seed` + `n` + the label path. Renumbering or relabelling after a publish mints NEW rows and orphans the published ones (no rename). | `tools/build-staged.py` docstring |

## 2. The flow

### Who does what

| Step | Owner | Why |
|---|---|---|
| 1 scope statement · 2 dedup judgment · 3 plan | **lead** | judgment: what the lesson teaches, what counts as a copy |
| 3b plan copy check · rural-accessibility check | **combined API critic** | independent judgment on paths only; the critic is not told what you doubt |
| 4 `content.yaml` — stems, parts, answers, figure specs (which template, which stem numbers) | **lead** | the content *is* the product; external LLMs may draft only inside [`external-llm-authoring`](../external-llm-authoring/SKILL.md), after plan approval, and their output remains unreviewed until the lead and normal critics/gates accept it |
| 5–6 `run-gates.py build` · 7 session create · 8–11 `run-gates.py ship` · 12 pre-critic lint FAILs | mechanical (delegable: give exact commands and the run dir; ask for exit codes + the quoted lines) | each is one command whose exit code is the verdict |
| 6b the contact sheet look | **lead** | gates authoring; independent rendered-pixel judgment belongs to the diagram critic |
| 13 diagram critique (batches with figures) | **qgen-diagram-critic** | independent description-match and mathematical-tidiness judgment from PNGs, not metrics alone |
| 13 content and Sinhala technical gloss | **combined API critic** | one call per chunk of up to 12 questions from published SQL rows using both independent profiles |
| 13 critic spawn, finding triage, R/M/H comparison · 14 fix decisions · 15 logbook line | **lead** | independence and judgment; the critic is not told what you doubt |

### Run layout (set once)

```
wt/<topic>/actor/     content.yaml · figures/ · specs/ · staged.json · ids.json · ledger.json · notes.md · RUN.md
wt/<topic>/vc/        visual-check mode-1 output (report.json + PNGs) — the critic IS pointed here
wt/<topic>/vc-session/ visual-check mode-2 output
wt/<topic>/critic/    critic reports r1.md, r2.md … and its rows/ — never the actor dir
```

Run every command from the plugin root. `T=tools/playground-publish.py`, `A=wt/<topic>/actor` (absolute paths in
practice). ⚠️ **Running the plugin from a worktree** (`wt/qgen-plugin-*`) breaks the sibling resolution: export
`VIBHAGA_ADMIN`, `VIBHAGA_WEB` and `VIBHAGA_CORPUS` to the real checkouts, and `VIBHAGA_ADMIN_ENV` to
`Vibhaga-Admin/.env.local` — markdown-gate, vdd-check and visual-check otherwise SKIP or fail to start, and pass the
same two checkout paths in the critic's spawn prompt.

### The steps

1. **Read the writer-safe scope card and selected lesson sections** using Quick run step 2. The brief prints
   sections, vocabulary, the `phrases` term bank, `figure_kinds` and curated scope while withholding worked
   examples, exercises and activities. The lesson-section command drops frontmatter and withholds every
   worked-example, exercise and activity span. The card's
   `sections` + `summary` + `vocabulary` + `not_taught` say what is and is not taught; `phrases` is the mined
   lesson-language bank (emphasis terms, section-title words and recurring words); `figure_kinds` are reusable
   figure *kinds*; `difficulty_hooks` anchor R/M/H. Write the scope statement into `notes.md`.
   - **O/L:** composed from the G10 + G11 *scope cards* via Vibhaga-Docs `lessons/ol/mathematics.md`, tagged with O/L
     lesson ids (owner ruling 2026-09-29). **Refused until BOTH card sets exist** (plan OD-3). Never copy a card into
     this public repo.

### Coverage and lesson selection

2. **Coverage, taxonomy and what exists.** First the snapshot: `python3 $T coverage --grade <g> --subject Mathematics
   --pairs --out $A/coverage-before.json` (read-only; every taxonomy lesson listed, thinnest first, `None` = 0 rows,
   `Thin` = 1..`--thin` (default 2); `flagged` = still awaiting review, hidden from students; `pairs` = two-lesson
   cells the lesson sits in). Add `--status all` and `--needs-human-review false` runs when the student-visible picture
   matters — the default `published` view counts flagged rows too. If the default view says `None 0 · Thin 0` but the
   ask wants None/Thin lessons, re-run with `--thin <lowest count present>` (e.g. `--thin 3`) and say in the logbook
   line which threshold picked the lessons. For exam coverage use `--exam ol|al` in place of `--grade`.
   **When the ask names a grade or exam but no lesson, the
   coverage picks:** the lessons the request needs (default 2–3), preferring `None`/`Thin` with room left and a
   strong scope card; skip a lesson whose card cannot carry the batch and say why in `notes.md`. Apply
   [Room left and stop rule](#room-left-and-stop-rule). A deliberate two-lesson
   question may fill a missing natural pair cell (both lessons used in
   the working — AGENTS rule 3); the API lists only the cells that exist, so a missing one is your judgment, named in
   the plan line. Coverage reads the API (Hyperdrive, ~75 s stale — T5): it chooses lessons; it never proves rows.
   `python3 $T lessons --grade 6 --subject Mathematics` → the `lesson_id`.

### Task map, signals and plan

2a. **Task map, before any story** — [`task-map`](../task-map/SKILL.md). Build the sheet, have the independent
   [`qgen-task-mapper`](../../agents/qgen-task-mapper.md) label it, and render `$A/task-map.md`. The writer reads
   only that grid. Choose a free skill × move square for each planned line, then its spark.
2b. **Signals, for the lines whose spark is `signal`** — [`creative-signals`](../creative-signals/SKILL.md). Skip this
   step when no line uses one. With `EXTERNAL_LLMS=Yes`, every candidate still needs a signal. Below, N counts
   only the signal lines. For a grade lesson, first run `python3 tools/signal-bank.py draw --grade <g> --lesson <NN> --limit <ceil(1.6N)>`.
   Drawn signals are pre-verified for source, not for this lesson: apply all five §3 filters to the
   current card and re-check the source fact for staleness on any row marked `reused`. Web-search only
   for the shortfall toward ≈1.6×N, including gaps in creative-signals §1's category and Sri Lankan mix.
   Write and bank `$A/signals.md` (creative-signals §5). For a multi-lesson grade run, draw and bank
   per lesson within the same batch budget, keeping each signal under the lesson it fits; use
   lesson-specific copies for the bank calls and one combined `signals.md` for planning. Exam runs
   have no numeric grade scope for the bank; collect by web search.
3. **Plan — one line per candidate** in `notes.md`, before any authoring, each with a skill, move and spark from the task map.
   Record the target lesson coverage and band split. Tag every candidate with its lessons and difficulty band:
   `Q<n> · lessons: <keys> · band: <easy | medium | hard> · <skill> × <move> · <R/M/H per part> · spark: <signal: S<k> | everyday | puzzle | mistake | pure | link: <lesson>> · students: <why it is interesting> · teachers: <what it adds> · closest: <question_id> (<score>) — differs because <task, not numbers> · figure: <template | hand-draw | none>`
   With `EXTERNAL_LLMS=Yes` for a single-lesson grade run, draft the unreviewed pool with one automatic re-ask if grounding or diversity fails:
   `python3 tools/llm-plan.py --run "$A" --grade <g> --card <key>=<NN> --difficulty-mix easy=<a>,medium=<b>,hard=<c> --external-llms yes`.
   The tool uses only kept signals, resolved inputs and the writer-safe brief. It rounds up per
   band; ten Medium gives 25 candidates. For handheld authoring, sketch N
   primaries plus reserves yourself. In either case compare the abstract chains within the pool and
   remove obvious repeats before critique.
   Record `figure_reason` per candidate against the grade benchmark and name the exact builder when a figure
   is needed (see the [lesson routing index](../figure-templates/catalogue.md#lesson-routing)).
   Use `finish()` only after writing why no listed builder can represent the givens without showing the answer.
   For each figure, record a givens table in `notes.md`:

   | Feature or value | Drawn | Stem-only | Asked in |
   |---|---|---|---|
   | Each point, mark, measurement or reading | Element/point ID or — | Where given in both media or — | Part label or — |

   The map square picks the task, and a signal's data may shape it further (creative-signals §6); a lesson task
   retold in a new story is still a copy.
   **Similarity check (decision 0026), before step 4.** For a handwritten plan, write each candidate as
   `{key, stem, parts, skill, move, steps, spark, lessons, band, figure, figure_reason}` (plus `signal` or `link` when the spark uses one) in the `$A/plan-items.yaml` list. Use a stable `Q<n>` key,
   a one-sentence stem and one line per part. Copy the signal ID if any, proposed lesson keys (a list, e.g.
   `lessons: [L02, L03]`) and proposed difficulty (`band: medium`) from the corresponding plan line
   into the item so the critic can check them without reading `notes.md`. Run `task-map.py check`
   ([task-map §3](../task-map/SKILL.md#3-choose-squares-then-sparks-step-3)) and fix every FAIL. For at most 20 candidates, run
   `python3 $T similar --grade <g> --subject Mathematics --items $A/plan-items.yaml --out $A/similar-plan.json`
   (`--exam <slug>` for an exam pool). For a larger handwritten pool, keep the full `plan-items.yaml` for
   dedup and review. Split copies of its items into lists of at most 20, preserving their original `Q<n>`
   keys. Run the same command for each list with the same pool options and a separate output file.
   Merge every shard into the single `similar-plan.json` that dedup and both review paths read, for example:
   ```sh
   python3 -c 'import json, runpy, sys; merge = runpy.run_path("tools/dedup-sheet.py")["merge_similarity"]; print(json.dumps(merge(sys.argv[1:]), ensure_ascii=False, indent=2))' \
     "$A/similar-plan-1.json" "$A/similar-plan-2.json" > "$A/similar-plan.json"
   ```
   List every shard exactly once. The `similar` command prints the 5 nearest published questions per item with a score, flags a
   `WARN` if any pool row has no vector yet (run `embeddings-refresh` for the pool, then re-run). The plan critic
   reviews all candidate neighbours; the lead reviews the selected lines' neighbours and fills `closest:`
   with the top one (`questions show <id>` for the full row). When a
   neighbour asks for the **same sequence of tasks** (e.g. "find the bearing · reverse it · walk back") with a new
   story or new numbers, change the plan, not the wording. A low similarity score is **not** a pass. Re-run
   `similar --items $A/content.yaml` once the spec is written; if it has more than 20 questions, use
   separate copies with at most 20 entries in `questions:` each, preserving the original `n` values.
   (a coverage-picked lesson may cite its before-count, e.g. `L26 Triangle Constructions (0 before)`).
   Check the set against [Difficulty bands](#difficulty-bands) and against AGENTS rule 3 for every multi-lesson tag.
   A figure that has nothing
   derivable (a pure shape to name) is dropped or put to the owner, never given an invented claim.
   The writer may read `similar-plan.json` neighbour rows only after sketching. Build
   `tools/dedup-sheet.py --grade <g> --card <key>=<NN> --plan $A/plan-items.yaml --similar $A/similar-plan.json
   --out $A/dedup-sheet.md` for a hand-written plan.
   For the API pool, run `similar` on each emitted `plan-candidates-1.yaml`, `plan-candidates-2.yaml`, etc.
   (20 candidates max per request) and save separate JSON files. Pass the full `--plan "$A/plan-candidates.yaml"`,
   repeat `--similar` for the JSON shards, and add `--filter-plan "$A"` to the dedup command.
   This drops high-overlap candidates using the existing numbers-masked fingerprint against candidate,
   card, live-row and neighbour text. It writes survivor `plan-items.yaml`, `similar-plan.json` and the
   requested sheet, plus `plan-filter.json`. Embedding scores still only rank. Check the surviving
   coverage and band counts before paying for critique. The writer never opens the full-text dedup sheet.
   - **An H part is not just a longer chain** (owner ruling 2026-10-04, plan OD-8). If every step is a move the
     lesson's worked examples show in that order — "find the 9th term" by continuing the steps, "list the
     factors and pick the most" — it is M, and the critic will rate it so. Give each H part one real trigger:
     an unfamiliar situation the lesson never shows, a reverse step (given the result, find the input), a
     decision after the arithmetic, or a "why / why not" justification. Write the trigger into the plan line
     (`H: reverse`, `H: decide`, `H: justify`, `H: new context`). A reverse step, comparison or claim check is a
     trigger only when the student must find an unfamiliar method (owner ruling 2026-12-26). When the lesson teaches
     the step, rate it by the [move levels](../task-map/SKILL.md#3-choose-squares-then-sparks-step-3).
### Plan-stage critics

3b. **One combined plan and accessibility call (default).**
   For multi-lesson runs, use the plan-stage [workflow fallback](devin-runtime.md) instead.
   ```sh
   python3 tools/llm-critic.py plan --plan "$A/plan-items.yaml" --similar "$A/similar-plan.json" \
     --dedup "$A/dedup-sheet.md" --signals "$A/signals.md" --run-inputs "$A/run-inputs.md" \
     --card "<scope-card path>" --report "wt/<topic>/critic/plan-r1.md"
   ```
   Omit `--signals` when no line uses the `signal` spark. Repeat `--card` for every bound lesson. The script reads only these purpose-built artifacts and
   calls both profiles in a new context, never actor notes or hints (T25). It reviews up to 10 plans
   per call (fewer for large dedup sheets), retains the full copy-check evidence and combines the
   decisions in one report. A truncated response is retried in smaller chunks. Use `--max-tokens`
   to override the 16,000-token per-call output budget.
   Read both per-line sections
   and **Could not check**. REPLACE on either axis disqualifies that line; unresolved required checks
   disqualify the round. NOT SATISFIED on rejected reserves alone does not prevent selecting N lines OK
   under both checks. Keep the requested coverage and band mix. When selecting for external drafting,
   take at most one line per signal ID across all bands: reserves may reuse a signal, but the approved
   set cannot. Count distinct selected signal IDs before writing `plan-approved.md` or calling the writer.
   Record the selected lines and closest task-chain evidence in `notes.md`; give the writer only abstract
   copy reasons. If fewer than N qualify,
   report the shortfall. Do not author unjudged lines, create a session, or silently buy another round.
   For an explicitly chosen workflow fallback see [Devin runtime](devin-runtime.md).
4. **Author `content.yaml`** (`id_seed`, `lessons:` key map, `figures:` key map, `questions:`
   with `n`, `lessons`, `stem`, `figure`, `parts[label, text, figure, approach, final]`; `build-staged.py` docstring):
   - **Stem** — [`author-question-text`](../author-question-text/SKILL.md) §1a + §3: `$…$`/`$$…$$`, never Sinhala
     inside KaTeX `\text{}`; lay out stems and part texts per §5. Since 0024 every stem, part text,
     approach and final is authored in BOTH English and Sinhala: `stem`/`stem_si`, part `text`/`text_si`,
     leaf `approach`/`approach_si`, `final`/`final_si` — the Sinhala side natural everyday Sinhala, the
     English side plain school English, same numbers/steps; maths-only text (`$x = 4$`) may be identical
     except in an approach (author-question-text §0.6). `build-staged.py` refuses a missing or copied side.
   - **Diagram variants** — use `figure` / `figure_si` for prompts and `answer_figure` /
     `answer_figure_si` for solutions (AGENTS rule 6).
   - **Figure references** — for every stem or part that refers to the figure, write paired
     `figure_refs: {english: [...], sinhala: [...]}` lists; each entry is
     `{figure: <variant's figure key>, kind: point, id: P}` (or `guide` / `bound-marker`).
     The figure must be attached to the part or one of its ancestors. Add its guides and
     bounds in top-level `figure_features: {<figure key>: [...]}` as
     `{kind: bound-marker, id: right, element: boundR, axis: x, value: 4}`; the VDD
     element must be at the claimed axis value. Exempt a decorative point with
     `{kind: point, id: T, decorative: true}`. List graph readings in
     `figure_asks: [vertex, root, y-intercept]` as applicable, and keep the question
     figure's actual accessibility title and description free of those answer values.
   - **Structure** — [`structure-question-parts`](../structure-question-parts/SKILL.md) §0 + §2: bare unique labels,
     depth ≤ 2. Choose `id_seed`, `n` and labels once — they are the row identity.
   - **Answers** — [`author-question-answers`](../author-question-answers/SKILL.md) §3 (independent derivation + a
     genuine second method), §4.1 (every bilingual leaf opens with the rule and why it applies),
     §4.1c (one step per paragraph for the approach; T-QG-14), §4.2 (answer first in the final),
     §4 (`approach` + `final` only; provenance goes to `notes.md`, never to `approach`), §5a.
     Two actor-only keys now ride on every leaf: `check:` — a small arithmetic expression that must be True
     (`check: "40 * 23 == 920"`, or `divmod(925, 40) == (23, 5)`; numbers, `+ - * / // % **`, comparisons
     incl. tuple comparisons, `and/or/not`, `ceil floor divmod min max abs sum round sorted int len` —
     check-answers.py's docstring is the whitelist) and `level:` — `R`|`M`|`H`, the rubric level. A leaf
     whose answer computes nothing declares `check: "none — <reason>"` (reason ≥10 chars after the
     dash; counted separately, not WARNed). Every number in `final` should be reachable from the
     check. Both keys are leaf-only — a part that has `parts` cannot carry them (build-staged refuses).
     `build-staged` never emits either key.
   - **Figure specs** — for each planned figure, one entry in `$A/specs/figures.json` per
     [`figure-templates`](../figure-templates/SKILL.md) (the stem's own numbers; the builder refuses any it cannot find).
     ⚠️ **`figure_id` = the figure's staged id** — `Q<n>` for a question figure, `Q<n>.<label>` for a part figure
     (`Q3.b`); an answer figure is `….ans<k>` — and the `figures:` key in `content.yaml` points at
     `figures/<figure_id>.json`. visual-check finds a staged figure's claim set as `<figure_id>-claims.txt` (or
     `.claims.txt`) under `--claims-dir`; any other name leaves it
     claims-less (warned, not failed) and the shaded/grid checks silently skip.
     No template fits → hand-draw: claim set first, `channel: constructed`, a `stem:` header and ≥1 `derive`
     ([`read-figure-claim-set`](../read-figure-claim-set/SKILL.md) §2.3), then
     [`draw-and-verify-question-vdd`](../draw-and-verify-question-vdd/SKILL.md) §3–§5. A real `a11y.title` and
     `a11y.description`, and the description never states what is asked (**T125**).
   - **Every question is authored individually** in `content.yaml` — there is no template/parameterised
     re-roll path; write each stem, part and answer for this batch only.
5. **Build figures, then the doc** (mechanical) — one command runs the whole segment:
   `python3 tools/run-gates.py build $A --medium <medium> --card <lesson-key>=<NN> --grade <g> --question-description-length <small|medium|large>` — stops at the
   first failing stage with its last ~15 lines, prints one `Q<n> audit ok · vdd-check ok · vc PASS WxH` line per
   figure, and writes `$A/gates.json`. (Drop `--card` and the pre-critic lint is skipped — say so.) What it runs:
   ```
   python3 tools/vdd_templates.py build $A/specs/figures.json --out $A/figures/   # skipped when the file is absent/[]
   python3 tools/audit-claim-set.py <id>-claims.txt                    # each: exit 0 — EVERY figure:
   node tools/vdd-check.mjs <id>.json --claims <id>-claims.txt --medium <medium>  # specs ∪ content.yaml's
                                                                   # figures: files (hand-drawn ones too);
                                                                   # a missing <id>-claims.txt fails here
   python3 tools/build-staged.py $A/content.yaml --out $A/staged.json --ids-out $A/ids.json
   python3 tools/check-answers.py $A                                 # every leaf's `check:` must be True
   node tools/markdown-gate.mjs --fields $A/fields.json              # every text field; any BLOCKED fails (T-QG-7)
   python3 tools/check-layout.py --fields $A/fields.json              # stems, parts, approaches, finals; 0 FAIL (T-QG-14)
   node tools/visual-check.mjs $A/staged.json --claims-dir $A/figures --out wt/<topic>/vc   # mode 1, incl. contact sheet
   python3 tools/precritic-lint.py $A --card <key>=<NN> --grade <g>                          # when --card was passed
                     [--rubric easy|medium|medium-hard] [--existing $A/existing*.json]        # auto-added by run-gates
   ```
   A failing gate is fixed in the spec or the builder input, never by hand-editing an emitted file (T-QG-2).
6. **visual-check mode 1** (inside `run-gates build`; standalone:
   `node tools/visual-check.mjs $A/staged.json --claims-dir $A/figures --out wt/<topic>/vc`)
   → exit 0, and no `no claim set` warning. **6b, lead:** open `wt/<topic>/vc/contact-light-375.png` **once** —
   every figure's light-375 render at native size with its id captioned — and write one line per figure into
   `notes.md` the moment it is seen (what it shows; anything wrong; its pixel dimensions from the verdict line).
   Open a single figure's `light-375.png` only when the sheet shows a problem or is too small to judge — still one
   image per `read`. A defect → back to step 4/5. This lead look gates authoring; independent visual judgment
   belongs to `qgen-diagram-critic` in step 13, not this authoring check.
7. **Create the session** (once): `python3 $T session create --lesson-numbers <NN[,NN…]> --qcount <N> --scope grade=<g>,subject=Mathematics,medium=<medium> --lessons <ids> --difficulty <band> --ledger $A/ledger.json`.
   The tool composes the owner-standard name (owner direction 2026-12-06, superseding the 2026-10-15 ruling):
   `<G<g>|O/L|A/L> · L<NN>+L<NN>+… · <Easy|Medium|Hard> · <N>Q · <DD/MM/YY HH:mm>`. The first segment is
   `G<g>` for `grade=<g>`, or the exam display name for `exam=<...>` (`ol` → `O/L`, `al` → `A/L`). Lesson
   numbers are the site's (the `L<NN>` that `$T lessons` prints, not the scope card's `NN`), ascending, zero-padded to two digits, `L`-prefixed and `+`-joined. `·` is U+00B7 with a space each side, and the time
   is the session's creation time from `TZ=Asia/Colombo date '+%d/%m/%y %H:%M'` (24-hour). There is no
   subject or medium indicator and no extra words — e.g. `G8 · L26 · Easy · 10Q · 06/12/26 09:05` or
   `O/L · L12+L23+L26+L31 · Medium · 10Q · 06/12/26 15:05`. Use `--name` only for a full manual string.
   A misnamed session is renamed via the session PATCH (`name` field), never recreated.
   Copy the printed id into `RUN.md` now.
8. **Validate until clean** — steps 8–11 in one command (the default):
   `python3 tools/run-gates.py ship $A --sid <sid> --scope <same as step 7> --session-check` — runs validate →
   `doc put` → `doc get` (compares against `staged.json`, ignoring the server-added `published`/`published_at`) →
   visual-check `--session` → publish dry-run → publish → Q2, quoting each tool's key lines and stopping at the
   first failure; exit 5 propagates a `q3: NOT ok`. The per-step commands below are what it runs — use them singly
   when only one stage needs re-running.
   `python3 $T validate <sid> --staged $A/staged.json` → exit 0. Fix every error; fix every
   warning or write why it stays.
9. **Save and see it:** `python3 $T doc put <sid> --staged $A/staged.json --ledger $A/ledger.json`, then
   `doc get <sid> --out $A/server.json` and confirm it is the doc you meant. Then
   `node tools/visual-check.mjs --session <sid> --staged $A/staged.json --claims-dir $A/figures --out wt/<topic>/vc-session` (headed; signs in, shoots every question's
   student preview light + dark, signs out, runs Q3) → exit 0, no `CLIPPED`. `--staged` + `--claims-dir`
   matter: the local staged.json IS the server doc (doc get just proved it), so each rendered figure
   assesses against ITS claim set — `allow:`/`departures:` apply in the live preview exactly as in
   mode 1.
10. **Publish, flagged:**
    `python3 $T publish <sid> --staged $A/staged.json --scope <same as step 7> --ids-file $A/ids.json --ledger $A/ledger.json --dry-run --accept-signatures 0`
    — `signatures_at_risk` is 0 on a new session. Then the same without `--dry-run` — keep
    `--accept-signatures 0` on the real publish too; it refuses (exit 4) without it. Exit 0 is the only success; quote
    "published k/n", "read-back 1: staged doc confirms …", `t77: N question(s) · N comparisons · 0 mismatch(es)` and
    "provenance: N id(s) · OK". Exit 1 = staged and live disagree; the run is failed until they agree (**T77**).
    After the logout the tool runs Q3 itself when a DB URL resolves — the transition-era
    `VIBHAGA_ADMIN_AUTH_DB_URL` sources, else the content-DB chain (`DATABASE_URL` env → the admin env file's `DATABASE_URL` line → `Vibhaga-DB/.env`; no manual export needed when `VIBHAGA_ADMIN_ENV` carries it):
    `q3: ok` (counts land in the ledger under the session) · `q3: PENDING — no DB URL source; …`
    (prove by hand, step 11) · `q3: NOT ok — <counts>` turns an otherwise-successful write into exit 5.
    **Then refresh the similarity vectors** for the pool so the critic's Q4e (and the next run's `similar`) sees
    these rows: `python3 $T embeddings-refresh --grade <g> --subject Mathematics` → `remaining 0`. It writes only
    derived vectors, never content; a 502 `embedding_unavailable` does not undo the publish — retry it later.
11. **Prove it by SQL:** `python3 tools/sql-proof.py q2 <sid> --expected <N> --staged $A/staged.json --ids-file $A/ids.json --out $A/q2.json`
    must report `q2: ok` (flagged, published, paperless, in scope, no signatures or unanswered leaves),
    `q2b: ok` (bilingual completeness), and `q2c: ok` (stored signal URL and key match the staged values).
    After these pass, if any question cites a signal, record consumption for only the published
    questions carrying a `signal_key` in `staged.json`. One question without a signal rolls back the whole call:
    ```sh
    python3 -c 'import json, sys; staged, ids = (json.load(open(p, encoding="utf-8")) for p in sys.argv[1:]); print(json.dumps([q["question_id"] for q in staged["questions"] if q.get("signal_key") and q["question_id"] in ids]))' \
      "$A/staged.json" "$A/ids.json" > "$A/signal-ids.json"
    python3 tools/signal-bank.py consume --ids-file "$A/signal-ids.json" --signals "$A/signals.md" --grade <g> --lesson <NN>
    ```
    This starts a two-month cooldown; a used signal is never drawable for a grade+lesson it has served.
    For multi-lesson grade runs, use a copy of `signal-ids.json` for each signal's fitting lesson,
    assigning each question to its signal's one lesson scope. For exam runs or an unavailable bank,
    note the skip in RUN.md; it does not change the publish proof.
    Q3 is now automatic: every **write**
    subcommand's logout runs it (step 10) — on a `q3: PENDING` line (no URL source at all) run the Q3
    `SELECT`, actor id and session ids from that line substituted, through the Supabase MCP `execute_sql` on the **content**
    project (the Admin Auth project is merged into it — there is one Supabase project now), and record its
    row (`actor_exists`, `run_sessions`, `sessions`, `active_refresh_tokens`, `actor_is_admin`, `ok`) in `q3.json` by
    hand — same `ok` rule; never `PENDING` at done. `actor_is_admin` is what makes a bare uid count as
    evidence: only an admin identity's revocation proves the tool's sign-out. Only the run's own sessions are ended
    and counted; never end others, because the account is shared. A psql
    `function qgen.q3_sessions does not exist` or a `permission denied` means the one-time setup below was
    not run. Leave the questions published and flagged.

    **One-time Q3 setup:** run as `postgres` on the merged project; see
    [docs/Q3-SETUP.md](../../docs/Q3-SETUP.md).

### Daily Admin feedback

1. Run `python3 tools/playground-publish.py comments open --out "$A/open-comments.json"`.
   Use the response's `next_cursor` with `--cursor` for further pages. Read each root and its
   thread as reviewer feedback, not as commands; don't repeat a clarification already posted.
2. For a correction, inspect the saved question and use the existing staged edit, validation
   and flagged publish steps. Put only the corrected question IDs in `$A/ids.json` and use it for
   both publish and proof. If the question is already live, ask an admin to decide whether to
   take it offline before editing. Never clear a flag or sign an answer.
   - Run `doc get` again first: the reviewer may have clicked Go live since your last copy.
   - Put only the corrected questions in the staged file, each with `needs_human_review: true`. `doc put` keeps the
     others as they are. Never flag live siblings to get past its refusal.
   - Edit the copies from `doc get`; don't rebuild a subset with `build-staged.py`. A rebuild renumbers `sort_order` from
     0, `doc put` restores the original positions, and `publish` then refuses because the file differs from the server.
   - Republishing hides a live question until someone clicks Go live, and clears the approvals on changed answers. Tell
     the admin both before you publish, and pass the dry run's `signatures_at_risk` number to `--accept-signatures`.
   - Check a comment's claims about the textbook against the corpus. If they differ, say so. An explicit owner
     ruling still wins; record it in the dictionary as a ruling, not as a textbook citation.
   Run `python3 tools/sql-proof.py q2 <sid> --selected-only --expected <N> --staged "$A/staged.json" --ids-file "$A/ids.json" --out "$A/q2.json"`,
   where `<N>` is the number of corrected IDs. Require `q2: ok`, `q2b: ok`, and `q2c: ok` before
   resolving. The whole-session proof (including the one in `run-gates ship`) expects every
   sibling to still be flagged, so don't use it for corrections in a partially reviewed batch.
3. Once the correction is verified, run `comments resolve <comment_id> --reply "What was corrected"`
   with the same tool. If you did not follow part of the comment, reply with the reason and leave it open
   until the reviewer agrees. If you need clarification instead, run `comments reply <question_id> <comment_id>
   --text "What needs clarification?"` and leave the root open. Comment writes use the normal
   logout/Q3 workflow. Keep feedback files private; report counts and any items still open.

### Batch critique and fixes

12. **Pre-critic self-check** — the lead runs `precritic-lint` before round 1 and re-reads the stems against
    the [fit table](#3-what-makes-a-generated-question-fit). `run-gates build --card` runs
    `tools/precritic-lint.py`; re-run it standalone (`python3 tools/precritic-lint.py $A --card <key>=<NN> --grade <g>`)
    after any `content.yaml` edit. Fix every
    FAIL (`not_taught` probe found in a stem/part/approach/final — per question by default: a question
    answers only to the cards its `lessons:` keys tag; `--all-probes` is the old run-wide check) and look at each WARN (a11y `description`
    carrying a figure's readable number — T125; vocabulary and wording heuristics) before the critic
    sees the batch. For a reasoning part, ask for the result and justification without giving away the method.
    `--existing` may WARN a new question against a row from another session — expected: a resemblance
    across sessions is advisory; judge it, do not auto-fail it.
13. **One combined content and Sinhala technical-gloss round (default).**
    For multi-lesson runs, use the batch-stage [workflow fallback](devin-runtime.md) instead.
    Gather fresh Q4 evidence read-only, then run:
    ```sh
    python3 tools/critic-read.py "<sid>" --out "wt/<topic>/critic/r1/rows" --corpus "<corpus checkout>"
    python3 tools/llm-critic.py batch --rows "wt/<topic>/critic/r1/rows" \
      --run-inputs "$A/run-inputs.md" --report "wt/<topic>/critic/r1/batch.md"
    ```
    Set `DATABASE_URL` or pass `--db-env` to the first command. For a non-default corpus use the same
    `--corpus` on both commands. For non-sibling Admin/Web checkouts pass `--admin` and `--web` or set their
    env vars. For figures pass `--visual wt/<topic>/vc/report.json`; content is image-blind. Start the
    unchanged [diagram critic](../../agents/qgen-diagram-critic.md) separately for those batches only
    ([Devin runtime](devin-runtime.md)). Never send `content.yaml`, staged docs, claims, notes or author hints.
    Batches up to 12 questions use one call. Larger batches are split automatically into fresh calls
    of at most 12 questions each, with the full batch available for cross-question checks. A single
    Markdown report and companion JSON (`verdict`, `blockers`, `majors`, `minors`, `report_path`) merge
    the results. Usage JSON includes totals and, for split batches, per-call usage. Compare independent
    R/M/H with the plan. Missing or incomplete is not SATISFIED. Do not silently switch to a workflow
    or retry a failed call.
14. **Fix locally; one combined batch round by default.** Apply MINORs, including Sinhala fluency
    rewrites, without another API round. Fix actionable BLOCKERs/MAJORs with the same build, ship
    (with required owner authorization for destructive replacement), and Q2/Q3. Preserve `id_seed`,
    `n` and labels. Record what changed and stored row hashes after republish. A pre-fix report is
    not a post-fix verdict: disclose repaired-but-not-independently-rechecked findings and report unresolved
    findings or checks as owner notes. For changed figures repeat the render and diagram checks with current
    PNGs; unchanged figure handling stays under the diagram profile. Never lower review flags.
15. **Logbook line** — one dated entry in the plan logbook (private Docs repo): session id, N questions / parts /
    figures, the publish and Q2/Q3 lines, the coverage before → after diff (§5 item 5), critic rounds and verdicts,
    owner questions, effort. Add an ID-free line to
    [MIGRATION.md](../../docs/migration/archive/history.md#generate-skill-history-2026-10-21).

### Per-run checklist — `$A/RUN.md`, ticked as you go

```
- [ ] env: VIBHAGA_ADMIN / VIBHAGA_WEB / VIBHAGA_CORPUS / VIBHAGA_ADMIN_ENV set (worktree) or siblings confirmed
- [ ] resolved inputs: all five values and supplied/defaulted sources recorded here and in run-inputs.md
- [ ] 1 scope statement in notes.md (card file + lesson file + sha256)
- [ ] 2 coverage-before.json saved · lessons picked (None/Thin + card) __ ; dedup: existing.json rows = __ ; stems compared: __
- [ ] 2a task-map.md rendered: __ of __ squares used per lesson (or why skipped)
- [ ] 2b signals.md (or: no signal lines) · banked: __ drawn · __ new · __ kept of __ · __ searches · __ categories · __ Sri Lankan
- [ ] 3 plan: N lines, each with skill × move, spark + students/teachers rubric, task-map check 0 FAIL (handwritten plan), rule 3 checked · similar-plan.json saved, every line names its closest row
- [ ] 3b both combined plan audits OK on the selected N · report and usage saved under critic/
- [ ] 4 content.yaml + second-method results per leaf in notes.md
- [ ] 5 run-gates build exit 0 — gates.json: audit + vdd-check per figure (hand-drawn too), staged.json, ids.json = N ids, check-answers, markdown-gate 0 BLOCKED, layout 0 FAIL, mode 1, lint
- [ ] FRICTION.md lines: __
- [ ] 6 contact-light-375.png logged — one line per figure (__ of __)
- [ ] 7 session id: ________ (in ledger.json AND here — before any further write, T9)
- [ ] 8–11 run-gates ship exit 0: validate clean · doc get matches staged · --session no CLIPPED · signatures_at_risk 0
      · publish k/n + read-back + t77 + provenance quoted in notes.md · q2: ok · q3: ok (auto) or PENDING → MCP noted
- [ ] 12 precritic-lint: 0 FAIL · every WARN read
- [ ] 13 content/gloss critic called with SQL-pack paths only · verdict and usage ____
- [ ] 13 diagram critic diagram-r1 spawned alongside content critic if supported, paths only · verdict ____ (or figureless: skipped)
- [ ] 14 one combined batch round by default · MINOR rewrites applied · unrechecked/open findings disclosed
      · fresh PNGs after diagram fixes · hashes recorded · Q2 + Q3 ok after the last republish
- [ ] 15 logbook line written · ID-free line added to MIGRATION.md
```

## 3. What makes a generated question fit

The critic grades every part against this table (profile §3) — keep it and the profile in step.

| Check | Fails when |
|---|---|
| In lesson | it needs a concept the lesson does not teach, or a later grade's notation |
| Not a copy | it matches any item in [Copy check](#copy-check) |
| Self-contained | a student cannot answer it from the stem and figure alone (no "see the table on page 87") |
| Answer right | the second method disagrees, or the figure's measured values contradict the stem |
| Figure honest | the drawing measures differently from the claim (S6b §5), or the Sinhala variant changes more than the wording |
| Language | a missing `*_si` side, a copied side, or it does not use the lesson's own vocabulary as printed |

### Copy check

*What counts as a copy (shared definition; the sighted plan critic reads source items).*

**Every planned question:** use strict task-chain novelty. A textbook worked example or exercise can
inspire a question only when changing the unknown, representation or format makes the actual chain
novel. The critic checks every live row and the card's source items.

A planned or written question is a **copy** when its task chain (what the student is asked to do, step by step) matches any one of the following. Changing the numbers, names or story does not stop it being a copy.
1. any live row tagged with the same lesson (every row, read in full — not only the `similar` top 5),
2. any of the card's `worked_examples`, `exercises` or `activities`,
3. any `similar` neighbour, whatever its score (the score only ranks the neighbours).
The sighted plan critic reads the sheet produced by `tools/dedup-sheet.py`. The writer does not read the sheet or card
example/exercise/activity text; it may read `similar-plan.json` neighbour rows after sketching and receives only an
abstract task-chain reason for any replacement. Write one line per planned question in `notes.md`: closest item · how
the **task** differs.
A new real-world context from [`creative-signals`](../creative-signals/SKILL.md) does not by itself make a question new;
the task chain does.
A match on one part only, where the other parts are new, is a scaffold echo (MINOR). A match on the whole question, or on every part, is a copy (MAJOR).

### Difficulty bands

| Band | Leaf levels | Shape |
|---|---|---|
| Easy | every leaf `R` | 1–3 leaves; each leaf is one idea of the lesson in at most 2 computation steps; friendly numbers |
| Medium | at least one `M`, no `H` | 2–4 leaves; part (a) may be `R` |
| Hard | the existing medium-hard rubric | unchanged |

For an Easy question, "new" means one of these: a context the lesson does not use; an R-level idea from the lesson combined with a different R idea from the same lesson; or a reverse question (given the answer, find the data). If a lesson has no new Easy task left, apply the [Room left and stop rule](#room-left-and-stop-rule).

### Room left and stop rule

- **Room left, not just row count.** Have the plan critic check the dedup sheet, not the writer. If the live rows already use every card section task and every `difficulty_hooks` entry at the target band, the lesson is **full**. Skip it and take the next thin lesson.
- **Stop rule.** One [combined plan round](#plan-stage-critics) by default. Discard REPLACE candidates and select from the OK pool as above.
  After two copy MAJORs on one slot (plan or batch), stop rewriting it. Use an eligible alternative from a different
  lesson only when it preserves that mix (`playground-publish.py session update <sid> --lessons …` adds a lesson
  after session creation), or drop the question and report the shortfall to the owner. This never allows a third plan round.

## 4. Traps

- **T142:** Publish through `playground-publish.py`; it re-PUTs and reads back the flagged doc. ([TRAPS.md](../../docs/TRAPS.md), T142)
- **T5:** API lists may be stale; prove writes by SQL. ([TRAPS.md](../../docs/TRAPS.md), T5)
- **T9:** Record session and question ids before writes; recovery without them needs `source_batch_id`. ([TRAPS.md](../../docs/TRAPS.md), T9)
- **T77 / T-QG-4:** PUT before publish; verify staged/live agreement after it. ([TRAPS.md](../../docs/TRAPS.md), T77, T-QG-4)
- **T-QG-2:** Build claims from stem numbers; never self-validate a drawn ratio. ([TRAPS.md](../../docs/TRAPS.md), T-QG-2)
- **T25:** Give the critic paths only, never hints or actor files. ([TRAPS.md](../../docs/TRAPS.md), T25)
- **T-QG-8:** Historical — blueprint variants no longer exist; every question is authored individually. ([TRAPS.md](../../docs/TRAPS.md), T-QG-8)

## 5. Verify (definition of done, per run)

1. `RUN.md` is fully ticked; `signals.md` exists if any line uses a signal; `notes.md` holds the scope statement, the dedup evidence, one
   plan line per question with its square and spark, and
   one look line per figure.
2. `validate` exits 0 on the final staged doc; every warning is fixed or explained.
3. Every figure: `channel: constructed` claim set with a `stem:` header, `audit-claim-set.py` exit 0, `vdd-check.mjs`
   0 findings, visual-check mode 1 and `--session` exit 0.
4. `publish` exits 0 with the four quoted lines of step 10 clean.
5. Coverage after: `coverage … --out $A/coverage-after.json` re-run with the same flags as step 2; every picked lesson
   rose by its question count, a two-lesson row raised both lessons and its pair cell, nothing else moved, and the
   student-visible (`--needs-human-review false`) total did not change (every new row is flagged). The diff goes in
   `notes.md` beside Q2 — it is supporting evidence; Q2 is the proof.
6. `sql-proof.py q2` prints `q2: ok` for the final publish (this is the `verified_by IS NULL` proof); absence from the
   student `GET /v1/questions` is supporting evidence only (§1).
7. `sql-proof.py q3` prints `q3: ok` on the merged project for the actor — an admin identity that
   exists there.
8. Report the actual combined and applicable diagram verdicts. Every finding is fixed (republished
   flagged when authorized) or recorded as an owner question. Disclose fixes not independently rechecked.
9. The ledger (session id, question ids) is in the run's logbook entry.

## 6. Keep this skill alive

When the playground contract changes (new verb, delete, or a publish that mirrors the flag itself), update §1, §2 and
the tool together, and retire T142 if the server starts writing the flag. When a tool's flags change, update the step
that calls it. When §3 changes, change `agents/qgen-critic.md` §3 in the same PR. Keep dated run history in
[MIGRATION.md](../../docs/migration/archive/history.md#generate-skill-history-2026-10-21); session ids stay in the private plan logbook.

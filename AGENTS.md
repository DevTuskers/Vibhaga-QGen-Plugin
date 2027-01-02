# vibhaga-qgen — always-on rules

This plugin generates maths practice questions for vibhaga.lk and publishes them to an Admin
playground session. There is **no source paper**: every number comes from the lesson corpus and the
stem you author. These rules hold in every session that loads the plugin.

## Generation rules
1. **Flagged-only.** Every generated row lands FLAGGED (`needs_human_review = true`) with
   `verified_by` NULL on every answer and sub-answer. Only a human clicking "Go live" in Admin
   clears it. No tool, query or agent lowers a flag or writes `verified_by`.
2. **Lesson content comes only from the corpus checkout**, never from an API. Resolve it as
   `VIBHAGA_CORPUS` env → sibling `<plugin>/../Vibhaga-Maths-Corpus`. No published lesson (or no scope
   card) for the grade → refuse. Never hand-edit the corpus.
3. **Two or more lessons tagged ⇒ each one is used.** At least one part's solution needs a concept
   from each tagged lesson. A tag the working never touches is a defect, not a bonus.
4. **Stay inside the scope card.** Nothing on its `not_taught` list, no later-grade notation.
5. **Prove by SQL, not by the API.** Use `queries.sql` (Q2 post-publish proof, Q3 Auth revocation —
   same merged project, actor asserted to exist AND to be an admin first). Never select token
   values.
6. **Use the same diagram in both languages.** Copy the English figure as the Sinhala variant, even
   if it needs no translation. Translate only words and phrases where Sinhala reads better. Keep
   geometry, layout, Latin point letters, numbers, units and maths symbols unchanged. Sinhala
   belongs only in the Sinhala variant, never in KaTeX (ADR 0041). See the
   [drawing skill](skills/draw-and-verify-question-vdd/SKILL.md) for files and validation.
7. **Bilingual.** Every stem, part text, approach and final is written in English AND Sinhala
   (`*_si` keys); build-staged refuses a missing or copied side; queries.sql Q2b proves both landed.
8. **Student text is laid out for reading.** Stems, part texts, approaches and finals use one
   idea/step per paragraph with a blank line between; put every computation on its own line and
   separate a stem's setup from its task. `run-gates build` runs `tools/check-layout.py`; any FAIL
   stops the build. Owner ruling: 2026-10-13. See
   [`author-question-text` §5](skills/author-question-text/SKILL.md#5-writing-the-stem) and
   [`author-question-answers` §4.1c](skills/author-question-answers/SKILL.md#-41c-lay-the-approach-out-for-a-phone--one-step-per-paragraph).
9. **Plans start from the task, then the story.** A lesson with a [question kit](skills/question-kit/SKILL.md) draws from
   the kit and skips this rule. Otherwise choose what each question asks from the free squares of the lesson's
   [`task-map`](skills/task-map/SKILL.md) (generate step 2a), then give it a spark: a sourced
   [creative signal](skills/creative-signals/SKILL.md), everyday life, a puzzle, a common mistake, pure maths or an earlier
   lesson. Only a sourced signal may state a real-world figure as fact (TRAPS T155). Every line keeps a short
   students/teachers rubric, and the copy check still runs on every line, unchanged.
10. **In Sinhala, follow translated technical terms immediately with the English term in brackets**
    (e.g. `අංශු ත්වරක වළලු (particle accelerator ring sectors)`, `වෙන්කිරීම් කුට්ටි (allocation blocks)`).
    This covers ALL technical, scientific, engineering, infrastructure, apparatus, specialized equipment,
    industrial process, and IT/ICT concepts. In Sinhala, the English term is widely used and understood by students,
    whereas pure or coined Sinhala technical terms alone make it hard for students to understand what the question
    is referring to. Providing the English term in parentheses immediately next to the Sinhala term eliminates ambiguity
    and cognitive friction. For everyday IT terms and acronyms use English or natural transliteration
    (mouse / මවුසය, RAM), never outdated, unnatural or overly literal Sinhala.
    **Strict anti-bloat rule:** Do NOT bloat the Sinhala text with unnecessary English words. Only suitable,
    complex, rarely used technical terms get English glosses. Standard school curriculum mathematics terms
    (e.g. ත්‍රිකෝණය, පරිමිතිය, වර්ගඵලය, පරිමාව, වටයන්න, ආසන්න අගය, විද්‍යාත්මක අංකනය, දර්ශක, ලඝුගණක, සාධක,
    ප්‍රතිශත, අනුපාත, ඛණ්ඩාංක, සම්භාවිතාව) and everyday conversational words (පාසල, සිසුන්, ගංගාව, දුම්රිය)
    must **NEVER** be glossed. Audit with [`qgen-term-gloss-critic`](agents/qgen-term-gloss-critic.md).
11. **Independent critics.** Use fresh, stateless reviews from paths only (T25), never self-review
    from the authoring context. By default combine plan and accessibility in one Gemini API call per chunk,
    and published content and Sinhala technical glosses in one Gemini API call per chunk of up to
    12 questions. Run a separate
    diagram critic only when figures exist. [Devin runtime](skills/generate/devin-runtime.md)
    documents shared-VM diagrams and the agent fallback used for multi-lesson runs.
12. **Accessible contexts.** Difficulty must come from the mathematics, never from unfamiliar world
    knowledge. Choose signals and word problems that a rural Sri Lankan student with no exposure to
    city life, latest news, or new technology can understand. Prefer everyday rural/familiar
    settings (school, village, farming, markets, buses/trains, festivals, cricket, nature). If a
    signal needs background knowledge to understand, either drop it or rewrite the stem so all
    needed facts are stated plainly inside the stem. Validate at plan stage with
    [`qgen-accessibility-critic`](agents/qgen-accessibility-critic.md) (TRAPS T-QG-26).
13. **External drafting is opt-in.** Default `EXTERNAL_LLMS=No` does not enable Gemini drafting.
    With Yes on a single-lesson grade run, draft signal-anchored plan candidates after normal scope and signal selection, and
    draft English and Sinhala only after dedup and independent plan approval (see
    [external-llm-authoring](skills/external-llm-authoring/SKILL.md)). Never inject a full lesson file;
    use writer-safe scope-card commands. Raw model drafts are not publishable: normal gates,
    independent critics, visual checks, flagged-only publishing and SQL proofs still apply.
    Multi-lesson runs are authored by hand. The separate API critic route is not a draft writer.

## Session discipline
- **Resolve [run inputs](skills/generate/SKILL.md#run-inputs) first.** Stop and ask if grade/exam
  is missing. If no lesson is supplied, use coverage. Default to Small descriptions and Easy maths;
  a short, plain description can still pose a Hard maths problem.
- **Session names follow the standard** (owner direction 2026-12-06, superseding the 2026-10-15 ruling):
  `<G<grade>|O/L|A/L> · L<NN>+L<NN>+… · <Easy|Medium|Hard> · <N>Q · <DD/MM/YY HH:mm>` — the first
  segment is `G<grade>` for a grade scope or the exam display name for an exam scope (`ol` → `O/L`,
  `al` → `A/L`); lesson numbers are the site's (`playground-publish.py lessons` prints them as `L<NN>`), not
  the scope card's, and are ascending, zero-padded to two digits, `L`-prefixed and `+`-joined; `·` is U+00B7 with a
  space each side; the time is the creation time in Asia/Colombo (`TZ=Asia/Colombo date '+%d/%m/%y %H:%M'`),
  and there is no subject or medium indicator and no extra words — e.g. `G8 · L26 · Easy · 10Q · 06/12/26 09:05`
  or `O/L · L12+L23+L26+L31 · Medium · 10Q · 06/12/26 15:05`. A misnamed session is renamed via the
  session PATCH (`name` field), never recreated.
- **One image per `read` call.** An image is seen only if the result shows it. Log what you saw at
  once; never re-read an image already confirmed. A read that came back without the image may be
  retried once, alone; after that, change approach.
- **Lean by default.** Follow the generate skill's Quick run; no figures unless a question needs one.

## Public repo — never commit production content
- No real question text, corpus or scope-card text, real UUIDs, email addresses, or anything that
  identifies the Supabase projects (hosts, refs) or workers.dev hosts. Fixtures use synthetic
  placeholders (`00000000-0000-4000-8000-0000000000NN`, `auth.example.test`).

## Configuration — resolution order, never absolute paths
- `Vibhaga-Admin` checkout: `--admin PATH` flag → `VIBHAGA_ADMIN` env → sibling
  `<plugin>/../Vibhaga-Admin`.
- Admin credentials: `Vibhaga-Admin/.env.local` (or `VIBHAGA_ADMIN_ENV`), read at runtime, never
  printed.
- Lesson corpus: `VIBHAGA_CORPUS` env → sibling `<plugin>/../Vibhaga-Maths-Corpus`.

## Offline test commands
Before every commit — doc lint plus only the tests reached by the files changed since `origin/main`:
```
PYTHONDONTWRITEBYTECODE=1 VIBHAGA_ADMIN_ENV=/nonexistent/offline-test-only \
  python3 tools/check-suite.py --quick
```
Before every push and before asking for a merge — the full suite (parallel on every core;
`--jobs 1` runs it serially):
```
PYTHONDONTWRITEBYTECODE=1 VIBHAGA_ADMIN_ENV=/nonexistent/offline-test-only \
  python3 tools/check-suite.py
```

## Layout
`tools/` scripts · `tests/` unittest + node --test suites · `tests/fixtures/` synthetic fixtures ·
`skills/` slash-command skills · `agents/` subagents · `queries.sql` · `docs/MIGRATION.md`,
`docs/TRAPS.md`.

# Authoring traps

[Trap index](../TRAPS.md).

<a name="t14"></a>

## T14 — `hasSwallowedMarkup` is `false` on an odd number of `$`

**Looked true:** the swallowed-markup gate catches unbalanced maths delimiters.
**Actually:** `Take $\pi as 22/7. Find $x$.` returns **`false`** — so the *instruction line* silently
renders as maths with no warning.
**The check:** an even-`$`-parity check is a **separate, mandatory** gate. Do not treat
`hasSwallowedMarkup` as covering delimiter balance.

*Source: Vibhaga-Docs `.devin/skills/_maths-onboarding/TRAPS.md` T14 @08c09a9 — production ids scrubbed; paper-era references kept as history where the lesson is pipeline-neutral.*

---

<a name="t30"></a>

## T30 — `$`-parity and `hasSwallowedMarkup` never look INSIDE the delimiters.

**Looked true:** the two mandatory markup gates (**T14**) cover authored maths.
**Actually:** both only inspect delimiter *structure*. `Find $\fract{1}{2}$ now.` has balanced `$`, is
swallowing nothing, and **passes both** — then KaTeX throws and the child sees red error text. Measured
with the repo's own `katex@0.17.0`.
**The check:** compile every `math` segment with the repo's own KaTeX at `throwOnError: true` as a
**third** gate. It is three lines, and it is the only one of the three that can see a mistyped macro.

*Source: Vibhaga-Docs `.devin/skills/_maths-onboarding/TRAPS.md` T30 @08c09a9 — production ids scrubbed; paper-era references kept as history where the lesson is pipeline-neutral.*

---

<a name="t143"></a>

## T143 — A familiar word is not the lesson's word

A Sinhala answer used a near-synonym for a named object. It was grammatical, but the lesson and its exercises used a different term, so the student's vocabulary did not match the source. Grep the lesson Markdown for the term before writing it (`grep -o '<root>[^ ]*' <lesson>.md | sort | uniq -c`); a close word is still wrong (a fold line was written `නැවුම් රේඛාව` for the lesson's `නැමුම් රේඛාව`; a floor tile `උළු කැටය` — a roof tile — for `ටයිල්`).

<a name="t144"></a>

## T144 — The stem gave away the part

A part asked the student to name a region, while the stem had already named it. Calling ∠AOB's region "the smaller sector" answered (a) "what is this region called?". Give the data (`$\angle AOB = 75^\circ$`), not the vocabulary.

<a name="t145"></a>

## T145 — New numbers do not make a worked example new

Do not lift the lesson's own worked example or activity as a part, and vary the part pattern across questions of one lesson — the critic flags both, and neither is a one-line fix after publish.

<a name="t146"></a>

## T146 — The answer check did not use the question

`check:` must compute from the question's numbers. A constant-only comparison (`12 > 11`, `60 != 120`) is refused; a classification or "which one" leaf gets `check: none — <reason>`.

<a name="t147"></a>

## T147 — A point name was swallowed by maths markup

Keep names outside the maths span: `OP $= 4.5$` cm, not `$OP = 4.5$ cm` (the markdown gate blocks the latter as swallowed prose).

<a name="t148"></a>

## T148 — Shared maths is not a Sinhala translation defect

A maths-only `final_si` identical to English is stored once, in `_english` (the Sinhala column is NULL by design, 0024). If a Sinhala reader should see a Sinhala word, write one around the maths (`කෝණවල එකතුව: $…$`).

<a name="t149"></a>

## T149 — The yes/no answer and its reason need separate paragraphs

A yes/no final gets its own paragraph. `No.` / `නැත.` first, the reason after a blank line. The Sinhala side splits into more sentences than the English and trips check-layout's 3-sentences-in-one-paragraph FAIL first.

<a name="t150"></a>

## T150 — A unit outside maths is prose

A unit outside the maths span is English prose. `final_si: "$22$ cm"` is refused as a copy of English; write `$22\ \text{cm}$` (shared maths-only) or put a Sinhala word around it.

The blocking unit-notation gate also refuses a Sinhala unit word immediately before a number or maths span (for example, `සෙන්ටිමීටර් $4$`), as well as after one. Keep the unit as an English symbol after the number: `$4$ cm`.

<a name="t151"></a>

## T151 — Sinhala inside a math span is not rendered as prose

No Sinhala words inside `$…$` (markdown gate M2). Name the quantity with a letter (`$w$`) and keep the words outside the span.

<a name="t154"></a>

## T154 — Similarity score is not a copy verdict

A high `similar` score on the finished batch usually means the same task chain. A tank question (capacity → water used → height of what is left) scored 0.83 against an existing row with the same three steps; new numbers would not fix it, so the question became "compare two containers → repeated pours, when does it overflow" (0.74, different steps).

<a name="t155"></a>

## T155 — A real-world number in a stem must be true, or framed as "suppose"

A signal-anchored stem (creative-signals) reads as fact to a student and a teacher. A rounded or invented figure stated as a real statistic ("Sri Lanka exported 500 kg of tea last year") is a false claim even when the arithmetic is right. Use the sourced value or "about" + a clearly rounded one; when the maths needs other numbers, change the framing ("Suppose a factory …"), never the fact.

<a name="t-qg-7"></a>

## T-QG-7 — The gate chain that never ran the markdown gate

**Looked true:** build green, validate clean, `--session` previews clean, published — the doc
was fine.
**Actually:** a display-math run written `$$…$$` on ONE line mid-paragraph round-trips to
`$…$` under the renderer's parser and flags `displayMathInline` — and NONE of build, validate,
publish, or either visual-check ever ran `markdown-gate.mjs`. Only the critic's standalone
`--fields` invocation caught it, one round in.
**The check:** run-gates `build` now runs the gate itself — it writes `<run>/fields.json` (the
same field set `run-gate.sh`'s `fields_py` produces: stems + sinhala, part texts, every
approach/final) and any `BLOCKED` field stops the chain before publish ever sees it. Shape that
passes: `$$` and `$$` on their OWN lines around the math. A gate that lives only in the critic's
hands is a story for TRAPS, not a safeguard.

*Source: this plugin — W9 run, 2026-10-03.*

<a name="t-qg-8"></a>

## T-QG-8 — Two variants of one blueprint read as one question to a student  ⚠️ retired 2026-12-03

**Retired:** parameterised blueprints and question families were removed from the plugin on
2026-12-03 — every question is authored individually, so the `blueprint_id` mechanism no longer
exists. Kept for history: the lesson generalises — same stem, same parts, same figure kind with
only the numbers changed reads as ONE question to a student, so within one batch vary the task,
not just the numbers. A resemblance to a row from another session is advisory (owner ruling
2026-10-03): `precritic-lint --existing` may WARN — read the WARN and move on.

*Source: this plugin — W10d, owner ruling 2026-10-03.*

<a name="t-qg-14"></a>

## T-QG-14 — The readability rule that lived only in a checklist

**Looked true:** `author-question-answers` §4.1c described readable approach paragraphs, and its
hand-run jq check looked for paragraphs over 180 characters.
**Actually:** `run-gates build` never ran that check, so it could not stop a build; stems and part
texts had no layout rule at all. A published batch shipped single-paragraph approaches the owner
rejected as cluttered.
**The check:** `tools/check-layout.py` now checks stems, parts, approaches and finals, and
`run-gates build` runs it after markdown-gate. Blank lines separate prose paragraphs; any FAIL
stops the build and every WARN must be read. Dotted abbreviations (ප.ව., පෙ.ව., a.m.), currency
markers (රු./Rs.), spaced time abbreviations (ප. ව./පෙ. ව.), dot-run blanks and line-start
Roman-numeral list markers are not sentence ends for the gate. The authoring rules live in
`author-question-answers` §4.1c and `generate` step 4.

*Source: this plugin — owner ruling, 2026-10-13.*

<a name="t-qg-15"></a>

## T-QG-15 — Singlish can corrupt unit symbols and point labels

**Looked true:** a Sinhala-field sentence can keep unit symbols and point labels in English while
Singlish mode is enabled.
**Actually:** Admin Singlish mode used to transliterate `cm` as `ක්ම්` and the point label `AB` as
`ඇඹ්`, changing standard notation into Sinhala text.
**The check:** keep units beside numbers in English symbols in both languages (`$4$ cm`), and keep
point labels in English. The blocking `unit-notation.py` gate refuses Sinhala unit words or
abbreviations immediately before or after numbers.

*Source: this plugin — unit-notation gate and blind-planning work.*

<a name="t-qg-16"></a>

## T-QG-16 — Family variants can be number reskins with thin stems  ⚠️ retired 2026-12-03

**Retired:** question families were removed on 2026-12-03. Kept for history — the lesson still
holds for hand-authored batches: whole batches of questions can tell the same story with different
numbers; a table with a one-line introduction is still a thin setup. Give each question a distinct
full bilingual context anchored to its own kept signal, and check `signals.md` for topic reuse.
The gates check prose depth by grade and compare scenarios after stripping data and maths; critics
also reject paraphrased repeats and filler. See
[description guidance](../../skills/creative-signals/SKILL.md#8-question-description-length).

<a name="t-qg-17"></a>

## T-QG-17 — Translated-feeling Sinhala

**Looked true:** the bilingual context met the depth floor, so its Sinhala was ready.
**Actually:** a word-for-word translation with long clauses can meet the floor and still make a
student read twice.
**The check:** write the English first, then write short, natural textbook Sinhala using
[Writing natural Sinhala](../../skills/author-question-text/SKILL.md#writing-natural-sinhala).
Use the grade's maths terms and English in brackets for translated technical terms. Run
`check-si-terms.py`; a critic reads the Sinhala alone and gives rewrites where needed.

<a name="t-qg-18"></a>

## T-QG-18 — Coined or pure Sinhala technical terms without parenthetical English terms

**Looked true:** technical, scientific, or engineering concepts in a Sinhala question stem were translated into Sinhala terms (e.g. `අංශු ත්වරක වළලු`, `භූගත නළ මාර්ග`, `අංශුමය ද්‍රව්‍ය`, `දුරස්ථමිතික සංඥා`, `පාරවිද්‍යුත් ශක්තිය`), so the translation looked thorough.
**Actually:** in Sri Lanka, secondary school students and teachers widely use and recognise the English terms for scientific apparatus, engineering infrastructure, specialized equipment, industrial processes, and computing/IT. Pure or newly coined Sinhala translations alone confuse students and make the question difficult to comprehend.
**The check:** always place the standard English term in parentheses right next to the Sinhala term in Sinhala stems, parts, and approaches (e.g. `අංශු ත්වරක වළලු (particle accelerator ring sectors)`, `භූගත නළ මාර්ග (underground conduits)`, `අංශුමය ද්‍රව්‍ය (particulate matter)`, `දුරස්ථමිතික සංඥා (telemetry signals)`, `භූ කම්පන සංවේදක (seismic sensors)`, `පාරවිද්‍යුත් ශක්තිය (dielectric strength)`, `අධිවේගී ෆ්ලෑෂ් ආචයන (high-speed flash storage)`). Both authors and critics treat this as a mandatory requirement.

<a name="t-qg-19"></a>

## T-QG-19 — Identical sub-part wording across family variants  ⚠️ retired 2026-12-03

**Retired:** question families were removed on 2026-12-03. Kept for history — the lesson still
holds within one question and across a batch: distinct opening scenarios do not hide repeated
sub-question prompts. Keep sub-parts short and clear, tie them to the scenario where natural, and
vary phrasing in both English and Sinhala. `tools/stem_quality.py` (`part_variety_findings`)
blocks identical or near-identical (`>= 0.80` on 4+ tokens) repeated sub-part phrasing in either
language.

<a name="t-qg-20"></a>

## T-QG-20 — A fresh story is not a fresh student task

**Looked true:** each question in the batch had a distinct story and a checked answer.

**Actually:** the batch could still repeat one task chain several times in a row, carry a
band above the cognitive demand, refer to a different object or numbered tool in the translation,
or give a student too little visual evidence to resolve the task.

**The check:** the build checks repeated multipart prompts
and the planned difficulty mix. It checks small routine arithmetic, bilingual numeric values and
numbered references; the Sinhala term lint blocks known awkward phrases. Bind the
taught scope card and add diagram evidence or a justified text-only preview. A fresh critic still
re-derives the answer and checks meaning, scope, phrasing, and cognitive demand beyond these probes.

<a name="t-qg-22"></a>

## T-QG-22 — Everyday words machine-translated into the wrong domain, and units moved before their number

**Looked true:** every `*_si` field was filled and `check-si-terms.py` passed, so the Sinhala
looked reviewed.

**Actually:** the dictionary only blocked terms it already knew. A live G7 batch shipped
`බිත්තරය` (egg) for "wall" (`බිත්තිය`), `තුවාලය` (wound) for "the folded piece"
(`නමා ඇති කොටස`), `වර්ණාරක්ෂිත` (colour-protected) for "shaded", `ආසළිම් මාවත` (garbled aisle)
for "central path", `ටැරසය` (calque) for "forecourt", `වටු` (weir) for "ornamental border",
`ක්‍රීකට්` for "cricket" (`ක්‍රිකට්`), `කෝණ` (angles) for "cones" (`කේතු`), and
`m $100$ ක පන්ති පථයක` — the unit moved before its number (a sprint track, not a "class
track"). Three of those strings lived in `a11y` fields, which `check-si-terms` did not reach
at all. The same stems also set position-and-axis tasks on a telescope equipment bay and an
aircraft fuselage — correct maths, wrong register for a school student.

**The check:** the new artifacts are in `banned:` and `cone`/`cones` now carry grade 6/7/9
entries, so the lint fires. Beyond the lint: write every object noun from the list in
[Writing natural Sinhala](../../skills/author-question-text/SKILL.md#writing-natural-sinhala),
keep unit symbols after their number (`$100$ m ක …`), pick contexts a school student can
picture (adapt industrial signals to household/sport/craft surfaces, keep `signal_key`
unchanged), and read the Sinhala alone before staging — the dictionary catches known strings,
only your ear catches a new one.
<a name="t-qg-24"></a>

## T-QG-24 — Synonym drift inside one batch: a term is looked up per field, not per question

**Looked true:** each `*_si` field used a valid dictionary rendering — `සමබාහු ත්‍රිකෝණය`
in one field, `සමපාද ත්‍රිකෝණය` in another — and every individual lookup passed.

**Actually:** a batch that calls one shape two names across stem, part, approach, final and
`a11y` reads as inconsistent terminology to a student, whatever each field's lookup said.
The same drift produced stiff calques that pass any per-term check: `දුරින්ම` for
"farthest" (`වැඩිම දුරකින්`), `ගෙනයමින් තිබුණිද` / `ගෙනයෑමේ ප්‍රමාණය` for "was displaced /
the displacement" (`වෙනස් වී තිබුණිද` / `වෙනස් කළ යුතු දුර`), `පංති` for `පන්ති`,
`සහායෙක්` for `සහායකයෙක්`, and `එකට නොනමේ` for "no longer symmetric" (`සමමිතික නොවේ`).

**The check:** pick ONE rendering per concept for the whole question — the dictionary's
canonical `si:` — and use it in every field including `a11y`. The new artifacts are in
`banned:` so the lint fires; `සමබාහු` is banned in favour of `සමපාද`. Before staging,
grep the staged doc for both halves of each known pair (`සමබාහු|සමපාද`, `පංති|පන්ති`)
and confirm only the canonical form survives.
<a name="t-qg-26"></a>

## T-QG-26 — A clever context a rural student cannot picture is a harder question, not a better one

**Looked true:** a signal-anchored stem was sourced, school-appropriate and mathematically
in-scope, so it was a good question.
**Actually:** the difficulty crept out of the maths and into the world knowledge — a student in a
rural school who has never seen the apparatus, city system or recent event spends their effort
decoding the setting instead of doing the mathematics. Telescope equipment bays and aircraft
fuselages shipped once already (T-QG-22); correct maths, wrong register.
**The check:** difficulty comes from the mathematics only. Prefer settings every Sri Lankan
student knows — school, village, farming, markets, buses and trains, festivals, cricket, nature —
and state every needed fact plainly in the stem. The
[`qgen-accessibility-critic`](../../agents/qgen-accessibility-critic.md) judges every plan line
for this before authoring; a REPLACE there is not negotiable.

*Source: owner direction, 2026-12-03.*
<a name="t-qg-27"></a>

## T-QG-27 — An external model draft is not authored content until the qgen pipeline accepts it

**Looked true:** a capable external model read a large prompt, returned schema-valid JSON, and
its output therefore saved the authoring/review work.

**Actually:** schema validity is only transport validity. External drafts in the first SubQ/Gemini
proof of concept missed rubric shape, executable checks, stem depth, narrative-to-imperative
alignment, exact-chain continuity, natural Sinhala predicates, curriculum terminology and readable
layout. Gemini could audit those problems, but it was not sufficient as the only enforcement: corpus
terminology still needed the deterministic dictionary feedback loop, and one long display equation
passed everything until the rendered student preview clipped it.

**The check:** treat external LLM output as an untrusted draft. Compile only writer-safe context;
never inject a full lesson file. Validate formation and answer checks before translation, feed
terminology-gate failures back verbatim, stop on upstream English-stem warnings, then run the same
`build` gates, independent critics, rendered visual checks, flagged publish and SQL proofs as a
hand-authored batch. Internal model metadata stays out of `content.yaml`; provenance and usage stay
in run artifacts.

*Source: SubQ/Gemini proof-of-concept batch, 2026-12-04.*

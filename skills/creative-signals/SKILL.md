---
name: creative-signals
description: >-
  Gather real-world creative signals by web search for a generation plan, filtered to the lesson's
  maths, grade and school audience. Use at generate step 2b or when plans collide with existing questions.
argument-hint: "[grade] [lesson number] [how many questions]"
---

# Creative signals — real-world anchors for a plan (generate step 2b)

**Why this exists.** Plans written from the lesson alone drift to the lesson's own stories and task chains,
and the plan critic then replaces 4–6 lines in ten (logbook, 2026-10 runs). A question built on a real fact
gets a context nobody has used, and — if the task comes from the data's own shape — a task chain nobody has
used. The dedup step ([generate §Copy check](../generate/SKILL.md#copy-check)) is unchanged: signals make a
collision rare, they never excuse one.

**Who does it.** The writer, after reading the scope card's teaching text (step 2) and before sketching
`plan-items.yaml` (step 3). Signals are outside the corpus, so they do not break the blind-writer rule.
Never paste card examples, exercises or live rows into a search.

## 1. Budget (lean runs)

These per-question chain rules are for Quick runs. On the [scaled path](../generate/SKILL.md#scaled-run-families),
filter fresh signals for every run context before the family plan critique. Capture the source URL and
a stable lowercase topic key (2–80 characters; lowercase letters, digits and hyphens, starting with a
letter or digit). S# labels are only local to a run. Do not reuse a family's topic key, even with a
different source URL. The approved reasoning chain is shared, not the story.

- About **6 web searches and 4 page reads** for a 10-question batch, one pass, no re-searching later rounds.
- Collect **12–15 candidates**, keep **at least one per planned question** (a signal may feed two questions
  only if their task chains differ).
- **No two lines in a batch share a task chain.** Reusing one signal for two lines is the commonest way to repeat a chain ("halve the span, then mirror a distance" told in two stories). Before running `similar`, write each line's abstract operation chain beside it and compare the lines pairwise.
- Spread a batch across **at least 3 categories** and use **at least 3 Sri Lankan signals** in ten.

## 2. Signal categories

Start from the lesson's maths, then ask which real situation naturally contains that maths.

| Category | Look for (examples, not a list to copy) |
|---|---|
| News — Sri Lankan and international, current and past | infrastructure openings (expressways, bridges, ports), school and exam calendars, weather and monsoon rainfall, new bus or train services, world records |
| History and anniversaries | events falling in this month or term (today's date, Asia/Colombo), ancient Sri Lankan engineering (tanks, stupas, Sigiriya), inventions, famous journeys |
| Sports statistics | cricket (Sri Lanka scorecards, run rates, overs, World Cup records), Olympics and Asian Games results, athletics times, netball, volleyball |
| Science and space | launches and missions, eclipses and meteor showers visible from Sri Lanka, planet facts, animal speeds, the human body, scientific records |
| Sri Lankan geography, environment and culture | festivals (Avurudu, Vesak, Poson, Esala Perahera, Deepavali, Christmas, Ramazan), landmarks (Sigiriya, Sri Pada, Ruwanweliseya, Galle Fort), rivers and mountains, rainforests and wildlife (Sinharaja, Yala, elephants, turtles), agriculture (tea, paddy, coconut, rubber, cinnamon), economy (exports, tourism, fishing) |
| Technology and everyday life | mobile data packs, electricity units on a bill, bus and train fares, cooking and recipes, phone battery and screen time, solar panels, recycling |

## 3. Keep a signal only if it passes all four

1. **Maths fit.** The lesson's section concept appears in the data itself (a Mass lesson → tea leaves weighed
   at a factory; a Time lesson → a train timetable or a launch countdown). A signal that only decorates the
   story fails.
2. **Grade fit.** The numbers can be made friendly for the grade without lying (§4), the reading level fits, and
   the data does not need anything on the card's `not_taught` list (negative numbers, percentages, large
   numbers, decimals — whatever the card refuses).
3. **School-appropriate.** Neutral and safe for a 10–17-year-old and their teacher. Drop: deaths, injuries and
   casualty counts; war, terror, crime; party politics, elections and politicians; claims that compare religions or
   ethnic groups (a festival as a cultural event is fine); gambling and betting; alcohol and tobacco; brand
   advertising; private people's data. Named living people only for neutral sports or science achievements.
4. **Verifiable.** You read the number on a source page (news site, official body, encyclopaedia) and record the
   URL and its date. No source → not a signal.

## 4. Honest numbers

- A stem stays **self-contained**: every number the student needs is in the stem. The signal gives the context,
  never required outside knowledge.
- State a real figure as fact only when it is the sourced value, or a clearly rounded one ("about 2 200 m high").
- When the arithmetic needs other numbers, change the framing, not the facts: "A school group visits
  Sigiriya …", "Suppose a shop sells …". Never present an invented statistic as real. ([T155](../../docs/traps/authoring.md#t155))
- "Current" news: check the event date against the run date; do not use an event whose result is still open.
- Sinhala names of places and festivals are the everyday Sinhala ones (සීගිරිය, පොසොන්); units stay English
  symbols after numbers (T150).

## 5. Write `$A/signals.md`

One table, written before any plan line:

```
| S# | category | fact (one line, with its numbers) | source URL · date read | lesson section fit | grade fit / not_taught check | safe |
```

Then a line `searches: N · page reads: M · kept: K of C`.

## 6. Anchor each plan line, and add the creativity rubric

- **Let the data choose the task, not only the story.** Ask what a person in that situation would really need
  to work out (a scorer: overs left at the required rate; a tea factory: how many bags from a day's plucking;
  a launch team: the time in Sri Lanka). A lesson exercise retold with a cricket story is still a copy
  (Copy check), so the chain must come from the signal.
- Every plan line in `notes.md` carries `signal: S<k>` and the rubric:
  `· students: <why it is interesting to a student> · teachers: <what it adds for a teacher — a link to
  another subject, a real-world habit, a common misconception>`.
- Every item in `plan-items.yaml` carries `signal: S<k>` (the `similar` tool and `dedup-sheet.py` ignore it; the
  plan critic reads it).
- A line with no fitting signal is not filled with a generic context: drop it, or take the next thin lesson
  ([Room left and stop rule](../generate/SKILL.md#room-left-and-stop-rule)).

## 7. What the plan critic checks

The plan critic reads `signals.md` with the plan ([`qgen-critic` §8](../../agents/qgen-critic.md)): every line
cites a kept signal, the plan uses the fact honestly (§4), the signal is school-appropriate (§3.3) and in scope
(§3.2). A missing, misused or unsafe signal is a REPLACE, like a copied chain.

## 8. Description depth by grade

Use the story to make the student identify the givens and their relationship, not to pad a bare calculation.
Use equivalent depth in Sinhala and English; lay out one idea per paragraph.

| Grade | English prose floor | What the student should read and model |
|---|---:|---|
| 6 | 21 | Two or three short sentences about a familiar activity, with concrete givens and one clear goal. |
| 7 | 24 | A slightly fuller everyday situation: who needs the answer and one condition that matters. |
| 8 | 27 | A recognisable setting with linked givens or a small data display to interpret. |
| 9 | 30 | A developed situation with a clear purpose and linked conditions; the student selects relevant givens. |
| 10 | 33 | At least two prose paragraphs; relate multiple facts or representations before deciding what to calculate. |
| 11 | 36 | At least two prose paragraphs in an O/L Paper II-style setup: establish a purpose, explain how the givens or a constraint arise, then pose a task that requires modelling the situation. |

`run-gates.py build --grade N` checks both languages; `--exam ol|al` uses the G11 rules.
Hard questions add 8 to the [English floor](../../tools/description-depth.yaml).
These floors are minimums for scenario content, not targets for sentence length. Keep Sinhala natural
and easy to read: one idea per short sentence, with no padding.
Sinhala uses whitespace tokens and needs at least 60% of the adjusted floor and 50% of the English
token count, rounded up. In each language at least 60% of its floor must be distinct words, and
no single word may account for more than 20% of prose tokens. Maths, numerals, tables, list items,
and inline code do not count. Write Sri Lankan prices as `Rs. 50`, not bare dollar-prefixed amounts;
dollar signs delimit maths.

For each language, the gate compares stems alone and stems with nested part text. It fails at ≥0.85
ordered prose-token similarity or a shared run of at least eight tokens in the setup. Final task
paragraphs and standard instructions are not checked for shared runs. For multipart questions from
the same family, `stem_quality.py` and `family-expand.py` also compare matching sub-part labels
(`a`, `b`, `a.i`, …) in both English and Sinhala after masking maths and numerals, blocking identical
templates and ≥0.80 near-identical phrasing on parts with four or more prose tokens. The family expander
also checks the per-run raw contexts and part text after masking math and normalizing slots, then
compares new stems with the family's stored stems in both languages. These checks
catch reskins, not every paraphrase. A critic checks grade fit and genuine differences in setting,
purpose, sub-part wording and characters. An Easy question can have a short reasoning chain without being context-free.

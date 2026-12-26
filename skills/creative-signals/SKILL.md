---
name: creative-signals
description: >-
  Gather real-world creative signals by web search for a generation plan, filtered to the lesson's
  maths, grade and school audience. Use at generate step 2b for plan lines whose spark is a signal.
argument-hint: "[grade] [lesson number] [how many questions]"
---

# Creative signals — real-world anchors for a plan (generate step 2b)

**Why this exists.** Plans written from the lesson alone drift to the lesson's own stories and task chains,
and the plan critic then replaces 4–6 lines in ten (logbook, 2026-10 runs). A question built on a real fact
gets a context nobody has used, and — if the task comes from the data's own shape — a task chain nobody has
used. A signal is one of several [sparks](../task-map/SKILL.md#3-choose-squares-then-sparks-step-3), not a requirement:
choose the task from the task map first. The dedup step ([generate §Copy check](../generate/SKILL.md#copy-check)) is
unchanged: a new fact alone does not make a new question.

**Who does it.** The writer, after reading the scope card's teaching text (step 2) and before sketching
`plan-items.yaml` (step 3). Signals are outside the corpus, so they do not break the blind-writer rule.
Never paste card examples, exercises or live rows into a search.

## 1. Budget (lean runs)

- Collect **≈1.6×N candidates** (N = planned lines whose spark is `signal`; N=10 → ~16), counting the bank draw toward
  the quota. Keep **at least one distinct passing signal per signal line**.
- About **6 web searches and 4 page reads per 10 signal lines** without a bank draw; scale that budget
  to the shortfall after drawing. One pass, no re-searching later rounds.
- **No two lines in a batch share a task chain.** Reusing one signal for two lines is the commonest way to repeat a chain ("halve the span, then mirror a distance" told in two stories). Before running `similar`, write each line's abstract operation chain beside it and compare the lines pairwise.
- With 3 or more signal lines, spread them across **at least 3 categories**, and make **about a third or more Sri Lankan**.

## 2. Signal categories

Start from the lesson's maths, then ask which real situation naturally contains that maths.

| Category | Familiarity | Look for (examples, not a list to copy) |
|---|---|---|
| News — Sri Lankan and international, current and past | **risky** — niche news, urban-only projects and fast-moving events fail §3.5; keep only stories every student plausibly heard of (a national event, the monsoon, a train service) | school and exam calendars, weather and monsoon rainfall, bus or train services, major national events, world records |
| History and anniversaries | **mostly safe** — ancient Sri Lankan engineering and festivals are taught and celebrated island-wide; a foreign event needs care | events falling in this month or term (today's date, Asia/Colombo), ancient Sri Lankan engineering (tanks, stupas, Sigiriya), inventions, famous journeys |
| Sports statistics | **mostly safe** — cricket and school sports reach every village; niche leagues and foreign formats are risky | cricket (Sri Lanka scorecards, run rates, overs, World Cup records), athletics times, netball, volleyball, elle |
| Science and space | **risky** — missions, apparatus and technical processes usually need background the stem must then carry | eclipses and meteor showers visible from Sri Lanka, planet facts from the syllabus, animal speeds, the human body |
| Sri Lankan geography, environment and culture | **safe** — the home ground of every student | festivals (Avurudu, Vesak, Poson, Esala Perahera, Deepavali, Christmas, Ramazan), landmarks (Sigiriya, Sri Pada, Ruwanweliseya, Galle Fort), rivers and mountains, rainforests and wildlife (Sinharaja, Yala, elephants, turtles), agriculture (tea, paddy, coconut, rubber, cinnamon), economy (exports, tourism, fishing) |
| Technology and everyday life | **safe if ordinary** — bills, fares, recipes and markets reach everyone; the newest apps or gadgets do not | electricity units on a bill, bus and train fares, cooking and recipes, market prices, solar panels, recycling |

## 3. Keep a signal only if it passes all five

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
5. **Universal familiarity.** A **rural Sri Lankan student** with no exposure to city life, the latest
   news or new technology must be able to picture the setting at once. Prefer everyday familiar settings
   (school, village, farming, markets, buses and trains, festivals, cricket, nature). Drop a signal
   whose context depends on niche news, urban-only experiences or technical background — or keep it only
   when the stem can state everything needed in plain words. Difficulty must come from the mathematics,
   never from unfamiliar world knowledge.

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
| S# | category | fact (one line, with its numbers) | source URL · date read | lesson section fit | grade fit / not_taught check | safe | key | Sri Lankan | freshness |
```

Then a line `searches: N · page reads: M · kept: K of C`.

Put only §3 passes in this table, with `yes` in `safe`. Use the §2 category names (shorten the news
name to `news`), an ISO date (`YYYY-MM-DD`), and `yes` or `no` under `Sri Lankan`. Keep the
drawn key unchanged; for a new signal, supply a stable key or leave it blank to derive it from the fact.
For hand-authored questions, supply the key explicitly and copy it into the question's `signal_key`.
Keep the first seven columns in order, and give each row a distinct S# across drawn and new signals.

Before sketching, run `python3 tools/signal-bank.py bank --signals "$A/signals.md" --grade <g> --lesson <NN>`
to store all passing candidates, not just the ones that will be used. Exclude keys reported as
unavailable from the plan (fill the shortfall if necessary). If the bank is unavailable, record that
in RUN.md and continue with web signals.

## 6. Anchor each plan line, and add the creativity rubric

- **Let the data choose the task, not only the story.** Ask what a person in that situation would really need
  to work out (a scorer: overs left at the required rate; a tea factory: how many bags from a day's plucking;
  a launch team: the time in Sri Lanka). A lesson exercise retold with a cricket story is still a copy
  (Copy check), so the chain must come from the signal.
- Every signal line in `notes.md` carries `signal: S<k>`, and every plan line carries the rubric:
  `· students: <why it is interesting to a student> · teachers: <what it adds for a teacher — a link to
  another subject, a real-world habit, a common misconception>`.
- Every signal item in `plan-items.yaml` carries `spark: signal` and `signal: S<k>` (the `similar` tool and `dedup-sheet.py` ignore it; the
  plan critic reads it).
- A line with no fitting signal takes another spark ([task-map §3](../task-map/SKILL.md#3-choose-squares-then-sparks-step-3)).
  Never attach a signal that only decorates it.

## 7. What the plan critics check

The plan critic reads `signals.md` with the plan ([`qgen-critic` §8](../../agents/qgen-critic.md)): every signal
line cites a kept signal, the plan uses the fact honestly (§4), the signal is school-appropriate (§3.3) and in scope
(§3.2). A missing, misused or unsafe signal is a REPLACE, like a copied chain.
Separately, the [`qgen-accessibility-critic`](../../agents/qgen-accessibility-critic.md) judges §3.5 on every
plan line before authoring: a line whose setting needs outside knowledge, or whose facts are not all
stated in the stem, is REPLACE.

## 8. Question description length

Use the story to make the student identify the givens and their relationship, not to pad a bare calculation.
Use equivalent depth in Sinhala and English; lay out one idea per paragraph.

| Profile | English stem prose target | Wording |
|---|---:|---|
| Small (default) | Up to 25 words | Short, plain and direct. State the givens and task without extra background. |
| Medium | 26–45 words | Add moderate context, such as why the quantities matter or how a condition arises. |
| Large | 46–75 words | Allow an O/L-style setup with a purpose and linked conditions, in short, clear paragraphs. |

Use the same level of detail and clarity in natural Sinhala, not a matching word count. Never omit
necessary information or add filler to hit a target. The level is independent of grade, exam and
mathematical difficulty: Small can still require Hard reasoning. Build warns on the English prose
target; critics judge the wording in both languages. Maths, numerals, tables, list items,
and inline code do not count. Write Sri Lankan prices as `Rs. 50`, not bare dollar-prefixed amounts;
dollar signs delimit maths.

For each language, the gate compares stems alone and stems with nested part text. It fails at ≥0.85
ordered prose-token similarity or a shared run of at least eight tokens in the setup. Final task
paragraphs and standard instructions are not checked for shared runs. Across multipart questions
that share a `mechanic` key, `stem_quality.py` also compares matching sub-part labels (`a`, `b`,
`a.i`, …) in both English and Sinhala after masking maths and numerals, blocking identical
templates and ≥0.80 near-identical phrasing on parts with four or more prose tokens. These checks
catch reskins, not every paraphrase. A critic checks grade fit and genuine differences in setting,
purpose, sub-part wording and characters. An Easy question can have a short reasoning chain without being context-free.

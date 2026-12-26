---
name: task-map
description: >-
  Choose what a new question asks before choosing its story: map which skill × way-of-asking squares a
  lesson's existing questions already fill, plan from the free squares, then pick a spark (a sourced
  signal, everyday life, a puzzle, a common mistake, pure maths, or a link to an earlier lesson).
  Use at generate steps 2a–3.
argument-hint: "[grade] [lesson number]"
---

# Task map — pick the task first, then the story (generate steps 2a–3)

**Why this exists.** A question is a copy when its steps match an existing question, whatever its story
([Copy check](../generate/SKILL.md#copy-check)). A fresh story cannot make old steps new, so start from a
way of asking that the lesson has not used, and check its steps against those already used. The map steers the plan. It never replaces the copy check: a
free square is not proof of a new question, and a used square is not proof of a copy.

## 1. The moves menu

A **move** is the way a part makes the student think.

| Move | The student… |
|---|---|
| `forward` | works from the given data to the result in the usual direction |
| `reverse` | is given the result and finds the starting data |
| `fix-mistake` | finds the wrong step in someone's working and corrects it |
| `judge-claim` | decides whether a statement is true and gives the reason |
| `compare` | works out two options and chooses or measures the difference |
| `missing-left` | finds what is missing, left over or still needed |
| `read-data` | takes the numbers from a table, chart or figure first |
| `make-example` | makes an example that fits stated conditions |

Use `make-example` only when the conditions fix the answer or `check:` can test every correct answer.
Use `read-data` only when the data display is part of the task, not decoration. A small table in the stem counts.

## 2. Build the map (step 2a)

The writer never reads live rows or the card's examples and exercises, so an independent
[`qgen-task-mapper`](../../agents/qgen-task-mapper.md) labels them. Paths only (T25).

1. Build the sheet without a plan:
   `python3 tools/dedup-sheet.py --grade <g> --card <key>=<NN> --out "wt/<topic>/critic/map-sheet.md"`.
2. Give the mapper that sheet, the scope-card and lesson-file paths and the output path `$A/task-map.yaml`.
3. `python3 tools/task-map.py render --map "$A/task-map.yaml" --sheet "wt/<topic>/critic/map-sheet.md"
   --out "$A/task-map.md"` → exit 0. It fails when any live row or card item has no square or no steps.

The writer reads **only `task-map.md`**: skills, moves, counts and the steps already used, with no source text. Never open the
sheet or `task-map.yaml` as the writer. If the mapper cannot run, record that in `RUN.md` and plan from the menu alone.

**`nearly full`** (80% or more of the possible squares used) is a prompt to apply the
[Room left and stop rule](../generate/SKILL.md#room-left-and-stop-rule), not a relaxation of the copy check.

## 3. Choose squares, then sparks (step 3)

1. Pick a free square for each planned line. Use a used square only with a stated difference in the steps.
2. Write the line's steps in the same abstract form as the map's **Steps already used** list, then compare it with
   **every** entry. Neighbouring skills overlap, so the same steps can sit on another square. If they match, change the
   task. An extra small step, a swapped order or scaled numbers is still a match. A one-step entry is a building
   block: it may be a supporting part, never the main one.
3. Aim for at least four moves in a batch of ten, no move on more than a third of the lines, and no two lines on the
   same square.
4. Keep the band. A move sets the kind of thinking, not the level. Rate `reverse`, `compare` and `judge-claim` like
   this (owner ruling 2026-12-26):
   - **R** (Easy): the lesson teaches the step, and the part is one idea in at most two computation steps with no
     written reason.
   - **M**: the lesson teaches the step being undone, compared or tested, and any reason is one short calculation.
   - **H**: the student must find an unfamiliar method.

Then pick the **spark**, the idea that gives the question its setting:

| Spark | Use it for | Rules |
|---|---|---|
| `signal` | a real fact worth knowing | sourced and kept in `signals.md` ([creative-signals](../creative-signals/SKILL.md)); cite `signal: S<k>` |
| `everyday` | school, home, farm, market, bus, games | no source needed; all numbers are invented and plausible. The likeliest spark to repeat old steps: check step 2 twice |
| `puzzle` | a game, pattern or riddle | state every rule in the stem |
| `mistake` | a wrong answer students really give | the mistake must be plausible, and the working must show why it is wrong |
| `pure` | numbers, shapes or expressions with no story | keep it when a story would only decorate |
| `link` | an earlier lesson used inside this one | name it as `link: G<g> <lesson title>`; the solution must use it; it must come from a lower grade or an earlier lesson, and stay inside `not_taught` |

- **Without a source, claim nothing.** Outside `signal`, never state a figure as a real-world fact about a named
  place, event, team or person. Use an ordinary setting ("A shop packs…") or "Suppose…" ([T155](../../docs/traps/authoring.md#t155)).
- Every spark must pass creative-signals §3's checks for maths fit, grade fit, school-appropriateness and
  familiarity. Only the source check is limited to `signal`.
- Mix the sparks: no single spark for more than half of a batch.
- "Imagine" and "suppose" mark invented numbers honestly. They do not make a question new.

Write `skill`, `move`, `steps` and `spark` (plus `signal` or `link` when used) on every item of a handwritten `plan-items.yaml`. For a
multi-part question, label the part that carries its main idea (usually the last M part). Then run
`python3 tools/task-map.py check --map "$A/task-map.yaml" --plan "$A/plan-items.yaml"`.
`check` tests the labels, not novelty, the band or stem length. Fix every FAIL. Answer every WARN in the plan line's `differs because` note.
It warns when `steps` match a used entry word for word; a reworded repeat is still yours to catch.

Do not run `check` on a Gemini-drafted pool (`EXTERNAL_LLMS=Yes`): its items carry `task_chain` and a signal, not these
labels. Compare each `task_chain` with **Steps already used** yourself.

## 4. Limits

- The labels are one reader's judgment, and the skill list sets the number of squares. Compare squares within one map,
  never totals between maps. The plan critic still compares every line with every source item.
- External drafting (`EXTERNAL_LLMS=Yes`) still needs a signal for every candidate; its tools read `signals.md`.
- Keep maps in the run directory. This repository is public, and a map contains production question ids.

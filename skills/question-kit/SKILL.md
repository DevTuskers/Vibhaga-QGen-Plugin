---
name: question-kit
description: >-
  Generate questions for a lesson that has a question kit, or write the kit for a lesson that has none.
  Lessons without a kit, proofs and constructions use `generate`.
---

# Question kits

A kit is written once per lesson. After that, questions come from `tools/question-kit.py`, with no signals,
task maps or similarity checks. Kits are private: they live in
`Vibhaga-Docs/question-generation/kits/grade-NN/LNN-<slug>/`, never in this public repository.

| File | Holds |
|---|---|
| `kit.py` | skills (what is asked), their number spaces, and the bilingual wordings |
| `live.json`, `textbook.json` | the numbers of each question in the bank and of each exercise item: `{"numbers": […]}` |
| `ledger.json` | every question already drawn and published |

## Draw questions

```bash
T=tools/question-kit.py; K=<path to kit.py>
python3 $T count $K                              # what is left
python3 $T draw $K --n 50 --seed <new number> --run <run>
python3 tools/run-gates.py build <run> --medium english --grade <N> --card L<NN>=<NN> --rubric by-band
```

1. If the bank has new questions for the lesson, write `live.json` again first (see *Write a kit*, step 1).
2. Fix a gate failure **in the kit**, never in `content.yaml`, then draw again.
3. Look at the contact sheet and read the batch once in both languages.
4. Publish as in `generate`: **flagged for review**, then the SQL proofs and `embeddings-refresh`. In a cloud session, the
   Admin env file must also hold `CF_ACCESS_CLIENT_ID` and `CF_ACCESS_CLIENT_SECRET`, or every admin call returns 403.
5. Run `question-kit.py commit $K --run <run> --batch <session id>` and commit `ledger.json`.

Use a new seed for every batch: the seed is part of the question IDs.

## Write a kit

Read the lesson's Essentials note and In-Depth guide, its scope card (`not_taught` is a hard limit) and the corpus
lesson. Copy the shape of the Grade 7 Lesson 4 kit.

1. Collect the numbers already used: `question-kit.py numbers $K --bank <bank.json> --lesson <corpus lesson> --near <the
   same topic in the grades below and above>`. `bank.json` is a list with one string per bank question of the lesson:
   `questions.question_text_english` and its `sub_questions.text_english` (join on `question_id`, lesson in `lesson_ids`).
   A story's expression stands only in `answers` and `sub_answers` (`approach_english`), so read those too.
2. Turn the note's can-do list, methods, stories and common mistakes into 25–40 skills.
3. Give each skill a **fingerprint** (`core`): the operation and its numbers, without the story. Skills that do the
   same arithmetic share it, such as `["lcm", 12, 20]` for both a bus story and a bare LCM. `draw` blocks a core when one
   bank or textbook item holds all its numbers. That is too strict for small numbers: use a string (`"5^3"`), which
   is not checked, and leave out of `space` what the lesson and the bank already ask.
4. Write `truth` by brute force. It must not use the method in the explanation, so that one wrong idea cannot
   pass twice. It returns one answer per part, in the same order for every scene.
5. Write at least two scenes per skill: whole sentences in each language, a different situation, and differently
   worded parts. Never build a Sinhala sentence from word fragments.
   The explanation of a story first says why the story needs that operation. The story itself states every condition
   the answer depends on, and no number choice makes a part empty (a single answer to "give all", a count of 1).
   Let the numbers decide which option, person or line is right, and mix yes and no, so that no answer can be guessed.
6. Easy: 1–3 parts, all `R`. Medium: 2–4 parts with an `M`. Hard: `R`, `M`, `H`. Aim for 35/45/20 percent of the
   skills. Use only numbers that a student can work with: a lesson may hold fewer than 10,000 questions.
7. Use `only=` so that a story gets realistic numbers.
8. Add pictures where the lesson uses them (`tools/kit_figures.py` or a template).
9. Run `audit --per-scene 300`, then draw every wording at once (`--n` = scenes) and run the gates as in *Draw
   questions*, with two seeds.
10. Have a critic who did not write the kit read `sample` in both languages. One flaw repeats in every draw.
11. Give the owner the `sample` file. A kit is approved by the owner, not by an agent.

Proofs, constructions and other work that numbers cannot vary stay with `generate`.

What the gates refuse most often:

- **Terms:** an ordinary English word that is also a maths term ("time", "side", "sum") needs the dictionary's Sinhala
  term, or another English word. "This time" and "side by side" fail too.
- **Units:** the Sinhala text keeps the symbol (`$5$ km`).
- **Length:** 180 characters for an approach or final paragraph, 240 for a stem or part.
- **Similar stems:** stems are compared without their numbers, so two bare "Simplify …" stems collide.
- **`check`:** arithmetic that proves the answer, or `none — <reason>` when nothing computes. For an answer that is an
  expression or a choice, `ans` and `truth` hold its value or a key word.

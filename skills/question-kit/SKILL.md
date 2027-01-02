---
name: question-kit
description: >-
  Generate questions for a lesson from its question kit, or write the kit for a lesson that has none.
  PILOT: use only when the owner asks for a kit. Every other run uses `generate`.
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

1. Add questions published since the last draw to `live.json` first.
2. Fix a gate failure **in the kit**, never in `content.yaml`, then draw again.
3. Look at the contact sheet and read the batch once in both languages.
4. Publish as in `generate`: **flagged for review**, then the SQL proofs and `embeddings-refresh`. In a cloud session, the
   Admin env file must also hold `CF_ACCESS_CLIENT_ID` and `CF_ACCESS_CLIENT_SECRET`, or every admin call returns 403.
5. Run `question-kit.py commit $K --run <run> --batch <session id>` and commit `ledger.json`.

Use a new seed for every batch: the seed is part of the question IDs.

## Write a kit

Read the lesson's Essentials note and In-Depth guide, its scope card (`not_taught` is a hard limit) and the corpus
lesson. Copy the shape of the Grade 7 Lesson 4 kit.

1. Turn the note's can-do list, methods, stories and common mistakes into 25–40 skills.
2. Give each skill a **fingerprint** (`core`): the operation and its numbers, without the story. Skills that do the
   same arithmetic share it, such as `["lcm", 12, 20]` for both a bus story and a bare LCM.
3. Write `truth` by brute force. It must not use the method in the explanation, so that one wrong idea cannot
   pass twice.
4. Write at least two scenes per skill: whole sentences in each language, a different situation, and differently
   worded parts. Never build a Sinhala sentence from word fragments.
5. Easy: 1–3 parts, all `R`. Medium: 2–4 parts with an `M`. Hard: `R`, `M`, `H`.
6. Use `only=` so that a story gets realistic numbers.
7. Add pictures where the lesson uses them (`tools/kit_figures.py` or a template).
8. Run `audit`, then draw every wording at once (`--n` = scenes) and pass all gates with two seeds.
9. Have a critic who did not write the kit read `sample` in both languages. One flaw repeats in every draw.
10. Give the owner the `sample` file. A kit is approved by the owner, not by an agent.

Proofs, constructions and other work that numbers cannot vary stay with `generate`.

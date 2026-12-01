-- vibhaga-qgen — ready-made read-only queries (W5).
--
-- Run with psql variables, e.g.
--   psql "$CONTENT_DB_URL" -v lesson_id=<uuid> -f queries.sql          (then pick the block you need)
-- or paste one block into a SQL console, replacing each :'name' / :name placeholder by hand.
-- Every block is a single SELECT: nothing here writes, and nothing selects a secret or a token value.
-- Column names checked against information_schema on 2026-09-30 (questions.lesson_ids is uuid[],
-- sub_questions.sub_question_id is the part key, auth.refresh_tokens.user_id is varchar).
-- Q4 columns checked 2026-10-02 (lessons.sort_order, sub_answers.sub_question_id, answers/sub_answers.diagram_dsl).
-- Which database each block targets is stated in its header. Hosts and project refs are NOT in this
-- public file: see Vibhaga-Docs AGENTS.md § "Onboarding-tool verification" for the project.
-- Blocks Q2, Q2b and Q3 are run non-interactively by `tools/sql-proof.py` (read-only; exits on the `ok` column).
-- Block Q5 (columns checked 2026-11-24: lesson_notes.*, admin_audit_log.target_id is text) is run by `tools/note-proof.py`.


-- ============================================================================================
-- Q1 — Dedup by lesson                                              DATABASE: content
-- Variables: lesson_id (uuid).
-- Every question tagged with the lesson: drafts and published, flagged or not, papered or
-- paperless. Read the excerpt, then the full row, before judging a planned question a duplicate.
-- Zero rows is a real answer (the lesson has no questions yet), not an error — but check the
-- lesson id first: Q1a returns 1 when the lesson exists.
-- ============================================================================================

-- Q1a — the lesson exists (expect 1)
SELECT count(*) AS lesson_exists FROM lessons WHERE lesson_id = :'lesson_id'::uuid;

-- Q1b — the questions tagged with it
SELECT q.question_id,
       q.status,
       q.needs_human_review,
       q.source_paper_id IS NULL                         AS paperless,
       q.source_batch_id,
       q.question_number,
       cardinality(q.lesson_ids)                         AS lesson_count,
       (SELECT count(*) FROM sub_questions s WHERE s.question_id = q.question_id) AS parts,
       left(COALESCE(q.question_text_english, q.question_text_sinhala), 240) AS stem_excerpt
FROM questions q
WHERE :'lesson_id'::uuid = ANY (q.lesson_ids)
ORDER BY q.source_paper_id NULLS FIRST, q.source_batch_id, q.question_number, q.question_id;

-- Q1c — the full bilingual stem and every part tagged with the lesson
-- Variables: lesson_id (uuid). The caller wraps this query in BEGIN TRANSACTION READ ONLY … ROLLBACK.
SELECT jsonb_build_object(
         'question_id', q.question_id,
         'status', q.status,
         'needs_human_review', q.needs_human_review,
         'question_number', q.question_number,
         'stem_english', q.question_text_english,
         'stem_sinhala', q.question_text_sinhala,
         'parts', COALESCE((
           SELECT jsonb_agg(jsonb_build_object(
             'label', s.label,
             'sort_order', s.sort_order,
             'text_english', s.text_english,
             'text_sinhala', s.text_sinhala
           ) ORDER BY s.sort_order, s.sub_question_id)
           FROM sub_questions s
           WHERE s.question_id = q.question_id
         ), '[]'::jsonb)
       )::text
FROM questions q
WHERE :'lesson_id'::uuid = ANY (q.lesson_ids)
ORDER BY q.source_paper_id NULLS FIRST, q.source_batch_id, q.question_number, q.question_id;


-- ============================================================================================
-- Q2 — Post-publish proof for a playground session                  DATABASE: content
-- Variables: batch_id (uuid — the session id), expected (int — how many questions you published,
-- from your ledger).
-- One row. `ok` is true only when ALL of these hold:
--   * the session row exists and `questions` equals :expected (a count of 0 never passes, and a
--     partial landing never passes);
--   * every question is flagged (needs_human_review), status 'published', paperless
--     (source_paper_id IS NULL), and has the session's grade/exam/subject/medium;
--   * every question has a difficulty band;
--   * no answer and no sub-answer of any of its parts (nested parts included — every
--     sub_questions row carries question_id) has verified_by or verified_at set;
--   * every leaf has an answer: a question with no parts has an `answers` row, and every part with
--     no child part has a `sub_answers` row (unanswered_leaves = 0).
-- Every failing count is returned so a false `ok` says which invariant broke.
-- ============================================================================================

WITH b  AS (SELECT * FROM question_batches WHERE batch_id = :'batch_id'::uuid),
     q  AS (SELECT q.* FROM questions q WHERE q.source_batch_id = :'batch_id'::uuid),
     sq AS (SELECT s.* FROM sub_questions s JOIN q USING (question_id)),
     a  AS (SELECT a.* FROM answers a JOIN q USING (question_id)),
     sa AS (SELECT x.* FROM sub_answers x JOIN sq USING (sub_question_id)),
     r  AS (
       SELECT (SELECT count(*) FROM b)                                                    AS session_exists,
              (SELECT count(*) FROM q)                                                    AS questions,
              (SELECT count(*) FROM q WHERE q.needs_human_review IS NOT TRUE)             AS not_flagged,
              (SELECT count(*) FROM q WHERE q.status IS DISTINCT FROM 'published')        AS not_published,
              (SELECT count(*) FROM q WHERE q.difficulty_band IS NULL)                    AS no_band,
              (SELECT count(*) FROM q WHERE q.source_paper_id IS NOT NULL)                AS papered,
              (SELECT count(*) FROM q CROSS JOIN b
                WHERE q.grade   IS DISTINCT FROM b.grade   OR q.exam   IS DISTINCT FROM b.exam
                   OR q.subject IS DISTINCT FROM b.subject OR q.medium IS DISTINCT FROM b.medium) AS scope_mismatch,
              (SELECT count(*) FROM sq)                                                   AS parts,
              (SELECT count(*) FROM a)                                                    AS answers,
              (SELECT count(*) FROM a  WHERE a.verified_by  IS NOT NULL OR a.verified_at  IS NOT NULL) AS signed_answers,
              (SELECT count(*) FROM sa)                                                   AS sub_answers,
              (SELECT count(*) FROM sa WHERE sa.verified_by IS NOT NULL OR sa.verified_at IS NOT NULL) AS signed_sub_answers,
              (SELECT count(*) FROM q
                WHERE NOT EXISTS (SELECT 1 FROM sq WHERE sq.question_id = q.question_id)
                  AND NOT EXISTS (SELECT 1 FROM a  WHERE a.question_id  = q.question_id))
            + (SELECT count(*) FROM sq
                WHERE NOT EXISTS (SELECT 1 FROM sq c WHERE c.parent_sub_question_id = sq.sub_question_id)
                  AND NOT EXISTS (SELECT 1 FROM sa WHERE sa.sub_question_id = sq.sub_question_id)) AS unanswered_leaves
     )
SELECT r.*,
       (r.session_exists = 1 AND r.questions = :expected AND r.questions > 0
        AND r.not_flagged = 0 AND r.not_published = 0 AND r.no_band = 0
        AND r.papered = 0 AND r.scope_mismatch = 0
        AND r.signed_answers = 0 AND r.signed_sub_answers = 0 AND r.unanswered_leaves = 0) AS ok
FROM r;


-- ============================================================================================
-- Q2b — Bilingual completeness for a playground session           DATABASE: content
-- Variables: batch_id (uuid — the session id).
-- One row. `ok` is true only when every published string has both languages, where maths-only text
-- may be shared: a part text or a final with no Sinhala side is allowed (it is stored once in
-- `_english`, students of both media read it), but a stem and every approach need both sides.
WITH q  AS (SELECT q.* FROM questions q WHERE q.source_batch_id = :'batch_id'::uuid),
     sq AS (SELECT s.* FROM sub_questions s JOIN q USING (question_id)),
     a  AS (SELECT a.* FROM answers a JOIN q USING (question_id)),
     sa AS (SELECT x.* FROM sub_answers x JOIN sq USING (sub_question_id)),
     r  AS (
       SELECT (SELECT count(*) FROM q)                                                     AS questions,
              (SELECT count(*) FROM q  WHERE q.question_text_english IS NULL)              AS stem_no_english,
              (SELECT count(*) FROM q  WHERE q.question_text_sinhala IS NULL)              AS stem_no_sinhala,
              (SELECT count(*) FROM sq WHERE sq.text_english IS NULL)                      AS part_text_no_english,
              (SELECT count(*) FROM a  WHERE a.approach_english IS NULL)                   AS approach_no_english,
              (SELECT count(*) FROM a  WHERE a.approach_sinhala IS NULL)                   AS approach_no_sinhala,
              (SELECT count(*) FROM a  WHERE a.final_answer_english IS NULL)               AS final_no_english,
              (SELECT count(*) FROM sa WHERE sa.approach_english IS NULL)                  AS part_approach_no_english,
              (SELECT count(*) FROM sa WHERE sa.approach_sinhala IS NULL)                  AS part_approach_no_sinhala,
              (SELECT count(*) FROM sa WHERE sa.final_answer_english IS NULL)              AS part_final_no_english
     )
SELECT r.*,
       (r.questions > 0 AND r.stem_no_english = 0 AND r.stem_no_sinhala = 0 AND r.part_text_no_english = 0
        AND r.approach_no_english = 0 AND r.approach_no_sinhala = 0 AND r.final_no_english = 0
        AND r.part_approach_no_english = 0 AND r.part_approach_no_sinhala = 0 AND r.part_final_no_english = 0) AS ok
FROM r;

-- Q2c — staged family provenance persisted in the published batch
WITH expected AS (
  SELECT *
  FROM jsonb_to_recordset(convert_from(decode(:'expected_signals_b64', 'base64'), 'UTF8')::jsonb)
       AS e(question_id uuid, signal_source_url text, signal_key text)
), counts AS (
  SELECT count(*) AS signal_questions,
         count(*) FILTER (WHERE q.question_id IS NULL
                           OR q.signal_source_url IS DISTINCT FROM e.signal_source_url
                           OR q.signal_key IS DISTINCT FROM e.signal_key) AS signal_mismatches
  FROM expected e
  LEFT JOIN public.questions q
    ON q.question_id = e.question_id AND q.source_batch_id = :'batch_id'::uuid
)
SELECT *, (signal_mismatches = 0) AS ok FROM counts;

-- ============================================================================================
-- Q3 — Admin sign-out revocation proof for the actor             DATABASE: content
-- Variables: actor_id (uuid — the user id the tool signed in as; it prints it on logout).
-- The Admin Auth project is MERGED INTO the content project — there is ONE Supabase project now,
-- and public.question_batches lives on it, so the old wrong_project guard is gone. Its job is done
-- by actor_is_admin instead: the flag proves the actor is an ADMIN identity
-- (raw_app_meta_data->>'vibhaga_role' = 'admin'). A student uid is not revocation evidence for an
-- admin sign-out — it returns actor_exists = 1, actor_is_admin = 0 and reads NOT ok.
-- The counts come from qgen.q3(actor uuid) — a counts-only SECURITY DEFINER function owned by
-- postgres, installed once per skills/generate/SKILL.md step 11: RLS is enabled on auth.users /
-- auth.sessions / auth.refresh_tokens with NO policies, so a reader role (never BYPASSRLS) sees
-- zero rows and a direct count would lie "revoked".
-- Counts only — never a token value, an email, or a row's contents. `sessions` deliberately counts
-- EVERY row, expired ones included: a global logout deletes them all, so any surviving row means
-- "not revoked".
-- ============================================================================================

SELECT f.actor_exists, f.sessions, f.active_refresh_tokens, f.actor_is_admin,
       (f.actor_exists = 1 AND f.actor_is_admin = 1 AND f.sessions = 0 AND f.active_refresh_tokens = 0) AS ok
FROM qgen.q3(:'actor_id'::uuid) f;

-- ============================================================================================
-- Q4 — The critic's read of a playground batch                       DATABASE: content
-- Variables: batch_id (uuid — the session id).
-- Read-only input for agents/qgen-critic.md. Q4a is the session row (it plays the paper's role:
-- grade XOR exam, subject, medium) with its intended lessons resolved. Q4b is one row per question
-- in question_number order, every level nested as JSON: the question's own answers, and each part
-- with its parent id (rebuild the tree from parent_sub_question_id; depth ≤ 2) and its sub-answers;
-- diagram_dsl at every level; lesson_ids resolved to (sort_order = lesson number, name). Q4c lists
-- every OTHER question sharing a lesson with the batch — full stems plus part texts — for the
-- "not a copy" check. Q4d/Q4e (decision 0026) add each batch question's 5 nearest published neighbours in the
-- same pool by stored embedding — tagged or not — so a look-alike on another lesson is not missed. Each block emits ONE JSON object per line (newlines inside text are escaped),
-- so run it with `psql -X -A -t -v ON_ERROR_STOP=1` and parse line by line. For G6, a lesson's
-- sort_order is its lesson number × 10 (70 = lesson 07) — match the scope card by number AND name. All statuses are returned: a row unpublished back to draft is still shown,
-- with its status, so read the status column before judging.
-- ============================================================================================

-- Q4a — the session row (expect exactly 1 line)
SELECT to_jsonb(r) FROM (
SELECT b.batch_id, b.name, b.status, b.grade, b.exam, b.subject, b.medium, b.question_count,
       (SELECT jsonb_agg(jsonb_build_object('lesson_id', l.lesson_id, 'sort_order', l.sort_order,
                                            'name', l.name, 'name_sinhala', l.name_sinhala)
                         ORDER BY l.sort_order)
          FROM lessons l WHERE l.lesson_id = ANY (b.lesson_ids))       AS session_lessons
FROM question_batches b
WHERE b.batch_id = :'batch_id'::uuid) r;

-- Q4b — the batch, one JSON line per question, parts/answers nested
SELECT to_jsonb(r) FROM (
SELECT q.question_number, q.question_id, q.status, q.needs_human_review, q.is_multipart,
       q.grade, q.exam, q.subject, q.medium,
       (SELECT jsonb_agg(jsonb_build_object('lesson_id', l.lesson_id, 'sort_order', l.sort_order,
                                            'name', l.name, 'grade', l.grade, 'exam', l.exam)
                         ORDER BY l.sort_order)
          FROM lessons l WHERE l.lesson_id = ANY (q.lesson_ids))       AS lessons,
       cardinality(q.lesson_ids)                                        AS lesson_id_count,
       COALESCE(q.question_text_english, q.question_text_sinhala)       AS question_text,
       CASE WHEN q.question_text_english IS NOT NULL
            THEN q.question_text_sinhala END                           AS question_text_sinhala,
       q.question_text_english                                         AS question_text_english,
       q.question_text_sinhala                                         AS stem_sinhala,
       q.diagram_dsl,
       (SELECT jsonb_agg(jsonb_build_object('answer_id', a.answer_id, 'approach', COALESCE(a.approach_sinhala, a.approach_english),
                                            'final_answer_latex', COALESCE(a.final_answer_sinhala, a.final_answer_english),
                                            'approach_english', a.approach_english, 'approach_sinhala', a.approach_sinhala,
                                            'final_answer_english', a.final_answer_english, 'final_answer_sinhala', a.final_answer_sinhala,
                                            'diagram_dsl', a.diagram_dsl,
                                            'verified_by', a.verified_by, 'verified_at', a.verified_at)
                         ORDER BY a.created_at, a.answer_id)
          FROM answers a WHERE a.question_id = q.question_id)           AS answers,
       (SELECT jsonb_agg(jsonb_build_object(
                 'sub_question_id', s.sub_question_id, 'parent_sub_question_id', s.parent_sub_question_id,
                 'label', s.label, 'sort_order', s.sort_order, 'text', COALESCE(s.text_english, s.text_sinhala),
                 'text_sinhala', CASE WHEN s.text_english IS NOT NULL THEN s.text_sinhala END,
                 'text_english', s.text_english, 'part_text_sinhala', s.text_sinhala, 'diagram_dsl', s.diagram_dsl,
                 'sub_answers', (SELECT jsonb_agg(jsonb_build_object(
                                          'sub_answer_id', x.sub_answer_id, 'approach', COALESCE(x.approach_sinhala, x.approach_english),
                                          'final_answer_latex', COALESCE(x.final_answer_sinhala, x.final_answer_english),
                                          'approach_english', x.approach_english, 'approach_sinhala', x.approach_sinhala,
                                          'final_answer_english', x.final_answer_english, 'final_answer_sinhala', x.final_answer_sinhala,
                                          'diagram_dsl', x.diagram_dsl,
                                          'verified_by', x.verified_by, 'verified_at', x.verified_at)
                                        ORDER BY x.created_at, x.sub_answer_id)
                                   FROM sub_answers x WHERE x.sub_question_id = s.sub_question_id))
                         ORDER BY s.parent_sub_question_id NULLS FIRST, s.sort_order, s.label)
          FROM sub_questions s WHERE s.question_id = q.question_id)     AS parts
FROM questions q
WHERE q.source_batch_id = :'batch_id'::uuid) r
ORDER BY r.question_number, r.question_id;

-- Q4c — every other question tagged with a lesson the batch uses (dedup / not-a-copy), one JSON line each
SELECT to_jsonb(r) FROM (
SELECT q.question_id, q.source_batch_id, q.source_paper_id, q.status, q.question_number,
       COALESCE(q.question_text_english, q.question_text_sinhala)       AS question_text,
       (SELECT string_agg(s.label || ') ' || COALESCE(s.text_english, s.text_sinhala), ' | ' ORDER BY s.parent_sub_question_id NULLS FIRST, s.sort_order)
          FROM sub_questions s WHERE s.question_id = q.question_id)     AS part_texts
FROM questions q
WHERE q.source_batch_id IS DISTINCT FROM :'batch_id'::uuid
  AND q.lesson_ids && (SELECT coalesce(array_agg(DISTINCT t), '{}'::uuid[])
                         FROM questions x CROSS JOIN LATERAL unnest(x.lesson_ids) AS t
                        WHERE x.source_batch_id = :'batch_id'::uuid)
ORDER BY q.source_paper_id NULLS FIRST, q.source_batch_id, q.question_number, q.question_id) r;

-- Q4d — does the similarity table exist yet? (expect 1 line: t or f) — Vibhaga-DB 0024, decision 0026
SELECT to_regclass('public.question_embeddings') IS NOT NULL AND :'batch_id'::uuid IS NOT NULL;

-- Q4e — the 5 nearest PUBLISHED questions in the same pool, outside the batch, for each batch question (decision 0026), one JSON line per pair
-- Needs Q4d = t. A batch question with no vector (not refreshed yet) has no lines — run `playground-publish.py embeddings-refresh`.
-- Scores are cosine similarity and only rank; judge the TASK from question_text + part_texts. Untagged rows are included.
SELECT to_jsonb(r) FROM (
SELECT b.question_number AS for_question_number, n.rank, n.question_id, n.score, n.source_batch_id, n.source_paper_id,
       n.needs_human_review, n.lesson_names, n.question_text, n.part_texts
FROM questions b
JOIN question_embeddings be ON be.question_id = b.question_id
CROSS JOIN LATERAL (
  SELECT row_number() OVER (ORDER BY e.embedding <=> be.embedding)        AS rank,
         q.question_id, round((1 - (e.embedding <=> be.embedding))::numeric, 3) AS score,
         q.source_batch_id, q.source_paper_id, q.needs_human_review,
         (SELECT array_agg(l.name ORDER BY l.sort_order) FROM lessons l WHERE l.lesson_id = ANY (q.lesson_ids)) AS lesson_names,
         COALESCE(q.question_text_english, q.question_text_sinhala)       AS question_text,
         (SELECT string_agg(s.label || ') ' || COALESCE(s.text_english, s.text_sinhala), ' | ' ORDER BY s.parent_sub_question_id NULLS FIRST, s.sort_order)
            FROM sub_questions s WHERE s.question_id = q.question_id)     AS part_texts
    FROM question_embeddings e
    JOIN questions q ON q.question_id = e.question_id
   WHERE e.model = be.model AND q.status = 'published'
     AND q.source_batch_id IS DISTINCT FROM :'batch_id'::uuid
     AND q.subject IS NOT DISTINCT FROM b.subject AND q.grade IS NOT DISTINCT FROM b.grade AND q.exam IS NOT DISTINCT FROM b.exam
   ORDER BY e.embedding <=> be.embedding
   LIMIT 5) n
WHERE b.source_batch_id = :'batch_id'::uuid
ORDER BY b.question_number, n.rank) r;

-- ============================================================================================
-- Q5 — Lesson-note draft proof                                     DATABASE: content
-- Variables: lesson_id, note_id (uuid), version (int), actor_id (uuid — the admin that wrote it).
-- Read by tools/note-proof.py after a lesson-short-notes upload. One row: the note is a DRAFT at
-- the expected version with no verifier attribution, and an audit event (created or updated) by
-- the actor exists for that exact version. Counts and flags only — never the note bodies.
-- ============================================================================================

SELECT n.status, n.version,
       (n.verified_by IS NULL) AS no_verifier, (n.verified_at IS NULL) AS no_verification_time,
       a.audit_events, a.last_audit_id,
       (n.status = 'draft' AND n.version = :'version'::int AND n.verified_by IS NULL
        AND n.verified_at IS NULL AND a.audit_events >= 1) AS ok
FROM lesson_notes n
CROSS JOIN LATERAL (
  SELECT count(*) AS audit_events, (array_agg(l.audit_id ORDER BY l.created_at DESC))[1] AS last_audit_id
  FROM admin_audit_log l
  WHERE l.target_type = 'lesson_note' AND l.target_id = n.note_id::text
    AND l.admin_user_id = :'actor_id'::uuid AND l.payload->>'version' = n.version::text
    AND l.action IN ('lesson_note.created', 'lesson_note.updated')
) a
WHERE n.lesson_id = :'lesson_id'::uuid AND n.note_id = :'note_id'::uuid;

-- QF — all stored family stems and signal provenance, including drafts
WITH family AS (
  SELECT family_id, family_key, lesson_id
  FROM public.question_families
  WHERE family_id = NULLIF(:'family_id', '')::uuid
     OR (family_key = :'family_key' AND lesson_id = NULLIF(:'lesson_id', '')::uuid)
)
SELECT jsonb_build_object(
  'family_id', (SELECT family_id FROM family),
  'family_key', COALESCE((SELECT family_key FROM family), NULLIF(:'family_key', '')),
  'lesson_id', COALESCE((SELECT lesson_id FROM family), NULLIF(:'lesson_id', '')::uuid),
  'questions', COALESCE((
    SELECT jsonb_agg(jsonb_build_object(
      'question_id', q.question_id,
      'stem', q.question_text_english,
      'stem_si', q.question_text_sinhala,
      'parts', COALESCE((
        SELECT jsonb_agg(jsonb_build_object(
          'label', s.label,
          'text', s.text_english,
          'text_si', s.text_sinhala,
          'parts', COALESCE((
            SELECT jsonb_agg(jsonb_build_object(
              'label', c.label,
              'text', c.text_english,
              'text_si', c.text_sinhala
            ) ORDER BY c.sort_order, c.label)
            FROM public.sub_questions c
            WHERE c.parent_sub_question_id = s.sub_question_id
          ), '[]'::jsonb)
        ) ORDER BY s.sort_order, s.label)
        FROM public.sub_questions s
        WHERE s.question_id = q.question_id
          AND s.parent_sub_question_id IS NULL
      ), '[]'::jsonb),
      'signal_source_url', q.signal_source_url,
      'signal_key', q.signal_key
    ) ORDER BY q.question_id)
    FROM public.questions q
    JOIN family f ON q.family_id = f.family_id
  ), '[]'::jsonb)
) AS snapshot;

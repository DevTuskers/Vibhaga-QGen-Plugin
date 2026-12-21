#!/usr/bin/env python3
"""Draw, bank, and consume creative signals for a grade lesson."""

import argparse
import base64
import datetime as dt
import importlib.util
import json
import os
import re
import subprocess
import sys
import unicodedata
from pathlib import Path

import _admin_auth as auth
from publish import find_db_url
from signal_metadata import signal_metadata


def load_tool(name):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(f"{name}.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


pg_env_from_url = load_tool("critic-read").pg_env_from_url
signal_key_map = load_tool("llm-context").signal_key_map

CATEGORIES = (
    "news", "history and anniversaries", "sports statistics", "science and space",
    "sri lankan geography, environment and culture", "technology and everyday life",
)
HEADER = (
    "| S# | category | fact | source URL · date read | section fit | grade fit | safe "
    "| key | Sri Lankan | freshness |"
)
TRUTHY = {"yes", "pass", "safe", "true", "✓"}
FALSY = {"no", "false", ""}

SCOPE = """
    SELECT :'grade'::integer AS grade, :'lesson'::integer AS lesson_number
"""
DRAWABLE = """
    (s.status = 'unused' OR (
        s.status = 'consumed' AND s.consumed_at < now() - interval '2 months'
        AND (s.consumed_grade, s.consumed_lesson_number) <> (t.grade, t.lesson_number)
        AND NOT EXISTS (
            SELECT 1 FROM public.creative_signal_uses h
            WHERE (h.signal_id, h.grade, h.lesson_number) = (s.id, t.grade, t.lesson_number)
        )
    ))
"""
PAYLOAD = "convert_from(decode(:'payload', 'base64'), 'UTF8')::jsonb"

DRAW = f"""
    SET default_transaction_read_only = on;
    WITH target AS ({SCOPE}), drawn AS (
        SELECT s.signal_key, s.category, s.fact, s.source_url, s.source_date, s.section_fit,
               s.grade, s.lesson_number, s.sri_lankan, s.status = 'consumed' AS reused,
               row_number() OVER (ORDER BY
                   (s.grade = t.grade AND s.lesson_number = t.lesson_number) DESC,
                   (s.lesson_number = t.lesson_number) DESC, (s.grade = t.grade) DESC,
                   (s.status = 'unused') DESC, s.collected_at DESC, s.signal_key
               ) AS rank
        FROM public.creative_signals s CROSS JOIN target t
        WHERE {DRAWABLE}
        ORDER BY rank LIMIT :'limit'::integer
    )
    SELECT coalesce(jsonb_agg(to_jsonb(drawn) - 'rank' ORDER BY rank), '[]') FROM drawn;
"""

BANK = f"""
    WITH target AS ({SCOPE}), candidates AS (
        SELECT * FROM jsonb_to_recordset({PAYLOAD}) AS s(
            signal_key text, category text, fact text, source_url text, source_date date,
            section_fit text, sri_lankan boolean
        )
    ), inserted AS (
        INSERT INTO public.creative_signals
            (signal_key, category, fact, source_url, source_date, grade, lesson_number,
             section_fit, sri_lankan)
        SELECT signal_key, category, fact, source_url, source_date,
               :'grade'::integer, :'lesson'::integer, section_fit, sri_lankan
        FROM candidates
        ON CONFLICT (signal_key) DO NOTHING
        RETURNING id
    )
    SELECT jsonb_build_object(
        'inserted', (SELECT count(*) FROM inserted),
        'blocked', (SELECT coalesce(jsonb_agg(DISTINCT s.signal_key ORDER BY s.signal_key), '[]')
                    FROM candidates c JOIN public.creative_signals s USING (signal_key)
                    CROSS JOIN target t
                    WHERE s.source_url <> c.source_url OR ({DRAWABLE}) IS NOT TRUE)
    );
"""

CONSUME = rf"""
    BEGIN;
    WITH target AS ({SCOPE}), data AS (SELECT {PAYLOAD} AS body),
    requested AS (
        SELECT value::uuid AS question_id
        FROM data, jsonb_array_elements_text(body->'ids')
    ), candidates AS (
        SELECT c.*
        FROM data, jsonb_to_recordset(body->'candidates') AS c(
            signal_key text, source_url text, legacy_key text
        )
    ), matches AS (
        SELECT DISTINCT q.question_id, s.id
        FROM requested r
        JOIN public.questions q ON q.question_id = r.question_id AND q.status = 'published'
        JOIN candidates c ON q.signal_source_url = c.source_url
                         AND q.signal_key IN (c.signal_key, c.legacy_key)
        JOIN public.creative_signals s ON s.signal_key = c.signal_key AND s.source_url = c.source_url
    ), ready AS (
        SELECT m.*, (s.status = 'consumed' AND s.consumed_by_question_id = m.question_id
                     AND (s.consumed_grade, s.consumed_lesson_number) = (t.grade, t.lesson_number))
                     IS TRUE AS already_consumed
        FROM matches m JOIN public.creative_signals s ON s.id = m.id CROSS JOIN target t
        WHERE {DRAWABLE} OR (
            s.status = 'consumed' AND s.consumed_by_question_id = m.question_id
            AND (s.consumed_grade, s.consumed_lesson_number) = (t.grade, t.lesson_number)
        )
    ), updated AS (
        UPDATE public.creative_signals s SET
            status = 'consumed', consumed_at = now(), consumed_by_question_id = r.question_id,
            consumed_grade = t.grade, consumed_lesson_number = t.lesson_number
        FROM ready r CROSS JOIN target t
        WHERE s.id = r.id AND NOT r.already_consumed AND {DRAWABLE}
          AND (SELECT count(*) FROM matches) = (SELECT count(*) FROM requested)
          AND (SELECT count(*) FROM matches) = (SELECT count(DISTINCT question_id) FROM matches)
          AND (SELECT count(*) FROM matches) = (SELECT count(DISTINCT id) FROM matches)
          AND (SELECT count(*) FROM matches) = (SELECT count(*) FROM ready)
        RETURNING s.id, s.consumed_grade, s.consumed_lesson_number
    ), recorded AS (
        INSERT INTO public.creative_signal_uses (signal_id, grade, lesson_number)
        SELECT id, consumed_grade, consumed_lesson_number FROM updated
        RETURNING signal_id
    ), counts AS (
        SELECT (SELECT count(*) FROM recorded) AS updated,
               (SELECT count(*) FROM ready WHERE already_consumed) AS already,
               (SELECT count(*) FROM requested) AS requested,
               (SELECT count(*) FROM matches) AS matched,
               (SELECT count(DISTINCT question_id) FROM matches) AS questions,
               (SELECT count(DISTINCT id) FROM matches) AS signals
    ), outcome AS (
        SELECT updated, already,
               CASE WHEN matched <> requested OR questions <> requested OR signals <> requested
                    THEN 'mapping'
                    WHEN updated + already <> requested THEN 'not_drawable'
               END AS error
        FROM counts
    )
    SELECT jsonb_build_object('updated', updated, 'already', already, 'error', error) AS consume_result,
           error IS NULL AS consume_ok
    FROM outcome
    \gset
    \if :consume_ok
        COMMIT;
    \else
        ROLLBACK;
    \endif
    SELECT :'consume_result';
"""


def slugify(fact):
    normalized = unicodedata.normalize("NFKD", fact).encode("ascii", "ignore").decode()
    key = re.sub(r"[^a-z0-9]+", "-", normalized.lower()).strip("-")[:80].rstrip("-")
    if not key:
        raise ValueError("cannot derive a key from the fact; supply an explicit key")
    return key if len(key) > 1 else f"{key}-"


def parse_signals(text):
    legacy = {r["signal_id"]: r for r in signal_key_map(text)}
    rows, seen_ids = [], set()
    key_ids = {}
    columns = {}
    for line in text.splitlines():
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if cells[0] == "S#":
            columns = {name.casefold(): i for i, name in enumerate(cells)}
            continue
        if not re.fullmatch(r"S[1-9][0-9]*", cells[0]):
            continue
        sid = cells[0]
        if len(cells) < 7 or sid in seen_ids:
            raise ValueError(f"{sid}: expected a unique ID and all seven signal columns")
        seen_ids.add(sid)
        _, category, fact, source, section, _, safe = cells[:7]
        if safe.casefold() not in TRUTHY:
            continue

        def optional(name, default=""):
            index = columns.get(name)
            return cells[index] if index is not None and index < len(cells) else default

        category = category.casefold()
        if category not in CATEGORIES or not fact:
            raise ValueError(f"{sid}: expected a category from creative-signals §2 and a fact")
        url, _, date = (part.strip() for part in source.partition("·"))
        key = optional("key") or slugify(fact)
        try:
            signal_metadata({"signal_source_url": url, "signal_key": key})
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
                raise ValueError("source date must use YYYY-MM-DD")
            dt.date.fromisoformat(date)
        except ValueError as exc:
            raise ValueError(f"{sid}: {exc}") from None
        if key in key_ids:
            raise ValueError(f"{sid} and {key_ids[key]}: duplicate signal key {key}; use distinct explicit keys")
        key_ids[key] = sid
        sri_lankan = optional("sri lankan").casefold()
        if sri_lankan not in TRUTHY | FALSY:
            raise ValueError(f"{sid}: Sri Lankan must be yes or no")
        rows.append({
            "signal_key": key, "category": category, "fact": fact, "source_url": url,
            "source_date": date, "section_fit": section or None, "sri_lankan": sri_lankan in TRUTHY,
            "legacy_key": legacy.get(sid, {}).get("signal_key"),
        })
    return rows


def read_ids(path):
    ids = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(ids, list) or not ids or not all(auth.valid_uuid(qid) for qid in ids):
        raise ValueError("--ids-file must contain a nonempty JSON list of unique question UUIDs")
    ids = [qid.lower() for qid in ids]
    if len(set(ids)) != len(ids):
        raise ValueError("--ids-file must contain a nonempty JSON list of unique question UUIDs")
    return ids


def render_draw(rows):
    if not rows:
        return ""
    lines = [HEADER, "|" + "---|" * 10]
    for i, row in enumerate(rows, 1):
        values = (
            f"S{i}", row["category"], row["fact"], f"{row['source_url']} · {row['source_date']}",
            row["section_fit"] or "", f"collected for G{row['grade']} L{row['lesson_number']:02d}; recheck",
            "yes", row["signal_key"], "yes" if row["sri_lankan"] else "no",
            "reused" if row["reused"] else "",
        )
        lines.append("| " + " | ".join(" ".join(v.splitlines()).replace("|", "&#124;") for v in values) + " |")
    return "\n".join(lines) + "\n"


def query(pg, sql, args, payload=None):
    variables = {"grade": args.grade, "lesson": args.lesson}
    if args.command == "draw":
        variables["limit"] = args.limit
    if payload is not None:
        variables["payload"] = base64.b64encode(json.dumps(payload).encode()).decode()
    setup = "".join(f"\\set {key} {value}\n" for key, value in variables.items())
    result = subprocess.run(
        ["psql", "-XqwtA", "-v", "ON_ERROR_STOP=1", "-v", "VERBOSITY=sqlstate", "-f", "-"],
        input=setup + sql, capture_output=True, text=True, env={**os.environ, **pg},
    )
    if result.returncode:
        error = re.search(r"ERROR:\s+([A-Z0-9]{5})\b", result.stderr)
        detail = f" (SQLSTATE {error[1]})" if error else ""
        raise ValueError(f"database {args.command} failed{detail}")
    return json.loads(result.stdout)


def positive_int(value):
    number = int(value)
    if not 1 <= number <= 2**31 - 1:
        raise argparse.ArgumentTypeError("expected a positive PostgreSQL integer")
    return number


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("draw", "bank", "consume"):
        command = commands.add_parser(name)
        command.add_argument("--grade", type=positive_int, required=True)
        command.add_argument("--lesson", type=positive_int, required=True)
        if name == "draw":
            command.add_argument("--limit", type=positive_int, required=True)
        else:
            command.add_argument("--signals", type=Path, required=True)
        if name == "consume":
            command.add_argument("--ids-file", type=Path, required=True)
    args = parser.parse_args(argv)

    try:
        url, reason = find_db_url(auth.ENV_PATH)
        if not url:
            if args.command == "draw":
                return 0
            raise ValueError(reason)
        try:
            pg = pg_env_from_url(url)
        except ValueError:
            raise ValueError("invalid database URL") from None
        if args.command == "draw":
            sys.stdout.write(render_draw(query(pg, DRAW, args)))
        else:
            rows = parse_signals(args.signals.read_text(encoding="utf-8"))
            if args.command == "bank":
                result = query(pg, BANK, args, rows)
                print(f"signal-bank: banked {result['inserted']} new of {len(rows)} passing signals")
                if result["blocked"]:
                    print("signal-bank: unavailable for this run: " + ", ".join(result["blocked"]))
            else:
                ids = read_ids(args.ids_file)
                result = query(pg, CONSUME, args, {"ids": ids, "candidates": rows})
                if result["error"] == "mapping":
                    raise ValueError("expected each published question to cite a distinct banked signal in --signals")
                if result["error"]:
                    raise ValueError("one or more cited signals were not drawable for this run")
                print(f"signal-bank: consumed {result['updated']} signals · {result['already']} already recorded")
    except (OSError, ValueError) as exc:
        print(f"signal-bank: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

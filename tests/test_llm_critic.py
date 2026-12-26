import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import yaml

TOOLS = Path(__file__).resolve().parents[1] / 'tools'
sys.path.insert(0, str(TOOLS))


def load(name):
    spec = importlib.util.spec_from_file_location(name, TOOLS / f'{name}.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


critic = load('llm-critic')
draft = load('llm-plan')
dedup = load('dedup-sheet')


class LlmCriticTests(unittest.TestCase):
    def test_plan_chunks_large_dedup_and_rechunks_truncated_reply(self):
        keys = [f'Q{n}' for n in range(1, 26)]
        result = dict(items=[dict(key=k, plan='OK', accessibility='OK', copy_band_signal='Different chain',
                                  accessibility_check='All facts stated') for k in keys],
                      required_unchecked=[], notes=[])
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            request = root / 'run-inputs.md'
            request.write_text('synthetic')
            args = ['plan', '--run-inputs', str(request)]
            for flag in ('plan', 'similar', 'dedup', 'signals', 'card'):
                args += [f'--{flag}', str(request)]
            inputs = {'dedup-sheet.md': 'x' * critic.LARGE_DEDUP_BYTES}
            chunks = []

            def review(run, prompt, name, schema, **kwargs):
                user = json.loads(prompt[1]['content'])
                self.assertEqual(user['artifacts']['dedup-sheet.md'], inputs['dedup-sheet.md'])
                chunk = user['expected_keys']
                chunks.append(len(chunk))
                self.assertEqual(kwargs['reasoning_effort'], 'low')
                if len(chunks) == 1:
                    raise critic.GeminiTruncated('length')
                return dict(result, items=[row for row in result['items'] if row['key'] in chunk]), {}

            with patch.object(critic, 'plan_inputs', return_value=(inputs.copy(), keys)), \
                 patch.object(critic, 'call_gemini', side_effect=review) as api:
                self.assertEqual(critic.main(args + ['--report', str(root / 'scaled.md')]), 0)
                self.assertEqual(critic.main(args + ['--report', str(root / 'override.md'),
                                                      '--max-tokens', '36000']), 0)
            self.assertEqual(chunks, [5, 2, 3, 5, 5, 5, 5] + [5] * 5)
            self.assertEqual([call.kwargs['max_tokens'] for call in api.call_args_list],
                             [16000] * 7 + [36000] * 5)
            self.assertIn('Q25', (root / 'scaled.md').read_text())
            self.assertEqual(json.loads((root / 'scaled.json').read_text())['verdict'], 'SATISFIED')

    def test_one_plan_call_checks_both_profiles_and_counts_each_replaced_line_once(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            paths = dict(plan='- key: Q1\n  lessons: [L02, L03]\n  band: medium\n'
                              '- key: Q2\n  lessons: [L03]\n  band: easy',
                         similar='{"results":[{"key":"Q1"},{"key":"Q2"}]}',
                         dedup='copy evidence', signals='kept signals', card='scope evidence',
                         **{'run-inputs': 'resolved inputs only'})
            args = ['plan', '--report', str(root / 'plan.md')]
            for flag, data in paths.items():
                file = root / flag
                file.write_text(data)
                args += [f'--{flag}', str(file)]
            (root / 'notes.md').write_text('do not send this')
            result = {'items': [
                dict(key='Q1', plan='OK', copy_band_signal='Different chain',
                     accessibility='REPLACE', accessibility_check='Explain setting'),
                dict(key='Q2', plan='OK', copy_band_signal='Different quantity sought',
                     accessibility='OK', accessibility_check='All facts stated'),
            ], 'required_unchecked': [], 'notes': []}
            with patch.object(critic, 'call_gemini', return_value=(result, {'total_tokens': 20})) as api:
                self.assertEqual(critic.main(args), 0)
            api.assert_called_once()
            system, user = api.call_args.args[1]
            self.assertIn('qgen-accessibility-critic', system['content'])
            self.assertIn('scope evidence', user['content'])
            self.assertNotIn('do not send this', user['content'])
            plan = yaml.safe_load(json.loads(user['content'])['artifacts']['plan-items.yaml'])
            self.assertEqual([(row['lessons'], row['band']) for row in plan],
                             [(['L02', 'L03'], 'medium'), (['L03'], 'easy')])
            report = (root / 'plan.md').read_text()
            self.assertIn('Q1 · OK', report)
            self.assertIn('| Q1 | REPLACE |', report)
            self.assertEqual(json.loads((root / 'plan.json').read_text())['majors'], 1)
            self.assertEqual(json.loads((root / 'plan.usage.json').read_text())['total_tokens'], 20)

    def test_signals_are_optional_only_when_no_line_uses_one(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            files = dict(similar='{"results":[{"key":"Q1"}]}', dedup='copy evidence', card='scope evidence',
                         **{'run-inputs': 'resolved inputs only'})
            args = ['plan']
            for flag, data in files.items():
                (root / flag).write_text(data)
                args += [f'--{flag}', str(root / flag)]
            result = {'items': [dict(key='Q1', plan='OK', copy_band_signal='Different chain', accessibility='OK',
                                     accessibility_check='All facts stated')], 'required_unchecked': [], 'notes': []}
            for name, fields, code in (('pure', '\n  spark: pure', 0), ('signal', '\n  spark: signal', 2),
                                       ('legacy', '', 2), ('blank', '\n  spark:', 2),
                                       ('unknown', '\n  spark: Signal', 2)):
                plan = root / f'{name}.yaml'
                plan.write_text('- key: Q1' + fields)
                with patch.object(critic, 'call_gemini', return_value=(result, {})) as api, \
                     contextlib.redirect_stderr(io.StringIO()) as err:
                    self.assertEqual(critic.main(args + ['--plan', str(plan), '--report',
                                                         str(root / name / 'plan.md')]), code, name)
                if code:
                    api.assert_not_called()
                    self.assertIn('unknown spark' if name == 'unknown' else '--signals is required', err.getvalue())
                else:
                    system, user = api.call_args.args[1]
                    self.assertNotIn('signals.md', json.loads(user['content'])['artifacts'])
                    self.assertIn('Then pick the **spark**', system['content'])

    def test_batch_counts_gloss_with_content_and_never_approves_failed_markup(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            request = root / 'run-inputs.md'
            request.write_text('resolved inputs only')
            args = ['batch', '--run-inputs', str(request), '--rows', str(root), '--report', str(root / 'batch.md')]
            inputs = {'q4a.json': '{"grade": 6}', 'hashes.txt': 'Q1 synthetic'}
            result = dict(questions=[dict(key='Q1', ratings='a:R')], findings=[
                dict(key='Q1', severity='MINOR', audit='gloss', fit='INACCURATE_GLOSS',
                     evidence='synthetic stored text', fix='Use lowercase'),
            ], required_unchecked=[], could_not_check=[], strengths=[])
            with patch.object(critic, 'batch_inputs', return_value=(inputs, ['Q1'], 1)), \
                 patch.object(critic, 'call_gemini', return_value=(result, {})) as api:
                self.assertEqual(critic.main(args), 0)
            api.assert_called_once()
            self.assertIn('qgen-term-gloss-critic', api.call_args.args[1][0]['content'])
            report = (root / 'batch.md').read_text()
            self.assertIn('Technical Terms & English Gloss Audit Report', report)
            self.assertIn('Stored markdown gate failed', report)
            verdict = json.loads((root / 'batch.json').read_text())
            self.assertEqual((verdict['verdict'], verdict['minors']), ('NOT SATISFIED', 1))

    def test_refuses_incomplete_or_duplicate_coverage(self):
        with self.assertRaisesRegex(ValueError, 'exactly once'):
            critic.checked_rows([{'key': 'Q1'}, {'key': 'Q1'}], ['Q1', 'Q2'])
        with self.assertRaises(ValueError):
            critic.validate({'questions': []}, critic.BATCH)

    def test_large_batch_reviews_chunks_and_merges_findings_and_usage(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            cards = root / 'maths/grade-06/scope-cards'
            cards.mkdir(parents=True)
            (cards / '02-synthetic.yaml').write_text('title_en: Synthetic\n')
            keys = [f'Q{n}' for n in range(1, 14)]
            q4b = '\n'.join(json.dumps({'question_number': n}) for n in range(1, 14))
            files = {'q4a.json': json.dumps(dict(grade=6, session_lessons=[{'name': 'Synthetic', 'sort_order': 20}])),
                     'q4b.jsonl': q4b, 'q4c.jsonl': '', 'q4e.jsonl': '', 'figures.txt': '',
                     'brief.txt': 'synthetic scope', 'fields.json': '[]',
                     'hashes.txt': '\n'.join(f'{key} synthetic' for key in keys),
                     'run-inputs.md': 'resolved inputs'}
            for name, data in files.items():
                (root / name).write_text(data)

            def review(run, messages, name, schema, **kwargs):
                user = json.loads(messages[1]['content'])
                chunk = user['expected_keys']
                self.assertEqual(user['artifacts']['q4b.jsonl'], q4b)
                self.assertEqual(set(user['artifacts']), set(files) - {'fields.json', 'figures.txt'} |
                                 {'scope-card-1.yaml', 'relevant-si-maths-terms.json', 'markdown-gate'})
                severity = 'MINOR' if chunk[0] == 'Q1' else 'MAJOR'
                finding = dict(key=chunk[0], severity=severity, audit='gloss', fit='Synthetic',
                               evidence='synthetic stored text', fix='Use lowercase')
                return (dict(questions=[dict(key=k, ratings='a:R') for k in chunk], findings=[finding],
                             required_unchecked=[], could_not_check=[], strengths=[]),
                        dict(prompt_tokens=12, completion_tokens=3, total_tokens=15, cost=0.01))

            args = ['batch', '--rows', d, '--corpus', d, '--run-inputs', str(root / 'run-inputs.md'),
                    '--report', str(root / 'batch.md')]
            with patch.object(critic, 'call_gemini', side_effect=review) as api, \
                 patch.object(critic, 'relevant_terms', return_value={}), \
                 patch.object(critic.subprocess, 'run',
                              return_value=critic.subprocess.CompletedProcess([], 0, '', '')):
                self.assertEqual(critic.main(args), 0)
            calls = [call.args for call in api.call_args_list]
            self.assertEqual([json.loads(call[1][1]['content'])['expected_keys'] for call in calls],
                             [keys[:12], keys[12:]])
            self.assertEqual(len({call[2] for call in calls}), 2)
            verdict = json.loads((root / 'batch.json').read_text())
            self.assertEqual((verdict['verdict'], verdict['majors'], verdict['minors']),
                             ('NOT SATISFIED', 1, 1))
            self.assertIn('Questions Audited: 13', (root / 'batch.md').read_text())
            usage = json.loads((root / 'batch.usage.json').read_text())
            self.assertEqual((usage['total_tokens'], usage['cost'], len(usage['calls'])), (30, 0.02, 2))

    def test_term_context_keeps_in_scope_renderings_without_whole_dictionary(self):
        terms = critic.relevant_terms('Find the square root.', 10)
        self.assertIn('square root', terms['terms'])
        self.assertNotIn('sources', next(iter(terms['terms']['square root'].values())))
        self.assertLess(len(terms['terms']), 20)


class PlanPoolTests(unittest.TestCase):
    def test_candidate_draft_has_25_for_ten_and_splits_at_similarity_api_limit(self):
        with tempfile.TemporaryDirectory() as d:
            run = Path(d)
            (run / 'run-inputs.md').write_text('resolved medium')
            (run / 'signals.md').write_text(
                '| S1 | synthetic | A school garden has 18 beds | https://example.test/read | fit | yes | yes |\n')
            item = dict(stem='A school garden has 18 beds.', parts=['Find the total.'], signal='S1',
                        lessons=['2.2 Synthetic section'], band='medium', section='2.2', levels='M',
                        task_chain='multiply then compare', students='familiar place',
                        teachers='dependent steps', figure='none', figure_reason='Only quantities are needed',
                        signal_fact='18 beds', framing='factual')
            diverse = [dict(item, task_chain=chain) for chain in
                       ('multiply compare', 'divide classify', 'subtract estimate',
                        'add justify', 'order select') for _ in range(5)]
            scope = draft.scope_tools()
            args = ['--run', d, '--grade', '6', '--card', 'L02=02', '--difficulty-mix',
                    'medium=10', '--external-llms', 'yes']
            with patch.object(draft, 'scope_tools', return_value=scope), \
                 patch.object(scope, 'brief', return_value='writer safe scope') as brief, \
                 patch.object(draft, 'call_gemini',
                              side_effect=[({'items': [dict(item, stem='A garden has 12 beds.')] * 29}, {}),
                                           ({'items': [dict(row, band=' Medium ') for row in diverse] + [item] * 4}, {})]) as api:
                self.assertEqual(draft.main(args), 0)
            self.assertEqual(api.call_count, 2)
            schema = api.call_args.args[3]['properties']['items']['items']['properties']
            self.assertEqual(schema['lessons']['items']['enum'], ['L02'])
            self.assertEqual(schema['signal']['enum'], ['S1'])
            self.assertEqual(schema['band']['enum'], ['medium'])
            self.assertIn('Reserve candidates may reuse signals', api.call_args.args[1][0]['content'])
            self.assertIn('recheck its verbatim source quote', api.call_args.args[1][0]['content'])
            retry = json.loads(api.call_args.args[1][1]['content'])
            repair = retry['repair']
            self.assertTrue(any('distinct mathematical task chains' in msg for msg in repair))
            self.assertTrue(any("'multiply then compare' occurs 25 times" in msg
                                and 'replace at least 20' in msg and 'Q25' in msg for msg in repair))
            self.assertTrue(any('use a quantity' in msg for msg in repair))
            self.assertTrue(any('framed as hypothetical' in msg for msg in repair))
            self.assertEqual(len(retry['previous_candidates']), 25)
            self.assertEqual(retry['previous_candidates'][0]['signal_fact'], '18 beds')
            brief.assert_called_once_with('02', 6)
            first, last = (yaml.safe_load((run / f'plan-candidates-{n}.yaml').read_text()) for n in (1, 2))
            self.assertEqual((len(first), len(last), last[-1]['key']), (20, 5, 'Q25'))
            self.assertTrue(all(row['lessons'] == ['L02'] for row in first + last))
            self.assertTrue(all(row['band'] == 'medium' for row in first + last))
            with self.assertRaisesRegex(ValueError, 'unknown difficulty band'):
                draft.checked_candidates({'items': [dict(item, band='unrated')]},
                                         {'medium': 1}, {'L02'}, {'S1'})
            with self.assertRaisesRegex(ValueError, 'too few candidates'):
                draft.checked_candidates({'items': [item] * 29}, {'easy': 1, 'medium': 25}, {'L02'}, {'S1'})
            with self.assertRaisesRegex(ValueError, 'unknown or missing lesson'):
                draft.checked_candidates({'items': [item]}, {'medium': 1}, {'L02', 'L03'}, {'S1'})

    def test_hypothetical_task_must_signpost_invented_quantities(self):
        fact = 'There are 18 beds.'
        item = dict(key='Q1', signal='S1', signal_fact='18 beds', framing='hypothetical',
                    task_chain='multiply compare', stem='There are 18 beds with 3 shoots each.', parts=[])
        self.assertIn('mark the hypothetical assumptions', draft.pool_issues([item], {'S1': fact})[0])
        item['stem'] = 'Suppose each of the 18 beds has 3 shoots.'
        self.assertEqual(draft.pool_issues([item], {'S1': fact}), [])

    def test_signal_quantity_grounding_preserves_sign_and_ignores_decimal_spelling(self):
        fact = 'The minimum temperature was −5 degrees.'
        item = dict(key='Q1', signal='S1', signal_fact=fact, framing='factual',
                    task_chain='compare', stem='The minimum temperature was 5 degrees.', parts=[])
        issues = draft.pool_issues([item], {'S1': fact})
        self.assertTrue(any('use a quantity' in issue for issue in issues))
        self.assertTrue(any('invented quantities' in issue for issue in issues))
        item['stem'] = 'The minimum temperature was -5.0 degrees.'
        self.assertEqual(draft.pool_issues([item], {'S1': fact}), [])
        fact = item['signal_fact'] = 'There are 18 beds.'
        item['stem'] = 'There are 18.0 beds.'
        self.assertEqual(draft.pool_issues([item], {'S1': fact}), [])

    def test_signal_grounding_counts_decimals_without_a_leading_zero(self):
        fact = 'There are 18 metres of tape.'
        item = dict(key='Q1', signal='S1', signal_fact=fact, framing='factual',
                    task_chain='compare', stem=fact, parts=['Use .6 metres of tape.'])
        self.assertEqual(draft.pool_issues([item], {'S1': fact}),
                         ['Q1: invented quantities must be framed as hypothetical'])
        fact = item['signal_fact'] = item['stem'] = 'There are 18 metres of tape and 0.60 metres of string.'
        item['parts'] = ['Use .6 metres of string.']
        self.assertEqual(draft.pool_issues([item], {'S1': fact}), [])

    def test_standalone_drawing_plan_needs_no_supplied_figure(self):
        fact = 'A school is making signs.'
        item = dict(key='Q1', signal='S1', signal_fact=fact, framing='factual',
                    task_chain='construct', figure='none', stem=fact, parts=['Draw two intersecting lines.'])
        self.assertEqual(draft.pool_issues([item], {'S1': fact}, 8), [])
        item['parts'] = ['Draw the bisector of an angle formed by two intersecting lines of your choice.']
        self.assertEqual(draft.pool_issues([item], {'S1': fact}, 8), [])
        item['parts'] = ['Draw two intersecting lines and label the lines.']
        self.assertEqual(draft.pool_issues([item], {'S1': fact}, 8), [])
        item['parts'] = ['Draw the bisector of the angle between the intersecting lines.']
        self.assertTrue(any('provide a question/part figure' in issue
                            for issue in draft.pool_issues([item], {'S1': fact}, 8)))
        item['parts'] = ['Draw two intersecting lines using the diagram.']
        self.assertTrue(any('provide a question/part figure' in issue
                            for issue in draft.pool_issues([item], {'S1': fact}, 8)))
        item['parts'] = ['Draw a ray.', 'Find the unknown angle between the intersecting lines.']
        self.assertTrue(any('provide a question/part figure' in issue
                            for issue in draft.pool_issues([item], {'S1': fact}, 8)))

    def test_rejects_mechanical_copies_but_does_not_use_neighbour_score_as_verdict(self):
        def item(n, stem):
            return dict(key=f'Q{n}', stem=stem, lessons=['L02'], parts=[])

        plan = [item(1, 'There are 5 flowers in each garden row.'),
                item(2, 'There are 9 flowers in each garden row.'),
                item(3, 'Find the width of this 7 metre rectangle.'),
                item(4, 'Round the attendance at a sports match.'),
                item(5, 'Compare distances to the market at sunset.')]
        neighbours = {'Q4': [dict(question_id='near', score=0.51,
                                  stem='Round the attendance at a sports match.', parts=[])],
                      'Q5': [dict(question_id='unrelated', score=0.99,
                                  stem='Select the greatest prime factor.', parts=[])]}
        similar = {'pool_unembedded': 0, 'results': [
            dict(key=row['key'], neighbours=neighbours.get(row['key'], [])) for row in plan]}
        card = {'generated': {'exercises': [{'items': ['Find the width of this 4 metre rectangle.']}]}}
        kept, filtered, rejected = dedup.filter_plan(plan, similar, [('L02', 2, card, [])])
        self.assertEqual([row['key'] for row in kept], ['Q1', 'Q5'])
        self.assertEqual([row['key'] for row in filtered['results']], ['Q1', 'Q5'])
        self.assertEqual({key: hit['closest'] for key, hit in rejected.items()},
                         {'Q2': 'Q1', 'Q3': 'L02 exercise 1', 'Q4': 'near'})

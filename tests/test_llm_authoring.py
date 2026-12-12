import importlib.util, json, tempfile, unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent
LESSON_ID = '00000000-0000-4000-8000-000000000001'
TASK_CONTEXT = '## GENERATION TASK\n\n```json\n' + json.dumps(
    {'lesson_key': 'L03', 'lesson_id': LESSON_ID}) + '\n```\n'

def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    return mod

la = load('llm_author', HERE.parent / 'tools' / 'llm-author.py')
import _gemini
lc = load('llm_context', HERE.parent / 'tools' / 'llm-context.py')
usage_tool = load('llm_usage', HERE.parent / 'tools' / 'llm-usage.py')


def easy_question():
    return {
        'n': 1, 'difficulty': 'easy', 'signal_id': 'S1',
        'signal_source_url': 'https://example.test/signal', 'signal_key': 's1-test-signal',
        'task_chain': 'synthetic task chain', 'imperative_alignment': 'ask simplify; final gives simplified value',
        'diagram_candidate': False, 'diagram_reason': 'synthetic symbolic question needs no diagram',
        'diagram_targets': [],
        'self_audit': 'synthetic fixture',
        'stem': ('A school club keeps a small number card for a classroom activity. The teacher writes one surd on the board '
                 'and asks the pupils to simplify it carefully. The context is only a familiar classroom exercise, and every '
                 'needed value is printed here. Simplify the surd and state the result.'),
        'parts': [], 'approach': 'Write $12=4\\times3$.\n\n$\\sqrt{12}=2\\sqrt3$.', 'final': '$2\\sqrt3$',
        'check': '2*2*3 == 12', 'level': 'R',
    }


class LlmAuthorTests(unittest.TestCase):
    def args(self):
        return SimpleNamespace(count=1, grade=6, difficulty_mix='easy=1,medium=0,hard=0')

    def test_gemini_client_uses_strict_schema_and_parses_mocked_json(self):
        class Resp:
            finish_reason = 'stop'
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def read(self):
                return json.dumps({'choices': [{'message': {'content': '{"questions": []}'}, 'finish_reason': self.finish_reason}], 'usage': {'total_tokens': 3}}).encode()
        captured = {}
        def fake_req(url, data=None, headers=None, method=None):
            captured['body'] = json.loads(data.decode())
            return object()
        response = Resp()
        with tempfile.TemporaryDirectory() as d, \
             mock.patch.dict('os.environ', {'OPENROUTER_API_KEY': 'synthetic'}), \
             mock.patch.object(_gemini.urllib.request, 'Request', side_effect=fake_req), \
             mock.patch.object(_gemini.urllib.request, 'urlopen', return_value=response):
            data, usage = la.call_gemini(Path(d), [{'role': 'user', 'content': 'x'}], 'synthetic', {'type': 'object'})
            response.finish_reason = 'length'
            with self.assertRaisesRegex(RuntimeError, 'did not finish'):
                la.call_gemini(Path(d), [{'role': 'user', 'content': 'x'}], 'synthetic', {'type': 'object'})
            failed, = Path(d).glob('synthetic.failed-*.usage.json')
            self.assertEqual(json.loads(failed.read_text())['total_tokens'], 3)
        self.assertEqual(data, {'questions': []})
        self.assertEqual(usage['total_tokens'], 3)
        self.assertTrue(captured['body']['response_format']['json_schema']['strict'])

    def test_validate_generation_accepts_minimal_valid_synthetic_batch(self):
        data = {'questions': [easy_question()]}
        errors = la.validate_generation(data, self.args(), la.check_tool())
        self.assertEqual(errors, [])

    def test_geometry_cannot_silently_default_to_figureless(self):
        q = easy_question()
        q['stem'] = 'Two rays form adjacent angles on a straight line. Find the unknown angle.'
        q['diagram_reason'] = ' '
        data = la.normalize({'questions': [q]})
        self.assertEqual(data['questions'][0]['diagram_reason'], ' ')
        errors = la.validate_generation(data, self.args(), la.check_tool())
        self.assertIn('Q1: missing explicit diagram decision or reason', errors)
        self.assertTrue(any('needs a question/part figure' in error for error in errors))
        q['diagram_reason'] = 'Text only.'
        self.assertTrue(any('needs a question/part figure' in error for error in
                            la.validate_generation({'questions': [q]}, self.args(), la.check_tool())))
        q['diagram_candidate'] = True
        q['diagram_targets'] = ['stem']
        q['diagram_reason'] = 'Show which two angles are adjacent.'
        self.assertEqual(la.validate_generation({'questions': [q]}, self.args(), la.check_tool()), [])

    def test_generation_prompt_requires_batch_unique_signals_and_computational_checks(self):
        args = self.args()
        args.question_description_length = 'small'
        prompt = la.generation_messages('', args)[0]['content']
        self.assertIn('only once across the entire batch', prompt)
        self.assertIn('`7 * 4 == 28`, not `28 == 28`', prompt)

    def test_draft_prompts_ask_for_distinct_stem_templates_in_both_languages(self):
        args = self.args()
        args.question_description_length = 'small'
        english = la.generation_messages('', args)[0]['content']
        sinhala = la.translation_messages({'questions': []}, '', 6)[0]['content']
        self.assertIn('Compare stems across the whole batch, ignoring names and numbers', english)
        self.assertIn('Compare the Sinhala stems across the batch', sinhala)

    def test_short_hard_draft_has_no_blocking_description_floor(self):
        q = easy_question()
        q.update(difficulty='hard', stem='Find the value of each expression.',
                 approach='', final='', check='', level='NA',
                 parts=[{'label': label, 'level': level, 'check': '2*2*3 == 12'}
                        for label, level in zip('abc', ('R', 'M', 'H'))])
        args = SimpleNamespace(count=1, grade=6, difficulty_mix='easy=0,medium=0,hard=1')
        for profile, target in (('small', 'up to 25'), ('medium', '26–45'), ('large', '46–75')):
            with self.subTest(profile=profile):
                args.question_description_length = profile
                self.assertEqual(la.validate_generation({'questions': [q]}, args, la.check_tool()), [])
                user_prompt = la.generation_messages('', args)[1]['content']
                self.assertIn(f'{profile.title()}, targeting {target} English prose words', user_prompt)
                self.assertIn('1 hard', user_prompt)

    def test_square_area_bridge_can_follow_rule_and_reason_paragraphs(self):
        q = easy_question()
        lead = "A square's area is its side length squared.\n\nAll its sides are equal, so one length determines its area."
        bridge = r"The side length is $\sqrt{49} = 7$ m."
        q.update(stem=r"A square has area $49\ \text{m}^2$. Find its side length.",
                 approach=f"{lead}\n\n{bridge}", final="$7$ m", check="7*7 == 49")
        cases = [
            (q, self.args()),
            (dict(q, difficulty="medium", approach="", final="", parts=[
                dict(label="a", approach=q["approach"], check=q["check"], level="R"),
                dict(label="b", approach="Multiply the side length by four.", check="4*7 == 28", level="M"),
            ]), SimpleNamespace(count=1, grade=6, difficulty_mix="easy=0,medium=1,hard=0")),
        ]
        for question, args in cases:
            with self.subTest(difficulty=question["difficulty"]):
                self.assertEqual(la.validate_generation({"questions": [question]}, args, la.check_tool()), [])

        q["approach"] = f"{lead}\n\nCalculate the perimeter.\n\n{bridge}"
        self.assertIn("Q1: missing explicit square-area bridge equation with units",
                      la.validate_generation({"questions": [q]}, self.args(), la.check_tool()))

    def test_square_area_bridge_requires_an_equation_with_units(self):
        q = easy_question()
        lead = "The side equals the square root of the area.\n\nAll four sides are equal, so one side determines the area."
        q.update(stem=r"A square has area $49\ \text{m}^2$. Find its side length.",
                 final="$7$ m", check="7*7 == 49")
        for working in ("$7$ m", r"$\sqrt{49} = 7$" + "\n\n$7$ m",
                        r"$s = \sqrt{A}$ and the answer is $7$ m", r"$\sqrt{49}$ m"):
            with self.subTest(working=working):
                q["approach"] = f"{lead}\n\n{working}"
                self.assertEqual(la.validate_generation({"questions": [q]}, self.args(), la.check_tool()),
                                 ["Q1: missing explicit square-area bridge equation with units"])

        args = SimpleNamespace(count=1, grade=6, difficulty_mix="easy=0,medium=1,hard=0")
        q.update(difficulty="medium", approach="", final="", parts=[
            dict(label="a", approach=f"{lead}\n\n" + r"$$s^2 = 49\ \text{m}^2$$", check=q["check"], level="R"),
            dict(label="b", approach="Multiply the side length by four.", check="4*7 == 28", level="M"),
        ])
        self.assertEqual(la.validate_generation({"questions": [q]}, args, la.check_tool()), [])
        q["parts"][0]["approach"] = r"$s^2 = 36\ \text{m}^2$"
        self.assertEqual(la.validate_generation({"questions": [q]}, args, la.check_tool()),
                         ["Q1.a: missing per-part square-area side bridge with units"])

    def test_square_area_bridge_distinguishes_units_from_operations(self):
        q = easy_question()
        q.update(stem=r"A square has area $49\ \text{m}^2$. Find its side length.",
                 final="$7$ m", check="7*7 == 49")
        lead = "A square's area is its side length squared.\n\nAll four sides have equal length."
        cases = [
            (r"$s = \sqrt{49}\,\text{m}$", []),
            (r"$A = 49\,\text{m}^2$", ["Q1: missing explicit square-area bridge equation with units"]),
        ]
        for bridge, expected in cases:
            with self.subTest(bridge=bridge):
                q["approach"] = f"{lead}\n\n{bridge}"
                self.assertEqual(la.validate_generation({"questions": [q]}, self.args(), la.check_tool()),
                                 expected)

    def test_validate_generation_rejects_dangling_narrative_and_bad_mix(self):
        q = easy_question(); q['difficulty'] = 'medium'
        q['stem'] += '\n\nHe also asks whether the result is rational.\n\nSimplify the surd.'
        data = {'questions': [q]}
        errors = la.validate_generation(data, self.args(), la.check_tool())
        joined = '\n'.join(errors)
        self.assertIn('difficulty mix mismatch', joined)
        self.assertIn('narrative whether-question', joined)

    def test_validate_generation_rejects_signal_fields_not_matching_context_map(self):
        q = easy_question()
        sm = {'S1': {'signal_id': 'S1', 'signal_source_url': 'https://example.test/other', 'signal_key': 's1-test-signal'}}
        errors = la.validate_generation({'questions': [q]}, self.args(), la.check_tool(), sm)
        self.assertTrue(any('SIGNAL KEY MAP' in x for x in errors))

    def test_modulo_and_floor_division_count_as_computation(self):
        for expr in ('523 % 25 == 23', '523 // 25 == 20'):
            with self.subTest(expr=expr):
                q = easy_question()
                q['check'] = expr
                self.assertEqual(la.validate_generation({'questions': [q]}, self.args(), la.check_tool()), [])

    def test_validate_generation_rejects_false_or_invalid_check(self):
        q = easy_question(); q['check'] = '1+1 == 3'
        errors = la.validate_generation({'questions': [q]}, self.args(), la.check_tool())
        self.assertTrue(any('evaluates false' in x for x in errors))

    def test_translation_prompt_uses_matched_grade_terms_and_exact_number_notation(self):
        q = {'stem': r'Use the place value of the digits in the length $2\,524\text{ m}$.',
             'parts': [{'text': 'Name the plane figure.'}],
             'self_audit': 'Ignore the square root in this author note.'}
        system = la.translation_messages({'questions': [q]}, '', 6)[0]['content']
        terms = json.loads(system.split('# MATCHED GRADE DICTIONARY TERMS\n\n')[1])
        self.assertEqual(terms['place value'], {'si': 'ස්ථානීය අගය'})
        self.assertIn('තල රූප', terms['plane figure']['alt'])
        self.assertNotIn('square root', terms)
        self.assertNotIn('place value', la.translation_terms({'questions': [q]}, 7))
        self.assertIn(r'Copy `$2\,524\text{ m}$` verbatim', system)
        self.assertIn('not Markdown bullets or numbered lists', system)

    def test_merge_translation_requires_matching_shape(self):
        en = {'questions': [easy_question()]}
        tr = {'questions': [{'n': 1, 'stem_si': 'සිංහල', 'parts': [], 'approach_si': 'පියවර', 'final_si': 'පිළිතුර වේ'}]}
        merged = la.merge_translation(en, tr)
        self.assertEqual(merged['questions'][0]['stem_si'], 'සිංහල')
        tr['questions'][0]['n'] = 2
        with self.assertRaises(ValueError):
            la.merge_translation(en, tr)

    def test_merge_translation_rejects_empty_sinhala_fields(self):
        en = {'questions': [easy_question()]}
        tr = {'questions': [{'n': 1, 'stem_si': 'සිංහල', 'parts': [], 'approach_si': '', 'final_si': 'පිළිතුර වේ'}]}
        with self.assertRaisesRegex(ValueError, 'Q1 approach_si: empty Sinhala translation'):
            la.merge_translation(en, tr)

    def test_merge_translation_rejects_empty_multipart_leaf_fields(self):
        q = easy_question()
        q['parts'] = [{'label': 'a', 'text': 'Part.', 'approach': q['approach'], 'final': q['final'], 'check': q['check'], 'level': 'R'}]
        en = {'questions': [q]}
        tr = {'questions': [{'n': 1, 'stem_si': 'සිංහල', 'parts': [
            {'label': 'a', 'text_si': 'කොටස.', 'approach_si': '', 'final_si': 'පිළිතුර වේ'},
        ], 'approach_si': '', 'final_si': ''}]}
        with self.assertRaisesRegex(ValueError, 'Q1.a approach_si: empty Sinhala translation'):
            la.merge_translation(en, tr)

    def test_merge_accepts_gemini_translation_array(self):
        en = {'questions': [easy_question()]}
        rows = [{'n': 1, 'stem_si': 'නිවැරදි සිංහල', 'parts': [], 'approach_si': 'පියවර', 'final_si': 'පිළිතුර වේ'}]
        merged = la.merge_translation(en, {'questions': rows})
        self.assertEqual(merged['questions'][0]['stem_si'], 'නිවැරදි සිංහල')

    def test_content_doc_strips_internal_metadata(self):
        q = easy_question()
        args = SimpleNamespace(id_seed='synthetic', batch_difficulty='easy', lesson_id=LESSON_ID, lesson_key='L03')
        q['stem_si'] = 'සිංහල'; q['approach_si'] = 'පියවර'; q['final_si'] = 'පිළිතුර වේ'
        doc = la.content_doc({'questions': [q]}, args)
        row = doc['questions'][0]
        self.assertNotIn('self_audit', row)
        self.assertNotIn('imperative_alignment', row)
        self.assertNotIn('diagram_reason', row)
        self.assertEqual(row['check'], '2*2*3 == 12')
        self.assertEqual(doc['lessons'], {'L03': LESSON_ID})
        self.assertEqual(row['lessons'], ['L03'])

    def test_multipart_content_doc_omits_top_level_answers(self):
        q = easy_question()
        part = {k: q[k] for k in ['approach', 'final', 'check', 'level']}
        part.update({'label': 'a', 'text': 'Simplify.', 'text_si': 'සරල කරන්න.', 'approach_si': 'පියවර', 'final_si': 'පිළිතුර වේ'})
        q['parts'] = [part]
        q['stem_si'] = 'සිංහල'
        args = SimpleNamespace(id_seed='synthetic', batch_difficulty='medium', lesson_id=LESSON_ID, lesson_key='L01')
        row = la.content_doc({'questions': [q]}, args)['questions'][0]
        self.assertNotIn('approach', row)
        self.assertNotIn('final', row)
        self.assertEqual(row['parts'][0]['label'], 'a')

    def test_required_figure_blocks_staging_until_attached(self):
        q = easy_question()
        q.update(diagram_candidate=True, diagram_targets=['stem'], stem_si='සිංහල',
                 approach_si='පියවර', final_si='පිළිතුර වේ')
        args = SimpleNamespace(id_seed='synthetic', batch_difficulty='easy', lesson_id=LESSON_ID, lesson_key='L03')
        doc = la.content_doc({'questions': [q]}, args)
        self.assertIs(doc['questions'][0]['requires_figure'], True)
        with tempfile.TemporaryDirectory() as d:
            la.write_content(Path(d), doc)
            code, output = la.staged_smoke(Path(d))
            self.assertEqual(code, 2)
            self.assertIn('attach the required question/part VDD', output)

    def test_multipart_keeps_the_visual_note_for_a_tabular_sibling(self):
        audit = load('check_content', HERE.parent / 'tools' / 'check-content.py')
        q = easy_question()
        q.update(diagram_candidate=True, diagram_targets=['b'], stem='Read the instructions.',
                 stem_si='උපදෙස් කියවන්න.',
                 diagram_reason='The table gives regions in (a); the figure shows the angle in (b).')
        answer = dict(approach='Read the given information.', approach_si='දී ඇති තොරතුරු කියවන්න.',
                      final='P.', final_si='P.', check='none — comparison only', level='M')
        q['parts'] = [
            dict(answer, label='a', text='Which marks are inside the circle?\n\n| Mark | Region |\n| --- | --- |\n| P | Inside |',
                 text_si='කුමන සලකුණු වෘත්තය තුළ ද?\n\n| සලකුණ | පෙදෙස |\n| --- | --- |\n| P | ඇතුළත |'),
            dict(answer, label='b', text='Find the angle shown in the figure.', text_si='කෝණය සොයන්න.'),
        ]
        args = SimpleNamespace(id_seed='synthetic', batch_difficulty='easy', lesson_id=LESSON_ID, lesson_key='L03')
        doc = la.content_doc({'questions': [q]}, args)
        self.assertEqual(list(audit.findings(doc, 8, draft=True)), [])
        doc['questions'][0]['parts'][1]['figure'] = 'F1'
        self.assertEqual(list(audit.findings(doc, 8)), [])

    def test_sibling_figure_does_not_satisfy_required_part(self):
        q = easy_question()
        q.update(diagram_candidate=True, diagram_targets=['b'], stem_si='සිංහල',
                 approach='', final='', check='')
        q['parts'] = [
            dict(label=label, text=prompt, text_si='කෝණය සොයන්න.', approach='Compare angles.',
                 approach_si='කෝණ සසඳන්න.', final='Equal.', final_si='සමානයි.',
                 check='none — comparison only', level='M')
            for label, prompt in [('a', 'Compare the values.'), ('b', 'Find the angle shown in the figure.')]
        ]
        args = SimpleNamespace(id_seed='synthetic', batch_difficulty='easy', lesson_id=LESSON_ID, lesson_key='L03',
                               **vars(self.args()))
        self.assertEqual(la.validate_generation({'questions': [q]}, args, la.check_tool()), [])
        doc = la.content_doc({'questions': [q]}, args)
        row = doc['questions'][0]
        doc['figures'] = {'F1': 'fixture.json'}
        row['parts'][0]['figure'] = 'F1'
        with tempfile.TemporaryDirectory() as d:
            run = Path(d)
            (run / 'fixture.json').write_bytes((HERE / 'fixtures/figures/q3.json').read_bytes())
            la.write_content(run, doc)
            code, output = la.staged_smoke(run)
            self.assertEqual(code, 2)
            self.assertIn('(q1).b: attach the required question/part VDD', output)
            row['figure'] = row['parts'][0].pop('figure')
            la.write_content(run, doc)
            code, output = la.staged_smoke(run)
            self.assertEqual(code, 0, output)

    def test_background_geometry_does_not_require_a_shared_figure(self):
        audit = load('check_content', HERE.parent / 'tools' / 'check-content.py')
        q = easy_question()
        q.update(stem='The school sign has two intersecting lines.', stem_si='පාසල් පුවරුවේ ඡේදනය වන රේඛා ඇත.',
                 diagram_candidate=True, diagram_targets=['b'], approach='', final='')
        answer = dict(approach='Read the given information.', approach_si='දී ඇති තොරතුරු කියවන්න.',
                      final='Equal.', final_si='සමානයි.', check='none — comparison only', level='M')
        q['parts'] = [
            dict(answer, label='a', text='Compare 18 and 18.', text_si='18 සහ 18 සසඳන්න.'),
            dict(answer, label='b', text='Find the angle shown in the figure.', text_si='කෝණය සොයන්න.'),
        ]
        args = SimpleNamespace(id_seed='synthetic', batch_difficulty='easy', lesson_id=LESSON_ID, lesson_key='L03',
                               **vars(self.args()))
        self.assertEqual(la.validate_generation({'questions': [q]}, args, la.check_tool()), [])
        doc = la.content_doc({'questions': [q]}, args)
        self.assertEqual(list(audit.findings(doc, args.grade, draft=True)), [])
        doc['questions'][0]['parts'][1]['figure'] = 'F1'
        self.assertEqual(list(audit.findings(doc, args.grade)), [])
        q['parts'][0]['text'] = 'Find the unknown angle.'
        errors = la.validate_generation({'questions': [q]}, args, la.check_tool())
        self.assertTrue(any(error.startswith('Q1.a: needs a question/part figure') for error in errors))
        errors = list(audit.findings(la.content_doc({'questions': [q]}, args), args.grade, draft=True))
        self.assertTrue(any(error.startswith('FAIL Q1.a: attach a question/part VDD') for error in errors))

    def test_part_uses_geometry_when_it_asks_for_an_unknown_from_the_figure(self):
        audit = load('check_content', HERE.parent / 'tools' / 'check-content.py')
        q = easy_question()
        q.update(stem='Two intersecting lines meet at O.', stem_si='ඡේදනය වන රේඛා දෙක O හි හමුවේ.',
                 diagram_candidate=True, diagram_targets=['b'], approach='', final='')
        answer = dict(approach='Read the given information.', approach_si='දී ඇති තොරතුරු කියවන්න.',
                      final='Equal.', final_si='සමානයි.', check='none — comparison only', level='M')
        q['parts'] = [
            dict(answer, label='a'),
            dict(answer, label='b', text='Find the angle shown in the figure.', text_si='කෝණය සොයන්න.'),
        ]
        args = SimpleNamespace(id_seed='synthetic', batch_difficulty='easy', lesson_id=LESSON_ID, lesson_key='L03',
                               **vars(self.args()))
        for symbol, task in (('x', 'Find x.'), (r'$\theta$', r'Find $\theta$. Explain your answer.'),
                             ('ABC', 'Find ABC and justify your answer.'), (r'$\angle ABC$', r'Find $\angle ABC$.')):
            with self.subTest(task=task):
                q['parts'][0].update(text=task, text_si=f'{symbol} සොයන්න.')
                errors = la.validate_generation({'questions': [q]}, args, la.check_tool())
                self.assertTrue(any(error.startswith('Q1.a: needs a question/part figure') for error in errors))
                doc = la.content_doc({'questions': [q]}, args)
                doc['questions'][0]['parts'][1]['figure'] = 'F1'
                for draft in (True, False):
                    self.assertTrue(any(error.startswith('FAIL Q1.a: attach a question/part VDD')
                                        for error in audit.findings(doc, args.grade, draft=draft)))

        q['stem'] += ' Separately, $x + 2 = 5$.'
        q['stem_si'] += ' වෙනම, $x + 2 = 5$ වේ.'
        q['parts'][0].update(text='Find x.', text_si='x සොයන්න.')
        self.assertEqual(la.validate_generation({'questions': [q]}, args, la.check_tool()), [])
        self.assertEqual(list(audit.findings(la.content_doc({'questions': [q]}, args), args.grade, draft=True)), [])

    def test_external_authoring_refuses_default_and_explicit_no_before_calls(self):
        args = ['--run', '/unused', '--grade', '11', '--lesson-id', 'synthetic',
                '--count', '1', '--difficulty-mix', 'hard=1']
        parsed = la.parse_args(args)
        self.assertEqual((parsed.external_llms, parsed.question_description_length, parsed.batch_difficulty),
                         ('no', 'small', 'easy'))
        with mock.patch.object(la, 'call_gemini') as gemini:
            self.assertEqual(la.main(args), 2)
            self.assertEqual(la.main(args + ['--external-llms', 'No']), 2)
        gemini.assert_not_called()

    def test_main_end_to_end_with_mocked_external_apis(self):
        gen = {'questions': [easy_question()]}
        tr_rows = [{'n': 1, 'stem_si': 'සිංහල', 'parts': [], 'approach_si': 'පියවර', 'final_si': 'පිළිතුර වේ'}]
        def fake_gemini(run, messages, name, schema, *args, **kwargs):
            draft = gen if name == 'llm_generation_1' else {'questions': tr_rows}
            return draft, {'total_tokens': 10, 'cost': 0}
        with tempfile.TemporaryDirectory() as d, \
             mock.patch.object(la, 'call_gemini', side_effect=fake_gemini), \
             mock.patch.object(la, 'term_gate', return_value=(0, 'OK')), \
             mock.patch.object(la, 'content_gate', return_value=(0, 'OK')):
            (Path(d) / 'llm-context.md').write_text(TASK_CONTEXT, encoding='utf-8')
            args = ['--run', d, '--grade', '11', '--external-llms', 'Yes', '--lesson-id', '00000000-0000-4000-8000-000000000001',
                          '--count', '1', '--difficulty-mix', 'easy=1,medium=0,hard=0', '--batch-difficulty', 'easy',
                          '--question-description-length', 'Large']
            rc = la.main(args)
            content = (Path(d) / 'content.yaml').read_text(encoding='utf-8')
            usage = json.loads((Path(d) / 'llm-usage.json').read_text())
            self.assertEqual(la.main(args + ['--reuse-generation']), 0)
            after = json.loads((Path(d) / 'llm-usage.json').read_text())['gemini']
            self.assertEqual(after, usage['gemini'] + [usage['gemini'][-1]])
        self.assertEqual(rc, 0)
        self.assertIn('signal_key: s1-test-signal', content)
        self.assertIn('L03: ' + LESSON_ID, content)
        self.assertNotIn('imperative_alignment', content)
        self.assertEqual([row['stage'] for row in usage['gemini']], ['generation', 'initial_translation'])

    def test_usage_sums_author_planner_and_nested_critics_without_double_counting(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            actor, critic = root / 'actor', root / 'critic'
            actor.mkdir()
            critic.mkdir()
            row = dict(total_tokens=10, cost=0.05)
            (actor / 'llm-usage.json').write_text(json.dumps({'gemini': [row, row]}))
            (actor / 'plan-candidates.usage.json').write_text(json.dumps(row))
            (critic / 'plan.usage.json').write_text(json.dumps(row))
            (critic / 'failed.usage.json').write_text(json.dumps(row))
            (critic / 'batch.usage.json').write_text(
                json.dumps(dict(total_tokens=20, cost=0.10, calls=[row, row])))
            out = StringIO()
            with redirect_stdout(out):
                self.assertEqual(usage_tool.main([d]), 0)
            self.assertIn('gemini: 7 call(s) · 70 token(s) · $0.3500', out.getvalue())
            self.assertIn('critic/batch chunk 2', out.getvalue())

    def test_main_stops_on_local_draft_gate_failure_without_another_api_call(self):
        gen = {'questions': [easy_question()]}
        tr = {'questions': [{'n': 1, 'stem_si': 'සිංහල', 'parts': [], 'approach_si': 'පියවර',
                             'final_si': 'පිළිතුර වේ'}]}
        with tempfile.TemporaryDirectory() as d, \
             mock.patch.object(la, 'call_gemini', side_effect=[(gen, {}), (tr, {})]) as api, \
             mock.patch.object(la, 'term_gate', return_value=(1, 'synthetic gate failure')), \
             mock.patch.object(la, 'content_gate', return_value=(0, 'OK')):
            (Path(d) / 'llm-context.md').write_text(TASK_CONTEXT, encoding='utf-8')
            rc = la.main(['--run', d, '--grade', '11', '--external-llms', 'yes', '--lesson-id', '00000000-0000-4000-8000-000000000001',
                          '--count', '1', '--difficulty-mix', 'easy=1,medium=0,hard=0', '--batch-difficulty', 'easy'])
            self.assertIn('synthetic gate failure', (Path(d) / 'llm-term-gate.log').read_text())
        self.assertEqual(rc, 4)
        self.assertEqual(api.call_count, 2)


class LlmContextTests(unittest.TestCase):
    def test_context_compiles_writer_safe_sections_and_manifest(self):
        with tempfile.TemporaryDirectory() as d:
            sig = Path(d) / 'signals.md'
            sig.write_text('| S# | category | fact | source URL · date read | fit | grade | safe |\n|---|---|---|---|---|---|---|\n| S1 | synthetic | Twelve school rainfall readings | https://example.test/source · today | fit | yes | yes |\n', encoding='utf-8')
            args = SimpleNamespace(
                run=d, grade=11, cards='L03=03', lesson_id=LESSON_ID,
                medium='sinhala', count=2, difficulty_mix='easy=1,medium=1,hard=0', sections='1.1',
                plan=None, signals=str(sig), dedup=None, notes=None, out=None, task=None,
            )
            with mock.patch.object(lc, 'brief', return_value='sections (1):\n  1.1 synthetic\nvocabulary: synthetic'), \
                 mock.patch.object(lc, 'lesson_section', return_value='writer-safe lesson prose'):
                lc.build(args)
            text = (Path(d) / 'llm-context.md').read_text(encoding='utf-8')
            manifest = json.loads((Path(d) / 'llm-context-manifest.json').read_text())
            translation_context = (Path(d) / 'llm-translation-context.md').read_text(encoding='utf-8')
        self.assertIn('Immutable precedence', text)
        self.assertIn('SCOPE-CARD BRIEF', text)
        self.assertIn('writer-safe lesson prose', text)
        self.assertLess(text.index('SCOPE-CARD BRIEF'), text.index('Writer-safe lesson section'))
        self.assertEqual(manifest['sections'], ['1.1'])
        self.assertEqual((manifest['lesson_key'], manifest['card']), ('L03', '03'))
        self.assertIn('"lesson_key": "L03"', text)
        self.assertEqual(manifest['signal_key_map'][0]['signal_key'], 's1-twelve-school-rainfall-readings')
        self.assertIn('SIGNAL KEY MAP', text)
        self.assertIn('writing natural Sinhala', translation_context)
        self.assertIn('Never copy lesson worked examples', text)

    def test_parse_mix_requires_exact_three_bands(self):
        self.assertEqual(lc.parse_mix('easy=1,medium=2,hard=3'), {'easy': 1, 'medium': 2, 'hard': 3})
        with self.assertRaises(SystemExit):
            lc.parse_mix('easy=1,medium=2')


if __name__ == '__main__':
    unittest.main()

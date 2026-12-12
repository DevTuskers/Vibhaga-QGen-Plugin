import copy, importlib.util, json, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent

def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    return mod

la = load('llm_author', HERE.parent / 'tools' / 'llm-author.py')
lc = load('llm_context', HERE.parent / 'tools' / 'llm-context.py')


def easy_question():
    return {
        'n': 1, 'difficulty': 'easy', 'signal_id': 'S1',
        'signal_source_url': 'https://example.test/signal', 'signal_key': 's1-test-signal',
        'task_chain': 'synthetic task chain', 'imperative_alignment': 'ask simplify; final gives simplified value',
        'diagram_candidate': False, 'diagram_reason': 'synthetic symbolic question needs no diagram',
        'self_audit': 'synthetic fixture',
        'stem': ('A school club keeps a small number card for a classroom activity. The teacher writes one surd on the board '
                 'and asks the pupils to simplify it carefully. The context is only a familiar classroom exercise, and every '
                 'needed value is printed here. Simplify the surd and state the result.'),
        'parts': [], 'approach': 'Write $12=4\\times3$.\n\n$\\sqrt{12}=2\\sqrt3$.', 'final': '$2\\sqrt3$',
        'check': '2*2*3 == 12', 'level': 'R',
    }


class LlmAuthorTests(unittest.TestCase):
    def args(self):
        return SimpleNamespace(count=1, difficulty_mix='easy=1,medium=0,hard=0')

    def test_subq_client_uses_strict_schema_and_parses_mocked_json(self):
        class Resp:
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def read(self):
                return json.dumps({'choices': [{'message': {'content': '{"questions": []}'}, 'finish_reason': 'stop'}], 'usage': {'total_tokens': 3}}).encode()
        captured = {}
        def fake_req(url, data=None, headers=None, method=None):
            captured['body'] = json.loads(data.decode())
            return object()
        with tempfile.TemporaryDirectory() as d, \
             mock.patch.dict('os.environ', {'SUBQ_API_KEY': 'synthetic'}), \
             mock.patch.object(la.urllib.request, 'Request', side_effect=fake_req), \
             mock.patch.object(la.urllib.request, 'urlopen', return_value=Resp()):
            data, usage = la.call_subq(Path(d), [{'role': 'user', 'content': 'x'}], 'synthetic', {'type': 'object'})
        self.assertEqual(data, {'questions': []})
        self.assertEqual(usage['total_tokens'], 3)
        self.assertTrue(captured['body']['response_format']['json_schema']['strict'])

    def test_validate_generation_accepts_minimal_valid_synthetic_batch(self):
        data = {'questions': [easy_question()]}
        errors = la.validate_generation(data, self.args(), la.check_tool())
        self.assertEqual(errors, [])

    def test_short_hard_draft_has_no_blocking_description_floor(self):
        q = easy_question()
        q.update(difficulty='hard', stem='Find the value of each expression.',
                 approach='', final='', check='', level='NA',
                 parts=[{'label': label, 'level': level, 'check': '2*2*3 == 12'}
                        for label, level in zip('abc', ('R', 'M', 'H'))])
        args = SimpleNamespace(count=1, difficulty_mix='easy=0,medium=0,hard=1')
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
            ]), SimpleNamespace(count=1, difficulty_mix="easy=0,medium=1,hard=0")),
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

        args = SimpleNamespace(count=1, difficulty_mix="easy=0,medium=1,hard=0")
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

    def test_validate_generation_rejects_false_or_invalid_check(self):
        q = easy_question(); q['check'] = '1+1 == 3'
        errors = la.validate_generation({'questions': [q]}, self.args(), la.check_tool())
        self.assertTrue(any('evaluates false' in x for x in errors))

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

    def test_apply_corrected_accepts_gemini_corrected_questions_array(self):
        en = {'questions': [easy_question()]}
        rows = [{'n': 1, 'stem_si': 'නිවැරදි සිංහල', 'parts': [], 'approach_si': 'පියවර', 'final_si': 'පිළිතුර වේ'}]
        merged = la.apply_corrected(en, rows)
        self.assertEqual(merged['questions'][0]['stem_si'], 'නිවැරදි සිංහල')

    def test_content_doc_strips_internal_metadata(self):
        q = easy_question()
        args = SimpleNamespace(id_seed='synthetic', batch_difficulty='easy', lesson_id='00000000-0000-4000-8000-000000000001')
        q['stem_si'] = 'සිංහල'; q['approach_si'] = 'පියවර'; q['final_si'] = 'පිළිතුර වේ'
        doc = la.content_doc({'questions': [q]}, args)
        row = doc['questions'][0]
        self.assertNotIn('self_audit', row)
        self.assertNotIn('imperative_alignment', row)
        self.assertNotIn('diagram_reason', row)
        self.assertEqual(row['check'], '2*2*3 == 12')
        self.assertEqual(doc['lessons']['L01'], '00000000-0000-4000-8000-000000000001')

    def test_multipart_content_doc_omits_top_level_answers(self):
        q = easy_question()
        part = {k: q[k] for k in ['approach', 'final', 'check', 'level']}
        part.update({'label': 'a', 'text': 'Simplify.', 'text_si': 'සරල කරන්න.', 'approach_si': 'පියවර', 'final_si': 'පිළිතුර වේ'})
        q['parts'] = [part]
        q['stem_si'] = 'සිංහල'
        args = SimpleNamespace(id_seed='synthetic', batch_difficulty='medium', lesson_id='00000000-0000-4000-8000-000000000001')
        row = la.content_doc({'questions': [q]}, args)['questions'][0]
        self.assertNotIn('approach', row)
        self.assertNotIn('final', row)
        self.assertEqual(row['parts'][0]['label'], 'a')

    def test_external_authoring_refuses_default_and_explicit_no_before_calls(self):
        args = ['--run', '/unused', '--grade', '11', '--lesson-id', 'synthetic',
                '--count', '1', '--difficulty-mix', 'hard=1']
        parsed = la.parse_args(args)
        self.assertEqual((parsed.external_llms, parsed.question_description_length, parsed.batch_difficulty),
                         ('no', 'small', 'easy'))
        with mock.patch.object(la, 'call_subq') as subq, mock.patch.object(la, 'call_gemini') as gemini:
            self.assertEqual(la.main(args), 2)
            self.assertEqual(la.main(args + ['--external-llms', 'No']), 2)
        subq.assert_not_called()
        gemini.assert_not_called()

    def test_main_end_to_end_with_mocked_external_apis(self):
        gen = {'questions': [easy_question()]}
        tr_rows = [{'n': 1, 'stem_si': 'සිංහල', 'parts': [], 'approach_si': 'පියවර', 'final_si': 'පිළිතුර වේ'}]
        audit = {'issues': [], 'english_stem_warnings': [], 'corrected_questions': copy.deepcopy(tr_rows)}
        calls = {'subq': 0}
        def fake_subq(run, messages, name, schema, *args, **kwargs):
            calls['subq'] += 1
            return (gen if calls['subq'] == 1 else {'questions': tr_rows}), {'total_tokens': 10, 'cost': 0}
        def fake_gemini(run, messages, name, schema, *args, **kwargs):
            return audit, {'total_tokens': 5, 'cost': 0}
        with tempfile.TemporaryDirectory() as d, \
             mock.patch.object(la, 'call_subq', side_effect=fake_subq), \
             mock.patch.object(la, 'call_gemini', side_effect=fake_gemini), \
             mock.patch.object(la, 'term_gate', return_value=(0, 'OK')), \
             mock.patch.object(la, 'content_gate', return_value=(0, 'OK')):
            (Path(d) / 'llm-context.md').write_text('synthetic context', encoding='utf-8')
            rc = la.main(['--run', d, '--grade', '11', '--external-llms', 'Yes', '--lesson-id', '00000000-0000-4000-8000-000000000001',
                          '--count', '1', '--difficulty-mix', 'easy=1,medium=0,hard=0', '--batch-difficulty', 'easy',
                          '--question-description-length', 'Large'])
            content = (Path(d) / 'content.yaml').read_text(encoding='utf-8')
            usage = json.loads((Path(d) / 'llm-usage.json').read_text())
        self.assertEqual(rc, 0)
        self.assertIn('signal_key: s1-test-signal', content)
        self.assertNotIn('imperative_alignment', content)
        self.assertEqual(len(usage['subq']), 2)
        self.assertEqual(len(usage['gemini']), 1)

    def test_main_automatically_regenerates_after_upstream_warning(self):
        gen = {'questions': [easy_question()]}
        tr_rows = [{'n': 1, 'stem_si': 'සිංහල', 'parts': [], 'approach_si': 'පියවර', 'final_si': 'පිළිතුර වේ'}]
        audits = [
            {'issues': [], 'english_stem_warnings': ['synthetic upstream warning'], 'corrected_questions': copy.deepcopy(tr_rows)},
            {'issues': [], 'english_stem_warnings': [], 'corrected_questions': copy.deepcopy(tr_rows)},
        ]
        calls = {'subq': 0, 'gemini': 0}
        def fake_subq(run, messages, name, schema, *args, **kwargs):
            calls['subq'] += 1
            return (gen if calls['subq'] in (1, 3) else {'questions': tr_rows}), {'total_tokens': 1, 'cost': 0}
        def fake_gemini(run, messages, name, schema, *args, **kwargs):
            audit = audits[calls['gemini']]; calls['gemini'] += 1
            return audit, {'total_tokens': 1, 'cost': 0}
        with tempfile.TemporaryDirectory() as d, \
             mock.patch.object(la, 'call_subq', side_effect=fake_subq), \
             mock.patch.object(la, 'call_gemini', side_effect=fake_gemini), \
             mock.patch.object(la, 'term_gate', return_value=(0, 'OK')), \
             mock.patch.object(la, 'content_gate', return_value=(0, 'OK')):
            (Path(d) / 'llm-context.md').write_text('synthetic context', encoding='utf-8')
            rc = la.main(['--run', d, '--grade', '11', '--external-llms', 'yes', '--lesson-id', '00000000-0000-4000-8000-000000000001',
                          '--count', '1', '--difficulty-mix', 'easy=1,medium=0,hard=0', '--batch-difficulty', 'easy'])
        self.assertEqual(rc, 0)
        self.assertEqual(calls['subq'], 4)
        self.assertEqual(calls['gemini'], 2)


class LlmContextTests(unittest.TestCase):
    def test_context_compiles_writer_safe_sections_and_manifest(self):
        with tempfile.TemporaryDirectory() as d:
            sig = Path(d) / 'signals.md'
            sig.write_text('| S# | category | fact | source URL · date read | fit | grade | safe |\n|---|---|---|---|---|---|---|\n| S1 | synthetic | Twelve school rainfall readings | https://example.test/source · today | fit | yes | yes |\n', encoding='utf-8')
            args = SimpleNamespace(
                run=d, grade=11, cards='L01=01', lesson_id='00000000-0000-4000-8000-000000000001',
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

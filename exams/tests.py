import copy
import json
import math
import shutil
import tempfile
from io import StringIO
from pathlib import Path

from django.conf import settings
from django.core.management import CommandError, call_command
from django.test import SimpleTestCase, TestCase, override_settings

from .adaptive import route_need, routes_for, taken_qids
from .content import ContentError, import_folder, validate_all, validate_folder
from .figures import TYPES, render_figure, validate_figure
from .grading import grade, is_correct, key_text, parse_number
from .models import AnswerKey, Module, Question, Test
from .richtext import rich, tag_error

SAMPLE = Path(settings.CONTENT_DIR) / '_sample'


class ParseNumberTests(SimpleTestCase):
    def test_valid_forms(self):
        self.assertEqual(parse_number('3.5'), 3.5)
        self.assertEqual(parse_number('.6667'), 0.6667)
        self.assertAlmostEqual(parse_number('-1/3'), -1 / 3)
        self.assertEqual(parse_number('7/2'), 3.5)
        self.assertEqual(parse_number(' 12 '), 12)
        self.assertEqual(parse_number('-0.5'), -0.5)
        self.assertEqual(parse_number('3,5'), 3.5)

    def test_invalid_forms(self):
        for raw in ('', None, 'abc', '1/0', '1.2.3', '--1', '1234567', '-12/345', '1e3', '2x', '/3'):
            self.assertTrue(math.isnan(parse_number(raw)), raw)

    def test_six_character_limit(self):
        self.assertEqual(parse_number('123456'), 123456)
        self.assertTrue(math.isnan(parse_number('1234567')))
        self.assertAlmostEqual(parse_number('-1/333'), -1 / 333)


class GradeTests(SimpleTestCase):
    mc = {'type': 'mc', 'answer': 'B', 'tolerance': None, 'show': ''}
    third = {'type': 'num', 'answer': [1 / 3], 'tolerance': None, 'show': ''}
    big = {'type': 'num', 'answer': [2500], 'tolerance': None, 'show': ''}
    tiny = {'type': 'num', 'answer': [0.0014], 'tolerance': 0.00005, 'show': ''}

    def test_mc(self):
        self.assertTrue(is_correct(self.mc, 'B'))
        self.assertTrue(is_correct(self.mc, 'b'))
        self.assertFalse(is_correct(self.mc, 'C'))
        self.assertFalse(is_correct(self.mc, ''))

    def test_truncated_decimals_accepted(self):
        for given in ('1/3', '.3333', '0.333', '.3334'):
            self.assertTrue(is_correct(self.third, given), given)
        for given in ('.33', '0.3', '.3340'):
            self.assertFalse(is_correct(self.third, given), given)

    def test_relative_tolerance(self):
        self.assertTrue(is_correct(self.big, '2501'))   # within 0.0006 × 2500 = 1.5
        self.assertFalse(is_correct(self.big, '2502'))

    def test_custom_tolerance(self):
        self.assertTrue(is_correct(self.tiny, '.0014'))
        self.assertFalse(is_correct(self.tiny, '.0015'))

    def test_any_accepted_answer(self):
        key = {'type': 'num', 'answer': [-2, 3], 'tolerance': None, 'show': ''}
        self.assertTrue(is_correct(key, '-2'))
        self.assertTrue(is_correct(key, '3'))
        self.assertFalse(is_correct(key, '2'))

    def test_grade_summary(self):
        keys = {'q1': self.mc, 'q2': self.third}
        r = grade(keys, {'q1': 'B', 'q2': '0.5'})
        self.assertEqual((r['score'], r['total']), (1, 2))
        self.assertEqual(r['detail'][1]['key'], '1/3')
        self.assertEqual(key_text({'type': 'num', 'answer': [3.5], 'show': ''}), '7/2')


def build_adaptive_test(m1_size=4):
    """Adaptive math test: Module 1 (m1_size qs, answer A), Module 2 easy and hard (2 qs each)."""
    test = Test.objects.create(slug='adaptive-t', title='Adaptive', subject='math', is_adaptive=True)
    mods = {
        'm1': Module.objects.create(test=test, order=1, name='M1', section='math', route='none'),
        'easy': Module.objects.create(test=test, order=2, name='M2 easy', section='math', route='easy'),
        'hard': Module.objects.create(test=test, order=3, name='M2 hard', section='math', route='hard'),
    }
    sizes = {'m1': m1_size, 'easy': 2, 'hard': 2}
    for name, module in mods.items():
        for i in range(sizes[name]):
            q = Question.objects.create(qid=f'{name}-{i}', test=test, module=module, order=i, subject='math', type='mc',
                                        text='?', choices=[{'id': c, 'text': c} for c in 'ABCD'])
            AnswerKey.objects.create(question=q, answer='A')
    return test


class AdaptiveTests(TestCase):
    def test_route_need(self):
        self.assertEqual(route_need('math', 22), 15)
        self.assertEqual(route_need('rw', 27), 15)
        self.assertEqual(route_need('math', 11), 8)   # ceil(11 × 15 / 22)
        self.assertEqual(route_need('rw', 4), 3)
        self.assertEqual(route_need('math', 40), 15)  # never more than 15

    def test_routing_and_taken_questions(self):
        from .grading import load_keys
        test = build_adaptive_test(m1_size=4)        # need ceil(4 × 15 / 22) = 3 correct
        keys = load_keys(test.questions.all())
        weak = {'m1-0': 'A', 'm1-1': 'A', 'm1-2': 'B'}
        strong = {'m1-0': 'A', 'm1-1': 'A', 'm1-2': 'A'}
        self.assertEqual(routes_for(test, keys, weak), {'math': 'easy'})
        self.assertEqual(routes_for(test, keys, strong), {'math': 'hard'})
        self.assertEqual(taken_qids(test, keys, strong), ['m1-0', 'm1-1', 'm1-2', 'm1-3', 'hard-0', 'hard-1'])
        self.assertEqual(taken_qids(test, keys, weak)[-2:], ['easy-0', 'easy-1'])


ALL_FIGURES = {
    'graph': {'type': 'graph', 'x': [-2, 6], 'y': [-3, 8], 'grid': 1, 'plots': [
        {'fn': 'x^2 - 4*x + 3', 'domain': [-1, 5], 'shade': 'above'}, {'points': [[1, 0], [3, 0]], 'label': True},
        {'segment': [[0, 0], [2, 3]], 'dashed': True}, {'vline': 4, 'shade': 'right'}, {'hline': 2}]},
    'scatter': {'type': 'scatter', 'points': [[1, 2], [2, 4], [3, 7]], 'fit': 'linear'},
    'bar': {'type': 'bar', 'categories': ['A', 'B'], 'values': [3, 5], 'ylabel': 'n'},
    'histogram': {'type': 'histogram', 'edges': [0, 10, 20], 'counts': [3, 5]},
    'line': {'type': 'line', 'series': [{'name': 'a', 'points': [[0, 1], [1, 3], [2, 2]]}]},
    'table': {'type': 'table', 'headers': ['x', 'y'], 'rows': [[1, '<script>2</script>']]},
    'numberline': {'type': 'numberline', 'x': [-3, 3], 'rays': [{'from': 1, 'dir': 'left'}],
                   'segments': [{'from': -2, 'to': 0, 'open': [True, False]}], 'points': [{'x': 2}]},
    'geometry': {'type': 'geometry', 'points': {'A': [0, 0], 'B': [4, 0], 'C': [0, 3], 'O': [2, 1]},
                 'polygons': [['A', 'B', 'C']], 'sides': [{'from': 'A', 'to': 'B', 'label': '4'}],
                 'circles': [{'center': 'O', 'r': 1}], 'arcs': [{'center': 'A', 'r': 1, 'from': 0, 'to': 90}],
                 'angles': [{'at': 'A', 'from': 'B', 'to': 'C', 'right': True}, {'at': 'B', 'from': 'A', 'to': 'C', 'label': 'x'}],
                 'ticks': [{'from': 'A', 'to': 'C'}], 'labels': [{'at': [1, 1], 'text': 'R'}], 'not_to_scale': True},
    'boxplot': {'type': 'boxplot', 'boxes': [{'label': 'A', 'min': 1, 'q1': 2, 'median': 3, 'q3': 4, 'max': 5},
                                             {'data': [1, 3, 5, 7, 9, 11]}]},
    'dotplot': {'type': 'dotplot', 'values': [1, 2, 2, 3]},
    'group': {'type': 'group', 'figures': [{'type': 'dotplot', 'values': [1, 2]}, {'type': 'dotplot', 'values': [2, 3]}]},
}


class FigureTests(SimpleTestCase):
    def test_every_type_renders(self):
        self.assertEqual(set(ALL_FIGURES), set(TYPES))
        for kind, spec in ALL_FIGURES.items():
            self.assertEqual(validate_figure(spec), [], kind)
            html = str(render_figure(spec))
            self.assertIn(f'fig-{kind}', html)
            self.assertNotIn('Figure error', html, kind)
            if kind == 'table':
                self.assertIn('<table', html)
                self.assertIn('&lt;script&gt;', html)  # cells are escaped
            else:
                self.assertIn('<svg', html)

    def test_point_must_lie_on_function(self):
        spec = {'type': 'graph', 'x': [-5, 5], 'y': [-5, 5], 'plots': [{'fn': 'x^2'}, {'points': [[1, 2]]}]}
        self.assertTrue(any('not on' in e for e in validate_figure(spec)))
        spec['plots'][1]['free'] = True
        self.assertEqual(validate_figure(spec), [])
        spec = {'type': 'graph', 'x': [-5, 5], 'y': [-5, 5], 'plots': [{'fn': '2x+1', 'points': [[1, 3], [0, 0]]}]}
        self.assertEqual(len(validate_figure(spec)), 1)

    def test_invalid_specs(self):
        self.assertTrue(validate_figure({'type': 'pie'}))
        self.assertTrue(validate_figure({'type': 'graph', 'x': [5, 1], 'y': [0, 1]}))
        self.assertTrue(validate_figure({'type': 'graph', 'x': [0, 1], 'y': [0, 1], 'plots': [{'fn': "__import__('os')"}]}))
        self.assertTrue(validate_figure({'type': 'graph', 'x': [0, 1], 'y': [0, 1], 'plots': [{'fn': 'exec(x)'}]}))
        self.assertTrue(validate_figure({'type': 'geometry', 'points': {'A': [0, 0]}, 'polygons': [['A', 'Z']]}))
        self.assertIn('Figure error', str(render_figure({'type': 'bar', 'categories': ['a'], 'values': []})))

    def test_graph_region_and_titles(self):
        spec = {'type': 'graph', 'x': [0, 10], 'y': [0, 500], 'grid': [1, 25], 'ticks': [1, 50], 'title': 'Cost & time',
                'xtitle': 'Time (hours)', 'ytitle': 'Cost', 'plots': [{'region': [[0, 0], [4, 200], [4, 0]]}]}
        self.assertEqual(validate_figure(spec), [])
        html = str(render_figure(spec))
        for text in ('Cost &amp; time', 'Time (hours)', '>500<', '>450<'):
            self.assertIn(text, html)
        spec['plots'][0]['region'] = [[0, 0], [4, 200]]
        self.assertTrue(validate_figure(spec))

    def test_bar_options(self):
        base = {'type': 'bar', 'categories': ['A', 'B'], 'series': [{'name': 'one', 'values': [40, 70]}, {'name': 'two', 'values': [60, 30]}], 'y': [0, 100]}
        stacked = {**base, 'stacked': True, 'value_labels': '%'}
        self.assertEqual(validate_figure(stacked), [])
        self.assertIn('70%', str(render_figure(stacked)))
        self.assertTrue(validate_figure({**stacked, 'y': [0, 90]}))                       # the total is off the axis
        self.assertTrue(validate_figure({**base, 'y': [0, 50]}))
        ref = {**base, 'refline': {'value': 50, 'label': 'baseline'}}
        self.assertEqual(validate_figure(ref), [])
        self.assertIn('baseline', str(render_figure(ref)))
        self.assertTrue(validate_figure({**ref, 'horizontal': True}))
        self.assertIn('<svg', str(render_figure({**base, 'horizontal': True})))
        base['series'][0]['marks'] = ['*']
        self.assertTrue(validate_figure(base))

    def test_line_with_reversed_axis(self):
        def first_x(**extra):
            html = str(render_figure({'type': 'line', 'points': [[4, 1], [10, 2]], 'y': [0, 3], **extra}))
            return float(html.split("d='M")[1].split(',')[0])
        self.assertLess(first_x(), first_x(x_reverse=True))
        self.assertTrue(validate_figure({'type': 'line', 'points': [[0, 1], [1, 9]], 'y': [0, 3]}))

    def test_line_with_names_and_notes(self):
        spec = {'type': 'line', 'points': [[1, 1], [2, 2]], 'y': [0, 3], 'xnames': ['Mon', 'Tue'], 'notes': [{'at': [2, 2], 'text': '(Tue, 2)'}]}
        self.assertEqual(validate_figure(spec), [])
        html = str(render_figure(spec))
        for text in ('Mon', 'Tue', '(Tue, 2)'):
            self.assertIn(text, html)
        self.assertTrue(validate_figure({**spec, 'xnames': ['Mon']}))

    def test_group(self):
        table = {'type': 'table', 'headers': ['x'], 'rows': [['1']]}
        dots = {'type': 'dotplot', 'values': [1, 2, 2]}
        spec = {'type': 'group', 'figures': [table, dots]}
        self.assertEqual(validate_figure(spec), [])
        html = str(render_figure(spec))
        self.assertIn('<table', html)
        self.assertIn('<svg', html)
        self.assertTrue(validate_figure({'type': 'group', 'figures': [table]}))
        self.assertTrue(validate_figure({'type': 'group', 'figures': [table, spec]}))
        self.assertIn('figures[1]', validate_figure({'type': 'group', 'figures': [table, {'type': 'pie'}]})[0])

    def test_table_groups_and_ellipses(self):
        table = {'type': 'table', 'headers': ['', 'Blue', 'Brown'], 'rows': [['A', '1', '2']], 'groups': [['', 1], ['Eye color', 2]]}
        self.assertEqual(validate_figure(table), [])
        self.assertIn("colspan='2'>Eye color", str(render_figure(table)))
        self.assertTrue(validate_figure({**table, 'groups': [['Eye color', 2]]}))
        shape = {'type': 'geometry', 'points': {'O': [0, 0], 'A': [3, 4]}, 'segments': [['O', 'A']], 'ellipses': [{'center': 'O', 'rx': 3, 'ry': 1, 'back_dashed': True}]}
        self.assertEqual(validate_figure(shape), [])
        self.assertIn('dasharray', str(render_figure(shape)))
        self.assertTrue(validate_figure({**shape, 'ellipses': [{'center': 'O', 'rx': 0, 'ry': 1}]}))

    def test_geometry_shading_dimensions_and_dots(self):
        spec = {'type': 'geometry', 'points': {'A': [0, 0], 'B': [6, 0], 'C': [3, 4], 'O': [3, 1]}, 'hide_points': True,
                'segments': [['A', 'B']], 'shaded': [['A', 'B', 'C']], 'dots': ['O'], 'dims': [{'from': [0, -1], 'to': [6, -1]}],
                'ellipses': [{'center': 'O', 'rx': 2, 'ry': 1, 'half': 'front'}], 'labels': [{'at': 'C', 'text': 'x°'}, {'at': 'A', 'text': '5 cm'}]}
        self.assertEqual(validate_figure(spec), [])
        html = str(render_figure(spec))
        self.assertIn('#BFC0C2', html)
        self.assertEqual(html.count('<circle'), 1)       # the dot
        self.assertEqual(html.count(' A'), 1)            # half an ellipse is one arc
        self.assertRegex(html, r"font-style='italic'[^>]*>x°")
        self.assertNotRegex(html, r"font-style='italic'[^>]*>5 cm")
        for bad in ({'shaded': [['A', 'Z', 'B']]}, {'dots': ['Z']}, {'dims': [{'from': 'A'}]}, {'ellipses': [{'center': 'O', 'rx': 2, 'ry': 1, 'half': 'top'}]}):
            self.assertTrue(validate_figure({**spec, **bad}), bad)

    def test_graph_circle_and_note(self):
        spec = {'type': 'graph', 'x': [-6, 6], 'y': [-6, 6], 'plots': [{'circle': [1, 2, 3]}, {'note': '(2, k)', 'at': [2, 5]}]}
        self.assertEqual(validate_figure(spec), [])
        self.assertIn('(2, k)', str(render_figure(spec)))
        for bad in ({'circle': [1, 2]}, {'circle': [1, 2, 0]}, {'note': 'k'}):
            self.assertTrue(validate_figure({**spec, 'plots': [bad]}), bad)


class RichTextTests(SimpleTestCase):
    def test_only_the_three_tags_survive(self):
        self.assertEqual(rich('a <u>b</u> <script>x</script> <u onclick="x">'),
                         'a <u>b</u> &lt;script&gt;x&lt;/script&gt; &lt;u onclick=&quot;x&quot;&gt;')

    def test_dollar_signs(self):
        self.assertEqual(rich('\\$5 and \\$10'), '<span>$</span>5 and <span>$</span>10')
        self.assertEqual(rich('$x = \\$5$'), '$x = \\$5$')          # inside a formula KaTeX handles it

    def test_unbalanced_tags(self):
        self.assertEqual(tag_error('<u>a</u> <b>c</b>'), '')
        self.assertTrue(tag_error('<u>a'))
        self.assertTrue(tag_error('<u><b>a</u></b>'))
        self.assertEqual(rich('<u>a'), '&lt;u&gt;a')


class TopicTests(TestCase):
    def test_topic_is_imported_and_checked(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        folder = tmp / 'topics'
        shutil.copytree(SAMPLE, folder)
        path = folder / 'questions.json'
        questions = json.loads(path.read_text(encoding='utf-8'))
        questions[0].update(topic=['Algebra', 'Linear functions'], in_tests=True)
        path.write_text(json.dumps(questions), encoding='utf-8')
        import_folder(folder)
        q = Question.objects.get(qid=questions[0]['qid'])
        self.assertEqual((q.topic_path, q.in_tests), (['Algebra', 'Linear functions'], True))
        q = Question.objects.get(qid=questions[1]['qid'])
        self.assertEqual((q.topic_path, q.in_tests), ([q.skill], False))        # no topic: the skill is the only level
        for bad in ({'topic': 'Algebra'}, {'topic': ['A > B']}, {'topic': ['']}, {'in_tests': 'yes'}):
            path.write_text(json.dumps([{**questions[0], **bad}, *questions[1:]]), encoding='utf-8')
            self.assertEqual(len(validate_folder(folder)[0]), 1, bad)


class ContentTests(TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)

    def make(self, name='t1', mutate=None):
        folder = self.tmp / name
        if folder.exists():
            shutil.rmtree(folder)
        shutil.copytree(SAMPLE, folder)
        if mutate:
            data = {f: json.loads((folder / f).read_text(encoding='utf-8')) for f in ('meta.json', 'questions.json', 'key.json')}
            mutate(data)
            for f, v in data.items():
                (folder / f).write_text(json.dumps(v), encoding='utf-8')
        return folder

    def errors(self, mutate):
        return validate_folder(self.make(mutate=mutate))[0]

    def test_sample_is_valid(self):
        self.assertEqual(validate_folder(SAMPLE)[0], [])

    def test_question_without_key(self):
        errs = self.errors(lambda d: d['key.json'].pop('sample-02'))
        self.assertTrue(any('has no key' in e for e in errs))

    def test_key_without_question(self):
        errs = self.errors(lambda d: d['key.json'].update({'ghost': {'answer': 'A'}}))
        self.assertTrue(any('key without a question' in e for e in errs))

    def test_duplicate_qid(self):
        errs = self.errors(lambda d: d['questions.json'].append(copy.deepcopy(d['questions.json'][0])))
        self.assertTrue(any('duplicate qid' in e for e in errs))

    def test_mc_answer_not_a_choice(self):
        errs = self.errors(lambda d: d['key.json']['sample-01'].update(answer='E'))
        self.assertTrue(any('not one of the choices' in e for e in errs))

    def test_invalid_figure(self):
        errs = self.errors(lambda d: d['questions.json'][0].update(figure={'type': 'pie'}))
        self.assertTrue(any('Unknown figure type' in e for e in errs))

    def test_point_not_on_function(self):
        def bad_point(d):
            d['questions.json'][0]['figure']['plots'][1]['points'].append([4, 4])
        errs = self.errors(bad_point)
        self.assertTrue(any('is not on' in e for e in errs))

    def test_schema_errors(self):
        errs = self.errors(lambda d: d['meta.json'].update(kind='quiz', subject='art'))
        self.assertEqual(len([e for e in errs if 'meta.json' in e]), 2)
        errs = self.errors(lambda d: d['questions.json'][1].update(type='essay'))
        self.assertTrue(any('"type"' in e for e in errs))

    def test_unbalanced_tag_and_unknown_difficulty(self):
        errs = self.errors(lambda d: d['questions.json'][0].update(text='An <u>open tag'))
        self.assertTrue(any('never closed' in e for e in errs))
        self.assertEqual(self.errors(lambda d: d['questions.json'][0].update(difficulty='')), [])
        self.assertTrue(self.errors(lambda d: d['questions.json'][0].update(difficulty='brutal')))

    def test_qid_unique_across_folders(self):
        self.make('a')
        self.make('b', mutate=lambda d: d['meta.json'].update(slug='other'))
        report = validate_all(self.tmp)
        self.assertTrue(any('also used in' in e for e in report['b']))

    def test_import_is_idempotent(self):
        folder = self.make()
        r1 = import_folder(folder)
        self.assertEqual((r1['created'], r1['test']), (6, 'created'))
        r2 = import_folder(folder)
        self.assertEqual((r2['unchanged'], r2['test'], r2['created'], r2['updated']), (6, 'unchanged', 0, 0))
        self.assertEqual(AnswerKey.objects.get(question__qid='sample-06').answer, [3.5])

    def test_import_updates_and_deletes(self):
        folder = self.make()
        import_folder(folder)

        def edit(d):
            d['key.json']['sample-01']['answer'] = 'B'
            d['questions.json'].pop()
            d['key.json'].pop('sample-06')
        self.make('t1-edit', mutate=edit)
        shutil.rmtree(folder)
        (self.tmp / 't1-edit').rename(folder)
        r = import_folder(folder)
        self.assertEqual((r['updated'], r['deleted']), (1, 1))
        self.assertEqual(AnswerKey.objects.get(question__qid='sample-01').answer, 'B')

    def test_import_refuses_slug_change(self):
        folder = self.make()
        import_folder(folder)
        meta = json.loads((folder / 'meta.json').read_text(encoding='utf-8'))
        meta['slug'] = 'renamed'
        (folder / 'meta.json').write_text(json.dumps(meta), encoding='utf-8')
        with self.assertRaises(ContentError):
            import_folder(folder)
        self.assertFalse(Test.objects.filter(slug='renamed').exists())

    def test_invalid_content_imports_nothing(self):
        folder = self.make(mutate=lambda d: d['key.json'].pop('sample-01'))
        with self.assertRaises(ContentError):
            import_folder(folder)
        self.assertEqual(Question.objects.count(), 0)

    def test_commands(self):
        with override_settings(CONTENT_DIR=self.tmp):
            self.make()
            out = StringIO()
            call_command('validate_content', '--all', stdout=out)
            call_command('import_content', 'sample-math', stdout=out)
            self.assertIn('6 created', out.getvalue())
            self.make('broken', mutate=lambda d: (d['meta.json'].update(slug='broken'),
                                                  d['key.json'].pop('sample-01')))
            with self.assertRaises(CommandError):
                call_command('validate_content', '--all', stdout=StringIO())
            with self.assertRaises(CommandError):
                call_command('validate_content', stdout=StringIO())

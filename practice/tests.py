import json
import shutil
import tempfile
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.contrib.auth.models import User
from django.test import TestCase

from exams.content import _question_used, import_folder
from exams.models import Question

from . import services
from .models import HISTORY_LIMIT, PracticeAttempt, PracticeSession, QuestionNote, VocabNote

SAMPLE = Path(settings.CONTENT_DIR) / '_sample'


def import_sample_as(kind, slug, prefix):
    """Import the sample test again as another kind, with its own slug and qids."""
    tmp = Path(tempfile.mkdtemp())
    folder = tmp / slug
    shutil.copytree(SAMPLE, folder)
    meta = json.loads((folder / 'meta.json').read_text(encoding='utf-8'))
    meta.update(slug=slug, kind=kind, minutes=None)
    qs = json.loads((folder / 'questions.json').read_text(encoding='utf-8'))
    for q in qs:
        q['qid'] = q['qid'].replace('sample', prefix)
    key = {k.replace('sample', prefix): v for k, v in json.loads((folder / 'key.json').read_text(encoding='utf-8')).items()}
    for name, data in (('meta.json', meta), ('questions.json', qs), ('key.json', key)):
        (folder / name).write_text(json.dumps(data), encoding='utf-8')
    import_folder(folder)
    shutil.rmtree(tmp)


class Base(TestCase):
    def setUp(self):
        import_folder(SAMPLE)                              # a mock: never checkable in practice
        import_sample_as('practice_bank', 'bank', 'bank')
        import_sample_as('homework', 'hw-1', 'hw')
        self.user = User.objects.create_user('ali', 'ali@example.com', 'pw-12345-long')
        self.client.force_login(self.user)

    def check(self, **body):
        return self.client.post('/api/practice/check/', json.dumps(body), content_type='application/json')


class CheckFlowTests(Base):
    def test_wrong_then_right(self):
        r = self.check(qid='bank-01', answer='B', seconds=12).json()
        self.assertEqual(r['correct'], False)
        self.assertEqual(set(r), {'correct', 'history'})         # nothing about the answer
        r = self.check(qid='bank-01', answer='C', seconds=5).json()
        self.assertTrue(r['correct'])
        self.assertEqual(r['key'], 'C')
        self.assertIn('halfway between them', r['solution'])
        a = PracticeAttempt.objects.get()
        self.assertEqual((a.correct, a.tries, a.solved, a.revealed, a.given), (False, 2, True, False, 'C'))
        self.assertEqual([h['ok'] for h in a.history], [False, True])

    def test_right_on_first_try(self):
        r = self.check(qid='bank-06', answer='3.5').json()
        self.assertTrue(r['correct'])
        self.assertTrue(PracticeAttempt.objects.get().correct)

    def test_reveal_counts_as_incorrect(self):
        r = self.check(qid='bank-02', reveal=True).json()
        self.assertTrue(r['revealed'])
        self.assertEqual(r['key'], '35')
        self.check(qid='bank-02', answer='35')
        a = PracticeAttempt.objects.get()
        self.assertFalse(a.correct)
        self.assertTrue(a.revealed)

    def test_mock_questions_cannot_be_checked(self):
        res = self.check(qid='sample-01', answer='C')
        self.assertEqual(res.status_code, 400)
        self.assertNotIn('halfway', res.content.decode())
        res = self.check(qid='sample-01', reveal=True)
        self.assertEqual(res.status_code, 400)
        self.assertFalse(PracticeAttempt.objects.exists())

    def test_solution_only_after_solving(self):
        self.assertEqual(self.check(qid='bank-03', solution=True).status_code, 400)
        self.check(qid='bank-03', answer='A')
        self.assertIn('open circle', self.check(qid='bank-03', solution=True).json()['solution'])

    def test_history_keeps_last_40(self):
        for _ in range(HISTORY_LIMIT + 5):
            self.check(qid='bank-02', answer='1')
        a = PracticeAttempt.objects.get()
        self.assertEqual(len(a.history), HISTORY_LIMIT)
        self.assertEqual(a.tries, HISTORY_LIMIT + 5)

    def test_homework_questions_can_be_checked(self):
        self.assertTrue(self.check(qid='hw-03', answer='A').json()['correct'])

    def test_skill_accuracy(self):
        self.check(qid='bank-01', answer='C')
        self.check(qid='bank-02', answer='1')
        self.check(qid='bank-02', answer='35')
        rows = {r['skill']: r for r in services.skill_accuracy(self.user)}
        self.assertEqual((rows['Nonlinear functions']['first_try'], rows['Nonlinear functions']['n']), (1, 1))
        self.assertEqual(rows['Linear functions']['pct'], 0)


class SessionTests(Base):
    def test_questions_carry_their_difficulty_but_no_key(self):
        Question.objects.filter(qid='bank-01').update(difficulty='hard')
        q = services.bundle(['bank-01', 'sample-01'])
        self.assertEqual([x['qid'] for x in q], ['bank-01'])
        self.assertEqual(q[0]['difficulty'], 'hard')          # "View by Difficulty"
        self.assertFalse({'answer', 'solution', 'why', 'key'} & set(q[0]))

    def test_save_and_update_session(self):
        body = {'subject': 'math', 'title': 'Algebra', 'ids': ['bank-01', 'bank-02', 'sample-01', 'nope'], 'i': 1,
                'marked': {'bank-02': True}, 'st': {'bank-01': {'w': ['B'], 's': True, 'r': False, 'a': 'C'}}}
        res = self.client.post('/api/practice/sessions/', json.dumps(body), content_type='application/json').json()
        s = PracticeSession.objects.get()
        self.assertEqual(s.question_ids, ['bank-01', 'bank-02'])  # mock and unknown ids are dropped
        self.assertEqual(res['session']['serverId'], s.pk)
        body.update(serverId=s.pk, i=0)
        self.client.put('/api/practice/sessions/', json.dumps(body), content_type='application/json')
        s.refresh_from_db()
        self.assertEqual(s.index, 0)
        self.assertEqual(self.client.get(f'/practice/session/{s.pk}/').status_code, 200)
        other = User.objects.create_user('other', password='x')
        self.client.force_login(other)
        self.assertEqual(self.client.get(f'/practice/session/{s.pk}/').status_code, 404)

    def test_session_limit(self):
        for i in range(60):
            PracticeSession.objects.create(user=self.user, subject='math', title=str(i), question_ids=['bank-01'])
        _, error = services.save_session(self.user, {'ids': ['bank-01']})
        self.assertIn('60', error)

    def test_pages(self):
        for url in ['/practice/', '/practice/?subject=math', '/practice/session/', '/homework/', '/homework/hw-1/', '/notes/']:
            self.assertEqual(self.client.get(url).status_code, 200, url)
        res = self.client.get('/practice/session/new/?subject=math&count=3')
        self.assertEqual(res.status_code, 200)
        self.assertNotIn('halfway between them', res.content.decode())
        self.assertEqual(self.client.get('/practice/session/new/?subject=english').status_code, 302)
        self.assertEqual(self.client.get('/homework/sample-math/').status_code, 404)

    def test_bank_opens_on_a_subject_with_questions(self):
        self.assertEqual(self.client.get('/practice/').context['subject'], 'math')
        Question.objects.filter(test__slug='bank').update(subject='english')
        self.assertEqual(self.client.get('/practice/').context['subject'], 'english')
        self.assertEqual(self.client.get('/practice/?subject=math').context['subject'], 'math')

    def flag(self, qid, **data):
        return self.client.post('/api/practice/flag/', json.dumps({'qid': qid, **data}), content_type='application/json')

    def new_ids(self, query):
        res = self.client.get(f'/practice/session/new/?subject=math&count=50&{query}')
        return [q['qid'] for q in res.context['questions']] if res.status_code == 200 else []

    def test_topic_tree_and_topic_filter(self):
        Question.objects.filter(qid='bank-01').update(topic='Algebra > Linear functions > Slope')
        Question.objects.filter(qid='bank-02').update(topic='Algebra > Linear functions')
        Question.objects.filter(qid='bank-03').update(topic='Algebra > Linear equations')
        algebra = next(n for n in self.client.get('/practice/').context['tree'] if n['name'] == 'Algebra')
        self.assertEqual([(c['name'], c['n']) for c in algebra['children']], [('Linear functions', 2), ('Linear equations', 1)])
        types = algebra['children'][0]['children']
        self.assertEqual([t['name'] for t in types], ['Slope', services.UNSORTED])
        self.assertEqual(self.new_ids('topic=Algebra'), ['bank-01', 'bank-02', 'bank-03'])
        self.assertEqual(self.new_ids('topic=Algebra > Linear'), [])                     # whole names only
        self.assertEqual(self.new_ids(f"topic={types[1]['path']}"), ['bank-02'])
        self.assertEqual(self.new_ids('topic=Algebra > Linear functions > Slope&topic=Algebra > Linear equations'),
                         ['bank-01', 'bank-03'])
        self.assertEqual(self.new_ids('topic=Algebra&start=Algebra > Linear equations'), ['bank-03'])

    def test_difficulty_takes_several_levels(self):
        Question.objects.filter(test__slug='bank').update(difficulty='easy')
        Question.objects.filter(qid='bank-01').update(difficulty='hard')
        Question.objects.filter(qid='bank-02').update(difficulty='medium')
        Question.objects.filter(qid='bank-03').update(difficulty='')
        self.assertEqual(self.new_ids('difficulty=hard'), ['bank-01'])
        self.assertEqual(self.new_ids('difficulty=hard&difficulty=medium'), ['bank-01', 'bank-02'])
        self.assertEqual(len(self.new_ids('difficulty=hard&difficulty=medium&difficulty=easy')), 6)    # all = no filter

    def test_status_filters(self):
        self.check(qid='bank-01', answer='C', clean=True)      # right on the first try
        self.check(qid='bank-02', answer='1', clean=True)      # missed
        self.flag('bank-03', marked=True)
        self.assertEqual(self.new_ids('solved=first'), ['bank-01'])
        self.assertEqual(self.new_ids('solved=missed'), ['bank-02'])
        self.assertEqual(self.new_ids('solved=new'), ['bank-03', 'bank-04', 'bank-05', 'bank-06'])
        self.assertEqual(self.new_ids('marked=yes'), ['bank-03'])
        self.assertEqual(self.new_ids('redo=yes'), ['bank-02'])
        self.assertEqual(len(self.new_ids('redo=no')), 5)
        Question.objects.filter(qid='bank-04').update(in_tests=True)
        self.assertNotIn('bank-04', self.new_ids('in_tests=exclude'))
        self.assertIn('bank-04', self.new_ids(''))
        # The numbers the page counts with agree with the server.
        rows = services.bank_rows(self.user, 'math')
        self.assertEqual(sum(f[-1] for f in services.facets(rows)), 6)

    def test_redo_list(self):
        self.check(qid='bank-02', answer='1', clean=True)
        self.check(qid='bank-02', answer='35', clean=False)    # right, but after a miss: stays
        self.assertEqual(services.flags(self.user, ['bank-02']), {'bank-02': {'marked': False, 'redo': True}})
        self.check(qid='bank-02', answer='35', clean=True)
        self.assertEqual(services.flags(self.user, ['bank-02']), {})
        self.check(qid='bank-01', reveal=True)
        self.flag('bank-01', marked=True)
        self.assertEqual(self.flag('bank-01', redo=False).json(), {'marked': True, 'redo': False})
        self.assertEqual(self.flag('sample-01', marked=True).status_code, 400)       # mocks have no practice marks
        self.client.logout()
        self.assertEqual(self.flag('bank-01', marked=True).status_code, 401)

    def test_volume_and_time(self):
        url = '/practice/session/new/?subject=math'
        self.assertEqual(len(self.client.get(f'{url}&count=custom&custom=4').context['questions']), 4)
        for bad in ('0', '-3', '', 'x', '99999'):
            self.assertIn(len(self.client.get(f'{url}&count=custom&custom={bad}').context['questions']), (1, 6))
        self.assertEqual(self.client.get(f'{url}&count=10').context['session']['limit'], 0)
        timed = self.client.get(f'{url}&count=custom&custom=4&timing=timed').context['session']
        self.assertEqual((timed['limit'], timed['left']), (4 * services.PACE['math'],) * 2)
        s, _ = services.save_session(self.user, {'ids': ['bank-01'], 'limit': 95, 'left': 5000})
        self.assertEqual((s.as_client()['limit'], s.as_client()['left']), (95, 95))

    def test_a_session_is_capped(self):
        with mock.patch.object(services, 'SESSION_QUESTIONS', 2):
            for count in (0, -1, 500):
                self.assertEqual(len(services.pick_questions(self.user, 'math', count=count)), 2)
        self.assertEqual(len(services.pick_questions(self.user, 'math', count=0)), 6)

    def test_questions_api_never_serves_mock_questions(self):
        data = self.client.get('/api/practice/questions/?ids=bank-01,sample-01').json()
        self.assertEqual([q['qid'] for q in data['questions']], ['bank-01'])


class NoteTests(Base):
    def test_notes(self):
        res = self.client.post('/api/notes/', json.dumps({'word': 'ubiquitous', 'meaning': 'everywhere', 'qid': 'bank-01',
                                                          'context': 'It is ubiquitous.'}), content_type='application/json')
        nid = res.json()['note']['id']
        self.assertEqual(self.client.get('/api/notes/?q=ubiq').json()['notes'][0]['word'], 'ubiquitous')
        self.assertContains(self.client.get('/notes/?q=every'), 'ubiquitous')
        self.client.delete(f'/api/notes/{nid}/')
        self.assertFalse(VocabNote.objects.exists())
        self.assertEqual(self.client.post('/api/notes/', json.dumps({'word': ' '}), content_type='application/json').status_code, 400)


class QuestionNoteTests(Base):
    HL = {'p': 'l', 's': 0, 'e': 9, 'c': 'yellow', 'q': 'The graph', 'n': 'look here'}

    def save(self, **body):
        return self.client.post('/api/question-notes/', json.dumps(body), content_type='application/json')

    def test_saved_and_shown_again(self):
        self.assertEqual(self.save(qid='bank-01', text=' vertex! ', hl=[self.HL]).status_code, 200)
        self.client.post('/api/notes/', json.dumps({'word': 'vertex', 'meaning': 'top', 'qid': 'bank-01'}), content_type='application/json')
        saved = self.client.get('/api/practice/questions/?ids=bank-01').json()['notes']['bank-01']
        self.assertEqual(saved['text'], 'vertex!')
        self.assertEqual(saved['hl'], [self.HL])
        self.assertEqual(saved['words'][0]['word'], 'vertex')
        page = self.client.get('/practice/question/bank-01/')
        self.assertEqual(page.context['config']['notes']['bank-01']['text'], 'vertex!')
        self.assertContains(self.client.get('/notes/'), 'vertex!')
        self.assertContains(self.client.get('/notes/?q=look+here'), '/practice/question/bank-01/')
        self.assertNotContains(self.client.get('/notes/?q=nothing'), '/practice/question/bank-01/')

    def test_replaced_then_deleted_when_empty(self):
        self.save(qid='bank-01', text='one', hl=[])
        self.save(qid='bank-01', text='two', hl=[])
        self.assertEqual(QuestionNote.objects.get().text, 'two')
        self.save(qid='bank-01', text='  ', hl=[])
        self.assertFalse(QuestionNote.objects.exists())

    def test_bad_input(self):
        self.assertEqual(self.save(qid='nope', text='x').status_code, 400)
        self.assertEqual(self.save(qid=['bank-01'], text='x').status_code, 400)
        bad = [None, 3, {}, {**self.HL, 'c': 'red;'}, {**self.HL, 's': 9}, {**self.HL, 'e': '9'}, {**self.HL, 'p': 'x'}, {**self.HL, 'c': []}]
        self.save(qid='bank-01', text='x', hl=bad)
        self.assertEqual(QuestionNote.objects.get().highlights, [])

    def test_private(self):
        self.save(qid='bank-01', text='secret', hl=[])
        note = QuestionNote.objects.get()
        self.client.force_login(User.objects.create_user('vali', 'vali@example.com', 'pw-12345-long'))
        self.assertNotContains(self.client.get('/notes/'), 'secret')
        self.assertEqual(self.client.get('/api/practice/questions/?ids=bank-01').json()['notes'], {})
        self.client.post(f'/notes/question/{note.pk}/delete/')
        self.assertTrue(QuestionNote.objects.exists())

    def test_notes_on_a_mock_link_to_the_test_and_never_open_it_in_practice(self):
        self.save(qid='sample-01', text='mock note', hl=[])
        page = self.client.get('/notes/')
        self.assertContains(page, 'mock note')
        self.assertNotContains(page, '/practice/question/sample-01/')
        self.assertEqual(self.client.get('/practice/question/sample-01/').status_code, 404)

    def test_eliminated_choices_are_kept_with_the_session(self):
        body = {'ids': ['bank-01'], 'subject': 'math', 'title': 'T', 'st': {'bank-01': {'w': [], 'x': ['C', 'A', 'A', 'Z', 5]}}}
        res = self.client.post('/api/practice/sessions/', json.dumps(body), content_type='application/json')
        self.assertEqual(res.json()['session']['st']['bank-01']['x'], ['A', 'C'])

    def test_import_keeps_a_question_with_notes(self):
        self.save(qid='bank-01', text='keep me', hl=[])
        self.assertTrue(_question_used(Question.objects.get(qid='bank-01')))
        self.assertFalse(_question_used(Question.objects.get(qid='bank-02')))

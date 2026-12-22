import json
import shutil
import tempfile
from pathlib import Path

from django.conf import settings
from django.contrib.auth.models import User
from django.test import TestCase

from exams.content import import_folder

from . import services
from .models import HISTORY_LIMIT, PracticeAttempt, PracticeSession, VocabNote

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

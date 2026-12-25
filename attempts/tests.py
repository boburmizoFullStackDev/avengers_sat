import json
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone

from exams.content import import_folder
from exams.models import AnswerKey, Question, Test
from exams.tests import build_adaptive_test

from . import services
from .models import Submission, TestProgress

SAMPLE = settings.CONTENT_DIR / '_sample'
SECRET_FIELDS = {'answer', 'solution', 'why', 'mistakes', 'desmos_steps', 'key', 'tolerance', 'show'}
SAMPLE_SECRETS = ['halfway between them', 'Pythagorean theorem', 'forgot to add the starting value',
                  'Open circle: $2$ is not included', 'Click the intersection point', '7/2 or 3.5']


def ms(dt=None):
    return int((dt or timezone.now()).timestamp() * 1000)


class Base(TestCase):
    def setUp(self):
        import_folder(SAMPLE)
        self.test = Test.objects.get(slug='sample-math')
        self.user = User.objects.create_user('ali', 'ali@example.com', 'pw-12345-long')
        self.client.force_login(self.user)

    def put_progress(self, **state):
        state.setdefault('test', 'sample-math')
        return self.client.put('/api/progress/', json.dumps({'items': [state]}), content_type='application/json')

    def submit(self, answers, slug='sample-math', **extra):
        body = {'answers': answers, **extra}
        return self.client.post(f'/api/tests/{slug}/submit/', json.dumps(body), content_type='application/json')


ALL_RIGHT = {'sample-01': 'C', 'sample-02': '35', 'sample-03': 'A', 'sample-04': '10', 'sample-05': 'A', 'sample-06': '7/2'}


class AnswerKeyLeakTests(Base):
    """Answer keys never reach the browser before the student submits."""

    def find_secret_keys(self, obj, path='$'):
        found = []
        if isinstance(obj, dict):
            for k, v in obj.items():
                if k in SECRET_FIELDS:
                    found.append(f'{path}.{k}')
                found += self.find_secret_keys(v, f'{path}.{k}')
        elif isinstance(obj, list):
            for i, v in enumerate(obj):
                found += self.find_secret_keys(v, f'{path}[{i}]')
        return found

    def assert_no_secrets(self, body):
        for s in SAMPLE_SECRETS:
            self.assertNotIn(s, body)
        for k in AnswerKey.objects.all():
            for text in [k.solution, *(k.why or {}).values(), *[m['why'] for m in k.mistakes or []]]:
                if text:
                    self.assertNotIn(text[:40], body)
                    self.assertNotIn(json.dumps(text)[1:41], body)

    def test_nothing_leaks_before_submitting(self):
        pages = ['/', '/tests/', '/tests/sample-math/', '/tests/sample-math/take/']
        for url in pages:
            res = self.client.get(url, follow=True)
            self.assertEqual(res.status_code, 200, url)
            self.assert_no_secrets(res.content.decode())
        take = self.client.get('/tests/sample-math/take/').content.decode()
        bundle = json.loads(take.split('id="test-bundle" type="application/json">')[1].split('</script>')[0])
        self.assertEqual(self.find_secret_keys(bundle), [])
        self.assertNotIn('data-answer', take)
        self.assertNotIn('data-correct', take)

        self.put_progress(answers={'sample-01': 'C'}, savedAt=ms(), startedAt=ms())
        res = self.client.get('/api/progress/')
        self.assertEqual(self.find_secret_keys(res.json()['items']['sample-math']), [])
        self.assert_no_secrets(res.content.decode())
        self.assertEqual(self.client.get('/tests/sample-math/review/').status_code, 404)

    def test_submit_response_has_no_review_and_review_page_has_keys(self):
        res = self.submit({'sample-01': 'B'})
        self.assertEqual(self.find_secret_keys(res.json()), [])
        self.assert_no_secrets(res.content.decode())
        review = self.client.get('/tests/sample-math/review/').content.decode()
        self.assertIn('halfway between them', review)
        self.assertIn('Pythagorean theorem', review)

    def test_route_returns_only_easy_or_hard(self):
        test = build_adaptive_test(m1_size=4)
        test.kind = 'mock'
        test.save()
        take = self.client.get(f'/tests/{test.slug}/take/').content.decode()
        bundle = json.loads(take.split('id="test-bundle" type="application/json">')[1].split('</script>')[0])
        self.assertEqual(self.find_secret_keys(bundle), [])
        res = self.client.post(f'/api/tests/{test.slug}/route/', json.dumps(
            {'section': 'math', 'answers': {'m1-0': 'A', 'm1-1': 'A', 'm1-2': 'A'}}), content_type='application/json')
        self.assertEqual(res.json(), {'route': 'hard'})


class SubmissionTests(Base):
    def test_one_submission_per_student_per_test(self):
        r1 = self.submit(ALL_RIGHT).json()
        self.assertEqual((r1['score'], r1['total'], r1['created']), (6, 6, True))
        r2 = self.submit({}).json()
        self.assertEqual((r2['score'], r2['created']), (6, False))
        self.assertEqual(Submission.objects.filter(user=self.user, test=self.test).count(), 1)

    def test_submit_removes_progress_and_blocks_new_saves(self):
        self.put_progress(answers={'sample-01': 'C'}, savedAt=ms(), startedAt=ms())
        self.submit({'sample-01': 'C'})
        self.assertFalse(TestProgress.objects.exists())
        res = self.put_progress(answers={'sample-01': 'A'}, savedAt=ms() + 1000)
        self.assertEqual(res.json()['results']['sample-math']['status'], 'submitted')
        self.assertFalse(TestProgress.objects.exists())

    def test_only_known_answers_are_kept(self):
        self.submit({'sample-01': 'C', 'nope': 'A', 'sample-02': '12345678901234'})
        s = Submission.objects.get()
        self.assertEqual(set(s.answers), {'sample-01', 'sample-02'})
        self.assertEqual(len(s.answers['sample-02']), 10)

    def test_scores_are_regraded_from_current_key(self):
        self.submit({**ALL_RIGHT, 'sample-01': 'B'})
        self.assertEqual(services.result_view(Submission.objects.get())['score'], 5)
        AnswerKey.objects.filter(question__qid='sample-01').update(answer='B')  # the key was wrong
        self.assertEqual(services.result_view(Submission.objects.get())['score'], 6)
        self.assertEqual(Submission.objects.get().score, 5)  # stored score is only history

    def test_overtime_and_duration(self):
        started = timezone.now() - timedelta(minutes=25)
        self.put_progress(savedAt=ms(), startedAt=ms(started))
        self.submit({})
        s = Submission.objects.get()
        self.assertTrue(s.overtime)
        self.assertAlmostEqual(s.duration_sec, 25 * 60, delta=5)

    def test_untimed_uses_active_time(self):
        self.test.minutes = None
        self.test.save()
        self.put_progress(savedAt=ms(), startedAt=ms(timezone.now() - timedelta(hours=2)))
        self.submit({}, activeSec=600)
        s = Submission.objects.get()
        self.assertEqual(s.duration_sec, 600)
        self.assertFalse(s.overtime)

    def test_module_timed(self):
        self.test.minutes = None
        self.test.save()
        self.test.modules.update(minutes=10)
        self.put_progress(savedAt=ms(), startedAt=ms(timezone.now() - timedelta(minutes=30)))
        self.submit({}, moduleSec=[300, 900])  # second module 15 min > 10 + 1
        s = Submission.objects.get()
        self.assertEqual(s.module_sec, [300, 660])
        self.assertTrue(s.overtime)

    def test_expired_timed_test_is_submitted_automatically(self):
        self.put_progress(answers={'sample-01': 'C'}, savedAt=ms(), startedAt=ms())
        TestProgress.objects.update(started_at=timezone.now() - timedelta(minutes=30))
        res = self.client.get('/tests/')
        self.assertEqual(res.status_code, 200)
        s = Submission.objects.get()
        self.assertTrue(s.auto_submitted)
        self.assertEqual(s.answers, {'sample-01': 'C'})
        self.assertContains(res, 'Submitted · 1/6')

    def test_review_page(self):
        self.submit({**ALL_RIGHT, 'sample-02': '30'})
        res = self.client.get('/tests/sample-math/review/')
        self.assertContains(res, '5<small> / 6</small>', html=False)
        self.assertContains(res, 'you used the slope but forgot')  # the student's own mistake explained
        self.assertContains(res, 'Solve it with Desmos')


class ProgressTests(Base):
    def test_newer_save_wins(self):
        t0 = ms()
        r = self.put_progress(answers={'sample-01': 'A'}, savedAt=t0 + 2000, startedAt=t0)
        self.assertEqual(r.json()['results']['sample-math']['status'], 'saved')
        r = self.put_progress(answers={'sample-01': 'B'}, savedAt=t0 + 1000, startedAt=t0)  # older copy
        result = r.json()['results']['sample-math']
        self.assertEqual(result['status'], 'stale')
        self.assertEqual(result['state']['answers'], {'sample-01': 'A'})
        self.put_progress(answers={'sample-01': 'D'}, savedAt=t0 + 3000, startedAt=t0)
        self.assertEqual(TestProgress.objects.get().answers, {'sample-01': 'D'})

    def test_progress_is_read_back_for_another_device(self):
        self.put_progress(answers={'sample-04': '10'}, marks={'sample-04': True}, module=1, savedAt=ms(), startedAt=ms())
        items = self.client.get('/api/progress/').json()['items']
        self.assertEqual(items['sample-math']['answers'], {'sample-04': '10'})
        self.assertEqual(items['sample-math']['module'], 1)
        take = self.client.get('/tests/sample-math/take/').content.decode()
        self.assertIn('"sample-04": "10"', take)

    def test_eliminated_choices_are_read_back(self):
        self.put_progress(cuts={'sample-01': ['D', 'A', 'x'], 'sample-02': [], 'nope': ['A']}, savedAt=ms(), startedAt=ms())
        items = self.client.get('/api/progress/').json()['items']
        self.assertEqual(items['sample-math']['cuts'], {'sample-01': ['A', 'D']})

    def test_own_notes_are_shown_in_the_test_and_its_review(self):
        self.client.post('/api/question-notes/', json.dumps({'qid': 'sample-01', 'text': 'check the vertex', 'hl': []}),
                         content_type='application/json')
        self.assertContains(self.client.get('/tests/sample-math/take/'), 'check the vertex')
        self.submit({'sample-01': 'A'})
        self.assertContains(self.client.get('/tests/sample-math/review/'), 'check the vertex')

    def test_started_at_never_moves(self):
        t0 = timezone.now() - timedelta(minutes=5)
        self.put_progress(savedAt=ms(), startedAt=ms(t0))
        self.put_progress(savedAt=ms() + 10, startedAt=ms())
        self.assertAlmostEqual(TestProgress.objects.get().started_at.timestamp(), t0.timestamp(), delta=1)

    def test_api_requires_login(self):
        self.client.logout()
        self.assertEqual(self.client.get('/api/progress/').status_code, 401)
        self.assertEqual(self.submit({}).status_code, 401)


class AdaptiveSubmitTests(Base):
    def test_grading_uses_only_taken_modules(self):
        test = build_adaptive_test(m1_size=4)
        test.kind = 'mock'
        test.save()
        answers = {'m1-0': 'A', 'm1-1': 'A', 'm1-2': 'A', 'm1-3': 'A', 'hard-0': 'A', 'easy-0': 'A'}
        res = self.submit(answers, slug=test.slug).json()
        self.assertEqual((res['score'], res['total']), (5, 6))  # 4 in Module 1 + 1 of 2 in the hard module
        self.assertEqual(Submission.objects.get(test=test).route, {'math': 'hard'})


class RankingTests(Base):
    def test_rank_order_and_shared_ranks(self):
        users = [User.objects.create_user(f'u{i}', password='x') for i in range(4)]
        scores = [ALL_RIGHT, ALL_RIGHT, {'sample-01': 'C'}, {}]
        durations = [500, 300, 100, 50]
        for u, a, d in zip(users, scores, durations):
            s, _ = services.submit(u, self.test, {'answers': a})
            Submission.objects.filter(pk=s.pk).update(duration_sec=d)
        rows = services.rank_table(self.test)
        self.assertEqual([r['user'].username for r in rows], ['u1', 'u0', 'u2', 'u3'])
        self.assertEqual([r['rank'] for r in rows], [1, 1, 3, 4])


class ContentKeepsSubmittedQuestions(Base):
    def test_question_with_submissions_is_not_deleted(self):
        import shutil
        import tempfile
        from pathlib import Path

        services.submit(self.user, self.test, {'answers': ALL_RIGHT})
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        folder = tmp / '_sample'
        shutil.copytree(SAMPLE, folder)
        qs = json.loads((folder / 'questions.json').read_text(encoding='utf-8'))
        key = json.loads((folder / 'key.json').read_text(encoding='utf-8'))
        qs = [q for q in qs if q['qid'] != 'sample-06']
        key.pop('sample-06')
        (folder / 'questions.json').write_text(json.dumps(qs), encoding='utf-8')
        (folder / 'key.json').write_text(json.dumps(key), encoding='utf-8')
        report = import_folder(folder)
        self.assertEqual((report['deleted'], report['kept']), (0, 1))
        q = Question.objects.get(qid='sample-06')
        self.assertIsNone(q.module)
        self.assertEqual(services.result_view(Submission.objects.get())['total'], 5)
        self.assertEqual(import_folder(folder)['kept'], 1)  # still idempotent


class ResultsPageTests(Base):
    def test_results_and_profile(self):
        from practice.models import PracticeSession

        other = User.objects.create_user('bek', password='x')
        services.submit(other, self.test, {'answers': ALL_RIGHT})
        self.submit({'sample-01': 'C'})
        PracticeSession.objects.create(user=self.user, subject='math', title='My algebra', question_ids=['x'])
        res = self.client.get('/results/')
        self.assertContains(res, 'Sample Math Test')
        self.assertContains(res, '1<small>/6</small>', html=False)
        self.assertContains(res, 'rank 2 of 2')
        self.assertContains(res, 'My algebra')
        self.assertContains(self.client.get('/profile/'), 'Sample Math Test')


class DashboardTests(Base):
    def test_visitors_go_straight_to_log_in(self):
        self.client.logout()
        res = self.client.get('/')
        self.assertRedirects(res, '/login/?next=/')
        self.assertContains(self.client.get('/login/'), 'zehn<b>core</b>', html=False)

    def test_dashboard_and_catalogue(self):
        self.put_progress(answers={'sample-01': 'C'}, savedAt=1, startedAt=1)
        res = self.client.get('/')
        self.assertContains(res, ', ali</h1>', html=False)
        self.assertContains(res, 'id="countdown"', html=False)
        self.assertContains(res, 'Continue: Sample Math Test')
        self.assertContains(res, '1 of 6 answered')
        self.assertContains(self.client.get('/tests/'), 'In progress')

    def test_score_progress_chart(self):
        from .services import section_estimate
        self.assertEqual([section_estimate(*a) for a in ((0, 6), (1, 6), (6, 6), (35, 44), (0, 0))], [200, 300, 800, 680, 200])
        self.assertContains(self.client.get('/'), 'Your score line starts with your first mock')
        self.submit({'sample-01': 'C'})                    # 1 of 6 correct -> 300
        res = self.client.get('/')
        self.assertEqual(res.context['progress']['head'], {'value': 300, 'out_of': 800, 'math': 300, 'english': None,
                                                           'change': None, 'change_subject': 'math'})
        self.assertContains(res, 'id="spPlot"', html=False)
        self.assertContains(res, '<td>1/6</td><td><b>300</b></td>', html=False)
        self.assertContains(res, 'id="score-points"', html=False)

    def test_review_summary_by_skill(self):
        self.submit({'sample-01': 'C'})
        res = self.client.get('/tests/sample-math/review/')
        self.assertContains(res, '1 correct')
        self.assertContains(res, '5 omitted')
        self.assertContains(res, 'Practice this skill')


class ExamDateTests(Base):
    def test_set_and_clear_exam_date(self):
        from datetime import date
        from unittest import mock
        post = lambda d: self.client.post('/api/profile/exam-date/', json.dumps({'date': d}), content_type='application/json')
        with mock.patch('django.utils.timezone.localdate', return_value=date(2026, 12, 22)):
            res = post('2027-03-06')                      # an official SAT date
            self.assertEqual(res.json(), {'date': '2027-03-06'})
            self.user.profile.refresh_from_db()
            self.assertEqual(self.user.profile.test_date, date(2027, 3, 6))
            page = self.client.get('/')
            self.assertContains(page, 'data-date="2027-03-06"', html=False)
            self.assertContains(page, 'data-value="2027-05-01" aria-selected="false"', html=False)
            self.assertContains(page, 'data-value="2027-03-06" aria-selected="true"', html=False)
            self.assertContains(page, 'in 74 days', html=False)
            self.assertNotContains(page, 'data-value="2026-12-05"')   # already past
            self.assertNotContains(page, 'type="date"')         # a list of official dates, no calendar
            self.assertEqual(post('2027-03-07').status_code, 400)   # not an SAT date
            self.assertEqual(post('2026-12-05').status_code, 400)   # official but past
            post('')
            self.user.profile.refresh_from_db()
            self.assertIsNone(self.user.profile.test_date)

    def test_profile_form_offers_official_dates(self):
        from datetime import date
        from unittest import mock
        from accounts.forms import ProfileForm
        self.user.profile.test_date = date(2026, 12, 5)    # chosen earlier, now past: stays selectable
        self.user.profile.save()
        with mock.patch('django.utils.timezone.localdate', return_value=date(2026, 12, 22)):
            form = ProfileForm(instance=self.user.profile)
            values = [v for v, _ in form.fields['test_date'].choices]
            self.assertEqual(values[:3], ['', '2026-12-05', '2027-03-06'])
            self.assertIn('<select', str(form['test_date']))

    def test_snow_on_every_page_but_the_exam_screen(self):
        from datetime import date
        from unittest import mock
        with mock.patch('core.context_processors.timezone.localdate', return_value=date(2026, 12, 22)):
            for url in ('/', '/tests/', '/practice/', '/results/', '/notes/', '/profile/'):
                self.assertContains(self.client.get(url), 'id="zcStickers"', html=False, msg_prefix=url)
            self.assertContains(self.client.get('/'), '>2027</text>', html=False)       # the hero badge
            self.assertNotContains(self.client.get('/tests/sample-math/take/'), 'zcStickers')
        with mock.patch('core.context_processors.timezone.localdate', return_value=date(2027, 3, 1)):
            self.assertNotContains(self.client.get('/'), 'zcStickers')

    def test_new_year_season(self):
        from datetime import date
        from unittest import mock
        from core.context_processors import season
        for day, on in ((date(2026, 12, 22), True), (date(2027, 1, 15), True), (date(2027, 1, 16), False), (date(2027, 6, 1), False)):
            with mock.patch('core.context_processors.timezone.localdate', return_value=day):
                self.assertEqual(season(None)['new_year'], on, day)

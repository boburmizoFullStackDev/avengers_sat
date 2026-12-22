from unittest import mock

from django.conf import settings
from django.contrib.auth.models import User
from django.test import TestCase

from attempts import services as attempt_services
from exams.content import import_folder
from exams.models import Test
from support.models import Feedback

STAFF_PAGES = ['/dashboard/', '/dashboard/test/sample-math/', '/dashboard/test/sample-math/?format=csv']
ADMIN_PAGES = ['/dashboard/stats/', '/dashboard/support/', '/dashboard/figures/']


class Base(TestCase):
    def setUp(self):
        import_folder(settings.CONTENT_DIR / '_sample')
        self.test = Test.objects.get(slug='sample-math')
        self.student = self.make_student('ali', 'Ali Valiyev', 'UZ', 'UZ-SA')
        self.student2 = self.make_student('bek', 'Bek Karimov', 'UZ', 'UZ-TK')
        self.staff = User.objects.create_user('teacher', password='x', is_staff=True)
        self.admin = User.objects.create_superuser('boss', password='x')
        attempt_services.submit(self.student, self.test, {'answers': {'sample-01': 'C', 'sample-03': 'A'}})
        attempt_services.submit(self.student2, self.test, {'answers': {'sample-01': 'C'}})

    def make_student(self, username, name, country, region):
        u = User.objects.create_user(username, f'{username}@example.com', 'x')
        u.profile.full_name, u.profile.country, u.profile.region = name, country, region
        u.profile.save()
        return u


class AccessTests(Base):
    def test_dashboard_is_staff_only(self):
        for url in STAFF_PAGES + ADMIN_PAGES + [f'/dashboard/student/{self.student.pk}/']:
            self.assertEqual(self.client.get(url).status_code, 302, url)  # anonymous -> login
        self.client.force_login(self.student)
        for url in STAFF_PAGES + ADMIN_PAGES + [f'/dashboard/student/{self.student.pk}/']:
            self.assertEqual(self.client.get(url).status_code, 403, url)
        self.client.force_login(self.staff)
        for url in STAFF_PAGES + [f'/dashboard/student/{self.student.pk}/',
                                  f'/dashboard/student/{self.student.pk}/review/sample-math/']:
            self.assertEqual(self.client.get(url).status_code, 200, url)
        for url in ADMIN_PAGES:
            self.assertEqual(self.client.get(url).status_code, 403, url)  # admin-only statistics
        self.client.force_login(self.admin)
        for url in STAFF_PAGES + ADMIN_PAGES:
            self.assertEqual(self.client.get(url).status_code, 200, url)


class ResultsTests(Base):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.staff)

    def test_ranked_and_filtered(self):
        res = self.client.get('/dashboard/test/sample-math/')
        body = res.content.decode()
        self.assertLess(body.index('Ali Valiyev'), body.index('Bek Karimov'))
        res = self.client.get('/dashboard/test/sample-math/?country=UZ&region=UZ-TK')
        self.assertNotContains(res, 'Ali Valiyev')
        self.assertContains(res, 'Bek Karimov')

    def test_csv_export(self):
        res = self.client.get('/dashboard/test/sample-math/?format=csv')
        self.assertEqual(res['Content-Type'], 'text/csv; charset=utf-8')
        lines = res.content.decode('utf-8-sig').strip().splitlines()
        self.assertEqual(len(lines), 3)
        self.assertTrue(lines[1].startswith('1,Ali Valiyev,ali,'))
        self.assertIn('Samarqand', lines[1])

    def test_student_list_filters(self):
        res = self.client.get('/dashboard/?region=UZ-SA&country=UZ')
        self.assertContains(res, 'Ali Valiyev')
        self.assertNotContains(res, 'Bek Karimov')
        self.assertContains(self.client.get('/dashboard/?q=karim'), 'Bek Karimov')

    def test_student_review_shows_answers(self):
        res = self.client.get(f'/dashboard/student/{self.student.pk}/review/sample-math/')
        self.assertContains(res, 'halfway between them')


class PasswordTests(Base):
    def test_staff_sets_student_password(self):
        self.client.force_login(self.staff)
        res = self.client.post(f'/dashboard/student/{self.student.pk}/password/',
                               {'new_password1': 'Fresh-pass-2026', 'new_password2': 'Fresh-pass-2026'})
        self.assertEqual(res.status_code, 302)
        self.student.refresh_from_db()
        self.assertTrue(self.student.check_password('Fresh-pass-2026'))

    def test_staff_cannot_reset_admin_or_staff(self):
        other_staff = User.objects.create_user('t2', password='x', is_staff=True)
        self.client.force_login(self.staff)
        for target in (self.admin, other_staff):
            res = self.client.post(f'/dashboard/student/{target.pk}/password/',
                                   {'new_password1': 'Fresh-pass-2026', 'new_password2': 'Fresh-pass-2026'})
            self.assertEqual(res.status_code, 403)

    def test_student_cannot_reset(self):
        self.client.force_login(self.student2)
        res = self.client.post(f'/dashboard/student/{self.student.pk}/password/',
                               {'new_password1': 'Fresh-pass-2026', 'new_password2': 'Fresh-pass-2026'})
        self.assertEqual(res.status_code, 403)


class AdminPagesTests(Base):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.admin)

    def test_stats(self):
        res = self.client.get('/dashboard/stats/')
        self.assertContains(res, 'Samarqand')
        self.assertContains(res, 'Sample Math Test')

    def test_support_inbox_mark_read(self):
        f = Feedback.objects.create(message='Help', sender_key='ip:x', contact='@g')
        self.assertContains(self.client.get('/dashboard/support/?show=unread'), 'Help')
        self.client.post('/dashboard/support/read/', {'ids': f.pk, 'read': '1', 'next': 'https://evil.example/'})
        f.refresh_from_db()
        self.assertTrue(f.is_read)

    def test_figures_page_renders_every_figure(self):
        res = self.client.get('/dashboard/figures/')
        self.assertContains(res, 'All figures (8)')  # 4 question figures + 4 graph choices
        self.assertNotContains(res, 'Figure error')

    def test_send_digest_button(self):
        with mock.patch('support.services.send_telegram', return_value=(2, None)) as send:
            res = self.client.post('/dashboard/digest/send/', follow=True)
        send.assert_called_once()
        self.assertContains(res, '2 Telegram message(s)')

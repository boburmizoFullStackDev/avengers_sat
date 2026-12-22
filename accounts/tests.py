from django.contrib.auth.models import User
from django.test import TestCase

from . import geo
from .forms import ProfileForm, RegisterForm


class GeoTests(TestCase):
    def test_uzbekistan_has_14_regions_with_both_toshkent(self):
        regions = dict(geo.regions('UZ'))
        self.assertEqual(len(regions), 14)
        self.assertEqual(regions['UZ-TK'], 'Toshkent (City)')
        self.assertEqual(regions['UZ-TO'], 'Toshkent (Region)')
        names = list(regions.values())
        self.assertEqual(len(names), len(set(names)), 'region names must be unique')
        self.assertEqual(names, sorted(names))

    def test_other_countries(self):
        self.assertEqual(len(geo.regions('US')), 57)
        self.assertEqual(len(geo.regions('GB')), 4)
        self.assertEqual(geo.regions('XX'), ())

    def test_countries_uzbekistan_first(self):
        countries = geo.countries()
        self.assertEqual(len(countries), 249)
        self.assertEqual(countries[0], ('UZ', 'Uzbekistan'))
        rest = [n for _, n in countries[1:]]
        self.assertEqual(rest, sorted(rest))

    def test_some_countries_have_no_regions(self):
        empty = [c for c, _ in geo.countries() if not geo.regions(c)]
        self.assertGreater(len(empty), 30)

    def test_regions_endpoint(self):
        res = self.client.get('/accounts/regions/uz/')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(len(res.json()['regions']), 14)
        self.assertEqual(self.client.get('/accounts/regions/ZZ/').status_code, 404)


def register_data(**extra):
    data = {
        'full_name': 'Ali Valiyev', 'username': 'ali', 'email': 'ali@example.com',
        'password1': 'Sat-prep-2026!', 'password2': 'Sat-prep-2026!',
        'country': 'UZ', 'region': 'UZ-SA', 'subjects': ['math'],
    }
    data.update(extra)
    return data


class RegisterTests(TestCase):
    def test_register_creates_profile_and_logs_in(self):
        res = self.client.post('/register/', register_data())
        self.assertEqual(res.status_code, 302)
        user = User.objects.get(username='ali')
        self.assertEqual(user.profile.full_name, 'Ali Valiyev')
        self.assertEqual(user.profile.region, 'UZ-SA')
        self.assertEqual(user.profile.region_name, 'Samarqand')
        self.assertEqual(user.profile.country_name, 'Uzbekistan')
        self.assertEqual(user.profile.subjects, ['math'])
        self.assertEqual(int(self.client.session['_auth_user_id']), user.pk)

    def test_region_must_belong_to_country(self):
        form = RegisterForm(data=register_data(country='KZ', region='UZ-SA'))
        self.assertFalse(form.is_valid())
        self.assertIn('region', form.errors)

    def test_region_required_when_country_has_regions(self):
        form = RegisterForm(data=register_data(region=''))
        self.assertFalse(form.is_valid())
        self.assertIn('region', form.errors)

    def test_region_not_required_without_regions(self):
        no_region = next(c for c, _ in geo.countries() if not geo.regions(c))
        form = RegisterForm(data=register_data(country=no_region, region=''))
        self.assertTrue(form.is_valid(), form.errors)

    def test_duplicate_email_rejected(self):
        User.objects.create_user('other', 'ali@example.com', 'x')
        form = RegisterForm(data=register_data())
        self.assertIn('email', form.errors)


class LoginTests(TestCase):
    def setUp(self):
        User.objects.create_user('ali', 'ali@example.com', 'Sat-prep-2026!')

    def test_login_remembers_username(self):
        res = self.client.post('/login/', {'username': 'ali', 'password': 'Sat-prep-2026!'})
        self.assertEqual(res.status_code, 302)
        self.assertEqual(res.cookies['last_username'].value, 'ali')

    def test_logout_requires_post(self):
        self.client.login(username='ali', password='Sat-prep-2026!')
        self.assertEqual(self.client.get('/logout/').status_code, 405)
        self.assertEqual(self.client.post('/logout/').status_code, 302)


class ProfileFormTests(TestCase):
    def test_photo_is_shrunk(self):
        import io

        from django.core.files.uploadedfile import SimpleUploadedFile
        from PIL import Image

        user = User.objects.create_user('ali', 'ali@example.com', 'x')
        buf = io.BytesIO()
        Image.effect_noise((1600, 1200), 100).convert('RGB').save(buf, 'PNG')
        upload = SimpleUploadedFile('big.png', buf.getvalue(), content_type='image/png')
        form = ProfileForm(data={'full_name': 'Ali', 'country': 'UZ', 'region': 'UZ-TK', 'subjects': ['math']},
                           files={'image': upload}, instance=user.profile)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertLessEqual(form.cleaned_data['image'].size, 200 * 1024)

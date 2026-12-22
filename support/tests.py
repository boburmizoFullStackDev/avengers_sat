import json
from io import StringIO
from unittest import mock

from django.contrib.auth.models import User
from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings

from . import services
from .models import Feedback


class FeedbackTests(TestCase):
    def post(self, **data):
        return self.client.post('/support/', json.dumps(data), content_type='application/json')

    def test_guest_needs_contact(self):
        self.assertEqual(self.post(message='Hi').status_code, 400)
        self.assertEqual(self.post(message='Hi', contact='@guest').status_code, 200)
        f = Feedback.objects.get()
        self.assertIsNone(f.user)
        self.assertTrue(f.sender_key.startswith('ip:'))

    def test_rate_limit_is_8_per_sender_per_day(self):
        user = User.objects.create_user('ali', password='x')
        self.client.force_login(user)
        for i in range(8):
            self.assertEqual(self.post(message=f'm{i}').status_code, 200)
        res = self.post(message='one more')
        self.assertEqual(res.status_code, 429)
        self.assertEqual(Feedback.objects.count(), 8)
        # another sender is not affected
        self.client.logout()
        self.assertEqual(self.post(message='hi', contact='@x').status_code, 200)

    def test_guest_limit_by_ip(self):
        for i in range(8):
            self.client.post('/support/', json.dumps({'message': 'x', 'contact': 'c'}), content_type='application/json',
                             REMOTE_ADDR='10.0.0.1')
        res = self.client.post('/support/', json.dumps({'message': 'x', 'contact': 'c'}), content_type='application/json',
                               REMOTE_ADDR='10.0.0.1')
        self.assertEqual(res.status_code, 429)
        res = self.client.post('/support/', json.dumps({'message': 'x', 'contact': 'c'}), content_type='application/json',
                               REMOTE_ADDR='10.0.0.2')
        self.assertEqual(res.status_code, 200)

    def test_form_without_js(self):
        res = self.client.post('/support/', {'message': 'Hello', 'contact': '@a', 'category': 'idea'})
        self.assertEqual(res.status_code, 302)
        self.assertEqual(Feedback.objects.get().category, 'idea')
        self.assertEqual(self.client.get('/support/').status_code, 200)


class DigestTests(TestCase):
    def test_split_message(self):
        text = '\n'.join(['x' * 100] * 100)
        chunks = services.split_message(text, 3800)
        self.assertTrue(all(len(c) <= 3800 for c in chunks))
        self.assertEqual(''.join(chunks).count('x'), 100 * 100)
        self.assertEqual(len(services.split_message('y' * 9000, 3800)), 3)

    def test_report_lists_messages(self):
        user = User.objects.create_user('ali', password='x')
        user.profile.full_name = 'Ali Valiyev'
        user.profile.save()
        Feedback.objects.create(user=user, category='bug', message='Question 3 is wrong', sender_key='u:1')
        report = services.build_report()
        self.assertIn('Support messages: 1', report)
        self.assertIn('Question 3 is wrong', report)
        self.assertIn('Ali Valiyev', report)
        self.assertIn('New students: 1', report)

    @override_settings(TELEGRAM_BOT_TOKEN='', TELEGRAM_CHAT_ID='')
    def test_command_needs_settings(self):
        with self.assertRaises(CommandError):
            call_command('send_digest', stdout=StringIO())
        out = StringIO()
        call_command('send_digest', '--dry-run', stdout=out)
        self.assertIn('daily report', out.getvalue())

    @override_settings(TELEGRAM_BOT_TOKEN='t', TELEGRAM_CHAT_ID='1,2')
    def test_sends_every_chunk_to_every_chat(self):
        with mock.patch('urllib.request.urlopen') as urlopen:
            urlopen.return_value.__enter__.return_value.read.return_value = b'{}'
            sent, error = services.send_telegram('a\n' * 3000)
        self.assertIsNone(error)
        self.assertEqual(sent, 4)  # 2 chunks × 2 chats

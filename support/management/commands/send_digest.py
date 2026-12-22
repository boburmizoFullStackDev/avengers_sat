from datetime import date

from django.core.management.base import BaseCommand, CommandError

from support.services import build_report, send_telegram


class Command(BaseCommand):
    help = "Send the day's statistics and support messages to Telegram (run by cron at 22:30 Tashkent)."

    def add_arguments(self, parser):
        parser.add_argument('--date', help='YYYY-MM-DD (default: today in Tashkent)')
        parser.add_argument('--dry-run', action='store_true', help='Print the report instead of sending it')

    def handle(self, *args, **options):
        try:
            day = date.fromisoformat(options['date']) if options['date'] else None
        except ValueError:
            raise CommandError('--date must be YYYY-MM-DD.')
        report = build_report(day)
        if options['dry_run']:
            self.stdout.write(report)
            return
        sent, error = send_telegram(report)
        if error:
            raise CommandError(f'{error} ({sent} message(s) sent before the error)')
        self.stdout.write(self.style.SUCCESS(f'Sent {sent} Telegram message(s).'))

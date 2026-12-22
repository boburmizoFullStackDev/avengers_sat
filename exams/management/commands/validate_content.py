from django.core.management.base import BaseCommand, CommandError

from exams.content import validate_all, validate_folder

from ._content_args import add_target_arguments, target_folders


class Command(BaseCommand):
    help = 'Check test content (content/tests/<slug>/) without touching the database.'

    def add_arguments(self, parser):
        add_target_arguments(parser)

    def handle(self, *args, **options):
        folders = target_folders(options)
        if options['all']:
            report = validate_all()
        else:
            report = {f.name: validate_folder(f)[0] for f in folders}
        failed = 0
        for name, errors in report.items():
            if errors:
                failed += 1
                self.stdout.write(self.style.ERROR(f'FAIL {name}: {len(errors)} problem(s)'))
                for e in errors:
                    self.stdout.write(f'    - {e}')
            else:
                self.stdout.write(self.style.SUCCESS(f'OK   {name}'))
        if failed:
            raise CommandError(f'{failed} test folder(s) have problems.')
        self.stdout.write(self.style.SUCCESS(f'All {len(report)} test folder(s) are valid.'))

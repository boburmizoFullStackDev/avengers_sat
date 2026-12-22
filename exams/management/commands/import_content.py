from django.core.management.base import BaseCommand, CommandError

from exams.content import ContentError, import_folder, validate_all

from ._content_args import add_target_arguments, target_folders


class Command(BaseCommand):
    help = 'Validate test content and upsert it into the database (by slug and qid). Safe to run on every deploy.'

    def add_arguments(self, parser):
        add_target_arguments(parser)

    def handle(self, *args, **options):
        folders = target_folders(options)
        if options['all']:
            bad = {name: errors for name, errors in validate_all().items() if errors}
            if bad:
                for name, errors in bad.items():
                    self.stdout.write(self.style.ERROR(f'FAIL {name}'))
                    for e in errors:
                        self.stdout.write(f'    - {e}')
                raise CommandError('Nothing was imported: fix the content first (run validate_content --all).')
        failed = 0
        for folder in folders:
            try:
                r = import_folder(folder)
            except ContentError as exc:
                failed += 1
                self.stdout.write(self.style.ERROR(f'FAIL {folder.name}'))
                for e in exc.errors:
                    self.stdout.write(f'    - {e}')
                continue
            self.stdout.write(self.style.SUCCESS(
                f'OK   {r["slug"]}: test {r["test"]}; questions {r["created"]} created, {r["updated"]} updated, '
                f'{r["unchanged"]} unchanged, {r["deleted"]} deleted, {r["kept"]} kept (have attempts)'))
        if failed:
            raise CommandError(f'{failed} test folder(s) were not imported.')

from django.core.management.base import CommandError

from exams.content import find_folder, test_folders


def add_target_arguments(parser):
    parser.add_argument('slug', nargs='?', help='A test folder name or slug under content/tests/')
    parser.add_argument('--all', action='store_true', help='Every test folder')


def target_folders(options):
    if options['all'] == bool(options['slug']):
        raise CommandError('Give one test slug, or --all.')
    if options['all']:
        return test_folders()
    folder = find_folder(options['slug'])
    if folder is None:
        raise CommandError(f'No test folder or slug "{options["slug"]}" under content/tests/.')
    return [folder]

"""Content import and validation: content/tests/<folder>/{meta,questions,key}.json -> the database.

    validate_folder(path)      -> (errors, data)      checks one folder, touches nothing
    validate_all(root)         -> {folder: errors}    also checks qids are unique across folders
    import_folder(path)        -> report dict          validates, then upserts by slug and qid

Rules:
- The import is idempotent: running it twice changes nothing the second time.
- A slug is permanent. A folder that was imported under another slug is refused.
- A question that has submissions, practice attempts or notes is never deleted. When it is removed from the
  files it is detached from its module (module = NULL), so it no longer appears in the test.
"""
import json
import math
from fractions import Fraction
from pathlib import Path

from django.apps import apps
from django.conf import settings
from django.db import transaction

from .figures import validate_figure
from .models import (
    DIFFICULTY_CHOICES,
    KIND_CHOICES,
    ROUTE_CHOICES,
    SECTION_CHOICES,
    SUBJECT_CHOICES,
    TOPIC_SEP,
    TYPE_CHOICES,
    AnswerKey,
    Module,
    Question,
    Test,
)
from .richtext import tag_error

FILES = ('meta.json', 'questions.json', 'key.json')
_KINDS = {k for k, _ in KIND_CHOICES}
_SUBJECTS = {k for k, _ in SUBJECT_CHOICES}
_ROUTES = {k for k, _ in ROUTE_CHOICES}
_SECTIONS = {k for k, _ in SECTION_CHOICES}
_TYPES = {k for k, _ in TYPE_CHOICES}
_DIFFICULTIES = {k for k, _ in DIFFICULTY_CHOICES}


class ContentError(Exception):
    def __init__(self, errors):
        self.errors = errors
        super().__init__('\n'.join(errors))


def content_root():
    return Path(settings.CONTENT_DIR)


def test_folders(root=None):
    root = Path(root or content_root())
    if not root.is_dir():
        return []
    return sorted(p for p in root.iterdir() if p.is_dir() and (p / 'meta.json').exists())


def find_folder(name, root=None):
    """A folder by its name or by the slug in its meta.json."""
    for folder in test_folders(root):
        if folder.name == name:
            return folder
        try:
            if json.loads((folder / 'meta.json').read_text(encoding='utf-8')).get('slug') == name:
                return folder
        except (OSError, ValueError):
            continue
    return None


def _number(v):
    """A key number: 3.5, -2, or a fraction string "7/2". Returns float or None."""
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v) if math.isfinite(v) else None
    if isinstance(v, str):
        try:
            return float(Fraction(v.strip()))
        except (ValueError, ZeroDivisionError):
            return None
    return None


# ---------- validation ----------

def _load(folder, name, errors):
    path = Path(folder) / name
    if not path.exists():
        errors.append(f'{name}: file is missing.')
        return None
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except ValueError as exc:
        errors.append(f'{name}: not valid JSON ({exc}).')
        return None


def _validate_meta(meta, errors):
    if not isinstance(meta, dict):
        errors.append('meta.json must be an object.')
        return {}
    for k in ('slug', 'title', 'subject', 'kind', 'modules'):
        if k not in meta:
            errors.append(f'meta.json: "{k}" is required.')
    slug = meta.get('slug', '')
    if slug and not (isinstance(slug, str) and slug.replace('-', '').replace('_', '').isalnum() and slug == slug.lower()):
        errors.append('meta.json: "slug" may only use lowercase letters, digits, "-" and "_".')
    if meta.get('subject') not in _SUBJECTS:
        errors.append(f'meta.json: "subject" must be one of {sorted(_SUBJECTS)}.')
    if meta.get('kind') not in _KINDS:
        errors.append(f'meta.json: "kind" must be one of {sorted(_KINDS)}.')
    if meta.get('minutes') is not None and not (isinstance(meta['minutes'], int) and meta['minutes'] > 0):
        errors.append('meta.json: "minutes" must be a positive whole number or null.')
    for k in ('is_adaptive', 'show_review', 'is_active'):
        if k in meta and not isinstance(meta[k], bool):
            errors.append(f'meta.json: "{k}" must be true or false.')
    modules = meta.get('modules')
    orders = {}
    if not isinstance(modules, list) or not modules:
        errors.append('meta.json: "modules" must be a non-empty list.')
        return orders
    for i, m in enumerate(modules):
        where = f'meta.json modules[{i}]'
        if not isinstance(m, dict) or not isinstance(m.get('order'), int) or not m.get('name'):
            errors.append(f'{where}: needs "order" (number) and "name".')
            continue
        if m['order'] in orders:
            errors.append(f'{where}: order {m["order"]} is used twice.')
        if m.get('route', 'none') not in _ROUTES:
            errors.append(f'{where}: "route" must be one of {sorted(_ROUTES)}.')
        if m.get('section', 'math') not in _SECTIONS:
            errors.append(f'{where}: "section" must be one of {sorted(_SECTIONS)}.')
        if m.get('minutes') is not None and not (isinstance(m['minutes'], int) and m['minutes'] > 0):
            errors.append(f'{where}: "minutes" must be a positive whole number or null.')
        orders[m['order']] = m
    if meta.get('is_adaptive'):
        for section in {m.get('section', 'math') for m in orders.values()}:
            routes = [m.get('route', 'none') for m in orders.values() if m.get('section', 'math') == section]
            if routes.count('none') < 1 or routes.count('easy') != 1 or routes.count('hard') != 1:
                errors.append(f'meta.json: adaptive section "{section}" needs a Module 1 (route "none") '
                              f'and exactly one "easy" and one "hard" Module 2.')
            elif _first_route_order(orders, section, 'none') > min(_first_route_order(orders, section, 'easy'),
                                                                   _first_route_order(orders, section, 'hard')):
                errors.append(f'meta.json: in section "{section}", Module 1 must come before the easy/hard modules.')
    elif any(m.get('route', 'none') != 'none' for m in orders.values()):
        errors.append('meta.json: only adaptive tests ("is_adaptive": true) may have easy/hard modules.')
    return orders


def _first_route_order(orders, section, route):
    return min((o for o, m in orders.items() if m.get('section', 'math') == section and m.get('route', 'none') == route),
               default=0)


def _validate_questions(questions, modules, errors):
    if not isinstance(questions, list):
        errors.append('questions.json must be a list.')
        return {}
    by_qid = {}
    for i, q in enumerate(questions):
        where = f'questions.json [{i}]'
        if not isinstance(q, dict):
            errors.append(f'{where}: must be an object.')
            continue
        qid = q.get('qid')
        if not qid or not isinstance(qid, str) or len(qid) > 60:
            errors.append(f'{where}: "qid" is required (text, max 60 characters).')
            continue
        where = f'questions.json {qid}'
        if qid in by_qid:
            errors.append(f'{where}: duplicate qid.')
        by_qid[qid] = q
        if 'answer' in q or 'solution' in q:
            errors.append(f'{where}: answers and solutions belong in key.json, not questions.json.')
        if q.get('module') not in modules:
            errors.append(f'{where}: "module" must be one of the module orders in meta.json {sorted(modules)}.')
        if not isinstance(q.get('order'), int):
            errors.append(f'{where}: "order" must be a whole number.')
        if q.get('type') not in _TYPES:
            errors.append(f'{where}: "type" must be "mc" or "num".')
        if q.get('difficulty', 'medium') not in _DIFFICULTIES | {''}:
            errors.append(f'{where}: "difficulty" must be one of {sorted(_DIFFICULTIES)}, or "" when it is not known.')
        topic = q.get('topic', [])
        if not isinstance(topic, list) or any(not isinstance(t, str) or not t.strip() or TOPIC_SEP in t for t in topic):
            errors.append(f'{where}: "topic" must be a list of names, e.g. ["Algebra", "Linear functions"].')
        elif len(TOPIC_SEP.join(topic)) > 300:
            errors.append(f'{where}: "topic" is too long.')
        if not isinstance(q.get('in_tests', False), bool):
            errors.append(f'{where}: "in_tests" must be true or false.')
        if not isinstance(q.get('text'), str) or not q['text'].strip():
            errors.append(f'{where}: "text" is required.')
        elif tag_error(q['text']):
            errors.append(f'{where}: text: {tag_error(q["text"])}')
        choices = q.get('choices', [])
        if q.get('type') == 'mc':
            if not isinstance(choices, list) or len(choices) < 2:
                errors.append(f'{where}: an mc question needs at least two choices.')
                choices = []
            ids = [c.get('id') if isinstance(c, dict) else None for c in choices]
            if any(not isinstance(c, str) or not c for c in ids) or len(set(ids)) != len(ids):
                errors.append(f'{where}: every choice needs a unique "id" (A, B, C, D).')
            for c in choices:
                if isinstance(c, dict):
                    if not c.get('text') and not c.get('figure'):
                        errors.append(f'{where}: choice {c.get("id")} needs "text" or "figure".')
                    if tag_error(c.get('text')):
                        errors.append(f'{where}: choice {c.get("id")}: {tag_error(c.get("text"))}')
                    for e in validate_figure(c.get('figure')):
                        errors.append(f'{where}: choice {c.get("id")} figure: {e}')
        elif choices:
            errors.append(f'{where}: a num (grid-in) question has no choices.')
        for e in validate_figure(q.get('figure')):
            errors.append(f'{where}: figure: {e}')
    return by_qid


def _validate_key(key, questions, errors):
    if not isinstance(key, dict):
        errors.append('key.json must be an object {qid: {...}}.')
        return
    for qid in questions:
        if qid not in key:
            errors.append(f'key.json: question {qid} has no key.')
    for qid, k in key.items():
        where = f'key.json {qid}'
        if qid not in questions:
            errors.append(f'{where}: key without a question.')
            continue
        if not isinstance(k, dict) or 'answer' not in k:
            errors.append(f'{where}: needs "answer".')
            continue
        if tag_error(k.get('solution')):
            errors.append(f'{where}: solution: {tag_error(k.get("solution"))}')
        q = questions[qid]
        if q.get('type') == 'mc':
            ids = [c.get('id') for c in q.get('choices', []) if isinstance(c, dict)]
            if k['answer'] not in ids:
                errors.append(f'{where}: answer {k["answer"]!r} is not one of the choices {ids}.')
            if 'why' in k and (not isinstance(k['why'], dict) or set(k['why']) - set(ids)):
                errors.append(f'{where}: "why" must be {{choice id: text}} for existing choices.')
        elif q.get('type') == 'num':
            answers = k['answer'] if isinstance(k['answer'], list) else [k['answer']]
            if not answers or any(_number(a) is None for a in answers):
                errors.append(f'{where}: a num answer must be a number or a list of numbers ("7/2" is allowed).')
            if k.get('tolerance') is not None and not (_number(k['tolerance']) or 0) > 0:
                errors.append(f'{where}: "tolerance" must be a positive number.')
            for m in k.get('mistakes', []):
                if not isinstance(m, dict) or _number(m.get('answer')) is None or not m.get('why'):
                    errors.append(f'{where}: each mistake needs a number "answer" and a "why".')
        if 'desmos_steps' in k and not isinstance(k['desmos_steps'], list):
            errors.append(f'{where}: "desmos_steps" must be a list.')


def validate_folder(folder):
    """Check one test folder. Returns (errors, data) where data = {meta, questions, key}."""
    errors = []
    meta, questions, key = (_load(folder, name, errors) for name in FILES)
    if errors:
        return errors, None
    modules = _validate_meta(meta, errors)
    by_qid = _validate_questions(questions, modules, errors)
    _validate_key(key, by_qid, errors)
    return errors, {'meta': meta, 'questions': questions, 'key': key}


def validate_all(root=None):
    """{folder name: [errors]} for every folder, including qids or slugs shared between folders."""
    report, seen_qids, seen_slugs = {}, {}, {}
    for folder in test_folders(root):
        errors, data = validate_folder(folder)
        if data:
            slug = data['meta'].get('slug')
            if slug in seen_slugs:
                errors.append(f'slug {slug!r} is also used by {seen_slugs[slug]}.')
            seen_slugs[slug] = folder.name
            for q in data['questions']:
                other = seen_qids.get(q.get('qid'))
                if other and other != folder.name:
                    errors.append(f'qid {q["qid"]} is also used in {other}.')
                seen_qids[q.get('qid')] = folder.name
        report[folder.name] = errors
    return report


# ---------- import ----------

def _question_used(question):
    """True when a question must be kept: it has submissions, practice attempts or student notes."""
    try:
        Submission = apps.get_model('attempts', 'Submission')
        if Submission.objects.filter(test_id=question.test_id).exists():
            return True
    except LookupError:
        pass
    try:
        PracticeAttempt = apps.get_model('practice', 'PracticeAttempt')
        QuestionNote = apps.get_model('practice', 'QuestionNote')
        if (PracticeAttempt.objects.filter(question=question).exists()
                or QuestionNote.objects.filter(question=question).exists()):
            return True
    except LookupError:
        pass
    return False


def _key_fields(k, qtype):
    answer = k['answer']
    if qtype == 'num':
        answer = [_number(a) for a in (answer if isinstance(answer, list) else [answer])]
    return {
        'answer': answer,
        'show': k.get('show', ''),
        'tolerance': _number(k['tolerance']) if k.get('tolerance') is not None else None,
        'solution': k.get('solution', ''),
        'why': k.get('why', {}),
        'mistakes': [{**m, 'answer': _number(m['answer'])} for m in k.get('mistakes', [])],
        'desmos_steps': k.get('desmos_steps', []),
    }


def _upsert(model, lookup, fields):
    """Create or update; returns 'created', 'updated' or 'unchanged'."""
    obj = model.objects.filter(**lookup).first()
    if obj is None:
        model.objects.create(**lookup, **fields)
        return 'created', None
    changed = [k for k, v in fields.items() if getattr(obj, k) != v]
    if changed:
        for k in changed:
            setattr(obj, k, fields[k])
        obj.save(update_fields=changed)
        return 'updated', obj
    return 'unchanged', obj


def import_folder(folder):
    """Validate and import one folder. Raises ContentError on any problem; nothing is written then."""
    folder = Path(folder)
    errors, data = validate_folder(folder)
    if errors:
        raise ContentError(errors)
    meta, questions, key = data['meta'], data['questions'], data['key']
    slug = meta['slug']

    previous = Test.objects.filter(source_dir=folder.name).exclude(slug=slug).first()
    if previous:
        raise ContentError([f'{folder.name} was imported as "{previous.slug}". A slug is permanent: '
                            f'put "{previous.slug}" back in meta.json, or make a new folder for a new test.'])
    clash = Question.objects.filter(qid__in=[q['qid'] for q in questions]).exclude(test__slug=slug).values_list('qid', 'test__slug')
    if clash:
        raise ContentError([f'qid {qid} already belongs to test "{other}".' for qid, other in clash])

    report = {'slug': slug, 'created': 0, 'updated': 0, 'unchanged': 0, 'deleted': 0, 'kept': 0}
    with transaction.atomic():
        test_fields = {
            'title': meta['title'], 'subject': meta['subject'], 'kind': meta['kind'],
            'description': meta.get('description', ''), 'minutes': meta.get('minutes'),
            'is_adaptive': meta.get('is_adaptive', False), 'show_review': meta.get('show_review', True),
            'order': meta.get('order', 0), 'is_active': meta.get('is_active', True), 'source_dir': folder.name,
        }
        state, _ = _upsert(Test, {'slug': slug}, test_fields)
        report['test'] = state
        test = Test.objects.get(slug=slug)

        modules = {}
        for m in meta['modules']:
            _upsert(Module, {'test': test, 'order': m['order']}, {
                'name': m['name'], 'section': m.get('section', 'rw' if meta['subject'] == 'english' else 'math'),
                'minutes': m.get('minutes'), 'route': m.get('route', 'none'),
            })
            modules[m['order']] = Module.objects.get(test=test, order=m['order'])

        for q in questions:
            fields = {
                'test': test, 'module': modules[q['module']], 'order': q['order'], 'subject': meta['subject'],
                'topic': TOPIC_SEP.join(q.get('topic', [])), 'in_tests': q.get('in_tests', False),
                'skill': q.get('skill', ''), 'difficulty': q.get('difficulty', 'medium'), 'type': q['type'],
                'text': q['text'], 'choices': q.get('choices', []), 'figure': q.get('figure'),
            }
            state, _ = _upsert(Question, {'qid': q['qid']}, fields)
            question = Question.objects.get(qid=q['qid'])
            key_state, _ = _upsert(AnswerKey, {'question': question}, _key_fields(key[q['qid']], q['type']))
            if state == 'unchanged' and key_state != 'unchanged':
                state = 'updated'
            report[state] += 1

        listed = {q['qid'] for q in questions}
        for old in test.questions.exclude(qid__in=listed):
            if _question_used(old):
                if old.module_id is not None:
                    old.module = None
                    old.save(update_fields=['module'])
                report['kept'] += 1
            else:
                old.delete()
                report['deleted'] += 1

        for module in test.modules.exclude(order__in=list(modules)):
            if not module.questions.exists():
                module.delete()
    return report

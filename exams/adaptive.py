"""Adaptive tests (sat_makon TECHNICAL.md §6.3).

Each section (math / rw) has a Module 1 (route "none") and a Module 2 in two versions, "easy" and "hard".
At the end of Module 1 the server counts correct answers and returns only "easy" or "hard".
Rule: at least 15 correct out of a full module (27 RW / 22 Math), scaled down for shorter modules -> hard.
At submit the same rule is applied again, and only the modules the student actually took are graded.
"""
import math

from .grading import is_correct

ROUTE_FULL = {'rw': 27, 'math': 22}
ROUTE_MAX = 15


def route_need(section, n):
    """Correct answers needed in a Module 1 of n questions to be routed to the hard Module 2."""
    return min(ROUTE_MAX, math.ceil(n * ROUTE_MAX / ROUTE_FULL.get(section, ROUTE_FULL['math'])))


def test_structure(test):
    """[(module, [qid, ...]), ...] in order, read once from the DB."""
    modules = list(test.modules.all().order_by('order'))
    by_module = {m.pk: [] for m in modules}
    for q in test.questions.order_by('order').values('qid', 'module_id'):
        by_module.setdefault(q['module_id'], []).append(q['qid'])
    return [(m, by_module.get(m.pk, [])) for m in modules]


def section_route(structure, section, keys, answers):
    """'easy' or 'hard' for one section, from that section's Module 1 answers."""
    first = [qids for m, qids in structure if m.section == section and m.route == 'none']
    qids = [q for group in first for q in group]
    if not qids:
        return 'easy'
    right = sum(1 for q in qids if is_correct(keys.get(q), (answers or {}).get(q)))
    return 'hard' if right >= route_need(section, len(qids)) else 'easy'


def routes_for(test, keys, answers, structure=None):
    """{section: route} for every adaptive section of the test (empty for a normal test)."""
    if not test.is_adaptive:
        return {}
    structure = structure if structure is not None else test_structure(test)
    sections = {m.section for m, _ in structure if m.route != 'none'}
    return {s: section_route(structure, s, keys, answers) for s in sorted(sections)}


def taken_modules(test, keys, answers, structure=None):
    """The modules the student was given, in order."""
    structure = structure if structure is not None else test_structure(test)
    if not test.is_adaptive:
        return [m for m, _ in structure]
    routes = routes_for(test, keys, answers, structure)
    return [m for m, _ in structure if m.route == 'none' or routes.get(m.section) == m.route]


def taken_qids(test, keys, answers, structure=None):
    """Question ids the student was given, in order (every question for a normal test)."""
    structure = structure if structure is not None else test_structure(test)
    if not structure:  # a test without modules
        return list(test.questions.order_by('order').values_list('qid', flat=True))
    taken = {m.pk for m in taken_modules(test, keys, answers, structure)}
    return [q for m, qids in structure if m.pk in taken for q in qids]

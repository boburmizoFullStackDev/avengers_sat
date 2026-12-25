# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

zehncore (zehncore.uz) is a Django 6.0.1 platform for SAT preparation (Math and Reading & Writing): timed and adaptive mock
tests, a practice question bank, homework, vocabulary notes, results, a staff dashboard and a daily Telegram report.
English only. Full technical description: [docs/TECHNICAL.md](docs/TECHNICAL.md).

## Commands

```bash
python -m venv venv && venv/Scripts/pip install -r requirements.txt   # Linux: venv/bin/pip
cp .env.example .env            # then set SECRET_KEY, DEBUG=True, USE_SQLITE=True

python manage.py migrate
python manage.py import_content --all        # loads content/tests/* into the DB (idempotent)
python manage.py createsuperuser
python manage.py runserver

python manage.py test                        # all tests (SQLite locally, PostgreSQL in CI)
python manage.py test exams.tests.FigureTests
python manage.py validate_content --all      # or a folder name / slug
python manage.py send_digest --dry-run       # print today's Telegram report
```

## Architecture

- `core/`: settings read **everything** environment-specific from `.env` via python-decouple. `USE_SQLITE=True` → SQLite.
- Apps: `accounts` (Profile, geo.py countries/regions), `exams` (Test/Module/Question/AnswerKey + grading.py,
  adaptive.py, figures/, content.py), `attempts` (TestProgress/Submission + services.py, Results page),
  `practice` (PracticeAttempt/PracticeSession/QuestionNote/VocabNote + services.py), `support` (Feedback, digest),
  `dashboard` (staff pages, no models).
- Views are function-based and small; logic lives in each app's `services.py` and the exams helper modules.
- Templates are all in the root `templates/`; every page extends `base.html`. One global tag library,
  `exams/tags.py`, loaded as `{% load tags %}` (registered in `TEMPLATES['OPTIONS']['libraries']`).
- Front end: the zehncore design system in `static/css/app.css` (tokens from the logo: blue `#2B5BFF`, navy `#0F1D3A`,
  yellow dot `#FFC247`; no purple, no pure black, never yellow text on white). Bootstrap 5 is kept only for modals and
  staff tables; KaTeX from CDN. There is no landing page: `/` is the logged-in dashboard. Exam screens stay neutral (Bluebook style);
  `static/js/exam.js` (shared question screen: two panes, figure zoom, question pop-up and summary, highlights and notes, eliminating, clock toggle, notes under the question, Math reference sheet), `static/js/test.js` (test screen, autosave), `static/js/practice.js`
  (practice sessions), `static/js/common.js` (`SAT.api()` CSRF-aware fetch, `SAT.renderMath()`, `SAT.calculator()`).
- `resources/` (in `.gitignore`) holds the source PDFs and exports of the question banks; put new ones there. The code never reads it.
- Content (questions, keys, figures) lives in `content/tests/<folder>/{meta,questions,key}.json` and is imported
  with `import_content`; nobody types questions into the admin.

## Gotchas

- **Answer keys must never reach the browser before submitting.** Send questions only through
  `attempts.services.public_question()`. `AnswerKeyLeakTests` guards this; keep it passing. Practice may only
  check questions of `practice_bank` / `homework` tests (`practice.services.practice_questions()`), never mocks.
- **Scores are re-graded from the current key every time they are shown** (`attempts.services.Grader`).
  `Submission.score` is history only; don't display it.
- **Slugs and qids are permanent.** Submissions reference them. `import_content` refuses a slug change and never
  deletes a question with attempts (it sets `module = NULL` instead). Detached questions are excluded everywhere via
  `module__isnull=False` / the module structure.
- **Figures are specs, not images.** Never add image files for questions. Graph points must lie on their function
  (validated). The function parser only accepts a whitelist of names (`exams/figures/functions.py`).
- **The time zone is Asia/Tashkent**: the support daily limit and the digest use Tashkent days.
- Progress conflict rule: the copy with the newer `savedAt` (browser ms clock) wins; `started_at` is set once.
- **Static files are hashed in production** (`ManifestStaticFilesStorage` when `DEBUG=False`): run `collectstatic` before
  starting the server, and link files only with `{% static %}`.
- `requirements.txt` must stay UTF-8. Line endings are LF (`.gitattributes`); `deploy/deploy.sh` must stay LF and executable.
- No Docker, no translation (`USE_I18N = False`, no `{% trans %}`), no email sending.

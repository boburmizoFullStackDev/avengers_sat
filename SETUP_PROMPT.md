# Avengers SAT — project setup prompt

You are setting up **avengers_sat**, a new Django platform for SAT preparation (Math and Reading & Writing), in `d:\Loyihalar\avengers_sat` (GitHub: `boburmizoFullStackDev/avengers_sat`). The folder holds two scratch files, `obidjon.cpp` and `obidjon.py`. Leave them untouched.

Two existing projects are your references. Read them before writing code:

| Reference | Path | Use it for |
|---|---|---|
| **DataUstoz** | `d:\Loyihalar\DataUstoz` | **How the code is written**: models, urls, views, admin, templates, settings, nginx. Read `CLAUDE.md`, `home/models.py`, `home/urls.py`, `home/views.py`, `home/admin.py`, `home/tags.py`, `core/settings.py`, `templates/base.html`, `nginx/default.conf`. Ignore its Docker files and its translation setup (`modeltranslation`, `translation.py`, `locale/`, `i18n_patterns`); this project uses neither. |
| **sat_makon** | `d:\Loyihalar\sat_makon` | **What the platform does**: every feature listed below already exists there as a Netlify app. Read `TECHNICAL.md` first (endpoints, data shapes, grading, adaptive routing, progress saving), then `public/app.js` and `public/admin.js` for how the student and dashboard screens behave. Rebuild these features in Django. Do not copy its Netlify/Blobs architecture, and do **not** copy its teachers list, teacher assignment or levels (Pre-SAT / Foundation / Advanced): avengers_sat has neither. |

Do **not** copy any questions, answer keys or PDFs from sat_makon. I will provide the content myself after the setup is done (see section 7).

---

## 1. Stack

- Python 3.12, **Django 6.0.1**, function-based views, server-rendered templates (like DataUstoz)
- PostgreSQL on the server; SQLite locally when `USE_SQLITE=True` (same switch as DataUstoz `core/settings.py`)
- **No Docker.** Not for now. Do not create a Dockerfile or docker-compose.
- `django-jazzmin` admin
- **English only, no translation.** No `django-modeltranslation`, no `locale/`, no `LocaleMiddleware`, no `i18n_patterns`, no `{% trans %}`. `LANGUAGE_CODE = 'en-us'`, `USE_I18N = False`. The whole interface is in English, like sat_makon.
- `python-decouple`: **every** secret and environment-specific value comes from `.env` (`SECRET_KEY`, `DEBUG`, `ALLOWED_HOSTS`, DB credentials, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`). Nothing hardcoded. Ship a `.env.example` with names only.
- `sympy` for math answer verification and for evaluating graph functions in the figure renderer
- `pycountry` (open source, LGPL-2.1; Debian's ISO 3166-1/3166-2 data, works offline) for the country and region lists. See "Country and region" in section 4.
- KaTeX (CDN) for math in questions; the Desmos calculator embedded on test and practice pages, as in sat_makon
- On the server: gunicorn as a systemd service behind nginx. `deploy/deploy.sh` runs `git pull`, `pip install -r requirements.txt`, `migrate`, `collectstatic`, `import_content --all`, then restarts gunicorn
- `requirements.txt` saved as **UTF-8** (DataUstoz's `req.txt` is UTF-16, which breaks `pip` on Linux)
- No email sending, no allauth, no Google login, no OpenAI

## 2. Code conventions (follow DataUstoz)

- Project package is `core/` (`settings.py`, `urls.py`, `wsgi.py`, `asgi.py`). Root `urls.py` includes each app's `urls.py` with plain `path()` (no language prefix in URLs).
- **Templates live in the project-root `templates/`**, not inside apps. One `base.html` with the sidebar/navbar layout; every page extends it. Custom tags go in one global library registered in `TEMPLATES['OPTIONS']['libraries']` as `tags`.
- Models: English `verbose_name` / `verbose_name_plural` in `Meta`, a meaningful `__str__`, `related_name` on every FK, `ordering` where a list order matters, `created_at = auto_now_add`, `@property` helpers such as `image_url` with a static fallback (like `Profile.image_url` in DataUstoz).
- `urls.py` per app: `from .views import *`, `path('...', view, name='...')`, names used in templates through `{% url %}`.
- Views: function-based, `@login_required`, `render(request, 'page.html', context)`, `messages` for form feedback. AJAX endpoints (autosave, adaptive route, practice check, notes) return `JsonResponse`, like `course_mentor_api` in DataUstoz.
- Admin: `@admin.register(...)` classes with `list_display`, `list_filter`, `search_fields`; plain `admin.ModelAdmin`. Jazzmin configured like DataUstoz.
- Time zone `Asia/Tashkent`.
  - **Improve on DataUstoz in two places:**
  - Keep `views.py` small. Grading, adaptive routing, figure rendering and content import live in helper modules (the way DataUstoz keeps `sql_checker.py` and `wallet.py` next to `views.py`). If a `views.py` passes ~500 lines, split it into a `views/` package.
  - `.gitignore` from the first commit: `db.sqlite3`, `.env`, `media/`, `staticfiles/`, `env/`, `venv/`, `__pycache__/`, `*.pdf`, data dumps.

## 3. Apps and models

Create these apps. The fields below are the minimum. Add what sat_makon's `TECHNICAL.md` §5.2 shows is needed.

**`accounts`**: registration, login, profile
- `Profile` (OneToOne `User`, `related_name='profile'`): full_name, image, phone, telegram, country (ISO 3166-1 alpha-2 code, e.g. `UZ`), region (ISO 3166-2 code, e.g. `UZ-SA`, blank if the country has no regions), school, target_score, test_date, bio, subjects (JSON list: `math` / `english`). Created automatically by a `post_save` signal.
- **No levels, no teachers, no teacher assignment.** Students are not linked to any teacher.
- Staff are Django users with `is_staff = True`, created by the admin in Django admin. They use the dashboard and see **all** students. The admin (`is_superuser`) also gets the admin-only statistics.

**`exams`**: tests, questions, answer keys, figures
- `Test`: slug (unique, permanent), title, subject, kind (`mock` / `homework` / `practice_bank`), minutes (nullable = untimed), is_adaptive, show_review, order, is_active, created_at.
- `Module`: test, order, name, minutes (nullable), route (`none` / `easy` / `hard`).
- `Question`: qid (unique, permanent, e.g. `alg-07`), test, module, order, subject, skill, difficulty, type (`mc` / `num`), text (KaTeX), choices (JSONField: list of `{id, text?, figure?}`), figure (JSONField, nullable).
- `AnswerKey` (OneToOne `Question`): answer (JSON: a letter, or a list of accepted numbers), tolerance, solution, why (JSON per choice), mistakes (JSON list of `{answer, why}`), desmos_steps (JSON).
- Helper modules: `grading.py` (`grade()`, `parse_number()`, same rules as sat_makon §6.4), `adaptive.py` (`route_need()`, module selection, sat_makon §6.3), `figures/` (renderer, section 6), `content.py` (import and validation, section 7).

**`attempts`**: tests in progress and submissions
- `TestProgress`: user, test, answers JSON, marks JSON, current module, module_started JSON, started_at, saved_at. `unique_together (user, test)`.
- `Submission`: user, test, answers JSON, score, total, route, started_at, submitted_at, duration_sec, module_sec JSON, overtime. `unique_together (user, test)`: **one submission per student per test**.

**`practice`**: question bank, homework, notes
- `PracticeAttempt`: user, question, correct (right on first try), given, tries, solved, revealed, history JSON (last 40 attempts: answer, ok, seconds, at), updated_at. `unique_together (user, question)`.
- `PracticeSession`: user, subject, title, question_ids JSON, index, marked JSON, state JSON, created_at, updated_at (max 60 per user).
- `VocabNote`: user, word, meaning, question (FK nullable), context, created_at (max 1,500 per user).

**`support`**: support messages
- `Feedback`: user (nullable for guests), category (`bug` / `question` / `idea` / `other`), message, contact, page, sender_key (user id, or a hashed IP for guests), is_read, created_at.

**`dashboard`**: staff/admin pages, no models of its own.

## 4. Features (rebuild everything sat_makon has)

**Auth: plain Django, no verification of any kind**
- Register: full name, username, email, password, password confirmation, country, region, subjects. No teacher and no level fields. Logs in straight away.

**Country and region** (used in registration and profile edit)
- Country is a dropdown of all 249 countries from `pycountry.countries`, sorted by name, with **Uzbekistan first** and preselected.
- Choosing a country loads its regions into a second dropdown, from a JSON endpoint (`accounts/regions/<country_code>/`, cached with `functools.lru_cache`). The region list resets whenever the country changes. Without JavaScript, the form still validates on the server.
- Regions are the country's **top-level** subdivisions only: `pycountry.subdivisions.get(country_code=...)` filtered to `parent_code is None`. For example: 14 for Uzbekistan, 57 for the US, 4 for the UK.
- If two regions of one country share a name, add the type in brackets, e.g. Uzbekistan's `Toshkent (City)` and `Toshkent (Region)`. Sort regions by name.
- About 49 small territories have no regions in the data. For those, hide the region field and don't require it. Otherwise the region is required.
- Store codes, not names. Display names come from `pycountry` through model properties `country_name` and `region_name`. On the server, validate that the region belongs to the chosen country.
- Write a test that checks Uzbekistan returns 14 regions with both Toshkent entries told apart.
- Login / logout with `django.contrib.auth`. `LOGIN_URL` set; the login page remembers the last username.
- Password change for a logged-in user (Django `PasswordChangeForm`).
- "Forgot password": no email and no code. The student is told to contact support. On the dashboard, staff and the admin can set a new password for any student (this replaces sat_makon's `/api/admin/password`).

**Profile**: view and edit all `Profile` fields, upload a photo (resized server-side, ≤ 200 KB), change subjects.

**Tests** (sat_makon §6)
- Catalogue filtered by the student's subjects, showing status: not started / in progress / submitted with score.
- Test screen: one question at a time with a navigator, mark-for-review, a timer, KaTeX, the Desmos panel next to the question, and figures rendered from specs.
- Timed, untimed and per-module-timed tests. Untimed tests count active time only (tab visible and not idle more than 5 minutes).
- **Autosave**: every change goes to `localStorage`, and a batch is sent to the server every 4 s. On `pagehide` or a hidden tab it is sent with `fetch(..., {keepalive: true})`. The server ignores a save older than the one it has. On login, the newer of the local and server copy wins, so a student can continue on another device. A timed test that ran out while the student was away is submitted automatically.
- **Adaptive tests**: at the end of Module 1 the server returns only `easy` or `hard`, never which answers were right. Grading at submit uses only the modules the student actually took.
- **Grading**: `mc` must equal the key. `num` accepts `3.5`, `.6667`, `-1/3`, `7/2` (max 6 characters) within `0.0006 × max(1, |answer|)` or a custom tolerance.
- **Answer keys never reach the browser before the student submits.** No template, JSON response or `data-` attribute may contain `AnswerKey` data until the submission exists. Write a test that checks this.
- After submitting: score, time, and (when `show_review`) every question with the correct answer, solution, why each choice is right or wrong, the student's own mistake explained, and Desmos steps.
- Scores are **re-graded from the current key** whenever they are shown, so fixing a wrong key corrects every result.

**Practice** (sat_makon §6.5)
- Question bank filtered by subject, skill and difficulty. Homework sets are tests with `kind = homework`.
- Per-question check: a wrong answer returns only "incorrect" and the student can try again; a right answer also returns the solution; "reveal" gives up and counts as incorrect. Every attempt goes into `history`, which drives an "Attempts" panel.
- A session lives in `localStorage` until the student saves it; once saved it syncs to `PracticeSession` (debounced, plus `keepalive` on page close).
- Vocabulary notes: save a word from an R&W question with its meaning and sentence; list, search and delete notes.

**Results**: the student's own submissions (score, time, rank in that test, open the review) and saved practice sessions, plus per-skill first-try accuracy.

**Support**: a feedback form on every page (guests must leave a contact), limited to 8 messages per sender per day. A management command `send_digest` sends a Telegram report (the day's statistics and every message) split into ≤ 3,800-character messages. Schedule it for 22:30 Tashkent with a server crontab entry (documented in `deploy/`). The admin dashboard has a "Send today's report now" button.

**Dashboard** (sat_makon §7)
- Staff and the admin see every student.
- Results per test, ranked by higher score, then shorter time, then earlier submission; equal scores share a rank. Filters by test, subject, country and region. Export to CSV.
- Per-student page: profile, every submission with its review, practice accuracy per skill.
- Admin-only statistics: sign-ups by day/subject/country/region, active students, submissions per test, first-try accuracy per skill, support inbox (mark as read).
- Set a new password for a student.

## 5. Pages and URLs

Follow the DataUstoz URL style. At minimum: home/catalogue, register, login, logout, profile, profile edit, password change, test start, test take, test review, practice, practice session, homework list, notes, results, support form, dashboard, dashboard per test, dashboard per student, dashboard statistics, dashboard support inbox, plus the JSON endpoints (save progress, adaptive route, submit, practice check, practice session save, notes).

## 6. Figures are drawn, never images

Questions contain **no images**. Every graph, chart, table and diagram is a JSON **figure spec** stored in `Question.figure`, or in a choice's `figure` for "which graph…" questions. `exams/figures/` renders it to inline SVG on the server, with one shared style. Templates call `{{ question.figure|render_figure }}`.

Supported `type`s: `graph` (functions via sympy, points, segments, inequality shading, axis range, grid), `scatter` (points, optional fit line), `bar`, `histogram`, `line`, `table` (rendered as an HTML table), `numberline` (open/closed dots, arrows), `geometry` (named points with coordinates, sides, circles, arcs, angle marks, labels, "not drawn to scale"), `boxplot`, `dotplot`.

Example:
```json
{
  "type": "graph",
  "x": [-2, 6], "y": [-3, 8], "grid": 1,
  "plots": [
    { "fn": "x^2 - 4*x + 3", "domain": [-1, 5] },
    { "points": [[1, 0], [3, 0]], "label": true }
  ]
}
```

Also build `/dashboard/figures/` (admin only), which renders every figure in the database on one page for visual checking.

## 7. Content format (I will supply the content later)

Content lives in the repository, one folder per test. Nobody types questions into the admin.

```
content/tests/<test-slug>/
  meta.json        slug, title, subject, kind, minutes, is_adaptive, show_review, modules
  questions.json   [{qid, module, order, skill, difficulty, type, text, choices, figure}]   ← no answers
  key.json         {qid: {answer, tolerance?, solution, why?, mistakes?, desmos_steps?}}
```

- `python manage.py validate_content [<slug>|--all]` fails on: schema errors, a question without a key or a key without a question, a duplicate qid, an `mc` answer that isn't one of the choices, an invalid figure spec, or a graph point that doesn't lie on its function.
- `python manage.py import_content [<slug>|--all]` validates and then upserts by slug and qid. It is idempotent, it never deletes a question that already has submissions, and it refuses to change a slug. It runs in `deploy/deploy.sh` on every deploy.
- `content/tests/_sample/`: one small sample test (about 6 questions using `graph`, `table`, `numberline`, `geometry`, an `mc` question with figure choices, and a `num` grid-in) so the whole flow can be tried end to end. This is the only content you create.
- Write the step-by-step procedure for adding a new test in `docs/TECHNICAL.md`. After setup I will paste PDFs and say which test or bank to add them to. You will then turn each PDF into this format (drawing figures as specs and never cropping images), run `validate_content`, check math answers with sympy, and commit.

## 8. Deployment: GitHub → live automatically

- `.github/workflows/ci.yml`: on every push and pull request, install requirements, run `manage.py check`, `validate_content --all` and the tests.
- `.github/workflows/deploy.yml`: on push to `main`, after CI passes, SSH into the server and run `deploy/deploy.sh`. Server host, user and SSH key come from GitHub Secrets; the server keeps its own `.env`, which is never committed. **Ask me for the server details**; don't guess them.
- `deploy/` folder: `deploy.sh`, `gunicorn.service` (systemd unit), `nginx.conf` (serves `/static/` and `/media/`, proxies the rest to gunicorn), `crontab.txt` (the digest), and a `SERVER_SETUP.md` with the one-time steps (install Python, PostgreSQL and nginx, create the database, clone the repo, create the venv and `.env`, enable the service, add the SSH key for GitHub Actions).

## 9. Tests and docs

- Django tests for at least: grading (`parse_number` edge cases, tolerance), adaptive routing, one-submission rule, the answer-key leak check, progress "newer save wins", the practice check/reveal flow, dashboard is staff-only, the support rate limit, `validate_content` failures, and rendering every figure type.
- `docs/TECHNICAL.md`, following the outline of sat_makon's `TECHNICAL.md`: architecture, layout, request flow, auth, models, how a test works end to end, dashboard, support/digest, configuration, common tasks (add a test, fix a wrong answer, add homework, run locally, deploy).
- `CLAUDE.md` at the root, in the style of DataUstoz's: commands, architecture, gotchas.
- `README.md`: what the project is and how to run it locally.

## 10. How to work

1. Read the reference files listed at the top. Then give me a short plan: app list, models, URL list. Wait for my OK.
2. Build in this order, on a branch, committing after each step with `manage.py check` and the tests passing:
   skeleton + settings → accounts → exams + figures + content import + sample test → attempts → practice → results → support → dashboard → CI/CD → docs.
3. At the end, run it locally with `USE_SQLITE=True` and walk through the sample test as a student, then as staff. Report what works and anything you couldn't finish.

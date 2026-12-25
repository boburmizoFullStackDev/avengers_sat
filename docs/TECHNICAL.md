# zehncore: Technical Overview

How the platform is built, how a request flows through it, how data is stored, and how to add content.
For running it locally, see [README.md](../README.md). For the server, see [deploy/SERVER_SETUP.md](../deploy/SERVER_SETUP.md).

---

## 1. Architecture at a glance

```
 Browser                                  Django (gunicorn behind nginx)                 PostgreSQL
 ───────                                  ──────────────────────────────                 ──────────
 Server-rendered pages (templates/)  ◀──  function-based views per app             ──▶   tables per app
 static/js/test.js, practice.js      ──▶  JSON endpoints (/api/...)                       (SQLite locally)
 localStorage (progress, sessions)        helper modules: grading, adaptive,
 KaTeX + Desmos iframe (CDN)              figures, content, services
                                          manage.py send_digest (cron)  ──▶  Telegram Bot API
 content/tests/<folder>/*.json  ── import_content (every deploy) ──▶ exams tables
```

| Layer | Technology |
|---|---|
| Web framework | Django 6.0.1, Python 3.12, function-based views, server-rendered templates |
| Database | PostgreSQL on the server, SQLite locally (`USE_SQLITE=True`) |
| Admin | django-jazzmin |
| UI | zehncore design system in [static/css/app.css](../static/css/app.css) (Inter + Source Serif 4, brand tokens at the top); Bootstrap 5 (CDN) only for modals and staff tables |
| Math | KaTeX auto-render (CDN); `$...$` inline, `$$...$$` display |
| Calculator | Desmos (College Board testing calculator, embedded as an iframe) |
| Figures | Drawn on the server as inline SVG from JSON specs ([exams/figures/](../exams/figures/)); sympy evaluates functions |
| Countries/regions | pycountry (ISO 3166-1/3166-2, offline) |
| Config | python-decouple: everything environment-specific comes from `.env` |
| Notifications | Telegram Bot API (`urllib`, no extra package) |
| Hosting | gunicorn (systemd) behind nginx; GitHub Actions deploys over SSH |

The whole interface is English. There is no translation layer (`USE_I18N = False`).

---

## 2. Repository layout

```
core/                 settings.py (reads .env), urls.py (includes every app)
accounts/             Profile, registration, login, profile, password change, geo.py (countries/regions)
exams/                Test, Module, Question, AnswerKey
  grading.py            parse_number(), is_correct(), grade()
  adaptive.py           route_need(), routes_for(), taken_qids()
  figures/              figure renderer: svg.py, functions.py (sympy), graph.py, charts.py, shapes.py
  content.py            validate_folder(), validate_all(), import_folder()
  tags.py               the global template library {% load tags %}: render_figure, duration, percent, get_item
  management/commands/  validate_content, import_content
attempts/             TestProgress, Submission; services.py (save progress, route, submit, re-grade, rank); Results page
practice/             PracticeAttempt, PracticeSession, QuestionNote, VocabNote; services.py (check/reveal, sessions, notes, skill accuracy)
support/              Feedback; services.py (rate limit, daily report, Telegram); management/commands/send_digest
dashboard/            staff/admin pages (no models); services.py (filters, statistics)
templates/            every template (base.html + one folder per app)
static/               css/app.css, js/common.js, js/exam.js (shared by the question screens), js/test.js, js/practice.js, js/regions.js, img/
content/tests/        one folder per test: meta.json, questions.json, key.json
resources/            source PDFs and exports the banks were made from; on your computer only (in .gitignore), not used by the code
deploy/               deploy.sh, gunicorn.service, nginx.conf, crontab.txt, SERVER_SETUP.md
.github/workflows/    ci.yml (tests), deploy.yml (deploy after CI on main)
```

### The key rule: answer keys never reach the browser before submitting

- `questions.json` → `Question` rows: text, choices, figures. **No answers.**
- `key.json` → `AnswerKey` rows: answer, solution, explanations. Read only by `grading.py`,
  `attempts/services.py` (`result_view`, after a submission exists) and `practice/services.py`
  (`check`, only for practice-bank and homework questions, and only after a right answer or a reveal).
- `attempts.services.public_question()` is the only way a question is sent to the browser before submitting.
- `attempts/tests.py → AnswerKeyLeakTests` fails if any page or JSON response leaks key data.

---

## 3. Request flow

### 3.1 Pages

Every page is a function-based view that renders a template extending `templates/base.html`
(sidebar, top bar, messages, support form). Students need `@login_required`; the dashboard uses
`staff_required` / `admin_required` (in `dashboard/views.py`), which answer 403 to everyone else.

### 3.2 URLs

| Path | View | Who |
|---|---|---|
| `/` | `exams.home`: the student's dashboard (hero, stat tiles, score progress chart + exam countdown, unfinished test, practice progress, recent results). No landing page: visitors are sent to `/login/` | student |
| `/tests/` | `exams.mock_tests`: catalogue of mock tests for the student's subjects, with status and filters | student |
| `/register/`, `/login/`, `/logout/` (POST) | accounts | anyone |
| `/profile/`, `/profile/edit/`, `/password/change/` | accounts | student |
| `/password/forgot/` | "message support" page (no email) | anyone |
| `/accounts/regions/<cc>/` | JSON regions of a country | anyone |
| `/tests/<slug>/` | start page | student |
| `/tests/<slug>/take/` | test screen | student |
| `/tests/<slug>/review/` | score, rank and (when `show_review`) answers + explanations | student, after submitting |
| `/results/` | own submissions with rank, saved practice sessions, per-skill accuracy | student |
| `/practice/` | question bank: topic tree, advanced filter, volume, timed/untimed (section 6.7) | student |
| `/practice/session/new/?...` | new session (picks questions) | student |
| `/practice/session/` | the unsaved session stored in this browser | student |
| `/practice/session/<id>/` | a saved session | its owner |
| `/practice/question/<qid>/` | one practice question on its own (opened from My notes) | student |
| `/homework/`, `/homework/<slug>/` | homework sets (solved like practice) | student |
| `/notes/` | My notes: notes and highlights on questions, and words; search, delete | student |
| `/support/` | support form (the modal on every page posts here) | anyone |
| `/dashboard/` | tests + student list with filters | staff |
| `/dashboard/test/<slug>/` (`?format=csv`) | ranked results, country/region filters, CSV | staff |
| `/dashboard/student/<id>/` | profile, submissions, skill accuracy, set password | staff |
| `/dashboard/student/<id>/review/<slug>/` | a student's review | staff |
| `/dashboard/stats/` | statistics, "Send today's report now" | admin |
| `/dashboard/support/` | support inbox, mark as read | admin |
| `/dashboard/figures/` | every figure in the database | admin |
| `/admin/` | Django admin (Jazzmin) | staff with permissions |

### 3.3 JSON endpoints

All take and return JSON, need a logged-in student (401 JSON otherwise, so the browser keeps its local copy)
and the CSRF token (`X-CSRFToken`, sent by `SAT.api()` in `static/js/common.js`).

| Method & path | What it does |
|---|---|
| `GET /api/progress/` | every test in progress `{items: {slug: state}, submitted: [slug]}` |
| `PUT /api/progress/` | `{items: [state, ...]}`: save; each gets `saved`, `stale` (server copy is newer, returned), or `submitted` |
| `POST /api/tests/<slug>/route/` | `{section, answers}` → `{route: "easy" | "hard"}`, nothing else |
| `POST /api/tests/<slug>/submit/` | `{answers, startedAt, activeSec, moduleSec}` → `{score, total, durationSec, review}` |
| `GET /api/practice/questions/?ids=a,b` | public questions + the student's history for them |
| `POST /api/practice/flag/` | `{qid, marked?, redo?}`: Mark for Review / redo list, kept across sessions |
| `POST /api/practice/check/` | `{qid, answer, seconds, clean}` (`clean`: no miss in this session yet) / `{qid, reveal: true}` / `{qid, solution: true}` |
| `POST /api/practice/sessions/` | save a session to Results; `PUT` with `serverId` updates it |
| `DELETE /api/practice/sessions/<id>/` | delete a saved session |
| `POST /api/question-notes/` | `{qid, text, hl}`: the note and highlights of one question; replaces the old ones, empty = delete |
| `GET/POST /api/notes/`, `DELETE /api/notes/<id>/` | vocabulary notes |
| `POST /support/` | support message (JSON or form) |

---

## 4. Authentication

Plain `django.contrib.auth` with sessions. No email verification, no social login.

- **Register**: full name, Gmail (`@gmail.com` / `@googlemail.com`, unique, stored lower-case), password ×2, country,
  region, subjects. There is no username field: `User.username` is set to the Gmail. Logs in at once.
- **Login** is by Gmail (any letter case) through `accounts.backends.EmailOrUsernameBackend`; staff accounts made with
  `createsuperuser` can still use their username. The last Gmail is remembered in a `last_username` cookie (1 year).
- Changing the Gmail in Edit profile changes the login too (students must keep a Gmail; staff may use any email).
- **Exam countdown**: the dashboard counts down to 08:00 Tashkent time on `Profile.test_date`; the student changes the
  date from the dashboard's date menu or Edit profile, choosing from the official SAT dates in `accounts/sat_dates.py` (no
  calendar). `POST /api/profile/exam-date/` accepts only an upcoming official date, or empty to clear. Add each new
  College Board year to `SAT_DATES`; 2027-28 dates there are the anticipated ones.
- **Score progress** (dashboard, `attempts.services.score_progress`, `static/js/score-chart.js`): one point per
  submitted mock, re-graded; the value is a linear section estimate `200 + 600 × correct/total` rounded to 10
  (`section_estimate`), not an official SAT conversion. Headline = latest Math + latest R&W; dashed "target pace" line
  = target score / 2. A table view under the chart has the same numbers.
- **New Year mode** (`core.context_processors.season`, `new_year` + `new_year_label`): from 1 December to 15 January
  every page (`{% block seasonal %}` in `base.html`) shows falling ❄ (`static/js/snow.js`) with six SVG stickers
  (`templates/partials/sticker.html`) falling among them at the same 12–24px size; the dashboard hero carries a year
  badge. The test and practice screens leave the block empty so the exam stays neutral.
- **Favicon**: `static/img/logo.svg`, with `favicon-32.png` / `apple-touch-icon.png` fallbacks rendered from it and
  `/favicon.ico` redirecting to the PNG.
- **Forgot password**: there is no email. The student messages support; staff set a new password
  on `/dashboard/student/<id>/` (`SetPasswordForm`). Staff can reset students only; the admin can also reset staff.
  Nobody can reset a superuser's password here.
- **Staff** are users with `is_staff=True`, created in Django admin. They see every student.
  **The admin** (`is_superuser`) also gets the statistics, the support inbox and the figures page.

### Country and region

`accounts/geo.py`, cached with `functools.lru_cache`:

- `countries()`: all 249 `pycountry.countries`, sorted by name, Uzbekistan first.
- `regions(cc)`: the country's top-level subdivisions (`parent_code is None`), sorted by name. Equal names get the
  type in brackets: Uzbekistan's `Toshkent (City)` / `Toshkent (Region)`. 49 small territories have none: the
  region field is hidden and not required.
- Profiles store codes (`UZ`, `UZ-SA`); `Profile.country_name` / `region_name` turn them into names.
- The form validates on the server that the region belongs to the country, so it works without JavaScript.
  `static/js/regions.js` reloads the region list from `/accounts/regions/<cc>/` when the country changes.

---

## 5. Data model

| Model | Key fields | Notes |
|---|---|---|
| `accounts.Profile` | user (1:1), full_name, image, phone, telegram, country, region, school, target_score, test_date, bio, subjects | created by a `post_save` signal; photo is square-cropped and re-encoded to ≤ 200 KB |
| `exams.Test` | slug (permanent), title, subject, kind (`mock`/`homework`/`practice_bank`), minutes, is_adaptive, show_review, order, is_active, source_dir | `source_dir` = content folder, so a renamed slug is detected |
| `exams.Module` | test, order, name, section (`math`/`rw`), minutes, route (`none`/`easy`/`hard`) | `unique (test, order)` |
| `exams.Question` | qid (permanent), test, module (NULL = removed from the files but kept for history), order, subject, skill, difficulty, type (`mc`/`num`), text, choices, figure | |
| `exams.AnswerKey` | question (1:1), answer (`"B"` or `[3.5]`), show, tolerance, solution, why `{A: ...}`, mistakes `[{answer, why}]`, desmos_steps | never sent before submitting |
| `attempts.TestProgress` | user, test, answers, marks, cuts `{qid: [letters]}` (eliminated choices), module (index), module_started/ended `{order: ms}`, routes, active_sec, started_at, saved_at (ms) | `unique (user, test)`; deleted on submit |
| `attempts.Submission` | user, test, answers, score, total, route, started_at, submitted_at, duration_sec, module_sec, overtime, auto_submitted | `unique (user, test)`: one per student per test |
| `practice.PracticeAttempt` | user, question, correct (first try), given, tries, solved, revealed, history (last 40) | `unique (user, question)` |
| `practice.PracticeFlag` | user, question, marked, redo | `unique (user, question)`; no row while both are off |
| `practice.PracticeSession` | user, subject, title, homework, question_ids, index, marked, state `{qid: {w, s, r, a, x}}` (`x` = eliminated choices), time_limit, time_left (0 = untimed) | max 60 per student |
| `practice.QuestionNote` | user, question, text, highlights `[{p, s, e, c, q, n}]` (pane, start, end, colour or line, quote, note) | `unique (user, question)`; any question, mocks too; at most 100 highlights |
| `practice.VocabNote` | user, word, meaning, question, context | max 1,500 per student |
| `support.Feedback` | user (NULL for guests), category, message, contact, page, sender_key, is_read | 8 per sender per Tashkent day |

**Scores are re-graded from the current keys whenever they are shown** (`attempts.services.Grader`).
`Submission.score` is only the score at the moment of submitting. Fixing a key fixes every result.

---

## 6. How a test works, end to end

### 6.1 Catalogue

`/` lists active `mock` tests whose subject is in the student's profile, with status: not started,
in progress (`TestProgress` exists), or submitted (score re-graded). Homework and practice banks are
solved in Practice, not on the test screen.

### 6.2 Test screen and saving progress ([static/js/test.js](../static/js/test.js))

1. `/tests/<slug>/take/` embeds the test bundle (modules + public questions, figures already rendered)
   and the server's copy of the progress with `json_script`.
2. The browser compares it with its own copy in `localStorage` (`avsat-progress-v1:<user id>`): **the newer `savedAt` wins**,
   so a student can continue on another device. A newer local copy is uploaded straight away.
3. Every change is written to `localStorage` and queued; a batch is sent with `PUT /api/progress/` 4 s later.
   On `pagehide` or a hidden tab it is sent at once with `fetch(..., {keepalive: true})`.
4. The server ignores a save whose `savedAt` is not newer than its own, and any save for a submitted test.
   `started_at` is set by the first save and never moves.
5. Modules are taken in order; the student can't go back to a finished module. One question at a time,
   with a navigator, mark-for-review, the timer (can be hidden) and the Desmos panel for Math.

**The question screen** ([static/js/exam.js](../static/js/exam.js)) is the same for mocks, practice and homework:

- **Two panes** with a draggable divider (25-75 %, arrow keys work, double-click resets, remembered in `localStorage`).
  Reading & Writing: the text before the last empty line is the passage (left), the rest is the question (right, with the
  choices). Math: the whole question with its figure is on the left, the answers are on the right. Phones, and narrow windows
  with the calculator open, show one column.
- **Calculator** (`SAT.calculator()` in [static/js/common.js](../static/js/common.js), Math only): Desmos in a floating window. From
  1024 px opening it slides the question right by `--calc-push`; dragging the window never moves the question, resizing moves it
  once on release, and with under 420 px left for the question it floats over instead. The iframe is made on the first opening and
  then only hidden, so graphs survive closing it and changing the question. Position and size: `zc-calc-box`.
- **Reference** (`SAT.exam.reference()`, Math only): the sheet with area, volume and special right triangle formulas
  ([templates/partials/reference.html](../templates/partials/reference.html)). It opens over the answers on the right, so the question stays
  in view, and can be widened; it works beside the calculator. Hidden for Reading & Writing.
- **Figure size** (`bindFigures`): every SVG figure has zoom out / in (50-400 %), Reset and full screen. The size is kept per question
  until the page closes. Full screen covers the question only, so the calculator stays usable. Tables have no zoom bar.
- **All questions** (`SAT.exam.navigator`): the "Question 4 of 22" pop-up. Practice has two tabs, View by Status and View by Difficulty
  (`difficulty` comes from `practice.services.bundle()`; mocks don't send it). "Go to summary" opens the overview.
- **Highlights**: selecting text opens a toolbar (yellow, blue, pink, three underlines or None, remove, add a note); the highlight being edited is shown stronger. "Highlights & Notes" in the top bar explains it. A highlight is a
  range of character positions in its pane, where one formula counts as one character, so they are
  switched on when KaTeX has loaded; the question itself is drawn at once and redrawn then (`SAT.exam.ready`). The quote is stored too: if the text changed, the quote is looked up again.
- **Notes**: the button under the question (left pane), with the number of notes on it. The panel (a free note and the notes on
  highlights) opens under the button; every question starts with it closed. "Save note" saves at once.
  **New words** (Reading & Writing) are apart: a tab under the answers in practice, a side sheet in mocks. Notes are saved 0.7 s after typing with
  `POST /api/question-notes/`; until the server has them they stay in `localStorage` (`zc-notes:<user>`). They belong to the
  question, not the session, so they are there the next time, in the test review and on My notes.
- **Eliminating**: the ABC button shows a struck letter beside each choice. Choosing an eliminated choice brings it back.
  Kept with the test (`TestProgress.cuts`) or the session (`state[qid].x`).
- **Hide / Show** for the clock is remembered on the device.

### 6.3 Timing

| Kind | Clock | Duration stored |
|---|---|---|
| timed (`Test.minutes`) | whole test, from `started_at` | real time since `started_at`; overtime if > limit + 1 min |
| per-module timed (`Module.minutes`, `Test.minutes` empty) | each module from its own start; at 0 the next module starts | sum of module times, each capped at limit + 1 min; overtime if any module was over |
| untimed | counts active time only: tab visible and input in the last 5 min | active seconds, capped by real time |

When time runs out on the screen, the test is submitted (or the next module starts). If the time ran out
while the student was away, the test is submitted with the saved answers: by the browser when the page is
opened again, or by the server (`auto_submit_expired`, 2 minutes after the deadline) when the student opens
the catalogue, a test or `/api/progress/`. Such submissions are marked `auto_submitted`.

### 6.4 Adaptive tests ([exams/adaptive.py](../exams/adaptive.py))

Each section (`math`, `rw`) has a Module 1 (`route: none`) and two Module 2s (`easy`, `hard`).

1. At the end of Module 1 the browser sends that module's answers to `POST /api/tests/<slug>/route/`.
2. The server counts correct answers and returns only `{"route": "easy" | "hard"}`, never which answers were right.
   The route is stored in `TestProgress.routes`.
3. Rule: `route_need(section, n) = min(15, ceil(n × 15 / full))`, full = 22 (Math) or 27 (RW). That many correct → hard.
4. At submit the server applies the same rule to the submitted answers and grades only the modules the student took.

### 6.5 Grading ([exams/grading.py](../exams/grading.py))

- `mc`: the letter must equal the key.
- `num`: `parse_number()` accepts `3.5`, `.6667`, `-1/3`, `7/2` (at most 6 characters; a comma counts as a point).
  Correct when within `0.0006 × max(1, |answer|)` of any accepted answer, or within `tolerance` when the key sets one.
  This accepts SAT-style truncated decimals such as `.3333` for 1/3.
- Answers are trimmed to 10 characters; answers to unknown question ids are dropped.

### 6.6 After submitting

`/tests/<slug>/review/` shows score, time, rank among everyone who took the test, and, when `show_review`,
every question with the student's answer, the correct answer, the solution, why each choice is right or wrong,
the student's own grid-in mistake explained (from `mistakes`), the other common mistakes, and Desmos steps.

### 6.7 Practice and homework ([practice/services.py](../practice/services.py), [static/js/practice.js](../static/js/practice.js))

- Only questions in active `practice_bank` and `homework` tests can be practised, so a mock's key can't leak here.
- `POST /api/practice/check/`: wrong → only `{correct: false}` (try again); right → also the answer and solution;
  `reveal` gives up, returns the answer and counts as incorrect. `correct` on `PracticeAttempt` means right on the
  **first** try ever. Every attempt goes into `history` (last 40), shown in the "Attempts" panel.
- A new session lives only in `localStorage` (`avsat-practice-v1:<user>`; homework: `avsat-hw-v1:<user>:<slug>`)
  until the student presses "Save to Results". Then it is a `PracticeSession`, synced 1.2 s after each change and
  with `keepalive` when the page closes.
- **Question bank page** ([static/js/bank.js](../static/js/bank.js)): topics come from `Question.topic` ("Domain > Skill > Type"),
  built into a tree by `topic_tree()`; questions that stop above the last level are shown as "Not sorted into a type yet".
  Any mix of topics can be ticked; a play button starts one topic at once with the current filters.
  `Filters` + `row_matches()` decide what matches; `bank.js` repeats the same rules on `facets()` for the live count.
  Difficulty takes several levels (none or all = no filter, which also includes unlabelled questions).
- **Volume** 10/20/30/40/custom, at most `SESSION_QUESTIONS` (200). **Timed** sessions get the pace of the real test (`PACE`,
  seconds per question), count down only while the page is open, and may be finished after 0:00.
- **Redo list** (`PracticeFlag.redo`): a wrong answer or a shown answer puts the question on it, a right answer without a miss
  in that session takes it off; the button on the question does both by hand.
- Under the answers are two tabs: Explanation (after answering) and Notes (section 6.2). A word selected in a Reading & Writing
  passage is put into "New words"; its sentence is saved with it.

---

## 7. Dashboard

- **Results per test**: every submission re-graded and ranked: higher score, then shorter time, then earlier
  submission; equal scores share a rank. Filters: test, subject, country, region. CSV export (UTF-8 with BOM for Excel).
- **Student page**: profile, every submission with its full review, practice accuracy per skill, set a new password.
- **Statistics** (admin): sign-ups by day, students by subject / country / region, active students (day/week/month),
  submissions per test, first-try accuracy per skill across all students.
- **Support inbox** (admin): unread/all, mark as read.
- **Figures** (admin): every figure of every question and choice on one page, for checking by eye.

Dashboard queries load all submissions of a test to re-grade them. That is fine for thousands of submissions;
for much more, cache re-graded scores.

---

## 8. Support messages and the Telegram digest

1. The support form (a modal on every page, and `/support/`) stores a `Feedback`. Guests must leave a contact.
   A sender (the user, or a salted hash of a guest's IP) may send 8 messages per Tashkent day.
2. `python manage.py send_digest` builds the day's report (sign-ups, active students, submissions per test,
   practice attempts, and every support message) and sends it to every `TELEGRAM_CHAT_ID`,
   split into messages of at most 3,800 characters. `--dry-run` prints it; `--date YYYY-MM-DD` picks a day.
3. Cron runs it at 22:30 Tashkent ([deploy/crontab.txt](../deploy/crontab.txt)).
4. "Send today's report now" on `/dashboard/stats/` calls the same code.

---

## 9. Configuration

All values come from `.env` (see `.env.example`); nothing is hard-coded.

| Variable | Purpose |
|---|---|
| `SECRET_KEY` | Django secret key (required) |
| `DEBUG` | `True` locally, `False` on the server |
| `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS` | comma-separated |
| `USE_SQLITE` | `True` → `db.sqlite3`; otherwise PostgreSQL from `POSTGRES_*` |
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_HOST`, `POSTGRES_PORT` | database |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | daily report (chat ids comma-separated) |

Time zone: `Asia/Tashkent`. Language: `en-us`, `USE_I18N = False`.

---

## 10. Content format

Content lives in the repository, one folder per test. Nobody types questions into the admin.

```
content/tests/<folder>/
  meta.json        the test and its modules
  questions.json   the questions, WITHOUT answers
  key.json         answers and explanations, by qid
```

### meta.json

```json
{
  "slug": "dec-1-math",                     permanent, lowercase letters, digits, - and _
  "title": "December Practice Test 1: Math",
  "subject": "math",                        "math" | "english"
  "kind": "mock",                           "mock" | "homework" | "practice_bank"
  "description": "",                        optional
  "minutes": 70,                            whole test; null = untimed or timed per module
  "is_adaptive": true,
  "show_review": true,
  "order": 10,                              catalogue order (optional)
  "is_active": true,                        optional
  "modules": [
    {"order": 1, "name": "Module 1", "section": "math", "minutes": 35},
    {"order": 2, "name": "Module 2", "section": "math", "minutes": 35, "route": "easy"},
    {"order": 3, "name": "Module 2", "section": "math", "minutes": 35, "route": "hard"}
  ]
}
```

`section` defaults from the subject; `route` defaults to `"none"`. An adaptive section needs one `none` module
before exactly one `easy` and one `hard` module.

### questions.json

```json
[
  {
    "qid": "dec1-m-01",                     permanent and unique across ALL tests
    "module": 1,                            a module "order" from meta.json
    "order": 1,
    "topic": ["Algebra", "Linear equations in one variable"],    optional: Domain, Skill, Type... = the question bank tree
    "in_tests": false,                      optional: true = also used in a full practice test (question bank filter)
    "skill": "Linear equations in one variable",
    "difficulty": "easy",                   "easy" | "medium" | "hard"; "" = not labelled
    "type": "mc",                           "mc" | "num"
    "text": "If $3x + 5 = 20$, what is $x$?",
    "figure": null,                         a figure spec (section 11) or null
    "choices": [{"id": "A", "text": "$3$"}, {"id": "B", "text": "$5$"}, {"id": "C", "text": "$15$"}, {"id": "D", "text": "$25$"}]
  }
]
```

A `num` (grid-in) question has `"choices": []`. A "which graph…" question gives each choice a `figure` instead of `text`.
Text is plain text with KaTeX: `$...$` inline, `$$...$$` display; in JSON a backslash is written `\\` (`"$\\frac{1}{2}$"`).
A real dollar sign is `\$` (`"\\$5"` in JSON). Three tags work in texts, choices, table cells and explanations: `<u>`, `<b>`, `<i>`;
everything else is escaped ([exams/richtext.py](../exams/richtext.py), and `SAT.richText()` in the browser).
For a Reading & Writing question put the passage first, an empty line, then the question.

### key.json

```json
{
  "dec1-m-01": {
    "answer": "B",
    "solution": "Subtract $5$: $3x = 15$, so $x = 5$.",
    "why": {"A": "...", "B": "Correct. ...", "C": "$15$ is $3x$, not $x$.", "D": "..."},
    "desmos_steps": ["Type y = 3x + 5", "Type y = 20", "Click the intersection: (5, 20)"]
  },
  "dec1-m-12": {
    "answer": ["7/2"],                      grid-in: a list of accepted values; numbers or fraction strings
    "show": "7/2 or 3.5",                   optional: how the answer is shown
    "tolerance": 0.00005,                   optional: only for very small answers
    "solution": "...",
    "mistakes": [{"answer": 5, "why": "You added 3 instead of subtracting it."}]
  }
}
```

### Commands

```bash
python manage.py validate_content --all       # or: validate_content <folder or slug>
python manage.py import_content --all         # validates first; runs on every deploy
```

`validate_content` fails on: a missing file or invalid JSON, schema errors (meta, modules, question fields),
a question without a key or a key without a question, a duplicate qid (in a folder or across folders),
a duplicate slug, an `mc` answer that isn't one of the choices, an invalid figure spec, and a graph point
that is not on its function.

`import_content` upserts by slug and qid. It is idempotent (a second run reports everything "unchanged"),
refuses to change a slug (a folder remembers the slug it was imported under), and never deletes a question
that has submissions or practice attempts: such a question is detached from its module (it disappears
from the test but old results keep it). Questions without attempts that were removed from the files are deleted.

`content/tests/_sample/` is a small sample test (graph, table, number line, geometry, graph choices, grid-ins).
`content/tests/english-question-bank/` is the Reading & Writing bank: the 1,319 published questions of the Sat_bek export
of 22 December 2026, one module per skill. qids are the export's ids in lower case (`sat-rw-000001`).
`content/tests/algebra-question-bank/` is the Math > Algebra bank: 679 questions with explanations from the College Board question
bank PDF, one module per skill. qids are `sat-math-<College Board id>`; formulas are KaTeX and graphs are figure specs.
`content/tests/advanced-math-question-bank/` is the Math > Advanced Math bank, made the same way: 585 questions in three skills.
`content/tests/geometry-trigonometry-question-bank/` is the Math > Geometry and Trigonometry bank: 367 questions in four skills, 128 of them
with a drawn figure.

---

## 11. Figure specs

Figures are **drawn, never images**. A question's `figure` (or a choice's `figure`) is a JSON spec; templates
call `{{ question.figure|render_figure }}`, which returns inline SVG (an HTML table for `table`) with one shared
style. An invalid spec shows a small "Figure error" box instead of breaking the page; `validate_content` catches it first.
Every spec may set `width` and `height` (60–1200 px).

The style copies the charts of the official digital SAT practice tests: serif text, plain-weight titles, thin black grid
lines, grey bars with black outlines, and lines told apart by dash and marker (triangle, square, circle, star), never by
colour. Constants are in [exams/figures/svg.py](../exams/figures/svg.py). For `line`, `bar` and `histogram`, `height` is the
plot area only; titles and names wrap by themselves (`\n` forces a break) and the legend is a box under the chart.

### graph: coordinate plane

```json
{
  "type": "graph",
  "x": [-2, 6], "y": [-3, 8],              axis ranges (required)
  "grid": 1,                               grid step, or [xstep, ystep]; 0 = no grid
  "ticks": 2,                              number step on the axes (default: the grid step)
  "numbers": true, "xlabel": "x", "ylabel": "y",      letters at the ends of the axes
  "title": "...", "xtitle": "Time (hours)", "ytitle": "...",      names around the graph
  "plots": [
    {"fn": "x^2 - 4*x + 3", "domain": [-1, 5], "label": "f", "dashed": false},
    {"fn": "2x + 1", "shade": "above"},    inequality shading: "above" | "below"
    {"points": [[1, 0], [3, 0]], "label": true},     label true = "(1, 0)"; or ["A", "B"]; "open": true for open dots
    {"segment": [[0, 0], [2, 3]], "dashed": true},
    {"vline": 3, "shade": "left"},  {"hline": 2},
    {"circle": [2, -1, 3]},                center x, center y, radius
    {"note": "(2, k)", "at": [2.3, 8]},    a text at a place
    {"region": [[0, 0], [4, 2], [4, 0]]}   shaded polygon, e.g. the solutions of a system of inequalities
  ]
}
```

Functions use `x`, numbers, `+ - * / ^`, parentheses, implicit multiplication (`2x`, `3(x+1)`) and
`sqrt abs exp log ln sin cos tan floor ceil pi e`. Nothing else is accepted.

**Points are checked against functions**: points listed inside a `fn` item must lie on it; a `points` item with
`"on": <plot index>` is checked against that plot; when the graph has exactly one function, every `points` item
is checked against it unless it says `"free": true`.

### Other types

| type | fields |
|---|---|
| `scatter` | `points: [[x, y], ...]`, optional `x`, `y`, `grid`, `fit: "linear"` (least squares) or `{"fn": "..."}`, `xlabel`, `ylabel`, `title` |
| `line` | `points: [[x, y], ...]` or `series: [{name, points, dashed}]`, `x`, `xstep`, `x_reverse` (larger values on the left), `y`, `ystep`, `markers`, `xnames: ["Mon", "Tue"]` (instead of the numbers), `notes: [{at, text, dx, dy}]`, labels, `title` |
| `bar` | `categories: [...]`, `values: [...]` or `series: [{name, values, marks}]` (`marks`: a text over each bar, e.g. `["*", ""]`), `stacked`, `horizontal`, `value_labels: "%"`, `refline: {value, label}`, `y`, `ystep`, `xlabel`, `ylabel`, `title` |
| `histogram` | `edges: [0, 10, 20]`, `counts: [n, n]` (one per bin), `y`, `ystep`, labels, `title` |
| `boxplot` | `boxes: [{label, min, q1, median, q3, max}` or `{label, data: [...]}]`, `x`, `step`, `xlabel`, `title` |
| `dotplot` | `values: [...]` or `counts: {"3": 2}`, `x`, `step`, `xlabel`, `title` |
| `table` | `headers: [...]`, `rows: [[...], ...]`, `groups: [[text, columns], ...]` (a row above the headers), `caption`, `row_headers`, `notes: [...]` (cells may contain KaTeX) |
| `numberline` | `x: [min, max]`, `step`, `labels`, `points: [{x, open, label}]`, `rays: [{from, dir: "left"/"right", open}]`, `segments: [{from, to, open: [bool, bool]}]` |
| `geometry` | `points: {"A": [x, y]}` (names starting with `_` are not labelled), `polygons: [["A","B","C"]]`, `segments: [["A","B"] or {from, to, dashed}]`, `sides: [{from, to, label, draw, dashed}]`, `circles: [{center, r} or {center, through}]`, `ellipses: [{center, rx, ry, back_dashed, half: "front"/"back"}]`, `shaded: [["A","B","C"]]` (grey areas), `dims: [{from, to}]` (measuring lines with arrow heads), `dots: ["O"]` (these points only, with `hide_points`), `arcs: [{center, r, from, to, label}]` (degrees, counter-clockwise), `angles: [{at, from, to, right, label}]`, `ticks: [{from, to, count}]`, `labels: [{at, text, dx, dy, size}]`, `hide_points`, `not_to_scale` |
| `group` | `figures: [spec, spec, ...]`: two or more figures of any other type, side by side |

---

## 12. Common tasks

### Add a new test (or homework set, or question bank)

1. Create `content/tests/<folder>/` with `meta.json`, `questions.json`, `key.json` (section 10). Pick a slug and
   qid prefix that are not used anywhere else (`grep -r '"qid": "dec1-' content/`).
   - mock test: `"kind": "mock"`; homework: `"kind": "homework"`; question bank: `"kind": "practice_bank"`
     (skills and difficulties drive the Practice filters).
2. From a PDF: type each question's text with KaTeX; **draw every graph, chart, table and diagram as a figure spec**
   (section 11); never crop images. Put answers, solutions and explanations only in `key.json`.
3. Check the math: compute each answer with sympy and compare it with the key, e.g.
   `python -c "import sympy as s; x=s.symbols('x'); print(s.solve(4*x+3-17, x))"`.
4. `python manage.py validate_content <folder>` until it passes.
5. `python manage.py import_content <folder>`, then open `/dashboard/figures/` and the test itself to check every figure by eye.
6. `python manage.py test`, commit, push. The deploy imports the content on the server.

### Fix a wrong answer

Edit `key.json`, validate, commit and push. Every score is re-graded from the key when shown, so all results update.

### Remove a question

Delete it from `questions.json` and `key.json`. If nobody has answered it yet it is deleted; otherwise it is
detached from its module and kept for old results.

### Rename a test

Change its `title`, never its `slug` (submissions are stored under the test). `import_content` refuses a slug change.

### Make someone staff

Django admin → Users → tick "Staff status". Give "Superuser status" only to the admin.

### Run locally

See [README.md](../README.md): `.env` with `USE_SQLITE=True`, `migrate`, `import_content --all`, `runserver`.

With `DEBUG=True` static links get `?v=<file time>` ([core/storage.py](../core/storage.py)), so the browser never mixes a new page with an old
cached script. Production uses hashed file names instead.

### Deploy

Push to `main`. CI runs `check`, `validate_content --all` and the tests on PostgreSQL; when it passes,
`deploy.yml` SSHes into the server and runs `deploy/deploy.sh` (git pull, pip install, migrate, collectstatic,
import_content, restart gunicorn). One-time server steps: [deploy/SERVER_SETUP.md](../deploy/SERVER_SETUP.md).

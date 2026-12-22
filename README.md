# zehncore

A web platform for SAT preparation in Math and Reading & Writing:

- **Mock tests**: timed, untimed or timed per module, and adaptive (Module 2 easy or hard). One question at a time
  with a navigator, mark for review, the Desmos calculator and math typeset with KaTeX. Answers are saved as you go,
  so a test can be continued on another device. One submission per test; afterwards: score, rank and, when enabled,
  every answer with its explanation.
- **Practice**: a question bank filtered by subject, skill and difficulty. Check an answer, try again, or reveal it.
  Sessions can be saved to Results. **Homework** sets work the same way.
- **Vocabulary notes** from Reading & Writing questions.
- **Results**: every test with score, time and rank, saved practice sessions, accuracy per skill.
- **Dashboard** for staff: ranked results with country/region filters and CSV export, a page per student,
  password reset. For the admin: statistics, the support inbox, and a page showing every figure.
- **Support** form on every page, with a daily Telegram report.

Graphs, charts, tables and geometry diagrams are drawn by the server from JSON specs, never from images.

Built with Django 6, PostgreSQL (SQLite locally), Bootstrap 5, KaTeX and sympy.
How it works: [docs/TECHNICAL.md](docs/TECHNICAL.md).

## Run it locally

Needs Python 3.12 or newer.

```bash
git clone https://github.com/boburmizoFullStackDev/avengers_sat.git
cd avengers_sat
python -m venv venv
venv\Scripts\activate            # Windows;  macOS/Linux: source venv/bin/activate
pip install -r requirements.txt
```

Create `.env` from `.env.example`:

```
SECRET_KEY=any-long-random-string
DEBUG=True
ALLOWED_HOSTS=localhost,127.0.0.1
USE_SQLITE=True
```

Then:

```bash
python manage.py migrate
python manage.py import_content --all      # loads the sample test
python manage.py createsuperuser           # the admin account
python manage.py runserver
```

Open http://127.0.0.1:8000, create a student account and try the **Sample Math Test**.
Log in as the admin to see the dashboard at http://127.0.0.1:8000/dashboard/ and Django admin at /admin/.

Run the tests with `python manage.py test`.

## Content

Tests live in `content/tests/<folder>/` as `meta.json`, `questions.json` and `key.json`.
Check them with `python manage.py validate_content --all` and load them with `python manage.py import_content --all`.
The format and the steps for adding a test are in [docs/TECHNICAL.md](docs/TECHNICAL.md#10-content-format).

## Deployment

Every push to `main` is tested by GitHub Actions and, when the tests pass, deployed to the server.
One-time server setup: [deploy/SERVER_SETUP.md](deploy/SERVER_SETUP.md).




Sat_bek question bank export
Exported 22 December 2026 from the live Sat_bek database. The live bank was only read, not changed.
1,430 questions: 1,319 published and 111 in review. 1,386 are Reading and Writing, 44 are Math.
Files
File	Use it for
questions.csv	Most website importers. One row per question, UTF-8.
questions.xlsx	Reading, sorting and filtering by hand. Also has Topics and Sources sheets.
questions.json	A developer or custom import. The most complete version.
images/	Not added yet. Will hold 31 graphs and diagrams, named by question id.
Rules for the import
Use passage_html, not plain text. 213 questions depend on underlined words, marked <u>. Three pairs of grammar questions are identical apart from the underline.
Show table_html and image with the passage. 34 questions have a table and 31 have an image.
Turn on math display where uses_latex is yes (45 questions). Formulas are between $ signs, and \$ is a real dollar sign.
Allow three choices. 9 grammar questions have A to C only.
Allow typed answers. 11 Math questions have no choices. Where two answers are accepted, they are separated by |.
Import by status if you only want the published questions.
Known gaps
98 questions (Practice Test 1) have no explanation.
369 questions have no difficulty label.
review_note marks 3 questions to look at: SAT-RW-001123, SAT-RW-000178 and SAT-RW-000008.
rights_note marks 416 questions whose ownership should be checked before they go on another website.
Not included
Student accounts, answers and results.
The separate Arena game sets, many of which reuse these passages.
The 26 questions in the old sample practice tests.
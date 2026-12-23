# Sat_bek question bank export

Exported 22 December 2026 from the live Sat_bek database. The live bank was only read, not changed.

**1,430 questions:** 1,319 published and 111 in review. 1,386 are Reading and Writing, 44 are Math.

## Files

| File | Use it for |
|---|---|
| `questions.csv` | Most website importers. One row per question, UTF-8. |
| `questions.xlsx` | Reading, sorting and filtering by hand. Also has Topics and Sources sheets. |
| `questions.json` | A developer or custom import. The most complete version. |
| `images/` | 31 graphs and diagrams, named by question id. |

## Rules for the import

1. **Use `passage_html`, not plain text.** 213 questions depend on underlined words, marked `<u>`. Three pairs of grammar questions are identical apart from the underline.
2. **Show `table_html` and `image` with the passage.** 34 questions have a table and 31 have an image.
3. **Turn on math display where `uses_latex` is yes** (45 questions). Formulas are between `$` signs, and `\$` is a real dollar sign.
4. **Allow three choices.** 9 grammar questions have A to C only.
5. **Allow typed answers.** 11 Math questions have no choices. Where two answers are accepted, they are separated by ` | `.
6. **Import by `status`** if you only want the published questions.

## Known gaps

- 98 questions (Practice Test 1) have no explanation.
- 369 questions have no difficulty label.
- `review_note` marks 3 questions to look at: SAT-RW-001123, SAT-RW-000178 and SAT-RW-000008.
- `rights_note` marks 416 questions whose ownership should be checked before they go on another website.

## Not included

- Student accounts, answers and results.
- The separate Arena game sets, many of which reuse these passages.
- The 26 questions in the old sample practice tests.

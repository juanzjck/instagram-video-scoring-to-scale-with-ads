---
name: assignment-report
description: Turn a course assignment brief into a submission-ready package (report .md/.docx/.pdf, submission/ folder, rubric checklist) using repo evidence.
---

# Course Assignment Report Generator

Use this skill when the user pastes a module brief or asks to generate an academic report, deliverables package, or rubric checklist.

## Ground Rules

- **Zero Hallucination:** Never invent figures, results, or quotes. Every metric must stem from repo files (CSV, JSON, log, PNG). Mark gaps with `TODO: <missing evidence>`.
- **Zero Paid Calls:** Only offline, mock, or cached commands (`MOCK=1 ...`, pytest, reading `outputs/cache/`) are allowed.
- **Preserve Baselines:** Never edit P5, ground truth, or existing submission deliverables.

## Workflow

1. **Parse the Brief:** Extract module number, deliverables, formats, page/word limits, and rubric criteria into a table.
2. **Evidence Inventory:** Map each rubric item to concrete evidence files in the repo.
3. **Outline:** Create `<folder>/report/outline.md` targeting ~450 words per page with visual artifacts.
4. **Draft Report:** Write `<folder>/report/<Name>.md` with clear section headers, metric tables, and embedded chart figures.
5. **Compile Documents:**
   ```bash
   pandoc <Name>.md -o <Name>.docx --resource-path=.:..:../outputs
   soffice --headless --convert-to pdf <Name>.docx --outdir .
   ```
6. **Package Submission:** Assemble `<folder>/submission/` with report documents, code deliverables, and `CHECKLIST.md`.

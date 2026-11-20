# RMS visibility study: first analysis (2026-11-12)

Answers: `rms-answers.json` (29 of 30 files; f26, cairo, unanswered). Levels A–F = 0, 0.05,
0.1, 0.15, 0.2, 0.25 pt RMS; "largest acceptable, read alone". F is the largest offered, so
an F answer is "at least 0.25".

- Distribution: A 6, B 6, C 2, D 3, E 1, F 11 (median 0.15). Bimodal: RMS alone does not
  predict acceptability.
- Rank correlation (Spearman) with the answer: characters per positioned unit (characters
  on the page / (coordinates / 2)) +0.72; words per unit +0.69; coordinates on the page
  -0.77; block share -0.46; regular-spacing share +0.41; font size +0.05.
- By granularity (characters per unit): <= 1.5 (about one glyph or word per position):
  9 files, median 0.05 (four at 0); 1.5–5: 7 files, median 0.10; > 5 (lines or long
  runs per position): 13 files, median 0.25 (eight at the 0.25 ceiling).
- Six files accept nothing above 0 (A): even the current watermark (0.05 pt, Eq 12) was
  judged unacceptable on them. All six position text in small units (glyphs, words, or
  drawn blocks: quartz, pdfium, print-drivers, acrobat-distiller, skia-chrome,
  ms-office-other).

Extra per-file features: `features-extra.json` (characters, words, lines, median font size,
characters per unit, from PyMuPDF on the judged page).

## Neighbour-shift measures (2026-11-12, `evaluation/rms_study_measures.py`, `measures.json`)
Each answer gives six judgements (174). Best single threshold per measure:
- R (RMS alone): 0.15 pt, 119/174 (68%).
- J (neighbour shifts within a line, RMS over the page's characters): 0.099 pt, 145/174 (83%).
- K (the same per positioned unit): 0.175 pt, 133/174 (76%).
J separates the glyph/word-positioned pages (J at 1 pt RMS ≥ 0.7; answers mostly 0–0.05)
from the line-positioned ones (J ≤ 0.46; answers mostly 0.25). Misfits: pages with no
within-line neighbours that were still judged strictly (dtp-other 0.05: almost all its
coordinates are `TD` x values, not x,y pairs, so the measure sees one unit; reporting
0.10, ms-excel 0.15, reportlab-integer 0.15, PIC 0.15: tables and aligned columns, where
the visible effect is likely between lines: ragged columns and uneven line spacing), and
ms-powerpoint (fine positioning, 0.25 accepted).

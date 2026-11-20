# Map A check (2026-11-13)

Map A (X15 map 8: every class 0.15 pt RMS, regular line spacing 0.1) on the RMS study's 30
documents (same pages and seeds; `evaluation/map_viewer.py`). Answers: `map-answers.json`
(30/30, read alone, with notes).

- 27 acceptable, 3 not acceptable: pdfium (f05), canva (f17), skia-chrome (f20). All three
  notes: characters going up and down. All three have glyph-level positioning (neighbour
  shifts within a line J1 1.8-2.2 at 1 pt RMS, 1.6-2.4 characters per positioned unit) and
  Baselines inside a line at 0.15. Quartz (f01, J1 2.0) and xsl-fo (f07, J1 1.9; foreign
  script) were accepted with the same profile.
- Four of the six files that rejected 0.05 in the blind RMS study accept map A here
  (quartz, print-drivers, acrobat-distiller, ms-office-other); pdfium's note says 0.05 is
  "noticeable but acceptable". The RMS study's strict answers depended on the framing
  (choosing the largest level among six side by side).
- Graphics remarks on accepted files: blurry technical-drawing lines (acrobat-distiller:
  "as a final product not acceptable", accepted as an opt-in security trade), tweaked table
  grid (adobe-pdf-library), distorted vertical bars (PIC), underlines too close (print-
  drivers), chart background lines disappearing (ms-office-other), chart labels (reportlab).
- The user's proposal: two levels of resistance, one that preserves visual accuracy and one
  that accepts some distortion as long as the document still works.

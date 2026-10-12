"""ReportLab corpus document: whole-number coordinates only, and enough lines
for more than one ciphertext block (> 16,384 layout values at N = 2^15).

Every line is placed with drawString at integer x, y, which ReportLab writes as
`BT 1 0 0 1 x y Tm` with integer operands: the case where rounding a copy back
to whole points recovers the original layout (DECISIONS.md C9). Original text
generated for this project's test corpus.

    python3 reportlab_integer.py OUTPUT.pdf
"""

import sys

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

PAGES = 160
LINES = 54  # per page: 2 values per line, 160 * 54 * 2 = 17,280 values

WORDS = (
    "pressure temperature wind cloud fog rain morning evening falling rising "
    "steady coast gale calm barometer reading notebook season sky shelter"
).split()


def line_text(page: int, line: int) -> str:
    words = [WORDS[(page * 7 + line * 3 + i) % len(WORDS)] for i in range(9)]
    return f"{page + 1:03d}.{line + 1:02d}  " + " ".join(words)


def main(path: str) -> None:
    c = canvas.Canvas(path, pagesize=A4, invariant=1, pageCompression=1)
    c.setTitle("Corpus Document R: integer coordinates")
    for p in range(PAGES):
        c.setFont("Helvetica", 10)
        for i in range(LINES):
            indent = 18 if i % 9 == 0 else 0  # paragraph starts
            c.drawString(72 + indent, 790 - 14 * i, line_text(p, i))
        c.drawString(290, 30, str(p + 1))
        c.showPage()
    c.save()


if __name__ == "__main__":
    main(sys.argv[1])

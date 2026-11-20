# Wild corpus: standard-both

| Status | Files |
|---|---|
| failure | 17 |
| ok | 1967 |
| unsupported | 16 |

| Unsupported | Files |
|---|---|
| not a PDF | 10 |
| nothing to watermark | 3 |
| encrypted (user password) | 3 |

| Failure cause | Files | Examples |
|---|---|---|
| open: PdfError: /…/…/…/…/…/…/…/…: unable to find trailer dictionary while recovering damaged file | 5 | 1988991.pdf, 2095990.pdf, 2611810.pdf |
| limits: memory limit (# MB) | 3 | 2095299.pdf, 3838139.pdf, 4367174.pdf |
| split: MemoryError:  | 3 | 4308053.pdf, 4308141.pdf, 6303983.pdf |
| split: MemoryError: std::bad_alloc | 3 | 7243352.pdf, 7243527.pdf, 7371579.pdf |
| split: PdfError: content stream (content stream object # #): errors while decoding content stream | 1 | 1758017.pdf |
| limits: timeout (# s) | 1 | 2998716.pdf |
| text: text differs (whitespace ignored) at char # of # / # | 1 | 7813380.pdf |

| Family | ok | unsupported | failure |
|---|---|---|---|
| acrobat-distiller | 157 | 1 | 2 |
| acrobat-pdfmaker | 23 | 0 | 0 |
| adobe-other | 94 | 0 | 1 |
| adobe-pdf-library | 160 | 0 | 0 |
| aspose | 20 | 0 | 0 |
| cairo | 20 | 0 | 0 |
| canva | 20 | 0 | 0 |
| dtp-other | 50 | 0 | 0 |
| ghostscript | 90 | 0 | 0 |
| ilovepdf | 26 | 0 | 1 |
| itext | 48 | 0 | 0 |
| libreoffice | 33 | 0 | 0 |
| ms-excel | 43 | 0 | 0 |
| ms-office-other | 70 | 0 | 0 |
| ms-powerpoint | 37 | 0 | 0 |
| ms-print-to-pdf | 46 | 0 | 0 |
| ms-word | 159 | 0 | 1 |
| other | 160 | 0 | 0 |
| pdf-tools | 38 | 0 | 0 |
| pdfinfo-failed | 0 | 15 | 5 |
| pdfium | 18 | 0 | 2 |
| pdflib | 20 | 0 | 0 |
| pdfsharp | 20 | 0 | 0 |
| php-fpdf-tcpdf-mpdf | 108 | 0 | 0 |
| prince | 20 | 0 | 0 |
| print-drivers | 43 | 0 | 2 |
| qt-wkhtmltopdf | 30 | 0 | 1 |
| quartz | 114 | 0 | 0 |
| reporting | 20 | 0 | 0 |
| reportlab | 20 | 0 | 0 |
| scanner-ocr | 93 | 0 | 0 |
| skia-chrome | 28 | 0 | 1 |
| tex | 32 | 0 | 0 |
| unknown | 88 | 0 | 0 |
| xsl-fo | 19 | 0 | 1 |

Survey (untraceable: M ≤ 43.0, the a-priori estimate for n = 100 users, ε = 1e-06 over two domains):

| Family | Files | M median (p10–p90) | M = 0 | untraceable | > 1 block | k = 1 | files with k > 5 | chained | producer decimals 0/1/2/3/4/5/6+ | predictable | whole pt |
|---|---|---|---|---|---|---|---|---|---|---|---|
| acrobat-distiller | 159 | 852 (57–10973) | 1% | 9% | 7% | 53% | 93% | 41% | 15/5/18/23/31/2/6 | 50% | 11% |
| acrobat-pdfmaker | 23 | 310 (98–6856) | 0% | 4% | 0% | 93% | 0% | 0% | 7/1/5/1/3/1/83 | 47% | 0% |
| adobe-other | 94 | 278 (2–10972) | 0% | 31% | 5% | 88% | 29% | 15% | 39/3/17/7/6/1/27 | 50% | 15% |
| adobe-pdf-library | 160 | 1056 (176–9902) | 0% | 2% | 6% | 61% | 91% | 33% | 20/4/12/21/39/0/5 | 48% | 13% |
| aspose | 20 | 2483 (38–40541) | 0% | 10% | 20% | 92% | 20% | 15% | 24/5/23/8/6/0/35 | 52% | 11% |
| cairo | 20 | 96 (2–13772) | 0% | 40% | 5% | 80% | 55% | 16% | 44/5/8/1/3/4/35 | 64% | 28% |
| canva | 20 | 2424 (175–27152) | 0% | 0% | 20% | 5% | 5% | 74% | 48/0/0/2/4/5/41 | 53% | 47% |
| dtp-other | 50 | 362 (46–20914) | 0% | 8% | 18% | 87% | 18% | 27% | 5/1/2/4/41/4/44 | 44% | 2% |
| ghostscript | 90 | 950 (50–10934) | 0% | 8% | 9% | 20% | 2% | 36% | 40/8/24/17/7/3/2 | 58% | 25% |
| ilovepdf | 26 | 1022 (2–12676) | 0% | 23% | 8% | 87% | 27% | 7% | 26/6/27/20/15/0/6 | 47% | 8% |
| itext | 48 | 544 (70–21646) | 0% | 4% | 12% | 80% | 21% | 24% | 37/9/29/11/10/1/3 | 66% | 19% |
| libreoffice | 33 | 312 (48–5186) | 0% | 9% | 9% | 100% | 0% | 1% | 12/79/0/9/0/0/0 | 100% | 10% |
| ms-excel | 43 | 518 (78–11032) | 0% | 7% | 9% | 100% | 0% | 0% | 1/12/77/6/2/0/2 | 50% | 0% |
| ms-office-other | 70 | 914 (186–12724) | 0% | 1% | 9% | 97% | 4% | 2% | 2/10/75/11/0/0/3 | 39% | 0% |
| ms-powerpoint | 37 | 714 (80–9928) | 0% | 8% | 5% | 98% | 0% | 0% | 2/9/66/11/1/0/11 | 32% | 1% |
| ms-print-to-pdf | 46 | 394 (82–12884) | 0% | 4% | 9% | 6% | 4% | 2% | 1/0/1/0/0/0/98 | 49% | 10% |
| ms-word | 159 | 772 (190–9596) | 0% | 1% | 4% | 99% | 1% | 2% | 2/10/73/12/0/0/2 | 37% | 0% |
| other | 160 | 348 (8–7510) | 0% | 21% | 7% | 81% | 10% | 14% | 24/6/29/9/8/3/22 | 53% | 6% |
| pdf-tools | 38 | 1243 (8–12680) | 0% | 11% | 5% | 83% | 24% | 23% | 22/6/35/21/8/3/4 | 51% | 6% |
| pdfinfo-failed | 2 | 0 (0–0) | 100% | 100% | 0% | – | 0% | – | 0/0/0/0/0/0/0 | – | – |
| pdfium | 18 | 402 (44–19950) | 0% | 6% | 17% | 57% | 28% | 24% | 41/7/19/15/12/3/4 | 61% | 12% |
| pdflib | 20 | 1468 (4–150860) | 0% | 25% | 25% | 39% | 5% | 34% | 73/3/6/8/7/0/3 | 87% | 45% |
| pdfsharp | 20 | 478 (2–26022) | 0% | 20% | 20% | 80% | 10% | 26% | 42/2/7/18/12/1/18 | 69% | 21% |
| php-fpdf-tcpdf-mpdf | 108 | 108 (20–686) | 0% | 26% | 2% | 99% | 3% | 0% | 2/0/31/43/2/0/22 | 44% | 1% |
| prince | 20 | 1416 (106–23583) | 0% | 0% | 15% | 88% | 30% | 32% | 11/9/7/16/56/0/1 | 50% | 9% |
| print-drivers | 44 | 640 (44–8992) | 0% | 9% | 5% | 45% | 5% | 22% | 34/3/20/13/6/2/21 | 55% | 20% |
| qt-wkhtmltopdf | 30 | 7086 (94–74602) | 0% | 7% | 30% | 2% | 0% | 77% | 77/0/0/0/0/1/22 | 77% | 10% |
| quartz | 114 | 1408 (80–14355) | 0% | 9% | 10% | 65% | 7% | 2% | 47/4/14/6/24/4/1 | 59% | 39% |
| reporting | 20 | 1028 (156–90056) | 0% | 0% | 30% | 86% | 0% | 23% | 22/9/15/38/13/2/0 | 48% | 9% |
| reportlab | 20 | 178 (20–5394) | 0% | 15% | 0% | 94% | 0% | 2% | 59/3/2/6/14/6/11 | 86% | 72% |
| scanner-ocr | 93 | 28 (2–1258) | 0% | 54% | 1% | 95% | 2% | 6% | 28/3/45/14/0/1/9 | 83% | 53% |
| skia-chrome | 28 | 3360 (302–70470) | 0% | 0% | 21% | 5% | 0% | 56% | 59/0/0/0/1/6/33 | 64% | 30% |
| tex | 32 | 3912 (686–26518) | 0% | 0% | 16% | 89% | 6% | 59% | 21/2/9/55/4/1/9 | 45% | 6% |
| unknown | 88 | 48 (2–7010) | 0% | 47% | 3% | 80% | 11% | 12% | 48/4/23/11/6/1/7 | 100% | 100% |
| xsl-fo | 19 | 3208 (118–48202) | 0% | 0% | 26% | 95% | 0% | 14% | 20/3/8/24/5/12/28 | 50% | 20% |
| **sample** | 1972 | 616 (18–13208) | 0% | 14% | 8% | 73% | 22% | 19% | 24/6/27/15/12/2/14 | 50% | 8% |

Weighted to the corpus's family shares: M median 680 (p10 24, p90 11518), M = 0 in 0.5%, untraceable 12.0%, more than one block 7.3%.

Time per file: median 1.0 s, max 600.4 s.

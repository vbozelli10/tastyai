"""Write an evenly spaced 1,000-row sample of the raw CSV to tests/fixtures/raw_sample.csv."""
import csv
import sys

RAW, OUT, TOTAL, N = sys.argv[1], sys.argv[2], 2_231_142, 1000
step = TOTAL // N
csv.field_size_limit(sys.maxsize)
with open(RAW, newline="", encoding="utf-8") as f, open(OUT, "w", newline="", encoding="utf-8") as g:
    r, w = csv.reader(f), csv.writer(g)
    w.writerow(next(r))
    kept = 0
    for i, row in enumerate(r):
        if i % step == 0 and kept < N:
            w.writerow(row)
            kept += 1
print("rows written:", kept)

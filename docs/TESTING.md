# Testing

```
python -m unittest discover -s tests
```

All fixtures are fabricated in `tests/synth.py` and `tests/test_codex.py`; no real transcripts are used by tests. CI runs
on Windows, Ubuntu and macOS with Python 3.11 and 3.14, and again on 3.11
with the optional `backports.zstd` package.

Manual check on real history (2026-12-30, Windows): this showed newer record types that the
parser now recognises.

Token cross-check (same day): all four totals matched ccusage 20.1.4 exactly over 28 complete
days. To repeat it, compare `gait.py --days N --until DATE` with `ccusage claude daily --since
--until` over the same days.

Codex (2026-12-30): token totals matched ccusage 20.1.4 exactly on 200 made-up requests. About
14,900 randomly damaged made-up files caused no crash or leak. The owner also
ran 1.2.0 on one real Codex history: it completed, and no check was listed as short of data.

Performance, synthetic data, measured 2026-12-30 on one Windows laptop (baseline memory 18 MB):

| Input | `--days 30` | `--days 7 --compare` |
|---|---|---|
| 502 MB, 500 files, 103K tool calls | 6.1 s, 169 MB | 9.1 s, 152 MB |
| 500 MB, 500 files, 624K tool calls | 22.9 s, 851 MB | 27.5 s, 768 MB |

About 1.3 KB of memory per tool call. A single line near the 32M-character cap can take about
0.8 GB. These were measured before the last rule changes.

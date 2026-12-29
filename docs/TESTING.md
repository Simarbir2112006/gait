# Testing

```
python -m unittest discover -s tests
```

All fixtures are fabricated in `tests/synth.py`; no real transcripts are used by tests. CI runs
on Windows, Ubuntu and macOS with Python 3.11 and 3.14.

Manual check on real history (2026-12-30, Windows, owner's permission): run Gait and read only its
report. This showed newer record types that the parser now recognises.

Token cross-check (same day): all four totals matched ccusage 20.1.4 exactly over 28 complete
days. To repeat it, compare `gait.py --days N --until DATE` with `ccusage claude daily --since
--until` over the same days.

Performance figures: see `docs/STATUS.md`.

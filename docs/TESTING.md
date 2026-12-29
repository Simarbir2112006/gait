# Testing

```
python -m unittest discover -s tests
```

All fixtures are fabricated in `tests/synth.py`; no real transcripts are used by tests. CI runs
on Windows, Ubuntu and macOS with Python 3.11 and 3.14.

Manual check on real history (2026-12-30, Windows, owner's permission): run Gait and read only its
report. This showed newer record types that the parser now recognises.

Performance figures: see `docs/STATUS.md`.

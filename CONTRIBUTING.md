# Contributing

- Branch from `dev` and open a pull request against `dev`. `main` holds releases.
- Standard library only. A new dependency needs a discussion first.
- Every rule change needs a test that fires and a similar test that must not.
- Update `docs/DIAGNOSTIC_METHODOLOGY.md` and `CHANGELOG.md` when a rule or output changes.
- Use made-up data only, in code, tests and issues.

Run tests with `python -m unittest discover -s tests`.

Bug reports: include your OS, Python version, `gait.py --version`, and the report Gait printed
(it holds numbers only). Never include a transcript.
